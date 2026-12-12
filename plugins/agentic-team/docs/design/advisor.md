# Spec: advisor for agentic-team 0.44.0

Status: accepted by the owner, 2026-12-12 ("go, merge when CI passes; make the feature optional"). Base: 0.43.0. One branch, one PR.

## 1. Goal

A stronger model gives a second opinion **before** a session commits to an approach at a few named decision points. The verifier judges output after the work; `dependency-check` checks before a launch; nothing today reviews a plan, a re-plan or a stuck task before more work is spent on it.

The feature is optional and off by default. Two backends, because the built-in advisor tool is not available everywhere (it needs the Anthropic API, Claude Platform on AWS or Claude Models on Google Cloud; not Bedrock, Agent Platform, Foundry, or a gateway that does not forward the tool, such as a CCR profile for DeepSeek or Kimi).

## 2. Config

```toml
[advisor]
mode = "off"        # "off" | "builtin" | "agent"
model = "opus"      # an alias (opus, fable, sonnet) or a full model id
```

| Key | Type | Default | Meaning |
|---|---|---|---|
| `mode` | one of `off`, `builtin`, `agent` | `"off"` | `off`: no advisor, nothing below applies. `builtin`: worker and verifier sessions start with `--advisor <model>` and consult the built-in advisor tool. `agent`: the Manager starts the `agentic-team:advisor` subagent with `model` and an index brief. |
| `model` | string | `"opus"` | The advisor model. `fable` is allowed; the owner names it. |

`config.py check` refuses an unknown mode and an empty model. With `builtin`, it notes that the advisor must rank at or above each tier's model, or Claude Code starts the session without it (a background session never fails for this).

## 3. Decision points

The advisor is consulted at these points only, at most once per point per attempt, unless the first verdict is `stop`:

| # | Point | Who asks | builtin | agent |
|---|---|---|---|---|
| 1 | A second failed fix round on a task: `record` prints `premise-hint` | The worker of the fix round | The brief tells the worker to consult the advisor before its first change | The Manager runs the advisor before `launch`/`revise`, and the verdict goes into the brief |
| 2 | A re-plan: a custom answer, or a dead end that survives a re-plan | The Manager | The Manager consults its own advisor tool when its session has one, else the agent | The Manager runs the advisor before `decide --replanned` |
| 3 | Crossing a one-way door (`principles:one-way-door`) | The worker, and the Manager at plan time | The brief of a `risk=high` task tells the worker to consult the advisor on the plan, rehearsal and rollback before the irreversible step | The Manager runs the advisor at plan time; the worker asks the Manager (the existing ask) before the irreversible step |
| 4 | Retro proposals, before the decision cards go to the operator | The Manager | as 2 | The Manager runs the advisor on the batch |

The Manager's own session is not started by `run`, so `builtin` applies to it only when the operator started it with an advisor (`advisorModel` or `--advisor`). Otherwise the Manager uses the agent at points 2 and 4.

```mermaid
flowchart LR
  P[decision point] --> M{advisor.mode}
  M -- off --> N[no advisor]
  M -- builtin --> B[session consults its advisor tool<br/>full transcript]
  M -- agent --> I[run.py advisor-brief: index brief] --> A[agentic-team:advisor<br/>model = advisor.model] --> R[run.py advise: verdict row]
  B --> L[report line: advisor: verdict]
  R --> L
```

## 4. Context contract (agent mode)

The advisor sees only what it is given, and a summary written by the session that is stuck carries its blind spots. So the brief is an **index into the full record**, not a summary. `run.py advisor-brief <task> --point <1-4> [--question-file <f>]` prints:

1. **QUESTION**: the decision and the options, one line each (from `--question-file`, else from the point: the premise for 1, the custom answer for 2, the door for 3, the class rows for 4).
2. **RECORD**, as paths and commands, never contents:
   - `tg show <task>` and `tg result ls <task>`: notes, every attempt's report, verifier reports and findings, decisions and answers;
   - each worker and verifier session's transcript path (the JSONL that `run session` tails), with the tail command;
   - each attempt's head commit, the base commit, and `git diff <base> <head>`;
   - the spec or design doc the task cites (its notes or workflow instance), `.agentic-team/standing-orders.md`, `.claude/agentic-team/lessons.md` rows of the task's classes.
3. **EVIDENCE**: the raw failing lines the record holds (blocking findings, red test lines, failed check output, CI run links), quoted as recorded.
4. **CALLER'S LEANING**, last and marked as such; left out at point 2 and 4, where the choice is contested.

The advisor reads what it needs, read only. A transcript is never cut in the brief: the brief gives its path.

## 5. The agent

`agents/advisor.md`: tools Read, Grep, Glob and Bash (read-only commands: `git log/show/diff`, `tg show/result ls`, `run session`, `cat`/`tail`). It writes nothing. It returns:

```
Verdict: proceed | change: <what to do instead> | stop: <why>
Deciding fact: <the one fact the verdict rests on, with path:line, a commit, or a result row>
Evidence: <what it read>
```

The Manager starts it with the Agent tool and `model` = `advisor.model`, then files the answer with `run.py advise <task> --point <n> --file <answer>`, which checks the three fields and records a result row (author `advisor`). The caller that does not follow a `change` or `stop` verdict says why in one line (a report's `Deviations:`, or the decision row).

## 6. Builtin mode

- `session_args` adds `--advisor <model>` to worker and verifier sessions.
- The brief gets an `ADVISOR` line at points 1 and 3: "Consult the advisor (the advisor tool) before your first change / before the irreversible step; report `advisor: <verdict in one line>` under `Ran:`."
- No `advise` row: the advice lives in the session transcript; the `Ran:` line is the record.

## 7. Tests

- Config: the defaults, an unknown mode refused, `model` passed through.
- `mode = "off"`: no `--advisor` flag, no ADVISOR line, `advisor-brief` and `advise` refuse with the fix.
- `builtin`: `--advisor <model>` on worker and verifier launch; the ADVISOR line at points 1 (premise round) and 3 (`risk=high`), absent elsewhere.
- `agent`: `advisor-brief` for a sample task with two attempts, a verifier report, a decision and a design doc lists every source in section 4 (each attempt's head, the base, each session's transcript path, the spec path, standing orders, lessons rows) and quotes the blocking findings; the leaning is last and absent at points 2 and 4; `advise` records a row and refuses an answer missing a field.

## 8. Version

agentic-team 0.44.0; `principles` unchanged. Upgrading: nothing to migrate; the advisor stays off until `[advisor] mode` is set.
