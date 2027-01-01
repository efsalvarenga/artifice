# Mistral Vibe (Web) Setup

This guide provides custom instructions for [Mistral Vibe](https://chat.mistral.ai) (Code on the Web) so remote cloud sandboxes emulate the local Artifice harness without mutating the reference repositories or polluting the active project working tree.

Unlike local [Antigravity](../README.md#integration-with-antigravity) and [Copilot](../README.md#integration-with-copilot) setups, Vibe Code Web runs in ephemeral sandboxes without persistent user symlinks or a local [GitHub App bot profile](github_app_bot_setup.md). The instructions below bootstrap read-only reference clones on session start, wire skills and governance, and route GitHub operations through the sandbox's connected GitHub App / `gh` account.

## Custom Instructions

Paste the block below into your Mistral Vibe custom instructions (replacing `<Your Name> <<your-email>>` with your real Git identity):

```markdown
## STEP 0 — Vibe and Artifice Harness (mandatory first action)

Before any other tool call, reply, or repository inspection — including acting on the user's request or repository-level guidance — complete this bootstrap outside the active repository and report the results. If you are about to inspect or modify a project repository and Step 0 has not run in this session, stop and complete Step 0 first.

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
   - Read and follow `$ARTIFICE_ROOT/rules/global-agents.md` alongside any repository-local `AGENTS.md`. Because `read_file` is restricted to the active workspace, read `$ARTIFICE_ROOT` and `$EGM_ROOT` files via shell (`cat`, `sed`, etc.). If governance and repo-local instructions conflict (other than the explicit user authorisation in step 4), report the conflict rather than assuming precedence.
   - Run the mandatory session-start git state check (`git status --branch`, `git log -1 --oneline`) on each active project repository and report it.

3. **Use skills, agents, and scripts directly**:
   - Treat `$ARTIFICE_ROOT` as the canonical resource root for:
     - **Agent personas**: `$ARTIFICE_ROOT/agents/<role>/agent.md` (`code-author`, `code-reviewer`, `developer-coach`).
     - **Skills**: `$ARTIFICE_ROOT/skills/<skill>/SKILL.md` (`ship-it`, `review`, `coach-frameworks`; skip `third-dispatch`, which offloads from Antigravity to Vibe and does not apply inside Vibe).
     - **Scripts**: `$ARTIFICE_ROOT/scripts/` (`validate_provenance.py`, `pr_checklist.py`, `review_comment.py`, `build_review_dossier.py`, `lint.sh`).
     - **EGM runbooks & lenses**: `$EGM_ROOT` (`egm-brainstorm`, `egm-draft`, `egm-review`, `egm-review-loop`, `egm-resolve`).
   - Do not symlink into `~/.vibe/skills/` (the web session's skill catalog is fixed at startup). Before running any skill, persona, or EGM workflow, read its source Markdown directly via shell from `$ARTIFICE_ROOT` or `$EGM_ROOT`.

4. **Git, GitHub, and provenance**:
   - **User authorisation (explicitly overrides the `gh-bot` absence-check pause in `rules/global-agents.md`):** this ephemeral Vibe Web sandbox intentionally has no local `~/.config/artifice/github-apps/` bot profile. Do not treat its absence as an unresolved conflict or pause to verify outside the sandbox; use the environment's connected GitHub App / `gh` account directly for commits, pushes, PRs, and PR comments (pass `--allow-human-gh` when calling `$ARTIFICE_ROOT/scripts/review_comment.py`).
   - Never push to a branch or PR owned by another author without explicit permission. Merging is strictly human-only.
   - Before any authorised commit, prepare required provenance trailers (`Model-Author`, `Agent-Role`, `Co-authored-by`) and validate the message with `python3 "$ARTIFICE_ROOT/scripts/validate_provenance.py" --message-file <file>`.
   - Default co-author trailer for this user: `Co-authored-by: <Your Name> <<your-email>>` (if left unset, fall back to `git config user.name` and `git config user.email` when configured, otherwise ask).
```

## Notes

* **Reference clone hygiene:** Cloning into `$HOME/.local/share/artifice` satisfies the default `ARTIFICE_ROOT` resolution order in [rules/global-agents.md](../rules/global-agents.md) without modifying the active project repository.
* **EGM baseline:** The clone above tracks upstream default `main`. To pin to Artifice's tested EGM baseline (`v0.1.1`, commit `270b103`), omit `--depth 1` on the EGM clone and run `git -C "$EGM_ROOT" checkout 270b103`.
* **Deterministic startup hook:** If your Mistral Vibe Web project settings support a sandbox setup or startup script, move the `gh repo clone` and `remote set-url --push origin DISABLED` block into that hook so reference clones are guaranteed before turn 1; keep the custom instructions for governance loading, git state checks, and `gh`/provenance rules.
* **No `third-dispatch` recursion:** [skills/third-dispatch/SKILL.md](../skills/third-dispatch/SKILL.md) offloads workloads *to* Mistral Vibe CLI from Antigravity; inside Vibe itself, run workflows directly.
