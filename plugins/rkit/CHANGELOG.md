# Changelog

Each entry says what a version changes and, where it needs one, how to upgrade from the version before it. The newest version is first. For the current behaviour see the [README](README.md) and [docs/](docs/).

## Upgrading to 0.55.0 from 0.49 to 0.54

Do these steps in order; the entries below give the details. A running Manager writes the versioned plugin path in every command, so it keeps calling the old `run.py`: it must end. Workers and verifiers may keep running.

1. **Coming from 0.49 only**, still on the old version: stop every session that runs under another profile. Finish each task that follows another task's request through `repoint`, or clear its `pr` and `pr_branch` meta. Remove `[profiles]` and every `profile = ...` key from both config files.
2. Let the pr-manager, if there is one, finish the batch at the head of its queue. Then stop its session.
3. Update taskgraph to 1.29.0, then agentic-team. If you use the Taskgraph app, install 1.0.4 (`install/install.sh`): an older one lists the merge rules that `run.py` files for itself as an answered decision. Keep the old plugin folders in `~/.claude/plugins/cache/` until every session that started before the upgrade has ended: their commands and hooks name those folders.
4. From the repository root, run the new version's `scripts/config check` by its full path, and fix what it names: 0.55.0 refuses `[messaging] doorbell`, `[lessons]` and `[maintenance] lessons_days`. In `pr` mode it needs git 2.38 or later.
5. **Coming from 0.52 or older**, with a pr-manager: in the project files that name `gh pr merge`, use the `pr-merge` forms (steps 1 and 2 of the 0.53.0 entry). Add the permission rule `Bash(/Users/<you>/.claude/plugins/cache/ronica-skills/agentic-team/*/scripts/run pr-merge *)`, and keep `Bash(gh pr merge:*)` until one `pr-merge` has passed without a prompt. Write no `MERGE:` line: a pr-manager with a queue file keeps its permission.
6. Stop the old Manager's `run wait`, and end that session. Open a new Manager session. It runs `run prime`, then `run record --manager`.
7. Delete the files that the 0.55.0 entry names. Start the pr-manager again with its usual command. It takes over from the queue file.
8. Workers whose brief is older than 0.51.0 ring the socket of the Manager that ended. Until they have ended, keep a `run wait` running in the new session, or run `run record` yourself.

**Rollback.** First remove a `MERGE: pr-manager` line from `standing-orders.md`: an older `run.py` reads any `MERGE:` line as permission for `record` to merge. Put the `gh pr merge` rule and its permission back. Install the old agentic-team version, then end the Manager and pr-manager sessions and start both again. Taskgraph may stay at 1.29. Put back the config keys that step 4 removed, if the project used them. The merge rules stop when you go back past 0.53.0: a change that was held is no longer held, so look at each one first. A task that still has the `launching` meta may have a live session that the older version does not know: check `claude agents` before you launch it again.

## 0.62.0

- **A worker may dispute a finding.** It acks `F<n>: disputed: <evidence>` and changes nothing for it; the verifier tests the evidence and
  withdraws the finding or answers it. `run.py revise --drop F<n> "<why>"` lets the Manager leave a finding out (recorded, shown to the
  verifier, never all of them). `close` and `record` print each line as `finding F<n>`. A `blocking:` line now names what it breaks: an ACCEPTANCE line, a gate or standing order, or a failing
  input or command.
- **`[scope] adjacent` defaults to `["own-dependents"]`** (it was `[]`): a worker may change the callers, tests and docs that its change
  needs; `[]` restores the old rule. A `;` before "also" no longer ends the writable part of SCOPE, and `read-only:` does.
- **Two form rules are gone.** The one-command-per-Bash-call rule is in a brief only when `sessions.permission_mode` is neither `auto`
  nor `bypassPermissions`. `check-report` no longer asks for the words "red" and "green" in a `test:` proof line.
- **A change outside SCOPE needs a verifier.** Before, only a verifier looked for one, and a `risk=low` code task went to none. Now `record`
  names the files and hints `run.py verify`, and `close` refuses a passing `--verdict` when no verifier judged the change. It needs no
  setting, and no `adjacent` kind exempts a file: the worker's own label is not evidence. It refuses no report. Expect more verifier runs where a task's SCOPE is narrower than what its change needs; write the paths,
  directories or globs the task may write. A SCOPE that names no path is not judged.

## 0.61.1

- The Manager's principle table holds only when each principle applies and what is the Manager's own (config keys, options, where a level lives in rkit). The rules themselves are in the principle files, which it reads whole before it applies one.
- A worker brief and a verifier brief no longer repeat the agent file or what `check-report` prints when it refuses: the revision steps,
  the message rules and the list of refusals left the worker brief, the finding format left the three `verify-*` templates.
- The workflow text moved to `playbooks/workflows.md` and the pr-manager text to `playbooks/pr-queue.md`. The Manager reads them only in a
  project that uses the feature.
- **A `MERGE:` line that names the pr-manager lets only the pr-manager merge.** Before, only the exact line `MERGE: pr-manager` did;
  the same line with a date or a reason after it let `record` merge too. A project with such a line now gets the narrower level at once.
  If it meant the broader one, write a `MERGE:` line that does not name the pr-manager, and approve it.

## 0.61.0

- **The files are named `.rkit*`.** `.rkit.toml`, `.rkit.local.toml`, `.rkit/` and `.claude/rkit/` replace the `.agentic-team` names. A project with `.agentic-team.toml` keeps its old names and works as before; `run.py migrate` moves it (`--links` for machines that still run an older rkit). Both names are on the hold list.
- **For every project:** the folders inside a worktree are now `.rkit/` (report files) and `.rkit-scratch/`. A permission rule or a verify skill that names `.agentic-team-scratch/` needs the new name.
- The template is `templates/rkit.toml`.

## 0.60.0

- **`{type}` in `[merge] branch` names the kind of change**, from the task meta `branch_type` (`feat`, `fix`, `docs`, `refactor`, `chore` or another word; unset is `change`). The plan playbook sets it.
- **`neutral_requests` leaves the word "task" out too.** The default branch is then `{type}/{slug}`, the verdict comment starts `<!-- verdict id=<id> -->` and says `Status: closed.` or `Status: open.`, WIP commits and a local merge commit name no task, and the worker's brief asks for commit messages that name none.
- **A check holds the commit messages.** With `neutral_requests`, `check-report --neutral` refuses a worker PASS whose own commits name rkit, agentic-team, Taskgraph or a numbered task, and `run.py` does not push such a commit (`push-failed`, with the commit named). The word "task" alone passes.
- **Fixed: with `neutral_requests`, the evidence in the verdict comment no longer shows rkit's folders.** A `Proof:` path carried `.agentic-team/proof/task-<id>-<n>/` and the local path of the repository.
- Upgrading from 0.59.0 with `neutral_requests` on: a request that is open gets a second verdict comment. Restart the pr-manager.

## 0.59.0

- **New principle `rkit:principle-size-for-agents`: split and estimate tasks by what an agent can finish and prove in one attempt, not by human effort.** The plan playbook names it when tasks are cut.
- **`[merge] neutral_requests = true` keeps rkit, agentic-team and Taskgraph out of what `run.py` writes on a request.** The title, the description and the verdict comment show no task id, result or decision id and no next command, the comment's first line is `<!-- verdict task=<id> -->`, and the hold label is `needs-owner-approval`. The pr-manager reads both forms. The default, `false`, changes nothing. Task titles and the evidence that a session wrote are posted as they are. Turn it on while no request is open, and restart the pr-manager.
- **`[merge] branch` no longer needs `{id}`: `{slug}` alone is enough**, as in `feat/{slug}`. The new meta `slug` gives `{slug}` a meaningful name when the title is not in English; the plan playbook sets it.

## 0.58.1

