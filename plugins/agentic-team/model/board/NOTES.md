# Board model notes

Modelled at aa31014a8227ba7e13506002f5a1fc955ce0a04b, updated to 7cae6356f158ad162adacf8bf3c4abfbfd35808a. Line
numbers are of aa31014 unless marked; 7cae635 moves run.py by 2 lines after 578 and rewrites board.py `flush`
(now 411-460).

## Actions and code

| Action | Code |
| --- | --- |
| `CSnapshot` | board.py `load` 194-213 |
| `CLock` | run.py `task_lock` 2728-2752 (`board.expire` 2746); board.py `expire` 233-237 |
| `CGet` | run.py `show` 708-716; board.py `_fresh`/`reload` 241-243, 215-231; `get` 258-266 and `_see` 245-251 set the basis; launch refusals and the live-session repair, run.py 3803-3832 |
| `CQueue1`, `CQueue1Alone`, `CQueue2`, `CQueueAfter`, `CQueueRepair` | board.py `edit` 316-351 (guard 333-339), `start` 353-357; run.py `set_meta` 656, `edit_meta` 677, `attempt_edit` 4068-4080, `file_message` 5350-5358, launch 3961-3977 |
| `CQueueRow` and the two flushes around it | run.py `add_result` 661-671 |
| `CFlushOK`, `CFlushConflict` | board.py `flush` at 7cae635: on exit 3 the failed operation is dropped and the rest sent again (bounded); `effects += 1` when a batch wrote; Conflict names the dropped operations. Model: `Surv`, `Named`, `Applied` |
| flush before `CSpawn`, `CSpawn` | run.py `effect` 406-411 |
| flush at `rel` | run.py `flush_at_release` 372-380 (not failing) |
| flush at `end` | run.py `execute` 13816 |
| `CRestart`, `CConflictExit` | run.py `execute` 13808-13823; board.py `restart` 163-168 |
| `CFail`, `CFailFlush`, `CFailNoFlush` | `flush_at_release(failing=True)` swallows a failed flush (372-380); run.py `main` 13841-13857 flushes again (queue empty by then) |
| `CDirectWrite` | run.py `Run.tg` 573-586 at 7cae635: a direct write that succeeds adds to `board.effects`, drops the copy and forgets the basis |
| `WTakeLock`, `WAppend` | another LOCKED run.py command (run.py 13799) |
| `BRead`, `BApply` | before add071b: `fill_usage` (run.py 9351-9384 at aa31014) writes `sessions` guarded after record released the task lock (`REGRESS_FILL_USAGE_NO_LOCK`) |
| `BLock`, `BSkip`, `BWrite` | add071b: `fill_usage` and `fill_session_ids` take `task_lock` (skip on Refused), re-read under it and write by entry id |
| `AAsk` | mailbox.py `cmd_ask` 347, `cmd_ack` 427: `tg result add`, no lock, no meta |

Merged: `sessions`, `mailbox`, `mailbox_ids` and `ci_refs` are one guarded key; the real conflict needs the same
key, so a path through the mailbox listing (`c2`) is real only for `sessions` (`c3`, launch after the spawn).
Restart counts are 1 (execute tries twice); the Manager reruns once.

## Predictions (before round 1) and results

