# Spec: live session view and decisions inbox

Status: draft for owner review, 2026-11-30. Target: taskgraph 1.24.0 and agentic-team 0.35.0 (phase 1), then
taskgraph 1.25.0 and agentic-team 0.36.0 (phase 2).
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
   question Q1.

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

Exit codes: 0 done; 2 refused (the message names why); any other code, a timeout (8 s) or invalid JSON shows
`provider failed: <first line of stderr>` on the page. Taskgraph caches a reply for 3 s per project and task set,
and runs at most one provider call per project at a time. A second poll waits for the running call.

### 4.3 Decision handler protocol

```bash
<decide...> <id> --choice <key> [--note-file <path>] --by <login> --via page --json
```

| Exit | JSON `state` | Meaning |
|---|---|---|
| 0 | `recorded` | The row is written and the decision is done. `delivery` is `socket`, `queued` (no live Manager) or `failed` (the row stands; the next `record` picks it up) |
| 3 | `already_decided` | Another answer won. `winner` has `choice`, `by`, `via`, `at`, `row` |
| 4 | `closed` | The decision is done with no answer row, or it is gone |
| 5 | `defaulted` | The deadline default was applied before this answer. `winner` as for 3 |
| 2 | `refused` | Bad input: unknown choice, not an operator decision, the identity is not allowed |

Taskgraph writes the note to a 0600 temp file, passes it, and removes it. It never puts the note in argv.

### 4.4 Taskgraph HTTP API

All URLs are relative to the page, because page-gate mounts the server at `/taskgraph/` and strips the prefix.

| Method and path | Phase | Returns |
|---|---|---|
| `GET ./` , `GET ./data.json`, `GET ./version` | today | The graph page and its data, unchanged |
| `GET ./live?project=P` | 1 | The Live view page |
| `GET ./decisions?project=P` | 1 | The Decisions view page |
| `GET ./api/decisions?project=P` | 1 | Open decisions with their card fields, `blocks_open` count, `answerable` flag per decision; history of the last 30 days |
| `GET ./api/sessions?project=P[&task=N]` | 1 | The provider reply for the in-progress tasks of P (or task N) |
| `POST ./api/decisions/<id>/answer` | 2 | Body `{"choice": "B", "note": "...", "seen_version": 1234}`; reply is the handler JSON plus `http_status` |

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
the tests (section 11).

### 5.4 The Live view

- One card per in-progress task, sorted: sessions that need the owner first (`waiting_prompt`, `stuck`, `quiet`),
  then `busy`, then the rest.
- The card head shows the task id and title, the attempt, and the badge of each session. A tap opens the panel: the
  session's tail, newest at the bottom, with tool lines collapsed to one line and results in a muted box.
- The page polls `api/sessions` every 5 s while it is visible, and stops when the tab is hidden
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

`blocks_open` is computed by Taskgraph: the open tasks that wait on the decision, directly or through their
dependents. A decision with no `options` shows its notes and a free-text answer box; its handler gets
`--choice other`.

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
  O->>G: POST api/decisions/57/answer {choice B, note}
  G->>G: Tailscale login, passkey cookie, Origin, JSON, size
  G->>T: forward + X-Page-Gate-Login + X-Page-Gate-Proof
  T->>T: Host, proof, CSRF token, identity maps to decider
  T->>D: decide 57 --choice B --note-file f --by login --via page --json
  D->>D: take locks/decision-57.lock
  D->>S: read decision 57 and its decision rows
  alt open and no decision row
    D->>S: result add 57 --kind decision --status DECIDED
    D->>S: edit 57 --notes, meta decided_*, then done 57
    D->>D: release lock
    alt Manager socket accepts
      D->>M: doorbell "agentic-team: decision #57 has answer #R. Run: run record"
      D-->>T: 0 recorded, delivery socket
    else no live socket
      D-->>T: 0 recorded, delivery queued
    end
  else a decision row exists
    D->>D: release lock
    D-->>T: 3 already_decided or 5 defaulted, with the winner
  end
  T-->>O: card shows the result state
  Note over M: Later, any Manager drain
  M->>D: run.py record
  D-->>M: decided #57: B (operator via page)
