# Taskgraph CLI

## Invocation and data

```bash
python3 scripts/tg.py [--db PATH] [--project NAME] [--json | --brief] [--fresh] [--stale-ok] COMMAND ...
```

For an installed plugin, use `${CLAUDE_PLUGIN_ROOT}/skills/taskgraph/scripts/tg.py`. In the example, `scripts/` is relative to the skill directory. The script uses only the Python standard library (3.9 or later; a `.taskgraph.toml` needs 3.11, see [the GitHub backend](#the-github-backend)). Data lives in `$TASKGRAPH_DB`; the default is `~/.taskgraph/tasks.db`. Storage sits behind a store interface (`scripts/tgstore/`). The default store is this SQLite file, and with no `.taskgraph.toml` nothing changes for it. A project can instead live in GitHub Issues, see [the GitHub backend](#the-github-backend). `--fresh` makes a read command refresh a GitHub project first; the local store ignores it. The graph works offline. Cytoscape.js, dagre, and cytoscape-dagre (MIT) are vendored in `scripts/vendor/` and inlined.

When parsing output, pass `--json` or `--brief`. See [planning and task semantics](./planning.md) for types, dates, status, and dependency flags.

## Commands

| Command | Purpose |
|---|---|
| `add TITLE [--type T] [--parent ID] [--depends ID ...] [--blocks ID ...] [--start D] [--due D] [--promised D] [--priority P0\|P1\|P2\|P3] [--notes T] [--meta k=v ...]` | Create a task and its links. |
| `dep add TASK DEPENDS_ON` / `dep rm TASK DEPENDS_ON` | Add or remove a dependency. Taskgraph rejects cycles. |
| `ls [--status open\|in_progress\|done\|dropped\|ready\|blocked ...] [--type T ...] [--parent ID] [--search TEXT] [--owner P] [--lane L] [--team T] [--meta k=v ...] [--due-before D] [--priority P0\|P1\|P2\|P3\|none ...] [--gated] [--sort id\|due\|late\|priority] [--all-projects]` | List tasks with dates, people, and lanes. Done and dropped tasks are hidden by default; `--status dropped` lists the dropped ones. A task with open gates shows `(waiting: LABEL)`; `--gated` lists only those tasks. **1.28.0:** a task that waits for a dropped task shows `(blocked by dropped #N)`, and its JSON has `blocked_by_dropped`, the ids of those dropped blockers (`[]` when none; also in `--brief`, `show` and `snapshot`). `show` prints a `blocked: by dropped #N` line. Repeated flags accumulate. `--owner` matches owner, decider, or party. `--lane` and `--team` include inherited values. |
| `ready [--all-projects]` | List leaf tasks that can start now, by priority (P0 first, tasks without one last), then by id. |
| `show ID` | Show details, dependencies, dependents, and conflicts. |
| `start ID [--if-open]` / `done ID [--require-gates]` / `reopen ID` | Change a task's status. `start --if-open` (**new in 1.25.0**) starts the task only when its status is `open`, checked inside the store's write: a task that is done or started is left as it is (exit 0, the reply has `"if_open": "skipped"`). A plain `start` sets `in_progress` on a done task too; use `--if-open` when another command may close the task meanwhile. `done` warns on stderr about unfinished dependencies and open gates, and still marks the task done. `done` on a task that is done already keeps its `done_at`. With `--require-gates`, or `TASKGRAPH_GATES=refuse` in the environment, `done` refuses a task with open gates (exit 1, nothing changed). |
| `drop ID --why TEXT` | **New in 1.28.0.** Say that a task will not be done: the task stays, as `dropped`, with the reason. It counts as neither done nor pending and never unblocks anything: a dependency is satisfied only by `done`. Refused (exit 1, nothing changed) when `--why` is empty; when the task is not `open` or `in_progress` (a done task needs `reopen` first); when it is a summary or a milestone, whose status is derived; and while a task that is not done or dropped waits for it, directly, through a parent, or through a milestone: `#12 is needed by #15, #18: remove the dependency (tg dep rm 15 12) or drop them first`. It stores the reason as meta `dropped_why` and the time as `dropped_at`, closes the task as not planned on GitHub, and adds one result row (comment on GitHub) with the reason. `reopen` brings a dropped task back to `open` and clears both meta keys. `start` and `done` refuse a dropped task (reopen it first), and `dep add X ID` refuses when `ID` is dropped. A dropped part does not count in the rollup of its summary: the summary is done when every part that is not dropped is done, and it derives `dropped` when every part is dropped. |
| `gate ID KEY [--label TEXT] [--ref URL \| --no-ref] \| --clear` | Set, update, or clear one completion gate. See [Gates](#gates). |
| `date ID [--start D] [--due D] [--promised D] [--clear start\|due\|promised ...]` | Set or clear dates. |
| `agenda [--within DAYS] [--type T ...] [--all-projects]` | List late, at-risk, conflicting, due-soon, and chase-due items. It also lists tasks whose start dates have passed and items without dates. Under **Feeds no milestone** it lists open tasks that have no parent and block nothing, in a project that has a milestone or objective (a summary counts, an objective does not): they feed no goal, so a milestone can finish without them. |
| `settle [--dry-run]` | Store the derived status of milestones and summaries. A milestone or summary that is derived done and not stored done becomes done and carries a `settled` meta marker (on GitHub its issue closes, with one comment that lists what completed it; no second comment while the latest result is already a settle comment). A milestone closes only when its own dependencies exist and are all done, not because a parent's are. One that settle closed and that is no longer derived done reopens; a task that is done without the marker (closed by hand, or done before it gained children) is never reopened. Settle covers every project of the store, because dependencies cross projects; items carry `project`, and text names the project when it is not the current one. `--dry-run` prints what would change (`would settle ...`) and writes nothing. Prints `settled #N done (milestone: TITLE)`, `settled #N reopened`, or `nothing to settle`; `--json` gives a list. When a milestone closes while open tasks of its project feed no milestone, it also prints `warning: #N closed while open tasks feed no milestone: #A, #B`. `add`, `start`, `done`, `reopen`, `edit`, `rm`, `dep add` and `dep rm` run it on their own (under `--json` its lines go to stderr). Run it after a change made outside `tg`, such as closing an issue on GitHub. `TASKGRAPH_SETTLE=manual` in the environment turns the automatic run off, for a tool that runs `settle` itself. |
| `edit ID [--title T] [--notes N] [--type T] [--parent ID \| --no-parent] [--priority P0\|P1\|P2\|P3 \| --no-priority] [--meta k=v ...] [--unset-meta k ...]` | Edit fields. Metadata merges. Valid JSON values are parsed as JSON. |
| `rm ID [--recursive]` | Delete a task and its links. |
| `path ID` | Show the upstream chain, slack at each step, driving chain, and verdict. |
| `why ID` | Show the chains from a task to its goals, through dependencies and parents (`via`: `blocks` or `parent`). |
| `tree [ID]` / `tree --children [ID]` | Show the dependency tree from goals or the parent hierarchy. |
| `graph [--out PATH] [--all-projects] [--no-open] [--live] [--finished full\|slim]` | Create and open the interactive graph. **New in 1.26.0:** `--out -` writes the page to stdout and implies `--no-open`; `--live` marks the page live and adds the change token, so the page polls `./version` and `./data.json` of the Taskgraph app that serves it, and links to its Live and Decisions views. **New in 1.30.0:** `--finished slim`, only with `--live`, leaves the notes and most meta of done and dropped tasks out; see [finished tasks](#finished-tasks---finished). See [the JSON contract](#the-json-contract). |
| `serve [--port N] [--all-projects] [--no-open]` | Serve all projects live on `127.0.0.1` (port 0 picks a free one; the first output line is the URL). The page is the interactive graph and refreshes when the database changes. **Changed in 1.31.0:** `./` is the graph page again; `./graph`, Live, Decisions and `./api/` are gone from this server and are in the Taskgraph app. When the app holds the port, the command prints the app's URL and exits 0. |
| `changes [--since 7d\|2w\|DATE] [--all-projects]` | Show changes since a date. **1.28.0:** a task that became `dropped` is listed under Dropped, and `reopen` of a dropped task under Reopened. |
| `baseline set [--label L] [--replace]` / `baseline ls` / `baseline diff [--label L]` / `baseline rm LABEL` | Create, list, compare, or remove date snapshots. |
| `deps [--cross lane\|team\|owner\|project] [--open] [--all-projects]` | List dependency links with people, lanes, statuses, and slack. Use `--cross` to show only cross-group links and `--open` to hide completed work. |
| `report [--by lane\|team\|owner\|project] [--within DAYS] [--since 7d\|DATE] [--risks N] [--md] [--all-projects]` | Create a one-page status report. **1.28.0:** the change line and each group count dropped tasks on their own; a dropped task is not in a group's `done/total` progress. Open tasks that wait for a dropped task are listed under `Blocked by a dropped task` (`blocked_by_dropped` in the JSON, with the dropped ids on each item), so that someone removes the dependency or drops them too. |
| `load [--by owner\|team\|lane] [--weeks N] [--from DATE] [--week-hours H] [--all-projects]` | Show estimated hours, over-committed weeks, unscheduled work, and work without estimates. |
| `result add ID --status S [--kind K] [--attempt N] [--by NAME] [--key KEY] [--body TEXT \| --body-file PATH] [--summary TEXT \| --summary-file PATH]` | Add one entry to a task's result log. `S` and `K` are one word of letters, digits, `_`, or `-`. `K` defaults to `task`. Use `--body-file -` to read the body from stdin. `--summary` is a short readable text (at most 2,000 characters; tg refuses more), stored in the entry and shown by `result ls` and `show` (`summary` in `--json`). Only one of `--body-file -` and `--summary-file -` may read stdin. **New in 1.29.0:** `--key KEY` makes the add safe to repeat. A task has at most one entry per key: when it already has one, `result add` adds nothing and returns that entry with `existing: true` (`existing: false` when it added one). `KEY` is 1 to 200 characters from `A-Z a-z 0-9 : . _ -`; tg refuses others. The key is shown as `key` in `result ls`, `show --json`, `export` and the answer (`null` without a key). Without `--key` nothing changes and duplicates stay possible. On GitHub the key is in the comment's meta line, and tg reads the issue's comments from GitHub (not the cache) before it posts: it posts nothing for a complete entry, only the missing comments of a body that stopped halfway, and when two writers post the same key at once, the earliest comment of each part counts. A key that is already on GitHub with a body of another size is refused. A result of a local kind (`results.local`) checks the cache only. |
| `result ls [ID] [--kind K] [--attempt N] [--status S] [--latest] [--all-projects]` | List result entries, oldest first. Without `ID`, list the project's entries with each task's project and title. `--latest` keeps the newest match for each task. `--brief` leaves out the bodies; the summaries stay. |
| `export [--all-projects] [--out PATH]` | Export tasks, metadata, links, and results as JSON. Taskgraph has no import command. |
| `export --svg OUT.svg [--view graph\|lanes\|timeline] [--goal ID] [--width PX] [--state LINK]` | Write a view as an SVG file using a headless browser (Playwright, else Chrome, Chromium or Edge). `--view load` is an error. |
| `sync [--full]` | GitHub projects only: send deferred meta, then refresh the cache. `--full` also re-reads every task's dependencies and every comment, and drops tasks that left GitHub. The local store answers `error: tg sync: this project uses the local store; nothing to sync`. |
| `projects` | Show each project's RAG status, totals, done, dropped (**new in 1.28.0**; its own count, shown in the text only when above 0), ready, blocked, late, conflicts, at-risk milestones, and next milestone. **New in 1.26.0:** each row has `backend` (`sqlite` or `github`). |
| `version` / `graph-data [--all-projects] [--finished full\|slim\|details]` / `decisions [--since DATE]` | **New in 1.26.0.** The read commands of [the JSON contract](#the-json-contract), for the Taskgraph app. |
| `snapshot [--results open\|all] [--slim-meta K,K,...] [--full ID ...]` | **New in 1.27.0.** One read of the whole project for a caller that plans work: the live tasks, the done ones in a slim form, result rows, the ready ids, and chosen tasks in full. See [snapshot and apply](#snapshot-and-apply). |
| `apply` | **New in 1.27.0.** Reads a list of operations as JSON on stdin and runs them in order, with guards, in one write. See [snapshot and apply](#snapshot-and-apply). |

The result log is append-only. `result add` is one insert, so several writers can add to the same task at once. It does not change the task: not its status, notes, metadata, or `updated_at`, and it writes no history. Taskgraph has no command to edit or delete a single entry. On a GitHub project, an entry with a summary is posted as a comment in this order: the hidden meta line, the summary as Markdown (with `&`, `<` and `>` escaped, so that `<!--` in it cannot hide the rest of the comment), then the full body in a `<details><summary>Full result</summary>` block, inside a fenced code block (the fence is longer than any run of backticks in the body). The summary and the fence length are also in the meta line, so `result ls` returns the exact body and summary, not the rendered comment. An entry with no summary is posted as before. A body that splits into several comments shows the summary on the first only; each later comment holds `Full result (part N of M)`. A SQLite database gets the `summary` column when tg first opens it. Removing the task removes its entries. `show --json` lists the entries without bodies, `show --brief` leaves them out, and `result ls` reads them. Use this command as the one write that a background agent may make. A permission rule that allows it still lets the agent read any file it can open into the log through `--body-file PATH`, and create a database anywhere through `--db`. To narrow it, pin `--db` and allow only `--body` or `--body-file -`.

Stored statuses are `open`, `in_progress`, `done`, and `dropped` (**new in 1.28.0**). Taskgraph derives `blocked` and `ready`. Exit code 1 and an `error:` message on stderr indicate an error. Exit code 3 (new in 1.26.0) means that `TASKGRAPH_CONFIG` is set and does not list the project; see [the JSON contract](#the-json-contract). `apply` also exits 3 for a failed guard and 4 for a remote write that stopped, see [snapshot and apply](#snapshot-and-apply).

## The JSON contract

**New in 1.26.0.** Another program (the Taskgraph app) reads Taskgraph by running `tg --json` and parsing one JSON document from stdout. This section is that interface. `contract` is `1`. An additive change (a new field, a new optional flag) keeps it; a removed or renamed field, or a changed meaning, raises it. A warning goes to stderr, never into the JSON.

Call it as `[python, tg.py, "--json", "--project=NAME", COMMAND, ...]`, never through a shell, and always with `--project`, so that `tg` never runs `git rev-parse` to guess a project. The `=` form keeps a name from reading as an option. Which store `tg` opens follows from the environment: `TASKGRAPH_DB=PATH` with `TASKGRAPH_CONFIG=""` for a SQLite file (the empty value turns config discovery off), or `TASKGRAPH_CONFIG=PATH` for a project of a `.taskgraph.toml`.

| Exit | Meaning |
|---|---|
| 0 | Done. Stdout is the JSON document. |
| 1 | `error: MESSAGE` on stderr: a store error, or a failed GitHub refresh without `--stale-ok`. |
| 2 | Usage error from argparse: an unknown command or flag. An older `tg` gives this for `version`. |
| 3 | `TASKGRAPH_CONFIG` is set and `--project` is not one of its projects. No store is opened and nothing is read or written. Before 1.26.0 `tg` used the default SQLite database for such a project. This applies to every command. |

### Shared fields

`token` is opaque. Two equal tokens of one project mean that `graph-data` and `decisions` give the same reply; a different token may or may not mean a change. It is a hash of the store's rows (tasks with their meta and notes, dependencies, decision result rows, the counts and newest ids of events and results, baselines, and in a GitHub cache the remote conflicts, deferred meta, claims and local result positions) and of today's date, because `late_days` changes at midnight with no write. It starts with `s:` (SQLite) or `g:` (GitHub). A refresh of a GitHub cache that finds nothing new does not move it; one that changes a task, a dependency or a decision row does. `version` computes it without reading the whole model.

`store` has four fields: `backend` (`sqlite` or `github`); `stale` and `error` (see `--stale-ok`); `refreshed_at`, the UTC time of the last pull of a GitHub cache, `null` for SQLite.

`--stale-ok` (read commands only) makes a failed GitHub refresh (network, `gh` login, rate limit, a lock wait over `lock_wait`) read the cache as it is, exit 0, and report `store.stale: true` and `store.error`, the first line of the failure. An empty cache with a failed first pull still exits 1. On SQLite, and on a write command, the flag does nothing. `--fresh` still makes a read refresh first.

### `version`

```json
{"name": "taskgraph", "version": "1.26.0", "contract": 1, "project": "honest-router", "token": "g:9f2c41d0a7",
 "store": {"backend": "github", "stale": false, "error": null, "refreshed_at": "2026-12-01T09:20:04Z"}}
```

The contract check and the poll. It never calls the model reader (`load()`); it runs a few queries. On a GitHub project it opens the store like any read, so it is also the call that refreshes a cache older than `cache_ttl`.

### `projects`

The existing rows (`project`, `total`, `done`, `in_progress`, `ready`, `blocked`, `late`, `conflicts`, `at_risk`, `next_milestone`, `rag`), each with `backend`. Without a config it lists every project of the SQLite database. Under `TASKGRAPH_CONFIG` it lists the one project that `--project` names, from its own cache (exit 3 when the file does not list it).

### `graph-data [--all-projects] [--finished full|slim|details]`

The payload of the graph page (`nodes`, `edges`, `projects`, `generated_at`, `today`) with `live: true`, plus `contract`, `token` and `store`. It does not carry result bodies; `export` does, and is much larger.

#### Finished tasks: `--finished`

**New in 1.30.0.** Most of a long-lived plan is finished work, and most of its bytes are the notes and meta of those tasks. `--finished` says how a node whose `status` is `done` or `dropped` travels. Other nodes are the same in every mode.

- `full` (the default): as above.
- `slim`: the node has `"slim": true`, `"notes": ""`, and a `meta` with only the keys that the page reads outside its detail panel: `owner`, `decider`, `party`, `contact`, `lane`, `team`, `tags`, `estimate`, `chase`, `likelihood`, `impact`, `severity` and `gates`.
- `details` (`graph-data` only): not the graph, but `{"details": {"ID": {"notes": ..., "meta": ...}}, "contract", "token", "store"}` with the stored notes and the full meta of the nodes that `slim` marks, in the same scope.

### `decisions [--since DATE]`

```json
{"contract": 1, "project": "vmt", "token": "s:41c09e2b77",
 "store": {"backend": "sqlite", "stale": false, "error": null, "refreshed_at": null},
 "decisions": [
   {"id": 57, "title": "...", "status": "open", "created_at": "2026-12-02T07:52:00Z", "done_at": null, "notes": "Why this is asked.",
    "meta": {"decider": "operator", "default": "B"},
    "blocks": [{"id": 412, "title": "...", "status": "open"}],
    "rows": [{"id": 1199, "at": "2026-12-02T08:11:04Z", "status": "DECIDED", "author": "operator", "summary": "B: ...", "body": "Choice: B\n"}],
    "decided_seen_at": "2026-12-02T08:15:00Z"}]}
```

- `decisions`: every task of type `decision` in the project, by id. `--since DATE` (`YYYY-MM-DD`, `today`, or an offset such as `30d`) leaves out a done decision whose `done_at` and newest row are both before DATE; an open decision, and a done one with a newer row, stay.
- `notes`: the task's notes as stored (a string, empty when there are none). **New in 1.26.1**; an additive field, the contract stays 1.
- `meta`: the task's meta as stored. `status`: the stored status (`open`, `in_progress`, `done` or `dropped`).
- `blocks`: the unfinished tasks that wait on the decision through effective dependencies (a child waits for what its parent waits for), directly or through other tasks, in breadth-first order.
- `rows`: the decision's result rows of kind `decision`, oldest first, in the order `result ls` gives (on a GitHub cache a local row sorts after the remote row it followed).
- `decided_seen_at`: the newest time of the history rows for `meta.decided_seen` on the task, or `null`. On a GitHub cache each cache records the change when it pulls it, so the time is when this cache saw it, and it is `null` when the cache was built after the change.

### Snapshot and apply

**New in 1.27.0.** A tool that starts one `tg` process for every read and every write (the Agentic Team Manager did) can read a project with one call and write a group of changes with one call. Both are `--json` commands and answer with one JSON document. The tool starts `tg` itself, never through a shell, as for the rest of this contract.

#### `snapshot [--results open|all] [--slim-meta K,K,...] [--full ID ...] [--fresh]`

```json
{"contract": 1, "token": "s:41c09e2b77", "store": {"backend": "sqlite", "stale": false, "error": null, "refreshed_at": null},
 "tasks": [ ... ], "slim": [ ... ], "results": {"57": [ ... ]}, "ready": [412, 413], "full": {"57": { ... }}}
```

The whole reply comes from one read transaction. `token` is read first, before the data it stands for, so a write in between makes it older than the data, never newer. `contract`, `token` and `store` are as in `graph-data`.

- `tasks`: a list, by id, of every task of the project that is not done or dropped (derived status `open`, `ready`, `blocked` or `in_progress`, as `ls` lists them). Each item has every field of `show --json`: the task, `depends_on` and `blocks` as `{id, title, status, derived_status}`, `baseline`, `claimant` on GitHub, and `results` without bodies.
- `slim`: a list, by id, of every done or dropped task of the project and of every task of another project that a task in `tasks` depends on or waits for. Each item has the fields of `show --json` except `results` and `claimant`, with `meta` cut to the keys named by `--slim-meta` (without the flag, `{}`). The derived fields (`derived_status`, `waits_for`, `depends_on` with the derived status of each dependency) are those of a full read.
- `results`: result rows by task id, with bodies. Each row has the columns of `result ls ID` (`id`, `task_id`, `at`, `status`, `kind`, `attempt`, `author`, `body`, `summary`), oldest first. With `--results open` (the default) the tasks are those of `tasks`, every task of type `decision` of the project whatever its status, and the `--full` ids. With `--results all` they are every task of the project, and the `--full` ids.
- `ready`: the ids that `ready` lists for the project, in its order.
- `full`: for each `--full` id, by id, the task as `show --json` gives it, whatever its status or project. An id that does not exist is `error: no such task: ID` (exit 1).
- `--fresh` refreshes a GitHub project first, and reads the dependencies of the `--full` tasks from GitHub, as `--fresh` does for the single commands.

#### `apply`

`apply --json` reads `{"ops": [ ... ]}` on stdin and runs the operations in order.

```json
{"ops": [
  {"op": "result_add", "id": 12, "kind": "decision", "status": "DECIDED", "body": "..."},
  {"op": "edit", "id": 12, "meta": {"decided_row": "@r0", "sessions": ["w-12-a2"]}, "expect": {"meta": {"sessions": ["w-12-a1"]}}},
  {"op": "start", "id": 12, "expect": {"status": ["open"]}}
]}
```

| Operation | Fields | Same as |
|---|---|---|
| `add` | `title`; `notes`, `meta` (object), `type`, `parent`, `depends` (list), `blocks` (list), `start`, `due`, `promised`, `priority` | `add` |
| `edit` | `id`; `title`, `notes`, `meta` (object, merged), `unset_meta` (list), `type`, `parent` (`null` detaches), `priority` (`null` clears) | `edit` |
| `result_add` | `id`, `status`; `kind`, `attempt`, `by`, `body`, `summary`, `key` (**new in 1.29.0**; the answer entry has `"existing": true` when the row was there) | `result add` |
| `start`, `done` | `id`; `done` also `require_gates` | `start`, `done` |
| `drop` | `id`, `why` (**new in 1.28.0**) | `drop` |
| `reopen` | `id` (**new in 1.28.0**) | `reopen` |
| `dep_add`, `dep_rm` | `task`, `depends_on` | `dep add`, `dep rm` |
| `rm` | `id`; `recursive` | `rm` |
| `gate` | `id`, `key`; `label`, `ref` (`null` clears it), `clear` | `gate` |
| `settle` | none | `settle` |

Each operation runs the code of the command of the same name, with that command's checks and refusals, and its store handling: the refresh of the named dependencies before `start`, `done` and `dep_add`, the no-refresh path for a batch whose edits set only local or deferred keys, and the queue of deferred keys. A refusal has the exit code and message of the single command, with `operation N` where the message is about the request itself, and nothing is written (see GitHub below for the one exception). A request that is not valid JSON, has an unknown operation or field, or lacks a required field is refused before anything runs (exit 1).

- **References.** A later operation may write `"@<i>"` for the task id that operation `i` (an `add`) created, and `"@r<i>"` for the row id that operation `i` (a `result_add`) created. A reference works as an id field (`id`, `task`, `depends_on`, `parent`, an item of `depends` or `blocks`), as a meta value that is exactly the reference (at any depth of a list or object; it becomes the number), and inside `notes` text (replaced where it names an earlier operation of the right kind, and left as it is otherwise). A reference that is not a valid id field is refused. On a GitHub project an added task has no number until the batch is pushed, so `"@<i>"` of an added task is refused inside a meta value or notes there; as an id it works. A `start` or `result_add` on a task added in the same batch is refused on GitHub too.
- **Guards.** An operation on one task may carry `"expect": {"status": [...], "meta": {...}}`, checked before the operation runs, against the state at that moment, including the effect of earlier operations. `status` is the stored status (`open`, `in_progress`, `done`, `dropped`), not the derived one (`ready`, `blocked`): a task that waits for an open dependency is `open` here; a string is a list of one. `meta` names keys that must hold this value now; `null` means the key is absent. When a guard fails, nothing is written and `apply` exits 3 with `{"ok": false, "index": I, "expect": {...}, "actual": {...}}` on stdout, `actual` holding the status and the named meta keys as they are. On GitHub the guards read the cache, which the batch refreshed first (a batch of only `result_add` is refreshed only when it carries an `expect`). Exit 3 is the guard code here; for the other commands it keeps its meaning above.
- **SQLite.** The batch is one transaction: all of it or none. The history has one record for each operation, as the single commands would write them (two edits of one key give two records, a `start` and a `done` give both status steps).
- **GitHub.** The edits and status changes are one write and one push plan, as one command would make. A result is a comment that is posted when its operation runs, before that write, as `result add` does, and stays on GitHub if a later operation is refused; any failure after a comment was posted (a refused guard, a refusal of a later operation, a failed push) answers on stdout with `{"ok": false, "error": ..., "index": I, "posted": [comment ids]}` (guard failures keep their own answer plus `posted`), with the exit code and the stderr message of the single command; a result of a local kind (`local_results`) is in the cache only and is never listed, and the cache shows a posted row after its next refresh. A `start` posts its claim comment while the batch runs: when the batch fails, every claim it won is given back (so other claimants are not blocked), except the claims of operations that reached GitHub in a halfway push, which are listed as `"claims": [{"task": N, "comment": ID}]`. A `settle` operation posts its "Settled done" comment before the push; it stays and is listed in `posted`. A push that stops halfway exits 4 with `{"ok": false, "error": ..., "reached": [...], "not_reached": [...], "created": {"I": NUMBER}, "applied": [...], "not_applied": [...], "posted": [...]}`: `applied` and `not_applied` are the steps of the push as the single command lists them, `not_reached` the operations (by index) that have a step in `not_applied`, `reached` the others (an operation whose effect lives in the cache only, an edit of only local or deferred keys or a result of a local kind, is never reached: the failed write rolled it back; an edit that also has a part for GitHub is reached as a whole when that part arrived, and its local and deferred keys are written again after the rollback; the same holds for an `add` that created its task, whose local keys are kept for the task number and join it at the next refresh (its deferred keys went out with its creation); an edit of a task the batch created stays not reached), and `created` the numbers of tasks that GitHub holds for `add` operations. The cache keeps nothing of the failed write, except those local and deferred keys, and the history (`changes`) has no record of the batch, as for a failed single command. After exit 4 a caller must read again with `--fresh` before it retries; `tg sync` shows what GitHub holds. A failure of a remote call that is not a push step (no `applied`, no `not_applied`) also exits 4 and counts only the posted results (not those of a local kind) as reached.
- **Answer.** On success `{"ok": true, "token": ..., "applied": [...], "changed": {"ID": task}, "ready": [...]}`. `applied` has one item per operation: `{"op": "add", "id": N}`, `{"op": "result_add", "id": N, "row": R}`, `{"op": "gate", "id": N, "cleared": true}` (`cleared` for `clear` only), `{"op": "rm", "id": N, "deleted": [...]}`, `{"op": "settle", "items": [...]}`, `{"op": "dep_add", "task": T, "depends_on": D}`, and `{"op": "edit"|"start"|"done"|"drop"|"reopen", "id": N}`. A `start` or `done` that the single command would warn about (unfinished dependencies, open gates on `done`) also has `"warnings": [text, ...]`, the list the single command prints in its JSON. `changed` holds every task that exists after the batch and whose title, notes, meta, stored status, parent, dependencies or `done_at` differ from before it (a new task counts), as `show --json` gives it; `ready` is `ready`'s list; `token` is the token of the state after the batch, as `version` gives it.
- **Settle.** After the batch, `apply` runs the automatic `settle` once, as a single `add`, `start`, `done`, `edit`, `rm`, `dep add` or `dep rm` would (not after a batch of only `result_add`, `gate` and `settle`, nor, on GitHub, of only `result_add` and edits of local or deferred keys, which the single `edit` does not settle either), unless `TASKGRAPH_SETTLE=manual` is set. Its lines go to stderr, and the tasks it changed are in `changed`.

### `graph --live --out -`

Writes the graph page to stdout (nothing else), without opening a browser. With `--live` the page data has `live: true`, `token` and `version` (both the token), so the page polls `./version` and `./data.json` of whatever serves it, and passes `?project=` on both when its own URL has one. The server's `./data.json` must carry `version` equal to the token for the page to refresh. `--finished slim` without `--live` is refused (exit 1): a saved page has no server to load the notes from. The page polls `./data.json?finished=slim`; a server that serves full data may ignore the parameter. A server that uses `--finished slim` must also answer `./details.json` (with the same `?project=`) with the `details` reply.

### Gates

A gate is a condition that blocks completion. Taskgraph does not know what it means: the owner of the gate sets and clears it (a review, a release, a sign-off). Gates live in the task's metadata under `gates`, as `{"KEY": {"label": TEXT, "ref": URL or null, "since": ISO time}}`.

- `gate ID KEY --label TEXT [--ref URL]` sets or updates the gate `KEY`. The label defaults to the key. An update keeps `since` and any field you leave out; `--no-ref` clears the ref. Setting a gate to the label and ref it already has writes nothing. A summary or milestone takes no gate, because its status is derived.
- `gate ID KEY --clear` removes it. The `gates` key goes when the last gate goes. Clearing a gate that is not set prints `#ID gate KEY not set` and exits 0, so a caller can repeat it; the JSON result has `"cleared": false` (`true` when it removed one).
- Each command changes one gate key. On one machine the write is atomic, so two writers that gate different keys do not lose each other's gates. On the GitHub backend a push merges the change key by key into the gates GitHub holds; a narrow window between reading the issue and writing it remains. `edit --meta gates=...` is refused; use `gate`. `edit --unset-meta gates` removes all gates.
- `show` lists the open gates, `ls` and the graph page show `waiting: LABEL`, and `changes` lists a gate change as `gates +KEY`, `~KEY` or `-KEY` under Gated, not under Re-scoped.
- Gates change neither `derived_status` nor `ready`. They only affect `done` (above).
- On the GitHub backend an open gate with a ref is also a visible `Waiting for: [LABEL](REF)` line in the issue body, which links the issue and the gate's ref. See [The GitHub backend](#the-github-backend).

### Priority

A task may have a priority: `P0` (highest), `P1`, `P2` or `P3`. No priority is the default and is stored as no value. Set it with `add --priority P` or `edit ID --priority P`, and clear it with `edit ID --no-priority`. Any other value is `error: priority must be P0, P1, P2 or P3`. `--meta priority=...` is refused, so that the value is always checked. It is stored as the meta key `priority`, and every JSON task object has `"priority": "P1"` or `"priority": null`; `export` carries it in `meta`.

`ls --priority P1 P2` keeps tasks with one of those priorities, and `--priority none` keeps tasks without one. `ls --sort priority` orders by priority (P0 first, then P1, P2, P3, then none), then by due date, then by id. `ready` orders by priority, then by id; with no priorities set the order is the id order. The text of `ls`, `ready`, `show` and `agenda` shows the priority where a task has one: `ls` and `ready` add a column only when a listed task has a priority, so a project without priorities prints what it always did. `changes` lists a priority change under Re-scoped, and the graph shows a `P0` to `P3` badge on the nodes that have one.

## The GitHub backend

A `.taskgraph.toml` can map a project to a GitHub repository, so people and several machines share one plan. A project that the file does not name, and every project when there is no file, keeps using the local SQLite file. Commit the file; it holds no secrets. tg calls `gh api` and stores no token (`GH_HOST` and `GH_TOKEN` pass through). Python 3.11 or later is needed when the file exists (`tomllib`); without a file, 3.9 still works.

```toml
version = 1

[projects."my-project"]            # the tg project name
backend = "github"
repo = "owner/name"
label = "taskgraph"                # optional, default "taskgraph"
cache_ttl = 30                     # optional, seconds a read may use the cache
full_every = 600                   # optional, seconds between full pulls (at least 60)
lock_wait = 30                     # optional, seconds a tg waits for another tg's refresh (at least 1)
cache = "~/.taskgraph/cache/github/owner/name.db"   # optional; a relative path is read from this file's folder, in the main checkout of a git worktree
claimant = "me@laptop"             # optional; default "<gh login>@<host>:<checkout id>"; TASKGRAPH_CLAIMANT overrides

[projects."my-project".meta]
local = ["sessions", "session", "cleanup_kept", "host_rebase", "mailbox", "mailbox_ids"]   # stay in the cache on this machine, never sent
deferred = ["tokens", "model", "started_at"]                      # sent with the next write to the same issue, or by `sync`

[projects."my-project".results]
local = ["ack", "steer"]           # result kinds kept in the cache on this machine, never posted as comments
```

The file is found through `$TASKGRAPH_CONFIG` (a path; an empty value turns it off), else the first `.taskgraph.toml` in the current folder or a parent, else the main checkout of a git worktree. `--db` does not apply to a GitHub project.

A task is an issue with the label `taskgraph`; its id is the issue number. A dependency is GitHub's "blocked by", a parent is a sub-issue, the status is open or closed plus the label `tg:in-progress` (a task closed as not planned, without `tg:removed`, is `dropped`; any other closed task is `done`), the type is a label `tg:type:<type>`, the priority is a label `tg:priority:<P>`, notes are the issue body, and other meta is a hidden JSON block at the end of the body. A result is a comment with a hidden marker. `rm` closes the issue as not planned with the label `tg:removed`. The priority is written through, never into the body: the label is the source of truth on a pull, the cached `priority` key mirrors it, and a person can set it by changing the label. A task holds at most one `tg:priority:` label; if a person adds a second, the highest counts, `show` lists a conflict, and the next `tg edit --priority` leaves one. The first write creates the four labels `tg:priority:P0` to `tg:priority:P3`.

An open gate with a ref is also shown as one visible line between the notes and the meta block, for example `Waiting for: [Review by legal](https://example.com/review/7)`, followed by a hidden `<!-- taskgraph:waiting -->` marker. A ref is any URL; when it is a GitHub URL, GitHub may show a cross-reference to the task there. tg writes the line from the `gates` meta on each body write and, when it reads the body, drops every line that ends with the marker, wherever an edit on GitHub moved it, so the line never becomes part of the notes; clearing the last gate with a ref removes it. A line whose marker a person deleted is ordinary text: it becomes part of the notes. A gate without a ref adds no line. Only an `http://` or `https://` ref becomes a link; another ref shows the label alone. An `@` in a label is followed by a zero-width joiner, so a label mentions nobody; a `#` stays as it is, so `Review #5` in a label refers to #5 in the issue's repository.

If someone closes the issue as completed outside tg, tg reads the task as done; closed as "not planned", it reads as `dropped` (before 1.28.0 it read as done). `tg drop` closes the issue as not planned, removes `tg:in-progress`, writes `dropped_why` and `dropped_at` into the meta block, and posts one comment with the reason; `tg reopen` reopens it. `tg rm` is unchanged: not planned, with `tg:removed`, and the task is gone. The close leaves a `tg:in-progress` label on the issue, and `tg gate --clear` leaves it too. Running `tg done` again is safe: it removes that label and changes nothing else (the issue stays closed and the task keeps its `done_at`). `tg done` before the close needs nothing more, because closing a closed issue is a no-op on GitHub. Either way the task ends done once, with no gate and no `tg:in-progress` label.

```mermaid
flowchart LR
  TG["tg command"] -->|"all reads"| C[("cache: SQLite, same schema")]
  TG ==>|"write-through: status, structure, notes, results of other kinds, claims"| GH[("GitHub Issues")]
  TG -->|"deferred meta"| PM[("pending rows")]
  TG -->|"local-only meta and results"| C
  GH -->|"refresh after cache_ttl: one free 304 probe, pull what changed since"| C
  PM -.->|"next write to the issue, or tg sync"| GH
```

Reads come from the cache and refresh when it is older than `cache_ttl`. A refresh makes at most two calls when nothing changed, however many tasks there are, and neither costs rate limit (both answer 304): one for the most recently updated labelled issue (`sort=updated&per_page=1`, with the stored ETag) and one for the newest comment of the repository. A created, edited, closed, reopened or relabelled issue, and a new comment, move `updated_at`, so the first probe answers 200; the refresh then pulls only the issues updated since the last pull (`since=`, from the server's clock at the last probe minus 5 s, never the local clock) and merges them. Only the first pull, a pull after `full_every`, and `tg sync --full` walk every page, and only they find what no `updated_at` shows: an issue that lost the label (it leaves the `labels=` listing, and the newest-issue probe sees it only when that issue was the newest), a deleted or transferred issue, and a dependency or sub-issue change on its own (GitHub does not move `updated_at` for it). Those show within `full_every` (default 10 minutes) or at once after `tg sync --full`. **New in 1.24.0:** before, a dependency change made elsewhere showed within `cache_ttl`; now `ready` and `ls` may show it up to `full_every` late. The commands that validate against dependencies do not wait: `start`, `done` and `dep add` (and any command with `--fresh`, such as `show --fresh`, which agentic-team's `launch` uses) first read the dependencies of the tasks they name in one GraphQL call and merge them into the cache. `start` refuses a task that has gained an unfinished blocker this way, `done` warns as it always does, and `dep add` checks the cycle against the fresh edges of both tasks. Right after an update, the probe stays unconditional for 5 s, so an edit in the same second as the newest one is not missed. With `TASKGRAPH_DEBUG=1`, a line `tg: refresh stopped at the probe`, `pulled the issues updated since the last pull` or `walked every page` says which path a refresh took. A tg that waits for the cache lock and finds that a refresh that began after it was asked has finished uses that cache instead of refreshing again; a waiter whose other refresh failed refreshes itself; the wait ends with an error after `lock_wait` seconds. Every write command refreshes first, validates against the fresh cache, sends the change to GitHub, and only then commits; if GitHub refuses, nothing changes in the cache and the error says what GitHub already applied. GitHub wins for every shared field. History for `changes` and `report` starts at the first pull on a machine, and baselines stay on the machine.

A result of a kind under `results.local` stays in this machine's cache and is never posted as a comment, so it costs no API call: GitHub's secondary rate limit on creating comments is shared by every process on one `gh` login. `result add` checks the task in the cache (refreshing it only when the task is not there), and `result add`, `result ls`, `show` and `export` show the row like any other. Any kind name may be listed; a kind that tg does not know is allowed. A local row's id is above 10^15 (the first is 1000000000000001) and counts up on each machine; GitHub comment ids are far below that, and a comment id in that range stops tg with an error rather than mixing the two. Among the oldest-first results, a local row sorts right after the newest result the cache held when it was added, so the rows that one machine adds read back in the order it added them; a comment from another machine that the cache had not pulled yet sorts after it. A refresh, `sync --full` included, replaces only the rows that came from GitHub. Like local meta, a local row exists only in this cache: other machines and people never see it, and it is gone when the cache is deleted or on a new machine, and with its task when the task leaves the cache. A project on the local SQLite store has no `.taskgraph.toml` entry: every result is local there and nothing changes.

Limits: dependencies cannot cross projects (one repository is one project); at most 50 blockers per task, 100 sub-issues per parent, 8 issues in a parent chain; a body above 260,000 bytes is refused (GitHub truncates silently at 262,144); a long result is split into several comments and joined when read; people can break tg's rules in the GitHub UI, and tg then shows a conflict on the task instead of failing. A meta block that tg cannot read is never overwritten: fix or delete it on GitHub. Two Managers of agentic-team must not run the same project at once (agentic-team, not tg, would treat the other machine's tasks as dead). A refresh runs under the cache lock; a write command reads GitHub, sends its change and commits without it, so a write that commits during a refresh can be shown with older GitHub data until the next refresh (at most `cache_ttl`). With any `.taskgraph.toml` present, tg needs Python 3.11, also for a project the file does not name.

### Claiming a task

`start` reads GitHub, never the cache. The lowest unvoided claim comment wins; a loser exits 1 with `error: #N is claimed by <claimant>`.

```mermaid
flowchart TD
  S["tg start N"] --> R["read the comments of N"]
  R --> U{"unvoided claims?"}
  U -->|none| P
  U -->|some| F["read the issue: a claim is stale when it is older than 60 s and the issue has no tg:in-progress label, or is closed after the claim"]
  F --> M{"lowest claim left, after voiding stale ones and my own claims of 60 s or more"}
  M -->|"mine, younger than 60 s"| H["held: add the label if it is missing; exit 0"]
  M -->|"another claimant's"| X["exit 1: claimed by ..."]
  M -->|"none"| P["post one comment: void markers, then my claim"]
  P --> D["read again: is the lowest unvoided claim mine?"]
  D -->|no| L["lost: delete my comment, or keep only its void markers; exit 1"]
  D -->|yes| W["wait 1.1 s, read again: still mine?"]
  W -->|no| L
  W -->|yes| T{"more than 30 s since my comment?"}
  T -->|yes| G["give up like a loss; exit 1: claim took too long"]
  T -->|no| A["PATCH the label, the state and deferred meta; exit 0"]
```

`done` and `reopen` post nothing. Without the label a claim goes stale after 60 s, and the next claimer voids it. The claim uses only the issue API; if GitHub's comment order does not hold, two claimants can both win, and `show` then reports `claim conflict`. The session that `run.py launch` starts before `tg start` is not protected by the claim.
