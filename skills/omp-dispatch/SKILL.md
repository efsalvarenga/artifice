---
name: omp-dispatch
version: 1.0.0
description: >-
  Offload bounded, context-heavy Elephant-Goldfish Model (EGM) brainstorm Step 2,
  EGM review Stages 5-9, 4-lens zero-context PR reviews, and bash-free spec
  implementation from Google Antigravity (agy) to headless oh-my-pi (omp) CLI.
argument-hint: "<brainstorm|egm-review|occam-review|implement|health> [args]"
---

# `omp-dispatch`: Headless `omp` CLI Offload

Offload bounded workloads from Google Antigravity (`agy`, stateful Elephant orchestrator) to headless `oh-my-pi` (`omp`) via [the Python runner](../../scripts/omp_dispatch.py) without touching personal client config, per [design 011](../../docs/designs/011_omp_dispatch_cli.md). Workloads wrap upstream Elephant-Goldfish Model (EGM) Goldfish review lenses (`brainstorm`, `egm-review`), the 4-lens zero-context "Occam" PR review (`occam-review`), bash-free spec implementation (`implement`), and pre-flight checks (`health`).

Resolve and export `ARTIFICE_ROOT` from its explicit value when set, otherwise `$HOME/.local/share/artifice` when present, otherwise `$HOME/Repos/artifice`, and resolve links from `ARTIFICE_ROOT/skills/omp-dispatch/`. Verify readable `agents`, `skills` and `scripts` directories; stop on failure.

## 1. Invocation & Wakeup Hints

Invoke `"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch"` via Antigravity's `run_command` tool with `BypassSandbox: true`, `WaitMsBeforeAsync: 5000`, and `NotificationTimeoutSeconds`:

* `900` for single-stage `egm-review` or `occam-review` (per-lens timeout `600 s`).
* `1050` for `implement` (default timeout `900 s`).
* `1500` for `brainstorm` or `egm-review --stage 5-9`.

Single-lens `429`-retry worst case reaches `1320 s` (multi-wave `brainstorm` / `5-9` longer); on any early wakeup notification, re-wait until process exit.

```bash
"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch" health
"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch" brainstorm --concept-file <path>
"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch" egm-review --target <design.md> --stage <5|6|7|8|9|5-9> [--feature-range S-E] [--detailed-range S-E] [--stage5-report <path>] [--context-file <path>]
"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch" occam-review --trace-id <id> --artefact <path> [--bundle-dir <dir>] [--producer <human|agy|omp>]
"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/omp-dispatch" implement --spec <design.md> --target-file <rel> [--failure-file <path>]
```

## 2. Result Consumption, Gates & `implement` Loop

* **Summary-first:** Read the bounded stdout JSON (`preview` ≤400 chars) first and open out-of-tree `report_path` files selectively; run logs go to gitignored `.omp-dispatch-log.jsonl` (or `${XDG_CACHE_HOME:-$HOME/.cache}/artifice/omp-dispatch/omp-dispatch-log.jsonl` if unignored). Never paste `run_dir` or `report_path` into GitHub comments — post only redacted `preview` strings or separately sanitised summaries per [the review skill](../review/SKILL.md).
* **Partial-run gate:** If `"partial": true` or any lens is `not-run-timeout` / `not-run-failed`, block sign-off until retried or human-waived.
* **Same-family review:** When `"requires_elephant_verification": true` (`--producer omp`), record explicit Elephant/human verification before sign-off.
* **`implement` boundaries:** Never edit repository files in `agy` while an `implement` run is active. On `"scope_violation": true`, inspect `unexpected_paths` via `git status` and revert/remove unintended changes before retrying (unexpected Git hooks are quarantined automatically). Run `./scripts/lint.sh` and `unittest` inside `agy`'s sandbox; allow at most 2 bounded repair passes via `--failure-file`.
* **Commit provenance:** Commits containing `implement`-authored code must credit `Model-Author: mistral/mistral-large-latest` (or actual `--model`), `Agent-Role: code-author`, and legitimate `Co-authored-by`, validated via [governance](../../rules/global-agents.md) and [the provenance validator](../../scripts/validate_provenance.py).
* **Design 012 supersession:** [Design 011](../../docs/designs/011_omp_dispatch_cli.md)'s `AGENTS.md` privacy-marker refusal clauses (Goals, Alternative F, risks table) are retired by [design 012](../../docs/designs/012_retire_privacy_marker_gates.md) — this runner ships no marker scan, no `--allow-hosted-egress`, and no marker `health` keys, and `docs/designs/011_*` stays a frozen historical record.

---

*Signed by: **Coordinator session** · Skill: **`omp-dispatch v1.0.0`** · Design: [011](../../docs/designs/011_omp_dispatch_cli.md) · Date: `<YYYY-MM-DD>`*
