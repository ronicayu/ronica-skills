---
name: taskgraph
description: Track project tasks and dependencies in a SQLite-backed DAG and explore them in an interactive graph. Use when planning backwards from a goal, adding or updating tasks, checking what is ready or blocked, tracking dates, decisions and outside dependencies, preparing a steering review, or viewing a plan.
---

# Taskgraph

Taskgraph stores project plans as tasks and dependency links. Agents use the command-line interface (CLI). People view plans in the graph.

## Start with the right project

If the user names a project, pass `--project NAME` to every command or set `TASKGRAPH_PROJECT`. Otherwise Taskgraph uses the repository name, then the directory name. A typo can create a new project without warning. If unsure, run `projects` to check the name. Parents cannot cross projects. Dependencies can cross projects only when they point to a milestone.

The CLI is in this skill's `scripts/` directory; in an installed plugin, use `${CLAUDE_PLUGIN_ROOT}/skills/taskgraph/scripts/tg.py`.

```bash
python3 scripts/tg.py --project NAME --json projects
python3 scripts/tg.py --project NAME --json ready
```

## Plan and update the graph

For a new plan, clarify the goal and how to tell when it is complete. Then work backwards. Ask what must be true before each goal is complete. Add each prerequisite with `--blocks GOAL_ID`. In each task's Markdown `--notes`, state why the task is needed and how to check that it is done. Keep programme plans coarse. See [planning and task semantics](./references/planning.md) for programme structure, dates, types, dependencies, and status rules.

Before adding work, search for an existing task with `ls --search TEXT`. Use imperative titles of at most 60 characters. Common operations:

```bash
python3 scripts/tg.py --project NAME --json ls --search TEXT
python3 scripts/tg.py --project NAME --json add "Verify the migration" --blocks GOAL_ID --notes "Why it is needed.\n\n- [ ] Acceptance check"
python3 scripts/tg.py --project NAME --json ready
python3 scripts/tg.py --project NAME --json show ID
python3 scripts/tg.py --project NAME --json start ID
python3 scripts/tg.py --project NAME --json done ID
```

Add `--priority P0|P1|P2|P3` (P0 is the highest; none is the default) when the order of work matters; `ready` then lists P0 first. `--depends ID` means the new task waits for `ID`. `--blocks ID` means `ID` waits for the new task. A parent means “part of,” not “must finish before.” Do not mark blocked work done without telling the user which dependencies remain unfinished. To retire a task that will not be done, run `drop ID --why TEXT` (new in 1.28.0): the task stays as `dropped` with the reason, and `reopen ID` brings it back. When something outside the graph must happen before a task can be called done (a review, a release, a sign-off), record it with `gate ID KEY --label TEXT [--ref URL]` and clear it with `gate ID KEY --clear`. `done` warns about open gates and still completes; `done --require-gates` (or `TASKGRAPH_GATES=refuse`) refuses. `start --if-open ID` (new in 1.25.0) starts a task only while it is `open`, checked inside the write, and leaves a done or started task as it is; a plain `start` would set `in_progress` on a done task. After bulk changes, offer to show the graph.

To record what happened on a task, run `result add ID --status S --body TEXT`. It appends to the task's result log and changes nothing else. `edit --notes` replaces the task's spec. See [the CLI reference](./references/cli.md).

## Share a plan through GitHub Issues

A `.taskgraph.toml` that maps a project to a repository stores that project in GitHub Issues, so several people and machines share it; without the file, nothing changes. Commands, flags and output stay the same. Reads come from a local cache that refreshes every 30 seconds, so a change made elsewhere can take that long to show. Run `sync` to force it, or pass `--fresh` to a read command. `start` asks GitHub and refuses a task that another claimant holds (`error: #N is claimed by ...`); do not work on a task whose `start` failed. See [the GitHub backend](./references/cli.md#the-github-backend) for the file, the limits and the claim flow.

```mermaid
flowchart LR
  A["tg start N"] --> B{"someone else holds N?"}
  B -->|no| C["claim: label in-progress, exit 0"]
  B -->|yes| D["exit 1: claimed by ..."]
```

## Read and present project status

- Run `ready` to find work that can start now. Run `agenda` to find items that need attention, including open tasks that feed no milestone. A milestone or summary is done when its dependencies or children are done; `tg` then stores it as done (and closes its GitHub issue) by itself. Run `settle` after a change made outside `tg`. Upgrading to 1.23.0: the first write settles every milestone and summary that is already derived done, in all projects (on GitHub each gets an issue close and a comment); run `settle --dry-run` first. Run `path ID` to inspect upstream work and schedule outlook.
- Run `report --md` to create a written steering report. Add what the status means, what is being done, and what the reader needs to decide.
- Run `graph` to create a local interactive view (`graph --live --out -` writes the page that the Taskgraph app serves). Run `serve` for a live app with Plan, Live and Decisions views. `serve` blocks, so run it in the background and give the user its URL. The Live and Decisions views need a session provider and a decision handler that another tool registers (see [the serve API](./references/serve-api.md)); without them, Live says so and Decisions is read-only.
- To show a view without screenshots, run `export --svg OUT.svg [--view graph|lanes|timeline] [--goal ID] [--width PX] [--state LINK]`. It writes the view as an SVG with text kept as text, and needs Playwright or Chrome, Chromium or Edge. The Load view has no SVG.

Use `--json` (or `--brief`) whenever parsing command output. A program that reads Taskgraph, such as the Taskgraph app, uses `version`, `projects`, `graph-data` and `decisions` with `--stale-ok`; their JSON, the change token and exit code 3 (a project that `TASKGRAPH_CONFIG` does not list) are in [the JSON contract](./references/cli.md#the-json-contract) (new in 1.26.0). Taskgraph uses SQLite at `$TASKGRAPH_DB`, defaulting to `~/.taskgraph/tasks.db`. See [the complete CLI reference](./references/cli.md) for command syntax; [steering and capacity](./references/steering.md) for reports, baselines, history, and workload; [the graph guide](./references/graph.md) for views, filters, links, accessibility, export, and printing; and [the serve API](./references/serve-api.md) for the app, the provider protocol, the decision card fields, and the HTTP API.