- **`record` does not stop a worker that waits for its own background command.** Claude Code lists such a session as `blocked` and `busy` with no prompt, whatever its last line says, and `record` stopped it as stuck and used up an attempt. It is `running` now (a verifier: `verifying`), and the Live view shows it as busy. `record` still stops it when its last output shows a usage limit, and prints `unknown` when it wrote nothing for 30 minutes (#263).
- **A worker that stopped on an ask with `Blocking: no` is `asking`, not stuck.** It keeps its attempt and gets the answer when it comes (#263).

## 0.58.0

- **`record` does not take a PASS of an older commit.** A session that ended without filing its report may have left one from before its last commits. `record` filed it as `PASS`, and the verifier then judged the old commit. Now it names both commits and files `DIED`, so the next attempt continues from the worktree (#260).
- **A usage limit has its own hint.** `record` said that the session had asked for a permission, and told the Manager to change the brief. It now shows the message of the limit and says to change nothing and start again with `--cause retry-stopped`. A stuck row that is read again keeps the hint of its kind (#260).
- **`config.py check` fails when Claude Code does not load this plugin**: disabled, not installed, or dropped from its marketplace. The scripts still run from the cache then, but no worker starts (#260).
- **`run steer` and `run answer` refuse a text that asks a worker to merge, rebase, push, amend, squash or reset**, and name what does it instead. The worker's rules forbid these steps, so it would stop and ask. `--anyway` sends a text that only mentions one (#259, a part of #197).
- **A decision from `--context-file` can be read on GitHub.** Without `--notes`, `run add` writes the description, the options, the recommendation and the default into the notes too. Decisions that exist already stay as they are (#259).
- The run playbook tells the Manager to rewrite notes that grew by appending into one brief before the first launch, and to hold the acceptance against the tests of the target branch (#259).

## 0.57.0

- **The Taskgraph app shows the config of a project** (view Settings, app 1.5.0). `config.py show --details` prints each key with its value, the file that sets it and its meaning, and the problems that `check` finds in the two files. Tokens, values of `.env` files and what `[view] redact` names are hidden. The provider file names the command in a new key, `settings`, and the one of the next entry in `change_settings`. It is written by the first `run.py` command of this version in a project, so a Manager that still runs on an older version must be started again.
- **The owner can change the daily settings on that page.** `config.py set` changes one key in `.agentic-team.local.toml`: `sessions.max_parallel`, the four tiers of `[models]`, `advisor`, `merge.method`, `merge.draft`, `notifications.digest` and `rounds.cap`. The other lines and their comments stay. It refuses every other key, a value that the page does not offer, and a change of a value that is no longer the one the page showed. The new value counts from the next `run.py` command; running tasks keep what they started with.
- `config.py check` names a date where another value belongs. Before, it ended with an unexpected error.

## 0.56.3

- **A Manager runs at medium effort and a pr-manager at high.** The start commands give `--effort`, because Claude Code applies the `effort` of an agent file only when the agent runs as a subagent. Start a pr-manager with `claude --bg --agent rkit:pr-manager --effort high --permission-mode auto "/loop Run one pr-manager round."`.

## 0.56.2

- **A Manager runs on Opus.** `--agent rkit:manager` sets the model. `/rkit:manager` cannot, so it says when the session runs on another model, and the README gives the start command with `--model opus`. Before, a Manager took the default model of the account.

## 0.56.1

**`rkit` can stand beside `agentic-team`, so you move one project at a time.** The marketplace keeps `agentic-team` 0.55.7 and `principles` 1.4.0, pinned to their last commit, for installs that exist. A new install of them fails: install `rkit`.

**Since 2026-12-27 the marketplace no longer lists the two old plugins.** After the next marketplace update, an installed `agentic-team` or `principles` fails to load with "not found in marketplace". Move every project first, or pin the marketplace to a commit that still lists them: `claude plugin marketplace add ronicayu/ronica-skills@391cb4d6afd6e5ddca27e546f8fa2db974277d60`.

- The Manager's session id is in `.agentic-team/rkit-manager-session`. Before, `rkit` and `agentic-team` shared `manager-session`, and with both installed each compaction hook would tell the Manager to follow its own version. Now each hook speaks only to its own Managers.

To move:

1. Install `rkit@ronica-skills`, and `project-foundation@ronica-skills` if you start new projects with it. Leave the old plugins installed.
2. For each project, end the Manager and pr-manager sessions. **Never run an old and a new Manager on one project at the same time.** Workers and verifiers may keep running: their briefs name the old plugin, which is still there, and the new Manager takes their reports.
3. In that project's settings, roles and standing orders, change `agentic-team:<name>` to `rkit:<name>` and `principles:<name>` to its new name (see 0.56.0), and permission rules that name `ronica-skills/agentic-team/` to `ronica-skills/rkit/`. Leave the names that 0.56.0 lists as unchanged.
4. Start a new Manager: `claude --bg --name <project>-manager --model opus --effort medium "/rkit:manager"`, or type `/rkit:manager` in a new session that runs on Opus. To go back, end it and start the old one: the data is the same.
5. When every project has moved and no old worker runs, uninstall `agentic-team` and `principles`.

## 0.56.0

**The plugin `agentic-team` is now `rkit`, and the plugin `principles` is part of it.** Entries below use the old names.

- `/agentic-team:manager` is `/rkit:manager`, and the agents are `rkit:manager`, `rkit:worker`, `rkit:pr-manager` and so on.
- `principles:<name>` is `rkit:principle-<name>`, except the three methods: `rkit:why`, `rkit:how` and `rkit:blast-radius`. Each is still one skill, but only you can start it by name. An agent reads the file that its rule, role or brief names, so sixteen descriptions leave the context of every session. `rkit:principles` is the index for a session that is neither a Manager nor a worker.
- `principles:project-foundation` is `project-foundation:start`, in a plugin of its own.
- **These names did not change**, so a project moves no data: `.agentic-team/`, `.agentic-team.toml`, `.agentic-team.local.toml`, `.claude/agentic-team/`, `AGENTIC_TEAM_PYTHON`, the label `agentic-team:hold`, and the marker in verdict comments.

To upgrade, see 0.56.1.

## 0.55.7

No upgrade steps, unless an approval that a late rule raised is open now (first entry). It fixes 13 old faults that the split of `run.py` showed.

- **An open approval that a late rule raises to `human` with `on_timeout = "hold"` now waits for the owner.** Before, it kept its due time, and `record` approved it by default when nobody answered. For one that an older version raised and that is still open, run `tg edit <id> --meta on_timeout=hold`.
- **Stage changes.** A `stage expand` that fails also removes a stage whose approval could not be created. `stage approve --decline-split` writes the decline only when the approval is answered. `stage rechoose` and `stage escalate` refuse a stage with no VERIFY.
- **Decisions.** `decide` takes no answer for a dropped decision. `--meta due_at=` is read like `--due-at`: a time with no zone is in the project's zone.
- **Refusals in place of a traceback:** `stage expand --from-row " "`, `add` with a `due_at` that is no time, a `long_term` that is no text, or `options` that are no objects.
- **Cleanup** asks Docker again after 10 seconds, so it sees a container that started while it ran.
- **Small ones.** `status --brief --mark` is refused; it ignored `--mark`. A `Proof:` line with `HTTP://` is refused like `http://`. A candidate that is linked through task #1 says so.

## 0.55.6

No upgrade steps. The commands, their events and their texts are meant to stay as they were.

- **`run.py` holds the command line only.** It went from 11,871 lines to 545. The commands and what they share are in modules, and each module imports only modules before it. A test holds that order, the length of the modules, and that no function is copied.
- **The rules of decisions, stages, stage changes, cleanup, reports and status start no process**, like the rules that moved in 0.55.5. See [the design](docs/design/rules-without-processes.md).
- **221 tests that ran whole commands are gone**, because rule tests and the tests that stay cover the same branches. On one machine one run of the suite uses 668 s of CPU instead of 747 s.

## 0.55.5

No upgrade steps. The commands, their events and their texts are meant to stay as they were.

- **The rules of `run.py` are functions that start no process.** The rules for requests, close, launch, record, verify and message delivery, and the text of the briefs, are now in modules of their own. They reach git, the code host, `claude` and Taskgraph only through one argument, so a test gives them prepared answers. `run.py` went from 15,098 to 11,871 lines. See [the design](docs/design/rules-without-processes.md).
- **No git process to find `info/exclude` in a main checkout.** A linked worktree and a submodule still ask git.
- **The tests use less CPU.** Rule tests replace about 600 tests that ran whole commands, and the fakes of `claude` and the code host run inside the test process. With taskgraph 1.30.2, one run of the suite used 736 s of CPU on one machine, where 0.55.3 used 4,797 s.

## 0.55.4

No upgrade steps.

- **`run.py` starts from cached bytecode.** The `run` wrapper and the `check-report` command in a brief now start `scripts/launch.py`, which imports `run.py` as a module. Python compiles a script that it is given by path on every start, and `run.py` is large: one start took about 150 ms, and takes about 85 ms now. `python run.py` still works.
- **No git process to check the repository root of a main checkout.** `run.py` asked git for the top level at every start, and again for the common directory when it looked for `.taskgraph.toml`. When the root has a `.git` folder of its own and no `GIT_DIR`, `GIT_COMMON_DIR` or `GIT_WORK_TREE` is set, both answers are known without git. A linked worktree is still checked by git.
- **The tests use less CPU.** The Taskgraph calls with which a test arranges and reads its state run inside the test process, and a test copies a template repository instead of starting seven git processes. With the changes above and taskgraph 1.30.1, the suite's CPU time fell from 4,797 s to 3,108 s on one machine (one run each). Its wall-clock time fell from 467 s to 432 s.

## 0.55.3

No upgrade steps. If you use the Taskgraph app with a Manager that runs under a config directory other than `~/.claude`, install app 1.1.1 as well.

- **The provider registration records the Manager's config directory.** When `CLAUDE_CONFIG_DIR` is set, `run.py` writes it as `claude_config_dir` in `~/.taskgraph/providers/<project>.json`, and a later call of a Claude session without the variable removes the key. A call from a terminal or from the app keeps the value of the file. The Taskgraph app 1.1.1 starts `run session` and `run decide` with that value. Before, the app started them without it, so they used the plugins and listed the sessions of `~/.claude`: Live showed `provider: failed` or no sessions for a Manager of another account.

## 0.55.2

No upgrade steps.

- **Roles name the practice where a known term is more exact than the description.** `ux-designer`: accessibility is WCAG 2.2 AA, with contrast ratios, and a stated value below AA is a review miss. `product-manager`: a breakdown cuts vertical slices. `software-engineer`: the repro of a bug is kept as a regression test. `architect`: the goal table is for traceability. Each term keeps the checkable rule beside it.

## 0.55.1

No upgrade steps. A session that starts after the update reads the new text.

- **The software-engineer role names the test level.** The role asked for a black-box test "through the public interface" for each ACCEPTANCE behaviour, and its review counted a test coupled to internals as a miss. Read together, the two rules push every test to the entry point of the system, and such suites get slow. The role now names the test pyramid and asks for the lowest level that shows the behaviour: the public interface of the module that owns the rule. Above that level (a process, the network, a database, the UI) a test checks only the wiring, one per outcome. In review, a module's public function is not internals, and a process or UI test for a rule that a function-level test can show is a `found:` follow-up, not a blocking finding. Needs principles 1.3.1 for the same wording in `clean-code`.

## 0.55.0

Upgrading from 0.54.0: remove the config keys `[messaging] doorbell`, `[lessons]` and `[maintenance] lessons_days` (`config check` names each one), end the Manager and pr-manager sessions and start them again. Workers that run may finish: keep the old plugin folder until they end, because their hooks call it. A message that an older version left waiting is delivered once. Delete the files that nothing reads any more: `.agentic-team/inbox/*.flag` (the hook of a worker that started before the upgrade shows such a line after every tool call while the file exists), `sweep-cache.json`, `last-retro`, `lessons-warn-seen` and `lessons-armed` in `.agentic-team/`, and `.claude/agentic-team/lessons.md`. If your `lessons.md` has `verify-line` rows, move their commands into the task's VERIFY or into `[report] checks` first.

This version removes mechanisms that a month of use in a real project never needed; the counts are in [simplify.md](docs/design/simplify.md). The scripts are about 1,170 lines shorter.

- **Messages: one post, then one resume.** An answer or a steer is posted once to the worker's socket. With no ack within `pending_minutes`, or with no running process, the session is stopped and resumed once; after that `record` prints `steer-pending` and delivers nothing more. A resume that did not start (an account with no credit, for example) is tried again at the next `record`. A busy worker is stopped only with `--interrupt`. The pointer flag is gone, and with it the hook that ran after every tool call of a worker. See [Messaging](docs/messaging.md).
- **Fixed: a resumed session keeps its settings.** The CLI resumes a session as a copy that has only the options of the command, and a revision passed only `--name`. So a revised worker had no check-in hook (its next message needed another stop and resume), no worker hooks and no deny rules for the standing orders and the config files. Each resume of a worker or a verifier now passes the options of its launch. Every resume that finds the job gives a new session id, which is recorded in the task's `sessions`; the event `deliver-copy` is gone. A session that an older version resumed gets its settings back at its next resume.
- **One `DIED` row** ends the attempt when a delivery during `record` finds the conversation gone.
- **Lost reports: the report file only.** `record` files a report that a session wrote to its report file and did not file. It no longer searches the transcript or `claude logs`.
- **Worktree cleanup through `claude rm`**, after one check for what a removal would lose. A folder that this account's `claude rm` cannot remove (a handover from another account) goes with a plain `git worktree remove`. `record` tries kept folders again at most once in 30 minutes; `run.py merged <id>` retries one task at once.
- **The retro is a playbook.** `run.py lessons`, the `lessons.md` table, its warn period, `retro-due`, and `check-report --warn-check` and `--warn-class` are gone. Every `[report]` check blocks at once. When you want a retro, ask the Manager for one: it reads the failed rows and proposes at most five enforcers. The premise gate stays.
- **No dollar estimates in `status`.** The `Est. cost` column and the price table are gone; `run.py cost` shows tokens.

## 0.54.0

Upgrading from 0.53.0: nothing to migrate and no new setting. The first `record` notes the model of each tier in silence. Tasks merged before this version show as "not measured" in `run.py cost`.

- **New `run.py cost`** `[--since 30d] [--by tier|role|verify_kind|model|cause] [--json]`: the tokens per merged task (median, 90th percentile, mean), attempts, first-pass rate, asks, the verifier's share, the tokens of abandoned tasks, and the Manager's and the pr-manager's share, each with its models. By `model` a row is one tier and model, with the worker's own output apart. Tokens only. Subagents and the advisor tool are included, and each message counts once. See [Cost per merged task](docs/operations.md#cost-per-merged-task).
- **New task meta `cost`**, written once in the same write as the merge, `abandon` or `drop`, and at the end of a `close` outside git (`--ref artifact:...`). The merge also fills `usage` of every session of the task: before, a task that merged inside `close` never got the `usage` of its sessions. A transcript that cannot be read gives `partial`, never a failed merge. The transcripts expire, so the object reads on its own: [The `cost` meta](docs/operations.md#the-cost-meta) has an example, each field and what a missing one means.
- **A model change is noticed**, by an alias or a served model that the tier never had. New event `model-changed`, printed once; `status` and `prime` show it until the new `run.py models --ack`. The first 5 code tasks of the tier on each new model go to a verifier whatever their risk, and `close` refuses a manual passing `--verdict` for them; a CI verdict counts as a check. The fifth check prints the new event `model-checked` once. What the Manager checks and proposes to the owner, at once and after the 5, is in [After a model change](docs/operations.md#after-a-model-change).
- **New run files** `models-seen.json` and `manager-sessions`.

## 0.53.0

Upgrading from 0.52.0: `config.py check` now needs git 2.38 or later in `pr` mode and with `[merge_rules]`. `[merge_rules]` is off, and nothing stops: the first `record`, `close` or `launch` files the present `MERGE:` level and `[merge_rules]` in Taskgraph as an approved decision and prints `orders-approved`. From then on a new `MERGE:` line waits for the owner. `MERGE: pr-manager` alone on its line is a new level (only `pr-merge` merges); a line with more words, such as `MERGE: pr-manager may merge`, keeps its old meaning, that `record` merges too.

**Upgrading a project with a pr-manager** (its `.agentic-team/pr-queue.md` exists: the permission to merge is kept, write no line). A `MERGE:` line that you add while the pr-manager is stopped waits for the owner each time; when you take it out again, the pr-manager may still merge. `STOP` stops both. The pr-manager merges with `run.py pr-merge` instead of `gh pr merge`:

1. In the project's batch or merge rule, replace the merge commands. `<run>` is the plugin's `scripts/run`, which `agents/pr-manager.md` prints with its full path:
   - a batch, before `gh pr merge <n> --rebase`, now `<run> pr-merge <n> --head <batch head sha> --method rebase --member <a>:<pin of a> --member <b>:<pin of b>`, the members in the order of the batch branch;
   - a single request, before `gh pr merge <n> --squash`, now `<run> pr-merge <n> --head <pin> --method squash`.

   The full SHAs are required. The batch branch must hold the target plus `git merge --squash <pin>` of each member and nothing else: no fix-up commit, no hand-made conflict resolution.
2. In `.claude/settings.local.json`, add `"Bash(/Users/<you>/.claude/plugins/cache/ronica-skills/agentic-team/*/scripts/run pr-merge *)"` to `permissions.allow`, and remove `Bash(gh pr merge:*)` once a `pr-merge` has passed without a prompt and nothing else uses it. End the rule with ` *`: `:*` does not match after a `*` in the path. The rule survives plugin updates.
3. Stop the running pr-manager session and start it again with the usual command (see [A PR manager session](docs/merge.md#a-pr-manager-session)): a running session keeps the old instructions. It takes over from the queue file.

- **Fixed merge rules** (`[merge_rules] enabled = true`): a change to a hold path, or over `max_files` or `max_lines` (both off by default), is held until the owner approves that diff (whitespace counts). The default hold paths are the files that say who approves and what runs: CODEOWNERS, the GitHub workflows, `.gitlab-ci.yml`, `.gitattributes`, git hooks, the settings and hooks of Claude Code, `.mcp.json`, the agentic-team files, and the project's `pr-manager.md`. The newest answer of the owner counts until the merge. Sent back, the change is revised in the same attempt, and is a new question when it returns. New events `held`, `hold-approved`, `merged-past-hold`; request label `agentic-team:hold`. See [Merge rules](docs/merge.md#merge-rules).
- **Edited tests go to a verifier.** With the merge rules on, a change that removes lines from an existing test, deletes one, adds a skip marker to one, or adds or changes test configuration needs a verifier's (or CI's) verdict, whatever the risk of the task: `arrived` hints `run.py verify` and names the files, and `close` refuses a manual passing `--verdict`. The verifier says for each file whether the task's change justifies the edit.
- **New `config.py hold-rate [--last 200]`**: replays the merge rules over the last commits of the target branch and prints how many would have waited for the owner, by rule, and how many would have needed a verifier. Run it before `enabled = true`. It writes nothing.
- **The owner approves a loosening.** A new `MERGE:` line or a looser `[merge_rules]` opens a decision; `STOP` and tighter values apply at once. The approved values are in Taskgraph, not in a file. A `warn` line names a decision about them that `run.py` did not open. New events `orders-changed`, `orders-approved`. Code cannot stop the Manager from answering that decision; `record` says who did.
- **New `run.py pr-merge`**, the one way the pr-manager merges: one request or a batch. It checks the permission, that each task waits for its merge with a passing verdict at that head, the rules for each member's own change, and that a batch holds its members merged in order and nothing else. It settles a crashed launch of a member task first, and keeps `merge_requested` when the host cannot say whether it merged. The next `record` records the task of each member as merged, `merged_by=pr-manager`, though the member's own request stays open or is closed.
- **`record` waits 2 seconds, not 120, for a task that another command holds**, and goes on with the others.
- **Model**: every step keeps its action name in TLC's graph again, the operator's drop of a task with a crashed launch is reachable, and `phase-edges.json` is regenerated (from `phase-pr.cfg` and `phase-hold.cfg` among others, so that Node can read the dumps).
- **Workers and verifiers** cannot edit the standing orders or the config with the file tools (deny rules in their settings). A worker changes an existing test only when its task makes the test wrong, and lists it; a verifier reports an edit that weakens a check as a blocking finding.

## 0.52.0

Upgrading from 0.51.0: install taskgraph 1.29.0 first (`config.py check` refuses an older one; agentic-team now requires `^1.29`). Nothing to migrate. End a Manager that was started before the upgrade and open a new session: the running one calls the old version's `run.py` by its full path.

- **New `run.py prime`: a Manager that can be restarted at any time.** Run it first in a new Manager session, then `record --manager`. It writes the session id as `record --manager` does (and says which id it replaced), then prints, state first and in under 20,000 characters: the session id; each task in flight exactly as `record` prints it (the same events and `next:` steps: `record`'s own per-task code runs with every write held back); the open decisions and asks; in `pr` mode the head and length of the pull-request queue; the time of the previous `record`; and `standing-orders.md` and `manager-orders.md`, each cut at 6,000 characters with its path when longer (the state is cut to fit, never the orders). It writes nothing but the session id: it takes no lock, files and deletes nothing, fetches from no remote and calls no code host. A task for which `record` still has something to write says ``not recorded yet; run `run.py record` ``, one where `record` would act says `record acts here`, and one that cannot be read says why without hiding the others. When Taskgraph cannot be read it still prints the session and the orders. See [Restarting the Manager](docs/operations.md#restarting-the-manager).
- **The compaction hook prints a short fixed text** (read `agents/manager.md`; run `run.py prime` now) in the Manager session, instead of its own summary of the orders and the status. Other sessions still get nothing.
- **One rule for the Manager**, in `agents/manager.md` and the run playbook: an operator instruction that must outlast the conversation goes into `manager-orders.md` in the same turn (a rule that binds workers: a proposed change to the standing orders), and the reason for a plan change goes into the task's notes.
- **Workers and the pr-manager judge, and check only what is needed.** `agents/worker.md` and `agents/pr-manager.md` say that a message from another agent is evidence to weigh, not an order; `agents/worker.md` says to run the tests for the change once while working and the full gate once at the end.
- **A retried command has the effect of one run.** Needs Taskgraph 1.29.0 (`tg result add --key`).
  - `launch`, `round` and `verify` write the `launching` meta before they start a session. After a crash, the next command that changes the task, or `record`, records the session that was started (and never stops it) or clears the mark, instead of starting a second one. A session that cannot be told apart, or a mark under 60 seconds old with nothing to show, refuses the command. A start that failed and left nothing can be run again at once. New events `launching` and `launch-reset`.
  - Worker reports, verifier verdicts, asks and the carried verdict of a round have a result key, so a rerun files one row. A repeated open ask does not use up the ask cap. A rerun of `run.py answer` delivers the answer it filed and did not list.
  - `run.py` writes `merge_requested = {head, by}` before a merge it makes, so a crash before the merge record no longer records `merged_by=operator`; a merge call that fails re-reads the request and records a merge that did happen.

## 0.51.0

Upgrading from 0.50.0: nothing to migrate. Workers launched by 0.50.0 keep the notify step of their brief and still message the Manager until they end; this is harmless, because `run record` reads the same rows. The Manager no longer runs `run.py notify-to` at Start; `notify-to` stays callable for now and goes in a later version; `.agentic-team/manager.addr` stays.

- **`run.py wait` skips two kinds of change and returns on every other.** It skips a new `ack`, `answer`, `steer`, `triage`, `note` or `check OK` result row (and a removed row), and, while a pr-manager is live, a request change that is not `MERGED`, `CLOSED` or (with `[merge] after_rebase`) a new head. A pr-manager is live when `.agentic-team/pr-manager.addr` names a socket that accepts a connection and `claude agents` has a row whose pid is the socket's file name and whose cwd is this repository root, not finished and not waiting on a prompt (a name never counts). The request exclusion applies only to requests on the merge base (`[merge] base`, else the default branch); a request on another base ends `wait` on any change. Sessions, CI runs and decisions end `wait` on any change, as before. The printed lines have the same format.
- **Workers send the Manager no message after a result or an ask.** The `{{NOTIFY}}` step is gone from the brief and from the verifier's revision brief, and the wake line after an ask is gone from MAILBOX; the new row ends `wait`. The `launched` and `verifying` lines no longer end with `; notify <address>`. What replaced it: a `wait` of the Manager's session holds a lock on `.agentic-team/wait.pid` (an operator's `wait` in a terminal does not); `mailbox.py report`, `ask` and `file-verify` (the verifier's verdict and a revision report) post one line to the Manager's inbox socket (`manager.addr`), `task <id> attempt <n> <kind> filed <STATUS>; run record`, only when no `wait` runs; a failed post is silent. A turn of the Manager that leaves work in flight ends with a `wait` running.
- **`wait` reports a row filed between `record` and `wait`.** `record` writes the result row ids it read to `.agentic-team/record-seen.json` (temp file and rename); `wait` takes them as its baseline for result rows, and checks once before its first sleep. A task the file does not list, or a missing file, uses the rows at the start of `wait`. `record-seen` means "read by the last `record`", so an operator's `record` in another terminal counts too. A row filed during the Manager's own turn, between `record` and the next `wait`, may wake it twice (the ring, then the first check of `wait`). A worker kept from before 0.51.0 has an old ctx and gets no ring until relaunched; run `wait` to cover it.
- **pr-manager reports only `ci-failed`, `conflict`, `stuck` and judgement calls.** It stops sending `merged`, `order` and `ready`; a merge ends `wait`, and `record` marks the task merged.
- **New `run.py record --manager`**, the Manager's pickup step: it names this session as the Manager for the compaction hook, replacing an earlier session id. `notify-to` did this before.

## 0.50.0

Upgrading from 0.49.0: remove `[profiles]` and every `profile = ...` key of a tier, `models.overrides` or `models.verifier_by_tier` entry from `.agentic-team.toml` and `.agentic-team.local.toml`; `config.py check` names each one and the file. No data to migrate. Before upgrading, stop every session that runs under another profile: 0.50.0 looks for sessions and transcripts under the Manager's own account only, so a live session there would read as ended. Also finish every task that follows another task's request through `repoint`, or clear its `pr` and `pr_branch` meta: once that request merges, `record` marks the task merged by itself, but while it is open `close` would try to push to the other task's branch.

- **One Manager, one account.** `[profiles]`, the `profile` key of a tier, `launch --profile`, `verify --profile`, `round --profile`, the `"profile"` key of a `sessions` entry, the second `claude agents` read per profile, the `Profile` column of `status`, the `profile` field of `session --json`, and the plugin check of `config.py check` per profile are gone. Every session starts under the Manager's own environment. To move a team to another account, stop its sessions and start a new Manager there.
- **`run.py repoint` is gone**, with the `repointed_*` meta keys, `merged_by=repoint`, `merged_via`, the events `repointed`, `follows`, `target-check`, `kept-open`, `superseded` and `pr-retargeted`, and the host call that closed the old request. To combine requests, combine them by hand, then run `run.py merged <id> --by operator` for each task. `run.py merged` stays.
- **Tasks started under 0.6.0 are no longer recognised.** The `legacy` event, its refusals, and the cleanup of `task-<id>-<n>` folders are gone. A task in progress that lost its `sessions` meta with a local Taskgraph cache is still rebuilt from `claude agents` (`sessions-restored`).
- **The dependency check runs less often.** The Manager starts `agentic-team:dependency-check` only before the launch of a `risk=high` task and of a task that `--depends` on a task not merged yet. `run.py depcheck` is unchanged.
- **`scripts/prose_audit.py` and its test are gone.** `docs/audit/` stays as history.

## 0.49.0

Upgrading from 0.48.0: install taskgraph 1.28.0 first; `config.py check` refuses an older one. The first `tg` command with 1.28.0 rebuilds the Taskgraph database once and keeps a backup (`~/.taskgraph/tasks.db.bak-1.28.0`; see the taskgraph changelog). Upgrade every tool that reads the database together: a `tg` older than 1.28.0 cannot read a dropped task. Tasks that were started only to be abandoned can be reopened and dropped: `tg reopen <id>`, then `run.py drop <id> --why "<one line>"`.

- **New command `run.py drop <id> --why "<one line>"`** ([spec](../taskgraph/docs/design/drop.md)): retires a task that will not be done. A task in progress ends as `abandon` does (live sessions stop; mailbox, verifier folders, scratch, proof, `ci_refs` and the merge gate are cleaned up; the `dropped` line names the worktrees kept and the request left open), and Taskgraph keeps the task as `dropped` with the reason. The drop is written first, so that Taskgraph's own check of the dependents refuses before any session stops. An open task is dropped at once. It refuses, with exit 2, nothing changed and the sessions still running, a task that another task not done or dropped waits for, in any project (Taskgraph's message names them), a stage of a workflow instance (re-plan the instance), a summary or milestone, and a task that is done, dropped already, or merged and not yet done. It queues no operator notice: the operator or the Manager chose it.
- `abandon` keeps its meaning (an attempt failed and may be retried). Its refusal for an open task now points to `run.py drop`.
- **`dropped` counts as closed.** The default listing, `status`, the dependency checks of `launch` and `adopt` (a dropped dependency still blocks, and the refusal says `(dropped)`), the lists of what a task blocks, the maintenance-task check, `stage cancel`, the scratch sweep (`cleanup --scratch` removes the folders of a dropped task) and the Board's open-task read leave dropped tasks out or treat them as finished. `launch` and `adopt` refuse a dropped task. A stage list shows a dropped part, so its instance does not finish.
- `config.py check` refuses taskgraph older than 1.28.0. agentic-team now requires taskgraph `^1.28`.

## 0.48.0

Upgrading from 0.47.0: a project whose role extensions, standing orders or `lessons.md` rows cite `skills/principle-*` paths or `principle-<name>` must change each citation to `principles:<name>`. Install principles 1.3.0 or later. A project role that extends `software-engineer` and cites a Method step by number: steps 4 to 14 are now 3 to 13.

- The three `principle-*` skills moved to the principles plugin as `principles:attack-the-premise`, `principles:encode-lessons-in-structure` and `principles:no-compat-layers`. The old names are gone, with no aliases. Briefs and the Manager load them by name with the Skill tool.
- The `software-engineer` role loads `principles:clean-code`. Its comment rule (Method step 3) moved into that skill; Review item 6 now points to it.

## 0.47.0

Upgrading from 0.46.0: install taskgraph 1.27.0 or later first; `config.py check` refuses an older one. No data to migrate.

- **One read and grouped writes per command** ([spec](docs/design/board-snapshot-apply.md)): `run.py` reaches Taskgraph through the Board (`scripts/board.py`). A command reads the project once with `tg snapshot` (open and in-progress tasks in full, done tasks as slim rows), reads its own writes from memory, and sends its writes with `tg apply` before each outside effect (spawn, stop, git push or merge, host calls, sockets, files another process reads), when a lock is released, and when the command ends or fails. tg processes per command, before and after: launch 8 → 3, local close 14 → 4, decide 9 → 4, record with one task 13 → 4, status 5 → 2. The agentic-team suite uses about 38% less CPU.
- **Guards on read-modify-write values**: `sessions`, `mailbox`, `mailbox_ids`, `ci_refs` and `rounds` are written only if they still hold what the command read. A guard that fails drops that write and every write grouped with it (`start` with its attempt record; a merge's phase, gate clear and done), sends the rest, and exits 6 with a `conflict:` message that names what was dropped. A command whose first write conflicts restarts once from a new read; after any write it does not.
- Every writer of those keys holds the task lock; `record` now takes it to fill session usage and ids, and skips when the lock is busy.
- A done task read as a slim row raises when code reads a meta key it does not carry or its results, so a gap fails a test instead of reading as absent.
- Model: `model/board/` checks the protocol with TLC (no lost update, no double start, no effect with writes queued, no row filed twice, no restart after a write, a started task has its attempt); regress configs keep each earlier behaviour that broke a rule.

## 0.46.0

Upgrading from 0.45.0: nothing to migrate; the default keeps `task-<id>`.

- **`[merge] branch`**: the pattern of the remote branch that `close` pushes and opens the request from, in `pr` mode. Placeholders: `{id}` (required) and `{slug}` (the task title, lowercase ASCII, at most 40 characters). Example: `feat/{id}-{slug}` gives `feat/12-fix-login-timeout`. The local worktree branch `worktree-task-<id>` keeps its name.
- A task keeps the branch its request was opened from (meta `pr_branch`): a later change of the pattern or the title renames no open request. One function, `request_branch()` in `run.py`, gives the name to every caller.
- `config.py check` refuses a pattern without `{id}`, with another placeholder, with `{id}` and `{slug}` side by side (task 1 "2x" and task 12 "x" would share `12x`), or that is not a valid branch name for any slug (a `.lock` part, for example). Before it writes the verdict or stops a session, `close` refuses a name that `git check-ref-format --branch` rejects, the target branch, a path above or below the target (`main/12` with target `main`), or a name inside `[verify] ci_ref_prefix`.

## 0.45.0

Upgrading from 0.44.0: nothing to migrate. A ready task that lacks GOAL, ACCEPTANCE, SCOPE or VERIFY now shows under `needs-refine`, not `ready`.

- **One readiness check** (#200): `readiness()` in `run.py` names what a task lacks (GOAL, ACCEPTANCE, SCOPE, VERIFY) with the command that adds each. `launch`, `verify` and `revise` call it before any side effect, next to the dependency checks. Before, the "not scoped" refusal came from `render`: on a retry, after `launch` had stopped idle sessions and committed the WIP; on `verify --again`, after the over verifier was stopped. `revise` did not check at all, so the worker resumed on a brief without the missing item. A refused launch, verify or revise now changes nothing, and `launch --dry-run` gives the same refusal. One order changes: launch now refuses an unscoped task before it repairs the record of a live session that an earlier launch started and did not record.
- **`needs-refine`**: `record` splits the tasks Taskgraph shows as ready into `ready` (they pass the check) and one `needs-refine #<id>` line per task that fails it, with the missing items and the commands in `next`. The event is new. `status` marks such a task `(needs refine)` in its Ready table.
- **Skeleton tasks**: the plan playbook says a task that will not launch soon gets a title, a why sentence, goal-level `- [ ]` lines, dependencies, estimate, risk and tier, and no SCOPE, VERIFY, line numbers, counts or commit ids. The Manager fills them in on the current base when the dependencies are merged and a slot is about to free up; the run playbook says what to do with a `needs-refine` line.
- Model: `fault = "unready"` in `Lifecycle.tla` (refused in `EarlyChecks`, by verify and by revise), and `regress-unready.cfg`, which puts the refusal back after the stopped-idle stops and must break `StoppedIdleNeverRefuses`.

## 0.44.0

Upgrading from 0.43.0: nothing to migrate; the advisor stays off until `[advisor] mode` is set.

- **Advisor** ([design/advisor.md](docs/design/advisor.md)): an optional second opinion from a stronger model before a session commits to an approach, at four points: a second failed fix round (`premise-hint`), a re-plan, a one-way door (`risk=high`) and retro proposals. `[advisor] mode` is `off` (default), `builtin` or `agent`; `[advisor] model` is `opus` by default.
- `builtin`: worker and verifier sessions start with `--advisor <model>`, and the brief of a premise round and of a `risk=high` task has an `ADVISOR` line. For a gateway or cloud that has no advisor tool, use `agent`.
- `agent`: the new `agentic-team:advisor` subagent (read-only), `run.py advisor-brief <id> --point <n>` (an index brief into the full record, with the transcript paths) and `run.py advise <id> --point <n> --file <answer>` (checks `Verdict:`, `Deciding fact:`, `Evidence:` and files a `check` row of author `advisor`). The `advised` event is new.
- `config.py check` refuses an unknown mode and an empty model, and notes that a `builtin` advisor must rank at or above each tier's model.

## 0.43.0

Upgrading from 0.42.0: nothing to migrate; the update installs `principles` 1.2.0.

- **One-way doors** (`principles:one-way-door`): the plan playbook sets `risk=high` when a task crosses a one-way door, so it gets the separate verifier and the blast-radius step; one-way doors outside the grant reach the operator; the spec stage labels each decision one-way or two-way, with a rehearsal and rollback plan for each one-way door; a verifier files a long-term concern about a revertible change on a non-`risk=high` task as `nonblocking`, never a correctness defect.

- The architect role loads `principles:redesign-from-first-principles`: a new requirement on an existing design is designed as if known from the start, and delivered through the spec's phase table. Coders keep the minimal-diff rule.
- agentic-team now requires `principles` ^1.2.

## 0.42.0

Upgrading from 0.41.0: nothing to migrate.

- **A code verifier gets its base commit as a git worktree, not an export.** Before the verifier session starts, `run.py verify` runs `git worktree add --detach` at the base commit, in `.agentic-team-scratch/base` of the verifier's own worktree, or in `<run dir>/scratch/<session>/base` for a verifier in the task worktree. Base-side checks that call git (for example a check script that stamps the commit) now run. The brief no longer tells the verifier to run `git archive | tar`; it names the folder and says to install untracked dependencies there. A rerun ends in the same state: an earlier worktree, stale registration or folder at that path goes first.
- **Fallback.** When `git worktree add` fails, the new event `base-fallback` says why, and the brief for that run keeps the old `git archive` text.
- **Cleanup.** `run.py` removes the base worktree (`git worktree remove --force`, then `git worktree prune`) wherever it removes the verifier's folder or scratch: at a merge or sweep, at `abandon`, and with `run.py cleanup --scratch --apply`. `merge.remove_worktrees = false` keeps it. The small files kept in `archive/scratch/<session>` never come from `base/`.

## 0.41.0

Upgrading from 0.40.0: install the `principles` plugin, then update your project's citations of the moved skills.

- **The generic principle and method skills moved to the new `principles` plugin (1.0.0).** `why`, `how`, `blast-radius`, and the principles `prove-it-works`, `explain-the-number`, `long-term-right`, `foundational-thinking`, `make-operations-idempotent`, `exhaust-the-design-space` and `decision-forks` (before: `principle-<name>`) are now `principles:<name>`. They are model-invocable in any session, and their wording no longer refers to the Manager, workers or `run.py`. agentic-team declares `principles` (`^1.0`) as a dependency in `plugin.json`.
- **Briefs, roles and agents load them by name with the Skill tool,** not by file path: a plugin cannot read another plugin's install path. The `risk=high` verifier brief says `Load principles:blast-radius with the Skill tool` and gives the `Ran:` line format; roles that use a principle list it in `skills:`, so a skill that does not load is reported under `Deviations:`. The notes that only make sense here moved into `agents/manager.md` (the autonomy grant, `--long-term` on a decision card) and `agents/worker.md`.
- **Stay in agentic-team and are still read by path:** `principle-attack-the-premise`, `principle-no-compat-layers`, `principle-encode-lessons-in-structure` and `standing-orders`.
- **Tests** check that every `principles:<name>` named in the plugin exists, that no file names a moved skill by its old path or name, and that `plugin.json` declares a range that `plugins/principles` satisfies.

Upgrade notes:

- `claude plugin update agentic-team` installs `principles` for you on Claude Code v2.1.319 or later. On an earlier version, run `/reload-plugins` or `claude plugin install principles@ronica-skills`.
- A project whose role extensions, standing orders or `lessons.md` rows cite `skills/principle-*` paths, or cite a moved skill by its old name (`why`, `how`, `blast-radius`, `principle-decision-forks` and the others), must change each citation to `principles:<name>`. There are no compatibility aliases: the old names are gone, in line with `principle-no-compat-layers`.

## 0.40.0

Upgrading from 0.39.0: nothing to migrate.

- **Principle `make-operations-idempotent`** (from pstack): a state change reaches the same end state however often it runs and wherever the last run stopped; leftovers look stale to the next run. The software-engineer role (step 10) and the architect role (step 5) name it.
- **Principle `exhaust-the-design-space`** (from pstack): a design choice with no precedent gets 2 or 3 competing prototypes compared side by side before one is picked. The architect role (step 2) and the ux-designer role (step 3, review item 5) name it.
- **Skill `blast-radius`** (from pstack): find what a change breaks outside its diff and prove the one fact it is safe because of by running real code. A `risk=high` task's verifier brief adds it; the verifier reports `blast-radius: <fact>: level <n>: ...` under `Ran:`, and a confirmed risk is `blocking[behaviour]`.

## 0.39.0

Upgrading from 0.38.0: nothing to migrate.

- **Principle `foundational-thinking`** (from pstack): settle the data shape before the logic, isolate state that concurrent actors share, and plan the tasks every later task needs first. The Manager's principles table and the plan playbook (step 3) order scaffold tasks first; the architect role defines core types with their access patterns before interfaces, and its review checks them; the software-engineer role settles a new type, table, file format or shared state before the logic.

## 0.38.0

Upgrading from 0.37.0: nothing to migrate. A `code` worker's `PASS` now needs a `Proof:` field; workers that are running keep their old brief. Implements [the structure, proof and prose spec](docs/design/structure-evidence-prose.md).

- **Structure first.** The encode-lessons ladder, the retro and the Manager's Standing orders put structure above a check; `lessons.md` Level `structure` has no warn period and is proven by a negative fixture of each past case.
- **`Proof:` report field**: 1 to 3 artifacts a reviewer opens first; `check-report --proof` requires it for a `code` PASS; files go in `.agentic-team/proof/task-<id>-<attempt>/`; weak proof is `blocking[evidence]`; the verdict comment and the session provider carry it.
- **Prose audit.** `scripts/prose_audit.py`, `docs/audit/prose-audit-2026-12.md`; enforced and restated lines deleted (worker.md 4,920 -> 4,366 words; manager.md 3,077 -> 2,884; run.md 5,238 -> 5,082; the spec's targets were -25%, -15% and -20%, and the deletion criteria reached less); `tests/test_prose_budget.py` caps the size.

taskgraph-app 1.0.3: Live shows a worker session's Proof (links for `https://`, file names for paths, nothing embedded); `#/live/<id>` shows one task in any state.

## 0.37.0

Upgrading from 0.36.2: copy `templates/lessons.md` to `.claude/agentic-team/lessons.md` (the rule to enforcer table; setup does it for a new project), and set `[compat] external_users = true` in a project with external users (a published package, a CLI or file formats that others use). Nothing else needs migrating. The first `record` after the upgrade writes `.agentic-team/last-retro` and, in a project with a verify skill, `.agentic-team/last-maintenance-verify-skill`: the intervals start then, so `retro-due` and `maintenance-due` come 30 days later, not at once. Implements [the pstack adoptions spec](docs/design/pstack-adoptions.md).

- **Lessons retro.** `run.py lessons [--since] [--json] [--mark]` groups the recorded mistakes into classes (two cases from two tasks make a class) with no model, and reports the status of each class's enforcer (a case counts from 00:00 of the `Since` date, or of the day a check armed, in `sessions.timezone`; free-prose deviations and a `found:` that is no path are no cases, and `found:` groups by the first two directory segments) in `.claude/agentic-team/lessons.md`: `new`, `enforced`, `recurred`, `declined`, `withdrawn` and `warn-period`. The new `retro` playbook proposes one enforcer for each class at the strongest level that works, as one batch of at most 5 decision cards (default A, a 3-day deadline); each answered card is one task. `record` prints `retro-due` after `[maintenance] lessons_days` (30). The Manager's Standing orders section now says: a check first, a role or worker rule next, a standing order last. Principle `encode-lessons-in-structure`.
- **A new check is warn-only for 14 days** (`[lessons] warn_days`; the `Warn until` column of the table). A failure is a `lesson-warn:` follow-up and blocks nothing: the brief passes a `report.checks` command to `check-report` as `--warn-check`/`--warn-class` (a failure never refuses the `PASS`, but the report needs the line the command prints), a `verify-line` row carries a warn note in VERIFY, a `verify-skill` Check is listed as warn-only to the verifier. A plugin release that adds a refusal for a retro adds its warn-only date and a test with it (none ships yet). `record` prints `lesson-warn` once for each new line and, on the date, `lesson-armed` once; from that date the check blocks by itself. The warn-only or armed split is frozen in the attempt's context file at launch, as its brief is, so a check that arms mid-attempt applies from the next launch. The owner extends by editing the cell; a `withdrawn` row stops being read (its `Since` is the withdrawal date). A check whose row cannot be read (a `|` in a command without the `\|` escape, an unknown Level) stays warn-only, and `record` prints the row's warning once. `lessons` lists each warn-period hit with how its attempt ended (`passed review`, `failed review`, `open`); nothing blocked, so the Manager judges each hit, and proposes adjusting or withdrawing the check only when it judges hits wrong. `config.py check` and `lessons` warn about a check row whose command is not in `[report]`.
- **attack-the-premise.** After two `verify-failed` rows of one task on the same blocking category (not `uncategorised`), or two worker `ISSUES` reports, `record` prints `premise-hint`. While it is open, `launch` and `revise` refuse (exit 2) unless given `--premise "<sentence>"` or `--no-premise "<why>"`; they write meta `premise` and `premise_for`. A fresh attempt's brief gets a PREMISE line and `--require-ran premise:`; a revision's finding steer starts with `P0: premise: ...`, which the ack must name like each `F<n>`. Principle `attack-the-premise`.
- **`refactor` workflow and the `pin` stage type** (`spec? -> pin -> impl* -> test`): a characterization test and a caller census first, then one `impl` part for each caller wave, the last of which deletes the old API. A stage type with `acceptance` lines of its own that is not a design stage (`pin`) gets them in its task, instead of the instance's. `change` no longer lists renames. Principle `no-compat-layers`; `[compat] external_users` (default `false`) adds a COMPAT line to code briefs, and setup sets it to `true` when the repository shows a published package.
- **Project verify skill.** Setup seeds `.claude/skills/verify/features/` (one file for each top feature) and runs the skill once from start to finish; the code skeleton has a `## Features` section. With the skill present, `record` prints `maintenance-due verify-skill` every `[maintenance] verify_skill_days` (30), with the `run.py add` that creates the monthly task from `templates/maintenance-verify-skill.md`. `run.py add` takes `--notes-file`.
- **Worker rules.** The worker and the software-engineer role gain: test behaviour through the public interface and judge each test with two imagined edits; ask whether the triggering state is legitimate before adding a guard, and propose the cheap always-on signal; a sweep ships its codemod; a bug fix names its introducing commit (`Ran: introduced:`). `plan.md`, the `fix` and `hotfix` workflows and the architect role say the same where they scope the work. Method skills `why` (answer from the commit record) and `how` (build the mental model of a large area with one read-only subagent).
- **Scoped standing orders** (closes [#147](https://github.com/ronicayu/ronica-skills/issues/147)). The new method skill `standing-orders` sets the line format, `N. [scope] <imperative>, because <reason>. (<source>, <YYYY-MM-DD>)`, and the rules: add an order only when no check or role rule fits, repeat nothing that `worker.md`, a role or the config says, one rule for each order, no history, a replacement deletes the old order, prune at every retro (step 6 of the `retro` playbook), about 40 lines for one brief. A brief, a verifier brief included, now holds only the orders whose scope (`all`, `code`, `design-doc`, `schema`, `paths:<glob>`, `role:<name>`) matches its verify kind, SCOPE paths and role, with a line that says `n of m orders apply`. A line with no scope tag goes to every brief, so a project that adds no tag sees no change; `STOP:` and `MERGE:` are unchanged. `config.py check` warns (never fails) about orders with no scope, no source and date, over several lines, near-duplicates of `worker.md` or a role, and a brief over the budget: one summary line and up to 3 examples. `templates/standing-orders.md` shows the format.
- **Shorter roles.** The software-engineer and architect roles use established terms (why-comments, fail-to-pass black-box tests, test behaviour not implementation, minimal diff, trust boundaries, Chesterton's fence) instead of spelled-out sentences, so the new lines fit and `ROLE_WORDS_MAX` stays 600. The explicit list of forbidden workarounds stays spelled out.
- New events `premise-hint`, `lesson-warn`, `lesson-armed`, `retro-due`, `maintenance-due`; `lessons` command; follow-up label `lesson-warn`; meta keys `premise`, `premise_for`, `lesson_class`, `maintenance`; config sections `[compat]`, `[maintenance]`, `[lessons]`. `docs/operations.md` has a new "Lessons retro" section.

## 0.36.2

Upgrading from 0.36.1: nothing to do.

- **New principles `prove-it-works` and `explain-the-number`** (from pstack). `prove-it-works`: check the real artifact before calling anything done or stating it as a fact, suspect how you looked before the system, report a check that could not run as `inconclusive`, and check an inherited claim that no record backs. `explain-the-number`: before trusting or reporting a measured number, name what limits it, rule out other readings, and keep the run count and spread with it. They are in the Manager's principle table, its Start pickup step and the report playbook; the worker's Verify rule adds the observation, `inconclusive` and number lines; the code verifier treats the worker's report as a claim and a number without its context as a finding when ACCEPTANCE depends on it.
- **The long-term-right principle covers every decision**, not only those put to the operator. A Manager, worker or verifier that chooses between options takes the long-term-right one, and writes `Long-term right: <option>, because <reason>` where its work is recorded when that choice costs more now. A decision for the operator still carries the line as `--long-term`. Changed: `skills/principle-long-term-right/SKILL.md` and its row in `agents/manager.md`.

## 0.36.1

Upgrading from 0.36.0: nothing to do. Managers that run now keep their old prompt; `run.py add` answers them with the new refusal and the fix.

- **`run.py add --type decision --meta decider=operator` refuses a decision with no description.** It needs `--context-file <file>` (a Markdown subset), `--notes "<text>"`, or meta `context`; blank text does not count. I chose a refusal, not a warning: a card with no text under its question is the defect, a warning would be read once and then every later card would have it too, and the refusal lists the missing field and an example in the same call, as for the other card fields, so a running Manager fixes the call and repeats it. The hints `run.py` prints (`asked`, `blocked`) name `--context-file`. A workflow approval decision and a `decider=manager` decision are not checked. The Taskgraph app 1.0.2 shows the description under the title of the card: `context`, else the notes.
- `agents/manager.md` and `playbooks/run.md` say what a description holds and that `add` needs one.

## 0.36.0

Upgrading from 0.35.0. Nothing needs migrating: the next `run.py` call rewrites the registration. The Live and Decisions views now come from the Taskgraph app (`apps/taskgraph-app/`), which needs Taskgraph 1.26.0 or later; see its README to install it.

- **The provider registration carries `taskgraph_config`.** When `tg` finds a `.taskgraph.toml` from the project root (`$TASKGRAPH_CONFIG`, a parent folder, or the main checkout of a worktree) and that file has a `[projects."<project>"]` table for the project, `run.py` writes its absolute path into `~/.taskgraph/providers/<project>.json`, and rewrites the file on the next command when the path appears or goes away. The app reads the projects that file lists (GitHub projects, from their caches) and runs `session` and `decide` for them with that `TASKGRAPH_CONFIG`.
- **`config.py check` follows the app.** It no longer looks for Taskgraph's `tgserve` folder. It still fails when `tg start` has no `--if-open` (`run.py decide` needs it). New warning, which does not fail the check: `tg` has no `version` command or reports a contract other than 1 (update Taskgraph), or `tg --json version` fails for another reason. The probe runs on a scratch database with no config, so it creates no database and refreshes no GitHub cache. New note: the app is not installed (`~/.taskgraph/app/current` is missing), so Live and Decisions are not shown.
- **`test_serve_integration.py` moved** to the app's end-to-end test (`apps/taskgraph-app/tests/test_e2e.py`), which runs the real `run.py` from this plugin against the app.

## 0.35.0

Upgrading from 0.34.2. The Live and Decisions views of the Taskgraph page need Taskgraph 1.25.0 or later, which reads the provider file and calls `session` and `decide`; every command works without it, and `config.py check` warns when the installed Taskgraph is older. Decisions that are open when you upgrade need a look, see "Decisions made before 0.35.0" below; nothing else needs migrating. Implements the agentic-team part of phases 1 and 2 of [the session view and decisions spec](docs/design/session-view-and-decisions.md).

- **`run.py` registers itself with Taskgraph.** On any command whose run directory exists (not in a dry run) it writes `~/.taskgraph/providers/<project>.json` (`$TASKGRAPH_PROVIDERS` names another folder; mode 0600) when the file is missing or names other paths than the running script: the absolute path of this plugin copy's `scripts/run`, as the `sessions` command (`session --json`) and the `decide` command. A plugin upgrade rewrites the paths at the next call.
- **New command `run.py session --json`**, the session provider: a JSON request on stdin (`tasks`, `tail`, `max_chars`), a JSON reply on stdout with each task's sessions across attempts and verifiers. Each has a status (`ended`, `ghost`, `waiting_prompt`, `waiting_answer`, `stuck`, `busy`, `quiet`, `idle`), the `waitingFor` text, the model, the times, and the tail of its local transcript (a session with no local file shows its status only). The tail is read from the end of the file in 64 KiB blocks, at most 2 MiB, with tool calls collapsed to one line and results cut. Tokens, keys, `.env` values and the patterns of the new `[view] redact` are replaced before anything leaves. The Manager's own session is left out. New script `scripts/transcript_tail.py`.
- **New command `run.py decide <id>`**, the one path for the answer of an operator decision, whether it comes from the Taskgraph page, from the Manager on the owner's word, or from the deadline default. It takes `locks/decision-<id>.lock`, reads the decision again, adds a `decision` result row (the lowest row id wins), writes the meta and notes, runs `tg done`, and only then rings the Manager's inbox socket. A second answer gets exit 3 and the winner; an answer after the default gets exit 5; a decision closed meanwhile gets exit 4. `--override` files a late answer as an `OVERRIDE` row. `--custom-file` takes the owner's own words: the decision does not close, it waits as `needs re-plan` and keeps its tasks blocked until the Manager runs `decide <id> --replanned --note-file <plan>`, which only the Manager's own session may do. A failed `tg done` after the row leaves the row in place; the next `record` finishes it. `--by` only authorizes (a login must be listed in `~/.taskgraph/serve.toml` for `--via page`) and is never stored.
- **`add` checks an operator decision.** `run.py add ... --type decision --meta decider=operator` now needs 2 to 6 `--option KEY=LABEL` (and optional `--detail KEY=TEXT`), `--recommend`, `--default` (an option key or `hold`), `--long-term "<option>, because <reason>"` and `--due-at` (not for `hold`); `--context-file` is optional. They are stored as meta `options`, `recommended`, `default`, `long_term`, `due_at`, `decide_by`, `context`, which the Taskgraph card shows. A workflow approval decision is not checked. The `decision` notice carries the label of the default and the deadline, and, with the new `[view] page_url`, the link to the card.
- **`record` picks up answers.** It prints `decided #<id>: <choice> "<label>" (operator via page)` once for each answer it did not print (meta `decided_seen`); a custom answer prints `... — needs re-plan` with its text, and every drain then prints `decision #<id>: needs re-plan since <time>; blocks ...` until `decision-replanned`. Also `decision-override`, `decision-repaired`, `decision-closed-unanswered` (a decision with options closed by a bare `tg done`) and `decision-defaulted`. **`record` now applies the deadline default of every open operator decision** whose `default` is not `hold`, through `decide` (before, only workflow approvals had one; `approve_due` now goes through `decide` too and files a `DEFAULTED` row). A decision from before the card fields (no `options`, no `due_at`) with a free-text `default` is **not** applied: see below.
- **Decisions made before 0.35.0.** An operator decision that is open at the upgrade has no card fields: its `default` is free text that only the Manager can read. `record` no longer applies such a default (it applies defaults only to decisions with `options` or a `due_at`); when its deadline (`--due` or `decide_by`) has passed it prints one `warn` line per decision (meta `legacy_default_warned` marks it) that says to answer it as before, in the Manager session, with `tg edit --notes` and `tg done`. The Taskgraph page shows such a decision read-only (`read_only: "legacy"`) with that hint, not as a card that only takes an own answer. `record` does not report old decisions as closed with no answer. Decisions with a `default` that is an option key, made with the new `add`, are unaffected.
- **The Manager answers through `decide`.** `agents/manager.md` (Escalation) and `playbooks/run.md` (step 2) write decisions in the new form, never answer one with a bare `tg done`, and name the new lines. `run answer --decision` pastes the chosen option, its label and its note (for a custom answer, the owner's text and then the plan), not the whole notes.
- **What the page reads.** The `session` reply has a top-level `manager` (`online`: the inbox socket accepts a connection; `workers`: the sessions that have not ended; `last_drain`: null), and a `waiting_answer` session has `ask` and `decision` as plain ids. `decide` writes meta `decided_delivery` after the doorbell, for the page's History, and a refused identity carries `"reason": "identity"` (the page answers 403). `add` writes meta `asked_by` (`{"session": "manager"}`, with `ask` when meta `ask` is given) for the card's Asked by line. Checked end to end against `tg serve` by the new `tests/test_serve_integration.py`.
- New config table `[view]`: `page_url`, `redact`. New events `decide`, `decided`, `decision-defaulted`, `decision-repaired`, `decision-override`, `decision-replanned`, `decision-closed-unanswered`; the `decision` event also lists a decision that waits for its re-plan. New result kind `decision` (statuses `DECIDED`, `DEFAULTED`, `OVERRIDE`, `REPLANNED`) and meta keys `options`, `recommended`, `long_term`, `context`, `decided_*`, `needs_replan`, `replanned_*`.
- **Five fixes from the TLA+ model of the decision lifecycle** (`model/decision/`, TLC found each as a counterexample to the first design): (1) `tg serve` reads the decision again after a failed or timed-out `decide`, so the page never says "Not recorded" when a row won (Taskgraph); (2) `answer --decision` pastes the winning row, not the `decided_choice` meta, and works before step 6 has run; (3) a custom answer starts the decision with the new `tg start --if-open` (Taskgraph 1.25.0), so a bare `tg done` between the row and the start is no longer undone; (4) the repair finishes the step of the newest row, so it never closes a custom winner, and a `--replanned` call that was cut short is completed; (5) `--replanned` is refused unless `needs_replan` holds, the winner is a custom row and no `REPLANNED` row exists.
- Docs: [operations.md](docs/operations.md#decisions-and-the-session-view), [messaging.md](docs/messaging.md) (the decision doorbell), [roles-and-briefs.md](docs/roles-and-briefs.md) and [reference.md](docs/reference.md).

## 0.34.2

Upgrading from 0.34.1. Best with Taskgraph 1.24.0.

- **`launch` reads its task fresh** (`tg show --fresh`). On the GitHub backend with Taskgraph 1.24.0 this re-reads the task's dependencies, which the faster refresh no longer sees within `cache_ttl` when they were added on another machine or in the GitHub UI; a task that gained an unfinished blocker is refused before any session starts. With an older Taskgraph, `--fresh` makes a full refresh at each launch, which is correct but slower on large projects.

## 0.34.1

Upgrading from 0.34.0. From issue #163: the scratch folder of an in-task verifier was never removed (about 1.2 GB per verify). To clear what has built up, run `run.py cleanup --scratch` to see the folders and their sizes, then `run.py cleanup --scratch --apply` to delete them.

- **`run.py` removes the scratch folder of an in-task verifier.** `<run dir>/scratch/<session>` is removed when the task's worktree is removed (the merge cleanup and the sweep of a merged task) and at `abandon`. Before it deletes the folder, `run.py` moves the `.log`, `.xml`, `.json`, `.txt` and `.md` files under 1 MB (10 MB in all, the ones nearest the top first) to `<run dir>/archive/scratch/<session>/`. Only folders named `verify-<id>-<n>` of the task are touched. A failure is one `kept` line. With `merge.remove_worktrees = false` the folders stay.
- **New command `run.py cleanup --scratch [--older-than DAYS] [--apply]`.** Without `--apply` it lists the folders of done or abandoned tasks (`--older-than` adds the old ones) with their sizes and deletes nothing; `--apply` deletes them and keeps the small files. A task with a running session, or in progress and not closed, is never touched. New event: `scratch`.
- **The brief says what happens.** The verifier brief for the task worktree no longer says `run` removes the export "with the worktree": it names the folder `run` removes after the worktree and the archive folder that keeps the small files.
- Docs: [operations.md](docs/operations.md) lists `scratch/` and `archive/scratch/` in the run directory and describes the cleanup.

## 0.34.0

Upgrading from 0.33.5. Nothing to migrate. Requested by the operator: a question put to the operator always says which choice is right in the long term.

- **New principle `long-term-right`** (skill (since 0.41.0 `principles:long-term-right`)). Every decision that goes to the operator gets a `Long-term right:` line: which option is right in the long term, why, and what it costs now. The line is kept separate from `Default:` (what happens if nobody answers), and when the two differ it says why. If neither option is clearly better it says `either` and names the fact that would decide. A clear long-term choice that the operator is not required to make is still decided by the Manager under `decision-forks`; this principle does not make the Manager ask more often.
- The Manager's decision template (Escalation in `agents/manager.md`) and the `asked` step of the run playbook now include the line. A worker's ask that becomes an operator decision gets the Manager's own `Long-term right:` line.

## 0.33.5

Upgrading from 0.33.4. From the honest-router pr-manager trial (`run close` of a rebase round could not publish).

- **Pushes of a task branch run in the task's worktree.** `Host.push` ran `git push` in the main checkout. A project's pre-push hook that keeps worktree-local state (a stamp in `$(git rev-parse --git-dir)`) never matched there, so its full check ran against the operator's uncommitted edits and refused the push. `close`, `verify --ci-ref`, a local catch-up rebase and `round --cancel` now push from `.claude/worktrees/task-<id>` when it is a worktree of this repository (its top level is that folder, same git common dir), its `HEAD` is the commit being pushed and it has no change to tracked files; else from the root.
- **A push counts only when the server acknowledged the ref.** When a long pre-push hook outlives the SSH connection, git exits 0 with nothing pushed. `run.py` now pushes with `--porcelain` and treats a push without a ref status line for the branch as failed: `push-failed ... git exited 0 but no ref status for task-1 (a dropped connection during a long pre-push hook?)`.
- **A remote branch that already holds the head is accepted.** When the push with the lease fails and the remote branch is already at the head being published (pushed by hand from the worktree, or landed before the connection dropped), `run.py` records `pushed` and says `<sha> is already on origin/task-<id>`; `close` then reads the request and goes on. It no longer reports `push-refused` ("someone else pushed") for a remote that sits at exactly its own commit, whether or not the head is the same change as the old `pushed`.
- Docs: [merge.md](docs/merge.md) says where pushes run and how to keep SSH alive during a long hook.

## 0.33.4

Upgrading from 0.33.3. Needs Taskgraph 1.23.0 or later (`config.py check` fails without `tg settle`); upgrade Taskgraph first. From the honest-router Manager: a milestone whose dependencies were all done stayed open on GitHub.

- **`record` reports settled milestones.** Once per drain, after the merges it records, `record` runs `tg settle`. A milestone or summary whose dependencies or children are all done is stored as done (on GitHub its issue closes, with one comment that lists what completed it): one `milestone-done` line for each. One that settle closed and that has open work again is reopened: `milestone-reopened`; a milestone a person closed is never reopened. Only the lines of the run's own project print. When a milestone closes while open tasks of its project have no parent and block nothing, one `warn` line names them (at most 10). A failed `tg settle` is one `warn` line and never stops `record`.
- **`run.py`'s own `tg` calls do not settle after each write** (`TASKGRAPH_SETTLE=manual`), so the milestone that a merge completes is settled and reported by the next `record`. The Manager's own direct `tg` writes still settle automatically.
- **First write with Taskgraph 1.23.0.** The first write settles every milestone and summary that is already derived done, in all projects of the store; on GitHub each gets an issue close and a comment. Run `tg settle --dry-run` first to see the list.

## 0.33.3

Upgrading from 0.33.2. From the honest-router trial.

- **A session stuck without a permission prompt is no longer reported as one.** When `claude agents` shows a session as `blocked` with no `waitingFor`, no tool step was refused (in the trial the CLI was looping on "Checking for updates…"). `record` still stops it and files BLOCKED, but the row now says `Waiting for: no prompt recorded (state blocked, status <status>)`, the `stuck` line says `(blocked, no prompt)`, and the next step says to look at the last output and fix the cause on the machine, instead of telling you to remove a permission need. A real prompt keeps the old wording.

## 0.33.2

Upgrading from 0.33.1. From the honest-router pr-manager trial.

- **A worker never merges or opens a request.** A worker followed the repository's CLAUDE.md ("squash merge when CI is green"), ran `gh pr merge` before its verifier had filed PASS, and `close` then opened a second request for the same head. `agents/worker.md` now says up front that a worker or verifier never runs `git push`, `gh pr create|ready|merge|close|edit|comment`, `gh pr update-branch`, a `glab mr` write or `gh run rerun|cancel`, whatever the repository's own docs say.
- **`close` and `verify` (ci mode) refuse to publish a head the target already holds.** Before the first publish of a task (no `pushed` and no `pr` meta), `run.py` fetches the target and proves the head is in it: the head is an ancestor of the target, or merging it into the target leaves the target's tree unchanged (a squash or rebase merge). A patch match on the top commit alone does not count. If the target holds the head, nothing is pushed and no request is opened; the refusal says `run.py merged <id> --by operator` records the merge (after `close` first, when the task has no verdict yet).

## 0.33.1

Upgrading from 0.33.0. From the first pr-manager trial (honest-router).

- **pr-manager judges only current runs.** A request is judged only by a CI run on its current head, made against the current target. A request that is `BEHIND`, or whose newest run started before its last update, has no result yet; the agent never orders, merges or reruns on such a stale run. In the trial it judged queued requests by runs on old heads until the project file said so.
- **A pr-manager session can end on its own.** When the Manager's send to `.agentic-team/pr-manager.addr` fails, the Manager starts a new session with the same command and tells the operator; the new session takes the queue over from `.agentic-team/pr-queue.md`.

## 0.33.0

Upgrading from 0.32.0. Nothing changes unless a project starts the new agent.

- **New agent `agentic-team:pr-manager`** (model `haiku`): an optional background session that runs the merge queue on GitHub. It queues only verified agentic-team requests, keeps one ready request at the head and the rest as drafts, readies the head before it rebases it, merges on green CI only the head it pinned (the verified head or its own catch-up of it), holds a failed request until the Manager sends `ready` again, tells working-job failures from summary-job and cleanup failures, cancels only draft `pull_request` runs, and reports `merged`, `ci-failed`, `conflict` and `stuck` to the Manager. It orders the queue by its own judgement and keeps its state in `.agentic-team/pr-queue.md`. Project rules go in `.claude/agentic-team/pr-manager.md`. The CI workflow needs `ready_for_review` in its trigger, heavy jobs that skip drafts, and a per-request concurrency group. Batching is not in the agent; docs/merge.md says how a project adds it with `run.py repoint`. No `run.py` change: `record` records its merges. See [A PR manager session](docs/merge.md#a-pr-manager-session).

## 0.32.0

Upgrading from 0.31.1.

- **Two new roles: `product-manager` and `ux-designer`.** `product-manager` writes PRDs, scope and acceptance criteria, and task breakdowns; `ux-designer` writes user flows, screens with every state, copy and accessibility notes. Each has a Method for the worker and a Review for the verifier, and a default document structure that a project template replaces. The design-doc verifier now takes a role's own structure, or a template in ACCEPTANCE, in place of its default completeness list. Neither lists a skill: the plugin does not manage skills. A project adds its own PRD or UX skill with an extending role (see [Extending a role](docs/roles-and-briefs.md#extending-a-role)).
- **The workflow stages `prd` and `ux` use the new roles** instead of `architect`. Stage tasks that already exist keep the role they were created with; a stage task created after the upgrade (`add --workflow`, `stage expand`, an escalation) gets the new role. `stage replace` keeps the role of the task it replaces; set `--meta role=` on the new task to change it. A project that wants the old behaviour sets `role: architect` on those stages in its workflow file.

## 0.31.1

Upgrading from 0.31.0.

Version 0.31.1 is a patch release for the worker hooks (`[hooks] enabled = true`). It fixes the defects found in the first real trial of the hooks (task 1011 of video-making-tools). With hooks off nothing changes. No migration, no new setting; a project that raised `passthrough_chars` to 40000 because of the lossy output can set it back to the default (20000) if it wants more reduction, and the saved file still has everything.

- **`docker logs` was not reduced.** Cause: for a log command the reducer used the failure rules, and the postgres lines (`2026-11-21 04:12:12.456 UTC [201] ERROR:  duplicate key ...`) matched no error rule. A log with exit 0 and no error line was then treated as pass-through: the reducer printed the whole log and deleted the saved file. Now `ERROR:`, `FATAL:`, `PANIC:` (also with two spaces), `LOG:  ... error` and `level=error` lines are error lines in a log; the `DETAIL`, `HINT`, `CONTEXT` and `STATEMENT` lines after one are kept; a log with no error line shows its last 30 lines and a pointer instead of the whole log. A reduction of a 562 KB log takes about 0.15 s.
- **Log commands are found with options anywhere:** `docker logs --tail 3000 name`, `docker compose [-f file] logs`, `docker-compose logs`, `podman logs`, `kubectl -n ns logs pod`, `journalctl`, `gh run view --log`. `docker compose logs -f`, `kubectl -n ns logs -f` and `journalctl -f` are never wrapped, because they follow.
- **The saved file survives every fallback**, and a fallback that prints the full output says why in one line: `the reducer timed out after 5 s`, `the reducer failed (<error>)`, `no reduction rule matched this output`, or, when the interpreter itself failed, `the reducer did not run`. An output above `passthrough_chars` is never deleted any more.
- **Distinct failing tests no longer merge.** Only identical lines merge into one line with `(×N)`. A line that names a test or a place never merges with a different one, so every distinct `FAILED` test id stays (up to 200). Only when more than 60 error lines are left, lines that differ in digits and name no test or place merge too, shown as `(×N similar)`.
- **Detail blocks.** For the first 8 failures (at most 200 lines) the reducer keeps the vitest `- Expected / + Received` diff (at most 30 lines) and the source frame after it, and for Playwright the `Locator:` and `Timeout:` lines, the call log (at most 15 lines), the source frame and the attachment lines. It says how many failures were cut.
- **Review fixes.** The reduced text is capped at 20,000 characters (detail blocks go first, then ids and error lines, then line width; the first line says what was cut). In a log, `ERROR:` lines are error lines, not test ids. A group of similar lines shows each distinct variant up to 3, so `('127.0.0.1', 5432)` and `6379` both show. `journalctl -fu` and `-xef` are not wrapped. A pattern such as `kubectl logs` or `docker compose logs` matches commands with options before `logs`. `gh run view --log-failed` is a default command. eslint stylish error rows are kept with their file name. A failing log with no error line shows its last lines. The failure count in the detail-block line counts all failures. `--follow=false` and names with `watch` are wrapped. The wrapper tells "did not run" from "ran and failed (exit N)". A second timestamp and zones other than UTC are ignored in a log.
- **Docs.** [Worker hooks](docs/operations.md#worker-hooks) says what is kept, the fallback line, the log commands and how a project can add `ruff`, `eslint`, `tsc`, `pnpm typecheck` and `pnpm lint` to `commands` (not a default).

## 0.31.0

Upgrading from 0.30.0.

Version 0.31.0 adds workflow templates: a markdown playbook that lists the stages of one kind of work (prd, spec, impl, test, ...), the commands that create and change an instance of it, the pick of a workflow from two typed answers, hard rules, and a retro that reads the records. Workflows are off unless `[workflow_policy] enabled = true`; with them off, nothing changes (`run.py add` without `--workflow` is unchanged, and `add --workflow` is refused with a hint). The one lifecycle change is behind workflows too: an attempt that reported can be stopped by an escalation (the `escalated` event and phase rows below, owner decision 4). The `taskgraph` plugin is unchanged. No migration.

**To try them:** set `enabled = true` under `[workflow_policy]` in `.agentic-team.toml` (it is optional, and `config.py check` then also checks the workflow files); run `run.py workflows` to see the five shipped workflows; add work with `run.py add "<title>" --workflow fix --notes ... --meta scope=... verify=...`, or with `--pick "<a>,<b>" --seed <n>` after the Manager and one subagent answered `run.py workflows --pick-prompt`. Add `[[workflow_rule]]` tables for billing, migrations or security if you want a spec stage forced. After about 20 instances run `run.py workflows --stats`. The full walk-through, with every command, is [Workflows](docs/roles-and-briefs.md#workflows); the retro is [Running a workflow retro](docs/operations.md#running-a-workflow-retro).

Workflow templates, phases W1 to W6: the workflow files and their checks, then `run.py add --workflow`, the approval decisions and `run.py stage`, then the pick and the hard rules, the model of a workflow instance, the changes of an instance in flight (escalate, downgrade, replace, cancel, expand), and the retro data and statistics.

- **Retro** (W6). `run.py workflows --stats [--since <date>] [--json]` reads Taskgraph only, with no model, and prints for each workflow and stage: instances, completion and cancel rates, escalations, downgrades, replacements and their triggers, first-pass verify rate and the top blocking categories, mean attempts and revisions, median time from created to merged, approval outcomes (default and hold rates, median wait), and the pick's agreement, `unsure` and accuracy rates. It then prints candidate changes (`escalation`, `drop-stage`, `auto-approval`, `weak-stage`, `approval-defaults`, `pick-unsure`, `pick-corrected`, `cancels`), each with its evidence (instance ids and counts). Nothing is applied: the owner approves them at retro time. The design names it `retro --workflows`; it is a flag of `workflows`. To feed it, each `adjustments` row of the record gains `trigger` (`verifier`, `worker`, `rule`, `manager` or `orphan`); `stage replace` and `stage cancel` now write a row too (they do not count toward `max_adjustments`); and an approval decision gains `opened_at`, `approval_outcome` (`approved`, `defaulted`, `held`), `approved_by` and `answered_at`. See [Running a workflow retro](docs/operations.md#running-a-workflow-retro).
- **Workflow files.** A workflow is a markdown playbook with a restricted YAML frontmatter that lists its stages. The plugin ships `hotfix`, `fix`, `change`, `feature` and `figure-it-out` and a stage library, `stages.toml`, in `templates/workflows/`. A project adds or replaces files in `.claude/agentic-team/workflows/`, and may extend a workflow by one level.
- **`run.py workflows`.** Lists the workflows with their descriptions and stages and exits 1 when a file is broken. `--check` prints only the problems. `--pick-prompt` prints the prompt that picks a workflow, with the options in an order that `--seed` fixes.
- **`[workflow_policy]`.** New optional section with `enabled` (default `false`) and `design_dir` (default `docs/design`). With `enabled = true`, or with workflow files in the project, `config.py check` also validates the workflow files and the stage library.
- **`run.py add --workflow <name>`** (W2). Creates an instance task and one task for each required stage and each `--with` stage, with real `--depends`: a root stage takes the external `--depends`, a later stage depends on its upstream stages and their approval decisions, a task that `--blocks` waits for the whole instance. An optional stage that is not named, or is in `--skip`, is left out and its edges are contracted. The instance is never launched and `record` leaves it out of `unmanaged`. Needs `[workflow_policy] enabled = true`.
- **Approval decisions.** A stage with `approval = "manager"` or `"human"` gets a decision that depends on the stage. It is due `manager_due_hours` (2) or `human_due_hours` (48) after the stage merges and approves by default; `record` applies the default (`approval-due`). A `human` decision is created for the Manager and turns into an owner decision, with one notify-queue notice, when the stage merges. `[[workflow_rule]]` raises an approval, sets `risk` and may set `on_timeout = "hold"` (no deadline); `[workflow_policy] approval_floor` sets the lowest approval for a verify kind.
- **`run.py stage <instance> approve|split <stage>`.** `approve` answers an approval (`--default` after the due time, `--by operator` for the owner's answer, `--decline-split` for a splittable stage that stays whole); `split` adds a part to a stage with `split: true`.
- **The pick** (W3). `run.py add --pick "<a>,<b>" --seed <n>` takes two typed answers (a workflow name or `unsure`): the Manager's own, and one non-fork Sonnet subagent's from the prompt of seed `n+1`. The same name wins; two names take the one with fewer stages in the plan; a name beside `unsure` takes the name; two `unsure` take `figure-it-out`. The record keeps both answers, the seeds, the rule and `unsure`. `run.py workflows --resolve "<a>,<b>"` shows the result and adds nothing. `[workflow_policy] when_unsure` (`lighter`, the default, `heavier` or `figure-it-out`) changes the unsure rows. `playbooks/plan.md` and `agents/manager.md` give the exact procedure. The Manager never asks the owner which workflow to use.
- **Hard rules** (W3). A `[[workflow_rule]]` with `require_stage` forces an optional stage on (`--with`), or moves the work to the lightest workflow that has the stage, and a stage that a rule requires cannot be skipped. Rules match SCOPE paths or the `area` meta, never title words. Each match is a `workflow-rule` line and a row of `workflow_record.rules`. `run.py stage <instance> recheck` matches the rules again (`stage split` does too); `stage <instance> rechoose <workflow>` is the owner's override, before any stage has started.
- **Workflow model** (W5). `model/Workflow.tla` checks one workflow instance with TLC: no stage waits on a stage that does not exist, approvals are never bypassed, a split stage's approval opens only when every part has merged, rule stages are never removed, adjustments are bounded, and every instance ends merged, cancelled, held by the owner, or orphaned with a hint. Configs `wf-*.cfg` and `regress-wf-*.cfg`; the chart `assets/diagrams/workflow-statechart.mmd`. It found two open issues in the code above (an abandoned last stage gets no `stage-orphaned` hint; `rechoose` drops a rule found after a split) and the guards W4 needs. `Lifecycle.tla` models owner decision 4 behind `ESCALATIONS`: an attempt interrupted by an escalation does not count toward the cap (`escalate*.cfg`, `regress-esc-cap.cfg`).
- **Changes in flight** (W4). `run.py stage <instance> escalate <type> --before <stage> --why "..."` puts a stage (normally `spec`) and its approval in front of a stage that is not done: both join the dependencies of every part of it. It is refused past `[workflow_policy] max_adjustments` (new, default 2, escalations plus downgrades), for a second escalation of a stage type, and in front of a busy, merged, abandoned or skipped part or a verifier that has filed no row. An attempt that had reported is stopped in the order the model needs: its idle sessions stop, the WIP is committed, and one `STOPPED` row with the `Head:` and `Reason: escalated` is filed; `record` reads it before the verifier and verdict rows, and its next step is `launch`, which waits for the new stage and does not count toward the 3-attempt cap (the row decides, not `launch --cause escalated`, a new cause that only records why). `stage <instance> downgrade <stage>` skips an optional stage that has not started: its upstream tasks and approvals move to the stages after it before it is marked skipped (`stage_state=skipped`), and it counts as an adjustment; never a required stage, a stage a rule requires or one an escalation added. `replace <stage>` (new `max_replacements`, default 1) and `cancel --why` are offered only on `stage-orphaned`: `replace` makes a new task with the same dependencies and approval decision and takes the abandoned one out of the instance; `cancel` skips what has not started, abandons what still runs in parallel branches (marked `abandoned=cancelled`), closes every approval and ends the instance. `expand --from-row <id>` or `--workflow <name>` creates the stages of a `figure-it-out` instance from the `workflow-plan` block of its investigate report, with the deferred hard rules applied. The orphan hint now names `replace` and `cancel`. New events `escalation-hint`, `escalated`, `downgraded`, `stage-replaced`, `workflow-cancelled` and `workflow-expanded`.
- **W4 review fixes.** `stage expand` applies every `deferred-to-expand` rule (and matches the rules on the paths of the instance, old SCOPE and new), whatever `--meta scope=` says, and the deferred row gets a `resolved` entry. `stage escalate` is refused when the attempt has a passing verdict (`close` it), when the attempt is at the 3-attempt cap and its newest row is a failure (no `escalated` row would exempt the next launch, and `launch --attempt 4` would run without the new stage; the Manager runs `abandon <task> superseded`, `stage <instance> replace <stage>`, then `escalate`, and asks no one), and for a `--rule` that is not configured. `stage recheck` names each started stage that runs without a new approval, and its escalate target skips stages that escalate would refuse. `stage downgrade` and `recheck` take the task locks, and every locked action refuses when the instance's tasks changed while the locks were taken. `stage cancel` drops the queued `decision` notices of the approvals it closes and queues a `workflow-cancelled` notice (optional notification event, like `workflow-pick`) that names the waiting tasks.
- **Triggers** (W4). A worker `Follow-ups:` line labelled `design:` (any status) and a verifier finding `blocking[design]:` on a stage task make `record` print an `escalation-hint` whose `next:` is the escalate command; the Manager runs it itself and never asks the owner. Past the limits the line says to put it in the report.
- **A rule's approval takes effect** (W3 leftover). `stage recheck` creates the approval decision of a stage whose approval was `auto` when a rule raises it (pending, or open when every part has merged) and makes the stages after it that have not started wait for it.
- **Phase edges.** `TRANSITIONS` gains `reported` and `verifying` to `stopped` on `escalated`; `model/phase-view.mjs` labels the `Escalate` step `escalated`, and `model/phase-edges.json` (34 edges) is regenerated from `check.cfg`, `check-pr.cfg`, `overview-revise.cfg` and `escalate.cfg`.
- **Reporting after the fact.** The `workflow-picked`, `workflow-rule` and `workflow-rechosen` events; the Workflow picks section of `run.py status` and the daily digest; and the optional notification event `workflow-pick`, which is not in the default list.
- **Briefs.** A stage brief gets a `Workflow:` line in CONTEXT with the stage's place, each upstream stage's Summary, Files and Head, and the workflow's notes for the stage.
- **Meta.** `workflow`, `workflow_record`, `stage`, `stage_part`, `stage_origin`, `split_declined`, `workflow_notes`, `approval_id` and the approval decision keys stay on the issue on the GitHub backend.

## 0.30.0

Upgrading from 0.29.0.

Version 0.30.0 adds the quality gate before verify, the cost defaults and event-driven operator notifications. No lifecycle, phase or model change (the TLA+ model under `model/` is unchanged); no migration. Every new key is optional, and the shipped defaults keep 0.29.0 behaviour except for the changes listed under Behaviour changes below.

### Behaviour changes from 0.29.0

- **Notification events are on by default.** With a `[notifications] skill` set, the Manager now notifies on `decision`, `abandon`, `push-failed`, `pr-closed`, `all-done` and `blocked`. Set `events = ["all-done", "blocked"]` for the old behaviour.
- **`Summary:` is required.** `check-report` refuses a worker or verifier report with no `Summary:` text, or with a `Summary:` of more than 3 lines or 2,000 characters. A salvaged report is cut to those limits.
- **A machine with fewer `revise` rows than the task's `revision` is refused.** `verify`, `close`, `revise`, `answer` and `steer` refuse the task; `record` prints a `revision-gap` line and takes no action on it. This only happens when `revise` is in `results.local` and the cache is lost or another machine ran the revision; `config.py check` now warns about that setting.
- **`mailbox.py file-verify` flags.** The verifier brief no longer passes `--python` and `--lang`. `file-verify` still accepts both, hidden and ignored, for this release, so verifiers that started from a 0.29.0 brief during an upgrade still file. `--tg` is any existing file, as `run.py` takes it.

### Changes

- **Event-driven notifications.** New `[notifications] events` (default `["decision", "abandon", "push-failed", "pr-closed", "all-done", "blocked"]`) and `digest` (`"off"` or `"daily"`, default `"off"`), and a new command `run.py notify-queue`. `run.py` queues a notice for each listed event; the Manager sends the queue as one message after each drain, through `[notifications] skill`, and clears it. With no `skill`, the notices go in the Manager's reply. The old rule, to notify only when all work is complete or the Manager is blocked, is now the `all-done` and `blocked` events plus four more. With a `skill` set, the Manager now also notifies on `decision`, `abandon`, `push-failed` and `pr-closed`; set `events = ["all-done", "blocked"]` for the old behaviour. A project with its own hourly brief can keep it or drop it. See [Notifications](docs/operations.md#notifications).
- **`[report] checks`, `checks_by_kind`, `check_timeout_seconds`.** New optional keys; empty keeps the old behaviour. See [Report checks](docs/operations.md#report-checks).
- **Issue comment summaries.** A worker report and a verifier report now have a required `Summary:` line (1-3 lines: what behaviour changed, written by the author), and `check-report` refuses a report without it. Taskgraph 1.22.0 or later shows it, as written, above the full body on the issue comment; a `revise` row and a long `ask` or `answer` get a short built text. New optional key `[report] summary_lang = "en" | "zh"` (default `"en"`): the language the session writes the `Summary:` line in. **Upgrade Taskgraph to 1.22.0 on every machine that runs the project, before agentic-team:** with an older Taskgraph every report fails with "unrecognized arguments", and `config.py check` says so. A verifier's brief now ends with `mailbox.py file-verify` where it ended with `tg result add`; the row is the same, but a permission rule written for `tg.py ... result add` no longer matches the verifier's command: allow `mailbox.py file-verify` instead (the worker's `mailbox.py report` is unchanged). Do not put `revise` in `results.local`; it stays off the recommended list because a lost cache cannot be read safely (see [When the local cache is lost](docs/github-backend.md#when-the-local-cache-is-lost)). See [Issue comment summaries](docs/github-backend.md#issue-comment-summaries).
- **Self-review before PASS.** A worker brief for a `design-doc` or `code` task now carries a self-review step (a `self-check:` subagent pass, or `mutation:` guard runs); it is text only, and `check-report` does not require the lines unless `require_ran` does. See [Self-review before PASS](docs/operations.md#self-review-before-pass).
- **A revision verifier no longer runs the whole method again.** The revision brief (and `agents/worker.md`) now says: rerun every VERIFY command and every `Checks` command of the project verify skill at the new head, then check each fixed finding and the code that the revision diff touched. This changes what a verifier does on a revision; there is no setting for it.
- **`[models.verifier_by_tier]`.** A new optional table. `verify` picks the model as: `--model`, then `verifier_by_tier[<the attempt's tier>]`, then `verifier`, then a model that differs from the worker's. The shipped default is an empty table, so a project that sets nothing keeps the 0.28.2 verifier. Recommended: `implementation = "sonnet"`, `judgement = "opus"`. See [Verifier model per tier](docs/configuration.md#verifier-model-per-tier).
- **Judgement-tier brief.** A worker brief for a `judgement` task gains one line: read or search code through a non-fork Sonnet subagent. See [Judgement-tier brief](docs/roles-and-briefs.md#judgement-tier-brief).
- **Cost in `status`.** `Est. cost` column, shown only when usage is known.
- **Quality-gate fixes.** `record` now runs the `[report] checks` of a worker `PASS` itself and files `ISSUES` when they fail; `check-report` refuses a `PASS` on a dirty tree before or after the checks, reads each check's output from a temp file and kills a check's whole process tree on a timeout, SIGTERM or SIGINT; `MODEL_PRICES` is per model version; a config command with a newline is an error; a resumed revision verifier prints a note that it keeps its model. A `[models.overrides]` key on Opus or Fable gets the judgement brief. See [Report checks](docs/operations.md#report-checks).
- **Documentation restructure.** The README is a quickstart of under 150 lines. The reference (commands, options, configuration keys, events, task metadata and result kinds) is `docs/reference.md`, generated from the code by `scripts/gen_reference.py`; a test fails when it is out of date. The guides moved to `docs/` (lifecycle, merge, messaging, operations, briefs and roles, GitHub backend, configuration, architecture) and the upgrade notes moved here. `Run.emit` now refuses an event name that is not in `scripts/events.py`. A link to a README section now points to one of these files. No setting or behaviour changed.

## 0.29.0

Upgrading from 0.28.2.

Version 0.29.0 adds worker hooks. No lifecycle, phase or model change (`model/Lifecycle.tla` is unchanged: the hooks add no state, event or guard to the attempt lifecycle); no migration. A new `[hooks]` table in `.agentic-team.toml`, all off: `enabled = false` (the master switch), `layered = true`, `compact_pins = true`, `summarize_fallback = false`, `passthrough_chars = 20000`, `large_chars = 100000` and `commands`. With `enabled = false` the launch line, the settings and every file are as in 0.28.2. With `enabled = true`, a worker started afterwards gets a reducer for the output of test, build and log commands, and pinned facts that survive a compaction (see Worker hooks). Read the risks there first: the reducer rewrites the Bash commands of the worker, and it was tested in `auto` permission mode only. Turn it on for one project and read a few transcripts before you keep it. A worker that is already running keeps its saved settings. `run.py` adds `.agentic-team/hooks/` to the run directory; no other file changes.

## 0.28.2

Upgrading from 0.28.1.

Version 0.28.2 fixes the usage of resumed sessions. No lifecycle, phase or model change; no migration.

- **Usage of resumed sessions.** A revision resumed with `claude --resume` has the messages of its parent session in its own transcript, with the same message ids. 0.28.0 counted them again: the `usage` of the `sessions` entry and the `tokens #N` line of `close` were too high for every resumed session (one real revision read out 94,501 and cache-read 34,268,834 where its own messages are out 22,875 and cache-read 10,966,453). Now each message id counts once in a transcript, with the largest count that any of its records shows, and a message that an earlier entry of the same `resumed_from` chain already holds is skipped. Entries that `record` already wrote keep their old `usage`. When a session of the chain has no entry or no transcript, `record` cannot know which messages to skip: it leaves the entry without `usage` and counts `usage_tries`, and at the third try it writes the `usage` with `"partial": true` (the lost session's messages are in it). A copy that a resume started anyway is recorded with `resumed_from` too. The `tokens #N` line of `close` is now the sum over all worker sessions of the attempt, each message id once, followed by `; verifier ...` for the attempt's verifier sessions when they have transcripts, and says `(partial: no transcript for <id>)` when a session has none; the `tokens` meta stays the worker's `<out>/<in>`.

## 0.28.1

Upgrading from 0.28.0.

Version 0.28.1 adds `run.py add`; no lifecycle, phase or model change (it is plan content, so `model/Lifecycle.tla` does not change). The Manager now creates tasks with `run.py add`, which refuses a task whose dependencies are not settled (`--depends`, `--blocks` or `--independent "<reason>"`) and lists the open tasks that may be related. `tg add` still works and is unchanged; the Manager uses it no more (`agents/manager.md`, `playbooks/plan.md`). No migration. A script that calls `tg add` needs no change.

## 0.28.0

Upgrading from 0.27.2.

Version 0.28.0 fixes a bug that lost findings and adds checks and records that a retro needs; no lifecycle, phase or model change (`model/Lifecycle.tla` models the attempt lifecycle, and nothing here adds a state, an event or a guard to it: every item is a field of a row or of the meta, or a refusal inside `check-report`, `abandon` and `launch` that the model does not draw).

- **Bug: `revise` lost findings.** A verifier that wrote one `Issues: blocking: ...` line per finding gave several `Issues:` fields, and `issue_lines()` read only the first, so the `finding` steer of a revision listed some findings and not others. Every `Issues:` field is read now, each up to the next label. `check-report --verifier` warns (exit code unchanged) when a report has more than one: write a single `Issues:` field, one finding per line. `Follow-ups:`, `Evidence:`, `Ran:` and the other report fields are read the same way.
- **`[scope] adjacent`: four new kinds.** `own-dependents`, `own-registry`, `convention-place` and `moved-path` (see [`[scope]`](docs/reference.md#scope)). A project that wrote the same rule into its standing orders can list the kinds instead; the worker brief names them and the verifier brief checks each `adjacent: <kind>: <path>` line under `Deviations:`.
- **`[report] require_ran`.** A new optional table; empty keeps the old behaviour. The worker's `check-report` refuses a `PASS` whose `Ran:` section has no line that starts with a required prefix. `record` does not check a report that it recovers.
- **`Files:` against git.** The worker's `check-report` refuses a `PASS` whose `Files:` leaves out a file of `git diff --name-only <base>...HEAD`. Briefs written by an older `run.py` have no `--base`, so they are not checked.
- **Records.** `sessions` entries gain `plugin`, `cause` (a worker's) and `usage`; `launch --cause` overrides the derived cause. New commands `depcheck` and `triage` file `check` and `triage` rows (Taskgraph accepts any result kind; on the GitHub backend add `check` to the `local` result kinds, since the subagent's answer is long, and leave `triage` as an issue comment: a few short rows per task). The Manager playbook runs `depcheck` after the dependency-check subagent. A subagent type that an update adds loads only after a Claude session restart.
- **`abandon` needs a reason code and `--why`.** The codes are `died`, `tool-error`, `stuck`, `failed`, `scope-wrong`, `superseded`, `operator`; `unknown` is no longer accepted. The `next:` hints still print `run.py abandon <id> <mode>`; add `--why "<text>"`, or the command refuses and says so. Scripts that call it must add `--why`.
- **Verifier categories.** A `blocking:` line may be `blocking[stale-ref]:`, `blocking[claim]:`, `blocking[test]:`, `blocking[scope]:`, `blocking[shots]:` or `blocking[behaviour]:`. The category is optional; every parser that reads `blocking:` accepts the bracket form, and the `F<n>:` lines of a `finding` steer keep it.
- **Times are UTC.** `started_at`, `merged_at`, `repointed_at` and the `Stopped:` line are written as `2026-11-17T09:05:00Z`, not as a local string with a zone label. `status` shows them in `[sessions] timezone`, and shows the older local strings of tasks from 0.27.x as they are. Nothing reads them back as dates, so no migration is needed.

## 0.27.2

Upgrading from 0.27.1.

Version 0.27.2 (issue #129) stops `close` from publishing the commits of a stacked base that already merged under other SHAs; no lifecycle, phase or model change. A task launched with `--base` on a request that later merged by rebase or squash now has its own commits rebased onto the target before the push, or `close` refuses and names the stale commits (see "Stacked base that merged under other SHAs"). `launch` of a retry does the same in the task branch, and a rebase round of such a task rebases with `--onto`. No new config key, no migration.

## 0.27.1

Upgrading from 0.27.0.

Version 0.27.1 (issues #138 and #139) accepts a rebase by someone else and adds a project check after every rebase; no lifecycle, phase or model change. A request branch that a merge-queue manager rebased with the same change no longer ends in `push-refused` (`close`) or `pr-changed` (`record`): `run.py` accepts the new head, or pushes a new head over it. New optional key `[merge] after_rebase = "<shell command>"`; empty or absent keeps the 0.27.0 behaviour. See the `after_rebase` row of the `[merge]` table. The `pr-changed` hint no longer mentions the lost local `host_rebase` meta, because `record` now takes that rebase when the change is the same. No migration. A new agent type that a release adds (for example `agentic-team:dependency-check`) loads only after a Claude session restart, so restart it after the update.

## 0.27.0

Upgrading from 0.26.0.

Version 0.27.0 (issue #140) adds a verify path for changes that only CI can prove and corrects the `check-only` hint; no lifecycle, phase or model change. The `next:` hint of a `check-only` verdict said "or accept it", but no command accepts `check-only`; it now names `run.py verify <id> --again` (with `--ci-ref` in pr mode) or `run.py close <id> --verdict test-verified --override-verifier "<why>" --ran "<CI run URL or artifact link>"`. New: `run.py verify <id> --ci-ref` pushes the worker's `Head` to the scratch branch `ci-<id>-<attempt>` (new key `[verify] ci_ref_prefix`), the verifier judges the CI runs there, later verifies of the attempt move the branch to the new head, and a passing `close`, `abandon`, `round --cancel` or a recorded merge deletes it (new meta `ci_refs`). The `code` verifier method now says that guard mutations which all turn the tests red are test evidence (`test-verified`, not `check-only`), and how to judge a CI-only change. No migration; a running verifier keeps the brief it started with.

## 0.26.0

Upgrading from 0.25.1.

Version 0.26.0 (issue #133) cuts the result rows that a project on the Taskgraph GitHub backend posts as comments.
First, add the `[projects."<name>".results]` block with `local = ["ack", "steer", "check"]` (Taskgraph 1.21.0 or later; see
[Result kinds on the Taskgraph GitHub backend](docs/github-backend.md#result-kinds-on-the-taskgraph-github-backend)); `config.py check`
warns until it is there. On the local SQLite store nothing changes. Second, a revision sends all blocking findings in
one `finding` steer, `F1` to `Fn`, and the worker acks it once with one `F<n>: <action>` line per finding
(`mailbox.py ack <id> --action "F1: ..." --action "F2: ..."`); the report stays refused until the ack names every
finding, and a report lists each under `Deviations:` as `finding F<n>: <what changed>` (see [Messaging](docs/messaging.md#messaging),
Finding steers). A revision that 0.25.0 started (one steer per finding) still works: each of those steers has no `F`
lines and takes the old one-line ack. `run.py` now reads "the rows after the newest `revise` row" in the order of
`tg result ls`, not by id, since local rows have ids of their own range. No lifecycle, phase or model change; no
migration.

## 0.25.1

Upgrading from 0.25.0.

Version 0.25.1 (issue #137) fixes a `verify` in a revision that refused for good: a resumed worker that ended its turn reads `idle/working`, and `verify` counted it as busy. A live row with status `idle` that waits on nothing now counts as turn over once its work of its revision is filed after the row started (a worker report for a recorded worker, a verify row under its name for a verifier); with nothing filed it still works. Every resume of a worker in a revision, a retry too, records the revision on its `sessions` entry. This applies to `verify` (both seats, attempt 1 too), `revise` and the checks for a later revision. In a revision with seat `task`, `verify` now waits `[verify] seat_wait_minutes` after the worker's report for a worker that is still busy, then starts a new verifier in a folder of its own. While revisions are on for the task, such an `idle/working` session is kept like an idle `done` one: it holds no slot of `[sessions] max_parallel`, and `record` stops it (`kept-session-stopped`) once `[verify] keep_sessions_minutes` pass after its newest row of the revision. No migration.

## 0.25.0

Upgrading from 0.24.1.

Version 0.25.0 (issue #130) changes three rules; no lifecycle, phase or model change. First, ask first: a worker asks the Manager before it reports `ISSUES` or `BLOCKED` for a question one answer can settle, and its `ISSUES` or `BLOCKED` report has an `Asked:` line (ask ids, or `none: <one-line reason>`); `check-report` without `--verifier` refuses one without it (see [Messaging](docs/messaging.md#messaging), Ask first). A session started before the upgrade whose check command runs the 0.25.0 `run.py` gets that refusal for an `ISSUES` or `BLOCKED` report; the message names the rule and the line to add, and the report command itself does not check it. Second, a check that fails once and passes on a rerun with no change is a `flake:` follow-up, not `ISSUES`; `flake` is a new Follow-ups label (it shows in `status`). Third, the Manager starts the new read-only subagent `agentic-team:dependency-check` (model `sonnet`) with the Agent tool before the first attempt of each task and before a later attempt on a different base (the run playbook, step 4); it is not skipped for docs-only tasks. `Asked` is a report field: `report_field` stops at it, and a carried report keeps it first after `Status` when it is cut. The software-engineer role asks at once, instead of `BLOCKED` at once, when its census shows that ACCEPTANCE does not fit SCOPE, and the rebase role asks with the conflicting hunks before it reports `BLOCKED`. The dependency check is read-only by instruction: agent frontmatter cannot limit Bash to some commands. The Manager's "Brief frozen" rule now lets SCOPE widen to answer such an ask. No migration.

## 0.24.1

Upgrading from 0.24.0.

Version 0.24.1 fixes a launch that refused for good on a task carried over from 0.22.3: 0.22.3's `close` wrote a STOPPED row with no `Head:` line, and `launch` read it as a stop whose WIP was not committed yet. `record` did not finish such a pause in every phase, so the refusal never cleared. `launch` now finishes an unfinished pause itself, as `record` does: it commits the WIP (nothing when the folder is clean), files the stopped row with its `Head:`, and goes on from there; `--dry-run` says so in a `warn` line. Reported by the vmt Manager (task 760).

## 0.24.0

Upgrading from 0.23.0.

Version 0.24.0 (issue #127) fixes a verifier's blocking findings in place: `run.py revise <id>` sends them to the same worker session, in the same worktree and attempt, and `run.py verify` then resumes the same verifier session (see [Revisions](docs/lifecycle.md#revisions-fix-in-place)). Revisions are on by default: `[verify] revisions_per_attempt = 2`, `keep_sessions_minutes = 60`, and the verifier runs in the task worktree (`seat = "task"`). `revisions_per_attempt = 0` gives the behaviour of 0.23.0; `seat = "own"` keeps the verifier's own folder. The `close` after a verifier's `verify-failed` now hints `revise: run.py revise <id>` when a revision is possible; act on it before a fix round. New: the command `revise`, the result row kind `revise`, the steer kind `finding` (only `revise` files it), the meta keys `revision` and `revisions` (on the issue on the Taskgraph GitHub backend), the `[verify]` keys above, and the events `revised`, `verifier-leftovers`, `seat-fallback` and `kept-session-stopped`. Two folder fixes apply with any setting: a verifier folder goes once its verdict is recorded, and a completed task's clean folder goes while the branch that holds its `HEAD` stays. The folders of done tasks that earlier versions kept go at the next `record` sweep, with a `branch stays` line for each branch that keeps commits. During a revision, run every command of that task with 0.24.0: an older `record` reads no `revise` row and can settle the phase back to `verifying` (0.24.0's `record` tolerates that and lets the revision's rows move it on). No migration.


A `--dry-run` of `launch`, `verify` or `round` starts nothing, so a full session cap no longer refuses it: it prints `warn: cap full: <n>/<cap> sessions live ... (dry run: shown anyway)` and shows the brief and the command.

## 0.23.0

Upgrading from 0.22.3.

Version 0.23.0 (issue #119) adds `run.py round <id> rebase`: a new attempt of a task that waits for its merge and whose change conflicts with its target, on the same branch and request, instead of `abandon` and `launch --attempt`. Each `conflict` line now names the round first and the decision second; in `local` mode `record` prints `conflict` (not `unmerged`) for a branch that `git merge-tree` finds in conflict with its target. A round that fails names `run.py round <id> --cancel`. New: the `[rounds]` config section (`cap = 3`, `verify = "always"`), the shipped role `rebase` (a project file of that name replaces it; `run.py roles` lists it, and the Manager does not give it to a task), the meta keys `round`, `round_from`, `round_verdict`, `round_onto` and `rounds` (on the issue on the Taskgraph GitHub backend), the events `round-started`, `round-cancelled` and `round-not-needed`, and `{{NAME}}` variables in role text. A role file that holds `{{` text of its own keeps it, unless it is one of the names in [Variables in role text](docs/roles-and-briefs.md#variables-in-role-text). No migration.

## 0.22.3

Upgrading from 0.22.2.

Version 0.22.3 (issue #123) is for projects on the Taskgraph GitHub backend; on the local SQLite store nothing changes. The README now owns the list of meta keys that `run.py` writes and their class on that backend ([Meta keys on the Taskgraph GitHub backend](docs/reference.md#meta-keys-on-the-taskgraph-github-backend)); add the `deferred` list (`tokens`, `model`, `started_at`) next to the `local` one. `config.py check` warns for each such key that `.taskgraph.toml` lists in neither. When this machine's cache has lost `sessions` (a new machine, a cleared `~/.taskgraph`), a task in progress is no longer read as a 0.6.0 task: `run.py` rebuilds `sessions` and `session` from `claude agents`, and a task with no row and no result gets a `sessions-lost` line and is left alone, never filed DIED for want of a row (see [When the local cache is lost](docs/github-backend.md#when-the-local-cache-is-lost)). A `pr-changed` line whose `host_rebase` meta was lost says how to let `close` take the host's head. No migration.

## 0.22.2

Upgrading from 0.22.1.

Version 0.22.2 fixes #120: a verifier report whose `Status:` is ISSUES or BLOCKED now reads as `verify-failed` or `verify-blocked` whatever its `Verdict:` line says, so it never closes a task; `check-report --verifier` refuses such a report before it is filed. A task that an earlier version closed from such a report is not reopened: check the verifier rows of your recently closed tasks. The Manager texts state each rule once (about 500 words fewer); no rule changed.

## 0.22.1

Upgrading from 0.22.0.

Version 0.22.1 (issue #117) makes `record` fast on a project with many kept worktree folders: it reads the session list, `lsof` and `git worktree list` once per command instead of once per merged task, and reuses a folder's last `git status` result from the new `.agentic-team/sweep-cache.json` while the folder is unchanged (at most 30 minutes). Before a removal it checks the folder again with fresh data. A `claude rm` that fails with `No job matching` (the CLI no longer has the session) now counts as removed, not as a `kept` line. The shipped role, verify and Manager texts use a few precise terms instead of longer wording: triage / won't-fix for follow-ups, fail-to-pass test, deterministic transition table (at most one transition fires per state and event), observable behaviour change and pure refactor. On video-making-tools (576 closed tasks, 243 folders) one `record` took 100–140 s.

## 0.22.0

Upgrading from 0.21.0.

Version 0.22.0 (issue #114) adds `extends` to role files: a project role can add to a shipped role instead of replacing it (see [Extending a role](docs/roles-and-briefs.md#extending-a-role)). Nothing changes for an existing role file. A project that keeps a full copy of a shipped role can replace the copy with `extends` and only its own lines, and then gets the shipped role's later changes.

## 0.21.0

Upgrading from 0.20.0.

Version 0.21.0 (issue #111) adds `run.py repoint <id> --pr <n>`: a task that waits for its merge follows another task's request when its change went into that request. No data migration and no Taskgraph change: repoint uses the `tg gate` of Taskgraph 1.19.0.

- **Combined requests.** Before, a task whose change went into another request kept its own request, which stayed open with a conflict: every `record` printed `conflict` with a decision, closing it gave the `abandon` hint, and the only way out was `run.py merged <id> --by operator` after the combined request merged, which `run.py` did not check. Now run `run.py repoint <id> --pr <n>` for each such task (it closes the old request; `--keep-old` keeps it open). If you already closed the old requests by hand, repoint still works: it closes only a request that is open.
- **New event names.** `repointed`, `superseded`, `kept-open` (repoint), `follows`, `target-check` and `pr-retargeted` (record). `pr-closed` also comes for a repointed task, with a repoint hint instead of a decision.
- **New meta keys.** `repointed_at`, `repointed_from`, `repointed_branch`, `repointed_pushed`, and `merged_via` on a repointed task once it is merged (see [Task metadata](docs/reference.md#task-metadata)). On the Taskgraph GitHub backend they are written once per repoint or merge, so they need no `local` entry.
- **GitLab.** The close is two `glab api` calls (a note, then `PUT merge_requests/<iid>` with `state_event=close`), unverified like the other GitLab calls (`host.py`, note 13).
- **The followed request's merge completes the task** (the Decision in #111). `record` marks a repointed task merged with `merged_by=repoint` and `merged_via=<n>` as soon as `<n>` is merged, whether or not the task's commit is provably in the target: a combined request that another task redid and rebased often holds neither the commits nor their exact content. The `target-check` line before it is information only (`in target`, or `not proven in target ... may have been redone in <n>`). Its squash case uses `git merge-tree --write-tree` (git 2.38 or later); with an older git that case reads as not proven, which changes nothing else.
- **`merged_by=repoint`.** A new value, with the new key `merged_via`. A report or script that lists the `merged_by` values should add it.

## 0.20.0

Upgrading from 0.19.0.

Version 0.20.0 (issues #104, #106 and #107) makes the reports in a brief shorter, moves four generic worker rules into the plugin, and gives the Manager its role and orders again after a compaction. No data migration, but roll it out in this order:

1. Stop the Manager: let it finish its drain, and stop its background `run wait`.
2. Upgrade `agentic-team` and `taskgraph` together.
3. Start a new Manager session. Claude Code loads plugin hooks when a session starts, so a Manager session that was open during the upgrade has no compaction hook, and its context still names the old plugin path. Its Start step 4 (`run notify-to`) writes `manager-session`.

Then clean the project's own files: remove from `standing-orders.md` and `manager-orders.md` the rules that `agents/worker.md` now has (wait loops, scratch copies, cold caches, deletions) and any rule that contradicts them, such as one that allows `mktemp` or deleting the scratch folder. The compaction hook puts `manager-orders.md` back in full after every compaction, so a stale rule there wins over the playbooks.

- **Worker rules.** `agents/worker.md` now forbids wait loops (`sleep`, countdowns, polling) and sets the rules for scratch copies of the tree and for cold-cache runs. The `architect` role now requires a `stateDiagram-v2` and a transition table for each lifecycle, and its Review checks them. A project can remove its matching standing orders.
- **Allow rules.** See "Auto-mode allow rules for workers". Add them to your settings if workers stop on a prompt for scratch folders or caches.
- **Compaction hook.** The plugin now ships a `SessionStart` hook (matcher `compact`). In the Manager session only, it tells the Manager to read `agents/manager.md` in full, then gives the standing orders, `manager-orders.md` and a short `run status --brief` (see "Start a Manager"). It shows at most 9000 characters; an orders file that does not fit is named by its path, to read in full. `run.py` writes `.agentic-team/manager-session` at `notify-to`, and at `record` only when the file does not exist, so a `record` from another session never takes the Manager's place. The hook loads at session start: a Manager session started before the upgrade has none. A user-level hook that does the same can be deleted. `run.py status --brief` is new.
- **Briefs get shorter.** The previous attempt, each upstream report and the worker report of a verify brief lose their `Ran:` block (see "Carried reports are short" for where it ends). An upstream report is a summary (`Status`, `Head`, `Branch`, `Files`, `Issues`, `Findings`, `Follow-ups`, `Deviations`). Each carried report is at most 3000 bytes and all of them 12000 bytes; every carried report ends with the result id and the command that prints it in full. Decision notes are not cut.
- **See a full report.** Run the command at the end of the carried report, `tg result ls <task id> --kind task --attempt <n>`; it prints every report of that attempt with its `Ran:` log. `tg result ls <task id>` lists them all.
- **New keys.** `[brief] carried_report_bytes` and `carried_total_bytes` change the caps; `config.py check` validates them. Raise them to get longer reports back.
- **A worker that depended on a log.** A worker no longer sees the `Ran:` lines of earlier attempts. The previous attempt's `Issues`, `Findings` and `Checkpoint` stay whole, and so do the `Issues` and `Findings` of the latest verifier report on that attempt, so a fix round after `verify-failed` has what it needs; it prints the full report when it wants the log.
- **A redo of a closed task.** `pr-blocked` (a required check failed) and the refusal of a task that waits for its merge now name the way to a new attempt on the same branch and request: `run.py abandon <id> <mode>`, then `run.py launch <id> --attempt <n>`. A fix task on another branch never turns the request green.
- **Phases of done tasks.** `record` no longer writes a `phase` for a done task that is merged or has nothing to merge; it derives it. A done task with an in-flight phase (closed by a Manager still on 0.18.0) is derived again from its fields, not a `phase-mismatch`, and `run.py merged` accepts it.

## 0.19.0

Upgrading from 0.18.0.

Version 0.19.0 (issue #97) marks a task done only when its change is merged. Roll it out in this order: stop the Manager and its background `run wait`, upgrade `agentic-team` and `taskgraph` together, then start a new Manager session. A Manager session left open on 0.18.0 still closes tasks the old way (done at once), while a newer `record` in another session writes their `phase`; `record` reads such a task from its fields again (see `phase` in [Task metadata](docs/reference.md#task-metadata)), but two versions should not drive one project. The first `record` writes the `phase` of each task it must act on; a finished task gets none, so it stays quick on a project with many done tasks.

- **Done means merged.** A passing `close` that merges at once (a local merge under a `MERGE:` line, a branch with no commit beyond its base, output outside git) still ends with the task done. A close that opens a request, or a local merge that waits, leaves the task in progress with `phase=awaiting_merge`. `tg ready` no longer lists the tasks that depend on it, and the `tg done` comes from the merge record: `record` (the request merged, or the commit in `HEAD`), `close` (a merge), or `run.py merged`. `done_at` is the merge time, so "Done since last report" and the mean attempts count a task when it merges. On the Taskgraph GitHub backend the issue now closes at the merge, not when the request opens.
- **Tasks closed by 0.18.0.** A task that 0.18.0 closed and that is not merged yet (done, a commit `verdict_ref`, no `merged_at`) reads as `awaiting_merge`. `record` writes its `phase`, follows its request or its branch as before, and records the merge; it stays done in Taskgraph meanwhile. Every task in progress, and every done task that waits for its merge, gets its `phase` at the next `record`; a done task that is merged gets none (its phase is derived).
- **The Manager's workaround is gone.** The workaround from #97, a "待合并 #PR：" title prefix and an `awaiting_merge=<PR>` meta on a done task with an open request, is no longer needed: such a task is now in progress with `phase=awaiting_merge`, and `status` lists it under "Closed, awaiting merge". Remove the prefix and the `awaiting_merge` meta key from the tasks that still carry them (`run.py` reads neither).
- **The merge gate.** A task that waits for its merge carries the Taskgraph gate `merge` (see [Task metadata](docs/reference.md#task-metadata)). This needs Taskgraph 1.19.0 (`tg gate`); with an older Taskgraph `run.py` prints one `warn` line per command and goes on without the gate. A task that waits and has no gate (closed before this gate existed, or by a close that stopped before it) gets it at the next `record`, once: a later `record` writes nothing when the gate already says the same. A task that 0.18.0 closed is done in Taskgraph and gets no gate; `record` still follows it and records its merge.
- **`status`.** The "Done, branch not merged" table is now "Closed, awaiting merge"; its `--json` key is `awaiting_merge` (was `unmerged`).
- **Refusals.** `launch`, `adopt`, `verify`, `answer`, `steer` and `stop` refuse a task that waits for its merge. `abandon` accepts it and says what happens to its branch or request.
- **`phase-mismatch`.** `record` prints it when a task's stored `phase` disagrees with its fields on whether it is closed, merged or abandoned, and does nothing else for that task. Fix the meta with `tg edit <id> --meta phase=<phase>`. A done task with an in-flight phase is not a mismatch: `record` and `run.py merged` derive its phase again.

## 0.18.0

Upgrading from 0.17.0.

Version 0.18.0 adds rules from issue #89. No migration.

- **No session deletes scratch.** Sessions leave `.agentic-team-scratch/` in place and `run.py` removes it with the worktree. A `/.agentic-team-scratch/` exclude line that cannot be written now refuses the launch or the verify.
- **Refs, not Closes.** A worker commit message has no `Closes`, `Fixes` or `Resolves` keyword; it writes `Refs #n`. The Manager writes `Closes #n` only when the merge finishes the whole issue.
- **Blocking test.** A finding whose correction changes neither the conclusion, the acceptance verdict, nor what the coders who follow would build is non-blocking; a finding that fits neither list is blocking.
- **Blocking and non-blocking findings.** A verifier writes `blocking: <finding>: <why it blocks>` for every line under `Issues:`, and reports `ISSUES` only when one exists. A finding that does not block goes under `Follow-ups:` as `nonblocking: <finding>: <why it does not block>`, and the verifier reports `PASS`. `nonblocking` is a new Follow-ups label (it shows in `status`). The Manager sorts these follow-ups like the others and never opens a fix round for one.
- **`check-report --verifier`.** The verifier brief passes the flag. With it, an `ISSUES` report needs every `Issues:` line to start with `blocking:`, and `Issues: None` with `ISSUES` is refused; a `PASS` report with an `Issues:` line is refused too. A worker report is checked as before, except for the path check below.
- **Path check.** For a `PASS` or `ISSUES` worker report, every backticked token under `Files:`, `Evidence:` and `Ran:` that looks like a repository path (no whitespace; a `/` in it, or a common file extension; `:<line>` or `:<line>-<line>` dropped) must exist relative to the worktree. A token with `<`, `*`, `$` or `{`, a URL, a flag, or an absolute path outside the worktree is skipped. A line that says `deleted` or `removed` is exempt, and so is a relative path that git ignores (`git check-ignore`), and a relative path with a `..` segment is skipped.
- **`[scope] adjacent`.** A list, empty by default, of the changes a worker may make outside SCOPE without `BLOCKED`: `lower-ratchet`, `stale-exemption`, `own-lint`, `own-dependents`, `own-registry`, `convention-place`, `moved-path` (see [`[scope]`](docs/reference.md#scope)). An unknown kind is a config error.
- **Worker rules for every task.** Fix the root cause and never work around it; pick the option that is best over months; build on the previous attempt's commits; one command per Bash call, a path passed to the tool instead of a `cd` (a bare `cd` only in its own call); a self-review before `PASS`. The `software-engineer` role gains an impact census and the code forms of a workaround (skipped test, `xfail`, type-hiding cast and the like), and loses its long-term-choice rule to the worker. The `architect` role points to the full design template in ACCEPTANCE, required in round 1; every number in a delivered document names its source. A spent attempt cap means re-planning, not another fix round.

## 0.17.0

Upgrading from 0.16.0.

Version 0.17.0 adds task roles (see [Roles](docs/roles-and-briefs.md#roles)): the `role` meta, a `[roles] default` config key, `templates/roles/` with `architect` and `software-engineer`, project roles in `.claude/agentic-team/roles/`, and the `run.py roles` command. A task with no role and no `roles.default` behaves as before. Every brief gains a ROLE section, which reads `None.` for such a task. `launch` also adds the tier source to its `launched` line, and `launch` and `adopt` add `"role"`, `"tier"` and `"verify_kind"` to the attempt's `sessions` entry; `adopt` now writes an entry (with no `"id"`) where it wrote `[]`. No migration.

It also makes a worker prove its `PASS`. A task report gains an `Evidence:` line, one line for each ACCEPTANCE line (the line in short, then the command and its result, or the `path:line`, that proves it), and the worker rule says to prove each check from this run's output. A worker brief's `check-report` command now carries `--acceptance <n>`, and a `PASS` report with fewer than `<n>` evidence lines fails the check; a session started before the upgrade has the old command and is not counted. Sessions now keep temporary files in `.agentic-team-scratch/` at the top of their worktree instead of a `mktemp` folder outside it: `launch`, `verify` and a resume add `/.agentic-team-scratch/` to the repository's `info/exclude`, the folder is on the default disposable list, and the verifier's base-commit export goes to `.agentic-team-scratch/base`, after the verifier has run every head-commit check, and stays there. The Manager gains four rules in `agents/manager.md` and the `run` and `plan` playbooks: the brief of a started worker is frozen (a steer never adds a requirement), every slot stays busy, open requests that conflict with a new base are rebased after each merge in `pr` mode, and no `Follow-ups:` line is left unsorted when a task closes. No migration.

## 0.16.0

Upgrading from 0.15.0.

Version 0.16.0 lets a worker ask the Manager and lets the Manager answer and steer a running worker, across Claude profiles (see [Messaging](docs/messaging.md#messaging)): `mailbox.py`, the `answer`, `steer` and `inbox` commands, `ask`, `answer`, `steer` and `ack` result kinds, a MAILBOX brief section, a `[messaging]` table, and the `mailbox` meta. A project that never uses `ask`, `answer` or `steer` keeps today's behaviour, output and exit codes, with two intended exceptions. First, `launch` now passes a `--settings` JSON to each worker (a `SessionStart` check-in hook and a `PostToolUse` pointer hook), writes `.agentic-team/inbox/<task>-<attempt>.ctx.json`, adds the MAILBOX section to the brief, and gives the worker a new report command (`mailbox.py report`, which runs the same `tg result add` after a check that no steer is unacked), so the `claude --bg` command line and the brief text change. Second, the worker's notify step still uses SendMessage, but its `to` is now `uds:<the Manager's inbox socket>` once any `run.py` call in the Manager's Bash has written `.agentic-team/manager.addr` (that makes the line reach a Manager from a worker on any profile), and the bare session name before that. The verifier gets no hooks and no MAILBOX. `run.py wait` now reads Taskgraph every 5 seconds (`--tg-interval`; `claude agents` still every `--interval`), and `record` reads `claude agents` once for each task in progress (under that task's lock), not once for the whole command. On the Taskgraph GitHub backend add `"mailbox"` and `"mailbox_ids"` to the `local` list under `[projects."<name>".meta]`. Rules 1 and 2 of "Three rules" changed on purpose; see the README. No migration.

## 0.15.0

Upgrading from 0.14.1.

Version 0.15.0 lets a model tier name a Claude profile (a `CLAUDE_CONFIG_DIR`), so one Manager can start workers and verifiers under more than one account: a `[profiles]` table, a `profile` key on tiers and overrides, `--profile` on `launch` and `verify`, and a `profile` key in a `sessions` entry. A project without a `[profiles]` table sees no change: its `sessions` entries, its `claude` calls and its tables stay as they were. To use a second profile, follow "Workers on more than one Claude profile" (removed in 0.50.0): trust the repository and install `agentic-team` in that profile, and mirror the permission rules. No migration.

## 0.14.1

Upgrading from 0.14.0.

Version 0.14.1 lists ready tasks in Taskgraph's priority order: P0 first, then P1, P2 and P3, then tasks without a priority, and by id within each group. `run.py` keeps the order of `tg ready`, and the Manager launches in that order. The plan step may set `--priority` on a task. This needs Taskgraph 1.16.0. A project that sets no priority sees the same order as before. No migration.

## 0.14.0

Upgrading from 0.13.0.

Version 0.14.0 adds a `Checks` section to the project verify skill skeleton (`templates/project-verify-skill-code.md`): the project's lint, format check, type check, other static analysis and tests. The agent that fills the skeleton checks the project's configuration first; when a kind is missing it tells the user, proposes a standard tool, and asks the user to add it, and it writes `none: <reason>` only with the user's reason. The code verifier now runs every `Checks` command at the base and the head: a problem only the head has is an issue, one the base already has is a `found:` follow-up, and a missing or `TODO` kind is a `doc:` follow-up. A project verify skill made before 0.14.0 has no `Checks` section: copy it from the skeleton and fill it, or the verifier reports a `doc:` follow-up for each kind. No migration.

## 0.13.0

Upgrading from 0.12.3.

Version 0.13.0 labels Follow-ups so that they can be counted. Each `Follow-ups:` line of a report is `<label>: <path or question>: <why>`, with a label from `caller`, `doc`, `test`, `other`, `found` and `split` (`split: timebox: <what remains>`). A verifier keeps `decision:`, and `leftover ...` lines keep their own form and are not counted. The new command `run.py check-report <file>` checks a report file before a session files it, and the brief's REPORT section names it. `run.py status` counts the `Follow-ups:` lines of the worker reports filed in the period by label, and gives the mean attempts of the tasks done in the period (`follow_ups` and `attempts` in `--json`). Reports filed before the upgrade have no labels, so their lines count as `unlabelled`: to measure from the upgrade, pass `status --since <upgrade date>`. A session started before the upgrade has no check step and files its report as before. No migration.

## 0.12.3

Upgrading from 0.12.2.

Version 0.12.3 closes a task whose branch holds no commit beyond its base without a merge, a push or a request, and records `merged_by=no-change`. A task that a pr-mode `close` left done with no request finishes at the next `run.py close <id>`.

## 0.12.1

Upgrading from 0.12.0.

Version 0.12.1 stops counting session rows with no process (no status, no pid) toward the session cap, and cleanup removes them once their task is merged. Such a row counts as ended after 30 minutes with no transcript write, as a quiet verifier does. A session that `run.py` stops now counts as ended at once, so `launch` after a `close` that stopped an idle worker no longer refuses. A commit whose patch the target already holds, as after a rebase merge, now counts as merged. No migration.

## 0.12.0

Upgrading from 0.11.3.

Version 0.12.0 makes every `record` hint lead to a command that works. At attempt 3, a hint that would retry names `run.py abandon <id> <mode>` and the `--attempt 4` override. `run.py stop` writes a `Reason:` line: only `Reason: pause`, written under a `STOP` line, lets the next launch pass attempt 3. A `STOPPED` row with no `Reason:` line, such as one filed by 0.11.3, counts as an attempt. `close` and `abandon` also stop a live verifier session. `launch` stops a worker that waits on a prompt after its result, and `record` stops a verifier that waits on a prompt after its verdict and keeps the verdict; a Manager `BLOCKED` verify row no longer hides an earlier verdict. An idle worker with no result gets a `run.py stop` step. No migration: to relaunch a task at attempt 3 that a 0.11.3 pause stopped, pass `--attempt 4`.

## 0.11.2

Upgrading from 0.11.1.

Version 0.11.2 finishes a pause before it reports a verdict, so `run.py stop` after `verify-failed` no longer leaves a task that `launch` refuses. `launch` stops an idle session whose work is filed instead of asking for `run.py stop`. No migration: a task already stuck this way is fixed by the next `record`.

## 0.11.1

Upgrading from 0.11.0.

Version 0.11.1 catches up on the host by default in `pr` mode. When a request is behind its target, `run.py close` now asks the host to rebase it (GitHub `gh pr update-branch <n> --rebase`, GitLab `PUT merge_requests/<iid>/rebase`) and pushes nothing, in place of a rebase in the task worktree and a push. Set `[merge] catch_up = "local"` to keep the 0.11.0 behaviour. A failed push now says why: `push-failed` with git's line when the remote branch did not move (a pre-push hook, credentials, or a protected branch), and `push-refused` only when someone else moved it. No migration.

## 0.11.0

Upgrading from 0.10.3.

Version 0.11.0 wakes the Manager. `run.py notify-to "<name>"` stores the Manager's session name in the run directory, and each brief rendered after that tells its session to send that name one line with SendMessage after its `result add`: `task <id> attempt <n> <kind> filed <STATUS>; run record`. `run.py wait` polls Taskgraph, `claude agents` and, in `pr` mode, the code host, and exits at the first change or after 30 minutes; it writes nothing. The Manager runs it in the background after each drain that leaves work in flight. Without an address, briefs have no notify step, and only `wait` wakes the Manager. The REPORT text now says "Then run this one command, once." in place of "Then your last action is this one command, run once." A brief rendered before the upgrade still works, with no notify step. No migration.

## 0.10.3

Upgrading from 0.10.2.

Version 0.10.3 changes how a session reports. The brief now says to write the report to `.agentic-team/report-<session>.md` in the worktree with the Write tool, and `result add` reads it with `--body-file`, so no report text reaches a shell command. `run.py` adds `/.agentic-team/` to `info/exclude`, and that line also ignores the run directory in the main checkout. A verifier with no result is recovered from its report file, its transcript or `claude logs`; if that fails, `record` prints `no-verdict`, which replaces `verifier-died`, and files no `DIED` row. A row with state `failed` now counts as ended, so a worker in that state goes from `unknown` to `died`. A brief that was rendered before the upgrade still works: its heredoc command is valid. No migration.

## 0.10.2

Upgrading from 0.10.1.

Version 0.10.2 keeps a merged worktree that may hold data. `run.py` removes a folder only when every ignored path in it is on the disposable list (the defaults plus the new `[merge] disposable` key), and when no Docker container, running or stopped, uses a path in it. A folder that 0.10.1 would have removed may now stay with a `kept` line, for example for an ignored `.env` file or a project cache such as `.sdk-wheels/`. Add the project's regenerable paths to `[merge] disposable`; the next `run.py record` removes those folders. With `docker` on `PATH` and Docker stopped, every merged folder stays until Docker answers. No migration.

## 0.10.1

Upgrading from 0.10.0.

Version 0.10.1 records the `model` of each session in the `sessions` meta and puts the waiting item, the model, and the last output of `claude logs` in the `BLOCKED` row of a stuck session. The `stuck` hint names a pinned model id only for a session that ran on one. `config.py check` prints one line when `.agentic-team.toml` is missing. No migration: an older session entry has no `model`, and the row shows `Model: unknown`.

## 0.10.0

Upgrading from 0.9.0.

Version 0.10.0 adds the project verify skill and, in `pr` mode, the verdict comment on the request. No migration. A project without `.claude/skills/verify/SKILL.md` runs as before; the verifier brief says the skill is missing, and `/agentic-team:setup` creates it. A task closed under 0.9.0 gets its comment at its next `run.py close`, if any; `record` posts nothing.

## 0.9.0

Upgrading from 0.8.x.

Version 0.9.0 adds the `verify_kind` meta. A task without it is `code` and
behaves as before, apart from the base and head lines and the levels list in the
verifier brief. No migration.

## 0.8.0

Upgrading from 0.7.0.

Version 0.8.0 removes a merged task's worktrees by default, including the old
`task-<id>-<n>` folders and the folders of tasks that 0.4.0 to 0.6.0 closed:
the next `run.py record` sweeps every done task with `merged_at`. Set
`[merge] remove_worktrees = false` before you upgrade to keep them.

## 0.7.0

Upgrading from 0.6.0.

Version 0.7.0 gives a task one worktree for its whole life; 0.6.0 gave each
attempt its own (`.claude/worktrees/task-<id>-<attempt>`). Finish or abandon
the tasks in flight before you upgrade. `run.py` does not migrate a task that
0.6.0 started: a task in progress with an attempt and no `sessions` meta is
`legacy`. `record` prints one `legacy` line for it and skips it, and `launch`,
`verify`, `close`, `stop`, and `abandon` refuse it with the same text. Once its
session has ended and its result is filed, declare it a 0.7.0 task with
`tg edit <id> --meta sessions='[]'`, then run `run.py record`. The next
`launch` creates `.claude/worktrees/task-<id>` at the last reported `Head`. The
old folders stay until the task is merged; then `cleanup` removes them like any
other safe folder.
