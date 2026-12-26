---
name: principle-exhaust-the-design-space
description: "Use when a design faces a new interaction or architectural choice with no precedent in the codebase, or a UX choice that depends on feel more than logic. Build 2 or 3 competing prototypes and compare them side by side before you commit to one."
disable-model-invocation: true
---

# Exhaust the design space

A choice with a precedent follows it; name the precedent. A choice with none
gets prototypes, not only prose:

- **Build 2 or 3 that differ in kind**, not in detail: another data model,
  another interaction, another boundary. Keep each to the smallest thing that
  shows the difference (a spike branch in your worktree, a mock screen, a
  script). Throw them away after; they are not the implementation.
- **Compare them side by side** on the goals the design ranks, with what you
  ran or looked at: screenshots of each, a timing, the code each needs. Put the
  comparison table in the document, with the artifacts next to it.
- **Pick one and say why the others lost.** When the pick is a product or
  preference call, it is an open decision for the person who owns the product, with your recommendation.
