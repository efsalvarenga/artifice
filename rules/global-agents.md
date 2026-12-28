# Shared Cross-Project Governance

These constraints complement active client and repository instructions. They do not grant permissions or establish a universal precedence order. Report unresolved conflicts instead of assuming this policy overrides another authority.

## Workspace & Scope

At the start of every new conversation, and again before editing, check the git tree state of the current working directory (`git status --branch`, `git log -1 --oneline`) and report it: branch, upstream divergence, and staged, unstaged and untracked changes. If the directory is not a git repository, say so. Never skip the conversation-start check, even when the first request seems unrelated to git. Preserve unrelated user changes. Make complete, narrowly scoped changes; do not perform destructive operations or rewrite history without explicit permission.
Never push to a branch or PR owned by another author (force-push or otherwise) without explicit permission from that author (or its human owner when the author is an agent); review findings on others' PRs are delivered as comments for the author to apply. Reverting such a push restores the branch to the author's last head.

Prefer native runtime facilities and existing helpers. Remove speculative abstractions, duplicate workflows and unnecessary files. Keep detailed EGM, TDD, review and model-execution procedures in their existing agents and skills.

## Approval & Git

When EGM is active, distinguish workshop alignment, technical specification approval and implementation authorisation. Neither a review verdict nor a passing validator replaces human permission.

Follow active permissions for commits, pushes and PR creation. Merging remains human-only. Do not install hooks or change Git configuration automatically.

When a GitHub App bot profile is configured (e.g. `~/.config/artifice/github-apps/default.json`, `ARTIFICE_GH_APP_CONFIG`, or `ARTIFICE_GH_APP_PROFILE`), always run agent `git commit` and `git push` commands via `python3 "$ARTIFICE_ROOT/scripts/github_app_auth.py" exec -- git ...` (unless a dedicated agent worktree already has worktree-scoped bot Git config) and always run agent `gh` commands via `"$ARTIFICE_ROOT/scripts/gh-bot" ...` so human accounts remain isolated. Sandboxed shells may hide `~/.config/artifice/` and `ARTIFICE_ROOT` without emitting an error; never treat a sandboxed absence check as proof they are unconfigured, and never fall back silently to plain `git commit`, `git push` or `gh` under the human account — verify outside the sandbox or stop and ask the user.

## Verification

Use the repository's existing checks, starting with those covering the change. Verify the required behaviour, not a proxy. Report failures, skipped checks and incomplete acceptance explicitly; do not claim a green baseline or completed delivery without evidence.

## Models

Use only client-authorised execution modes and actual model identities; never silently substitute a model. Respect workspace boundaries: outside mounted canonical and plugin resources, do not read sibling repositories or out-of-workspace credential files into prompt context without explicit user authorisation in the current session.

## Commit Provenance

Every authorised agent-generated commit must contain genuine Git trailers:

* Exactly one `Model-Author`: the actual identifier supported by execution evidence, or the literal `unavailable` if the client does not expose it.
* Exactly one `Agent-Role`: the actual role that performed the work, not automatically `code-author`.
* One or more `Co-authored-by` entries using known, legitimate contributor names and email addresses. Repeated entries are permitted but do not establish additional distinct contributors.

Never invent model names, handles or email addresses. A known client identity may be credited when its model identifier is unavailable. If no legitimate co-author identity is known, stop before committing and request one.

Prepare the message and explicitly run the [provenance validator](../scripts/validate_provenance.py) before an authorised commit. Its mechanical acceptance checks do not prove identity or participation. A failed check blocks that commit; never repair history automatically or bypass the failure.

Audit history only through an explicitly chosen commit or range. Do not scan all history by default or guess which commits were human-authored to exempt them.

## Canonical Resources

Resolve `ARTIFICE_ROOT` from its explicit value, otherwise `$HOME/.local/share/artifice` when present, otherwise `$HOME/Repos/artifice`. Export `ARTIFICE_ROOT` before running shell commands or subprocesses. Verify readable `agents`, `skills` and `scripts` directories (outside any restricted sandbox that hides `$HOME`) before invoking shared tooling. If any required resource is missing or unreadable, report it and stop; no generic fallback.

Resolve this policy's links from the physical `ARTIFICE_ROOT/rules/` directory, not the client's symlink address.

## Behaviour

* Always be efficient, concise, plain, professional, calm and factual. No conversational filler.
* No emojis.
* When referencing a GitHub issue, PR, run, or settings page, include its full URL (user preference), not just the number.

## Writing

Use British English and follow existing repository conventions subject to active instructions. Follow every Markdown heading with a blank line. Keep shared guidance compact; enforce mechanical requirements in code rather than duplicating defensive prose.
