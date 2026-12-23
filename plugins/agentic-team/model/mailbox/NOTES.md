# The mailbox model

`Mailbox.tla` models how `scripts/run.py` and `scripts/mailbox.py` deliver the messages between the Manager and a worker ([docs/messaging.md](../../docs/messaging.md)): the ask, the answer, the steer, the doorbell, the ack, and what happens to an open message when an attempt ends. TLC checks it. It ran on 2026-12-23 with the results below.

**The delivery that it models.** The delivery state of an answer or a steer is one value, `via` in the task's `mailbox` meta.

| State | How it gets there | How it leaves without an ack |
|---|---|---|
| `pending` | the row is filed | One post to the socket of the attempt's check-in file: `socket`. With no usable address or a refused post, a worker that is not busy is stopped and resumed: `resume`. For a busy worker the row stays `pending`, and the next `record` tries again. |
| `socket` | the post worked | After `pending_minutes`, a worker that is not busy is stopped and resumed: `resume`. It is never posted again. For a busy worker the row stays `socket`, and `record` prints `steer-pending` with the `--interrupt` hint. |
| `resume` | the session was stopped and resumed with the doorbell | After `pending_minutes`, `record` prints `steer-pending` with the hint `run.py stop`. It is not delivered again. |

One resume delivers every open row of the attempt, because the inbox of the woken worker prints them all. A steer with `--interrupt` skips the post and stops a busy worker too.

## What the model holds

- One task, up to `MaxAttempts` attempts (1, 2 or 3). Each attempt has an original session (`w1`, `w2`, `w3`) and room for one resume copy (`c1`, `c2`, `c3`). `cur[a]` is the session id that run.py recorded for the attempt.
- Per session:
  - `proc` is the process: `unborn`, `none`, `busy`, `idle` or `failed`. `none` means no pid: parked, stopped, dead or a ghost. `idle` means the turn is over and the process is alive.
  - `conv` is the conversation: `kept` or `lost`.
  - `wst` is where the worker is in its brief: `work`, `wait` (a blocking ask is filed and the turn ended), `checked` (check-report passed, the report file is written) or `done` (report filed).
  - `bell` is a doorbell in the session that the worker has not read yet. `seen` holds the rows that its last `inbox` printed and that are not acked yet.
