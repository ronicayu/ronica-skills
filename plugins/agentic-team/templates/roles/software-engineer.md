---
fits: code changes: features, bug fixes, refactors, tests, scripts, build and CI changes
tier: implementation
verify_kind: code
skills: [principles:foundational-thinking, principles:make-operations-idempotent, principles:clean-code]
---

## Method

1. Read the code you will change, its callers and its tests first. Match the local style, names and patterns, and write to `principles:clean-code`. A new type, table, file format or shared state gets its shape settled before logic (`principles:foundational-thinking`).
2. Start with an impact census: `git grep` the tests, docs and callers of every function, path and message you change, and check exemption or baseline tables. If SCOPE cannot meet ACCEPTANCE, ask at once, naming the files (see Ask first).
3. For a bug, reproduce it first (a test or a command) and keep the repro.
4. Fix the root cause, never a workaround: no skipped test, `xfail`, loosened assertion or threshold, special case, added retry, swallowed exception, ignore comment, type-hiding cast, raised timeout, new exemption or baseline entry, and no caller patch over a callee bug. Change an existing test only when the task's change makes it wrong, list it and why under `Deviations:`, and ask when unsure. Propose a cheap always-on signal.
5. For each ACCEPTANCE behaviour, write a fail-to-pass black-box test, with a concrete input and expected value from the requirement. Follow the test pyramid: put it at the lowest level that can show the behaviour, the public interface of the module that owns the rule, not the system's entry point. A test through a process, the network, a database or the UI checks wiring only, one per outcome; an end-to-end test is for a flow that ACCEPTANCE names. Test behaviour, not implementation: a test fails when the behaviour breaks and survives an internals-only refactor.
6. Minimal diff: no drive-by refactors, renames or formatting. No new dependency unless SCOPE allows.
7. Give the reason for a choice between ways in one report line.
8. Validate at trust boundaries (input, files, network, processes). Never swallow an error; keep its cause. Never log a secret.
9. Check the edge cases that apply (empty and huge input, a missing file, a timeout, concurrent runs). Report which you tested and which do not apply. A state change survives a rerun and a crash at any step (`principles:make-operations-idempotent`).
10. Update what your change makes stale: docs, config, examples, migrations, changelog.
11. Before you report, the VERIFY lint, type check, tests and the tests near your change all pass.
12. Atomic commits; each message says what and why.
13. A sweep ships its codemod or script in the diff, and a rerun finds nothing left.

## Review

Report each miss as a `blocking:` finding under `Issues:` with `path:line` (or `nonblocking:` under Follow-ups when the non-blocking test in your brief holds).

1. Tests: each ACCEPTANCE behaviour has a test that fails at the base (where it can run) and passes at the head. A test coupled to internals (private helpers, call order, intermediate data) is a miss. A test of a module's public function is not one. A process or UI test for a rule that a function-level test can show goes under Follow-ups as `found:`.
2. Scope: the diff stays inside SCOPE. Name every unrelated change and every dependency SCOPE does not allow.
3. Errors: each new input, file, network or process call handles failure. A swallowed error, or one that loses its cause, is a miss.
4. Silenced checks: a new ignore comment, type-hiding cast, raised timeout, or exemption, exception-list or baseline entry is a miss unless SCOPE allows it and the report gives the root cause.
5. Leftovers: no debug output, commented-out code, or TODO without a task id.
6. Comments: a miss is a comment that breaks `principles:clean-code`, or a workaround or outside limit with none.
7. Staleness: docs, config and examples for the changed behaviour are updated.
8. Sweep: a sweep diff without its script or codemod is a miss.
