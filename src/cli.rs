use std::collections::HashMap;
use std::io::{self, BufWriter, IsTerminal, Read, Write};
use std::path::Path;

use chrono::{DateTime, Utc};
use serde_json::Value;

use crate::args::{
    CacheMode, LedgerMode, Options, OutputFormat, ParsedCli, StatsOptions, help_text, parse_cli,
};
use crate::budget::{Reservation, ledger_error};
use crate::cache::{CacheEntry, CacheStore, LoadedCache, ReplaySource, cache_key, read_replay};
use crate::capabilities;
use crate::cost::{estimate_run_cost, format_usd};
use crate::errors::{AppError, ErrorCode, Result};
use crate::ledger::{self, LedgerEntry, RunRecord};
use crate::output::{render_markdown, render_stats, write_jsonl};
use crate::types::{CacheMeta, SearchResult};
use crate::xai::{
    build_request_body, build_result, request_with_status, resolve_base_url, summarize_raw,
};

pub fn run(argv: Vec<String>) -> i32 {
    let json_errors = json_errors_requested(&argv);
    let env: HashMap<String, String> = std::env::vars().collect();
    let now = Utc::now();
    let parsed = match parse_cli(&argv, &env, now) {
        Ok(parsed) => parsed,
        Err(error) => {
            if json_errors {
                report(&error, true);
            } else {
                eprint!("xavier: {}\n\n{}", error.message(), help_text());
            }
            return error.exit_code();
        }
    };

    let result = match parsed {
        ParsedCli::Help => print_text(&help_text()),
        ParsedCli::Version => print_text(&format!("xavier {}\n", env!("CARGO_PKG_VERSION"))),
        ParsedCli::Capabilities => print_text(&capabilities::render_manifest()),
        ParsedCli::SchemaOutput => print_text(&capabilities::render_output_schema()),
        ParsedCli::Stats(options) => run_stats(options, &env, now),
        ParsedCli::Run(options) => run_search(*options, &env),
    };
    match result {
        Ok(()) => 0,
        Err(error) => {
            report(&error, json_errors);
            error.exit_code()
        }
    }
}

fn run_search(mut options: Options, env: &HashMap<String, String>) -> Result<()> {
    if let Some(path) = &options.replay {
        return run_replay(path, &options);
    }
    if options.query == "-" || (options.query.is_empty() && !io::stdin().is_terminal()) {
        options.query = read_stdin();
    }
    options.query = options
        .query
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ");
    if options.query.is_empty() {
        return Err(AppError::new(ErrorCode::Empty, "missing query.")
            .with_hint("Usage: xavier [search] <query> [options] or echo \"<query>\" | xavier -"));
    }
    if options.dry_run {
        return print_json(&build_request_body(&options));
    }

    let ledger_path = (options.ledger == LedgerMode::On)
        .then(|| ledger::resolve_path(options.ledger_dir.as_deref(), env))
        .transpose()?;
    let ledger_path = ledger_path.as_deref();
    let base_url = resolve_base_url(env.get("XAI_BASE_URL").map(String::as_str));
    let cache = CacheStore::from_options(&options, env)
        .map(|store| (store, cache_key(&options, &base_url)));
    let mut cache_warning = None;
    let mut cache_lock = None;
    if let Some((store, key)) = &cache {
        let read = options.cache != CacheMode::Refresh;
        if read && let Some(hit) = store.peek(key, Utc::now().timestamp()) {
            return render_cached(hit, &options, ledger_path);
        }
        // Raw searches are read-only, even on a miss.
        if options.format != OutputFormat::Raw {
            match store.lock(key) {
                Ok(lock) => {
                    if read && let Some(hit) = store.load(key, Utc::now().timestamp()) {
                        drop(lock);
                        return render_cached(hit, &options, ledger_path);
                    }
                    cache_lock = Some(lock);
                }
                Err(error) => cache_warning = Some(format!("cache=lock-failed {error}")),
            }
        }
    }

    let reservation = match (ledger_path, options.budget_usd) {
        (Some(path), Some(budget)) => Some(Reservation::reserve(
            path,
            options.budget_window_seconds,
            budget,
            estimate_run_cost(options.limit, options.budget_multiplier),
        )?),
        _ => None,
    };
    let api_key = env
        .get("XAI_API_KEY")
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .ok_or_else(AppError::missing_api_key)?;
    let (raw, http_error) = request_with_status(&options, api_key, &base_url)?;

    // Preserve usage even if the API returned an error, validation fails, or
    // the consumer closes stdout. Never cache a failed response.
    let outcome = match http_error {
        Some(error) => Err(error),
        None if options.format == OutputFormat::Raw => Ok(None),
        None => build_result(&raw.raw, &options, raw.elapsed_ms).map(Some),
    };
    let ledger_warning = if let Some(path) = ledger_path
        && let Some(entry) = live_entry(&raw.raw, &outcome, &options)
    {
        record_run(path, &entry, reservation, &options)?
    } else {
        None
    };

    let Some(mut result) = outcome? else {
        print_json(&raw.raw)?;
        if options.verbose {
            if let Some((store, key)) = cache {
                eprintln!("xavier: cache=miss key={}", store.path(&key).display());
            }
            eprintln!("xavier: raw response received in {}ms", raw.elapsed_ms);
        }
        warn(ledger_warning);
        return Ok(());
    };

    let mut diagnostics = cache_warning;
    if let Some((store, key)) = cache {
        if cache_lock.is_some() {
            let entry = CacheEntry::from_owned(key, result, raw.raw, Utc::now().timestamp());
            let stored = store.store(&entry);
            if options.verbose {
                diagnostics = Some(match stored {
                    Ok(()) => format!(
                        "cache=stored key={} path={}",
                        entry.key,
                        store.path(&entry.key).display()
                    ),
                    Err(error) => format!("cache=store-failed {error}"),
                });
            }
            result = entry.result;
        }
        result.meta.cache = Some(CacheMeta {
            hit: false,
            age_seconds: None,
            saved_usd: None,
        });
    }
    drop(cache_lock);

    print_result(&result, options.format)?;
    print_diagnostics(&result, &options, diagnostics);
    warn(ledger_warning);
    Ok(())
}

