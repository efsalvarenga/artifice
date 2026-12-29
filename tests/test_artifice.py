"""Unit and black-box contract tests for Artifice scripts, adapters, and installer."""

import ast
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALLER = REPO_ROOT / "scripts" / "install_copilot.sh"
ANTIGRAVITY_INSTALLER = REPO_ROOT / "scripts" / "install_antigravity.sh"
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_review_dossier  # noqa: E402
import lint  # noqa: E402
import pr_checklist  # noqa: E402


class PrChecklistTests(unittest.TestCase):
    DESIGN = (
        "# Design\n\n## Technical Plan (Architecture)\n\n"
        "- glossary bullet that must NOT appear\n\n"
        "## Detailed Implementation Plan\n\n### Target Files\n\n"
        "1. `a.py` — **[Modify]**\n"
        "   - nested detail that must NOT appear\n"
        "2. `b.py` — **[Delete]**\n\n"
        "### Verification Plan\n\n* `./scripts/lint.sh`\n\n## Risks & Mitigations\n\n- none\n"
    )

    def test_generate_and_drift_check(self):
        items = pr_checklist.plan_items(self.DESIGN)
        self.assertEqual(items, ["`a.py` — **[Modify]**", "`b.py` — **[Delete]**"])
        markdown = pr_checklist.checklist_markdown(items)
        self.assertTrue(markdown.startswith("## Implementation Checklist\n\n- [ ] `a.py`"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            design = root / "design.md"
            design.write_text(self.DESIGN, encoding="utf-8")
            pr = root / "pr.md"
            pr.write_text("## Description\n\nx\n\n" + markdown + "\n## Verification\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(pr_checklist.main([str(design), "--check", str(pr)]), 0)
            pr.write_text("## Implementation Checklist\n\n- [x] `a.py` — **[Modify]**\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(pr_checklist.main([str(design), "--check", str(pr)]), 1)
            pr.write_text("## Implementation Checklist\n\n- [ ] `a.py` — **[Modify]**\n- [ ] extra step\n- [ ] `b.py` — **[Delete]**\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(pr_checklist.main([str(design), "--check", str(pr)]), 1)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(pr_checklist.main([str(root / "missing.md")]), 2)
            empty = root / "empty.md"
            empty.write_text("# No plan here\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(pr_checklist.main([str(empty)]), 2)
            bad = root / "bad.md"
            bad.write_bytes(b"# \xff\xfe not utf-8\n")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(pr_checklist.main([str(bad)]), 2)
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(pr_checklist.main([str(design)]), 0)
            self.assertIn("- [ ] `b.py`", out.getvalue())


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Resolve symlinks (e.g. macOS /var -> /private/var) to match installer pwd -P output.
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home dir"
        self.home.mkdir()

    def run_installer(self, *args, home=None, copilot_home=None, extra_env=None):
        env = {"PATH": os.environ["PATH"], "HOME": str(home if home is not None else self.home)}
        if copilot_home is not None:
            env["COPILOT_HOME"] = str(copilot_home)
        env.update(extra_env or {})
        return subprocess.run(
            ["bash", str(INSTALLER), *args],
            cwd=str(self.root), env=env, text=True, capture_output=True,
        )

    def test_cli_help_and_invalid_args(self):
        self.assertEqual(self.run_installer("--help").returncode, 0)
        self.assertEqual(self.run_installer("--unknown").returncode, 2)
        self.assertFalse((self.home / ".copilot").exists())

    def test_invalid_paths_rejected_without_writes(self):
        self.assertEqual(self.run_installer(home="relative/home").returncode, 1)
        self.assertEqual(self.run_installer(copilot_home="relative/copilot").returncode, 1)
        self.assertEqual(self.run_installer(copilot_home=self.home / ".local/share/artifice/sub").returncode, 1)
        self.assertEqual(self.run_installer(copilot_home=REPO_ROOT / "sub").returncode, 1)

    def test_check_install_and_idempotence(self):
        self.assertEqual(self.run_installer("--check").returncode, 1)
        self.assertFalse((self.home / ".local").exists())

        res = self.run_installer()
        self.assertEqual(res.returncode, 0, res.stderr)
        anchor = self.home / ".local/share/artifice"
        self.assertEqual(anchor.resolve(), REPO_ROOT.resolve())
        self.assertEqual((self.home / ".copilot/agents").resolve(), (REPO_ROOT / "integrations/copilot/agents").resolve())
        self.assertEqual((self.home / ".copilot/skills").resolve(), (REPO_ROOT / "skills").resolve())

        agents = self.home / ".copilot/agents"
        agents.unlink()
        agents.symlink_to(REPO_ROOT / "integrations/copilot/agents")
        self.assertEqual(self.run_installer("--check").returncode, 0)
        self.assertEqual(self.run_installer().returncode, 0)
        alias = self.home / "copilot alias"
        alias.symlink_to(self.home / ".copilot")
        self.assertEqual(self.run_installer("--check", copilot_home=alias).returncode, 0)

    def test_installed_skills_use_canonical_resource_bases(self):
        result = self.run_installer()
        self.assertEqual(result.returncode, 0, result.stderr)
        for registered in sorted((self.home / ".copilot/skills").iterdir()):
            entrypoint = registered / "SKILL.md"
            if not entrypoint.is_file():
                continue
            with self.subTest(skill=registered.name):
                canonical = registered.resolve()
                self.assertEqual(canonical, (REPO_ROOT / "skills" / registered.name).resolve())
                text = entrypoint.read_text(encoding="utf-8")
                self.assertIn(f"resolve links from `ARTIFICE_ROOT/skills/{registered.name}/`", text)
                for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
                    if not target.startswith("../"):
                        continue
                    resource = Path(os.path.normpath(canonical / target.split("#")[0]))
                    self.assertTrue(resource.is_file(), f"{registered.name}: {target}")

    def test_unresolvable_parent_fails_before_mutation(self):
        root = self.root
        denied = root / "denied parent"
        denied.mkdir()
        requested = denied / root.relative_to("/") / "misregistered copilot"
        bash_env = root / "bash_env"
        # Stub writes so even the regressed installer cannot touch the host.
        bash_env.write_text(
            'cd() {\n'
            '    if [[ "$1" == "$DENIED_PARENT" ]]; then\n'
            '        printf "Permission denied (simulated): %s\\n" "$1" >&2\n'
            '        return 1\n'
            '    fi\n'
            '    builtin cd "$@"\n'
            '}\n'
            'mkdir() { printf "unexpected mutation: mkdir\\n" >&2; }\n'
            'ln() { printf "unexpected mutation: ln\\n" >&2; }\n',
            encoding="utf-8",
        )
        for args in (("--check",), ()):
            with self.subTest(args=args):
                result = self.run_installer(
                    *args, copilot_home=requested,
                    extra_env={"BASH_ENV": str(bash_env), "DENIED_PARENT": str(denied)},
                )
                self.assertIn("Permission denied (simulated)", result.stderr)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertNotIn("unexpected mutation:", result.stderr)
                self.assertNotIn("missing:", result.stdout)
                self.assertNotIn("PASS:", result.stdout)
        self.assertFalse((self.home / ".local").exists())
        self.assertFalse((root / "misregistered copilot").exists())

    def test_conflicts_and_bad_parents_never_overwritten(self):
        existing = self.home / ".copilot/agents"
        existing.mkdir(parents=True)
        marker = existing / "keep.md"
        marker.write_text("user file\n", encoding="utf-8")

        res = self.run_installer()
        self.assertEqual(res.returncode, 1)
        self.assertIn("conflict:", res.stdout)
        self.assertTrue(marker.is_file())
        self.assertFalse((self.home / ".local/share/artifice").exists())

        bad_home = self.root / "bad_home"
        bad_home.mkdir()
        (bad_home / ".copilot").write_text("file not dir\n", encoding="utf-8")
        self.assertEqual(self.run_installer(home=bad_home).returncode, 1)

        broken_home = self.root / "broken_home"
        (broken_home / ".copilot").mkdir(parents=True)
        (broken_home / ".copilot/skills").symlink_to("/nonexistent/artifice/skills")
        self.assertEqual(self.run_installer(home=broken_home).returncode, 1)

    def test_missing_active_source_aborts_without_writes(self):
        checkout = self.root / "copilot-checkout"
        for d in ("agents", "integrations", "skills", "scripts", "rules"):
            shutil.copytree(REPO_ROOT / d, checkout / d, ignore=shutil.ignore_patterns("__pycache__"))
        stashed = self.root / "stashed-source"
        for rel in ("skills/third-dispatch/SKILL.md", "scripts/gh-bot", "scripts/mistral_ocr.py"):
            with self.subTest(missing=rel):
                target = checkout / rel
                os.replace(target, stashed)
                try:
                    home = self.root / ("home-" + rel.replace("/", "-"))
                    home.mkdir()
                    env = {"PATH": os.environ["PATH"], "HOME": str(home)}
                    res = subprocess.run(
                        ["bash", str(checkout / "scripts" / "install_copilot.sh")],
                        cwd=str(self.root), env=env, text=True, capture_output=True,
                    )
                finally:
                    os.replace(stashed, target)
                self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
                self.assertIn(rel, res.stderr)
                self.assertFalse((home / ".local").exists())
                self.assertFalse((home / ".copilot").exists())


class AntigravityInstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Resolve symlinks (e.g. macOS /var -> /private/var) to match installer pwd -P output.
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home dir"
        self.home.mkdir()

    def run_installer(self, *args, home=None, gemini_home=None, extra_env=None):
        env = {"PATH": os.environ["PATH"], "HOME": str(home if home is not None else self.home)}
        if gemini_home is not None:
            env["GEMINI_HOME"] = str(gemini_home)
        env.update(extra_env or {})
        return subprocess.run(
            ["bash", str(ANTIGRAVITY_INSTALLER), *args],
            cwd=str(self.root), env=env, text=True, capture_output=True,
        )

    def test_cli_help_and_invalid_args(self):
        self.assertEqual(self.run_installer("--help").returncode, 0)
        self.assertEqual(self.run_installer("--unknown").returncode, 2)
        self.assertFalse((self.home / ".gemini").exists())

    def test_check_install_and_idempotence(self):
        self.assertEqual(self.run_installer("--check").returncode, 1)
        res = self.run_installer()
        self.assertEqual(res.returncode, 0, res.stderr)
        anchor = self.home / ".local/share/artifice"
        self.assertEqual(anchor.resolve(), REPO_ROOT.resolve())
        self.assertEqual((self.home / ".gemini/config/agents").resolve(), (REPO_ROOT / "agents").resolve())
        self.assertEqual((self.home / ".gemini/config/skills").resolve(), (REPO_ROOT / "skills").resolve())
        skills_json = self.home / ".gemini/config/skills.json"
        self.assertTrue(skills_json.is_file())
        self.assertIn(str(anchor / "skills"), skills_json.read_text(encoding="utf-8"))
        # Idempotence: check should now pass
        self.assertEqual(self.run_installer("--check").returncode, 0)
        self.assertEqual(self.run_installer().returncode, 0)

    def test_conflicts_and_bad_parents_never_overwritten(self):
        existing = self.home / ".gemini/config/agents"
        existing.mkdir(parents=True)
        marker = existing / "keep.md"
        marker.write_text("user file\n", encoding="utf-8")

        res = self.run_installer()
        self.assertEqual(res.returncode, 1)
        self.assertIn("conflict:", res.stdout)
        self.assertTrue(marker.is_file())
        self.assertFalse((self.home / ".local/share/artifice").exists())

        bad_home = self.root / "bad_home"
        bad_home.mkdir()
        (bad_home / ".gemini").write_text("file not dir\n", encoding="utf-8")
        self.assertEqual(self.run_installer(home=bad_home).returncode, 1)

    def test_tilde_in_skills_json_triggers_conflict(self):
        self.assertEqual(self.run_installer().returncode, 0)
        skills_json = self.home / ".gemini/config/skills.json"
        skills_json.write_text('{"entries": [{"path": "~/.local/share/artifice/skills"}]}\n', encoding="utf-8")
        res = self.run_installer("--check")
        self.assertEqual(res.returncode, 1)
        self.assertIn("unresolved tilde", res.stdout)

    def test_skills_json_validation_fixtures(self):
        self.assertEqual(self.run_installer().returncode, 0)
        skills_json = self.home / ".gemini/config/skills.json"
        anchor_skills = str(self.home / ".local/share/artifice/skills")
        repo_skills = str(REPO_ROOT.resolve() / "skills")
        bad_payloads = (
            ("{not-json", "not valid JSON"),
            ("[]", "entries"),
            ('{"entries": "not-a-list"}', "entries"),
            ('{"entries": []}', "does not contain"),
            ('{"entries": [{}]}', "entry 0"),
            ('{"entries": [{"path": 123}]}', "entry 0"),
            ('{"entries": [{"path": ""}]}', "entry 0"),
            ('{"entries": [{"path": "   "}]}', "entry 0"),
            ('{"entries": [{"path": "/wrong/skills"}]}', "does not contain"),
            ('{"entries": [{"path": "relative/skills"}]}', "absolute path"),
            (json.dumps({"entries": [{"path": "relative/skills"}, {"path": anchor_skills}]}), "absolute path"),
            (json.dumps({"entries": [{"path": "   "}, {"path": anchor_skills}]}), "entry 0"),
        )
        for payload, expected_text in bad_payloads:
            with self.subTest(payload=payload):
                skills_json.write_text(payload, encoding="utf-8")
                res = self.run_installer("--check")
                self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
                self.assertIn("conflict:", res.stdout)
                self.assertIn(expected_text, res.stdout)

        # Non-UTF-8 bytes report a read/encoding error, not invalid JSON.
        skills_json.write_bytes(b"\xff\xfe")
        res = self.run_installer("--check")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("could not be read as UTF-8", res.stdout)

        # Dangling symlink and live symlink to valid JSON both report symlink conflict.
        valid_target = self.root / "external-skills.json"
        valid_target.write_text(json.dumps({"entries": [{"path": anchor_skills}]}), encoding="utf-8")
        for target in ("/nonexistent/skills.json", str(valid_target)):
            with self.subTest(symlink_target=target):
                skills_json.unlink()
                skills_json.symlink_to(target)
                res = self.run_installer("--check")
                self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
                self.assertIn("is a symlink", res.stdout)

        # Directory at skills.json reports non-regular-file conflict.
        skills_json.unlink()
        skills_json.mkdir()
        res = self.run_installer("--check")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("not a regular file", res.stdout)
        skills_json.rmdir()

        # Install mode also aborts with zero writes when skills.json conflicts.
        bad_home = self.root / "install-conflict-home"
        bad_config = bad_home / ".gemini/config"
        bad_config.mkdir(parents=True)
        (bad_config / "skills.json").write_text("{bad", encoding="utf-8")
        res = self.run_installer(home=bad_home)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertFalse((bad_home / ".local").exists())
        self.assertFalse((bad_config / "agents").exists())

        # Valid fixtures: multi-entry, repo_root/skills, trailing slash, and '~' in non-path field.
        for payload in (
            {"entries": [{"path": "/other/skills"}, {"path": anchor_skills}]},
            {"entries": [{"path": repo_skills}]},
            {"entries": [{"path": anchor_skills + "/"}]},
            {"entries": [{"path": anchor_skills, "note": "not a ~ path"}]},
        ):
            with self.subTest(valid_payload=payload):
                skills_json.write_text(json.dumps(payload), encoding="utf-8")
                res = self.run_installer("--check")
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertIn("correct-config:", res.stdout)

    def test_missing_active_source_aborts_without_writes(self):
        checkout = self.root / "agy-checkout"
        for d in ("agents", "integrations", "skills", "scripts", "rules"):
            shutil.copytree(REPO_ROOT / d, checkout / d, ignore=shutil.ignore_patterns("__pycache__"))
        stashed = self.root / "stashed-source"
        for rel in ("skills/ship-it/SKILL.md", "scripts/third-dispatch", "scripts/mistral_ocr.py"):
            with self.subTest(missing=rel):
                target = checkout / rel
                os.replace(target, stashed)
                try:
                    home = self.root / ("home-" + rel.replace("/", "-"))
                    home.mkdir()
                    env = {"PATH": os.environ["PATH"], "HOME": str(home)}
                    res = subprocess.run(
                        ["bash", str(checkout / "scripts" / "install_antigravity.sh")],
                        cwd=str(self.root), env=env, text=True, capture_output=True,
                    )
                finally:
                    os.replace(stashed, target)
                self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
                self.assertIn(rel, res.stderr)
                self.assertFalse((home / ".local").exists())
                self.assertFalse((home / ".gemini").exists())


class LintAndContractTests(unittest.TestCase):
    def test_adapter_scalars_frontmatter_and_cli(self):
        cases = (
            ("name", 0, ("code-author", "'code-author'", '"code-author"')),
            ("name", 1, ('"code-author', "'code-author\"", '""code-author""', '" code-author "')),
            ("description", 0, (
                "Review code.", '"Review code."', "'Review code.'",
                '"[Beta] Review code."', "'[Beta] Review code.'",
                '"# Review code."', "'# Review code.'", '"null"', "'null'",
                "'It''s valid.'", '"Say \\"review\\"."', "'\\n'",
                '"Review: code"', "'true'", '"42"', "Read https://example.com.",
            )),
            ("description", 1, (
                "", "null", "Null", "NULL", "~", '""', "''", '"   "', '"\\n"',
                '"Review code.', "'Review code.\"", '""Review code.""', '"\\q"',
                "[Beta]", "{review: code}", "# comment",
                "Review: code", "Review:", "*missing_alias", "&anchor Review",
                "!tag Review", "- Review", "? Review", "@Review", "`Review",
                "true", "false", "yes", "off", '"Review\x01code"',
            )),
            ("tools", 0, ('["read", \'search\', edit, execute, agent]',)),
            ("tools", 1, (
                '[read, search, edit, execute, "agent]',
                '[read, search, edit, execute, "agent\']',
                "[read, search, edit, execute, agent, agent]",
                "[read, search, edit, execute, web]",
            )),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            adapter = root / "integrations/copilot/agents/code-author.agent.md"
            adapter.parent.mkdir(parents=True)
            env = {"PATH": os.environ["PATH"], "HOME": tmp, "PYTHONDONTWRITEBYTECODE": "1"}
            # Black-box CLI smoke subset covering exit 0 (name) and exit 1 (description, tools).
            cli_smoke = {
                ("name", "code-author"),
                ("description", "Review: code"),
                ("tools", "[read, search, edit, execute, web]"),
            }
            for field, expected, values in cases:
                for value in values:
                    fields = {
                        "name": "code-author", "description": "Review code.",
                        "tools": "[read, search, edit, execute, agent]",
                    }
                    fields[field] = value
                    adapter.write_text(
                        "---\n" + "\n".join(f"{key}: {scalar}" for key, scalar in fields.items())
                        + "\n---\n\nRead `agents/code-author/agent.md`.\n", encoding="utf-8",
                    )
                    with redirect_stdout(io.StringIO()):
                        frontmatter = lint.check_yaml_frontmatter(tmp)
                    with self.subTest(field=field, value=value, interface="frontmatter"):
                        self.assertEqual(frontmatter, expected)
                    if (field, value) in cli_smoke:
                        cli = subprocess.run(
                            [sys.executable, str(REPO_ROOT / "scripts/lint.py"), tmp],
                            env=env, text=True, capture_output=True,
                        )
                        with self.subTest(field=field, value=value, interface="cli"):
                            self.assertEqual(cli.returncode, expected, cli.stderr)

    def test_wrapper_uses_effective_target_for_unit_suite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tooling = root / "tooling checkout"
            consumer = root / "consumer project"
            consumer.mkdir()
            scripts = tooling / "scripts"
            scripts.mkdir(parents=True)
            for name in ("lint.sh", "lint.py"):
                shutil.copyfile(REPO_ROOT / "scripts" / name, scripts / name)
            policy = tooling / "rules/global-agents.md"
            policy.parent.mkdir()
            policy.write_text("# Shared rules\n\nFixture policy.\n", encoding="utf-8")
            tests = tooling / "tests"
            tests.mkdir()
            (tests / "test_sentinel.py").write_text(
                "import pathlib, sys, unittest\n"
                "ROOT = pathlib.Path(__file__).resolve().parents[1]\n"
                "sys.path.insert(0, str(ROOT / 'scripts'))\n"
                "import lint\n"
                "class Sentinel(unittest.TestCase):\n"
                "    def test_tooling_budget(self):\n"
                "        print('TOOLING_SENTINEL')\n"
                "        self.assertEqual(lint.check_core_diet(str(ROOT)), 0)\n",
                encoding="utf-8",
            )
            skill = tooling / "skills/fixture/SKILL.md"
            skill.parent.mkdir(parents=True)
            header = "---\nname: fixture\ndescription: Fixture\n---\n\n"
            skill.write_text(header + "word " * 1001, encoding="utf-8")
            env = {"PATH": os.environ["PATH"], "HOME": tmp, "PYTHONDONTWRITEBYTECODE": "1"}

            def run(cwd, *args):
                return subprocess.run(
                    ["bash", str(scripts / "lint.sh"), *args], cwd=cwd,
                    env=env, text=True, capture_output=True,
                )

            omitted, explicit = run(consumer), run(consumer, ".")
            self.assertEqual(omitted.returncode, 0, omitted.stdout + omitted.stderr)
            self.assertEqual(
                (omitted.returncode, omitted.stdout, omitted.stderr),
                (explicit.returncode, explicit.stdout, explicit.stderr),
            )
            self.assertNotIn("TOOLING_SENTINEL", omitted.stdout)

            skill.write_text(header + "Within budget.\n", encoding="utf-8")
            alias = root / "tooling alias"
            alias.symlink_to(tooling)
            for cwd, args in (
                (consumer, (str(tooling),)), (consumer, (str(alias),)),
                (tooling, ()), (tooling, (".",)),
            ):
                with self.subTest(cwd=cwd, args=args):
                    result = run(cwd, *args)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn("TOOLING_SENTINEL", result.stdout)
            for flag, expected in (("--help", 0), ("-h", 0), ("--unknown", 2)):
                with self.subTest(flag=flag):
                    result = run(tooling, flag)
                    self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                    self.assertIn("usage:", result.stdout + result.stderr)
                    self.assertNotIn("TOOLING_SENTINEL", result.stdout)

    def test_live_repository_lints_cleanly_with_artifice_prompt_gate(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(lint.lint_repository(str(REPO_ROOT)), 0)
        self.assertIn("Canonical prompts are within the aggregate budget", out.getvalue())

    def test_case_variant_checkout_spelling_is_the_artifice_checkout(self):
        variant = REPO_ROOT.parent / REPO_ROOT.name.swapcase()
        if str(variant) == str(REPO_ROOT) or not variant.exists() or not os.path.samefile(variant, REPO_ROOT):
            self.skipTest("no case-variant spelling resolves to this checkout (case-sensitive filesystem)")
        self.assertTrue(lint.is_artifice_checkout(str(variant)))

    def test_artifice_prompt_budget_counts_every_canonical_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / "agents" / r / "agent.md" for r in ("a", "b", "c")]
            paths += [root / "skills" / s / "SKILL.md" for s in ("d", "e", "f", "third-dispatch")]
            for path in paths:
                path.parent.mkdir(parents=True)
                path.write_text("word " * 536, encoding="utf-8")
            # Six files hold 3,216 words, so only the seventh can tip the 3,750 aggregate cap.
            for words, expected in ((534, 0), (535, 1)):
                paths[-1].write_text("word " * words, encoding="utf-8")
                with self.subTest(words=words), redirect_stdout(io.StringIO()):
                    self.assertEqual(lint.check_artifice_prompts(tmp), expected)

    def test_artifice_prompt_home_paths_and_root_fallback(self):
        cases = (
            ("Clone into /Users/alice/repo.", 1),
            ("Clone into /home/alice/repo.", 1),
            ("Clone into `/Users/...` or `/home/<user>/repo`.", 0),
            ('```bash\npython3 "$ARTIFICE_ROOT/scripts/x.py"\n```', 1),
            ('Run `"${ARTIFICE_ROOT}/scripts/x.py"`.', 1),
            ('Run `"$ARTIFICE_ROOT"/scripts/x.py`.', 1),
            ('Run `"${ARTIFICE_ROOT:-/opt/artifice}/scripts/x.py"`.', 1),
            ('Run `"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/x.py"`.', 0),
            ('Run `"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/x.py"`, then `"$ARTIFICE_ROOT/scripts/y.py"`.', 1),
            ("See [x](../../scripts/x.py) under ARTIFICE_ROOT/scripts/.", 0),
        )
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skills/demo/SKILL.md"
            skill.parent.mkdir(parents=True)
            for text, expected in cases:
                skill.write_text(text + "\n", encoding="utf-8")
                with self.subTest(text=text), redirect_stdout(io.StringIO()):
                    self.assertEqual(lint.check_artifice_prompts(tmp), expected)

    def test_artifice_prompt_gate_runs_only_on_its_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tooling, consumer = root / "tooling checkout", root / "consumer project"
            (tooling / "scripts").mkdir(parents=True)
            shutil.copyfile(REPO_ROOT / "scripts/lint.py", tooling / "scripts/lint.py")
            policy = tooling / "rules/global-agents.md"
            policy.parent.mkdir()
            policy.write_text("# Shared rules\n\nFixture policy.\n", encoding="utf-8")
            # Five in-budget skills breach the aggregate cap, leak a home path and omit the fallback.
            body = 'Run `"$ARTIFICE_ROOT/scripts/x.py"` from /Users/alice/repo.\n\n' + "word " * 800 + "\n"
            for checkout in (tooling, consumer):
                for name in ("a", "b", "c", "d", "e"):
                    skill = checkout / "skills" / name / "SKILL.md"
                    skill.parent.mkdir(parents=True)
                    skill.write_text(f"---\nname: {name}\ndescription: Fixture\n---\n\n{body}", encoding="utf-8")
            alias = root / "tooling alias"
            alias.symlink_to(tooling)
            env = {"PATH": os.environ["PATH"], "HOME": tmp, "PYTHONDONTWRITEBYTECODE": "1"}
            labels = ("Canonical prompt budget exceeded", "Home path leakage", "ARTIFICE_ROOT fallback missing")

            def run(script, target):
                return subprocess.run(
                    [sys.executable, str(script), str(target)], env=env, text=True, capture_output=True,
                )

            result = run(REPO_ROOT / "scripts/lint.py", consumer)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(f"Skipped (target is not the checkout containing this lint.py: {REPO_ROOT}).", result.stdout)
            for label in labels:
                self.assertNotIn(label, result.stdout)
            for target in (tooling, alias):
                with self.subTest(target=target.name):
                    result = run(tooling / "scripts/lint.py", target)
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    for label in labels:
                        self.assertIn(label, result.stdout)

            for name in ("a", "b", "c", "d", "e"):
                (tooling / "skills" / name / "SKILL.md").write_text(
                    f"---\nname: {name}\ndescription: Fixture\n---\n\nFine.\n", encoding="utf-8",
                )
            broken = tooling / "skills/a/SKILL.md"
            broken.write_bytes(b"---\nname: a\ndescription: Fixture\n---\n\n\xff\xfe\n")
            # Root ignores mode bits, so only non-root runs can exercise an unreadable file.
            for mode in (0o644, 0) if os.geteuid() else (0o644,):
                broken.chmod(mode)
                try:
                    with self.subTest(mode=oct(mode)):
                        result = run(tooling / "scripts/lint.py", tooling)
                        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                        self.assertNotIn("Traceback", result.stderr)
                        self.assertEqual(result.stdout.count("read error"), 1, result.stdout)
                        self.assertIn("Canonical prompt audit unverified", result.stdout)
                        self.assertNotIn("within the aggregate budget", result.stdout)
                        if mode:  # Gates 1-2 decode leniently, so only the canonical read counts.
                            self.assertIn("FAILED WITH 1 ERROR(S)", result.stdout)
                finally:
                    broken.chmod(0o644)

    def test_adapter_diet_and_bash_validation(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(lint.check_copilot_adapter(
                "integrations/copilot/agents/code-author.agent.md",
                ["name: code-author", "description: Valid", "tools: [read, search, edit, execute, agent]", "model: gpt-5"],
                "Read `agents/code-author/agent.md`.",
            ), 1)
            self.assertEqual(lint.check_copilot_adapter(
                "integrations/copilot/agents/code-author.agent.md",
                ["name: code-author", "description: Valid", "tools: [read, search, edit, execute, agent]"],
                "Read `agents/code-reviewer/agent.md`.",
            ), 1)
            self.assertEqual(lint.check_copilot_adapter(
                "integrations/copilot/agents/code-author.agent.md",
                ["name: code-author", "  description: Invalid indentation", "tools: [read, search, edit, execute, agent]"],
                "Read `agents/code-author/agent.md`.",
            ), 1)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "skills/demo/SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text("word " * 1001, encoding="utf-8")
            bad_sh = root / "scripts/broken.sh"
            bad_sh.parent.mkdir(parents=True)
            bad_sh.write_text("#!/usr/bin/env bash\nif [\n", encoding="utf-8")
            with patch.object(lint, "GLOBAL_AGENTS_MD", None), redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_core_diet(str(root)), 1)
                self.assertEqual(lint.check_bash_syntax(str(root)), 1)

    def test_agent_frontmatter_rejects_duplicate_aliased_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            agent = root / "agents/demo/agent.md"
            agent.parent.mkdir(parents=True)
            header = "---\nname: demo\ndescription: Demo.\ntools:\n"
            body = "---\n\n# Demo\n"
            agent.write_text(
                header + "    - read_file\n    - grep_search\n" + body, encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 0)
            agent.write_text(
                header + "    - view_file\n    - read_file\n" + body, encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                header + "    - read_file\n    - read_file\n" + body, encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                "---\nname: demo\ndescription: Demo.\ntools: [view_file, read_file]\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                "---\nname: demo\ndescription: Demo.\ntools: [view_file, read_file] # main tools\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                "---\nname: demo\ndescription: Demo.\ntools: [view_file,\n  read_file]\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                "---\nname: demo\ndescription: >-\n  tools: [view_file, read_file]\ntools:\n    - read_file\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 0)
            agent.write_text(
                "---\nname: demo\ndescription: Demo.\ntools: [\"x]\", view_file, read_file]\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                "---\nname: demo\ndescription: Demo.\ntools: [view_file, read_file\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                "---\nname: demo\ndescription: Demo.\ntools:\n  [view_file, read_file]\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                "---\nname: demo\ndescription: Demo.\ntools:\n-\n- view_file\n- read_file\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                "---\nname: demo\ndescription: Demo.\ntools: [\"a\\\"]\", view_file, read_file]\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                "---\nname: demo\ndescription: Demo.\n\"tools\": [view_file, read_file]\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                "---\nname: demo\ndescription: Demo.\ntools : [view_file, read_file]\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)
            agent.write_text(
                "---\nname: demo\ndescription: Demo.\ntools: [view_file, # note\n  read_file]\n---\n\n# Demo\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_yaml_frontmatter(tmp), 1)

    def test_adapter_line_ceiling(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ok = root / "integrations/copilot/agents/ok.agent.md"
            ok.parent.mkdir(parents=True)
            ok.write_text("---\nname: ok\n---\n" + "line\n" * 50, encoding="utf-8")
            with patch.object(lint, "GLOBAL_AGENTS_MD", None), redirect_stdout(io.StringIO()):
                self.assertEqual(lint.check_core_diet(str(root)), 0)
            big = ok.parent / "big.agent.md"
            big.write_text("---\nname: big\n---\n" + "line\n" * 61, encoding="utf-8")
            out = io.StringIO()
            with patch.object(lint, "GLOBAL_AGENTS_MD", None), redirect_stdout(out):
                self.assertEqual(lint.check_core_diet(str(root)), 1)
            lines = out.getvalue().splitlines()
            self.assertTrue(any("Adapter diet exceeded" in line and "big.agent.md" in line for line in lines))
            self.assertFalse(any("Adapter diet exceeded" in line and "ok.agent.md" in line for line in lines))


    def test_lint_allows_upstream_egm_design_doc_without_legacy_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            designs = root / "docs" / "designs"
            designs.mkdir(parents=True)
            (designs / "001_sample.md").write_text(
                "# Sample Upstream EGM Design\n"
                "\n"
                "## Overview\n"
                "\n"
                "Upstream-formatted design document without legacy numbered sections.\n"
                "\n"
                "## Goals\n"
                "\n"
                "* Deliver the feature.\n",
                encoding="utf-8",
            )
            with patch.object(lint, "GLOBAL_AGENTS_MD", None):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(lint.lint_repository(str(root)), 0)

    def test_design_lifecycle_registry_links_every_design(self):
        designs = REPO_ROOT / "docs" / "designs"
        on_disk = {p.name for p in designs.glob("[0-9][0-9][0-9]_*.md")}
        registry = designs / "README.md"
        self.assertTrue(registry.is_file(), "docs/designs/README.md lifecycle registry is missing")
        text = registry.read_text(encoding="utf-8")
        rows = re.findall(r"^\|\s*\[([0-9]{3})\]\((?:\./)?(([0-9]{3})_[^)#\s]+)\)", text, re.MULTILINE)
        self.assertTrue(on_disk)
        self.assertEqual(sorted(target for _, target, _ in rows), sorted(on_disk))
        for label, target, prefix in rows:
            self.assertEqual(label, prefix, f"row [{label}] links {target}")

    def test_build_review_dossier_omits_spec_invariant_scraper(self):
        self.assertFalse(hasattr(build_review_dossier, "extract_spec_invariants"))
        self.assertFalse(hasattr(build_review_dossier, "find_decisions_file"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "AGENTS.md").write_text(
                "# Rules\n"
                "\n"
                "* **Rule one:** Be deterministic.\n"
                "* **Rule two:** Be lean.\n",
                encoding="utf-8",
            )
            designs = root / "docs" / "designs"
            designs.mkdir(parents=True)
            (designs / "001_legacy.md").write_text(
                "# Legacy Spec\n"
                "\n"
                "## 4. Invariants & Rules\n"
                "\n"
                "* legacy scraper bait invariant\n",
                encoding="utf-8",
            )
            dossier = build_review_dossier.build_dossier(str(root))
            self.assertIn("Rule one", dossier)
            self.assertNotIn("legacy scraper bait invariant", dossier)
            self.assertNotIn("Spec (", dossier)
            self.assertNotIn("Narrative Sovereignty", dossier)
            self.assertNotIn("world lore", dossier)

    def test_build_review_dossier_repo_agnostic_discovery_and_conditional_lore(self):
        # Live artifice checkout: real invariants from rules/global-agents.md, <= 40 lines, zero RPG lore.
        live = build_review_dossier.build_dossier(str(REPO_ROOT))
        self.assertLessEqual(len(live.splitlines()), 40)
        self.assertIn("Discovered rule sources: rules/global-agents.md", live)
        self.assertLess(live.index("Discovered rule sources:"), live.index("> Directives:"))
        self.assertIn("**Approval & Git:**", live)
        self.assertIn("**Commit Provenance:**", live)
        self.assertNotIn("Git Operations (artifice):", live)
        self.assertNotIn("Narrative Sovereignty", live)
        self.assertNotIn("world lore", live)

        # CLI rejects retired --files flag cleanly and succeeds with exit 0 on a valid root.
        cli = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts/build_review_dossier.py"), str(REPO_ROOT), "--files", "a.py"],
            text=True, capture_output=True,
        )
        self.assertEqual(cli.returncode, 2)
        self.assertIn("--files", cli.stderr)
        cli_ok = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts/build_review_dossier.py"), str(REPO_ROOT)],
            text=True, capture_output=True,
        )
        self.assertEqual(cli_ok.returncode, 0, cli_ok.stderr)
        self.assertIn("Repository Invariant Dossier:", cli_ok.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Hardcoded sibling repo names receive no special-case branches; no-Git repo gets neutral fallback.
            for name in ("arete-app", "emergent-sim"):
                sibling = root / name
                sibling.mkdir()
                out = build_review_dossier.build_dossier(str(sibling))
                self.assertNotIn("Data Integrity (arete)", out)
                self.assertNotIn("Git Boundary (arete)", out)
                self.assertNotIn("Simulation Decoupling (emergent)", out)
                self.assertNotIn("Lore Placeholders (emergent)", out)
                self.assertNotIn("Narrative Sovereignty", out)
                self.assertIn(f"Git Operations ({name}):", out)
                self.assertIn("Follow active permissions", out)

            # Full 6-location scan/emission order incl. .agents/AGENTS.md, hyphenated lore trigger, and Git suppression.
            proj = root / "narrative-repo"
            (proj / ".agents" / "rules").mkdir(parents=True)
            (proj / ".github").mkdir(parents=True)
            (proj / "rules").mkdir(parents=True)
            (proj / "AGENTS.md").write_text("# Root\n\n* **Primary rule:** First.\n", encoding="utf-8")
            (proj / ".agents" / "AGENTS.md").write_text("# Agents\n\n* **Nested rule:** Nested.\n", encoding="utf-8")
            (proj / ".agents" / "rules" / "02-second.md").write_text(
                "# Lore\n\nRespect human creative-lore constraints and git hygiene.\n\n* **Second rule:** B.\n",
                encoding="utf-8",
            )
            (proj / ".agents" / "rules" / "01-first.md").write_text("# First\n\n* **Alpha rule:** A.\n", encoding="utf-8")
            (proj / ".github" / "copilot-instructions.md").write_text("# Copilot\n\n* **Copilot rule:** C.\n", encoding="utf-8")
            (proj / "GEMINI.md").write_text("# Gemini\n\n* **Gemini rule:** G.\n", encoding="utf-8")
            (proj / "rules" / "global-agents.md").write_text("# Global\n\n* **Global rule:** Z.\n", encoding="utf-8")

            dossier = build_review_dossier.build_dossier(str(proj))
            self.assertLessEqual(len(dossier.splitlines()), 40)
            self.assertIn("Narrative Sovereignty", dossier)
            self.assertNotIn("Git Operations (narrative-repo):", dossier)
            order = [
                "Primary rule",
                "Nested rule",
                "Alpha rule",
                "Second rule",
                "Copilot rule",
                "Gemini rule",
                "Global rule",
            ]
            positions = [dossier.index(label) for label in order]
            self.assertEqual(positions, sorted(positions))

            # Symlink dedup in-repo and rejection of out-of-repo symlink targets.
            outside = root / "outside.md"
            outside.write_text("# Secret\n\n* **Leaked rule:** No.\n", encoding="utf-8")
            sym_repo = root / "symlink-repo"
            (sym_repo / ".agents" / "rules").mkdir(parents=True)
            real_rule = sym_repo / "AGENTS.md"
            real_rule.write_text("# Root\n\n* **Real rule:** Keep once.\n", encoding="utf-8")
            (sym_repo / ".agents" / "rules" / "01-dup.md").symlink_to(real_rule)
            (sym_repo / ".agents" / "rules" / "02-escape.md").symlink_to(outside)
            sym_dossier = build_review_dossier.build_dossier(str(sym_repo))
            self.assertEqual(sym_dossier.count("**Real rule:**"), 1)
            self.assertNotIn("Leaked rule", sym_dossier)

            # Cross-file dedup normalises '- **' vs '* **' before applying per-file (8) and total (12) caps.
            cap_repo = root / "cap-repo"
            (cap_repo / ".agents" / "rules").mkdir(parents=True)
            first_bullets = "\n".join(f"- **Item {i}:** val." for i in range(1, 11))
            second_bullets = "\n".join(
                [f"* **Item {i}:**  val." for i in range(1, 6)]
                + [f"* **Extra {i}:** val." for i in range(1, 8)]
            )
            (cap_repo / "AGENTS.md").write_text(f"# A\n\n{first_bullets}\n", encoding="utf-8")
            (cap_repo / ".agents" / "rules" / "01-b.md").write_text(f"# B\n\n{second_bullets}\n", encoding="utf-8")
            cap_dossier = build_review_dossier.build_dossier(str(cap_repo))
            bullet_lines = [line for line in cap_dossier.splitlines() if line.startswith("* **Item ") or line.startswith("* **Extra ")]
            self.assertEqual(len(bullet_lines), 12)
            self.assertEqual(sum(1 for line in bullet_lines if line.startswith("* **Item ")), 8)
            self.assertEqual(sum(1 for line in bullet_lines if line.startswith("* **Extra ")), 4)

            # Fenced code blocks, HTML comments, and negated lore phrases do not trigger invariants or lore.
            noise_repo = root / "noise-repo"
            noise_repo.mkdir()
            (noise_repo / "AGENTS.md").write_text(
                "# Noise\n\n"
                "## Data Models\n\nDatabase schema notes.\n\n"
                "This repo has no narrative-sovereignty rules and does not involve worldbuilding.\n\n"
                "```markdown\n* **Fake rule:** inside fence.\nRespect creative-lore.\n```\n\n"
                "<!-- * **Comment rule:** hidden. worldbuilding -->\n",
                encoding="utf-8",
            )
            noise_dossier = build_review_dossier.build_dossier(str(noise_repo))
            self.assertNotIn("Data Models", noise_dossier)
            self.assertNotIn("Fake rule", noise_dossier)
            self.assertNotIn("Comment rule", noise_dossier)
            self.assertNotIn("Narrative Sovereignty", noise_dossier)

            # Unreadable rule file logs a warning to stderr and is skipped consistently.
            unreadable_repo = root / "unreadable-repo"
            unreadable_repo.mkdir()
            blocked = unreadable_repo / "AGENTS.md"
            blocked.write_text("# Lore\n\nRespect worldbuilding.\n\n* **Hidden:** x.\n", encoding="utf-8")
            os.chmod(blocked, 0o000)
            try:
                if os.access(blocked, os.R_OK):
                    self.skipTest("Filesystem permits reading chmod 000 files")
                buf = io.StringIO()
                with redirect_stderr(buf):
                    unreadable_dossier = build_review_dossier.build_dossier(str(unreadable_repo))
                self.assertIn("Warning:", buf.getvalue())
                self.assertNotIn("Narrative Sovereignty", unreadable_dossier)
                self.assertNotIn("Hidden", unreadable_dossier)
                self.assertNotIn("Discovered rule sources:", unreadable_dossier)
            finally:
                os.chmod(blocked, 0o600)

    def test_find_markdown_files_includes_github_and_skips_forbidden_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kept = (
                root / ".github" / "PULL_REQUEST_TEMPLATE.md",
                root / "node_modules_docs" / "valid.md",
            )
            skipped = root / ".git" / "bad.md"
            for path in kept:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("# Heading\n\nValid.\n", encoding="utf-8")
            skipped.parent.mkdir(parents=True, exist_ok=True)
            skipped.write_text("# Heading\n\nSkipped.\n", encoding="utf-8")
            files = lint.find_markdown_files(str(root))
            for path in kept:
                self.assertIn(str(path), files)
            self.assertNotIn(str(skipped), files)

class GlobalAgentsPathTests(unittest.TestCase):
    """Tests for GLOBAL_AGENTS_PATH environment variable configuration."""

    def test_global_agents_path_env_var_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom_path = Path(tmp) / "custom" / "AGENTS.md"
            custom_path.parent.mkdir(parents=True)
            custom_path.write_text("word " * 100, encoding="utf-8")

            with patch.dict(os.environ, {"GLOBAL_AGENTS_PATH": str(custom_path)}):
                with patch.object(lint, "GLOBAL_AGENTS_MD", str(custom_path)):
                    with redirect_stdout(io.StringIO()):
                        result = lint.check_core_diet(tmp)
                    self.assertEqual(result, 0)

    def test_canonical_policy_used_without_a_personal_file(self):
        with tempfile.TemporaryDirectory() as consumer, patch.dict(os.environ, {}, clear=True):
            with patch.object(lint, "GLOBAL_AGENTS_MD", None):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(lint.check_core_diet(consumer), 0)


class BashSyntaxRecursiveTests(unittest.TestCase):
    """Tests for recursive bash syntax checking across repository."""

    def test_check_bash_syntax_recursive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Create valid .sh files in various locations
            (root / "scripts").mkdir(parents=True)
            (root / "scripts" / "valid.sh").write_text("#!/usr/bin/env bash\necho 'hello'\n", encoding="utf-8")

            (root / "tests").mkdir(parents=True)
            (root / "tests" / "test.sh").write_text("#!/usr/bin/env bash\necho 'test'\n", encoding="utf-8")

            # Create valid .sh file in subdirectory
            (root / "subdir" / "nested.sh").parent.mkdir(parents=True)
            (root / "subdir" / "nested.sh").write_text("#!/usr/bin/env bash\necho 'nested'\n", encoding="utf-8")

            # Create invalid .sh file
            (root / "scripts" / "invalid.sh").write_text("#!/usr/bin/env bash\nif [\n", encoding="utf-8")

            with redirect_stdout(io.StringIO()):
                errors = lint.check_bash_syntax(str(root))
            self.assertEqual(errors, 1)

    def test_check_bash_syntax_skips_forbidden_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Create .sh files in forbidden directories
            (root / ".git").mkdir(parents=True)
            (root / ".git" / "hooks" / "pre-commit.sh").parent.mkdir(parents=True)
            (root / ".git" / "hooks" / "pre-commit.sh").write_text("#!/usr/bin/env bash\nif [\n", encoding="utf-8")

            (root / "node_modules").mkdir(parents=True)
            (root / "node_modules" / "package" / "script.sh").parent.mkdir(parents=True)
            (root / "node_modules" / "package" / "script.sh").write_text("#!/usr/bin/env bash\nif [\n", encoding="utf-8")

            (root / ".system_generated").mkdir(parents=True)
            (root / ".system_generated" / "generated.sh").write_text("#!/usr/bin/env bash\nif [\n", encoding="utf-8")

            # Create valid .sh file outside forbidden dirs
            (root / "scripts" / "valid.sh").parent.mkdir(parents=True)
            (root / "scripts" / "valid.sh").write_text("#!/usr/bin/env bash\necho 'valid'\n", encoding="utf-8")

            with redirect_stdout(io.StringIO()):
                errors = lint.check_bash_syntax(str(root))
            # All .sh files in forbidden dirs should be skipped, so no errors
            self.assertEqual(errors, 0)

    def test_check_bash_syntax_lints_extensionless_bash_scripts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "scripts"
            scripts.mkdir()
            (scripts / "good-wrapper").write_text("#!/usr/bin/env bash\necho ok\n", encoding="utf-8")
            (scripts / "good-flags").write_text("#!/bin/bash -e\necho ok\n", encoding="utf-8")
            (scripts / "bad-wrapper").write_text("#!/usr/bin/env bash\nif [\n", encoding="utf-8")
            (scripts / "not-bash").write_text("#!/usr/bin/env bashful\nif [\n", encoding="utf-8")
            (scripts / "python-tool").write_text("#!/usr/bin/env python3\nif True:\n    pass\n", encoding="utf-8")

            with redirect_stdout(io.StringIO()):
                errors = lint.check_bash_syntax(str(root))
            self.assertEqual(errors, 1)


class PythonCompatibilityTests(unittest.TestCase):
    """Tests ensuring Python 3.8+ syntax and eager-annotation compatibility."""

    @staticmethod
    def _python_38_compat_errors(source: str, filename: str) -> list:
        """Return Python 3.8 compatibility errors for syntax and eager type hints."""
        try:
            tree = ast.parse(source, filename=filename, feature_version=(3, 8))
        except SyntaxError as exc:
            return [f"{filename}:{exc.lineno}: Python 3.8 SyntaxError: {exc.msg}"]

        has_future = any(
            isinstance(node, ast.ImportFrom)
            and node.module == "__future__"
            and any(alias.name == "annotations" for alias in node.names)
            for node in tree.body
        )
        errors = []
        pep585_names = {"list", "dict", "set", "tuple", "frozenset", "type"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in {"isinstance", "issubclass"} and len(node.args) >= 2:
                    if any(
                        isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitOr)
                        for sub in ast.walk(node.args[1])
                    ):
                        errors.append(
                            f"{filename}:{node.lineno}: PEP 604 runtime union in {node.func.id}() requires Python 3.10+"
                        )
            if has_future:
                continue
            annotations = []
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                annotations.append(node.returns)
                arg_nodes = list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs)
                if node.args.vararg is not None:
                    arg_nodes.append(node.args.vararg)
                if node.args.kwarg is not None:
                    arg_nodes.append(node.args.kwarg)
                annotations.extend(arg.annotation for arg in arg_nodes)
            elif isinstance(node, ast.AnnAssign):
                annotations.append(node.annotation)
            for ann in annotations:
                if ann is None:
                    continue
                for sub in ast.walk(ann):
                    if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitOr):
                        errors.append(
                            f"{filename}:{sub.lineno}: PEP 604 union annotation without 'from __future__ import annotations'"
                        )
                    elif isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name) and sub.value.id in pep585_names:
                        errors.append(
                            f"{filename}:{sub.lineno}: PEP 585 '{sub.value.id}[...]' annotation without 'from __future__ import annotations'"
                        )
        return errors

    def test_python_38_syntax_and_annotation_compatibility(self):
        self.assertTrue(self._python_38_compat_errors("def f(x: int | str) -> None:\n    pass\n", "bad604.py"))
        self.assertTrue(self._python_38_compat_errors("def f(x: list[str]) -> None:\n    pass\n", "bad585.py"))
        self.assertTrue(
            self._python_38_compat_errors(
                "from __future__ import annotations\ndef f(x):\n    return isinstance(x, int | str)\n",
                "badruntime.py",
            )
        )
        self.assertEqual(
            self._python_38_compat_errors(
                "from __future__ import annotations\ndef f(x: list[str]) -> str | None:\n    return None\n",
                "good.py",
            ),
            [],
        )

        failures = []
        for directory in (REPO_ROOT / "scripts", REPO_ROOT / "tests"):
            for path in sorted(directory.glob("*.py")):
                failures.extend(
                    self._python_38_compat_errors(
                        path.read_text(encoding="utf-8"),
                        str(path.relative_to(REPO_ROOT)),
                    )
                )
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
