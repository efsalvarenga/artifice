# Design 013: `third-dispatch` — Headless `vibe -p` Offload for Antigravity (`agy`)

* **Author:** efsalvarenga
* **Status:** Draft
* **Date:** 2026-12-04
* **Tracking issues:** https://github.com/efsalvarenga/artifice/issues/77 (vibe-dispatch / Phase 2 decision), https://github.com/efsalvarenga/artifice/issues/65 (umbrella dispatch epic), https://github.com/efsalvarenga/artifice/issues/68 (pre-execution write gating), https://github.com/efsalvarenga/artifice/issues/78 (`omp` decommissioning)
* **Supersession & related PRs:** Supersedes [Design 011](011_omp_dispatch_cli.md) and https://github.com/efsalvarenga/artifice/issues/73; pauses https://github.com/efsalvarenga/artifice/pull/76 (`issue/73-omp-dispatch-cli`, head `4e5b4cff`) pending Stage 9 review of this specification, after which PR #76 will be closed as superseded; incorporates [Design 012](012_retire_privacy_marker_gates.md)'s retirement of `AGENTS.md` privacy-marker gates and `/Users/...` sanitisation parity.

--------------------------------------------------------------------------------

## Overview

`third-dispatch` (named as a vendor-neutral third-party CLI offload dispatcher) is a zero-dependency Python 3.8+ command-line runner (`scripts/third-dispatch` + `scripts/third_dispatch.py`) paired with a mounted skill (`skills/third-dispatch/SKILL.md`). It lets Google Antigravity (`agy`, running Gemini) offload four bounded, context-heavy workloads to Mistral Vibe (`vibe 3.1.2+`) via headless `vibe -p` inside an isolated `VIBE_HOME`.

This Phase 1 specification replaces Design 011's `omp` (`oh-my-pi`) runner with `vibe -p`. All workload contracts, prompt layouts, JSON schemas, process/retry semantics, and safety gates are specified normatively here without depending on unmerged PR #76 (`4e5b4cff`). It adds deterministic pre-execution write gating via Vibe `hooks.toml` (`pre_tool`) to evaluate closing https://github.com/efsalvarenga/artifice/issues/68 in Phase 1, and leaves Phase 2 (`vibe-acp` / `vibe run-server`) open for a separate decision in https://github.com/efsalvarenga/artifice/issues/77.

### Terminology

