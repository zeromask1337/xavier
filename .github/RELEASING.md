# Releasing Xavier

The version in Cargo.toml controls the crate, CLI, archives, notes and tag.
Only stable X.Y.Z versions are supported. Pushing a tag no longer starts Release.
Do not push old local tags or rerun a legacy tag-triggered workflow.

## Before the first dispatch

- Use the `release` GitHub environment for publication. Restrict it to master
  and configure any required approvals. Put a token scoped to publishing
  updates of `xavier-cli` in its `CARGO_REGISTRY_TOKEN` secret. Retire any
  wider repository secret after migration. A missing token fails publication.
- Allow the publishing job's GitHub token to write contents, including
  releases and version tags. Builds and tests use read-only permissions.
- At migration, the source is 1.1.0 and GitHub and crates.io are at 1.0.0.
  Merging the workflow does not release 1.1.0. Leave existing publications alone.

## Rehearse and publish

1. Submit the intended Cargo.toml and Cargo.lock versions and user-facing
   notes in `.github/releases/vX.Y.Z.md` for review in a PR. Include at least
   one Markdown bullet starting with `- `. Reviewers check the content.
   The workflow checks the file at the tested commit.
2. CI runs on every PR. Changes to release inputs also rehearse the crate
   and five archives. Run **Actions → Release → Run workflow** on master
   with `dry_run` checked (the default) for a full rehearsal including CI.
   Check the commit, version and notes in the summary. Download the combined
   artifact, unzip it and run `sha256sum -c SHA256SUMS` inside it.
   Rehearsals need no release secrets and create no tags or releases.
3. When ready, dispatch Release on master with `dry_run` unchecked. This
   tests the dispatch commit again, even if master moved since rehearsal.
   Only this live path can write. Live runs are serialized.
4. After all checks pass, the job compares the locked crate with the rehearsal,
   stages the five archives and SHA256SUMS in a GitHub draft, and verifies
   each uploaded SHA-256 digest. It publishes the crate without rerunning build
   scripts under the registry token. Once the crates.io index confirms the
   checksum, it checks the draft again, publishes it and verifies the tag.
   Confirm the tag points to the run SHA and both destinations show the version.

## Recover a failed run

Use **Re-run failed jobs** on the original live run while its verified bundle
is retained (14 days). This preserves the tested commit and archive bytes.
A full rebuild can produce different archives. If indexing timed out, allow
crates.io to catch up first.

- A matching draft can receive missing files. Existing assets must match.
  A non-yanked crate with the same name, version and SHA-256 (including Cargo's
  packaged Git revision) is verified and reused, including after a GitHub failure.
- If the release is already public, verify its tag, assets and crate manually.
  The workflow refuses to modify it. For an unexpected tag, conflicting draft,
  missing artifacts or mismatched checksums, stop and investigate the original
  run. Never move a tag or overwrite published files. Changes to an already
  published crate require a new version.

Run the offline failure tests locally with
`python3 -B -m unittest discover -s .github/scripts`. The archive jobs use
`--version`, `--help` and fixture replay with no X API key.
