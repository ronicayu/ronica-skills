# Spec: the Taskgraph app as a standalone app

Status: accepted by the owner, 2026-12-01, with every recommendation in section 12. Every step of section 8 is done; step 5 shipped in taskgraph 1.31.0. Input: the owner's decision of 2026-12-01 (the UI must not ship inside the
taskgraph plugin). Replaces the in-server multi-store plan of issue #183.
Builds on: [the session view and decisions spec](../../plugins/agentic-team/docs/design/session-view-and-decisions.md)
(accepted 2026-11-30). That spec stays valid for the views, the decision lifecycle and the security rules; this spec
changes only where the app lives and how it reads Taskgraph.

This spec sits at the repository root, not under a plugin, because the app sits outside `plugins/` and the change
touches the taskgraph plugin, the agentic-team plugin and the new app.

## 1. Summary

The Plan, Live and Decisions app moves out of the taskgraph plugin into `apps/taskgraph-app/` in this repository. It
is installed once on the owner's Mac, runs as the launchd service `local.taskgraph-app` on `127.0.0.1:7777`, and
stays behind page-gate's `/taskgraph/` route, which does not change. The app reads Taskgraph only by running the
installed `tg.py` with `--json`, and calls agentic-team only through the commands it already calls (`run.py session
--json`, `run.py decide`). It never imports `tgstore`.

**Key decisions.**

1. **Location: `apps/taskgraph-app/` in this repository.** Claude Code copies only `plugins/<name>/` into the plugin
   cache, so no plugin install carries the app. A separate repository would split every contract change across two
   repositories and two CI runs (section 3).
2. **Install: a versioned copy, not the marketplace clone in place.** `install.sh` copies the app from a checkout into
   `~/.taskgraph/app/versions/<version>/` and points `~/.taskgraph/app/current` at it. A marketplace refresh then never
   changes the running code, and a rollback is one symlink (section 3.3).
3. **Four read commands form the contract.** `tg --json version`, `projects`, `graph-data` and `decisions`, plus
   `tg graph --live --out -` for the graph page. `version` reports contract version 1 and a cross-process change token.
   Everything that needs Taskgraph's graph rules (derived status, effective dependencies, `blocks`) stays in `tg`;
   everything that is presentation (card fields, sorting, urgency, identity) moves to the app (section 4).
4. **One path for every store.** For each project the app runs `tg` with that project's environment:
   `TASKGRAPH_DB=<path>` and `TASKGRAPH_CONFIG=""` for the default SQLite store, `TASKGRAPH_CONFIG=<path>` for a project
   in a `.taskgraph.toml`. The provider and the handler get the same variables (section 5).
5. **GitHub refresh stays inside `tg`.** The app never passes `--fresh`. `tg` refreshes a cache at most once per
   `cache_ttl` with the 1.24.0 probe (two conditional calls when nothing changed). With the new `--stale-ok`, a failed
   refresh serves the cache and reports `store.stale` (section 4.6).
6. **`tg serve` becomes a minimal live graph page.** It serves `graph_template.html`, `./data.json` and `./version`,
   with no API, no POST and no React bundle. A plain Taskgraph user keeps a live graph (section 6.2).
7. **Security rules of the accepted spec carry over unchanged.** New: the app spawns `tg` with an allowlisted
   environment, accepts only config paths that the owner owns, and never spawns a process for an unknown project
   (section 7).
8. **Migration in six shippable steps.** The owner acts once: update the two plugins, run `install.sh`, and switch the
   plist. The old plist stays on disk for a rollback until step 5 (section 8).

**Versions.** taskgraph 1.26.0 (the contract), app 1.0.0, agentic-team 0.36.0, then taskgraph 1.27.0 (the UI leaves
the plugin).

## 2. Overview

```mermaid
flowchart LR
  subgraph Phone["Owner's phone or Mac"]
    B["Browser: Plan / Live / Decisions"]
  end
  subgraph Gate["page-gate 127.0.0.1:8440"]
    G["Tailscale login + passkey<br/>route /taskgraph/: post, identity"]
  end
  subgraph App["taskgraph-app 127.0.0.1:7777 (launchd)"]
    H["HTTP handler<br/>Host check, CSP, CSRF, identity map"]
    SRC["sources<br/>default store, registrations, serve.toml"]
    C["tg client<br/>cache, single-flight, limits, timeout"]
    PR["provider and handler runner"]
  end
  subgraph Plugin["taskgraph plugin (installed copy)"]
    TG["tg.py --json<br/>version, projects, graph-data, decisions"]
  end
  subgraph AT["agentic-team (per project)"]
    S["run.py session --json"]
    D["run.py decide"]
  end
  DB[("~/.taskgraph/tasks.db<br/>SQLite")]
  CA[("GitHub cache<br/>~/.taskgraph/cache/github/...")]
  GH[("GitHub Issues")]
  REG["~/.taskgraph/providers/*.json<br/>~/.taskgraph/serve.toml"]
  B -->|"HTTPS"| G -->|"GET, POST + X-Page-Gate-*"| H
  H --> SRC
  SRC -->|"read"| REG
  H --> C
  H --> PR
  C -->|"argv, env: TASKGRAPH_DB or TASKGRAPH_CONFIG"| TG
  PR -->|"stdin JSON"| S
  PR -->|"argv"| D
  TG --> DB
  TG --> CA
  CA <-->|"refresh after cache_ttl, writes"| GH
  S --> TG
  D --> TG
  S -.->|"writes registration"| REG
```

What changes against the accepted spec (its section 3): the box "tg serve" becomes "taskgraph-app", and the arrow
`H --> DB` becomes `C --> TG`. The app holds no database connection.

## 3. Location and packaging

### 3.1 Where the code lives

