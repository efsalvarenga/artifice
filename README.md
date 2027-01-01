# Artifice

A curated, version-controlled collection of shared agent skills, procedures, and workflows for Google Antigravity and GitHub Copilot.

*Artifice* (English: the craft, the ingenious device; Portuguese *artífice*: the master craftsman, the architect of a work) serves as the centralised repository of capabilities mounted globally across all local development projects.

## Directory Structure

```text
artifice/
├── .github/
│   └── pull_request_template.md  # PR template with Implementation Checklist & Design-Review
├── README.md
├── agents/
│   ├── code-author/              # Principal Code Author ("The Craftsman")
│   ├── code-reviewer/            # Principal Code Reviewer ("The Gatekeeper")
│   └── developer-coach/          # Principal Developer Coach ("The Catalyst")
├── integrations/
│   └── copilot/agents/           # Thin Copilot adapters delegating to canonical roles
├── docs/
│   ├── designs/                  # Design specifications (001–004 and 006 are legacy historical records from the retired internal EGM format)
│   ├── reviews/                  # Goldfish reviews (001–004 and 006 are legacy historical records from the retired internal EGM format)
│   ├── github_app_bot_setup.md   # Operator guide for dedicated GitHub App bot identity (design 010)
│   └── vibe_web_setup.md         # Custom instructions for Mistral Vibe (Code on the Web) sandboxes
├── rules/
│   └── global-agents.md          # Canonical cross-project governance and provenance
├── scripts/
│   ├── gh-bot                    # Thin Bash wrapper running `gh` under the GitHub App bot identity
│   ├── github_app_auth.py        # Zero-dependency GitHub App JWT/token minter, cache, and Git/gh exec helper
│   ├── install_antigravity.sh    # Non-overwriting personal Antigravity symlink installer
│   ├── install_copilot.sh        # Non-overwriting personal Copilot symlink installer
│   ├── lint.py                   # Unified static governance & Core Diet linter
│   ├── lint.sh                   # Execution wrapper for lint.py
│   ├── mistral_ocr.py            # Mistral OCR document extraction utility
│   ├── pr_checklist.py           # Design-plan to PR checklist generator and drift checker
│   ├── review_comment.py         # Deterministic PR review comment sanitiser and idempotent poster
│   ├── third-dispatch            # Thin Bash wrapper for the third-dispatch offload runner (design 013)
│   ├── third_dispatch.py         # Headless `vibe -p` offload dispatcher (design 013)
│   ├── validate_provenance.py    # Explicit, read-only message and commit audit
│   └── build_review_dossier.py   # Compact repository invariant digest compiler
├── skills/
│   ├── review/                   # Universal 8-Pillar code & architecture review
│   ├── coach-frameworks/         # Framework evaluation & ecosystem DX coaching
│   ├── ship-it/                  # Issue-to-ready-PR pipeline (design 009)
│   └── third-dispatch/           # Operator-requested `vibe -p` offload skill (design 013)
└── tests/                        # Standard-library unit & black-box installer tests
```

The [Design Lifecycle Registry](docs/designs/README.md) records the current lifecycle state of every design specification; design `Status` headers are immutable historical records.

## Task Tracking & Feedback

