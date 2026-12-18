# Design critique

Whether the design is right, not whether the document is complete. Run the steps in order. Each step produces an output the reader can check. Think inside each step; do not turn it into a list of boxes ticked.

Security is out of scope here. It has its own review. One question stays in: whether the design says who it defends against (step 0).

## Rules for every step

- **Depth follows risk.** The top-ranked goals, the irreversible decisions and the paths that touch money, data loss or users get a full trace. A low-ranked goal gets a line.
- **Every finding names the scenario that breaks the design**: the input, the load, the failure or the sequence of events, and what goes wrong.
- **Mark each finding verified or suspected.** Verified: shown by arithmetic on the document's own numbers, or by a path traced through the document's own mechanisms. Suspected: plausible, but needs evidence; say which evidence would settle it. A fact from outside the document (a product's limit, a transport's guarantee) makes a finding suspected until the document or a source confirms it.
- **Rate the consequence.** **Design fails**: a goal or NFR is not met, or two parts contradict. **Risky**: the design depends on something fragile, or a failure is unhandled. Completeness gaps belong to the review checklist, not here. If the document is silent on a step 3 or 4 question for a main flow, the finding is risky and suspected, and the evidence needed is the answer. Report too few failure modes once, under the checklist.
- **Adapt to the document.** If it ranks no goals, trace the outcomes and NFRs it does state, and report the missing ranking under the checklist. For an ADR, run steps 0, 2 and 5 against its criteria, skip the rest, and say so.
- **Challenges are the reviewer's.** You may raise a risk, an alternative or a simpler design, labelled as your challenge. Never write it into the document as fact, and never invent figures: where a number is missing, the finding is that it is missing.

## Step 0: Is it solving the right problem?

Compare the problem statement with the request and the sources: the requirements, the brief, the owner's own words. Then check that the outcomes trace to that problem, and that the design serves the outcomes.

**Wrong** needs a contradiction with a source. A cause or a smaller scope you suspect, but the sources do not name, is a challenge for the report, not a stop. The problem is wrong when any of these holds:

- The design solves a different problem from the one the sources state.
- It treats a symptom, and the sources point to a cause it leaves alone.
- The scope is wrong: smaller than the problem needs.
- No problem is stated, and none can be recovered from the sources.
- The design serves none of the outcomes.

**If the problem is wrong, stop.** Report what you found, with the evidence on both sides, and ask the user to confirm the problem. Run no later step.

**If the problem is unclear but plausible** (no source contradicts it, but none states it), state the problem you assume at the top of the report, ask the user to confirm it, and continue.

**If it holds**, say so in one line and continue.

**Then check the inputs the design is sized to.** Five inputs decide how heavy a design gets: the ranking of the quality goals; the product stage (live or not, and what must stay compatible); who uses it and through which entry points; who it must defend against; and the changes it expects, with how likely each is. For each, find the owner's own statement in the sources or in the architecture inputs page. An input that only the author states is an assumption. When the document is the only source, an input counts as the owner's only where the document attributes it: a quoted statement, a dated decision or a linked record. Report it at the top of the report, with the question for the owner, and mark every mechanism that rests on it **suspected over-design**: migration and compatibility work for a product that may not be live, isolation for tenants that may not exist, defences against an attacker nobody named, boundaries for a change nobody expects. This is not the security review. It asks only whether the design is sized to the owner's situation or to the author's guess. Do not trace such a mechanism through the later steps: one line each is enough until the owner answers. Its goal keeps its row in the step 1 table, with the verdict "can't tell: the input is unconfirmed", and steps 2 to 6 skip it. When most of the design's weight rests on inputs nobody confirmed, say so in the first lines of the report, with the questions, and keep the later steps to what holds whatever the answers are.

## Step 1: Trace each goal to its mechanism

One row per ranked goal and per Committed or Blocking NFR:

| Goal or NFR | Target or measuring NFR | Mechanism that delivers it | Scenario walked | Verdict |
| --- | --- | --- | --- | --- |

- **Mechanism**: the specific parts of the design that deliver the goal, not the goal restated.
- **Scenario**: the stated peak workload, plus one realistic failure. Walk it through the mechanism step by step.
- **Verdict**: **holds** only when shown by arithmetic or a traced path, as for a verified finding; **fails** (and the scenario); otherwise **can't tell** (and the missing evidence).
- **Check the arithmetic** wherever the document gives numbers: capacity against peak load; the latency budget summed along the path; quotas and rate limits against throughput; cache lifetimes and polling intervals against freshness or stop-time targets; batch size times per-item time against deadlines; storage growth against retention; cost at the stated volume.