| Option | For | Against |
|---|---|---|
| **`apps/taskgraph-app/` in this repository** (recommended) | A contract change, its `tg` tests and the app tests land in one PR and one CI run. The e2e test runs the real `tg` and the real `run.py` from the same commit. No second repository to clone, release or give access to | The marketplace clone (`~/.claude/plugins/marketplaces/ronica-skills/`, a full `git clone`) also holds `apps/`, about 1 MB. It is one copy per machine, never per project |
| A separate repository | Its own history and releases | Every contract change needs two PRs in a fixed order and a version matrix. The e2e test must pin a taskgraph commit. Work in two repositories needs two sessions |

**How plugins are copied, verified on 2026-12-01.** `.claude-plugin/marketplace.json` sets `"pluginRoot": "./plugins"`
and `"source": "taskgraph"`. The installed copy `~/.claude/plugins/cache/ronica-skills/taskgraph/1.23.0/` holds `model/` and
`skills/`: the plugin directory, nothing above it. The marketplace clone is a normal git
clone of `git@github.com:ronicayu/ronica-skills.git` on `main`. So a directory outside `plugins/` reaches the
marketplace clone and never a plugin install. `scripts/validate.sh` check 6 looks only under `plugins/`, so `apps/`
needs no marketplace entry.

### 3.2 Layout

```text
apps/taskgraph-app/
  VERSION                     1.0.0
  CHANGELOG.md
  README.md                   install, update, rollback, configuration
  docs/api.md                 HTTP API, provider and handler protocols, decision card fields (from serve-api.md)
  server/
    taskgraph-app             entry script: python3.11 taskgraph-app --port 7777
    taskgraph_app/
      http.py                 the handler (from make_handler in tg.py)
      api.py                  decisions, live, answer (from tgserve/api.py)
      providers.py            registrations, provider runner, handler runner (from tgserve/providers.py)
      sources.py              project discovery and duplicate rules (from stores.py on serve-multi-store)
      tgclient.py             new: runs tg, cache, single-flight, limits, timeouts, contract check
  web/                        the React source (from plugins/taskgraph/skills/taskgraph/app/)
  dist/                       the built, committed bundle (from scripts/web/)
  tests/                      pytest: fake tg, real tg, real run.py
  install/
    install.sh
    local.taskgraph-app.plist.in
```

The bundle stays committed under `dist/`, as the accepted spec decided for `scripts/web/` (its section 10.2): the
install needs no Node, and the CI job checks that the bundle is what the source builds.

### 3.3 Install, update, run

**Install** (once, by the owner):

```bash
~/.claude/plugins/marketplaces/ronica-skills/apps/taskgraph-app/install/install.sh
```

`install.sh`:

1. Finds Python 3.11 or later (`TASKGRAPH_APP_PYTHON`, then `/opt/homebrew/bin/python3.11`, then `python3` when it is
   3.11 or later). It stops with a message when there is none.
2. Copies `VERSION`, `server/` and `dist/` from the checkout it runs from into
   `~/.taskgraph/app/versions/<version>-<short commit>/` (mode 0700 folders), and points the symlink
   `~/.taskgraph/app/current` at it. It keeps the last three versions.
3. Writes `~/Library/LaunchAgents/local.taskgraph-app.plist` from the template when it is missing or differs, and
   prints the two `launchctl` lines to run. It never runs `launchctl bootout` on `local.taskgraph-serve` itself.
4. Runs `current/server/taskgraph-app --check`: it resolves `tg`, runs `tg --json version`, lists the projects it
   finds, and prints one line per problem (old contract, missing `gh`, unreadable config).

**The plist.**

```xml
<key>Label</key><string>local.taskgraph-app</string>
<key>ProgramArguments</key>
<array>
  <string>/opt/homebrew/bin/python3.11</string>
  <string>/Users/ronica/.taskgraph/app/current/server/taskgraph-app</string>
  <string>--port</string><string>7777</string>
</array>
<key>EnvironmentVariables</key>
<dict>
  <key>PATH</key><string>~/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  <key>LANG</key><string>en_US.UTF-8</string>
</dict>
<key>WorkingDirectory</key><string>/Users/ronica/.taskgraph/app</string>
<key>RunAtLoad</key><true/>
<key>KeepAlive</key><true/>
<key>ThrottleInterval</key><integer>15</integer>
<key>StandardOutPath</key><string>/Users/ronica/.taskgraph/app/app.log</string>
<key>StandardErrorPath</key><string>/Users/ronica/.taskgraph/app/app.log</string>
```

`PATH` must hold `/opt/homebrew/bin`, because a GitHub project needs `gh`. Today's plist sets no
`EnvironmentVariables`, so launchd's default `PATH` (`/usr/bin:/bin:/usr/sbin:/sbin`) has no `gh`. launchd sets `HOME`
for a LaunchAgent, and `gh` finds its login there. A token works too: `GH_TOKEN` in `EnvironmentVariables`.

**Update.** Claude Code updates the marketplace clone. The owner (or the Manager, on her word) runs `install.sh` again
and then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The running app never changes under a marketplace
refresh. **Rollback:** `install.sh --rollback` points `current` at the previous version and prints the kickstart line.

**Python.** The app needs Python 3.11 (`tomllib` for `serve.toml`). It runs `tg` with its own interpreter by default,
because `tg` also needs 3.11 when a `.taskgraph.toml` is present. The `python` read-only reason of the accepted spec
goes away.

**Where the app finds `tg`.** In this order, first hit wins:

