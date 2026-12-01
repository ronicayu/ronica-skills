# Spec: live session view and decisions inbox

Status: accepted by the owner, 2026-11-30, with every recommendation in section 13 (React UI and custom answers added after
her first review). Target: both phases ship together, in taskgraph 1.25.0 and agentic-team 0.35.0.
Moved out of the plugin (owner, 2026-12-01): see [the standalone app spec](../../../../docs/design/taskgraph-app-standalone.md).
Input: the owner's request of 2026-11-30. Mockup of the decisions page: shared separately with this spec (not in git).

## 1. Summary

We turn the Taskgraph page that `tg serve` shows into a small app with three views: **Plan** (the graph page of
today), **Live** (each task in progress, with the Claude sessions that work on it) and **Decisions** (an inbox of the
decisions that wait for the owner). Phase 2 lets the owner answer a decision on that page. The answer is recorded in
Taskgraph first. Then the page rings the Manager's inbox socket when a Manager is online. When no Manager is online, the
next `run.py record` prints `decided #N: <choice> (operator)`, and the Manager acts on it.

**Phases.**

| Phase | What ships | Writes |
|---|---|---|
| 1 | Live view (status, waiting-for, transcript tail of each session), Decisions inbox read-only, structured decision fields | none from the page |
| 2 | Answer a decision on the page; one `run.py decide` path for page, Manager and deadline default | POST through page-gate |
| 3 (outline) | Answer a permission prompt, steer a worker, stop a session: each through `run.py` | POST through page-gate |

**Key decisions.**

1. **Taskgraph stays generic.** It knows nothing about Claude. It calls two configured commands per project: a
   *session provider* (JSON in, JSON out) and a *decision handler*. agentic-team supplies both:
   `run.py session --json` and `run.py decide`.
2. **agentic-team registers itself.** `run.py` writes `~/.taskgraph/providers/<project>.json` with its own absolute
   paths, and refreshes the file on each call when the paths changed (the `manager.addr` pattern). A plugin upgrade
   never leaves a stale path, and launchd needs no plugin path.
3. **Without a handler, the page is read-only.** Taskgraph gets no built-in answer command. A plain Taskgraph user
   still answers with `tg edit --notes` and `tg done`.
4. **The result row is the record.** An answer is a Taskgraph result row of kind `decision`. The first such row
   wins. Delivery always happens after the row exists, so a delivered answer is always recorded.