```

### 7.2 What `decide` does, in order

1. Take `.agentic-team/locks/decision-<id>.lock` (flock, wait at most 30 s). For a workflow approval decision, take
   `workflow.lock` too, in the order workflow then decision.
2. Read the decision again from the store, not from the cache (`--fresh` on GitHub).
3. Refuse with exit 2 when the decision is not `decider=operator` (or the `decider` that `--by` maps to), or the
   choice is not an option key (`other` is allowed only for a decision with no options).
4. Read the decision's rows of kind `decision`. When one exists, the lowest row id wins: answer exit 3 (or 5 when
   its status is `DEFAULTED`). When none exists and the decision is done, answer exit 4.
5. Add the row: `result add <id> --kind decision --status DECIDED --by operator --summary "<choice>: <label>"`,
   with a body of `Choice:`, `Label:`, `Note:`, `Via:` (`page`, `manager`, `cli`), `At:`.
6. Write meta `decided_choice`, `decided_by` (`operator` or `run.py`), `decided_at`, `decided_row`; write the
   notes (the chosen label, the note, the old notes below a rule); for an approval decision, use `close_approval`
   with outcome `operator`. Then `tg done <id>`.
7. Release the locks.
8. Ring the Manager: `mailbox.post_line(manager_socket(run), doorbell)` when `manager_socket` returns a path.
   The doorbell carries no instruction beyond the fixed `Run:` command, as for the worker doorbell. A Manager in
   `bypassPermissions` holds the doorbell for approval, as it does a worker's (`messaging.md`); `wait` still wakes
   on the status change.
9. Print the JSON of section 4.3.

`--by <login>` serves the authorization check only. No login or e-mail address is written to a row, to meta or to
notes: on a GitHub project a row becomes an issue comment and meta reaches the issue body. The page shows "by you"
from the identity match, not from stored data.

**Fields that exist today.** `meta.ask` stays the link from a decision to a worker's ask; `asked_by.ask` repeats it
for the card only. `run.py answer --decision` reads `decided_choice` and its label first, then the note, and pastes
that as the answer, not the whole notes. A `default` that is not an option key (free text on a decision made before
this change) renders as text, and the notice line prints the option's label when it is a key.

**Repair.** When step 6 fails after step 5, the row stands. The next `decide` on the decision and every `record`
find an open decision with a winning row and finish step 6 (`decision-repaired #57` line). The page shows
"Recorded" because the row exists.

**Override.** A late answer (exit 3 or 5) is not lost: the page offers "Send as override". That calls
`decide --override`, which adds a row with status `OVERRIDE` and changes nothing else. `record` prints
`decision-override #57: winner A (default), owner now says B`, and the Manager re-plans. The first row stays the
winner for every rule in this spec.

### 7.3 Pick-up by a Manager

- `record` prints `decided #57: B "先发布，迁移下周做" (operator via page)` once for each decision whose winning row is
  newer than meta `decided_seen`, then writes `decided_seen = <row id>`.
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
  Open --> Repairing: decide, row added, done failed
  Repairing --> Decided: record or decide repairs
  Open --> Defaulted: decide --default from record
  Open --> ClosedNoAnswer: bare tg done or tg rm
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

The lock is a phase of the caller, not a state of the decision. T5 to T11 run while the caller holds
`locks/decision-<id>.lock`, and each reads the decision again inside the lock.

