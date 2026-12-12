# Design 014: Artifice Repository Analysis, Simplification, and Growth Refactor Plan

* **Author:** efsalvarenga
* **Status:** Draft
* **Date:** 2026-12-12
* **Tracking issues:**
  * Umbrella audit: https://github.com/efsalvarenga/artifice/issues/22
  * Work Item 1 (`omp` decommissioning — Wave 1): https://github.com/efsalvarenga/artifice/issues/78
  * Work Item 2 (Bash installer preflight & JSON validation — Wave 1): https://github.com/efsalvarenga/artifice/issues/82
  * Work Item 3 (Test suite acceleration & clean `stderr` — Wave 1): https://github.com/efsalvarenga/artifice/issues/89
  * Work Item 4 (Repo-agnostic review dossier & Pillar 8 scope — Wave 2): https://github.com/efsalvarenga/artifice/issues/83
  * Work Item 5 (Deterministic review-comment poster — Wave 2): https://github.com/efsalvarenga/artifice/issues/84
  * Work Item 6 (Consolidated static governance linter — Wave 2): https://github.com/efsalvarenga/artifice/issues/85
  * Work Item 7 (Canonical prompt deduplication — Wave 3): https://github.com/efsalvarenga/artifice/issues/88
  * Work Item 8 (OCR & dispatch boundary hardening — Wave 3): https://github.com/efsalvarenga/artifice/issues/86
  * Work Item 9 (Design lifecycle registry — Wave 4): https://github.com/efsalvarenga/artifice/issues/87
  * Deferred Phase 2 evaluation (`vibe-acp`): https://github.com/efsalvarenga/artifice/issues/77

--------------------------------------------------------------------------------

## Overview