fn live_entry(
    raw: &Value,
    outcome: &Result<Option<SearchResult>>,
    options: &Options,
) -> Option<LedgerEntry> {
    if let Ok(Some(result)) = outcome {
        return Some(result_entry(result, options, false));
    }
    let failed = outcome.is_err()
        || matches!(raw["status"].as_str(), Some("failed" | "incomplete"))
        || !raw["error"].is_null();
    if failed && !raw["usage"].is_object() {
        return None;
    }
    let summary = summarize_raw(raw, &options.model);
    let mut entry = LedgerEntry::new(
        &RunRecord {
            query: &options.query,
            model: &summary.model,
            cost_usd: summary.cost_usd,
            cost_source: summary.cost_source,
            posts_fetched: summary.posts_fetched,
            cached: false,
            store_query: options.ledger_query,
        },
        Utc::now(),
    );
    entry.failed = failed;
    Some(entry)
}

fn result_entry(result: &SearchResult, options: &Options, cached: bool) -> LedgerEntry {
    LedgerEntry::new(
        &RunRecord {
            query: &result.query,
            model: &result.meta.model,
            cost_usd: result.meta.usage.cost_usd,
            cost_source: result.meta.usage.cost_source,
            posts_fetched: result.meta.usage.x_posts_fetched,
            cached,
            store_query: options.ledger_query,
        },
        Utc::now(),
    )
}

fn record_run(
    path: &Path,
    entry: &LedgerEntry,
    reservation: Option<Reservation>,
    options: &Options,
) -> Result<Option<String>> {
    let written = match reservation {
        Some(reservation) => reservation.settle(path, entry),
        None => ledger::append(path, entry).map(|()| None),
    };
    match written {
        Ok(warning) => Ok(warning),
        // A retryable response error must not hide an unrecorded charge.
        Err(error) if options.budget_usd.is_some() || entry.failed => {
            Err(ledger_error(path, error))
        }
        Err(error) => Ok(Some(format!(
            "could not write ledger {}: {error}",
            path.display()
        ))),
    }
}

fn warn(warning: Option<String>) {
    if let Some(message) = warning {
        eprintln!("xavier: {message}");
    }
}

fn render_cached(loaded: LoadedCache, options: &Options, ledger_path: Option<&Path>) -> Result<()> {
    let mut result = loaded.entry.result;
    let saved_usd = result.meta.usage.cost_usd;
    let warning = if let Some(path) = ledger_path {
        record_run(path, &result_entry(&result, options, true), None, options)?
    } else {
        None
    };
    let diagnostic = options.verbose.then(|| {
        format!(
            "cache=hit age={}s saved={}",
            loaded.age_seconds,
            format_usd(saved_usd)
        )
    });
    if options.format == OutputFormat::Raw {
        print_json(&loaded.entry.raw)?;
        if let Some(line) = diagnostic {
            eprintln!("xavier: {line}");
        }
    } else {
        result.meta.cache = Some(CacheMeta {
            hit: true,
            age_seconds: Some(loaded.age_seconds),
            saved_usd,
        });
        print_result(&result, options.format)?;
        print_diagnostics(&result, options, diagnostic);
    }
    warn(warning);
    Ok(())
}

