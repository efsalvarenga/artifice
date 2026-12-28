"""Hermetic unittest suite for scripts/third_dispatch.py (design 013) using a fake vibe."""

import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import third_dispatch as td  # noqa: E402

FAKE_VIBE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys, time

args = sys.argv[1:]
if os.environ.get("FAKE_VIBE_SLEEP"):
    time.sleep(float(os.environ["FAKE_VIBE_SLEEP"]))
if "--version" in args:
    if os.environ.get("FAKE_VIBE_VERSION_FAIL"):
        sys.exit(1)
    print("vibe " + os.environ.get("FAKE_VIBE_VERSION", "3.1.2"))
    sys.exit(0)

mode = os.environ.get("FAKE_VIBE_MODE", "ok")
out_dir = args[args.index("--output-dir") + 1] if "--output-dir" in args else "."
workdir = args[args.index("--workdir") + 1] if "--workdir" in args else ""
os.makedirs(out_dir, exist_ok=True)

enabled_tools = []
i = 0
while i < len(args):
    if args[i] == "--enabled-tools" and i + 1 < len(args):
        enabled_tools.append(args[i + 1])
        i += 2
    else:
        i += 1
export = {
    "vibe_version": os.environ.get("FAKE_VIBE_VERSION", "3.1.2"),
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
        "enabled_tools": enabled_tools,
    },
    "warnings": [],
}

if mode == "deadline":
    export["outcome"] = "deadline"
    with open(os.path.join(out_dir, "export.json"), "w") as fh:
        json.dump(export, fh)
    sys.exit(3)
