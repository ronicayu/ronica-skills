# Operations

Running the plugin day to day: the compaction hook, restarting the Manager, report checks, worker hooks, notifications, cost and model changes, the lessons retro, the run directory and the permission rules that workers need.

## The compaction hook

After a context compaction, the Manager would have only a summary. The plugin
ships a `SessionStart` hook with the matcher `compact` (`hooks/hooks.json`,
`scripts/recompact`, `scripts/recompact.py`) that sends the Manager back to its
role and its state, in the Manager session only. `run.py` writes the Manager's session id
(`$CLAUDE_CODE_SESSION_ID`) to `.agentic-team/manager-session` in `record --manager` and `prime` (the Manager's pickup steps) and `notify-to` (with a name or `--clear`), and in a plain `record` only when the file does not exist yet, so a `record` in another Claude session never takes the
Manager's place. The hook finds
the project from the session's working directory (the nearest directory upward
with `.agentic-team.toml`) and prints nothing unless the session id equals that
file's. In the Manager session it adds to the context a short fixed text: read
`agents/manager.md` in full, run `run.py prime` now, then act on `record` and
start `wait` again. The state and the orders come from `prime`, so they have one
source and the hook output stays small. Workers and other sessions get
nothing. On any error (no run directory, an unreadable file, bad input) the
hook exits 0 with no output; it never blocks a session
start. If you wrote a user-level hook for this, delete it after the upgrade.

## Restarting the Manager

The operator decides when a Manager session restarts: a context that has grown
too large, a crash, or a handover to another account. Open a new session in the
project and run the Manager skill. Its pickup steps run `run.py prime` and then
`run.py record --manager`; run them in the Manager session only. `prime` writes
the session id to `.agentic-team/manager-session`, as `record --manager` does,
and prints `replaced Manager session <old>` when it replaced a different id.
That file and the Manager's own session are all it changes: it files no row,
writes no Taskgraph meta, deletes nothing, takes no lock, fetches from no remote
and calls no code host. It then prints,
state first and in under 20,000 characters: the session id; each task in flight
as `record` would print it (the same events and `next:` steps, from the same
code with every write held back; a step that would act, or that needs the code
host, shows as `record acts here` with `next: run.py record`; a task for which
`record` still has something to write says `not recorded yet`, and one that
cannot be read says why, without hiding the others); the open
decisions and asks; in `pr` mode the head and length of the pull-request queue;
the time of the previous `record` (which is why `prime` goes first); and
`standing-orders.md` and `manager-orders.md`, each cut at 6,000 characters with
its path when longer. The state is cut to fit, never the orders. It reads
Taskgraph, local files, git and `claude agents`. When Taskgraph cannot be read,
it prints `state unavailable: <error>`, the session line and both orders files,
and exits 0. A handover between accounts is the same procedure on the other
account, with the project checkout and `.agentic-team/` in place.

`prime` restores only what is written down. An instruction from the operator
that must outlast a conversation goes into `manager-orders.md` in the same turn,
and the reason for a plan change goes into the task's notes.

## Report checks

**`Proof:`.** A worker report has a `Proof:` field of 1 to 3 artifacts that a reviewer opens first, one per line as `<kind>: <path or URL>: <what it shows>` (kinds `test`, `shot`, `video`, `cli`, `before-after`, `doc`, `url`). The brief passes `--proof` and `--proof-dir <run dir>/proof/task-<id>-<attempt>` for a `code` task, so `check-report` refuses a `PASS` with no valid `Proof:` line; a `design-doc` or `schema` task gets `--proof-dir` alone (the field is optional, and is checked for its format when present), and a rebase round gets neither. A `test:` line names its red run at base and its green run at head; a relative worktree path must exist (as for `Evidence:`, a token that is not a plain path, such as a pytest node id `tests/a.py::test_x` or a path with a space, is not looked up); a file that the worker makes goes in the proof folder, written as an absolute path under it (any other absolute path is refused); a URL is `https://`. `launch` creates the folder in the main checkout's run state, so it survives the worktree's removal at `close`; the worktree cleanup after the merge and `abandon` remove it (not with `merge.remove_worktrees = false`, and not while a session of the task runs). A task whose worker brief predates 0.38.0 did not require `Proof:`: its verifier brief says that a missing one is not a finding, and `check-report` without `--proof-dir` does not judge an absolute path. The verifier opens the proof first (step 0 of `verify-code`); weak proof is a `blocking[evidence]:` finding, which the retro reads as the class `finding:evidence`. The verdict comment shows `Proof:` first, and `run.py session --json` and the Taskgraph app carry it.

`[report] checks` lets a project put its own quality gate before the verifier. The worker brief's `check-report`
command gains one `--check=<command>` for each command of `checks` and then of `checks_by_kind` for the task's verify
kind, and `--check-timeout <seconds>`. When the report is a worker `PASS` and has no other problem, `check-report` runs
each command through the shell in the task worktree, one after the other. A command that exits non-zero, or runs longer
than `check_timeout_seconds`, refuses the `PASS`: the problem names the command and, for an exit code, the last 20
lines of its output; the later commands do not run. `ISSUES` and `BLOCKED` reports, verifier reports, and a rebase
round (which gets no checks, as it gets no `--require-ran`) are not checked.

Each command writes its output to a temporary file, not a pipe, so a child that keeps the output open cannot hold
`check-report` after a timeout. On a timeout, SIGTERM or SIGINT, `check-report` kills the command's process group and
every process below it, also one that ran `setsid`. The worker brief tells the worker to run `check-report` with a
Bash timeout of at least the sum of the check timeouts plus 60 seconds, or in the background with Monitor (Bash allows
600 seconds in the foreground at most).

The checks judge committed code. `check-report` refuses a `PASS` when `git status --porcelain` lists changes before the
checks run (commit first), and when it lists changes after a check ran (the check left files behind; the problem names
them). A path that git ignores does not count.

How the gap of a worker that leaves out the flags is closed: `record` runs the same checks itself. When a worker `PASS`
row arrives (filed by the worker or salvaged) and `[report] checks` apply to the task's verify kind, `record` runs them in
the task worktree, at the `Head:` of the report, under the same clean-tree rule. A failure files an `ISSUES` row by the
Manager in place of the `PASS`: the worker's report with its `Status:` replaced and an `Issues: blocking:` line that
names the command and the end of its output. This is the path that `record` already uses for a report it recovers
(`salvage` files the row, and the task follows the ISSUES rows: a fix round or a revision), so the next step is the
usual `fix round:` hint, and `verify` never sees the PASS. Each PASS row is checked once (its id is kept in
`inbox/<id>-<attempt>.checked` of the run directory). `record` skips the checks, with a `checks-skipped` line, when the
worktree is gone or is not at the reported `Head`, and waits while a worker session is still busy in it.

```toml
[report]
checks = ["make lint"]
[report.checks_by_kind]
design-doc = ["python docs/models/check_refs.py"]   # a stale `file:line` reference fails before a verifier reads it
```

