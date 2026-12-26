# Architecture

How the parts of agentic-team fit together, what each file is for, and how to extend the plugin. For the first run see the [README](../README.md); for the per-key and per-command tables see the [reference](reference.md).

## Design principles

The owner accepted these on 2026-12-23. Use them to decide whether to add, keep or remove a mechanism.

| # | Principle | What it decides | Today |
|---|-----------|-----------------|-------|
| 1 | Fixed rules belong to a program, judgement to a model, and decisions that cannot be undone to the owner. | Split work by whether it needs judgement, not by role. A new model session must name the judgement it makes. | Partly. The Manager and the pr-manager still run fixed steps; [the loop design](design/loop.md) moves them. |
| 2 | Any session can be lost at any time. State lives only in Taskgraph. | A step must be safe to repeat, and nothing that must last stays in a conversation. | Mostly. The pr-manager still keeps its queue in a file. |
| 3 | Trust evidence, not reports, and ask for more evidence when the risk is higher. | A `PASS` is a claim. The depth of a check follows the risk of the task, and only a product or test defect sends code back. | Partly. The verdict is tied to the exact commit, but 87 of 123 low-risk tasks measured in honest-router got a full verifier too; stage 2 of the loop design changes that. |
| 4 | Permissions and programs hold the limits that matter. A prompt only explains them. | A rule that must never break needs a check that refuses, or a credential that the session does not have. | Partly. `run.py` refuses many steps, but all sessions share one user and its credentials, so a session can go around it. |
| 5 | A mechanism proves its use with data, or it goes. | A change that adds a role, subcommand, setting or event says in its pull request which number justifies it and which number would remove it. | No. Nothing reviews old mechanisms yet, except [simplify.md](design/simplify.md), which did it once. |
| 6 | A mechanism that makes up for a weakness of today's models is built to be removed. | Rules that a stronger model does not make more true stay in the program: state, order, permissions, CI results. A verifier, a review, a retry limit, a report format, a split into roles or a fixed stage exists because a model makes mistakes. Each of these can be turned off in the config, names the number that removes it, and is measured again when a tier gets a new model. With each major model, the whole flow is compared with one session that uses subagents ([loop design](design/loop.md), Q4). | Partly. `run.py` notices a model change and has a verifier check the first 5 code tasks (0.54.0). No mechanism names its removal number yet, and the comparison has not been run. |

## How it works

