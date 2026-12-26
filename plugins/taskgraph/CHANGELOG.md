# Changelog

Each entry says what a version changes and, where it needs one, how to upgrade from the version before it. The newest version is first. For the current behaviour see [SKILL.md](skills/taskgraph/SKILL.md) and [the CLI reference](skills/taskgraph/references/cli.md). Entries before 1.26.0 are in git history.

## 1.31.0

Upgrading from 1.30.2: who uses the Live or Decisions view of `tg serve` installs the Taskgraph app (`apps/taskgraph-app/install/install.sh` in this repository); it has the same views and API. The app itself needs no change. An old `local.taskgraph-serve` launchd job is no longer a way back from the app.

- **`tg serve` serves only the live graph page**, at `./`, with `./version` and `./data.json`. `./graph`, `./api/`, the answers to decisions and the built UI are removed: they have been in the Taskgraph app since 1.26.0, and this copy was no longer changed. `references/serve-api.md` is now the app's `docs/api.md`.
- **`graph --live` marks its page as the app's** (`app: true` in the data). Only that page shows the links to Live and Decisions and the Live section of a task.
- **Fixed on a phone:** a page that `graph --out` wrote showed a row with Plan, Live and Decisions links that led nowhere.
- **Fixed in the light theme:** the text of a dropped item had too little contrast (4.2:1; now above 4.5:1).
- The browser tests of the graph page now run in CI. They were skipped there without a word.

## 1.30.2

Upgrading from 1.30.1: nothing to do.

- **No git process to look for `.taskgraph.toml` in a linked worktree.** `tg` reads the main checkout's place from the files that `git worktree add` writes. It still asks git when those files do not name it plainly (a submodule, a broken link) or when `GIT_DIR`, `GIT_COMMON_DIR` or `GIT_WORK_TREE` is set.

## 1.30.1

Upgrading from 1.30.0: nothing to do.

- **Every `tg` call starts with less work.** The modules that only `serve`, `graph` and `export` need (the HTTP server and client, the browser launcher, temporary folders) are loaded when those commands run, not at every start. Measured on one machine: a `tg ls` uses about 56 ms of CPU, down from about 75 ms. No output changes.
- **No git process to look for `.taskgraph.toml` in a main checkout.** `tg` asked git for the main checkout on every call that found no config file. It now asks only inside a linked worktree (a `.git` file) or when `GIT_DIR`, `GIT_COMMON_DIR` or `GIT_WORK_TREE` is set: in a main checkout the search through the parent folders has already looked there.

## 1.30.0

Upgrading from 1.29.0: nothing to do. The Taskgraph app 1.1.0 needs this version.

- **`graph` and `graph-data` take `--finished full|slim|details`** (`details` is for `graph-data` only). `full`, the default, is the output of 1.29.0. `slim` marks each done or dropped node `"slim": true`, empties its `notes` and keeps only the meta keys that the page reads outside the detail panel. `details` gives the `notes` and `meta` of those nodes. These are additive; the contract stays 1.
- **The graph page fills slim nodes from `./details.json`** when a detail panel, a search or the Print button needs them. Static exports and `tg serve` have no slim nodes and ask for nothing.

## 1.29.0

Upgrading from 1.28.0: nothing to do. The first `tg` command that opens a SQLite database (or a GitHub cache) adds a nullable `key` column to `results` and a unique index on `(task_id, key)` where `key` is not null. It does not rebuild a table and keeps every row; old rows have no key. Agentic Team uses keyed results so that a rerun does not file a row twice.