if mode == "fail_zoom_out" and "zoom-out" in out_dir:
    export["outcome"] = "turn_limit"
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
symlink_target = os.environ.get("FAKE_VIBE_SYMLINK")
if symlink_target:
    dst, src = symlink_target.split(":", 1)
    if os.path.exists(dst) or os.path.islink(dst):
        os.remove(dst)
    os.symlink(src, dst)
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
    @classmethod
    def setUpClass(cls):
        cls._template = tempfile.mkdtemp(prefix="td-template-")
        cls.addClassCleanup(shutil.rmtree, cls._template, ignore_errors=True)
        cls._template_repo = os.path.join(cls._template, "repo")
        cls._template_egm = os.path.join(cls._template, "egm")
        cls._template_vibe = os.path.join(cls._template, "vibe")
        template_home = os.path.join(cls._template, "home")
        os.makedirs(cls._template_repo)
        os.makedirs(template_home)
        agents = os.path.join(cls._template_egm, "agents")
        standards = os.path.join(cls._template_egm, "resources", "document_standards")
        os.makedirs(agents)
        os.makedirs(standards)
        for name in REQUIRED_PERSONAS:
            with open(os.path.join(agents, name), "w") as fh:
                fh.write("---\nname: x\n---\n\npersona %s\n" % name)
        for name in REQUIRED_STANDARDS:
            with open(os.path.join(standards, name), "w") as fh:
                fh.write("standard %s\n" % name)
        with open(os.path.join(cls._template_egm, "plugin.json"), "w") as fh:
            json.dump({"name": "egm", "version": "0.1.1"}, fh)
        env = td.git_env()
        env.update(
            HOME=template_home,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
        )
        env.pop("XDG_CONFIG_HOME", None)
        subprocess.run(["git", "init", "-q", cls._template_repo], check=True, env=env)
        subprocess.run(["git", "-C", cls._template_repo, "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "--allow-empty", "-m", "init"], check=True, env=env)
        with open(os.path.join(cls._template_repo, "design.md"), "w") as fh:
            fh.write("# Design\n\nline one\nline two\nline three\n")
        with open(os.path.join(cls._template_repo, "concept.md"), "w") as fh:
            fh.write("a concept\n")
        with open(os.path.join(cls._template_repo, "artefact.md"), "w") as fh:
            fh.write("artefact body\n")
        with open(os.path.join(cls._template_repo, "target.py"), "w") as fh:
            fh.write("# target\n")
        subprocess.run(["git", "-C", cls._template_repo, "add", "-A"], check=True, env=env)
        subprocess.run(["git", "-C", cls._template_repo, "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "-m", "files"], check=True, env=env)
        with open(cls._template_vibe, "w") as fh:
            fh.write(FAKE_VIBE)
        os.chmod(cls._template_vibe, 0o755)

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="td-test-")
        self.home = os.path.join(self.tmp, "home")
        self.cache = os.path.join(self.tmp, "cache")
        self.vibe_home = os.path.join(self.tmp, "vibehome")
        self.repo = os.path.join(self.tmp, "repo")
        self.out = os.path.join(self.tmp, "out")
        self.egm = os.path.join(self.tmp, "egm")
        for path in (self.home, self.cache, self.vibe_home, self.out):
            os.makedirs(path)
        with open(os.path.join(self.vibe_home, "whoami_cache.json"), "w") as fh:
            fh.write("{}")
        shutil.copytree(self._template_egm, self.egm)
        shutil.copytree(self._template_repo, self.repo)
        self.vibe_bin = os.path.join(self.tmp, "vibe")
        shutil.copy2(self._template_vibe, self.vibe_bin)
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

    def validate_cli(self, *args):
        """Parse CLI flags and run validate_args() only (not preflight/path checks)."""
        parsed = td.build_parser().parse_args(list(args))
        td.validate_args(parsed)
        return parsed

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

    def run_in_process(self, *args, extra_env=None):
        env = dict(self.env)
        if extra_env:
            env.update(extra_env)
        buf = io.StringIO()
        with patch.dict(os.environ, env, clear=True), patch.object(td.time, "sleep", lambda *_: None), \
             patch("sys.stdout", buf):
            rc = td.main(list(args))
        return rc, json.loads(buf.getvalue())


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
        self.assertEqual(summary["error"], "auth_unconfigured")

    def test_health_precedence_2_over_1_and_missing_egm_error(self):
        empty = os.path.join(self.tmp, "empty-egm")
        os.makedirs(empty)
        result = self.run_cli(
            "health", "--vibe-bin", self.vibe_bin, "--egm-dir", empty,
            extra_env={"FAKE_VIBE_VERSION_FAIL": "1"},
        )
        self.assertEqual(result.returncode, 2)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["error"], "missing_egm_files")

    def test_health_version_floor_env_file_ambient_warning_and_drift(self):
        os.remove(os.path.join(self.vibe_home, "whoami_cache.json"))
        with open(os.path.join(self.vibe_home, ".env"), "w") as fh:
            fh.write("KEY=1\n")
        with open(os.path.join(self.egm, "plugin.json"), "w") as fh:
            json.dump({"name": "egm", "version": "0.2.0"}, fh)
        result, summary = self.run_json(
            "health", "--vibe-bin", self.vibe_bin, "--egm-dir", self.egm,
            extra_env={"VIBE_CLI_OIDC_ENABLED": "", "FAKE_VIBE_VERSION": "3.0.0"},
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(summary["auth_mode"], "env_file")
        self.assertFalse(summary["vibe_version_ok"])
        self.assertTrue(summary["egm"]["drift"])
        self.assertTrue(any("ambient MISTRAL_API_KEY" in w for w in summary["warnings"]))
        self.assertTrue(any("older than 3.1.2" in w for w in summary["warnings"]))

    def test_health_version_timeout_exits_124_and_failure_exits_1(self):
        with patch.object(td, "HEALTH_TIMEOUT", 0.2):
            rc, summary = self.run_in_process(
                "health", "--vibe-bin", self.vibe_bin, "--egm-dir", self.egm,
                extra_env={"FAKE_VIBE_SLEEP": "1"},
            )
        self.assertEqual(rc, 124)
        self.assertEqual(summary["error"], "vibe --version timed out")
        res_fail, sum_fail = self.run_json(
            "health", "--vibe-bin", self.vibe_bin, "--egm-dir", self.egm,
            extra_env={"FAKE_VIBE_VERSION_FAIL": "1"},
        )
        self.assertEqual(res_fail.returncode, 1)
        self.assertEqual(sum_fail["error"], "vibe --version failed")

    def test_health_use_api_key_sets_api_key_auth_mode(self):
        os.remove(os.path.join(self.vibe_home, "whoami_cache.json"))
        result, summary = self.run_json(
            "health", "--vibe-bin", self.vibe_bin, "--egm-dir", self.egm, "--use-api-key",
            extra_env={"VIBE_CLI_OIDC_ENABLED": "", "MISTRAL_API_KEY": "test-key"},
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(summary["auth_mode"], "api_key")
        self.assertFalse(any("ambient MISTRAL_API_KEY" in w for w in summary["warnings"]))

    def test_health_drift_checks_and_warning_use_egm_baseline_constants(self):
        env = td.git_env()
        env.update(HOME=self.home, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        env.pop("XDG_CONFIG_HOME", None)
        subprocess.run(["git", "init", "-q", self.egm], check=True, env=env, capture_output=True)
        subprocess.run(["git", "-C", self.egm, "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "--allow-empty", "-m", "egm"], check=True, env=env, capture_output=True)
        head = subprocess.run(["git", "-C", self.egm, "rev-parse", "HEAD"], check=True, env=env,
                              capture_output=True, text=True).stdout.strip()
        args = self.validate_cli("health", "--vibe-bin", self.vibe_bin, "--egm-dir", self.egm)

        def health(version, commit):
            with patch.object(td, "EGM_BASELINE_VERSION", version), \
                 patch.object(td, "EGM_BASELINE_COMMIT", commit), \
                 patch.dict(os.environ, self.env, clear=True):
                summary, err = td.run_health(args, self.vibe_bin)
            self.assertIsNone(err)
            return summary

        matched = health("0.1.1", head[:7])
        self.assertFalse(matched["egm"]["drift"])
        self.assertFalse(any("egm drift" in w for w in matched["warnings"]))

        for version, commit in (("9.9.9", head[:7]), ("0.1.1", "0000000")):
            with self.subTest(version=version, commit=commit):
                drifted = health(version, commit)
                self.assertTrue(drifted["egm"]["drift"])
                self.assertIn("egm drift from v%s @ %s" % (version, commit), drifted["warnings"])

        with patch.dict(os.environ, self.env, clear=True):
            summary, _ = td.run_health(args, self.vibe_bin)
        self.assertIn("egm drift from v0.1.1 @ 270b103", summary["warnings"])


class ReadOnlyWorkloadTests(ThirdDispatchTestBase):

    def test_brainstorm_runs_seven_lenses_and_strips_api_key(self):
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
        sys_zoom = Path(run_dir, "sys_egm-zoom-out.md").read_text()
        self.assertNotIn("zoom-out-standard.md", sys_zoom)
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
        rc, summary = self.run_in_process(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-1-abc", "--artefact",
            os.path.join(self.repo, "artefact.md"), "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
            "--out-dir", self.out, extra_env={"FAKE_VIBE_MODE": "deadline"},
        )
        self.assertEqual(rc, 124)
        self.assertTrue(all(r["status"] == "not-run-timeout" for r in summary["results"]))
        self.assertTrue(all(r["attempts"] == 2 for r in summary["results"]))
        self.assertTrue(summary["partial"])

    def test_empty_stdout_retries_once_then_fails(self):
        rc, summary = self.run_in_process(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-e-1", "--artefact",
            os.path.join(self.repo, "artefact.md"), "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
            "--out-dir", self.out, extra_env={"FAKE_VIBE_MODE": "empty"},
        )
        self.assertEqual(rc, 1)
        self.assertTrue(all(r["status"] == "not-run-failed" for r in summary["results"]))
        self.assertTrue(all(r["attempts"] == 2 for r in summary["results"]))

    def test_infra_failure_retries_once_then_fails(self):
        rc, summary = self.run_in_process(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-2-abc", "--artefact",
            os.path.join(self.repo, "artefact.md"), "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
            "--out-dir", self.out, extra_env={"FAKE_VIBE_MODE": "infra"},
        )
        self.assertEqual(rc, 1)
        self.assertTrue(all(r["status"] == "not-run-failed" for r in summary["results"]))
        self.assertTrue(all(r["attempts"] == 2 for r in summary["results"]))
        run_dir = Path(summary["run_dir"])
        self.assertTrue((run_dir / "vibe_out_egm-zoom-out_a1").is_dir())
        self.assertTrue((run_dir / "vibe_out_egm-zoom-out_a2").is_dir())

    def test_usage_error_exits_2_no_retry(self):
        result, summary = self.run_json(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-u-1", "--artefact",
            os.path.join(self.repo, "artefact.md"), "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
            "--out-dir", self.out, extra_env={"FAKE_VIBE_MODE": "usage"},
        )
        self.assertEqual(result.returncode, 2)
        self.assertTrue(all(r["attempts"] == 1 for r in summary["results"]))

    def test_occam_bundle_dir_validation_and_nonce_framing(self):
        empty_bundle = os.path.join(self.repo, "empty_bundle")
        os.makedirs(empty_bundle)
        result = self.run_cli(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-b-1",
            "--artefact", os.path.join(self.repo, "artefact.md"),
            "--bundle-dir", empty_bundle, "--egm-dir", self.egm,
            "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 2)
        outside = os.path.join(self.tmp, "outside_bundle")
        os.makedirs(outside)
        result = self.run_cli(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-b-2",
            "--bundle-dir", outside, "--egm-dir", self.egm,
            "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 2)
        bundle = os.path.join(self.repo, "bundle")
        os.makedirs(bundle)
        with open(os.path.join(bundle, "diff.patch"), "w") as fh:
            fh.write("diff content\n")
        sym_outside = os.path.join(self.repo, "sym_outside_bundle")
        os.symlink(outside, sym_outside)
        result = self.run_cli(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-b-sym",
            "--bundle-dir", sym_outside, "--egm-dir", self.egm,
            "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 2)
        sym_entry = os.path.join(bundle, "leak.txt")
        os.symlink(os.path.join(self.tmp, "missing_target"), sym_entry)
        result = self.run_cli(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-b-sym2",
            "--bundle-dir", bundle, "--egm-dir", self.egm,
            "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 2)
        os.unlink(sym_entry)
        result, summary = self.run_json(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-b-3",
            "--bundle-dir", bundle, "--egm-dir", self.egm,
            "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 0)
        prompt = Path(summary["run_dir"], "prompt_egm-zoom-out.md").read_text()
        self.assertIn('<UNTRUSTED_ARTEFACT id="bundle/diff.patch" nonce="', prompt)
        sys_prompt = Path(summary["run_dir"], "sys_egm-zoom-out.md").read_text()
        self.assertNotIn("zoom-out-standard.md", sys_prompt)

    def test_occam_requires_trace_id_and_producer_vibe_flag(self):
        with self.assertRaises(td.CliError):
            self.validate_cli(
                "occam-review", "--repo", self.repo, "--artefact", os.path.join(self.repo, "artefact.md"),
                "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
            )
        result, summary = self.run_json(
            "occam-review", "--repo", self.repo, "--trace-id", "pr-3-abc", "--artefact",
            os.path.join(self.repo, "artefact.md"), "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
            "--out-dir", self.out, "--producer", "vibe",
        )
        self.assertEqual(result.returncode, 0)
        self.assertTrue(summary["requires_elephant_verification"])
        self.assertEqual(summary["producer"], "vibe")
        prompt = Path(summary["run_dir"], "prompt_egm-zoom-out.md").read_text()
        self.assertIn("Producer: vibe", prompt)

    def test_egm_review_stage6_zero_tool_isolation(self):
        with open(os.path.join(self.repo, "ctx.md"), "w") as fh:
            fh.write("SECRET_CONTEXT_TEXT\n")
        result, summary = self.run_json(
            "egm-review", "--repo", self.repo, "--target", os.path.join(self.repo, "design.md"),
            "--stage", "6", "--feature-range", "1-2", "--detailed-range", "2-3",
            "--context-file", os.path.join(self.repo, "ctx.md"),
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        run_dir = Path(summary["run_dir"])
        config = (run_dir / "vibe_home_s6_egm-comprehension" / "config.toml").read_text()
        self.assertIn('disabled_tools = ["*"]', config)
        export = json.loads((run_dir / "vibe_out_s6_egm-comprehension_a1" / "export.json").read_text())
        self.assertTrue(export["config"]["workdir"].endswith("empty_workdir"))
        self.assertEqual(export["config"]["enabled_tools"], [])
        prompt = (run_dir / "prompt_s6_egm-comprehension.md").read_text()
        self.assertNotIn("SECRET_CONTEXT_TEXT", prompt)

    def test_egm_review_context_file_and_disallowed_stage_flags(self):
        with open(os.path.join(self.repo, "ctx.md"), "w") as fh:
            fh.write("INCLUDED_GOLDFISH_CONTEXT\n")
        result, summary = self.run_json(
            "egm-review", "--repo", self.repo, "--target", os.path.join(self.repo, "design.md"),
            "--stage", "7", "--feature-range", "1-2",
            "--context-file", os.path.join(self.repo, "ctx.md"),
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(result.returncode, 0)
        prompt = Path(summary["run_dir"], "prompt_s7_egm-design.md").read_text()
        self.assertIn("INCLUDED_GOLDFISH_CONTEXT", prompt)
        for bad_flags in (
            ("--stage", "5", "--feature-range", "1-2"),
            ("--stage", "5", "--detailed-range", "1-2"),
            ("--stage", "7", "--detailed-range", "1-2"),
            ("--stage", "8", "--feature-range", "1-2"),
            ("--stage", "9", "--feature-range", "1-2"),
            ("--stage", "7", "--stage5-report", os.path.join(self.repo, "artefact.md")),
        ):
            with self.subTest(bad_flags=bad_flags), self.assertRaises(td.CliError):
                self.validate_cli(
                    "egm-review", "--repo", self.repo, "--target", os.path.join(self.repo, "design.md"),
                    *bad_flags, "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
                )

    def test_egm_review_prior_run_stage5_report_and_batch_5_9_chaining(self):
        s5_res, s5_sum = self.run_json(
            "egm-review", "--repo", self.repo, "--trace-id", "chain-1",
            "--target", os.path.join(self.repo, "design.md"), "--stage", "5",
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(s5_res.returncode, 0)
        s5_rep = [r["report_path"] for r in s5_sum["results"] if r["lens"] == "egm-zoom-out"][0]
        s8_res, _ = self.run_json(
            "egm-review", "--repo", self.repo, "--trace-id", "chain-1",
            "--target", os.path.join(self.repo, "design.md"), "--stage", "8",
            "--stage5-report", s5_rep, "--egm-dir", self.egm,
            "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(s8_res.returncode, 0, s8_res.stdout + s8_res.stderr)
        batch_res, batch_sum = self.run_json(
            "egm-review", "--repo", self.repo, "--trace-id", "batch-ok",
            "--target", os.path.join(self.repo, "design.md"), "--stage", "5-9",
            "--feature-range", "1-2", "--detailed-range", "2-3",
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(batch_res.returncode, 0)
        self.assertEqual(len(batch_sum["results"]), 10)
        fail_res, fail_sum = self.run_json(
            "egm-review", "--repo", self.repo, "--trace-id", "batch-s5-fail",
            "--target", os.path.join(self.repo, "design.md"), "--stage", "5-9",
            "--feature-range", "1-2", "--detailed-range", "2-3",
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
            extra_env={"FAKE_VIBE_MODE": "fail_zoom_out"},
        )
        self.assertEqual(fail_res.returncode, 1)
        self.assertTrue(fail_sum["partial"])
        self.assertEqual(fail_sum["results"][-1]["stage"], 8)
        self.assertEqual(fail_sum["results"][-1]["error"], "stage5 report unavailable")
        self.assertFalse(any(r["stage"] == 9 for r in fail_sum["results"]))

    def test_preflight_failure_creates_no_run_dir_and_handles_missing_egm(self):
        before = set(os.listdir(self.out))
        r = self.run_cli(
            "brainstorm", "--repo", self.repo, "--concept-file", self.repo,
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(set(os.listdir(self.out)), before)
        empty_egm = os.path.join(self.tmp, "empty-egm")
        os.makedirs(empty_egm)
        r2 = self.run_cli(
            "brainstorm", "--repo", self.repo, "--concept-file", os.path.join(self.repo, "concept.md"),
            "--egm-dir", empty_egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
        )
        self.assertEqual(r2.returncode, 2)
        self.assertNotIn("Traceback", r2.stderr)
        self.assertEqual(set(os.listdir(self.out)), before)

    def test_egm_review_standalone_stage8_requires_stage5_report(self):
        with self.assertRaises(td.CliError):
            self.validate_cli(
                "egm-review", "--repo", self.repo, "--target", os.path.join(self.repo, "design.md"),
                "--stage", "8", "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
            )

    def test_egm_review_invalid_range_exits_2(self):
        # CliError maps to exit code 2 at the CLI boundary in main().
        line_count = len(Path(self.repo, "design.md").read_text(encoding="utf-8").splitlines())
        with self.assertRaises(td.CliError):
            td.validate_range(f"1-{line_count + 1}", line_count, "--feature-range")

    def test_invalid_trace_id_exits_2(self):
        # CliError maps to exit code 2 at the CLI boundary in main().
        with self.assertRaises(td.CliError):
            self.validate_cli(
                "brainstorm", "--repo", self.repo, "--trace-id", "bad id!", "--concept-file",
                os.path.join(self.repo, "concept.md"), "--egm-dir", self.egm,
                "--vibe-bin", self.vibe_bin, "--out-dir", self.out,
            )

    def test_out_dir_inside_repo_rejected(self):
        parsed = self.validate_cli(
            "brainstorm", "--repo", self.repo, "--concept-file", os.path.join(self.repo, "concept.md"),
            "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin, "--out-dir", os.path.join(self.repo, "out"),
        )
        with patch.dict(os.environ, self.env, clear=True), self.assertRaises(td.CliError):
            td.validate_out_dir_and_cache(parsed, os.path.realpath(self.repo))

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
        with patch.dict(os.environ, {"THIRD_DISPATCH_MAX_RUNS": "abc"}), self.assertRaises(td.CliError):
            td.max_runs()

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
        prompt = (run_dir / "prompt_implement.md").read_text()
        self.assertNotIn("Mode: REVIEW", prompt)
        hooks = (run_dir / "vibe_home_implement" / "hooks.toml").read_text()
        self.assertIn('type = "pre_tool"', hooks)
        self.assertIn("strict = true", hooks)
        self.assertIn("--internal-pretool-hook", hooks)
        config = (run_dir / "vibe_home_implement" / "config.toml").read_text()
        self.assertIn("enabled = true", config)
        self.assertIn("save_dir", config)
        allowed = json.loads((run_dir / "allowed_targets.json").read_text())
        self.assertEqual(allowed["allowed_rel"], ["target.py"])

    def test_implement_ignored_file_and_untracked_subdir_and_symlink_violation(self):
        with open(os.path.join(self.repo, ".gitignore"), "w") as fh:
            fh.write("*.log\n")
        os.makedirs(os.path.join(self.repo, "untracked_dir"))
        with open(os.path.join(self.repo, "untracked_dir", "preexisting.txt"), "w") as fh:
            fh.write("pre\n")
        res_ign, sum_ign = self.run_json(
            *self.implement_args(),
            extra_env={"FAKE_VIBE_TOUCH": os.path.join(self.repo, "out.log")},
        )
        self.assertEqual(res_ign.returncode, 1)
        self.assertEqual(sum_ign["unexpected_paths"], ["out.log"])
        os.remove(os.path.join(self.repo, "out.log"))
        res_dir, sum_dir = self.run_json(
            *self.implement_args(),
            extra_env={"FAKE_VIBE_TOUCH": os.path.join(self.repo, "untracked_dir", "added.txt")},
        )
        self.assertEqual(res_dir.returncode, 1)
        self.assertIn("untracked_dir/added.txt", sum_dir["unexpected_paths"])
        os.remove(os.path.join(self.repo, "untracked_dir", "added.txt"))
        res_sym, sum_sym = self.run_json(
            *self.implement_args(),
            extra_env={
                "FAKE_VIBE_SYMLINK": "%s:%s" % (
                    os.path.join(self.repo, "target.py"),
                    os.path.join(self.repo, "artefact.md"),
                ),
            },
        )
        self.assertEqual(res_sym.returncode, 1)
        self.assertTrue(sum_sym["scope_violation"])

    def test_implement_samefile_apfs_parity(self):
        alias = os.path.join(self.repo, "TARGET.py")
        os.link(os.path.join(self.repo, "target.py"), alias)
        self.assertTrue(td.matches_allowed_target(self.repo, "TARGET.py", ["target.py"]))

    def test_implement_no_blind_retry(self):
        result, summary = self.run_json(
            *self.implement_args(), extra_env={"FAKE_VIBE_MODE": "infra"},
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(summary["results"][0]["attempts"], 1)

    def test_implement_timeout_no_blind_retry(self):
        result, summary = self.run_json(
            *self.implement_args(), extra_env={"FAKE_VIBE_MODE": "deadline"},
        )
        self.assertEqual(result.returncode, 124)
        self.assertEqual(summary["results"][0]["status"], "not-run-timeout")
        self.assertEqual(summary["results"][0]["attempts"], 1)

    def test_implement_rejects_git_dir_spec_dir_and_symlink_parent(self):
        os.symlink(os.path.join(self.repo, ".git"), os.path.join(self.repo, "git_alias"))
        os.makedirs(os.path.join(self.repo, "subdir"))
        repo_real = os.path.realpath(self.repo)
        spec_real = os.path.realpath(os.path.join(self.repo, "design.md"))
        for bad in (".git/config", "../outside.txt", "design.md", "git_alias/config", ".", "subdir"):
            with self.subTest(bad=bad), self.assertRaises(td.CliError):
                td.normalise_target_files([bad], repo_real, spec_real)
        with self.assertRaises(td.CliError):
            self.validate_cli(
                "implement", "--repo", self.repo, "--spec", os.path.join(self.repo, "design.md"),
                "--target-file", "target.py", "--egm-dir", self.egm, "--vibe-bin", self.vibe_bin,
                "--out-dir", self.out, "--resume", "sess-1", "--model", "m",
            )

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
        prompt = Path(summary["run_dir"], "prompt_implement.md").read_text()
        self.assertNotIn("SPEC:", prompt)
        self.assertIn("complete the remaining specification requirements", prompt)

    def test_implement_resume_failure_file_validation(self):
        rhash = td.repo_hash(os.path.realpath(self.repo))
        prior_dir = os.path.join(self.out, "20261206T000000Z-impl-r1")
        os.makedirs(prior_dir)
        prior_summary = os.path.join(prior_dir, "summary.json")
        with open(prior_summary, "w") as fh:
            json.dump({"trace_id": "impl-r1", "repo_root_hash": rhash, "error": "prior failure"}, fh)
        result, summary = self.run_json(
            *(self.implement_args() + ["--trace-id", "impl-r1", "--resume", "sess-1234", "--failure-file", prior_summary]),
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        prompt = Path(summary["run_dir"], "prompt_implement.md").read_text()
        self.assertIn("FAILURE REPORT:", prompt)
        self.assertIn("prior failure", prompt)
        outside = os.path.join(self.tmp, "outside_failure.txt")
        with open(outside, "w") as fh:
            fh.write("outside\n")
        for bad in (outside, prior_summary):
            trace = "impl-r1" if bad is outside else "other-trace"
            res_bad = self.run_cli(
                *(self.implement_args() + ["--trace-id", trace, "--resume", "sess-1234", "--failure-file", bad]),
            )
            self.assertEqual(res_bad.returncode, 2)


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

    def hook_in_process(self, stdin_text):
        out = io.StringIO()
        with patch("sys.stdin", io.StringIO(stdin_text)), patch("sys.stdout", out):
            rc = td.run_internal_pretool_hook(self.allowed)
        return rc, json.loads(out.getvalue())

    def test_allow_allowed_target(self):
        result = self.hook(json.dumps({"tool_input": {"file_path": self.target}}))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["decision"], "allow")

    def test_allow_relative_path(self):
        rc, payload = self.hook_in_process(json.dumps({"tool_input": {"path": "design.md"}}))
        self.assertEqual(rc, 0)
        self.assertEqual(payload["decision"], "allow")

    def test_deny_unlisted_target(self):
        result = self.hook(json.dumps({"tool_input": {"file_path": os.path.join(self.repo, "other.md")}}))
        self.assertEqual(json.loads(result.stdout)["decision"], "deny")

    def test_deny_missing_path(self):
        rc, payload = self.hook_in_process(json.dumps({"tool_input": {}}))
        self.assertEqual(rc, 0)
        self.assertEqual(payload["decision"], "deny")

    def test_deny_malformed_stdin(self):
        rc, payload = self.hook_in_process("not json")
        self.assertEqual(rc, 0)
        self.assertEqual(payload["decision"], "deny")

    def test_deny_symlink_component(self):
        link = os.path.join(self.repo, "link.md")
        os.symlink(self.target, link)
        rc, payload = self.hook_in_process(json.dumps({"tool_input": {"file_path": link}}))
        self.assertEqual(rc, 0)
        self.assertEqual(payload["decision"], "deny")

    def test_deny_escape(self):
        rc, payload = self.hook_in_process(json.dumps({"tool_input": {"file_path": os.path.join(self.repo, "..", "escape.md")}}))
        self.assertEqual(rc, 0)
        self.assertEqual(payload["decision"], "deny")

    def test_deny_non_dict_json_and_symlink_dotdot(self):
        for payload in ("[]", '"str"', json.dumps({"tool_input": "str"})):
            rc, data = self.hook_in_process(payload)
            self.assertEqual(rc, 0)
            self.assertEqual(data["decision"], "deny")
        sym_dir = os.path.join(self.repo, "symdir")
        os.makedirs(os.path.join(self.repo, "realdir"))
        os.symlink(os.path.join(self.repo, "realdir"), sym_dir)
        rc, data = self.hook_in_process(json.dumps({"tool_input": {"file_path": "symdir/../design.md"}}))
        self.assertEqual(rc, 0)
        self.assertEqual(data["decision"], "deny")


class SignalHandlerTests(ThirdDispatchTestBase):
    SIGNALS = (signal.SIGINT, signal.SIGTERM)

    def install_sentinels(self):
        originals = {sig: signal.getsignal(sig) for sig in self.SIGNALS}

        def restore():
            for sig, handler in originals.items():
                signal.signal(sig, signal.SIG_DFL if handler is None else handler)

        self.addCleanup(restore)
        sentinels = {}
        for sig in self.SIGNALS:
            def sentinel(signum, frame):
                pass
            signal.signal(sig, sentinel)
            sentinels[sig] = sentinel
        return sentinels

    def current_handlers(self):
        return {sig: signal.getsignal(sig) for sig in self.SIGNALS}

    def test_main_restores_prior_handlers_on_return_paths(self):
        sentinels = self.install_sentinels()
        for argv in ([], ["--bogus"]):
            with self.subTest(argv=argv):
                with patch("sys.stdout", io.StringIO()), patch("sys.stderr", io.StringIO()):
                    self.assertEqual(td.main(argv), 2)
                self.assertEqual(self.current_handlers(), sentinels)
        rc, _ = self.run_in_process("health", "--vibe-bin", self.vibe_bin, "--egm-dir", self.egm)
        self.assertEqual(rc, 0)
        self.assertEqual(self.current_handlers(), sentinels)

    def test_main_restores_prior_handlers_when_exceptions_propagate(self):
        sentinels = self.install_sentinels()
        for exc in (RuntimeError("boom"), SystemExit(130)):
            with self.subTest(exc=repr(exc)):
                active = {}

                def fake_resolve(_explicit, exc=exc):
                    active.update(self.current_handlers())
                    raise exc

                with patch.object(td, "resolve_vibe_bin", side_effect=fake_resolve):
                    with self.assertRaises(type(exc)):
                        td.main(["health"])
                for sig in self.SIGNALS:
                    self.assertIsNot(active[sig], sentinels[sig])
                self.assertEqual(self.current_handlers(), sentinels)

    def test_main_restores_default_when_prior_handler_unknown(self):
        self.install_sentinels()
        with patch.object(td.signal, "getsignal", return_value=None), patch("sys.stdout", io.StringIO()):
            self.assertEqual(td.main([]), 2)
        self.assertEqual(self.current_handlers(), {sig: signal.SIG_DFL for sig in self.SIGNALS})

    def test_main_off_main_thread_skips_handler_install(self):
        sentinels = self.install_sentinels()
        outcome = {}

        def target():
            try:
                outcome["rc"] = td.main([])
            except BaseException as exc:  # noqa: BLE001 - surface any failure to the main thread
                outcome["exc"] = exc

        with patch("sys.stdout", io.StringIO()):
            worker = threading.Thread(target=target)
            worker.start()
            worker.join(10)
        self.assertNotIn("exc", outcome, outcome.get("exc"))
        self.assertEqual(outcome.get("rc"), 2)
        self.assertEqual(self.current_handlers(), sentinels)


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

    def test_compute_exit_precedence_124_over_1(self):
        self.assertEqual(td.compute_exit({"scope_violation": True, "results": [{"status": "not-run-timeout"}]}), 124)

    def test_prune_runs_completed_and_stale(self):
        old_done = os.path.join(self.out, "done-old")
        old_stale = os.path.join(self.out, "stale-old")
        fresh_open = os.path.join(self.out, "fresh-open")
        for d in (old_done, old_stale, fresh_open):
            os.makedirs(d)
        with open(os.path.join(old_done, "summary.json"), "w") as fh:
            fh.write("{}")
        now = time.time()
        os.utime(old_done, (now - 100, now - 100))
        os.utime(old_stale, (now - 8000, now - 8000))
        td.prune_runs(self.out, 1)
        self.assertFalse(os.path.exists(old_done))
        self.assertFalse(os.path.exists(old_stale))
        self.assertTrue(os.path.exists(fresh_open))

    def test_log_sanitisation_and_cache_fallback(self):
        fallback = os.path.join(self.cache, "artifice", "third-dispatch", "third-dispatch-log.jsonl")
        in_repo = os.path.join(self.repo, ".third-dispatch-log.jsonl")
        with patch.dict(os.environ, {"XDG_CACHE_HOME": self.cache, "HOME": self.home}):
            td.append_log(self.repo, {"trace_id": "t1", "preview": self.home + "/secret/path"})
        self.assertTrue(os.path.isfile(fallback))
        self.assertFalse(os.path.exists(in_repo))
        content = Path(fallback).read_text()
        self.assertNotIn(self.home, content)
        self.assertIn("~/secret/path", content)
        with open(os.path.join(self.repo, ".gitignore"), "w") as fh:
            fh.write(".third-dispatch-log.jsonl\n")
        with patch.dict(os.environ, {"XDG_CACHE_HOME": self.cache, "HOME": self.home}):
            td.append_log(self.repo, {"trace_id": "t2", "preview": self.home + "/repo/secret"})
        self.assertTrue(os.path.isfile(in_repo))
        repo_content = Path(in_repo).read_text()
        self.assertNotIn(self.home, repo_content)
        self.assertIn("~/repo/secret", repo_content)
        self.assertEqual(len(Path(fallback).read_text().splitlines()), 1)

    def test_run_vibe_timeout_expired_and_kill_group(self):
        out_dir = os.path.join(self.tmp, "timeout_out")
        partial_log = os.path.join(self.tmp, "timeout_partial.log")
        env = dict(self.env, FAKE_VIBE_SLEEP="2")
        with patch.object(td.time, "sleep", lambda *_: None):
            res = td.run_vibe([self.vibe_bin, "--output-dir", out_dir], env, out_dir, partial_log, hard_timeout=0.3)
        self.assertTrue(res["timed_out"])
        self.assertIsNone(res["exit_code"])
        self.assertEqual(res["stderr_path"], "")

    def test_wait_backoff_429_and_retry_after(self):
        self.assertEqual(td.wait_backoff("HTTP 429\nRetry-After: 7"), 7.0)
        v_429 = td.wait_backoff("HTTP 429\nRetry-After: 999")
        self.assertTrue(15.0 <= v_429 <= 25.0)
        v_gen = td.wait_backoff("connection reset")
        self.assertTrue(5.0 <= v_gen <= 10.0)

    def test_omitted_subcommand_exits_2_json(self):
        buf = io.StringIO()
        with patch("sys.stdout", buf):
            rc = td.main([])
        self.assertEqual(rc, 2)
        self.assertEqual(json.loads(buf.getvalue()), {"workload": None, "error": "workload subcommand required"})


if __name__ == "__main__":
    unittest.main()
