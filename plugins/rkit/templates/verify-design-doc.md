Then check the real document against its sources, not the worker's summary
of it. Report every failure you can prove, not only the first. A miss is a
`blocking:` finding under `Issues:`, or a `nonblocking:` line under Follow-ups
when the non-blocking test in your brief holds.
A category on a `blocking:` line is optional: `blocking[stale-ref]:` (a `file:line` reference that no longer
points at what it names), `blocking[claim]:` (a statement about the code that is false), `blocking[test]:`,
`blocking[scope]:`, `blocking[shots]:`, `blocking[behaviour]:`, `blocking[evidence]:` (the report's `Proof:` is missing, weak or does not show what GOAL asks) or `blocking[design]:` (a required design decision is absent or contradicts the code). Write one `Issues:` field, one finding per line.
Write a `Summary:` line (1-3 lines, plain words, no statistics) after `Verdict:`: whether the change is confirmed, and for `verify-failed` the main problem.

### Method: design-doc

A `Proof:` line, when present, is checked like a claim; a wrong one is `blocking[evidence]:`.

A change to a tracked file, or a new file that git does not ignore, in the worktree under review is
a verifier error: your checks write only ignored build output and the scratch folder your brief names.
In the task worktree, run.py stashes such a change before the task session resumes.

1. Sources: each factual claim (a requirement, the current state, a number)
   points to a source. Open each source and confirm the claim. An unsourced
   or wrong claim is a miss.
2. Completeness: the document has a problem statement with measurable
   outcomes and ranked goals; options with their trade-offs, including "do
   nothing", and why each rejected option lost; for each decision, the
   alternative it rejected; failure modes, including half-migrated and
   rolled-back states; migration steps; a closed checklist for the coders who
   follow, with no reference to a git-ignored scratch file; census scripts in
   the repository. When ACCEPTANCE gives another template, or the ROLE review
   names its own structure, that structure replaces this list. Name each missing part. A missing part is a `blocking:`
   finding unless it passes the non-blocking test in your brief.
3. Contradictions: none inside the document, and none with the other
   documents of the project that it names or depends on. The worker's `self-check:` lines under `Ran:` list
   what its own reviewer found; they do not replace steps 1 to 3. Check that each false statement they
   name is fixed.
4. Compare with the base commit named in CONTEXT: `git diff <base> <head>`
   shows what changed. Flag every file or decision that changed outside SCOPE.
5. Boundary: you do not judge whether a decision is right. That belongs to
   the operator or the design review. A finding about a decision itself is
   not a miss and does not lower the verdict. Write it under `Follow-ups:`
   as `decision: <the question, one line>`; the Manager turns it into a
   Taskgraph decision.

Verdict levels for this kind:
- `artifact-verified`: every source check is done, the document is complete,
  and no blocking finding remains. This is the only level that closes a
  design-doc task.
- `test-verified`: VERIFY passes, but the source checks are not done. It does
  not close the task.
- `check-only`: a read-through without the source checks.
- `verify-blocked`: a source could not be opened; name it.
- `verify-failed`: a claim is wrong, a required part is missing, or the
  document contradicts itself or another document, and the finding is blocking
  (it does not pass the non-blocking test in your brief).
