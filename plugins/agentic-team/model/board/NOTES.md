# Board model notes

Commit aa31014a8227ba7e13506002f5a1fc955ce0a04b. Line numbers are of that commit.

## Actions and code

| Action | Code |
| --- | --- |
| `CSnapshot` | board.py `load` 194-213 |
| `CLock` | run.py `task_lock` 2728-2752 (`board.expire` 2746); board.py `expire` 233-237 |
| `CGet` | run.py `show` 708-716; board.py `_fresh`/`reload` 241-243, 215-231; `get` 258-266 and `_see` 245-251 set the basis; launch refusals and the live-session repair, run.py 3803-3832 |
| `CQueue1`, `CQueue2`, `CQueueAfter`, `CQueueRepair` | board.py `edit` 316-351 (guard 333-339), `start` 353-357; run.py `set_meta` 656, `edit_meta` 677, `attempt_edit` 4068-4080, `file_message` 5350-5358, launch 3961-3977 |
| `CQueueRow` and the two flushes around it | run.py `add_result` 661-671 |
| `CFlushOK`, `CFlushConflict` | board.py `flush` 406-423 (`effects += 1` at 414; exit 3 drops copy and queue, raises Conflict) |
| flush before `CSpawn`, `CSpawn` | run.py `effect` 406-411 |
| flush at `rel` | run.py `flush_at_release` 372-380 (not failing) |
| flush at `end` | run.py `execute` 13816 |
| `CRestart`, `CConflictExit` | run.py `execute` 13808-13823; board.py `restart` 163-168 |
| `CFail`, `CFailFlushOK`, `CFailFlushLost` | `flush_at_release(failing=True)` swallows a failed flush (372-380); run.py `main` 13841-13857 flushes again (queue empty by then) |
| `CDirectWrite` | run.py `Run.tg` 573-584: a direct write; it drops the copy and forgets the basis but does not touch `board.effects` |
| `WTakeLock`, `WAppend` | another LOCKED run.py command (run.py 13799) |
| `BRead`, `BApply` | run.py `cmd_record` 6458-6460 calls `fill_usage` 9351-9384 after the task lock is released; it writes `sessions` guarded |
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
