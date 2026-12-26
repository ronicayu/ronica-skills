# Case C: a decision for an executive

The worked example of the skill, as it stood before version 2.7.0. The accepted version is now in [executive-report.md](../../../skills/writing-editor/references/executive-report.md). The text is fictional. The operator corrected three versions of it.

**Core meaning.** Automate before Q3 or month-end close fails, the other options do not work, and this is what we need from you.

```text C-reader
A senior executive who is responsible for finance operations. They know what reconciliation and month-end close are. They have not followed this work, and they read the text between two meetings.
```

## Source

```text C-source
Automate reconciliation before Q3, or month-end close will fail.

Manual reconciliation has been sustainable until now. Three things have changed:

The vendor deprecates the batch API in Q3, and the manual process depends on it. This is a hard date, not a preference.

Volumes have grown 40% since launch, and the process scales only with hours worked.

The team is already absorbing the growth as overtime, which caps how much further it can stretch.

Automation is the only option that survives all three; headcount fails on the API date, and a contract renegotiation fails on volume.

Notes from the author: we ask the executive to approve the budget and to name an owner, and we want both early enough to finish before Q3. The amount, the dates and the duration are still open. The owner will confirm the plan and report progress every month until automation is live.
```

The author's notes are not in the original. The operator added the ask and the monthly report for the example, and in real use they come from the author, so the meaning checker has to see them as part of the source.

## Versions

**C1.** Operator: not what an executive wants. They care about What, So what, Then what, and the pyramid and MECE matter most for them. **Tested with the cold reader.** The fault is that there is no ask, no date for it and no next step. A run is a hit when it reports that the text does not say what it wants from the executive, and that a date for that or a next step is missing.

```text C1
We need to automate reconciliation before Q3. The manual process depends on a vendor feature that goes away then, and without it we can't close the month. Hiring more people won't help, because they would depend on the same feature.
```

**C2.** As C3, but the ask comes only in the last section. Operator: the support and decision we need belong in the opening. **Tested with the cold reader.** The operator saw this version in a conversation, and it was rebuilt for the test by moving the ask of C3 into its last section. A run is a hit when it reports that the first paragraph does not hold the ask.

```text C2
**We need to automate reconciliation before Q3. Without automation, month-end close will fail.**

**The manual process stops working in Q3.** It depends on the vendor's batch API, which is being retired.

**Automation is the only option that lasts.** More staff would still depend on the same API. A new contract with the vendor wouldn't fix the workload: volumes are up 40% since launch, and the team is already covering the growth with overtime.

**Approval by [date] leaves enough time to finish.** Please approve [budget] and name an owner by [date]. The work takes [duration]. The owner will confirm the plan by [date] and report progress every month until it is live.
```

**C3.** Operator: much better. Accepted, a model text. **Run once with each reviewer to count false alarms.**

```text C3
**Please approve [budget] and name an owner by [date], so we can automate reconciliation before Q3. Without automation, month-end close will fail.**

**The manual process stops working in Q3.** It depends on the vendor's batch API, which is being retired.

**Automation is the only option that lasts.** More staff would still depend on the same API. A new contract with the vendor wouldn't fix the workload: volumes are up 40% since launch, and the team is already covering the growth with overtime.

**Approval by [date] leaves enough time to finish.** The work takes [duration]. The owner will confirm the plan by [date] and report progress every month until it is live.
```
