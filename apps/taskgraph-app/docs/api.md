# The API of the Taskgraph app

The app (`apps/taskgraph-app/`) serves four views, Plan, Live, Decisions and Settings, and a JSON API that other tools can fill: a *session provider*, a *decision handler*, a *settings command* and a *change command*. The app knows nothing about what they are. rkit supplies all four (`run.py session --json`, `run.py decide`, `config.py show --details` and `config.py set`). It reads Taskgraph only by running `tg --json` (see [How the app reads Taskgraph](#how-the-app-reads-taskgraph)) and never imports Taskgraph's code. The first version of these views shipped in Taskgraph 1.25.0 as `tg serve`; the API below is that API, plus `?project=` on every route, `./api/projects` and the `store` field.

| URL (relative to the page) | What it is |
|---|---|
| `./` | The app. Views by hash: `#/plan`, `#/plan/412`, `#/live`, `#/live/412` (one task in any state, from `./api/live?task=412`), `#/decisions`, `#/decisions/57`, `#/settings`. `?project=NAME` picks the project; without it, the first project of the list. The top bar lists every project and opens the one you pick. |
| `./graph?project=P` | The graph page of the taskgraph plugin, which the app does not link to, from `tg graph --live --out -`, with a CSP that allows its inline script and style. Cached by change token. The default store shows all its projects (as before); a GitHub project shows alone |
| `./data.json?project=P`, `./version?project=P` | What Plan and the graph page poll: `tg graph-data` (with `version` set to its token). `&finished=slim` gives `graph-data --finished=slim`, which the page asks for; `full` is the default, for a page from an older version that is still open; another value is 400, and `{"app": "taskgraph-app", "version": <token>}`. `./version` with no project only says who answers: `{"app": "taskgraph-app", "version": <token of the first project, or null>}`; `tg serve` and a second app read it when the port is taken |
| `./details.json?project=P` | `tg graph-data --finished=details`: the notes and meta that the slim page and data leave out. The graph page asks for it when a finished task is opened or searched. `&task=412` gives that task only, for the task panel of Plan |
| `./assets/<name>` | The app's hashed script and style, cached for a year |
| `./api/projects`, `./api/live`, `./api/decisions`, `POST ./api/decisions/<id>/answer`, `./api/picture`, `./api/settings` | The API below |

URLs are relative because page-gate mounts the app under a prefix. The UI is built from `web/` and the bundle is committed in `dist/`; Node is needed only to change the UI (`cd web && pnpm install --frozen-lockfile && pnpm build`). CI rebuilds the bundle and fails when it differs from the committed one.

## How the app reads Taskgraph

For each project the app runs `[python, tg.py, "--json", "--project=<name>", <command>, "--stale-ok", ...]`, never through a shell, with the environment of the project (see below), and expects one JSON document on stdout. It never passes `--fresh` and never runs a write command.

| Command | Used for |
|---|---|
| `version` | The contract check (`contract` must be `1`) and the change token. Trusted for 4 s per store |
| `projects` | The project list of the default store (`project`, `backend`; the rest is ignored). Cached 60 s, with no `version` call. Projects of a `.taskgraph.toml` are named by the file and the registration: no `tg` call lists them |
| `graph-data --finished=slim [--all-projects]` | The graph payload (`nodes`, `edges`, `projects`, `live`, ...). The Live view takes its tasks in progress from `nodes` (`project`, `status` = `in_progress`, `type` = `task` or `issue`). The default store is read with `--all-projects`, once for every project |
| `graph-data --finished=details [--all-projects]` | The notes and meta of done and dropped tasks. A request waits for the reply of the current token |
| `decisions --since DATE` | The facts of the decision cards: `id`, `title`, `status`, `created_at`, `done_at`, `meta`, `blocks` (`id`, `title`, `status`), `rows` (`id`, `at`, `status`, `author`, `summary`, `body`) and `decided_seen_at` |
| `graph --live --finished=slim --out - [--all-projects]` | The graph page |

Replies are cached by the token of `version`: a request for an older token that finds a newer fetch running for more than 1 s gets the older reply with `store.updating: true`. Identical concurrent calls share one process; at most 4 processes run in all and 1 per GitHub project; a call has 10 s (SQLite) or 45 s (GitHub) and its process group is killed on a timeout, keeping the last good reply with `store.stale`. Exit codes: 2 means the Taskgraph is too old (the app answers 503 `tg_too_old`), 3 means the project is not in its config (`project_error`), 1 keeps the last good reply and sets `store.stale` and `store.error`.

**Which `tg`.** First hit wins: `[app] tg` in `~/.taskgraph/serve.toml`, `$TASKGRAPH_TG`, the `taskgraph@ronica-skills` entry of Claude Code's plugin registry (user scope first), the marketplace clone. A file that the user does not own, that is a symlink, or that group or others can write (or whose folder they can write) is skipped with a log line. The app does not fall through when the contract is old: it says so. `[app] python` must resolve to a file that the user or root owns and that others cannot write.

**Environment per project.** `PATH`, `HOME` and `LANG` from the app; for a project of the default store `TASKGRAPH_DB=<default_db>` and `TASKGRAPH_CONFIG=""`; for a project of a `.taskgraph.toml` `TASKGRAPH_CONFIG=<path>` and the variables that start with `GH_` or `GITHUB_`. The provider and the handler get the same table. Nothing else passes, never `TASKGRAPH_TODAY` or `TASKGRAPH_PROVIDERS`.

## Projects and stores

Projects come from the default store (`[app] default_db`, default `~/.taskgraph/tasks.db`), from `taskgraph_config` in the provider registrations, and from `[[sources]]` of `~/.taskgraph/serve.toml`:

```toml
[app]
tg = "/path/to/tg.py"                    # optional
python = "/opt/homebrew/bin/python3.11"  # optional, for tg; default: the app's own interpreter
default_db = "~/.taskgraph/tasks.db"     # optional

[[sources]]
config = "/Users/me/projects/honest-router/.taskgraph.toml"
```

The files are read again when one changes, at most every 5 s. A `.taskgraph.toml` serves every `[projects."NAME"]` table it holds.

- **Order and duplicates.** Registrations first, in file-name order, then `serve.toml` in file order. The first source that lists a project wins and one warning in the log names both files. A project in a config and in the default store is served from the config, once, with `backend: github`.
- **Config files.** Accepted only when absolute, a regular file (not a symlink), owned by the user of the app, not writable by group or others, in a folder that they cannot write either (the same for registration files and for `serve.toml` itself: when it fails, its `[app]`, `[[sources]]`, `[serve]` and `[deciders]` are ignored and the log says so once). Otherwise the project of its registration is listed with `error` (`config missing: .taskgraph.toml`, `not in .taskgraph.toml`) and is not read; the app never falls back to the default store for it.
- **A registration without `taskgraph_config`** adds its project to the list (read from the default store) and names that project's provider and handler.
- **Unknown project.** A project that no source lists answers 404 `unknown_project`, and no process is started.
- **Under launchd.** The environment is minimal, so a GitHub project needs `gh` to find its login: `HOME` (set by launchd) and `/opt/homebrew/bin` in `PATH` (the plist sets it), or `GH_TOKEN` in the plist's `EnvironmentVariables`. Without a login, `tg --stale-ok` serves the cache and the page shows "Out of date: <first line of the error>". `install.sh --check` tries this.
- **The `store` field** of `./api/decisions`, `./api/live` and `./data.json`: `{"backend": "sqlite" | "github", "stale": false, "error": null, "refreshed_at": null, "updating"?: true}`. `stale` is true after a failed refresh, `error` is its first line, `refreshed_at` is the last pull of a GitHub cache, `updating` is added by the app while a newer reply is fetched. The top bar shows "Out of date" when `stale` is true.

## Safety

- The app binds `127.0.0.1` and answers only loopback clients. `Host` must be `127.0.0.1:PORT` or `localhost:PORT`, else 421 on every route.
- `./graph` carries a CSP too (inline script and style, no outside request, no framing). `./` carries a CSP (scripts and styles from the same origin only) and one `<meta name="tg-csrf">` tag that the app fills with a token that is new at every start. Nothing answers `OPTIONS`; there are no CORS headers.
- A POST needs: the identity proof (headers `X-Page-Gate-Login` and `X-Page-Gate-Proof`, each sent once, and the proof equal to the secret in `~/.taskgraph/gate-proof`, a file that no group or other may read: a repeated header gives `code: "identity"`, a loose file `code: "proof_mode"`, both 403), `Origin` equal to `serve.origin`, `X-Taskgraph-CSRF` equal to the token, `Content-Type: application/json`, and a body of at most 16 KiB. The login must be listed under the decision's `decider` in `~/.taskgraph/serve.toml`:

  ```toml
  [serve]
  origin = "https://host.example.ts.net"

  [deciders]
  operator = ["owner@example.com"]
  ```

  The files are read again on every request.
- **Local trust** (`[serve] trust_localhost`, on unless the file says `trust_localhost = false`) is the other way to POST, for the page that is opened at `http://127.0.0.1:PORT/` on the owner's own Mac. A request is local when it carries no `X-Page-Gate-Login` and no `X-Page-Gate-Proof` header, its `Host` is `127.0.0.1:PORT` or `localhost:PORT`, and, for a POST, its `Origin` is exactly `http://` plus that same `Host`. A local request is the login `[serve] local_login`, else the first `[deciders] operator`; with neither the page is read-only. Every other check applies as before: CSRF, the JSON content type, the body limit and the decider list. A request with any page-gate header is checked by page-gate rules only, with no fallback to local trust (and needs no `local_login`); `serve.origin` is needed only for those POSTs.
- Opened without page-gate (`http://127.0.0.1:7777/`), every GET works. Every POST answers 403 `answer through page-gate, or run: run.py decide <id> --choice <key>`, and the cards show "Read-only here".
- Without a registered handler the decisions are read-only (the app has no answer command of its own).
- Errors name no path and no system text. The first line of every `tg` failure goes to the log (`~/.taskgraph/app/app.log`). The page gets one fixed sentence per kind (`not in its .taskgraph.toml`, `tg failed (see the log of the app)`, `tg timed out`, too old). `store.error`, the line that `tg` reports for a failed refresh, has its absolute paths replaced by `<path>`.

## Provider registration

The app reads every `*.json` in `~/.taskgraph/providers/` (`$TASKGRAPH_PROVIDERS` overrides the folder), one per project:

```json
{
  "version": 1,
  "project": "vmt",
  "cwd": "/path/to/the/project",
  "sessions": ["/path/to/run", "session", "--json"],
  "decide": ["/path/to/run", "decide"],
  "settings": ["/path/to/config", "show", "--details"],
  "change_settings": ["/path/to/config", "set"],
  "taskgraph_config": "/path/to/the/project/.taskgraph.toml",
  "claude_config_dir": "/home/me/.claude-b",
  "written_by": "agentic-team 0.36.0",
  "written_at": "2026-12-02T08:10:00Z"
}
```

A file with another `version`, bad JSON, or a `sessions` command that does not exist is ignored (Live then says `no session provider for <project>`), and so is a file that others can write. A `decide` command that does not exist counts as no handler, and a `settings` or `change_settings` command that does not exist as none. `taskgraph_config` is optional: the absolute path of the project's `.taskgraph.toml` (rkit writes it when `tg` finds one from the project root). `claude_config_dir` is optional: the absolute path of the Claude Code config directory of the Manager (agentic-team 0.55.3 writes it when `CLAUDE_CONFIG_DIR` is set). Commands run with `cwd` as the working directory, without a shell, with the environment of the project (see [How the app reads Taskgraph](#how-the-app-reads-taskgraph)), and with `CLAUDE_CONFIG_DIR` set to `claude_config_dir` when the registration has one. The app's own `CLAUDE_CONFIG_DIR` is never passed on: one app serves projects of several accounts.

## Session provider

Called with JSON on stdin: `{"version": 1, "tasks": [412, 418], "tail": 40, "max_chars": 600}`. It prints one JSON object and exits 0:

```json
{
  "version": 1,
  "at": "2026-12-02T08:11:04Z",
  "manager": {"online": true, "last_drain": "2026-12-02T08:09:00Z", "workers": 3},
  "tasks": {
    "412": {"sessions": [{
      "id": "a1b2c3d4", "role": "worker", "attempt": 2, "name": "task-412",
      "status": "waiting_prompt", "waiting_for": "Bash: pnpm test --filter api",
      "model": "claude-sonnet-4-5",
      "started_at": "2026-12-02T07:40:12Z", "last_write": "2026-12-02T08:10:51Z", "transcript": "local",
      "tail": [
        {"at": "2026-12-02T08:10:40Z", "kind": "text", "text": "The API tests pass."},
        {"at": "2026-12-02T08:10:51Z", "kind": "tool", "tool": "Bash", "text": "pnpm test --filter api"},
        {"at": "2026-12-02T08:10:51Z", "kind": "result", "error": false, "text": "48 passed", "cut": 0}
      ],
      "skipped": {"sidechain": 3, "thinking": 2}
    }]}
  }
}
```

| Field | Meaning |
|---|---|
| `status` | `ended`, `waiting_prompt`, `waiting_answer`, `stuck`, `busy`, `quiet`, `idle` or `ghost` |
| `waiting_for` | The text of the permission prompt, `Tool: command`, or null |
| `ask`, `decision` | Optional. The ask a `waiting_answer` session waits on, and the decision that holds it; the badge links to the decision |
| `detail` | Optional one line under the card, for example the reason of an ended session |
| `proof` | Optional. The `Proof:` lines of the newest report of this session's attempt (`row`, `status`, at most 3 `items` of `kind`, `text`, `ref`; a `ref` that is too long is null). Shown as text; a `ref` is a link only when it starts with `https://`. The page embeds nothing and serves no file |
| `transcript` | `local` (a tail is given), `none` (the file is on another machine), `unreadable` |
| `tail[].kind` | `text`, `tool`, `result`, `user`, `system` |
| `manager` | Optional. Whether the Manager's inbox accepts connections, when it last drained, and how many workers are live; each value may be null. Without it the page shows "unknown". rkit sends `online` and `workers`, and `last_drain` as null |

The provider redacts secrets before it prints; the page shows its text as text and never as HTML. Exit 0 is success. Any other exit code, a timeout (8 s) or output that is not a JSON object shows `provider failed: <first line of stderr>` on the page. The app runs one call per project at a time and keeps the last reply per project and task set. A reply younger than 3 s is served as it is. One younger than 15 s is served at once and starts one call for that task set in the background, so a page that polls does not wait for the provider. With no reply younger than 15 s the request runs the call, and a second request waits for it and uses its reply. A background call that fails drops the reply, and the next request for it (within 15 s) gets the failure. No call starts without a request. The `at` of a reply says when the provider made it.

## Decision handler

Called as `<decide...> <id> (--choice KEY [--note-file PATH] | --custom-file PATH) --by LOGIN --via page --json [--override]`. The note and the custom text go in 0600 temporary files that the app removes afterwards; they are never in argv. The handler prints JSON and exits:

| Exit | `state` | Meaning | HTTP |
|---|---|---|---|
| 0 | `recorded` | The row is written. `delivery` is `socket`, `queued` or `failed` (`none` for an answer that the Manager or the deadline default writes, never for `--via page`); `needs_replan` is true for a custom answer | 200 |
| 3 | `already_decided` | Another answer won | 409 |
| 5 | `defaulted` | The deadline default won | 409 |
| 4 | `closed` | The decision is done with no answer, or gone | 410 |
| 2 | `refused` | Bad input, or `"reason": "identity"` when the login is not allowed | 400, or 403 for `identity` |
| other, timeout (120 s, `TASKGRAPH_HANDLER_TIMEOUT`; a proxy before the app must wait longer), or no JSON | `failed` | The handler may have died after it wrote the row, so the app reads the decision again. The owner's own new row: `recorded` (200, `delivery` null, `needs_replan` for a custom answer). Another answer that won: `already_decided` or `defaulted` (409, with the winner). No row: `failed`, nothing is recorded | 502 |

## Settings command

Optional. Called with nothing on stdin. It prints how the tool is set up in this project, as one JSON object, and exits 0. It must change nothing.

```json
{
  "version": 1,
  "file": ".agentic-team.toml",
  "local_file": ".agentic-team.local.toml",
  "problems": ["sessions.max_parallel must be a positive integer"],
  "sections": [{"name": "sessions", "about": "", "keys": [
    {"name": "max_parallel", "value": 4, "source": ".agentic-team.local.toml", "about": "Cap on in-flight sessions.",
     "edit": {"type": "number", "min": 1, "max": 30, "value": 4, "restore": 2}}
  ]}]
}
```

`value` is any JSON value. `source` names the file that sets the key, or is null for a default. `file` is the file that the project shares; the page names the `source` of a key only when it is another one. `about` is text in the Markdown subset. The command hides secrets before it prints. The errors of the session provider apply: another exit code, a timeout (8 s) or another shape shows `provider failed: …`.

`edit` is there only for a key that the page may change. `type` is `number` (with `min` and `max`), `switch`, `choice` (with `options`) or `model` (with `models` and `efforts`; its values are `{"model", "effort"}`, where `effort` may be null). `value` is the value as the change command takes it, and `restore` the value that comes back without the one of `local_file`; it is missing when that file does not set the key.

## Change command

Optional: `change_settings` in the registration. Called with one JSON object on stdin: `{"version": 1, "section": "sessions", "key": "max_parallel", "was": 4, "value": 6}`, or `"reset": true` instead of `value` to take the local value out. `was` is the `edit.value` that the page showed. It prints `{"state", "message"}` and exits 0 (`saved`), 2 (`refused`; the page shows `message`) or 3 (`changed`: the value is no longer `was`, and nothing was written). The command decides which keys may change and checks each value; the app passes on what the page sends.

## HTTP API

`GET ./api/projects` returns `[{name, backend, error}]`, sorted by name.

`GET ./api/live?project=P[&task=N]` returns `{project, at, provider, error, store, tasks, manager?}`. `tasks` lists the in-progress tasks of `P` (type `task` or `issue`), or task `N` whatever its state, each as `{id, title, attempt, sessions}`. `provider` is `ok`, `none` (no registration) or `failed` (then `error` says why and every task has no sessions). `attempt` is the highest attempt of its sessions. `manager` is passed through from the provider.

`GET ./api/settings?project=P` returns `{project, provider, error, file, local_file, editable, problems, sections}`: the reply of the settings command, with `provider` as in `./api/live` (`none`: the registration names no such command). The command runs at each request. `editable` is true when the registration has a `change_settings` command and the login of the request is one of `[deciders] operator`.

`POST ./api/settings?project=P` takes the body of the [change command](#change-command) without `version`, after the same checks of login, origin and page token as an answer to a decision. The login must be one of `[deciders] operator`. The reply is `{http_status, state, message}`, with `state` `saved` (200), `refused` (400, or 403 and others with a `code`), `changed` (409) or `failed` (502). The log of the app names the project and the key, not the value or the login.

`GET ./api/decisions?project=P` returns `{project, at, answerable, read_only, local_login, manager, store, projects, open, needs_replan, history}`. `projects` is the list of `./api/projects`.

- `open`: the open decisions, sorted by deadline (overdue first, most overdue on top), a tie in the same hour by `blocks_open`, then undated ones by `blocks_open`. A decision is open while it is not done, not pending an approval and has no winning row. Each card has `id`, `title`, `lang`, `state`, `options`, `recommended`, `default`, `long_term`, `due_at`, `urgency` (`overdue`, `soon` within 24 h, `later`, `none`), `blocks` (at most 20 open tasks that wait on it, directly or through dependents), `blocks_open` (their count), `asked_by`, `context`, `description`, `evidence`, `decider`, `answerable` and `read_only`. `description` is the text the card shows under the title: `context` when it is not blank, else the decision's notes (`tg --json decisions` carries them from Taskgraph 1.26.1) without the `Decided #<row>:` and `Custom answer #<row>:` blocks that `run.py decide` adds; null when nothing is left. Each `history` row has it too. `local_login` is the login of a trusted local request, else null.
- `read_only` says why a card cannot be answered: `no_handler`, `no_identity`, `not_allowed`, or `legacy` (a decision without the card fields: no options and not an approval; answer it in the Manager session); null when it can. An approval decision lists the one implicit option `approve`, has `approval: true`, and takes no custom answer.
- `needs_replan`: decisions with a custom answer whose tasks wait for the Manager (`custom`, `answered_at`, `blocks_open`).
- `history`: decisions with a winning row in the last 30 days (and every one that waits for a re-plan), newest first. A decision whose winning row has `Via: run.py` is left out until the owner overrides it: `run.py` filed it for itself (the values of the merge rules in force), and nobody answered it. Fields: `outcome` (`answered`, `custom`, `defaulted`, `overridden`), `choice`, `label`, `custom`, `note`, `by_you`, `via`, `at`, `delivery` (meta `decided_delivery`, else null), `picked_up_at` (when meta `decided_seen` reached the row; from `decided_seen_at` of `tg decisions`, the change journal; on a GitHub-backed project each cache records the change when it pulls it, so the time is when that cache saw the change, and it is null when the cache was built after the change), `replanned_at`, `needs_replan`, `override`, `blocks`. `by_you` is true when the request has a valid identity and the row was written by `operator`; no login is stored in a row.
- `manager` is the last `manager` object a provider reply carried, or `{online: null, last_drain: null}`.

An open decision and a history row carry `pictures`: the picture links of their text, and of the evidence. `GET ./api/picture?project=P&task=<id>&link=<link>` gives the file, read with the owner's `gh`. It answers only a link that stands in that decision, a file of at most 10 MB, and content that is a PNG, JPEG, GIF or WebP; anything else is 404 `no_picture`.

`POST ./api/decisions/<id>/answer?project=P` takes (task numbers repeat across stores, so the project is required) `{"choice": "B", "note": "..."}`, `{"choice": "custom", "custom": "..."}` (1 to 4,000 characters after trimming, no note) or either with `"override": true`. The reply is always JSON with `http_status`, `state`, `needs_replan`, `delivery`, `row`, `winner` and `message`. A refusal also has `code`: `no_identity`, `identity`, `proof_mode`, `origin`, `csrf`, `not_allowed`, `no_handler`, `legacy`, `project_error`, `content_type`, `too_large`, `bad_input`. For `already_decided` and `defaulted`, `winner` is `{choice, label, custom, via, at, row}`, read from the store.

## Decision card fields

Any tool may set these optional meta keys of a `decision` node; the card shows them, and the free notes stay as context.

| Key | Type | Shown as |
|---|---|---|
| `options` | list of `{"key": "A", "label": "…", "detail": "…"}`, 2 to 6 | the choices; a key is 1 to 32 letters, digits, `_` or `-` |
| `recommended` | an option key | the Recommended mark |
| `default` | an option key, or `hold` | the Default mark; `hold` shows "waits for you" |
| `long_term` | text | the Long-term right line |
| `due_at` | ISO time (no offset means local time) | the deadline; without it the end of the `decide_by` day |
| `asked_by` | `{"session": "…", "task": 412, "ask": 41}` | the Asked by line |
| `context` | Markdown subset: paragraphs, headings, lists, tables, code, quotes (`>`), links. A link to a PNG, JPEG, GIF or WebP file in a GitHub repository (`https://github.com/<owner>/<repo>/blob/<ref>/<path>`, a `<ref>` without `/`) is shown as a picture | the description under the title (about six lines, "Show more" for the rest); without it the notes of the task are the description |
| `evidence` | list of `{"label": "…", "ref": "path or URL"}` | links (a URL) or file names |
| `decider` | a key of `[deciders]` | who may answer |

Meta that the handler writes, and that the page reads: `needs_replan` (a custom answer waits for a re-plan), `decided_seen` (the highest decision row id that a Manager has read), `decided_delivery` (the `delivery` of the winning answer, written after the doorbell), `approval_state` (`pending` keeps a decision out of the inbox).

## Decision rows

The handler records each answer as a result row of kind `decision` on the decision node. The lowest row id with status `DECIDED` or `DEFAULTED` is the winner; `OVERRIDE` is a later answer that changes nothing; `REPLANNED` closes a custom answer. The body has `Choice:`, `Label:`, `Via:` (`page`, `manager`, `cli`, `default`) and `At:` at column 0, then the `Note:`, `Custom:` or `Plan:` text with every line indented by four spaces, so a line of the text never reads as a field:

```text
Choice: custom
Via: page
At: 2026-12-02T08:11:04Z
Custom:
    Neither: export read-only first.
    Answer: this line is text, not a field
```

`Choice: custom` marks the owner's own words. No login is stored in a row; the author is `operator`, `manager` or `run.py`.

## Problems

When the app cannot read Taskgraph, a GET answers with `{"http_status", "error", "message"}` and the page shows a banner:

| Status | `error` | Meaning |
|---|---|---|
| 503 | `tg_too_old` | No `tg` found, its `version` has no contract 1, or it is older than 1.30.0. `message`: `taskgraph is older than 1.30.0. Run: claude plugin update taskgraph@ronica-skills` |
| 502 | `project_error` | `tg` exits 3 (the project is not in its config), or the config cannot be used. The switcher shows the error of the last read. The body also has `projects`, so the switcher stays |
| 502 | `store_unavailable` | `tg` failed or timed out and the app has no earlier reply |
| 404 | `unknown_project` | No source lists the project |
| 400 | `bad_task` | `task` is not a number |

