# Board model

`Board.tla` checks the Board protocol of agentic-team (`scripts/board.py` and its use in `scripts/run.py`) with TLC,
as section 9 of `docs/design/board-snapshot-apply.md` asks. It models commit 7cae635 of branch `board-snapshot-apply` (first modelled at aa31014).
`NOTES.md` maps each action to the code lines and gives the predictions.

## What the model holds

- One task: a guarded list key (`sessions` and `mailbox` as one key, a set of appended elements), its status (open or
  started), the command's plain writes and its result rows.
- C, one run.py command with a Board, launch-like: snapshot, task lock and reload, get (sets the guard basis), queued
  guarded writes (alone or beside a plain write), `add_result` (flush, then the row alone), `effect()` (flush, then the worker spawn),
  `start` and the sessions entry after the spawn, the flush at lock release and at the end, Conflict with the
  restart-once rule, refusal and crash with the final flush. The Manager runs a failed command once more.
- W, another run.py that appends under the task lock. B, record's `fill_usage`, a guarded write with no lock.
  A, the worker's `ask`/`ack` rows with no lock.
- `tg apply` is one atomic step: guards checked per operation, in order; all or nothing (SQLite). `Board.flush` drops
  an operation whose guard failed, sends the rest again, then raises Conflict naming what it dropped (7cae635).
- `Run.tg` writes count as effects (7cae635).

Left out: the GitHub backend (a batch that stops halfway, exit 4), several tasks, slim tasks, events and files
repeated on restart, a hard kill that skips the final flush, a worker session that ends before the rerun.

## Rules

NoLostUpdate, NoDoubleStart, NoEffectWithQueuedWrites, FailedExitKeepsWrites (a refusal or crash),
ConflictExitKeepsWrites (an exit 6), NoRowTwice, NoRestartAfterWrite, StartHasAttempt (a started task has its
attempt meta). A write that a Conflict names counts as reported, not lost.

## Configs

| Config | Sets | Result at 7cae635 |
| --- | --- | --- |
| `check.cfg` | the code, with every actor | StartHasAttempt breaks; every other rule holds |
| `peel-1.cfg` | `ALLOW_LOSS_ON_FAILED_FLUSH = FALSE` | StartHasAttempt breaks |
| `peel-2.cfg` | also `ALLOW_UNLOCKED_GUARDED = FALSE` | every rule holds |
| `overview.cfg` | the command alone; draws `chart-overview.mmd` | every rule holds |
| `direct-write.cfg` | a `Run.tg` write before a guarded flush | StartHasAttempt breaks; NoRestartAfterWrite holds |
| `stale-dict.cfg` | value built from the pre-lock task dict | NoLostUpdate breaks (rule documented in board.py, not checked) |
| `regress-drop-whole-batch.cfg` | a Conflict drops the whole batch (aa31014) | FailedExitKeepsWrites, ConflictExitKeepsWrites must break |
| `regress-direct-not-counted.cfg` | a `Run.tg` write is not an effect (aa31014) | NoRestartAfterWrite must break |
| `regress-no-guard.cfg` | no `expect` | NoLostUpdate must break |
| `regress-flush-not-counted.cfg` | a flush is not an effect (before 9ffe970) | NoRowTwice, NoRestartAfterWrite must break |
| `regress-no-effect-flush.cfg` | `effect()` does not flush | NoEffectWithQueuedWrites must break |
| `regress-no-final-flush.cfg` | no flush on refusal or crash | FailedExitKeepsWrites must break |

`chart-check.mmd` draws the bug path of `check.cfg`.

## Run

```sh
SC=<statechart skill>/scripts/statechart
TLA2TOOLS=~/.cache/statechart/tla2tools.jar JAVA=/opt/homebrew/opt/openjdk/bin/java \
  $SC Board.tla --config check.cfg --view view.mjs --out <new folder>
```