- `msgs` are the message rows in row order: `ask`, `answer` and `steer`. Each has `att`, `re` (the ask that an answer answers) and `st`. For an answer or a steer, `st` is `pending`, `socket`, `resume`, `copied` (a resume started a copy that is not settled yet), `acked`, `carried` or `superseded`. An ack is not a row of its own: it marks the rows it covers.
- `addr[a]` is the `.addr` check-in file. It has `sid`, `cur` (the socket path still belongs to the process that wrote it), `reused` (another process now owns that path) and `fresh` (the file is newer than the start of `sid`'s current process).
- `ends[a]`: the end row of attempt `a`. `taskEnd`: the task is closed or abandoned. `acct`: the account. `faults`: the fault budget used so far. `rowGone`: sessions that `claude agents` does not list. `noExit`: processes that ignore `claude stop`. `lag`: sessions whose row still reads "no process" just after a resume.
- `dpc`, `dmsg`, `dsess`: where each deliverer is in `deliver`. The deliverers are the Manager's run.py (`mgr`) and the operator's terminal run.py (`op`).
- `stray`, `resumeOverProc`, `overflow`, `untracked`, `metaGone` and `bad` are history that the rules read.

## Actions and the code they model

| Action | Code |
|---|---|
| `WorkerAsks`, `WorkerReadsInbox`, `WorkerAcks` | `cmd_ask`, `cmd_inbox`, `cmd_ack` of `mailbox.py`. A worker reads its inbox after a doorbell and at a checkpoint (after a commit, before the report). |
| `WorkerChecksReport`, `WorkerReports` | `cmd_check_report` of `run.py`; `cmd_report` of `mailbox.py`, which refuses while a steer has no ack, under the task lock |
| `Answer`, `ManagerSteers`, `OperatorSteers` | `cmd_answer`, `cmd_steer`: they file the row and call `deliver` |
| `RecordRetries` | `mailbox_events`: it calls `deliver` for a `pending` row and for a `socket` row that is late |
| `DeliverDecide` | `deliver` and `socket_address`, and the stop in `resume_with` (`wait_for_exit`) |
| `DeliverResume`, `DeliverSettle` | `resume_with` after the stop: the resume, `file_died` for a lost conversation, and the record of a copy |
| `RecordFilesDied`, `RecordFilesFailed` | `record_in_progress`: the end row of an attempt whose turn is over, unless `holds` |
| `Launch`, `Relaunch`, `Close`, `Abandon`, `ManagerStops` | `cmd_launch`, `cmd_launch --attempt`, `cmd_close`, `cmd_abandon`, `cmd_stop` |
| `Die`, `SupervisorStops`, `AccountFails`, `PidReused`, `ProcessIgnoresStop`, `RowGone` | the environment; each spends one unit of `MaxFaults` |

`RecordRetries` is not enabled when the call would change nothing (a busy worker with no usable address, a process that does not exit). `record` prints why and tries again at its next run. So a state that only such calls leave is a deadlock for TLC.

`ManagerStops` is a free move with `MANAGER_STOPS`, and it then hides dead ends. Without that switch, it runs only when a line of `record` names `run.py stop` (`StopHinted`). The configs that look for dead ends keep the switch FALSE.

A Manager that runs on another account does not see the worker's session row, and its config folder has no transcript of it. In the model that is `RowGone` with the conversation `lost`: `record` files DIED and carries the thread, and nothing is resumed.

## Rules

| Rule | In words |
|---|---|
| `DoorbellOnlyToOwnAttempt` | 1. No doorbell for a row (a socket post, a resume prompt) reaches a session of another attempt or another process. |
| `NoDoorbellAfterAttemptEnds` | 1b. No doorbell reaches a session after its attempt has ended. |
| `AskerNeverFiledDead` | 2. An attempt whose worker waits on a blocking ask is never filed DIED while its conversation exists. |
| `OneLiveSessionPerAttempt` | 3. At most one live session per attempt; a resume copy is settled before the next delivery starts. |
| `SteersSettledOnceAttemptOver`, `AnswersSettledOnceAttemptOver` | 4, 4b. Once the Manager has moved past an attempt, each of its steers and answers is acked, carried or (an answer) superseded. |
| `NoResumeOverLiveProcess` | 5. `deliver` never resumes a session that still has a process. |
| `ClosedTaskHasNoUnreadSteer` | 6. A task that closes after its report has no steer of that attempt that the worker did not read. |
| `InboxShowsEveryUnreadMessage` | 7. The inbox shows every unacked answer and steer of a running attempt, except an answer that a newer one replaced. |
| `NoWorkerLeftAtEnd` | 8. When the task is over and nothing is being delivered, no worker session of the task has a process. |
| `EveryLiveWorkerIsRecorded` | 9. Every live worker session is in the sessions record. |
| `NoEndRowOverRunningWorker` | 10. `record` files no end row while a session of the attempt has a running turn. |
| `NoReportOverUnackedSteer` | 11. No report row, the worker's or a salvaged one, is filed while a steer of the attempt has no ack. |
| `BriefNeverShowsSettledAsOpen` | 12. A later brief never shows a settled ask as open. |
| `BriefPastesEveryCarriedMessage` | 13. The next brief pastes every answer and steer that the ended attempt left without an ack. |
| `AbandonedTaskCanBeRelaunched` | 14. `launch --attempt` does not refuse an abandoned task that has attempts left. |
| no deadlock | Every state has a step out; `Finished` is the end. |
| `SteersSettle`, `AnswersSettle` | Every steer and every answer is eventually acked or carried (liveness, `FairSpec`). |

## Results (2026-12-23)

"Holds" means that every rule of the config holds and TLC found no deadlock.

The code:

| Config | World | Result | Distinct states |
|---|---|---|---|
| `impl-all` | 1 attempt, 2 steers, `--interrupt`, every fault, three per run, no free stop | holds | 196,072 |
| `impl-all-2` | the same with 2 attempts, two faults per run | holds | 3,613,123 |
| `impl-interrupt` | 1 attempt, 2 steers, `--interrupt`, one fault (no check-in, a held post, a process that ignores stop), no free stop | holds | 10,017 |
| `impl-r3` | 2 attempts, no fault | holds | 7,665 |
| `impl-r3-env1` | 2 attempts, one fault (death, supervisor stop, account) | holds | 48,678 |
| `impl-r3-env1-nostop` | the same, no free stop | holds | 19,348 |
| `impl-r3-env2` | 2 attempts, one fault (pid reuse, no check-in, held post) | holds | 31,671 |
| `impl-r3-noexit` | 1 attempt, a process that ignores stop | holds | 931 |
| `impl-r4` | 2 attempts, a row that disappears, a free abandon, `launch --attempt` | holds | 102,217 |
| `impl-r4-rowgone` | 2 attempts, a row that disappears | holds | 53,881 |
| `impl-r4-rowgone-live` | the process runs on after its row is gone | breaks rule 10 in 2 steps, as expected: run.py cannot see that session | 21 |
| `impl-r4-lag` | the row lags after a resume | holds | 103 |
| `impl-r2-brief` | 3 attempts, asks only | holds | 5,393 |
| `impl-r2-operator` | the operator's terminal steer | holds | 5,142 |
| `impl-r2-relaunch` | abandon and `launch --attempt` | holds | 7,665 |
| `impl-r2-wake` | the CLI keeps `startedAt` on a wake; supervisor stop, no check-in, pid reuse | holds | 2,461 |
| `impl-r2-live` | liveness, no fault | holds | 351 |

What each mechanism is for. Each config turns one off:

| Config | Off | Result |
|---|---|---|
| `need-r2-a3` | the address of before a wake is dropped (the CLI keeps `startedAt`) | breaks rule 1: a post reaches another process |
| `regress-no-sid-check` | the session id and freshness check of the address | breaks rule 1 |
| `need-r2-a12` | a copy's id is read and recorded | breaks rule 9 |
| `need-r2-a1` | a resume passes no flag, so it starts no copy | holds (10,950), because the copy is recorded |
| `need-r2-b2`, `need-r2-b2-abandon` | the brief reads the kept list of row ids | break rules 12 and 13 |
| `need-r2-b4` | salvage refuses while a steer has no ack | breaks rule 11 |
| `need-r3-d6` | a failed row ends the attempt; stop takes a parked worker | deadlock on a failed account |
| `need-r4-rowgone` | a session with no row is resumed, or ended when its conversation is lost | deadlock |
| `need-r4-abandon` | abandon files an end row | breaks rule 14 |
| `need-r4-lag` | a session that was just resumed holds | breaks rule 10 |
| `need-ask-open` | an ask is open until its answer is acked | breaks rule 2 |
| `need-carry` | every end of an attempt carries the thread | breaks rule 4 |
| `need-inbox` | the inbox prints every unacked row | breaks rule 7 |
| `need-report-atomic` | the report command checks the steers itself | breaks rule 6 |
| `need-steer-ended` | steer refuses an attempt with a report | breaks rule 6 |
| `need-lock` | one lock per task | breaks rules 1b, 3 and 5 |
| `need-own-attempt` | a message goes only to its own attempt | holds (43,727): `need-carry` covers it; the code keeps both |

The basic design, without the code's `IMPL_*` details (`fixed*`, `live-fixed`, `supersede`): every config holds. `fixed` has 43,727 states, `fixed-account` 43,939, `fixed-die` 27,369, `fixed-pid` 18,881, `fixed-supstop` 5,784, `fixed-hold` 4,846, `fixed-operator` 4,614, `live-fixed` 318 and `supersede` 60,849. `overview-ask` (29) and `overview-steer` (21) are for charts.

Two answers from these runs:

- **The pid in the socket path need not be checked.** A stale address could reach another process only when the check-in file is from before the session's last start. A resume by `run.py` removes the file first, and a wake changes the row's `startedAt` (measured on CLI 2.1.319, 2026-11-09), so the freshness check rejects it. `impl-r2-wake`, `impl-r3-env2` and `impl-all` hold with a reused pid and no pid check.
- **The stop hint is needed.** With `StopHinted` removed, `impl-all` deadlocks: an asker is answered and resumed, and dies before it reads the answer. Nothing delivers the row again and `record` files no DIED over an open ask, so the Manager's `run.py stop` is the only way out.

## Blind spots

- There is no time. A post or a resume may count as late at any moment, and a clock error in the freshness check is not visible.
- One task, one blocking ask per attempt, and at most two sessions per attempt (`overflow` fails `TypeOK` beyond that).
- A busy worker reads new rows at a checkpoint without a doorbell, so a lost doorbell of a busy worker shows only as a late row.
- There is no permission prompt: `deliver` sends nothing to such a worker, and `record` stops it once. Tests cover it.
- `claude --resume` that fails for a reason other than a lost conversation is not modelled. The row keeps its state, and the next `record` tries the resume again.
- The ghost row (a dead process that reads live for 30 minutes) is merged into "ended".
- `CLI_COPY_IN_WORKTREE`, whether a copy's row has the task worktree as its folder, is an open question about the CLI.
- `RowGone` keeps the worktree. The code never resumes outside the worktree: with no worktree it files DIED and carries the thread. Tests cover it.
- `manager.addr` and `wait` only wake the Manager, so they are not modelled. Verifier sessions get no messages.

## Run

Each config lists every constant. With the statechart skill's runner, use `--config <file>.cfg --view view.mjs`. With TLC alone, for every config, four at a time:

```sh
cp -R plugins/agentic-team/model/mailbox "$OUT" && cd "$OUT"
ls *.cfg | sed 's/\.cfg$//' | xargs -P 4 -I{} sh -c \
  'java -XX:+UseParallelGC -Xmx3g -cp ~/.cache/statechart/tla2tools.jar tlc2.TLC -workers 2 -metadir meta/{} -config {}.cfg Mailbox.tla > {}.txt 2>&1'
grep -E "is violated|Deadlock|No error|distinct states found" *.txt
```

`impl-all-2` takes about 90 seconds; every other config takes less than 10.
