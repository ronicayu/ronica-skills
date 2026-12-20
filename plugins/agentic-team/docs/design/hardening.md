# Spec: restartable Manager, safe retries, fixed merge rules, cost per merged task

Status: draft, 2026-12-20. Base: agentic-team 0.51.0, taskgraph 1.28.0. The owner asked for these four items on 2026-12-19 after a survey of agentic coding products, and accepted every default in section 2 on 2026-12-20. The findings behind each gap (with file and line) were collected on 2026-12-19 at 0.50.0.

## 1. Problem and goal

Four gaps, each one an owner goal at risk:

| # | Gap | Goal at risk | Evidence |
| --- | --- | --- | --- |
| P1 | What the Manager knows lives mostly in its conversation. honest-router's Manager ran one session for 26 days with 150 compactions; a summary can drop an instruction the operator gave in chat | 2 control, 1 correctness | transcript of 11-23 to 12-19 |
| P2 | Several commands are not safe to run twice. A `launch` retry that stops between `claude --bg` and the attempt write can leave a worker recorded under the wrong attempt; a worker report, an ask, an answer or a steer filed twice becomes two rows; an answer whose run stopped before its `mailbox` listing is ignored and filed again | 1 correctness | `cmd_launch` repair covers only an open task; result rows have no key |
| P3 | Nothing checks the real diff before a merge. `MERGE:` allows or blocks every merge at once, the Manager may add `MERGE:` itself, pr-manager merges with a raw `gh pr merge`, a `risk=low` task gets no verifier, and the verifier flags only skipped or loosened tests, not an edited assertion | 2 control, 1 correctness | industry practice: Vercel holds changes over N files or on protected paths for a human; ImpossibleBench: a "stop if a test looks wrong" line cut test gaming from 93% to 1% |
| P4 | No cost per merged task. Token sums exist per session, but sessions stopped at close or merge probably never get theirs (guess, test K1); nothing notices a model change | 4 cost | `fill_usage` runs only for tasks not done |

## 2. Decisions

Accepted by the owner on 2026-12-20, as proposed:

| # | Decision |
| --- | --- |
| H1 | Merge rules: `hold_paths` (CODEOWNERS, `.github/workflows/**`, migrations, the agentic-team config and run folder), `max_files = 25`, `max_lines = 800`. Off until a project turns them on |
| H2 | A change to an existing test file waits for the owner, unless the task's `tests_may_change` meta allows it. The worker brief says: a test that looks wrong is asked about or reported BLOCKED, never edited |
| H3 | `MERGE:` and any other loosening of the orders or merge rules take effect only after the owner approves them. `STOP` and any tightening take effect at once. Workers may not edit the run folder or the config |
| H4 | After a model change, the next 5 merged tasks of that tier go to a verifier, then the first-pass rate and tokens are compared with before |

