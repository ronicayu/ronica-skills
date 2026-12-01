# The app and the API of `tg serve`

`tg serve` serves a small app with three views, and a JSON API that two other tools can fill: a *session provider* and a *decision handler*. Taskgraph knows nothing about what they are. agentic-team supplies both (`run.py session --json` and `run.py decide`). New in 1.25.0.

| URL (relative to the page) | What it is |
|---|---|
| `./` | The app. Views by hash: `#/plan` (leads to `./graph`), `#/live`, `#/decisions`, `#/decisions/57`. `?project=NAME` picks the project; without it, the server's project. |
| `./graph`, `./data.json`, `./version` | The graph page and its data, as `./` served them before 1.25.0 |
| `./assets/<name>` | The app's hashed script and style, cached for a year |
| `./api/live`, `./api/decisions`, `POST ./api/decisions/<id>/answer` | The API below |

URLs are relative because page-gate mounts the server under a prefix. The app is built from `app/` and the bundle is committed in `scripts/web/`; Node is needed only to change the UI (`cd app && pnpm install --frozen-lockfile && pnpm build`). CI rebuilds the bundle and fails when it differs from the committed one.

## Safety

- The server binds `127.0.0.1` and answers only loopback clients. `Host` must be `127.0.0.1:PORT` or `localhost:PORT`, else 421 on every route.
- `./graph` carries a CSP too (inline script and style, no outside request, no framing). `./` carries a CSP (scripts and styles from the same origin only) and one `<meta name="tg-csrf">` tag that the server fills with a token that is new at every start. Nothing answers `OPTIONS`; there are no CORS headers.
- A POST needs: the identity proof (headers `X-Page-Gate-Login` and `X-Page-Gate-Proof`, each sent once, and the proof equal to the secret in `~/.taskgraph/gate-proof`, a file that no group or other may read: a repeated header gives `code: "identity"`, a loose file `code: "proof_mode"`, both 403), `Origin` equal to `serve.origin`, `X-Taskgraph-CSRF` equal to the token, `Content-Type: application/json`, and a body of at most 16 KiB. The login must be listed under the decision's `decider` in `~/.taskgraph/serve.toml`:

  ```toml
  [serve]
  origin = "https://host.example.ts.net"

  [deciders]
  operator = ["owner@example.com"]
  ```

  The files are read again on every request. `serve.toml` needs Python 3.11 or later; with an older Python every POST is refused.
- Opened without page-gate (`http://127.0.0.1:7777/`), every GET works. Every POST answers 403 `answer through page-gate, or run: run.py decide <id> --choice <key>`, and the cards show "Read-only here".
- Without a registered handler the decisions are read-only (Taskgraph has no answer command of its own).

## Provider registration

Taskgraph reads every `*.json` in `~/.taskgraph/providers/` (`$TASKGRAPH_PROVIDERS` overrides the folder), one per project:

```json
{
  "version": 1,
  "project": "vmt",
  "cwd": "/path/to/the/project",
  "sessions": ["/path/to/run", "session", "--json"],
  "decide": ["/path/to/run", "decide"],
  "written_by": "agentic-team 0.35.0",
  "written_at": "2026-12-02T08:10:00Z"
}
```

A file with another `version`, bad JSON, or a `sessions` command that does not exist is ignored (Live then says `no session provider for <project>`). A `decide` command that does not exist counts as no handler. Commands run with `cwd` as the working directory, without a shell, with only `PATH`, `HOME`, `LANG` and `TASKGRAPH_DB` in the environment.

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
      "model": "claude-sonnet-4-5", "profile": "default",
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
| `transcript` | `local` (a tail is given), `none` (the file is on another machine), `unreadable` |
| `tail[].kind` | `text`, `tool`, `result`, `user`, `system` |
| `manager` | Optional. Whether the Manager's inbox accepts connections, when it last drained, and how many workers are live; each value may be null. Without it the page shows "unknown". agentic-team sends `online` and `workers`, and `last_drain` as null |

The provider redacts secrets before it prints; the page shows its text as text and never as HTML. Exit 0 is success. Any other exit code, a timeout (8 s) or output that is not a JSON object shows `provider failed: <first line of stderr>` on the page. Taskgraph caches a reply for 3 s per project and task set, and runs one call per project at a time; a second poll waits for the call that runs and then uses its reply. The cache and the one-at-a-time rule are why a page that polls every 5 s costs one provider call per poll, however many tabs are open.

## Decision handler