- **`tg result add ID --key KEY ...`.** A task has at most one result row per key. A second add with the same key adds nothing and returns the first row with `existing: true`. Without `--key`, nothing changes. A key is 1 to 200 characters from `A-Z a-z 0-9 : . _ -`.
- **`apply` takes `key` on `result_add`.** The entry in the answer has `"existing": true` for a row that was there.
- **`key` is in the result JSON** of `result ls`, `show`, `export` and the add answer (`null` for a row without one).
- **SQLite.** The unique index decides a race: the writer that loses returns the winner's row.
- **GitHub.** The key is its own field (`rkey`) in the comment's meta line; a row without a key has none and reads back with `key` null. Before it posts, `tg` reads the issue's comments from GitHub, not from the cache, so a post whose answer was lost is not posted again, and a body of several comments that stopped halfway gets only its missing comments (when the comments already there differ from the new body, `tg` refuses and asks for another key). After it posts, `tg` reads the comments again: when another writer posted the same key at the same moment, the earliest comment of each part wins, and the row `tg` returns is the winner's, with `existing: true`. Reading groups the comments by key and part. A result of a local kind checks the cache.
- **The cache never loses a local row.** When a GitHub row and a local row (a `local_results` kind) have the same key, the refresh keeps the local row, stores the GitHub row without a key, and prints a warning on stderr.
- **`apply`.** An operation that returned an existing row counts as reached when a push stops halfway, and a rollback does not take it back.
- **Mixed versions.** Upgrade every host that shares a project together. A 1.28 `tg` that refreshes a cache that 1.29.0 migrated clears the cached keys (it rewrites rows without the column), and a 1.28 reader of a GitHub issue shows two comments of one key as one row with the body twice. The result JSON of 1.29.0 adds `key`; this is an additive change, so `contract` stays 1.

## 1.28.0

Upgrading from 1.27.0: the first `tg` command that opens a SQLite database (and the first that opens a GitHub cache) rebuilds the `tasks` table once, in one transaction, to allow the new status. Before it does, it copies a SQLite database to `<database>.bak-1.28.0` (for the default database, `~/.taskgraph/tasks.db.bak-1.28.0`) and keeps the copy until you delete it. When the database's folder is not writable, the copy goes to `~/.taskgraph/backups/`; when no copy can be written, the upgrade stops and the error says how to go on: make a folder writable, or set `TASKGRAPH_MIGRATE_WITHOUT_BACKUP=1` to upgrade without a copy. A GitHub cache gets no copy (a pull rebuilds it). The rebuild keeps a view or trigger that you added to the database. A second `tg` that starts at the same moment waits and then finds the work done. **Issues closed as not planned before the upgrade become `dropped` after the first pull** (the cache is read again in full), because before 1.28.0 they were read as done. A task that waits for such an issue is then blocked by a dropped task: `ls` and `show` mark it `blocked by dropped #N`, and `report` lists these tasks under their own heading, so you can remove the dependency or drop the task too. A `tg` older than 1.28.0 cannot read a task that is `dropped`, so upgrade every tool that reads the database together: upgrade Agentic Team to 0.49.0 with this version.

- **New command `tg drop ID --why TEXT`.** A task you decide not to do stays in the plan as `dropped`, with the reason (meta `dropped_why`, `dropped_at`, and a result row). It counts as neither done nor pending, and never unblocks a dependent. `drop` refuses while a task that is not done or dropped waits for it (the message lists them), refuses a summary or a milestone, and needs a reason. `reopen` brings the task back to `open` and clears both meta keys. `start` and `done` refuse a dropped task, and `dep add` refuses a dropped dependency.
- **A dropped part does not count in its summary.** A summary is done when every part that is not dropped is done, and is `dropped` when every part is dropped. `rollup` leaves dropped parts out.
- **Listings.** `ls` and `ready` hide dropped tasks as they hide done ones; `ls --status dropped` shows them. `projects` and `report` count them on their own; `changes` lists them under Dropped. The graph page shows them greyed with a `✕` mark and a Dropped status filter.
- **`apply` has the operations `drop` (`id`, `why`) and `reopen` (`id`),** with the guards of the single commands, and `expect.status` accepts `dropped`.
- **GitHub.** `drop` closes the issue as not planned, removes `tg:in-progress` and posts one comment with the reason. An issue that is closed as not planned and has no `tg:removed` label now reads as `dropped`; before, it read as done. `rm` is unchanged.
- **A dropped blocker is visible.** A task that waits for a dropped task (an issue closed as not planned on GitHub skips the check of `drop`) shows `(blocked by dropped #N)` in `ls`, a `blocked:` line in `show`, and `blocked_by_dropped` in the JSON; `report` lists these tasks under `Blocked by a dropped task`.
- **SQLite.** The `status` column accepts `dropped`. The migration keeps every row, dependency, result, event and parent link, and refuses to commit if it would break a foreign key.

## 1.27.0