| # | From | Event | Guard | To | Side effects |
|---|---|---|---|---|---|
| T1 | — | `run.py add --type decision` | fields valid | Open | node created; `decision` notice queued |
| T2 | — | `add` of a workflow approval | stage not merged | Pending | node with `approval_state=pending` |
| T3 | Pending | `record` sees the stage merged | — | Open | `open_approval`; notice queued |
| T4 | any | `decide` | choice invalid, or identity not allowed | (unchanged) | exit 2 |
| T5 | Open | `decide` | no decision row | Decided | row DECIDED; meta and notes; `tg done`; dependents unblock |
| T6 | Open | `decide`, then `tg done` fails | row written | Repairing | exit 0 `recorded`; `record` warns |
| T7 | Repairing | `record` or `decide` | winning row, node open | Decided | meta, notes, `tg done`; `decision-repaired` line |
| T8 | Decided, Delivered, Seen, Overridden | `decide` (not `--override`) | a DECIDED row wins | (unchanged) | exit 3 with the winner |
| T9 | Defaulted, Seen, Overridden | `decide` (not `--override`) | a DEFAULTED row wins | (unchanged) | exit 5 with the winner |
| T10 | ClosedNoAnswer | `decide` | node done or gone, no row | (unchanged) | exit 4 |
| T11 | Open | `decide --default` (from `record`) | deadline passed, default not `hold`, no decision row | Defaulted | row DEFAULTED; `tg done`; `decision-defaulted` line |
| T12 | Open | `tg done` or `tg rm` outside `decide` | — | ClosedNoAnswer | `record` prints `decision-closed-unanswered #N` |
| T13 | Decided | doorbell | `manager_socket` live | Delivered | one socket post; no retry |
| T14 | Decided, Delivered, Defaulted | `record` | winning row > `decided_seen` | Seen | `decided` line; `decided_seen` written |
| T15 | Decided, Defaulted, Seen | `decide --override` | identity answerable | Overridden | row OVERRIDE; doorbell |
| T16 | Overridden | `record` | override row > `decided_seen` | Seen | `decision-override` line |

### 7.5 The cases

| Case | What happens | What the owner sees |
|---|---|---|
| Page and Manager answer at once | Both call `decide`. The lock orders them. The second finds the first row: exit 3 | "Already decided by the Manager 2 min ago: A". Button: "Send B as override" |
| Two page tabs answer at once | Same as above | Same, "by you" |
| Answer after the default | `record` applied the default (row DEFAULTED). The answer gets exit 5 | "Default applied at 18:00: B". Button: "Send override" |
| Decision closed meanwhile | Exit 4 | "Closed without an answer (#57 is done). Nothing was recorded." |
| Decision removed | Exit 4 | Same, "removed" |
| Handler fails after the row | Exit 0, `recorded`; repair at the next `record` | "Recorded. Manager offline: picked up at next drain" |
| Handler fails before the row | Exit 1 or timeout | "Not recorded. Try again." The choice stays selected |
| Doorbell fails | Exit 0, delivery `failed` | "Recorded. Manager offline: picked up at next drain" |
| Page is stale (`seen_version` older) | The server checks nothing extra; `decide` decides on fresh data | Same as above rows |

### 7.6 Invariants for the TLA+ model

`model/Decision.tla` models one decision with these actors: two answerers (page, Manager), `record` (default,
repair, pick-up), an outside `tg done`, crashes between steps 5 and 6 and between 6 and 8, and a Manager that comes
and goes. The model is checked with the statechart skill before phase 2 implementation starts, and the chart in
7.4 is replaced by the checked one.

| Name | Kind | Statement |
|---|---|---|
| `DeliveredImpliesRecorded` | safety | a doorbell or a `decided` line for a decision implies its winning row exists |
| `OneWinner` | safety | the winner (the lowest decision row) never changes once it exists |
| `DoneOnlyWithRowOrOutside` | safety | the node is done by `decide` or `record` only after a winning row exists |
| `DefaultOnlyWhenUnanswered` | safety | a DEFAULTED row is written only when no decision row exists |
| `LoserTold` | safety | every `decide` call ends with `recorded`, `already_decided`, `defaulted`, `closed` or `refused`; none ends silently |
| `NoUnblockBeforeRecord` | safety | a task blocked by the decision becomes ready only after a winning row exists, unless the node was closed outside |
| `EventuallySeen` | liveness | with fair `record` runs, every winning row and every override row is eventually printed to a Manager |
| `EventuallyDone` | liveness | with fair `record` runs, a decision with a winning row is eventually done (repair) |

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
| Long-term line | a left rule in `--rec`, label "Long-term right", text | — |
| Blocks chip | `#412 Subtitle migration` linking to `./?project=P&focus=412` | rest, focus |
| Context | collapsed by default; the worker's question, evidence links, file links | collapsed, open |
| Note box | appears after a choice; optional; 3 rows, grows | empty, filled |
| Confirm bar | "Answer B" primary button, "Cancel" | enabled, sending (spinner, disabled) |
| Result banner | recorded / delivered / Manager offline / already decided / defaulted / closed / failed | each with icon and one sentence |
| History row | choice, by whom, via, when, delivered or picked up | answered, defaulted, overridden |
| Empty state | "Nothing needs you." and the next known deadline, or "No decisions are open." | — |