A check that a retro added is warn-only for `[lessons] warn_days` days: the brief passes it as `--warn-check "<command>" --warn-class <class>` instead of `--check` (see [Lessons retro](#lessons-retro)). `check-report` runs it after the `--check` commands; a failure never refuses the `PASS`, but the report needs the follow-up line that the problem prints, `lesson-warn: <class>: <command>: <first failing line>`. `record` runs the warn-only commands too when a worker left out the flags: a failure prints a `lesson-warn` line and files no `ISSUES`.

## Self-review before PASS

The worker brief adds a step to its VERIFY section by verify kind, and `agents/worker.md` repeats it. For `design-doc`,
the worker starts a read-only Sonnet subagent (the Agent tool, not a fork) that checks the document for internal
contradictions, non-deterministic wording and every statement about the current code (`git grep`, or the cited lines),
pastes its findings under `Ran:` as `self-check:` lines and fixes the false ones. For `code`, the worker runs guard
mutations (it breaks the code under test on purpose: it mutates the file in place, runs the covering tests and confirms
that they fail, restores the file with `git checkout -- <file>` and confirms that `git status` is clean) and pastes each
red run as a `mutation:` line. A mutation in a copy of one file tests nothing, because the tests import from the worktree. `schema` and a rebase round have no step. The verify method for each kind says that the verifier treats
these lines as the worker's claim. To make a step required, list its prefix in `require_ran`.

## Worker hooks

With `hooks.enabled = true`, `run.py launch` (and `round`) start each worker with `--settings` that carry three more
hooks. They belong to that one session: run.py writes them into the `--settings` of the start, there is no plugin-level
`hooks/hooks.json` for them, and no other session on the machine sees them. Their scripts are in
[scripts/hooks/](../scripts/hooks/) (Python 3, standard library only, about 20 ms a call for the `pre` hook), and each reads its settings from
`.agentic-team/hooks/task-<id>-<attempt>.json`, which run.py writes at the start. A hook that fails for any reason exits 0
and changes nothing.

| Hook | What it does |
|------|--------------|
| `PreToolUse` on `Bash` (`layered`) | Rewrites a command that is one of `commands` so that the command's own output and exit code reach a reducer. Output under `passthrough_chars` is left as it is. At exit 0 only the result lines stay (`60 passed in 1.20s`). At a failure the output keeps, in this order of priority: every distinct `FAILED` line (test id, up to 200; more are cut to the first and last 100); the assert, error, compiler (`error TS`), `make ***`, linker, crash (`Segmentation fault`, `Killed`, `Aborted`) and timeout lines (at most 60), with the first line with `Error:`, `Traceback`, `Caused by` or `E ` always kept; the detail blocks of the first 8 failures (below); then `file:line` references up to 90 lines in all; then the last 15 lines. All are copied from the full output; when lines are left out the text says how many. Only identical lines merge, into one line with its count, `(×45)`. A line that names a test or a place (`::`, `test_*`, `*.test.ts`, `file:line`, `(line,col)`, `›`) never merges with a different one, so 60 failing tests that differ only by digits show as 60 lines. Only when more than 60 error lines are left, lines that differ in digits and name no test or place also merge, shown as `(×N similar)`. The detail blocks are, for each failure: the vitest `- Expected` / `+ Received` diff (at most 30 lines) and the source frame after it; the Playwright `Locator:` and `Timeout:` lines, the call log (at most 15 lines), the source frame (`> 30 \|`, at most 12 lines) and the attachment lines. They are kept for the first 8 failures and at most 200 lines in all; the text says how many failures were cut. The same rules run at exit 0 when a `FAILED` or error line matches, and always for log commands, which exit 0 whatever the log says. A log command is `gh run view`, `docker logs`, `docker compose logs`, `docker-compose logs`, `podman logs`, `kubectl logs` and `journalctl`, with options anywhere (`docker logs --tail 3000 name`, `kubectl -n ns logs pod`). For them `ERROR:`, `FATAL:`, `PANIC:` (postgres writes `ERROR:  ` with two spaces), `LOG:  ... error` and logfmt or JSON `level=error` lines are error lines too, a time, process number and job column in front of a line are ignored when lines are compared, the `DETAIL`, `HINT`, `CONTEXT` and `STATEMENT` lines after an error are kept, and a log with no error line shows its last 30 lines. The default `commands` wrap `gh run view --log`, `gh run view --log-failed` and `docker logs`; add `docker compose logs`, `kubectl logs` or `journalctl` to `commands` to wrap those (options before `logs` are fine: `kubectl -n ns logs pod`, `docker compose -f a.yml logs svc`). `gh run view --log-failed` is a default as well. The reduced text is kept below 20,000 characters: when it would be longer, the detail blocks go first, then the failure and error lines beyond the first ones, then the width of a line, and the first line says what was cut. A group of similar lines shows its first line and each distinct variant up to 3 (a port, an error number), with counts. A log that exits with an error and has no error line shows its last 30 lines too. A time, a second time (`docker logs -t`), a zone (`UTC`, `CST`, `+0800`) and a process number in front of a log line are ignored when lines are compared. A name that contains `watch` (`docker logs watchtower`) does not stop the wrapping, and `--follow=false` is not following. A line is read up to 2,000 characters. A reduction of a 560 KB log takes about 0.15 seconds; the reducer stops after 5 seconds. When it does not reduce (it timed out, it failed, or no rule matched and `summarize_fallback` is off or the output is not above `large_chars`), it prints one line that says why, such as `the reducer timed out after 5 s`, `the reducer ran and failed (exit N)`, `the reducer did not run` or `no reduction rule matched this output`, and then the full output; the saved file stays whatever the reason. The command's exit code is kept, so the session still sees the failure. The full output is in `.agentic-team-scratch/hook-output/<tool call>.txt` of the worker's worktree; files older than three days go. A saved output over 20 MB is cut to its first and last 10 MB, with a marker. Before the command runs, one line says where the output is saved when it is reduced, so a timeout still shows the path (a short output is passed through and its file removed; an output above `passthrough_chars` is never removed). |
| `PreCompact` (`compact_pins`) | Its output becomes part of the compaction instructions: the summary keeps the task id and attempt, GOAL, SCOPE, ACCEPTANCE, VERIFY, the open `finding` steers (`F1`..`Fn`), the Head and the uncommitted changes, word for word, in a section PINNED FACTS. The facts come from the attempt's brief file, the task's mailbox rows and `git` in the worktree. At most 9,000 characters (Claude Code caps this output at 10,000); the longest section is cut first, and a cut says so. |
| `SessionStart`, matcher `compact` (`compact_pins`) | After a compaction, it gives the same facts back as `additionalContext`, with the same limit. |

What the layered hook wraps. It looks through `cd <dir> &&`, `;` and newline, leading `NAME=value`, `export`, `env`, `time`
and `scripts/with-slot.sh`, and tests the rest against `commands`. It wraps only when every earlier part is a `cd` or an
assignment. When it is not sure it does not wrap: a pipe (`pytest | tail`), `||`, a later command (`pytest && make lint`), a
background `&`, a redirect other than `2>&1` and `2>/dev/null`, a substitution, a group or subshell, a comment, a
here-document, a trailing backslash, an unclosed quote, `run_in_background`, and a command that never ends or waits for a person (`--watch`, `vitest -w`, `--follow`, `docker logs -f`, `--ui`, `--debug`, `show-report`, any word with `watch` in it such as `vitest watch` or `make test-watch`, `pytest -f`, `--looponfail`, `--pdb`, `--trace`). Read, Edit, Grep and every other tool are never
touched. The wrapped command runs in the session's own shell, inside braces, so `cd`, the environment and shell functions
behave as before; stdout and stderr are merged, as the session shows them. If the reducer itself fails, the wrapper prints one
line that says so, then the full output.

Lint and type checks are not in the default `commands`: `make lint`, `ruff`, `eslint`, `tsc`, `pnpm typecheck` and `pnpm lint`. A project may add them (`commands = [..., "ruff", "eslint", "tsc", "pnpm typecheck"]`), knowing what the reducer does with them. `tsc` lines (`src/a.ts(1,14): error TS2322: ...`) are error lines; they never merge, and at most 60 are kept (the first 30 and the last 30), the rest counted. `ruff` lines (`apps/x.py:2:12: F821 ...`) are `file:line` references: the first 90 lines in all are kept, the rest counted. `eslint` in its default stylish format keeps the `N:N  error` rows (never merged, at most 60) under their file name and the `✖ N problems` line; its `warning` rows are not kept. Other formats (`--format unix` is a `file:line` list) follow the ruff rule. Whatever is not kept is in the saved file, so a worker that needs every finding opens it. Output under `passthrough_chars` is passed through whole anyway.

A verifier gets no worker hooks. It judges raw evidence, its session is short, and it runs the tests itself, so a reduced
output would be a different thing from the one it reports. A resume (`answer`, `steer`, a revision) uses the full session id
(`sessionId`), which wakes the session with the settings it was started with, hooks included; the saved options are replayed
only for a full id, and a short id makes a copy. When the job is gone and `run.py` resumes the conversation with the launch
flags, it passes the hooks again and always writes the config file again.

Risks. `config.py check` reports a problem when `[hooks] enabled` is set and `sessions.permission_mode` is not `auto` or `bypassPermissions`: an allow rule such as `Bash(pytest:*)` does not match the rewritten command. The layered hook rewrites the command the session runs, so the command shown in the transcript is the wrapper. It
was tested in `auto` permission mode only; another mode may ask for permission on the rewritten command. A command that reads
standard input, or that is interactive, is not a case it handles. The Haiku fallback can miss lines; it is off by default.
Extraction rules are patterns for pytest, vitest, Playwright and common error lines; a tool with another format falls
through to the unchanged output. In a measured spike, reduced output cut the cost of a failing test task by about 40% and
kept every answer right; ordinary reads and passing output of other commands gain little.

To turn it on, put this in `.agentic-team.toml` or `.agentic-team.local.toml`:

```toml
[hooks]
enabled = true
```

It applies to the workers started after the change; a running worker keeps its saved settings.

## Notifications

The operator hears from the Manager on events, not on a schedule. `run.py` never sends a message: it queues a notice in `.agentic-team/notify-queue.jsonl`, and the Manager sends the queue through `[notifications] skill` in one message after each drain (run playbook, "Notify").

| Event | Queued when |
|-------|-------------|
| `decision` | `run.py add --type decision --meta decider=operator` creates a decision (its fields are required, see [Decisions](#decisions-and-the-session-view)). The notice carries the label of the default option and the deadline, and the link to the card when `[view] page_url` is set. |
| `abandon` | `run.py abandon` drops a task (the `abandoned` line). |
| `push-failed` | A push of a task branch did not reach the remote (the `push-failed` line). |
| `pr-closed` | A request was closed without a merge (the `pr-closed` line, from `record` or a round). |
| `all-done` | The Manager adds it with `notify-queue --add all-done "<line>"` when all work is complete. |
| `blocked` | The Manager adds it with `notify-queue --add blocked "<line>"` when it is blocked. The same line notifies once; a new reason notifies again. |
| `workflow-cancelled` | Not in the default list. `run.py stage <instance> cancel` ended an instance; the notice names the tasks that wait for it and never start. |
| `workflow-pick` | Not in the default list. `run.py add --pick` or a hard rule chose an unsure workflow or changed the work (the `workflow-picked` and `workflow-rule` lines); the notice is for information, the owner is never asked. |

A notice always carries the operator-facing text of its event as its `next:` (what the operator can do), never the Manager's command hint that the same event prints in the `run.py` output. The queue is guarded by a lock (`notify-queue.lock`): `--clear` clears exactly the notices it prints.

`[notifications] events` lists the events that notify; a notice for an event that is not listed is never queued. Each notice has a key (event, task, attempt and text): one that is queued or was cleared as sent is not queued again, so a `pr-closed` line that every `record` repeats notifies once, and a new failure (a new head, a new reason) notifies again. `all-done` and `blocked` dedup only against the queue, since the same words can be true again later.

With `digest = "daily"`, `run.py notify-queue --digest` prints one digest a day (the first call of each day in the project time zone): what merged or finished since the last digest that was sent (the last day on the first run), what is in flight, the decisions waiting, and, when there are any, the workflow picks that were unsure or changed by a rule. The Manager adds it to the same message, then runs `notify-queue --digest --sent`; the digest counts as made only then, so a digest that was printed and never sent is printed again. With events and the daily digest on, a periodic brief is not needed; a project's own cron is the project's choice.

## Decisions and the session view

The Taskgraph app (`apps/taskgraph-app/` in this repository, installed with its `install.sh`) can show what each session does (Live) and the decisions that wait for the owner (Decisions), and let the owner answer them. Taskgraph knows nothing about Claude: it calls two commands that agentic-team registers.

**Registration.** On every command whose run directory exists (not in a dry run), `run.py` writes `~/.taskgraph/providers/<project>.json` (`$TASKGRAPH_PROVIDERS` names another folder; mode 0600, written to a temporary file and renamed) when the file is missing or its paths differ from the running script. It holds `version`, `project`, `cwd`, `sessions` (`[<scripts/run>, "session", "--json"]`), `decide` (`[<scripts/run>, "decide"]`), `taskgraph_config` (only when `tg` finds a `.taskgraph.toml` from the project root: its absolute path, so the app reads a GitHub project from its cache), `written_by` and `written_at`. A plugin upgrade rewrites the paths at the next call, so a stale path never stays. A failed write is silent.

**`run.py session --json`** reads one JSON request on stdin, `{"version": 1, "tasks": [412], "tail": 40, "max_chars": 600}`, and prints one JSON reply: for each task its sessions (workers and verifiers, every attempt, from the `sessions` meta and the rows tied by folder), each with `status`, `waiting_for`, `model`, `started_at`, `last_write`, `transcript` (`local`, `none` when no file is on this machine, `unreadable`) and `tail`; a worker session also has `proof` when its newest report has a `Proof:` field (`row`, `status`, and at most 3 `items` of `kind`, `text`, `ref`; redacted; `text` cut to `max_chars`, and a `ref` longer than that is dropped, never cut); a `waiting_answer` session also has `ask` (the open ask row) and `decision` (the decision that names it, or null). The reply also has `manager`: `online` (the inbox socket accepts a connection), `workers` (the listed sessions that have not ended) and `last_drain` (null). It writes nothing, calls `claude agents` once, and leaves out the Manager's own session (its transcript is the owner's chat). The status is the first rule that matches:

| Status | Rule |
|---|---|
| `ended` | the row finished, or `claude agents` no longer lists the entry; a session that `record` stopped as stuck shows the BLOCKED row's reason in `waiting_for` |
| `ghost` | a live row with no status and no process (checked before the live rules) |
| `waiting_prompt` | live, `waitingFor` set (`waiting_for` is that text) |
| `waiting_answer` | live, and the attempt has an ask row with no answer (`ask` names it and the decision made for it) |
| `stuck` | live, state `blocked`, no `waitingFor`, and the turn is not over |
| `busy` | live and `busy` |
| `quiet` | live, not busy, no transcript write and no start for 30 minutes |
| `idle` | live, otherwise |

The tail is read from the end of `~/.claude/projects/<folder>/<session>.jsonl` in 64 KiB blocks, at most 2 MiB, never the whole file. It keeps `assistant`, `user` and `system` records, skips sidechain records and `thinking` blocks (counted in `skipped`), shows each tool call as one line (`Bash` its first command line, `Read`, `Edit` and `Write` the path, `Grep` and `Glob` the pattern, `Agent` the description), and cuts a tool result to `max_chars` (`cut` counts the rest). A record longer than the 2 MiB budget shows as `(a record of at least N MB left out)`. Everything is redacted before it leaves, after the whole line is read and before it is cut: tokens and vendor keys (`sk-ant-`, `sk-`, `ghp_`, `gho_`, `ghs_`, `github_pat_`, `xox?-`, `xapp-`, `sk_live_`, `sk_test_`, `rk_live_`, `AIza`, `npm_`, `glpat-`, `AKIA`, JWT, `Bearer`), `Authorization: Basic` and `Authorization: token` headers, the password in a URL (`scheme://user:password@host`), private keys (PEM and PGP blocks), the value of `key = value` where the key holds `api key`, `token`, `secret`, `password` or `credential` (also a value whose quote is not closed), a `.netrc` `password`, the value of `mysql -p<secret>`, the content of a `Read` and the result of a `Bash` command that names `.env`, `.env.*`, `.envrc`, `.netrc`, `*.pem`, `*.key` or `id_rsa*`, each value of 8 or more characters in the `.env*` files of the project root, its subfolders (four levels, not `node_modules`, `.git` or virtual environments) and its task worktrees, and each regular expression of `[view] redact`. The reader keeps no cache between calls: Taskgraph caches a reply for 3 seconds.

**`run.py decide <id>`** is the one path for an answer, whoever gives it: the page (through the registered `decide` command), the Manager on the owner's word (`--via manager`), a person at a terminal (`--via cli`), and the deadline default (`record`). The steps run in this order, and the row comes first, so a delivered answer is always recorded:

1. take `locks/decision-<id>.lock` (an approval decision takes `locks/workflow.lock` first), waiting at most 30 seconds;
2. read the decision again, not from the cache;
3. refuse (exit 2) when it is not an operator decision, the choice is not an option key, the custom text breaks a rule, or, with `--via page`, `--by` is not a login that `~/.taskgraph/serve.toml` lists under `[deciders] operator`;
4. read the rows of kind `decision`: the lowest row id of status `DECIDED` or `DEFAULTED` wins (exit 3, or 5 when the winner is the default); with no row and the decision done, exit 4;
5. add the row (`--kind decision --status DECIDED --by operator`, a body of `Choice:`, `Label:`, `Via:`, `At:` and the text in an indented `Note:` or `Custom:` block);
6. write meta `decided_choice`, `decided_by`, `decided_at`, `decided_row`, the notes, then `tg done` (an approval closes through its own path); a custom answer writes `needs_replan` and runs `tg start --if-open`, which starts the node only while it is `open`, so a decision that a bare `tg done` closed meanwhile (it takes no decision lock) stays done;
7. release the locks;
8. ring the Manager: one line to `manager.addr`, `agentic-team: decision #<id> has answer #<row>. Run: <run> record`. `delivery` is `socket`, `queued` (no address is recorded), `failed` (the post failed; the row stands), or `none` (`--via manager` and the default ring nothing); then meta `decided_delivery` records that word for the page's History (not for `--override`);
9. print the result: with `--json` the object `{"state", "needs_replan", "delivery", "row", "winner", "message"}`; exit 0 `recorded`, 2 `refused`, 3 `already_decided`, 4 `closed`, 5 `defaulted`.

`--by` serves the authorization check only: no login is written to a row, to meta or to notes. A step 6 that fails or dies after step 5 leaves the row (exit 0, or 1 when the process died); the next `record` or `decide` takes the lock, reads again and finishes the step of the newest row (`decision-repaired`): an option or default winner gets its meta, notes and `tg done`; a custom winner gets `needs_replan` and `tg start --if-open`, never `tg done` (it stays open until it is re-planned); a `REPLANNED` row gets `needs_replan` removed and `tg done`. `--replanned` is accepted only while `needs_replan` holds, the winner is a custom row and no `REPLANNED` row exists; after an override of an option or default winner the Manager re-plans by editing tasks. A `--replanned` call that was cut short is completed by `record`, or by the same call again. `run.py answer --decision` pastes the winning row, not the meta, so it works between step 5 and step 6; for a custom answer it waits for the `REPLANNED` row.

Options of `decide`: `--choice <key> [--note-file F]` for an option; `--custom-file F` for the owner's own answer (1 to 4,000 characters; a NUL byte is refused, other control characters are removed; every line is indented in the row, so no line can start a field); `--override` after another answer won (an `OVERRIDE` row; nothing else changes); `--replanned --note-file <plan>`, accepted only when `$CLAUDE_CODE_SESSION_ID` is the session in the run directory's `manager-session` file; `--default`, which `record` uses. A custom answer does not close the decision: it moves to `needs re-plan` (`tg start`, meta `needs_replan`), its tasks stay blocked, and only the Manager's `--replanned` row (status `REPLANNED`) writes the plan into the notes and runs `tg done`.

**`run.py add --type decision --meta decider=operator`** requires the fields of the card: 2 to 6 `--option KEY=LABEL` (optional `--detail KEY=TEXT`), `--recommend <key>`, `--default <key or hold>`, `--long-term "<key>, because <reason>"` and `--due-at <ISO time>` (a time with no zone is read in `[sessions] timezone`; `hold` needs no deadline), and a description the owner reads under the title of the card: `--context-file <file>` (a Markdown subset) or `--notes "<text>"`; without either `add` refuses. They are stored as meta `options`, `recommended`, `default`, `long_term`, `due_at`, `decide_by` (its date) and `context` (the notes are the description when there is no context). A workflow approval decision is not an operator decision of this kind and is not checked.

**What `record` prints.** Once for each answer that it did not print before (meta `decided_seen`): `decided #<id>: <choice> "<label>" (operator via page)`, or `(default)`; a custom answer prints `decided #<id>: custom (operator via page) — needs re-plan` with its text indented below. While a decision waits for its re-plan, every drain prints `decision #<id>: needs re-plan since <time>; blocks #<ids>`. Also `decision-override`, `decision-replanned`, `decision-repaired`, `decision-defaulted` and `decision-closed-unanswered` (a decision with options that was closed with a bare `tg done`; decisions made before 0.35.0 have none and are not reported). `record` applies the deadline default of every open operator decision whose `default` is not `hold` (the `due_at`, else the end of the `decide_by` day or Taskgraph's own due date, in `[sessions] timezone`), through the same `decide` path; workflow approvals keep their own due time and `approval-due` line. `[view] page_url` adds the card's link (with `project=<project>` in its query) to the notice.

**Decisions made before 0.35.0** have no `options` and no `due_at`, only a free-text `default`. `record` applies a default only to a decision that has its card; for an older one it prints one `warn` line after its deadline has passed (meta `legacy_default_warned`) and leaves it to the Manager, who answers it as before with `tg edit --notes` and `tg done`. The page shows it read-only (`read_only: "legacy"`). An approval decision has one implicit option, `approve`, and takes no custom answer. A `record` that cannot apply a default (a lock timeout, a failing `tg`) prints a `warn` line for that decision and goes on with the others.

## Cost in status

When a session's `usage` is known (`record` writes it from the transcript, each message id once; see the [0.28.2 entry of the changelog](../CHANGELOG.md#0282)),
`run.py status` adds an `Est. cost` column to the Done and In flight tables, and `--json` adds the `Est. cost` key. A cell is
the sum over the task's sessions, each priced at its model's family in `MODEL_PRICES` (`scripts/run.py`): list prices from
platform.claude.com/docs/en/about-claude/pricing, fetched 2026-11-18, USD per million tokens, cache write at the 5-minute
price. The table is keyed by model family and version, so an older pinned model gets its own price, not the current
family price: `claude-opus-4-1` is $15/$75, `opus` is Opus 5.5. A bare alias (`opus[1m]`, `sonnet`) is the family's
current model. A session whose model id is not in the table adds nothing and puts a `+` after the amount. Without any
known usage the column does not appear. It is an estimate, with two gaps. Haiku 5.5 costs $0.50 / $2.50 per million
input / output tokens for a request whose prompt is over 100,000 tokens (the usual $0.10 / $0.50 below), and the
estimate uses the lower price, because a summed usage cannot tell which request was long. Subagent costs are not counted:
the self-check of a `design-doc` task, the Sonnet reads of a `judgement` task and any other subagent a session starts bill
under their own transcripts, which `record` does not read. The tokens of the advisor tool are not in it either. `run.py cost`
counts both.

## Cost per merged task

```
run.py cost                                  # the last 30 days, by tier
run.py cost --since 2026-12-01 --by model    # or role, verify_kind, cause; --json for one object
```

The report shows tokens, never money: a price list goes stale, and the three kinds of tokens have three prices. For each
group it gives:

| Column | Meaning |
|---|---|
| Merged, Measured | The tasks merged in the period, and those whose transcripts were read in full. A task that closed on something other than a commit (`close --ref artifact:...`) counts as merged. |
| Worker output | By `model` only: the output of the worker sessions, without the verifier's. |
| Output, Input + cache write, Cache read | Median / 90th percentile / mean for each measured task, worker and verifier together. A group with fewer than 10 of them has no percentile, and a `*`: it gives a direction only. |
| Attempts, Asks | The mean for each merged task. |
| First pass | The share of tasks with no revision and no attempt after a failure. A rebase round, an escalated stage and an attempt after `stop` are no failure. |
| Verifier share | The verifier sessions' part of the output tokens. |
| Wasted output | The output of the tasks that were abandoned or dropped, and how many. No other column holds them. |

By `cause`, a task is in the group of each cause its attempts had, with the tokens of those attempts only. An attempt
that counted no tokens is in no token figure. The cause is the one that the attempt started with, also when a revision
or an answer resumed it; `unknown` is an attempt that `launch` found no cause for (see `sessions` in the
[reference](reference.md#task-metadata)).

**Two models side by side.** By `model`, a row is one tier and one model, because a judgement task and a mechanical task
are not the same work. The first 5 code tasks on a new model go to a verifier (see [After a model
change](#after-a-model-change)), so their total output is higher and their first pass lower than before for that reason
alone: compare the worker output. It also rises when a verifier's findings send the work back, so read it with First
pass and Attempts. A model may count the same text as more or fewer tokens than another. A note under the
table says which of these limits apply to it.

**What is counted.** Each session of the task, with its subagents and the advisor tool's own model. A message counts
once, by its id: a streamed message has several records, a resumed session is a new file that repeats the old messages,
and a forked subagent repeats those of its parent. So the figures are higher than `tokens` and `usage`, which hold each
session's own transcript only. The call that compacts a long session is not counted: Claude Code writes no usage for it.

**When.** Once, at the merge, in the same write as `merged_at`; `abandon` and `drop` do the same with `abandoned`. The
result is [the `cost` meta](#the-cost-meta). A transcript that is missing, damaged or over 256 MiB, or a session that
still runs, makes its tokens `partial`. A partial figure is too low, so it stays out of the
table; the line above the table gives the number of these tasks and what was measured of them, as a lower bound. A
failure prints a `warn` and the merge goes on. A task merged before 0.54.0 is "not measured", not zero. Claude Code
deletes old transcripts (`cleanupPeriodDays`, 30 days by default), so the measurement cannot be made up later.

**The Manager's share.** The last two lines have the tokens of the Manager's and of the pr-manager's sessions in the
period, with their models, in all and divided by the tasks merged in it. Each message goes to the period it was written
in, because one session can run for weeks. The sessions are those that `record` noted in
`.agentic-team/manager-sessions` since 0.54.0, the current one, and every session in the repository root that was
started with `--agent agentic-team:manager` or `agentic-team:pr-manager`. A Manager that was started with the skill
before 0.54.0 and is no longer the current one is missing. This part reads the transcripts at each call.

### The `cost` meta

One object for each task that ended, for example:

```json
{
  "format": 1,
  "measured_at": "2026-12-22T18:04:11Z",
  "outcome": "merged",
  "tier": "implementation",
  "role": "backend",
  "verify_kind": "code",
  "worker_model": "claude-sonnet-5-5",
  "verifier_model": "claude-opus-5-5",
  "attempts": 2,
  "attempt_causes": {"2": "retry-issues"},
  "revisions": 1,
  "asks": 0,
  "tokens": {
    "worker": {"output": 35000, "input": 200, "cache_read": 10900000, "cache_write": 126000},
    "verifier": {"output": 44000, "input": 94000, "cache_read": 7300000, "cache_write": 121000},
    "by_model": {
      "claude-sonnet-5-5": {"output": 34000, "input": 180, "cache_read": 10700000, "cache_write": 120000},
      "claude-opus-5-5": {"output": 45000, "input": 94020, "cache_read": 7500000, "cache_write": 127000}
    },
    "by_cause": {
      "first": {"output": 60000, "input": 94100, "cache_read": 13100000, "cache_write": 180000},
      "retry-issues": {"output": 19000, "input": 100, "cache_read": 5100000, "cache_write": 67000}
    }
  }
}
```

| Field | Meaning | When it is missing |
|---|---|---|
| `format` | The version of this object, now 1. It goes up when a field changes its meaning or when what is counted changes; a new field alone does not raise it. `run.py cost` counts a task in another format as not measured. | Never |
| `measured_at` | When the transcripts were read (UTC): as `run.py` recorded the merge, the close, `abandon` or `drop`. | Never |
| `outcome` | `merged`, `abandoned` or `dropped`. A task that closed on something other than a commit is `merged`. | Never |
| `tier`, `role` | Those of the last launch. | The task had none. |
| `verify_kind` | The kind of evidence that its verdict needed, for example `code`. | Never |
| `worker_model`, `verifier_model` | The model that gave most of the answers in the sessions of that kind, over all attempts, without their subagents. | No transcript of that kind was read. |
| `attempts` | The number of the last attempt; the first is 1. | Never |
| `attempt_causes` | For each later attempt, by its number, why it was started: a `cause` of [`sessions`](reference.md#task-metadata), or `unknown`. | No session of a later attempt is on record. |
| `revisions` | How often the Manager sent work back without starting a new attempt, over all attempts. | Never |
| `asks` | The questions that the task's sessions asked. | Never |
| `tokens` | Token counts, subagents and the advisor tool included. | Not measured: no transcript was read. It does not mean zero. |
| `tokens.worker`, `tokens.verifier` | The sum over the sessions of each kind, all attempts together. | Zero: with no `partial`, the task had no such session. |
| `tokens.by_model` | The same tokens (worker plus verifier) a second time, split by the model that gave the answer: the sessions, their subagents and the advisor tool. `unknown`: the transcript is gone, and an earlier `record` had noted the sum with no model. It does not tell which session used a model: a verifier's and a subagent's tokens on one model are one sum. | Never |
| `tokens.by_cause` | The same tokens once more, split by the cause of the attempt; `first` is attempt 1. A cause that is not in it counted nothing, and `cost --by cause` leaves it out of the token figures. | There was no later attempt, so all of them are of attempt 1. |
| `tokens.partial` | `true`: some transcript was missing, damaged or over 256 MiB, or a session still ran, so the counts here are a lower bound. One rare case counts too much: a session whose transcript is gone, but whose resumed copy is still there, counts its messages twice. | Every session was counted in full. |

Each count has the same four numbers, which do not overlap: `output`; `input`, what was sent and neither read from the
cache nor written to it; `cache_read`; and `cache_write`. All four are always there.

## After a model change

A tier can get another model in two ways: the config names a new alias, or the same alias (`sonnet`) starts to serve a
new model with no change here. `run.py` keeps what it saw for each tier in `.agentic-team/models-seen.json`. It learns
the model from the transcript of the worker session, when a result arrives and at `close`.

On a change, `record` prints `model-changed` once, and `status` and `prime` show it until `run.py models --ack`. The
first 5 code tasks of the tier on each new model go to a verifier whatever their risk: `arrived` hints `run.py verify`,
and `close` refuses a passing `--verdict` that has no verifier verdict behind it. A task counts when it closes with a
pass on a verifier's verdict, once however often it closes. The verdict of a CI run (`verify_mode=ci:<name>`) counts as
one of the 5: such a task is checked by CI alone, on a new model too. Tasks that run at the same time can make it more
than 5. `--ack` does not end the count.

What is a change, and what is not:

- The first model seen for a tier sets the baseline, in silence, and needs no checks: after an upgrade, and in a new
  project.
- A tier that goes back to a model or an alias it had is no change, and each model keeps its own count. So a tier that a
  router or a fallback moves between two models goes quiet once each has its 5 checks.
- The model of a session is the one that gave most of its answers. It counts only when it also gave the last one, so a
  fallback for a few answers, back or not, is no change. A session that a fallback served from start to end does read as
  a change, once.
- Only a session on the tier's own alias counts, not one started with `--model` or a `model` meta. A session whose model
  started before the one on the present model is no change back.
- Records of `<synthetic>`, which Claude Code writes itself, name no model. The `verifier` tier is not watched.

**Check now, and report to the owner.** The Manager reports the change, runs the verifiers as hinted, and proposes what to
change. Effort settings, role files, tier notes and limits are the owner's to change. These checks only read:

1. Worker and verifier still differ. Compare `run.py models` with the verifier's model (`config.py get
   models.verifier`, `models.verifier_by_tier`). Two aliases can name the same model after an update.
2. The texts that were written for the old model: the notes that the brief gives a tier (`TIER_NOTES` in
   `scripts/run.py`), the role files and the standing orders. List what may no longer apply.
3. The limits that a model meets sooner when it works longer or asks more: `messaging.asks_per_attempt`, the task's
   timebox, `report.check_timeout_seconds`, `hooks.summarize_seconds`, `brief.carried_report_bytes` and
   `brief.carried_total_bytes`.
4. The other sessions. The pr-manager, the advisor (`[advisor] model`), the dependency check and any hook that calls a
   model name theirs apart from the tiers.
5. Once the owner has answered, `run.py models --ack`.

**After 5 checked tasks, report to the owner.** The `close` that counts the fifth prints `model-checked` once, and
`run.py models` shows the count. Wait until these 5 are merged: `cost` holds merged tasks only.

1. Compare the two rows of the tier in `run.py cost --by model`: worker output, attempts and asks; and what the verifiers
   found. Five tasks give a direction, not a size.
2. Propose a new test of the tier's effort setting. The same level means different work on different models, so the old
   setting is not carried over as proven. A test is, for example, 2 or 3 tasks one level lower and as many one level
   higher, compared by worker output and by the verdicts. It spends tokens and changes the config, so the Manager proposes
   it and does not run it alone.

## Running a workflow retro

Each workflow instance writes its own history: the pick (both answers, the seeds, the rule, `unsure`), the hard rules that applied, the owner's overrides, each adjustment (escalate, downgrade, replace, cancel) with its trigger (`verifier`, `worker`, `rule`, `manager` or `orphan`) and the row that caused it, and, on each stage task and approval decision, the attempts, revisions, verdicts, blocking findings by category, the time from created to merged, and how the approval ended (`approved`, `defaulted` or `held`, by whom, when). Nothing else needs to be kept. The retro reads Taskgraph only, needs no model, and changes nothing.

```
run.py workflows --stats                  # all instances
run.py workflows --stats --since 2026-12-01 --json
```

Run it after about 20 instances, then every month or so. It prints, for each workflow and each of its stages:

| Group | What it shows | What it tells you |
|---|---|---|
| Instances | merged, cancelled and running counts; completion and cancel rates | whether the workflow ends |
| Adjustments | escalations, downgrades, replacements, and `kind:trigger` counts; the instances escalated | the workflow was too light (escalations) or too heavy (downgrades) |
| Pick | instances picked with `--pick`; agreement rate of the two answers; `unsure` rate; owner overrides; escalations after the pick; accuracy (instances neither overridden nor escalated) | whether the descriptions separate the workflows |
| Stage | tasks, merged, skipped; mean attempts and revisions; first-pass verify rate (the first verifier verdict is not `verify-failed` or `verify-blocked`); blocking findings by category; median hours from the start of the stage's latest attempt to its merge (waiting for upstream stages is not counted); a split stage counts once for each instance in the rates | where a stage is weak or slow |
| Approval | answered of total; outcomes; default rate; hold rate; median wait | whether the due times and levels fit |

Then it prints candidate changes. A rate rule needs a minimum of data and at least 2 instances that hit it (`min_hits`), so one bad instance proposes nothing. Each proposal names its evidence: the instance ids and `count of N`.

| Proposal | When it fires (defaults) | What it suggests |
|---|---|---|
| `escalation` | a workflow escalated to one stage type in at least 30% of at least 3 instances | add that stage to the workflow as a required stage, add a hard rule for the paths, or tighten the workflow's When-to-use |
| `drop-stage` | an optional stage that was skipped or downgraded in at least 90% of at least 3 ended instances that decided it (an instance that left it out by default, or escalated to it, does not count) | drop it from the workflow |
| `auto-approval` | a stage with a `manager` approval passed its first verify in at least 95% of at least 4 verified stages | set `approval = "auto"` |
| `weak-stage` | a stage failed its first verify in at least 50% of at least 4 verified stages | tighten its Stage notes or split it; the top category is named |
| `approval-defaults` | an approval was applied by default in at least 50% of at least 4 answers | make it `manager`, or raise `human_due_hours` |
| `pick-unsure` | at least 40% of at least 3 picks had an `unsure` answer | sharpen the When-to-use of the workflow |
| `pick-corrected` | at least 20% of at least 3 instances were overridden, or escalated by a verifier, worker or the Manager (not by a hard rule), after the pick | sharpen its When-to-use |
| `cancels` | at least 20% of at least 3 instances were cancelled | read the `why` lines; fix the stage that orphaned them |

The owner approves each proposal once, at retro time. Nothing applies by itself: each approved change becomes one task that edits a workflow file under `.claude/agentic-team/workflows/` or a `[[workflow_rule]]`. Declined proposals appear again at the next retro if the evidence still holds. The thresholds are in `THRESHOLDS` in `scripts/workflow_stats.py`; the statistics are `compute` and the proposals `propose` there, over data that `run.py` reads from Taskgraph.

## Lessons retro

A mistake that happens twice should become impossible or loud (principle `encode-lessons-in-structure`). The retro finds the repeated mistakes without a model, proposes one enforcer for each, and tracks it.

**`run.py lessons [--since 30d|4w|<date>] [--json] [--mark]`** reads the result rows and the tasks (one `tg result ls`, one `tg ls` for tasks and one for decisions), writes nothing (but `--mark` writes `.agentic-team/last-retro`) and calls no model or network. Every recorded mistake is a **case** with a key:

| Source | Case key |
|---|---|
| a verifier's `verify-failed` row, each `blocking[<category>]:` line | `finding:<category>` (`finding:uncategorised` without one); `(revised)` when a `revise` row names the row |
| a worker `ISSUES` report that is not a timebox stop | `issues:<role>` |
| a `flake: <check>` or `found: <path>` follow-up | `flake:<check>` (lowercased, digits as `#`, 60 characters), `found:<directory>` (the first two segments of the path's directory, `apps/api`; a first word that is no path is skipped) |
| a `Deviations:` line | `deviation:<adjacent, scope or long-term right>`; free prose, `finding F<n>` and steer lines are skipped |
| a `DISMISSED` triage row | `dismissed:<follow-up label>` |
| an operator steer or answer | `operator:steer-<kind>`, `operator:answer` |
| a decision override or custom answer, a Manager verdict that overrides a verifier, a workflow override | `override:decision`, `override:custom`, `override:verdict-<verdict>`, `override:workflow-<from>-<to>` |
| an abandon | `abandoned:<reason>` |

A **class** is a key with 2 or more cases from 2 or more distinct tasks (a decision counts as its own task); two failures of one task are a premise question, not a class. Each class has a status, from the table `.claude/agentic-team/lessons.md` and the retro cards (decisions with meta `lesson_class=<key>`):

| Status | Meaning |
|---|---|
| `new` | no row in the table |
| `enforced` | a row, and no case after its `Since` date |
| `recurred` | a row, and a case after its `Since` date (for a check with a warn period: after the day it armed): propose one level higher |
| `declined` | the newest card of the class was answered `C`, and fewer than 2 cases came since |
| `withdrawn` | the row's Level; proposed again only after 2 new cases |
| `warn-period` | a check whose `Warn until` is ahead: its `lesson-warn:` hits, each with how its attempt ended: `passed review` (closed `test-verified` or `artifact-verified`), `failed review` (`verify-failed`, or abandoned) or `open`. Nothing blocks during the warn period, so `passed review` does not prove the warning wrong: the Manager judges each hit in the retro. |

The text output is one header line, one block for each open class with its newest cases, and one line for each `enforced`, `declined` and `withdrawn` class; a table row that matches no recorded case or is malformed gives a `warn:` line. `--json` prints `{since, rows, tasks, classes, singles, warnings}`; each class has `key`, `signal`, `status`, `cases` (`task`, `attempt`, `row`, `at`, `source`, `revised`, `line`), `tasks`, `roles`, `enforcer`, `decision`, and for a class in its warn period `warn`.

**The table.** `.claude/agentic-team/lessons.md` (copied by setup from `templates/lessons.md`, tracked next to the project roles) has one row for each rule: `Class | Rule | Level | Enforcer | Proof | Since | Warn until`. `Level` is `structure`, `check`, `role`, `worker`, `standing-order`, `plugin` or `withdrawn`; the `Enforcer` of a check starts with its kind, and that of a structure row is `structure: <path or symbol>`. A structure row has no warn period (a date in `Warn until` warns and is ignored); its `Proof` is the command that fails on the old shape and the negative fixture of each past case, and a row with no Proof or another Enforcer form gets a warning but still counts. It is not `standing-orders.md`: that file is git-ignored run state that every brief pastes under byte caps.

**The retro** is the `retro` playbook: `record` prints `retro-due (last <date>)` when `.agentic-team/last-retro` is older than `[maintenance] lessons_days` (30; `0` is off; the first `record` that finds no file writes it, so the interval starts then), the Manager runs `run.py lessons --json --mark`, proposes the strongest enforcer for each `new` or `recurred` class (at most 5 a retro), and puts them to the owner as one batch of decision cards: option A is the enforcer and the default, B a standing order only, C declines; the deadline is 3 days. Each answered card becomes one task that builds the enforcer and proves it on a past case (it fails there, and passes at the head).

**The warn period.** A check that a retro adds is warn-only for `[lessons] warn_days` days (14; `0` writes `-`, so it blocks at once), then blocks by itself. The date is the row's `Warn until` cell, read from the main checkout's working tree, so an edit by the owner counts at once. Today, in `sessions.timezone`, before the date: warn-only; from that date's 00:00, or with `-` or a date that does not parse: blocking. Every date of the table is 00:00 of that day in `sessions.timezone`, and a case counts from it on (`Since` is inclusive: a case recorded on the `Since` day counts); a check counts from the day it armed. The brief freezes the split when it is rendered: the attempt's context file holds it, and `record` judges the attempt's PASS by it, so a check that arms mid-attempt applies from the next launch. A check whose row is malformed (a `|` inside a cell without the `\|` escape, an unknown Level) stays warn-only until the row is fixed, and `record` prints the row's warning once. What each kind of check does while it warns:

| Enforcer kind | While warn-only |
|---|---|
| `report.checks: <command>`, `report.checks_by_kind.<kind>: <command>` (the command is in `[report]`, the text identical) | the brief passes `--warn-check`/`--warn-class` in place of `--check` (see [Report checks](#report-checks)); `record` runs it the same way |
| `verify-line.<kind>: <command>` | the VERIFY section of every brief of that verify kind carries the command with "(warn-only until <date>: a failure is a `lesson-warn:` follow-up, not `ISSUES`)" |
| `verify-skill: <Check name>` | the verifier brief lists the Check as warn-only: a failure is a `lesson-warn:` follow-up, never `blocking:` |
| `plugin: <refusal id>` | none ships yet. A plugin release that adds a refusal for a retro adds its warn-only date constant and a test with it: the refusal then prints `lesson-warn` and goes on until that date |

A failing warn-only check never refuses a `PASS`, `verify` or `close`, and never turns a verdict into `verify-failed`. The Manager does not triage `lesson-warn:` lines; `record` prints `lesson-warn #<task>: <class>: hit <n> since <Since>` once for each. On the date, the first `record` prints once `lesson-armed: <class>: <enforcer> blocks from <date> (<n> warn hits: <p> passed review, <f> failed review, <o> open)`, with a `next:` that offers a task to wire a test or lint into CI. The owner may edit the `Warn until` cell to extend; the Manager extends or withdraws only through the retro or a `mechanical`, `risk=low` task. Withdrawing removes the registration (the config command, the VERIFY row, the Check) and sets `Level` to `withdrawn` and `Since` to the withdrawal date, so the class returns only after 2 new cases from that date on.

**Maintenance.** With `.claude/skills/verify/SKILL.md` present, `record` prints `maintenance-due verify-skill (last <date>)` when no task with meta `maintenance=verify-skill` is open or was done within `[maintenance] verify_skill_days` (30; `0` is off). Its `next:` is the `run.py add` that creates the monthly task from `templates/maintenance-verify-skill.md`: it checks the skill and its `features/` map against the code and drives every feature again.

**Standing orders.** An order is one line, `N. [scope] <imperative>, because <reason>. (<source>, <YYYY-MM-DD>)`, written with the `standing-orders` method skill. The scope is `all`, `code`, `design-doc`, `schema`, `paths:<glob>[,<glob>]` or `role:<name>`; the source is `operator` or a lesson class id. A brief's STANDING ORDERS section holds the orders whose scope matches the task (its verify kind, a glob that overlaps one of its SCOPE write paths, its role) and, when any order in the file has a scope, starts with a line `(<n> of <m> orders apply to this task ...)`; a verifier brief is filtered the same way. A line with no scope tag is a legacy order and goes to every brief, so a file without tags reads as before; headings, `STOP:` and `MERGE:` lines are always kept. A continuation line belongs to the order above it. `config.py check` warns (never fails) with one summary line and up to 3 examples: orders with no scope tag, no source and date, over several lines, or a near-duplicate of `agents/worker.md` or a role (at least 80% of the order's words, 6 or more, held by one sentence there), and a brief of one verify kind that would hold more than about 40 orders (a file over 60 orders with no scopes warns too). Orders of a role or of paths are not counted in that figure. The retro prunes the file (step 6 of the playbook).

**Attack the premise.** When one task has two `verify-failed` rows that share a blocking category (not `uncategorised`), or two worker `ISSUES` reports (a timebox stop and the row that `record` files for a failed report check do not count), `record` prints `premise-hint #<id> attempt <n>: blocking[test] failed twice (verify #a, #b) | next: run.py revise <id> --premise "<one sentence>"`. While it is open (its newest failing row is newer than meta `premise_for`), `launch` and `revise` exit 2 unless given `--premise "<sentence>"` or `--no-premise "<why>"`; they write meta `premise` and `premise_for`. A fresh attempt's brief gets a PREMISE line under CONTEXT and `--require-ran premise:` on its `check-report`, so the worker reports `premise: held|false: <evidence>` first; a revision's finding steer starts with `P0: premise: <sentence>`, and the ack names `P0` like each `F<n>`.

## Advisor

A stronger model gives a second opinion before a session commits to an approach. It is optional and off by default. The design is in [design/advisor.md](design/advisor.md).

```toml
[advisor]
mode = "off"     # "off" | "builtin" | "agent"
model = "opus"   # an alias (opus, fable, sonnet) or a full model id
```

| Mode | What happens |
|------|--------------|
| `off` | Nothing. `run.py advisor-brief` and `run.py advise` refuse with the fix. |
| `builtin` | Worker and verifier sessions start with `--advisor <model>` (a resumed session keeps it). The brief of a fix round after a `premise-hint` and the brief of a `risk=high` task get an `ADVISOR` line: consult the advisor tool, and report `advisor: <verdict in one line>` under `Ran:`. No row is filed; the transcript and the `Ran:` line are the record. Claude Code starts a session without the advisor when it ranks below the session's model; `config.py check` notes this. |
| `agent` | The Manager runs the read-only `agentic-team:advisor` subagent with `model` set to `[advisor] model`. |

The decision points, at most once per point and attempt unless the first verdict is `stop`:

| # | Point | builtin | agent |
|---|-------|---------|-------|
| 1 | A second failed fix round (`premise-hint`) | The worker consults the advisor before its first change | The Manager runs the advisor before `launch` or `revise` |
| 2 | A re-plan | The Manager's own advisor tool, else the agent | Before `decide --replanned` |
| 3 | A one-way door (`risk=high`) | The worker consults the advisor on the plan, rehearsal and rollback | At plan time |
| 4 | Retro proposals | As 2 | On the batch, before the cards go to the operator |

In `agent` mode the Manager runs `run.py advisor-brief <id> --point <n>`, starts the subagent with that brief, and files the answer with `run.py advise <id> --point <n> --file <answer>`. The brief is an index into the full record, never a summary written by the session that is stuck: the commands that show the task and its results, each session's transcript path, each attempt's head, the base and the diff commands, the spec the task cites, the standing orders, the lessons rows of the task's classes, and the blocking findings quoted as recorded. The caller's leaning (`--leaning`) comes last, and is left out at points 2 and 4. The answer has three fields, `Verdict:` (`proceed`, `change: <what to do instead>` or `stop: <why>`), `Deciding fact:` and `Evidence:`; `advise` refuses one that lacks a field and files a `check` row of author `advisor`. A caller that does not follow a `change` or `stop` verdict says why in one line, in a report's `Deviations:` or on the decision row.

## Run directory

The Manager keeps run state in the gitignored `.agentic-team/`:

| Path | Content |
|------|---------|
| `standing-orders.md` | Numbered directives, pasted into the briefs they apply to (see [Standing orders](#lessons-retro)). `STOP: <reason>` as the first line makes `launch`, `revise` and new rounds refuse. A line that starts with `MERGE:` lets the Manager merge verified branches into a clean main checkout, or (in `pr` mode) lets `record` merge a clean request; the exact line `MERGE: pr-manager` lets only `pr-merge` merge. Adding either waits for the owner (see [Who may loosen the orders](merge.md#who-may-loosen-the-orders)). |
| `briefs/task-<id>-<attempt>.md` | Every brief sent, as rendered (`-verify` for a verifier brief, `-verify-<k>` for a second one). A record only; never edited or read as a source. |
| `proof/task-<id>-<attempt>/` | The files of a worker report's `Proof:` field (screenshots, recordings, CLI transcripts). `launch` creates the folder; the worker writes absolute paths under it; the cleanup after the merge and `abandon` remove it. |
| `manager-session` | The Manager's session id, one line, written by `run.py` from `$CLAUDE_CODE_SESSION_ID`: `record --manager`, `prime` and `notify-to` replace it, a plain `record` writes it only when there is none; the compaction hook speaks only to the session it names. |
| `manager-sessions` | The id of each Manager session that a `record` ran for, one per line, for the Manager's share in `run.py cost`. |
| `models-seen.json` | For each tier: the alias now, the model last seen behind each alias, the last change, and for each new model the tasks that a verifier checked (see [After a model change](#after-a-model-change)). `locks/models-seen.lock` guards it. Without it, the next `record` starts again in silence; a broken one starts again with a `warn`. |
| `manager-orders.md` | Optional. Orders for the Manager only (not pasted into briefs); `run.py prime` prints it, cut at 6,000 characters with its path when longer. |
| `last-report` | Time of the last status report. |
| `notify-to` | The Manager's session name, one line, from `run.py notify-to`. No brief uses it since 0.51.0. |
| `notify-queue.jsonl` | The operator notices that events queued and the Manager has not sent: one JSON object a line (`key`, `event`, `task`, `attempt`, `line`, `do`, `default`, `due`, `at`). |
| `notify-sent` | The key of each notice that `notify-queue --clear` counted as sent, one per line; the same event never queues again. |
| `notify-digest` | The time (UTC) of the last daily digest that `notify-queue --digest --sent` marked as sent. `notify-digest.pending` holds the time of the digest that was printed and not yet marked. |
| `notify-queue.lock` | The lock that guards `notify-queue.jsonl` and `notify-sent`. |
| `manager.addr` | The Manager's inbox socket, as JSON, from `$CLAUDE_CODE_MESSAGING_SOCKET`; `run.py` refreshes it on every call that has the variable. The pr-manager, `decide`, and a worker or verifier that files a row while no `wait` runs send to it. |
| `wait.pid` | Locked (`flock`) by a running `run.py wait` of the Manager's session, which writes its pid in it. A missing file or an unlocked file means no `wait` runs, so a filing worker rings the Manager. |
| `record-seen.json` | `{"<task id>": [result row ids]}`: the rows the last `record` read. `wait` takes them as its baseline, so a row filed since ends it at once. Written by a temp file and a rename. |
| `inbox/` | Per attempt: `<task>-<attempt>.ctx.json` (the context that `mailbox.py` reads), `<task>-<attempt>.addr` (written by the worker's `SessionStart` hook); `task-<id>-<attempt>.flag` (the pointer line that the `PostToolUse` hook shows while a message waits). Removed with the task's worktree. |
| `hooks/task-<id>-<attempt>.json` | Per attempt, with `hooks.enabled`: the settings of the worker hooks (see [Worker hooks](#worker-hooks)): the commands and sizes, and the paths of the brief and the context file. Rewritten at each start of the attempt. |
| `locks/task-<id>.lock` | The task's lock file (see [Messaging](messaging.md)). It is never removed. |
| `locks/decision-<id>.lock` | The lock of one decision, held by `run.py decide` and by the repair that `record` makes (see [Decisions](#decisions-and-the-session-view)). It is never removed. |
| `scratch/<session>/` | The scratch folder of a verifier that runs in the task worktree (`verify-<id>-<n>`): the base checkout (a git worktree that `run.py` adds at the base commit) and its logs, outside the repository. `run.py` removes it once the task's worktree is removed (a merge, or a sweep of a merged task) and at an abandon, never with `merge.remove_worktrees = false`; `run.py cleanup --scratch` clears what built up (see [Scratch cleanup](#scratch-cleanup)). |
| `archive/scratch/<session>/` | The small files of a removed scratch folder: `.log`, `.xml`, `.json`, `.txt` and `.md` files under 1 MB each, 10 MB in all, the ones nearest the top first, with their relative paths. A report that cites a file in `scratch/<session>/` finds it here. Never removed by `run.py`. |
| `sweep-cache.json` | The last `git status` result of each folder `record`'s sweep checked, with the folder's modification times and when it was checked (see [Lifecycle](lifecycle.md#verdict-and-close)). Safe to delete: the next `record` checks every folder again. A damaged file reads as empty. |
| `last-retro` | When `run.py lessons --mark` last ran (UTC); `record` prints `retro-due` when it is older than `[maintenance] lessons_days`. |
| `lessons-warn-seen`, `lessons-armed` | The `<row id>:<line>` of each `lesson-warn:` follow-up that a `record` printed, and the `<class>@<Warn until>` of each check whose `lesson-armed` line was printed, so each prints once. |
| `stopped-sessions` | The session ids that `run.py` stopped, one per line. `claude stop` keeps a row's state and removes its status and pid, so a stopped `working` row looks like a dead one; a row listed here counts as ended at once. |

A session's report file is not in this folder. It is
`.agentic-team/report-<session>.md` in the session's own worktree, one file per
session name, so a retry never reads the report of an earlier attempt. `run.py`
adds `/.agentic-team/` to `info/exclude` in the common git dir, once, at each
launch and verify, so git ignores the file in every worktree. It deletes a file
of the same session name right before the session starts. The file goes with
the worktree after the merge: `.agentic-team/` is on the disposable list.

A session keeps every temporary file and folder in `.agentic-team-scratch/` at
the top of its own worktree, never in `mktemp`, `/tmp` or another folder
outside it: a write outside the worktree can raise a permission prompt that
stalls a session nobody watches. Before a `launch`, a `verify` or a resume
starts a session, `run.py` adds `/.agentic-team-scratch/` to the same
`info/exclude` (once; other lines stay), so git ignores the folder in every
worktree. A line that cannot be written refuses the launch or the verify, and
the message names the file and the fix: a folder left in a worktree that does
not ignore it shows as uncommitted and keeps the worktree. The folder is on the
disposable list too. No session deletes what it put there, because a deletion
can stall an unattended session on a permission prompt; `run.py` removes the
folder with the worktree after the merge.

### Scratch cleanup

A verifier in the task worktree (`[verify] seat = "task"`) keeps its scratch folder in `<run dir>/scratch/<session>`, outside the repository, so the worktree removal does not delete it. `run.py` removes the folder itself when it removes the task's worktrees (`record` and `merged` after a merge, `close` that merges) and at `abandon`, after it removes the base worktree (`git worktree remove --force`, then `git worktree prune`) and moves the small files a report may cite to `archive/scratch/<session>/` (never the files of `base/`). It touches only folders named `verify-<id>-<n>` of that task. A folder that cannot be deleted gives one `kept` line and never fails the command. With `merge.remove_worktrees = false` the folders stay.

`run.py cleanup --scratch` clears folders that built up before this (a base checkout is often over 1 GB with its dependencies). It lists the folders of tasks that are done or abandoned, with their sizes, and deletes nothing. `--apply` deletes them, keeping the small files as above. `--older-than DAYS` adds the folders with no change for that long (the newest file or folder time in the tree), including those of a task that waits for its merge. The scratch of a task with a running session, or in progress and not closed, is never touched. The command ignores `merge.remove_worktrees`.

### Auto-mode allow rules for workers

A worker uses scratch folders and cold-cache runs, both inside its worktree's
`.agentic-team-scratch/` (it never uses `/tmp` or `mktemp`). In auto
mode, a prompt on these steps stalls a session nobody watches. Add rules like these
to `autoMode.allow` in the Claude Code settings of the operator (`~/.claude/settings.json`),
and change the paths to your own:

```json
{
  "autoMode": {
    "allow": [
      "$defaults",
      "Scratch folders in worker worktrees: inside a git worktree under <repo>/.claude/worktrees/, creating folders under that worktree's .agentic-team-scratch/ and writing or copying files into them is routine and allowed. A worker may also delete a cache folder inside its own worktree that its own test or build run created, such as node_modules/.cache, .pytest_cache, .ruff_cache or a .vitest cache. Deleting scratch folders is not allowed."
    ]
  }
}
```

A rule is free text that the auto-mode classifier reads. Keep `"$defaults"` first so the
built-in rules stay. A rule must not allow deleting a shared cache or a path outside
the worktrees. The rule allows what `agents/worker.md` needs and no more: a worker
creates and writes scratch folders and leaves them in place (`run.py` removes them with
the worktree), and deletes only a cache folder of its own run.