Upgrading from 1.26.1: nothing to do. The Agentic Team Manager reads a project with one `snapshot` and writes with `apply`, from [the spec](../agentic-team/docs/design/board-snapshot-apply.md); it needs this version.

- **New command `tg --json snapshot [--results open|all] [--slim-meta K,K,...] [--full ID ...]`.** Reads the project in one read transaction: the live tasks, the done tasks in a slim form, result rows, the ready ids, and the tasks named by `--full`. See [snapshot and apply](skills/taskgraph/references/cli.md#snapshot-and-apply).
- **New command `tg --json apply`.** Reads `{"ops": [...]}` on stdin and runs `add`, `edit`, `result_add`, `start`, `done`, `dep_add`, `dep_rm`, `rm`, `gate` and `settle` in order, each with the checks of its single command. A later operation can use `@<i>` and `@r<i>` for what an earlier one created. An operation can carry a guard (`expect.status`, `expect.meta`); a failed guard writes nothing and exits 3. On SQLite the batch is one transaction. On GitHub the edits are one write and one push plan; a push that stops halfway exits 4 and reports which operations reached GitHub. The answer carries the token, what each operation created, every changed task and the ready ids.
- **`tg.py` is a five-line entry; the code is in `tgcli.py`.** Python caches the bytecode of the module, which saves about 24 ms of compile time at each start. A program that imported `tg` imports `tgcli`.
- **`show`, and the reads and answers of `start`, `done`, `edit`, `gate`, `date` and `add`, load only the tasks their output reads** (the task, its sub-tasks, its dependencies, its dependents and its ancestors) instead of the whole graph. The output is the same. A graph whose statuses do not settle is loaded whole.

## 1.26.1

Upgrading from 1.26.0: nothing to do.

- **`tg --json decisions` carries `notes`.** Each decision item has the task's notes (a string, empty when there are none), so the Taskgraph app can show the question's description. An additive field: the contract stays 1. The change `token` already covered the notes.

## 1.26.0

Upgrading from 1.25.0: nothing to do. This release adds the JSON contract that the Taskgraph app reads, from [the spec](../../docs/design/taskgraph-app-standalone.md). `tg serve`, the app and every existing command and its output stay as they were, apart from the two additions to `projects` and `graph` below.

- **New command `tg --json version`.** Reports the name, the version, `contract: 1`, the project, a change `token` and the `store` state. It does not read the whole model: it runs a few queries.
- **New change token.** `token` changes whenever what `graph-data` or `decisions` return changes, on SQLite and on a GitHub cache (also for dependencies that a refresh or a full pull reads from GitHub), and at midnight. A GitHub refresh that finds nothing new does not move it. `PRAGMA data_version`, which `tg serve` uses, means nothing across processes.
- **New command `tg --json graph-data [--all-projects]`.** The payload of the graph page, with `live: true`, `contract`, `token` and `store`.
- **New command `tg --json decisions [--since DATE]`.** The decision tasks of the project with their meta, the open tasks each one blocks, its decision result rows, and `decided_seen_at` from the history.
- **`projects` rows have `backend`.** Under `TASKGRAPH_CONFIG` the command lists only the project that `--project` names.
- **Exit code 3.** When `TASKGRAPH_CONFIG` names a file and `--project` is not one of its projects, `tg` exits 3 and opens no store. Before, it silently used the default SQLite database for that project, so a read or write for a stale GitHub registration went to the wrong store.
- **New flag `--stale-ok`** for read commands. A failed GitHub refresh (network, `gh` login, rate limit, lock wait) serves the cache and sets `store.stale` and `store.error`. An empty cache with a failed first pull still exits 1.
- **`graph --live --out -`.** `--out -` writes the page to stdout and implies `--no-open`. `--live` sets `live: true` and adds `token` and `version`, so the page polls `./version` and `./data.json`; the polls carry `?project=` when the page URL has one.
- **`tg serve` finds the app.** When its port answers `/version` with `"app": "taskgraph-app"`, `tg serve` prints `already served by the Taskgraph app at <url>` and exits 0 instead of failing with `port in use`.
- **A database folder that cannot be made** (`TASKGRAPH_DB` or `--db` under a file, or a folder without rights) is now `error: cannot create the folder of the database ...` and exit 1, not a traceback.
- Docs: [the JSON contract](skills/taskgraph/references/cli.md#the-json-contract).