Decided within this spec (the owner's standing grant for implementation choices):

| # | Decision |
| --- | --- |
| H5 | After a crash, `launch` adopts the worker it finds running instead of starting a second one |
| H6 | A taskgraph minor release adds `tg result add --key` |
| H7 | pr-manager merges through a new `run.py pr-merge`, which checks the merge rules first |
| H8 | Cost is reported in tokens only, no dollars (decision D6 of the simplification spec) |
| H9 | The Manager's and pr-manager's tokens are shared out over the tasks merged in the same period, as overhead |

## 3. C1: a Manager that can be restarted at any time

**`run.py prime`** prints, in one reply of at most about 9,000 characters, what a new Manager session needs: the instruction to read `agents/manager.md`; the standing orders and `manager-orders.md` (inlined when they fit, else their paths); the open decisions; every task in flight with its phase, attempt, session, what it waits for and the `next:` hint `record` would print; the open asks; the pull-request queue (pr mode); and the last time `record` ran. It writes nothing except the Manager session id, as `record --manager` does. The compaction hook (`scripts/recompact.py`) prints the output of `run.py prime` instead of building its own text, so there is one source.

**One rule for the Manager**, in `agents/manager.md` Start and in the run playbook: an instruction from the operator that must outlast the conversation goes into `manager-orders.md` (or, for a rule that binds workers, a proposed change to the standing orders) in the same turn; the reason for a plan change goes into the task's notes. `prime` can only restore what is written down.

**Restarting** stays the operator's call. The operator guide gets one section: open a new Manager session, run the Manager skill; its pickup step runs `record --manager` and then `prime`. A handover between accounts is the same procedure on the other account.

Tests: `prime` output holds each section for a fixture project; a task in each phase shows its `next:` hint; output stays within the cap with long orders (paths instead of text); the hook prints `prime`'s output for the Manager session and nothing for another session.

## 4. C2: safe retries

| Effect | Today | Change | Key, where it lives |
| --- | --- | --- | --- |
| `launch` of a retry | a crash between the spawn and the attempt write is repaired only for an open task | before the spawn, write and flush `launching = {attempt, session, at}` (a guarded meta key); the attempt write unsets it in the same write. A rerun that finds `launching` adopts a live, unrecorded row in the task's folder (H5) and never stops it; with no live row it unsets the key and launches once. `record` reads `launching.attempt` for an unrecorded row in the task folder | (task, attempt), task meta |
| result rows | no key; duplicates on a rerun | taskgraph 1.29.0: `tg result add --key K` (and `key` on the `result_add` apply op) returns the existing row with `existing: true`. SQLite: a nullable `key` column, `UNIQUE(task_id, key)`. GitHub: K replaces the random id in the comment marker; the store reads the task's comments before a post and returns a match | per row |
| worker report, verifier verdict | "run once" in the brief | `mailbox.py report` and `file-verify` pass `{kind}:{task}:a{attempt}:r{revision}:{head}:{sha256(body)[:12]}` | result key |
| ask | a rerun files a second ask and uses up the cap | key `ask:{task}:a{attempt}:{sha256(question)[:12]}` | result key |
| answer | the row is flushed before its `mailbox` listing; a rerun files a second one | key `answer:{ask}:{n}`; a rerun gets the existing row back and lists it | result key |
| steer | no dedupe | key `steer:{attempt}:{sha256(text)[:12]}`; the same text twice is refused unless `--again` | result key |
| carried row of a merged round | no dedupe | key `carried:{attempt}:{round}` | result key |
| host merge | a crash between merge and record records `merged_by=operator` | write `merge_requested = {head}` before the host merge; `record` then records `merged_by=manager` for a merge at that head | task meta |

Already safe and unchanged: push, opening a request, the verdict comment, local merge, `mark_merged`, `merged`, `close`, `drop`, `ack`, doorbells.

`model/Lifecycle.tla` gets an action for a crash between the spawn and the attempt write, and a check that a rerun ends with one worker on one attempt.

Tests: L1 a crash on attempt 1 keeps model, role and cause; L2 the same on attempt 2 with a busy worker records attempt 2 and its rows; L3 an idle adopted worker is not stopped; L4 `launching` with no live row launches once; L5 two concurrent launches give one Conflict and one worker. R1 the same key twice gives one row, on both stores; R2 a GitHub post whose reply is lost, then a rerun, gives one comment; R3 a two-part post that stopped halfway, then a rerun, gives one complete row; R4 a report run twice gives one row; R5 an edited body files a new row. M1 an answer rerun after a crash lists the first row; M2 a repeated steer is refused. H1 a crash after the host merge records `merged_by=manager`.

## 5. C3: fixed merge rules, tests the worker must not bend, owner-only orders

```mermaid
flowchart LR
    V[verify PASS] --> C[close]
    C --> R{merge_rule_hits}
    R -- none --> M[merge path: local merge, record pr_status, run.py pr-merge]
    R -- hits --> H[hold: decision for the owner, gate held for owner]
    H -- owner approves --> M
    H -- owner sends back --> W[revise]
    M --> R2{rules again at merge time; head moved?}
    R2 -- clean --> D[merged]
    R2 -- hits --> H
```

**Config.** A `[merge_rules]` table: `hold_paths` (globs), `max_files`, `max_lines` (0 = off), `test_globs`, `tests_with_code = "hold"`. Defaults per H1; the table is off until a project sets `enabled = true`.

**Check.** One function, `merge_rule_hits(run, task, base, ref)`, reads `git diff --name-status --numstat <base>...<ref>` and reports each rule that matches: a hold path (a rename into a hold path counts), more files or lines than the limit, or an existing test file modified (status M on a path that matches `test_globs`) unless the task's `tests_may_change` meta allows it. A new test file is not a hit. It runs at `close` after a passing verdict and again inside every merge path, with the current head.

**Hold.** A hit writes `merge_hold = {rules, ref}` and opens an operator decision (approve, or send back to the worker), default hold, no timeout default. Only an owner login answers it (the existing `decide` check). The merge gate reads "held for owner: <rules>". In pr mode the verdict comment gets a "Held" line and the request gets the label `agentic-team:hold`. An approval holds for that head only; a new head is checked again.

**pr-manager.** `run.py pr-merge <n> --head <sha>` checks the rules and the hold for the task behind request n, then merges with `--match-head-commit`. It writes no Taskgraph row. `agents/pr-manager.md` replaces `gh pr merge` with it (H7). A request merged while held is reported by `record` as `merged-past-hold`.

**Tests the worker must not bend (H2).** `templates/verify-code.md`: any change to an existing test or assertion is a blocking finding unless `tests_may_change` allows it. `agents/worker.md` Ask first and the software-engineer role: "A test or assertion you did not write in this attempt looks wrong: do not edit it. Ask, or report BLOCKED with the test, the line and why." A `risk=low` task has no verifier, so for it only the merge rule protects.

**Owner-only orders (H3).** Workers get a deny rule for Edit and Write on `.agentic-team/**`, `.agentic-team.toml`, `.agentic-team.local.toml` and `.claude/agentic-team/**` in the settings `launch` passes. `run.py` follows the last owner-approved version of `standing-orders.md` and `[merge_rules]`, recorded as a hash in `.agentic-team/approved-orders.json`. A changed file prints `orders-changed`: a change that only tightens (adds `STOP`, removes `MERGE:`, adds hold paths, lowers limits) is approved at once; any other change opens an owner decision, and until it is answered `run.py` keeps following the approved version. `agents/manager.md` loses the step where the Manager adds `MERGE:` itself; it proposes the line instead.

Tests: T1 `merge_rule_hits` on fixture diffs (hold path, rename into one, file limit, line limit, a modified test with code is a hit, a new test is not, `tests_may_change` lifts it); T2 local mode with `MERGE:` and a hit opens the decision and does not merge; approval merges; T3 pr mode CLEAN with a hold makes no host merge; T4 `pr-merge` refuses a held request and a head other than the one given; T5 a head that moved after approval is checked again; T6 `merged-past-hold`; T7 a `MERGE:` line added to the file has no effect until approved, `STOP` applies at once; T8 the worker settings carry the deny rules; T9 the prose and reference tests.

## 6. C4: cost per merged task and model changes

**At merge.** `mark_merged` (the one place every merge is recorded) fills missing usage for every session of the task and writes a `cost` meta once: tokens (output, input, cache read, cache write), split by kind (task, verify), attempts, sessions, revisions, `partial` when a transcript is missing, the models served, tier, role, verify kind and `merged_by`. A rerun keeps the first snapshot. `end_attempt` writes the same with the outcome (abandoned, dropped), so wasted tokens are counted. Reading the transcripts is cheap: a 90th-percentile transcript (3.0 MB) parsed in 0.011 s in one run.

**Report.** `run.py cost --since <period> --by tier|role|verify_kind|model|cause [--json]`: per group the count, median, 90th percentile and mean of tokens per merged task (output, input plus cache write, and cache read kept apart), attempts per merged task, the verifier share, wasted tokens, and the Manager and pr-manager tokens of the period divided by the tasks merged in it (H9). No dollars (H8). A group with fewer than 10 tasks shows no percentile. The statistics live in a pure module, `scripts/cost_stats.py`.

**Model change.** Each session entry stores the model the transcript says served it, not only the alias. `.agentic-team/models-seen.json` holds, per tier, the alias and the served model last seen. When either changes, `record` prints `model-changed` once and `status` shows it until `run.py models --ack`. While it is shown, the next 5 merged tasks of that tier go to a verifier whatever their risk (H4). `docs/operations.md` gets the checklist: worker and verifier models still differ; the tier notes; compare first-pass rate and tokens with `cost --by model`; the asks cap and timebox; timeouts and brief size; the pr-manager, advisor and hook models.

Tests: K1 a local close and merge fills usage for every session; K2 a rerun keeps the snapshot; K3 a resumed session counts each message once; K4 a missing transcript gives `partial`; K5 the overhead share; K6–K8 the statistics module (median, percentile gate, grouping); K9 an alias change, K10 a served-model change and K11 a first run that stays silent; K12 the 5-task verifier rule.

## 7. Invariants

The invariants I1 to I7 of the simplification spec hold. This spec adds:

| # | Invariant | Held by |
| --- | --- | --- |
| I8 | A retried command has the effect of one run: one worker per attempt, one row per key | `launching`, result keys |
| I9 | No merge of a change that a merge rule holds, unless the owner approved that head | `merge_rule_hits` in every merge path, `pr-merge` |
| I10 | Orders and merge rules loosen only by owner approval | approved hash, worker deny rules |

## 8. Order and versions

| Version | Content |
| --- | --- |
| taskgraph 1.29.0 | `tg result add --key` on both stores |
| agentic-team 0.52.0 | C1 `prime`; C2 (needs taskgraph 1.29.0) |
| agentic-team 0.53.0 | C3 merge rules, `pr-merge`, test rules, owner-only orders |
| agentic-team 0.54.0 | C4 cost and model change |

The remaining steps of the simplification spec (B2 to B5) follow and take the next versions. Each version gets an independent review, the full suite on Python 3.13 and 3.11, and CI before the owner's "merge".

## 9. Open questions

None for the owner. To settle while building: whether a deny rule in the worker settings holds under the permission mode the projects use (test T8 on a real session); and how `pr-merge` finds the task behind a request when two tasks share one (it refuses and names both).
