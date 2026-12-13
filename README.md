<img src="assets/icon.svg" width="64" height="64" alt="">

# xavier

[![crates.io](https://img.shields.io/crates/v/xavier-cli.svg)](https://crates.io/crates/xavier-cli)
[![docs.rs](https://img.shields.io/docsrs/xavier-cli)](https://docs.rs/xavier-cli)


```console
$ doppler run -- xavier "what are people saying about Grok 4.7" --limit 5 --from 7d

# X search: what are people saying about Grok 4.7

model=grok-4.7 effort=low posts=5 fetched=15 searches=3 cost_usd=0.1022 cost_source=api elapsed_ms=17712 limit=5
from=2026-10-18

## Summary
Reactions to Grok 4.7 since 18 October 2026 are mixed. Some users praise its honesty over
flattery and highlight real-time X reading, a 500k context window, and lower pricing than
rival models. Others call it useless compared with Grok 4.6, rushed, clipped, and
condescending, or not ready for enterprise production.

## Posts
1. @manojlds | 2026-10-24 | https://x.com/manojlds/status/2113987794490003550
   > I loved working with Grok 4.6. Grok 4.7 is useless. They better deliver something better than Sonnet 5.5
2. @DrKnowItAll16 | 2026-10-21 | https://x.com/DrKnowItAll16/status/2112880528668185069
   > No wonder 4o made me feel so good. 🤣 But yes--I love Grok 4.7 for its honesty, even when it hurts a bit.
...
```

Default output is compact Markdown with stable headings and a `key=value` metadata line.
`--json` and `--jsonl` are available for machine consumption. JSON and JSONL output
carry `schema_version: 1`, and `--json-errors` gives agents stable, retry-aware errors.

## Install

Requires [Rust](https://rustup.rs) 1.88 or newer.

Install from [crates.io](https://crates.io/crates/xavier-cli):

```sh
cargo install xavier-cli
```

This installs the `xavier` binary. To build from a checkout instead:

```sh
cargo install --path .
```

Or build a standalone binary:

```sh
cargo build --release
./target/release/xavier --help
```

## Auth

`XAI_API_KEY` is read from the environment. With Doppler:

```sh
doppler run -- xavier "your query"
```

Or:

```sh
export XAI_API_KEY=xai-...
```

The key is never written to disk or included in output. Requests set `store: false` so
xAI does not retain the response for `previous_response_id`.

## Usage

```sh
xavier [search] <query> [options]
echo "<query>" | xavier -
```

Queries can be natural language or X search syntax:

```sh
xavier "what are people saying about Grok 4.7"
xavier 'from:xai "Grok 4.7" min_likes:50 -is:retweet' --sort top
xavier "rust async" --from 7d --limit 10 --json
xavier "AI agents" --handle karpathy,simonw --from 2026-10-01 --to 2026-10-25
```

Attach values that start with a hyphen, as in `--cache-dir=-folder`. A separate
flag after an option that needs a value causes a usage error before any request.

### Filters

| Flag | Description |
| --- | --- |
| `-u, --handle <handle>` | Only these authors. Repeatable or comma-separated, max 20. |
| `-x, --exclude-handle <handle>` | Exclude these authors. Repeatable or comma-separated, max 20. Cannot combine with `--handle`. |
| `--from, --since <when>` | Start date. `YYYY-MM-DD`, `7d`, `24h`, `today`, `yesterday`. |
| `--to, --until <when>` | End date, inclusive. Same formats as `--from`. |
| `-n, --limit <n>` | Max posts returned, 1–100. Default 20. |
| `--sort <latest\|top>` | Ranking hint passed to the search. |
| `--max-turns <n>` | Max agent turns, 1–10. Default 3. Lower is cheaper. |
| `--effort <level>` | `low`, `medium`, `high`, `xhigh`. Default `low`. Grok 4.5+ only. |
| `--images` | Let the model view images inside matched posts. |
| `--videos` | Let the model watch videos inside matched posts. |

`--to 2026-10-25` includes all of 25 October UTC. Xavier checks author and date
filters locally before applying `--limit`. If either date bound is set, posts
without a valid date are excluded. A handle in a post URL takes precedence over
the author supplied by the model. For handle-free URLs, Xavier uses the reported
author. The summary comes from the model and can mention posts filtered out locally.

### Output

| Flag | Description |
| --- | --- |
| *(default)* | Compact Markdown with `## Summary`, `## Posts`, and a metadata line. |
| `--json` | One structured result object. |
| `--jsonl` | A `{"type":"result"}` line, then one `{"type":"post"}` line per post. |
| `--raw` | Raw xAI Responses API payload. |
| `--dry-run` | Print the request body and exit without spending credits. |

A post has `verified: true` when its **status ID** matches an X Search citation.
This check cannot establish authorship, dates, or the accuracy of an excerpt.
With no usable citations, posts are marked unverified. If citations are present,
Xavier drops posts whose IDs do not match.

The following example shows the `--json` format.

```json
{
  "schema_version": 1,
  "query": "Grok 4.7 benchmark reactions",
  "summary": "Mixed reactions...",
  "posts": [
    {
      "url": "https://x.com/AdamHoltererer/status/2112518446965506124",
      "id": "2112518446965506124",
      "author": "AdamHoltererer",
      "date": "2026-10-20",
      "excerpt": "Grok 4.7 is a REGRESSION on almost half of shared benchmarks!",
      "verified": true
    }
  ],
  "meta": {
    "model": "grok-4.7",
    "response_id": "...",
    "created_at": "2026-10-25T20:10:00.000Z",
    "elapsed_ms": 17712,
    "effort": "low",
    "max_turns": 3,
    "filters": {
      "from": "2026-10-18",
      "to": null,
      "handles": [],
      "exclude_handles": [],
      "limit": 5,
      "sort": null
    },
    "usage": {
      "input_tokens": 9898,
      "cached_input_tokens": 2816,
      "output_tokens": 1657,
      "reasoning_tokens": 891,
      "total_tokens": 11555,
      "x_search_calls": 3,
      "x_posts_fetched": 15,
      "x_users_fetched": 0,
      "cost_usd": 0.100514,
      "cost_source": "api"
    },
    "searches": [
      { "name": "x_keyword_search", "query": "\"Grok 4.7\"", "mode": "Latest" }
    ],
    "citations": 15,
    "warnings": [],
    "cache": { "hit": false, "age_seconds": null, "saved_usd": null }
  }
}
```

### Spend ledger and budget

Xavier appends each successful search and cache hit to a JSONL ledger before
writing output. Failed API or validation attempts with reported usage also get a
row with `"failed":true`. This keeps charges visible even when the response is
incomplete or a pipeline closes early. A successful row looks like this.

```json
{"ts":"2026-11-02T12:00:00.000Z","cost_usd":0.001234,"cost_source":"api","posts_fetched":3,"model":"grok-4.7","query_hash":"...","cached":false}
```

The default location is the platform data directory:

| Platform | Path |
| --- | --- |
| Linux | `$XDG_DATA_HOME/xavier/ledger.jsonl`, or `~/.local/share/xavier/ledger.jsonl` |
| macOS | `~/Library/Application Support/xavier/ledger.jsonl` |
| Windows | `%LOCALAPPDATA%\xavier\ledger.jsonl` |

`--ledger-dir <path>` and `XAVIER_LEDGER_DIR` override the directory. The flag wins
over the environment variable. On Unix the ledger file is created with `0600`
permissions.

Only a SHA-256 hash of the whitespace-normalized query is stored by default. Pass
`--ledger-query` if you need the query text in the ledger.

```sh
xavier stats                 # all-time totals
xavier stats --since 7d      # last 7 days
xavier stats --json          # machine-readable totals
```

`stats` counts successful searches and hits in `runs`, and reports failed attempts
separately in `failed_attempts`. Spend and fetched-post totals include both kinds
of rows. Cache hits have `cost_usd = 0` and `cached = true`. The reader streams
the ledger and skips malformed lines. Appends preserve any valid final row
without a newline and separate an interrupted write from the next row.

| Flag | Description |
| --- | --- |
| `--ledger <on\|off>` | Record searches, cache hits and reported usage on failures. Default `on`. |
| `--ledger-dir <path>` | Ledger directory. |
| `--ledger-query` | Store query text. Off by default. |
| `--budget-usd <amount>` | Check recorded spend, pending reservations and this request's estimate. Requires the ledger. |
| `--budget-window <duration>` | Budget window: `30d`, `12h`, `2w`. Default `30d`. |
| `--budget-multiplier <n>` | Preflight estimate multiplier. Default `3`. |

Before a budgeted request, Xavier reserves `--limit × --budget-multiplier × $0.005`
under a short ledger lock. Concurrent budgeted searches sharing the ledger see each
other's estimates. Exit 4 means the projected spend exceeds the budget or a cost
in the active window is unknown. A free cache hit skips this check.

The budget is a **soft limit**. xAI can fetch more posts than requested. Xavier
replaces the reservation with the reported or estimated cost and warns if a
successful request takes spend over budget. Requests run without `--budget-usd`
do not reserve funds. The next check reclaims reservations left by exited
processes. If a process stops before receiving usage, check the provider's
charges before retrying.

If Xavier can neither read nor estimate a charge, it records `cost_usd: null`.
Check `unknown_cost_runs` in `stats` and reconcile the row or wait until it leaves
the window. Ledger failures with a budget return a non-retryable `ledger` error.
Without a budget, a successful search still prints its result and warns on stderr
if the ledger write fails. If a failed request reports usage and the write also
fails, Xavier returns `ledger` so automation can reconcile the charge before retrying.

### Cache

Successful results, including zero-post results, are cached on disk for 15 minutes by
default. Repeating the same request reuses the stored result instead of paying xAI again.
The key covers the query, base URL, model, effort, turn limit, post limit, date and author
filters, sort hint, and image/video flags. `meta.cache` reports whether a result was a hit,
how old the entry was, and the API cost the hit avoided. Markdown adds `cache=hit`.
Concurrent searches for the same missing entry share a per-key lock. After waiting,
each search checks for a fresh result before spending credits. Explicit refreshes
always request a replacement. Invalid responses never populate the cache.

| Flag | Description |
| --- | --- |
| `--cache <on\|off\|refresh>` | Read and write (`on`, default), bypass everything (`off`), or skip reads and replace the entry (`refresh`). |
| `--no-cache` | Alias for `--cache off`. |
| `--refresh` | Alias for `--cache refresh`. |
| `--cache-ttl <duration>` | Entry lifetime such as `15m`, `1h`, `7d`. Default 15 minutes. |
| `--cache-dir <path>` | Cache directory. `XAVIER_CACHE_DIR` also works. |
| `--replay <file>` | Render a raw xAI response or a xavier cache entry offline. |

The cache directory is `XAVIER_CACHE_DIR` when set, otherwise `~/Library/Caches/xavier`
on macOS, `%LOCALAPPDATA%\xavier\cache` on Windows, or `$XDG_CACHE_HOME/xavier`
(`~/.cache/xavier` fallback) elsewhere. Xavier replaces plaintext JSON files
atomically and creates them with `0600` permissions on Unix. It ignores corrupt or
expired entries and removes them on the next normal cache fill.

To clear the default cache, close running searches and delete only the cache
directory. **On Windows, keep the parent `%LOCALAPPDATA%\xavier` directory.**
It holds the spend ledger. Older Windows versions of Xavier stored cache files
there too. You can remove those individual hash-named `.json` files separately.

Cache hits are resolved before `XAI_API_KEY` is checked, so repeat queries and `--replay`
work offline. `--raw` can read cached payloads and never writes cache entries.
`--replay <file> --raw` prints the original JSON even for incomplete responses.
Dry runs and replay skip the cache, ledger, and network.

### Other flags

| Flag | Description |
| --- | --- |
| `--model <id>` | xAI model. Default `grok-4.7`. `XAVIER_MODEL` also works. |
| `--timeout <seconds>` | Request timeout, 5–600. Default 180. |
| `--json-errors` | On failure, write one JSON error object to stderr; stdout stays empty. |
| `-v, --verbose` | Search queries, response id, cost, and timing on stderr. |
| `-h, --help` | Usage. |
| `-V, --version` | Version. |

`XAI_BASE_URL` overrides the API base, including `/v1` (default
`https://api.x.ai/v1`).

### Introspection

```sh
xavier capabilities --json
xavier schema output
```

`capabilities` returns the name, version, `schema_version`, commands, flags, defaults,
limits, output formats, environment variables, exit codes, and every stable error code
with its retry policy. `schema output` returns a JSON Schema for the `--json`
`SearchResult` object.

### Errors

Failures use stable codes. With `--json-errors`, exactly one JSON object is written to
stderr and stdout stays empty:

```json
{"error":{"code":"rate_limited","message":"xAI API error 429: slow down","hint":"Rate limited; wait and retry.","retryable":true,"http_status":429}}
```

`hint` and `http_status` are omitted when they do not apply.

| Code | Exit | Retryable | Meaning |
| --- | --- | --- | --- |
| `usage` | 2 | no | Bad flag, conflicting option, or invalid value. |
| `missing_api_key` | 2 | no | `XAI_API_KEY` is missing or empty. |
| `auth` | 1 | no | The API rejected the key (HTTP 401). |
| `forbidden` | 1 | no | The key lacks access to the model or X Search (HTTP 403). |
| `not_found` | 1 | no | The model or endpoint does not exist (HTTP 404). |
| `rate_limited` | 1 | yes | The API rate limited the request (HTTP 429). |
| `server` | 1 | yes | The API failed internally (HTTP 5xx or a failed response). |
| `timeout` | 1 | yes | The request exceeded `--timeout`, including while reading the body. |
| `network` | 1 | yes | xAI could not be reached. |
| `invalid_response` | 1 | no | The response was malformed or unparseable. |
| `incomplete` | 1 | yes | The model stopped before finishing; raise `--max-turns` or retry. |
| `placeholder` | 1 | yes | The model returned a placeholder instead of results. |
| `budget_exceeded` | 4 | no | Projected spend exceeds the budget or a cost in the window is unknown. |
| `ledger` | 1 | no | Ledger access failed. Reconcile any unrecorded charge before retrying. |
| `empty` | 2 | no | No query was provided. |

Retry only when `retryable` is `true`, and back off between attempts. For `auth`,
`forbidden`, `usage`, and `missing_api_key`, fix the request or configuration instead.
Use `hint` for the suggested remediation.

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success, including zero matches. |
| 1 | API, network, response, ledger, or output error. |
| 2 | Usage or configuration error (bad flag, missing key, empty query). |
| 4 | Budget refused because spend would exceed the limit or a charge is unknown. |

## Architecture

- `src/cli.rs` — replay, cache lookup, budget preflight, request, accounting, cache fill, and output.
- `src/cache.rs` — SHA-256 cache keys, directory resolution, atomic load/store, replay parsing.
- `src/ledger.rs` — JSONL appends, streaming spend aggregation and stats.
- `src/budget.rs`, `src/storage.rs` — budget reservations, private files and process locks.
- `src/xai.rs` — request construction, xAI HTTP, response normalization and citations.
- `src/output.rs` — Markdown, JSON, JSONL, and stats rendering.
- `src/args.rs` — flags, `CacheMode`, `LedgerMode`, `stats` parsing, option validation.
- `src/dates.rs` — date and duration parsing.
- `src/cost.rs`, `src/errors.rs`, `src/types.rs` — cost estimates, errors, shared types.
- `src/capabilities.rs` — stable error catalog, exit codes, and output schema for agents.