### 9.5 Interaction

1. A tap on an option selects it (radio group: arrow keys move, Space selects). The note box and the confirm bar
   appear under the card.
2. "Answer B" sends. The button shows a spinner; the options are disabled.
3. The result replaces the footer:
   - `recorded` + `socket`: "Recorded · Delivered to the Manager".
   - `recorded` + `queued` or `failed`: "Recorded · Manager offline: picked up at the next drain".
   - `already_decided` / `defaulted`: the winner, and "Send as override".
   - `closed`: "Closed without an answer".
   - failure before the row: "Not recorded. Try again." The choice stays.
4. After 4 s a recorded card leaves the list with a short collapse (no motion with `prefers-reduced-motion`), and the
   History count goes up. The History view shows the delivery state, and "Picked up by the Manager" once
   `decided_seen` covers the row.

### 9.6 Accessibility

- Every control is a native `button`, `input type=radio` or `textarea`. Tab order follows the card.
- Focus ring: 3 px `--accent` outline with 2 px offset, on every interactive element.
- Hit targets at least 44 × 44 px.
- The result banner is in an `aria-live="polite"` region.
- Decision text has `lang` from the content (`zh-CN` for this owner), so a screen reader reads it correctly.

## 10. Phases and files

### 10.1 Phase 1: read-only session view and inbox

| File | Change |
|---|---|
| `plugins/taskgraph/skills/taskgraph/scripts/tg.py` | `make_handler`: Host check, `ThreadingHTTPServer`, routes `live`, `decisions`, `api/sessions`, `api/decisions`; `cmd_serve` unchanged otherwise |
| `plugins/taskgraph/skills/taskgraph/scripts/tgserve/__init__.py`, `providers.py`, `api.py` (new) | provider files, runner (timeout, cache, one call per project), decision card payload, `blocks_open` |
| `plugins/taskgraph/skills/taskgraph/scripts/app_template.html` (new) | shared tokens and top bar; Live and Decisions views |
| `plugins/taskgraph/skills/taskgraph/scripts/graph_template.html` | top bar tabs; "Live" section in the node panel |
| `plugins/taskgraph/skills/taskgraph/references/serve-api.md` (new), `references/cli.md`, `references/graph.md` | the protocols of section 4; the decision card fields |
| `plugins/agentic-team/scripts/run.py` | `session` command; provider file registration; `add` decision fields (`--option`, `--recommend`, `--default`, `--long-term`, `--due-at`, `--context-file`) |
| `plugins/agentic-team/scripts/transcript_tail.py` (new) | backward reader, record filter, tool one-liners, redaction |
| `plugins/agentic-team/agents/manager.md`, `playbooks/run.md` | the new Escalation form |
| `plugins/agentic-team/docs/operations.md`, `docs/reference.md` | `session`, the provider file, `[view]` config |

### 10.2 Phase 2: answering

| File | Change |
|---|---|
| `plugins/agentic-team/model/Decision.tla`, `decision.cfg` (new) | the model of 7.6, checked first |
| `plugins/agentic-team/scripts/run.py` | `decide` (with `--default`, `--override`); `record`: `decided`, `decision-defaulted`, `decision-repaired`, `decision-override`, `decision-closed-unanswered`; defaults for all operator decisions; `approve_due` onto `decide`; provider file gains `decide` |
| `plugins/agentic-team/scripts/mailbox.py` | the decision doorbell text constant |
| `plugins/agentic-team/agents/manager.md`, `playbooks/run.md` | the Manager answers with `run decide --via manager`; never bare `tg done` on a decision |
| `plugins/agentic-team/docs/messaging.md`, `docs/operations.md` | the decision doorbell; `locks/decision-<id>.lock` |
| `plugins/taskgraph/skills/taskgraph/scripts/tgserve/api.py`, `tg.py` | POST route, CSRF token in the page, Origin, proof, identity map from `~/.taskgraph/serve.toml` |
| `plugins/taskgraph/skills/taskgraph/scripts/app_template.html` | choose, note, confirm, result states, History |
| `~/projects/page-gate` (other repository, its own session) | section 8.2 |

