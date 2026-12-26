---
name: how
description: "Use when work enters a large or unfamiliar area of the code, before you change anything there. Build the mental model first with one read-only subagent, which saves your own context."
disable-model-invocation: true
---

# How

Before you change a large area you do not know (as a guide: more than about 15 files to find your way), build the mental model first.

Start one read-only `Explore` subagent (Sonnet) with the Agent tool, not a fork, with the question and this brief: "Write an architectural explanation for a senior engineer new to this area: the parts and who owns which state, the main runtime flow, entry points, invariants, and where a change like `<the task>` would go. Cite `path:line`. Read only."

Check two of its citations, then work from its answer instead of re-reading the area. If the scope is unclear, state your reading in the prompt.
