"""Hermetic unit tests for scripts/review_comment.py (no network calls)."""

from __future__ import annotations

from contextlib import redirect_stderr
import errno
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

import github_app_auth as ga  # noqa: E402
import review_comment as rc  # noqa: E402

SAMPLE_BOT_CONFIG = json.dumps({
    "app_id": "12345",
    "app_slug": "artifice-agent",
    "bot_user_id": "67890",
    "installation_id": "11111",
    "private_key_path": "dummy.pem",
})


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

    def _write_default_bot_profile(self, payload: str = SAMPLE_BOT_CONFIG) -> Path:
        cfg_dir = self.home / ".config" / "artifice" / "github-apps"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        cfg_file = cfg_dir / "default.json"
        cfg_file.write_text(payload, encoding="utf-8")
        return cfg_file

    def test_sanitise_text_boundaries_env_and_encoded_paths(self):
        custom_env = {"HOME": "/custom/al/"}
        raw = (
            "a /custom/al/work b /custom/alice/keep c /custom/al:12 "
            "d /custom/al%2Fwork e %2Fcustom%2Fal%2Fwork f /CUSTOM/AL/upper "
            "/home/alice/repo /home%2Falice/repo %2Fhome/alice/repo "
            "%2Fhome%2Falice%2Frepo /Users/bob/proj %2FUsers%2Fbob%2Fproj "
            "FILE:///tmp/x file://localhost/tmp/y [chat](conversation://abc-123) done"
        )
        cleaned = rc.sanitise_text(raw, env=custom_env)
        self.assertIn("a ~/work", cleaned)
        self.assertIn("b /custom/alice/keep", cleaned)
        self.assertIn("c ~:12", cleaned)
        self.assertIn("d ~%2Fwork", cleaned)
        self.assertIn("e ~%2Fwork", cleaned)
        self.assertIn("f ~/upper", cleaned)
        self.assertIn("~%2Frepo", cleaned)
        self.assertNotIn("/home/alice", cleaned)
        self.assertNotIn("/home%2Falice", cleaned)
        self.assertNotIn("%2Fhome/alice", cleaned)
        self.assertNotIn("%2Fhome%2Falice", cleaned)
        self.assertNotIn("/Users/bob", cleaned)
        self.assertNotIn("%2FUsers%2Fbob", cleaned)
        self.assertNotIn("FILE://", cleaned)
        self.assertNotIn("file://", cleaned)
        self.assertIn("[chat]([conversation])", cleaned)

        # Leading boundary prevents matching a subpath of a different root.
        opt_cleaned = rc.sanitise_text(
            "keep /srv/opt/ci/x redact file:///opt/ci/x",
            env={"HOME": "/opt/ci"},
        )
        self.assertIn("keep /srv/opt/ci/x", opt_cleaned)
        self.assertIn("redact ~/x", opt_cleaned)

    def test_resolve_gh_cli_matches_github_app_auth_and_fails_closed(self):
        fake_scripts, gh_bot = self._make_fake_scripts(executable=True)

        # Unconfigured fails closed by default; explicit opt-in allows plain gh.
        with self.assertRaises(RuntimeError) as ctx:
            rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env)
        self.assertIn("XDG_CONFIG_HOME", str(ctx.exception))
        self.assertEqual(
            rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env, allow_human_gh=True),
            ["gh"],
        )

        # Default ~/.config/artifice/github-apps/default.json
        default_cfg = self._write_default_bot_profile()
        self.assertEqual(rc.resolve_bot_config_path(self.env), (default_cfg, False))
        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env), [str(gh_bot)])

        # Missing or non-executable gh-bot fails closed even with a valid profile and allow_human_gh=True.
        os.chmod(gh_bot, 0o644)
        with self.assertRaises(RuntimeError):
            rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env, allow_human_gh=True)
        os.chmod(gh_bot, 0o755)
        gh_bot.unlink()
        with self.assertRaises(RuntimeError):
            rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env, allow_human_gh=True)
        gh_bot.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        os.chmod(gh_bot, 0o755)

        # PermissionError on Path.is_file() fails closed with sanitised RuntimeError even with allow_human_gh=True.
        with mock.patch.object(Path, "is_file", side_effect=PermissionError(errno.EACCES, "denied")):
            with self.assertRaises(RuntimeError) as perm_ctx:
                rc.resolve_gh_cli(script_dir=fake_scripts, env=self.env, allow_human_gh=True)
        self.assertNotIn(str(self.home), str(perm_ctx.exception))

        # Explicit ARTIFICE_GH_APP_CONFIG missing fails closed even with allow_human_gh=True.
        missing_env = dict(self.env, ARTIFICE_GH_APP_CONFIG=str(self.root / "missing.json"))
        with self.assertRaises(RuntimeError):
            rc.resolve_gh_cli(script_dir=fake_scripts, env=missing_env, allow_human_gh=True)

        # ARTIFICE_GH_APP_CONFIG with surrounding whitespace and ~/ expansion matches github_app_auth.
        alt_cfg = self.home / "alt.json"
        alt_cfg.write_text(SAMPLE_BOT_CONFIG, encoding="utf-8")
        tilde_env = dict(self.env, ARTIFICE_GH_APP_CONFIG="  ~/alt.json  ")
        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=tilde_env), [str(gh_bot)])

        # ARTIFICE_GH_APP_CONFIG_DIR uses <dir>/github-apps/<profile>.json (NOT flat <dir>/<profile>.json).
        custom_dir = self.root / "profiles"
        (custom_dir / "github-apps").mkdir(parents=True)
        (custom_dir / "flat.json").write_text(SAMPLE_BOT_CONFIG, encoding="utf-8")
        flat_env = dict(self.env, ARTIFICE_GH_APP_CONFIG_DIR=str(custom_dir), ARTIFICE_GH_APP_PROFILE="flat")
        with self.assertRaises(RuntimeError):
            rc.resolve_gh_cli(script_dir=fake_scripts, env=flat_env)

        ci_cfg = custom_dir / "github-apps" / "ci.json"
        ci_cfg.write_text(SAMPLE_BOT_CONFIG, encoding="utf-8")
        custom_env = dict(self.env, ARTIFICE_GH_APP_CONFIG_DIR=str(custom_dir), ARTIFICE_GH_APP_PROFILE="ci")
        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=custom_env), [str(gh_bot)])

        # XDG_CONFIG_HOME fallback uses <xdg>/artifice/github-apps/<profile>.json.
        xdg_cfg_root = self.root / "xdg-cfg"
        (xdg_cfg_root / "artifice" / "github-apps").mkdir(parents=True)
        xdg_cfg_file = xdg_cfg_root / "artifice" / "github-apps" / "xdgprof.json"
        xdg_cfg_file.write_text(SAMPLE_BOT_CONFIG, encoding="utf-8")
        xdg_env = dict(self.env, XDG_CONFIG_HOME=str(xdg_cfg_root), ARTIFICE_GH_APP_PROFILE="xdgprof")
        self.assertEqual(rc.resolve_gh_cli(script_dir=fake_scripts, env=xdg_env), [str(gh_bot)])

        # Drift guard: exact path parity with scripts/github_app_auth.py across all layouts.
        for label, case_env in (
            ("default", self.env),
            ("explicit", tilde_env),
            ("config_dir", custom_env),
            ("xdg", xdg_env),
        ):
            with self.subTest(layout=label):
                self.assertEqual(
                    rc.resolve_bot_config_path(case_env)[0],
                    ga.load_config(env=case_env).config_path,
                )

        # Invalid profile name raises RuntimeError.
        bad_env = dict(self.env, ARTIFICE_GH_APP_PROFILE="../bad")
        with self.assertRaises(RuntimeError):
            rc.resolve_gh_cli(script_dir=fake_scripts, env=bad_env)

    def test_post_creates_new_comment_and_uses_cache_log_when_unignored(self):
        calls = []

        def fake_runner(argv, input_text=None, env=None, cwd=None):
            calls.append((argv, input_text, env, cwd))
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
        post_argv, post_input, _, post_cwd = calls[1]
        self.assertIn("POST", post_argv)
        self.assertIn("--input", post_argv)
        self.assertEqual(post_cwd, str(self.repo))
        body = json.loads(post_input)["body"]
        self.assertTrue(body.startswith("<!-- artifice-review:pr-7-deadbeef -->"))
        self.assertIn("Café", body)
        self.assertNotIn("/home/alice", body)
        self.assertNotIn("file://", body)

        self.assertFalse((self.repo / ".artifice-review-log.jsonl").exists())
        log_path = Path(summary["log_path"])
        self.assertTrue(log_path.is_file())
        self.assertIn(str(self.cache), str(log_path))
        self.assertEqual(stat.S_IMODE(log_path.parent.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(log_path.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(log_path.stat().st_mode), 0o600)
        entry = json.loads(log_path.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(entry["trace_id"], "pr-7-deadbeef")
        self.assertEqual(entry["lens"], "4-lens")
        self.assertEqual(entry["returned_id"], "101")

    def test_post_patches_bot_comment_fail_closed_author_and_multi_org_routing(self):
        fake_scripts, gh_bot = self._make_fake_scripts(executable=True)
        self._write_default_bot_profile()
        (self.repo / ".gitignore").write_text(".artifice-review-log.jsonl\n", encoding="utf-8")
        # Pre-existing permissive repo log gets tightened to 0o600.
        repo_log = self.repo / ".artifice-review-log.jsonl"
        repo_log.write_text("", encoding="utf-8")
        os.chmod(repo_log, 0o644)
        calls = []

        def fake_runner(argv, input_text=None, env=None, cwd=None):
            calls.append((argv, input_text, env, cwd))
            if "--paginate" in argv:
                # Adjacent '][' without whitespace plus spoofs (null/missing user, wrong login, quoted marker)
                # and case-insensitive match for Artifice-Agent[bot].
                page1 = json.dumps([
                    {"id": 11, "body": "Quoted <!-- artifice-review:pr-8-cafebabe -->", "user": {"login": "artifice-agent[bot]"}},
                    {"id": 12, "body": "<!-- artifice-review:pr-8-cafebabe -->\nspoof", "user": {"login": "other-user"}},
                    {"id": 13, "body": "<!-- artifice-review:pr-8-cafebabe -->\nnull-user", "user": None},
                    {"id": 14, "body": "<!-- artifice-review:pr-8-cafebabe -->\nmissing-user"},
                    {"id": 15, "body": "<!-- artifice-review:pr-8-cafebabe -->\nbad-login", "user": {"login": 123}},
                ])
                page2 = json.dumps([
                    {"id": 99, "body": "<!-- artifice-review:pr-8-cafebabe -->\nold", "user": {"login": "Artifice-Agent[bot]"}},
                ])
                return subprocess.CompletedProcess(argv, 0, stdout=f"{page1}{page2}", stderr="")
            return subprocess.CompletedProcess(
                argv, 0, stdout=json.dumps({"id": 99, "html_url": "https://github.com/orgB/r/pull/8#issuecomment-99"}), stderr="",
            )

        code, summary = rc.post_review_comment(
            pr_number=8,
            trace_id="pr-8-cafebabe",
            body="Updated verdict",
            repo="orgB/r",
            repo_dir=str(self.repo),
            script_dir=fake_scripts,
            runner=fake_runner,
            sleep_fn=lambda *_: None,
            env=self.env,
        )
        self.assertEqual(code, 0)
        self.assertEqual(summary["action"], "updated")
        self.assertEqual(summary["returned_id"], "99")
        lookup_argv, _, lookup_env, lookup_cwd = calls[0]
        patch_argv, _, patch_env, patch_cwd = calls[1]
        self.assertEqual(lookup_argv[0], str(gh_bot))
        self.assertEqual(patch_argv[0], str(gh_bot))
        self.assertEqual(lookup_cwd, str(self.repo))
        self.assertEqual(patch_cwd, str(self.repo))
        self.assertEqual(lookup_env["ARTIFICE_GH_APP_OWNER"], "orgB")
        self.assertEqual(patch_env["ARTIFICE_GH_APP_OWNER"], "orgB")
        self.assertIn("PATCH", patch_argv)
        self.assertIn("repos/orgB/r/issues/comments/99", patch_argv)
        self.assertEqual(stat.S_IMODE(repo_log.stat().st_mode), 0o600)

    def test_lookup_rejects_empty_non_json_non_list_and_non_numeric_id(self):
        for bad_stdout in ("", "not json", '{"id": 1}', '[{"id": "abc", "body": "<!-- artifice-review:pr-1-a -->"}]'):
            def bad_runner(argv, input_text=None, env=None, cwd=None, stdout=bad_stdout):
                return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")

            with self.assertRaises(RuntimeError):
                rc.find_existing_comment_id(["gh"], "o/r", 1, "pr-1-a", runner=bad_runner, env=self.env)

    def test_retry_exhaustion_bounded_to_two_and_logs_sanitised_error(self):
        calls = []
        sleeps = []

        def always_502(argv, input_text=None, env=None, cwd=None):
            calls.append(argv)
            if "--paginate" in argv:
                return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="HTTP 502 Bad Gateway at /home/alice/cfg")

        code, summary = rc.post_review_comment(
            pr_number=9, trace_id="pr-9-exhaust1", body="v", repo="o/r",
            repo_dir=str(self.repo), allow_human_gh=True,
            runner=always_502, sleep_fn=sleeps.append, env=self.env,
        )
        self.assertEqual(code, 1)
        self.assertEqual(summary["action"], "failed")
        # 1 initial lookup + 3 POST attempts + 2 single-attempt (max_retries=0) re-checks = 6 calls.
        self.assertEqual(len(calls), 6)
        self.assertEqual(sleeps, [1.0, 2.0])
        self.assertNotIn("/home/alice", summary["error"])
        log_path = Path(summary["log_path"])
        entry = json.loads(log_path.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(entry["exit_code"], 1)
        self.assertNotIn("/home/alice", entry["error"])
        self.assertIn("502", entry["error"])

    def test_retry_classification_post_to_patch_switch_and_max_retries_zero(self):
        # Permanent 4xx errors containing digits (500/502) fail fast with zero sleeps.
        for err in (
            "HTTP 404 Not Found (repos/o/r/issues/500/comments)",
            "HTTP 404: installation 502 not found",
        ):
            with self.subTest(stderr=err):
                attempts = []
                sleeps = []

                def fail_perm(argv, input_text=None, env=None, cwd=None, msg=err):
                    attempts.append(argv)
                    if "--paginate" in argv:
                        return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")
                    return subprocess.CompletedProcess(argv, 1, stdout="", stderr=msg)

                code, _ = rc.post_review_comment(
                    pr_number=9, trace_id="pr-9-404test1", body="v", repo="o/r",
                    repo_dir=str(self.repo), allow_human_gh=True,
                    runner=fail_perm, sleep_fn=sleeps.append, env=self.env,
                )
                self.assertEqual(code, 1)
                self.assertEqual(len(attempts), 2)
                self.assertEqual(sleeps, [])

        # Anchored HTTP/2 429 retries and switches POST to PATCH if marker appeared on re-check.
        calls = []
        sleeps = []
        paginate_calls = 0

        def transient_then_present(argv, input_text=None, env=None, cwd=None):
            nonlocal paginate_calls
            calls.append(argv)
            if "--paginate" in argv:
                paginate_calls += 1
                if paginate_calls == 1:
                    return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")
                found = json.dumps([{"id": 77, "body": "<!-- artifice-review:pr-9-11111111 -->\ncreated"}])
                return subprocess.CompletedProcess(argv, 0, stdout=found, stderr="")
            if "POST" in argv:
                return subprocess.CompletedProcess(argv, 1, stdout="", stderr="HTTP/2 429")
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
        self.assertEqual(sleeps, [1.0])
        self.assertIn("PATCH", calls[-1])

        # max_retries=0 triggers zero retries across repo view, lookup, and POST.
        zero_calls = []

        def status_503(argv, input_text=None, env=None, cwd=None):
            zero_calls.append(argv)
            if "view" in argv:
                return subprocess.CompletedProcess(argv, 1, stdout="", stderr="status: 503")
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="status: 503")

        with self.assertRaises(RuntimeError):
            rc.post_review_comment(
                pr_number=9, trace_id="pr-9-zero0001", body="v", repo=None,
                repo_dir=str(self.repo), allow_human_gh=True,
                runner=status_503, sleep_fn=lambda *_: None, env=self.env, max_retries=0,
            )
        self.assertEqual(len(zero_calls), 1)
        cache_log = rc._cache_log_path(self.env)
        entry = json.loads(cache_log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertIn("--json", entry["argv"])

    def test_retry_lookup_failure_uses_zero_retries_and_logs_failure(self):
        calls = []
        paginate_calls = 0

        def fail_on_recheck(argv, input_text=None, env=None, cwd=None):
            nonlocal paginate_calls
            calls.append(argv)
            if "--paginate" in argv:
                paginate_calls += 1
                if paginate_calls == 1:
                    return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")
                return subprocess.CompletedProcess(argv, 1, stdout="", stderr="HTTP 503 at /home/alice/tok")
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="HTTP 502 Bad Gateway")

        with self.assertRaises(RuntimeError) as ctx:
            rc.post_review_comment(
                pr_number=4, trace_id="pr-4-recheck1", body="v", repo="o/r",
                repo_dir=str(self.repo), allow_human_gh=True,
                runner=fail_on_recheck, sleep_fn=lambda *_: None, env=self.env,
            )
        self.assertNotIn("/home/alice", str(ctx.exception))
        # 1 initial lookup + 1 POST + exactly 1 re-check lookup (no nested retry amplification).
        self.assertEqual(paginate_calls, 2)
        self.assertEqual(len(calls), 3)
        cache_log = rc._cache_log_path(self.env)
        entry = json.loads(cache_log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(entry["exit_code"], 1)
        self.assertNotIn("/home/alice", entry["error"])

    def test_default_runner_maps_os_and_timeout_errors(self):
        with mock.patch.object(subprocess, "run", side_effect=FileNotFoundError("no gh")):
            self.assertEqual(rc._default_runner(["gh"]).returncode, 127)
        with mock.patch.object(subprocess, "run", side_effect=PermissionError("denied")):
            self.assertEqual(rc._default_runner(["gh"]).returncode, 126)
        with mock.patch.object(subprocess, "run", side_effect=OSError(errno.ENOEXEC, "exec format")):
            self.assertEqual(rc._default_runner(["gh"]).returncode, 126)
        with mock.patch.object(
            subprocess, "run",
            side_effect=subprocess.TimeoutExpired(["gh"], 30, output=b"out", stderr=b""),
        ):
            res = rc._default_runner(["gh"])
            self.assertEqual(res.returncode, 124)
            self.assertEqual(res.stdout, "out")
            self.assertIn("timed out", res.stderr)

    def test_cache_log_modes_symlink_rejection_and_git_env_stripping(self):
        # Relative / blank XDG_CACHE_HOME falls back to $HOME/.cache.
        self.assertEqual(
            rc._cache_log_path({"HOME": str(self.home), "XDG_CACHE_HOME": "relative/path"}),
            self.home / ".cache" / "artifice" / "review-comment" / "artifice-review-log.jsonl",
        )
        self.assertEqual(
            rc._cache_log_path({"HOME": str(self.home), "XDG_CACHE_HOME": "   "}),
            self.home / ".cache" / "artifice" / "review-comment" / "artifice-review-log.jsonl",
        )

        # Pre-existing permissive cache directories and file are tightened to 0o700 / 0o600.
        artifice_dir = self.cache / "artifice"
        leaf_dir = artifice_dir / "review-comment"
        leaf_dir.mkdir(parents=True)
        log_file = leaf_dir / "artifice-review-log.jsonl"
        log_file.write_text("", encoding="utf-8")
        os.chmod(artifice_dir, 0o755)
        os.chmod(leaf_dir, 0o755)
        os.chmod(log_file, 0o644)
        rc.append_log(str(self.repo), {"trace_id": "t"}, env=self.env)
        self.assertEqual(stat.S_IMODE(artifice_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(leaf_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(log_file.stat().st_mode), 0o600)

        # Symlinked log file is rejected via O_NOFOLLOW.
        outside = self.root / "outside.jsonl"
        outside.write_text("", encoding="utf-8")
        log_file.unlink()
        log_file.symlink_to(outside)
        with self.assertRaises(OSError):
            rc.append_log(str(self.repo), {"trace_id": "t"}, env=self.env)
        log_file.unlink()

        # Symlinked cache directory is rejected via O_NOFOLLOW.
        import shutil
        shutil.rmtree(artifice_dir)
        real_dir = self.root / "real"
        real_dir.mkdir()
        artifice_dir.symlink_to(real_dir)
        with self.assertRaises(OSError):
            rc.append_log(str(self.repo), {"trace_id": "t"}, env=self.env)
        artifice_dir.unlink()

        # _is_gitignored strips caller GIT_* variables.
        poisoned_env = dict(self.env, GIT_DIR=str(self.root / "nonexistent-git"))
        (self.repo / ".gitignore").write_text(".artifice-review-log.jsonl\n", encoding="utf-8")
        self.assertTrue(rc._is_gitignored(str(self.repo), ".artifice-review-log.jsonl", env=poisoned_env))

        # Post-write OSError preserves rc == 0 and attaches sanitised log_warning.
        def ok_runner(argv, input_text=None, env=None, cwd=None):
            if "--paginate" in argv:
                return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")
            return subprocess.CompletedProcess(
                argv, 0, stdout='{"id": 5, "html_url": "https://github.com/o/r/pull/5#issuecomment-5"}', stderr="",
            )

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
        for bad_pr in (0, -1, True):
            with self.assertRaises(ValueError):
                rc.post_review_comment(pr_number=bad_pr, trace_id="pr-1-ok", body="x", repo="o/r", allow_human_gh=True, env=self.env)

        help_res = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, env=self.env)
        self.assertEqual(help_res.returncode, 0)
        self.assertIn("--repo-dir", help_res.stdout)
        self.assertIn("--allow-human-gh", help_res.stdout)
        self.assertNotIn("--sanitise-only", help_res.stdout)
        self.assertNotIn("--lens", help_res.stdout)

        missing_file = self.home / "nope.md"
        miss_res = subprocess.run(
            [sys.executable, str(SCRIPT), "--pr", "1", "--trace-id", "pr-1-ok", "--body-file", str(missing_file)],
            capture_output=True, text=True, env=self.env,
        )
        self.assertEqual(miss_res.returncode, 1)
        self.assertNotIn(str(self.home), miss_res.stderr)

        utf8_file = self.root / "body.md"
        utf8_file.write_text("Café naïve\n", encoding="utf-8")
        # Invalid --trace-id, --repo, and --pr 0 exit 2.
        for bad_args in (
            ["--pr", "1", "--trace-id", "pr-1-bad!"],
            ["--pr", "1", "--trace-id", "pr-1-ok", "--repo", "../foo"],
            ["--pr", "0", "--trace-id", "pr-1-ok"],
        ):
            res = subprocess.run(
                [sys.executable, str(SCRIPT), *bad_args, "--body-file", str(utf8_file)],
                capture_output=True, text=True, env=self.env,
            )
            self.assertEqual(res.returncode, 2, bad_args)

        # Unconfigured bot with readable non-ASCII UTF-8 --body-file exits 1 fail-closed.
        unconf_res = subprocess.run(
            [sys.executable, str(SCRIPT), "--pr", "1", "--trace-id", "pr-1-ok", "--body-file", str(utf8_file)],
            capture_output=True, text=True, env=self.env,
        )
        self.assertEqual(unconf_res.returncode, 1)
        self.assertIn("No GitHub App bot profile found", unconf_res.stderr)


if __name__ == "__main__":
    unittest.main()
