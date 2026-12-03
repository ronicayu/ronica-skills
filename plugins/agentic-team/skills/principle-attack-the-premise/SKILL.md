---
name: principle-attack-the-premise
description: "Apply when a task fails a second time on the same blocking category (two verify-failed verdicts sharing a category, or two ISSUES reports), before the next attempt or revision."
disable-model-invocation: true
---

# Attack the premise

When two fixes fail the same check, suspect what both assumed, not the fixes.

- **Write the premise down**: the one sentence every failed fix took for granted. Read the two failing rows and the reports before them. It is often in the brief (the cause, the file, the interface), not in the code.
- **Have it tested before the next fix**: one observation that would come out differently if the premise were false (a value read back, a run on the base, how the failures are distributed rather than how large they are). The worker makes it first and reports `premise: held|false: <evidence>`.
- **A false premise means the brief is wrong.** Re-plan: rewrite ACCEPTANCE, move SCOPE, or put a design stage in front. Do not spend the third attempt on the old brief.
- If you cannot name it, say so: `unknown: what do findings #a and #b share?` is a premise the worker can test.

Do not start the next fix before the premise is written down.