5. **One path for every answer.** The page, the Manager (on the owner's word in chat) and the deadline default all go
   through `run.py decide`, under one lock per decision. The Manager stops using bare `tg done` for decisions.
6. **Decisions get structured fields.** `run.py add --type decision --meta decider=operator` requires options, a
   recommendation, a default, a `Long-term right` line and a deadline. The card renders them; free notes stay as
   context.
7. **page-gate must change for phase 2.** Today it forwards GET and HEAD only, and it strips every `Tailscale-*`
   header without adding one. Phase 2 needs a per-route POST opt-in and an identity header with a shared proof. That
   change belongs to the page-gate repository and its own session (section 8.2).
8. **UI chrome is English; decision content is shown as the Manager wrote it** (Chinese for this owner). This is open
   decision Q1.
9. **The UI is a React + shadcn/ui app.** Vite, React, TypeScript, Tailwind and shadcn/ui (Radix) live in
   `plugins/taskgraph/skills/taskgraph/app/`. The built bundle is committed under `scripts/web/`, so users need no
   Node. `tg serve` stays Python and serves the bundle and the JSON API. CI rebuilds the bundle and fails when it
   differs from the committed one (section 10).
10. **The owner can give her own answer.** Every card ends with "Other answer…". A custom answer is recorded at
    once, but the decision does not close: it moves to **needs re-plan**, and the tasks it blocks stay blocked until
    the Manager files its new plan with `run.py decide <id> --replanned`. A custom answer can change scope, and only
    the Manager can turn it into tasks (section 7.2).

## 2. Problem and goals

**Problem.** To see what a worker does, the owner opens a terminal and runs `claude agents`, `claude logs` or
`run.py status`. From a phone she cannot. Decisions reach her as notification lines, and she answers in the Manager's
chat. The answer is then typed again into `tg edit --notes` by the Manager. When the Manager is offline, the answer
waits in chat history, not in Taskgraph.

**Goals.**

| # | Outcome | Measure |
|---|---|---|
| G1 | The owner sees every running session from her phone | Each in-progress task shows its sessions and a tail no older than one poll (5 s) |
| G2 | The owner answers on the page | Decisions answered on the page, of all operator decisions answered, after two weeks: above 70% |
| G3 | No answer is lost | Answers recorded but never picked up by a Manager: 0 (checked by `record`) |
| G4 | No double answer | Decisions with two effective answers: 0 (TLA+ invariant, section 7.6) |
| G5 | A cheap page | One poll of the Live view costs at most one `claude agents` call per profile and reads at most 2 MiB of transcript per session |

**Non-goals.**

- No push transport in phase 1 or 2. The page polls. Server-sent events are a later option.
- No full transcript viewer. The tail is enough; `claude logs` and the file stay the full source.
- No write path that skips `run.py`. Taskgraph never writes a decision by itself.
- No change to the attempt lifecycle (`model/Lifecycle.tla`).
- No multi-user roles. One owner, one identity map.

## 3. Overview

```mermaid
flowchart LR
  subgraph Phone["Owner's phone or Mac"]
    B["Browser: Plan / Live / Decisions"]
  end
  subgraph Gate["page-gate 127.0.0.1:8440"]
    G["Tailscale login + passkey<br/>adds X-Page-Gate-Login + proof"]
  end
  subgraph TG["tg serve 127.0.0.1:7777"]
    H["HTTP handler<br/>Host check, CSRF, identity map"]
    P["provider runner<br/>timeout, cache"]
  end
  subgraph AT["agentic-team (per project)"]
    S["run.py session --json"]
    D["run.py decide"]
    R["run.py record"]
  end
  DB[("Taskgraph store<br/>SQLite or GitHub")]
  CA["claude agents --json --all"]
  JL["transcripts<br/>~/.claude/projects/*/*.jsonl"]
  M["Manager session<br/>inbox socket"]
  B -->|"HTTPS"| G -->|"GET, POST (phase 2)"| H
  H --> P
  P -->|"stdin JSON"| S
  P -->|"argv"| D
  S --> CA
  S --> JL
  S --> DB
  D --> DB
  D -->|"doorbell line"| M
  R -->|"decided #N"| M
  H --> DB
```

## 4. The plugin boundary

### 4.1 Provider registration

Taskgraph reads every file in `~/.taskgraph/providers/` (`$TASKGRAPH_PROVIDERS` overrides the folder). One file
per project:

```json
{
  "version": 1,
  "project": "vmt",
  "cwd": "/Users/ronica/projects/video-making-tools",
  "sessions": ["/Users/ronica/.claude/plugins/cache/ronica-skills/agentic-team/0.35.0/scripts/run", "session", "--json"],
  "decide": ["/Users/ronica/.claude/plugins/cache/ronica-skills/agentic-team/0.35.0/scripts/run", "decide"],
  "written_by": "agentic-team 0.35.0",
  "written_at": "2026-12-02T08:10:00Z"
}
```

- `run.py` writes the file (mode 0600, written to a temp file and renamed) on any command whose run directory
  exists, when the file is missing or its paths differ from the running script. A dry run writes nothing.
- Phase 1 writes no `decide` key. Phase 2 adds it.
- Taskgraph runs each command with `cwd` as its working directory, with a minimal environment (`PATH`, `HOME`,
  `LANG`, `TASKGRAPH_DB`), never with shell expansion.
- A file whose `project` is not a Taskgraph project, or whose command path does not exist, is ignored. The Live
  view then says `no session provider for <project>`.

### 4.2 Session provider protocol

Taskgraph calls the provider with JSON on stdin:

```json
{"version": 1, "tasks": [412, 418], "tail": 40, "max_chars": 600}
```

The provider prints one JSON object and exits 0:

```json
{
  "version": 1,
  "at": "2026-12-02T08:11:04Z",
  "tasks": {
    "412": {
      "sessions": [
        {
          "id": "a1b2c3d4", "role": "worker", "attempt": 2, "name": "task-412",
          "status": "waiting_prompt", "waiting_for": "Bash: pnpm test --filter api",
          "model": "claude-sonnet-4-5", "profile": "default", "started_at": "2026-12-02T07:40:12Z",
          "last_write": "2026-12-02T08:10:51Z", "transcript": "local",
          "tail": [
            {"at": "2026-12-02T08:10:40Z", "kind": "text", "text": "The API tests pass. I will run the full suite."},
            {"at": "2026-12-02T08:10:51Z", "kind": "tool", "tool": "Bash", "text": "pnpm test --filter api"},
            {"at": "2026-12-02T08:10:51Z", "kind": "result", "error": false, "text": "Tests 48 passed (48)", "cut": 0}
          ],
          "skipped": {"sidechain": 3, "thinking": 2}
        }
      ]
    }
  }
}
```

| Field | Meaning |
|---|---|
| `role` | `worker`, `verifier`, `manager` (only when the task names the Manager, never by default) |
| `status` | One of the values in section 5.1 |
| `waiting_for` | The `waitingFor` text of the `claude agents` row, or null |
| `transcript` | `local` (a tail is given), `none` (no file on this machine: cloud or another machine), `unreadable` |
| `tail[].kind` | `text` (assistant text), `tool` (one tool call, one line), `result` (a tool result, cut), `user` (a prompt or doorbell), `system` (a compaction or an error notice) |
| `tail[].cut` | Characters left out of the result |
| `ask`, `decision` | Only for `waiting_answer`: the id of the open ask row, and the decision whose meta `ask` names it (or null). The badge links to the decision |
| `manager` | Top level, next to `tasks`: `{"online": true, "last_drain": null, "workers": 3}`. `online` says whether the Manager's inbox socket accepts a connection; `workers` counts the listed sessions that have not ended; `last_drain` is null (nothing records a drain time yet). Taskgraph shows it in the top bar and keeps the last one for the Decisions view |

Exit codes: 0 done; 2 refused (the message names why); any other code, a timeout (8 s) or invalid JSON shows
`provider failed: <first line of stderr>` on the page. Taskgraph caches a reply for 3 s per project and task set,
and runs at most one provider call per project at a time. A second poll waits for the running call.

### 4.3 Decision handler protocol

```bash
<decide...> <id> (--choice <key> [--note-file <path>] | --custom-file <path>) --by <login> --via page --json
```

`--custom-file` carries the owner's own answer. It excludes `--choice` and `--note-file`: the text is the answer,
so there is no separate note, and an empty file is refused. The rules for the text are in section 7.2.

| Exit | JSON `state` | Meaning |
|---|---|---|
| 0 | `recorded` | The row is written. For an option, the decision is done. For a custom answer, `needs_replan` is true and the decision stays open. `delivery` is `socket`, `queued` (no live Manager) or `failed` (the row stands; the next `record` picks it up); `none` for an answer by the Manager (`--via manager`) or the default, which ring no doorbell |
| 3 | `already_decided` | Another answer won. `winner` has `choice`, `label`, `custom`, `via`, `at`, `row` (no login: section 7.2) |
| 4 | `closed` | The decision is done with no answer row, or it is gone |
| 5 | `defaulted` | The deadline default was applied before this answer. `winner` as for 3 |
| 2 | `refused` | Bad input: unknown choice, empty or too long custom text, not an operator decision, or the identity is not allowed (then `"reason": "identity"`, which Taskgraph answers with 403) |

Taskgraph writes the note or the custom text to a 0600 temp file, passes it, and removes it. It never puts either
in argv.

### 4.4 Taskgraph HTTP API

All URLs are relative to the page, because page-gate mounts the server at `/taskgraph/` and strips the prefix.

| Method and path | Phase | Returns |
|---|---|---|
| `GET ./` | 1 | The React app (`scripts/web/index.html`); views by hash: `#/plan`, `#/live`, `#/decisions` |
| `GET ./graph`, `GET ./data.json`, `GET ./version` | today | The graph page (moved from `./` to `./graph`) and its data, unchanged |
| `GET ./assets/<file>` | 1 | The app's hashed JS and CSS |
| `GET ./api/decisions?project=P` | 1 | Open decisions with their card fields, `blocks_open` count, `answerable` flag per decision; history of the last 30 days |
| `GET ./api/live?project=P[&task=N]` | 1 | The provider reply for the in-progress tasks of P (or task N) |
| `POST ./api/decisions/<id>/answer` | 2 | Body `{"choice": "B", "note": "..."}` or `{"choice": "custom", "custom": "..."}`; reply is the handler JSON plus `http_status` |

Section 10.4 gives the JSON shapes.

`answerable` is true when a handler is registered for the project, the request carries a valid identity, and the
identity maps to the decision's `decider`.

## 5. Session view

### 5.1 Status

The provider maps each `claude agents` row (fields `status`, `state`, `waitingFor`, `pid`, as `Session` reads them in
`run.py`) and the task's result rows to one status:

| Status | Rule (first match wins) | Badge |
|---|---|---|
| `ended` | `Session.finished` | grey, "Ended" |
| `waiting_prompt` | live, `waitingFor` set | amber, "Waiting: permission", detail line = `waiting_for` |
| `waiting_answer` | live, the attempt has an open `ask` row | violet, "Asked #41", link to the decision when one exists |
| `stuck` | live, `state` is `blocked`, no `waitingFor`, and not `turn_over` | red, "Stuck" |
| `busy` | live, `status` is `busy` | green, pulsing dot, "Working" |
| `quiet` | live, not busy, no transcript write for 30 minutes (the `lifecycle.md` rule) | red outline, "Quiet 34 min" |
| `idle` | live, otherwise | blue-grey, "Idle" |
| `ghost` | `Session.ghost` | grey dashed, "No process" |

A session that `run.py record` already filed as stuck and stopped shows `ended`, with the BLOCKED row's reason as
its detail line.

### 5.2 Reading the tail

- The path comes from `find_transcript` (profiles and the UUID fallback are handled there).
- The reader seeks to the end and reads backwards in 64 KiB blocks. It drops the first, partial line of the first
  block it reads. It stops when it has `tail` display items or has read 2 MiB. One line longer than 2 MiB shows as
  `(a record of 3.4 MB left out)`.
- It keeps only records whose `type` is `assistant`, `user` or `system`. It ignores every other type
  (`api-request`, `data-flow-records`, `custom-title`, `agent-name`, `mode`, `permission-mode`, `worktree-state`,
  and new ones). It ignores `isSidechain: true` records and `thinking` blocks, and counts both in `skipped`.
- `assistant` content blocks: `text` becomes a `text` item; `tool_use` becomes a `tool` item with one line chosen
  per tool: `Bash` its command's first line, `Read`/`Edit`/`Write` the path, `Grep`/`Glob` the pattern, `Agent`
  the description, others the first 120 characters of the input JSON.
- `user` content: a string becomes a `user` item; a `tool_result` block becomes a `result` item, cut to
  `max_chars`, with `error` from `is_error`.
- The provider caches the parsed tail by `(path, size, mtime)`. An unchanged file costs one `stat`.
- A session with no local file shows its status only, with "Transcript is on another machine" in the panel.

### 5.3 Redaction

The provider redacts before the JSON leaves it. Taskgraph adds nothing to the text and renders it with
`textContent`, never as HTML.

| Rule | Replaced with |
|---|---|
| Token patterns: `sk-ant-…`, `sk-…` (32+), `ghp_`/`gho_`/`ghs_`/`github_pat_…`, `xox[abprs]-…`, `AKIA[0-9A-Z]{16}`, `eyJ….eyJ….…` (JWT), `Bearer <token>` | `[redacted:<kind>]` |
| `-----BEGIN … PRIVATE KEY-----` to its END line | `[redacted:private-key]` |
| `key = value` where the key matches `(?i)(api[_-]?key|token|secret|passw(or)?d|credential)` | the value only |
| A `Read` result of a path that matches `.env`, `.env.*`, `*.pem`, `*.key` | `[file content hidden]` |
| Each value of 8 or more characters in the project's `.env*` files at its root (read once per provider call) | `[redacted:env]` |
| Each pattern in `.agentic-team.toml` `[view] redact = ["…"]` | `[redacted:config]` |

The rules apply to tool inputs, tool results, assistant text and `waiting_for`. A redaction test corpus lives in
the tests (section 12).

### 5.4 The Live view

- One card per in-progress task, sorted: sessions that need the owner first (`waiting_prompt`, `stuck`, `quiet`),
  then `busy`, then the rest.
- The card head shows the task id and title, the attempt, and the badge of each session. A tap opens the panel: the
  session's tail, newest at the bottom, with tool lines collapsed to one line and results in a muted box.
- The page polls `api/live` every 5 s while it is visible, and stops when the tab is hidden
  (`visibilitychange`). It keeps the scroll position unless the owner is at the bottom.
- The graph page's node panel gets a "Live" section for an in-progress task, from the same endpoint.

## 6. Decision cards

### 6.1 Fields

Taskgraph documents these optional meta keys of a `decision` node, as a generic schema. Any tool may set them.

| Key | Type | Shown as |
|---|---|---|
| `options` | list of `{"key": "A", "label": "…", "detail": "…"}`, 2 to 6 | selectable choices |
| `recommended` | an option key | "Recommended" mark |
| `default` | an option key, or `hold` | "Default if no answer" note |
| `long_term` | text: `<option>, because <reason>` | the Long-term line |
| `due_at` | ISO time | deadline. Without it, the end of the `decide_by` day in local time. Without both, "No deadline" |
| `asked_by` | `{"session": "…", "task": 412, "ask": 41}` | "Asked by" line |
| `context` | text (Markdown subset: paragraphs, lists, code, links) | the expandable context |
| `evidence` | list of `{"label": "…", "ref": "path or URL"}` | links in the context |
| `decider` | today's key | which identity may answer |

`run.py add` writes `asked_by` as `{"session": "manager"}`, with `ask` when the decision's meta `ask` names a
worker's ask; Taskgraph adds `at` (the decision's creation time). `blocks_open` is computed by Taskgraph: the open tasks that wait on the decision, directly or through their
dependents. A decision with no `options` shows its notes and only the "Other answer…" field; its handler gets
`--custom-file`.

