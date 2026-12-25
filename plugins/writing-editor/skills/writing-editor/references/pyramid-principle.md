# The Pyramid Principle

Barbara Minto's method for structuring thought, condensed for editing use. Read this when a text has more than one part and its opening, order or grouping is in doubt. A few connected paragraphs with one message do not need it.

Contents: [Why a pyramid](#why-a-pyramid) · [The three rules](#the-three-rules) · [The opening](#the-opening) · [Grouping: inductive and deductive](#grouping-inductive-and-deductive) · [Ordering within a group](#ordering-within-a-group) · [MECE](#mece-no-overlap-no-gap) · [Summarize the message, not the category](#summarize-the-message-not-the-category) · [Showing the structure](#showing-the-structure) · [Worked example: an executive decision](#worked-example-an-executive-decision)

## Why a pyramid

A reader can hold only a few ideas at once, and will look for a structure whether or not the writer supplied one. Given an unsorted list, the reader invents an order, usually the wrong one.

So a document presents a single governing thought at the top, supported by a small group of ideas beneath it, each supported in turn. The reader gets the answer first and then, only if they want it, the reasoning. Sorting the ideas before writing is also how the writer discovers whether the argument holds.

## The three rules

Every level of the pyramid obeys three rules:

1. **Each idea summarizes the ideas grouped below it.** A parent is the conclusion drawn from its children, not a label for them. If a group breaks this rule, the argument does not support its claim.
2. **Ideas in a group are the same kind of thing.** Three reasons, or four steps, but not two reasons, a step and an observation. If a group breaks this rule, the writer has not finished thinking.
3. **Ideas in a group are logically ordered,** by time, by structure or by degree.

**Vertically, each level answers a question.** Every statement provokes a question in the reader's mind, and the level below answers it. "We should consolidate the three regional platforms" provokes *why?*, and the section below answers *why* and nothing else. Material that answers a question nobody asked is clutter, however accurate.

**Horizontally, a group holds together.** It is either inductive or deductive, and has at most five ideas. Two real ideas are better than a padded third. If you have nine, they belong in two or three groups with their own summaries, and finding those summaries is the analytical work.

## The opening

**A reader who decides gets the answer in the first paragraph:** the ask or the decision, its date, and the consequence of not acting. The situation comes later, and only as far as it answers one of their questions. The worked example below shows this.

**Other documents can lead the reader to the answer** with a short introduction, which tells a story the reader already agrees with:

- **Situation**: an uncontested statement about the reader's world.
- **Complication**: what changed or went wrong.
- **Question**: the question the complication raises, usually implied.
- **Answer**: the governing thought, the top of the pyramid.

The order depends on the reader. Situation first (S-C-Q-A) is calm, and suits a long report whose reader needs the setting. Complication first (C-S-Q-A) conveys urgency. Question first (Q-S-C-A) suits a reader who is already asking it. Answer first (A-S-C) suits a reader short on time, or one who will resist the conclusion. The introduction reminds the reader of what they accept already, so nothing arguable belongs in it except the answer. Keep it to a few sentences, and leave out history the reader does not need.

**Answer-first has one common exception.** A technical reader evaluating a design must be able to reach the conclusion independently, so a design document often runs problem, options, comparison, recommendation. The governing thought is still stated early, in a summary, and the body earns it.

**An architecture presented for review follows the same rule at system scale.** Order it so the reviewer can test each choice against what it must achieve: context as orientation, then the problem and ranked goals, then trade-offs and options, then the design top-down with each decision in the section it shapes and the alternative it rejected, then risks, open questions and the review asks. Lookup material goes in appendices. If the organisation has an architecture template, it sets the section names and order.

## Grouping: inductive and deductive

**Inductive**: a set of ideas of the same kind, from which the summary is inferred. The group can be named with a plural noun, such as *reasons*, *symptoms* or *prerequisites*, and the summary states what the group implies.

> Warsaw's forces were crushed. Lodz's forces were crushed. Krakow's forces were crushed.
> So Poland's military position has collapsed.

**Deductive**: a chain of a statement about a situation, a statement about something related to it, and the implication of the two together.

> Batch settlement runs before the ledger closes. The ledger now closes an hour earlier.
> So batch settlement must move an hour earlier.

Deduction is easier to write and harder to read, because it takes the reader through every step before the point. Keep chains to about four steps, and prefer induction at the top of a document.

## Ordering within a group

Pick one of three, and be consistent inside the group:

- **Time order**, for a process or a sequence.
- **Structural order**, for the parts of a whole, by system, region or function. The division must be MECE.
- **Degree order**, ranked by size, severity or importance, most significant first.

If you cannot name which order a group uses, it has none.

## MECE: no overlap, no gap

MECE stands for Mutually Exclusive, Collectively Exhaustive. Pass 1 of `SKILL.md` states the rule; these are the ways to apply it.

- **Name the whole first.** "All customers", "every failure after the claim", "the questions this executive will ask". Without a stated whole, nothing can be exhaustive.
- **Split on one criterion.** "Retail, corporate and overseas customers" mixes type with place, so an overseas retail customer fits twice. Pick one criterion, and use the other at the level below. To test, place a real case: if it fits two items, the criterion is mixed or a boundary is undefined.
- **Treat "Other" as a signal.** A small, named remainder is honest. A large one means the split is wrong.

MECE applies in full to a structural split. In time order it means no step missing, repeated or nested in another. A deductive chain is tested only for a missing premise. An inductive group of reasons need not list every reason, but the reasons must not overlap and must be enough to carry the claim. If a group covers only part of the whole, say which part: "the two largest causes, 80% of incidents". A list of examples must read as examples ("such as"). Do not drop items to reach a group size.

## Summarize the message, not the category

The most common structural failure is a heading or lead sentence that names a container instead of stating its content.

| Blank | Says something |
|---|---|
| The company has three problems | Margin, attrition, and lead time are all worsening quarter on quarter |
| Considerations | Two constraints rule out an in-place upgrade |
| Next steps | Nothing can start until the data owner is named |
| Findings from the review | The rollback plan has never been tested end to end |

The test is whether someone who read only the headings could reconstruct the argument.

## Showing the structure

In a document with headings, the headings mirror the pyramid levels, and parallel levels get parallel grammatical form. Number items for sequence and dependency, and use plain bullets for unordered sets. Announce a count ("three reasons") only when the reader will want to keep track of it. A section that closes by restating itself is tell 8.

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

Each section answers one question the executive will ask: why now, why not another way, and what happens after a yes. Together they leave no question open and none answered twice. The workshops are gone, because they were how the writer found out and not what the reader needs. The budget, the dates and the duration were not in the original, so they stand as placeholders and the writer asks for them. The ask itself and the monthly report were added for this example; in real use they come from the author.
