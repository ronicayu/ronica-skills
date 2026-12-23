# Design: a program runs the loop, a model makes the judgements

Status: the owner accepted the order on 2026-12-23: the merge queue first, the task steps only after a new measurement. On the same day the owner accepted the review step and the flow in section 3. The questions in section 10 are open. Nothing is built. It starts after the hardening versions and steps B2 to B5 of [simplify.md](simplify.md).

## 1. Proposal

Two model sessions run loops today: the pr-manager and the Manager. Replace the mechanical part of both with one program, `run.py loop`, and put a cheap review before the verifier. Three stages, and each can be the last:

1. **The merge queue.** The program takes over the pr-manager's fixed work: it orders the queue, catches requests up and waits for CI. The pr-manager session stays, smaller: the program wakes it when a merge is ready, and it confirms and merges (the owner's answer to Q1). It also explains a red run.
2. **The review.** A fresh session reads every change once. Only tasks with `risk=high` or no risk then go to a verifier (section 4).
3. **The task steps.** The program records, starts verifiers, closes passed tasks and launches the tasks that the Manager released. The Manager plans, answers, handles failures and talks to the owner.

Stage 1 comes first: it removes the most model turns, and almost all of its steps are fixed rules already. Stage 3 is decided after stage 2, on a new measurement.

## 2. Where the turns go

honest-router, 2026-11-23 to 12-22, one Manager session and ten pr-manager sessions, on 0.50.0 or older at the end. Counted from the transcripts by command name.

| Session | Turns | Cache read | Of them mechanical |
| --- | --- | --- | --- |
| Manager | 28,985 | 4.3B | 25% are in wake-ups that did nothing but wait, record, verify, close, launch or reply; 35% are single turns of that kind |
| pr-manager | 14,523 | 4.1B | 4,426 (30%) are in the 1,424 of 2,946 rounds that changed nothing; most of the others follow a fixed rule |

- The Manager's other 65% are plan edits, answers, reading code, git and CI by hand, and text. This design does not remove them. About 8% look at requests or CI on GitHub; part of that should go with stage 1.
- 1,577 messages of the kind "filed, run record" and 529 "merged" messages woke the Manager. 0.51.0 already ends both. Its effect is not measured yet, so stage 3 must not count it as its own saving.
- The two cache figures are not one unit: the pr-manager ran on a cheaper model.

## 3. Who does what

```mermaid
flowchart TD
    owner([Owner]) --> plan["Manager: plans, writes scope and risk, releases"]
    plan --> launch["Program: looks for a session or report, then starts the worker"]
    launch --> work["Worker: change, full checks, self-review"]
    work --> take["Program: takes the report, pins the commit"]
    take --> review["Reviewer: fresh session, reads the change and the code"]
    review --> found1{{"Product or test defect?"}}
    found1 -->|yes| again["Program: next attempt, at most 3"]
    found1 -->|no| risk{{"risk high or not set?"}}
    risk -->|yes| verify["Verifier: reruns the checks, probes"]
    verify --> found2{{"Product or test defect?"}}
    found2 -->|yes| again
    again --> work
    again -->|none left| except["Manager: exceptions, asks the owner"]
    risk -->|no| queue["Program: request, queue, catch-up"]
    found2 -->|no| queue
    queue --> ci{{"CI"}}
    ci -->|red| again
    ci -->|green| merge["pr-manager, woken by the program: confirms and merges the checked commit"]
    merge --> record["Program: records; other findings become follow-ups"]
    record -->|next task| launch
    classDef model fill:#dbe7ff,stroke:#3b66c4,color:#10244f
    classDef prog fill:#d9f2e0,stroke:#2f8a4e,color:#0f3a1e
    class plan,work,review,verify,except,merge model
    class launch,take,found1,again,risk,found2,queue,record prog
```

Blue is a model, green is the program. The program holds Taskgraph as its only state and sends the Manager one digest of what needs judgement.