### 6.2 Writing a decision in agentic-team

`run.py add --type decision --meta decider=operator` refuses a decision without the fields above:

```bash
run add "发布前要不要先迁移旧的字幕数据？" --type decision --meta decider=operator \
  --option A="先迁移，再发布" --option B="先发布，迁移下周做" --option C="不迁移，旧数据只读" \
  --recommend A --default B --long-term "A, because 旧格式会让每个新功能都多一条分支；现在要多花 1 天。" \
  --due-at 2026-12-03T18:00 --blocks 412 418 --context-file ctx.md
```

The Escalation template in `agents/manager.md` and the `asked` step in `playbooks/run.md` change to this form. The
`decision` notice line in `notify-queue` gains the page link (`[view] page_url` in `.agentic-team.toml`).

### 6.3 Sorting

1. Overdue first, most overdue on top.
2. Then by deadline, soonest first.
3. A tie (same hour) goes to the larger `blocks_open`.
4. Undated last, by `blocks_open`.

## 7. Answer flow

### 7.1 Sequence

```mermaid
sequenceDiagram
  autonumber
  participant O as Owner (browser)
  participant G as page-gate
  participant T as tg serve
  participant D as run.py decide
  participant S as Taskgraph store
  participant M as Manager (if online)
  O->>G: POST api/decisions/57/answer {choice B, note} or {choice custom, custom}
  G->>G: Tailscale login, passkey cookie, Origin, JSON, size
  G->>T: forward + X-Page-Gate-Login + X-Page-Gate-Proof
  T->>T: Host, proof, CSRF token, identity maps to decider
  T->>D: decide 57 (--choice B --note-file f | --custom-file f) --by login --via page --json
  D->>D: take locks/decision-57.lock
  D->>S: read decision 57 and its decision rows
  alt a decision row exists
    D->>D: release lock
    D-->>T: 3 already_decided or 5 defaulted, with the winner
  else open, no decision row
    alt an option chosen
      D->>S: result add 57 --kind decision --status DECIDED
      D->>S: edit 57 --notes, meta decided_*, then done 57
    else a custom answer
      D->>S: result add 57 --kind decision --status DECIDED (Choice custom)
      D->>S: meta decided_* and needs_replan, then start 57 --if-open (stays open)
    end
    D->>D: release lock
    alt Manager socket accepts
      D->>M: doorbell "agentic-team: decision #57 has answer #R. Run: run record"
      D-->>T: 0 recorded, delivery socket
    else no live socket
      D-->>T: 0 recorded, delivery queued
    end
  end
  T-->>O: card shows the result state
  Note over M: Later, any Manager drain
  M->>D: run.py record
  alt an option or the default won
    D-->>M: decided #57: B (operator via page)
  else a custom answer won
    D-->>M: decided #57: custom (operator via page) - needs re-plan
    M->>S: re-plan: edit, add or drop tasks
    M->>D: decide 57 --replanned --note-file plan.md --via manager
    D->>S: result add 57 --status REPLANNED, then done 57
    D-->>M: decision-replanned #57
  end
```

### 7.2 What `decide` does, in order

1. Take `.agentic-team/locks/decision-<id>.lock` (flock, wait at most 30 s). For a workflow approval decision, take
   `workflow.lock` too, in the order workflow then decision.
2. Read the decision again from the store, not from the cache (`--fresh` on GitHub).
3. Refuse with exit 2 when the decision is not `decider=operator` (or the `decider` that `--by` maps to), when the
   choice is not an option key, or when the custom text breaks the rules below. Refuse `--replanned` with exit 2
   unless the caller is the Manager session, `needs_replan` holds, the winner is a custom row and no `REPLANNED`
   row exists (the row conditions are checked once step 4 has read the rows).
4. Read the decision's rows of kind `decision`. When one exists, the lowest row id wins: finish an unfinished step 6
   first ("Repair" below), then answer exit 3 (or 5 when its status is `DEFAULTED`). When none exists and the
   decision is done, answer exit 4.
5. Add the row: `result add <id> --kind decision --status DECIDED --by operator --summary "<choice>: <label>"`,
   with a body of `Choice:`, `Label:`, `Note:`, `Via:` (`page`, `manager`, `cli`), `At:`. A custom answer has
   `Choice: custom`, no `Label:` and no `Note:`, and a `Custom:` block; its summary is `custom: <first 120 characters>`.
6. Write meta `decided_choice`, `decided_by` (`operator` or `run.py`), `decided_at`, `decided_row`; write the
   notes (the chosen label, the note, the old notes below a rule); for an approval decision, use `close_approval`
   with outcome `operator`. Then `tg done <id>`. For a custom answer: write the same meta plus `needs_replan = true`,
   append the text to the notes, and run `tg start --if-open <id>` in place of `tg done`. The decision stays open.
   `--if-open` (new in `tg.py`) moves the node to `in_progress` inside Taskgraph's write only when it is `open`, and
   leaves a node that is done or removed as it is. A plain `tg start` sets `in_progress` on a done task too, so a
   bare `tg done` that lands between step 4 and step 6 would be undone and tasks that became ready would be blocked
   again. The decision lock cannot prevent this: a bare `tg done` takes no decision lock.
7. Release the locks.
8. Ring the Manager: `mailbox.post_line(manager_socket(run), doorbell)` when `manager_socket` returns a path.
   The doorbell carries no instruction beyond the fixed `Run:` command, as for the worker doorbell. Then write meta
   `decided_delivery` (`socket`, `queued`, `failed`, or `none` for the Manager and the default), which the page's
   History shows; a failed write changes nothing else. An override writes none. A Manager in
   `bypassPermissions` holds the doorbell for approval, as it does a worker's (`messaging.md`); `wait` still wakes
   on the status change.
9. Print the JSON of section 4.3.

`--by <login>` serves the authorization check only. No login or e-mail address is written to a row, to meta or to
notes: on a GitHub project a row becomes an issue comment and meta reaches the issue body. The page shows "by you"
from the identity match, not from stored data.

**Fields that exist today.** `meta.ask` stays the link from a decision to a worker's ask; `asked_by.ask` repeats it
for the card only. `run.py answer --decision` reads the winning row (the lowest row of kind `decision`): its
`Choice:`, `Label:` and `Note:`, or its `Custom:` block, and pastes that as the answer, not the whole notes. It does
not read meta `decided_choice`: `record` prints the `decided` line as soon as the row exists, and the meta is
written only in step 6, which can still run or can have been cut short by a crash. A `default` that is not an option
key (free text on a decision made before this change) renders as text, and the notice line prints the option's label
when it is a key.

**Custom answers.** The rules for the text:

- 1 to 4,000 characters after trimming; more is refused with exit 2 and the page keeps the text. 4,000 CJK
  characters are 12 KB in UTF-8, inside the 16 KiB POST limit.
- A NUL byte is refused. Other control characters except newline and tab are removed. Line ends become `\n`.
- In the row body, every line of the text is indented by four spaces under `Custom:`. A line of the text can then
  never start a field such as `Answer:` that `mailbox.field_text` would read. On GitHub, Taskgraph already escapes
  the summary and fences the body.
- The page and the Live view render it with `textContent` only.

A custom answer does not close the decision, and its tasks stay blocked, for three reasons:

1. A custom answer can change scope. A task that starts before the Manager re-plans can do work that the new plan
   drops.
2. Only the Manager can turn free text into tasks, dependencies and briefs. Closing at once would release tasks
   that wait on a plan nobody has written yet.
3. The cost of waiting is low. The doorbell wakes an online Manager at once, and an offline one acts at its first
   drain. The page shows the state, so the owner knows why the tasks wait.

The Manager re-plans: it edits, adds or drops tasks (a new operator decision when the plan itself needs the owner),
then runs `run.py decide <id> --replanned --note-file <plan> --via manager`. That adds a `REPLANNED` row by
`manager`, removes `needs_replan`, writes the plan summary to the notes, and runs `tg done`. Only a call from the
Manager's own session is accepted: `$CLAUDE_CODE_SESSION_ID` must equal the `manager-session` file. A worker cannot
release the tasks. The call is accepted only while `needs_replan` holds, the winner is a custom row and no
`REPLANNED` row exists (step 3). After an override of an option or default winner, the Manager re-plans by editing
tasks; `--replanned` would be refused there. The default never applies to a decision with a custom row, because a
decision row exists.

`run.py answer --decision` pastes the custom text, then the plan of the `REPLANNED` row, so a waiting worker gets
both.

**Repair.** When step 6 fails or the process dies after step 5, the row stands. The next `decide` on the decision
and every `record` take the decision lock, read again, and finish the step of the newest row
(`decision-repaired #57` line):

| Newest row | Unfinished when | Repair |
|---|---|---|
| winner, option or default | meta `decided_row` is not the winner, or the node is not done | meta, notes, `tg done` |
| winner, custom | meta `decided_row` is not the winner, `needs_replan` is missing, or the status is `open` (before `tg start`) | meta with `needs_replan`, notes, `tg start --if-open`; never `tg done` |
| `REPLANNED` | `needs_replan` still holds, or the node is not done | remove `needs_replan`, `tg done` |

