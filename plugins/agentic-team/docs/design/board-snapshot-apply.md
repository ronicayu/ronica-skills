# Spec: one snapshot read and batched, guarded writes between run.py and Taskgraph

Status: implemented on branch board-snapshot-apply, 2026-12-17 (agentic-team 0.47.0, taskgraph 1.27.0). The owner chose per-write guards (A), access through the `tg` command line (C) and a two-tier snapshot (B) on 2026-12-16. Where the code settled a point this spec left open or got wrong (exit code 6 for a conflict; guards keep the value the command last read; groups of writes that stand or fall together; every writer of a guarded key holds the task lock; `rounds`, not `ROUND_FIELDS`, is guarded; the budgets reached), the CHANGELOG entry for 0.47.0 and `model/board/NOTES.md` record it. Base: agentic-team 0.46.0, taskgraph 1.26.1.

Inputs: `docs/design/agentic-platform/architecture-inputs.md` (PR #212). This spec is the orchestration module of that platform, done first because it pays off today.

## 1. Problem and goal

`run.py` starts a new `tg.py` process for every read and every write. One `launch` reads each dependency, each `waits_for` task and each live task one by one, and writes in several separate calls. In a 40-test sample of the agentic-team suite, `tg.py` processes used 71.5% of the CPU: 623 processes, about 67 ms of CPU each, of which about 52 ms is Python imports. On the GitHub backend each write call also refreshes from GitHub.

Goal, in the owner's order of quality goals:

1. **State correctness stays as it is or gets better.** No task starts twice, no result is lost, a write made before a refusal still lands, and a read-modify-write of a meta list no longer loses another writer's change.
2. **Visibility does not change.** The Manager, the app and `tg` see the same data as today; every write still goes through Taskgraph's journal.
3. **Throughput.** A `run.py` command starts one `tg` process for its reads, one more for each set of reads it takes under a lock, and one for each group of writes that must land before an outside effect. Today it starts one per read and one per write. Section 9 sets a fixed budget per path and a test holds it.

Out of scope: worker sessions, `mailbox.py` and the `tg` commands embedded in briefs keep calling `tg` as today. The order of writes and outside effects inside each command stays as it is.

## 2. Today

| Fact | Where |
| --- | --- |
| `Run.tg()` runs `tg.py --db --project --json …` through `sh()` as a subprocess, `TASKGRAPH_SETTLE=manual`; a non-zero exit raises `Refused` | `scripts/run.py` `Run.tg`, `sh` |
| 76 direct `.tg(` call sites; wrappers `show` (68 callers), `results_for` (39), `edit_meta`/`set_meta`/`write_meta`/`unset_meta` (70), `add_result` (26) | `scripts/run.py` |
| `Snapshot` (used by `record`, `status`, `wait`, end of `close`) reads everything in 4 calls: `ls` of all statuses, `result ls` of all rows, open decisions, `ready`. `record` and `status` read the bodies of every worker and verifier row (`lesson_hits`, follow-up counts) | `scripts/run.py` `class Snapshot`, `lesson_hits`, `cmd_status` |
| `record` re-reads each task after taking its task lock; `decide` reads again inside its decision lock; `stage` and `close_approval` read again under their locks. Workers write the same tasks meanwhile (`report` under the task lock; `ask`, `ack` with no lock) | `scripts/run.py` `cmd_record`, `cmd_decide`; `scripts/mailbox.py` |
| Meta values such as `sessions`, `mailbox`, `ci_refs` are built from an earlier read and written back whole; a write by another process in between is lost | `scripts/run.py` meta wrapper callers; `tg.py` merges meta per key only |
| Writes made before a later `Refused` stay written, and repair paths rely on that (`publish` sets `pushed` and may refuse later; a failed `finish_answer` leaves the answer row for a repair) | `scripts/run.py` `publish`, `finish_answer`, `main` |
| Writes that must follow an outside effect: `ci_refs` after the CI ref push, `pushed` after the host push, `start` and the attempt after the spawn | `scripts/run.py` `push_ci_ref`, `publish`, `cmd_launch` |
| Outside effects run through `sh` (git, claude), `host_sh` (gh, glab), direct `subprocess` calls, sockets (`post_line`), and brief and context file writes | `scripts/run.py`, `scripts/host.py` |
| SQLite: a write runs in `BEGIN IMMEDIATE`; `result add` runs in its own transaction | `tgstore/sqlite.py` |
| GitHub (cached store): a write connect refreshes unless the edit touches only local or deferred keys; `commit` diffs the transaction into one plan and pushes it, and a push that stops halfway raises, so the local transaction rolls back while GitHub holds part of the plan; `result add` posts a comment outside any transaction; `start`, `done`, `dep add` refresh the named edges first | `tgstore/cached.py`, `tg.py` `main` |
| `graph-data` and `version` give a change token; there is no batch write and no compare-and-set | `tg.py` `contract_fields` |
| One `tg show` on the owner's largest project (1,012 tasks) takes about 98 ms: about 17 ms interpreter start, 35 ms imports, 16 ms compiling `tg.py` (a script run directly gets no bytecode cache), 25 ms loading every task, and 1–3 ms in SQLite queries. A write commits in about 1 ms (WAL). SQLite is not the bottleneck | measured 2026-12-16 with cProfile on a copy of `~/.taskgraph/tasks.db` |
| On the owner's database, 97% of tasks are done and almost all of the 16 MB of result bodies belong to done tasks; open and in-progress tasks hold about 41 KB | `~/.taskgraph/tasks.db`, read 2026-12-16 (file last written 2026-12-01; an order of magnitude only) |

```mermaid
sequenceDiagram
    participant R as run.py launch
    participant T as tg.py (a new process each call)
    participant C as claude --bg
    R->>T: show --fresh
    R->>T: ls (sessions)
    R->>T: result ls
    loop each waits_for and dependency
        R->>T: show
    end
    loop each live task (cap check)
        R->>T: show, result ls
    end
    R->>C: spawn worker
    R->>T: ls (sessions again)
    R->>T: start
    R->>T: edit (attempt)
```

## 3. Options

| Option | What it is | Rejected because |
| --- | --- | --- |
| Do nothing | — | Every Manager command stays slow, and slower on the GitHub backend (one refresh per write call); the suite stays CPU-bound in `tg.py` |
| A: cache reads in `run.py` | Keep per-call writes, remember reads for the command | Fixes half; the lost update on list values stays |
| B: lazy imports in `tg.py` | Cut import time per process | Cuts per-process cost by about half; the number of processes and refreshes stays |
| Import `tgstore` in `run.py` | No processes | Breaks the boundary between two plugins that install and upgrade separately; the owner rejected it (C, 2026-12-16) |
| A `tg` server process | One long-lived process answers calls | A daemon to start, stop and upgrade with the plugin; stale code after an upgrade |
| **Snapshot + batched, guarded writes (chosen)** | One read per command (plus one per lock), writes grouped up to each outside effect, read-modify-write values guarded | — |

## 4. `tg snapshot`

`tg snapshot --json [--results open|all] [--slim-meta k1,k2,…] [--full ID …]` prints one JSON object for the project, read in one read connection:

| Field | Holds |
| --- | --- |
| `contract`, `token`, `store` | As `graph-data` |
| `tasks` | Every open and in-progress task of the project (by derived status, as `ls` filters), every field `show` gives |
| `slim` | Every done task of the project, and every task outside the project that a task in `tasks` depends on or waits for: the fields `show` gives (`depends_on` with `derived_status`, `waits_for`), with meta cut to the keys in `--slim-meta` |
| `results` | Rows by task id, bodies included: with `open` (the default), the rows of `tasks`, of every decision (any status), and of the `--full` ids; with `all`, every row of the project, as `result ls` gives today |
| `ready` | The ids `tg ready` would list |
| `full` | Each id given with `--full` in full, whatever its status |

`record`, `status` and `wait` read with `--results all`, because they read the bodies of every worker and verifier row; that is the same read as today's `result ls`, in one process instead of four. `launch`, `verify`, `close` and `decide` read with `open` and `--full` their own task and, for `launch`, its done dependencies after the first read when needed.

`--fresh` refreshes the project first on the GitHub backend, and the edges of the `--full` ids.

## 5. `tg apply`

`tg apply --json` reads a list of operations on stdin and runs them in order.

```json
{"ops": [
  {"op": "result_add", "id": 12, "kind": "decision", "body": "…"},
  {"op": "edit", "id": 12, "meta": {"decided_row": "@r0", "sessions": ["w-12-a2"]},
   "expect": {"meta": {"sessions": ["w-12-a1"]}}},
  {"op": "start", "id": 12, "expect": {"status": ["open"]}}
]}
```

- **Operations**: `edit`, `result_add`, `start`, `done`, `dep_add`, `dep_rm`, `rm`, `gate`, `add`, `settle`. Each runs the code of the `tg` command of the same name, with that command's checks and store handling: the edge refresh before `start`, `done` and `dep_add`, the no-refresh path for an edit of only local or deferred keys, and the deferred-key queue.
- **References**: a later operation may use `"@<i>"` for the task id that operation `i` (`add`) created and `"@r<i>"` for the row id that operation `i` (`result_add`) created, as an id, a meta value or inside notes text.
- **Guards (`expect`)**, checked before the operation runs, against the state at that moment: `status` (one of these) and `meta` (each named key holds this value now; `null` means absent).
- **Atomic where the store allows.** On SQLite the batch is one transaction: all or nothing. On GitHub, the edits and status changes are one write and one push plan; a result is a comment posted before it, as `result add` does today. A batch on GitHub is therefore not atomic: when the push stops halfway, `apply` exits 4 and reports which operations reached GitHub, as the cached store does now for one command. Run.py treats that as it treats a failed single write today: the command refuses, and its repair path finishes the work on the next run.
- **Answer**: on success `{"ok": true, "token": …, "applied": [ … ], "changed": { id: task }, "ready": [ … ]}`, with the created id or row for each operation and every task the batch changed as `show` gives it, so the caller needs no read after its own write. When a guard fails: exit 3, nothing written, `{"ok": false, "index": i, "expect": …, "actual": …}`. Other refusals keep the exit code and message of the single command.
- **Auto-settle** follows `TASKGRAPH_SETTLE` once, after the batch.

## 6. The Board in `run.py`

`Board` (new file `scripts/board.py`) is the only way `run.py` reaches Taskgraph. `Run.tg()` stays for `report` and for the help-text probes in `config.py`.

```mermaid
stateDiagram-v2
    [*] --> Clean: snapshot read
    Clean --> Clean: lock taken, reload the locked ids
    Clean --> Dirty: queue a write (applied to the in-memory copy)
    Dirty --> Dirty: queue another write
    Dirty --> Clean: flush succeeds (copy replaced by the answer)
    Dirty --> Conflict: flush, a guard fails
    Conflict --> Clean: no outside effect yet, a new snapshot is read, the command restarts
    Conflict --> [*]: an outside effect already ran, the command refuses
    Dirty --> [*]: command ends or refuses (flush first)
    Clean --> [*]: command ends
```

- **Reads** come from the snapshot. `show`, `results_for`, `sessions()` and `Snapshot` read the Board. A slim task raises when code reads a meta key the slim list lacks or asks for its results, so a gap fails a test instead of reading as absent.
- **Reload under a lock.** After `run.py` takes a task lock or a decision lock, the Board reads the locked ids again (`tg snapshot --full ID…`, one process) before the command reads them. This replaces today's re-reads under locks and keeps them: what other processes wrote before the lock is seen.
- **Writes** are queued and applied to the in-memory copy, so the command reads its own writes. A flush replaces the copy of the changed tasks with the `changed` tasks from the answer.
- **Guards cover read-modify-write values only.** When a write sets a meta key whose new value the command built from the value it read (`sessions`, `mailbox`, `mailbox_ids`, `ci_refs`, `ROUND_FIELDS` lists), the Board adds a guard that expects the value read. Plain sets, `gate` (tg merges one gate inside its write) and `result_add` carry no guard. `start` expects `open`, as `--if-open` does. `decide` keeps its decision lock and the `winning_row` rule unchanged.
- **Flush points.**
  - Before every outside effect. Outside effects go through one `effect()` helper: the wrapped `sh` calls that change something outside (git push, worktree and branch changes, merge, `claude --bg`, `claude stop`), `host_sh`, direct `subprocess` calls, `post_line` and other sockets, brief and context file writes. `effect()` flushes first. Read-only `git` and `claude agents` stay plain `sh`. Under the test suite, a plain `sh` that changes state raises if the queue holds writes.
  - On a refusal: `main` flushes before it exits on `Refused`, so writes made before the refusal land as they do today.
  - Alone, where a repair path needs a write to stand even if the next one fails: the answer row in `decide`, the verdict row in `close`. The command flushes these before the writes that may refuse.
- **Conflict.** A command may restart once from a new snapshot if no outside effect has run since it started; emits and file writes done before the conflict are repeated, so they must already be safe to repeat (they are today, because a Manager re-runs commands). Otherwise it refuses with the guard that failed, and the Manager runs it again.

## 7. Command by command

Writes stay on the side of each effect where they are today.

| Command | Reads | Flushes, in order |
| --- | --- | --- |
| `record` | one snapshot (`--results all`); one reload per task it locks | per task: before its outside effects, else at the end of the task |
| `status`, `wait` | one snapshot (`--results all`) per command or poll | none |
| `launch` | one snapshot, `--full` the task; one `--full` read of done dependencies if any | crash repair and the stopped row before `claude stop`; mailbox, `restack` meta before the spawn; `start` and the attempt after the spawn |
| `verify` | one snapshot, `--full` the task | before the CI ref push (none today); `ci_refs` after it; `phase` and `sessions` after the spawn |
| `close` | one snapshot, `--full` the task | the verdict row alone; verdict meta and tokens before `claude stop`; `host_rebase` before the rebase; `pushed` after the push; `pr` and the gate after the PR; `merged_at`, `phase`, gate clear and `done` in one batch after the merge |
| `decide` | one snapshot; one reload inside the decision lock | the answer row alone; meta, notes and `done` or `start` before the socket ring; `decided_delivery` after it |
| the rest | one snapshot | before each outside effect |

## 8. Compatibility

- agentic-team needs a taskgraph with `snapshot` and `apply`. `config.py check` probes `tg apply --help` with the probes it already runs and refuses an older taskgraph with the version to install. agentic-team's dependency on taskgraph moves to the new minor version.
- Workers, `mailbox.py`, briefs, the app and people at the command line keep using the single `tg` commands. Single commands and batches serialise on the same store lock; the reload under a lock and the guards on read-modify-write values cover what other writers change.
- No data or schema changes. Nothing to migrate.

## 9. Verification

- **taskgraph**: tests of `snapshot` and `apply` on the SQLite and fake-GitHub backends: each operation equals its single command, including the edge refresh and deferred keys; `@i` and `@r<i>` references; a failed guard writes nothing; on SQLite a failure writes nothing; on GitHub a push that stops halfway reports the operations that reached GitHub; `changed` and `ready` equal a fresh read.
- **agentic-team**:
  - A process budget test. The fake environment counts `tg` processes per command on fixed paths, with the count each path should have: first-attempt `launch` 3, local-mode `close` 3, `decide` 4, `record` with one task 3, `status` 1. A change that adds per-call reads back fails it. The test prints today's counts for the same paths in its first commit, so the gain is on record.
  - Guard tests: a second writer changes `sessions` between snapshot and flush, and the flush conflicts instead of losing the write; a refusal after a write still leaves the write.
  - The flush check on plain `sh` runs under the whole suite.
- **Model check**: a TLA+ model of a Board and a worker writing the same task (snapshot, lock and reload, queue, flush, guard, restart, outside effect, refusal), checking that no read-modify-write update is lost, no task starts twice, no outside effect runs with writes it depends on unsent, and a refusal loses no earlier write.
- **Measure**: CPU time of the agentic-team suite and of the 40-test sample, before and after, with the share spent in `tg.py`. Expected: the `tg.py` share falls well below half of today's 71.5%. If it does not, find what limits it before calling the work done.

## 10. Steps

All on one branch, one PR.

1. taskgraph: `snapshot` and `apply`, with tests and `references/cli.md`. Two cheaper process starts, which also help workers, `mailbox.py` and people at the command line (owner, 2026-12-16):
   - `tg.py` becomes a few-line entry that imports the body from a module, so Python caches its bytecode (today the 2,600-line script is compiled on every start, about 16 ms).
   - `show` and other single-task reads stop loading the whole graph (today about 25 ms on 1,012 tasks, growing with done tasks); output stays identical.
   Minor version bump.
2. agentic-team: the process budget test with today's counts; `board.py`; `effect()` and the flush on refusal; route `show`, `results_for`, the meta wrappers, `add_result` and `sessions()` through the Board.
3. Convert `record`, `status`, `wait` (through `Snapshot`), then `launch`, `verify`, `close`, `decide`, then the remaining direct `.tg(` sites; set the budget numbers.
4. The guard tests, the TLA+ model, the measurement. Minor version bump.

## 11. Risks and open questions

| Risk | What happens | Answer in this spec |
| --- | --- | --- |
| Code reads a slim task's missing meta key or its results | Wrong behaviour if read as absent | The slim task raises; tests fail |
| An outside effect bypasses `effect()` | An effect runs before its record | The plain-`sh` check under tests; review of every direct `subprocess`, socket and file write in step 2 |
| Guards conflict more often than today's silent overwrites | A command refuses where it used to succeed | Each such conflict was a lost write. Count conflicts in the suite and in a week of use |
| A batch on GitHub stops halfway | Some operations reach GitHub, the local cache holds none | Same failure as a single write today, with more operations in it; the command refuses and its repair path finishes. The size of a batch is bounded by the flush points |
| `record` and `status` still read all result bodies | Their snapshot is as large as today's `result ls` | One process instead of four; a body index would need `lesson_hits` to change, out of scope |
