"""Hermetic unit tests for scripts/review_comment.py (no network calls)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "review_comment.py"
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import review_comment as rc  # noqa: E402


class ReviewCommentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        self.cache = self.root / "cache"
        self.repo = self.root / "repo"
        self.home.mkdir()
        self.cache.mkdir()
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True, capture_output=True)
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "XDG_CACHE_HOME": str(self.cache)}

    def test_sanitise_text_redacts_paths_and_links(self):
        host_home = os.path.expanduser("~")
        raw = (
            f"path {host_home}/work /home/alice/repo /Users/bob/proj "
            "file:///tmp/x file://localhost/tmp/y conversation://abc-123 done"
        )
        cleaned = rc.sanitise_text(raw)
        self.assertNotIn(host_home, cleaned)
        self.assertNotIn("/home/alice", cleaned)
        self.assertNotIn("/Users/bob", cleaned)
        self.assertNotIn("file://", cleaned)
        self.assertNotIn("conversation://abc-123", cleaned)
        self.assertIn("~/work", cleaned)
        self.assertIn("[conversation]", cleaned)

    def test_resolve_gh_cli_prefers_gh_bot_when_profile_configured(self):
        fake_scripts = self.root / "scripts"
        fake_scripts.mkdir()
        gh_bot = fake_scripts / "gh-bot"
        gh_bot.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        os.chmod(gh_bot, 0o755)

        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env), ["gh"])

        # Default ~/.config/artifice/github-apps/default.json
        default_dir = self.home / ".config" / "artifice" / "github-apps"
        default_dir.mkdir(parents=True)
        (default_dir / "default.json").write_text("{}", encoding="utf-8")
        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env), [str(gh_bot)])

        # Explicit ARTIFICE_GH_APP_CONFIG pointing at a missing file falls back to gh.
        missing_env = dict(self.env, ARTIFICE_GH_APP_CONFIG=str(self.root / "missing.json"))
        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=missing_env), ["gh"])

        # ARTIFICE_GH_APP_CONFIG_DIR + ARTIFICE_GH_APP_PROFILE override.
        custom_dir = self.root / "profiles"
        custom_dir.mkdir()
        (custom_dir / "ci.json").write_text("{}", encoding="utf-8")
        custom_env = dict(self.env, ARTIFICE_GH_APP_CONFIG_DIR=str(custom_dir), ARTIFICE_GH_APP_PROFILE="ci")
        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=custom_env), [str(gh_bot)])

    def test_post_creates_new_comment_and_uses_cache_log_when_unignored(self):
        calls = []

        def fake_runner(argv, input_text=None, env=None):
            calls.append((argv, input_text))
            if "--paginate" in argv:
                return subprocess.CompletedProcess(argv, 0, stdout="[]\n", stderr="")
            return subprocess.CompletedProcess(
                argv, 0, stdout=json.dumps({"id": 101, "html_url": "https://github.com/o/r/pull/7#issuecomment-101"}), stderr="",
            )

        code, summary = rc.post_review_comment(
            pr_number=7,
            trace_id="pr-7-deadbeef",
            body="See /home/alice/secret.py and file:///x",
            repo="o/r",
            git_dir=str(self.repo),
            runner=fake_runner,
            sleep_fn=lambda *_: None,
            env=self.env,
        )
        self.assertEqual(code, 0)
        self.assertEqual(summary["action"], "created")
        self.assertEqual(summary["returned_id"], "101")
        post_argv, post_input = calls[1]
        self.assertIn("POST", post_argv)
        self.assertIn("--input", post_argv)
        body = json.loads(post_input)["body"]
        self.assertTrue(body.startswith("<!-- artifice-review:pr-7-deadbeef -->"))
        self.assertNotIn("/home/alice", body)
        self.assertNotIn("file://", body)

        # Log fell back to XDG cache because .artifice-review-log.jsonl is not gitignored.
        self.assertFalse((self.repo / ".artifice-review-log.jsonl").exists())
        log_path = Path(summary["log_path"])
        self.assertTrue(log_path.is_file())
        self.assertIn(str(self.cache), str(log_path))
        entry = json.loads(log_path.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(entry["trace_id"], "pr-7-deadbeef")
        self.assertEqual(entry["returned_id"], "101")

    def test_post_patches_existing_marker_and_writes_ignored_repo_log(self):
        (self.repo / ".gitignore").write_text(".artifice-review-log.jsonl\n", encoding="utf-8")
        calls = []

        def fake_runner(argv, input_text=None, env=None):
            calls.append((argv, input_text))
            if "--paginate" in argv:
                existing = json.dumps([
                    {"id": 55, "body": "unrelated"},
                    {"id": 99, "body": "<!-- artifice-review:pr-8-cafebabe -->\nold"},
                ])
                return subprocess.CompletedProcess(argv, 0, stdout=existing, stderr="")
            return subprocess.CompletedProcess(
                argv, 0, stdout=json.dumps({"id": 99, "html_url": "https://github.com/o/r/pull/8#issuecomment-99"}), stderr="",
            )

        code, summary = rc.post_review_comment(
            pr_number=8,
            trace_id="pr-8-cafebabe",
            body="Updated verdict",
            repo="o/r",
            git_dir=str(self.repo),
            runner=fake_runner,
            sleep_fn=lambda *_: None,
            env=self.env,
        )
        self.assertEqual(code, 0)
        self.assertEqual(summary["action"], "updated")
        self.assertEqual(summary["returned_id"], "99")
        patch_argv, _ = calls[1]
        self.assertIn("PATCH", patch_argv)
        self.assertIn("repos/o/r/issues/comments/99", patch_argv)
        self.assertEqual(Path(summary["log_path"]), self.repo / ".artifice-review-log.jsonl")
        self.assertTrue((self.repo / ".artifice-review-log.jsonl").is_file())

    def test_retry_bounded_to_two_retries_and_sanitises_stderr(self):
        attempts = []
        sleeps = []

        def always_fail(argv, input_text=None, env=None):
            attempts.append(argv)
            if "--paginate" in argv:
                return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="rate limit at /home/alice/cfg")

        code, summary = rc.post_review_comment(
            pr_number=9,
            trace_id="pr-9-11111111",
            body="verdict",
            repo="o/r",
            git_dir=str(self.repo),
            runner=always_fail,
            sleep_fn=sleeps.append,
            env=self.env,
        )
        self.assertEqual(code, 1)
        self.assertEqual(summary["action"], "failed")
        # 1 lookup + 3 POST attempts (initial + 2 retries)
        self.assertEqual(len(attempts), 4)
        self.assertEqual(len(sleeps), 2)
        self.assertNotIn("/home/alice", summary["error"])

    def test_cli_sanitise_only_smoke(self):
        body_file = self.root / "body.md"
        body_file.write_text("Check /Users/alice/repo file:///x\n", encoding="utf-8")
        res = subprocess.run(
            [sys.executable, str(SCRIPT), "--body-file", str(body_file), "--sanitise-only"],
            capture_output=True, text=True, env=self.env,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("/Users/alice", res.stdout)
        self.assertNotIn("file://", res.stdout)

    def test_invalid_trace_id_rejected(self):
        with self.assertRaises(ValueError):
            rc.post_review_comment(pr_number=1, trace_id="bad id!", body="x", repo="o/r", env=self.env)


if __name__ == "__main__":
    unittest.main()
