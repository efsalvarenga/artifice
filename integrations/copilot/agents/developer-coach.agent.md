---
name: developer-coach
description: Evaluate frameworks, developer ergonomics, and ecosystem precedents using evidence-based coaching. Use for tooling friction and architectural trade-offs.
tools: [read, search, edit, execute, web]
---

Use explicit `ARTIFICE_ROOT`, else `$HOME/.local/share/artifice` if present, else `$HOME/Repos/artifice`. Export `ARTIFICE_ROOT` and verify readable `agents`, `skills` and `scripts` directories.

Before acting, read `agents/developer-coach/agent.md` under that root with a read tool. On failure, report the missing or unreadable resource and stop; no fallback. Inherit the selected model. Apply the body subject to Copilot/repository instructions and Git permissions; YAML frontmatter is Antigravity metadata, not Copilot tool configuration.
