# Review checklist

Run every item. Report each failure in its group, quoting or pointing to the text, with what would close it. Where the document follows a project template, check the template's own checklist too.

## Blocks the review

The reviewers cannot judge the design until these are fixed.

- [ ] The problem statement names no solution.
- [ ] Every outcome has a measure, a baseline and a target.
- [ ] The quality goals are ranked.
- [ ] The summary and context name no class, table, queue, field, state or ID. A low-level fact that the high-level design depends on is stated once as a named constraint, with a pointer to where it is defined.
- [ ] Every design-shaping NFR is Committed, or marked Blocking. Every Blocking NFR is also an open question with an owner and a date.
- [ ] The fundamental options include doing nothing, or say why that is not possible.
- [ ] Every key decision names the alternative it rejected.
- [ ] The runtime view covers at least three failure modes, each with detection, recovery and user-visible impact.
- [ ] Migration and cutover are present, or greenfield is shown with evidence.
- [ ] Every compliance control the design cannot meet alone has an owner.
- [ ] Every review log entry has a response. Everyone asked appears in the log or in the declined list.
- [ ] After a revision, the body states only the current design. Search it for the terms the revision retired: outside the review record and the decisions table none remain, and no section tells the reader to reinterpret an older one.
- [ ] The reviewers and the implementers, agents included, can open the document and every source it cites.

## Weakens the design case

The design can be judged, but a reviewer will challenge these.

- [ ] Every trade-off names the losing goal and the compromise, and traces to a decision.
- [ ] Every key decision states the goal it serves, what becomes easier and harder, and a measurable revisit condition.
- [ ] The options comparison uses the ranked goals as its columns.
- [ ] Every design element traces to a requirement, goal, NFR or constraint. An element with none is flagged as proposed beyond the requirements, or removed.
- [ ] Requirements say what and why, never how. A requirement that names a technology is a design decision, and is argued as one.
- [ ] Every quality claim ("scalable", "fast", "secure", "resilient") has a number, a mechanism, or a pointer to where it is proven. Otherwise flag it.
- [ ] Sections follow the design's dependencies: requirements and goals, then decisions, then the elements that rely on them. Each section descends one level of detail, and no section sends the reader back up.
- [ ] Every element in a diagram has a responsibility entry. No element appears in a later section before the building block view introduces it.
- [ ] Every boundary-crossing arrow has a trust entry.
- [ ] The allowed dependency direction between modules is stated (no cycles; towards the parts that change least), and the Testing section names the check that fails when a new dependency breaks it.
- [ ] Every line between two processes in a diagram names its protocol and says what the arrow means: which part opens the exchange, and what is asked for or sent. A line labelled only "uses" or "calls" fails. The reply arrow of a sequence diagram needs neither.
- [ ] Every workload number and NFR names its source and its workload assumption.
- [ ] Assumptions are listed, each with who can confirm it.
- [ ] Every statement about the present (how the work is done today, who does which task, a count, a cause, a duration) has a source or is listed as an assumption. No listed assumption is stated as a fact elsewhere in the document.
- [ ] The goal ranking, the product stage, the users, who the system defends against and the expected changes each cite the owner's statement, or are listed as assumptions.
- [ ] Every earlier decision the design relies on still has its premise. One that a newer fact contradicts is listed for the owner to confirm or reopen.
- [ ] The decisions table, summary and glossary agree with the body: counts, statuses, scopes and names.
- [ ] A decision that contradicts an accepted ADR says so and supersedes it.
- [ ] Build detail is linked from a one-line summary, not inlined.
- [ ] Every ADR lists ranked criteria before its options, includes doing nothing where possible, and has a "Revisit when".
- [ ] Standards are named and linked, not explained.

## Polish

Hand to `writing-editor` when it is installed: structure, reader load, sourcing, sentences, and the tells of machine-drafted prose.