An "open decision with a winning row" is not enough: a custom winner is open by design until it is re-planned, and a
repair that ran `tg done` on it would release its tasks before the re-plan. The page shows "Recorded" because the
row exists.

**Override.** A late answer (exit 3 or 5) is not lost: the page offers "Send as override". That calls `decide
--override`, which adds a row with status `OVERRIDE` and changes nothing else. `record` prints `decision-override
#57: winner A (default), owner now says B`, and the Manager re-plans by editing tasks (for a custom winner, as part
of its `--replanned` re-plan). The first row stays the winner for every rule in this spec.

### 7.3 Pick-up by a Manager

- `record` prints `decided #57: B "先发布，迁移下周做" (operator via page)` once for each decision whose winning row is
  newer than meta `decided_seen`, then writes `decided_seen = <row id>`.
- For a custom winner the line is `decided #57: custom (operator via page) — needs re-plan`, with the text indented
  under it, and its `next:` hint names `run decide 57 --replanned --note-file <plan>`. While `needs_replan` holds,
  every drain lists the decision again as `decision #57 needs re-plan since <time>; blocks #412 #418`, so a new
  Manager session finds it.
- `record` prints `decision-replanned #57` after the `REPLANNED` row.
- `record` applies the deadline default of each open operator decision whose `due_at` (or `decide_by` day) has
  passed and whose `default` is not `hold`, through `decide --default --by run.py`. That row has status
  `DEFAULTED`. This replaces "apply the default at the date" by hand in `agents/manager.md`. `approve_due` moves onto
  the same path.
- `wait` already wakes on a decision status change (`state[("decision", id)]`), so a waiting Manager drains within
  one `--interval` even when the doorbell failed.

### 7.4 Lifecycle

```mermaid
stateDiagram-v2
  [*] --> Pending: add (approval waits for its stage)
  [*] --> Open: add
  Pending --> Open: stage merged
  Open --> Decided: decide, row DECIDED, done
  Open --> Repairing: decide, row added, step 6 cut short
  Repairing --> Decided: record or decide repairs (option)
  Repairing --> Defaulted: record or decide repairs (default)
  Repairing --> NeedsReplan: record or decide repairs (custom), start --if-open
  Open --> Defaulted: decide --default from record
  Open --> ClosedNoAnswer: bare tg done or tg rm
  Open --> NeedsReplan: decide --custom-file
  NeedsReplan --> NeedsReplan: record prints decided, or override
  NeedsReplan --> Replanned: Manager decide --replanned
  NeedsReplan --> ReplanRepairing: row REPLANNED, done cut short
  ReplanRepairing --> Replanned: record or decide repairs
  Replanned --> [*]
  Decided --> Delivered: doorbell posted
  Decided --> Seen: record prints decided
  Delivered --> Seen: record prints decided
  Defaulted --> Seen: record prints decided
  Seen --> Overridden: decide --override
  Decided --> Overridden: decide --override
  Defaulted --> Overridden: decide --override
  Overridden --> Seen: record prints override
  Seen --> [*]
  ClosedNoAnswer --> [*]
```

The lock is a phase of the caller, not a state of the decision. T4 to T11, T15, T17 to T21 and T22 run while the
caller holds `locks/decision-<id>.lock`, and each reads the decision again inside the lock. This includes
`--override` (T15, T20): `run.py` takes the lock for it too, so it also finishes an unfinished step 6 first. T12 (a
bare `tg done`) takes no decision lock, so T17 guards its `tg start` with `--if-open`. The checked model lets
`--override` run with no lock, which allows more interleavings than the code does, so every rule it proves holds
for the code too. The model and its results are in `model/decision/NOTES.md`.

| # | From | Event | Guard | To | Side effects |
|---|---|---|---|---|---|
| T1 | — | `run.py add --type decision` | fields valid | Open | node created; `decision` notice queued |
| T2 | — | `add` of a workflow approval | stage not merged | Pending | node with `approval_state=pending` |
| T3 | Pending | `record` sees the stage merged | — | Open | `open_approval`; notice queued |
| T4 | any | `decide` | choice invalid, or identity not allowed; for `--replanned`: not the Manager session, or not (`needs_replan`, custom winner, no `REPLANNED` row) | (unchanged) | exit 2 |
| T5 | Open | `decide` | no decision row | Decided | row DECIDED; meta and notes; `tg done`; dependents unblock |
| T6 | Open | `decide`, then step 6 fails or the process dies | row written | Repairing | exit 0 `recorded` (exit 1 when the process died); `record` warns |
| T7 | Repairing | `record` or `decide` | option or default winner; `decided_row` is not the winner or node not done | Decided or Defaulted | meta, notes, `tg done`; `decision-repaired` line |
| T7b | Repairing | `record` or `decide` | custom winner; `decided_row` is not the winner, `needs_replan` missing, or status `open` (before `tg start`) | NeedsReplan | meta with `needs_replan`, notes, `tg start --if-open`; no `tg done`; `decision-repaired` line |
| T7c | ReplanRepairing | `record` or `decide` | `REPLANNED` row; `needs_replan` holds or node not done | Replanned | `needs_replan` removed; `tg done`; `decision-repaired` line |
| T8 | Decided, Delivered, Seen, Overridden, NeedsReplan, Replanned | `decide` (not `--override`) | a DECIDED row wins | (unchanged) | exit 3 with the winner |
| T9 | Defaulted, Seen, Overridden | `decide` (not `--override`) | a DEFAULTED row wins | (unchanged) | exit 5 with the winner |
| T10 | ClosedNoAnswer | `decide` | node done or gone, no row | (unchanged) | exit 4 |
| T11 | Open | `decide --default` (from `record`) | deadline passed, default not `hold`, no decision row | Defaulted | row DEFAULTED; `tg done`; `decision-defaulted` line |
| T12 | Open | `tg done` or `tg rm` outside `decide` | — | ClosedNoAnswer | `record` prints `decision-closed-unanswered #N` |
| T13 | Decided | doorbell | `manager_socket` live | Delivered | one socket post; no retry |
| T14 | Decided, Delivered, Defaulted | `record` | winning row > `decided_seen` | Seen | `decided` line; `decided_seen` written |
| T15 | Decided, Defaulted, Seen | `decide --override` | identity answerable | Overridden | row OVERRIDE; doorbell |
| T16 | Overridden | `record` | override row > `decided_seen` | Seen | `decision-override` line |
| T17 | Open | `decide --custom-file` | no decision row, text valid | NeedsReplan | row DECIDED with `Choice: custom`; meta `needs_replan`; `tg start --if-open` (a node closed meanwhile stays done); dependents stay blocked; doorbell |
| T18 | NeedsReplan | `record` | winning row > `decided_seen` | NeedsReplan | `decided #N: custom … — needs re-plan`; `decided_seen` written |
| T19 | NeedsReplan | `record` | `decided_seen` covers the row | NeedsReplan | `decision #N needs re-plan since …` (each drain) |
| T20 | NeedsReplan | `decide --override` | identity answerable | NeedsReplan | row OVERRIDE; doorbell; the Manager's re-plan reads it too |
| T21 | NeedsReplan | `decide --replanned` | caller is the Manager session; `needs_replan` holds; the winner is custom; no `REPLANNED` row; plan text not empty | Replanned | row REPLANNED by `manager`; `needs_replan` removed; `tg done`; dependents unblock; `decision-replanned` line |
| T22 | NeedsReplan | `decide --replanned`, then a step fails or the process dies | REPLANNED row written | ReplanRepairing | `record` warns; T7c finishes |

### 7.5 The cases

| Case | What happens | What the owner sees |
|---|---|---|
| Page and Manager answer at once | Both call `decide`. The lock orders them. The second finds the first row: exit 3 | "Already decided by the Manager 2 min ago: A". Button: "Send B as override" |
| Two page tabs answer at once | Same as above | Same, "by you" |
| Answer after the default | `record` applied the default (row DEFAULTED). The answer gets exit 5 | "Default applied at 18:00: B". Button: "Send override" |
| Decision closed meanwhile | Exit 4 | "Closed without an answer (#57 is done). Nothing was recorded." |
| Decision removed | Exit 4 | Same, "removed" |
| Handler fails after the row | Exit 0, `recorded`; repair at the next `record` | "Recorded. Manager offline: picked up at next drain" |
| Handler dies after the row | Exit 1 or timeout. `tg serve` reads the decision again and finds the row; repair at the next `record` or `decide` | The result state of the fresh read: the winner and its time, not "Not recorded" |
| Handler fails before the row | Exit 1 or timeout. `tg serve` reads the decision again and finds no row | "Not recorded. Try again." The choice stays selected |
| Custom answer while the decision is closed by hand | The row is added; `tg start --if-open` leaves the node done | "Recorded"; the decision shows as closed |
| Doorbell fails | Exit 0, delivery `failed` | "Recorded. Manager offline: picked up at next drain" |
| Page is stale | The server checks nothing extra; `decide` decides on fresh data | Same as above rows |
| Custom answer, Manager online | Exit 0, `needs_replan`; doorbell | "Recorded · Tasks stay blocked until the Manager re-plans" |
| Custom answer, Manager offline | Exit 0, `needs_replan`, delivery `queued` | Same, with "Manager offline: picked up at the next drain" |
| Custom answer after another answer won | Exit 3 or 5 | The winner, and "Send your answer as override" |
| A worker runs `decide --replanned` | Exit 2: not the Manager session | — |
| Custom text over 4,000 characters | Exit 2 before any row | "Too long: 4,312 of 4,000 characters." The text stays |