The three pictures use the two upper levels of the [C4 model](https://c4model.com): the system in its surroundings, and the parts that run or store data. The order of events is in [One task, end to end](#one-task-end-to-end), the [lifecycle](lifecycle.md) and the TLA+ models under `model/`. Colours: orange is a person, blue a model session, green a program, purple a store, grey something outside.

**The system in its surroundings.**

![The owner gives agentic-team goals, answers and standing orders, and gets reports and open decisions. agentic-team starts sessions through Claude Code, gives each task a worktree and branch in the project repository, exchanges branches, requests and CI state with GitHub or GitLab, and can send notifications](../assets/diagrams/context.svg)

**The parts today.**

![Inside one macOS user with one Claude login and one gh or glab login: the Manager runs run.py one command per step and edits the plan in Taskgraph; the optional pr-manager keeps the merge queue in the run directory, talks to the host and merges through run.py; run.py starts workers and verifiers, which write to Taskgraph; the Taskgraph page answers decisions through run.py](../assets/diagrams/containers-now.svg)

The frame is the only boundary: every part in it runs as the same user. "For issues and reading CI" says what a session needs the host login for: issues only when Taskgraph keeps the plan on GitHub, and CI runs when it looks at one. The login itself allows more: any session could push or merge with it. The advisor and the dependency check are subagents inside the Manager's session, so they have no box.

**The parts after the three stages of [the loop design](design/loop.md) (planned, not built).**

![In the same single-user frame, a long-lived run.py loop replaces the pr-manager and the Manager's fixed steps: it starts workers, reviewers, verifiers and a red-run analyst, keeps the merge queue in Taskgraph and is the only part that merges. The Manager plans and gets a digest of what needs judgement](../assets/diagrams/containers-planned.svg)

The picture is older than one decision of 2026-12-23: the pr-manager session stays, without its own loop, and confirms each merge when the program wakes it ([loop design](design/loop.md), Q1). The program files the reviewer's findings, so the reviewer needs no login. "No merge command" and "no host access" are permission rules of the sessions, not a boundary: the frame stays. A real one needs a merge credential that only the program can read, and that is a separate decision. The login for issues must then be another one that cannot merge.

| Part | Role |
|------|------|
| [Manager](../agents/manager.md) | A short index: startup, playbook routing, principles, escalation, standing orders, and session rules. |
| [Playbooks](../playbooks/) | One file per situation: `plan`, `run`, `report`, and `pause`. The Manager copies the matching playbook's steps into its todo list word for word, and marks any it skips with a reason. |
| [Worker](../agents/worker.md) | Each task session runs as `--agent agentic-team:worker`, in its own worktree. The worker agent holds the fixed rules and the report format (`PASS`, `ISSUES`, or `BLOCKED`), so briefs carry only task content. |
| [PR manager](../agents/pr-manager.md) | An optional background session (`agentic-team:pr-manager`, model `haiku`) that runs the merge queue on GitHub: one ready request at the head, catch-up, merge on green CI, failures back to the Manager. It orders the queue by its own judgement and keeps its state in `.agentic-team/pr-queue.md`. See [A PR manager session](merge.md#a-pr-manager-session). |
| [Dependency check](../agents/dependency-check.md) | A subagent (`agentic-team:dependency-check`, model `sonnet`), read-only by instruction (its frontmatter cannot limit Bash), that the Manager starts with the Agent tool before it launches a `risk=high` task or a task that depends on an unmerged task. It checks whether the code that the task's SCOPE touches or builds on is only in an open request or an unmerged branch, and whether a Taskgraph dependency is missing, and returns `ok` or one `missing:` line per dependency. |
| [Advisor](../agents/advisor.md) | An optional subagent (`agentic-team:advisor`, model from `[advisor] model`), read-only by instruction, that gives a second opinion at four decision points in `agent` mode. The Manager gives it an index brief from `run.py advisor-brief` and files its answer with `run.py advise`. See [operations](operations.md#advisor). |
| [Principles](../skills/) | The generic principles live in the [`principles`](../../principles) plugin, which agentic-team declares as a dependency; roles, briefs and agents name them as `principles:<name>` and read them through the skill `principles:principles`, which gives their folder. The Manager keeps a one-line index and reads the full rule only when it applies. |
| [Config script](../scripts/config.py) | The only reader of the project config. It merges, fills defaults, validates, and answers `get`, `show`, `check`, and `model`. |
| [Run script](../scripts/run.py) | Launches, adopts, drains, verifies, closes, merges, stops, abandons, and reports. It refuses an unscoped task, a fourth attempt, a launch under `STOP`, and a merge without a `MERGE:` line or (in `local` mode) into a dirty checkout. It matches sessions to tasks by the session id it recorded, never by name. |
| [Host script](../scripts/host.py) | The one module that speaks to a code host in `pr` mode: push, request, checks, merge. GitHub through `gh`, GitLab through `glab`. |

Three rules carry the rest:

- Completions and questions are queue events. A worker files one
  `tg result add`, or an `ask` row, and sends no message. The Manager runs `run.py record` at drain
  points, reads one line per event, and returns to its current step.
  `run.py wait`, in the background, wakes it on a change.
- The brief is the product. A worker may ask the Manager a question; the
  question and the answer are Taskgraph rows, and the answer reaches the same
  session. Its task content comes only from Taskgraph. `run.py launch` refuses
  a task with no purpose, acceptance criteria, scope, or verify command, and
  the Manager fixes the task in Taskgraph rather than writing the brief by
  hand. Every attempt is still a fresh session; a resume happens only inside
  an attempt, through `run.py answer` or `run.py steer`.
- A worker's `PASS` is a claim. A task closes only on a verdict tied to the
  exact output: the commit SHA the worker reports, at the pass level of its
  verify kind.

## One task, end to end

![Sequence: the Manager checks config, launches a worker with run.py, finds the worker's PASS result with run.py record, has a verifier confirm the commit, closes the task, and reports](../assets/diagrams/sequence.svg)

The diagrams are rendered with [Pele](https://pele.run) from the Mermaid
sources in [assets/diagrams/](../assets/diagrams/). After editing a `.mmd` file,
run `npm install -g pele` once, then
`node plugins/agentic-team/assets/diagrams/render.mjs`.

## Layout

| Path | Purpose |
|------|---------|
| `agents/manager.md` | The Manager index |
| `agents/worker.md` | The worker agent used for every task and verifier session |
| `agents/dependency-check.md` | The read-only subagent the Manager starts before the launch of a `risk=high` task or a task that depends on an unmerged task |
| `agents/advisor.md` | The read-only advisor subagent (`[advisor] mode = "agent"`) |
| `agents/pr-manager.md` | The optional merge-queue session (Haiku) for GitHub |
| `playbooks/` | Step-by-step procedures the Manager follows (`plan`, `run`, `report`, `pause`, `retro`) |
| `skills/standing-orders/` | The format of a standing order, read by path |
| `skills/manager/` | `/agentic-team:manager`, which makes a running session act as the Manager |
| `skills/setup/` | `/agentic-team:setup`, which creates the project config |
| `templates/` | Project config (`agentic-team.toml`), the brief, the verifier method per kind (`verify-<kind>.md`), the task roles (`roles/<name>.md`), the project verify skill skeletons (`project-verify-skill-{code,document}.md`), the monthly verify-skill maintenance task (`maintenance-verify-skill.md`), the workflows (`workflows/`) and standing orders |
| `assets/diagrams/` | Mermaid sources for the diagrams in `docs/`, their SVGs, and `render.mjs` (Pele) |
| `scripts/run`, `scripts/config`, `scripts/tg` | Wrappers that run `run.py`, `config.py`, and `tg.py` with a Python 3.11 or later, from any directory. Prompts use these and never a variable. |
| `hooks/hooks.json`, `scripts/recompact`, `scripts/recompact.py` | The `SessionStart` (`compact`) hook that gives the Manager its role and orders again after a compaction |
| `scripts/tg-path.sh` | Finds the installed Taskgraph CLI. `TASKGRAPH_TG` overrides it. |
| `scripts/python-path.sh` | Finds a Python 3.11 or later. `AGENTIC_TEAM_PYTHON` overrides it. |
| `scripts/config.py` | Reads, merges, and validates the project config; holds every default |
| `scripts/mailbox.py` | The worker's mailbox commands (`ask`, `inbox`, `ack`, and the `checkin` and `hook` commands that the `--settings` hooks run) |
| `scripts/host.py` | The code host seam: GitHub through `gh`, GitLab through `glab` |
| `scripts/run.py` | The command line of the workflow: the parser, the table of commands and `main` |
| The modules behind `run.py` | One module per command family, in layers: see [Modules behind run.py](#modules-behind-runpy) |
| `scripts/launch.py` | Starts `run.py` as an imported module, so that Python uses its cached bytecode. The `run` wrapper and the `check-report` command in a brief start it |
| `scripts/verify_rules.py` | The rules of `verify` (a verifier session, a verifier resumed in a revision, or a CI run, with its scratch CI refs) and of `revise`. It reaches git, the host, claude and Taskgraph only through its `ops` argument, so its tests start no process |
| `scripts/delivery_rules.py` | The rules of a task's message thread: what is unanswered, unacked or held, how a message reaches its worker, what `record` says about it, and the `answer` and `steer` commands. Everything outside its arguments goes through `ops` |
| `scripts/mailrows.py` | The message rows of the mailbox, read from their text and from the task's meta, as functions of their arguments; `mailbox.py`, `run.py` and the message rules share them |
| `scripts/briefs.py`, `scripts/brief_reports.py` | The text of a worker brief and of a verifier brief, as functions of the facts that `run.py` gathers, and how a brief carries the reports of earlier sessions. Their tests start no process |
| `scripts/request_rules.py` | The rules for a task's request: publish, the push over a branch that moved, the catch-up with the target, what its state on the code host means, and when `run.py` merges it. A rule reaches git, the host and Taskgraph only through its `ops` argument, so its tests start no process |
| `scripts/close_rules.py` | The rules of `close` and `pr-merge`: which verdict counts and what close records, the merge in the local checkout, and the hold that the merge rules put on a change. A rule reaches git, claude, the host and Taskgraph only through its `ops` argument, so its tests start no process |
| `scripts/launch_rules.py` | The rules of `launch` and `round`: their gates, the worktree mode, the start of a worker and what it records. A rule reaches everything through its `ops` argument, so its tests start no process |
| `scripts/launch_marks.py` | The `launching` mark: what a start writes before `claude --bg`, what records the start, and what a mark that was left behind settles to. Reached through `ops` in the same way |
| `scripts/lifecycle.py` | What a task's stored and derived phase mean, the phase table, the readers of its rows, meta, sessions and report text that the rules need, the texts of the next steps and the refusal of a command, as functions of their arguments |
| `scripts/record_rules.py` | The rules of `run.py record`: what the state of a task's sessions, rows and branch gives (salvage, stop, the next step), when a round's request is done, and what a closed task waits for. A rule reaches sessions, git, the host, Taskgraph and the output only through its `ops` argument |
| `scripts/decision_rules.py` | The rules of a decision: its fields, who may answer it, the row that records an answer, the state that follows from the rows, the deadline default, and what `record` says about an answer. Reached through `ops` in the same way |
| `scripts/add_rules.py` | The rules of `add`: which links a new task needs, which open tasks may be related, how a workflow is chosen, and the tasks, links and approvals of a workflow instance, as functions of their arguments |
| `scripts/stage_rules.py`, `scripts/adjust_rules.py` | The rules of a running workflow instance: its approvals, what a hard rule that matches late raises, a split and another workflow; and when a stage is escalated, downgraded, replaced, cancelled or expanded. Reached through `ops` |
| `scripts/ending_rules.py`, `scripts/cleanup_rules.py` | How an attempt ends outside a merge (`abandon`, `drop`, an escalation), and which sessions, worktrees, branches and scratch folders may go. Reached through `ops` |
| `scripts/report_rules.py`, `scripts/status_rules.py` | What a session's report says and what is wrong with it (`check-report`); what `status` and `notify-queue` show |
| `scripts/clock.py`, `scripts/vocabulary.py` | The one reader and writer of times, and the fixed words (verify kinds, approval levels) that the config, the workflow files and the rules accept |
| `scripts/orders.py` | The standing-orders format as pure functions: the parse of a scoped line, the filter that a brief applies, and the checks of `config.py check` |
| `scripts/cost_stats.py` | The figures of `run.py cost` as pure functions: groups, median, percentile, shares |
| `scripts/model_watch.py` | Which model serves each tier, as pure functions: what counts as a change, and the tasks a verifier must check after one |
| `scripts/events.py` | The registry of event names that `run.py` prints, with what each means |
| `scripts/reference_data.py` | The reference tables that no constant holds: command prose, meta keys, result kinds |
| `scripts/gen_reference.py` | Generates `docs/reference.md` from the parser, the config schema and the two tables above; `--check` fails when the file is out of date |
| `docs/` | The guides (this folder) and the generated `reference.md` |
| `CHANGELOG.md` | What each version changed and how to upgrade from the one before |
| `tests/` | Tests for the scripts, with a fake `claude`, a fake `gh`, and a fake `glab`. Run them in parallel, the normal gate (about two minutes): `python3.11 plugins/agentic-team/tests/run_parallel.py` (`-j N` sets the worker count, `-k PATTERN` and test names pick a subset, `--shard I/N` runs slice I of N: the sorted test ids are dealt out in turn, so the slices are disjoint and complete; CI runs six shards in parallel jobs). `tests/run_parallel.py` finds the same tests as the serial reference, `python3.11 -m unittest discover -s plugins/agentic-team/tests` (about 25 minutes), and gives the same result. Every test works in its own temporary folders, so tests may run in any order and at the same time; a new test must not use a fixed path, socket name or port. `tests/.durations.json` (git-ignored) keeps the time of each test, to start the slow ones first. The `pytest` command also works: `uv run --python 3.11 --with pytest python -m pytest plugins/agentic-team/tests -q`. |

## Modules behind run.py

`run.py` holds the parser and starts the command. The commands and what they share are in 32 modules under `scripts/`, in one order: a module
imports only modules before it. `LAYERS` in `tests/rule_boundaries.py` is that order, and `tests/test_layers.py` holds it.

```mermaid
flowchart TB
  run["run.py: parser, main"] --> cmd
  cmd["Commands: launching, verifying, closing, rounds, answers, adding, stages, recording, adjust, advisor, status, session_view, watching"] --> facts
  cmd -->|a shell as ops| rules["Rules: *_rules, launch_marks, lifecycle, briefs, orders, mailrows"]
  facts["Shared by commands: attempts, task_facts, decisions, standing_orders, briefing, usage, holds, cleanup, pulls, delivery"] --> base
  facts -->|a shell as ops| rules
  base["Base: textutil, effects, notices, runtime, worktrees, reports, sessions, roles, mailfiles"] --> board["board.py, host.py, config.py"]
  base --> world["git, claude, tg"]
```

- **`effects`** starts every program that changes something, and sends the Board's queued writes first. During `prime` it refuses them.
- **`runtime`** holds `Run`: the paths, the config, the Board, git and the output of one command.
- **`task_facts`** holds `TaskShell`, which the shells of one task extend, and two small shells on it (`CheckShell`, `SalvageShell`). A method that
  two shells need goes there, under one name in both Protocols.
- **No copies.** `tests/test_duplicates.py` fails on two functions of `scripts/` with the same code, whatever their local names are.
- **A rules module** imports none of these modules. It gets its shell as the argument `ops`.

## Extending

- **A command.** Put its rule in a rules module and its shell and `cmd_<name>` in the module of its family, then add the parser entry and the
  name to `COMMANDS` in `run.py`. A new module takes a place in `LAYERS`. A helper that two families need goes in a module before both:
  a layer never imports a later one, inside a function either. Add the shell and its Protocol to `SHELLS` and `PROTOCOLS` in
  `tests/test_script_rules.py`: that file checks the imports, the length, the signatures and the script of every rules module.

- **A principle.** A principle that makes sense in any project goes in the
  `principles` plugin (`plugins/principles/skills/principles/references/<name>.md`,
  with a row in that skill's table that says when to apply it). Name it `principles:<name>` where
  agentic-team uses it, and keep the text project-neutral: what is specific to this
  plugin (the Manager, a run directory, Taskgraph) goes in the table row or the
  brief line that names it. Add one row to the Principles table in `agents/manager.md`, and if
  workers need it, point to it from `agents/worker.md`.
- **A playbook.** Add `playbooks/<name>.md` with numbered steps and a
  **Reply** line. Add one row to the Playbooks table in `agents/manager.md`.
- **A skill.** Use a short name; the plugin namespace already applies, so
  `skills/review/` becomes `/agentic-team:review`. Add settings to the
  project config only if they describe the project.
- **A project setting.** Add the key, with its type and default, to `SCHEMA`
  in [scripts/config.py](../scripts/config.py), describe it in `DESCRIPTIONS` there, and add it to
  [the template](../templates/agentic-team.toml). Then run `scripts/gen_reference.py`: it prints the key into
  the [reference](reference.md#configuration). Read it with `config.py get`.
- **An event.** Add its name and a one-line meaning to `EVENTS` in [scripts/events.py](../scripts/events.py)
  before `run.py` emits it (`Run.emit` refuses an unknown name), then run `scripts/gen_reference.py`.
- **A role.** Add `.claude/agentic-team/roles/<name>.md` to the project (or `templates/roles/<name>.md` to the plugin), in the format under [Roles](roles-and-briefs.md#roles). Run `run.py roles` to check it. No release is needed for a project role. A project file with a shipped role's name replaces that role.
- **Preloading.** The Manager's `skills:` list preloads only when it runs as a
  subagent; as the main agent it loads them itself (see `agents/manager.md`).
  Use qualified `plugin:skill` names, and keep the list short. Skills with
  `disable-model-invocation: true` cannot be preloaded, which is why the
  principles that stay here are read by path. A principle of the
  `principles` plugin is read by path too: the skill `principles:principles` gives the folder.
