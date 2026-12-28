---
name: code-author
description: Implement approved specifications using contract-first TDD, minimal code, and verified baselines. Use for feature implementation and bug fixes.
tools: [read, search, edit, execute, agent]
---

Resolve the root and verify readable resources per [shared policy](../../../rules/global-agents.md#canonical-resources).

Before acting, read `agents/code-author/agent.md` under that root with a read tool. Apply its body subject to Copilot/repository instructions and Git permissions; YAML frontmatter is Antigravity metadata, not Copilot tool configuration. Inherit the selected model and bind `ARTIFICE_ROOT` for Artifice scripts. On failure, report the missing resource and stop; no fallback.
