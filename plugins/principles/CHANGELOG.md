# Changelog

## 2.0.0

- **One skill, `principles`, in place of sixteen.** It is an index that says which principle fits which situation; each principle is a file that Claude reads when it needs it. The texts of the principles did not change. A session now holds two descriptions of this plugin instead of seventeen. Most of the loads that we counted came from an instruction that named the principle, not from its description.
- **What changes for a caller.** The Skill tool no longer loads `principles:why`. Load `principles:principles` and read the file it names. `/principles:why` is now `/principles why`. The names `principles:<name>` stay valid in instructions.
- `project-foundation` stays a skill of its own.
- Update agentic-team to 0.56.0 at the same time: 0.55 and older tell workers to load each principle with the Skill tool.
- The credits name five more principles that adapt rules from pstack.

## 1.4.0

- `project-foundation`: what a new repository gets before its first feature. A half-page design, layers that a check enforces, unit tests that cannot start a process, one command for every fast check, and CI that runs the same command. `assets/` holds a tested set for Python and for TypeScript, and `scripts/plant.py` plants 14 to 16 faults in a copy of the project and says whether each was refused for the right reason.

## 1.3.1

- `clean-code`: a test goes through the public interface of the module that owns the behaviour, at the lowest level that can show it. The entry point of the whole system is the right place only for a flow. Before, "the public interface" could be read as the outermost one, which puts every test at the top.

## 1.3.0

- `attack-the-premise`, `encode-lessons-in-structure` and `no-compat-layers` move here from agentic-team (where they were `principle-<name>`, read by path). Their wording is project-neutral and they are model-invocable; agentic-team keeps its own triggers (`premise-hint`, the lessons retro, `[compat] external_users`) and loads them by name.
- `clean-code`: what models still get wrong when they write code: comments that point into the work process (spec sections, decision ids, acceptance criteria, review rounds, also in test names), narrate history or steps, or divide the file with banners; errors hidden behind broad catches or default values; tests tied to internals or to the repository; rules buried in a boundary layer (keep it thin, test the rules as plain functions). Drawn from Robert C. Martin's *Clean Code* and *Clean Architecture*, narrowed after small trials showed the rest is already default behaviour.

## 1.2.0

- `one-way-door`: classify each change or decision as a two-way door (pass on today's evidence, with a one-line rollback) or a one-way door (prove it holds over time: rehearsal on a copy, blast radius, rollback plan, approval); try to make a one-way door two-way first. `decision-forks` and `long-term-right` cite it.

## 1.1.0

- `redesign-from-first-principles` (from pstack): when a requirement lands on an existing design, design as if it had been known from the start, carry it through every reference, and deliver it in steps.

## 1.0.0

First release. These skills moved out of agentic-team 0.41.0 so any session can use them:

- `prove-it-works`, `explain-the-number`, `long-term-right`, `foundational-thinking`, `make-operations-idempotent`, `exhaust-the-design-space` and `decision-forks` (agentic-team called them `principle-<name>`).
- `blast-radius`, `why` and `how`.

They are model-invocable, with descriptions that say when to apply each. The wording is project-neutral: nothing refers to the Manager, workers, `run.py` or decision cards.
