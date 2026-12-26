---
name: principle-attack-the-premise
description: "Use when a second fix fails the same check, test or review finding as the first, before you try a third. Name what every failed fix assumed and test that assumption, instead of fixing again."
disable-model-invocation: true
---

# Attack the premise

When two fixes fail the same check, suspect what both assumed, not the fixes.

- **Write the premise down**: the one sentence every failed fix took for
  granted. Read the two failures and what led to them. It is often in the
  task or the plan (the cause, the file, the interface), not in the code.
- **Test it before the next fix**: make one observation that would come out
  differently if the premise were false (a value read back, a run on the
  base, how the failures are spread rather than how large they are). Report
  `premise: held|false: <evidence>`.
- **A false premise means the plan is wrong.** Re-plan: change what done
  means, move the scope, or put a design step in front. Do not spend the
  third attempt on the old plan.
- If you cannot name it, say so: `unknown: what do failures A and B share?`
  is a premise you can test.

Do not start the next fix before the premise is written down.
