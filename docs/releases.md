# Releasing Xavier

The version in `Cargo.toml` controls the crate, CLI, archives, notes, tag, and
Homebrew formula. Only stable `X.Y.Z` versions are supported. Pushing a tag
does not trigger releases.

## One-time setup

1. **crates.io Trusted Publishing (OIDC):** In `xavier-cli` settings on
   [crates.io](https://crates.io/crates/xavier-cli/settings), add a GitHub
   Trusted Publisher:
   - **Repository owner:** `zeromask-labs`
   - **Repository name:** `xavier`
   - **Workflow filename:** `release.yml`
   - **Environment name:** `release` (master-only)

   No long-lived `CARGO_REGISTRY_TOKEN` secret is required; `publish` mints a
   short-lived token via `rust-lang/crates-io-auth-action`.
2. **Homebrew tap (optional):** Add a fine-grained PAT (`Contents: Read and
   write`, `Pull requests: Read and write` scoped to `zeromask1337/homebrew-tap`)
   as `HOMEBREW_TAP_TOKEN` in the master-only `homebrew` GitHub environment.

## Rehearse and publish

1. In a PR, update `Cargo.toml` and `Cargo.lock` to the target `X.Y.Z`.
   Optionally add curated Markdown bullets in `.github/releases/vX.Y.Z.md` — if
   omitted, GitHub auto-generates release notes from merged PRs.
2. PR CI runs fmt, clippy, release tests, MSRV 1.88, macOS, and Windows checks.
   Changes to packaging, `Cargo.*`, or release workflows also rehearse the
   crate and all five CLI archives.
3. After squash-merging to `master`, run a full rehearsal (runs CI, locked
   crate dry-run, and all five archives with zero secrets or writes):

   ```sh
   gh workflow run release.yml --ref master
   ```

4. Publish when ready:

   ```sh
   gh workflow run release.yml --ref master -f dry_run=false
   ```

   `publish` verifies the locked `.crate` checksum against the rehearsal,
   stages all five archives + `SHA256SUMS` in a GitHub draft, publishes and
   verifies `xavier-cli` on crates.io via OIDC, exposes the GitHub Release, and
   then triggers `Homebrew` to open a PR against `zeromask1337/homebrew-tap`.

## Recovery

- **Before GitHub publication:** Use **Re-run failed jobs** on the original
  live run within 14 days so the exact verified archives are reused. Matching
  drafts and already-published identical crates are verified and reused
  idempotently.
- **Homebrew tap failure or backfill:** Run **Actions → Homebrew → Run workflow**
  on `master` with the latest stable tag (e.g., `v1.1.0`) without cutting a new
  release.

Run offline checks locally with `python3 -B -m unittest discover -s scripts`.