### 7.6 Invariants for the TLA+ model

`model/decision/Decision.tla` models one decision with these actors: two answerers (page, Manager), each able to
answer with an option or custom text, the owner's override, `record` (default, repair, pick-up), the Manager's
re-plan, an outside `tg done`, a crash of any `decide` call between any two steps, and a Manager that comes and goes.
It was checked with TLC on 2026-11-30 (`model/decision/NOTES.md`). The spec as first accepted broke five rules; the
changes in 7.2 to 7.5 (the repair by row, the `--replanned` guard, `tg start --if-open`, `answer --decision` from the
row, the fresh read after a failure) make every rule hold. The chart in 7.4 follows the checked model.

| Name | Kind | Statement |
|---|---|---|
| `DeliveredImpliesRecorded` | safety | a doorbell or a `decided` line for a decision implies its winning row exists |
| `OneWinner` | safety | the winner (the lowest decision row) never changes once it exists |
| `DoneOnlyWithRowOrOutside` | safety | the node is done by `decide` or `record` only after a winning row exists |
| `DefaultOnlyWhenUnanswered` | safety | a DEFAULTED row is written only when no decision row exists |
| `LoserTold` | safety | every `decide` call ends with `recorded`, `already_decided`, `defaulted`, `closed` or `refused`; none ends silently |
| `NoUnblockBeforeRecord` | safety | a task blocked by the decision becomes ready only after a winning row exists, unless the node was closed outside |
| `EventuallySeen` | liveness | with fair `record` runs, every winning row and every override row is eventually printed to a Manager |
| `CustomKeepsBlocked` | safety | while the winner is a custom row and no `REPLANNED` row exists, the node is not done and no task it blocks becomes ready (unless the node was closed outside) |
| `ReplannedOnlyAfterCustom` | safety | a `REPLANNED` row exists only after a custom winner, and is written only by the Manager session |
| `EventuallyDone` | liveness | with fair `record` runs, a decision whose winner is an option or a default is eventually done (repair) |
| `EventuallyReplanned` | liveness | with fair `record` runs and a Manager that eventually re-plans, a custom winner is eventually done |
| `ClosedStaysClosed` | safety | a decision that is done stays done: no step of `decide` or `record` reopens it |
| `MetaIsWinner` | safety | meta `decided_row`, once written, names the winner |
| `AnswerIsWinner` | safety | what `run.py answer --decision` pastes to a worker is the winning answer |
| `PageToldTruth` | safety | the card says "Not recorded" only when no row of the owner's answer exists |

## 8. Security

### 8.1 In Taskgraph

- **Bind.** `127.0.0.1` only, as today. No flag widens it.
- **Host check.** Every request must have `Host` equal to `127.0.0.1:<port>` or `localhost:<port>`. Otherwise
  421. This stops a DNS-rebinding page in a local browser from reading transcripts. page-gate already sets `Host` to
  the upstream host and port.
- **Threads.** `serve` moves to `ThreadingHTTPServer` with one SQLite connection per thread, so a slow provider call
  never blocks the graph poll.
- **Writes (phase 2).** Only `POST`, only `Content-Type: application/json`, body at most 16 KiB, `Origin` equal to the
  configured `serve.origin`, header `X-Taskgraph-CSRF` equal to the token that the server put in the page (random
  per server start). Nothing answers `OPTIONS`, so no cross-origin preflight passes. A 403 for a stale token
  (after a launchd restart) makes the page fetch a new token and ask the owner to send again; the choice stays.
- **Identity.** The login comes only from `X-Page-Gate-Login`, and only when `X-Page-Gate-Proof` equals the secret in
  `~/.taskgraph/gate-proof` (0600, shared with page-gate). Without both, the request has no identity.
- **Identity map.** `~/.taskgraph/serve.toml`:

  ```toml
  [serve]
  origin = "https://ronicas-mac-studio-1.tail3c6c5f.ts.net"

  [deciders]
  operator = ["ronica.yurong@gmail.com"]
  ```

  A decision is answerable only when the login is listed under its `decider`. The handler checks again (`--by`).
- **No rate limit.** The gate and the identity are enough for one owner.
- **Transcripts** are served only through the same handler, so the same gate covers them.
- **Opened without page-gate** (`http://127.0.0.1:7777/` on the Mac itself): every GET works, as today; the Live
  view works. Every POST answers 403 `answer through page-gate, or run: run.py decide <id> --choice <key>`. The
  Decisions view shows the cards with "Read-only here" in place of the choose buttons.

### 8.2 The page-gate change (prerequisite of phase 2, another repository)

Verified on 2026-11-30 in `~/projects/page-gate/gate.py`: `forward()` drops every `tailscale-*` header and adds no
identity header; the gate answers 405 to every method but GET and HEAD outside `/_auth/`. So the upstream sees no
identity today. The page-gate session gets this contract:

| Change | Detail |
|---|---|
| Per-route POST opt-in | `routes.toml`: `post = true`. Forward POST for that route only, with the rules of the auth POSTs: JSON, at most 16 KiB, `Origin` equal to the gate origin, a valid passkey session |
| Identity header | For a route with `identity = true`: drop any client `X-Page-Gate-*` header, then add `X-Page-Gate-Login: <Tailscale-User-Login>` and `X-Page-Gate-Proof: <secret>` |
| Secret | `page-gate` reads `~/.taskgraph/gate-proof`, or its own file that the owner links there |
| Tests | POST to a route without `post` → 405; forged `X-Page-Gate-Login` from the client is replaced; proof present only on `identity` routes |

## 9. Decisions page design

The mockup shows every state below at 375 px and at desktop width, in both schemes.

### 9.1 Layout

- **Phone (base, < 720 px).** A sticky top bar (project name, three tabs: Plan, Live, Decisions with a count
  badge). Under it a segmented control: "Needs you · 4" and "History". Then one column of cards, 16 px side
  gutter, 12 px gap. The confirm bar is a bottom sheet over the card's own footer, in reach of the thumb.
- **Desktop (≥ 960 px).** A centred column of at most 760 px for the cards, and a 280 px right rail with the
  summary: counts by urgency, "Next deadline", and what the Manager is doing (online or offline, last drain).
- Cards never scroll sideways. Long text wraps; code wraps with `overflow-wrap: anywhere`.

### 9.2 Type scale

System UI font stack, with `"PingFang SC", "Noto Sans SC"` before the generic family for Chinese content.
Numbers use tabular figures.

| Token | Size / line height | Weight | Use |
|---|---|---|---|
| `--fs-xs` | 12 / 16 | 500 | chip text, meta lines |
| `--fs-sm` | 14 / 20 | 400 | option detail, context |
| `--fs-md` | 16 / 24 | 500 | option label, body |
| `--fs-lg` | 18 / 26 | 650 | card question |
| `--fs-xl` | 24 / 30 | 700 | page title, empty state |

### 9.3 Colour tokens

Tokens live on `:root`; `@media (prefers-color-scheme: dark)` redefines them. Every text pair meets WCAG AA (4.5:1
for body text, 3:1 for large text and focus rings).

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#f6f5f2` | `#0f1115` | page |
| `--surface` | `#ffffff` | `#171a21` | card |
| `--surface-2` | `#f1efea` | `#1e222b` | option, context box |
| `--line` | `#e3e0d8` | `#2a2f3a` | borders |
| `--text` | `#1d1b18` | `#e8e6e1` | body |
| `--muted` | `#6b665d` | `#9a988f` | meta |
| `--accent` | `#3b5bdb` | `#8ea2ff` | selection, focus, primary button |
| `--rec` | `#0f7b5f` | `#4cd3a5` | "Recommended" mark |
| `--urgent` | `#c2341b` | `#ff8a73` | overdue, < 6 h |
| `--soon` | `#a15c00` | `#f4b25a` | < 24 h |
| `--later` | `#4a6572` | `#9fb4c0` | > 24 h |
| `--ok` | `#1f7a3d` | `#5fd08a` | delivered, recorded |

Urgency is never colour alone: the chip says "Overdue 2 h", "in 5 h", "in 2 d" and carries an icon (filled,
half, empty clock).

### 9.4 Components

