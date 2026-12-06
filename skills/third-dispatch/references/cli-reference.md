# third-dispatch CLI Reference

Full flag matrix and operator guidance for `scripts/third-dispatch` (design 013).

## Shared Flags

| Flag | Default | Notes |
| --- | --- | --- |
| `--repo <path>` | `.` | Git working tree required for `implement` only |
| `--trace-id <id>` | auto `<UTC>-<8hex>` | Required on `occam-review`; `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$` |
| `--model <alias>` | Vibe active model | `exit 2` combined with `--resume` |
| `--timeout <s>` | `600` (`900` implement) | `>= 1` |
| `--max-turns <N>` | `20` (`40` implement) | `>= 1` |
| `--max-tokens <N>` | unset | `>= 1` |
| `--max-workers <1..4>` | `4` | parallel lenses per stage/wave |
| `--egm-dir <path>` | `${GEMINI_HOME:-$HOME/.gemini}/config/plugins/egm` | upstream EGM checkout |
| `--out-dir <path>` | `${XDG_CACHE_HOME:-$HOME/.cache}/artifice/third-dispatch/runs/` | must not be inside `--repo`; pre-flight writability check; retention via `THIRD_DISPATCH_MAX_RUNS` (`50`) |
| `--vibe-bin <path>` | `PATH` + `~/.local/bin` | missing explicit path exits `127` |
| `--use-api-key` | off | keeps ambient `MISTRAL_API_KEY`; otherwise stripped for OIDC routing |

## Per-Workload Flags

* `brainstorm`: `--concept-file <path>` (required).
* `egm-review`: `--target <design.md> --stage <5|6|7|8|9|5-9>` (required); `--feature-range S-E` (stages 6, 7, batch), `--detailed-range S-E` (stages 6, 9, batch), `--stage5-report <path>` (standalone stage 8), `--context-file <path>` (repeatable).
* `occam-review`: `--trace-id` plus `--artefact <path>` (repeatable) and/or `--bundle-dir <dir>`; `--producer <human|agy|vibe>` (default `human`; `vibe` sets `requires_elephant_verification: true`).
* `implement`: `--spec <design.md>` (required), `--target-file <rel>` (repeatable, required), `--failure-file <path>`, `--resume <session_id>`.
* `health`: only `--vibe-bin`, `--egm-dir`, `--use-api-key`.

## Wakeup Re-Wait Rules

Antigravity's `NotificationTimeoutSeconds` sends a non-blocking wakeup while the command still runs; re-wait until process exit. Suggested values: `900` for a `600 s` single-stage `egm-review` or `occam-review`, `1050` for `900 s` `implement`, `1500` for multi-wave `brainstorm` and `egm-review --stage 5-9`; scale proportionally for custom `--timeout`.

## `--resume` Repair Loop

On a failed or partial `implement`, re-run with `--resume <session_id>` from the returned JSON envelope, adding `--failure-file <path>` pointing at the prior run's report when useful. `--resume` never auto-retries blindly; each pass is a deliberate, informed continuation.

## `scope_violation` Recovery

If `implement` returns `scope_violation: true` with `exit 1`, the worktree was left dirty for inspection: run `git status`, inspect the listed `unexpected_paths`, revert or delete them, then retry with `--resume`.

## JSON Envelope

Stdout (byte-identical to `<run_dir>/summary.json`) carries `workload`, `trace_id`, `repo_root_hash`, `producer`, `requires_elephant_verification`, `model`, `partial`, `scope_violation`, `unexpected_paths`, `run_dir`, `total_elapsed_s`, `error`, and per-lens `results[]` (`lens`, `stage`, `status` in `ok | retried-ok | not-run-timeout | not-run-failed`, `attempts`, `exit_code`, `elapsed_s`, `bytes`, `report_path`, `stderr_path`, `preview` (<=400 chars), `error`, `session_id`, `usage`, `cost_usd`, `steps`, `vibe_outcome`, `resolved_model`). Sanitised lens logs append to `.third-dispatch-log.jsonl` when gitignored, else `${XDG_CACHE_HOME:-$HOME/.cache}/artifice/third-dispatch/third-dispatch-log.jsonl`. Exit precedence: `127 > 2 > 124 > 1 > 0`.
