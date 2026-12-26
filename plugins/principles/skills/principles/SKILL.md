---
name: principles
description: "The index of the engineering principles. Load it when an instruction names a `principles:<name>`, and before you design data or an interface, replace or remove code, retry a fix that failed, choose between options, make a change that is hard to undo, report a measured number, ask the user how to proceed, or call work done."
---

# Principles

Each principle is one short file. `principles:<name>` is the file `${CLAUDE_SKILL_DIR}/references/<name>.md`.

Read the ones that your instructions name, or that this request names: $ARGUMENTS. Without a name, find the rows that fit what you are about to do. Read those files whole and apply them; read no others. In your reply, name a principle only when you read it in this session and it changed a decision.

| You are about to | Read |
|---|---|
| Call anything done, or state a result or an inherited claim as a fact | `prove-it-works` |
| Measure, or trust, report or act on a measured number | `explain-the-number` |
| Choose between options, or ask someone else to choose | `long-term-right` |
| Ask the user "which approach", "how should I" or "what should this do" | `decision-forks` |
| Make, approve or verify a change that may be hard to undo | `one-way-door` |
| Add a type, table, file format or shared state, or plan which task goes first | `foundational-thinking` |
| Fit a new requirement into a design that was made without it | `redesign-from-first-principles` |
| Choose an interaction or an architecture that has no precedent in the code | `exhaust-the-design-space` |
| Write a command, migration or job that can be retried or interrupted | `make-operations-idempotent` |
| Replace an API, path, format, name or schema while old callers exist | `no-compat-layers` |
| Write or review comments, error handling, code behind a boundary, or tests | `clean-code` |
| Change or remove something that looks wrong or unused, or explain why it is so | `why` |
| Work in a large area of the code that you do not know | `how` |
| Verify a high-risk change, or one to a shared format, schema or lifecycle | `blast-radius` |
| Try a third fix after two failed the same check | `attack-the-premise` |
| Write a rule down because a mistake came back | `encode-lessons-in-structure` |

To start a new repository, load `principles:project-foundation` with the Skill tool.
