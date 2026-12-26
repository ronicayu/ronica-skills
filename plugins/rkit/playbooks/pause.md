# Pause

**You own a clean stop.** Use this only when the operator asks to pause. On
"keep going" or "don't stop", do not pause.

1. **Stop launching.** Add `STOP: paused by operator <time>` as the first line
   of `.agentic-team/standing-orders.md`. `STOP` halts `run.py launch`, `revise` and new rounds:
   verifiers may still start and verified work may still close, but `close`
   does not merge while `STOP` is set, in either merge mode.
2. **Bring sessions to a safe point.** Run `"${CLAUDE_PLUGIN_ROOT}/scripts/run" record`. Let a worker that
   is close to done, and every verifier, finish. Run `"${CLAUDE_PLUGIN_ROOT}/scripts/run" stop <id>` on each
   other worker. Its uncommitted work stays in its worktree. Do not record it
   as `DIED`.
3. **Record the stop.** Run `"${CLAUDE_PLUGIN_ROOT}/scripts/run" record` again. It classifies every result
   and commits the WIP of each stopped worker that has exited (`stopped ...
   WIP committed`). If a line says `stopping`, run it again later. Take no
   irreversible action to pause.

To resume, remove the `STOP:` line, run `"${CLAUDE_PLUGIN_ROOT}/scripts/run" record`, then follow the run
playbook. Each stopped task relaunches as a fresh attempt in the same worktree, on top of its WIP commit.

**A pause does not use an attempt.** `run stop` reads the standing orders: under the `STOP:` line it files
`Reason: pause`, and the relaunch may pass attempt 3. So write the `STOP:` line (step 1) before any
`run stop`. A `run stop` without the `STOP:` line is a recovery stop (`Reason: recover`): it counts as an
attempt, as `died` does.

**Reply:** what stopped where, what is on disk, and the first action on
resume. This is a pause, not a final report.
