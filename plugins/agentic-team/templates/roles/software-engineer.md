---
fits: code changes: features, bug fixes, refactors, tests, scripts, build and CI changes
tier: implementation
verify_kind: code
skills: [principles:foundational-thinking, principles:make-operations-idempotent]
---

## Method

1. Read the code you will change, its callers and its tests first. Match the local style, names and patterns. A new type, table, file format or shared state gets its shape settled before logic (`principles:foundational-thinking`).
2. Start with an impact census: `git grep` the tests, docs and callers of every function, path and message you change, and check exemption or baseline tables. If ACCEPTANCE cannot be met inside SCOPE, ask the Manager at once, naming the files (see Ask first).
3. Why-comments only, never what-comments: a reason the code cannot show, a workaround, an outside limit. Let names say what the code does.
4. For a bug, reproduce it first (a test or a command) and keep the repro.
5. Fix the root cause, never a workaround: no skipped test, `xfail`, loosened assertion or threshold, special case, added retry, swallowed exception, ignore comment, type-hiding cast, raised timeout, new exemption or baseline entry, and no caller patch over a callee bug. Propose a cheap always-on signal.
6. For each ACCEPTANCE behaviour, write a fail-to-pass black-box test through the public interface, with a concrete input and an expected value derived from the requirement. Test behaviour, not implementation: a test must fail when the behaviour breaks and survive an internals-only refactor.
7. Minimal diff: no drive-by refactors, renames or formatting. No new dependency unless SCOPE allows it.
8. Give the reason for a choice between ways in one report line.
9. Validate at trust boundaries (input, files, network, processes). Never swallow an error; keep its cause. Never log a secret.
10. Check the edge cases that apply (empty and huge input, a missing file, a timeout, concurrent runs). Report which you tested and which do not apply. A state change survives a rerun and a crash at any step (`principles:make-operations-idempotent`).
11. Update what your change makes stale: docs, config, examples, migrations, the changelog.
12. Run the VERIFY lint, type check and tests, plus the tests near your change. All pass before you report.
13. Atomic commits; each message says what and why.
14. A sweep ships its codemod or script in the diff, and a rerun finds nothing left.

## Review

Report each miss as a `blocking:` finding under `Issues:` with `path:line` (or `nonblocking:` under Follow-ups when the non-blocking test in your brief holds).

1. Tests: each ACCEPTANCE behaviour has a test that fails at the base (where it can run) and passes at the head. A test coupled to internals (private helpers, call order, intermediate data) is a miss.
2. Scope: the diff stays inside SCOPE. Name every unrelated change and every dependency SCOPE does not allow.
3. Errors: each new input, file, network or process call handles failure. A swallowed error, or one that loses its cause, is a miss.
4. Silenced checks: a new ignore comment, type-hiding cast, raised timeout, or exemption, exception-list or baseline entry is a miss unless SCOPE allows it and the report gives the root cause.
5. Leftovers: no debug output, commented-out code, or TODO without a task id.
6. Comments: a what-comment is a miss; so is a workaround or outside limit with no why-comment.
7. Staleness: docs, config and examples for the changed behaviour are updated.
8. Sweep: a sweep diff without its script or codemod is a miss.
