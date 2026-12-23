# Design: a program runs the loop, a model makes the judgements

Status: the owner accepted the order on 2026-12-23: the merge queue first, the task steps only after a new measurement. The questions in section 9 are open. Nothing is built. It starts after the hardening versions and steps B2 to B5 of [simplify.md](simplify.md).

## 1. Proposal

Two model sessions run loops today: the pr-manager and the Manager. Replace the mechanical part of both with one program, `run.py loop`, in two stages that can stop on their own:

1. **The merge queue.** The program takes over the pr-manager's work. A model is started only to explain a red run.
2. **The task steps.** The program records, starts verifiers, closes passed tasks and launches the tasks that the Manager released. The Manager plans, answers, handles failures and talks to the owner.

Stage 1 comes first: it removes the most model turns, and almost all of its steps are fixed rules already. Stage 2 is decided after stage 1, on a new measurement.

## 2. Where the turns go

honest-router, 2026-11-23 to 12-22, one Manager session and ten pr-manager sessions, on 0.50.0 or older at the end. Counted from the transcripts by command name.

| Session | Turns | Cache read | Of them mechanical |
| --- | --- | --- | --- |
| Manager | 28,985 | 4.3B | 25% are in wake-ups that did nothing but wait, record, verify, close, launch or reply; 35% are single turns of that kind |
| pr-manager | 14,523 | 4.1B | 4,426 (30%) are in the 1,424 of 2,946 rounds that changed nothing; most of the others follow a fixed rule |

- The Manager's other 65% are plan edits, answers, reading code, git and CI by hand, and text. This design does not remove them. About 8% look at requests or CI on GitHub; part of that should go with stage 1.
- 1,577 messages of the kind "filed, run record" and 529 "merged" messages woke the Manager. 0.51.0 already ends both. Its effect is not measured yet, so stage 2 must not count it as its own saving.
- The two cache figures are not one unit: the pr-manager ran on a cheaper model.

## 3. Who does what

```mermaid
flowchart TB
    owner([Owner])
    subgraph models ["Models: judgement"]
        mgr[Manager session]
        worker[Workers and verifiers]
        red[Red-run analyst, started when needed]
    end
    subgraph program ["run.py loop: fixed steps"]
        queue["Stage 1: queue, batch, CI, merge"]
        steps["Stage 2: record, verify, close, launch"]
    end
    tg[(Taskgraph)]
    host[(GitHub or GitLab)]
    owner <--> mgr
    mgr -->|plan, release, answers| tg
    worker -->|results, verdicts, asks| tg
    tg --> steps
    steps -->|start| worker
    steps -->|passed tasks| queue
    queue <--> host
    queue -->|failed run| red
    red -->|cause and evidence| queue
    program -->|one digest: what needs judgement| mgr
```

| Step | Program | Model |
| --- | --- | --- |
| Queue order | Task priority, then first in, first out; `urgent` first | The Manager sets priority or `urgent` |
| Build a batch, open it, watch CI, merge, catch up, rerun a cancelled run | Yes, with `pr-merge` as the only way to merge | No |
| A red run | Rerun once when it matches a flake pattern that the project lists; else take the batch apart as the analysis says | Names the cause and the request at fault |
| A conflict | Take the request out and report it | The Manager decides the fix |
| Record results, start a verifier, close on a verifier's pass | Yes | No |
| Close by hand, override a verdict, a second failure, a premise, an ask, a decision | Report it | Manager or owner |
| Launch | Only a ready task that the Manager released, up to the concurrency limit, and only if it needs no dependency check | The Manager writes scope, tier and risk, then releases |

## 4. How it works