A goal with no mechanism fails. A mechanism that delivers no goal is a completeness finding (checklist: every element traces).

## Step 2: Look for contradictions

Read across sections for claims that cannot all be true:

- A constraint that a decision quietly breaks.
- A guarantee that holds for one option or mode but is stated for all.
- Two sections that describe the same flow, owner or limit differently.
- An assumption that, if false, breaks a goal: name the goal and what fails.

Each finding cites both places.

## Step 3: Check the structure

- **Responsibilities are MECE.** Each requirement, and each step of a main flow, has exactly one accountable part. Several parts taking part in a flow is not overlap. Two parts accountable for the same thing overlap; a requirement with no accountable part is a gap.
- **Ownership.** Each piece of data has one writer. Shared tables, or two parts writing the same record, are findings.
- **Coupling.** Find synchronous call chains and cycles between parts. A chain of synchronous calls multiplies latency and failure; a cycle makes independent deployment impossible.
- **Dependency direction.** Inside one deployable too, module dependencies run one way, with no cycles, towards the parts that change least: the rules depend on nothing outside them, and the adapters for databases, networks and UIs depend on the rules. A cycle, or a rule that imports an adapter, is a finding. So is a stated direction that no check enforces: the design names the check (an import-linter contract, an architecture test) that fails in CI when a new dependency breaks it.
- **Invariants and transactions.** For each business rule that must always hold, find where it is enforced. A rule that spans two transaction boundaries needs a saga, a reservation or a reconciliation, and the design must say which.
- **Consistency.** Each read that drives a decision (send, charge, delete, approve) must see data fresh enough for that decision. Eventual consistency is fine for a report and wrong for a guard.
- **Blast radius.** For each shared component (database, queue, cache, identity provider, platform service), say what stops when it stops.

## Step 4: Check failure behaviour

For each main flow, and for each dependency it calls:

- **Slow, down, at quota.** What happens in each case, how it is detected, and what the user sees.
- **Retries.** Bounded, with backoff and jitter? Can retries from many callers make an outage worse?
- **Idempotency.** Can every retried operation run twice safely? Where is the key, and how long is it kept?
- **Ordering and duplicates.** Does anything assume ordered or exactly-once delivery that the transport does not give?
- **Poison messages.** Does one bad message block a queue, and where does it go?
- **Backpressure.** When input outruns processing, what queues, what is shed, and what is the limit?
- **Recovery.** Can backup, replay or failover meet the stated RPO and RTO? What is lost at the RPO?
- **Cutover.** After the new system has written data, can rollback keep it, and does the dual-run comparison catch drift before decommission?

## Step 5: Check the decisions

- **Under the ranking, is the chosen option best?** Re-run the comparison with the stated goal order. A choice that only wins under a different order is a finding.
- **Were the options real and complete?** Each is a distinct shape. Two variants of one shape, or a strawman, mean the real choice was not made in the document. A realistic shape left out, including a simpler design that meets the top goals, is your challenge. The catalogue in `patterns/` lists shapes to check against: read the file for the question the decision answers, and compare the chosen shape's "Fits when" and "Goes wrong when" lines with the document's inputs.
- **What is hard to reverse?** Data models, public contracts, vendor commitments and identity schemes. Each needs stronger evidence than a reversible choice.

## Step 6: Can this team deliver and run it?

Compare the design with the team's stated size, skills and timeline, and with who will run it. Count the moving parts to build, operate and be on call for. A design that only a larger or more experienced team could run is risky, whatever its other merits. If the team is not stated, the output is can't tell, and the evidence needed is the team.

**Walk the plan to the first usable state.** Name the first state in which a user can complete the main flow, and list what must be finished before it. Each of these is a finding:

- Work that the stated stage does not need: migration, compatibility or transition steps for a product that is not live.
- Two plans for the same work, in this document and a related one, with no single order between them.
- A plan written before a decision changed the entry points or the scope, and not re-cut since.

## The report

1. **Step 0 verdict**, in one line, or the stop and the question. Then one line that says whether the document can go to its review as it is, with the two or three findings that decide that.
2. **The goal trace table.**
3. **Substance findings**, grouped by step, design fails before risky, each with its scenario, verified or suspected, and the fix or the evidence needed. A step with no finding gets one line naming what was walked.
4. **Completeness findings** from the review checklist.
5. **Polish**, handed to `writing-editor`.
6. **What to do next**: the fixes in the order to make them, five at most, and the questions to take to the owner. Say who acts on each: the author, or the owner.
