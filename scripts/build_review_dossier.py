#!/usr/bin/env python3
"""build_review_dossier.py - Repository Invariant Dossier Generator.

Compiles a compact markdown summary (<= 40 lines) of discovered project rules
and baseline governance directives for code review prompts.

Scan and budget-emission order (earlier files claim budget first; conflicts are
not overridden):
  1. AGENTS.md
  2. .agents/AGENTS.md
  3. .agents/rules/*.md (sorted)
  4. .github/copilot-instructions.md
  5. GEMINI.md
  6. rules/global-agents.md

Bounds: MAX_PER_FILE_INVARIANTS = 8, MAX_INVARIANTS = 12,
MAX_DOSSIER_LINES = 40, MAX_LINE_LENGTH = 160 chars.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from typing import Optional

MAX_DOSSIER_LINES = 40
MAX_INVARIANTS = 12
MAX_PER_FILE_INVARIANTS = 8
MAX_LINE_LENGTH = 160
MAX_SOURCES_LENGTH = 200

HEADING_KEYWORD_RE = re.compile(
    r"\b(?:git|boundary|boundaries|integrity|lore|sovereignty|language|"
    r"governance|provenance|verification|approval|writing)\b",
    re.IGNORECASE,
)

GIT_RULE_RE = re.compile(r"\bgit\b", re.IGNORECASE)

_LORE_TERMS = r"(?:narrative[\s-]+sovereignty|world[\s-]?building|world[\s-]+lore|creative[\s-]+lore)"
NARRATIVE_SOVEREIGNTY_RE = re.compile(rf"\b{_LORE_TERMS}\b", re.IGNORECASE)
NARRATIVE_NEGATION_RE = re.compile(
    rf"\b(?:no|not|without|non-narrative|"
    rf"(?:has|have|contains?|involve[sd]?)\s+no|"
    rf"does\s+not\s+(?:declare|involve|use|have|contain))\b"
    rf"[^.!?\n]*\b{_LORE_TERMS}\b",
    re.IGNORECASE,
)

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _truncate(text: str, limit: int = MAX_LINE_LENGTH) -> str:
    if len(text) <= limit:
        return text
    cutoff = max(1, limit - 3)
    trimmed = text[:cutoff].rstrip()
    if " " in trimmed and len(trimmed) > cutoff // 2:
        trimmed = trimmed.rsplit(" ", 1)[0].rstrip()
    return f"{trimmed}..."


def _strip_fences_and_comments(text: str) -> str:
    """Remove 3-backtick fenced code blocks and HTML comments."""
    kept_lines = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            kept_lines.append(line)
    return _HTML_COMMENT_RE.sub("", "\n".join(kept_lines))


def _read_rule_text(path: str) -> Optional[str]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError as exc:
        print(f"Warning: cannot read rule file {path}: {exc}", file=sys.stderr)
        return None


def _within_root(real_root: str, real_path: str) -> bool:
    try:
        return os.path.commonpath([real_root, real_path]) == real_root
    except ValueError:
        return False


def find_repo_rule_files(repo_root: str) -> list[str]:
    """Return existing in-repo rule files in deterministic scan/emission order."""
    real_root = os.path.realpath(repo_root)
    candidates = [
        os.path.join(repo_root, "AGENTS.md"),
        os.path.join(repo_root, ".agents", "AGENTS.md"),
    ]
    rules_dir = os.path.join(repo_root, ".agents", "rules")
    if os.path.isdir(rules_dir):
        try:
            entries = sorted(os.listdir(rules_dir))
        except OSError as exc:
            print(f"Warning: cannot list rule directory {rules_dir}: {exc}", file=sys.stderr)
            entries = []
        for entry in entries:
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
        if not os.path.isfile(path):
            continue
        real = os.path.realpath(path)
        if not _within_root(real_root, real):
            continue
        if real not in seen:
            seen.add(real)
            found.append(path)
    return found


def _normalise_bullet(line: str) -> str:
    collapsed = " ".join(line.strip().split())
    if collapsed.startswith("- **"):
        collapsed = "* **" + collapsed[4:]
    return _truncate(collapsed, MAX_LINE_LENGTH)


def _dedup_key(item: str) -> str:
    body = re.sub(r"^[-*]\s+", "", item.strip())
    return " ".join(body.split()).lower()


def _extract_invariants_from_text(text: str) -> list[str]:
    """Extract normalised rule bullets and concise heading summaries from text."""
    stripped_text = _strip_fences_and_comments(text)
    extracted = []
    pending_heading: Optional[str] = None
    heading_has_bold_bullet = False
    heading_first_sentence: Optional[str] = None

    def flush_heading() -> None:
        nonlocal pending_heading, heading_has_bold_bullet, heading_first_sentence
        if pending_heading is not None and not heading_has_bold_bullet:
            if heading_first_sentence:
                entry = _truncate(f"* **{pending_heading}:** {heading_first_sentence}", MAX_LINE_LENGTH)
            else:
                entry = _truncate(f"* Constraint: {pending_heading}", MAX_LINE_LENGTH)
            extracted.append(entry)
        pending_heading = None
        heading_has_bold_bullet = False
        heading_first_sentence = None

    for line in stripped_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            if stripped.startswith("## "):
                flush_heading()
                heading = " ".join(stripped[3:].strip().split())
                if HEADING_KEYWORD_RE.search(heading):
                    pending_heading = heading
            else:
                flush_heading()
            continue
        if stripped.startswith("- **") or stripped.startswith("* **"):
            if pending_heading is not None:
                heading_has_bold_bullet = True
            extracted.append(_normalise_bullet(stripped))
            continue
        if pending_heading is not None and heading_first_sentence is None:
            if not stripped.startswith(("-", "*", ">", "|")) and not re.match(r"^\d+\.\s", stripped):
                sentence = _SENTENCE_SPLIT_RE.split(" ".join(stripped.split()), maxsplit=1)[0]
                if sentence:
                    heading_first_sentence = sentence

    flush_heading()
    return extracted


def extract_invariants(rule_file: str) -> list[str]:
    """Extract up to MAX_PER_FILE_INVARIANTS deduplicated items from a rule file."""
    if not rule_file or not os.path.isfile(rule_file):
        return []
    text = _read_rule_text(rule_file)
    if text is None:
        return []
    deduped = []
    seen = set()
    for item in _extract_invariants_from_text(text):
        key = _dedup_key(item)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= MAX_PER_FILE_INVARIANTS:
            break
    return deduped


def _declares_narrative_sovereignty(stripped_texts: list[str]) -> bool:
    for text in stripped_texts:
        for line in text.splitlines():
            if NARRATIVE_SOVEREIGNTY_RE.search(line) and not NARRATIVE_NEGATION_RE.search(line):
                return True
    return False


def _declares_git_rule(stripped_texts: list[str]) -> bool:
    return any(GIT_RULE_RE.search(text) for text in stripped_texts)


def build_dossier(repo_root: str) -> str:
    """Compile a <= 40-line invariant dossier for the target repository."""
    abs_root = os.path.abspath(repo_root)
    repo_name = os.path.basename(abs_root)
    rule_files = find_repo_rule_files(abs_root)

    loaded: list[tuple[str, str]] = []
    stripped_texts: list[str] = []
    for path in rule_files:
        text = _read_rule_text(path)
        if text is None:
            continue
        loaded.append((path, text))
        stripped_texts.append(_strip_fences_and_comments(text))

    dossier_lines = [
        f"### Repository Invariant Dossier: {repo_name}",
        "",
    ]

    if loaded:
        sources = ", ".join(os.path.relpath(path, abs_root).replace(os.sep, "/") for path, _ in loaded)
        dossier_lines.append(_truncate(f"Discovered rule sources: {sources}", MAX_SOURCES_LENGTH))
        dossier_lines.append("")

    dossier_lines.extend([
        "> Directives: The following constraints represent intentional governance invariants for this repository. Do NOT flag adherence to these rules as defects or anti-patterns.",
        "",
        "* **Language:** 100% British English required across code, docstrings, commits, and comments.",
        "* **Markdown Cleanliness:** Mandatory blank line beneath every markdown heading.",
    ])

    if _declares_narrative_sovereignty(stripped_texts):
        dossier_lines.append(
            "* **Narrative Sovereignty:** AI agents must never autonomously invent world lore or character backstory."
        )

    if not _declares_git_rule(stripped_texts):
        dossier_lines.append(
            f"* **Git Operations ({repo_name}):** Follow active permissions for commits, pushes, and PRs; direct pushes to main prohibited unless explicitly authorised."
        )

    seen_items = set()
    added = 0
    for _, text in loaded:
        per_file_added = 0
        for item in _extract_invariants_from_text(text):
            key = _dedup_key(item)
            if key in seen_items:
                continue
            seen_items.add(key)
            dossier_lines.append(item)
            per_file_added += 1
            added += 1
            if per_file_added >= MAX_PER_FILE_INVARIANTS or added >= MAX_INVARIANTS:
                break
        if added >= MAX_INVARIANTS:
            break

    return "\n".join(dossier_lines[:MAX_DOSSIER_LINES])


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Compile a <= 40-line repository invariant dossier from rule files "
            "scanned in order: AGENTS.md, .agents/AGENTS.md, sorted .agents/rules/*.md, "
            ".github/copilot-instructions.md, GEMINI.md, rules/global-agents.md "
            "(caps: 8 per file, 12 total, 160 chars per extracted line)."
        )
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