Called as `<decide...> <id> (--choice KEY [--note-file PATH] | --custom-file PATH) --by LOGIN --via page --json [--override]`. The note and the custom text go in 0600 temporary files that Taskgraph removes afterwards; they are never in argv. The handler prints JSON and exits:

| Exit | `state` | Meaning | HTTP |
|---|---|---|---|
| 0 | `recorded` | The row is written. `delivery` is `socket`, `queued` or `failed` (`none` for an answer that the Manager or the deadline default writes, never for `--via page`); `needs_replan` is true for a custom answer | 200 |
| 3 | `already_decided` | Another answer won | 409 |
| 5 | `defaulted` | The deadline default won | 409 |
| 4 | `closed` | The decision is done with no answer, or gone | 410 |
| 2 | `refused` | Bad input, or `"reason": "identity"` when the login is not allowed | 400, or 403 for `identity` |
| other, timeout (45 s), or no JSON | `failed` | The handler may have died after it wrote the row, so `tg serve` reads the decision again. The owner's own new row: `recorded` (200, `delivery` null, `needs_replan` for a custom answer). Another answer that won: `already_decided` or `defaulted` (409, with the winner). No row: `failed`, nothing is recorded | 502 |

## HTTP API

`GET ./api/live?project=P[&task=N]` returns `{project, at, provider, error, tasks, manager?}`. `tasks` lists the in-progress tasks of `P` (type `task` or `issue`), or task `N` whatever its state, each as `{id, title, attempt, sessions}`. `provider` is `ok`, `none` (no registration) or `failed` (then `error` says why and every task has no sessions). `attempt` is the highest attempt of its sessions. `manager` is passed through from the provider.

`GET ./api/decisions?project=P` returns `{project, at, answerable, read_only, manager, open, needs_replan, history}`.

- `open`: the open decisions, sorted by deadline (overdue first, most overdue on top), a tie in the same hour by `blocks_open`, then undated ones by `blocks_open`. A decision is open while it is not done, not pending an approval and has no winning row. Each card has `id`, `title`, `lang`, `state`, `options`, `recommended`, `default`, `long_term`, `due_at`, `urgency` (`overdue`, `soon` within 24 h, `later`, `none`), `blocks` (at most 20 open tasks that wait on it, directly or through dependents), `blocks_open` (their count), `asked_by`, `context`, `evidence`, `decider`, `answerable` and `read_only`.
- `read_only` says why a card cannot be answered: `no_handler`, `no_identity`, `not_allowed`, `python` (this server runs on Python below 3.11, which cannot read `serve.toml`; the POST answers 403 `code: "python"`, and `tg serve` prints one warning at start), or `legacy` (a decision from before the card fields: no options, no `due_at`, a free-text default; answer it in the Manager session); null when it can. An approval decision lists the one implicit option `approve`, has `approval: true`, and takes no custom answer.
- `needs_replan`: decisions with a custom answer whose tasks wait for the Manager (`custom`, `answered_at`, `blocks_open`).
- `history`: decisions with a winning row in the last 30 days (and every one that waits for a re-plan), newest first. Fields: `outcome` (`answered`, `custom`, `defaulted`, `overridden`), `choice`, `label`, `custom`, `note`, `by_you`, `via`, `at`, `delivery` (meta `decided_delivery`, else null), `picked_up_at` (when meta `decided_seen` reached the row; from the change journal; on a GitHub-backed project each cache records the change when it pulls it, so the time is when that cache saw the change, and it is null when the cache was built after the change), `replanned_at`, `needs_replan`, `override`, `blocks`. `by_you` is true when the request has a valid identity and the row was written by `operator`; no login is stored in a row.
- `manager` is the last `manager` object a provider reply carried, or `{online: null, last_drain: null}`.

`POST ./api/decisions/<id>/answer` takes `{"choice": "B", "note": "..."}`, `{"choice": "custom", "custom": "..."}` (1 to 4,000 characters after trimming, no note) or either with `"override": true`. The reply is always JSON with `http_status`, `state`, `needs_replan`, `delivery`, `row`, `winner` and `message`. A refusal also has `code`: `no_identity`, `origin`, `csrf`, `not_allowed`, `no_handler`, `content_type`, `too_large`, `bad_input`. For `already_decided` and `defaulted`, `winner` is `{choice, label, custom, via, at, row}`, read from the store.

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
| `context` | Markdown subset: paragraphs, lists, code, quotes (`>`), links | the expandable context |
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
