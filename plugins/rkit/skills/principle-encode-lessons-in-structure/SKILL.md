---
name: principle-encode-lessons-in-structure
description: "Use when the same mistake, correction or review finding comes up a second time, and before you write a rule down for an agent or a person to remember. Enforce it in structure or with a check, at the strongest level that works."
disable-model-invocation: true
---

# Encode lessons in structure

A lesson that lives only in text works only when someone reads it. When a
mistake happens twice, make the next one impossible or loud, at the
strongest level that works:

1. **Structure**: make the wrong path impossible, or harder than the right
   one: a type or data shape that cannot hold the bad state, an API with no
   wrong call, a module boundary, an invariant the constructor holds, a
   generated list instead of a hand-kept one. The old mistake no longer
   compiles, imports or type-checks.
2. **A check or script**: a test, a lint whose message names the fix, a
   refusal in a script, a CI step. It fails every time, whether anyone reads
   it or not.
3. **An instruction rule**: a line in the project's instruction file, a
   role, or a worker brief.
4. **A note**, last: for a judgement call that no check can make.

- Prove structure on the past cases: write each case's old shape as a
  negative fixture that must fail (`@ts-expect-error`, mypy
  `warn_unused_ignores`, a test that the old import fails), so the fixture
  breaks loudly if the old shape becomes writable again.
- Prove a new check on a real past case: it fails on that case's commit or
  fixture, and passes on the fix.
- Record which enforcer each rule has. A rule that recurs despite its
  enforcer moves one level up. A structure that leaks gets a task that
  closes the leak.
- When the structural fix exists, drop the check or text rule it replaces.
  The text was the symptom.
- A lesson that needs judgement gets a prominent rule and one example of the
  failure.
