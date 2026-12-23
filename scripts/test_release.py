"""Offline release and Homebrew checks. No credentials, uploads or tag writes."""

import base64
import io
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import archives
import homebrew
import release

VERSION = "2.3.4"
TAG = f"v{VERSION}"
COMMIT = "a" * 40
CHECKSUM = "b" * 64


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enter(patch.dict(os.environ, GITHUB_SHA=COMMIT, CARGO_REGISTRY_TOKEN="test"))
        self.enter(patch.object(archives, "DIST", Path(tmp.name)))
        self.run_command = self.enter(patch("subprocess.run"))
        self.api = self.enter(patch("release.api"))
        self.index = self.enter(patch("release.urlopen"))
        self.entry = {"name": "xavier-cli", "vers": VERSION, "cksum": CHECKSUM, "yanked": False}
        self.index.side_effect = lambda *a, **kw: io.BytesIO(json.dumps(self.entry).encode())
        for target in archives.TARGETS:
            path = archives.DIST / archives.filename(VERSION, target)
            path.write_bytes(target.encode())
            path.with_name(path.name + ".sha256").write_text(archives.sha256(path))

    def enter(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def draft(self):
        self.enter(patch("release.resolve_notes", return_value="- Notes"))
        paths = archives.verify(VERSION, collect=True)
        assets = [
            {"name": p.name, "state": "uploaded", "digest": "sha256:" + archives.sha256(p)}
            for p in paths
        ]
        return {
            "id": 123,
            "tag_name": TAG,
            "target_commitish": COMMIT,
            "body": "- Notes",
            "draft": True,
            "prerelease": False,
            "assets": assets,
        }

    def test_non_stable_version(self):
        with patch(
            "subprocess.check_output",
            return_value=b'{"packages":[{"name":"xavier-cli","version":"2.0.0-rc.1"}]}',
        ):
            with self.assertRaisesRegex(ValueError, "stable"):
                archives.version()

    def test_live_dispatch_requires_upstream_master(self):
        for repo, ref in (("fork/xavier", "refs/heads/master"), (release.REPO, "refs/tags/v2.3.4")):
            with (
                patch.dict(os.environ, LIVE="true", GITHUB_REF=ref, GITHUB_REPOSITORY=repo),
                patch("release.version", return_value=VERSION),
                self.assertRaisesRegex(ValueError, "master"),
            ):
                release.plan()

    def test_notes_validation_and_generated_fallback(self):
        notes_file = archives.DIST / "notes.md"
        with patch("release.notes_path", return_value=notes_file):
            self.assertIn("Add reviewed", release.notes(TAG, required=False))
            self.api.return_value = {"body": "## What's Changed\n* Fix"}
            with patch("release.previous_stable_tag", return_value="v1.0.0"):
                self.assertEqual(release.resolve_notes(TAG, COMMIT), "## What's Changed\n* Fix")
                self.assertIn("previous_tag_name=v1.0.0", self.api.call_args.args)
            for contents in ("", "# Heading\n- ..."):
                notes_file.write_text(contents)
                with self.assertRaisesRegex(ValueError, "reviewed"):
                    release.resolve_notes(TAG, COMMIT)
            notes_file.write_text("- Improved help\n")
            self.assertEqual(release.resolve_notes(TAG, COMMIT), "- Improved help")

    def test_corrupt_archive(self):
        next(archives.DIST.glob("*.zip")).write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "Checksum"):
            archives.verify(VERSION, collect=True)

    def test_missing_extra_and_changed_manifest(self):
        *files, manifest = archives.verify(VERSION, collect=True)
        manifest.write_text("invalid")
        with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
            archives.verify(VERSION)
        (archives.DIST / "extra").touch()
        with self.assertRaisesRegex(ValueError, "exactly five"):
            archives.verify(VERSION)
        (archives.DIST / "extra").unlink()
        files[0].unlink()
        with self.assertRaisesRegex(ValueError, "exactly five"):
            archives.verify(VERSION)

    def test_missing_token(self):
        del os.environ["CARGO_REGISTRY_TOKEN"]
        with self.assertRaisesRegex(ValueError, "TOKEN"):
            release.publish_crate(VERSION, CHECKSUM)
        self.run_command.assert_not_called()

    def test_conflicting_crate_or_index_error_fails_closed(self):
        for change in ({"cksum": "different"}, {"yanked": True}, {"name": "other"}):
            with patch.dict(self.entry, change), self.assertRaises(ValueError):
                release.publish_crate(VERSION, CHECKSUM)
        self.index.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            release.publish_crate(VERSION, CHECKSUM)
        self.run_command.assert_not_called()

    def test_registry_must_confirm_upload(self):
        self.entry.update(vers="1.0.0")
        with patch("time.sleep"), self.assertRaisesRegex(RuntimeError, "not visible"):
            release.publish_crate(VERSION, CHECKSUM)
        self.run_command.assert_called_once()

    def test_existing_tag_must_match(self):
        self.api.return_value = [
            {"ref": f"refs/tags/{TAG}", "object": {"type": "commit", "sha": "other"}}
        ]
        with self.assertRaisesRegex(ValueError, "does not point"):
            release.check_tag(TAG, COMMIT)

    def test_never_replace_release_or_conflicting_draft(self):
        draft = self.draft()
        for change in (
            {"draft": False},
            {"target_commitish": "other"},
            {"body": "changed"},
            {"assets": [dict(draft["assets"][0], digest="sha256:wrong")]},
        ):
            self.api.side_effect = [[], [[dict(draft, **change)]]]
            with self.assertRaises(ValueError):
                release.github(VERSION, CHECKSUM, publish=False)
        self.run_command.assert_not_called()

    def test_new_release_stages_all_files_at_the_tested_commit(self):
        draft = self.draft()
        self.entry.update(vers="0.1.0")
        self.api.side_effect = [[], [[]], dict(draft, assets=[]), draft]
        release.github(VERSION, CHECKSUM, publish=False)
        create = self.api.call_args_list[2].args
        self.assertIn(f"target_commitish={COMMIT}", create)
        self.assertIn("draft=true", create)
        upload = self.run_command.call_args.args[0]
        self.assertEqual(set(upload[4:-2]), set(archives.DIST.iterdir()))
        self.assertNotIn("--clobber", upload)

    def test_stage_uploads_only_missing_files_and_checks_result(self):
        draft = self.draft()
        partial = dict(draft, assets=draft["assets"][:-1])
        self.api.side_effect = [[], [[partial]], partial]
        with self.assertRaisesRegex(ValueError, "Missing assets"):
            release.github(VERSION, CHECKSUM, publish=False)
        self.run_command.assert_called_once_with(
            ["gh", "release", "upload", TAG, archives.DIST / "SHA256SUMS", "--repo", release.REPO],
            check=True,
        )

    def test_no_public_release_before_verified_crate(self):
        draft = self.draft()
        self.entry.update(vers="1.0.0")
        self.api.side_effect = [[], [[draft]]]
        with self.assertRaisesRegex(ValueError, "before crate"):
            release.github(VERSION, CHECKSUM, publish=True)
        self.assertEqual(self.api.call_count, 2)

    def test_retry_after_crate_published_and_github_failed(self):
        draft = self.draft()
        ref = {"ref": f"refs/tags/{TAG}", "object": {"type": "commit", "sha": COMMIT}}
        self.api.side_effect = [
            [],
            [[draft]],
            TimeoutError,
            [],
            [[draft]],
            [],
            [[draft]],
            dict(draft, draft=False),
            [ref],
        ]
        with self.assertRaises(TimeoutError):
            release.github(VERSION, CHECKSUM, publish=True)
        release.github(VERSION, CHECKSUM, publish=False)
        release.publish_crate(VERSION, CHECKSUM)
        release.github(VERSION, CHECKSUM, publish=True)
        self.run_command.assert_not_called()
        self.assertIn("draft=false", self.api.call_args_list[-2].args)


class HomebrewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dist = Path(tmp.name)
        patcher = patch.object(archives, "DIST", self.dist)
        self.addCleanup(patcher.stop)
        patcher.start()
        for target in archives.TARGETS:
            path = self.dist / archives.filename(VERSION, target)
            path.write_bytes(target.encode())
            path.with_name(path.name + ".sha256").write_text(archives.sha256(path))
        archives.verify(VERSION, collect=True)

    def test_formula_renders_and_passes_ruby_syntax_check(self):
        formula = homebrew.verified_formula(TAG, self.dist)
        self.assertIn(f'version "{VERSION}"', formula)
        for target in archives.TARGETS:
            if "windows" not in target:
                self.assertIn(archives.filename(VERSION, target), formula)
        if shutil.which("ruby"):
            proc = subprocess.run(["ruby", "-c"], input=formula, text=True, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_formula_rejects_tampered_checksums(self):
        (self.dist / "SHA256SUMS").write_text("bad\n")
        with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
            homebrew.verified_formula(TAG, self.dist)

    def test_tap_requires_token(self):
        with self.assertRaisesRegex(ValueError, "HOMEBREW_TAP_TOKEN"):
            homebrew.Tap("")

    def test_tap_creates_initial_formula_pr(self):
        formula = homebrew.verified_formula(TAG, self.dist)
        tap = homebrew.Tap("secret")
        with patch.object(
            tap,
            "api",
            side_effect=[
                {"object": {"sha": COMMIT}},
                None,
                [],
                {},
                {},
                [],
                {"html_url": "https://github.com/zeromask1337/homebrew-tap/pull/2"},
            ],
        ) as api:
            url = tap.propose(TAG, formula)
        self.assertEqual(url, "https://github.com/zeromask1337/homebrew-tap/pull/2")
        put_call = api.call_args_list[4]
        self.assertEqual(put_call.args[1], "PUT")
        self.assertNotIn("sha", put_call.args[2])

    def test_tap_refuses_downgrade(self):
        formula = homebrew.verified_formula(TAG, self.dist)
        newer = formula.replace(VERSION, "9.9.9")
        tap = homebrew.Tap("secret")
        with patch.object(
            tap,
            "api",
            side_effect=[
                {"object": {"sha": COMMIT}},
                {"sha": "oldsha", "content": base64.b64encode(newer.encode()).decode()},
            ],
        ):
            with self.assertRaisesRegex(ValueError, "newer tap version"):
                tap.propose(TAG, formula)
