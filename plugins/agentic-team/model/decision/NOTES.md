# The decision model

`Decision.tla` models the decision lifecycle of the spec "Live session view and decisions inbox":
`plugins/agentic-team/docs/design/session-view-and-decisions.md`, sections 7.1 to 7.6, as accepted at commit
9edcf9b. "Step n" below is a step of 7.2. "Tn" is a row of the transition table in 7.4. The method is the statechart
skill's (TLA+ checked with TLC); see `../NOTES.md` for the conventions this model follows.

With every `FIX_*` FALSE, the model is the spec as accepted. Each `FIX_*` is one change to the spec that a broken rule
asked for. The spec now has every fix (the commit after the model's).

## What the model holds

- One decision. `node` is its Taskgraph status: `open`, `inprog` (after `tg start`) or `done` (done or removed).
  The tasks it blocks are ready exactly when it is `done`, so they are not modelled apart.
- `rows`: its result rows of kind `decision`, in row-id order, each `[k, ch, by]`. `k` is `DECIDED`, `DEFAULTED`,
  `OVERRIDE` or `REPLANNED`; `ch` is `opt` (any option key) or `custom`. The winner `W` is the lowest row of
  status `DECIDED` or `DEFAULTED`. `OVERRIDE` and `REPLANNED` rows never win.
- Meta: `metaRow` (`decided_row`), `metaReplan` (`needs_replan`), `seen` (`decided_seen`).
- `lock`: the holder of `locks/decision-<id>.lock`.
- Three run.py callers: `page` (the owner, any tab), `mgr` (the Manager answering in its own session, and its
  `--replanned` call) and `rec` (`record`). A call is a plan, a sequence of steps that run one at a time; `plan[p]`
  is what is left of it. `enter` is steps 1 to 4 in one step: it takes the lock, reads again and chooses the rest.
- The world: `mgrOn` (a Manager session is live: its socket takes a doorbell, and it runs `record`), `due` (the
  deadline has passed), crashes, the outside close (`closedOut`).
- What actors were told: `rung` (row ids a doorbell named), `replanAsk` (record told the Manager to re-plan),
  `pasted` (the row whose answer `run.py answer --decision` pasted; 0 is the old notes), `pageShows` (the card).

## Actions and the spec text they model

| Action | Spec |
|---|---|
| `Answer(p, c)` | 7.1; `decide --choice` or `--custom-file`, by the page (`--via page`) or the Manager (`--via manager`). A second call only after a crash ("Not recorded. Try again.") |
| `Enter(p)` | steps 1 to 4: the lock, the fresh read, the refusals; T4 (refused `--replanned`), T8 and T9 (exit 3 or 5), T10 (exit 4), the start of T5, T11, T17 and T21, and of T7 when step 6 did not finish |
| `Step(p)` `addRow` | step 5; the `OVERRIDE` row of T15 and T20; the `REPLANNED` row of T21 |
| `Step(p)` `meta` | step 6, first half: meta `decided_*` (and `needs_replan` for a custom row), notes |
| `Step(p)` `done` / `start` | step 6, second half: `tg done` (T5, T7, T11, T21) or `tg start` (T17, T7b); `start` as written sets `in_progress` on any node (`tg.py` `set_status` 794-802 at 9edcf9b); with `FIX_START_IF_OPEN` only on an `open` one |
| `Step(p)` `rmReplan` | T21: `needs_replan` removed |
| `Step(p)` `unlock`, `ring` | step 7; step 8, T13 (a doorbell only when the socket is live; else queued); the call prints its result (step 9) when its plan ends |
| `PageOverrides` | 7.2 "Override", T15, T20: no lock, no re-read (the lock sentence under 7.4 names T4-T11 and T17-T21 only) |
| `ManagerReplans` | T21, after record told it to: T18, T19, or an override (7.2 "Override": "the Manager re-plans") |
| `RecordDefaults` | 7.3, T11: `decide --default --by run.py` |
| `RecordRepairs` | 7.2 "Repair", T7 (T7b, T7c after the fix) |
| `RecordPicksUp` | 7.3, T14, T16, T18: every row newer than `decided_seen` is printed, then `decided_seen` written |
| `RecordReminds` | T19: `decision #N needs re-plan since …` at a drain |
| `ManagerPastesAnswer` | 7.2 "Fields that exist today": `run.py answer --decision` |
| `Crash(p)` | a run.py call dies between any two steps; the flock goes with the process; the caller sees exit 1 or a timeout (7.5) |
| `OutsideDone` | T12: a bare `tg done` or `tg rm`; it takes no decision lock |
| `WorkerReplans` | a worker's `decide --replanned`: refused at step 3, so only under `REGRESS_WORKER_REPLAN` |
| `DeadlinePasses`, `ManagerGoesOffline`, `ManagerComesOnline` | the deadline; the Manager that comes and goes |
| `Finished` | the end states: the node is done, no call runs, every row printed, nothing to repair or re-plan |

Left out: workflow approvals (T2, T3, `close_approval`, `workflow.lock`), `--by` identity checks other than the
`--replanned` one, the custom-text rules, the GitHub store, notes text, the doorbell's hold in `bypassPermissions`,
`wait` (its wake on a status change is covered by record's fairness), the 30 s lock timeout (it ends like a crash
before step 5, which the model has).

## Rules

The 7.6 rules, plus four that the model adds (the spec now lists them too). `OneWinner`,
`DoneOnlyWithRowOrOutside` and `ClosedStaysClosed` are action properties (`PROPERTIES` under `Spec`).

| Rule | Kind | Form |
|---|---|---|
| `DeliveredImpliesRecorded` | safety | a doorbell names a row that exists and is the winner or an override; record prints only rows that exist |
| `OneWinner` | action | once a winner exists it never changes |
| `DoneOnlyWithRowOrOutside` | action | a step that closes the node, other than the outside close, needs a winner |
| `DefaultOnlyWhenUnanswered` | safety | no winning row is before a `DEFAULTED` row |
| `LoserTold` | safety | every ended call has a result: recorded, already, defaulted, closed, refused, crashed (exit 1 or a timeout), repaired, nothing (a repair that found nothing to do) |
| `NoUnblockBeforeRecord` | safety | node done ⇒ a winner or an outside close |
| `CustomKeepsBlocked` | safety | custom winner, no `REPLANNED` row, no outside close ⇒ node not done |
| `ReplannedOnlyAfterCustom` | safety | a `REPLANNED` row comes after a custom winner and is by the Manager |
| `ClosedStaysClosed` | action (added) | a done node stays done |
| `MetaIsWinner` | safety (added) | `decided_row`, once written, is the winner |
| `AnswerIsWinner` | safety (added) | `answer --decision` pastes the winner |
| `PageToldTruth` | safety (added) | the card says "Not recorded" only when no row of the page's call exists |
| `EventuallySeen` | liveness | every row is eventually printed (`seen >= i`, rows 1 to 3) |
| `RowsAtMost3` | safety (bound) | with the fixes a decision has at most three rows (winner, override, `REPLANNED`); it bounds `EventuallySeen` |
| `EventuallyDone` | liveness | an option or default winner ⇒ eventually done |
| `EventuallyReplanned` | liveness | a custom winner ⇒ eventually done with a `REPLANNED` row, or closed outside |
| no dead end | deadlock | TLC's deadlock check, with `Finished` for the end states |

`PageToldTruth` was first written as "no decision row exists". That form broke on a model artifact (the card kept an
old "Not recorded" while another caller's row appeared, and while the retry ran), so it now names the page's own
row and the card shows "sending" while a call runs. It was not weakened to hide a break: the as-written config
still breaks it on the path below.

## Constants and merged values

- `MaxTries = 2` per answerer (an answer and a retry after a crash) in the safety configs; 1 in the liveness configs
  to keep the temporal check small. `MaxCrashes = 1`, `MaxOffline = 1`, one override (`ovr < 1`), `MaxRows = 6` (a
  bound for `TypeOK`, never reached).
- Every option key is `opt`: no rule tells two options apart, and `MetaIsWinner` and `AnswerIsWinner` compare row
  ids, not choices.
- `tg rm` and `tg done` outside `decide` are one action: both leave no open node and take no decision lock.
- Steps 1 to 4 are one step: nothing another caller does between them changes the result, because the lock is
  held, and the outside close between them is the same as before them.
- The doorbell is a set of row ids; whether the Manager reads it is not modelled (record's pick-up is the
  guaranteed path, 7.3).

## Switches

| Switch | FALSE (the spec as accepted) | TRUE |
|---|---|---|
| `FIX_PAGE_REREADS` | 9.5: a failure shows "Not recorded. Try again." | `tg serve` reads the decision again after exit 1 or a timeout; with a row, the card shows that state |
| `FIX_ANSWER_READS_ROW` | `answer --decision` reads meta `decided_choice` | it reads the winning row |
| `FIX_START_IF_OPEN` | step 6 runs `tg start`, which also reopens a done node | `tg start --if-open`: the status check is inside Taskgraph's write |
| `FIX_REPAIR_BY_KIND` | T7: "winning row, node open" → meta, notes, `tg done` | the repair finishes the step of the newest row (7.2 "Repair" table; T7, T7b, T7c) |
| `FIX_REPLAN_GUARD` | T21's guard: "caller is the Manager session" | also `needs_replan` holds, the winner is custom, no `REPLANNED` row |
| `REGRESS_NO_LOCK` | | `decide` takes no lock |
| `REGRESS_RING_BEFORE_ROW` | | step 8 before step 5 |
| `REGRESS_WORKER_REPLAN` | | a worker's `--replanned` is accepted |
| `REGRESS_NO_REPAIR` | | nothing repairs |

## Predictions, written before the first run, and how they came out

| Config | Prediction | Outcome |
|---|---|---|
| `as-written.cfg` | breaks `CustomKeepsBlocked` (a custom answer, then T7's repair runs `tg done`); behind it also `ReplannedOnlyAfterCustom` (a re-plan after an override of an option winner), `ClosedStaysClosed` (`tg start` after an outside `tg done`), `AnswerIsWinner` (record prints the winner before step 6 writes meta), `PageToldTruth` (a crash after step 5 shows "Not recorded") | as predicted: these five break and no other; TLC meets `PageToldTruth` first, as the shortest path |
| peel rounds | each fix removes one break | as predicted; the order is TLC's, not the one first written down |
| `check.cfg` | every rule holds; no dead end | as predicted |
| liveness | every liveness rule holds with the fixes | see Results |
| `regress-no-lock.cfg` | breaks `DefaultOnlyWhenUnanswered` or `MetaIsWinner` | breaks `MetaIsWinner` first; alone, `DefaultOnlyWhenUnanswered` breaks too (7 steps) |
| `regress-ring-before-row.cfg` | breaks `DeliveredImpliesRecorded` | as predicted (3 steps: the doorbell names the row before it exists) |
| `regress-worker-replan.cfg` | breaks `ReplannedOnlyAfterCustom` | as predicted |
| `regress-no-repair.cfg` | breaks `EventuallyDone` | see Results |

The first run also showed a model artifact: the first form of `PageToldTruth` (see "Rules").

## Results

TLC 1.7.4 (`~/.cache/statechart/tla2tools.jar`), Java from Homebrew openjdk, `-workers auto`, 2026-11-30. Run in
this folder:

```sh
java -XX:+UseParallelGC -cp ~/.cache/statechart/tla2tools.jar tlc2.TLC -config <cfg> -workers auto Decision.tla
```

| # | Config | Switches | Outcome | States generated / distinct / depth |
|---|---|---|---|---|
| 1 | `as-written.cfg` | every `FIX_*` FALSE | breaks `PageToldTruth` (4 steps) | 911 / 438 / 6 (stopped at the break) |
| 2 | `peel-1.cfg` | + `FIX_PAGE_REREADS` | breaks `AnswerIsWinner` (5 steps) | 2,180 / 971 / 7 |
| 3 | `peel-2.cfg` | + `FIX_ANSWER_READS_ROW` | breaks `ClosedStaysClosed` (6 steps) | 2,363 / 1,028 / 8 |
| 4 | `peel-3.cfg` | + `FIX_START_IF_OPEN` | breaks `CustomKeepsBlocked` (8 steps) | 20,481 / 8,173 / 10 |
| 5 | `peel-4.cfg` | + `FIX_REPAIR_BY_KIND` | breaks `ReplannedOnlyAfterCustom` (15 steps) | 250,608 / 80,207 / 16 |
| 6 | `check.cfg` | every `FIX_*` TRUE | every rule holds; no dead end | 2,568,000 / 737,480 / 39 |
| 7 | `rows3.cfg` | as 6 | `RowsAtMost3` holds | 2,568,000 / 737,480 / 39 |
| 8 | `live-done.cfg` | as 6, `FairSpec`, `MaxTries = 1` | `EventuallyDone` holds | 1,397,845 / 404,542 / 39 (17 min) |
| 9 | `live-replanned.cfg` | as 8 | `EventuallyReplanned` holds | 1,397,845 / 404,542 / 39 (26 min) |
| 10 | `live-seen.cfg` | as 8 | `EventuallySeen` holds, in the first form over rows 1 to 6 (1 h 23 min); the committed form over rows 1 to 3 is implied by it (`RowsAtMost3`) and was not run on its own | 1,397,845 / 404,542 / 39 |
| 10b | `check-2crashes.cfg` | as 6, `MaxCrashes = 2` | every rule holds; no dead end. A repair (T7, T7b, T7c) or a re-plan (T21) can die part-way after an earlier crash | 11,737,517 / 3,075,714 / 41 |
| 11 | `regress-no-lock.cfg` | as 6, + `REGRESS_NO_LOCK` | breaks `MetaIsWinner` (7 steps: both answerers enter, both add a row, the second writes meta for its losing row); with that rule left out, `DefaultOnlyWhenUnanswered` (7 steps) | 7,972 / 3,055 / 8 |
| 12 | `regress-ring-before-row.cfg` | as 6, + `REGRESS_RING_BEFORE_ROW` | breaks `DeliveredImpliesRecorded` (3 steps) | 403 / 212 / 5 |
| 13 | `regress-worker-replan.cfg` | as 6, + `REGRESS_WORKER_REPLAN` | breaks `ReplannedOnlyAfterCustom` (5 steps: a custom answer, then the worker's `--replanned`) | 2,048 / 954 / 7 |
| 15 | `regress-no-repair.cfg` | as 8, + `REGRESS_NO_REPAIR` | breaks `EventuallyDone`: a row, then a crash before `tg done`, then nothing for ever | 215,523 / 69,709 (stopped at the break) |

No config sets `DEFAULT_HOLD = TRUE`: with a `hold` default and the answerers' tries spent, the decision waits
for the owner for ever, which the deadlock check would report as a dead end that is by design.

Also run, from scratch configs: each rule of `as-written.cfg` alone (below). The liveness configs use
`MaxTries = 1`: with 2, the temporal check of one config ran for more than 30 minutes. Fairness: strong fairness
for `Enter` (the lock can be taken by others between tries) and for record's and the Manager's actions (each is
disabled while that caller runs another call); weak fairness for the steps of a call, the Manager coming back and
the deadline. No fairness for the answerers, the override, crashes, the outside close or going offline.

The statechart runner was not run: the model has 737,480 distinct states with every fix, far above the 500 states
under which the runner draws a whole chart, and with no broken rule it writes no chart. The chart in 7.4 of the spec
was updated by hand to the checked transitions and validated as Mermaid.

### Round 1, the spec as accepted: every break

TLC stops at the first broken rule, so each rule of `as-written.cfg` was also checked alone (the same constants,
one rule per run, deadlock check off except in the deadlock run). Five rules break; the others hold, and there is
no dead end (`as-written.cfg` with only the rules that hold: 1,590,547 distinct states, depth 55, no error).

1. `PageToldTruth`, 4 steps. The page sends a custom answer; `decide` takes the lock and adds the row (step 5); the
   process dies before step 6. The card says "Not recorded. Try again." The row stands and wins. Fix
   (`FIX_PAGE_REREADS`): after exit 1 or a timeout, `tg serve` reads the decision again and shows the state of that
   read; "Not recorded" only when no decision row exists.
2. `AnswerIsWinner`, 5 steps. The page answers B; `decide` adds the row; before step 6, `record` prints
   `decided #57: B` (it reads rows, not meta); the Manager runs `answer --decision`, which reads meta
   `decided_choice`: not written yet, so it pastes the old notes. A crash between steps 5 and 6 makes this last
   until the repair. Fix (`FIX_ANSWER_READS_ROW`): `answer --decision` reads the winning row.
3. `ClosedStaysClosed`, 6 steps. The page sends a custom answer; `decide` adds the row and writes meta; a bare
   `tg done` closes the decision (it takes no decision lock); `decide` runs `tg start`, which sets `in_progress` on
   the done task (`tg.py` `set_status`). The decision is open again, and a task that became ready is blocked again.
   Fix (`FIX_START_IF_OPEN`): `tg start --if-open`, which checks the status inside Taskgraph's write. A check in
   `decide` before `tg start` would not close the window.
4. `CustomKeepsBlocked`, 8 steps. The page and the Manager both send a custom answer; the page's `decide` adds its
   row and dies before step 6; the Manager's `decide` takes the lock, finds a winner with the node open and
   repairs as T7 says ("winning row, node open" → meta, notes, `tg done`). The custom winner is done before any
   re-plan, and its tasks are released. `record`'s repair does the same at its next drain. Fix
   (`FIX_REPAIR_BY_KIND`): the repair finishes the step of the newest row: custom → `needs_replan` and
   `tg start --if-open`, never `tg done`; `REPLANNED` → T21's tail; option or default → meta and `tg done`.
5. `ReplannedOnlyAfterCustom`, 15 steps. The Manager answers with an option, the page's answer loses (exit 3), the
   owner sends an override; `record` prints `decision-override`, and the Manager re-plans as 7.2 "Override" says;
   it runs `decide --replanned`, which checks only the caller, and adds a `REPLANNED` row to an option winner. (In
   the shortest path the Manager's first `decide` dies after `tg done`, which frees the lock a step earlier; it is
   not needed for the break.) Fix (`FIX_REPLAN_GUARD`):
   `--replanned` is refused with exit 2 unless `needs_replan` holds, the winner is custom and no `REPLANNED` row
   exists; after an override of an option or default winner, the Manager re-plans by editing tasks.

The fix of 4 adds a state the spec did not name: a `REPLANNED` row whose `needs_replan` removal or `tg done` did
not run (a crash in T21). The spec now names it `ReplanRepairing` (T22, T7c).

### Peeling

One fix per round, in the order TLC found the breaks (`../NOTES.md`, "peel one dead end per round"): each round's
first break is the shortest path of the next rule, and it matched the per-rule run of round 1 each time.

### Sensitivity

Each `regress-*.cfg` turns off one part of the design on top of `check.cfg`'s fixes, and breaks the rule that part
holds. If one of them stops breaking, the model has gone blind.
