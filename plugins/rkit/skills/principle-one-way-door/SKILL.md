---
name: principle-one-way-door
description: "Use before you make, approve or verify a change or decision: classify it as a two-way door (cheap to undo) or a one-way door (expensive or impossible to undo). A two-way door passes on today's evidence with a rollback line; a one-way door needs proof that it holds over time."
disable-model-invocation: true
---

# One-way and two-way doors

Classify the change before you start. Proof scales with how hard it is to undo.

## Classify

**One-way door**: undoing it is expensive or impossible, or harm reaches
someone outside before you could undo it.

- Deleting or rewriting data; a schema change that drops, narrows or
  repurposes a field.
- A published interface: a public API, a file or wire format others read, a
  released package version.
- Anything sent outside: messages, emails, payments, posts, requests to other
  parties.
- Secrets, credentials and permissions; force-pushing or rewriting a shared
  branch's history.

**Two-way door**: you can undo it cheaply (revert the commit, flip the flag,
rerun the job) and nobody outside is hurt meanwhile. Ordinary code merged
behind tests is a two-way door.

When unsure, it is a one-way door.

## Make it two-way first

Before you walk through a one-way door, look for a way to make it two-way:
expand then contract (add the new field, move readers, drop the old one
later), keep the old data until the new path is proven, put it behind a flag,
or run it dry first.

## Then

- **Two-way door.** Decide fast and pass on today's evidence. Write the
  rollback in one line. Long-term doubts become follow-ups, not blockers.
  Correctness never relaxes: it must work today.
- **One-way door.** Prove it holds over time, not only today:
  - a rehearsal on a copy (the migration against a snapshot, the send to a
    test address);
  - the one fact it is safe because of, proven by running real code
    (`rkit:blast-radius`);
  - the rollback plan, or `no rollback` with what would be lost;
  - the decision-maker's approval when it is outside what you may decide
    alone (`rkit:principle-decision-forks`).

State the class where the work is recorded: `Door: one-way: <why>` or
`Door: two-way: <rollback>`.