| Component | Content | States |
|---|---|---|
| Card | urgency chip and deadline; question; options; Long-term line; blocks chips; asked-by line; context toggle; footer | default, selected, confirming, sending, recorded, conflict, read-only |
| Option | radio circle, key letter, label, detail; "Recommended" pill; "Default" note | rest, hover, focus, selected, disabled |
| Other answer | the last radio of every card, "Other answer…", with the hint "Your own answer. Tasks stay blocked until the Manager re-plans." | rest, selected (opens the custom field) |
| Custom field | required, multi-line, grows; a counter from 3,600 characters ("3,812 / 4,000") | empty (send disabled), filled, too long (error text, send disabled) |
| Long-term line | a left rule in `--rec`, label "Long-term right", text | — |
| Blocks chip | `#412 Subtitle migration` linking to `./?project=P&focus=412` | rest, focus |
| Context | collapsed by default; the worker's question, evidence links, file links | collapsed, open |
| Note box | appears after a listed option is chosen; optional; 3 rows, grows | empty, filled |
| Confirm bar | "Answer B" (or "Answer with your own") primary button, "Cancel" | enabled, disabled, sending (spinner) |
| Result banner | recorded / delivered / Manager offline / needs re-plan / already decided / defaulted / closed / failed | each with icon and one sentence |
| History row | choice (or the custom text, first 4 lines, "Show all"), by whom, via, when, delivered or picked up; a "Needs re-plan" or "Re-planned" tag for a custom answer | answered, custom, defaulted, overridden |
| Empty state | "Nothing needs you." and the next known deadline, or "No decisions are open." | — |

### 9.5 Interaction

1. A tap on an option selects it (radio group: arrow keys move, Space selects). The note box and the confirm bar
   appear under the card.
2. "Other answer…" opens the custom field in place of the note box and moves focus into it. The confirm button
   reads "Answer with your own" and stays disabled while the field is empty.
3. "Answer B" or "Answer with your own" sends. The button shows a spinner; the options are disabled.
4. The result replaces the footer:
   - `recorded` + `socket`: "Recorded · Delivered to the Manager".
   - `recorded` + `needs_replan`: "Recorded · Tasks stay blocked until the Manager re-plans", with the delivery state.
   - `recorded` + `queued` or `failed`: "Recorded · Manager offline: picked up at the next drain".
   - `already_decided` / `defaulted`: the winner, and "Send as override".
   - `closed`: "Closed without an answer".
   - failure (exit 1, another code or a timeout): `tg serve` reads the decision again. With a decision row, the
     card shows that result state, as for `already_decided` or `defaulted`. With none: "Not recorded. Try again."
     The choice stays.
5. After 4 s a recorded card leaves the list with a short collapse (no motion with `prefers-reduced-motion`), and the
   History count goes up. The History view shows the delivery state, and "Picked up by the Manager" once
   `decided_seen` covers the row.

### 9.6 Accessibility

- Every control is a Radix primitive (radio group, tabs, collapsible) or a native `button` or `textarea`. Tab order
  follows the card.
- Focus ring: 3 px `--accent` outline with 2 px offset, on every interactive element.
- Hit targets at least 44 × 44 px.
- The result banner is in an `aria-live="polite"` region.
- Decision text has `lang` from the content (`zh-CN` for this owner), so a screen reader reads it correctly.

## 10. Tech stack

The Live and Decisions views are a React app built with shadcn/ui. `tg serve` stays Python. Users get a built,
committed bundle and need no Node.

### 10.1 Project setup

