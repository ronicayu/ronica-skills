# Spec: pstack adoptions for agentic-team 0.37.0

Status: draft for owner review, 2026-12-03. Base: 0.36.2. Input: owner decisions of 2026-12-03 (items 1–6; `why` and `how` as two small skills). One branch, one PR.

Status note, 2026-12-23: `run.py lessons`, the table `lessons.md`, the warn period and `retro-due` are removed. [Retro](../operations.md#retro) describes the current retro.

## 1. What ships

1. **Lessons retro.** `run.py lessons` groups recorded mistakes into classes with no model. The new `retro` playbook proposes one enforcer per class at the strongest level, the owner approves a batch of decision cards once per retro, and each approved class becomes one task. A tracked rule→enforcer table. A new check is warn-only for 14 days, then blocks by itself (5.1). Principle `encode-lessons-in-structure`.
2. **attack-the-premise.** A second failure on the same blocking category makes `record` print `premise-hint`; `launch`/`revise` refuse until the Manager writes the premise down; the worker tests it first.
3. **`refactor` workflow** with a new `pin` stage type; principle `no-compat-layers`, gated by `[compat] external_users` (default `false`).
4. **Verify skill.** Setup runs the generated skill once and seeds `features/`; a monthly maintenance task.
5. **Merges** into worker and software-engineer: test behaviour, root causes, build the lever.
6. **Method skills `why` and `how`**, referenced in one line at each point of use.

The task lifecycle (`model/Lifecycle.tla`) does not change: the premise gate is a refusal before `launch`/`revise`, and retro cards are ordinary operator decisions.

## 2. Files

| Item | File | Change |
|---|---|---|
| 1 | `skills/principle-encode-lessons-in-structure/SKILL.md` | new (3.1) |
| 1 | `playbooks/retro.md`, `scripts/lessons.py`, `templates/lessons.md` | new (sections 4, 5) |
| 1, 4 | `scripts/run.py`, `scripts/config.py` | `lessons` subcommand; `retro-due`, `maintenance-due`, `lesson-warn`, `lesson-armed` lines in `record`; `Warn until` read in brief rendering and `recheck_pass`; `check-report --warn-check/--warn-class`; label `lesson-warn`; `[lessons] warn_days` |
| 1 | `agents/manager.md` | Standing orders (3.6), principle rows (3.7), `lessons` in the `<cmd>` list, `retro` row in the playbook table |
| 2 | `skills/principle-attack-the-premise/SKILL.md` | new (3.2) |
| 2 | `scripts/run.py`, `playbooks/run.md`, `agents/worker.md` | `premise-hint`, the gate, the PREMISE block, the `P0` steer line (section 8) |
| 3 | `skills/principle-no-compat-layers/SKILL.md` | new (3.3) |
| 3 | `templates/workflows/refactor.md`, `stages.toml` | new workflow and `[stage.pin]` (section 6) |
| 3 | `templates/workflows/change.md` | drop "a rename" from `description`: a rename with no behaviour change is a refactor |
| 3, 4 | `scripts/config.py`, `templates/agentic-team.toml`, `scripts/run.py` | `[compat]`, `[maintenance]`; COMPAT line in code briefs (section 7) |
| 4 | `skills/setup/SKILL.md`, `templates/project-verify-skill-code.md`, `templates/maintenance-verify-skill.md` (new) | section 7 |
| 5, 6 | `agents/worker.md`, roles `software-engineer.md`, `architect.md`, `playbooks/plan.md`, workflows `fix.md`, `hotfix.md` | lines in 3.8 |
| 6 | `skills/why/SKILL.md`, `skills/how/SKILL.md` | new (3.4, 3.5) |
| all | `docs/operations.md`, `docs/roles-and-briefs.md`, `docs/reference.md` (generated), `README.md`, `CHANGELOG.md`, `.claude-plugin/plugin.json`, root `marketplace.json` | docs, 0.37.0 |

`agents/dependency-check.md` does not change: it looks for unmerged code a task builds on and needs neither a rationale nor a model of the code.

## 3. Rule texts

New skills keep the existing frontmatter (`name`, a quoted `description` that says when it applies, `disable-model-invocation: true`) and are read by path.

**Naming.** `why` and `how` go under `skills/why/` and `skills/how/`, not `principle-*`. The prefix marks a judgement rule that the Manager cites when it changed a decision; these two are procedures that produce an output (a cited history, a mental model). Every reference is an explicit path, so the prefix has no loading effect. The README skills table gets a "method skills" row.

### 3.1 principle-encode-lessons-in-structure

Description: "Apply when the same correction, instruction or finding comes up a second time: a retro class, a repeated steer, a rule you are about to write. Enforce it with a check before you write it down."

> # Encode lessons in structure
>
> A lesson that lives only in text works only when someone reads it. When a mistake happens twice, make the next one impossible or loud, at the strongest level that works:
>
> 1. **A check or script**: a test, a lint whose message names the fix, a `[report] checks` command, a Check in the verify skill, a refusal in a script. It fails every time, read or not.
> 2. **A role or worker rule**: a line in a project role (`extends:`) or the worker instructions.
> 3. **A standing order**, last: a run directive, or a judgement call no check can make.
>
> - Prove a new check on a real past case: it fails on that case's commit, row or fixture, and passes on the fix.
> - Give every rule a row in the rule→enforcer table. A rule that recurs despite its row moves one level up.
> - When the structural fix exists, drop the text rule. The text was the symptom.
> - A lesson that needs judgement gets a prominent rule and one example of the failure.

### 3.2 principle-attack-the-premise

Description: "Apply when a task fails a second time on the same blocking category (two verify-failed verdicts sharing a category, or two ISSUES reports), before the next attempt or revision."

> # Attack the premise
>
> When two fixes fail the same check, suspect what both assumed, not the fixes.
>
> - **Write the premise down**: the one sentence every failed fix took for granted. Read the two failing rows and the reports before them. It is often in the brief (the cause, the file, the interface), not in the code.
> - **Have it tested before the next fix**: one observation that would come out differently if the premise were false (a value read back, a run on the base, how the failures are distributed rather than how large they are). The worker makes it first and reports `premise: held|false: <evidence>`.
> - **A false premise means the brief is wrong.** Re-plan: rewrite ACCEPTANCE, move SCOPE, or put a design stage in front. Do not spend the third attempt on the old brief.
> - If you cannot name it, say so: `unknown: what do findings #a and #b share?` is a premise the worker can test.
>
> Do not start the next fix before the premise is written down.

### 3.3 principle-no-compat-layers

Description: "Apply when code replaces an API, path, format or name while old callers exist. Move every caller and delete the old one in the same wave; no shims. [compat] external_users names the exception."

> # No compatibility layers
>
> When a new API replaces an old one, move every caller and delete the old one in the same wave: one task, or one workflow instance whose last part deletes it.
>
> - **No shims**: no forwarding adapter, alias, re-export, dual-path flag, or "deprecated" comment on code nobody outside uses. Until the deleting part lands, the old API stays as it was and nothing new builds on it.
> - **Census first**: a committed script that also searches strings, docs, config, generated files and other languages. Rerun it at the end; it finds nothing.
> - **Tests follow the new contract.** Delete tests that only protected old internals.
> - **Planned breakage** between parts is allowed on the instance's branches, never on the target branch.
>
> **External users.** When the brief's COMPAT line says `external_users = true`, the documented public interface (published package API, CLI, file formats, endpoints) keeps the old form for one release, and a removal task is added. Everything else follows the rule. If you cannot tell whether a name is public, ask first.

### 3.4 why

Description: "Use before you change or remove something that looks wrong or unused, when asked why something is as it is, and to find a bug's introducing commit. Answer from the record, not the code."

> # Why
>
> Answer from the record, not from the code. Read the commits that introduced the target and each later change (`git log -S '<text>'`, `git log -L <a>,<b>:<file>`, `git blame -w -C`) and the PR or issue discussion they name, read only. If the trail is thin, read the CHANGELOG, design docs and Taskgraph rows.
>
> Cite what the authors wrote, with the commit or PR. Mark your own reading `inferred:`. Say what the record does not answer: `record silent: <question>`. For a bug, name the introducing commit (`git log -S`, or `git bisect run` with the repro), or `unknown: <what you tried>`.
>
> Write one line per target: `why: <target>: <commit or PR>: <rationale> | inferred: ... | record silent: ...`. A rationale that still holds is a reason to keep the code, or to ask first.

### 3.5 how

Description: "Use when work enters a large or unfamiliar area of the code. Build the mental model first with one read-only subagent, to save your own context."

> # How
>
> Before you change a large area you do not know (as a guide: more than about 15 files to find your way), build the mental model first.
>
> Start one read-only `Explore` subagent (Sonnet) with the Agent tool, not a fork, with the question and this brief: "Write an architectural explanation for a senior engineer new to this area: the parts and who owns which state, the main runtime flow, entry points, invariants, and where a change like `<the task>` would go. Cite `path:line`. Read only."
>
> Check two of its citations, then work from its answer instead of re-reading the area. If the scope is unclear, state your reading in the prompt.

### 3.6 manager.md, Standing orders (replaces sentences 2–3)

> When the operator gives a directive that should outlive one task, add a line before you act. When you catch yourself repeating an instruction, or a retro finds a class, encode it at the strongest level (encode-lessons-in-structure): a check first, a role or worker rule next, a standing order last. A standing order that stands for a lesson gets a row in `.claude/agentic-team/lessons.md`.

### 3.7 Manager principle table

| Principle | When it applies |
|---|---|
| `encode-lessons-in-structure` | A correction, steer or finding comes up a second time, and at every retro. A check first, a role or worker rule next, a standing order last; prove a new check on a past case. |
| `attack-the-premise` | `record` prints `premise-hint`. Write the premise in one sentence and pass it with `--premise` to the hinted `revise` or fix round. |
| `no-compat-layers` | You scope work that replaces an API, path, format or name: one wave moves every caller and deletes the old one; `[compat] external_users` exempts only the documented public interface. |

Under the table: "Method skill `why`: when a worker asks why a rule, standing order, decision or plan choice exists, answer from the Taskgraph record with row ids and mark inferences; for code history, answer that the worker reads it with `why`." The Manager does not use `how`: modelling the code is task work.

### 3.8 Merged lines

- **worker.md, Root cause, appended**: "First ask whether the state that triggered the symptom is legitimate. If it is, handle it where the code broke; if it should never exist, a guard there hides the bug: find what produced it. When the deciding fact took a deep dig, add an `other:` follow-up for the cheap always-on signal (an assertion, a log line, a metric) that would have shown it at once. A bug fix names the commit that introduced the defect, or `unknown`, as a `Ran: introduced:` line (`skills/why`)."
- **worker.md, new rule History first**: "Before you change or remove code, config or a rule that looks wrong or unused, apply `${CLAUDE_PLUGIN_ROOT}/skills/why/SKILL.md` and put its `why:` line under `Ran:`. Before you work in a large area you do not know, apply `${CLAUDE_PLUGIN_ROOT}/skills/how/SKILL.md`."
- **software-engineer Method 5, appended**: "Is the triggering state legitimate? If not, a guard hides the bug. Propose the cheap always-on signal."
- **software-engineer Method 6, replaced**: "For each behaviour in ACCEPTANCE, write or change a fail-to-pass test that drives the public interface with a concrete input and derives the expected value from the requirement. Judge each test you write or keep with two imagined edits: break the behaviour and it fails; change only the internals and it still passes. Rewrite a test that fails either."
- **software-engineer Method 14, new**: "Apply `skills/why` before you change what looks wrong, `skills/how` in a large unfamiliar area. A sweep (one edit in many places) ships its codemod or script in the diff, and its rerun finds nothing left."
- **software-engineer Review 1, appended**: "A test that would fail on an internals-only change (it asserts private helpers, call order or intermediate data) is a miss." **Review 8, new**: "A sweep diff with no script or codemod is a miss."
- **architect Method 2, appended**: "When the design says why today's system is as it is, cite its history (`skills/why`), not a guess."
- **plan.md step 2**: "A sweep task names its codemod or script in ACCEPTANCE, with a rerun that finds nothing left."
- **fix.md, hotfix.md Steps**: "Add the ACCEPTANCE line `Names the commit that introduced the defect, or unknown (skills/why), as a Ran: introduced: line`." The existing Evidence check enforces it.

## 4. `run.py lessons`

`run.py lessons [--since 30d|4w|<date>] [--json] [--mark]`: read only, deterministic, no model, no network. Like `workflows --stats`, `run.py` collects plain dicts (one `tg result ls`, one `tg ls` per type) and passes them to pure functions in `scripts/lessons.py`. `--since` uses `parse_since`; the default is all rows. `--mark` writes `.agentic-team/last-retro`.

**Records read** (all exist in 0.36.2):

| Source row | Case key |
|---|---|
| `verify` by a verifier, `Verdict: verify-failed`, each `blocking[...]:` line | `finding:<category>` or `finding:uncategorised`; flagged `revised` when a `revise` row names that verify row |
| `task` `ISSUES` by the worker, no `split: timebox` follow-up | `issues:<role>` |
| `Follow-ups:` `flake: <check>` / `found: <path>` | `flake:<check>` (lowercased, digits → `#`, 60 chars) / `found:<directory>` (the first two segments of the path's directory; a first word that is no path is skipped) |
| `Deviations:` lines | `deviation:<leading label>` (`adjacent`, `scope`, `long-term right`); free prose, `finding F<n>` and steer lines skipped; a wrapped item counts once |
| `triage` `DISMISSED` | `dismissed:<follow-up label>` |
| `steer` or `answer` with author `operator` | `operator:steer-<kind>`, `operator:answer` |
| `decision` row `OVERRIDE` or `Choice: custom`; manager `verify` row with `Overrides:`; `workflow_record.overrides` | `override:decision`, `override:custom`, `override:verdict-<verdict>`, `override:workflow-<from>-<to>` |
| `task` `ABANDONED` | `abandoned:<reason>` |
| `Follow-ups:` `lesson-warn: <class>: ...` (worker or verifier, section 5.1) | not a case: counted as a warn hit of that class's enforcer |

Deviations group by leading label only; `lessons` reads no meaning, and the Manager reads each class's cases.

**Class rule.** A class is a key with 2 or more cases from 2 or more distinct tasks (a decision counts as its own task). Two failures of one task are a premise question (section 8). Sort: distinct tasks, cases (descending), key; cases by row id. **Status** from the table and earlier cards: `new` (no row), `enforced` (row, no case from its `Since` on; one line, no proposal), `recurred` (row, a case from `Since` on, for a check from the day it armed; propose one level higher), `declined` (newest card with meta `lesson_class=<key>` answered `C`, fewer than 2 cases since). `warn-period` (a check-level row whose `Warn until` is in the future): the class lists each warn hit with how its attempt ended: `passed review` (closed `test-verified` or `artifact-verified`), `failed review` (`verify-failed`, or abandoned) or `open`. Nothing blocks during the warn period, so `passed review` does not make a hit a false positive: the Manager judges each hit (section 5.1). A table row that matches no key, or is malformed, gives a `warn:` line.

**Output.**

```
lessons: 214 rows of 61 tasks since 2026-11-03; 6 classes, 31 single cases
class finding:stale-ref  new  5 cases, 4 tasks  roles: software-engineer 4, architect 1  last 2026-11-28
  #412 a1 verify #3351 (revised): blocking[stale-ref]: docs/run.md:12 names run_old()
class flake:pytest tests/test_e#_api.py  recurred (check since 2026-11-10; 2 after)  2 cases, 2 tasks
enforced: deviation:adjacent (role since 2026-10-30)
```

`--json`: `{"since", "rows", "tasks", "classes": [{"key", "signal", "status", "cases": [{"task", "attempt", "row", "at", "source", "revised", "line"}], "tasks", "roles", "enforcer", "decision"}], "singles", "warnings"}`.

## 5. Retro playbook

```mermaid
flowchart LR
  D[record: retro-due] --> L[run.py lessons --json --mark]
  L --> P[one proposal per new or recurred class]
  P --> C[one batch of cards, max 5]
  C -->|A or B, or the default| T[one task per class]
  C -->|C| X[declined until 2 new cases]
  T --> R[check proven on a past case; row in lessons.md]
```

1. **Drain.** `run record`.
2. **Read the classes.** `run lessons --json --mark`; skip `enforced` and `declined`.
3. **Propose**, top classes first, at most 5 per retro. Read the case rows. Pick the strongest level that works: a check (test, lint, `[report] checks`/`checks_by_kind`, verify-skill Check), else a project role line (`extends:`), else a standing order; `recurred` goes one level above its row. One line on why each higher level fails. A fix that belongs in the plugin (a `run.py` refusal, a worker rule) becomes a task that drafts an agentic-team issue, plus the best project-level enforcer meanwhile; the Manager never edits the plugin from a project.
4. **Cards, one batch.** Per class: `run add "<question, Chinese>" --type decision --meta decider=operator --meta lesson_class=<key> --option A="<level>: <enforcer>" --option B="standing order only" --option C="decline" --recommend A --default A --long-term "A, because a check fails every time; a standing order works only when read" --due-at <+3 days> --context-file <file>`. The context (Chinese) gives 2–3 case rows, the proposal, why higher levels fail, the cost, and that a check runs warn-only for `[lessons] warn_days` days before it blocks (5.1). One notice carries all cards.
5. **One task per answered card**, started by the Manager when unblocked: `run add "lesson: <key>" --meta lesson_class=<key> --independent "retro lesson"`, `risk=high` when the check can block work. ACCEPTANCE: the enforcer; "fails on past case <row> (fixture, old commit or recorded text) and passes at the head", under `Evidence:`; a row in `lessons.md`, with `Warn until` = the report date + `[lessons] warn_days` for a check-level enforcer (section 5.1). For B the task writes only the row, and the Manager adds the standing order when it merges.
6. **Report** the classes, levels and card outcomes in the next report.

**Rule→enforcer table**: `.claude/agentic-team/lessons.md`, tracked next to project roles and workflows; setup copies it from `templates/lessons.md`. Not `standing-orders.md`: that file is git-ignored run state, pasted verbatim into every brief under byte caps, and a worker cannot act on a list of checks.

```
| Class | Rule | Level | Enforcer | Proof | Since | Warn until |
|---|---|---|---|---|---|---|
| finding:stale-ref | A changed name leaves no stale mention | check | `report.checks: python scripts/check_refs.py` | fails on #3351's head | 2026-12-10 | 2026-12-24 |
```

`Level` is `check`, `role`, `worker`, `standing-order`, `plugin` or `withdrawn`. `Enforcer` starts with its kind (5.1). `Warn until` is an ISO date or `-`.

### 5.1 Warn period for new checks (owner decision, 2026-12-03)

Every check-level enforcer from a retro runs **warn-only** for `[lessons] warn_days` (14) days, then blocks. The date lives in one place, the `Warn until` column of `lessons.md`, read from the main checkout's working tree (as project roles are), so an uncommitted edit by the owner counts at once. One function, `lessons.load_table()`, parses it for every reader; "warn-only" means today, in `sessions.timezone`, is before `Warn until`. From that date's 00:00 the check blocks. `-` or an empty cell means blocking.

**Where each kind is read.** A check-level enforcer must run through a path `run.py` controls:

| Enforcer kind (`Enforcer` prefix) | Registered in | Reader of `Warn until` | While warn-only |
|---|---|---|---|
| `report.checks: <cmd>`, `report.checks_by_kind.<kind>: <cmd>` | `[report] checks` / `checks_by_kind`, command text identical | brief rendering (`launch`, `revise`) and `recheck_pass` in `record` | passed to `check-report` as `--warn-check "<cmd>" --warn-class <key>` instead of `--check`; a failure prints the `lesson-warn:` line to add, and does not refuse the `PASS` |
| `verify-line.<kind>: <cmd>` | only in `lessons.md` | brief rendering: appended to VERIFY of every brief of that verify kind | the VERIFY line carries "(warn-only until <date>: a failure is a `lesson-warn:` follow-up, not `ISSUES`)" |
| `verify-skill: <Check name>` | a Check in `.claude/skills/verify/SKILL.md` | verifier brief rendering (`verify`) | the brief lists the Check as warn-only: a failure is a `lesson-warn:` follow-up, never `blocking:` |
| `plugin: <refusal id>` | `run.py` itself, in a plugin release | a date constant beside the refusal, added with the refusal and a test (none ships in 0.37.0) | the refusal prints `lesson-warn` and goes on instead of exit 2 |

A repo test or CI job is not a kind of its own: during the warn period it runs as a `report.checks` command, and wiring it into CI is the task that the `lesson-armed` line offers. `Warn until` on a `role`, `worker` or `standing-order` row gives a `warn:` line in `lessons`; a `report.checks` row whose command is not in the config gives a `warn:` line in `lessons` and a note in `config.py check`. Briefs are frozen at launch: a flip during an attempt applies from its next launch or revision.

**A failing warn-only check** is reported, never blocking. The worker (or verifier) adds the line `check-report` printed under `Follow-ups:`: `lesson-warn: <class key>: <enforcer>: <first failing line>`. `check-report` requires that line on a `PASS` whose warn check failed, and accepts the new label (`FOLLOW_UP_LABELS`; `--verifier` too). It never refuses the `PASS`, `verify`, or `close`, and it never turns a verdict into `verify-failed`. The Manager does not triage these lines (the "no follow-up dropped" check skips the label); `record` prints `lesson-warn #<task> <class>: hit <n> since <Since>` once per new line, with no `next:`.

**The flip.** No action is needed: on the `Warn until` date every reader treats the check as blocking (`--check`, a plain VERIFY line, a normal Check, the refusal). The first `record` on or after that date prints once `lesson-armed <class>: <enforcer> blocks from <date> (<n> warn hits, <m> likely false positives)`, kept once by `.agentic-team/lessons-armed`. When the enforcer is a test or lint that belongs in CI, its `next:` offers `run.py add "lesson: wire <class> into CI" ...`.

**Extend or withdraw.** The owner may edit the `Warn until` cell directly. The Manager extends or withdraws through the retro (a card) or through a `mechanical` task, `risk=low`, that changes the cell; it does not edit the file itself. Withdrawing is a task like any other: it removes the registration (the config command, the VERIFY row, the Check) and sets the row's `Level` to `withdrawn` with the reason in `Rule`. `lessons` treats a `withdrawn` class like `declined`: proposed again only after 2 new cases.

**Retro input.** The next retro reads the `warn-period` classes from `lessons` (section 4). The Manager reads each hit and judges it: was the warning right or wrong? Only when it judges hits wrong, step 3 proposes on the card: A adjust the check (a task that narrows it and restarts the warn period), B withdraw it, C keep it and let it arm; the default is A. Hits judged right need no card.

## 6. Refactor workflow

`stages.toml` gains one type; the equivalence check reuses `test`. `approval = "manager"`, so the harness and the waves are confirmed before `impl` splits.

```toml
[stage.pin]
role = "software-engineer"
verify = "code"
approval = "manager"
estimate = 1
scope = "instance"
acceptance = [
  "Adds a characterization test, snapshot or equivalence harness for today's behaviour of the code that moves; type check and lint are not a pin.",
  "Changes no production code: the pin passes at the base commit and at the head.",
  "Each pinned behaviour fails when broken on purpose and passes when only the internals change.",
  "Commits a census script that lists every caller of each API that moves, grouped into waves that each fit one task.",
]
```

`templates/workflows/refactor.md` (description 223 characters, limit 300; body about 300 words, warning at 600; each stage note under the 150-word cut):

```markdown
---
name: refactor
description: Change structure, not behaviour: reshape a module, move or replace an API, path or format, and update every caller. Behaviour is pinned by a test first; nothing a user can observe changes. Not for a defect or new behaviour.
stages:
  - {id: spec, optional: true}
  - {id: pin, after: [spec]}
  - {id: impl, after: [pin], split: true}
  - {id: test, after: [impl]}
---
## When to use
The work changes how code is built, not what it does: a rename, a move, a split or merge of
modules, a new API that replaces an old one. Not when behaviour changes (change, feature), for a
defect (fix, hotfix), or when the target shape is unclear (figure-it-out).

## Steps
1. Include `spec` when the target shape crosses a module boundary or changes a documented
   interface. The spec names the missing structure, the target shape and what it deletes.
2. No new behaviour. A bug or missing feature found on the way is a `found:` follow-up for its
   own instance; the refactor ships against the pinned contract.
3. At the pin approval, split impl along the pin's census: one part per caller wave. Apply
   no-compat-layers: the last part deletes the old API; no part adds a shim.
4. Subtract before you add: a part's first commit deletes dead code, one-caller wrappers and
   orphan references.
5. A part whose diff does not lower reader load (fewer branches, names or lines to follow) is
   a finding.

## Stage notes
### pin
Pin before any structure moves. Drive the public interface with real inputs and record the
outputs as a baseline the test stage replays. The census script searches strings, docs, config
and other languages, not only imports.
### impl
Keep the pin green after every commit. Move every caller in your wave, rerun the census script
and paste its output. Read `principle-no-compat-layers`; the brief's COMPAT line says which
interfaces are public.
### test
Prove equivalence on the real artifact: run the pin, replay the baseline against the head and
diff the outputs, and rerun the census: no old name remains outside the CHANGELOG. Paste each
result.
```

`workflows --check` passes: every id is a library type, `after` names earlier stages, a required stage exists, `split` is on a `code` stage.

## 7. Config, setup and maintenance

| Key | Type | Default | Effect |
|---|---|---|---|
| `[compat] external_users` | `bool` | `false` | Code briefs get a COMPAT line: `false` → "no external users: apply principle-no-compat-layers everywhere"; `true` → "the documented public interface keeps the old form for one release; everything else follows principle-no-compat-layers". |
| `[maintenance] verify_skill_days` | `nonneg` | `30` | When `.claude/skills/verify/SKILL.md` exists and no task with meta `maintenance=verify-skill` was done within that many days, `record` prints `maintenance-due verify-skill (last <date>)` (the first drain with a skill writes the clock, so the interval starts then) with `next: run.py add ... --notes-file ${CLAUDE_PLUGIN_ROOT}/templates/maintenance-verify-skill.md --meta maintenance=verify-skill`. `0` is off. |
| `[maintenance] lessons_days` | `nonneg` | `30` | `record` prints `retro-due (last <date>)` when `.agentic-team/last-retro` is older; the first `record` that finds none writes it. `0` is off. |
| `[lessons] warn_days` | `nonneg` | `14` | The warn period a retro task writes into `Warn until` (report date + `warn_days`). `0` writes `-`: the check blocks at once. Existing rows keep their date when the key changes. |

**Why `external_users = false`.** The key names a fact (does anyone outside the repository call these interfaces), not a policy, so setup can infer it. `false` is the default because the observed failure is workers adding shims by default, and a missing answer must not produce them; the owner's projects are pre-launch. Setup step 3 sets `true` when the repository shows a published package (a publish workflow, a non-private `package.json`) or public API docs, and asks only when the evidence is mixed.

Each key goes into `config.py`'s `SCHEMA` and its description table, so `config.py check` validates types and rejects unknown keys as today, and `gen_reference.py` writes them into `docs/reference.md`; `templates/agentic-team.toml` gets commented lines. The new Follow-ups label `lesson-warn` goes into `reference_data.RESULT_KINDS` (the `task` and `verify` rows). New meta keys in `reference_data.META_KEYS`: `premise`, `premise_for`, `lesson_class`, `maintenance`.

**Setup step 9**, after the TODOs are filled: seed `.claude/skills/verify/features/README.md` and one file per top user-facing feature (3–5; H2s Sub-features, How to reach it, Driving it, End state that proves it, Gotchas). Then run the skill once end to end (Checks, Launch, Doctor, Drive one mapped feature, Evidence, Cleanup) and confirm the evidence survives Cleanup. Fix what fails, running Cleanup after each failed try, and report the result: a skill that never ran is a draft. Inside a Manager session the Manager neither writes nor runs it; it adds the maintenance task with the note "first run: create". The code template gets `## Features`: "A proof that drives one entry point is incomplete when the map lists others."

**Monthly task** (`templates/maintenance-verify-skill.md`; software-engineer, `risk=low`, SCOPE `.claude/skills/verify/`). ACCEPTANCE: the index lists every feature file and no dead entry; one read-only subagent per feature explains it from source (`skills/how`) and cites drift; every feature is driven live at least once, with Doctor before the first drive and after each failed one; evidence survives Cleanup; product regressions are `found:` follow-ups, never doc edits; the report says `clean`, `changed` or `blocked`. One task yields at most one request.

## 8. Premise trigger

**Detect** (in `record`, after the task's `verdict`/`verified` or `arrived` line), over all the task's rows (attempts, revisions, rounds): (a) the newest verifier `verify-failed` row shares a category other than `uncategorised` with an earlier one, or (b) the newest worker `ISSUES` row (not a timebox stop) follows an earlier one. Worker reports carry no category, so (b) matches ISSUES with ISSUES only; categories for worker reports are out of scope.

```
premise-hint #412 attempt 2: blocking[test] failed twice (verify #3351, #3410); next: run.py revise 412 --premise "<one sentence>"
```

The `next:` names the command the normal hint names (`revise` or the fix-round `launch`).

**Gate.** While a hint is open (its newest failing row id exceeds meta `premise_for`), `launch <id>` and `revise <id>` exit 2 unless given `--premise "<sentence>"` or `--no-premise "<why>"`, which write meta `premise` and `premise_for`. A refusal, not only a playbook line: encode-lessons applied to itself.

**Deliver.** A fresh attempt's brief gets a PREMISE block under CONTEXT ("Test this premise before any fix: <sentence>") and `--require-ran premise:` on its `check-report` call. A revision's finding steer starts with `P0: premise: <sentence>`; the ack must name `P0` like each `F<n>`. Meta, not a notes line, because `parse_notes` would read a notes field as ACCEPTANCE.

**Playbook**, `run.md` step 2: "`premise-hint`: apply attack-the-premise. Read the two failing rows and the reports before them, write the shared premise in one sentence, and run the hinted command with `--premise`. Do not test it yourself. When the worker reports `premise: false`, re-plan first (rewrite ACCEPTANCE, move SCOPE, or escalate a spec stage)."

## 9. Test plan

- **`tests/test_lessons.py`** (new), pure data: every source row gives its key; one task twice is no class, two tasks are; flake normalisation; timebox ISSUES and `finding F<n>` deviations skipped; each status, including `recurred` after `Since`, `declined` with fewer than 2 new cases, and a malformed row warning; order independence; `--since`; JSON shape. One integration test with a temporary repo and the real `tg.py`, as in `test_workflow_retro.py`, with a fake `claude` that fails if called.
- **`test_run.py`**: `premise-hint` for (a) and (b), none for different categories or `uncategorised` pairs; the gate refuses, accepts both flags, and refuses again after a newer failure; PREMISE block, `--require-ran premise:`, `P0` steer line and its ack; `retro-due`/`maintenance-due` before, at and after the interval, silent at `0`.
- **Warn period** (`test_lessons.py` with a fixed clock, `test_run.py`, `test_reference.py` for the label):
  - `load_table` reads `Warn until`: before the date → warn-only, on the date at 00:00 in `sessions.timezone` → blocking, `-` → blocking; a malformed date warns and counts as blocking.
  - For each kind: a warn-only `report.checks` command is passed as `--warn-check`, an armed one as `--check`; a `verify-line` carries the warn note, then not; a `verify-skill` Check is listed as warn-only in the verifier brief, then not.
  - `check-report`: a failing warn check does not refuse the `PASS`, prints the `lesson-warn:` line, refuses only while that line is missing; a passing warn check needs no line; `--verifier` accepts the label; an armed failing check refuses as today.
  - `record`: one `lesson-warn` line per new follow-up, none twice; one `lesson-armed` line on the first drain on or after the date, never again; triage does not ask for the label.
  - Extend: a later `Warn until` in the working tree (uncommitted) turns an armed check back to warn-only on the next brief. Withdraw: a `withdrawn` row stops the reader using it and `lessons` shows `withdrawn`, proposed again only after 2 new cases.
  - `lessons`: a hit is listed with `passed review`, `failed review` or `open`, and never as a false positive or with an automatic proposal.
  - `[lessons] warn_days = 0` gives `-`; a negative value fails `config.py check`.
- **`test_config.py`**: the keys' types and defaults; the COMPAT line for `false`/`true` in a code brief, absent from a design-doc brief.
- **`test_workflows.py`, `test_workflow_pick.py`**: `--check` passes with `refactor` and `pin`; the pick prompt lists six workflows.
- **`test_reference.py`**: `docs/reference.md` regenerated.
- A test that each `skills/principle-*/`, `skills/why/` and `skills/how/` `SKILL.md` has `name` equal to its folder, a `description` and `disable-model-invocation: true` (`manager` and `setup` are user-invoked and excluded).
- In the PR: `lessons` run against vmt's Taskgraph, class list pasted.

## 10. Version and CHANGELOG

**0.37.0** in `plugin.json` and the marketplace entry. Upgrading from 0.36.2: copy `templates/lessons.md` to `.claude/agentic-team/lessons.md`; set `[compat] external_users = true` in a project with external users; nothing else.

- `run.py lessons` and the `retro` playbook; the rule→enforcer table `.claude/agentic-team/lessons.md`; the Standing orders section says a check first, a standing order last.
- Principles `encode-lessons-in-structure`, `attack-the-premise`, `no-compat-layers` (from pstack).
- `record` prints `premise-hint`; `launch` and `revise` refuse without `--premise` or `--no-premise` while one is open; the premise reaches the brief or the finding steer.
- `refactor` workflow and `pin` stage type; `change` no longer lists renames.
- Keys `[compat] external_users`, `[maintenance] verify_skill_days`, `[maintenance] lessons_days`, `[lessons] warn_days`; `record` prints `retro-due` and `maintenance-due`.
- A new check from a retro is warn-only for 14 days (`Warn until` in `lessons.md`): failures are `lesson-warn:` follow-ups; `record` prints `lesson-warn` and, on the date, `lesson-armed`.
- Setup runs the verify skill once and seeds `features/`; monthly maintenance task template.
- Method skills `why` and `how`; worker and software-engineer gain the two-edit test check, the legitimate-state question, the always-on signal and sweep scripts; a bug fix names its introducing commit.

## 11. Dropped from pstack

| pstack text | Reason |
|---|---|
| `reflect` asks approval per edit; `correct` edits instruction files directly | One batch of cards per retro; each class is a verified task; plugin fixes become drafted issues. |
| Fable reviewers and fallback (poteto-mode); unspecified reader models | No Fable: readers are `Explore`/Sonnet. |
| `maintain-verification-skill`: the coordinator drives and ships the PR | The worker drives; `run.py` publishes; one request per task. |
| poteto-mode: PRs opened ready, a fresh subagent per fix | Draft PR queue and same-session revisions stay. |
| `multi-phase-plan`: wait for an explicit go between phases | The Manager starts unblocked parts itself. |

## 12. Owner decisions recorded

- 2026-12-03: retro cards keep default A (approve the proposed enforcer), a 3-day deadline and at most 5 cards per retro. Safeguard: every new check-level enforcer from a retro is warn-only for `[lessons] warn_days` (14) days, then blocks by itself (section 5.1).
- 2026-12-03, after the PR review (changed by the orchestrator, not by the owner): `lessons` no longer labels a warn hit a likely false positive, because nothing blocks during the warn period and almost every hit passes review; the Manager judges each hit. A check that has a warn period recurs from the day it armed; `Since` is inclusive and every date is 00:00 in `sessions.timezone`; the armed or warn split is frozen with the brief; a check whose row is malformed stays warn-only; `found:` groups by directory and free-prose deviations are no cases; the first `record` starts the retro and maintenance clocks; no `plugin_refusal` ships without a caller.
