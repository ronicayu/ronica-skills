---
name: principle-prove-it-works
description: "Apply before you call anything done or state it as a fact: a task's result, a report to the operator, a brief, a claim inherited from an earlier session. Check the real artifact, not a proxy or a self-report."
disable-model-invocation: true
---

# Prove it works

Check every result on the real thing: run the feature, read the actual value,
inspect the diff, read the CI run of the current head. Proxies do not count:
"it compiles", a file time, cached output, a passing check on another commit,
or a report that says it passed (yours, a worker's, or an earlier session's).

- **A failing check:** suspect how you looked before you suspect the system.
  Wrong file, stale cache, another branch or commit, a filter that hid the
  line, a command that never ran.
- **A check that could not run:** the result is `inconclusive`, with what
  stopped it. Never report it as passed.
- **Script the check** when it will be needed again. A rerunnable command (a
  VERIFY line, a Check, a test) beats a one-time look. Keep its output where
  the reader can see it.
- **Inherited claims:** a new session trusts the records (Taskgraph rows,
  verdicts, merges) and does not redo finished work, but checks any claim that
  no record backs (a note that something was fixed, a status in a chat) on the
  real artifact before acting on it or repeating it.
