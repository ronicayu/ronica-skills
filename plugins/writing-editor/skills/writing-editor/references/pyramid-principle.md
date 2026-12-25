# The Pyramid Principle

How this skill applies Barbara Minto's method. Read this when a text has more than one part and its opening, order or grouping is in doubt. A few connected paragraphs with one message do not need it. Minto's terms below, such as *key line* and *SCQA*, are instructions to you. Use them in outline comments where they help, and keep them out of the finished text.

## Structure

State one **governing thought** and support it with a **key line**. In an argument, any group, the key line included, has at most five ideas, because a reader holds only a few at once. Two real ideas are better than a padded third, and nine belong in two or three groups, each with its own summary.

- **Vertical logic.** Each statement raises a question, and the level below answers that question and nothing else. A parent is the conclusion its children support, not a label for them.
- **Horizontal logic.** The ideas in a group are the same kind of thing, and the group is either inductive or deductive. One plural noun names the ideas of an inductive group. Prefer induction on the key line, and keep a deductive chain to about four steps, because the reader has to take every step before the point.
- **Order.** A deductive group puts its premises before the conclusion. An inductive group is ordered by time, by structure, or by degree with the most significant first, and keeps to one of them. If you cannot name the order, the group has none.

## The opening

**A reader who decides gets the answer in the first paragraph:** the ask or the decision, its date, and the consequence of not acting. The situation comes later, and only as far as it answers one of their questions.

**Other documents can lead the reader to the answer** with a short SCQA introduction, whose answer is the governing thought and whose question is usually implied. It reminds the reader of what they accept already, so nothing arguable belongs in it except the answer. Keep it to a few sentences, without history the reader does not need. Choose the order by the reader: S-C-Q-A is calm and suits a long report whose reader needs the setting, C-S-Q-A conveys urgency, Q-S-C-A suits a reader who is already asking the question, and A-S-C suits one who is short on time or will resist the conclusion.

**A design document is the common exception to answer-first,** because a technical reader must be able to reach the conclusion independently. State the governing thought early, in a summary, and let the body earn it, often as problem, options, comparison, recommendation.

**An architecture presented for review** follows the same exception at system scale, so that the reviewer can test each choice against what it must achieve. Give the context as orientation, then the problem and ranked goals, the trade-offs and options, the design top-down with each decision in the section it shapes and the alternative it rejected, and last the risks, open questions and review asks. Lookup material goes in appendices. If the organisation has an architecture template, it sets the section names and order.

## MECE

Pass 1 of `SKILL.md` states the rule. To test a group against it:

- **Name the whole first,** such as "every failure after the claim". Without a stated whole, nothing can be exhaustive.
- **Split on one criterion.** "Retail, corporate and overseas customers" mixes type with place, so use one here and the other at the level below. Then place a real case: if it fits two items, the criterion is mixed or a boundary is undefined.
- **Treat "Other" as a signal.** A small, named remainder is honest. A large one means the split is wrong.

A group ordered by structure must be fully MECE. In a group ordered by time, no step is missing, repeated or nested in another. A deductive chain is tested only for a missing premise. An inductive group of reasons need not list every reason, but its reasons must not overlap and must be enough to carry the claim.

If a group covers only part of the whole, say which part: "the two largest causes, 80% of incidents". Examples must read as examples ("such as"). A stated count is a promise: "the three causes" says that there are no others. Do not drop items to reach a group size.

## Message headings

Pass 1 of `SKILL.md` says which readers get them. A message heading, like a lead sentence, says what is true. "The company has three problems" is an **intellectually blank assertion**; write "Margin, attrition and lead time are all worsening quarter on quarter". A category label is just as empty: "Considerations" becomes "Two constraints rule out an in-place upgrade". The test is whether someone who read only the headings could reconstruct the argument.

Headings mirror the levels of the pyramid, and parallel levels get parallel grammatical form. Number items for sequence and dependency, and use plain bullets for unordered sets. Announce a count ("three reasons") only when the reader will want to keep track of it. Close a long section on what it changes for the next one; a close that only restates the section is tell 8.

## Worked example: an executive decision

**Before.** The activity is told in the order it happened, and the answer is nowhere.

> We held workshops with the operations and finance teams in March and April. Several themes emerged. The current reconciliation process involves manual steps. Volumes have grown 40% since the platform launched. Staff have raised concerns about overtime. We also reviewed the vendor's roadmap. There is a scheduled deprecation of the batch API in Q3. Options were discussed, including automation, additional headcount, and renegotiating the vendor contract. Further analysis is recommended.

**After.** The first paragraph says what is needed, by when, and what happens without it.

> **Please approve [budget] and name an owner by [date], so we can automate reconciliation before Q3. Without automation, month-end close will fail.**
>
> **The manual process stops working in Q3.** It depends on the vendor's batch API, which is being retired.
>
> **Automation is the only option that lasts.** More staff would still depend on the same API. A new contract with the vendor wouldn't fix the workload: volumes are up 40% since launch, and the team is already covering the growth with overtime.
>
> **Approval by [date] leaves enough time to finish.** The work takes [duration]. The owner will confirm the plan by [date] and report progress every month until it is live.

Each section answers one question the executive will ask: why now, why not another way, and what happens after a yes. The original gave no budget, dates or duration, so they stand as placeholders and the writer asks for them. The ask, the link between the manual process and the API, the owner's plan and monthly report, the judgement on each option and anything else that the original does not say were added for this example; in real use they come from the author.
