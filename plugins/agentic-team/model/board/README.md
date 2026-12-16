# Board model

`Board.tla` checks the Board protocol of agentic-team (`scripts/board.py` and its use in `scripts/run.py`) with TLC,
as section 9 of `docs/design/board-snapshot-apply.md` asks. It models commit add071b of branch `board-snapshot-apply` (first modelled at aa31014).
`NOTES.md` maps each action to the code lines and gives the predictions.

## What the model holds

- One task: a guarded list key (`sessions` and `mailbox` as one key, a set of appended elements), its status (open or
  started), the command's plain writes and its result rows.
- C, one run.py command with a Board, launch-like: snapshot, task lock and reload, get (sets the guard basis), queued
  guarded writes (alone or beside a plain write), `add_result` (flush, then the row alone), `effect()` (flush, then the worker spawn),
  `start` and the sessions entry after the spawn, the flush at lock release and at the end, Conflict with the
  restart-once rule, refusal and crash with the final flush. The Manager runs a failed command once more.
- W, another run.py that appends under the task lock. B, record's `fill_usage` / `fill_session_ids`: since add071b
  under the task lock, skipped when the lock is busy (before: a guarded write with no lock).
  A, the worker's `ask`/`ack` rows with no lock.
- `tg apply` is one atomic step: guards checked per operation, in order; all or nothing (SQLite). `Board.flush` drops
  an operation whose guard failed, sends the rest again, then raises Conflict naming what it dropped (7cae635).
- `Run.tg` writes count as effects (7cae635). `Board.together()` groups (add071b): `start` and the attempt edit
  are dropped together when one guard fails.

Left out: the GitHub backend (a batch that stops halfway, exit 4), several tasks, slim tasks, events and files
repeated on restart, a hard kill that skips the final flush, a worker session that ends before the rerun.

## Rules

NoLostUpdate, NoDoubleStart, NoEffectWithQueuedWrites, FailedExitKeepsWrites (a refusal or crash),
ConflictExitKeepsWrites (an exit 6), NoRowTwice, NoRestartAfterWrite, StartHasAttempt (a started task has its
attempt meta). A write that a Conflict names counts as reported, not lost.

## Configs

| Config | Sets | States | Result at add071b |
| --- | --- | --- | --- |
| `check.cfg` | the code, with every actor | 17,764 | every rule holds |
| `peel-1.cfg` | `ALLOW_LOSS_ON_FAILED_FLUSH = FALSE` | 17,764 | every rule holds |
| `peel-2.cfg` | no fill_usage writer | 3,640 | every rule holds |
| `overview.cfg` | the command alone; draws `chart-overview.mmd` | 487 | every rule holds |
| `direct-write.cfg` | a `Run.tg` write before a guarded flush | 61,456 | every rule holds |
| `regress-fill-usage-no-lock.cfg` | fill_usage without the lock, groups kept | 49,138 | every rule holds |
| `regress-ungrouped.cfg` | no groups, fill_usage locked | 17,764 | every rule holds |
| `regress-ungrouped-unlocked.cfg` | no groups and no lock (7cae635) | 48,986 | StartHasAttempt must break |
| `stale-dict.cfg` | value built from the pre-lock task dict | 3,768 | NoLostUpdate breaks (rule documented in board.py, not checked) |
| `regress-drop-whole-batch.cfg` | a Conflict drops the whole batch (aa31014) | 49,088 | FailedExitKeepsWrites, ConflictExitKeepsWrites must break |
| `regress-direct-not-counted.cfg` | a `Run.tg` write is not an effect (aa31014) | — | NoRestartAfterWrite must break |
| `regress-no-guard.cfg` | no `expect` | — | NoLostUpdate must break |
| `regress-flush-not-counted.cfg` | a flush is not an effect (before 9ffe970) | — | NoRowTwice, NoRestartAfterWrite must break |
| `regress-no-effect-flush.cfg` | `effect()` does not flush | 3,520 | NoEffectWithQueuedWrites must break |
| `regress-no-final-flush.cfg` | no flush on refusal or crash | 4,490 | FailedExitKeepsWrites must break |

The regress configs that need a guard to fail set `REGRESS_FILL_USAGE_NO_LOCK = TRUE`: at add071b no writer of a guarded
key runs without the task lock, so no guard fails in `check.cfg`. "—": TLC stopped early after many violations.
`chart-regress-ungrouped-unlocked.mmd` draws the StartHasAttempt bug path of 7cae635.

## Run

```sh
SC=<statechart skill>/scripts/statechart
TLA2TOOLS=~/.cache/statechart/tla2tools.jar JAVA=/opt/homebrew/opt/openjdk/bin/java \
  $SC Board.tla --config check.cfg --view view.mjs --out <new folder>
```