1. `[app] tg` in `~/.taskgraph/serve.toml`;
2. `$TASKGRAPH_TG`;
3. the `taskgraph@ronica-skills` entry in `~/.claude/plugins/installed_plugins.json`, user scope first (the rule of
   agentic-team's `tg-path.sh`);
4. `plugins/taskgraph/skills/taskgraph/scripts/tg.py` in the marketplace clone.

The app then checks the contract (section 4.2). It does not fall through to the next candidate when the contract is
old: it shows the problem, because the owner's agents write with the registry copy, and the app must read with the
same code. Today the registry names taskgraph 1.23.0 while the service runs 1.25.0 from the marketplace clone; with
this rule the app would say "taskgraph 1.23.0 at <path> has no `tg --json version`: run `claude plugin update
taskgraph@ronica-skills`".

**Where the app finds `run.py`.** Only in the registration files, as today: the absolute `sessions` and `decide`
commands that `run.py` writes and refreshes.

**App settings** go in the existing `~/.taskgraph/serve.toml`, one new table:

```toml
[app]
tg = "/path/to/tg.py"          # optional
python = "/opt/homebrew/bin/python3.11"   # optional, for tg; default: the app's own interpreter
default_db = "~/.taskgraph/tasks.db"      # optional
```

## 4. The contract between the app and Taskgraph

### 4.1 Rules

- The app calls `tg` as `[python, tg.py, "--json", "--project=<name>", <command>, ...]`, never through a shell. It
  always passes `--project`, so `tg` never runs `git rev-parse` to guess one. The `=` form keeps a name from reading as
  an option.
- The app never passes `--fresh` and never runs a write command. Every write goes through `run.py decide`.
- One JSON document on stdout. A warning goes to stderr, as `auto_settle` already does under `--json`.
- Exit codes:

| Exit | Meaning | The app does |
|---|---|---|
| 0 | Done; stdout is the JSON document | Use it |
| 1 | `error: <message>` on stderr (a store error, a failed refresh without `--stale-ok`) | Keep the last good reply; set `store.stale`; log the first stderr line |
| 2 | Usage error from argparse: an unknown command or flag | Treat as "contract too old" |
| 3 (new) | `TASKGRAPH_CONFIG` is set and `--project` is not one of its projects | Mark the project `error: not in <config>`; read nothing |

Exit 3 closes a silent fallback that exists today: `tgstore.open_store` returns the SQLite store whenever a
`.taskgraph.toml` does not list the project. Under the app, that would read, and under a handler would write, the
default `tasks.db` for a stale registration.

### 4.2 `tg --json version`

The contract check and the poll. It must not call `load()`: it runs a few `SELECT MAX(...)` queries. It opens the store
like any read, so on a GitHub project it is also the call that refreshes the cache when it is older than `cache_ttl`.

```json
{
  "name": "taskgraph",
  "version": "1.26.0",
  "contract": 1,
  "project": "honest-router",
  "token": "g:9f2c41d0a7",
  "store": {"backend": "github", "stale": false, "error": null, "refreshed_at": "2026-12-01T09:20:04Z"}
}
```

| Field | Meaning |
|---|---|
| `contract` | An integer. Additive changes (a new field, a new optional flag) keep it. A removed or renamed field, or a changed meaning, raises it. The app 1.0.0 accepts exactly `1` |
| `token` | Opaque. Two equal tokens of one project mean that `graph-data` and `decisions` give the same reply. A changed token may or may not mean a change |
| `store.backend` | `sqlite` or `github` |
| `store.stale`, `store.error` | With `--stale-ok`: true and the first line of the failure when the refresh failed and the cache was read as it is |
| `store.refreshed_at` | A GitHub cache: the time of its last pull. SQLite: null |
| `store.updating` | Added by the app, never by `tg`: true when the app serves a cached reply while a newer fetch runs (section 4.9) |

**Why a new token.** `store.version()` is `PRAGMA data_version`, which moves only on one long-lived connection when
another connection commits. Each `tg` call is a new connection, so the value means nothing across calls. File times do
not work either: a GitHub cache writes `last_pull_at` at every refresh, also when nothing changed, which would make the
app fetch 3 MB every 30 s.

**What the token covers** (implementation guidance; the contract is only the equality rule above). A hash of, in one
read transaction: `MAX(id)` of `events` and of `results`; `COUNT(*)` and `MAX(updated_at)` of `tasks`; `COUNT(*)` and
the sum of `task_id * 1000003 + depends_on` of `deps`; `COUNT(*)` and `MAX(at)` of `baselines` (`baseline set` is not
in `WRITES` and journals nothing); for a cache also `COUNT(*)` of `remote_conflicts` and `pending_meta`; and today's
date, because `late_days` changes at midnight with no write. It covers the whole store, not one project; a change in
another SQLite project only causes one extra fetch. The contract test (section 9.1) runs every write command and
checks that the token moves.

**On an older `tg`** the call exits 2. The app then shows one banner on every view: "taskgraph <path> is older than
1.26.0. Run: claude plugin update taskgraph@ronica-skills". `/version` of the app answers 503.

### 4.3 `tg --json projects`

Exists today. Two changes:

- Each row gets `backend` (`sqlite` or `github`).
- Under `TASKGRAPH_CONFIG=<path>`, it lists the one project that `--project` names, from its own cache (exit 3 when
  the file does not list it). Without a config it lists every project of the SQLite store, as today.

The app reads the existing fields `project`, `total`, `done`, `in_progress`, `rag` for the switcher and ignores the
rest.

### 4.4 `tg --json graph-data [--all-projects]`

New. Exactly today's `/data.json` payload (`graph_payload` in `tg.py`: `nodes`, `edges`, `projects`,
`generated_at`, `today`, `live`), plus `contract`, `token` and `store` as in `version`. `live` is true. It replaces the
in-server `/data.json`, and the Live view's list of in-progress tasks, which it filters from `nodes` (`status`,
`type`, `project` are in every node).

`export` is not a substitute: it carries every result body (21.7 MB for the owner's store, measured 2026-12-01).

### 4.5 `tg --json decisions [--since DATE]`

New. The facts the Decisions view needs that only Taskgraph can compute or read. The app builds the cards.

```json
{
  "contract": 1,
  "project": "vmt",
  "token": "s:41c09e2b77",
  "store": {"backend": "sqlite", "stale": false, "error": null, "refreshed_at": null},
  "decisions": [
    {
      "id": 57, "title": "…", "status": "open", "created_at": "2026-12-02T07:52:00Z", "done_at": null,
      "meta": {"decider": "operator", "options": [{"key": "A", "label": "…"}], "default": "B", "due_at": "…"},
      "blocks": [{"id": 412, "title": "字幕编辑器 v2", "status": "open"}],
      "rows": [
        {"id": 1199, "at": "2026-12-02T08:11:04Z", "status": "DECIDED", "author": "operator",
         "summary": "B: 先发布，迁移下周做", "body": "Choice: B\nVia: page\nAt: 2026-12-02T08:11:04Z\n"}
      ],
      "decided_seen_at": "2026-12-02T08:15:00Z"
    }
  ]
}
```

| Field | Source in `tg` |
|---|---|
| `decisions` | Every node of type `decision` in the project. `--since DATE` leaves out a done decision whose `done_at` and newest row are both before DATE. The app passes 31 days back |
| `meta` | The node's meta, as stored |
| `blocks` | The open tasks that wait on the decision through effective dependencies, directly or through dependents, in breadth-first order (`blocked_by` in `tgserve/api.py`, which needs `waits_for` from `load()`; graph-data nodes do not carry it) |
| `rows` | The decision's result rows of kind `decision`, oldest first, in the order `result_rows` gives (local rows of a cache sort after the remote row they followed) |
| `decided_seen_at` | `MAX(at)` of the `events` rows with `field = 'meta.decided_seen'` for the node; null when none. On a GitHub cache, each cache records the change when it pulls it, so the time is when this cache saw it, and it is null when the cache was built after the change |

What moves to the app, unchanged in behaviour: `parse_body`, `row_info`, `winner_row`, `options_of`, `is_legacy`,
`due_of`, `urgency_of`, `lang_of`, `sort_key`, the 30-day history rule, `picked_up_at` (from `decided_seen_at` and
meta `decided_seen`), identity, `answerable`, `read_only` and `by_you`. The decision row format and the card meta keys
are an agreement between agentic-team and the app; their reference moves to the app's `docs/api.md`.

### 4.6 Flags shared by the four commands

- `--stale-ok` (new, read commands only): on a GitHub project, a failed refresh (network, `gh` login, rate limit, a
  lock wait over `lock_wait`) reads the cache as it is, exits 0 and sets `store.stale` and `store.error`. An empty cache
  with a failed first pull still exits 1. On SQLite the flag does nothing. The app passes it on every call.
- `--fresh` is never passed by the app. The one fresh read of a decision stays inside `run.py decide` (step 2 of
  section 7.2 of the accepted spec).

### 4.7 `tg graph --live --out -`

Exists as `tg graph --out FILE`. Two additions: `--out -` writes the page to stdout and implies `--no-open` (no
browser opens under launchd), and `--live` sets `live: true`
and adds the token, so the page polls `./version` and `./data.json`. The app serves this page at `./graph` with
today's `GRAPH_CSP`, and caches it by token. `graph_template.html`, `scripts/vendor/` and `export --svg` stay in the
plugin; the app never copies them.

The page's polls carry `?project=`. That five-line change to `graph_template.html` exists on `serve-multi-store`
(commit 4669eae) and is reused.

### 4.8 Map of every read

| The app needs | Today (in `tg serve`) | Contract |
|---|---|---|
| Project list | `SELECT DISTINCT project` on the server's connection | `projects`, per source (4.3) |
| Graph data (`./data.json`) | `graph_payload` in-process | `graph-data` (4.4) |
| Graph page (`./graph`) | `render_page` in-process | `graph --live --out -` (4.7) |
| Tasks in progress (Live) | `load()` in `Api.live` | `graph-data` nodes, cached by token |
| Decisions, their rows, `blocks` | `load()` and `result_rows` in `Api.snapshot` | `decisions` (4.5) |
| `picked_up_at` journal read | `SELECT … FROM events WHERE field = 'meta.decided_seen'` | `decisions.decided_seen_at` (4.5) |
| Change token (`./version`) | `PRAGMA data_version` on the long-lived reader | `version.token` (4.2) |
| Fresh read after a failed handler | `Api.snapshot` | `decisions` after the app drops its cache for the project |
| Store state (GitHub) | `Source.hint()` on `serve-multi-store` | `store` in every reply (4.2) |

### 4.9 Performance

**Measured on 2026-12-01**, the owner's store (1,012 tasks, 38,487 events, 4,262 results, 51 MB), Python 3.11 on the
Mac Studio:

| Call | Time | Output |
|---|---|---|
| `python3.11 -c 'print(1)'` | 0.02 s | — |
| `tg --json ls` (one project) | 0.19 s | 22 KB |
| `tg --json result ls --kind decision` | 0.26 s | 1 KB |
| `tg --json projects` | 0.29 s | — |
| `graph_payload` of all projects, in-process | 0.08 s | 3.0 MB |
| `tg --json graph --out FILE` | 0.39 s | 4.4 MB page |
| `tg --json export` | 0.43 s | 21.7 MB |

So one `tg` call costs about 0.2 to 0.4 s, almost all of it start-up, imports and `load()`. `version` skips `load()`.

**The tg client in the app.**

| Rule | Value |
|---|---|
| Cache key | (project source, command, arguments) |
| `version` | Cached 4 s per source. A Live view that polls every 5 s costs one `version` call per poll, however many tabs |
| `graph-data`, `decisions`, `graph --live` | Cached by token. Fetched again only when `version` gives a new token |
| `projects` | Cached 60 s per source; dropped when the sources change |
| Single-flight | A second request for a key that is being fetched waits for that call and uses its reply |
| Stale-while-fetching | A request that finds a cached reply for an older token gets it at once with `store.updating: true` when the new fetch has run for more than 1 s; the next poll gets the new one |
| Concurrency | At most 4 `tg` processes in all; at most 1 per GitHub project (tg holds a cache lock anyway). A queued call counts against its timeout |
| Timeouts | SQLite: 10 s. GitHub: 45 s, above `lock_wait` (30 s), because the first pull of an empty cache waits for the lock. On a timeout the app kills the process group, keeps the last good reply, and sets `store.stale` with `error: "tg timed out"` |
| After a POST | The app drops every cached reply of that project, so the card shows the new row |
| Unknown project | 404, and no process is started |

**Budget per open project**, Live view visible: one `version` call every 5 s (about 0.1 s of CPU), one provider call
every 5 s (cached 3 s, as today), and one `graph-data` call per change. Decisions view: one `version` call per 30 s
poll and one `decisions` call per change. A hidden tab makes no request (`usePoll`).

**GitHub cost stays as today.** `tg` refreshes inside `connect(mode="read")` when the cache is older than
`cache_ttl` (30 s by default), with at most two conditional requests when nothing changed, and never twice at once
(the cache lock and the `recheck` rule). The app adds no request of its own.

## 5. Projects and sources

### 5.1 Where projects come from

| Source | Gives | Read |
|---|---|---|
| The default store | Every project in `default_db` (`~/.taskgraph/tasks.db`) | `tg --json projects` with `TASKGRAPH_DB=<default_db>`, `TASKGRAPH_CONFIG=""` |
| A registration | `taskgraph_config` in `~/.taskgraph/providers/<project>.json`, written by agentic-team when `tg` finds a `.taskgraph.toml` from the project root | The app reads the TOML itself (only `[projects."NAME"]` names and `backend`) and runs `tg --json projects` per listed project |
| `serve.toml` | `[[sources]] config = "/abs/path/.taskgraph.toml"`, for a project without agentic-team | Same as a registration |

The app reads the registration folder and `serve.toml` again at most every 5 s (by modification time), so a new
project shows without a restart. A registration without `taskgraph_config` adds no source: its project is read from
the default store, and it still names that project's provider and handler.

**Reused from `serve-multi-store`** (the `Stores` class in `tgserve/stores.py`): the order of sources, the clash rule,
the "absolute path only" rule, and the one-warning-per-problem log. The per-store threads, `StoreThread` and the
in-server `refresh()` are dropped; `tg` does that work.

### 5.2 Duplicates and missing configs

| Case | Rule |
|---|---|
| Two sources list one project | Registrations first, in file-name order, then `serve.toml` in file order. The first wins. One log warning names both files |
| A configured project also has tasks in the default store | The config wins, as for `tg` itself. One log warning. The switcher shows the project once, with `backend: github` |
| The config file is missing, not absolute, not a regular file, or fails to parse | The project is listed with `error` (for example `config missing: .taskgraph.toml`) and is not read. The app never falls back to the default store for it |
| The config does not list the project | `tg` exits 3; same as above |
| A registration names no existing `sessions` command | As today: the Live view says `no session provider for <project>` |

### 5.3 Environment per project

| Variable | Default store project | Project in a `.taskgraph.toml` |
|---|---|---|
| `TASKGRAPH_DB` | `default_db` | not set |
| `TASKGRAPH_CONFIG` | `""` (turns discovery off; `find_config` honours it) | the absolute config path |
| `PATH`, `HOME`, `LANG` | from the app's environment | from the app's environment |
| `GH_*`, `GITHUB_*` | not set | passed through, so `gh` finds its login or token |
| working directory | `~/.taskgraph/app` | the config's folder |

The provider and the handler get the same table, with the registration's `cwd` as working directory, and
`CLAUDE_CONFIG_DIR` when the registration names a `claude_config_dir` (never the app's own value). This is the
`minimal_env` rule of `serve-multi-store`, with one change: the SQLite side also sets `TASKGRAPH_CONFIG=""`, so
`run.py` and the app read the same store even when the project's repository holds a `.taskgraph.toml` that does not
list it. The test-only names on that branch (`TASKGRAPH_GH*`, `FAKE_GH_STATE`) leave the production list; tests set
them through an app setting that only the test harness uses.

**Under launchd, a GitHub project needs `gh`'s login**: `HOME` (set by launchd) and `/opt/homebrew/bin` in `PATH`
(section 3.3), or `GH_TOKEN` in the plist. Without either, `tg` fails its refresh, `--stale-ok` serves the cache, and
the page shows "Out of date: <first line of the error>".

## 6. What leaves the taskgraph plugin

### 6.1 Moves to the app

| From `plugins/taskgraph/skills/taskgraph/` | To `apps/taskgraph-app/` |
|---|---|
| `app/` (React source, Vitest, Playwright, fixtures) | `web/` |
| `scripts/web/` (built bundle) | `dist/` |
| `scripts/tgserve/api.py`, `providers.py` | `server/taskgraph_app/api.py`, `providers.py`; `StoreThread` is replaced by `tgclient.py` |
| `make_handler`, `ThreadedServer`, `CSP`, `ASSET_*`, `ANSWER_PATH`, `LOOPBACK` in `tg.py` | `server/taskgraph_app/http.py` |
| `references/serve-api.md` | `docs/api.md` (protocols, HTTP API, card fields, decision rows) |
| `tests/test_serve_api.py`, `tests/fake_provider.py`, `tests/fake_handler.py` | `tests/` |
| CI job `taskgraph-ui` | CI job `taskgraph-app` (section 9.4) |
| `.gitattributes` line for `scripts/web/**` | the same rule for `apps/taskgraph-app/dist/**` |

App 1.2.0 replaced the UI described here: the projects are in a sidebar and Plan is a view of the page (`apps/taskgraph-app/README.md`, Develop).

From `serve-multi-store` the app also takes the project switcher (`TopBar.tsx`, `native-select.tsx`: a native
`<select>`, because Radix `select` writes an inline `<style>` that the CSP blocks) and the `store` hint in the views
("Out of date").

### 6.2 What `tg serve` becomes

| Option | For | Against |
|---|---|---|
| **Minimal `tg serve`** (recommended): `./` is the graph page from `graph_template.html` (live), plus `./data.json` and `./version`; no API, no POST, no bundle, no `tgserve` import | A user without agentic-team or the app still gets a live graph. `SKILL.md` already tells agents to run `serve` and hand over the URL. About 60 lines; `test_page.py` keeps covering it. The long-lived connection keeps `data_version` valid in-process | One more code path to keep |
| Remove `tg serve` | Smallest plugin | Every user loses the live graph; agents that run `serve` break |

The minimal server keeps the Host check, loopback only, `GRAPH_CSP` and `no-store`. Its default port stays 7777. When
the port is taken, `probe()` reads `/version`; when it answers `"app": "taskgraph-app"`, `tg serve` prints `already
served by the Taskgraph app at http://127.0.0.1:7777/` and exits 0, so an agent on the owner's Mac gets the app's URL.
The graph page hides its "Live · Decisions" link bar unless the payload says `app: true`, which only the app sets.

### 6.3 What stays in the plugin

`tg graph --out` (and its new `--live --out -`), `export --svg`, `graph_template.html`, `scripts/vendor/`, the four
contract commands and `--stale-ok`, `start --if-open`, and the minimal `tg serve`. `references/cli.md` documents the
contract commands and their JSON; `references/graph.md` documents the minimal serve.

### 6.4 Versions, changelog, upgrade notes

The taskgraph plugin has no CHANGELOG file; its notes live in `SKILL.md` and `references/cli.md` ("new in 1.25.0").
This change adds `plugins/taskgraph/CHANGELOG.md` with entries from 1.26.0 on, in the format of agentic-team's.

| Release | Content | Upgrade note for projects |
|---|---|---|
| taskgraph 1.26.0 | `version`, `graph-data`, `decisions`, `projects.backend`, exit 3, `--stale-ok`, `graph --live --out -`, the CHANGELOG. `tg serve` unchanged | Nothing to do |
| app 1.0.0 | The app, at the feature level of taskgraph 1.25.0 plus the project switcher and GitHub stores | Owner only: install (section 8) |
| agentic-team 0.36.0 | `taskgraph_config` in the registration (from `serve-multi-store`); `config.py check` changes (below); `test_serve_integration.py` moves to the app | Nothing to do; the next `run.py` call rewrites the registration |
| taskgraph 1.27.0 | Removes the API, the bundle, `tgserve/`, `serve-api.md`; minimal `tg serve`. `SKILL.md` (the `serve` sentence and both links to `serve-api.md`), `references/cli.md` (the `serve` row) and `references/graph.md` point at the minimal page and at the app's `docs/api.md` | Nothing to do: the plugin gets smaller. Who used `tg serve` for Live and Decisions installs the app |

1.27.0 is a minor release, not 2.0.0: every CLI command and its JSON stay as they were; only the served app leaves,
and it has one user, who moves to the app in step 4.

**agentic-team `config.py check`.** `taskgraph_app_problems()` stops testing for `tgserve/api.py`. It keeps the
`--if-open` problem (`run.py decide` needs it). It adds one **warning**, not a problem, when `tg --json version` fails
or reports a contract other than 1: "the Taskgraph app cannot read this project; update taskgraph". It adds one
**note** when `~/.taskgraph/app/current` does not exist: "the Taskgraph app is not installed; Live and Decisions are
not shown". A project works without the app, so neither fails the check. `tests/test_config.py` changes with it.

## 7. Security

Section 8 of the accepted spec applies unchanged to the app: bind `127.0.0.1` only; the Host check (421); the CSP on
`./` and `GRAPH_CSP` on `./graph`; POST only with JSON, at most 16 KiB, `Origin` equal to `serve.origin`, and the CSRF
token of the page; identity only from `X-Page-Gate-Login` with `X-Page-Gate-Proof` equal to `~/.taskgraph/gate-proof`
(0600, refused when looser); the identity map in `serve.toml`; `minimal_env` for the provider and handler; note and
custom text in 0600 temporary files, never in argv; stderr to the log, not to the page. page-gate's `/taskgraph/` route
(`post = true`, `identity = true`, upstream `127.0.0.1:7777`) stays as it is.

**New risks and their rules.**

| Risk | Rule |
|---|---|
| A config path from a registration or `serve.toml` points at a file the owner does not control | Accept it only when it is absolute, a regular file, owned by the app's user, and not writable by group or others. The same check applies to each registration file. Otherwise skip it with one log warning |
| An environment leak into `tg` | `tg` gets the allowlist of section 5.3 only, never the app's full environment, never `TASKGRAPH_TODAY` or `TASKGRAPH_PROVIDERS` |
| Option injection through a project name | Project names must match the names the sources returned; the app passes `--project=<name>`. Task ids are digits only (`[0-9]+`), as today |
| A page that makes the app spawn processes | Only known projects are read; the tg client caps processes (4 in all, 1 per GitHub project) and coalesces requests |
| A GitHub token in the environment | `GH_*` and `GITHUB_*` reach only `tg`, the provider and the handler of a GitHub project |
| A config's `cache =` points anywhere | `tg` writes its cache there as the owner. This was already true for every `tg` run in that project |

**The trust level is the same as before.** Whoever can write `~/.taskgraph/providers/` or `serve.toml` can already
make the server run any command (the `sessions` argv). The app runs as the owner, like `tg serve` did.

## 8. Migration

Each step ships on its own and leaves a working system.

| Step | What | Who | Rollback |
|---|---|---|---|
| 1 | taskgraph 1.26.0: the contract commands, exit 3, `--stale-ok`, `graph --live --out -`, contract tests on both backends, the plugin CHANGELOG. `tg serve` unchanged | Worker, PR | Revert the PR |
| 2 | `apps/taskgraph-app/` 1.0.0: code copied from the plugin and `serve-multi-store`, `tgclient.py`, `sources.py`, install script, CI job `taskgraph-app`. The plugin's copy stays | Worker, PR | Revert the PR; nothing runs the app yet |
| 3 | agentic-team 0.36.0: `taskgraph_config` in the registration; the `config.py check` changes; `test_serve_integration.py` becomes the app's end-to-end test | Worker, PR | Revert the PR |
| 4 | **The switch**: update the plugins, install the app, swap the launchd job (commands below) | **Owner** | `launchctl bootout gui/$UID/local.taskgraph-app; launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.taskgraph-serve.plist`, which works while the marketplace clone still has taskgraph 1.26.0 |
| 5 | After 7 days of the app in service: taskgraph 1.27.0 removes the UI from the plugin (section 6.1) and makes `tg serve` minimal | Worker, PR | `install.sh --rollback` for the app. The old plist no longer has its API after this step |
| 6 | Close #183 as replaced by this spec; delete the local branch `serve-multi-store` after its reused parts are merged | Manager | — |

**Step 4, what the owner runs:**

```bash
claude plugin update taskgraph@ronica-skills        # the registry copy is 1.23.0 today
claude plugin update agentic-team@ronica-skills
~/.claude/plugins/marketplaces/ronica-skills/apps/taskgraph-app/install/install.sh
launchctl bootout gui/$UID/local.taskgraph-serve
launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.taskgraph-app.plist
```

Then she opens the page through page-gate and checks: Plan, Live and Decisions of one SQLite project, the switcher
lists honest-router (GitHub), and one answer reaches `run.py record`. The old plist file stays where it is until step
5 is merged; the Manager removes it then, on her word. The `taskgraph-serve.log` in the page-gate checkout stops
growing; the new log is `~/.taskgraph/app/app.log`.

## 9. Tests and CI

### 9.1 Contract tests in taskgraph

`plugins/taskgraph/skills/taskgraph/tests/test_contract.py`, run in both matrix legs of the `taskgraph` CI job
(`--backend=sqlite` and `--backend=github-fake`):

- `version`: `contract` is 1; the JSON keys and types of section 4.2. It does not call `load()` (a patched `load`
  that raises) on the SQLite leg, and on the GitHub leg while the cache is within `cache_ttl` (a refresh journals
  through `load()`).
- The token: unchanged across two calls with no write; changed after each write command in `WRITES`, after
  `result add`, after `baseline set` and `baseline rm`, after a pull that changes a task (fake GitHub), and across
  midnight (`TASKGRAPH_TODAY`). Unchanged after a GitHub refresh that found nothing.
- `graph-data`: equal to `graph_payload` plus the three added keys.
- `decisions`: `blocks` through two levels and through a parent; `rows` in `result_rows` order with a local row;
  `decided_seen_at` from the journal; `--since` leaves out old done decisions and keeps an old one with a new row.
- `projects`: `backend`; under `TASKGRAPH_CONFIG` only the named project; exit 3 for a project the file does not list.
- `--stale-ok`: a fake GitHub that fails the probe gives exit 0, `stale: true` and the error line; without the flag,
  exit 1. An empty cache with a failed first pull: exit 1 with the flag too.
- `graph --live --out -`: a page on stdout with `live: true` and the token.
- The minimal `tg serve` (after step 5): `test_page.py` keeps its graph tests; `./api/*` and `POST` answer 404; a
  port held by a fake app `/version` gives exit 0 and the app's URL.

### 9.2 App tests

| Suite | What |
|---|---|
| `tests/test_api.py` (pytest, from `test_serve_api.py`) | Every test of the accepted spec's section 12 for the API, now against a **fake `tg`**: a script that prints fixed JSON per command, sleeps, exits 1, 2 or 3, or prints bad JSON, chosen by a variable |
| `tests/test_tgclient.py` | Cache by token; single-flight (ten threads, one process); the process caps; the timeout kills the process group and keeps the last reply; exit 2 gives the "too old" state; exit 3 gives the project error; no process for an unknown project |
| `tests/test_sources.py` | The rules of section 5.2, the ownership and mode checks of section 7, the environment table of 5.3 (a fake `tg` that prints its environment) |
| `tests/test_real_tg.py` | The app against the **real `tg.py`** of the same commit, on a temporary SQLite store and on the fake GitHub: the cards and the Live list equal what the in-plugin server gave for the same seed (a golden file made once from taskgraph 1.26.0's `tg serve`) |
| Vitest (`web/tests/`) | As in the accepted spec's 10.7, plus the switcher and the "Out of date" and "taskgraph too old" banners |
| Playwright and axe (`web/e2e/`) | As in 10.7, against the real app on `--port 0` with the real `tg`; the fixtures `seed.py`, `fake_provider.py`, `fake_handler.py` move with it |

### 9.3 End-to-end test

`apps/taskgraph-app/tests/test_e2e.py` (from agentic-team's `test_serve_integration.py`): a temporary HOME with
`gate-proof` and `serve.toml`; one SQLite project and one project on the fake GitHub (`fake_gh.py` from the taskgraph
tests), each a temporary git repository with agentic-team's real `run.py` registered (`taskgraph_config` for the
GitHub one); the app on a free port with that HOME. It checks: both projects in the switcher; Live calls `run.py
session --json` with the right environment; an answer on each project through `run.py decide` (the GitHub one closes
its issue on the fake GitHub, as `test_decide_github.py` does); the card then shows the winner; `run.py record`
prints `decided` once. `test_decide_github.py` from `serve-multi-store` (commits 00a1988 and 87c48d4) is merged
unchanged into agentic-team in step 3: it tests `run.py decide`, not the server.

### 9.4 CI

The `taskgraph-ui` job becomes `taskgraph-app`, with `working-directory: apps/taskgraph-app/web` and
`node-version-file: apps/taskgraph-app/web/.nvmrc`. Its steps stay (frozen install, typecheck, the bundle diff against
`../dist`, the size budget, Vitest, Playwright and axe), plus one step that runs the pytest suites of 9.2 and 9.3 with
Python 3.11. The `typecheck` job adds `apps/taskgraph-app/server` to its mypy list. The job runs on changes under
`apps/taskgraph-app/`, `plugins/taskgraph/` and `plugins/agentic-team/scripts/`, because the app's tests run the real
`tg` and `run.py`.

## 10. Request flow: one page load across two projects

The owner opens Decisions of `vmt` (default SQLite store) and switches to `honest-router` (GitHub).

```mermaid
sequenceDiagram
  autonumber
  participant O as Browser
  participant A as taskgraph-app
  participant TA as tg (project vmt, SQLite)
  participant TB as tg (project honest-router, GitHub)
  participant P as run.py session --json (vmt)
  O->>A: GET ./?project=vmt
  A-->>O: index.html (CSP, CSRF meta)
  par Decisions view
    O->>A: GET api/decisions?project=vmt
    A->>A: project known? env TASKGRAPH_DB, TASKGRAPH_CONFIG=""
    A->>TA: tg --json --project=vmt version
    TA-->>A: contract 1, token t7, store sqlite
    alt token t7 is cached
      A->>A: use cached decisions
    else new token
      A->>TA: tg --json --project=vmt decisions
      TA-->>A: nodes, rows, blocks, decided_seen_at
    end
    A-->>O: cards (identity, answerable, sorting in the app)
  and Live view
    O->>A: GET api/live?project=vmt
    A->>A: in-progress tasks from cached graph-data (token t7)
    A->>P: stdin {tasks, tail, max_chars}
    P-->>A: sessions
    A-->>O: live payload
  and Project switcher
    O->>A: GET api/projects
    A->>A: cached list (60 s), one tg projects call per source
    A-->>O: vmt (sqlite), honest-router (github)
  end
  O->>A: GET api/decisions?project=honest-router
  A->>TB: tg --json --project=honest-router version (env TASKGRAPH_CONFIG=path, PATH, HOME, GH_*)
  TB->>TB: cache older than cache_ttl: probe GitHub (2 calls, 304)
  TB-->>A: token g3, store github, refreshed_at
  A->>TB: tg --json --project=honest-router decisions
  TB-->>A: nodes, rows, blocks
  A-->>O: cards with store hint
```

The three first requests share one `version` call for `vmt` (single-flight). The app's HTTP API keeps the URLs of the
accepted spec's 4.4 and 10.4, each with `?project=`, and adds `GET ./api/projects`
(`[{"name", "backend", "error"}]`). `./version` answers `{"app": "taskgraph-app", "version": <token>}`.

## 11. Reuse from `serve-multi-store`

The paused work is the local branch `serve-multi-store` (WIP tip 4669eae in `/Users/ronica/projects/ronica-skills-wt-ghfake`,
on 00a1988 and 87c48d4; never pushed; its full gate did not finish).

| Part | Fate |
|---|---|
| `taskgraph_config` in the agentic-team registration, and the rewrite rule when the key appears or goes (`run.py provider_record`, `register_provider`), with its tests in `test_session_view.py` | Reused in step 3 |
| `test_decide_github.py` (passing) | Reused unchanged in step 3 |
| Source discovery and the duplicate rules of `tgserve/stores.py` (`listed`, `sync`, the warnings) | Reused in `sources.py`, without store opening |
| `minimal_env` with `TASKGRAPH_CONFIG` in place of `TASKGRAPH_DB`, and `GH_*`/`GITHUB_*` | Reused, plus `TASKGRAPH_CONFIG=""` for SQLite; test-only names leave the production list |
| The launchd note: `HOME`, `PATH` with `/opt/homebrew/bin`, or `GH_TOKEN` | Reused in section 3.3 and the app README |
| The `stale`/`error` store hint and its "Out of date" banner | Reused; the values now come from `tg --json` (`--stale-ok`) |
| The switcher (`TopBar.tsx`, `native-select.tsx`, `switcher.spec.ts`) | Reused |
| The `picked_up_at` wording for GitHub in its `serve-api.md` | Reused in `docs/api.md` |
| The `?project=` polls in `graph_template.html` | Reused in step 1 |
| Per-store threads, `Source.refresh()`, routing of `/graph` and `/version` inside `tg serve`, the `projects` and `store` fields as built in `api.py` | Replaced |

## 12. Owner decisions

The owner accepted every recommendation on 2026-12-01.

| # | Question | Decision (as recommended) |
|---|---|---|
| O1 | App in this repository (`apps/taskgraph-app/`) or in its own repository? | This repository: one PR and one CI run per contract change |
| O2 | Run the app from a versioned copy (`install.sh`) or in place from the marketplace clone, as the plist does today? | A versioned copy: a marketplace refresh never changes the running code, and a rollback is one symlink |
| O3 | Keep a minimal `tg serve` or remove it? | Keep it minimal: plain Taskgraph users keep a live graph |
| O4 | Which `tg` does the app use: the registry copy (what agents write with) or the marketplace clone? | The registry copy, with `[app] tg` as override; an old copy shows "update taskgraph" |
| O5 | Plan view scope for the default store: all its projects in one graph (as today) or one project? | All projects of the default store, as today; a GitHub project shows alone. One `graph-data` call then serves every SQLite project |
| O6 | New launchd label `local.taskgraph-app`, or keep `local.taskgraph-serve`? | New label: the old plist stays as the rollback until step 5 |
| O7 | How long between the switch (step 4) and the removal from the plugin (step 5)? | 7 days of the app in service with no rollback |
| O8 | Keep the built bundle committed, or build at install? | Committed: the install needs no Node, and CI checks the bundle against the source |

## 13. Not verified

- **`gh` under launchd.** That `gh` reads its keychain login from a LaunchAgent with only `HOME` and `PATH` set was
  not tried; the `GH_TOKEN` fallback covers it. `install.sh --check` tests it on the Mac.
- **The token's coverage of a GitHub pull.** That every cache change that alters `graph-data` also moves one of the
  token's aggregates (in particular an edge change from `fresh_edges` or a full pull) was read from the code, not
  tested. The contract test of 9.1 must prove it before step 1 merges.
- **Plugin copy rule.** That Claude Code copies only the plugin directory was read from one installed copy
  (`taskgraph/1.23.0/` holds only `skills/`), not from Claude Code's documentation.
- **Timings** come from one run each on 2026-12-01 on the Mac Studio, with a warm file cache. A GitHub `version` call
  that refreshes was not timed.
