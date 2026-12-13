# Spend ledger, budget guard, and stats

The ledger records searches locally so scripts and people can inspect spend
and limit what a group of concurrent Xavier processes can commit to.

## Recording usage

- By default Xavier appends one JSONL row for each successful search or cache
  hit. It also records rejected API and structured responses that include usage.
  A failed attempt carries `"failed":true`. Older rows remain readable.
- Each row contains `ts`, `cost_usd`, `cost_source`, `posts_fetched`, `model`,
  `query_hash`, and `cached`. Only `--ledger-query` adds query text.
- The ledger is `ledger.jsonl` in the platform data directory. Override the
  directory with `--ledger-dir` or `XAVIER_LEDGER_DIR`. Use `--ledger off` to
  skip accounting when no budget is active.
- Xavier writes usage before output, including for `--raw`. Replay and dry runs
  never touch the ledger. A cache hit costs zero.
- A writer takes an OS file lock on `ledger.jsonl.lock` and checks the final
  byte of the ledger. It inserts a missing newline before appending. Readers
  skip malformed lines. A valid last line without a newline still counts.

## Budget semantics

Before a budgeted request Xavier takes the writer lock, checks that the ledger
can be opened for appending, and sums recorded spend in the selected window
(default 30 days). It adds estimates from active requests sharing the same
ledger and the new estimate. The estimate uses the post price, `--limit`, and
`--budget-multiplier`. The process exits with code 4 if the total would exceed
`--budget-usd` or an in-window charge is unknown.

Each reservation uses a private file in `ledger.reservations`. A shared file
lock marks it as active. Xavier releases the ledger lock during the HTTP
request. To settle, it appends the charge and releases the reservation under
the writer lock. After a process exits, the next check removes abandoned
reservation files. If the process exited before receiving usage, the provider
may still have charged for the request.

The limit is soft. Fetched posts can exceed `--limit`. Undisclosed costs are
estimated when pricing and usage counters are available. Otherwise the cost
is null. A successful request warns if the actual spend exceeds the budget
or its cost is unknown. A ledger failure under a budget returns the
non-retryable `ledger` error. The same applies if a rejected request reports
usage that cannot be recorded. Without a budget, successful searches warn if
recording fails. Unbudgeted requests do not reserve funds.

## Statistics

`xavier stats [--since 30d] [--json]` streams the file and reports successful
`runs`, `failed_attempts`, cache hits, unknown costs, spend, and fetched posts.
Spend and fetched-post totals include failed attempts. Day and model groups
use the same accounting rules. Memory use depends on the longest line and
the number of distinct UTC dates and models.

The ledger is local. It does not coordinate across machines or API keys, stop
a paid request already in progress, or rotate historical entries.