### 10.3 Phase 3: outline

| Action | Command | Open point |
|---|---|---|
| Answer a permission prompt | `run.py prompt <task> --allow-once \| --deny` | The CLI has no confirmed way to answer another session's prompt. Until it has, the page shows the prompt and the `claude attach` line to copy |
| Send a message to a worker | `run.py steer <task> --file f --by <login>` (exists) | Steer limits stay (`messaging.md`) |
| Stop a session | `run.py stop <task>` (exists) | Counts as an attempt; the page says so before it confirms |

Each action is a POST that calls a command from the provider file, under the same rules as section 8.

## 11. Testing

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
- Each transition T4 to T16 of 7.4, and each case of 7.5.
- Race: two `decide` processes started together (a barrier); exactly one exit 0, one exit 3.
- Crash after the row (a fake `tg` that fails `done`): exit 0; the next `record` repairs and prints once.
- Doorbell: a test Unix socket server receives one line; no socket → `queued`; refused connect → `failed`.
- Default: a past `due_at` → DEFAULTED row, then a page answer → exit 5.
- The TLA+ model passes with the statechart skill; a test checks the transition table here against the model's
  action names, as `phase-edges.json` does for the lifecycle.

**Phase 2, taskgraph.**
- A fake handler script with each exit code of 4.3; the POST reply maps them.
- CSRF missing or wrong → 403; `Origin` wrong → 403; no proof → 403; login not in `deciders` → 403; body over
  16 KiB → 413; note passed by file, never in argv (the fake handler records its argv).

**Manual check, both phases.** Through page-gate from the iPhone: Live view on a running task; one answer with the
Manager online and one with it offline; then `run.py record` prints `decided`.

## 12. Open questions for the owner

| # | Question | Recommendation | Default if no answer by 2026-12-04 |
|---|---|---|---|
| Q1 | UI chrome language: English (as code rules say) or Chinese? | English chrome, decision content as written. One string table makes a later switch cheap | English |
| Q2 | Without agentic-team, should Taskgraph answer decisions with its own command? | No. Read-only keeps Taskgraph small and every write behind one tested path | Read-only |
| Q3 | Should an answer after the default be sent as an override, or refused? | Override, so your choice is never lost; the Manager re-plans | Override |
| Q4 | Who may answer: only `decider=operator` with your login? | Yes; the identity map allows more later | Only you, only `operator` |
| Q5 | Poll interval of the Live view | 5 s while visible, none when hidden | 5 s |
| Q6 | Should the Live view show the Manager's own session too? | Not in phase 1: its tail holds your chat. Add it later behind a toggle | Hidden |
| Q7 | Is a required deadline and default on every operator decision acceptable? | Yes: it is your rule already; `hold` stays possible for decisions that must wait for you | Required |

## 13. Not verified

- **`claude agents --json --all` output.** It did not return JSON in the design session's shell. The row fields here
  (`id`, `sessionId`, `name`, `cwd`, `status`, `state`, `waitingFor`, `pid`, `startedAt`) come from `run.py` and its
  tests, not from a live call. The `waitingFor` text format (for example "Bash permission") is from test fixtures.
- **Transcript format.** Read from the tails of two local files on 2026-11-30 (Claude Code of that date). The
  format is not a public contract, so the reader ignores unknown types and tests use synthetic files.
- **Answering a permission prompt remotely** (phase 3) needs a CLI capability that was not confirmed.
- **page-gate identity.** Verified absent today (section 8.2). The header names are this spec's proposal.
