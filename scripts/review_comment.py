#!/usr/bin/env python3
"""Sanitise and idempotently post Artifice review comments to GitHub PRs.

Routes automatically through scripts/gh-bot when a GitHub App bot profile is
configured, falling back to gh otherwise. Appends sanitised JSONL run-log
entries to .artifice-review-log.jsonl only when gitignored (else XDG cache).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Callable, Optional

TRACE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
MAX_RETRIES = 2
LOG_FILENAME = ".artifice-review-log.jsonl"


def sanitise_text(text: str) -> str:
    """Redact host paths, file:// schemes, and conversation:// tokens."""
    out = text
    home = os.path.expanduser("~")
    for candidate in sorted({home, os.path.realpath(home)}, key=len, reverse=True):
        if candidate and candidate != "/":
            out = out.replace(candidate, "~")
    out = re.sub(r"(?:/Users|/home)/[A-Za-z0-9._-]+", "~", out)
    out = re.sub(r"file://(localhost)?", "", out)
    out = re.sub(r"conversation://[^\s\"'`<>]+", "[conversation]", out)
    return out


def marker_for(trace_id: str) -> str:
    return f"<!-- artifice-review:{trace_id} -->"


def ensure_marker(body: str, trace_id: str) -> str:
    marker = marker_for(trace_id)
    if marker in body:
        return body
    return f"{marker}\n\n{body}"


def bot_profile_configured(env: Optional[dict[str, str]] = None) -> bool:
    """Return True if a GitHub App bot profile file exists for the active env."""
    active = os.environ if env is None else env
    explicit = active.get("ARTIFICE_GH_APP_CONFIG")
    if explicit:
        return os.path.isfile(explicit)
    profile = active.get("ARTIFICE_GH_APP_PROFILE") or "default"
    if not profile or "/" in profile or "\\" in profile or profile in (".", ".."):
        return False
    config_dir = active.get("ARTIFICE_GH_APP_CONFIG_DIR")
    if not config_dir:
        home = active.get("HOME") or os.path.expanduser("~")
        config_dir = os.path.join(home, ".config", "artifice", "github-apps")
    return os.path.isfile(os.path.join(config_dir, f"{profile}.json"))


def resolve_gh_cli(
    script_dir: Optional[Path] = None,
    env: Optional[dict[str, str]] = None,
) -> list[str]:
    """Select scripts/gh-bot when a bot profile is configured, else gh."""
    base = Path(__file__).resolve().parent if script_dir is None else script_dir
    gh_bot = base / "gh-bot"
    if bot_profile_configured(env) and gh_bot.is_file() and os.access(gh_bot, os.X_OK):
        return [str(gh_bot)]
    return ["gh"]


def _default_runner(
    argv: list[str],
    input_text: Optional[str] = None,
    env: Optional[dict[str, str]] = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv,
        input=input_text,
        capture_output=True,
        text=True,
        env=env,
    )


def _run_with_retry(
    argv: list[str],
    input_text: Optional[str] = None,
    runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    max_retries: int = MAX_RETRIES,
    env: Optional[dict[str, str]] = None,
) -> subprocess.CompletedProcess:
    exec_fn = _default_runner if runner is None else runner
    last = None
    for attempt in range(max_retries + 1):
        last = exec_fn(argv, input_text=input_text, env=env)
        if last.returncode == 0:
            return last
        if attempt < max_retries:
            sleep_fn(float(2 ** attempt))
    return last


def resolve_repo_slug(
    gh_cmd: list[str],
    explicit_repo: Optional[str] = None,
    runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
    env: Optional[dict[str, str]] = None,
) -> str:
    if explicit_repo:
        if not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", explicit_repo):
            raise ValueError(f"Invalid --repo format (expected owner/repo): {explicit_repo}")
        return explicit_repo
    exec_fn = _default_runner if runner is None else runner
    res = exec_fn(
        gh_cmd + ["repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"],
        env=env,
    )
    slug = (res.stdout or "").strip()
    if res.returncode != 0 or not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", slug):
        detail = (res.stderr or "").strip() or f"exit {res.returncode}"
        raise RuntimeError(f"Could not resolve owner/repo: {detail}")
    return slug


def find_existing_comment_id(
    gh_cmd: list[str],
    repo_slug: str,
    pr_number: int,
    trace_id: str,
    runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    env: Optional[dict[str, str]] = None,
) -> Optional[str]:
    marker = marker_for(trace_id)
    res = _run_with_retry(
        gh_cmd + ["api", "--paginate", f"repos/{repo_slug}/issues/{pr_number}/comments"],
        runner=runner,
        sleep_fn=sleep_fn,
        env=env,
    )
    if res.returncode != 0:
        detail = (res.stderr or "").strip() or f"exit {res.returncode}"
        raise RuntimeError(f"Comment lookup failed: {detail}")
    # --paginate may concatenate JSON arrays across pages; decode sequentially.
    decoder = json.JSONDecoder()
    text = (res.stdout or "").lstrip()
    idx = 0
    while idx < len(text):
        page, next_idx = decoder.raw_decode(text, idx)
        if isinstance(page, list):
            for item in page:
                if isinstance(item, dict) and marker in str(item.get("body") or ""):
                    cid = item.get("id")
                    if cid is not None:
                        return str(cid)
        idx = next_idx
        while idx < len(text) and text[idx].isspace():
            idx += 1
    return None


def _is_gitignored(repo_dir: str, rel_path: str) -> bool:
    try:
        res = subprocess.run(
            ["git", "-C", repo_dir, "check-ignore", "-q", rel_path],
            capture_output=True,
        )
        return res.returncode == 0
    except OSError:
        return False


