# Design 014: Artifice Repository Analysis, Simplification, and Growth Refactor Plan

* **Author:** efsalvarenga
* **Status:** Draft
* **Date:** 2026-12-12
* **Tracking issues:**
  * Umbrella audit: https://github.com/efsalvarenga/artifice/issues/22
  * Prerequisite (`omp` decommissioning): https://github.com/efsalvarenga/artifice/issues/78
  * Deferred Phase 2 evaluation (`vibe-acp`): https://github.com/efsalvarenga/artifice/issues/77
  * Work Item 1 (Unified installer core): https://github.com/efsalvarenga/artifice/issues/82
  * Work Item 2 (Repo-agnostic review dossier): https://github.com/efsalvarenga/artifice/issues/83
  * Work Item 3 (Deterministic review-comment poster): https://github.com/efsalvarenga/artifice/issues/84
  * Work Item 4 (Consolidated static governance linter): https://github.com/efsalvarenga/artifice/issues/85
  * Work Item 5 (Canonical prompt deduplication): https://github.com/efsalvarenga/artifice/issues/88
  * Work Item 6 (OCR & dispatch boundary hardening): https://github.com/efsalvarenga/artifice/issues/86
  * Work Item 7 (Test suite speed & stderr hygiene): https://github.com/efsalvarenga/artifice/issues/89
  * Work Item 8 (Design lifecycle registry): https://github.com/efsalvarenga/artifice/issues/87

--------------------------------------------------------------------------------

## Overview