- **It adds no second state.** Each step is an existing `run.py` command in a process of its own. Taskgraph stays the source of truth, and the queue moves from `pr-queue.md` to the tasks' meta. The safe retries of 0.52.0 make it possible to kill the program at any point and start it again.
- **It uses the installed version at each step.** A running Manager keeps the old plugin path until it is restarted; a program that looks the path up each time does not.
- **One program per project.** It holds a lock. `STOP` in the standing orders stops every step that starts or merges something, as today.
- **The Manager gets digests.** The program sends one message when something needs judgement, not one per event. The Manager no longer runs `wait`.
- **Account handover.** The program stops with the Manager of account A and starts with the Manager of account B, because the sessions it starts belong to the login it runs under.

## 5. What it does not fix

**It is not a security boundary by itself.** The program and the sessions run as the same user. The permission rules can drop `pr-merge` and `gh pr merge` for every model session, because none needs them any more. That stops a mistake, not a session that writes its own script. A real boundary needs a host credential that only the program can read, for example under another macOS user. That is a separate decision.

## 6. Risks

| Risk | Answer |
| --- | --- |
| A bug repeats faster than a model would | At most 3 tries of one step on one task, then it stops that task and reports; a limit on launches and merges per hour |
| Nobody notices an odd case that fits the rules | Shadow mode first (section 7); each action is an event in the log and in the Manager's digest |
| The program dies in silence | launchd restarts it; it writes a heartbeat; `status` and `prime` say when that is old |
| Project rules are prose today (honest-router has about 1,400 words for its pr-manager) | They become settings: batch size, merge method, flake patterns, summary jobs. A rule that fits no setting stays with the analyst. Every rule must have a place before the switch |
| More code in a code base that is already too large | It comes after B2 to B5, in a module of its own, and each stage deletes what it replaces |

## 7. Order and stop conditions

| Step | What | Go on when |
| --- | --- | --- |
| 0 | Upgrade honest-router; do B2 to B5; measure one week | The new count of turns exists |
| 1a | The queue program runs in shadow mode: it logs what it would do next and does nothing | Over at least 50 merges, every difference from the pr-manager is explained, and no merge would have been wrong |
| 1b | It takes over; the pr-manager stays as the way back for two weeks | No wrong merge; median time from verified to merged is no worse |
| 1c | Delete `agents/pr-manager.md`, its address files and its messages | |
| 2a | Measure again. Shadow mode for record, verify, close and launch | Mechanical wake-ups are still at least 15% of the Manager's turns; else stop here |
| 2b | It takes over these steps; `wait` goes | As 1b, and no task launched that the Manager would have held back |

**Expected saving.** Stage 1: most of the pr-manager's 14,500 turns a month; what stays is the analysis of red runs (about 190 reports of a failure, conflict or stuck request in the month, counted by keyword). Stage 2: 25% of the Manager's turns at most by whole wake-ups, less what 0.51.0 has already saved. Neither has been tested.

**Size.** My guess is 500 to 800 lines for stage 1 and 300 to 500 for stage 2, before tests and deletions. No prototype backs this.

## 8. Alternatives

| Alternative | Why not |
| --- | --- |
| Change nothing | The pr-manager keeps about half as many turns as the Manager for work that a rule decides |
| GitHub's merge queue | Not available to this repository on its plan, and GitLab projects would need another way |
| Only a smaller pr-manager prompt with longer waits | Cheap, and removes many of the idle rounds. It is the fallback if shadow mode shows that the queue needs more judgement than expected |
| One program that also plans | Planning is judgement; it stays with the Manager and the owner |
| Start again with a new code base | It would lose the tested task rules, and those are what the program calls |

## 9. Open questions

| # | Question | Default |
| --- | --- | --- |
| Q1 | May the program merge with no model in between? | Yes, under the same `MERGE:` permission that the pr-manager has today, given again by the owner for the program |
| Q2 | May it launch tasks itself? | Decide at step 2a |
| Q3 | Does `claude --bg` work from launchd with the owner's login? | Test before stage 1b; if not, the program runs in a terminal session |
| Q4 | Is agentic-team better than one session with subagents? | Not known. Before stage 2, run 10 similar tasks each way and compare tokens, time and first-pass rate |
