<img src="assets/icon.svg" width="64" height="64" alt="">

# xavier

Search X from your terminal or AI agent. Natural-language questions or X search syntax in, cited Markdown or structured JSON out.

[![crates.io](https://img.shields.io/crates/v/xavier-cli.svg)](https://crates.io/crates/xavier-cli)
[![docs.rs](https://img.shields.io/docsrs/xavier-cli)](https://docs.rs/xavier-cli)

```sh
cargo install xavier-cli
```

Prebuilt binaries for macOS, Linux, and Windows are attached to [GitHub Releases](https://github.com/zeromask-labs/xavier/releases). Requires Rust 1.88+ (to build from source) and `XAI_API_KEY`. With Doppler: `doppler run -- xavier "your query"`.

## Set up with your agent

Copy this into your coding agent:

```text
Set up and use xavier to search X:
1. Install it with `cargo install xavier-cli`
2. Check that `XAI_API_KEY` is set in the environment. If it is missing, stop and ask me to set it.
```

## Features

**Search**
- Natural language or X search syntax (`from:xai "Grok 4.7" min_likes:50 -is:retweet`), including queries piped on stdin.
- Filter by author, exclude authors, date range (`7d`, `24h`, today, ISO dates), post limit, and latest/top sort.
- Let the model inspect images or videos inside matched posts; tune `--effort` and `--max-turns`.

**Agent-ready output**
- Compact Markdown by default with stable headings and metadata. `--json`, `--jsonl`, `--raw`, and `--dry-run` for automation.
- Versioned JSON (`schema_version: 1`), single-object JSON errors with retry hints, and introspection via `capabilities` and `schema output`.
- Citations checked against X status IDs; unverified posts are dropped when citations are present.

**Cost and offline work**
- Cached responses for 15 minutes by default, with explicit refresh and cache bypass.
- Offline `--replay` of raw responses or cache entries, no API key needed.
- Local spend ledger, `xavier stats`, and a soft budget guard that coordinates concurrent runs.

## Use cases

**Ask what X is saying about something**

```sh
xavier "what are people saying about Grok 4.7" --limit 5 --from 7d
xavier 'from:xai "Grok 4.7" min_likes:50 -is:retweet' --sort top
```

**Give an agent reliable structured results**

```sh
xavier "rust async" --from 7d --limit 10 --json --json-errors
```

Errors come back as one JSON object on stderr with a stable code, hint, and retry policy. See [Error contract and introspection](docs/features/error-contract.md).

**Control what agents spend**

```sh
xavier "grok 4.7" --budget-usd 5 --budget-window 30d
xavier stats --since 7d
```

Every run is recorded locally; budgets reserve projected spend before calling xAI. See [Spend ledger and budget guard](docs/features/spend-ledger.md).

**Avoid paying twice or work offline**

```sh
xavier "AI agents" --handle karpathy,simonw --from 2026-10-01 --to 2026-10-25 --refresh
xavier --replay response.json
```

Identical requests reuse the cached result; `--replay` renders saved responses without network access. See [Response cache and offline replay](docs/features/response-cache.md).

## Docs and help

- `xavier --help` — commands, flags, defaults, and examples.
- `xavier capabilities --json` — machine-readable flags, limits, formats, exit codes, and error catalog.
- `xavier schema output` — JSON Schema for the `--json` result object.
- [Feature docs](docs/features/) · [crates.io](https://crates.io/crates/xavier-cli) · [docs.rs](https://docs.rs/xavier-cli) · [Issues](https://github.com/zeromask-labs/xavier/issues)

## Safety

- `XAI_API_KEY` is read from the environment only and never written to disk or included in output. Requests set `store: false`, so xAI does not retain responses for `previous_response_id`.
- Searches cost real money. The budget is a soft limit, since xAI can fetch more posts than requested.
- Cache and ledger files are local. The ledger stores only a SHA-256 hash of the query unless `--ledger-query` is passed.
- Summaries come from a model and can mention posts filtered out locally. `verified: true` only confirms the status ID appeared in an X Search citation; it does not validate authorship, dates, or excerpts.
