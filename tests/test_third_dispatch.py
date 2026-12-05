"""Hermetic unittest suite for scripts/third_dispatch.py (design 013) using a fake vibe."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import third_dispatch as td  # noqa: E402

FAKE_VIBE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys, time

args = sys.argv[1:]
if "--version" in args:
    print("vibe 3.1.2")
    sys.exit(0)

mode = os.environ.get("FAKE_VIBE_MODE", "ok")
out_dir = args[args.index("--output-dir") + 1] if "--output-dir" in args else "."
workdir = args[args.index("--workdir") + 1] if "--workdir" in args else ""
os.makedirs(out_dir, exist_ok=True)

export = {
    "vibe_version": "3.1.2",
    "outcome": "finished",
    "session_id": "sess-1234",
    "usage": {"input_tokens": 10, "output_tokens": 5, "cached_input_tokens": 0, "total_tokens": 15},
    "cost_usd": 0.01,
    "steps": 3,
    "config": {
        "model_name": "fake-model",
        "active_model": "fake-model",
        "mistral_api_key_present": bool(os.environ.get("MISTRAL_API_KEY")),
        "workdir": workdir,
    },
    "warnings": [],
}

if mode == "deadline":
    export["outcome"] = "deadline"
    with open(os.path.join(out_dir, "export.json"), "w") as fh:
        json.dump(export, fh)
    sys.exit(3)
if mode == "infra":
    export["outcome"] = "infrastructure_failure"
    with open(os.path.join(out_dir, "export.json"), "w") as fh:
        json.dump(export, fh)
    print("infra boom", file=sys.stderr)
    sys.exit(2)
if mode == "usage":
    export["outcome"] = "usage_error"
    with open(os.path.join(out_dir, "export.json"), "w") as fh:
        json.dump(export, fh)
    sys.exit(1)
if mode == "empty":
    sys.exit(0)

touch = os.environ.get("FAKE_VIBE_TOUCH")
if touch:
    with open(touch, "w") as fh:
        fh.write("mutated\n")
mutate_head = os.environ.get("FAKE_VIBE_MUTATE_HEAD")
if mutate_head:
    subprocess.call(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                     "-C", workdir, "commit", "--allow-empty", "-m", "x"])

with open(os.path.join(out_dir, "export.json"), "w") as fh:
    json.dump(export, fh)
print("report for " + os.path.basename(out_dir))
sys.exit(0)
'''

REQUIRED_PERSONAS = [
    "design_critic.md", "codebase_details.md", "zoom_out.md", "comprehension.md",
    "implementation_readiness.md", "structural.md", "inventive_catalyst.md", "style.md",
]
REQUIRED_STANDARDS = [
    "zoom-out-standard.md", "feature-spec-standard.md", "implementation-readiness-standard.md",
]


class ThirdDispatchTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="td-test-")
        self.home = os.path.join(self.tmp, "home")
        self.cache = os.path.join(self.tmp, "cache")
        self.vibe_home = os.path.join(self.tmp, "vibehome")
        self.repo = os.path.join(self.tmp, "repo")
        self.out = os.path.join(self.tmp, "out")
        self.egm = os.path.join(self.tmp, "egm")
        for path in (self.home, self.cache, self.vibe_home, self.repo, self.out):
            os.makedirs(path)
        with open(os.path.join(self.vibe_home, "whoami_cache.json"), "w") as fh:
            fh.write("{}")
        agents = os.path.join(self.egm, "agents")
        standards = os.path.join(self.egm, "resources", "document_standards")
        os.makedirs(agents)
        os.makedirs(standards)
        for name in REQUIRED_PERSONAS:
            with open(os.path.join(agents, name), "w") as fh:
                fh.write("---\nname: x\n---\n\npersona %s\n" % name)
        for name in REQUIRED_STANDARDS:
            with open(os.path.join(standards, name), "w") as fh:
                fh.write("standard %s\n" % name)
        with open(os.path.join(self.egm, "plugin.json"), "w") as fh:
            json.dump({"name": "egm", "version": "0.1.1"}, fh)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        env = dict(os.environ, HOME=self.home)
        subprocess.run(["git", "-C", self.repo, "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "--allow-empty", "-m", "init"], check=True, env=env)
        with open(os.path.join(self.repo, "design.md"), "w") as fh:
            fh.write("# Design\n\nline one\nline two\nline three\n")
        with open(os.path.join(self.repo, "concept.md"), "w") as fh:
            fh.write("a concept\n")
        with open(os.path.join(self.repo, "artefact.md"), "w") as fh:
            fh.write("artefact body\n")
        with open(os.path.join(self.repo, "target.py"), "w") as fh:
            fh.write("# target\n")
        subprocess.run(["git", "-C", self.repo, "add", "-A"], check=True, env=env)
        subprocess.run(["git", "-C", self.repo, "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "-m", "files"], check=True, env=env)
        self.vibe_bin = os.path.join(self.tmp, "vibe")
        with open(self.vibe_bin, "w") as fh:
            fh.write(FAKE_VIBE)
        os.chmod(self.vibe_bin, 0o755)
        self.env = dict(
            os.environ,
            HOME=self.home,
            XDG_CACHE_HOME=self.cache,
            VIBE_HOME=self.vibe_home,
            MISTRAL_API_KEY="secret-test-key",
            VIBE_CLI_OIDC_ENABLED="1",
            FAKE_VIBE_MODE="ok",
        )
        self.env.pop("GIT_DIR", None)
        self.env.pop("GIT_WORK_TREE", None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args, extra_env=None):
        env = dict(self.env)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "third_dispatch.py"), *args],
            capture_output=True, text=True, env=env,
        )

    def run_json(self, *args, extra_env=None):
        result = self.run_cli(*args, extra_env=extra_env)
        return result, json.loads(result.stdout)


class HealthTests(ThirdDispatchTestBase):
    def test_health_ok_oidc(self):
        result, summary = self.run_json("health", "--vibe-bin", self.vibe_bin, "--egm-dir", self.egm)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(summary["auth_mode"], "oidc")
        self.assertTrue(summary["vibe_version_ok"])
        self.assertEqual(summary["vibe_version"], "3.1.2")
        self.assertEqual(summary["personas_missing"], [])

    def test_health_missing_explicit_vibe_bin_exits_127(self):
        result = self.run_cli("health", "--vibe-bin", os.path.join(self.tmp, "nope"))
        self.assertEqual(result.returncode, 127)

    def test_health_missing_egm_files_exits_2(self):
        empty = os.path.join(self.tmp, "empty-egm")
        os.makedirs(empty)
        result = self.run_cli("health", "--vibe-bin", self.vibe_bin, "--egm-dir", empty)
        self.assertEqual(result.returncode, 2)

    def test_health_no_auth_exits_2(self):
        env = {"VIBE_CLI_OIDC_ENABLED": "", "MISTRAL_API_KEY": ""}
        os.remove(os.path.join(self.vibe_home, "whoami_cache.json"))
        result = self.run_cli("health", "--vibe-bin", self.vibe_bin, "--egm-dir", self.egm, extra_env=env)
        self.assertEqual(result.returncode, 2)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["auth_mode"], "none")


class ReadOnlyWorkloadTests(ThirdDispatchTestBase):
    def test_brainstorm_runs_seven_lenses_and_strips_api_key(self):
        with patch.object(td.time, "sleep", lambda *_: None):
            result, summary = self.run_json(
                "brainstorm", "--repo", self.repo, "--concept-file", os.path.join(self.repo, "concept.md"),
                "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(summary["workload"], "brainstorm")
        self.assertEqual(len(summary["results"]), 7)
        self.assertTrue(all(r["status"] == "ok" for r in summary["results"]))
        self.assertEqual(summary["model"], "fake-model")
        self.assertFalse(summary["partial"])
        run_dir = summary["run_dir"]
        config = Path(run_dir, "vibe_home_egm-design", "config.toml").read_text()
        self.assertIn('outside_workdir = "deny"', config)
        self.assertIn("enabled = false", config)
        export = json.loads(Path(run_dir, "vibe_out_egm-design_a1", "export.json").read_text())
        self.assertFalse(export["config"]["mistral_api_key_present"])
        self.assertTrue(Path(run_dir, "summary.json").is_file())

    def test_use_api_key_preserves_ambient_key(self):
        result, summary = self.run_json(
            "brainstorm", "--repo", self.repo, "--concept-file", os.path.join(self.repo, "concept.md"),
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out, "--use-api-key",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        export = json.loads(Path(summary["run_dir"], "vibe_out_egm-design_a1", "export.json").read_text())
        self.assertTrue(export["config"]["mistral_api_key_present"])

    def test_deadline_outcome_maps_to_not_run_timeout_and_exit_124(self):
        result, summary = self.run_json(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-1-abc", "--artefact",
            os.path.join(self.repo, "artefact.md"), "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
            "--out-dir", self.out, extra_env={"FAKE_VIBE_MODE": "deadline"},
        )
        self.assertEqual(result.returncode, 124)
        self.assertTrue(all(r["status"] == "not-run-timeout" for r in summary["results"]))
        self.assertTrue(summary["partial"])

    def test_infra_failure_retries_once_then_fails(self):
        with patch.object(td.time, "sleep", lambda *_: None), patch.object(td, "wait_backoff", lambda *_: 0):
            result, summary = self.run_json(
                "occam-review", "--repo", self.repo, "--trace-id", "pr-2-abc", "--artefact",
                os.path.join(self.repo, "artefact.md"), "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
                "--out-dir", self.out, extra_env={"FAKE_VIBE_MODE": "infra"},
            )
        self.assertEqual(result.returncode, 1)
        self.assertTrue(all(r["status"] == "not-run-failed" for r in summary["results"]))
        self.assertTrue(all(r["attempts"] == 2 for r in summary["results"]))
        run_dir = Path(summary["run_dir"])
        self.assertTrue((run_dir / "vibe_out_egm-zoom-out_a1").is_dir())
        self.assertTrue((run_dir / "vibe_out_egm-zoom-out_a2").is_dir())

    def test_occam_requires_trace_id_and_producer_vibe_flag(self):
        result = self.run_cli(
            "occam-review", "--repo", self.repo, "--artefact", os.path.join(self.repo, "artefact.md"),
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 2)
        result, summary = self.run_json(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-3-abc", "--artefact",
            os.path.join(self.repo, "artefact.md"), "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
            "--out-dir", self.out, "--producer", "vibe",
        )
        self.assertEqual(result.returncode, 0)
        self.assertTrue(summary["requires_elephant_verification"])
        self.assertEqual(summary["producer"], "vibe")

    def test_egm_review_stage6_zero_tool_isolation(self):
        result, summary = self.run_json(
            "egm-review", "--repo", self.repo, "--target", os.path.join(self.repo, "design.md"),
            "--stage", "6", "--feature-range", "1-2", "--detailed-range", "2-3",
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        run_dir = Path(summary["run_dir"])
        config = (run_dir / "vibe_home_s6_egm-comprehension" / "config.toml").read_text()
        self.assertIn('disabled_tools = ["*"]', config)
        export = json.loads((run_dir / "vibe_out_s6_egm-comprehension_a1" / "export.json").read_text())
        self.assertTrue(export["config"]["workdir"].endswith("empty_workdir"))

    def test_egm_review_standalone_stage8_requires_stage5_report(self):
        result = self.run_cli(
            "egm-review", "--repo", self.repo, "--target", os.path.join(self.repo, "design.md"),
            "--stage", "8", "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 2)

    def test_egm_review_invalid_range_exits_2(self):
        result = self.run_cli(
            "egm-review", "--repo", self.repo, "--target", os.path.join(self.repo, "design.md"),
            "--stage", "6", "--feature-range", "9-99", "--detailed-range", "1-2",
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 2)

    def test_invalid_trace_id_exits_2(self):
        result = self.run_cli(
            "brainstorm", "--repo", self.repo, "--trace-id", "bad id!", "--concept-file",
            os.path.join(self.repo, "concept.md"), "--egm-dir", self.egm,
            "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 2)

    def test_out_dir_inside_repo_rejected(self):
        result = self.run_cli(
            "brainstorm", "--repo", self.repo, "--concept-file", os.path.join(self.repo, "concept.md"),
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", os.path.join(self.repo, "out"),
        )
        self.assertEqual(result.returncode, 2)

    def test_unwritable_out_dir_exits_2_not_traceback(self):
        blocked = os.path.join(self.tmp, "blocked")
        os.makedirs(blocked)
        os.chmod(blocked, 0o500)
        try:
            result = self.run_cli(
                "brainstorm", "--repo", self.repo, "--concept-file", os.path.join(self.repo, "concept.md"),
                "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", os.path.join(blocked, "out"),
            )
        finally:
            os.chmod(blocked, 0o700)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("not writable", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_max_runs_env_validation(self):
        result = self.run_cli(
            "brainstorm", "--repo", self.repo, "--concept-file", os.path.join(self.repo, "concept.md"),
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
            extra_env={"THIRD_DISPATCH_MAX_RUNS": "abc"},
        )
        self.assertEqual(result.returncode, 2)

class ImplementTests(ThirdDispatchTestBase):
    def implement_args(self):
        return [
            "implement", "--repo", self.repo, "--spec", os.path.join(self.repo, "design.md"),
            "--target-file", "target.py", "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
            "--out-dir", self.out,
        ]

    def test_implement_ok_with_target_mutation(self):
        result, summary = self.run_json(
            *self.implement_args(),
            extra_env={"FAKE_VIBE_TOUCH": os.path.join(self.repo, "target.py")},
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(summary["scope_violation"])
        self.assertEqual(summary["results"][0]["lens"], "implement")
        self.assertEqual(summary["results"][0]["attempts"], 1)
        run_dir = Path(summary["run_dir"])
        hooks = (run_dir / "vibe_home_implement" / "hooks.toml").read_text()
        self.assertIn('type = "pre_tool"', hooks)
        self.assertIn("strict = true", hooks)
        self.assertIn("--internal-pretool-hook", hooks)
        config = (run_dir / "vibe_home_implement" / "config.toml").read_text()
        self.assertIn("enabled = true", config)
        self.assertIn("save_dir", config)
        allowed = json.loads((run_dir / "allowed_targets.json").read_text())
        self.assertEqual(allowed["allowed_rel"], ["target.py"])

    def test_implement_scope_violation_on_unexpected_path(self):
        result, summary = self.run_json(
            *self.implement_args(),
            extra_env={"FAKE_VIBE_TOUCH": os.path.join(self.repo, "unexpected.txt")},
        )
        self.assertEqual(result.returncode, 1)
        self.assertTrue(summary["scope_violation"])
        self.assertIn("unexpected.txt", summary["unexpected_paths"])

    def test_implement_head_mutation_is_scope_violation(self):
        result, summary = self.run_json(
            *self.implement_args(),
            extra_env={"FAKE_VIBE_MUTATE_HEAD": "1"},
        )
        self.assertEqual(result.returncode, 1)
        self.assertTrue(summary["scope_violation"])

    def test_implement_no_blind_retry(self):
        with patch.object(td, "wait_backoff", lambda *_: 0):
            result, summary = self.run_json(
                *self.implement_args(), extra_env={"FAKE_VIBE_MODE": "infra"},
            )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(summary["results"][0]["attempts"], 1)

    def test_implement_rejects_git_dir_and_spec_target(self):
        args = self.implement_args() + ["--target-file", ".git/config"]
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 2)
        args = self.implement_args() + ["--target-file", "../outside.txt"]
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 2)
        args = ["implement", "--repo", self.repo, "--spec", os.path.join(self.repo, "design.md"),
                "--target-file", "target.py", "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
                "--out-dir", self.out, "--resume", "sess-1", "--model", "m"]
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 2)

    def test_implement_lockfile_contended(self):
        import fcntl
        rhash = td.repo_hash(os.path.realpath(self.repo))
        locks_dir = os.path.join(self.cache, "artifice", "third-dispatch", "locks")
        os.makedirs(locks_dir)
        lock_path = os.path.join(locks_dir, rhash + ".lock")
        fd = os.open(lock_path, os.O_WRONLY | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            result = self.run_cli(*self.implement_args())
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
        self.assertEqual(result.returncode, 2)
        self.assertIn("lockfile_contended", result.stdout)

    def test_implement_resume_pass(self):
        result, summary = self.run_json(
            "implement", "--repo", self.repo, "--spec", os.path.join(self.repo, "design.md"),
            "--target-file", "target.py", "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
            "--out-dir", self.out, "--resume", "sess-1234",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(summary["results"][0]["session_id"], "sess-1234")


class PretoolHookTests(ThirdDispatchTestBase):
    def setUp(self):
        super().setUp()
        self.allowed = os.path.join(self.tmp, "allowed_targets.json")
        with open(self.allowed, "w") as fh:
            json.dump({"repo_root": os.path.realpath(self.repo), "allowed_rel": ["design.md"]}, fh)
        self.target = os.path.join(self.repo, "design.md")
        with open(self.target, "w") as fh:
            fh.write("content\n")

    def hook(self, stdin_text):
        return subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "third_dispatch.py"),
             "--internal-pretool-hook", self.allowed],
            input=stdin_text, capture_output=True, text=True, env=self.env,
        )

    def test_allow_allowed_target(self):
        result = self.hook(json.dumps({"tool_input": {"file_path": self.target}}))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["decision"], "allow")

    def test_allow_relative_path(self):
        result = self.hook(json.dumps({"tool_input": {"path": "design.md"}}))
        self.assertEqual(json.loads(result.stdout)["decision"], "allow")

    def test_deny_unlisted_target(self):
        result = self.hook(json.dumps({"tool_input": {"file_path": os.path.join(self.repo, "other.md")}}))
        self.assertEqual(json.loads(result.stdout)["decision"], "deny")

    def test_deny_missing_path(self):
        result = self.hook(json.dumps({"tool_input": {}}))
        self.assertEqual(json.loads(result.stdout)["decision"], "deny")

    def test_deny_malformed_stdin(self):
        result = self.hook("not json")
        self.assertEqual(json.loads(result.stdout)["decision"], "deny")

    def test_deny_symlink_component(self):
        link = os.path.join(self.repo, "link.md")
        os.symlink(self.target, link)
        result = self.hook(json.dumps({"tool_input": {"file_path": link}}))
        self.assertEqual(json.loads(result.stdout)["decision"], "deny")

    def test_deny_escape(self):
        result = self.hook(json.dumps({"tool_input": {"file_path": os.path.join(self.repo, "..", "escape.md")}}))
        self.assertEqual(json.loads(result.stdout)["decision"], "deny")


class UnitTests(ThirdDispatchTestBase):
    def test_sanitise_text(self):
        home = os.path.expanduser("~")
        self.assertEqual(td.sanitise_text("path " + home + "/x"), "path ~/x")
        self.assertNotIn("/Users/alice", td.sanitise_text('{"p":"/Users/alice/repo#frag"}'))
        self.assertNotIn("/home/bob", td.sanitise_text("/home/bob/repo"))
        self.assertNotIn("file://", td.sanitise_text("file:///home/x/y file://localhost/z"))
        self.assertIn("[conversation]", td.sanitise_text("see conversation://abc123 now"))

    def test_trace_id_regex(self):
        self.assertTrue(td.TRACE_ID_RE.match("pr-79-4e5b4cff"))
        self.assertFalse(td.TRACE_ID_RE.match("-bad"))
        self.assertFalse(td.TRACE_ID_RE.match("bad id"))

    def test_resolved_model_prefers_model_name(self):
        self.assertEqual(td.resolved_model({"config": {"model_name": "a", "active_model": "b"}}), "a")
        self.assertEqual(td.resolved_model({"config": {"active_model": "b"}}), "b")
        self.assertEqual(td.resolved_model({}), "unavailable")

    def test_wrapper_help(self):
        result = subprocess.run(
            [str(REPO_ROOT / "scripts" / "third-dispatch"), "--help"],
            capture_output=True, text=True, env=self.env,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage:", result.stdout)

    def test_missing_vibe_exit_127(self):
        result = self.run_cli(
            "brainstorm", "--repo", self.repo, "--concept-file", os.path.join(self.repo, "concept.md"),
            "--egm-dir", self.egm, "--vibe-bin", os.path.join(self.tmp, "missing"),
            "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 127)


if __name__ == "__main__":
    unittest.main()
