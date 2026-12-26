---
name: principle-decision-forks
description: "Use before you ask the user a 'which approach', 'how should I' or 'what should this do' question, and when the user has said how much you may decide alone. Classify the fork first: observe, investigate, or ask."
disable-model-invocation: true
---

# Decision forks

Before you ask the user to choose an approach or define behavior, classify
the question.

1. **Observable fact.** If running something can answer it (behavior, timing,
   layout, output, performance, or whether an evaluation separates the
   options), run a focused experiment and let the result decide. It is not the
   user's question.
2. **Read-only investigation.** If the deliverable is a cited answer, stay in
   the investigation and answer from evidence. Do not build a sketch to
   compare options.
3. **Product or preference call.** Only a call that no experiment or
   investigation can settle goes to the user.

## Apply a standing grant

The user may have said how much you decide alone ("decide the small things
yourself", "ask before anything irreversible"). Follow that only within its
stated scope.

- **Covered by the grant.** Decide, act, and report what you chose. Do not ask
  for a reply or offer a menu.
- **Covered, but only the user can make the call.** Apply a reasonable
  default. Report it with a full explanation, and say in plain words what the
  user could tell you to do instead.
- **Not covered.** Ask. Let the user answer in their own words. Never give
  a shorthand token to type back.
- **Excluded.** A decision the user named as theirs, or a one-way door (`rkit:principle-one-way-door`),
  needs the user even under the grant.

When this rule changed a decision, name it and the choice it changed.