[GitHub Issues](https://github.com/efsalvarenga/artifice/issues) is the source of truth for active tasks, roadmap work, and cross-project tooling feedback. Create or update an issue rather than maintaining a local task board.

For incoming feedback, record the source project/branch and date, autonomy mode (`[AUTO]`, `[SEMI]`, or `[HUMAN]`), affected component, operational context, observed friction or defect, and actionable remediation. Keep progress in the issue and link delivery PRs; close the issue when the work is delivered.

Before promoting feedback into shared guidance, apply the [4-Test Lesson Acceptance Gate](agents/developer-coach/agent.md#4-the-4-test-lesson-acceptance-gate-anti-bloat). Completed entries from the former board remain in Git history.

Micro execution steps live on the PR, not in a shared board: `.github/pull_request_template.md` provides a `## Implementation Checklist` (generated from the design doc's plan via `scripts/pr_checklist.py`) plus the `## Design-Review` section. Tick items as steps land; reviewers run `pr_checklist.py --check` to flag missing or extra items.

Delivery workflow: pick up an issue (`gh issue view <N>`) → implement against the branch's design doc (`docs/designs/NNN_<slug>.md`; trivial hotfixes may skip it) with the PR checklist from `scripts/pr_checklist.py` → record the design in the commit trailer (`Design-Review: docs/designs/NNN_<slug>.md`; a PR-description entry is an accepted equivalent) → close the issue via `Closes #N` in the PR body.

## Available Agents

### 1. `code-author`

* **Persona:** [Principal Code Author ("The Craftsman")](agents/code-author/agent.md)
* **Role:** Primary implementation agent adhering to contract-first Test-Driven Development (TDD), minimal deterministic code, model-attributed Git commits, and pre-review green baseline gating.

### 2. `code-reviewer`

* **Persona:** [Principal Code Reviewer ("The Gatekeeper")](agents/code-reviewer/agent.md)
* **Role:** Universal evaluation of Pull Requests, branch diffs, single files, or architectural design specifications using the 8-Pillar Framework and Conventional Comments.

### 3. `developer-coach`

* **Persona:** [Principal Developer Coach ("The Catalyst")](agents/developer-coach/agent.md)
* **Role:** Strategic framework evaluation, ecosystem scouting across sibling repositories, developer ergonomics coaching, and tooling inbox triage using the 4-Test Lesson Acceptance Gate.

## Available Skills

### 1. `review`

* **Trigger:** `/review [PR_NUMBER | branch | <file_or_doc_path>]`
* **Role:** [Universal 8-Pillar evaluation](skills/review/SKILL.md) with the default 4-lens zero-context review runbook (design 008).

### 2. `coach-frameworks`

* **Trigger:** `/coach-frameworks`
* **Role:** [Strategic framework evaluation](skills/coach-frameworks/SKILL.md), sibling-repository scouting, and developer ergonomics coaching filtered through the 4-Test Lesson Acceptance Gate.

### 3. `ship-it`

* **Trigger:** `/ship-it <issue-number>`
* **Role:** [Issue-to-ready-PR pipeline](skills/ship-it/SKILL.md) — grill-me clarification, optional EGM design loop (capability-detected), `code-author` implementation, coordinator-created PR, and up to two zero-context review rounds before signalling readiness (design 009, issue #58).

### 4. `third-dispatch`

* **Trigger:** operator-requested `scripts/third-dispatch <workload>` (not a chat slash command)
* **Role:** [Headless `vibe -p` offload](skills/third-dispatch/SKILL.md) of bounded workloads (`brainstorm`, `egm-review`, `occam-review`, `implement`, `health`) from Antigravity to Mistral Vibe (design 013).

## Core Scripts & Verification

* `./scripts/lint.sh [target]` (`./scripts/lint.py`): Unified governance runner auditing Markdown heading cleanliness, YAML/adapter frontmatter, relative links, Core Diet ceilings, and Bash syntax. It always checks the canonical global policy from the physical Artifice checkout, even when targeting a consuming project. `GLOBAL_AGENTS_PATH` adds an explicit external policy check; missing, unreadable or oversized policies fail rather than bypassing the canonical check. The target defaults to the current directory; Artifice's unit suite and the Artifice-only canonical prompt checks over auto-discovered `agents/*/agent.md` and `skills/*/SKILL.md` (aggregate 3,750-word cap, home-path leakage and the `${ARTIFICE_ROOT:-$HOME/Repos/artifice}` fallback on every `ARTIFICE_ROOT` `/scripts/` expansion) run only when that target resolves to this checkout.
* `python3 scripts/validate_provenance.py`: Validates prepared messages or explicitly selected commit history without writing messages, hooks, Git configuration, history, the index or the worktree.
* `./scripts/build_review_dossier.py`: Compiles intentional repository invariants for review streams.
* `python3 scripts/pr_checklist.py <design.md> [--check <pr-body.md>]`: Prints the `## Implementation Checklist` for a PR from the design doc's implementation plan, or verifies a PR body's checklist against it (drift check for reviewers).
* `python3 scripts/review_comment.py --pr <N> --trace-id <id> --body-file <file>`: Sanitises paths/links, routes fail-closed through `scripts/gh-bot` (see [docs/github_app_bot_setup.md](docs/github_app_bot_setup.md); `--allow-human-gh` opts in when unconfigured), idempotently posts PR comments, and logs to gitignored `.artifice-review-log.jsonl` (else absolute `$XDG_CACHE_HOME` or `$HOME/.cache`).
* `scripts/third-dispatch` (`scripts/third_dispatch.py`): Vendor-neutral headless `vibe -p` offload dispatcher for `brainstorm`, `egm-review`, `occam-review`, `implement`, and `health` workloads, with isolated `VIBE_HOME`, pre-execution write gating on `implement`, and classified exit codes (design 013).
* `python3 scripts/mistral_ocr.py <file_or_url> [--json] [-o <file>] [--model <id>] [--timeout <s>]`: Extracts Markdown (or full JSON) from local PDFs/images or document URLs by sending them to the hosted Mistral OCR API (`mistral-ocr-latest`). The key resolves from `MISTRAL_API_KEY`, else `$VIBE_HOME/.env` (default `~/.vibe/.env`); stalled network operations time out after 60 s by default (`--timeout`).
* `python3 scripts/github_app_auth.py` & `scripts/gh-bot`: Zero-dependency GitHub App bot identity helper (JWT/installation token minting, safe `0600` cache, `git-credential` protocol, offline-safe `exec`, and `check --live`). See [docs/github_app_bot_setup.md](docs/github_app_bot_setup.md).

## Shared Governance & Commit Provenance

[The canonical policy](rules/global-agents.md) owns cross-project constraints and commit attribution. Detailed workflows stay in agents and skills. All client installers link this same file, so edits need no compilation or reinstall; a fresh client session may still be necessary.

Before an authorised agent-generated commit, prepare its message and validate it:

```bash
python3 "$ARTIFICE_ROOT/scripts/validate_provenance.py" --message-file /path/to/prepared-message.txt
python3 "$ARTIFICE_ROOT/scripts/validate_provenance.py" --repo /path/to/repository --commit HEAD
python3 "$ARTIFICE_ROOT/scripts/validate_provenance.py" --repo /path/to/repository --range HEAD~3..HEAD
```

History modes require an explicit repository and validate every selected commit, including merges and human-authored commits. Empty ranges and invalid revisions fail; there is no default history scan or authorship guessing. Exit `0` means every selected message has valid structure, `1` reports invalid provenance or an operational failure, and `2` reports invalid CLI usage.

Record an unavailable model identifier as the literal `unavailable`, with the actual agent role and known, legitimate co-authorship. Never invent contributor identities. The validator enforces the [approved structural contract](docs/designs/005_shared_governance_and_commit_provenance.md#provenance-trailer-contract), not whether a contributor actually participated. Git's native trailer parser runs with isolated configuration and in-memory message input; no temporary message or configuration files are written.

Installers require Bash and Python 3.8+; provenance validation also requires Git. Symlink creation uses Python's atomic create-if-absent primitive so a destination appearing after preflight cannot be overwritten or treated as a directory to write into.

### Safe Migration & Runtime Acceptance

Existing instruction files, byte-identical copies, directories and mismatched or broken symlinks are conflicts. Installation aborts before registration writes and explains manual migration; no personal policy is automatically merged, backed up, replaced or adopted. Review conflicting content yourself before retrying. `--check` is read-only. A later I/O failure may leave earlier newly created registrations; rerun `--check` to inspect actual state rather than assume rollback.

Client-root overrides must be normalised absolute paths, without dot, parent or doubled-slash components, and cannot point inside the checkout or resource anchor. Known non-writable parents block new registrations before writes; already-correct readable registrations can be checked without write permission. Policy-symlink Markdown links are checked from the physical policy directory.

Filesystem registration is not proof that a client loaded the policy; confirm policy loading in a fresh session per the [approved runtime matrix](docs/designs/005_shared_governance_and_commit_provenance.md#fresh-client-acceptance). Default-home Antigravity and VS Code Copilot are verified (issues `#19` and `#34`, closed); default-home GitHub Copilot app support is only partially observed (see [Integration with Copilot](#integration-with-copilot)); relocated client combinations remain installer-test-only unless separately runtime-verified. Issue `#23` closed after auditing `~/.gemini/config` with nothing to migrate; personal client files remain unmanaged.

## External Prerequisites (Upstream EGM)

Specification workflows (`/egm-brainstorm`, `/egm-draft`, `/egm-review`, `/egm-review-loop`) come from the upstream [google/elephant-goldfish-model](https://github.com/google/elephant-goldfish-model) plugin, not from this repository; Artifice no longer ships an internal EGM skill or validator.

* **Tested baseline:** `version 0.1.1`, commit `270b103`.
* **Antigravity install:** `agy plugin install https://github.com/google/elephant-goldfish-model`
* **Manual host verification:** `~/.gemini/config/plugins/egm/plugin.json` reports `"version": "0.1.1"`, `git -C ~/.gemini/config/plugins/egm rev-parse HEAD` matches `270b103...`, and `/egm-review` loads in a fresh session.
* **Copilot scope:** upstream `egm`'s `docs/harnesses.md` omits Copilot, its `docs/copilot.md` leaves `copilot plugin install` unverified (lines 59–61), and it does not establish VS Code or cloud-agent support (lines 6–7); Copilot hosts need manual plugin setup, and `scripts/install_copilot.sh` prints a non-probing reminder.

## Model Dispatch Surface

Hosted Mistral/Vibe offload is active via [`third-dispatch`](skills/third-dispatch/SKILL.md) (Phase 1 `vibe -p`, [design 013](docs/designs/013_third_dispatch_cli.md)). Design 004's discovery CLI (`scripts/vibe_execute.py discover`, `scripts/check_ollama.py select`) and `skills/vibe-execute/` remain retired per [design 008](docs/designs/008_vibe_shrink_review_gh_posting.md), and the `Privacy: on-device` / `Review: local-only` scan remains retired per [Design 012](docs/designs/012_retire_privacy_marker_gates.md) (mounted Artifice harnesses and `mistral_ocr.py` use ambient hosted credentials as hosted-only tools; on-device workloads run via standalone local scripts outside Artifice).

Resolve and export `ARTIFICE_ROOT`: use its explicit value when set, otherwise `$HOME/.local/share/artifice` when present, otherwise `$HOME/Repos/artifice`. Verify readable `agents`, `skills` and `scripts` directories before invoking shared scripts.

## Integration with Antigravity

Install user-level symlinks and configuration once from any working directory:

```bash
bash scripts/install_antigravity.sh
bash scripts/install_antigravity.sh --check
```

The installer validates the anchor (`$HOME/.local/share/artifice`), registers directory symlinks (`skills`, `agents`) under `${GEMINI_HOME:-$HOME/.gemini}/config/`, links `AGENTS.md` there to the canonical policy, and configures `skills.json` using fully-resolved absolute paths (Antigravity's Go runtime requires absolute paths and rejects unresolved `~` paths).

Shared roles and skills use the validated, exported `ARTIFICE_ROOT` described above.

## Integration with Copilot

Install user-level agent, skill and governance symlinks once from any working directory:

```bash
bash scripts/install_copilot.sh
bash scripts/install_copilot.sh --check
```

The installer derives the physical checkout from its own path and validates sources, parent directories and targets before writing. If a parent cannot be resolved, installation aborts without creating links or directories. It never overwrites existing files, directories or mismatched links, and creates four symlinks:

```text
$HOME/.local/share/artifice                  -> physical Artifice checkout
${COPILOT_HOME:-$HOME/.copilot}/agents       -> $HOME/.local/share/artifice/integrations/copilot/agents
${COPILOT_HOME:-$HOME/.copilot}/skills       -> $HOME/.local/share/artifice/skills
${COPILOT_HOME:-$HOME/.copilot}/copilot-instructions.md -> $HOME/.local/share/artifice/rules/global-agents.md
```

Thin adapters in `integrations/copilot/agents/` configure Copilot tool permissions and load the canonical `agents/<role>/agent.md` body without duplicating prompts. Use unindented, single-line string values for `name` and non-empty `description`, and an inline `tools` list. Quote YAML indicators, colon-space text such as `"Review: code"`, and null or boolean literals. Start a fresh Copilot chat or reload the window after installation if discovery is stale.

Copilot's symlink paths are discovery addresses, not resource bases. Resolve linked resources from each canonical `ARTIFICE_ROOT/skills/<skill>/` directory before normalising `..` segments. For example, the review persona belongs under `ARTIFICE_ROOT/agents/code-reviewer/agent.md`, not Copilot's adapter directory; shared scripts likewise belong under `ARTIFICE_ROOT/scripts/`. Links inside a nested reference document use that document's canonical parent directory.

In the GitHub Copilot app (default `$HOME/.copilot`, version unrecorded, distinct from [Design 005's runtime matrix](docs/designs/005_shared_governance_and_commit_provenance.md#fresh-client-acceptance) rows for `Copilot CLI` and `VS Code Copilot`), Artifice skill invocation and agent discovery have been observed in a consuming repository. Although the session exposes instruction text, that text can come from other instruction sources; without native file-level diagnostics, policy loading from `~/.copilot/copilot-instructions.md` remains unverified (`bash scripts/install_copilot.sh --check` verifies symlink registration only).

## Integration with Mistral Vibe (Web)

For ephemeral Mistral Vibe (Code on the Web) sandboxes that cannot use local symlink installers or a local GitHub App bot profile, paste the session-bootstrap custom instructions from [docs/vibe_web_setup.md](docs/vibe_web_setup.md). They clone `efsalvarenga/artifice` and `google/elephant-goldfish-model` read-only under `$HOME/.local/share/`, load [rules/global-agents.md](rules/global-agents.md), wire Artifice skills and scripts, and route GitHub operations through the sandbox's connected GitHub App / `gh` account.

## Retired Integrations

The `omp` (`oh-my-pi`) interactive client harness integration was retired in [issue #78](https://github.com/efsalvarenga/artifice/issues/78) with no replacement client (Google Antigravity and GitHub Copilot remain the supported harnesses). Separately, headless `omp-dispatch` offload ([Design 011](docs/designs/011_omp_dispatch_cli.md)) was superseded by [`third-dispatch`](skills/third-dispatch/SKILL.md) under [Design 013](docs/designs/013_third_dispatch_cli.md). Repository scripts do not uninstall or remove personal `omp` files; if you previously installed it, check `~/.omp/agent/`, `~/.omp/profiles/<profile>/agent/`, or any custom `PI_CODING_AGENT_DIR` directory manually to remove the `AGENTS.md` and `agents` symlinks and either drop the `skills.customDirectories` entry pointing at `~/.local/share/artifice/skills` from `config.yml` or delete `config.yml` if it still contains only `# omp agent configuration (managed by artifice install_omp.sh)`. Keep the shared `~/.local/share/artifice` anchor if you still use Antigravity or Copilot.
