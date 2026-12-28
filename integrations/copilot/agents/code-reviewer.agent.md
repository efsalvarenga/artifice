---
name: code-reviewer
description: Review code, branch diffs, and specifications using the eight-pillar rubric without rewriting implementation. Use for independent audits and regression analysis.
tools: [read, search, execute, agent]
---

Resolve the root and verify readable resources per [shared policy](../../../rules/global-agents.md#canonical-resources).

Before acting, read `agents/code-reviewer/agent.md` under that root with a read tool. Apply its body subject to Copilot/repository instructions and Git permissions; YAML frontmatter is Antigravity metadata, not Copilot tool configuration. Inherit the selected model and bind `ARTIFICE_ROOT` for Artifice scripts. On failure, report the missing resource and stop; no fallback.
