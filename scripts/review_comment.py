#!/usr/bin/env python3
"""Sanitise and idempotently post Artifice review comments to GitHub PRs.

GitHub App bot routing (mirrors scripts/github_app_auth.py):
  - Explicit ARTIFICE_GH_APP_* env vars pointing to a missing or invalid profile
    ALWAYS fail closed (even if --allow-human-gh is passed).
  - A resolved profile when scripts/gh-bot is missing, non-executable, or
    uninspectable (OSError/EACCES) ALWAYS fails closed (even with
    --allow-human-gh).
  - Only when NO bot profile is configured or visible (verify outside a
    sandbox first) does --allow-human-gh opt into plain gh.

Bot resolution environment variables (precedence top to bottom):
  ARTIFICE_GH_APP_CONFIG      Explicit profile JSON path (highest precedence)
  ARTIFICE_GH_APP_CONFIG_DIR  Config root containing github-apps/<profile>.json
  XDG_CONFIG_HOME             Fallback root (<dir>/artifice/github-apps/<profile>.json;
                              alone, does not mark explicit bot env)
  HOME                        Final fallback (~/.config/artifice/github-apps/<profile>.json)
  ARTIFICE_GH_APP_PROFILE     Profile name (default: default), matching
                              ^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$

Idempotency & sanitisation:
  - Trace ID pattern: ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ (trailing newlines rejected).
  - Anchored <!-- artifice-review:<trace_id> --> lookup checks bot login
    case-insensitively and fails closed on missing/null user.login when the
    active bot profile defines app_slug (skipped if app_slug is absent or
    under --allow-human-gh).
  - Redacts the resolved $HOME path (literal and percent-encoded), /home/<user>
    and /Users/<user> paths (including mixed %2F forms), file:// schemes, and
    conversation:// tokens (preserving closing Markdown link delimiters).
  - Retries transient failures at most twice (1s, 2s backoff; 30s subprocess
    timeout), re-checking comment lookup once (0 nested retries) before
    retrying POST and switching to PATCH if already created.

Run log:
  Appends sanitised JSONL entries to <repo-dir>/.artifice-review-log.jsonl only
  when gitignored; otherwise falls back to
  $XDG_CACHE_HOME/artifice/review-comment/artifice-review-log.jsonl (only when
  XDG_CACHE_HOME is absolute) or $HOME/.cache/artifice/review-comment/artifice-review-log.jsonl.

Exit codes:
  0  Comment created or updated (log I/O failure emits a warning on stderr)
  1  Runtime, I/O, lookup, JSON, auth/bot, or GitHub API failure
  2  CLI argument or input validation error (e.g. bad --trace-id, --repo, or --pr < 1)
"""

from __future__ import annotations

import argparse
import datetime
import errno
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
from typing import Callable, Mapping, Optional
import urllib.parse

TRACE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
PROFILE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
NUMERIC_ID_RE = re.compile(r"[0-9]+")
APP_SLUG_RE = re.compile(r"[A-Za-z0-9-]+")
REPO_SEGMENT_RE = re.compile(r"[A-Za-z0-9._-]+")
MAX_RETRIES = 2
DEFAULT_TIMEOUT_SECONDS = 30
LOG_FILENAME = ".artifice-review-log.jsonl"
BOT_ENV_VARS = (
    "ARTIFICE_GH_APP_CONFIG",
    "ARTIFICE_GH_APP_PROFILE",
    "ARTIFICE_GH_APP_CONFIG_DIR",
)

_TRANSIENT_STDERR_RE = re.compile(
    r"\bHTTP(?:/[\d.]+)?\s+(?:429|50[0234])\b|"
    r"\bstatus(?:\s+code)?[:=\s]+(?:429|50[0234])\b|"
    r"rate limit|secondary rate limit|abuse detection|"
    r"timed out|connection reset|temporary failure|bad gateway|"
    r"service unavailable|unexpected eof",
    re.IGNORECASE,
)