This specification documents a full-repository architectural analysis of `efsalvarenga/artifice` at `main` (`4565823`, following https://github.com/efsalvarenga/artifice/pull/81) and defines an incremental, wave-ordered refactor plan optimised for maximum simplicity and sustainable growth. It fulfils the audit mandate of https://github.com/efsalvarenga/artifice/issues/22 while keeping https://github.com/efsalvarenga/artifice/issues/78 as the prerequisite surface-pruning step and keeping Phase 2 (`vibe-acp`) deferred under https://github.com/efsalvarenga/artifice/issues/77.

### Terminology

* **`agy`:** Google Antigravity CLI, acting as stateful primary orchestrator ("Elephant").
* **`copilot`:** GitHub Copilot CLI and VS Code Copilot harness.
* **`vibe`:** Mistral Vibe CLI (`vibe -p`), targeted by [third-dispatch](../../skills/third-dispatch/SKILL.md) ([Design 013](013_third_dispatch_cli.md)).
* **EGM:** Upstream `google/elephant-goldfish-model` plugin (`v0.1.1`, commit `270b103`), externalised per [Design 006](006_externalise_egm_plugin.md).
* **Core Diet:** Line and word budgets enforced by [scripts/lint.py](../../scripts/lint.py) (`global-agents.md` <= 140 lines / 1,400 words; `SKILL.md` <= 180 lines / 1,000 words; `agent.md` <= 900 words; adapters <= 60 lines) and the canonical prompt cap in [tests/test_artifice.py](../../tests/test_artifice.py) (`<= 3,750` words).
* **Live anchor:** `~/.local/share/artifice`, symlinked directly to the physical Artifice checkout so edits take effect on fresh sessions without a build step ([Design 007](007_unified_harness_mounting.md)).

--------------------------------------------------------------------------------

## Repository Analysis & Health Baseline

At commit `4565823`, Artifice comprises **63 tracked files (`12,970` lines)** with `./scripts/lint.sh` passing cleanly and `152` `unittest` cases completing in `48.722 s` (standalone suite `~50.4 s` summed per file, `~48.0 s` combined run).

| Directory | Files | Lines | Words | Assessment |
| --- | --- | --- | --- | --- |
| `(root)` (`README.md`, `.gitignore`) | 2 | 205 | 2,098 | Healthy; `.gitignore` omits retired `.omp-dispatch-log.jsonl` |
| `.github/` (`pull_request_template.md`) | 1 | 16 | 104 | Healthy; clean projection target for `scripts/pr_checklist.py` |
| `rules/` (`global-agents.md`) | 1 | 54 | 688 | Healthy (`54/140` lines, `688/1400` words) |
| `agents/` | 3 | 209 | 1,926 | Bloated by duplicated rules (`code-author` at `827/900` words = `91.9%`) |
| `skills/` | 7 | 410 | 3,671 | `skills/review/SKILL.md` mixes prose automation; `third-dispatch` uncounted in canonical cap |
| `integrations/` | 6 | 54 | 609 | `integrations/omp/` slated for deletion (https://github.com/efsalvarenga/artifice/issues/78); Copilot boilerplate duplicated |
| `scripts/` | 13 | 4,133 | 15,223 | Mixed: strong auth/provenance core; duplicated installers, stale dossier, inline `gh` prose |
| `tests/` | 6 | 3,413 | 10,416 | Thorough coverage, but `~48.7 s` latency and uncaptured negative-test `stderr` |
| `docs/` | 24 | 4,476 | 62,677 | Historical status header drift across `001`–`013`; `github_app_bot_setup.md` has residual `omp` text |

### What Is Healthy (Explicitly Keep Untouched)

Applying Occam's Razor and YAGNI, the following architectural pillars are sound and must **not** be churned:

1. **Live-anchor symlink mounting:** Direct symlinks from client homes to `~/.local/share/artifice` avoid compilation, packaging, and copy drift.
2. **Standalone single-file Python 3.8+ standard-library scripts:** Zero third-party dependencies and zero cross-script Python imports mean individual scripts (such as [scripts/lint.py](../../scripts/lint.py), which [tests/test_governance.py](../../tests/test_governance.py) and [tests/test_artifice.py](../../tests/test_artifice.py) copy standalone into temporary directories) run portably in any repository. Do not introduce a shared `scripts/_common.py` internal package.
3. **Hardened provenance, auth, and checklist tools:** [scripts/validate_provenance.py](../../scripts/validate_provenance.py) (`145` lines), [scripts/github_app_auth.py](../../scripts/github_app_auth.py) (`1,021` lines) plus [scripts/gh-bot](../../scripts/gh-bot) (`7` lines), and [scripts/pr_checklist.py](../../scripts/pr_checklist.py) (`125` lines) are cohesive, security-hardened (`O_NOFOLLOW`, `dir_fd`, `/dev/fd` signing, isolated `git interpret-trailers`), and free of bloat.
4. **Deferred Phase 2 `vibe-acp` JSON-RPC daemon:** Keep `vibe-acp` / `vibe run-server` deferred under https://github.com/efsalvarenga/artifice/issues/77 until live Phase 1 `third-dispatch` (`vibe -p`, `--resume`, `hooks.toml`) usage reveals measurable multi-turn bottlenecks.

### Defects, Bloat & Growth Bottlenecks Found

1. **Unretired `omp` surface (Prerequisite — https://github.com/efsalvarenga/artifice/issues/78):** [scripts/install_omp.sh](../../scripts/install_omp.sh) (`206` lines), `integrations/omp/`, `lint.py` `OMP_TOOLS`, and `OmpInstallerTests` remain active on `main`. Audit addenda: untracked `.omp-dispatch-log.jsonl` is absent from [.gitignore](../../.gitignore) (dirtying `git status` locally), and [docs/github_app_bot_setup.md](../github_app_bot_setup.md) lines `3` and `9` still mention `omp`.
2. **Duplicated, stale Bash installers (Work Item 1):** [scripts/install_antigravity.sh](../../scripts/install_antigravity.sh) (`136` lines) and [scripts/install_copilot.sh](../../scripts/install_copilot.sh) (`107` lines) duplicate ~95 lines of path validation (`resolve_parent_path`, `inside`), preflight loops, and per-link `python3 -c` invocations. Both hardcode stale preflight source lists omitting [skills/ship-it/SKILL.md](../../skills/ship-it/SKILL.md), [skills/third-dispatch/SKILL.md](../../skills/third-dispatch/SKILL.md), [scripts/lint.py](../../scripts/lint.py), [scripts/pr_checklist.py](../../scripts/pr_checklist.py), [scripts/github_app_auth.py](../../scripts/github_app_auth.py), [scripts/gh-bot](../../scripts/gh-bot), [scripts/third-dispatch](../../scripts/third-dispatch), and [scripts/third_dispatch.py](../../scripts/third_dispatch.py). Furthermore, `install_antigravity.sh:90-98` inspects `skills.json` with fragile `grep -q '~'` / `grep -q "$anchor/skills"` checks rather than structural JSON parsing.
3. **Repo-specific and stale dossier/rubric logic (Work Item 2):** [scripts/build_review_dossier.py](../../scripts/build_review_dossier.py) (`136` lines) retains dead `find_decisions_file()` (lines `25-34`), unused `--files` / `changed_files` parameters (lines `69, 123-128`), a stale Design 001 docstring referencing retired Qwen/NeMo models (lines `4-6`), hardcoded repo-name branches (`arete`, `emergent` at lines `86-99`), unconditional RPG `Narrative Sovereignty` ("world lore or character backstory" at line `82`) injected into every software repository, and narrow rule discovery (`AGENTS.md` and `.agents/AGENTS.md` only, missing `.github/copilot-instructions.md`, `GEMINI.md`, `.agents/rules/*.md`, and `artifice`'s own `rules/global-agents.md`). Similarly, Pillar 8 (`LORE_LOCALISATION`) in [agents/code-reviewer/agent.md](../../agents/code-reviewer/agent.md) (line `45`) and [skills/review/references/review-framework.md](../../skills/review/references/review-framework.md) (lines `78-86`) states creative-lore prohibitions unconditionally.
4. **Prose-enforced GitHub posting & sanitisation (Work Item 3):** [skills/review/SKILL.md](../../skills/review/SKILL.md) Section 3 (`Coordinator-Owned GitHub Posting`, line `40`) embeds ~215 words of manual `gh api`/`jq`/`PATCH` invocations, sanitisation patterns (`/home/...`, `/Users/...`, `file://`, `conversation://`), idempotency marker handling (`<!-- artifice-review:<trace_id> -->`), `.artifice-review-log.jsonl` logging, and retry logic. This duplicates `sanitise_text()` in [scripts/third_dispatch.py](../../scripts/third_dispatch.py) (lines `104-114`), runs bare `gh` rather than [scripts/gh-bot](../../scripts/gh-bot) when configured, and omits a `.gitignore` check before writing `.artifice-review-log.jsonl` into consuming repositories.
5. **Split static checks & fence-parsing defect (Work Item 4):** Static prompt-governance checks are split between [scripts/lint.py](../../scripts/lint.py) and `test_live_repository_and_canonical_word_budget` in [tests/test_artifice.py](../../tests/test_artifice.py) (lines `505-526`). The test hardcodes 6 files, omitting [skills/third-dispatch/SKILL.md](../../skills/third-dispatch/SKILL.md), which currently omits the `${ARTIFICE_ROOT:-$HOME/Repos/artifice}` fallback on line `12`. Meanwhile, `lint.py` (lines `22, 89-96, 108`) uses fixed 3-backtick matching (`r"```.*?```"` and `startswith("```")`), which misparses 4-backtick fences and `~~~` tilde fences.
6. **Canonical prompt bloat via cross-file duplication (Work Item 5):** The 6 tracked canonical files total `3,626 / 3,750` words (`96.7%`), while all 7 cross-harness files (`+213` words for `skills/third-dispatch/SKILL.md`) reach `3,839` words (`89` over the `3,750` ceiling), with [agents/code-author/agent.md](../../agents/code-author/agent.md) at `827 / 900` words (`91.9%`). Repeated prose includes `ARTIFICE_ROOT` resolution (10+ times), British English and Markdown blank-line rules already enforced by [rules/global-agents.md](../../rules/global-agents.md) and `lint.py`, the 4-Test Lesson Acceptance Gate (duplicated in [agents/developer-coach/agent.md](../../agents/developer-coach/agent.md) and [skills/coach-frameworks/SKILL.md](../../skills/coach-frameworks/SKILL.md)), overlapping 5 Coaching Pillars vs 6 Evaluation Dimensions in [coaching-framework.md](../../skills/coach-frameworks/references/coaching-framework.md), the 8-Pillar list (duplicated across `code-reviewer` and [review-framework.md](../../skills/review/references/review-framework.md)), and the human-only merge rule (3 files).
7. **HTTP timeout, signal-handler, and magic-constant gaps (Work Item 6):** [scripts/mistral_ocr.py](../../scripts/mistral_ocr.py) calls `urllib.request.urlopen(req)` (line `110`) with no `timeout=`, calls `sys.exit(1)` inside library helper `get_api_key()` (line `46`), and is missing from `README.md` `## Core Scripts & Verification`. [scripts/third_dispatch.py](../../scripts/third_dispatch.py) overwrites process-wide `SIGINT`/`SIGTERM` handlers in `install_signal_cleanup()` (lines `531-544`, `1392`) without restoring prior handlers on return, and hardcodes EGM baseline strings `"0.1.1"` and `"270b103"` inline in `run_health()` (lines `1259, 1267, 1270`).
8. **Slow subprocess-heavy `unittest` suite & stderr leaks (Work Item 7):** `ThirdDispatchTestBase.setUp` in [tests/test_third_dispatch.py](../../tests/test_third_dispatch.py) (lines `117-171`) runs 4 `git` subprocesses per test across `56` tests (`224` `git` invocations for identical initial trees, taking `19.56 s`), `test_adapter_scalars_frontmatter_and_cli` in [tests/test_artifice.py](../../tests/test_artifice.py) (lines `433-439`) spawns `50` subprocesses of `lint.py`, and [tests/test_provenance.py](../../tests/test_provenance.py) (`9.02 s`) executes external subprocesses for pure message-validation permutations. Passing test runs also leak expected `error:` and `warning:` lines onto `stderr` ([tests/test_artifice.py](../../tests/test_artifice.py) lines `59-68`, [tests/test_github_app_auth.py](../../tests/test_github_app_auth.py) line `375`).
9. **Design document status drift (Work Item 8):** Without touching immutable historical specs, `docs/designs/` headers no longer reflect reality (`001`–`004` say `Approved` though retired; `006` and `007` say `Proposed` though merged; `011` says `Draft` though superseded by `013`; `013` says `Draft` though Phase 1 shipped in https://github.com/efsalvarenga/artifice/pull/81).

--------------------------------------------------------------------------------

## Goals

* **Zero obsolete harness baggage:** Complete `omp` retirement (https://github.com/efsalvarenga/artifice/issues/78) and add missing `.gitignore` / setup-doc cleanups.
* **Single installer core, zero Bash drift:** Replace ~240 lines of duplicated Bash preflight/symlink/path-resolution boilerplate across Antigravity and Copilot installers with one zero-dependency Python installer core invoked by thin Bash shims, structural JSON checks, and auto-discovered preflight targets.
* **Code over prose for operational steps:** Move deterministic GitHub review-comment sanitisation, bot-routed idempotent posting, and `.artifice-review-log.jsonl` logging into a dedicated helper (`scripts/review_comment.py`), and consolidate all static prompt-governance checks into [scripts/lint.py](../../scripts/lint.py).
* **Repo-agnostic review invariants:** Strip hardcoded sibling repo checks and dead code from [scripts/build_review_dossier.py](../../scripts/build_review_dossier.py), and scope creative-lore sovereignty conditionally to creative/narrative repositories.
* **Reclaim canonical prompt headroom:** Reduce the 7-file canonical total below `3,200 / 3,750` words and bring [agents/code-author/agent.md](../../agents/code-author/agent.md) below `700 / 900` words so future capabilities add without budget crises.
* **Fast, quiet verification:** Cut `./scripts/lint.sh` test wall-clock runtime from `~48.7 s` to `<= 12 s` with zero uncaptured `stderr` output on passing runs.
* **Clear architectural registry:** Document the lifecycle status (`Active`, `Superseded`, `Retired`, `Historical`) of `docs/designs/001`–`014` in `docs/designs/README.md`.

## Non-Goals

* Modifying [scripts/github_app_auth.py](../../scripts/github_app_auth.py), [scripts/gh-bot](../../scripts/gh-bot), [scripts/validate_provenance.py](../../scripts/validate_provenance.py), or [scripts/pr_checklist.py](../../scripts/pr_checklist.py).
* Introducing a shared `scripts/_common.py` module that breaks standalone single-file script portability (e.g. copying [scripts/lint.py](../../scripts/lint.py) standalone).
* Implementing Phase 2 `vibe-acp` / `vibe run-server` ahead of live Phase 1 evidence in https://github.com/efsalvarenga/artifice/issues/77.
* Editing immutable historical design/review files (`docs/designs/001_*`–`013_*`, `docs/reviews/*`) or adding `.github/workflows/` CI gates.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

Refactors are structured in four dependency-ordered waves so each work item lands cleanly in its own PR without cross-branch conflicts.

```text
Wave 1: Surface Pruning & Installer Core
  [Issue #78: Decommission omp + .gitignore/.md addenda] ──► [Work Item 1: Python installer core + shims]

Wave 2: Code Over Prose & Governance Consolidation (parallelisable after Wave 1 or independent)
  ├── [Work Item 2: Repo-agnostic build_review_dossier.py + conditional Pillar 8]
  ├── [Work Item 3: scripts/review_comment.py deterministic poster/sanitiser]
  └── [Work Item 4: Consolidated scripts/lint.py + fence-aware parser + third-dispatch fallback]

Wave 3: Prompt Diet & Runtime/Test Ergonomics
  ├── [Work Item 5: Canonical prompt deduplication]  (depends on #78, Work Item 3, Work Item 4)
  ├── [Work Item 6: mistral_ocr.py timeouts & third_dispatch.py signal/constant cleanup]
  └── [Work Item 7: unittest acceleration (<= 12 s) & clean stderr]  (depends on #78, Work Item 1)

Wave 4: Architectural Discoverability
  └── [Work Item 8: docs/designs/README.md lifecycle registry]  (depends on Work Items 1-7 settling or incrementally updated)
```

### Wave 1 — Surface Pruning & Installer Consolidation

1. **Work Item 0 — Prerequisite (https://github.com/efsalvarenga/artifice/issues/78):** Execute existing `omp` decommissioning scope, plus add `.omp-dispatch-log.jsonl` cleanup (or `.gitignore` entry if legacy logs remain local) and update [docs/github_app_bot_setup.md](../github_app_bot_setup.md) lines `3` and `9` to remove `omp` / `install_omp.sh`.
2. **Work Item 1 — Unified Installer Core (https://github.com/efsalvarenga/artifice/issues/82):**
   * Create `scripts/install_harness.py` (Python 3.8+ stdlib) encapsulating client-root normalisation (`GEMINI_HOME` / `COPILOT_HOME`), containment checks (rejecting anchor/checkout overlap), preflight classification (`missing`, `correct-link`, `conflict`), parent writability checks, auto-discovered canonical file inventory (`agents/*/agent.md`, `skills/*/SKILL.md`, `scripts/*.py`, `scripts/gh-bot`, `scripts/third-dispatch`, plus `integrations/copilot/agents/*.agent.md`), atomic `os.symlink` creation, and `json.loads` structural validation of `skills.json` (`entries[].path` checked against physical/anchor `skills` path with tilde rejection).
   * Thin [scripts/install_antigravity.sh](../../scripts/install_antigravity.sh) and [scripts/install_copilot.sh](../../scripts/install_copilot.sh) to ~10-line POSIX Bash shims passing `--harness antigravity` / `--harness copilot` to `scripts/install_harness.py`.
   * Migrate tests in [tests/test_artifice.py](../../tests/test_artifice.py) and [tests/test_governance.py](../../tests/test_governance.py) that relied on `BASH_ENV` overrides of Bash `cd`/`mkdir` functions (`test_unresolvable_parent_fails_before_mutation`, `test_destination_created_after_preflight_is_not_followed`, `test_later_runtime_failure_leaves_observable_partial_state`) to deterministic Python fault-injection tests preserving identical no-clobber guarantees.

### Wave 2 — Code Over Prose & Static Governance Unification

1. **Work Item 2 — Repo-Agnostic Dossier (https://github.com/efsalvarenga/artifice/issues/83):**
   * Simplify [scripts/build_review_dossier.py](../../scripts/build_review_dossier.py): delete dead `find_decisions_file()`, unused `--files` / `changed_files`, hardcoded `arete` / `emergent` branches, and unconditional RPG `Narrative Sovereignty`; update the docstring; expand rule discovery to `AGENTS.md`, `.agents/AGENTS.md`, `.github/copilot-instructions.md`, `GEMINI.md`, `.agents/rules/*.md`, and `rules/global-agents.md`; and emit creative-lore sovereignty only when matched project rule text mentions lore/narrative/worldbuilding.
   * Update Pillar 8 (`LORE_LOCALISATION`) in [agents/code-reviewer/agent.md](../../agents/code-reviewer/agent.md) and [skills/review/references/review-framework.md](../../skills/review/references/review-framework.md) so worldbuilding/lore checks apply conditionally to repositories declaring narrative sovereignty.
2. **Work Item 3 — Deterministic Review-Comment Poster (https://github.com/efsalvarenga/artifice/issues/84):**
   * Create `scripts/review_comment.py` (Python 3.8+ stdlib) implementing: (a) delimiter-safe sanitisation (`/home/<user>`, `/Users/<user>`, `file://`, `conversation://`); (b) idempotent PR comment lookup/create/update via `<!-- artifice-review:<trace_id> -->` with bounded retry (`<= 2` on transient `gh` errors); (c) automatic routing via [scripts/gh-bot](../../scripts/gh-bot) when a GitHub App config is present (`ARTIFICE_GH_APP_CONFIG`, `ARTIFICE_GH_APP_CONFIG_DIR`, or `~/.config/artifice/github-apps/<profile>.json`), falling back to `gh`; and (d) `.gitignore`-checked append to `.artifice-review-log.jsonl` (or XDG cache fallback).
   * Add hermetic tests (`tests/test_review_comment.py`, Python 3.8+ compatible) covering sanitisation, create-vs-patch idempotency, bot routing vs `gh` fallback, retry bounds, and `.gitignore` fallback.
   * Replace inline `gh api`/`PATCH`/sanitiser prose in [skills/review/SKILL.md](../../skills/review/SKILL.md) Section 3 with invocation instructions for `scripts/review_comment.py`.
3. **Work Item 4 — Static Governance Consolidation (https://github.com/efsalvarenga/artifice/issues/85):**
   * Fix fence scanning in [scripts/lint.py](../../scripts/lint.py) to track variable-length CommonMark fences (`>= 3` backticks or `>= 3` tildes, closing only on matching character with length `>=` opener).
   * Move the canonical aggregate word-budget check (`<= 3,750` words across all non-adapter `agents/*/agent.md` + `skills/*/SKILL.md`, auto-discovered), concrete `/Users/` and `/home/` home-path leakage check, and `${ARTIFICE_ROOT:-$HOME/Repos/artifice}` `/scripts/` fallback check from [tests/test_artifice.py](../../tests/test_artifice.py) into `scripts/lint.py` so `./scripts/lint.sh` enforces them for every consuming check automatically.
   * Update [skills/third-dispatch/SKILL.md](../../skills/third-dispatch/SKILL.md) line `12` to use `"${ARTIFICE_ROOT:-$HOME/Repos/artifice}/scripts/third-dispatch"` and clarify cross-harness host behaviour (`agy` `run_command` vs Copilot discovery).

### Wave 3 — Prompt Diet & Runtime/Test Ergonomics

1. **Work Item 5 — Canonical Prompt Deduplication (https://github.com/efsalvarenga/artifice/issues/88):**
   * Prerequisites: https://github.com/efsalvarenga/artifice/issues/78, https://github.com/efsalvarenga/artifice/issues/84, and https://github.com/efsalvarenga/artifice/issues/85.
   * Deduplicate prose owned by [rules/global-agents.md](../../rules/global-agents.md) or enforced mechanically by [scripts/lint.py](../../scripts/lint.py) across `agents/*/agent.md`, `skills/*/SKILL.md`, [skills/coach-frameworks/references/coaching-framework.md](../../skills/coach-frameworks/references/coaching-framework.md), [skills/review/references/review-framework.md](../../skills/review/references/review-framework.md), and `integrations/copilot/agents/*.agent.md`:
     * Single-line `ARTIFICE_ROOT` pointer referencing `rules/global-agents.md#canonical-resources` instead of repeating the 3-step fallback 10+ times.
     * Remove redundant British English, heading blank-line, and human-only merge restatements where `global-agents.md` and `lint.py` already own them, keeping concise role-specific behavioural rules.
     * Unify the 4-Test Lesson Acceptance Gate cleanly in one location (`developer-coach/agent.md`, cross-linked from `coach-frameworks/SKILL.md`) and reconcile the overlapping 5 Coaching Pillars vs 6 Dimensions in `coaching-framework.md`.
     * Keep only a compact pointer to the 8 Pillars in `code-reviewer/agent.md`, leaving rubric details in `review-framework.md`.
   * Target outcome: all 7 cross-harness files (`agents/*/agent.md` + `skills/*/SKILL.md`) total `< 3,200 / 3,750` words, with `agents/code-author/agent.md < 700 / 900` words.
2. **Work Item 6 — Runtime Boundary Hardening (https://github.com/efsalvarenga/artifice/issues/86):**
   * In [scripts/mistral_ocr.py](../../scripts/mistral_ocr.py): add explicit `HTTP_TIMEOUT_SECONDS = 60` (`timeout=` parameter on `urllib.request.urlopen`), replace `sys.exit(1)` in `get_api_key()` with a typed exception handled cleanly in `main()`, add CLI `--timeout`, and document `scripts/mistral_ocr.py` in `README.md` `## Core Scripts & Verification`.
   * In [scripts/third_dispatch.py](../../scripts/third_dispatch.py): capture and restore prior `SIGINT`/`SIGTERM` handlers in `install_signal_cleanup()` via a `try/finally` context in `main()`, and extract `"0.1.1"` and `"270b103"` into module constants (`EGM_BASELINE_VERSION`, `EGM_BASELINE_COMMIT`).
3. **Work Item 7 — Test Suite Acceleration & Clean Stderr (https://github.com/efsalvarenga/artifice/issues/89):**
   * Prerequisites: https://github.com/efsalvarenga/artifice/issues/78 and https://github.com/efsalvarenga/artifice/issues/82.
   * In [tests/test_third_dispatch.py](../../tests/test_third_dispatch.py): build the baseline template repo + EGM fixture once in `ThirdDispatchTestBase.setUpClass()` and copy via `shutil.copytree` (eliminating `224` `git init`/`commit` subprocess calls), and use `run_in_process()` for CLI validation/argument tests while keeping black-box `subprocess` smoke checks for the wrapper and process-group reaping.
   * In [tests/test_artifice.py](../../tests/test_artifice.py): keep `lint.check_yaml_frontmatter()` / `lint.lint_repository()` in-process for the 50 adapter scalar/tools permutations (`test_adapter_scalars_frontmatter_and_cli`), retaining 2–3 black-box CLI subprocess checks.
   * In [tests/test_provenance.py](../../tests/test_provenance.py): invoke `validate_provenance.validate_message()` in-process for message-syntax permutations while preserving subprocess black-box coverage for Git history modes, config isolation, and exit codes.
   * Capture `stderr` (`redirect_stderr(io.StringIO())` / subprocess capture) on intentional negative/warning tests in `tests/test_artifice.py` and `tests/test_github_app_auth.py` so passing runs emit clean test progress only.

### Wave 4 — Architectural Discoverability

1. **Work Item 8 — Design Lifecycle Registry (https://github.com/efsalvarenga/artifice/issues/87):**
   * Create `docs/designs/README.md` indexing `001`–`014` with columns `Design`, `Title`, `Status (Historical Header)`, `Lifecycle State` (`Active`, `Superseded by NNN`, `Retired`, `Draft — Partially Shipped`), `Tracking Issues / PRs`, and `Notes`, plus a link from [README.md](../../README.md). Historical design files (`001`–`013`) remain untouched.

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Incremental ad-hoc bugfixes without a design plan

* **Pros:** Zero upfront planning effort.
* **Cons:** Leaves installer drift, split `lint.py`/`test_artifice.py` checks, prose-embedded `gh` posting, and the `96.7%` canonical word-budget bottleneck unresolved.
* **Reason for Rejection:** Violates https://github.com/efsalvarenga/artifice/issues/22's mandate for systematic simplification and leaves growth blocked by word ceilings.

### Alternative B: Extract a shared `scripts/_common.py` internal helper package

* **Pros:** Avoids duplicating small helpers (`inside()`, `sanitise_text()`) across `scripts/third_dispatch.py`, `scripts/review_comment.py`, and `scripts/install_harness.py`.
* **Cons:** Breaks standalone single-file script execution and existing portable tests ([tests/test_governance.py](../../tests/test_governance.py) lines `355, 388`, [tests/test_artifice.py](../../tests/test_artifice.py) line `449`) that copy `lint.py` in isolation without sibling modules.
* **Reason for Rejection:** Rejected per YAGNI and portability; keeping each Python script self-contained preserves zero-config copying.

### Alternative C: Keep two Bash installers and extract a sourced `scripts/_installer_lib.sh`

* **Pros:** Avoids updating the 3 `BASH_ENV` fault-injection tests.
* **Cons:** Continues enforcing `skills.json` invariants via fragile `grep` heuristics rather than `json.loads`, and maintains Bash boilerplate for path normalisation and JSON inspection.
* **Reason for Rejection:** Rejected in favour of `scripts/install_harness.py` with thin Bash wrappers (matching `gh-bot` and `third-dispatch`), paired with clean Python fault-injection tests.

### Alternative D: Mutate historical `docs/designs/001_*`–`013_*` headers in place

* **Pros:** Each file header carries its latest lifecycle status directly.
* **Cons:** Violates Artifice's established convention ([Design 008](008_vibe_shrink_review_gh_posting.md) and [Design 012](012_retire_privacy_marker_gates.md)) of preserving merged design specifications as immutable historical records.
* **Reason for Rejection:** Rejected in favour of an index registry (`docs/designs/README.md`).

### Alternative E: Raise the `3,750`-word canonical cap instead of deduplicating prompts

* **Pros:** Instant budget relief without editing agent or skill Markdown files.
* **Cons:** Masks ongoing prose bloat across every harness session and fails to resolve cross-file contradictions.
* **Reason for Rejection:** Rejected; deduplicating first restores genuine headroom while preserving strict Core Diet discipline.

--------------------------------------------------------------------------------

## Risks & Mitigations

| Risk | Mitigation |
| --- | --- |
| Moving Bash installer logic into Python breaks existing `BASH_ENV` `cd`/`mkdir` fault-injection tests (`tests/test_artifice.py:142`, `tests/test_governance.py:223,283`) | Explicitly scope test migration in Work Item 1 using Python `os.symlink` / `os.chmod` / `patch` fault injection preserving the exact preflight-abort and no-clobber contracts |
| Concurrent edits to `agents/` and `skills/` cause merge conflicts between Work Items 3, 4, 5, and https://github.com/efsalvarenga/artifice/issues/78 | Enforce strict wave ordering: land https://github.com/efsalvarenga/artifice/issues/78 and Wave 2 (Work Items 3 and 4) before starting Wave 3 Work Item 5 |
| Moving canonical budget and `/Users/` checks out of `tests/test_artifice.py` reduces standalone `unittest` coverage | Retain thin unit tests in `tests/test_artifice.py` exercising `lint.check_core_diet()` and fence/link/home-leakage logic on synthetic fixtures while `lint.py` enforces live repo rules |
| Replacing subprocess loops in `tests/` hides real CLI entrypoint regressions | Keep dedicated black-box `subprocess` smoke tests per CLI entrypoint (`lint.py`, `validate_provenance.py`, `third-dispatch`, `install_*.sh`) covering argv parsing, exit codes, and `os.killpg` reaping |

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Work Items

1. Prerequisite (`omp` decommissioning) — Execute https://github.com/efsalvarenga/artifice/issues/78 (`scripts/install_omp.sh`, `integrations/omp/`, `lint.py` `OMP_TOOLS`, `OmpInstallerTests`, `test_governance.py` `"omp"` matrix, skill references, `README.md`), plus handle `.omp-dispatch-log.jsonl` in [.gitignore](../../.gitignore) and remove `omp` / `install_omp.sh` mentions in [docs/github_app_bot_setup.md](../github_app_bot_setup.md).
2. Unify harness installers (https://github.com/efsalvarenga/artifice/issues/82) — Implement `scripts/install_harness.py` (structural `json.loads` `skills.json` verification, auto-discovered preflight inventory, atomic `os.symlink`), thin [scripts/install_antigravity.sh](../../scripts/install_antigravity.sh) and [scripts/install_copilot.sh](../../scripts/install_copilot.sh) into wrapper shims, and migrate `BASH_ENV` tests in [tests/test_artifice.py](../../tests/test_artifice.py) and [tests/test_governance.py](../../tests/test_governance.py).
3. Make dossier repo-agnostic (https://github.com/efsalvarenga/artifice/issues/83) — Remove dead `find_decisions_file()`, `--files`/`changed_files`, hardcoded `arete`/`emergent` branches, and unconditional RPG lore injection from [scripts/build_review_dossier.py](../../scripts/build_review_dossier.py); broaden rule discovery (`.github/copilot-instructions.md`, `GEMINI.md`, `.agents/rules/*.md`, `rules/global-agents.md`); and gate Pillar 8 lore checks conditionally in [agents/code-reviewer/agent.md](../../agents/code-reviewer/agent.md) and [skills/review/references/review-framework.md](../../skills/review/references/review-framework.md).
4. Extract review-comment poster (https://github.com/efsalvarenga/artifice/issues/84) — Create `scripts/review_comment.py` (sanitisation, idempotent `<!-- artifice-review:<trace_id> -->` create/update, automatic `scripts/gh-bot` routing, bounded retries, `.gitignore`-safe `.artifice-review-log.jsonl` logging) with tests in `tests/test_review_comment.py`, and replace inline `gh`/sanitiser prose in [skills/review/SKILL.md](../../skills/review/SKILL.md) Section 3.
5. Consolidate static governance linter (https://github.com/efsalvarenga/artifice/issues/85) — Fix CommonMark variable-length backtick/tilde fence handling in [scripts/lint.py](../../scripts/lint.py); move canonical aggregate word-budget (auto-discovered across all 7 canonical files), home-path leakage, and `${ARTIFICE_ROOT:-$HOME/Repos/artifice}` `/scripts/` checks from [tests/test_artifice.py](../../tests/test_artifice.py) into `scripts/lint.py`; and fix [skills/third-dispatch/SKILL.md](../../skills/third-dispatch/SKILL.md) line `12` plus Copilot host guidance.
6. Deduplicate canonical prompt prose (https://github.com/efsalvarenga/artifice/issues/88) — Prune cross-file duplication of `rules/global-agents.md`, `lint.py` formatting rules, `ARTIFICE_ROOT` resolution, the 4-Test Gate, the 5 Coaching Pillars vs 6 Dimensions, the 8-Pillar summary, and Copilot adapter boilerplate across `agents/`, `skills/`, and `integrations/copilot/` to reach `< 3,200` total canonical words (`< 700` in [agents/code-author/agent.md](../../agents/code-author/agent.md)).
7. Harden OCR and dispatch boundaries (https://github.com/efsalvarenga/artifice/issues/86) — Add explicit HTTP `timeout=` (`--timeout`, default `60 s`) and exception handling (removing `sys.exit` in `get_api_key`) to [scripts/mistral_ocr.py](../../scripts/mistral_ocr.py), document it in [README.md](../../README.md) `## Core Scripts & Verification`, restore prior signal handlers in [scripts/third_dispatch.py](../../scripts/third_dispatch.py) `install_signal_cleanup()`, and extract EGM baseline constants in `run_health()`.
8. Accelerate test suite and silence stderr leaks (https://github.com/efsalvarenga/artifice/issues/89) — Use `setUpClass()` fixture templates in [tests/test_third_dispatch.py](../../tests/test_third_dispatch.py), convert pure validation permutation loops in [tests/test_artifice.py](../../tests/test_artifice.py) and [tests/test_provenance.py](../../tests/test_provenance.py) to in-process checks while retaining black-box CLI smoke tests, capture negative-test `stderr` in [tests/test_artifice.py](../../tests/test_artifice.py) and [tests/test_github_app_auth.py](../../tests/test_github_app_auth.py), and bring `./scripts/lint.sh` test execution to `<= 12 s`.
9. Add Design Lifecycle Registry (https://github.com/efsalvarenga/artifice/issues/87) — Create `docs/designs/README.md` indexing specifications `001`–`014` with their lifecycle state (`Active`, `Superseded`, `Retired`, `Historical`) and tracking URLs, and link it from [README.md](../../README.md).

### Verification Plan

* For this specification PR:
  * `./scripts/lint.sh` exits `0` (Markdown cleanliness, link resolution, frontmatter, Core Diet, Bash syntax, and all `152` `unittest` cases).
  * `python3 scripts/pr_checklist.py docs/designs/014_repository_simplification_and_growth.md --check <pr-body.md>` exits `0` (`9` items).
  * `python3 scripts/validate_provenance.py --repo . --range main..HEAD` exits `0`.
* For downstream refactor PRs: each individual issue PR must deliver its own targeted unit/contract tests, keep `./scripts/lint.sh` and `validate_provenance.py` green, and update `docs/designs/README.md` when closing Design 014.

--------------------------------------------------------------------------------

*Drafted from full-repository audit at `4565823` against https://github.com/efsalvarenga/artifice/issues/22.*
