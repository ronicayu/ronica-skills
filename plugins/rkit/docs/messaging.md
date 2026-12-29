# Messaging

Asks, answers and steers between a worker and the Manager.

A worker may ask the Manager a question, and the Manager may answer it or steer a running worker. The messages
are Taskgraph rows, so they outlive a restart or a compaction of either session, and a one-line doorbell only
wakes the receiver.

**Rows.** Every message is a Taskgraph result row (see [Results](reference.md#results)). The row id is the message id. `run.py` lists the
id of each `answer` and `steer` row that it files in the task's `mailbox` meta, and a worker acts only on listed
ids that were filed by `manager` or `operator`. Rows are history: nothing deletes them.

```text
worker: mailbox.py ask      -> ask row (OPEN) -> worker ends its turn: "Waiting for answer to ask #41" (no tokens)
Manager: run.py record      -> asked #12 attempt 2: #41 <question>      (not stuck, not DIED)
Manager: run.py answer 12 --ask 41 --file a.md
                            -> answer row (ANSWERED) -> doorbell -> the same session wakes
worker: mailbox.py inbox    -> prints the answer row; mailbox.py ack 44 --action "use v2"
Manager: run.py record      -> answer-seen #12 attempt 2: #44 acked by task-12-2 (via socket): use v2
```

**The doorbell** is one fixed line, built by `run.py` and never by a message:
`rkit: task <id> attempt <n> has message #<row> (<kind>). Run: <inbox command>`. It carries no
instructions. The brief and the worker agent say that this line means one thing, to run the inbox command, and
that the worker acts only on the rows that command prints. In a live check a session refused to run a script
because a peer message asked it to, so the command comes from the brief, not from the message.

**The decision doorbell** goes the other way, from `run.py decide` to the Manager, and is fixed in the same way:
`rkit: decision #<id> has answer #<row>. Run: <run> record`. It is posted once, to the socket in `manager.addr`, after the answer row
exists and the decision's lock is released. It carries no instruction beyond the fixed `Run:` command, and it is never retried: when no address is
recorded or the post fails, the row stands and the next `run.py record` prints `decided #<id>` (and `wait` wakes on the decision's status change). A
Manager in `bypassPermissions` holds it for approval, as it does a worker's. An answer that the Manager files itself (`--via manager`) and the
deadline default ring nothing. See [Decisions](operations.md#decisions-and-the-session-view).

**A command that runs twice.** A report, a verdict and an ask carry a result key, so a rerun files no second row:
`mailbox.py` says `already filed`. A report whose status, head or body changed is a new row; a rerun prints the status of
the stored row and rings the Manager again. An ask whose body repeats an open ask does not use up the ask cap; the same
body after its answer is a new ask. A rerun of `run.py answer` that finds the
answer it filed and did not list (the command died between the two) lists and delivers that row and files none. It
adopts only a row with the same author and body, and never one older than a listed answer to that ask. A `steer` has no key: the worker reads the same text twice.

**Ask first (#130).** Before a worker reports `ISSUES` or `BLOCKED` for a question that one Manager answer can
settle, it asks: a file outside SCOPE is needed, the brief's premise is false, fix it in this task or not, may a
failure be ignored, ACCEPTANCE has two readings, or the root cause is in another module (work around it now with a
follow-up, or stop). It reports `ISSUES` or `BLOCKED` only when the answer does not settle it, no ask is left (or
the brief allows none), the work cannot be finished (time, access), or a rule says `BLOCKED` at once (HEAD is not
the CONTEXT commit, a missing brief section, a `STOP:` order, a VERIFY that needs a hooks or setup target). Such a report has an `Asked:` line: the ask
ids it relied on (`Asked: #41, #43`, optionally followed by a note such as `(answered: widen)`) or
`Asked: none: <one-line reason>`; `check-report` refuses a worker's
`ISSUES` or `BLOCKED` report without one (a verifier's report needs none). A steer or a finding that conflicts with
SCOPE or a rule is still `BLOCKED`, but the worker asks about it first when it has an ask left. When the worker needs
a file outside SCOPE to meet the same ACCEPTANCE, the Manager may widen the task's `scope` meta and put the new
SCOPE in the answer's `Answer:` line; the worker's `mailbox.py inbox` also prints it (it compares the meta with the
SCOPE stored in the attempt's context file at launch), and the worker lists it under `Deviations:` as
`scope: answer #<id>: <paths added>`. An answer never lowers ACCEPTANCE or VERIFY. A new requirement is still a new
task. The `rebase` role asks with the conflicting hunks before it reports `BLOCKED`.

**Delivery.** The delivery state of an answer or a steer is one value, `via`, in the task's `mailbox` meta:

| `via` | What `run.py` does with it |
|---|---|
| `pending` | Posts the doorbell once to the worker's socket: `socket`. With no usable address, or when the post fails, it stops and resumes a worker that is not busy: `resume`. A busy worker is left alone: the row stays `pending`, and the next `record` tries again. |
| `socket` | Waits for the ack. After `pending_minutes` with no ack it stops and resumes the worker, once it is not busy: `resume`. It never posts the row again. |
| `resume` | Waits for the ack. After `pending_minutes` with no ack `record` prints `steer-pending` with the hint `run.py stop <id>`, and delivers the row no more. |

For a busy worker, a row that is still `pending` or `socket` after `pending_minutes` prints `steer-pending` with the hint
`run.py steer <id> --file <same text> --interrupt`. `--interrupt` posts nothing and stops and resumes the worker at once.
`run.py` stops a busy worker only then. One resume delivers every open row of the attempt, because the inbox prints them all.

- **The socket post.** Every Claude Code session binds a Unix socket in `/tmp/cc-socks/`;
  only the same OS user can connect. `run.py` posts one JSON line (`{"type":"user","message":{...}}`). A busy
  worker reads it between tool calls; an idle one starts a new turn. The `SessionStart` check-in hook writes
  `.agentic-team/inbox/<task>-<attempt>.addr` (the socket from `$CLAUDE_CODE_MESSAGING_SOCKET` and the hook's
  `session_id`). `run.py` posts only when the worker's process runs, that id equals the `sessionId` of the `claude agents`
  row, and the file is not older than the row's start. A post that works proves nothing: only the worker's `ack` row does.
- **Stop plus resume.** `claude stop <id>` (when its process runs), then `claude --bg --resume <sessionId> <options> "<doorbell>"`,
  run in its worktree, with the options of a launch: `--agent`, `--model`, `--effort`, `--permission-mode`, `--name` and
  `--settings`. The CLI then starts a copy of the conversation under a new id, and `run.py` records it as the next `sessions`
  entry (`resumed_from`). A copy has only the options that the command passes. Without `--settings` it has no check-in hook, so
  no later message reaches it by socket, and no deny rules for the owner's files. A resume with no option is not safe either: the
  CLI makes a copy also when it cannot read which sessions run (seen on CLI 2.1.357). `run.py` removes the old socket address
  first; the copy's `SessionStart` hook (source `fork`) writes a new one.

A resume files `DIED` only when the conversation cannot be resumed (no transcript, no worktree, or the CLI says the session
is not found): only then is a waiting worker called dead. After any other failure, and when the process does not exit after
`claude stop` (the line names its pid and `run.py stop <id>`), the row keeps its `via` and the next `record` tries again. A
session whose row is `failed` (an account out of credit, say) is never resumed: `record` files the attempt end even while the
thread holds, carries the open asks and unacked messages, and the hint names `run.py launch <id>` or
`abandon`.
`run.py stop` also accepts a parked or failed session that holds an open thread (there is nothing to kill).
`claude rm` removes a job's row and keeps its transcript: a blocking ask with no session row still holds while the
transcript exists. A delivery then resumes the recorded session id in the same way, and the conversation keeps its id;
with no transcript `record` files `DIED` and carries the thread. A Manager on
another account sees neither the row nor the transcript of a worker of the first account, so it does the same: it resumes nothing, and the next brief
pastes the open thread. `stop` and
`abandon` accept such an attempt: `abandon` files the end row (`ABANDONED`) and carries, so `launch --attempt` works.
A worker that waits on a permission prompt is never sent a doorbell by `steer` or `answer` either (the line names
`claude attach <id>`). If another run.py holds a task's lock past the wait (120 seconds, 90 for
the worker's report command, 2 for `record`; `AGENTIC_TEAM_LOCK_SECONDS` sets them all), `record` prints `locked #<id>: held by another run.py; record skips it this time`
and goes on with the other tasks. A worker that waits on a permission prompt gets no doorbell and
no resume: `record` stops it once and files `BLOCKED`. `record` reads each task's rows, meta and session rows again under
the task's lock, and files no `DIED` or salvaged report while a steer of the attempt has no ack. A blocking
ask stays open until the worker acks its answer, not merely until an answer row exists, so a worker that was
answered and has not acked is never filed `DIED` or `stuck`, and `launch` refuses its task. A worker that ended its turn
with an ask that does not block still unanswered is `asking` too, not `stuck`. When a newer answer to an ask
is acked, the older answers to it are settled. `steer` refuses an attempt that has a filed report, whatever the process
shows, and takes a waiting or parked worker. The worker's `inbox` prints every unacked row of its attempt.

**Finding steers (#127, #133).** `run.py revise` files one steer of kind `finding` that holds every `blocking:` line
of the verifier's row, numbered `F1` to `Fn`; `run.py steer --kind finding` is refused. The body:

```text
Steer: 2 blocking findings of verify #57; fix each, and ack this steer once with one line per finding
Kind: finding
Revision: 1 (verify #57)
F1: blocking: src/a.py:12: the parser drops the last line
F2: blocking: tests/test_a.py: no test covers an empty file
```

When the Manager wrote a premise (`revise --premise`, see [Attack the premise](operations.md#attack-the-premise)), the body has a line
`P0: premise: <sentence>` before `F1`; the worker tests it first, and its ack names `P0` like each `F<n>`.

The worker answers with one ack, `mailbox.py ack <id> --action "F1: <what I will change>" --action "F2: ..."`,
whose body is `Re: #<id>`, `Action: one line per finding: F1, F2` and one `F<n>: <action>` line per finding. `ack`
refuses an ack that leaves out a finding, names one twice, or names one the steer does not hold. The steer counts as
acked only through an ack that names each of its findings, so `mailbox.py report`, `check-report --mailbox` and
`record`'s salvage refuse a report until then, and name the missing findings. One row each way keeps a revision to two
result rows however many findings it has (#133: on the Taskgraph GitHub backend each row is a comment, unless its kind
is [local](github-backend.md#result-kinds-on-the-taskgraph-github-backend)). A `revise` row opens the attempt
to messages again: a steer filed after it is delivered, not carried, because "ended" means a report of the current
revision (the rows after the newest `revise` row). One doorbell wakes the kept worker: a resume with
`--name <name>-r<r>`, whose new session id `run.py` records. The worker does not answer the verifier; a finding that
conflicts with SCOPE, FORBIDDEN, STANDING ORDERS or ACCEPTANCE is reported `BLOCKED`, as for any steer (after an ask, when one is left).

**A worker sends the Manager no message of its own.** A new result or `ask` row ends `run.py wait` (it reads Taskgraph
every 5 seconds). When no `wait` of the Manager's session runs (nothing holds the lock on `.agentic-team/wait.pid`; the kernel drops it when a `wait` dies), `mailbox.py report`,
`mailbox.py ask` and `mailbox.py file-verify` post one line to the socket in `manager.addr` after they file the row:
`rkit: task <id> attempt <n> <kind> filed <STATUS>; run record`. A failed post is silent; `record` reads every
row at the next wake. A row filed during the Manager's own turn, between `record` and the next `wait`, may wake it twice (the ring, then the first check of `wait`). A worker kept from before 0.51.0 has an old ctx and gets no ring until relaunched; run `wait` to cover it. A brief rendered before 0.51.0 may still tell its worker to send one line to the Manager
(`run.py notify-to`); that stays harmless until the worker ends. Only `record`,
`launch`, `round`, `revise` and `notify-to`, when they run in the Manager's own Bash (not `--dry-run`), refresh `manager.addr` from
`$CLAUDE_CODE_MESSAGING_SOCKET`.

**Hooks.** `launch` passes one `--settings` JSON to a worker, and a resume keeps it (saved options): a `SessionStart` hook
(matchers `startup` and `resume`) that runs `mailbox.py checkin`, and, for `sessions.permission_mode = "bypassPermissions"`, `"crossSessionInbound": "accept"` (that mode holds a
peer message for approval otherwise; a doorbell has no authority, so accepting it is safe). Hook commands are in
exec form with absolute paths. The `checkin` hook, not the worker, writes the address file. A verifier gets no
`--settings`: it is read only, asks nothing and takes no steer.

**What `steer` and `answer` refuse.** A text that asks the worker to merge, rebase, push, amend, squash or reset: its rules forbid
these steps, so it would stop and ask. The refusal names what does it instead. The words decide, so a text that only mentions
such a step may be refused too: `--anyway` sends it. A worker in a rebase round may be told about the merge and the rebase.

**Limits.** A steer may change focus, order, approach and facts inside SCOPE. It never widens SCOPE and never
overrides FORBIDDEN or STANDING ORDERS. Once a worker has started, its task's ACCEPTANCE does not change, and its SCOPE
widens only to answer the worker's ask (Ask first, above): the Manager turns a requirement found later into a new task.
A worker asks first, and reports `BLOCKED` when a steer conflicts with a rule and the answer does not settle it, and lists each applied steer under
`Deviations:`. A worker that has a steer with no ack cannot pass `check-report`. `tg` keeps no author check, so a
worker could file a row `--by manager`; `inbox` ignores every row whose id `run.py` did not list.

**One lock per task.** `launch`, `adopt`, `verify`, `close`, `merged`, `stop`, `abandon`, `answer`, `steer`, each task's
part of `record`, and the worker's report command hold `.agentic-team/locks/task-<id>.lock` (an `flock`, waited for at
most 2 minutes, by `record` 2 seconds), so the operator's terminal and the Manager cannot interleave a stop or a close with a resume, and a
steer cannot arrive between the check and the filing of a report.

**When an attempt ends** (a report, `stop`, `close`, `abandon`, `DIED`, a stuck session, the next `launch`) its open
asks and unacked messages are marked carried in the `mailbox` meta, and the next brief's CONTEXT pastes them under `### Open thread of attempt <n>`.
The `mailbox` meta, and the inbox files of the task (`<task>-<attempt>.ctx.json`, `.addr`), are run
state: a new attempt drops the entries of earlier attempts, and the cleanup of a merged task and `abandon` remove
the meta and the files. `manager.addr` is overwritten, never removed.
