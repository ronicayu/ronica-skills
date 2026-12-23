# Spec: a smaller agentic-team

Status: draft, 2026-12-19. On 2026-12-19 the owner kept workflows, CI-only verify, GitLab and the advisor agent mode, and removed 0.6.0 handling, repoint and several profiles under one Manager. Base: agentic-team 0.49.0, taskgraph 1.28.0. The owner accepted the four defaults in section 2 on 2026-12-19. Part A and B1 are merged (0.50.0, 0.51.0). B2 to B5 were changed on 2026-12-23 after a new count (section 4, "What a month of use shows") and ship together in 0.55.0.

## 1. Problem and goal

agentic-team has grown to 21,800 lines of scripts (run.py alone is 13,950), 31 `run` subcommands, about 56,000 words of docs and 29,000 lines of tests. Much of it is not used, and the part that is used spends most of the Manager's turns on events it does not need to see.

Measured on 2026-12-19 (method and limits in section 8):

| Fact | Number | Source |
| --- | --- | --- |
| Real `run` calls, honest-router 11-23 to 12-19 and video-making-tools 11-17 to 11-21 | 16,666; 11 subcommands make 99% | session transcripts |
| Subcommands never or almost never called | `advisor-brief`, `advise`, `stage`, `cleanup` 0; `repoint` 6, `notify-to` 5, `workflows` 2, `decide` 2, `inbox` 1, `roles` 1 | same |
| Tasks that used a workflow | 2 of 1,870 (one instance, video-making-tools; task #1010 is still open) | Taskgraph meta |
| Projects that set `[profiles]`, `ci_refs`, a GitLab host | none | `.agentic-team*.toml`, Taskgraph meta |
| Dependency-check runs and verdicts | 504 runs; 304 recorded, all `ok` | transcripts, depcheck rows |
| honest-router Manager: tool calls, of them `run wait` + `run record` | 22,087; 40% (plus about 500 reads of the wait output file) | one session, 26 days |
| Turns that a wake-up started, per task | 6,629 for 858 tasks: 7.7 per task | same |
| A wait's real length | median 4–4.5 min; 10% under 30 s; 10% over 17 min | notification times (2,583 waits) and output-file times (643) agree |
| Waits whose output held nothing the Manager must act on | 43% (276 of 640) | the 643 output files still on disk, all December |
| Messages from workers saying "filed …; run record" | about 2,700; the same result also ends the running `wait` | transcript |
| Messages from pr-manager | 1,391: `merged` 582, `order` 402, `ready` 80, `ci-failed` 58, `stuck` 38, `conflict` 24, other 207 | same |

Goal, in the owner's order of quality goals:

1. **State correctness stays as it is.** No task starts twice, no result is lost, verify is at the exact head, done means merged. Section 5 lists the invariants every step keeps.
2. **Visibility and control stay.** The task-and-session view stays (decision D3). Pause and STOP work as today.
3. **Throughput and cost improve.** Fewer turns per task for the Manager; less code for every session to read; fewer tests to run.

Out of scope: the team platform (PR #212) and anything that only matters across machines (decision D2); the taskgraph plugin; the phase state machine itself.

## 2. Decisions

| # | Decision | Owner's answer (2026-12-19) |
| --- | --- | --- |
| D1 | Workflows and stages | Keep (2026-12-19, replacing the first answer)|
| D1b | CI-only verify | Keep |
| D1c | GitLab | Keep |
| D1d | Tasks from 0.6.0 | Remove |
| D1e | Repoint | Remove |
| D1f | Advisor agent mode | Keep |
| D1g | Several Claude profiles under one Manager | Remove. The owner moves a whole team between accounts by handover instead: the Manager on account A stops its workers and pr-manager, and a new Manager on account B starts its own (section 5, I7) |
| D2 | Assume one Mac | Yes. The team platform stays a separate, later project |
| D3 | Task-and-session view (529 lines) | Keep |
| D4 | Dependency check before every launch | Only for `risk=high` tasks and tasks that `--depends` on an unmerged task |

Section 7 lists the later decisions.

## 3. Part A: delete what is not used

Each item removes the code, its tests, its docs, its config keys and its TLA+ configs in one commit. A removed config key is an error in `config.py check`, with the fix ("remove `[advisor]` from .agentic-team.toml"): no silent ignore, no compatibility layer.

| # | Remove | Files and keys | Lines (est.) | What is lost |
| --- | --- | --- | --- | --- |
| A3 | Repoint | `cmd_repoint`, `repointed_at` | 150 | Auto-done when another request carries the change (6 calls in total). `tg edit` plus a line in the run playbook replaces it |
| A5 | Legacy 0.6.0 tasks | `is_legacy`, `refuse_legacy`, old folder names | 260 | Nothing: no 0.6.0 task is open |
| A7 | Several Claude profiles under one Manager | `[profiles]`, tier `profile =`, `pick_profile`, the profile reasoning in launch and the mailbox | 300 | Workers on a second account under the same Manager. Nobody sets it; handover between accounts does not use it |
| A8 | Dependency check on every launch (D4) | the run playbook's step 4 and the Manager's instructions | text only | A check that found nothing in 304 recorded runs. It still runs for `risk=high` and for a `--depends` on an unmerged task |
| A9 | Docs word-count script | `scripts/prose_audit.py`, its test | 140 | Nothing at run time; the audit page under `docs/audit/` stays as history |

Total: about 850 lines of scripts, plus their tests and configs.

## 4. Part B: keep the guarantee, shrink the mechanism

B1 adds the new path first and deletes the old one after its measure has passed in honest-router. B2 to B5 delete in one version, on the evidence in "What a month of use shows".

### B1. Wake the Manager only for events it must act on

Today one task result wakes the Manager up to three times: `wait` returns, the worker sends "filed PASS; run record", and pr-manager later sends `merged`. 43% of waits return on a change that needs no action.

```mermaid
flowchart LR
    subgraph Today
        W1[worker files result] --> A1[wait returns]
        W1 --> B1[worker messages Manager]
        P1[PR state flips] --> A1
        S1[session state flips] --> A1
        K1[ack row] --> A1
        M1[pr-manager merges] --> C1[pr-manager messages merged]
        M1 --> A1
    end
    subgraph After
        W2[worker files result] --> A2[wait returns]
        M2[pr-manager merges] --> A2
        F2[CI failed, conflict, stuck] --> C2[pr-manager messages Manager]
    end
```

Changes:

1. **`wait` ignores two kinds of change and keeps waking on every other one, as before 0.51.0.** It ignores new rows that need no Manager action (`ack`, `answer`, `steer`, `triage`, `note`, `check` OK) and, while a pr-manager is live (its socket accepts and its session row is live and not stuck), request changes other than `MERGED`, `CLOSED`, or a new head when `[merge] after_rebase` is set. Sessions, CI and decisions still wake on any change. A first version also classified session rows inside `wait`; two reviews found it missed cases that `record` acts on (a verifier ending its turn after the worker filed, a worker idle after a revise), because it repeated `record`'s own classification. `record` stays the only place that classifies sessions.
2. **Workers stop messaging the Manager after a result.** The `{{NOTIFY}}` step leaves the brief; `notify-to` goes in the deletion version, and `manager.addr` stays (the pr-manager's reports and the next item need it). A worker's ask still goes through the mailbox; it ends `wait` as a new `ask` row. What replaced the notify step: `wait` notes its pid in `wait.pid`, and `mailbox.py report`, `ask` and `file-verify` post one line to `manager.addr` only when no `wait` runs. `record` writes the row ids it saw to `record-seen.json`, which `wait` takes as its baseline, so a row filed between `record` and `wait` is reported at the first poll.
3. **pr-manager reports only what needs the Manager:** `ci-failed`, `conflict`, `stuck` and judgement calls. It stops sending `merged` (record already marks a merged request through `pr_status`, and the merge now ends `wait`), `order` and `ready`.

Measure: turns started by a wake-up, per task. Today 7.7. Target: at most 4.5, from the same transcript count, over at least 100 tasks. Under 1 point less is "no measurable difference", and the step is reverted. If the target is missed, the next candidate is session changes, done by asking `record`'s own classification, not a second one.

Safety: `record` still reads everything, so nothing it files depends on what `wait` reports. A change `wait` no longer reports is seen at the next wake-up or at `wait`'s time limit (default 30 minutes, unchanged).

Lines: about −60 (notify-to, brief step); `wait` itself stays about the same size.

### What a month of use shows

Counted on 2026-12-23 in honest-router, 2026-11-23 to 12-23, from its Taskgraph rows (1,784 `task` rows, 1,408 `verify` rows) and the Manager's transcripts:

| Mechanism | Used |
| --- | --- |
| Report salvage, all three sources | 0 times; 11 sessions were filed `DIED`: 6 died at work, 4 failed, 1 ended with no report |
| Messages sent | 785 answers, 85 steers |
| Second try, pointer flag, a failed socket post | 0 in the 44 entries still on file; no `deliver-fallback`, `deliver-copy` or `steer-pending` event |
| How acked messages arrived | 439 by socket, 17 by resume |
| Worktrees removed after a merge | 370 session rows through `claude rm`, 6 through the folder path |
| Worktrees kept | about 270 `kept` lines, nearly all for ignored files that may be data |
| Lessons retro | `retro-due` printed 189 times, `run lessons` run 0 times; no project has a `lessons.md` table |
| Premise gate | `premise-hint` printed 106 times; 44 tasks have a premise |

So steps B2 to B5 need no week of running old and new paths side by side: a month of real use has already shown that the old paths are idle. The limit of this evidence: one project, one Mac, and transcripts show only what the Manager printed.

### B2. A Stop hook instead of report salvage

Changed on 2026-12-23: no Stop hook. The plan was a hook that blocks a worker from ending until its report passes. In the month above it could have helped at most 1 of about 1,800 attempts, and it would add a new way to block a session that waits for an answer. `record` keeps one source, the report file, for a session that wrote its report and ended before it filed it. The transcript and `claude logs` sources go.

Add the hook later if `DIED` rows of sessions that ended by themselves (`done`, not `failed` or `working`) pass 1% of the attempts in a month.

### B3. One message transport

The mailbox rows, their ids and the ack check stay. A message is posted once to the socket that the worker's check-in file names. With no ack in time, or with no process, the session is stopped and resumed once (`claude --bg --resume` with the options of its launch). After that `record` tells the Manager and delivers nothing more; a resume that did not start is tried again at the next `record`. A busy worker is stopped only with `--interrupt`. The state of a delivery is one word in the entry (`pending`, `socket`, `resume`). The registry lookup, the pointer flag with its hook after every tool call, the try counter and `[messaging] doorbell` go.

A test with the real CLI (2.1.357) found that a resumed session could lose its settings. The CLI starts a copy when an option is passed, as each revision did with `--name`, and also when it cannot read which sessions run. The copy has only the options that are passed, and its `SessionStart` source is `fork`, which the check-in hook did not match. All 24 revision sessions still listed in honest-router had no settings: no socket address and no deny rules. Every resume now passes all options, and the hook matches `fork`; the special case for an unexpected copy and its `deliver-copy` event go.

The model in `model/mailbox` was rerun on the changed delivery: every rule holds, except for one known limit (a running session that has no row), and each sensitivity config breaks as it must.

### B4. Worktree cleanup through `claude rm`

One function removes a folder, after a merge and after a verdict:

1. **Check what a removal would lose:** a live session, a container's bind mount (#40), an uncommitted change, an ignored file outside the disposable list, or a HEAD or branch tip that is not merged and that no other branch holds. For a verifier folder before the merge also a lock or a process. Any of these keeps the folder, with one line that says why.
2. **`claude rm`** for each session of the folder. Its `--discard-unpushed` is passed only for a commit that is merged or that another branch holds.
3. **If the folder is still there**, check sessions, lock and processes again, then a plain `git worktree remove`. This is the path for a folder whose session belongs to another account (I7).

`record` tries the kept folders again at most once in 30 minutes, and `run.py merged <id>` retries one task at once. This replaces the cache of #117: with 50 kept folders, a `record` between two sweeps makes 5 git calls (6 before), and a sweep makes 63 (112 before).

Lines: about −90, not the −570 of the first estimate: the checks are the part that prevents data loss, and they stay.

### B5. Smaller cuts

| Cut | What is lost |
| --- | --- |
| `run.py lessons`, the `lessons.md` table with its warn period, and `retro-due`. The retro is a playbook that reads the rows when the operator asks for it. The premise gate stays | The no-model class counting; a check that warns before it blocks |
| The price table. `run.py cost` keeps the token sums | Dollar estimates in `status` (decision D6) |
| The config keys, events, help texts and docs of the features that B2 to B5 remove | Nothing beyond the features |

## 5. Invariants every step keeps

| # | Invariant | Held by |
| --- | --- | --- |
| I1 | At most one live worker or verifier per task | task lock, `tg start --if-open`, live-session check in `launch` |
| I2 | Every attempt ends in exactly one row: a report, STOPPED or DIED | `record`; B2 keeps the report file as the one way to recover a report |
| I3 | Close only on a verdict for the exact head commit | `verify`, `close` |
| I4 | Done only when merged | `mark_merged`, `record`'s `pr_status` |
| I5 | No lost meta update between writers | guarded writes (`board.py`, #214) |
| I6 | At most three attempts; a premise after two same-category failures | `launch`, the premise gate |
| I7 | Account handover works: after the Manager on account A has stopped its sessions, a Manager on account B records A's sessions as stopped (it cannot list them), relaunches their tasks, and removes their worktrees | `record`, cleanup; B3 and B4 each add a test for it, because B3's resume fallback and B4's `claude rm` cannot reach a session of another account |

`model/Lifecycle.tla` stays the check for I1 to I4. A step that changes a transition updates the model and reruns its configs in the same commit.

## 6. Order and versions

The hardening spec (`docs/design/hardening.md`, 2026-12-20) serves the first two goals, so its versions 0.52.0 to 0.54.0 come before B2 to B5.

| Version | Content | Revert |
| --- | --- | --- |
| 0.50.0 | Part A | revert the commit |
| 0.51.0 | B1 new path: filtered `wait`, no `{{NOTIFY}}`, pr-manager report rules | revert; workers on old briefs still message, which is harmless |
| 0.55.0 | B2, B3, B4 and B5, as changed in section 4 | revert the pull request; the row format does not change |
| later | Delete `notify-to`, the old path of B1, when B1's measure has passed in honest-router | revert |

B2 to B5 go on one branch with one pull request, one commit or more for each step.

## 7. Later decisions

The owner accepted each default on 2026-12-19.

| # | Question | Answer | What the other answer would change |
| --- | --- | --- | --- |
| D5 | Roles as Claude Code agent files (`.claude/agents/<role>.md` with model, effort, skills), launched with `--agent <role>` | Not now | Yes: about −260 lines, but a project can no longer extend a shipped role ("extends") |
| D6 | Drop dollar estimates from `status` | Yes | No: the price table stays and goes stale at each model release |
| D7 | Trim the report format to Status, Head, Branch, Files, Summary; Evidence and Proof move to the verifier's method | Not now | Yes: about −580 lines, but more bad reports reach the verifier, which costs more than `check-report` |

## 8. Method and limits

- Call counts parse Bash tool calls in `~/.claude/projects/**/*.jsonl` and count only commands that run `run`, including the `R=…; $R <cmd>` form. Transcripts survive only from 11-17 (video-making-tools) and 11-23 (honest-router), so October is missing and features used only then would show as unused.
- Wake-ups and tool-call shares come from one honest-router Manager session (11-23 to 12-19). A wake-up is a turn started by a task notification, a peer message or the operator. Notifications that arrive during a running turn join that turn and are not counted as wake-ups.
- "Needs action" in the 43% is this spec's own rule (section 4, B1, item 1), applied to the 643 wait output files still on disk, all from December: about 15% of the waits.
- Line counts follow run.py's own section headers; the details are in the investigation notes of 2026-12-19, not in the repository.
