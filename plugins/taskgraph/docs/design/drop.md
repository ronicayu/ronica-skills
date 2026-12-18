# Dropping a task (`tg drop`)

Status: accepted by the owner on 2026-12-18 with the defaults below; being implemented.

Taskgraph has no way to say "we will not do this task". Today the only
choices are wrong in different ways:

| Way | What it does | What goes wrong |
|---|---|---|
| `tg rm` | Deletes the task and its edges | The record is gone. Dependents silently lose the edge and may become ready. |
| `tg done` | Marks it complete | "Done" lies, and dependents take the work as finished. |
| `tg start` + agentic-team `abandon` | What projects do now | The task stays `in_progress` forever with a false start time. `abandon` means "this attempt failed", not "we won't do it". |

This spec adds a terminal status, `dropped`: the task is kept with its
reason, counts as neither done nor pending, and never unblocks anything.

## The status lifecycle

```mermaid
stateDiagram-v2
    [*] --> open
    open --> in_progress: start
    in_progress --> done: done
    open --> done: done
    done --> open: reopen
    open --> dropped: drop
    in_progress --> dropped: drop
    dropped --> open: reopen
```

| From | Event | To | Guard |
|---|---|---|---|
| open, in_progress | `drop ID --why W` | dropped | no dependents that are not done or dropped; not a summary or milestone; `--why` not empty |
| dropped | `reopen ID` | open | none |
| dropped | `start`, `done` | refused | reopen first |
| any | `dep add X ID` where ID is dropped | refused | a dropped task cannot become a blocker |

## Rules

1. **Stored status.** `dropped` joins `open`, `in_progress` and `done`.
   It is terminal like `done`, but a dependency is satisfied only by
   `done`, as now.
2. **Dependents decide first.** `drop` refuses while any task that is not
   done or dropped depends on it (directly, or through a milestone), and
   lists them: `#12 is needed by #15, #18: remove the dependency
   (tg dep rm 15 12) or drop them first`. Nothing becomes ready, or stays
   blocked forever, without someone choosing it.
3. **The reason is kept.** `--why` is required. It is stored as meta
   `dropped_why`, with `dropped_at`, and the history gains a `dropped`
   event. `reopen` clears both and records `reopened`.
4. **Summaries and milestones.** They cannot be dropped themselves (their
   status is derived). A dropped part does not count in a summary's
   rollup: a summary is done when every part that is not dropped is done,
   and derives `dropped` when every part is dropped.
5. **Listings.** `ls` and `ready` leave dropped tasks out by default, as
   they leave out done ones. `ls --status dropped` shows them. `report`
   and project stats count them on their own line. The graph shows them
   greyed with a mark of their own.
6. **A dropped blocker is visible.** A task can still end up behind a
   dropped one: an issue closed as "not planned" on GitHub skips the
   dependents check. `ready`, `ls`, `show` and `report` mark such a task
   `blocked by dropped #N` and `report` lists them under a heading of
   their own, so someone removes the dependency or drops the task too.
7. **Batch writes.** `tg apply` gains a `drop` op (`id`, `why`) with the
   same guards, and `expect.status` accepts `dropped`. A `reopen` op is
   added too, since `apply` has none.

## GitHub backend

- `drop` closes the issue with `state_reason: not_planned`, removes
  `tg:in-progress`, and posts one comment with the reason.
- Reading: a closed issue whose `state_reason` is `not_planned` and that
  does not carry `tg:removed` reads as `dropped`. Today it reads as `done`,
  so an issue a person closes as "not planned" on GitHub is wrongly counted
  as finished; this fixes that.
- `rm` keeps its meaning (closed, `not_planned`, `tg:removed`, gone).
- `reopen` reopens the issue as now.

## SQLite migration

The `status` column has `CHECK (status IN ('open','in_progress','done'))`,
and SQLite cannot change a CHECK in place. `migrate()` gains a step that
reads the `tasks` definition from `sqlite_master` and, when `dropped` is
missing, rebuilds the table in one transaction with foreign keys off (new
table, copy, drop, rename, check foreign keys), then turns them back on.
It is idempotent, and a second process that loses the race finds the new
definition and does nothing.

This rewrites every user's database once, so it is a one-way door:

- Before the rebuild, the file is copied to `tasks.db.bak-<version>`; when
  its folder is not writable, to `~/.taskgraph/backups/`. If no backup can
  be written, the migration stops and the error says how to proceed.
  The backup is retaken if another process wrote in between.
- The rebuild runs with `legacy_alter_table` on, so a view or trigger a
  user added that names `tasks` does not block it.
- The step is rehearsed in tests on a database made by the previous
  release, with tasks, edges, results and events, and every row is
  compared after it.
- The GitHub cache database gets the same step without a backup (it can
  be pulled again), and its fingerprints are cleared so the next pull
  re-reads every issue: issues closed as "not planned" before the upgrade
  then read as `dropped`. Their dependents become blocked; rule 6 shows
  them.

An older `tg` that reads a migrated database sees an unknown status on a
dropped task. Projects upgrade every tool together, as they do now.

## agentic-team

- `run.py drop <id> --why "<reason>"`: writes the drop first, so that
  taskgraph's dependents check refuses before anything is stopped; then,
  for a task in progress, stops its live sessions and cleans up as
  `abandon` does. A Manager never needs `tg start` + `abandon` to retire a task
  again. `abandon` keeps its meaning: an attempt failed and may be retried.
- Board, `status` and every "not done" listing treat `dropped` as closed.
- A stage part of a workflow instance cannot be dropped on its own; the
  Manager re-plans the instance instead (the instance's completion check
  waits for every part).
- Upgrade note: tasks that were started only to be abandoned can be
  reopened and dropped (`tg reopen` then `run.py drop`).

## Decisions (owner, 2026-12-18: the defaults)

1. A summary whose parts are all dropped derives `dropped`, not `done`.
2. The backup made before the migration is kept until the user deletes it.
3. Released together as taskgraph 1.28.0 and agentic-team 0.49.0;
   agentic-team requires taskgraph `^1.28`.