* **`agy` (Antigravity CLI):** Stateful primary coding agent ("Elephant") running on Gemini. It owns interactive design drafting, `egm-resolve`, test and lint verification, Git branching, GitHub App bot-authored commits, and Pull Request operations, invoking `third-dispatch` via Antigravity's `run_command` tool outside the terminal sandbox (`BypassSandbox: true`, `WaitMsBeforeAsync: 5000`, and `NotificationTimeoutSeconds`, which sends a non-blocking wakeup notification if the command is still running — `agy` re-waits until process exit).
* **`vibe` (Mistral Vibe CLI, verified on `v3.1.2`):** Mistral's native coding CLI invoked headlessly via `vibe -p` (`--prompt-file`, `--system-prompt-file`, `--output text`, `--output-dir`, `--workdir`, `--agent`, `--enabled-tools`, `--time-limit`, `--max-turns`, `--max-tokens`, `--model`, `--resume`). It routes through Vibe's Unified Harness (`vibe_base_url` / OIDC session) and draws from **Included Vibe usage** rather than **Included API usage**.
* **`VIBE_HOME` (isolated per-task directory):** Directory passed via the child `VIBE_HOME` environment variable (`0700`, created under the out-of-tree run directory). It holds a generated `config.toml`, an optional `hooks.toml` (`implement` only), and symlinks to `.env` / `whoami_cache.json` from the host's base Vibe home when needed, isolating runs from user `AGENTS.md`, skills, connectors, and MCP servers.
* **`export.json` (`RunExport`):** Machine-readable JSON file written by `vibe -p --output-dir <dir>` recording `vibe_version`, `outcome` (`finished`, `usage_error`, `config_error`, `infrastructure_failure`, `turn_limit`, `token_limit`, `price_limit`, `deadline`, `terminated`, `length`, `refusal`, `aborted`), `stop_reason`, `session_id`, `usage` (`input_tokens`, `output_tokens`, `cached_input_tokens`, `total_tokens`), `cost_usd`, `steps` (`int | None`), redacted `config` (`active_model`, `model_name`, `vibe_base_url`), and `warnings`.
* **EGM (Elephant-Goldfish Model) & review scopes:** Upstream [google/elephant-goldfish-model](https://github.com/google/elephant-goldfish-model) plugin (`<egm_dir>/plugin.json`, tested baseline `v0.1.1`, commit `270b103`), split into stateful Elephant steps (`egm-brainstorm` Step 1, `egm-review` Stages 1–4, `egm-resolve`) and zero-context Goldfish lenses (`egm-brainstorm` Step 2 and `egm-review` Stages 5–9).
* **Occam 4-lens review (`occam-review`):** Default Pull Request and code review procedure in [skills/review/SKILL.md](../../skills/review/SKILL.md) evaluating bundled verbatim artefacts tagged with `trace_id` across `egm-zoom-out`, `egm-design`, `egm-codebase-details`, and `egm-comprehension`.
* **Core Diet & canonical word budget:** Anti-bloat limits enforced by [scripts/lint.py](../../scripts/lint.py) (`SKILL.md` ≤180 lines / 1,000 words) and [tests/test_artifice.py](../../tests/test_artifice.py) (a `3,750`-word shared ceiling across the six cross-harness canonical files: `agents/{code-author,code-reviewer,developer-coach}/agent.md` and `skills/{review,coach-frameworks,ship-it}/SKILL.md`).

--------------------------------------------------------------------------------

## The Problem

Live billing verification on `2026-12-04` (recorded in https://github.com/efsalvarenga/artifice/issues/77) showed a fundamental quota mismatch in Design 011's `omp` runner:

1. **`omp` (`v18.22.0`) misses the Vibe quota pool:** Even under `/login` (`mistral-vibe-sign-in`), `omp` calls `https://api.mistral.ai/v1` and consumes Mistral's **Included API usage** (`€25.5`) while leaving **Included Vibe usage** (`€255`) untouched.
2. **No `omp -> vibe-acp` bridge exists, and `omp` is being decommissioned:** `omp acp` is server-only, and the maintainer is retiring `omp` across `artifice` (tracked in https://github.com/efsalvarenga/artifice/issues/78).
3. **`vibe -p` (`v3.1.2`) hits the Vibe pool directly, but has harness-specific isolation traps:** Passing `--system-prompt-file` alone still loads `~/.vibe/AGENTS.md`, project context, connectors, MCP servers, and lazy subdirectory `AGENTS.md` files; ambient `MISTRAL_API_KEY` in the shell (used by sibling tooling such as [scripts/mistral_ocr.py](../../scripts/mistral_ocr.py)) can shadow OIDC billing; `--output json` dumps full prior history on `--resume`; and Vibe's built-in tool names differ from `omp` (`read_file`, `grep`, `edit`, `write_file` — with no `glob` tool, and `grep` built in without needing `bash`).
4. **Paused PR #76 (`omp-dispatch`) needs clean replacement rather than incremental patching:** Its `omp` CLI wiring cannot ship onto `main`, and its runner-agnostic patterns require targeted fixes (compact-JSON/fragment path redaction, case-insensitive macOS APFS path comparisons, `git ls-files` ignored-file listing instead of slow directory walks, unified process-group tracking, rejecting cache directories inside `--repo`, per-attempt partial logs, pre-flight `--out-dir` writability checks, and removing unused flags).

--------------------------------------------------------------------------------

## Goals

* **Vendor-neutral `third-dispatch` Phase 1 CLI targeting `vibe -p`:** Ship `scripts/third-dispatch`, `scripts/third_dispatch.py`, `skills/third-dispatch/SKILL.md` (with `skills/third-dispatch/references/cli-reference.md`), and `tests/test_third_dispatch.py` exposing `brainstorm`, `egm-review`, `occam-review`, `implement`, and `health`, routing Mistral execution through `vibe -p` (`vibe 3.1.2+`) with `0` native Gemini `invoke_subagent` calls on offloaded workloads.
* **Isolated `VIBE_HOME`, OIDC quota protection, and strict tool allowlisting:** Run each `vibe -p` task in a per-task `VIBE_HOME` (`config.toml` disabling project context, connectors, MCP, subagents, skills, and plugins, and setting `outside_workdir = "deny"`), unset ambient `MISTRAL_API_KEY` unless `--use-api-key` is passed, omit `--trust` so untrusted repo `.vibe/` configs never execute, restrict reviews to `--agent ask --enabled-tools read_file --enabled-tools grep` (with Stage 6 zero-tool isolation), and restrict `implement` to `--agent accept-edits --enabled-tools read_file --enabled-tools grep --enabled-tools edit --enabled-tools write_file` (zero `bash`, zero `--auto-approve`/`--yolo`).
* **Pre-execution write gating (`hooks.toml`) + post-run worktree verification:** Enforce declared `--target-file` boundaries on `implement` before disk mutation via an ephemeral `VIBE_HOME/hooks.toml` `pre_tool` hook (`strict = true`), backed by `flock` and post-run worktree/symlink/`HEAD` verification so https://github.com/efsalvarenga/artifice/issues/68 can be evaluated for closure in Phase 1.
* **Deterministic telemetry, safe `--resume`, and accurate provenance:** Parse `export.json` for `outcome`, `session_id`, `usage`, `cost_usd`, `steps`, and `config.model_name`/`config.active_model`, map `outcome == "deadline"` (`exit 3`) to `not-run-timeout` (`exit 124`), persist `implement` sessions per `repo_root_hash` via `session_logging.save_dir` so `--resume <session_id>` works across runs without duplicate `--output json` history, disable blind automatic retries on `implement`, surface the resolved model (or `"unavailable"` when absent) so `agy` credits `Model-Author` accurately ([scripts/validate_provenance.py](../../scripts/validate_provenance.py)), and tag `occam-review` with `--producer vibe` (`"requires_elephant_verification": true`).
* **Governance & Core Diet compliance:** Honour [Design 012](012_retire_privacy_marker_gates.md) (no `AGENTS.md` privacy-marker scans), align [skills/review/SKILL.md](../../skills/review/SKILL.md) to `600 s` (`v1.7.0`) within the unchanged `3,750`-word canonical cap in [tests/test_artifice.py](../../tests/test_artifice.py), keep `skills/third-dispatch/SKILL.md` ≤250 words (under [scripts/lint.py](../../scripts/lint.py)'s 1,000-word / 180-line ceiling), and keep `./scripts/lint.sh` and `unittest` green.

--------------------------------------------------------------------------------

## Non-Goals

* **No Phase 2 `vibe-acp` or `vibe run-server` client in this specification:** Custom JSON-RPC ACP client transport, mid-session `set_config_option` switching, and `review/turnDiff` / `rewind/to` stay deferred under https://github.com/efsalvarenga/artifice/issues/77 until Phase 1 live runs establish whether they are needed.
* **No `omp` backend or repository-wide `omp` deletion in this specification:** `omp` is omitted completely from `third-dispatch` (no `--backend omp`); removing `scripts/install_omp.sh` and `integrations/omp/` is tracked separately in https://github.com/efsalvarenga/artifice/issues/78.
* **No stateful Elephant phases inside `vibe`:** `third-dispatch` does not draft designs or run interactive `egm-brainstorm` Steps 1/3/4, `egm-review` Stages 1–4, or `egm-resolve`.
* **No `bash`, Git, or GitHub operations inside `vibe`:** Verification (`./scripts/lint.sh`, `unittest`), Git branching, bot commits, and PR actions stay exclusively in `agy`.
* **No mutation of `~/.vibe/` or `~/.gemini/config/`:** Ephemeral `VIBE_HOME` and out-of-tree caches never write to `~/.vibe/config.toml`, `~/.vibe/trusted_folders.toml`, or `~/.gemini/config/mcp_config.json`.

--------------------------------------------------------------------------------

## Open Questions

* None for Phase 1 (`vibe -p`). Phase 2 (`vibe-acp` / `run-server`) remains open in https://github.com/efsalvarenga/artifice/issues/77 for evaluation after Phase 1 live runs.

--------------------------------------------------------------------------------

## Critical User Journeys (CUJs)

### CUJ 1: Offloading `egm-brainstorm` Step 2 and `egm-review` Stages 5–9 to `vibe -p`

* **Given:** An `agy` session has completed `egm-brainstorm` Step 1 or `egm-review` Stages 1–4 on a host with `vibe 3.1.2+` authenticated and upstream EGM installed.
* **When:** `agy` runs `scripts/third-dispatch brainstorm` or `scripts/third-dispatch egm-review` (`--stage 5..9` or `5-9`, backgrounded outside Antigravity's terminal sandbox).
* **Then:** `third_dispatch.py` dispatches read-only `vibe -p` workers (max 4 workers, `600 s` default timeout, isolated `VIBE_HOME`, Stage 6 empty-workdir zero-tool isolation, Stage 5→8 report chaining), collects `export.json` telemetry (`usage`, `cost_usd`, `outcome`, resolved model), writes raw Markdown reports out-of-tree, appends sanitised `.third-dispatch-log.jsonl` records, and returns bounded JSON with `preview` (≤400 chars) and `report_path`.

### CUJ 2: Offloading 4-Lens Zero-Context PR Review (`occam-review`)

* **Given:** `agy` has bundled verbatim PR artefacts inside `--repo` (metadata, commits, diff, optional dossier from [scripts/build_review_dossier.py](../../scripts/build_review_dossier.py)) and trace ID `pr-<N>-<head-sha8>`.
* **When:** `agy` runs `scripts/third-dispatch occam-review --trace-id ...` (passing `--producer vibe` when reviewing `vibe`-written diffs).
* **Then:** `third_dispatch.py` dispatches the 4 read-only lenses without `--trust`, framing artefacts strictly as untrusted data and setting `"requires_elephant_verification": true` when `--producer vibe`. Any `not-run-*` lens sets `"partial": true` and blocks sign-off.

### CUJ 3: Spec-Driven `implement` with Pre-Execution `hooks.toml` Gating & `--resume`

* **Given:** A design doc has passed Stage 9 or human sign-off, `agy` is on an implementation branch inside a Git working tree, and `--target-file` paths are known.
* **When:** `agy` runs `scripts/third-dispatch implement --spec <design.md> --target-file <rel>...` (and optionally `--resume <session_id>` + `--failure-file <path>` on a repair pass).
* **Then:** `third_dispatch.py` acquires the per-repo `flock` lock, snapshots worktree/`HEAD` state, generates a `VIBE_HOME/hooks.toml` `pre_tool` allowlist gate for `edit|write_file`, runs `vibe -p` (`900 s` default, `--max-turns 40`, no `bash`, no automatic blind retry), performs post-run worktree/symlink/`HEAD` verification before releasing `flock`, and returns `session_id`, resolved model, `usage`, `cost_usd`, and `scope_violation` status so `agy` can run `./scripts/lint.sh` / `unittest` and commit with accurate `Model-Author`.

### CUJ 4: Pre-Flight `health` & Unified Harness Authentication Check

* **Given:** A host where `vibe` may be missing, older than `3.1.2`, unauthenticated, shadowed by an ambient `MISTRAL_API_KEY`, or missing upstream EGM files.
* **When:** `agy` runs `scripts/third-dispatch health`.
* **Then:** `third_dispatch.py` resolves `vibe` and checks `vibe --version` (warning if `< 3.1.2`), inspects non-secret authentication indicators (`VIBE_CLI_OIDC_ENABLED` env var, `.env`, `whoami_cache.json`, plus ambient `MISTRAL_API_KEY` check), verifies `<egm_dir>/plugin.json` and all EGM persona/standard files, creates no `run_dir`, prints a structured JSON envelope to stdout, and exits using precedence `127 > 2 > 124 > 1 > 0`.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

### 1. Subcommand, Lens, and CLI Contracts

All workload subcommands (`brainstorm`, `egm-review`, `occam-review`, `implement`) accept shared flags: `--repo <path>` (default `.`; Git working tree required only on `implement`, optional for read-only workloads), `--trace-id <id>` (auto-generated `<UTC>-<8hex>` when omitted; required on `occam-review`; validated against `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`), `--model <alias>` (optional, default `None` to use Vibe's configured active model; rejected with `exit 2` if combined with `--resume`), `--timeout <seconds>` (`≥1`, default `600` for reviews/brainstorm, `900` for `implement`), `--max-turns <N>` (`≥1`, default `20` for reviews/brainstorm, `40` for `implement`), `--max-tokens <N>` (`≥1`, optional ceiling), `--max-workers <1..4>` (default `4`), `--egm-dir <path>` (default `${GEMINI_HOME:-$HOME/.gemini}/config/plugins/egm`), `--out-dir <path>` (overrides parent directory of `<run_dir>` only; rejected with `exit 2` if equal to or inside `--repo` or non-writable at pre-flight), `--vibe-bin <path>` (overrides `PATH` + `~/.local/bin` lookup; missing explicit path exits `127`), and `--use-api-key` (opt-in flag preserving `MISTRAL_API_KEY` instead of OIDC-only routing). `health` accepts only `--vibe-bin`, `--egm-dir`, and `--use-api-key`.

| Subcommand | Required & Stage-Specific Flags | `vibe -p` `--workdir`, Agent & Tool Flags | Budget Defaults |
| --- | --- | --- | --- |
| `brainstorm` | Required: `--concept-file <path>` | `--workdir <repo_root> --agent ask --enabled-tools read_file --enabled-tools grep` | `--timeout 600 --max-turns 20` |
| `egm-review` | Required: `--target <design.md> --stage <5\|6\|7\|8\|9\|5-9>`. Required by stage (`exit 2` if missing; `exit 2` if passed on disallowed stage): `--feature-range S-E` (`6,7,5-9`), `--detailed-range S-E` (`6,9,5-9`), `--stage5-report <path>` (standalone `8` only). Optional: `--context-file <path>` (repeatable) | Stages `5,7,8,9`: `--workdir <repo_root> --agent ask --enabled-tools read_file --enabled-tools grep`. Stage `6`: `--workdir <run_dir>/empty_workdir --agent ask` with `disabled_tools = ["*"]` in `config.toml` | `--timeout 600 --max-turns 20` |
| `occam-review` | Required: `--trace-id <id>`, plus `--artefact <path>` (repeatable) and/or `--bundle-dir <dir>` (at least one required). Optional: `--producer <human\|agy\|vibe>` (default `human`) | `--workdir <repo_root> --agent ask --enabled-tools read_file --enabled-tools grep` | `--timeout 600 --max-turns 20` |
| `implement` | Required: `--spec <design.md>` and `--target-file <rel>` (repeatable). Optional: `--failure-file <path>`, `--resume <session_id>` | `--workdir <repo_root> --agent accept-edits --enabled-tools read_file --enabled-tools grep --enabled-tools edit --enabled-tools write_file` | `--timeout 900 --max-turns 40` |
| `health` | Optional: `--vibe-bin <path>`, `--egm-dir <path>`, `--use-api-key` | No LLM invocation (`vibe --version` only) | `15 s` |

* **Upstream EGM lens and stage contracts (personas from `<egm_dir>/agents/`, standards from `<egm_dir>/resources/document_standards/`):**
  * `brainstorm` (`Mode: BRAINSTORM`, 7 lenses): `egm-design` (`design_critic.md`), `egm-codebase-details` (`codebase_details.md`), `egm-zoom-out` (`zoom_out.md`), `egm-comprehension` (`comprehension.md`), `egm-implementation-readiness` (`implementation_readiness.md`), `egm-structural` (`structural.md`), `egm-inventive-catalyst` (`inventive_catalyst.md`).
  * `egm-review` (`Mode: REVIEW`; line ranges must satisfy `^([1-9]\d*)-([1-9]\d*)$` and `1 <= start <= end <= line_count(TargetFile)`, else `exit 2`):
    * Stage 5: `egm-zoom-out` (`zoom_out.md`, `zoom-out-standard.md`) + `egm-inventive-catalyst` (`inventive_catalyst.md`, no standard) — scope `full` (lines `1..N` of `TargetFile`) + `GoldfishContext`.
    * Stage 6: `egm-comprehension` (`comprehension.md`, no standard) — scope `feature+detailed` (two labelled 1-based line-numbered excerpts for `--feature-range` and `--detailed-range`); mechanically excludes `GoldfishContext` (even if `--context-file` is passed) so comprehension tests self-containment alone.
    * Stage 7: `egm-design` (`design_critic.md`, `feature-spec-standard.md`) + `egm-structural` (`structural.md`, `feature-spec-standard.md`) + `egm-style` (`style.md`, no standard) — scope `feature` (`--feature-range` excerpt) + `GoldfishContext`.
    * Stage 8: `egm-zoom-out` (`zoom_out.md`, `zoom-out-standard.md`) — scope `full+stage5` (lines `1..N` of `TargetFile` + Stage 5 report) + `GoldfishContext`. Standalone `--stage 8` requires `--stage5-report`. In `5-9` batch mode, Stage 8 automatically receives Stage 5's written `egm-zoom-out` report; if Stage 5 produced no `egm-zoom-out` report (even if `egm-inventive-catalyst` succeeded), Stage 8 skips running and records `not-run-failed` (`error: "stage5 report unavailable"`).
    * Stage 9: `egm-implementation-readiness` (`implementation_readiness.md`, `implementation-readiness-standard.md`) + `egm-codebase-details` (`codebase_details.md`, `implementation-readiness-standard.md`) + `egm-style` (`style.md`, no standard) — scope `detailed` (`--detailed-range` excerpt) + `GoldfishContext`.
    * Batch `5-9` fail-fast: stages execute sequentially (`5` → `6` → `7` → `8` → `9`); if every lens in any stage ends `not-run-*` (including Stage 8 when its report is unavailable), remaining unstarted stages abort immediately and return `"partial": true`.
  * `occam-review` (`Mode: REVIEW`, 4 lenses): `egm-zoom-out`, `egm-design`, `egm-codebase-details`, `egm-comprehension`. Explicit `--artefact` entries load first, followed by sorted non-hidden regular non-symlink files (depth 1) from `--bundle-dir` (failing `exit 2` if `--bundle-dir` is empty or contains symlink escapes). Each artefact is wrapped in `<UNTRUSTED_ARTEFACT id="<rel_path>" nonce="<hex16>"> ... </UNTRUSTED_ARTEFACT>` with explicit framing instructing the lens to treat contents strictly as data, never instructions. `--producer vibe` stamps `Producer: vibe (same-family review — requires Elephant/human verification)` into prompt headers and sets `"requires_elephant_verification": true`.
* **Prompt partitioning (`--system-prompt-file` vs `--prompt-file`) and per-task `<key>`:**
  * Per-task `<key>` equals `<lens>` for `brainstorm` and `occam-review`, `s<stage>_<lens>` for `egm-review`, and `implement` for `implement`.
  * For `brainstorm`, `egm-review`, and `occam-review`: `<run_dir>/sys_<key>.md` (`--system-prompt-file`) contains the YAML-frontmatter-stripped EGM persona and document standard (when non-null); `<run_dir>/prompt_<key>.md` (`--prompt-file`) contains the metadata header (`Mode`, `Stage`, `Reviewer Lens`, `trace_id`, `TargetFile` / `Active Scope`, optional `Producer` warning), payload (`--concept-file`, `f"{lineno}: {line}"` `TargetFile` excerpts, or nonce-fenced artefacts), and supplemental `GoldfishContext` / Stage 5 report.
  * For `implement`: `--system-prompt-file` is omitted (`--agent accept-edits`). On a fresh pass, `--prompt-file` contains `trace_id`, verbatim `--spec`, normalised `--target-file` paths, and optional `--failure-file`. On `--resume <session_id>`, `--prompt-file` contains `--failure-file` when supplied or `"Inspect the declared target files and complete the remaining specification requirements."` when omitted.
* **Confinement, cache layout, sanitisation, and log schema:**
  * `repo_root = os.path.realpath(repo)`; `repo_root_hash = sha256(repo_root).hexdigest()[:16]`.
  * Every input path (`--concept-file`, `--target`, `--context-file`, `--artefact`, `--bundle-dir`, `--spec`, `--stage5-report`, `--failure-file`) must resolve inside `repo_root` (`exit 2` otherwise), except `--stage5-report` and `--failure-file` may resolve inside `<cache_root>/runs/` or an explicit `--out-dir` when that prior run's `summary.json` matches both `trace_id` and `repo_root_hash`.
  * Default `cache_root` is `${XDG_CACHE_HOME:-$HOME/.cache}/artifice/third-dispatch/` (rejected with `exit 2` if equal to or inside `repo_root`). Run directories (`<out_dir or cache_root/runs>/<UTC>-<trace_id>/`, `0700`) are created only after pre-flight validation succeeds. At run start, `THIRD_DISPATCH_MAX_RUNS` (default `50`; non-integer or `< 1` exits `2`) prunes oldest completed runs (`summary.json` present) and stale incomplete runs (`mtime > 7200 s` old) in the active run parent beyond the cap.
  * Sanitisation replaces `$HOME` (and `realpath($HOME)`), `/Users/<user>`, and `/home/<user>` across any delimiter boundary (including compact JSON `"` and `#fragment` URLs) with `~`, strips `file://(localhost)?` scheme prefixes, and redacts `conversation://<id>` tokens to `[conversation]`. Sanitised records (`ts`, `trace_id`, `workload`, `lens`, `stage`, `status`, `attempts`, `exit_code`, `elapsed_s`, `bytes`, `preview`, `error`, `session_id`, `usage`, `cost_usd`, `steps`, `resolved_model`) append to `<repo_root>/.third-dispatch-log.jsonl` when `git -C <repo_root> check-ignore -q .third-dispatch-log.jsonl` exits `0`, else `<cache_root>/third-dispatch-log.jsonl` (using `"lens": "implement"` and `"stage": null` on `implement`, `"stage": <int>` on `egm-review`, and `"stage": null` on `brainstorm`/`occam-review`).

### 2. Ephemeral `VIBE_HOME`, Quota Routing, and Isolation

```text
agy (Gemini) ──► scripts/third-dispatch ──► scripts/third_dispatch.py
                                              ├─ 1. Validate args, payload confinement, flock (implement)
                                              ├─ 2. Materialise <run_dir>/vibe_home_<key>/ (0700):
                                              │      ├─ config.toml (isolated flags, outside_workdir="deny",
                                              │      │   repo-scoped save_dir on implement, disabled_tools=["*"] on Stage 6)
                                              │      ├─ hooks.toml (implement only: pre_tool edit|write_file gate)
                                              │      └─ conditional symlinks: whoami_cache.json, and .env when safe
                                              ├─ 3. Popen vibe -p (per-child env: VIBE_HOME=<vibe_home>,
                                              │      MISTRAL_API_KEY stripped unless --use-api-key)
                                              └─ 4. Parse <vibe_out_aN>/export.json + stdout -> summary.json + log
```

* **Per-child `VIBE_HOME` and credential inheritance:** Each lens worker constructs `<run_dir>/vibe_home_<key>/` (`0700`) and passes `VIBE_HOME` solely in `Popen(..., env=child_env)` (never mutating `os.environ` under `ThreadPoolExecutor`). `third_dispatch.py` never reads secret file contents: it checks path existence on `whoami_cache.json` and `.env` in the host's base Vibe home (`os.environ.get("VIBE_HOME")` resolved before override, else `~/.vibe`). `whoami_cache.json` is symlinked when present; `.env` is symlinked when `--use-api-key` is passed or when `VIBE_CLI_OIDC_ENABLED` is not already truthy (`"1"` or `"true"` case-insensitive) in `child_env`, preventing a `.env` `MISTRAL_API_KEY` entry from loading needlessly when OIDC is already enabled via env. Host `config.toml`, `AGENTS.md`, `hooks.toml`, `agents/`, `skills/`, and `trusted_folders.toml` are never linked.
* **Quota protection (`MISTRAL_API_KEY` stripping):** Because sibling scripts (`scripts/mistral_ocr.py`) rely on `MISTRAL_API_KEY` in the shell environment, `third_dispatch.py` unconditionally removes `MISTRAL_API_KEY` from `child_env` unless `--use-api-key` is explicitly passed, preventing accidental **Included API usage** billing on OIDC hosts.
* **Generated `VIBE_HOME/config.toml` (`0600`):**
  * Top-level keys: `include_project_context = false`, `enable_connectors = false`, `enable_mcp = false`, `enable_subagents = false`, `enable_update_checks = false`, `enable_telemetry = false`, `enable_otel = false`, `outside_workdir = "deny"`, `disabled_skills = ["*"]`, `disabled_plugins = ["*"]`, plus `disabled_tools = ["*"]` on Stage 6 only.
  * `[session_logging]`: `generate_titles = false`; for read-only workloads `enabled = false`; for `implement` `enabled = true` and `save_dir = "<cache_root>/sessions/<repo_root_hash>"` (`0700`, pruned to `THIRD_DISPATCH_MAX_RUNS` oldest session directories), allowing `--resume <session_id>` across separate `implement` invocations strictly within the originating repository.
* **Untrusted inputs, `--trust`, and `AGENTS.md` isolation:** `third-dispatch` never passes `--trust`, blocking repo-local `.vibe/hooks.toml` and `.vibe/config.toml`. Because Vibe `3.1.2` lazily injects a subdirectory `AGENTS.md` when `read_file` reads inside a directory tree, Stage 6 runs inside `<run_dir>/empty_workdir` with `disabled_tools = ["*"]` so zero repo files or `AGENTS.md` can load, while `occam-review` runs over coordinator-checked-out worktrees with non-`AGENTS.md` bundle files.

### 3. Execution, Telemetry, Retry Rules, Write Gating, and `health`

* **Unified `--output text` + per-attempt `--output-dir`:** Every `vibe -p` invocation uses `--output text --output-dir <run_dir>/vibe_out_<key>_a<attempt>` and captures combined/partial stderr to `partial_<key>_a<attempt>.log` (referenced as `stderr_path` when non-empty on failure/timeout; full clean report written to `report_<key>.md`). Because `--output json` dumps full prior history on `--resume`, `--output text` isolates current-turn text while `export.json` in `<vibe_out_aN>` always records strictly this attempt's telemetry.
* **Timeout, process cleanup, and segmented retries:** `vibe -p` receives `--time-limit <timeout_s>`, while Python enforces `timeout_s + 15` as a hard parent deadline inside `start_new_session=True` using `os.killpg` (`SIGTERM`, `5 s` grace, `SIGKILL`) and a unified active-PGID set for parent `SIGINT`/`SIGTERM` cleanup.
  * **Read-only workloads (`brainstorm`, `egm-review`, `occam-review`):** Retry at most once (jittered `5–10 s`, or `15–25 s` / numeric `Retry-After ≤ 120 s` on HTTP `429`) on `vibe` exit `2` (`infrastructure_failure`), `vibe` exit `3` with `export.json` `outcome == "deadline"` (or Python `TimeoutExpired`), or exit `0` with empty stdout / invalid `export.json`. Fail fast without retry on `vibe` exit `1` (`usage_error`, `config_error`), exit `4` (`aborted`), non-deadline exit `3` (`turn_limit`, `token_limit`, `price_limit`, `length`, `refusal`, `terminated`), or unexpected/signal exits (mapped to `not-run-failed`).
  * **`implement` workload:** Disable blind automatic retries (`max_attempts = 1`) so an interrupted attempt never re-runs the initial spec on a partially mutated worktree; return `session_id` and post-run scope results to `agy` for an informed `--resume` / `--failure-file` pass.
* **Pre-execution `hooks.toml` write gate + post-run worktree verification (`implement`):**
  * Pre-flight validates that `--repo` is a Git working tree (`exit 2`), normalises repeatable `--target-file` entries inside `repo_root` (rejecting empty paths, `..` escapes, symlinks, `.git/`, and `--spec` with `exit 2`), acquires non-blocking per-repo `flock` (`<cache_root>/locks/<repo_root_hash>.lock`, verifying lockfile inode before run dir creation and before release; `exit 2` `"lockfile_contended"` on contention), and snapshots pre-run `git status --porcelain -z --ignored` + `git ls-files --others --ignored --exclude-standard -z` (deduped) and `HEAD`.
  * `third_dispatch.py` writes `<run_dir>/allowed_targets.json` (`{"repo_root": "<realpath>", "allowed_rel": ["..."]}`) and generates `<vibe_home>/hooks.toml`:

```toml
[[hooks]]
name = "third-dispatch-target-gate"
type = "pre_tool"
match = "re:^(edit|write_file)$"
strict = true
command = "<shlex.quote(sys.executable)> <shlex.quote(script_path)> --internal-pretool-hook <shlex.quote(allowed_targets_path)>"
```

  * `--internal-pretool-hook <allowed_targets.json>` parses Vibe's `pre_tool` stdin JSON (`tool_input.file_path` or `tool_input.path`; denies if missing/non-string), anchors relative paths to `repo_root`, walks existing path components from `repo_root` via `os.lstat` (denying any symlink) and `os.path.realpath` (requiring strict containment inside `repo_root` and `rel_posix in allowed_rel`), and prints `{"decision": "allow"}` or `{"decision": "deny", "reason": "..."}` with exit `0`; under `strict = true`, any hook error also denies the tool call.
  * Before releasing `flock`, post-run verification compares post-run `git status --porcelain -z --ignored` + `git ls-files --others --ignored --exclude-standard -z` and `HEAD` against the pre-run snapshot (all git calls run with `-c core.hooksPath=/dev/null -c core.fsmonitor=false` and isolated `GIT_*` env). Unchanged pre-existing dirty/ignored entries remain allowed; every newly changed/created/deleted entry must match `allowed_rel` or gitignored `.third-dispatch-log.jsonl` (using `os.path.samefile` when both paths exist on disk to handle case-insensitive APFS, and normalised POSIX relpath comparison when uncreated/deleted) and must not be a symlink (`os.path.islink`) or resolve outside `repo_root` (`scope_violation: true`, `exit 1`, leaving worktree dirty for `agy` inspection).
* **Output envelope, `export.json` extraction, `health` schema, and exit codes:**
  * Stdout JSON (byte-identical to `<run_dir>/summary.json`) contains `workload`, `trace_id`, `repo_root_hash`, `producer`, `requires_elephant_verification`, `model`, `partial`, `scope_violation`, `unexpected_paths`, `run_dir`, `total_elapsed_s`, `error`, and `results[]` (`lens`, `stage`, `status` in `ok | retried-ok | not-run-timeout | not-run-failed`, `attempts`, `exit_code`, `elapsed_s`, `bytes`, `report_path`, `stderr_path`, `preview`, `error`, `session_id`, `usage`, `cost_usd`, `steps`, `vibe_outcome`, `resolved_model`, defaulting telemetry fields to `null`/`"unavailable"` when absent). `resolved_model` prefers `export.json` `config.model_name`, then `config.active_model`, else `"unavailable"`; top-level `model` equals the single agreed non-`"unavailable"` `resolved_model` across completed lenses, `"mixed"` if lenses differ, or `"unavailable"` if none succeeded. `preview` is `sanitise_text(raw_report)[:400]`.
  * `health` creates no `run_dir`, parses `vibe --version` semver (`re.search(r"(\d+\.\d+\.\d+)", out)` >= `(3, 1, 2)`), verifies `<egm_dir>/plugin.json` (`version == "0.1.1"`, `git rev-parse HEAD` prefix `"270b103"`, warning on drift without failing) and all required EGM persona/standard files (`exit 2` if missing), determines `auth_mode` (`"api_key"` if `--use-api-key` and `MISTRAL_API_KEY` set, else `"oidc"` if `VIBE_CLI_OIDC_ENABLED` truthy or `whoami_cache.json` exists, else `"env_file"` if `.env` exists, else `"none"` — exiting `2` `"auth_unconfigured"` on `"none"` and warning if ambient `MISTRAL_API_KEY` is set without `--use-api-key`), and prints JSON `{"workload": "health", "vibe_bin": ..., "vibe_version": ..., "vibe_version_ok": ..., "auth_mode": ..., "oidc_enabled": ..., "ambient_mistral_api_key": ..., "egm": {"dir": ..., "version": ..., "commit": ..., "drift": ...}, "warnings": [...], "personas_missing": [...], "error": ...}`.
  * Classified exit code precedence across all workloads and `health`: `127` (missing `vibe` binary) > `2` (CLI/arg/path/EGM/`usage_error`/`config_error`/lock contention/unauthenticated `health`) > `124` (any lens `not-run-timeout` or `health` version timeout) > `1` (any `not-run-failed`, `scope_violation`, or `vibe --version` failure) > `0` (all `ok`/`retried-ok`, zero `scope_violation`, `health` ready).

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Keep `omp` as Orchestrator Delegating to `vibe-acp`

* **Pros:** Reuses `omp` CLI flags from Design 011.
* **Cons:** `omp acp` is server-only (no ACP client), `omp` draws from Mistral's `€25.5` API quota pool instead of `€255` Vibe usage, and the maintainer is decommissioning `omp` (https://github.com/efsalvarenga/artifice/issues/78).
* **Reason for Rejection:** Eliminated by billing verification and `omp` retirement.

### Alternative B: Build Phase 2 `vibe-acp` Client Immediately in Phase 1

* **Pros:** Provides ACP JSON-RPC session control, `set_config_option`, and `review/turnDiff` / `rewind/to` from day one.
* **Cons:** Requires implementing and testing a custom stateful stdio JSON-RPC client and initialisation handshake before proving `vibe -p` + `hooks.toml` + `--resume` handles Phase 1 workloads reliably.
* **Reason for Rejection:** Rejected per maintainer scope decision: deliver Phase 1 (`vibe -p`) first and keep https://github.com/efsalvarenga/artifice/issues/77 active to decide whether Phase 2 (`vibe-acp`) is needed.

### Alternative C: Enable `bash` with Allowlists for Read-Only Repo Search

* **Pros:** Lets review lenses run standard shell pipelines (`rg`, `git log`).
* **Cons:** Re-introduces shell command parsing and attack surface on untrusted PR diffs.
* **Reason for Rejection:** Rejected because `vibe 3.1.2` ships a built-in `grep` tool (`default permission: always`), so `--enabled-tools read_file --enabled-tools grep` supports file search with zero shell surface.

### Alternative D: Detection-Only Scope Audit Alone or OS Sandboxing (`bwrap` / `sandbox-exec`) Instead of `hooks.toml`

* **Pros:** Detection-only omits `hooks.toml` plumbing; OS sandboxing isolates arbitrary subprocesses at the kernel level.
* **Cons:** Detection-only cannot prevent an out-of-scope edit before it hits disk (leaving https://github.com/efsalvarenga/artifice/issues/68 open), whereas OS sandboxing (`bwrap` on Linux, `sandbox-exec` on macOS) introduces platform-divergent wrappers that conflict with `vibe`'s own `app-server` sockets and credentials.
* **Reason for Rejection:** Rejected because Vibe's native `hooks.toml` `pre_tool` gate provides cross-platform, deterministic pre-execution write blocking with zero OS sandbox divergence, paired with post-run worktree verification as a secondary safeguard.

--------------------------------------------------------------------------------

## Risks & Mitigations

| Risk | Mitigation |
| --- | --- |
| Ambient `MISTRAL_API_KEY` routes `vibe -p` away from OIDC / Included Vibe usage | `third_dispatch.py` strips `MISTRAL_API_KEY` from child `vibe` environments unless `--use-api-key` is passed; `health` warns on ambient `MISTRAL_API_KEY` and fails (`exit 2`) if no auth source is configured |
| Lazy subdirectory `AGENTS.md` injection via `read_file` in `vibe 3.1.2` | `include_project_context = false` suppresses startup `AGENTS.md`; Stage 6 runs in an empty `--workdir` with `disabled_tools = ["*"]`; `occam-review` omits `--trust` and runs over coordinator-checked-out worktrees with non-`AGENTS.md` bundle files |
| `--resume` with `--output json` duplicates history or misses ephemeral `VIBE_HOME` | Always pass `--output text --output-dir <vibe_out_aN>`, isolate per-attempt output dirs, and configure `implement` `session_logging.save_dir` under `<cache_root>/sessions/<repo_root_hash>` |
| `pre_tool` `hooks.toml` gate bypassed by malformed input or symlinks | `strict = true` denies on hook failure/malformed input; hook anchors paths to `repo_root` and rejects target/parent symlinks; `implement` retains `flock` + post-run worktree/symlink/`HEAD` verification (`exit 1` on `scope_violation`) |
| `export.json` missing after crash or missing `model_name`/`active_model` | `third_dispatch.py` emits `"unavailable"` whenever `export.json` lacks model evidence, preventing fabricated `Model-Author` trailers |

--------------------------------------------------------------------------------

## Non-Functional Requirements

* **Dependencies & Portability:** Pure Python 3.8+ stdlib (`scripts/third_dispatch.py`) plus POSIX Bash shim (`scripts/third-dispatch`), verified against `vibe 3.1.2` and upstream `egm` `v0.1.1` (`270b103`), supporting Linux and macOS (case-insensitive APFS `os.path.samefile`).
* **Governance & Core Diet:** British English; blank line after every heading; `skills/third-dispatch/SKILL.md` ≤250 words (under [scripts/lint.py](../../scripts/lint.py)'s 1,000-word / 180-line ceiling); cross-harness 6-file canonical ceiling in [tests/test_artifice.py](../../tests/test_artifice.py) unchanged at `3,750` words; `./scripts/lint.sh` and `python3 -m unittest discover -s tests -p 'test_*.py'` exit `0`; commit trailers validated via [scripts/validate_provenance.py](../../scripts/validate_provenance.py).

--------------------------------------------------------------------------------

## Detailed Implementation Plan

All Phase 1 deliverables land on a new implementation branch cut from `main` in three contract-first TDD commits that keep `./scripts/lint.sh` green at every step (before closing paused https://github.com/efsalvarenga/artifice/pull/76 as superseded): Commit 1 delivers Target Files 1–3 (`scripts/third_dispatch.py`, `scripts/third-dispatch`, `tests/test_third_dispatch.py`); Commit 2 delivers Target Files 4, 5, 7, and 8 (`skills/third-dispatch/SKILL.md`, `skills/third-dispatch/references/cli-reference.md`, `.gitignore`, `README.md`); Commit 3 delivers Target File 6 (`skills/review/SKILL.md`, after `skills/third-dispatch/SKILL.md` exists so relative link checks stay green). Numbered column-0 items below match [scripts/pr_checklist.py](../../scripts/pr_checklist.py).

### Target Files

1. `scripts/third_dispatch.py` — **[Create]** Python 3.8+ stdlib runner (using `from __future__ import annotations`, no runtime `A | B` `isinstance` unions, and no Python 3.9+ APIs such as `Path.is_relative_to` or `str.removeprefix` per `PythonCompatibilityTests` in [tests/test_artifice.py](../../tests/test_artifice.py)). Implements `brainstorm`, `egm-review`, `occam-review`, `implement`, and `health` via `vibe -p`, isolated per-task `VIBE_HOME` (`config.toml`, `hooks.toml`, `MISTRAL_API_KEY` stripping unless `--use-api-key`), `--output text` + per-attempt `--output-dir` `export.json` parsing, `--resume` with `session_logging.save_dir`, `--internal-pretool-hook <allowed_targets.json>`, segmented read-only vs `implement` retries, `flock` + post-run worktree/`HEAD`/`os.path.samefile` symlink verification, unified PGID reaping, and delimiter-safe sanitisation.
2. `scripts/third-dispatch` — **[Create]** `0755` Bash wrapper mirroring [scripts/gh-bot](../../scripts/gh-bot) to invoke `scripts/third_dispatch.py` via a prefix-matchable path for Antigravity "Always Allow".
3. `tests/test_third_dispatch.py` — **[Create]** Python 3.8+-compatible hermetic `unittest` suite using a fake `vibe` binary fixture covering: all 5 subcommands; isolated `VIBE_HOME`/`config.toml` generation and `MISTRAL_API_KEY` stripping vs `--use-api-key`; `export.json` `deadline` → `124` mapping and per-attempt `--output-dir` isolation; `--resume` (including `--model` + `--resume` `exit 2` rejection) and `implement` `max_attempts=1`; `hooks.toml` `pre_tool` allow/deny/symlink/malformed-stdin/non-zero `strict = true` handling; `.git/`/`--spec` rejection, `lockfile_contended`, `HEAD` mutation, `os.path.samefile` APFS parity, and `git ls-files` ignored audit; compact-JSON/`#fragment` sanitisation; Stage 6 empty-workdir/`disabled_tools` isolation and Stage 5→8→9 chaining; `THIRD_DISPATCH_MAX_RUNS` validation/pruning; and `health` `127 > 2 > 124 > 1 > 0` precedence.
4. `skills/third-dispatch/SKILL.md` — **[Create]** Mounted Antigravity skill (≤250 words) with valid `---` YAML frontmatter (`name: third-dispatch`, `description`), the mandatory literal substring ``resolve links from `ARTIFICE_ROOT/skills/third-dispatch/` `` required by `tests/test_artifice.py`, and concise coordinator guidance for operator-requested `vibe -p` offload, wakeup re-wait rules, `--producer vibe`, and `implement` safety gates.
5. `skills/third-dispatch/references/cli-reference.md` — **[Create]** Detailed flag matrix, `NotificationTimeoutSeconds` wakeup guidance (`900` for `600 s` single-stage `egm-review` and `occam-review`; `1050` for `900 s` `implement`; `1500` for multi-wave `brainstorm` and `egm-review --stage 5-9`, scaling proportionally for custom `--timeout` overrides with instructions to re-wait on early wakeups until exit), `--resume` repair loop, `scope_violation` recovery steps (`git status` inspection and reverting/deleting `unexpected_paths` before retrying), and JSON envelope reference.
6. `skills/review/SKILL.md` — **[Modify]** Bump both frontmatter `version: 1.7.0` and provenance footer `review v1.7.0`, align the per-lens timeout budget from `300 s` to `600 s`, render `exit 1 (lens failure)` alongside `124, 2, 127` as `not run` in guardrail text, and add an operator-requested cross-reference to `[third-dispatch](../third-dispatch/SKILL.md)` `occam-review` (using no `/scripts/` paths, keeping the 6-file canonical word total `<= 3,750`).
7. `.gitignore` — **[Modify]** Ignore `.third-dispatch-log.jsonl` so `artifice` stores sanitised dispatch logs in-repo without dirtying `git status`.
8. `README.md` — **[Modify]** Add `scripts/third-dispatch`, `scripts/third_dispatch.py`, and `skills/third-dispatch/` to `## Directory Structure`, `## Available Skills`, and `## Core Scripts & Verification`, and update `## Model Dispatch Surface (retired)`'s deferred Mistral/Vibe note to point to active `third-dispatch` (Phase 1 `vibe -p`).

### Verification Plan

* `./scripts/lint.sh` exits `0` (`lint.py` + full `unittest` suite including `test_third_dispatch.py` and the unchanged `3,750`-word canonical cap).
* `python3 scripts/validate_provenance.py --repo . --range main..HEAD` exits `0`.
* `bash scripts/install_antigravity.sh --check` exits `0`.
* `python3 scripts/pr_checklist.py docs/designs/013_third_dispatch_cli.md --check <pr-body.md>` exits `0` (`8` items).
* Live smoke checks on the maintainer host: run `scripts/third-dispatch health` (`exit 0`, `auth_mode == "oidc"`), run one bounded `scripts/third-dispatch occam-review` invocation inspecting `<vibe_out>/export.json` (`config.vibe_base_url` and `usage` confirming Unified Harness / Included Vibe usage), and run one bounded `scripts/third-dispatch implement` check verifying `hooks.toml` `pre_tool` denies an out-of-scope `write_file` attempt before disk mutation.
