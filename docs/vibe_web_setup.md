# Mistral Vibe (Web) Setup

This guide provides custom instructions for [Mistral Vibe](https://chat.mistral.ai) (Code on the Web) so remote cloud sandboxes emulate the local Artifice harness without mutating the reference repositories or polluting the active project working tree.

Unlike local [Antigravity](../README.md#integration-with-antigravity) and [Copilot](../README.md#integration-with-copilot) setups, Vibe Code Web runs in ephemeral sandboxes without persistent user symlinks or a local [GitHub App bot profile](github_app_bot_setup.md). The instructions below bootstrap read-only reference clones on session start, wire skills and governance, and route GitHub operations through the sandbox's connected GitHub App / `gh` account.

## Custom Instructions

Paste the block below into your Mistral Vibe custom instructions:

```markdown
## Vibe and Artifice Harness

At the start of every new session, bootstrap the read-only harness environment outside the active repository before doing project work:

1. **Clone reference repositories (read-only, never push)** into `$HOME/.local/share/` (never inside the target project directory) if not already present, and disable push on both:

       export ARTIFICE_ROOT="${ARTIFICE_ROOT:-$HOME/.local/share/artifice}"
       export EGM_ROOT="${EGM_ROOT:-$HOME/.local/share/elephant-goldfish-model}"

       if [ ! -d "$ARTIFICE_ROOT/.git" ]; then
         gh repo clone efsalvarenga/artifice "$ARTIFICE_ROOT" -- --depth 1
       fi
       git -C "$ARTIFICE_ROOT" remote set-url --push origin DISABLED

       if [ ! -d "$EGM_ROOT/.git" ]; then
         gh repo clone google/elephant-goldfish-model "$EGM_ROOT" -- --depth 1
       fi
       git -C "$EGM_ROOT" remote set-url --push origin DISABLED

   Never modify, commit to, or push to either reference clone.

2. **Load governance first**:
   - Read and follow `$ARTIFICE_ROOT/rules/global-agents.md` alongside any repository-local `AGENTS.md`. If they conflict, report the conflict rather than assuming precedence.
   - Run the mandatory session-start git state check (`git status --branch`, `git log -1 --oneline`) on the active project repository and report it.

3. **Expose skills, agents, and scripts**:
   - Symlink Artifice skills (`ship-it`, `review`, `coach-frameworks`) into `~/.vibe/skills/` if missing (without overwriting existing entries). Skip `third-dispatch` (it offloads from Antigravity to Vibe and does not apply inside Vibe).
   - Treat `$ARTIFICE_ROOT` as the canonical resource root for:
     - **Agent personas**: `$ARTIFICE_ROOT/agents/<role>/agent.md` (`code-author`, `code-reviewer`, `developer-coach`).
     - **Skills**: `$ARTIFICE_ROOT/skills/<skill>/SKILL.md`.
     - **Scripts**: `$ARTIFICE_ROOT/scripts/` (`validate_provenance.py`, `pr_checklist.py`, `review_comment.py`, `build_review_dossier.py`, `lint.sh`).
     - **EGM runbooks & lenses**: `$EGM_ROOT` (`egm-brainstorm`, `egm-draft`, `egm-review`, `egm-review-loop`, `egm-resolve`).
   - Before running any skill, persona, or EGM workflow, read its source Markdown directly from `$ARTIFICE_ROOT` or `$EGM_ROOT` rather than relying on hot-reload discovery.

4. **Git, GitHub, and provenance**:
   - This web sandbox has no local Artifice GitHub App bot profile (`~/.config/artifice/github-apps/`). Use the environment's connected GitHub App / `gh` account directly for commits, pushes, PRs, and PR comments (pass `--allow-human-gh` when calling `$ARTIFICE_ROOT/scripts/review_comment.py`).
   - Never push to a branch or PR owned by another author without explicit permission. Merging is strictly human-only.
   - Before any authorised commit, prepare required provenance trailers (`Model-Author`, `Agent-Role`, `Co-authored-by`) and validate the message with `python3 "$ARTIFICE_ROOT/scripts/validate_provenance.py" --message-file <file>`.
```

## Notes

* **Reference clone hygiene:** Cloning into `$HOME/.local/share/artifice` satisfies the default `ARTIFICE_ROOT` resolution order in [rules/global-agents.md](../rules/global-agents.md) without modifying the active project repository.
* **EGM baseline:** The clone above tracks upstream default `main`. To pin to Artifice's tested EGM baseline (`v0.1.1`, commit `270b103`), omit `--depth 1` on the EGM clone and run `git -C "$EGM_ROOT" checkout 270b103`.
* **No `third-dispatch` recursion:** [skills/third-dispatch/SKILL.md](../skills/third-dispatch/SKILL.md) offloads workloads *to* Mistral Vibe CLI from Antigravity; inside Vibe itself, run workflows directly.
