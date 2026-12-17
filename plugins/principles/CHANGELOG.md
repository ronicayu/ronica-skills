# Changelog

## 1.3.0

- `clean-code`: rules for writing and reviewing code (names, functions, comments, errors, boundaries including the humble object, objects and data, classes, tests, simple design), restated from Robert C. Martin's *Clean Code* and *Clean Architecture*. It drops two of the book's rules: very small functions and passing state through fields to cut arguments. Its cleanups apply only inside the lines being changed; a minimal-diff rule wins.

## 1.2.0

- `one-way-door`: classify each change or decision as a two-way door (pass on today's evidence, with a one-line rollback) or a one-way door (prove it holds over time: rehearsal on a copy, blast radius, rollback plan, approval); try to make a one-way door two-way first. `decision-forks` and `long-term-right` cite it.

## 1.1.0

- `redesign-from-first-principles` (from pstack): when a requirement lands on an existing design, design as if it had been known from the start, carry it through every reference, and deliver it in steps.

## 1.0.0

First release. These skills moved out of agentic-team 0.41.0 so any session can use them:

- `prove-it-works`, `explain-the-number`, `long-term-right`, `foundational-thinking`, `make-operations-idempotent`, `exhaust-the-design-space` and `decision-forks` (agentic-team called them `principle-<name>`).
- `blast-radius`, `why` and `how`.

They are model-invocable, with descriptions that say when to apply each. The wording is project-neutral: nothing refers to the Manager, workers, `run.py` or decision cards.
