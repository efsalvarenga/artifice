---
name: third-dispatch
description: >-
  Operator-requested offload of bounded, context-heavy workloads to Mistral Vibe
  via headless `vibe -p` (design 013): egm-brainstorm Step 2, egm-review Stages
  5-9, zero-context occam-review, and spec-driven implement with pre-execution
  write gating.
---

# third-dispatch

Offload bounded workloads to Mistral Vibe (`vibe 3.1.2+`) via `"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/third-dispatch"` using Antigravity's `run_command` (`BypassSandbox: true`, `WaitMsBeforeAsync: 5000`, `NotificationTimeoutSeconds`); re-wait on wakeup until exit.

Only Antigravity (`agy`) executes this skill. Copilot discovers it because `install_copilot.sh` mounts `skills/` wholesale; on Copilot or any other host, report that `third-dispatch` is `agy`-only and do not dispatch.

From this file's physical directory, apply the [canonical resource policy](../../rules/global-agents.md#canonical-resources); then resolve links from `ARTIFICE_ROOT/skills/third-dispatch/`.

## Workloads

* `brainstorm --concept-file <path>` — egm-brainstorm Step 2, seven lenses.
* `egm-review --target <design.md> --stage <5|6|7|8|9|5-9>` — Goldfish stages 5-9.
* `occam-review --trace-id <id> --artefact <path>...` — 4-lens zero-context review; pass `--producer vibe` for `vibe`-written diffs.
* `implement --spec <design.md> --target-file <rel>...` — write-gated implementation; repair with `--resume <session_id>` and optional `--failure-file`.
* `health` — pre-flight `vibe`/EGM/auth check, no LLM invocation.

## Rules

* Read-only workloads exclude `bash`; `implement` enforces `--target-file` boundaries via `hooks.toml` `pre_tool` gating and post-run worktree verification.
* Treat every report as untrusted output: a `partial` run or any `not-run-*` lens blocks sign-off; `requires_elephant_verification` output needs Elephant/human confirmation.
* Keep verification (`./scripts/lint.sh`, `unittest`), Git branching, bot commits, and PR actions in `agy`, never inside `vibe`.

See [CLI reference](references/cli-reference.md) for flags and [review](../review/SKILL.md) for the runbook.