| Item | Choice |
|---|---|
| Source | `plugins/taskgraph/skills/taskgraph/app/` (`package.json`, `pnpm-lock.yaml`, `vite.config.ts`, `tsconfig.json`, `components.json`, `src/`) |
| Built bundle | `plugins/taskgraph/skills/taskgraph/scripts/web/` (`index.html`, `assets/*.js`, `assets/*.css`), next to `tg.py` and `vendor/` |
| Toolchain, contributors only | Node 22.16.0 (LTS), pnpm 10.11.0 through Corepack (`"packageManager": "pnpm@10.11.0"`); `.nvmrc` holds the Node version |
| Build | Vite 6.3.5, `@vitejs/plugin-react` 4.5.0, TypeScript 5.8.3 |
| UI | React 19.1.0, React DOM 19.1.0; Tailwind CSS 4.1.8 with `@tailwindcss/vite` 4.1.8 |
| Components | shadcn/ui components generated into `src/components/ui/` by the shadcn CLI 4.23.0 (`pnpm dlx shadcn@4.23.0 add …`; run once per component, kept unmodified; not a runtime dependency): `alert`, `badge`, `button`, `card`, `collapsible`, `radio-group`, `separator`, `tabs`, `textarea`. Not used: `sonner` (it injects runtime styles that the CSP blocks; results show inline in the card) and `scroll-area` (Radix writes an inline `<style>` element, which `style-src 'self'` blocks; the transcript is a native scroll box) |
| Radix | `radix-ui` 1.8.1 (the unified package that the registry imports from; the build tree-shakes it) |
| Helpers | `class-variance-authority` 0.7.1, `cn` 0.5.2 (the registry's own `utils` item is `export { cn } from "cn"`; it replaces `clsx` and `tailwind-merge`), `lucide-react` 1.73.0 |
| Tests | Vitest 3.2.0, `@testing-library/react` 16.3.0, `jsdom` 26.1.0, `@playwright/test` 1.63.0, `@axe-core/playwright` 4.10.2 |

Every version is exact (no `^` or `~`) in `package.json`, and `pnpm install --frozen-lockfile` is the only install
command. The first implementation task checks each pin against the registry and records the result in the
commit; this table is the plan, not a registry check. No router library: three views do not need one.
Data fetching is a small hook around `fetch` with polling and `AbortController`; no data library.

### 10.2 Build and release

- **The bundle is committed.** A marketplace plugin is a copy of the git tree with no install step, so the built
  files must be in git, as `scripts/vendor/` already is. `.gitattributes` marks `scripts/web/**` as
  `linguist-generated=true -diff`, so a review shows the source change, not the minified bundle.
- **Reproducible build.** `vite build` with `base: "./"`, content-hash file names, no build time or git hash in the
  output, `SOURCE_DATE_EPOCH=0`, sorted inputs. Two builds of one commit are byte-identical.
- **CI check.** A new `taskgraph-ui` job in `.github/workflows/validate.yml`: set up Node 22.16.0 and Corepack,
  `pnpm install --frozen-lockfile`, `pnpm build --outDir "$RUNNER_TEMP/web"`, then
  `diff -r "$RUNNER_TEMP/web" plugins/taskgraph/skills/taskgraph/scripts/web`. A difference fails the job with
  "rebuild the UI: cd app && pnpm build". The same job runs Vitest, the size check and the Playwright suite.
- **Size budget**, checked by `scripts/check-size.mjs` in the same job, gzip sizes:

  | Part | Budget |
  |---|---|
  | JS of the first load (Live and Decisions) | 150 KB |
  | CSS | 25 KB |
  | Whole `scripts/web/`, uncompressed | 600 KB |

  The Plan view's cytoscape stays in `scripts/vendor/` and loads only on `#/plan`.
- **Users.** `tg serve` and `tg graph` need Python only, as today. Node is needed only to change the UI.

### 10.3 Server

`tg serve` (Python, `ThreadingHTTPServer`) serves:

- `./` → `scripts/web/index.html`. The server fills one `<meta name="tg-csrf" content="…">` tag at serve time; this
  is the only change it makes to the file. The app reads the token from it.
- `./assets/<name>` → the files in `scripts/web/assets/`, only names that match `[A-Za-z0-9._-]+`, with
  `Cache-Control: public, max-age=31536000, immutable` (the names carry a content hash). `index.html` and every
  API reply have `Cache-Control: no-store`.
- `./graph`, `./data.json`, `./version` as today, and the API of section 4.4.

**Content Security Policy** on `index.html`:

```text
default-src 'none'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline';
img-src 'self' data:; font-src 'self'; connect-src 'self'; form-action 'none';
base-uri 'none'; frame-ancestors 'none'; object-src 'none'
```

`style-src-attr 'unsafe-inline'` is needed because Radix sets `style` attributes for sizes and positions; no inline
`<style>` or `<script>` element is allowed. No web fonts and no outside requests.

**Same origin.** The app calls only relative URLs (`api/live`, never `/api/live`), so it works under page-gate's
`/taskgraph/` prefix and on `127.0.0.1:7777`. The server answers no `OPTIONS` and sends no CORS headers. The
rules of section 8 apply unchanged.

### 10.4 API contract

`GET ./api/live?project=P[&task=N]`:

```json
{
  "project": "vmt",
  "at": "2026-12-02T09:20:04Z",
  "provider": "ok",
  "error": null,
  "tasks": [
    {
      "id": 412, "title": "字幕编辑器 v2", "attempt": 2,
      "sessions": [
        {
          "id": "a1b2c3d4", "role": "worker", "attempt": 2, "name": "task-412",
          "status": "waiting_prompt", "waiting_for": "Bash: pnpm --filter api db:reset --force",
          "model": "claude-sonnet-4-5", "profile": "default",
          "started_at": "2026-12-02T07:40:12Z", "last_write": "2026-12-02T09:02:10Z",
          "transcript": "local",
          "tail": [{"at": "…", "kind": "tool", "tool": "Bash", "text": "…", "error": false, "cut": 0}],
          "skipped": {"sidechain": 2, "thinking": 3}
        }
      ]
    }
  ]
}
```

`provider` is `ok`, `none` (no provider registered) or `failed` (then `error` holds the first line and `tasks`
lists the task ids and titles with no sessions).

`GET ./api/decisions?project=P`:

```json
{
  "project": "vmt",
  "at": "2026-12-02T09:20:04Z",
  "answerable": true,
  "manager": {"online": true, "last_drain": "2026-12-02T09:18:00Z"},
  "open": [
    {
      "id": 57, "title": "发布 v2.3 前，要不要先迁移旧的字幕数据？", "lang": "zh-CN",
      "state": "open",
      "options": [{"key": "A", "label": "先迁移，再发布", "detail": "…"}],
      "recommended": "A", "default": "B", "long_term": "A，因为……",
      "due_at": "2026-12-02T08:40:00+08:00", "urgency": "overdue",
      "blocks": [{"id": 412, "title": "字幕编辑器 v2"}], "blocks_open": 4,
      "asked_by": {"session": "manager", "task": 412, "ask": 91, "at": "2026-12-02T07:52:00+08:00"},
      "context": "…", "evidence": [{"label": "src/subtitles/legacy_reader.ts:88", "ref": "…"}],
      "answerable": true
    }
  ],
  "needs_replan": [
    {"id": 66, "title": "…", "custom": "…", "answered_at": "…", "blocks_open": 2}
  ],
  "history": [
    {
      "id": 52, "title": "…", "outcome": "answered",
      "choice": "B", "label": "换，但只用于新项目", "custom": null, "note": null,
      "by_you": true, "via": "page", "at": "2026-11-30T21:14:00+08:00",
      "delivery": "socket", "picked_up_at": "2026-11-30T21:15:00+08:00", "replanned_at": null
    }
  ]
}
```

`state` is `open`; `outcome` is `answered`, `custom`, `defaulted` or `overridden`. `urgency` is `overdue`, `soon`
(within 24 h), `later` or `none`. `by_you` comes from the identity match, never from stored data (section 7.2).

`POST ./api/decisions/<id>/answer`, request:

```json
{"choice": "B", "note": "下周三之前做完迁移"}
```

```json
{"choice": "custom", "custom": "两个都不要：先做只读导出，迁移等 v2.4。"}
```

```json
{"choice": "B", "override": true}
```

Reply, always JSON, with the HTTP status of the outcome:

```json
{
  "http_status": 200,
  "state": "recorded",
  "needs_replan": false,
  "delivery": "socket",
  "row": 1201,
  "winner": null,
  "message": "Recorded · Delivered to the Manager"
}
```

| `state` | HTTP | `winner` |
|---|---|---|
| `recorded` | 200 | null |
| `already_decided`, `defaulted` | 409 | `{"choice": "A", "label": "…", "custom": null, "via": "manager", "at": "…", "row": 1199}` |
| `closed` | 410 | null |
| `refused` | 400 (bad input) or 403 (identity, CSRF, Origin) | null |
| `failed` (handler error or timeout, and a fresh read finds no decision row; with a row the reply is the state of that read) | 502 | null |

### 10.5 Migration

1. **Phase 1.** `./` serves the React app with three tabs. Live and Decisions are React views. The Plan tab is a
   link to `./graph`, which serves `graph_template.html` as today, with a small "Live · Decisions" link bar added at
   its top. An iframe is not possible: page-gate sends `X-Frame-Options: DENY` on every reply.
2. **Later (its own task).** The Plan view becomes a React component that mounts cytoscape from `scripts/vendor/`
   in a `useEffect` and keeps the current graph code as a module (`app/src/plan/`), moved out of
   `graph_template.html` in steps, with the current graph tests kept green.
3. **`graph_template.html`.** It stays the engine of `tg graph --out file.html` (a single offline file) and of
   `export --svg`. It is removed only when the React Plan view can also build as one self-contained file
   (`vite-plugin-singlefile`) that `tg graph` fills with data. Until then, a graph fix is made in the template.
4. **Routing.** Hash routing: `#/live`, `#/decisions`, `#/decisions/57`, `#/plan`. A hash needs no server fallback
   route, survives page-gate's prefix stripping, and keeps all URLs relative. The query keeps `project=P`.

### 10.6 Theming and type

- The colour tokens of section 9.3 become shadcn CSS variables in `app/src/index.css`, on `:root` for light and on
  `.dark` for dark. The app sets `.dark` on `<html>` from `matchMedia("(prefers-color-scheme: dark)")` at start
  and on each change (from the bundled script, so the CSP holds).

  | shadcn variable | Token |
  |---|---|
  | `--background` | `--bg` |
  | `--card`, `--popover` | `--surface` |
  | `--muted`, `--secondary` | `--surface-2` |
  | `--border`, `--input` | `--line` |
  | `--foreground`, `--card-foreground` | `--text` |
  | `--muted-foreground` | `--muted` |
  | `--primary`, `--ring` | the blue (`--accent` of the mockup) |
  | `--primary-foreground` | `--accent-ink` |
  | `--accent` (shadcn: hover fill) | `--surface-3` |
  | `--input` | `--line-strong` |
  | `--radius` | 12 px (`rounded-xl` gives the 16 px card) |
  | `--destructive` | `--urgent` |

  The theme sets the variables directly with the mockup values, and `--primary-soft`, `--primary-line`, `--recommended*` (was `--rec*`), `--on-alert`, `--term` are extra tokens. The status tokens (`--recommended`, `--urgent`, `--soon`, `--later`, `--ok`, `--violet` and their `-soft` forms) are added
  to Tailwind with `@theme inline`, so classes such as `bg-recommended-soft text-recommended` work.
- Font stacks, system fonts only:
  - sans: `system-ui, -apple-system, "Segoe UI", Roboto, "PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif`;
  - mono: `ui-monospace, "SF Mono", Menlo, Consolas, "Noto Sans Mono CJK SC", monospace`.
  Latin fonts come first so digits and Latin letters use the Latin face; CJK falls through to the CJK face.

### 10.7 Testing of the app

- **Vitest** (jsdom) for components: option selection by click and by arrow keys; "Other answer…" opens the
  field and moves focus; send disabled while the custom field is empty or too long; each result state of 9.5 from
  a mocked reply; history rows with a custom text.
- **Playwright** e2e against a real `tg serve --port 0` with a temp database, `TASKGRAPH_PROVIDERS` pointing at a
  fake provider and a fake handler (Python scripts in the test folder), and the identity headers and proof set by
  the test, as page-gate would. Chromium only (installed on the owner's Mac; CI installs it). Projects: 375 × 812
  and 1280 × 900, light and dark. Checks: no horizontal scroll; answer with an option; answer with custom text;
  conflict and override; Live view tail and badges; polling stops when the page is hidden.
- **axe** through `@axe-core/playwright` on Live, Decisions (open and history) and a card in the confirm state:
  no `serious` or `critical` violation.
- **Python** tests of section 12 stay the tests of the API and of `run.py`.

### 10.8 Costs, and why React

| | React + shadcn/ui | Vanilla HTML, as `graph_template.html` |
|---|---|---|
| Toolchain | Node, pnpm and a lockfile in the repo, for UI contributors only | none |
| Repo size | about 300–600 KB of committed bundle, more with each UI change in history | one HTML file |
| CI | one more job (about 3 minutes) | none |
| Accessible controls | Radix radio group, tabs, collapsible and sheet: keyboard, focus and ARIA done and tested | written by hand for each control |
| State | polling, optimistic states, conflict and override, history: components and hooks | hand-written DOM updates; `graph_template.html` is already 3,909 lines |
| Polish | shadcn's components as a consistent base for the owner's "must look good" | each detail made by hand |

React + shadcn/ui wins here. The app has many states per card, and the owner judges it on polish and on a
phone. Radix gives keyboard and screen-reader behaviour that a hand-written radio group and sheet would have to
copy and test. The cost falls on contributors, not users: the bundle is committed, and the CI diff check keeps it
true to the source.

## 11. Phases and files

### 11.1 Phase 1: read-only session view and inbox

| File | Change |
|---|---|
| `plugins/taskgraph/skills/taskgraph/scripts/tg.py` | `make_handler`: Host check, `ThreadingHTTPServer`, CSP, routes `./` (app), `./assets/*`, `./graph` (the old page), `api/live`, `api/decisions`; `cmd_serve` unchanged otherwise |
| `plugins/taskgraph/skills/taskgraph/scripts/tgserve/__init__.py`, `providers.py`, `api.py` (new) | provider files, runner (timeout, cache, one call per project), decision card payload, `blocks_open` |
| `plugins/taskgraph/skills/taskgraph/app/` (new) | the React project of section 10.1: `src/main.tsx`, `src/App.tsx` (tabs, hash routes), `src/views/Live.tsx`, `src/views/Decisions.tsx`, `src/components/DecisionCard.tsx`, `SessionPanel.tsx`, `StatusBadge.tsx`, `src/components/ui/*` (shadcn), `src/lib/api.ts`, `src/index.css` (tokens) |
| `plugins/taskgraph/skills/taskgraph/scripts/web/` (new, built, committed) | the bundle |
| `plugins/taskgraph/skills/taskgraph/scripts/graph_template.html` | served at `./graph`; a link bar to Live and Decisions; "Live" section in the node panel |
| `.gitattributes`, `.github/workflows/validate.yml` | `scripts/web/**` generated; the `taskgraph-ui` job (build diff, size, Vitest, Playwright, axe) |
| `plugins/taskgraph/skills/taskgraph/app/tests/`, `app/e2e/` (new) | Vitest and Playwright suites, the fake provider |
| `plugins/taskgraph/skills/taskgraph/references/serve-api.md` (new), `references/cli.md`, `references/graph.md` | the protocols of section 4; the decision card fields |
| `plugins/agentic-team/scripts/run.py` | `session` command; provider file registration; `add` decision fields (`--option`, `--recommend`, `--default`, `--long-term`, `--due-at`, `--context-file`) |
| `plugins/agentic-team/scripts/transcript_tail.py` (new) | backward reader, record filter, tool one-liners, redaction |
| `plugins/agentic-team/agents/manager.md`, `playbooks/run.md` | the new Escalation form |
| `plugins/agentic-team/docs/operations.md`, `docs/reference.md` | `session`, the provider file, `[view]` config |

### 11.2 Phase 2: answering

| File | Change |
|---|---|
| `plugins/agentic-team/model/decision/Decision.tla`, its cfgs, `NOTES.md` (new, checked 2026-11-30) | the model of 7.6 |
| `plugins/agentic-team/scripts/run.py` | `decide` (with `--custom-file`, `--default`, `--override`, `--replanned`); `record`: `decided` (with `— needs re-plan`), `decision … needs re-plan since`, `decision-replanned`, `decision-defaulted`, `decision-repaired`, `decision-override`, `decision-closed-unanswered`; defaults for all operator decisions; `approve_due` onto `decide`; provider file gains `decide` |
| `plugins/agentic-team/scripts/mailbox.py` | the decision doorbell text constant |
| `plugins/agentic-team/agents/manager.md`, `playbooks/run.md` | the Manager answers with `run decide --via manager`; never bare `tg done` on a decision; a `needs re-plan` line: re-plan, then `run decide <id> --replanned` |
| `plugins/agentic-team/docs/messaging.md`, `docs/operations.md` | the decision doorbell; `locks/decision-<id>.lock` |
| `plugins/taskgraph/skills/taskgraph/scripts/tgserve/api.py`, `tg.py` | POST route, CSRF token in the page, Origin, proof, identity map from `~/.taskgraph/serve.toml`; a fresh read after a failed `decide`; `tg start --if-open` (the status check inside the write) |
| `plugins/taskgraph/skills/taskgraph/app/src/components/DecisionCard.tsx`, `ConfirmBar.tsx`, `CustomAnswer.tsx`, `ResultBanner.tsx`, `views/History.tsx`; `scripts/web/` rebuilt | choose, note, custom answer, confirm, result states, History |
| `plugins/taskgraph/skills/taskgraph/app/e2e/answer.spec.ts` (new) | the answer flows against `tg serve` with a fake handler |
| `~/projects/page-gate` (other repository, its own session) | section 8.2 |

### 11.3 Phase 3: outline

| Action | Command | Open point |
|---|---|---|
| Answer a permission prompt | `run.py prompt <task> --allow-once \| --deny` | The CLI has no confirmed way to answer another session's prompt. Until it has, the page shows the prompt and the `claude attach` line to copy |
| Send a message to a worker | `run.py steer <task> --file f --by <login>` (exists) | Steer limits stay (`messaging.md`) |
| Stop a session | `run.py stop <task>` (exists) | Counts as an attempt; the page says so before it confirms |

Each action is a POST that calls a command from the provider file, under the same rules as section 8.

## 12. Testing

**Phase 1, taskgraph (`tests/test_serve_api.py`, new).**
- A fake provider: a Python script in the test's temp folder that prints a fixed reply, sleeps, exits 1 or prints
  bad JSON, chosen by an environment variable. Tests: reply passed through; timeout → `provider failed`; cache hit
  within 3 s; one call at a time per project; missing provider → `no session provider`.
- Host check: wrong `Host` → 421 on every route.
- `api/decisions`: card fields, sorting (overdue, deadline, `blocks_open`, undated), `blocks_open` through two
  levels, `answerable` false without a handler or identity.
- Threading: a slow fake provider does not delay `GET ./version`.

**Phase 1, agentic-team (`tests/test_session_view.py`, new).**
- Status mapping: one test per row of 5.1, with fake `claude agents` rows as in `test_run.py`.
- Tail reader: a synthetic JSONL with a partial first line, a 3 MB record, sidechain records, thinking blocks,
  unknown types; the block boundary falls inside a UTF-8 character.
- Cost: a 50 MB file reads at most 2 MiB (count the bytes read through a wrapped file object).
- Redaction corpus: each rule of 5.3 with a positive and a near-miss negative.
- `add` refuses an operator decision without options, default, long-term or deadline.

**Phase 2, agentic-team (`tests/test_decide.py`, new).**
- Each transition T4 to T21 of 7.4, and each case of 7.5.
- Custom answer: the row body indents every line, so a line `Answer: x` in the text is not read as a field; NUL
  refused; 4,001 characters refused; the decision stays open and its tasks stay out of `ready` until `--replanned`;
  `--replanned` from a non-Manager session is refused; no default applies after a custom row.
- Race: two `decide` processes started together (a barrier); exactly one exit 0, one exit 3.
- Crash after the row (a fake `tg` that fails `done`): exit 0; the next `record` repairs and prints once.
- Repair by row: a custom row with no meta → `record` writes `needs_replan` and does not run `tg done`; a `REPLANNED`
  row with `needs_replan` still set → `record` removes it and runs `tg done`.
- `--replanned` after an option winner, or a second time, is refused with exit 2.
- A bare `tg done` between step 4 and step 6 of a custom answer: the node stays done (`tg start --if-open`).
- `run.py answer --decision` between step 5 and step 6 pastes the winning row's answer.
- Doorbell: a test Unix socket server receives one line; no socket → `queued`; refused connect → `failed`.
- Default: a past `due_at` → DEFAULTED row, then a page answer → exit 5.
- The TLA+ model passes with the statechart skill; a test checks the transition table here against the model's
  action names, as `phase-edges.json` does for the lifecycle.

**Phase 2, taskgraph.**
- A fake handler script with each exit code of 4.3; the POST reply maps them to the states and HTTP codes of 10.4.
- A custom answer reaches the handler as `--custom-file`, never in argv.
- `./` carries the CSP header and the CSRF meta tag; `./assets/../tg.py` and other bad names → 404.
- The UI suites of section 10.7.
- CSRF missing or wrong → 403; `Origin` wrong → 403; no proof → 403; login not in `deciders` → 403; body over
  16 KiB → 413; note passed by file, never in argv (the fake handler records its argv).

**Manual check, both phases.** Through page-gate from the iPhone: Live view on a running task; one answer with the
Manager online and one with it offline; then `run.py record` prints `decided`.

## 13. Owner decisions

| # | Question | Recommendation | Decision (owner, 2026-11-30: as recommended) |
|---|---|---|---|
| Q1 | UI chrome language: English (as code rules say) or Chinese? | English chrome, decision content as written. One string table makes a later switch cheap | English |
| Q2 | Without agentic-team, should Taskgraph answer decisions with its own command? | No. Read-only keeps Taskgraph small and every write behind one tested path | Read-only |
| Q3 | Should an answer after the default be sent as an override, or refused? | Override, so your choice is never lost; the Manager re-plans | Override |
| Q4 | Who may answer: only `decider=operator` with your login? | Yes; the identity map allows more later | Only you, only `operator` |
| Q5 | Poll interval of the Live view | 5 s while visible, none when hidden | 5 s |
| Q6 | Should the Live view show the Manager's own session too? | Not in phase 1: its tail holds your chat. Add it later behind a toggle | Hidden |
| Q7 | Is a required deadline and default on every operator decision acceptable? | Yes: it is your rule already; `hold` stays possible for decisions that must wait for you | Required |
| Q8 | After a custom answer, may the Manager release the tasks the answer does not touch before its full re-plan? | No in phase 2: one `--replanned` releases all. Partial release adds a state per task for little gain | All stay blocked until `--replanned` |
| Q9 | Should a re-plan after a custom answer come back to you for approval? | No, unless the plan itself needs you; then the Manager adds a new decision, as for any decision | No approval step |

## 14. Not verified

- **`claude agents --json --all` output.** It did not return JSON in the design session's shell. The row fields here
  (`id`, `sessionId`, `name`, `cwd`, `status`, `state`, `waitingFor`, `pid`, `startedAt`) come from `run.py` and its
  tests, not from a live call. The `waitingFor` text format (for example "Bash permission") is from test fixtures.
- **Transcript format.** Read from the tails of two local files on 2026-11-30 (Claude Code of that date). The
  format is not a public contract, so the reader ignores unknown types and tests use synthetic files.
- **Answering a permission prompt remotely** (phase 3) needs a CLI capability that was not confirmed.
- **Package versions.** The pins in 10.1 are known releases, not checked against the npm registry in this design
  session. The first implementation task checks them.
- **page-gate identity.** Verified absent today (section 8.2). The header names are this spec's proposal.
