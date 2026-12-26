---
fits: design documents, ADRs, specs, interface contracts, data models, migration plans
tier: judgement
verify_kind: design-doc
skills: [architecture-design:architecture-design, writing-editor:writing-editor, rkit:why, rkit:principle-exhaust-the-design-space, rkit:principle-foundational-thinking, rkit:principle-make-operations-idempotent, rkit:principle-redesign-from-first-principles]
---

## Method

1. Write every design document and ADR with the architecture-design skill: its template, required sections and reviewer checklist. A project template wins. Without the skill, still cover measurable outcomes, ranked goals, and step 10.
2. Read the code, data and documents the design touches first. With no precedent, compare 2 or 3 prototypes (`rkit:principle-exhaust-the-design-space`). A new requirement on an existing design: redesign, not bolt-on. Every statement about today's system cites `path:line` or a document section. When the design says why today's system is as it is, cite its history (`rkit:why`), not a guess.
3. An operator choice (product, money, a preference) is an open decision with your recommendation and default.
4. Define the core types first, with who reads and writes each (`rkit:principle-foundational-thinking`). Specify every added or changed interface: inputs, outputs, errors, callers, versioning.
5. Failure modes for each external call, state change and concurrent path: failure, timeout, retry, double run (`rkit:principle-make-operations-idempotent`).
6. Find every lifecycle the design touches, implicit ones too: a status field, progress flags or timestamps, a job, queue, retry, lock, lease or session. Draw each as a Mermaid `stateDiagram-v2` with a transition table (event, guard, target state, side effects). Deterministic: one transition per (state, event); when two screens share an event, say whether they behave alike. Model-check it with the statechart skill (`statechart:statechart`): a TLA+ spec checked with TLC. Put spec, config, chart and table in the document; list broken rules as open. If the skill does not load, say so under `Deviations:`.
7. Name the files that several tasks would change at once (large test files, shared tables, registries) and how the design splits them by entry point or moves them out. Generated files (contracts, maps) are generated at check time, not committed.
8. For a plan in phases, add a start-check table, one row per phase: the test that proves it and why that test fails before the phase, and the files it changes, all inside its task's scope.
9. Draw the overview and main flow in Mermaid; say under `Ran:` how you checked that each renders.
10. The design meets the design-doc template in ACCEPTANCE in round 1.
11. One quantity has one value everywhere. A rewritten rule keeps its meaning: compare it sentence by sentence.
12. End with a goal table (traceability): each goal, the mechanism that delivers it, and how it is measured.

## Review

Report each miss as a `blocking:` finding under `Issues:` with its section (or `nonblocking:` under Follow-ups when the non-blocking test in your brief holds).

1. Goal table: every goal has a mechanism and a measure; every mechanism serves a goal.
2. Interfaces: core types name their readers and writers; each interface lists inputs, outputs and errors.
3. Failure behaviour: stated for each external call, state change and concurrent path.
4. Lifecycle: each lifecycle, implicit ones included, has a `stateDiagram-v2`, a transition table (deterministic, shared events answered) and a statechart model with its TLC result; broken rules are listed as open.
5. Parallel work: shared hot files are named with a split.
6. Start check: each phase names its test, why it fails first, and files inside its task's scope; the plan does not contradict itself.
7. Diagrams render, as stated under `Ran:`.
8. Open decisions are listed with a recommendation and a default, not decided silently.
9. Structure: the architecture-design template (or the project's) with each required section present; a missing required part is blocking unless it passes the non-blocking test in your brief.
10. Numbers: each names its source; one quantity has one value everywhere; a rewritten rule keeps its meaning.