This specification documents a full-repository architectural analysis of `efsalvarenga/artifice` at `main` (`4565823`, following https://github.com/efsalvarenga/artifice/pull/81) and defines an incremental, four-wave refactor plan optimised for simplicity and sustainable growth. It fulfils https://github.com/efsalvarenga/artifice/issues/22, incorporates https://github.com/efsalvarenga/artifice/issues/78 as Wave 1 Work Item 1, and keeps Phase 2 (`vibe-acp`) deferred under https://github.com/efsalvarenga/artifice/issues/77.

Artifice targets POSIX environments (Linux and macOS) using Bash and the Python 3.8+ standard library; Windows hosts are outside scope.

### Terminology

* **`agy`:** Google Antigravity CLI, acting as stateful primary orchestrator ("Elephant").
* **`copilot`:** GitHub Copilot CLI and VS Code Copilot harness.
* **`vibe`:** Mistral Vibe CLI (`vibe -p`), targeted by [third-dispatch](../../skills/third-dispatch/SKILL.md) ([Design 013](013_third_dispatch_cli.md)).
* **EGM & Stage 9:** Upstream `google/elephant-goldfish-model` plugin (`v0.1.1`, commit `270b103`), externalised per [Design 006](006_externalise_egm_plugin.md). **Stage 9 (`Implementation Readiness Test`)** is upstream EGM's pre-implementation specification readiness audit; design-backed changes satisfy readiness via either Stage 9 completion or explicit human sign-off ([code-author](../../agents/code-author/agent.md)).
* **Core Diet:** Line and word budgets enforced by [scripts/lint.py](../../scripts/lint.py) (`global-agents.md` <= 140 lines / 1,400 words; `SKILL.md` <= 180 lines / 1,000 words; `agent.md` <= 900 words; adapters <= 60 lines) and the canonical prompt cap in [tests/test_artifice.py](../../tests/test_artifice.py) (`<= 3,750` words).
* **Live anchor:** `~/.local/share/artifice`, symlinked directly to the physical Artifice checkout so edits take effect on fresh sessions without a build step ([Design 007](007_unified_harness_mounting.md)).

--------------------------------------------------------------------------------

## Repository Analysis & Health Baseline

At commit `4565823`, Artifice comprises **63 tracked files (`12,970` lines)** with `./scripts/lint.sh` passing cleanly and `152` `unittest` cases completing in `48.722 s` (`~48.0 s` standalone combined run).

| Directory | Files | Lines | Words | Assessment |
| --- | --- | --- | --- | --- |
| `(root)` (`README.md`, `.gitignore`) | 2 | 205 | 2,098 | Healthy; `.gitignore` omits retired `.omp-dispatch-log.jsonl` |
| `.github/` (`pull_request_template.md`) | 1 | 16 | 104 | Healthy; clean projection target for `scripts/pr_checklist.py` |
| `rules/` (`global-agents.md`) | 1 | 54 | 688 | Healthy (`54/140` lines, `688/1400` words) |
| `agents/` | 3 | 209 | 1,926 | Bloated by duplicated rules (`code-author` at `827/900` words = `91.9%`) |
| `skills/` | 7 | 410 | 3,671 | `skills/review/SKILL.md` mixes prose automation; `third-dispatch` uncounted in canonical cap |
| `integrations/` | 6 | 54 | 609 | `integrations/omp/` slated for deletion (https://github.com/efsalvarenga/artifice/issues/78); Copilot boilerplate duplicated |
| `scripts/` | 13 | 4,133 | 15,223 | Strong auth/provenance core; stale installer preflight lists, repo-coupled dossier, inline `gh` prose |
| `tests/` | 6 | 3,413 | 10,416 | Thorough coverage, but `~48.7 s` latency and uncaptured negative-test `stderr` |
| `docs/` | 24 | 4,476 | 62,677 | Historical status header drift across `001`–`013`; `github_app_bot_setup.md` has residual `omp` text |

### What Is Healthy (Explicitly Keep Untouched)

Applying Occam's Razor and YAGNI, the following architectural pillars are sound and must **not** be churned:

1. **Live-anchor symlink mounting:** Direct symlinks from client homes to `~/.local/share/artifice` avoid compilation, packaging, and copy drift.
2. **Standalone single-file Python 3.8+ standard-library scripts:** Zero third-party dependencies and zero cross-script Python imports mean individual scripts (such as [scripts/lint.py](../../scripts/lint.py), which [tests/test_governance.py](../../tests/test_governance.py) and [tests/test_artifice.py](../../tests/test_artifice.py) copy standalone into temporary directories) run portably in any repository. Do not introduce a shared `scripts/_common.py` internal package.
3. **Hardened provenance, auth, and checklist tools:** [scripts/validate_provenance.py](../../scripts/validate_provenance.py) (`145` lines), [scripts/github_app_auth.py](../../scripts/github_app_auth.py) (`1,021` lines) plus [scripts/gh-bot](../../scripts/gh-bot) (`7` lines), and [scripts/pr_checklist.py](../../scripts/pr_checklist.py) (`125` lines) are cohesive, security-hardened, and free of bloat.
4. **Deferred Phase 2 `vibe-acp` JSON-RPC daemon:** Keep `vibe-acp` / `vibe run-server` deferred under https://github.com/efsalvarenga/artifice/issues/77 until live Phase 1 `third-dispatch` (`vibe -p`) usage reveals measurable multi-turn bottlenecks.

### Defects, Bloat & Growth Bottlenecks Found

1. **Unretired `omp` surface (Work Item 1):** [scripts/install_omp.sh](../../scripts/install_omp.sh), `integrations/omp/`, `lint.py` `OMP_TOOLS`, and `OmpInstallerTests` remain active on `main`. Untracked `.omp-dispatch-log.jsonl` is absent from [.gitignore](../../.gitignore), and [docs/github_app_bot_setup.md](../github_app_bot_setup.md) still mentions `omp`.
2. **Stale Bash installer preflight lists & `grep` JSON check (Work Item 2):** After `omp` removal, only [scripts/install_antigravity.sh](../../scripts/install_antigravity.sh) (`136` lines) and [scripts/install_copilot.sh](../../scripts/install_copilot.sh) (`107` lines) remain. Both omit newer skills and scripts (`ship-it`, `third-dispatch`, `lint.py`, `pr_checklist.py`, `github_app_auth.py`, `gh-bot`, `third-dispatch`, `third_dispatch.py`) from preflight checks, and `install_antigravity.sh` checks `skills.json` with fragile `grep` heuristics rather than structural JSON parsing.
3. **Slow subprocess-heavy `unittest` suite & `stderr` leaks (Work Item 3):** Per-test repository setup and permutation loops spawn hundreds of avoidable subprocesses across [tests/test_third_dispatch.py](../../tests/test_third_dispatch.py) (`19.56 s`), [tests/test_artifice.py](../../tests/test_artifice.py) (`9.29 s`), and [tests/test_provenance.py](../../tests/test_provenance.py) (`9.02 s`), while negative/warning cases leak onto `stderr` during passing runs.
4. **Repo-specific and stale dossier/rubric logic (Work Item 4):** [scripts/build_review_dossier.py](../../scripts/build_review_dossier.py) contains dead code (`find_decisions_file`, unused `--files`), a stale Design 001 docstring, hardcoded branches for unrelated sibling repositories `arete` and `emergent` (also referenced in [coaching-framework.md](../../skills/coach-frameworks/references/coaching-framework.md)), unconditional creative-lore warnings injected into non-narrative software repositories, and narrow rule discovery missing Copilot, Gemini, and `rules/global-agents.md`. Pillar 8 (`LORE_LOCALISATION`) in [agents/code-reviewer/agent.md](../../agents/code-reviewer/agent.md) and [skills/review/references/review-framework.md](../../skills/review/references/review-framework.md) likewise phrases lore rules unconditionally.
5. **Prose-enforced GitHub posting & sanitisation (Work Item 5):** [skills/review/SKILL.md](../../skills/review/SKILL.md) Section 3 embeds ~215 words of manual `gh api`/`PATCH`, path-sanitisation, `.artifice-review-log.jsonl`, and retry instructions rather than enforcing them in code via [scripts/gh-bot](../../scripts/gh-bot).
6. **Split static checks (Work Item 6):** [tests/test_artifice.py](../../tests/test_artifice.py) runs canonical aggregate word-budget, concrete home-path leakage, and `ARTIFICE_ROOT` `/scripts/` fallback checks only inside Artifice's own unit suite on a hardcoded 6-file list that silently omits [skills/third-dispatch/SKILL.md](../../skills/third-dispatch/SKILL.md) (which lacks the fallback on line `12`).
7. **Canonical prompt bloat via cross-file duplication (Work Item 7):** The 6 tracked canonical files total `3,626 / 3,750` words (`96.7%`), and all 7 mounted files reach `3,839` words (`89` over the `3,750`-word cap), with [agents/code-author/agent.md](../../agents/code-author/agent.md) at `827 / 900` words (`91.9%`). Repeated rules already owned by [rules/global-agents.md](../../rules/global-agents.md) or enforced by `lint.py` consume headroom, and the 4-Test Gate, Coaching Pillars/Dimensions, and 8-Pillar summaries are duplicated across files.
8. **HTTP timeout & signal-handler hygiene gaps (Work Item 8):** [scripts/mistral_ocr.py](../../scripts/mistral_ocr.py) performs network `urlopen()` calls without a `timeout=`, exits inside helper `get_api_key()`, and is omitted from `README.md` `## Core Scripts & Verification`. [scripts/third_dispatch.py](../../scripts/third_dispatch.py) overwrites `SIGINT`/`SIGTERM` handlers without restoring prior handlers on return and inlines EGM baseline version/commit literals.
9. **Design document status drift (Work Item 9):** Historical design headers (`001`–`004` `Approved`, `006`–`007` `Proposed`, `011` and `013` `Draft`) no longer match actual repository lifecycle state.

--------------------------------------------------------------------------------

## Goals

* **Wave 1 — Clean baseline & fast verification:** Complete `omp` retirement (https://github.com/efsalvarenga/artifice/issues/78), refresh the two remaining Bash installers with structural `skills.json` checking (https://github.com/efsalvarenga/artifice/issues/82), and cut `./scripts/lint.sh` test wall-clock runtime from `~48.7 s` to `<= 12 s` with clean `stderr` (https://github.com/efsalvarenga/artifice/issues/89).
* **Wave 2 — Code over prose & repo-agnostic governance:** Keep [scripts/build_review_dossier.py](../../scripts/build_review_dossier.py) and Pillar 8 cleanly decoupled from unrelated sibling repos and conditional on narrative repos (https://github.com/efsalvarenga/artifice/issues/83); automate coordinator PR review comment sanitisation, bot-routed idempotent posting, and `.gitignore`-safe logging in `scripts/review_comment.py` (https://github.com/efsalvarenga/artifice/issues/84); and consolidate static prompt-governance checks into [scripts/lint.py](../../scripts/lint.py) (https://github.com/efsalvarenga/artifice/issues/85).
* **Wave 3 — Reclaimed prompt headroom & runtime hygiene:** Bring the 7-file canonical total `< 3,200` words (within the existing `3,750`-word canonical cap) and [agents/code-author/agent.md](../../agents/code-author/agent.md) `< 700` words (within the `900`-word agent cap) (https://github.com/efsalvarenga/artifice/issues/88); and harden HTTP timeouts and main-thread signal restoration (https://github.com/efsalvarenga/artifice/issues/86).
* **Wave 4 — Clear architectural registry:** Document lifecycle states (`Active`, `Superseded`, `Retired`, `Historical`) for designs `001`–`014` in `docs/designs/README.md` without editing immutable specs (https://github.com/efsalvarenga/artifice/issues/87).

## Non-Goals

* Replacing the two remaining POSIX Bash installers with a Python installer framework or altering `BASH_ENV` fault-injection harnesses.
* Modifying [scripts/github_app_auth.py](../../scripts/github_app_auth.py), [scripts/gh-bot](../../scripts/gh-bot), [scripts/validate_provenance.py](../../scripts/validate_provenance.py), or [scripts/pr_checklist.py](../../scripts/pr_checklist.py).
* Introducing a shared `scripts/_common.py` module that breaks standalone single-file script portability (e.g. copying [scripts/lint.py](../../scripts/lint.py) standalone).
* Rewriting [scripts/lint.py](../../scripts/lint.py) fence stripping for 4-backtick or `~~~` fences without an observed production failure (YAGNI; 3-backtick fence handling stays as-is).
* Implementing Phase 2 `vibe-acp` / `vibe run-server` ahead of live Phase 1 evidence in https://github.com/efsalvarenga/artifice/issues/77.
* Editing immutable historical design/review files (`docs/designs/001_*`–`013_*`, `docs/reviews/*`) or adding `.github/workflows/` CI gates.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

Refactors are structured in four dependency-ordered waves so each work item lands in its own PR without cross-branch conflicts. Implementation mechanics live inside each linked GitHub issue rather than being duplicated here.

```text
Wave 1: Surface Pruning, Installer Hygiene & Fast Feedback
  [Work Item 1: #78 Decommission omp + .gitignore/.md] ──┬──► [Work Item 2: #82 Bash installer preflight + skills.json]
                                                          └──► [Work Item 3: #89 unittest acceleration <= 12 s]

Wave 2: Code Over Prose & Static Governance Unification (independent after Wave 1)
  ├── [Work Item 4: #83 Repo-agnostic build_review_dossier.py + conditional Pillar 8]
  ├── [Work Item 5: #84 Standalone scripts/review_comment.py poster/sanitiser]
  └── [Work Item 6: #85 Consolidated scripts/lint.py checks + third-dispatch parity]

Wave 3: Prompt Diet & Runtime Boundary Hygiene
  ├── [Work Item 7: #88 Canonical prompt deduplication]  (after Work Items 1, 5, and 6)
  └── [Work Item 8: #86 mistral_ocr.py timeout + third_dispatch.py signal restoration]

Wave 4: Architectural Discoverability
  └── [Work Item 9: #87 docs/designs/README.md lifecycle registry]  (last)
```

### Wave 1 — Surface Pruning, Installer Hygiene & Fast Feedback

* **Work Item 1 — `omp` decommissioning (https://github.com/efsalvarenga/artifice/issues/78):** Retire `omp` integration artefacts, lint gates, tests, and documentation, plus add `.omp-dispatch-log.jsonl` `.gitignore` handling and remove residual `omp` notes from [docs/github_app_bot_setup.md](../github_app_bot_setup.md). Personal `~/.omp` workstation files are never modified automatically; optional teardown notes remain manual.
* **Work Item 2 — Bash installer refresh & structural `skills.json` check (https://github.com/efsalvarenga/artifice/issues/82):** Keep [scripts/install_antigravity.sh](../../scripts/install_antigravity.sh) and [scripts/install_copilot.sh](../../scripts/install_copilot.sh) as standalone Bash scripts, update their preflight file inventories to cover active skills and scripts, and validate `skills.json` structurally via Python JSON parsing rather than `grep` patterns.
* **Work Item 3 — Test suite acceleration & `stderr` hygiene (https://github.com/efsalvarenga/artifice/issues/89):** Decoupled from Work Item 2 because Bash installer `BASH_ENV` contracts remain intact. Move template repo creation to class-level fixtures, convert pure message/frontmatter validation loops to in-process calls while retaining black-box CLI subprocess smoke checks per entrypoint, and capture intentional negative-test `stderr` to bring `./scripts/lint.sh` test time to `<= 12 s`.

### Wave 2 — Code Over Prose & Static Governance Unification

* **Work Item 4 — Repo-agnostic dossier & conditional Pillar 8 (https://github.com/efsalvarenga/artifice/issues/83):** Remove dead code, unrelated sibling-repo branches (`arete`, `emergent`), and stale model references from [scripts/build_review_dossier.py](../../scripts/build_review_dossier.py); broaden rule discovery (`AGENTS.md`, `.agents/`, `.github/copilot-instructions.md`, `GEMINI.md`, `rules/global-agents.md`). Scope creative-lore / narrative-sovereignty invariants in both the dossier and Pillar 8 ([code-reviewer](../../agents/code-reviewer/agent.md), [review-framework.md](../../skills/review/references/review-framework.md)) **strictly to repositories whose own rules declare narrative or worldbuilding constraints** — never unconditionally across software repositories (including `artifice` itself).
* **Work Item 5 — Standalone `scripts/review_comment.py` (https://github.com/efsalvarenga/artifice/issues/84):** Extract coordinator PR comment sanitisation, idempotent `<!-- artifice-review:<trace_id> -->` lookup/update, automatic [scripts/gh-bot](../../scripts/gh-bot) routing, bounded retries, and `.gitignore`-safe `.artifice-review-log.jsonl` logging out of [skills/review/SKILL.md](../../skills/review/SKILL.md) Section 3 into a dedicated cross-harness single-file CLI (`scripts/review_comment.py`, tested in `tests/test_review_comment.py`). *Architectural justification vs `sanitise_text()` in [scripts/third_dispatch.py](../../scripts/third_dispatch.py):* `third_dispatch.py` is an Antigravity-specific Vibe offload runner, whereas `review_comment.py` serves `/review` and `/ship-it` across all harnesses and reclaims ~150+ words of brittle `gh api` prose; duplicating 10 lines of sanitisation preserves standalone single-file script portability (`Alternative B`).
* **Work Item 6 — Consolidated static prompt governance (https://github.com/efsalvarenga/artifice/issues/85):** Move auto-discovered canonical aggregate word-budget checks, home-path leakage checks, and `ARTIFICE_ROOT` `/scripts/` fallback checks into [scripts/lint.py](../../scripts/lint.py) (retaining synthetic unit coverage in [tests/test_artifice.py](../../tests/test_artifice.py)), and align [skills/third-dispatch/SKILL.md](../../skills/third-dispatch/SKILL.md) fallback and cross-harness guidance. Speculative CommonMark 4-backtick/`~~~` fence rewrites are omitted per YAGNI.

### Wave 3 — Prompt Diet & Runtime Boundary Hygiene

* **Work Item 7 — Canonical prompt deduplication (https://github.com/efsalvarenga/artifice/issues/88):** Sequenced after Work Items 1, 5, and 6 so concurrent edits to `agents/` and `skills/` never collide. Replace repeated `rules/global-agents.md` and `lint.py`-enforced restatements, centralise the 4-Test Gate and 8-Pillar rubric details in their single canonical locations, reconcile Coaching Pillars/Dimensions in [coaching-framework.md](../../skills/coach-frameworks/references/coaching-framework.md), and tighten Copilot adapter text to reach `< 3,200` words across all 7 canonical files (`< 700` words in [agents/code-author/agent.md](../../agents/code-author/agent.md)).
* **Work Item 8 — OCR & dispatch boundary hardening (https://github.com/efsalvarenga/artifice/issues/86):** Add explicit HTTP request timeouts and clean CLI exception handling to [scripts/mistral_ocr.py](../../scripts/mistral_ocr.py) and document it in [README.md](../../README.md) `## Core Scripts & Verification`. In [scripts/third_dispatch.py](../../scripts/third_dispatch.py), save and restore prior `SIGINT`/`SIGTERM` handlers via `try/finally` on the main thread, and extract named EGM baseline constants.

### Wave 4 — Architectural Discoverability

* **Work Item 9 — Design Lifecycle Registry (https://github.com/efsalvarenga/artifice/issues/87):** Add `docs/designs/README.md` mapping designs `001`–`014` to their current lifecycle state and tracking URLs, linked from [README.md](../../README.md), keeping historical specification files immutable.

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Incremental ad-hoc bugfixes without a design plan

* **Pros:** Zero upfront planning effort.
* **Cons:** Leaves split `lint.py`/`tests/test_artifice.py` gates, prose-embedded `gh` posting, slow test feedback, and the `96.7%` canonical word-budget bottleneck unresolved.
* **Reason for Rejection:** Fails https://github.com/efsalvarenga/artifice/issues/22's mandate for systematic ecosystem simplification.

### Alternative B: Extract a shared `scripts/_common.py` internal helper package

* **Pros:** Avoids duplicating small helpers (`sanitise_text()`) across standalone scripts.
* **Cons:** Breaks single-file script execution and portable tests ([tests/test_governance.py](../../tests/test_governance.py), [tests/test_artifice.py](../../tests/test_artifice.py)) that copy `lint.py` in isolation without sibling modules.
* **Reason for Rejection:** Rejected per YAGNI and portability; keeping each Python script self-contained preserves zero-config copying.

### Alternative C: Rewrite Bash installers around a new Python core (`scripts/install_harness.py`)

* **Pros:** Consolidates remaining path-resolution logic across Antigravity and Copilot installers.
* **Cons:** With `omp` retired (https://github.com/efsalvarenga/artifice/issues/78), only two Bash installers (`243` lines total) remain. Replacing them with a Python core requires rewriting three `BASH_ENV` fault-injection tests for negligible maintenance savings.
* **Reason for Rejection:** Rejected per YAGNI during high-altitude review; refreshing the two Bash installers' preflight lists and adding one JSON check for `skills.json` delivers full correctness with minimal churn.

### Alternative D: Mutate historical `docs/designs/001_*`–`013_*` headers in place

* **Pros:** Each file header carries its latest lifecycle status directly.
* **Cons:** Violates Artifice's convention ([Design 008](008_vibe_shrink_review_gh_posting.md), [Design 012](012_retire_privacy_marker_gates.md)) of preserving merged specs as immutable historical records.
* **Reason for Rejection:** Rejected in favour of `docs/designs/README.md`.

### Alternative E: Raise the `3,750`-word canonical cap instead of deduplicating prompts

* **Pros:** Instant budget relief without editing agent or skill Markdown files.
* **Cons:** Masks ongoing prose bloat across every harness session and fails to resolve cross-file contradictions.
* **Reason for Rejection:** Rejected; deduplicating first restores genuine headroom while preserving Core Diet discipline.

--------------------------------------------------------------------------------

## Risks & Mitigations

| Risk | Mitigation |
| --- | --- |
| Concurrent edits to `agents/` and `skills/` cause merge conflicts across Wave 2 and Wave 3 | Enforce wave ordering: complete Work Items 1, 5, and 6 before Work Item 7 (https://github.com/efsalvarenga/artifice/issues/88) |
| Personal workstation host configs (`~/.omp`, `~/.gemini/config`, `~/.copilot`) drift after `omp` retirement (https://github.com/efsalvarenga/artifice/issues/78) | Installers and repo PRs never mutate personal home files silently; provide optional manual host teardown instructions in `README.md` / https://github.com/efsalvarenga/artifice/issues/78 PR notes |
| Moving canonical budget and home-leakage checks out of `tests/test_artifice.py` weakens unit coverage | Retain focused synthetic-fixture unit tests exercising `lint.py` directly |
| Replacing subprocess loops in `tests/` hides real CLI entrypoint regressions | Keep dedicated black-box `subprocess` smoke checks for every CLI entrypoint and `os.killpg` reaping |

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Work Items

1. Decommission `omp` integration (https://github.com/efsalvarenga/artifice/issues/78) — Wave 1 prerequisite removing retired `omp` mounts, adapters, lint rules, and tests, plus `.omp-dispatch-log.jsonl` ignore coverage and `docs/github_app_bot_setup.md` cleanup.
2. Refresh Bash harness installers (https://github.com/efsalvarenga/artifice/issues/82) — Wave 1 update refreshing stale preflight file lists in [scripts/install_antigravity.sh](../../scripts/install_antigravity.sh) and [scripts/install_copilot.sh](../../scripts/install_copilot.sh) and replacing `grep` on `skills.json` with structural Python JSON validation.
3. Accelerate test suite and clean `stderr` (https://github.com/efsalvarenga/artifice/issues/89) — Wave 1 speedup reducing `./scripts/lint.sh` test execution to `<= 12 s` via shared class fixtures and in-process validation loops (keeping CLI smoke checks) while capturing negative-test `stderr`.
4. Make dossier repo-agnostic (https://github.com/efsalvarenga/artifice/issues/83) — Wave 2 cleanup pruning dead code and sibling-repo hardcoding in [scripts/build_review_dossier.py](../../scripts/build_review_dossier.py), expanding rule discovery, and scoping creative-lore sovereignty conditionally to narrative repositories across dossier and Pillar 8.
5. Extract `scripts/review_comment.py` (https://github.com/efsalvarenga/artifice/issues/84) — Wave 2 automation enforcing sanitisation, idempotent PR comment updates, `scripts/gh-bot` routing, bounded retries, and `.gitignore`-safe `.artifice-review-log.jsonl` logging with tests in `tests/test_review_comment.py` and simplified [skills/review/SKILL.md](../../skills/review/SKILL.md) Section 3.
6. Consolidate static governance linter (https://github.com/efsalvarenga/artifice/issues/85) — Wave 2 migration moving canonical aggregate word-budget, home-path leakage, and `ARTIFICE_ROOT` fallback checks into [scripts/lint.py](../../scripts/lint.py) and fixing [skills/third-dispatch/SKILL.md](../../skills/third-dispatch/SKILL.md) host/fallback guidance.
7. Deduplicate canonical prompt prose (https://github.com/efsalvarenga/artifice/issues/88) — Wave 3 trim across `agents/`, `skills/`, and `integrations/copilot/` bringing the 7-file canonical total `< 3,200` words (within the `3,750`-word cap) and [agents/code-author/agent.md](../../agents/code-author/agent.md) `< 700` words (within the `900`-word cap).
8. Harden OCR and dispatch runtime boundaries (https://github.com/efsalvarenga/artifice/issues/86) — Wave 3 hygiene adding HTTP timeouts and clean exception handling to [scripts/mistral_ocr.py](../../scripts/mistral_ocr.py) (plus `README.md` entry), main-thread `SIGINT`/`SIGTERM` restoration in [scripts/third_dispatch.py](../../scripts/third_dispatch.py), and named EGM baseline constants.
9. Add Design Lifecycle Registry (https://github.com/efsalvarenga/artifice/issues/87) — Wave 4 creation of `docs/designs/README.md` indexing specifications `001`–`014` without altering historical design records, linked from [README.md](../../README.md).

### Verification Plan

* For this specification PR (https://github.com/efsalvarenga/artifice/pull/90):
  * `./scripts/lint.sh` exits `0` (static governance checks plus all `152` `unittest` cases).
  * `python3 scripts/pr_checklist.py docs/designs/014_repository_simplification_and_growth.md --check <pr-body.md>` exits `0` (`9` items).
  * `python3 scripts/validate_provenance.py --repo . --range main..HEAD` exits `0`.
* For downstream refactor PRs: each individual issue PR must deliver targeted unit/contract tests, keep `./scripts/lint.sh` and `validate_provenance.py` green, and update `docs/designs/README.md` when closing Design 014.

--------------------------------------------------------------------------------

*Drafted from full-repository audit at `4565823` against https://github.com/efsalvarenga/artifice/issues/22; revised against https://github.com/efsalvarenga/artifice/pull/90#issuecomment-7649772431.*