| Config | Predicted | Found |
| --- | --- | --- |
| check | FailedExitKeepsWrites breaks (B lands under C's lock, C refuses, the final flush conflicts) | as predicted, plus ConflictExitKeepsWrites |
| peel-1 | all hold | ConflictExitKeepsWrites breaks: an exit 6 drops the unguarded writes of its batch (by design: "nothing was written") |
| peel-2 | all hold | all hold |
| direct-write | NoRestartAfterWrite breaks | as predicted |
| stale-dict | NoLostUpdate breaks | as predicted |
| regress-* | each breaks its rule | as predicted |

A first run found no FailedExitKeepsWrites break: every refusal point had an empty queue. That was a model
artifact (in the code a refusal can follow a queued write, as `publish` does); refusals were added at the flush
points before the flush.

## Confirmed breaks

- FailedExitKeepsWrites (check): replayed against board.py with a fake `tg apply` (two Boards, one guarded
  `sessions` edit and one plain edit queued, the other Board writes `sessions`, then `flush`): Conflict, the plain
  write is gone and the queue is empty. `flush_at_release(failing=True)` prints it and `main` flushes an empty queue.
- ConflictExitKeepsWrites (peel-1): launch after the spawn queues `start` and `attempt_edit` (`sessions`) in one
  batch; a `fill_usage` write between reload and release makes the release flush conflict; exit 6; neither `start`
  nor the attempt meta lands. The rerun finds the live session and repairs (open task, 3803-3815) or refuses (3831).
- NoRestartAfterWrite (direct-write): latent. `Run.tg` writes (`cmd_add` 10229, `stage_escalate`, `stage_split`,
  `stage_replace`) do not raise `board.effects`; no path found where a guarded flush that can conflict follows one
  before any effect.

## Update to 7cae635

New regress configs keep the old behaviour reachable: `regress-drop-whole-batch.cfg` (breaks FailedExitKeepsWrites and
ConflictExitKeepsWrites) and `regress-direct-not-counted.cfg` (breaks NoRestartAfterWrite). `CQueue1Alone` was added
so that a batch can hold only guarded writes: without it every conflicting batch had a plain survivor that counted as
an effect, and the direct-write regress could not break.

Predicted for check.cfg: every rule holds. Found: StartHasAttempt breaks (new rule, added with this update; it holds on
`regress-drop-whole-batch.cfg`). Path (23 steps): launch spawns the worker and queues `start`, then `attempt_edit`
(one edit: `session`, `attempt`, `started_at`, `phase` and the guarded `sessions`); record's lock-free `fill_usage`
writes `sessions`; the next flush (release, end, or the final flush after a refusal) drops `attempt_edit` and applies
`start`; the Manager's rerun sees an in-progress task with a live session and refuses (run.py 3831). The Conflict
names the dropped edit, but the task stays started without the attempt meta. Before 7cae635 the whole batch dropped,
the task stayed open, and the rerun's repair (3803-3815) recorded both. Not checked: whether a later `record` repairs
the attempt meta (it may add a `sessions` entry through `record_row`).

## Update to add071b

`Board.together()` groups: at the first failing guard the operation and the rest of its group are dropped (`FI`,
`Gone`, `Iter`). fill_usage takes the task lock. Predicted: every rule holds in check.cfg; StartHasAttempt breaks only
with both regressions. Found: as predicted; either regression alone keeps it (groups keep `start` with its attempt;
the lock leaves no writer to fail a guard).

Audit of guarded writes (`sessions`, `mailbox`, `mailbox_ids`, `ci_refs`, `rounds`) at add071b: every write runs under
the task lock of its task. LOCKED commands (run.py 13799, lock at execute 13812): launch, adopt, verify (incl.
push_ci_ref, verify_resume/record_resumed), close (stop_live, drop_ci_refs, mark_merged, publish/pr_status), revise,
answer, steer (file_message, deliver, resume_with, record_resumed, mark_revision), round (start_round, cancel_round),
merged, stop, abandon; refuse_legacy/restore_sessions only from these and from stage escalate. record: record_task and
the second record_closed loop under record_lock (6390); the first record_closed loop (done, nothing to merge) has no
lock but reaches only finish_merged and cleanup, which write no guarded key. stage escalate/downgrade/recheck/replace/
cancel lock every stage task (cmd_stage, TASK_LOCKED). fill_usage, fill_session_ids lock themselves. mailbox.py writes
no meta (ask, ack, report add rows only). Assumed, not traced: each LOCKED command writes guarded keys only on its own
task id.
