# Spec: structure, proof and prose for agentic-team 0.38.0

Status note, 2026-12-23: `run.py lessons`, the table `lessons.md` and the warn period are removed. [Retro](../operations.md#retro) describes the current retro.

Status: draft for owner review, 2026-12-06. Base: 0.37.0. Input: owner decision of 2026-12-06 (do A, B and C on one branch, as one PR), from Lauren's talk "make the right behaviour the easiest path". The app goes to taskgraph-app 1.0.3.

## 1. What ships

1. **A. Structure at the top of the ladder.** The encode-lessons ladder gets a new first rung, structure, above a check. The retro may propose a structural refactor task backed by the class's cases. `lessons.md` gets Level `structure`. A structure row has no warn period: its proof is that the past cases can no longer be written.
2. **B. Proof that is easier to review than the diff.** A new report field `Proof:` holds 1 to 3 artifacts that a reviewer opens first. It is required for a `PASS` of a `code` task. The verifier checks that each artifact proves its claim, and weak proof is the new finding category `blocking[evidence]`. The session provider carries it, and the Taskgraph app shows it on Live and on a task page for a closed task.
3. **C. Prose audit, then a measured comparison.** C1: a script lists every rule-like line of the worker, Manager, playbook and role prose, an Opus subagent classifies each line, the table is committed, and this PR deletes the `enforced` and `restates` lines. C2: an eval that replays past tasks under full, domain-only and minimal prose. It is designed here and runs later, only on the owner's word.

The task lifecycle (`model/Lifecycle.tla`) does not change. `Proof:` is one more report field, and `structure` is one more table level.

```mermaid
flowchart LR
  W[Worker report<br/>Proof: 1-3 lines] --> C{check-report --proof}
  C -- missing or malformed --> W
  C -- ok --> R[tg result row]
  R --> V[Verifier opens Proof first<br/>reruns test lines at base and head]
  V -- weak proof --> F["blocking[evidence]"]
  F --> L[run.py lessons<br/>class finding:evidence]
  R --> S[run.py session --json<br/>session.proof]
  S --> A[Taskgraph app<br/>Live and #/live/id]
```

## 2. Files

| Item | File | Change |
|---|---|---|
| A | `skills/principle-encode-lessons-in-structure/SKILL.md` | new text (3.1) |
| A | `playbooks/retro.md` | intro, steps 3 and 5 (3.2) |
| A | `agents/manager.md` | Standing orders sentence (3.3) |
| A | `templates/lessons.md`, `scripts/lessons.py`, `docs/operations.md` | Level `structure` (section 4) |
| B | `scripts/report_summary.py` | `Proof` in `SECTION_LABELS` |
| B | `scripts/run.py` | `PRIORITY`, `PATH_FIELDS`, `COMMENT_FIELDS`, `BLOCKING_CATEGORIES`, `check-report --proof/--proof-dir`, brief `CHECK_COMMAND`/`CHECK_NOTE`, `view_session` (section 5) |
| B | `agents/worker.md`, `templates/verify-code.md`, `templates/verify-design-doc.md`, `templates/project-verify-skill-code.md` | 5.1, 5.3 |
| B | `apps/taskgraph-app/docs/api.md`, `web/src/lib/api.ts`, `web/src/components/SessionPanel.tsx`, `web/src/App.tsx`, `web/src/views/Live.tsx`, `dist/`, `VERSION`, `CHANGELOG.md` | section 6; `server/` does not change |
| C1 | `scripts/prose_audit.py` (new), `docs/audit/prose-audit-2026-12.md` (new), the audited prose files, `tests/test_prose_budget.py` (new) | section 7 |
| C2 | this spec only | section 8 |
| all | `docs/reference.md` (generated), `docs/roles-and-briefs.md`, `README.md`, `CHANGELOG.md`, `.claude-plugin/plugin.json`, root `marketplace.json` | 0.38.0 |

## 3. Rule texts (A)

### 3.1 principle-encode-lessons-in-structure

The description stays the same, with "Enforce it with a check" changed to "Enforce it in structure or with a check". Body:

> # Encode lessons in structure
>
> A lesson that lives only in text works only when someone reads it. When a mistake happens twice, make the next one impossible or loud, at the strongest level that works:
>
> 1. **Structure**: make the wrong path impossible, or harder than the right one. Examples: a type or data shape that cannot hold the bad state, an API with no wrong call, a module boundary, an invariant the constructor holds, a generated list instead of a hand-kept one. Nothing needs to be read or run: the old mistake no longer compiles, imports or type-checks.
> 2. **A check or script**: a test, a lint whose message names the fix, a `[report] checks` command, a Check in the verify skill, a refusal in a script. It fails every time, whether anyone reads it or not.
> 3. **A role or worker rule**: a line in a project role (`extends:`) or the worker instructions.
> 4. **A standing order**, last: a run directive, or a judgement call that no check can make.
>
> - Prove structure on the past cases: write each case's old shape as a negative fixture that must fail (`@ts-expect-error`, mypy `warn_unused_ignores`, a test that the old import fails), so the fixture breaks loudly if the old shape becomes writable again.
> - Prove a new check on a real past case: it fails on that case's commit, row or fixture, and passes on the fix.
> - Give every rule a row in the rule→enforcer table. A rule that recurs despite its row moves one level up. A structure that leaks gets a task that closes the leak.
> - When the structural fix exists, drop the check or the text rule that it replaces. The text was the symptom.
> - A lesson that needs judgement gets a prominent rule and one example of the failure.

### 3.2 retro.md

- Intro, the parenthesis: "(principle `encode-lessons-in-structure`: structure, then a check, then a project role line, then a standing order)".
- Step 3, the sentence that picks the level, becomes: "pick the strongest level that works: structure (a type, data shape, API or boundary that makes the cases unwritable; a task on the `refactor` workflow when it moves callers), else a check (...unchanged...), else a project role line (`extends:`), else a standing order. Propose structure when the class's cases share one code shape that a type or boundary can forbid; quote that shape from 2 case rows on the card. A `recurred` class goes one level above its row; a `recurred` structure row gets a task that closes the leak at the same level."
- Step 4, the option A label: `--option A="<level>: <enforcer>"` is unchanged; the `--long-term` text becomes "A, because structure or a check fails every time; a standing order works only when read".
- Step 5, ACCEPTANCE adds: "for a structure enforcer: the negative fixture of each case's old shape, and its failing output at the head under `Proof:`; `Warn until` is `-`".

### 3.3 manager.md, Standing orders

The sentence "encode it at the strongest level (encode-lessons-in-structure): a check first, a role or worker rule next, a standing order last" becomes: "encode it at the strongest level (encode-lessons-in-structure): structure first (a type, data shape or boundary that makes the wrong path impossible), a check next, then a role or worker rule, a standing order last."

## 4. Level `structure` in lessons.md (A)

| Column | For a `structure` row |
|---|---|
| `Level` | `structure` |
| `Enforcer` | `structure: <path or symbol>`: the type, module or boundary that holds the rule (`structure: src/billing/money.py::Money`) |
| `Proof` | the command that fails on the old shape, and the fixture: `pytest tests/test_money_shape.py::test_float_amount_refused` or `tsc -p tests/neg` (`tests/neg/float-amount.ts`) |
| `Warn until` | `-`. A date is a warning and is ignored |

`lessons.py` changes:

- `LEVELS` gains `structure`. `warn_only` already returns true only for `check`, so a structure row is never warn-only, and `enforced_from` returns its `Since`.
- The line-156 warning ("`Warn until` applies to a check") also covers `structure`.
- New warning: a `structure` row with an empty `Proof`, or with an `Enforcer` that does not start with `structure:`: "a structure row needs `structure: <path or symbol>` and a Proof command that fails on the old shape". The row still counts.
- `class_status` does not change: `enforced` or `recurred` by cases after `Since`. `unregistered` checks `check` rows only, so `config.py check` does not change.
- `ENFORCER` (the regex behind `enforcer_parts`) gains the `structure:` head, so `enforcer_parts` returns `("structure", None, <path or symbol>)`.
- The `lessons` text output shows `structure` like `role`. The JSON output does not change.

The brief, `check-report` and `record` do not read structure rows: the enforcement is in the code. `docs/operations.md` "Lessons retro" adds the level to the Level list and one sentence on the proof.

## 5. Proof (B)

### 5.1 Field and parser rules

**Name.** `Evidence:` is taken: it holds one line per ACCEPTANCE line, `check-report --acceptance N` counts those lines, and `PATH_FIELDS`, `PRIORITY`, the reference and the GitHub backend doc depend on that meaning. The new field is `Proof:`, and `Evidence:` stays the full trace. Renaming `Evidence:` to `Acceptance evidence:` would match the talk's word but change every test and doc that counts those lines.

Format. One artifact per line, at most 3:

```text
Proof:
- test: `tests/test_quota.py::test_over_limit_refused`: red at base (`AssertionError: 200 != 429`), green at head (1 passed)
- shot: `/abs/project/.agentic-team/proof/task-412-2/limit-banner.png`: the banner shows "Quota reached" after the 6th call
- cli: `/abs/project/.agentic-team/proof/task-412-2/run.txt`: `tool quota --check` exits 3 with the new message
```

| Rule | `check-report` |
|---|---|
| Kinds | each line, after a list marker, starts with one of `test`, `shot`, `video`, `cli`, `before-after`, `doc`, `url` and `:`. Else refused: "Proof line with no kind" |
| Count | with `--proof`: a `PASS` needs 1 to 3 lines. 0 or more than 3 is refused ("pick the 1-3 that a reviewer opens first; the rest stays under `Evidence:`"). Without `--proof`, a present field is checked for format only |
| `test:` | the line names `red` and `green` (case-insensitive). Else refused: "a test proof shows the red run at base and the green run at head" |
| Paths | a relative path is a worktree path and must exist (the `missing_paths` rule, with `Proof` added to `PATH_FIELDS`). A file the worker made goes in the proof folder and is written as an absolute path under `--proof-dir`, which must exist. Any other absolute path is refused. (A relative `.agentic-team/...` path would resolve in the worktree, where git ignores it and it dies at `close`) |
| URLs | `https://` only. An `http://` URL is refused |
| `BLOCKED`/`ISSUES` | not checked |

The brief passes `--proof --proof-dir <run_dir>/proof/task-<id>-<attempt>` for verify kind `code`, `--proof-dir` alone for `design-doc` and `schema`, and nothing for a rebase round. `launch` creates the folder. It is in the main checkout's `.agentic-team/`, so it survives the worktree removal at `close`, and run state is never committed. `record`, `recheck_pass` and the salvage path do not check `Proof:` (as for `Evidence:` today); the verifier does.

`run.py` constants: `Proof` joins `PRIORITY` (before `Evidence`), `PATH_FIELDS` and `COMMENT_FIELDS` (so the verdict comment shows it first), and `report_summary.SECTION_LABELS`. `BLOCKING_CATEGORIES` gains `evidence`, so `run.py lessons` gets a `finding:evidence` class with no new code.

### 5.2 worker.md

The report template gets `Proof:` after `Summary:`:

```text
Proof: <1-3 artifacts a reviewer opens first, one per line: <kind>: <path or URL>: <what it shows>> (a code PASS needs it)
```

New paragraph, after the `Evidence:` paragraph:

> `Proof:` holds the 1 to 3 artifacts that prove the change faster than the diff: the fail-to-pass test (`test:`, with its red line at base and green line at head), a screenshot (`shot:`), a short recording (`video:`), a CLI transcript (`cli:`), a before/after pair (`before-after:`), a link to a CI run or a PR page (`url:`), or the section of a design doc (`doc:`). Each proves that the change is correct and that it is what GOAL asked for. Put files you make in the proof folder that REPORT names, and write their absolute path; the folder outlives your worktree. A `code` PASS needs at least one line; for a design doc, the doc is the proof and the field is optional.

### 5.3 Verify templates

`verify-code.md`, a new step 0 before step 1:

> 0. Open each `Proof:` line of the worker's report first. Rerun each `test:` line at the head and at the base; look at each `shot:`, `video:`, `cli:` and `before-after:` artifact and confirm that it comes from the head and shows the claimed behaviour. A missing `Proof:` on a code PASS, a test that also passes at base, an artifact from another commit, or one that does not show what GOAL asks is a `blocking[evidence]:` finding. Strong proof does not replace steps 1 to 3.

`verify-design-doc.md`: one line: "A `Proof:` line, when present, is checked like a claim; a wrong one is `blocking[evidence]:`." All three verify templates add `evidence` to the category list in their header and to `VERIFIER_FINDINGS`. `project-verify-skill-code.md` "Evidence" section adds: "Files for the report's `Proof:` go in the proof folder that REPORT names."

## 6. App contract (B)

**What the app reads today.** Live gets each task's sessions from `run.py session --json` and copies each session object through as it is (`api.py live()`). `./api/live?task=N` serves one task in any state, but the web app never sends `task`. History lists decisions only; no view shows a closed task.

**Provider change (additive, `version` stays 1).** A `worker` session gets an optional `proof` object, built from the newest `task` result row of its attempt:

```json
"proof": {"row": 812, "status": "PASS", "items": [
  {"kind": "test", "text": "red at base (AssertionError: 200 != 429), green at head", "ref": "tests/test_quota.py::test_over_limit_refused"},
  {"kind": "shot", "text": "the banner shows Quota reached", "ref": "/abs/project/.agentic-team/proof/task-412-2/limit-banner.png"}
]}
```

`ref` is the first backticked path or `https://` URL of the line, else null. A relative path is a repository path; a proof-folder file is absolute. `text` is the rest of the line. Both go through the provider's redactor and are cut to `max_chars`. Absent when the attempt has no report or no `Proof:` field. A reader that does not know the key ignores it.

**api.md.** The session field table gets `proof`: "Optional. The `Proof:` lines of the newest report of this session's attempt (`row`, `status`, `items` of `kind`, `text`, `ref`). Shown as text; a `ref` is a link only when it starts with `https://`."

**Web.**

- `SessionPanel` shows a "Proof" block above the tail of a worker session that has `proof`: a kind badge, the text, and the ref. The rule is the DecisionCard evidence rule: an `https://` ref is an `<a target="_blank" rel="noopener noreferrer">`, and any other ref is a `<span title=ref>` with a file icon and the file name.
- **No embedding.** No `<img>` or `<video>`, and no route that serves files. A local file stays a path the owner opens in Finder. This is the simplest safe option: the CSP, the loopback-only rule and the page-gate rules stay as they are, and nothing on the page can read the disk.
- `#/live/<id>` (the hash `App.tsx` already parses) fetches `api/live?task=<id>` and shows that one task in any state. This is the history view of a task's proof. In Decisions History, the `#<id>` text of each `blocks` task (plain text today) becomes a link to it.

`server/` does not change. taskgraph-app 1.0.3.

## 7. Prose audit (C1)

### 7.1 Method

1. **Extract.** `scripts/prose_audit.py <files...> --out <tsv>` (standard library only, no model). Its inputs are `agents/worker.md`, `agents/manager.md`, `playbooks/*.md` and `templates/roles/*.md`. It splits each file into sentences, keeping list items and table rows as units, and skips fenced blocks and headings. It keeps a unit that is rule-like: an imperative first verb, or `must`, `never`, `always`, `do not`, `only`, `refuse`, `needs`, `before you`. Each unit gets an id `<file-stem>:<line>:<n>`. The output is a TSV with empty classification columns. It is deterministic, so a rerun after an edit diffs cleanly.
2. **Classify.** One read-only Opus subagent per file (the Agent tool, `model: opus`, never Fable). It gets the TSV rows of its file, the file itself, and read access to `scripts/`, `templates/` and `tests/`. It fills `class`, `evidence` and `action`. Every `enforced` row must cite a function in `run.py` (or `config.py`, `lessons.py`, a hook) and the test that covers it. Every `restates` row must cite the source.
3. **Check.** A second Opus subagent, which has not seen the first one's reasoning, samples 30 rows plus every `enforced` and `restates` row. It reopens each cited function and test and marks wrong citations. A row that it disputes becomes `judgement` (kept).
4. **Edit.** Delete the rows that meet 7.3, and shorten the kept rows that use many words where an established term exists (the 0.37.0 roles rule). The `enforceable` rows become Appendix A tasks.
5. **Commit** the table at `docs/audit/prose-audit-2026-12.md`. Rerun step 1 at each retro (step 6, standing-order pruning, gets one line that points to it).

### 7.2 Table format

Example rows (illustrative ids):

```text
| id | text (≤120 chars) | class | evidence | action |
|---|---|---|---|---|
| worker:321:1 | Never put report text in a shell command: no heredoc... | enforceable | propose: PreToolUse guard refuses `tg result add --body` | task A3 |
| worker:309:2 | Git ignores that file. | enforced | run.py REPORT_EXCLUDE written to info/exclude; tests/test_run.py::<name> | delete |
```

`class` is one of `enforced` (code already refuses it or does it), `enforceable` (a check could, named in `evidence`), `restates` (code, config or another doc that is in the model's context at the point of use), or `judgement` (keep). `action` is one of `delete`, `shorten`, `keep`, `task <n>`.

### 7.3 Deletion criteria

- **`enforced` → delete** when all of these hold: (a) the code refuses or performs the behaviour with no model action needed; (b) a test covers that refusal (named in the row); (c) the refusal message names the fix, so the agent learns at the point of failure. If (c) fails, the PR improves the message, then deletes the line. If doing the wrong thing first wastes a costly run before the refusal comes, keep one short line.
- **`restates` → delete** only when the source is in the model's context where the rule applies: the brief, the role, the check-report output, or the same file. A restatement of a doc that the model never reads is the only copy the model sees, so it is kept, or it moves into the brief.
- **Keep every behaviour.** A deleted line maps to its enforcer in the table. The table is the proof, and the reviewer checks it row by row.
- **Targets**: `agents/worker.md` −25% words (4,920 → ≤3,690), `agents/manager.md` −15%, `playbooks/run.md` −20%. A target that the criteria do not reach is reported, never forced.
- **Ratchet** (structure, A applied to C): `tests/test_prose_budget.py` fails when one of these files grows past its word count at merge plus 3%. A later PR that needs more words raises the cap in the same diff, where review sees it.

## 8. Measured comparison (C2, design only)

**Running it needs the owner's later go-ahead**, because it spends real tokens. Nothing in this PR runs it.

| Part | Design |
|---|---|
| Variants | **full**: the plugin prose after C1. **domain-only**: the brief, the project role, the project verify skill, the standing orders, and from `worker.md` only the Report section and the safety rules (scope, forbidden workarounds, ask). **minimal**: the brief, the report template and the check-report command |
| Tasks | 24 closed `code` tasks from honest-router's Taskgraph (owner decision 2026-12-06; GitHub backend), with its operator's OK. Mixed sizes; no billing or migration tasks. Each is replayed from its `base` meta and its stored brief (`<run_dir>/briefs/task-<id>-<attempt>.md` of attempt 1), or the brief is re-rendered from the task meta at `base` when the file is pruned |
| Isolation | a throwaway clone at `base` with no push remote, and a throwaway `TASKGRAPH_DB`. The project's real Taskgraph and branches are never touched |
| Verifier | the same full-prose verifier for every variant, so the measurement changes the worker only. Oracle: the tests of the merged commit, applied after the run |
| Metrics | first-pass verify rate (primary), revise rounds to PASS (cap 3), tokens (input, cache, output; from the session transcript's usage fields), wall time, blocking findings by category, and owner-visible defects (oracle tests failing, or the blind judge rating "does not match intent") |
| Blind judge | an Opus subagent sees the GOAL, the merged diff and the variant's diff, without the variant label, in random order, and answers "matches intent: yes / partly / no" |
| Statistics | paired: every task under every variant, 72 runs, plus 2 repeats of 6 tasks to measure noise. Primary test: an exact McNemar test on first-pass per pair; 24 pairs detect a difference of about 30 points. Secondary: a paired sign test on tokens and rounds |
| Decision rule | full keeps its extra prose only if it beats domain-only on first-pass by at least 10 points, or on rounds by at least 15%, with no rise in defects. Otherwise the prose that only full has is deleted. Then the same rule for domain-only against minimal |
| Cost | runs × (worker + verifier tokens per attempt). The tokens are first measured, free, from the 24 tasks' recorded transcripts; the go-ahead card quotes that figure, not a guess. Wall time is about 72 × 40 min over 3 slots ≈ 16 h |
| Harness | a separate `scripts/eval_replay.py`, not a `run.py` subcommand: it is no run state, and `run.py` has 13,000 lines. It is built in its own PR after the go-ahead |

## 9. CHANGELOG (0.38.0)

> ## 0.38.0
>
> Upgrading from 0.37.0: nothing to migrate. A `code` worker's `PASS` now needs a `Proof:` field; workers that are running keep their old brief. Implements [the structure, proof and prose spec](docs/design/structure-evidence-prose.md).
>
> - **Structure first.** The encode-lessons ladder, the retro and the Manager's Standing orders put structure above a check; `lessons.md` Level `structure` has no warn period and is proven by a negative fixture of each past case.
> - **`Proof:` report field**: 1 to 3 artifacts a reviewer opens first; `check-report --proof` requires it for a `code` PASS; files go in `.agentic-team/proof/task-<id>-<attempt>/`; weak proof is `blocking[evidence]`; the verdict comment and the session provider carry it.
> - **Prose audit.** `scripts/prose_audit.py`, `docs/audit/prose-audit-2026-12.md`; enforced and restated lines deleted (worker.md <N> → <M> words); `tests/test_prose_budget.py` caps the size.
>
> taskgraph-app 1.0.3: Live shows a worker session's Proof (links for `https://`, file names for paths, nothing embedded); `#/live/<id>` shows one task in any state.

## 10. Test plan

| Test file | Cases |
|---|---|
| `tests/test_lessons.py` | a `structure` row parses; it is never warn-only; a date in `Warn until` warns and is ignored; empty Proof warns; a case after `Since` gives `recurred` |
| `tests/test_run.py` | `check-report --proof`: 0 and 4 lines refused, 1–3 pass; an unknown kind is refused; a `test:` without red/green is refused; a missing worktree path is refused; a path under `--proof-dir` passes and one outside it is refused; `http://` is refused; without `--proof`, a missing field passes and a malformed one is refused; `ISSUES` is not checked. The brief has `--proof` for `code` only and none in a round. `blocking[evidence]:` is accepted by `--verifier`. The verdict comment shows `Proof:` first |
| `tests/test_report_summary.py` | `Proof:` ends `Summary:` and the cut keeps it |
| `tests/test_session_view.py` | a worker session with a PASS row carries `proof` (kind, text, ref, redacted); no `proof` without the field; a verifier session never has it |
| `tests/test_prose_budget.py` | new; the caps |
| `tests/test_prose_audit.py` | new; extraction is deterministic, fences and headings are skipped, ids are stable |
| app `tests/test_e2e.py` | the real `run.py` reply passes `proof` through `./api/live` |
| app `web/e2e/live.spec.ts` | the Proof block; an `https` ref is a link with `rel=noopener`; a path is text; no `img`/`video`; `#/live/<id>` shows a closed task |

Self-check of C1: for each deleted line, the cited test passes, and the PR review rereads 20 random `delete` rows against the code.

## Appendix A. Enforceable lines (proposed tasks)

The audit fills this list. Each line becomes one task: the check, a test on a past case, then the line is deleted. Seeds that are already visible:

1. `worker.md` "Never put report text in a shell command": a worker PreToolUse guard that refuses `tg result add` with `--body` or a heredoc.
2. `worker.md` "Do not ... list it under `Files:`" (the report file): `check-report` refuses a `Files:` line that names the REPORT path.
3. Self-review "paste each mutation under `Ran:`": `[report] require_ran` default `mutation:` for `code`, which the project can turn off.

## Owner decisions (2026-12-06)

1. The new field is `Proof:`; the existing `Evidence:` keeps its meaning.
2. The C2 replay uses honest-router's history.
3. The prose-cut targets are a guide: the deletion criteria decide, and a shortfall is reported, not forced.
