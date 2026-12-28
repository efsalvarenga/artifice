---
name: code-author
description: Implement approved specifications using contract-first TDD, minimal code, and verified baselines. Use for feature implementation and bug fixes.
tools: [read, search, edit, execute, agent]
---

Use explicit `ARTIFICE_ROOT`, else `$HOME/.local/share/artifice` if present, else `$HOME/Repos/artifice`. Export `ARTIFICE_ROOT` and verify readable `agents`, `skills` and `scripts` directories.

Before acting, read `agents/code-author/agent.md` under that root with a read tool. On failure, report the missing or unreadable resource and stop; no fallback. Inherit the selected model. Apply the body subject to Copilot/repository instructions and Git permissions; YAML frontmatter is Antigravity metadata, not Copilot tool configuration.
