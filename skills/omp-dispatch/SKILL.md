---
name: omp-dispatch
version: 1.0.0
description: >-
  Offload operator-requested Elephant-Goldfish Model (EGM) brainstorm/review,
  4-lens zero-context PR reviews, and bash-free spec implementation from Google
  Antigravity (agy) to headless oh-my-pi (omp) CLI.
argument-hint: "<brainstorm|egm-review|occam-review|implement|health> [args]"
---

# `omp-dispatch`: Headless `omp` CLI Offload

Offload **operator-requested** bounded workloads (never silent model substitution) from Google Antigravity (`agy`, stateful Elephant) to headless `oh-my-pi` (`omp`) via [omp_dispatch.py](../../scripts/omp_dispatch.py) without touching personal config ([design 011](../../docs/designs/011_omp_dispatch_cli.md)): upstream Elephant-Goldfish Model (EGM) Goldfish lenses (`brainstorm`, `egm-review`), 4-lens zero-context "Occam" PR review (`occam-review`, per [the review skill](../review/SKILL.md)), bash-free implementation (`implement`), and `health`.

Resolve and export `ARTIFICE_ROOT` (explicit value, else `$HOME/.local/share/artifice`, else `$HOME/Repos/artifice`), and resolve links from `ARTIFICE_ROOT/skills/omp-dispatch/`. Verify readable `agents`, `skills` and `scripts` directories; stop on failure.

## 1. Invocation & Wakeup Hints

Invoke `"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch"` via Antigravity's `run_command` with `BypassSandbox: true`, `WaitMsBeforeAsync: 5000`, and `NotificationTimeoutSeconds` `900` (single-stage `egm-review` / `occam-review`, `600 s`/lens), `1050` (`implement`, `900 s`), or `1500` (`brainstorm` / `egm-review --stage 5-9`). Single-lens `429`-retry reaches `1320 s` (multi-wave longer); on early wakeups, re-wait until exit. Shared flags: `--repo <git-root>` (`.`), `--model <id>`, `--thinking <level>`, `--max-workers <1..4>`.

```bash
"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch" health
"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch" brainstorm --concept-file <path> [--trace-id <id>]
"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch" egm-review --target <design.md> --stage <5|6|7|8|9|5-9> [--trace-id <id>] [--feature-range S-E] [--detailed-range S-E] [--stage5-report <path>] [--context-file <path>...]
"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch" occam-review --trace-id <id> [--artefact <path>...] [--bundle-dir <dir>] [--producer <human|agy|omp>]
"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch" implement --spec <design.md> --target-file <rel>... [--trace-id <id>] [--failure-file <path>]
```

Stage-required flags (`exit 2` if omitted): 1-based inclusive `--feature-range` (`6,7,5-9`), `--detailed-range` (`6,9,5-9`), and `--stage5-report` (`8`). `occam-review` requires repeatable `--artefact` and/or `--bundle-dir`; `implement` requires repeatable `--target-file`.

## 2. Result Consumption, Gates & `implement` Loop

* **Payload confinement:** Every input (`--concept-file`, `--target`, `--stage5-report`, `--context-file`, `--artefact`, `--bundle-dir`, `--spec`, `--failure-file`) must resolve inside `--repo` (`exit 2` outside, except `--stage5-report` / `--failure-file` under `${XDG_CACHE_HOME:-$HOME/.cache}/artifice/omp-dispatch/runs/` matching `--trace-id` and `repo_root_hash`; stage `occam-review` bundles as `.txt`/`.json`/`.patch` under `--repo` and delete before `./scripts/lint.sh`).
* **Summary-first:** Read bounded stdout JSON (`preview` ≤400 chars) first and open `report_path` files selectively; logs go to gitignored `.omp-dispatch-log.jsonl` (or cache fallback). Never paste `run_dir` or `report_path` into GitHub comments — post only redacted `preview` strings or sanitised summaries per [the review skill](../review/SKILL.md).
* **Partial-run gate:** If `"partial": true` or any lens is `not-run-*`, block sign-off until retried or human-waived.
* **Same-family review:** Pass `--producer omp` when reviewing `omp`-authored diffs; when `"requires_elephant_verification": true`, record Elephant/human verification before sign-off.
* **`implement` boundaries:** Never edit files in `agy` while `implement` runs. On `"scope_violation": true`, inspect `unexpected_paths` first (passing `-c core.hooksPath=/dev/null -c core.fsmonitor=false` on `git` cleanup if `.git-meta/*` appears) and revert/remove unintended changes before retrying. Run the repo's verification suite (e.g. `./scripts/lint.sh` and `unittest`) inside `agy`'s sandbox; max 2 repair passes via `--failure-file`.
* **Commit provenance:** Credit `Model-Author: mistral/mistral-large-latest` (or actual `--model`), `Agent-Role: code-author`, and legitimate `Co-authored-by`, validated via [governance](../../rules/global-agents.md) and [the provenance validator](../../scripts/validate_provenance.py).
* **Design 012 supersession:** [Design 011](../../docs/designs/011_omp_dispatch_cli.md)'s `AGENTS.md` privacy-marker refusal clauses are retired by [design 012](../../docs/designs/012_retire_privacy_marker_gates.md) — no marker scan, no `--allow-hosted-egress`, and `docs/designs/011_*` stays a frozen historical record.

---

*Signed by: **Coordinator session** · Skill: **`omp-dispatch v1.0.0`** · Design: [011](../../docs/designs/011_omp_dispatch_cli.md) · Date: `<YYYY-MM-DD>`*