fn run_stats(
    options: StatsOptions,
    env: &HashMap<String, String>,
    now: DateTime<Utc>,
) -> Result<()> {
    let path = ledger::resolve_path(options.ledger_dir.as_deref(), env)?;
    let since = options
        .since_seconds
        .map(|seconds| ledger::window_start(now, seconds));
    let (stats, count) =
        ledger::stats_from_file(&path, since).map_err(|error| ledger_error(&path, error))?;
    if options.json {
        print_json(&stats)?;
    } else {
        print_text(&render_stats(&stats, &path))?;
    }
    if options.verbose {
        eprintln!(
            "xavier: ledger={} entries={} runs={}",
            path.display(),
            count,
            stats.runs
        );
    }
    Ok(())
}

fn run_replay(path: &Path, options: &Options) -> Result<()> {
    let source = read_replay(path)?;
    if options.format == OutputFormat::Raw {
        return print_json(match &source {
            ReplaySource::Cache(entry) => &entry.raw,
            ReplaySource::Raw(raw) => raw,
        });
    }
    let mut result = match source {
        ReplaySource::Cache(entry) => entry.result,
        ReplaySource::Raw(raw) => build_result(&raw, options, 0)?,
    };
    result.meta.cache = None;
    print_result(&result, options.format)?;
    print_diagnostics(&result, options, Some(format!("replay={}", path.display())));
    Ok(())
}

fn write_stdout(write: impl FnOnce(&mut dyn Write) -> io::Result<()>) -> Result<()> {
    let mut out = BufWriter::new(io::stdout().lock());
    match write(&mut out).and_then(|()| out.flush()) {
        Ok(()) => Ok(()),
        Err(error) if error.kind() == io::ErrorKind::BrokenPipe => Ok(()),
        Err(error) => Err(AppError::runtime(format!(
            "Could not write stdout: {error}"
        ))),
    }
}

fn print_text(text: &str) -> Result<()> {
    write_stdout(|out| out.write_all(text.as_bytes()))
}

fn print_json(value: &impl serde::Serialize) -> Result<()> {
    write_stdout(|out| {
        serde_json::to_writer_pretty(&mut *out, value)?;
        out.write_all(b"\n")
    })
}

fn print_result(result: &SearchResult, format: OutputFormat) -> Result<()> {
    match format {
        OutputFormat::Json => print_json(result),
        OutputFormat::Jsonl => write_stdout(|out| write_jsonl(out, result)),
        OutputFormat::Md => print_text(&render_markdown(result)),
        OutputFormat::Raw => unreachable!("raw is handled before rendering"),
    }
}

fn print_diagnostics(result: &SearchResult, options: &Options, cache: Option<String>) {
    if !options.verbose {
        return;
    }

    if let Some(cache) = cache {
        eprintln!("xavier: {cache}");
    }
    eprintln!(
        "xavier: model={} effort={} max_turns={}",
        options.model,
        options.effort.as_str(),
        options.max_turns
    );
    for search in &result.meta.searches {
        let mut line = format!("search {}", search.name);
        if let Some(query) = &search.query {
            line.push_str(&format!(" \"{query}\""));
        }
        if let Some(mode) = &search.mode {
            line.push_str(&format!(" ({mode})"));
        }
        eprintln!("xavier: {line}");
    }
    eprintln!(
        "xavier: response={} posts={} fetched={} cost={} elapsed={}ms",
        result.meta.response_id.as_deref().unwrap_or("unknown"),
        result.posts.len(),
        result.meta.usage.x_posts_fetched,
        format_usd(result.meta.usage.cost_usd),
        result.meta.elapsed_ms
    );
}

fn report(error: &AppError, json_errors: bool) {
    if json_errors {
        eprintln!("{}", error.to_json_string());
        return;
    }
    eprintln!("xavier: {}", error.message());
    if let Some(hint) = error.hint() {
        eprintln!("  hint: {hint}");
    }
}

fn json_errors_requested(argv: &[String]) -> bool {
    argv.iter()
        .take_while(|arg| arg.as_str() != "--")
        .any(|arg| arg == "--json-errors" || arg.starts_with("--json-errors="))
}

fn read_stdin() -> String {
    let mut bytes = Vec::new();
    let _ = io::stdin().read_to_end(&mut bytes);
    String::from_utf8_lossy(&bytes).trim().to_string()
}
