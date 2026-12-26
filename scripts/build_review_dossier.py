#!/usr/bin/env python3
"""build_review_dossier.py - Repository Invariant Dossier Generator.

Compiles a compact markdown digest (<= 40 lines) of repository governance,
architectural boundaries, and discovered project rules for code review streams.
"""

from __future__ import annotations

import argparse
import os
import re

MAX_DOSSIER_LINES = 40
MAX_INVARIANTS = 12
MAX_PER_FILE_INVARIANTS = 8

HEADING_KEYWORDS = (
    "git",
    "boundary",
    "integrity",
    "lore",
    "sovereignty",
    "language",
    "scope",
    "approval",
    "verification",
    "provenance",
    "writing",
    "behaviour",
    "models",
    "resources",
)

NARRATIVE_SOVEREIGNTY_RE = re.compile(
    r"\b(?:narrative\s+sovereignty|worldbuilding|world\s+lore|creative\s+lore)\b",
    re.IGNORECASE,
)


def find_repo_rule_files(repo_root: str) -> list[str]:
    """Return existing repository rule files in deterministic precedence order."""
    candidates = [
        os.path.join(repo_root, "AGENTS.md"),
        os.path.join(repo_root, ".agents", "AGENTS.md"),
    ]
    rules_dir = os.path.join(repo_root, ".agents", "rules")
    if os.path.isdir(rules_dir):
        for entry in sorted(os.listdir(rules_dir)):
            if entry.endswith(".md"):
                candidates.append(os.path.join(rules_dir, entry))
    candidates.extend([
        os.path.join(repo_root, ".github", "copilot-instructions.md"),
        os.path.join(repo_root, "GEMINI.md"),
        os.path.join(repo_root, "rules", "global-agents.md"),
    ])

    found = []
    seen = set()
    for path in candidates:
        if os.path.isfile(path):
            real = os.path.realpath(path)
            if real not in seen:
                seen.add(real)
                found.append(path)
    return found


def extract_invariants(rule_file: str) -> list[str]:
    """Extract concise rule bullets and governance headings from a rule file."""
    if not rule_file or not os.path.isfile(rule_file):
        return []

    with open(rule_file, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()

    extracted = []
    for line in lines:
        stripped = line.strip()
        if (stripped.startswith("- **") or stripped.startswith("* **")) and len(stripped) < 160:
            extracted.append(stripped)
        elif stripped.startswith("## ") and any(kw in stripped.lower() for kw in HEADING_KEYWORDS):
            extracted.append(f"Constraint: {stripped[3:].strip()}")

    return extracted[:MAX_PER_FILE_INVARIANTS]


def _declares_narrative_sovereignty(rule_files: list[str]) -> bool:
    for path in rule_files:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                if NARRATIVE_SOVEREIGNTY_RE.search(fh.read()):
                    return True
        except OSError:
            continue
    return False


def _format_bullet(item: str) -> str:
    if item.startswith("- ") or item.startswith("* "):
        return item
    return f"* {item}"


def build_dossier(repo_root: str) -> str:
    """Compile a <= 40-line invariant dossier for the target repository."""
    abs_root = os.path.abspath(repo_root)
    repo_name = os.path.basename(abs_root)
    rule_files = find_repo_rule_files(abs_root)

    dossier_lines = [
        f"### Repository Invariant Dossier: {repo_name}",
        "",
        "> Directives: The following constraints represent intentional architectural and governance invariants for this repository. Do NOT flag adherence to these rules as defects or anti-patterns.",
        "",
        "* **Language:** 100% British English required across code, docstrings, commits, and comments.",
        "* **Markdown Cleanliness:** Mandatory blank line beneath every markdown heading.",
    ]

    if _declares_narrative_sovereignty(rule_files):
        dossier_lines.append(
            "* **Narrative Sovereignty:** AI agents must never autonomously invent world lore or character backstory."
        )

    dossier_lines.append(
        f"* **Git Operations ({repo_name}):** Atomic commits to feature branches; direct pushes to main prohibited."
    )

    if rule_files:
        sources = ", ".join(os.path.relpath(path, abs_root).replace(os.sep, "/") for path in rule_files)
        dossier_lines.append(f"* **Rule Sources:** {sources}")

    seen_items = set()
    added = 0
    for path in rule_files:
        for item in extract_invariants(path):
            key = item.lower()
            if key in seen_items:
                continue
            seen_items.add(key)
            dossier_lines.append(_format_bullet(item))
            added += 1
            if added >= MAX_INVARIANTS:
                break
        if added >= MAX_INVARIANTS:
            break

    return "\n".join(dossier_lines[:MAX_DOSSIER_LINES])


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compile a compact, repo-agnostic repository invariant dossier for code review."
    )
    parser.add_argument(
        "repo_root",
        nargs="?",
        default=".",
        help="Path to repository root (default: current directory)",
    )
    args = parser.parse_args()
    print(build_dossier(args.repo_root))


if __name__ == "__main__":
    main()