def sanitise_text(text: str, env: Optional[Mapping[str, str]] = None) -> str:
    """Redact the resolved $HOME path, user/home paths (incl. percent-encoded), file:// schemes, and conversation:// tokens."""
    active = os.environ if env is None else env
    home = active.get("HOME") or os.path.expanduser("~")
    out = re.sub(r"file://(?:localhost)?", "", text, flags=re.IGNORECASE)
    candidates = []
    for raw in (home, os.path.realpath(home)):
        cleaned = (raw or "").rstrip("/")
        if cleaned and cleaned != "/":
            candidates.append(cleaned)
    for candidate in sorted(set(candidates), key=len, reverse=True):
        literal_re = r"(?<![A-Za-z0-9._/-])" + re.escape(candidate) + r"(?=$|[/\\:\s\"'`<>)\],;?#%])"
        out = re.sub(literal_re, "~", out, flags=re.IGNORECASE)
        encoded = urllib.parse.quote(candidate, safe="")
        encoded_re = r"(?<![A-Za-z0-9._-])" + re.escape(encoded) + r"(?=$|%2[Ff]|%5[Cc]|[/\\:\s\"'`<>)\],;?#])"
        out = re.sub(encoded_re, "~", out, flags=re.IGNORECASE)
    out = re.sub(
        r"(?:/|%2F)(?:Users|home)(?:/|%2F)(?:[A-Za-z0-9._-]|%(?!2[Ff]|5[Cc])[0-9A-Fa-f]{2})+",
        "~",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(r"conversation://[^\s\"'`<>)\]]+", "[conversation]", out, flags=re.IGNORECASE)
    return out


def marker_for(trace_id: str) -> str:
    return f"<!-- artifice-review:{trace_id} -->"


def ensure_marker(body: str, trace_id: str) -> str:
    marker = marker_for(trace_id)
    if body.lstrip().startswith(marker):
        return body
    return f"{marker}\n\n{body}"


def _expand_path(raw: str, env: Mapping[str, str]) -> Path:
    if raw == "~":
        home = env.get("HOME") or os.path.expanduser("~")
        return Path(home)
    if raw.startswith("~/"):
        home = env.get("HOME") or os.path.expanduser("~")
        return Path(home) / raw[2:]
    return Path(os.path.expanduser(raw))


def _bot_config_dir(env: Mapping[str, str]) -> Path:
    override = (env.get("ARTIFICE_GH_APP_CONFIG_DIR") or "").strip()
    if override:
        return _expand_path(override, env)
    xdg = (env.get("XDG_CONFIG_HOME") or "").strip()
    if xdg:
        return _expand_path(xdg, env) / "artifice"
    home = env.get("HOME") or os.path.expanduser("~")
    return Path(home) / ".config" / "artifice"


def resolve_bot_config_path(env: Optional[Mapping[str, str]] = None) -> tuple[Path, bool]:
    """Resolve the GitHub App profile path matching scripts/github_app_auth.py."""
    active = os.environ if env is None else env
    explicit_env = any((active.get(name) or "").strip() for name in BOT_ENV_VARS)
    env_cfg = (active.get("ARTIFICE_GH_APP_CONFIG") or "").strip()
    if env_cfg:
        cfg_file = Path(os.path.abspath(_expand_path(env_cfg, active)))
        return cfg_file, explicit_env
    profile = (active.get("ARTIFICE_GH_APP_PROFILE") or "").strip() or "default"
    if not PROFILE_RE.fullmatch(profile):
        raise RuntimeError(
            f"Invalid ARTIFICE_GH_APP_PROFILE {profile!r}; expected ^[A-Za-z0-9][A-Za-z0-9_-]{{0,63}}$."
        )
    cfg_file = Path(os.path.abspath(_bot_config_dir(active) / "github-apps" / f"{profile}.json"))
    return cfg_file, explicit_env


def _expected_bot_author(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    try:
        cfg_file, _ = resolve_bot_config_path(env)
        if not cfg_file.is_file():
            return None
        data = json.loads(cfg_file.read_text(encoding="utf-8"))
    except (RuntimeError, OSError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    slug = data.get("app_slug")
    if isinstance(slug, str) and APP_SLUG_RE.fullmatch(slug):
        return f"{slug}[bot]"
    return None


def resolve_gh_cli(
    script_dir: Optional[Path] = None,
    env: Optional[Mapping[str, str]] = None,
    allow_human_gh: bool = False,
) -> list[str]:
    """Select scripts/gh-bot when configured; allow plain gh only when unconfigured and allow_human_gh=True."""
    active = os.environ if env is None else env
    base = Path(__file__).resolve().parent if script_dir is None else script_dir
    gh_bot = base / "gh-bot"
    cfg_file, explicit_env = resolve_bot_config_path(active)
    try:
        cfg_exists = cfg_file.is_file()
    except OSError as exc:
        raise RuntimeError(
            f"Cannot inspect GitHub App bot profile {sanitise_text(str(cfg_file), active)}: "
            f"{sanitise_text(str(exc), active)}"
        ) from exc
    if cfg_exists:
        try:
            bot_ok = gh_bot.is_file() and os.access(gh_bot, os.X_OK)
        except OSError as exc:
            raise RuntimeError(
                f"Cannot inspect {sanitise_text(str(gh_bot), active)}: {sanitise_text(str(exc), active)}"
            ) from exc
        if not bot_ok:
            raise RuntimeError(
                f"GitHub App bot profile found at {sanitise_text(str(cfg_file), active)} "
                f"but {sanitise_text(str(gh_bot), active)} is missing or not executable."
            )
        return [str(gh_bot)]
    if explicit_env:
        raise RuntimeError(
            "GitHub App bot environment is configured, but profile file does not exist: "
            f"{sanitise_text(str(cfg_file), active)}."
        )
    if not allow_human_gh:
        raise RuntimeError(
            "No GitHub App bot profile found (sandboxed shells may hide "
            "~/.config/artifice/ or $XDG_CONFIG_HOME/artifice/). "
            "Verify outside the sandbox or pass --allow-human-gh explicitly."
        )
    return ["gh"]


def validate_repo_slug(slug: str) -> str:
    """Validate owner/repo format, rejecting dot and dot-dot path segments."""
    parts = slug.split("/")
    if (
        len(parts) != 2
        or any(not part or part in (".", "..") or not REPO_SEGMENT_RE.fullmatch(part) for part in parts)
    ):
        raise ValueError(f"Invalid --repo format (expected owner/repo): {slug}")
    return slug


def _coerce_text(value: object) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value if isinstance(value, str) else ""


def _default_runner(
    argv: list[str],
    input_text: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
    cwd: Optional[str] = None,
) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            argv,
            input=input_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=DEFAULT_TIMEOUT_SECONDS,
            env=dict(env) if env is not None else None,
            cwd=cwd,
        )
    except FileNotFoundError as exc:
        return subprocess.CompletedProcess(argv, 127, stdout="", stderr=str(exc))
    except PermissionError as exc:
        return subprocess.CompletedProcess(argv, 126, stdout="", stderr=str(exc))
    except subprocess.TimeoutExpired as exc:
        stderr = _coerce_text(exc.stderr) or f"timed out after {DEFAULT_TIMEOUT_SECONDS}s"
        return subprocess.CompletedProcess(argv, 124, stdout=_coerce_text(exc.stdout), stderr=stderr)
    except OSError as exc:
        return subprocess.CompletedProcess(argv, 126, stdout="", stderr=str(exc))


def _is_transient_failure(res: subprocess.CompletedProcess) -> bool:
    if res.returncode == 124:
        return True
    if res.returncode in (126, 127):
        return False
    return bool(_TRANSIENT_STDERR_RE.search(res.stderr or ""))


def _run_with_retry(
    argv: list[str],
    input_text: Optional[str] = None,
    runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    max_retries: int = MAX_RETRIES,
    env: Optional[Mapping[str, str]] = None,
    cwd: Optional[str] = None,
) -> subprocess.CompletedProcess:
    exec_fn = _default_runner if runner is None else runner
    retries = max(0, max_retries)
    for attempt in range(retries + 1):
        res = exec_fn(argv, input_text=input_text, env=env, cwd=cwd)
        if res.returncode == 0:
            return res
        if attempt < retries and _is_transient_failure(res):
            sleep_fn(float(2 ** attempt))
            continue
        return res
    raise AssertionError("unreachable")


def _repo_view_argv(gh_cmd: list[str]) -> list[str]:
    return gh_cmd + ["repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"]


def resolve_repo_slug(
    gh_cmd: list[str],
    explicit_repo: Optional[str] = None,
    repo_dir: str = ".",
    runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    env: Optional[Mapping[str, str]] = None,
    max_retries: int = MAX_RETRIES,
) -> str:
    if explicit_repo:
        return validate_repo_slug(explicit_repo)
    res = _run_with_retry(
        _repo_view_argv(gh_cmd),
        runner=runner,
        sleep_fn=sleep_fn,
        max_retries=max_retries,
        env=env,
        cwd=repo_dir,
    )
    slug = (res.stdout or "").strip()
    if res.returncode != 0:
        detail = sanitise_text((res.stderr or "").strip() or f"exit {res.returncode}", env=env)
        raise RuntimeError(f"Could not resolve owner/repo: {detail}")
    try:
        return validate_repo_slug(slug)
    except ValueError as exc:
        raise RuntimeError(f"Could not resolve owner/repo: {sanitise_text(str(exc), env=env)}") from exc


def find_existing_comment_id(
    gh_cmd: list[str],
    repo_slug: str,
    pr_number: int,
    trace_id: str,
    runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    env: Optional[Mapping[str, str]] = None,
    expected_author: Optional[str] = None,
    cwd: Optional[str] = None,
    max_retries: int = MAX_RETRIES,
) -> Optional[str]:
    marker = marker_for(trace_id)
    res = _run_with_retry(
        gh_cmd + ["api", "--paginate", f"repos/{repo_slug}/issues/{pr_number}/comments"],
        runner=runner,
        sleep_fn=sleep_fn,
        max_retries=max_retries,
        env=env,
        cwd=cwd,
    )
    if res.returncode != 0:
        detail = sanitise_text((res.stderr or "").strip() or f"exit {res.returncode}", env=env)
        raise RuntimeError(f"Comment lookup failed: {detail}")

    # --paginate may concatenate JSON arrays across pages; decode sequentially.
    decoder = json.JSONDecoder()
    text = (res.stdout or "").lstrip()
    if not text:
        raise RuntimeError("Comment lookup returned empty output.")

    idx = 0
    while idx < len(text):
        try:
            page, next_idx = decoder.raw_decode(text, idx)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Comment lookup returned invalid JSON: {exc}") from exc
        if not isinstance(page, list):
            raise RuntimeError("Comment lookup returned non-list JSON page.")
        for item in page:
            if not isinstance(item, dict):
                continue
            body = str(item.get("body") or "")
            if not body.lstrip().startswith(marker):
                continue
            if expected_author is not None:
                user = item.get("user")
                login = user.get("login") if isinstance(user, dict) else None
                if not isinstance(login, str) or login.lower() != expected_author.lower():
                    continue
            cid = item.get("id")
            if cid is None:
                raise RuntimeError("Matching review comment is missing an 'id' field.")
            cid_str = str(cid)
            if not NUMERIC_ID_RE.fullmatch(cid_str):
                raise RuntimeError(f"Matching review comment has non-numeric id: {cid_str!r}")
            return cid_str
        idx = next_idx
        while idx < len(text) and text[idx].isspace():
            idx += 1
    return None


def _is_gitignored(
    repo_dir: str,
    rel_path: str,
    env: Optional[Mapping[str, str]] = None,
) -> bool:
    source = os.environ if env is None else env
    clean_env = {k: v for k, v in source.items() if not k.startswith("GIT_")}
    clean_env["GIT_CONFIG_NOSYSTEM"] = "1"
    clean_env["GIT_CONFIG_GLOBAL"] = os.devnull
    try:
        res = subprocess.run(
            ["git", "-C", repo_dir, "check-ignore", "-q", "--", rel_path],
            capture_output=True,
            env=clean_env,
            timeout=DEFAULT_TIMEOUT_SECONDS,
        )
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _cache_log_path(env: Optional[Mapping[str, str]] = None) -> Path:
    active = os.environ if env is None else env
    xdg = (active.get("XDG_CACHE_HOME") or "").strip()
    if xdg and os.path.isabs(xdg):
        base = Path(xdg)
    else:
        home = active.get("HOME") or os.path.expanduser("~")
        base = Path(home) / ".cache"
    return base / "artifice" / "review-comment" / "artifice-review-log.jsonl"


def _sanitise_value(value, env: Optional[Mapping[str, str]] = None):
    if isinstance(value, str):
        return sanitise_text(value, env=env)
    if isinstance(value, list):
        return [_sanitise_value(item, env=env) for item in value]
    if isinstance(value, dict):
        return {str(k): _sanitise_value(v, env=env) for k, v in value.items()}
    return value


def _verify_and_open_dir(
    target: str,
    display_path: Path,
    dir_fd: Optional[int] = None,
) -> int:
    try:
        if dir_fd is None:
            os.mkdir(target, 0o700)
        else:
            os.mkdir(target, 0o700, dir_fd=dir_fd)
    except FileExistsError:
        pass
    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        opened = os.open(target, dir_flags) if dir_fd is None else os.open(target, dir_flags, dir_fd=dir_fd)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise OSError(exc.errno, f"Log cache directory {display_path} must be a non-symlink directory.") from exc
        raise
    try:
        st = os.fstat(opened)
        if not stat.S_ISDIR(st.st_mode):
            raise OSError(errno.ENOTDIR, f"Log cache directory {display_path} must be a directory.")
        if st.st_uid != os.geteuid():
            raise OSError(errno.EPERM, f"Log cache directory {display_path} is not owned by the current user.")
        if (st.st_mode & 0o077) != 0:
            os.fchmod(opened, 0o700)
    except Exception:
        os.close(opened)
        raise
    return opened


def _write_append_regular_file(
    target_name: str,
    display_path: Path,
    payload: bytes,
    dir_fd: Optional[int] = None,
    enforce_private_mode: bool = False,
) -> None:
    open_flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_APPEND
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    if dir_fd is None:
        fd = os.open(target_name, open_flags, 0o600)
    else:
        fd = os.open(target_name, open_flags, 0o600, dir_fd=dir_fd)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(errno.EINVAL, f"Log file {display_path} must be a regular file.")
        if st.st_uid != os.geteuid():
            raise OSError(errno.EPERM, f"Log file {display_path} is not owned by the current user.")
        if enforce_private_mode and (st.st_mode & 0o077) != 0:
            os.fchmod(fd, 0o600)
    except Exception:
        os.close(fd)
        raise
    with os.fdopen(fd, "ab") as fh:
        fh.write(payload)


def append_log(
    repo_dir: str,
    record: dict,
    env: Optional[Mapping[str, str]] = None,
) -> Path:
    """Append a sanitised JSONL record to repo log if gitignored, else XDG cache."""
    sanitised = _sanitise_value(record, env=env)
    payload = (json.dumps(sanitised, sort_keys=True) + "\n").encode("utf-8")

    if _is_gitignored(repo_dir, LOG_FILENAME, env=env):
        target = Path(repo_dir) / LOG_FILENAME
        _write_append_regular_file(str(target), target, payload, enforce_private_mode=True)
        return target

    target = _cache_log_path(env)
    artifice_dir = target.parent.parent
    leaf_dir = target.parent
    artifice_dir.parent.mkdir(parents=True, exist_ok=True)
    parent_fd = _verify_and_open_dir(str(artifice_dir), artifice_dir)
    try:
        leaf_fd = _verify_and_open_dir(leaf_dir.name, leaf_dir, dir_fd=parent_fd)
    finally:
        os.close(parent_fd)
    try:
        _write_append_regular_file(target.name, target, payload, dir_fd=leaf_fd, enforce_private_mode=True)
    finally:
        os.close(leaf_fd)
    return target


def _safe_append_log(
    repo_dir: str,
    record: dict,
    env: Mapping[str, str],
) -> tuple[Optional[Path], Optional[str]]:
    try:
        return append_log(repo_dir, record, env=env), None
    except OSError as exc:
        warning = sanitise_text(str(exc), env=env)
        print(f"Warning: failed to append review log: {warning}", file=sys.stderr)
        return None, warning


def _utc_timestamp() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _record_failure_log(
    repo_dir: str,
    trace_id: str,
    argv: list[str],
    target: str,
    error: str,
    env: Mapping[str, str],
) -> None:
    _safe_append_log(
        repo_dir,
        {
            "trace_id": trace_id,
            "lens": "4-lens",
            "argv": argv,
            "target": target,
            "exit_code": 1,
            "returned_id": "",
            "error": error,
            "ts": _utc_timestamp(),
        },
        env=env,
    )


def post_review_comment(
    pr_number: int,
    trace_id: str,
    body: str,
    repo: Optional[str] = None,
    repo_dir: str = ".",
    allow_human_gh: bool = False,
    runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    env: Optional[Mapping[str, str]] = None,
    script_dir: Optional[Path] = None,
    max_retries: int = MAX_RETRIES,
) -> tuple[int, dict]:
    """Sanitise and idempotently create or update a PR review comment."""
    if not TRACE_ID_RE.fullmatch(trace_id):
        raise ValueError(f"Invalid --trace-id: {trace_id}")
    if isinstance(pr_number, bool) or pr_number < 1:
        raise ValueError("--pr must be >= 1")
    if repo is not None:
        validate_repo_slug(repo)

    active_env = dict(os.environ if env is None else env)
    gh_cmd = resolve_gh_cli(script_dir=script_dir, env=active_env, allow_human_gh=allow_human_gh)
    sanitised_body = ensure_marker(sanitise_text(body, env=active_env), trace_id)
    expected_author = _expected_bot_author(active_env)
    retries = max(0, max_retries)

    try:
        repo_slug = resolve_repo_slug(
            gh_cmd, explicit_repo=repo, repo_dir=repo_dir,
            runner=runner, sleep_fn=sleep_fn, env=active_env, max_retries=retries,
        )
    except RuntimeError as exc:
        _record_failure_log(
            repo_dir, trace_id, _repo_view_argv(gh_cmd),
            f"pr:{pr_number}", str(exc), active_env,
        )
        raise

    gh_env = dict(active_env)
    if gh_cmd != ["gh"]:
        gh_env["ARTIFICE_GH_APP_OWNER"] = repo_slug.split("/", 1)[0]

    lookup_argv = gh_cmd + ["api", "--paginate", f"repos/{repo_slug}/issues/{pr_number}/comments"]
    pr_url = f"https://github.com/{repo_slug}/pull/{pr_number}"

    def lookup_comment(lookup_retries: int) -> Optional[str]:
        try:
            return find_existing_comment_id(
                gh_cmd, repo_slug, pr_number, trace_id,
                runner=runner, sleep_fn=sleep_fn, env=gh_env,
                expected_author=expected_author, cwd=repo_dir, max_retries=lookup_retries,
            )
        except RuntimeError as exc:
            _record_failure_log(repo_dir, trace_id, lookup_argv, pr_url, str(exc), active_env)
            raise

    existing_id = lookup_comment(retries)
    exec_fn = _default_runner if runner is None else runner
    payload = json.dumps({"body": sanitised_body})
    action = "created"
    argv: list[str] = []

    for attempt in range(retries + 1):
        if existing_id is None and attempt > 0:
            existing_id = lookup_comment(0)
        if existing_id is not None:
            argv = gh_cmd + [
                "api", "-X", "PATCH", f"repos/{repo_slug}/issues/comments/{existing_id}", "--input", "-",
            ]
            action = "updated"
        else:
            argv = gh_cmd + [
                "api", "-X", "POST", f"repos/{repo_slug}/issues/{pr_number}/comments", "--input", "-",
            ]
            action = "created"

        res = exec_fn(argv, input_text=payload, env=gh_env, cwd=repo_dir)
        if res.returncode == 0:
            break
        if attempt < retries and _is_transient_failure(res):
            sleep_fn(float(2 ** attempt))
            continue
        break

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

    exit_code = res.returncode
    error_text = ""
    if exit_code != 0:
        error_text = sanitise_text((res.stderr or "").strip() or f"exit {exit_code}", env=active_env)
    record = {
        "trace_id": trace_id,
        "lens": "4-lens",
        "argv": argv,
        "target": url or pr_url,
        "exit_code": exit_code,
        "returned_id": returned_id,
        "ts": _utc_timestamp(),
    }
    if error_text:
        record["error"] = error_text
    log_path, log_warning = _safe_append_log(repo_dir, record, active_env)
    summary = {
        "action": action if exit_code == 0 else "failed",
        "trace_id": trace_id,
        "returned_id": returned_id,
        "url": url,
        "exit_code": exit_code,
        "log_path": sanitise_text(str(log_path), env=active_env) if log_path is not None else "",
    }
    if log_warning:
        summary["log_warning"] = log_warning
    if error_text:
        summary["error"] = error_text
    return (0 if exit_code == 0 else 1), summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--pr", type=int, required=True, help="Target pull request number (>= 1)")
    parser.add_argument(
        "--trace-id", required=True,
        help="Idempotency trace ID matching ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ (e.g. pr-94-43c3f453)",
    )
    parser.add_argument("--body-file", required=True, help="UTF-8 comment body file")
    parser.add_argument(
        "--repo", default=None,
        help="GitHub owner/repo (defaults to repo view via the resolved gh CLI in --repo-dir)",
    )
    parser.add_argument(
        "--repo-dir", default=".",
        help="Local repository working tree root for repo view, gh-bot routing, and .gitignore log check (default: .)",
    )
    parser.add_argument(
        "--allow-human-gh", action="store_true",
        help="Allow plain gh only when no GitHub App bot profile is configured or visible (verify outside a sandbox first)",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        body = Path(args.body_file).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        print(sanitise_text(f"Error: cannot read {args.body_file}: {exc}"), file=sys.stderr)
        return 1

    try:
        rc, summary = post_review_comment(
            pr_number=args.pr,
            trace_id=args.trace_id,
            body=body,
            repo=args.repo,
            repo_dir=args.repo_dir,
            allow_human_gh=args.allow_human_gh,
        )
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {sanitise_text(str(exc))}", file=sys.stderr)
        return 2 if isinstance(exc, ValueError) else 1

    print(json.dumps(summary))
    return rc


if __name__ == "__main__":
    sys.exit(main())
