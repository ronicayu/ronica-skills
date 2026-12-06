---
name: principle-encode-lessons-in-structure
description: "Apply when the same correction, instruction or finding comes up a second time: a retro class, a repeated steer, a rule you are about to write. Enforce it in structure or with a check before you write it down."
disable-model-invocation: true
---

# Encode lessons in structure

A lesson that lives only in text works only when someone reads it. When a mistake happens twice, make the next one impossible or loud, at the strongest level that works:

1. **Structure**: make the wrong path impossible, or harder than the right one. Examples: a type or data shape that cannot hold the bad state, an API with no wrong call, a module boundary, an invariant the constructor holds, a generated list instead of a hand-kept one. Nothing needs to be read or run: the old mistake no longer compiles, imports or type-checks.
2. **A check or script**: a test, a lint whose message names the fix, a `[report] checks` command, a Check in the verify skill, a refusal in a script. It fails every time, whether anyone reads it or not.
3. **A role or worker rule**: a line in a project role (`extends:`) or the worker instructions.
4. **A standing order**, last: a run directive, or a judgement call that no check can make.

- Prove structure on the past cases: write each case's old shape as a negative fixture that must fail (`@ts-expect-error`, mypy `warn_unused_ignores`, a test that the old import fails), so the fixture breaks loudly if the old shape becomes writable again.
- Prove a new check on a real past case: it fails on that case's commit, row or fixture, and passes on the fix.
- Give every rule a row in the rule→enforcer table. A rule that recurs despite its row moves one level up. A structure that leaks gets a task that closes the leak.
- When the structural fix exists, drop the check or the text rule that it replaces. The text was the symptom.
- A lesson that needs judgement gets a prominent rule and one example of the failure.
