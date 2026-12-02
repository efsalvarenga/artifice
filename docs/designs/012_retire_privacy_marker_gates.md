# Design 012: Retire Privacy Policy-Marker Gates Across Artifice

* **Author:** efsalvarenga
* **Status:** Approved (efsalvarenga, 2026-11-30 — human sign-off following 4-round Goldfish review loop; updated against merged PR #69 and PR #72)
* **Date:** 2026-11-30 (revised 2026-12-02)
* **Tracking issue:** https://github.com/efsalvarenga/artifice/issues/66

--------------------------------------------------------------------------------

## Overview

Remove all residual `Privacy: on-device` and `Review: local-only` refusal scans, `protected-content` and session-privacy clauses, per-PR `Hosted fan-out` approval gates, `oude-mechanismen` sibling scouting targets, and [scripts/mistral_ocr.py](../../scripts/mistral_ocr.py)'s `policy_blocks_hosted` check across `artifice`. This supersedes the privacy-refusal provisions of [Design 008](./008_vibe_shrink_review_gh_posting.md), [Design 009](./009_ship_it_issue_to_pr_pipeline.md), and [Design 011](./011_omp_dispatch_cli.md) (merged via https://github.com/efsalvarenga/artifice/pull/67).

Repositories with strict privacy restrictions run standalone local-model scripts outside mounted AI harnesses — `agy` (Google Antigravity CLI), `omp` (oh-my-pi CLI, optionally driven via the Paseo daemon), and `copilot` (GitHub Copilot CLI and VS Code integration) — across the maintainer's macOS workstation and two Linux workstations (`artemis` and `ryu`). Retiring these obsolete harness checks removes dead branches, frees canonical prompt budget under the `3,750`-word ceiling, and unblocks non-interactive `omp-dispatch` execution for https://github.com/efsalvarenga/artifice/issues/65.

## The Problem

When [Design 008](./008_vibe_shrink_review_gh_posting.md) retired local model discovery and execution (`vibe_execute.py`, `model_inventory.py`, `check_ollama.py`) following https://github.com/terra-campaigns/oude-mechanismen/issues/84, it kept a refusal-only `Privacy: on-device` / `Review: local-only` `AGENTS.md` scan across [skills/review/SKILL.md](../../skills/review/SKILL.md), [skills/ship-it/SKILL.md](../../skills/ship-it/SKILL.md), [agents/code-reviewer/agent.md](../../agents/code-reviewer/agent.md), and [scripts/mistral_ocr.py](../../scripts/mistral_ocr.py). That residual gate creates four concrete problems without providing OS-level egress isolation:

1. **Architectural mismatch:** On-device repositories run standalone local scripts outside mounted AI harnesses (`agy`, `omp`, `copilot`). Because every supported Artifice harness is hosted, an in-harness local-vs-hosted refusal gate and per-PR `Hosted fan-out` prompt are redundant.
2. **Contradiction with `omp-dispatch`:** Issue https://github.com/efsalvarenga/artifice/issues/65 and [Design 011](./011_omp_dispatch_cli.md) (`Status: Draft`, merged via https://github.com/efsalvarenga/artifice/pull/67) carry **Option B** — Design 011's pre-flight `AGENTS.md` marker refusal paired with `--allow-hosted-egress` override plumbing (recorded at https://github.com/efsalvarenga/artifice/issues/66#issuecomment-7228258160) — alongside references to `skills/review/SKILL.md` `§1` (`Privacy Gate`) and line-38 per-PR hosted fan-out approval. Retaining those rules forces extra CLI flags, interactive stalls, and contradictory contracts.
3. **Canonical prompt-budget exhaustion, adapter/scouting drift, and Linux-only path sanitisation:** The six canonical agent and skill files (`agents/{code-author,code-reviewer,developer-coach}/agent.md` and `skills/{review,coach-frameworks,ship-it}/SKILL.md`) sit at `3,747 / 3,750` words ([tests/test_artifice.py](../../tests/test_artifice.py)), leaving 3 words of headroom before https://github.com/efsalvarenga/artifice/issues/65 can reference `skills/review/SKILL.md`. Meanwhile, four mounted adapters under `integrations/` still advertise privacy boundaries, [skills/coach-frameworks/references/coaching-framework.md](../../skills/coach-frameworks/references/coaching-framework.md) lists local-only `oude-mechanismen` as a sibling scouting target, and `skills/review/SKILL.md`'s public comment/log sanitiser strips `/home/...` paths while omitting macOS `/Users/...` home paths.
4. **Unmapped cross-host marker residue:** `artifice` mounts into user homes on `artemis`, `ryu`, and the macOS workstation. Removing harness privacy checks without scanning external checkouts on `artemis` and `ryu` leaves any remaining `Privacy: on-device` / `Review: local-only` markers unmapped against https://github.com/efsalvarenga/artifice/issues/66. (Prerequisite baseline https://github.com/efsalvarenga/artifice/pull/72 and branch-ownership rule https://github.com/efsalvarenga/artifice/pull/69 are already merged on `main`.)

## Goals

* **Retire obsolete privacy-marker and hosted-fan-out refusal gates:** Remove `Privacy: on-device`, `Review: local-only`, `protected-content`, `session privacy boundaries`, `explicit privacy boundaries`, per-PR `Hosted fan-out` approval clauses, and `policy_blocks_hosted` across active skills, personas, adapters (`integrations/`), global rules, `scripts/mistral_ocr.py`, and [README.md](../../README.md).
* **Preserve provenance and workspace isolation while adding macOS sanitiser parity:** Keep `Model-Author` non-substitution provenance ([scripts/validate_provenance.py](../../scripts/validate_provenance.py)), require explicit active-session user authorisation before reading sibling repositories or out-of-workspace credential files (such as `~/.config/artifice/*.pem`, `~/.config/gh/hosts.yml`, and `${VIBE_HOME:-~/.vibe}/.env`), drop `oude-mechanismen` from `coaching-framework.md`, and add `/Users/...` sanitisation alongside `/home/...` in `skills/review/SKILL.md` (inherited by `skills/ship-it/SKILL.md`).
* **Supersede Design 011 Option B and align Issue `#65`:** Record complete supersession of Option B in `### 1. Trust Boundary & Supersession Model` and track a pre-merge supersession checklist comment on https://github.com/efsalvarenga/artifice/issues/65 and https://github.com/efsalvarenga/artifice/pull/67.
* **Separate branch checklists from multi-host verification:** Keep `## Implementation Checklist` ([scripts/pr_checklist.py](../../scripts/pr_checklist.py)) scoped to branch files while tracking `artemis`/`ryu` operator scans and the Issue `#65` comment under `## Verification` in the PR description.
* **Green Linux and macOS checks:** Keep [scripts/lint.sh](../../scripts/lint.sh) (running [scripts/lint.py](../../scripts/lint.py) and `unittest`) exiting `0` on `Python 3.8+` (including macOS `Python 3.9+` and `PythonCompatibilityTests`) while reclaiming word budget below the `3,750`-word cap.

## Non-Goals

* Modifying standalone local-model scripts inside external repositories (such as `oude-mechanismen`) or editing [.github/pull_request_template.md](../../.github/pull_request_template.md).
* Implementing the `omp-dispatch` CLI itself (tracked in https://github.com/efsalvarenga/artifice/issues/65 and https://github.com/efsalvarenga/artifice/pull/67) or altering historical design/review files (`docs/designs/001_*`–`011_*` and `docs/reviews/*`).
* Weakening commit-provenance trailers, GitHub App bot isolation ([scripts/github_app_auth.py](../../scripts/github_app_auth.py), [scripts/gh-bot](../../scripts/gh-bot)), or bounded lens retry/round/timeout limits in `skills/review/SKILL.md` and `skills/ship-it/SKILL.md`.

## Open Questions

None. All scope, cross-host checklist, adapter, scouting, and Design 011 / Issue https://github.com/efsalvarenga/artifice/issues/65 supersession questions are resolved.

## Critical User Journeys (CUJs)

### CUJ 1: Coordinator runs `/review` or `/ship-it` without marker or fan-out gates

* **Given** a repository mounted with `artifice` on `agy`, `omp`, or `copilot`.
* **When** the coordinator (top-level harness agent session) runs `/review <PR>` or `/ship-it <ISSUE>` (`P0` Guards through `P5` Signal or Escalate).
* **Then** execution proceeds directly to invariant compilation ([scripts/build_review_dossier.py](../../scripts/build_review_dossier.py)) and bounded 4-lens review (`<= 8` dispatches per standalone `/review`; `<= 16` across `/ship-it` `P4`'s `<= 2` rounds) with zero `AGENTS.md` marker scans or hosted fan-out prompts, stripping `/home/...`, `/Users/...`, `file://`, and `conversation://` paths from comments and logs.

### CUJ 2: Operator or agent runs `scripts/mistral_ocr.py` CLI

* **Given** a valid `MISTRAL_API_KEY` (environment or `${VIBE_HOME:-~/.vibe}/.env`) and an input PDF/image or URL, regardless of any legacy `Privacy: on-device` / `Review: local-only` text in ancestor `AGENTS.md` files.
* **When** `python3 scripts/mistral_ocr.py <input>` runs on Linux or macOS (`Python 3.8+`).
* **Then** it calls `mistral-ocr-latest`, writes Markdown/JSON, and exits `0` (`1` for missing key, output-write `OSError`, or runtime/HTTP errors; `2` strictly for `argparse` usage errors).

### CUJ 3: Pre-merge multi-host and supersession verification on the PR

* **Given** an implementation PR for https://github.com/efsalvarenga/artifice/issues/66 using `.github/pull_request_template.md` (`## Implementation Checklist` from `scripts/pr_checklist.py`, plus pre-merge `## Verification` checkboxes for `artemis`, `ryu`, and Issue `#65`).
* **When** `./scripts/lint.sh` passes on the branch and the PR is evaluated for merge readiness.
* **Then** the pre-merge `artemis`/`ryu` terminal scans and Issue `#65` / PR `#67` supersession comment are completed and reported before the human reviewer merges.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

### 1. Trust Boundary & Supersession Model

Artifice harnesses (`agy`, `omp`, `copilot`) and `scripts/mistral_ocr.py` operate exclusively as hosted-model tooling. Repositories requiring strict on-device isolation (such as `oude-mechanismen`, https://github.com/terra-campaigns/oude-mechanismen/issues/84) run standalone local-model scripts outside mounted AI harnesses.

Accordingly, this specification supersedes three prior privacy-refusal and fan-out contracts without rewriting merged historical records (`docs/designs/001_*`–`011_*`, `docs/reviews/*`):

* **Design 008** ([008_vibe_shrink_review_gh_posting.md](./008_vibe_shrink_review_gh_posting.md)): retires CUJ 2 (on-device refusal mode), Phase A.3 (refusal-only policy-marker scan), Phase B.4 (per-PR hosted fan-out approval gate), and Phase C.2's `policy-marker gate first` step. Phase C.2's sanitiser, idempotency marker, `.artifice-review-log.jsonl` schema, and bounded `gh` retry rule remain active.
* **Design 009** ([009_ship_it_issue_to_pr_pipeline.md](./009_ship_it_issue_to_pr_pipeline.md)): retires CUJ 4 (on-device refusal flow), `P0 Guards` item 1 (`AGENTS.md` marker scan), and the privacy-marker and hosted-fan-out escalation triggers.
* **Design 011 Option B** ([011_omp_dispatch_cli.md](./011_omp_dispatch_cli.md), merged as `Status: Draft` via https://github.com/efsalvarenga/artifice/pull/67): superseded. When Phase 1 (read-only `health`/review workloads) and Phase 2 (write-confined `implement` workload) of https://github.com/efsalvarenga/artifice/issues/65 are implemented, `omp-dispatch` must:
  1. Omit all `AGENTS.md` privacy-marker scans across `<repo_root>` and `<egm_dir>`, `--allow-hosted-egress` flags/approvals/log events, `health` marker keys, refusal unit tests, per-PR hosted fan-out approval reliance, and Issue `#66` waiver links.
  2. **Retain** `validate_payload_paths` `<repo_root>` and `trace_id`/`repo_root_hash` payload confinement (for workspace isolation) and keep cross-harness `omp-dispatch` offload strictly operator-requested.
  3. Add `/Users/<user>` parity alongside `/home/<user>` in `sanitise_text` (`preview` and `.omp-dispatch-log.jsonl`).
  4. Align `README.md` and `skills/review/SKILL.md` line/word citations against post-012 `main`, updating `skills/review/SKILL.md` `§3` references to `§2` (`Default 4-Lens Zero-Context Runbook`) in Issue `#65` and dropping Issue `#65`'s `§1` privacy guardrail and waiver link.

```text
Standalone local-only repos (e.g. oude-mechanismen)
  └── own local scripts / Ollama pipelines (outside AI harnesses)

Mounted Artifice surfaces (~/.gemini/config, ~/.omp/agent, ~/.copilot)
  ├── rules/global-agents.md        ──► ## Models (workspace/credential auth + model identity kept)
  ├── agents/, skills/ & adapters   ──► zero privacy-refusal clauses; scouting requires user auth
  ├── skills/review & skills/ship-it──► direct dossier + bounded 4-lens runbook (sanitiser kept)
  └── scripts/mistral_ocr.py        ──► direct mistral-ocr-latest call (exit 0 / 1 / 2=argparse)
          │
          ▼
Branch cut from main (post-PR #69 & PR #72) ──► PR opened (.github/pull_request_template.md)
  ├── ## Implementation Checklist (branch files via scripts/pr_checklist.py)
  └── ## Verification in PR description (human pre-merge gate: artemis, ryu, Issue #65 / PR #67)
```

### 2. Post-Retirement Prompt & Governance Architecture

* **Direct review and pipeline execution (`skills/review/`, `skills/ship-it/`):** Deleting `## 1. Privacy Gate` in `skills/review/SKILL.md` renumbers `## 2`..`## 5` to `## 1`..`## 4` (making `Default 4-Lens Zero-Context Runbook` `§2`). Both skills proceed straight from invariant compilation (`scripts/build_review_dossier.py`) to bounded 4-lens review fan-out, preserving comment-only `gh` bounds, idempotent `<!-- artifice-review:<trace_id> -->` updates, telemetry logs, and `/home/...`, `/Users/...`, `file://`, and `conversation://` sanitisation (defined once in `skills/review/SKILL.md` and referenced by `skills/ship-it/SKILL.md`).
* **Single-sourced model governance and scouting parity (`rules/`, `agents/`, `skills/`, `integrations/`):** [rules/global-agents.md](../../rules/global-agents.md) owns the canonical `## Models` rule enforcing authorised execution modes, `Model-Author` provenance integrity, and explicit user authorisation before reading non-canonical sibling repositories or out-of-workspace credential files into prompt context, while leaving preceding sections intact (including the conversation-start check from https://github.com/efsalvarenga/artifice/pull/70 and the branch-ownership rule from https://github.com/efsalvarenga/artifice/pull/69). Personas, `coach-frameworks`, and all four affected `integrations/` adapters align with zero divergent privacy clauses and zero `oude-mechanismen` scouting entries.
* **Documentation parity (`README.md`):** Update `README.md` (`## Model Dispatch Surface (retired)` and `scripts/mistral_ocr.py` directory comment) to record retirement of the `Privacy: on-device` / `Review: local-only` scan while preserving the Copilot app notes added by https://github.com/efsalvarenga/artifice/pull/72 under `### Safe Migration & Runtime Acceptance` and `## Integration with Copilot`, as well as the `Resolve and export ARTIFICE_ROOT` rule.

### 3. `scripts/mistral_ocr.py` CLI Contract & Test Hygiene

* **Narrowed OCR CLI contract:** `scripts/mistral_ocr.py` deletes `policy_blocks_hosted` and its `main()` check, retaining `from __future__ import annotations` for its `api_key: str | None = None` signature (`Python 3.8+` / `PythonCompatibilityTests` compatibility) while pruning unused `mimetypes`, `re`, and `subprocess` imports. Output writing moves inside `main()`'s `try/except Exception` block, narrowing exit codes to `0` (success), `1` (missing `MISTRAL_API_KEY`, output-write `OSError`, or file/HTTP/runtime failure), and `2` (`argparse` usage error).
* **Test coverage & residue check:** [tests/test_mistral_modalities.py](../../tests/test_mistral_modalities.py) replaces the `policy_blocks_hosted` tests added in https://github.com/efsalvarenga/artifice/pull/72 with hermetic in-process `mistral_ocr.main()` CLI contract tests. [tests/test_artifice.py](../../tests/test_artifice.py) refines `test_live_repository_and_canonical_word_budget` to strip Unix/macOS home placeholders (`/Users/...`, `/home/...`, `/Users/<...>`, `/home/<...>`) before asserting no concrete home prefixes appear, keeping the `3,750`-word cap and `PythonCompatibilityTests` intact. Following Design 008's precedent, active-surface zero-residue is verified via `rg` in `### Verification Plan` rather than a permanent multi-directory substring crawler.

### 4. Separation of Branch Checklist vs. Pre-Merge PR `## Verification`

Following [Design 010](./010_github_app_bot_identity.md), branch implementation and post-PR operator checks stay separated without altering `.github/pull_request_template.md`:

1. `## Detailed Implementation Plan` lists only in-repo branch deliverables so `scripts/pr_checklist.py` projects a pure branch checklist completed before PR creation.
2. The instantiated PR description appends three pre-merge checkboxes under `## Verification` (outside `pr_checklist.py --check`): human-terminal count-only scans on `artemis` and `ryu`, plus the pre-merge supersession comment on https://github.com/efsalvarenga/artifice/pull/67 and https://github.com/efsalvarenga/artifice/issues/65.
3. On `artemis` and `ryu`, the human operator runs the count-only scan locally (never streaming restricted paths into hosted sessions), posts aggregate counts (`repos_scanned`, `matches_found`, `rg_rc`) to https://github.com/efsalvarenga/artifice/issues/66 and the PR, and blocks merging if any external repository still relies on mounted Artifice harnesses rather than standalone local scripts.

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Retain `Privacy: on-device` / `Review: local-only` Refusal Gates and Design 011 Option B

* **Pros:** Keeps an explicit `AGENTS.md` marker refusal and `--allow-hosted-egress` override log across `mistral_ocr.py`, `/review`, `/ship-it`, and `omp-dispatch`.
* **Cons:** Exhausts canonical prompt budget (`3,747 / 3,750` words), adds CLI override machinery to https://github.com/efsalvarenga/artifice/issues/65, and models a local-vs-hosted split inside exclusively hosted harnesses.
* **Reason for Rejection:** Disqualified because on-device workloads run via standalone local scripts outside AI harnesses; in-harness marker gates consume scarce prompt budget and stall `omp-dispatch` without providing OS-level egress isolation.

### Alternative B: Retire Prose Gates Only, Keeping `policy_blocks_hosted` in Python CLIs

* **Pros:** Leaves Design 011 (`PR #67`) and `scripts/mistral_ocr.py` untouched while reclaiming Markdown prompt budget.
* **Cons:** Creates split semantics across the same `AGENTS.md` marker — ignored by `/review` and `/ship-it` yet exiting `2` in `mistral_ocr.py` and `omp-dispatch` — and leaves orphaned marker-parsing code across two scripts.
* **Reason for Rejection:** Disqualified because inconsistent enforcement of the same marker creates undocumented failure modes.

### Alternative C: Stuff Multi-Host Tasks into `## Implementation Checklist` and Add `--require-checked` to `scripts/pr_checklist.py`

* **Pros:** Projects `artemis` and `ryu` checkboxes via `pr_checklist.py` with an opt-in check flag.
* **Cons:** Mixes post-PR multi-workstation operator tasks into single-host `code-author` checklists and expands `scripts/pr_checklist.py` with no CI workflow enforcing it automatically.
* **Reason for Rejection:** Disqualified because the PR description's `## Verification` section already separates operator verification from branch commits with zero new Python code.

### Alternative D: Defer Design 012 Until Multi-Host Audits Run Pre-Branch

* **Pros:** Collects `artemis` and `ryu` scan results before opening a branch.
* **Cons:** Stalls https://github.com/efsalvarenga/artifice/issues/66 on synchronous multi-host access and lets https://github.com/efsalvarenga/artifice/issues/65 implement Option B contracts before deleting them.
* **Reason for Rejection:** Disqualified because landing Design 012 ahead of Issue `#65` implementation prevents building and immediately deleting Option B code while freeing prompt budget for `skills/review/SKILL.md`.

### Alternative E: Retain Per-PR `Hosted fan-out` Approval or Leave `integrations/` Adapters Untouched

* **Pros:** Retains an interactive pause before 4-lens review runs and edits four fewer adapter files.
* **Cons:** Stalls unattended `omp-dispatch` runs in https://github.com/efsalvarenga/artifice/issues/65 despite bounded fan-out, and leaves mounted adapters advertising deleted privacy boundaries.
* **Reason for Rejection:** Disqualified because non-interactive `omp-dispatch` requires removing the interactive pause and `integrations/` must stay aligned with `agents/`.

### Alternative F: Wholesale Deletion of `## Models & Privacy` or Permanent Substring-Ban Crawler in Tests

* **Pros:** Smaller diff in `rules/global-agents.md`, or automated regression guard against retired phrases.
* **Cons:** Wholesale deletion strips workspace-boundary and `Model-Author` integrity rules; a permanent phrase crawler causes false positives in future documentation.
* **Reason for Rejection:** Disqualified because targeted edits preserve load-bearing governance invariants while unit tests plus a verification-time `rg` scan verify clean removal without brittle prose bans.

--------------------------------------------------------------------------------

## Risks & Mitigations

| Risk | Mitigation |
| --- | --- |
| Operator invokes `/review`, `/ship-it`, or `scripts/mistral_ocr.py` in a co-resident local-only repo with ambient credentials | `README.md` (`## Model Dispatch Surface (retired)`) documents that mounted Artifice harnesses and `mistral_ocr.py` are hosted-only tools; local-only repos rely on standalone local scripts. |
| Sibling-repo scouting in `developer-coach` / `coach-frameworks` reads restricted `~/Repos/*` checkouts | `coaching-framework.md` drops `oude-mechanismen`, and `rules/global-agents.md` (`## Models`), `developer-coach`, and `coach-frameworks` all require explicit session user authorisation first. |
| PR `## Verification` checkboxes lack CI enforcement or a host scan finds external matches | Merging is human-only; the count-only scan runs in a local operator terminal (never leaking paths into hosted sessions), and any match blocks ticking `[x]` and merging until confirmed standalone. |
| Long-lived `agy`, `omp`/Paseo, or VS Code Copilot sessions hold pre-pull cached prompts | Rollout guidance specifies reloading active harness sessions after `git pull` on `artemis`, `ryu`, and macOS; stale prompts can only over-refuse, never cause silent egress. |
| Contract skew between Design 012, merged [Design 011](./011_omp_dispatch_cli.md) (PR #67), and Issue `#65` | Post the Design 012 supersession checklist on Issue `#65` and PR `#67` pre-merge so Phase 1/2 `omp-dispatch` omits Option B; revert Issue `#65` changes in tandem if Design 012 is reverted. |

--------------------------------------------------------------------------------

## Additional Resources

* Tracking issue: https://github.com/efsalvarenga/artifice/issues/66
* Sibling `omp-dispatch` issue & merged specification PR (`Status: Draft`): https://github.com/efsalvarenga/artifice/issues/65, https://github.com/efsalvarenga/artifice/pull/67, [011_omp_dispatch_cli.md](./011_omp_dispatch_cli.md)
* Merged governance & compatibility PRs on `main`: https://github.com/efsalvarenga/artifice/pull/69, https://github.com/efsalvarenga/artifice/pull/70, https://github.com/efsalvarenga/artifice/pull/72
* Superseded specifications (kept as historical records): [008_vibe_shrink_review_gh_posting.md](./008_vibe_shrink_review_gh_posting.md), [009_ship_it_issue_to_pr_pipeline.md](./009_ship_it_issue_to_pr_pipeline.md), [011_omp_dispatch_cli.md](./011_omp_dispatch_cli.md)
* Upstream specification & review workflow: [google/elephant-goldfish-model](https://github.com/google/elephant-goldfish-model) (Elephant-Goldfish Model, EGM)

--------------------------------------------------------------------------------

## Detailed Implementation Plan

Precondition and TDD commit ordering: cut branch `issue/66-evaluate-and-remove-privacy-on-device-re` from `main` (which already includes https://github.com/efsalvarenga/artifice/pull/69 and https://github.com/efsalvarenga/artifice/pull/72). Item `1` is delivered in specification PR https://github.com/efsalvarenga/artifice/pull/74. Execute the implementation PR in two TDD commits:

* **Commit 1 (Red tests & path-check prerequisite):** Completes Items `16` and `17` (`tests/test_mistral_modalities.py` fails against still-present `policy_blocks_hosted` while `scripts/lint.py` and `tests/test_artifice.py` pass with placeholder-aware home-path checking ahead of Item `2`).
* **Commit 2 (Green implementation & documentation):** Completes Items `2`–`15`, restoring `./scripts/lint.sh` (`lint.py` + `unittest`) to exit `0`.

### Target Files to Create/Modify

1. `docs/designs/012_retire_privacy_marker_gates.md` — **[Create]** record the problem statement, supersession of Design 008 / Design 009 / Design 011 Option B (https://github.com/efsalvarenga/artifice/pull/67), architectural contracts, alternatives, risks, and implementation/verification plan for https://github.com/efsalvarenga/artifice/issues/66.
2. `skills/review/SKILL.md` — **[Modify]** delete `## 1. Privacy Gate`, renumber `## 2`..`## 5` to `## 1`..`## 4`, delete the per-PR hosted fan-out approval requirement, delete `privacy gate first; `, broaden path sanitisation to cover `/Users/...` alongside `/home/...`, `file://`, and `conversation://`, and bump frontmatter/footer `version` to `1.6.0`.
3. `skills/ship-it/SKILL.md` — **[Modify]** delete the `AGENTS.md` marker-scan guard (`P0` item `1.`) and renumber remaining guards (`1.`–`2.`), remove the privacy-marker and hosted-fan-out escalation triggers in `## 6. P5 — Signal or Escalate` (keeping its sanitiser link to `../review/SKILL.md`), and bump frontmatter/footer `version` to `1.2.0`.
4. `agents/code-reviewer/agent.md` — **[Modify]** bump `version` to `1.5.0`, drop `explicit privacy boundaries` from frontmatter `description`, preserve `## 2. Dynamic Rule & Resource Discovery`, and replace `## 4. Multi-Model Delegation & Privacy Modes` (`Mode 1` / `Mode 2`) with a flat `## 4. Orchestrator-Led Review & Delegation` section delegating model tiering to [rules/global-agents.md](../../rules/global-agents.md) and referencing [skills/review/SKILL.md](../../skills/review/SKILL.md).
5. `agents/code-author/agent.md` — **[Modify]** bump `version` to `1.5.0` and remove `respect protected-content boundaries before ingestion;` from `## 5. Model Selection & Host Stewardship` while preserving model-tag proposals and `never silently substitute models`.
6. `agents/developer-coach/agent.md` — **[Modify]** bump `version` from `1.1.0` to `1.2.0` and replace ``Inspect permitted sibling repositories (`~/Repos/*` or adjacent to the target repository)`` in `### Pillar 1: Ecosystem Cross-Pollination` with `Inspect named sibling repositories explicitly authorised by the user in the current session (per [global-agents.md](../../rules/global-agents.md))`.
7. `skills/coach-frameworks/SKILL.md` — **[Modify]** bump frontmatter and footer `version` from `1.1.0` to `1.2.0` and replace ``Inspect permitted sibling projects (`~/Repos/*` or adjacent to the target repository)`` in `### Step 2: Conduct Ecosystem & Precedent Reconnaissance` with `Inspect named sibling projects explicitly authorised by the user in the current session (per [global-agents.md](../../rules/global-agents.md))`.
8. `skills/coach-frameworks/references/coaching-framework.md` — **[Modify]** in `## 2. Reconnaissance Guide: Sibling Ecosystem Scouting`, remove the `oude-mechanismen` bullet and require explicit active-session user authorisation (per [rules/global-agents.md](../../rules/global-agents.md)) before inspecting named sibling repositories.
9. `integrations/omp/agents/code-reviewer.md` — **[Modify]** remove `and explicit privacy boundaries` from the single-line YAML `description` scalar to match `agents/code-reviewer/agent.md`.
10. `integrations/copilot/agents/code-author.agent.md` — **[Modify]** remove `and session privacy boundaries` from the instruction body to match canonical governance.
11. `integrations/copilot/agents/code-reviewer.agent.md` — **[Modify]** remove `and session privacy boundaries` from the instruction body to match canonical governance.
12. `integrations/copilot/agents/developer-coach.agent.md` — **[Modify]** remove `and session privacy boundaries` from the instruction body to match canonical governance.
13. `rules/global-agents.md` — **[Modify]** rename `## Models & Privacy` to `## Models` and update its body to require authorised execution modes, actual model identities (no silent substitution), and explicit user authorisation before reading non-canonical sibling repositories or out-of-workspace credential files into prompt context, leaving all other sections untouched.
14. `README.md` — **[Modify]** preserve the Copilot app status notes from https://github.com/efsalvarenga/artifice/pull/72 (`### Safe Migration & Runtime Acceptance` and `## Integration with Copilot`) and the `Resolve and export ARTIFICE_ROOT` rule, update the `scripts/mistral_ocr.py` directory-tree comment, and update `## Model Dispatch Surface (retired)` to record retirement of the `Privacy: on-device` / `Review: local-only` scan by [Design 012](./012_retire_privacy_marker_gates.md) (noting hosted-only credential usage vs standalone local scripts).
15. `scripts/mistral_ocr.py` — **[Modify]** delete `policy_blocks_hosted` and its call in `main()`, retain `from __future__ import annotations` (required by `api_key: str | None = None` on `Python 3.8+` and `PythonCompatibilityTests`), prune unused `mimetypes`, `re`, and `subprocess` imports, and wrap `out_path.write_text` inside `main()`'s `try/except Exception` block so exit codes stay `0` (success), `1` (missing key, output `OSError`, or runtime/HTTP error), and `2` (`argparse` usage error).
16. `tests/test_mistral_modalities.py` — **[Modify]** remove the `policy_blocks_hosted` / `main()` refusal tests (`test_policy_blocks_hosted_*` and `test_main_refuses_hosted_dispatch_when_policy_blocks`) and unused `import subprocess` added in https://github.com/efsalvarenga/artifice/pull/72, and add hermetic in-process `mistral_ocr.main()` tests covering multi-page Markdown stdout, `--json`, `-o` file output (inside a directory with legacy `AGENTS.md` markers), missing API key (`SystemExit(1)` without HTTP calls), runtime/`-o`-write errors (`SystemExit(1)`), `not hasattr(mistral_ocr, "policy_blocks_hosted")`, and `SystemExit(2)` on invalid CLI flags.
17. `tests/test_artifice.py` — **[Modify]** update `test_live_repository_and_canonical_word_budget` to strip Unix/macOS placeholder patterns (`/Users/...`, `/home/...`, `/Users/<...>`, `/home/<...>`) before asserting no concrete `/Users/` or `/home/` prefixes remain in canonical files, keeping `OmpInstallerTests.setUp`, `PythonCompatibilityTests`, and the `3,750`-word cap intact.

### Verification Plan

* **Static Analysis, Core Diet, Linting & Unit Suite:** [scripts/lint.sh](../../scripts/lint.sh) exits `0` on Linux (`artemis`, `ryu`) and macOS (`Python 3.8+` / `3.9+`), verifying Markdown headings, all local relative links, YAML frontmatter, adapter parity, Bash syntax, Core Diet ceilings (always-injected rule line/word limits enforced by [scripts/lint.py](../../scripts/lint.py)), and the full `unittest` suite.
* **Commit Provenance Audit:** `python3 scripts/validate_provenance.py --repo . --range main..HEAD` exits `0` (`PASS`).
* **Active-Surface Zero-Residue Scan:** `rg -n -i 'privacy: on-device|review: local-only|policy_blocks_hosted|protected-content|protected content|session privacy boundaries|explicit privacy boundaries|hosted fan-out|privacy gate|privacy-directive|models & privacy|oude-mechanismen' agents integrations rules scripts skills` exits `1` (`0` matches).
* **PR Checklist Projection:** `python3 scripts/pr_checklist.py docs/designs/012_retire_privacy_marker_gates.md --check <pr-body.md>` exits `0` with all `17` target-file items matching without drift.
* **Pre-Merge Host & GitHub `## Verification` Checkboxes:** In the instantiated PR description (macOS baseline verified at `repos_scanned=8 matches_found=0 rg_rc=1`; use `"${ARTIFICE_ROOT:-$HOME/.local/share/artifice}/scripts/gh-bot"` for `gh` when configured):
  * `- [ ]` **Audit `artemis` (human operator terminal):** run the count-only scan below locally across `$HOME/Repos` and `$HOME/repos` (`matches_found=0 rg_rc=1` = clean pass; `rg_rc=2` requires inspecting unreadable paths), post `repos_scanned`, `matches_found`, and `rg_rc` via `gh issue comment 66 -R efsalvarenga/artifice` and `gh pr comment <PR> -R efsalvarenga/artifice`, and block ticking `[x]` and merging if any matched checkout still relies on mounted Artifice harnesses rather than standalone local scripts.
  * `- [ ]` **Audit `ryu` (human operator terminal):** run the same count-only scan locally on `ryu`, post aggregate counts to Issue `#66` and the PR, and enforce the same zero-unmigrated-match merge gate.
  * `- [ ]` **Post pre-merge supersession checklist on Issue `#65` and PR `#67`:** post a comment via `gh issue comment 65 -R efsalvarenga/artifice` and `gh pr comment 67 -R efsalvarenga/artifice` listing all retired Option B provisions from `### 1` so Phase 1/2 `omp-dispatch` omits Option B, removes `#65`'s privacy guardrail/waiver link, and updates `skills/review/SKILL.md` `§3` -> `§2` before ticking `[x]`.

```bash
bash -c '
shopt -s nullglob
art="${ARTIFICE_ROOT:-$HOME/.local/share/artifice}"
roots=(); repos=()
for d in "$HOME/Repos" "$HOME/repos"; do
  [ -d "$d" ] || continue
  dup=0
  for prev in "${roots[@]+"${roots[@]}"}"; do [ "$d" -ef "$prev" ] && dup=1 && break; done
  (( dup )) && continue
  roots+=("$d")
  for r in "$d"/*; do
    [ -d "$r" ] || continue
    [ "$(basename "$r")" = "artifice" ] && continue
    [ -e "$art" ] && [ "$r" -ef "$art" ] && continue
    repos+=("$r")
  done
done
matches=0; rc=1
if (( ${#repos[@]} > 0 )); then
  out="$(rg -c --hidden --no-ignore-vcs \
    --glob "!.git/**" --glob "!node_modules/**" --glob "!.venv/**" \
    --glob "!target/**" --glob "!dist/**" --glob "!build/**" --glob "!*.jsonl" \
    "(?i)(privacy|review)[\x60*[:space:]]*:[[:space:]]*[^a-z\n]*(on-device|local-only)" \
    -- "${repos[@]}")"
  rc=$?
  if [ -n "$out" ]; then
    matches="$(printf "%s\n" "$out" | awk -F: "{s+=\$NF} END {print s+0}")"
  fi
fi
printf "repos_scanned=%d matches_found=%d rg_rc=%d\n" "${#repos[@]}" "$matches" "$rc"
'
```

--------------------------------------------------------------------------------

*Drafted with EGM; Goldfish review loop rounds 1–4 resolved (0 Blockers in Rounds 2 and 4; `implementation_readiness` 0/0/0 PASS in Round 4) — Approved by efsalvarenga on 2026-11-30; revised 2026-12-02 against merged PR #69 and PR #72 (`pr-74-cc16d300`).*