| Step | Program | Model |
| --- | --- | --- |
| Queue order | Task priority, then first in, first out; `urgent` first | The Manager sets priority or `urgent` |
| Build a batch, open it, watch CI, catch up, rerun a cancelled run | Yes | No |
| Merge | Says that a head is ready, and wakes the pr-manager | The pr-manager confirms and runs `pr-merge`, or holds ([The merge confirmation](#the-merge-confirmation)) |
| A red run | Rerun once when it matches a flake pattern that the project lists; else take the batch apart as the analysis says | Names the cause and the request at fault |
| A conflict | Take the request out and report it | The Manager decides the fix |
| Record results, start the reviewer and the verifier, close on their pass | Yes | No |
| Judge a change | Reads the label of each finding and routes it | The reviewer; for `risk=high` or no risk, then the verifier |
| The worker disputes a finding | Passes the evidence on | The Manager decides |
| Close by hand, override a verdict, a second failure, a premise, an ask, a decision | Report it | Manager or owner |
| Launch | Only a ready task that the Manager released, up to the concurrency limit, and only if it needs no dependency check | The Manager writes scope, tier and risk, then releases |

## 4. The review

**Who.** A new session that the program starts for each change, with the model of the `judgement` tier (`opus`). It is not the worker's subagent, because the worker would choose what it sees and which findings count. It is not the Manager, because the diffs would fill the Manager's long session.

| | |
| --- | --- |
| Gets | The task text, the diff against the base, and the code at the pinned commit |
| Does not get | The worker's report, or the verdicts of earlier rounds |
| May | Read. It runs no build or test, writes nothing except its findings file, which the program files in Taskgraph, and has no host access |
| Returns | At most 6 findings. Each has a label, a `file:line` and the input or sequence that fails |
| Runs again | After each attempt that changes the diff; not after a rebase that keeps it |

**What sends work back.** The labels of the verifier exist already. For a code task, `behaviour`, `design`, `test` and `scope` send the work back, from the reviewer and the verifier alike. `claim`, `stale-ref`, `evidence` and `shots` become follow-ups. A finding without a label counts as `behaviour`. For `design-doc` and `schema` tasks nothing changes: the document is the product there, and a verifier always judges it.

**Why.** Measured on honest-router, 2026-11-23 to 12-23:

- Of 748 merged tasks with a verifier, 10 (1.3%) had a serious product defect that it found: 8 with `risk=high` and 2 with no risk. None of the 292 tasks with `medium` or `low` had one (95% upper bound 1.2%).
- Of 206 rejections, 14 were for a serious product defect, 43 for a minor one, 54 for a test, and 95 for documents, wording, environment or process.
- A read-only review of 18 past commits, blind to the old verdicts, found 9 of 12 known serious defects and part of a tenth (95% interval for 9 of 12: 43% to 95%). It cost about a quarter of the verifier. In the 6 commits that had passed, it also found at least one real defect that the verifier had missed.

**Expected saving.** A model that resamples 354 real tasks gives this cost per merged task, in million input-equivalent tokens (input 1, output 5, cache read 0.1, cache write 1.25; no price difference between models):

| Setup | Cost | Share |
| --- | --- | --- |
| Today | 5.37 | 100% |
| Stage 1 | 4.82 | 90% |
| Stages 1 and 2 | 4.53 | 84% |
| All stages | 4.26 | 79%; 85% if the review finds only 43% |
| All stages, but every change to an existing test still goes to a verifier (Q5) | 4.47 | 83% |

The stage 3 figure assumes that the mechanical 25% of the Manager's turns is also 25% of its tokens. "Serious defects" counts only what a verifier found; what both miss is not known. A reviewer of the same model as the worker may share its blind spots; that is not tested, and neither is a cheaper model as reviewer.

## 5. How it works

- **It adds no second state.** Each step is an existing `run.py` command in a process of its own. Taskgraph stays the source of truth, and the queue moves from `pr-queue.md` to the tasks' meta. The safe retries of 0.52.0 make it possible to kill the program at any point and start it again.
- **It uses the installed version at each step.** A running Manager keeps the old plugin path until it is restarted; a program that looks the path up each time does not.
- **It keeps the mechanisms that safety needs.** A small TLA+ model of this flow, with crashes at any step, a second scheduler, dying sessions and late commits, breaks a rule when any one of these is missing: one scheduler at a time; a lookup by a fixed name before a start; reports and branches that outlive the session; a merge of only the commit that CI passed; a merge only when CI ran against the present target; a question to the host whether a request is merged already. The limit on attempts is not needed for safety, but without it a failing task never ends. The model goes into `model/` with stage 1.
- **One program per project.** It holds a lock. `STOP` in the standing orders stops every step that starts or merges something, as today.
- **The Manager gets digests.** The program sends one message when something needs judgement, not one per event. The Manager no longer runs `wait`.
- **Account handover.** The program stops with the Manager of account A and starts with the Manager of account B, because the sessions it starts belong to the login it runs under.

### The merge confirmation

Added on 2026-12-24 for the owner's answer to Q1. It is not built and not model-checked: the rules at the end go into the stage 1 model.

**The pr-manager's memory is never needed for a correct merge.** Every fact that a confirmation needs comes from a command, and every answer is a state change that a command makes. So a new session can confirm as safely as an old one, and a lost session costs time, not correctness. What the old session adds is what it noticed in earlier merges.

**What the pr-manager judges.** The fixed checks stay in `pr-merge`: the permission, the verdict at that head, the merge rules, the pinned commit, CI against the present target. The pr-manager looks for what no rule checks:

- a change that does not fit its task, for example a documentation task that edits a migration;
- members of one batch that should not land together;
- a green run that looks wrong: jobs skipped that normally run, or a pass after a rerun of a failure that is not a known flake;
- something it has seen before, for example the same test failing in the last two batches.

**The wake message is a pointer.** It carries no facts and no instruction other than one command, like the doorbell of a worker:

    agentic-team: request #<n> at <sha7> waits for you. Run: "<run>" pr-confirm <n>

`pr-confirm <n>` changes nothing. It prints the case (a merge that is ready, or a red run), each member with its task, pinned head, verdict and who gave it, the files and line counts of each member's change, the CI run with its jobs, reruns and skipped jobs, what waits behind it in the queue, and the commands that answer it. When nothing waits it says so. A forged or repeated message can therefore do one thing: make the pr-manager read the present state.

**The answer is a command, not a reply.** The program reads the answer from Taskgraph and the host.

| Case | Answer | Effect |
| --- | --- | --- |
| Ready | `pr-merge <n> --head <sha> ...`, as today | Merges, after all its own checks |
| Ready | `pr-hold <n> --head <sha> --why "<one line>"` (new) | Files a `hold` row on each member task and takes the request out of the queue. The Manager gets it in its digest and decides: fix, or `pr-release <n> --hold-was right\|wrong` (new), which puts it back |
| Red run | `pr-blame <n> --member <m> --cause "<one line>"` or `pr-blame <n> --flake` (new) | The program takes the member out and reports it, or reruns once |

`pr-merge` refuses while a hold of that head is open, and `pr-hold` refuses a request that is merged. So when two sessions answer the same head, the first answer stands.

**One confirmation at a time.** Only the head of the queue is asked. The program keeps `confirm = {request, head, asked_at, via}` in the meta of the head's task, as a key that stays on this machine. A confirmation belongs to one head commit: a push or a catch-up ends it, and `pr-merge --head` refuses the old commit already.

```mermaid
stateDiagram-v2
    [*] --> ready: CI green on the pinned head
    ready --> asked: post to the socket
    ready --> resumed: no socket, or no process
    asked --> resumed: no answer in confirm_minutes, session not busy
    asked --> asked: session busy, wait one more period
    resumed --> unconfirmed: no answer in confirm_minutes
    asked --> merged: pr-merge
    resumed --> merged: pr-merge
    asked --> held: pr-hold
    resumed --> held: pr-hold
    unconfirmed --> merged: pr-merge, by a restarted pr-manager or the Manager
    unconfirmed --> held: pr-hold
    held --> ready: pr-release
    ready --> [*]: head moved
    asked --> [*]: head moved
    resumed --> [*]: head moved
    unconfirmed --> [*]: head moved
    held --> [*]: head moved
    merged --> [*]
```

`confirm_minutes` is a new `[merge]` setting. Its default comes from step 1a: the time that the pr-manager takes today from a green run to its merge.

### When the pr-manager session is lost

The program finds the session through the check-in file that a `SessionStart` hook writes, as for a worker; the pr-manager no longer writes its own address. The program starts and resumes the session with the same options each time (`--agent`, `--model`, `--permission-mode`, `--name`, `--settings`), because a resumed session is a copy that has only the options of the command (measured on CLI 2.1.357, 0.55.0).

| What the program finds | What it does |
| --- | --- |
| A process, and the socket takes the post | Posts the pointer once. No second post |
| No process, or the socket refuses, and the conversation exists | Stops the old row, resumes the recorded session id with the pointer as the prompt, and records the new session id |
| The conversation is gone, or belongs to another account (an account handover) | Starts a new pr-manager session with the pointer as the prompt. No handover file: `pr-confirm` gives it everything |
| The session waits on a permission prompt | No post and no resume, which would lose the prompt. The digest names `claude attach <id>` |
| A busy session with no answer after `confirm_minutes` | Waits one more period, then stops and resumes it once |
| No answer after the resume and another `confirm_minutes` | State `unconfirmed`: the digest says `merge-unconfirmed #<n>`, and the program wakes nobody again for this head. Nothing merges. The Manager restarts the pr-manager, or answers with the same commands itself |
| The session's context has passed a limit, and no confirmation is open | Stops it and starts a new one at the next confirmation. This replaces the pr-manager's handover |
| The program died after it asked | The next start reads `confirm` and goes on from that state. A second wake does no harm |
| `STOP` in the standing orders | No wake. `pr-merge` refuses, as today |

The queue stops while a confirmation is open, so a pr-manager that never answers delays every merge by at most two periods before the Manager hears of it.

**Open points, with my defaults.** The owner has not seen these:

- The Manager may answer an `unconfirmed` head itself. It is a model, so the answer to Q1 still holds; the other choice is that only a pr-manager may.
- No notes file carries what a session noticed to the next one. Add one only if the holds show that a new session missed what the old one knew.
- The off switch that [principle 6](../architecture.md#design-principles) asks for is `[merge] confirm = "pr-manager"` or `"none"`. `"none"` is the program merging alone, which the owner turned down on 2026-12-23, so the owner decides when to ask again. The number: over at least 200 confirmations, how many holds were marked `right`. With none, the step has shown no use.

**Rules for the stage 1 model:**

1. No merge without a `pr-merge` that a model session ran for that head.
2. At most one merge for each request, with any number of pr-manager sessions and any number of wakes.
3. No merge of a head that has an open hold.
4. Every ready head ends as merged, held, moved or `unconfirmed` and reported: none waits for ever in silence.
5. A crash of the program or of the session at any step breaks none of these.

## 6. What it does not fix

**It is not a security boundary by itself.** The program and the sessions run as the same user. The permission rules can drop `pr-merge` and `gh pr merge` for every model session, because none needs them any more. That stops a mistake, not a session that writes its own script. A real boundary needs a host credential that only the program can read, for example under another macOS user. That is a separate decision.

## 7. Risks

| Risk | Answer |
| --- | --- |
| A bug repeats faster than a model would | At most 3 tries of one step on one task, then it stops that task and reports; a limit on launches and merges per hour |
| Nobody notices an odd case that fits the rules | Shadow mode first (section 8); each action is an event in the log and in the Manager's digest |
| The review misses a defect that a verifier would find | Shadow mode first (step 2a). `risk` decides who gets a verifier, so a task without a risk counts as high |
| The program dies in silence | It writes a heartbeat; `status` and `prime` say when that is old, and the Manager starts it again (Q3: no launchd) |
| Project rules are prose today (honest-router has about 1,400 words for its pr-manager) | They become settings: batch size, merge method, flake patterns, summary jobs. A rule that fits no setting stays with the analyst. Every rule must have a place before the switch |
| More code in a code base that is already too large | It comes after B2 to B5, in a module of its own, and each stage deletes what it replaces |

## 8. Order and stop conditions

| Step | What | Go on when |
| --- | --- | --- |
| 0 | Upgrade honest-router; do B2 to B5; measure one week | The new count of turns exists |
| 1a | The queue program runs in shadow mode: it logs what it would do next, and when it would wake the pr-manager, and does nothing | Over at least 50 merges, every difference from the pr-manager is explained, and no merge would have been wrong |
| 1b | It takes over the queue. The pr-manager stops its own rounds: the program wakes it for each merge that is ready and for each red run. For two weeks the old pr-manager loop is the way back | No wrong merge; median time from verified to merged is no worse |
| 1c | Cut `agents/pr-manager.md` down to the confirmation and the red-run analysis; delete its loop, its queue file and its queue messages. Record each hold with whether it was right ([principle 6](../architecture.md#design-principles)) | |
| 2a | `run.py review` runs beside the verifier and decides nothing | Over at least 50 code tasks with `medium` or `low`, it misses no serious defect that the verifier finds |
| 2b | It decides for `medium` and `low`, and runs before the verifier for the rest. Until stage 3 the Manager starts it from `record`'s hint | One month: no serious defect found after a merge that only a review had passed |
| 3a | Measure again. Shadow mode for record, review, verify, close and launch | Mechanical wake-ups are still at least 15% of the Manager's turns; else stop here |
| 3b | It takes over these steps; `wait` goes | As 1b, and no task launched that the Manager would have held back |

**Turns saved.** Stage 1: the pr-manager's rounds that changed nothing (4,426 turns in the month) and its waiting and catch-up steps; what stays is one wake for each merge and the analysis of red runs (about 190 reports of a failure, conflict or stuck request in the month, counted by keyword). Stage 3: 25% of the Manager's turns at most by whole wake-ups, less what 0.51.0 has already saved. Neither has been tested.

**Size.** My guess is 500 to 800 lines for stage 1 and 300 to 500 for stage 3, before tests and deletions. No prototype backs this.

## 9. Alternatives

| Alternative | Why not |
| --- | --- |
| Change nothing | The pr-manager keeps about half as many turns as the Manager for work that a rule decides |
| GitHub's merge queue | Not available to this repository on its plan, and GitLab projects would need another way |
| Only a smaller pr-manager prompt with longer waits | Cheap, and removes many of the idle rounds. It is the fallback if shadow mode shows that the queue needs more judgement than expected |
| The review for every task, no verifier | 67% of today's cost, but about 0.33 more serious defects per 100 merges by the same model |
| CI only | 51% of today's cost, and about 1.34 more serious defects per 100 merges |
| One program that also plans | Planning is judgement; it stays with the Manager and the owner |
| Start again with a new code base | It would lose the tested task rules, and those are what the program calls |

## 10. Open questions

| # | Question | Default or answer |
| --- | --- | --- |
| Q1 | May the program merge with no model in between? | **Answered 2026-12-23: no.** The program orders the queue and catches requests up. The pr-manager session stays, without its own loop: the program wakes it when a request or a batch is ready, it reads the change summary, the verdict, the CI result and the queue, and it merges with `pr-merge` or holds with a reason, which goes to the Manager. It keeps its memory of earlier merges, so its session still needs a handover. The wake message and a lost session are in [The merge confirmation](#the-merge-confirmation). The diagrams of section 3 still show a program that merges alone |
| Q2 | May it launch tasks itself? | **Answered 2026-12-23:** decide at step 3a |
| Q3 | What keeps the program running? | **Answered 2026-12-23:** the Manager session starts it, as it starts the pr-manager today. No launchd. The program ends with the Manager's session, which also fits an account handover |
| Q4 | Is agentic-team better than one session with subagents? | Not known: section 4 compares the review steps only. **Accepted 2026-12-23:** run 10 similar tasks each way and compare tokens, time and first-pass rate, before stage 3 and again with each major model ([principle 6](../architecture.md#design-principles)). When the simple way is as good, cut the flow further. The first run is before stage 3. Its limits: 10 tasks show only a large difference, in one project, and not what many parallel tasks or a lost session cost |
| Q5 | `[merge_rules]` (0.53.0) sends every change to an existing test to a verifier, and about 53% of the merges make one. May the review satisfy that rule for `medium` and `low`? | **Answered 2026-12-23: yes,** when its findings file names each edited test and says whether the edit weakens it. Changes to test configuration and new skip markers still go to a verifier |