def _cache_log_path(env: Optional[dict[str, str]] = None) -> Path:
    active = os.environ if env is None else env
    xdg = active.get("XDG_CACHE_HOME")
    if xdg:
        base = Path(xdg)
    else:
        home = active.get("HOME") or os.path.expanduser("~")
        base = Path(home) / ".cache"
    return base / "artifice" / "review-comment" / "artifice-review-log.jsonl"


def _sanitise_value(value):
    if isinstance(value, str):
        return sanitise_text(value)
    if isinstance(value, list):
        return [_sanitise_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _sanitise_value(v) for k, v in value.items()}
    return value


def append_log(
    repo_dir: str,
    record: dict,
    env: Optional[dict[str, str]] = None,
) -> Path:
    """Append a sanitised JSONL record to repo log if gitignored, else XDG cache."""
    if _is_gitignored(repo_dir, LOG_FILENAME):
        target = Path(repo_dir) / LOG_FILENAME
    else:
        target = _cache_log_path(env)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(target.parent, 0o700)
        except OSError:
            pass
    sanitised = _sanitise_value(record)
    line = json.dumps(sanitised, sort_keys=True) + "\n"
    fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, line.encode("utf-8"))
    finally:
        os.close(fd)
    return target


def post_review_comment(
    pr_number: int,
    trace_id: str,
    body: str,
    repo: Optional[str] = None,
    git_dir: str = ".",
    lens: str = "4-lens",
    runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    env: Optional[dict[str, str]] = None,
    script_dir: Optional[Path] = None,
) -> tuple[int, dict]:
    """Sanitise and idempotently create or update a PR review comment."""
    if not TRACE_ID_RE.match(trace_id):
        raise ValueError(f"Invalid --trace-id: {trace_id}")
    if pr_number < 1:
        raise ValueError("--pr must be >= 1")

    active_env = dict(os.environ if env is None else env)
    gh_cmd = resolve_gh_cli(script_dir=script_dir, env=active_env)
    sanitised_body = ensure_marker(sanitise_text(body), trace_id)
    repo_slug = resolve_repo_slug(gh_cmd, explicit_repo=repo, runner=runner, env=active_env)
    existing_id = find_existing_comment_id(
        gh_cmd, repo_slug, pr_number, trace_id, runner=runner, sleep_fn=sleep_fn, env=active_env,
    )

    if existing_id:
        argv = gh_cmd + [
            "api", "-X", "PATCH", f"repos/{repo_slug}/issues/comments/{existing_id}", "--input", "-",
        ]
        action = "updated"
    else:
        argv = gh_cmd + [
            "api", "-X", "POST", f"repos/{repo_slug}/issues/{pr_number}/comments", "--input", "-",
        ]
        action = "created"

    payload = json.dumps({"body": sanitised_body})
    res = _run_with_retry(
        argv, input_text=payload, runner=runner, sleep_fn=sleep_fn, env=active_env,
    )

    returned_id = existing_id or ""
    url = ""
    if res.returncode == 0:
        try:
            data = json.loads(res.stdout or "{}")
            if isinstance(data, dict):
                if data.get("id") is not None:
                    returned_id = str(data["id"])
                url = str(data.get("html_url") or "")
        except ValueError:
            pass

    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    record = {
        "trace_id": trace_id,
        "lens": lens,
        "argv": argv,
        "target": url or f"https://github.com/{repo_slug}/pull/{pr_number}",
        "exit_code": res.returncode,
        "returned_id": returned_id,
        "ts": ts,
    }
    log_path = append_log(git_dir, record, env=active_env)
    summary = {
        "action": action if res.returncode == 0 else "failed",
        "trace_id": trace_id,
        "returned_id": returned_id,
        "url": url,
        "exit_code": res.returncode,
        "log_path": str(log_path),
    }
    if res.returncode != 0:
        summary["error"] = sanitise_text((res.stderr or "").strip() or f"exit {res.returncode}")
    return (0 if res.returncode == 0 else 1), summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--body-file", required=True, help="UTF-8 comment body file")
    parser.add_argument("--sanitise-only", action="store_true", help="Print sanitised body and exit without posting")
    parser.add_argument("--pr", type=int, default=None, help="Target pull request number")
    parser.add_argument("--trace-id", default=None, help="Idempotency trace ID (e.g. pr-94-43c3f453)")
    parser.add_argument("--repo", default=None, help="GitHub owner/repo (defaults to gh repo view)")
    parser.add_argument("--git-dir", default=".", help="Local repo directory for .gitignore log check")
    parser.add_argument("--lens", default="4-lens", help="Lens label recorded in the JSONL log")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        body = Path(args.body_file).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        print(f"Error: cannot read {args.body_file}: {sanitise_text(str(exc))}", file=sys.stderr)
        return 1

    if args.sanitise_only:
        print(sanitise_text(body), end="")
        return 0

    if args.pr is None or not args.trace_id:
        parser.error("--pr and --trace-id are required unless --sanitise-only is set")

    try:
        rc, summary = post_review_comment(
            pr_number=args.pr,
            trace_id=args.trace_id,
            body=body,
            repo=args.repo,
            git_dir=args.git_dir,
            lens=args.lens,
        )
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {sanitise_text(str(exc))}", file=sys.stderr)
        return 2 if isinstance(exc, ValueError) else 1

    print(json.dumps(summary))
    return rc


if __name__ == "__main__":
    sys.exit(main())
