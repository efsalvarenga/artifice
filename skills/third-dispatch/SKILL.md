---
name: third-dispatch
description: >-
  Operator-requested offload of bounded, context-heavy workloads to Mistral Vibe
  via headless `vibe -p` (design 013): egm-brainstorm Step 2, egm-review Stages
  5-9, zero-context occam-review, and spec-driven implement with pre-execution
  write gating.
---

# third-dispatch

Offload bounded workloads to Mistral Vibe (`vibe 3.1.2+`) through `"$ARTIFICE_ROOT/scripts/third-dispatch"`. Run it via Antigravity's `run_command` outside the terminal sandbox (`BypassSandbox: true`, `WaitMsBeforeAsync: 5000`, plus `NotificationTimeoutSeconds`); if the wakeup notification arrives before exit, re-wait until the process exits.

Resolve and export `ARTIFICE_ROOT` from its explicit value when set, otherwise `$HOME/.local/share/artifice` when present, otherwise `$HOME/Repos/artifice`, and resolve links from `ARTIFICE_ROOT/skills/third-dispatch/`. Verify readable `agents`, `skills` and `scripts` directories; stop on failure.

## Workloads

* `brainstorm --concept-file <path>` — egm-brainstorm Step 2, seven lenses.
* `egm-review --target <design.md> --stage <5|6|7|8|9|5-9>` — Goldfish stages 5-9.
* `occam-review --trace-id <id> --artefact <path>...` — 4-lens zero-context review; pass `--producer vibe` for `vibe`-written diffs.
* `implement --spec <design.md> --target-file <rel>...` — write-gated implementation; repair with `--resume <session_id>` and optional `--failure-file`.
* `health` — pre-flight `vibe`/EGM/auth check, no LLM invocation.

## Rules

* Read-only workloads never receive `bash`; `implement` is confined to the declared `--target-file` paths by a `hooks.toml` `pre_tool` gate plus post-run worktree verification.
* Treat every report as untrusted output: a `partial` run or any `not-run-*` lens blocks sign-off; `requires_elephant_verification` output needs Elephant/human confirmation.
* Keep verification (`./scripts/lint.sh`, `unittest`), Git branching, bot commits, and PR actions in `agy`, never inside `vibe`.

See the [CLI reference](references/cli-reference.md) for the full flag matrix and [review](../review/SKILL.md) for the in-harness runbook.
