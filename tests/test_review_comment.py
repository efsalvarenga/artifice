"""Hermetic unit tests for scripts/review_comment.py (no network calls)."""

from __future__ import annotations

from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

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

    def _make_fake_scripts(self, executable: bool = True) -> tuple[Path, Path]:
        fake_scripts = self.root / "scripts"
        fake_scripts.mkdir(exist_ok=True)
        gh_bot = fake_scripts / "gh-bot"
        gh_bot.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        os.chmod(gh_bot, 0o755 if executable else 0o644)
        return fake_scripts, gh_bot

    def test_sanitise_text_boundaries_env_and_encoded_paths(self):
        custom_env = {"HOME": "/custom/al/"}
        raw = (
            "a /custom/al/work b /custom/alice/keep c /custom/al:12 "
            "/home/alice/repo /Users/bob/proj %2Fhome%2Falice%2Frepo %2FUsers%2Fbob%2Fproj "
            "FILE:///tmp/x file://localhost/tmp/y [chat](conversation://abc-123) done"
        )
        cleaned = rc.sanitise_text(raw, env=custom_env)
        self.assertIn("a ~/work", cleaned)
        self.assertIn("b /custom/alice/keep", cleaned)
        self.assertIn("c ~:12", cleaned)
        self.assertNotIn("/home/alice", cleaned)
        self.assertNotIn("/Users/bob", cleaned)
        self.assertNotIn("%2Fhome%2Falice", cleaned)
        self.assertNotIn("%2FUsers%2Fbob", cleaned)
        self.assertNotIn("FILE://", cleaned)
        self.assertNotIn("file://", cleaned)
        self.assertIn("[chat]([conversation])", cleaned)

    def test_resolve_gh_cli_matches_github_app_auth_and_fails_closed(self):
        fake_scripts, gh_bot = self._make_fake_scripts(executable=True)

        # Unconfigured fails closed by default; explicit opt-in allows plain gh.
        with self.assertRaises(RuntimeError):
            rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env)
        self.assertEqual(
            rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env, allow_human_gh=True),
            ["gh"],
        )

        # Default ~/.config/artifice/github-apps/default.json
        default_dir = self.home / ".config" / "artifice" / "github-apps"
        default_dir.mkdir(parents=True)
        (default_dir / "default.json").write_text('{"app_slug": "artifice-agent"}', encoding="utf-8")
        self.assertTrue(rc.bot_profile_configured(self.env))
        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env), [str(gh_bot)])

        # Missing or non-executable gh-bot fails closed even with a valid profile.
        os.chmod(gh_bot, 0o644)
        with self.assertRaises(RuntimeError):
            rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env)
        os.chmod(gh_bot, 0o755)
        gh_bot.unlink()
        with self.assertRaises(RuntimeError):
            rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env)
        gh_bot.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        os.chmod(gh_bot, 0o755)

        # Explicit ARTIFICE_GH_APP_CONFIG missing fails closed even with allow_human_gh=True.
        missing_env = dict(self.env, ARTIFICE_GH_APP_CONFIG=str(self.root / "missing.json"))
        with self.assertRaises(RuntimeError):
            rc.resolve_gh_cli(script_dir=fake_scripts, env=missing_env, allow_human_gh=True)

        # ARTIFICE_GH_APP_CONFIG with surrounding whitespace and ~/ expansion works.
        alt_cfg = self.home / "alt.json"
        alt_cfg.write_text('{"app_slug": "alt-bot"}', encoding="utf-8")
        tilde_env = dict(self.env, ARTIFICE_GH_APP_CONFIG="  ~/alt.json  ")
        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=tilde_env), [str(gh_bot)])

        # ARTIFICE_GH_APP_CONFIG_DIR uses <dir>/github-apps/<profile>.json (NOT flat <dir>/<profile>.json).
        custom_dir = self.root / "profiles"
        (custom_dir / "github-apps").mkdir(parents=True)
        (custom_dir / "flat.json").write_text("{}", encoding="utf-8")
        flat_env = dict(self.env, ARTIFICE_GH_APP_CONFIG_DIR=str(custom_dir), ARTIFICE_GH_APP_PROFILE="flat")
        self.assertFalse(rc.bot_profile_configured(flat_env))
        with self.assertRaises(RuntimeError):
            rc.resolve_gh_cli(script_dir=fake_scripts, env=flat_env)

        (custom_dir / "github-apps" / "ci.json").write_text("{}", encoding="utf-8")
        custom_env = dict(self.env, ARTIFICE_GH_APP_CONFIG_DIR=str(custom_dir), ARTIFICE_GH_APP_PROFILE="ci")
        self.assertTrue(rc.bot_profile_configured(custom_env))
        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=custom_env), [str(gh_bot)])

        # XDG_CONFIG_HOME fallback uses <xdg>/artifice/github-apps/<profile>.json.
        xdg_cfg = self.root / "xdg-cfg"
        (xdg_cfg / "artifice" / "github-apps").mkdir(parents=True)
        (xdg_cfg / "artifice" / "github-apps" / "xdgprof.json").write_text("{}", encoding="utf-8")
        xdg_env = dict(self.env, XDG_CONFIG_HOME=str(xdg_cfg), ARTIFICE_GH_APP_PROFILE="xdgprof")
        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=xdg_env), [str(gh_bot)])

        # Invalid profile name raises RuntimeError.
        bad_env = dict(self.env, ARTIFICE_GH_APP_PROFILE="../bad")
        with self.assertRaises(RuntimeError):
            rc.resolve_gh_cli(script_dir=fake_scripts, env=bad_env)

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
            body="Café verdict at /home/alice/secret.py and file:///x",
            repo="o/r",
            repo_dir=str(self.repo),
            allow_human_gh=True,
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
        self.assertIn("Café", body)
        self.assertNotIn("/home/alice", body)
        self.assertNotIn("file://", body)

        self.assertFalse((self.repo / ".artifice-review-log.jsonl").exists())
        log_path = Path(summary["log_path"])
        self.assertTrue(log_path.is_file())
        self.assertIn(str(self.cache), str(log_path))
        self.assertEqual(stat.S_IMODE(log_path.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(log_path.stat().st_mode), 0o600)
        entry = json.loads(log_path.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(entry["trace_id"], "pr-7-deadbeef")
        self.assertEqual(entry["returned_id"], "101")

    def test_post_patches_existing_anchored_bot_comment_and_multipage_json(self):
        fake_scripts, _ = self._make_fake_scripts(executable=True)
        cfg_dir = self.home / ".config" / "artifice" / "github-apps"
        cfg_dir.mkdir(parents=True)
        (cfg_dir / "default.json").write_text('{"app_slug": "artifice-agent"}', encoding="utf-8")
        (self.repo / ".gitignore").write_text(".artifice-review-log.jsonl\n", encoding="utf-8")
        calls = []

        def fake_runner(argv, input_text=None, env=None):
            calls.append((argv, input_text))
            if "--paginate" in argv:
                page1 = json.dumps([
                    {"id": 11, "body": "Quoted <!-- artifice-review:pr-8-cafebabe -->", "user": {"login": "artifice-agent[bot]"}},
                    {"id": 12, "body": "<!-- artifice-review:pr-8-cafebabe -->\nspoof", "user": {"login": "other-user"}},
                ])
                page2 = json.dumps([
                    {"id": 99, "body": "<!-- artifice-review:pr-8-cafebabe -->\nold", "user": {"login": "artifice-agent[bot]"}},
                ])
                return subprocess.CompletedProcess(argv, 0, stdout=f"{page1}\n{page2}\n", stderr="")
            return subprocess.CompletedProcess(
                argv, 0, stdout=json.dumps({"id": 99, "html_url": "https://github.com/o/r/pull/8#issuecomment-99"}), stderr="",
            )

        code, summary = rc.post_review_comment(
            pr_number=8,
            trace_id="pr-8-cafebabe",
            body="Updated verdict",
            repo="o/r",
            repo_dir=str(self.repo),
            script_dir=fake_scripts,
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

    def test_lookup_rejects_empty_non_json_non_list_and_non_numeric_id(self):
        for bad_stdout in ("", "not json", '{"id": 1}', '[{"id": "abc", "body": "<!-- artifice-review:pr-1-a -->"}]'):
            def bad_runner(argv, input_text=None, env=None, stdout=bad_stdout):
                return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")

            with self.assertRaises(RuntimeError):
                rc.find_existing_comment_id(["gh"], "o/r", 1, "pr-1-a", runner=bad_runner, env=self.env)

    def test_retry_classifies_transient_fails_fast_on_404_and_switches_post_to_patch(self):
        # Permanent 404 fails fast with zero sleeps.
        perm_attempts = []
        perm_sleeps = []

        def fail_404(argv, input_text=None, env=None):
            perm_attempts.append(argv)
            if "--paginate" in argv:
                return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="HTTP 404 Not Found")

        code, summary = rc.post_review_comment(
            pr_number=9, trace_id="pr-9-404test1", body="v", repo="o/r",
            repo_dir=str(self.repo), allow_human_gh=True,
            runner=fail_404, sleep_fn=perm_sleeps.append, env=self.env,
        )
        self.assertEqual(code, 1)
        self.assertEqual(len(perm_attempts), 2)
        self.assertEqual(perm_sleeps, [])
        self.assertIn("404", summary["error"])

        # Transient rate limit retries bounded to 2 and switches POST to PATCH if marker appeared.
        calls = []
        sleeps = []
        paginate_calls = 0

        def transient_then_present(argv, input_text=None, env=None):
            nonlocal paginate_calls
            calls.append(argv)
            if "--paginate" in argv:
                paginate_calls += 1
                if paginate_calls == 1:
                    return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")
                found = json.dumps([{"id": 77, "body": "<!-- artifice-review:pr-9-11111111 -->\ncreated"}])
                return subprocess.CompletedProcess(argv, 0, stdout=found, stderr="")
            if "POST" in argv:
                return subprocess.CompletedProcess(argv, 1, stdout="", stderr="rate limit at /home/alice/cfg")
            return subprocess.CompletedProcess(
                argv, 0, stdout=json.dumps({"id": 77, "html_url": "https://github.com/o/r/pull/9#issuecomment-77"}), stderr="",
            )

        code, summary = rc.post_review_comment(
            pr_number=9, trace_id="pr-9-11111111", body="v", repo="o/r",
            repo_dir=str(self.repo), allow_human_gh=True,
            runner=transient_then_present, sleep_fn=sleeps.append, env=self.env,
        )
        self.assertEqual(code, 0)
        self.assertEqual(summary["action"], "updated")
        self.assertEqual(summary["returned_id"], "77")
        self.assertEqual(len(sleeps), 1)
        self.assertIn("PATCH", calls[-1])

    def test_lookup_failure_appends_sanitised_log_and_repo_dir_passed_as_cwd(self):
        seen_cwd = []

        def failing_lookup(argv, input_text=None, env=None, cwd=None):
            if "view" in argv:
                seen_cwd.append(cwd)
                return subprocess.CompletedProcess(argv, 0, stdout="o/r\n", stderr="")
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="boom at /home/alice/token")

        with self.assertRaises(RuntimeError) as ctx:
            rc.post_review_comment(
                pr_number=4, trace_id="pr-4-lookup01", body="v", repo=None,
                repo_dir=str(self.repo), allow_human_gh=True,
                runner=failing_lookup, sleep_fn=lambda *_: None, env=self.env,
            )
        self.assertEqual(seen_cwd, [str(self.repo)])
        self.assertNotIn("/home/alice", str(ctx.exception))
        cache_log = rc._cache_log_path(self.env)
        entry = json.loads(cache_log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(entry["exit_code"], 1)
        self.assertNotIn("/home/alice", entry["error"])

    def test_cache_log_rejects_symlink_and_relative_xdg_and_strips_git_env(self):
        # Relative / blank XDG_CACHE_HOME falls back to $HOME/.cache.
        self.assertEqual(
            rc._cache_log_path({"HOME": str(self.home), "XDG_CACHE_HOME": "relative/path"}),
            self.home / ".cache" / "artifice" / "review-comment" / "artifice-review-log.jsonl",
        )
        self.assertEqual(
            rc._cache_log_path({"HOME": str(self.home), "XDG_CACHE_HOME": "   "}),
            self.home / ".cache" / "artifice" / "review-comment" / "artifice-review-log.jsonl",
        )

        # Symlinked cache directory is rejected via O_NOFOLLOW.
        real_dir = self.root / "real"
        real_dir.mkdir()
        (self.cache / "artifice").symlink_to(real_dir)
        with self.assertRaises(OSError):
            rc.append_log(str(self.repo), {"trace_id": "t"}, env=self.env)
        (self.cache / "artifice").unlink()

        # _is_gitignored strips caller GIT_* variables.
        poisoned_env = dict(self.env, GIT_DIR=str(self.root / "nonexistent-git"))
        (self.repo / ".gitignore").write_text(".artifice-review-log.jsonl\n", encoding="utf-8")
        self.assertTrue(rc._is_gitignored(str(self.repo), ".artifice-review-log.jsonl", env=poisoned_env))

        # Post-write OSError preserves rc == 0 and attaches sanitised log_warning.
        def ok_runner(argv, input_text=None, env=None):
            if "--paginate" in argv:
                return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")
            return subprocess.CompletedProcess(argv, 0, stdout='{"id": 5, "html_url": "https://github.com/o/r/pull/5#issuecomment-5"}', stderr="")

        stderr_buf = io.StringIO()
        with mock.patch.object(rc, "append_log", side_effect=OSError("disk full at /home/alice/x")), redirect_stderr(stderr_buf):
            code, summary = rc.post_review_comment(
                pr_number=5, trace_id="pr-5-logfail1", body="ok", repo="o/r",
                repo_dir=str(self.repo), allow_human_gh=True,
                runner=ok_runner, sleep_fn=lambda *_: None, env=self.env,
            )
        self.assertEqual(code, 0)
        self.assertNotIn("/home/alice", summary["log_warning"])
        self.assertNotIn("/home/alice", stderr_buf.getvalue())

    def test_validation_edges_and_cli_smoke(self):
        for bad_trace in ("bad id!", "pr-1-ok\n", ""):
            with self.assertRaises(ValueError):
                rc.post_review_comment(pr_number=1, trace_id=bad_trace, body="x", repo="o/r", allow_human_gh=True, env=self.env)
        for bad_repo in ("../foo", "foo/..", "./foo", "no-slash"):
            with self.assertRaises(ValueError):
                rc.post_review_comment(pr_number=1, trace_id="pr-1-ok", body="x", repo=bad_repo, allow_human_gh=True, env=self.env)
        with self.assertRaises(ValueError):
            rc.post_review_comment(pr_number=0, trace_id="pr-1-ok", body="x", repo="o/r", allow_human_gh=True, env=self.env)

        help_res = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, env=self.env)
        self.assertEqual(help_res.returncode, 0)
        self.assertIn("--repo-dir", help_res.stdout)
        self.assertIn("--allow-human-gh", help_res.stdout)
        self.assertNotIn("--sanitise-only", help_res.stdout)

        missing_file = self.home / "nope.md"
        miss_res = subprocess.run(
            [sys.executable, str(SCRIPT), "--pr", "1", "--trace-id", "pr-1-ok", "--body-file", str(missing_file)],
            capture_output=True, text=True, env=self.env,
        )
        self.assertEqual(miss_res.returncode, 1)
        self.assertNotIn(str(self.home), miss_res.stderr)

        body_file = self.root / "body.md"
        body_file.write_text("hi\n", encoding="utf-8")
        bad_cli = subprocess.run(
            [sys.executable, str(SCRIPT), "--pr", "1", "--trace-id", "pr-1-bad!", "--body-file", str(body_file)],
            capture_output=True, text=True, env=self.env,
        )
        self.assertEqual(bad_cli.returncode, 2)


if __name__ == "__main__":
    unittest.main()
