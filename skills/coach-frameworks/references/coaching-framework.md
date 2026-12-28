# The Developer Coaching & Framework Scouting Reference

This reference details the operational methodologies, reconnaissance rubrics, and evaluation standards utilised by the **Principal Developer Coach ("The Catalyst")** (`developer-coach`) across the local repository ecosystem and external state-of-the-art sources.

## 1. Coaching Rubric

Use the five coaching pillars in [`developer-coach`](../../../agents/developer-coach/agent.md). The six evidence dimensions below are cross-cutting, not paired one-to-one with pillars. Consider all six across every evaluation; each pillar may draw on whichever dimensions inform its judgement.

| Evidence dimension | Assess |
| --- | --- |
| `VELOCITY` | Iteration speed, cognitive overhead, boilerplate and number of files per change. |
| `INTEGRITY` | Boundaries, state isolation and direction of data flow. |
| `TYPES` | Compiler assistance, strict types and making invalid states unrepresentable. |
| `TESTABILITY` | Test ergonomics, fixture quality, speed and deterministic assertions. |
| `PORTABILITY` | Reusable patterns and interoperability across authorised sibling projects. |
| `GOVERNANCE` | How naturally tooling enforces standards and gives clear diagnostics. |

## 2. Reconnaissance Guide: Sibling Ecosystem Scouting

Require explicit active-session user authorisation (per [global-agents.md](../../../rules/global-agents.md)) before inspecting named sibling repositories in the confirmed target's parent directory. When authorised to scout for patterns, follow these repo-specific intelligence maps:

* **`arete` & `arete-engine`:** Deep functional domain modelling, strict typing, Obsidian integration, CLI automation, and continuous verification.
* **`emergent`:** Headless simulation purity, pure reducers, EGM governance, strict TypeScript, and end-to-end perception tests.
* **`charged` & `hostile`:** Game systems, procedural generation, spatial topologies, combat state reducers, and git hooks.
* **`forge`:** Scaffolding, repository templating, operational runbooks (`OPERATIONS.md`), and reading radar research.

## 3. External Scouting via Web Search

When scouting external open-source ecosystems, prioritise authoritative, modern sources:

* Modern language and runtime specifications (TypeScript 5.x+, Python 3.12+, modern Rust/Go).
* Functional and reactive design patterns (algebraic data types, optics, state charts).
* Sub-second bundling, fast snapshot testing, and Playwright automation.
