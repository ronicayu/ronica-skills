# Changelog

Each entry says what a version changes and, where it needs one, how to upgrade from the version before it. The newest version is first. For the current behaviour see [SKILL.md](skills/taskgraph/SKILL.md) and [the CLI reference](skills/taskgraph/references/cli.md). Entries before 1.26.0 are in git history.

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
