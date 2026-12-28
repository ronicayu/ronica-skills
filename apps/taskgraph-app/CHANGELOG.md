# Changelog

Each entry says what a version changes and how to upgrade from the version before it. The newest version is first.

## 1.5.0

Upgrading from 1.4.0: run `install/install.sh` again, then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The plist does not change. Update rkit to 0.57.0 too; a project shows its settings after the first `run.py` command of that version in it.

- **A project shows how its Manager is set up.** The new view Settings lists what the project sets in `.agentic-team.toml` (models, parallel sessions, merge rules, what the Manager may decide alone), what each key means, and the problems that `config.py check` finds. "All settings" adds the rest. A value from `.agentic-team.local.toml` says so.
- **The owner can change the daily settings there.** Parallel sessions, the models, the advisor, the merge method, draft requests, the digest and the round cap have a "Change" button. The new value goes into `.agentic-team.local.toml` and counts from the next command of the Manager; "Back to" takes it out again. The same logins that answer decisions may do this. What loosens a permission, runs a command or names the project changes in the file only.
- On a phone the four tabs stand on one line.
- The app gets this from two new optional commands in the provider file, `settings` and `change_settings` (`docs/api.md`).

## 1.4.0

Upgrading from 1.3.0: run `install/install.sh` again, then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The plist does not change. To see the pictures of a private repository, `gh` must be logged in on the computer that runs the app.

- **A decision shows its pictures.** A link to a PNG, JPEG, GIF or WebP file in a GitHub repository (`https://github.com/<owner>/<repo>/blob/<ref>/<path>`) becomes a small picture above the text, and opens in the window, with the next one a swipe or an arrow key away. The app reads the file with the owner's `gh`, so the tablet or phone needs no GitHub login. It reads only links that stand in the decision that asks. A branch name with a `/` does not work: link a commit or `main`.
- **Headings and tables** in the text of a decision, a task or a report are drawn as such.
- **A page that comes back after more than a minute says "Updating…" until the new data is there.** A hidden page asks for nothing, so it first showed what it had, and an inbox that was empty before still said that nothing waits. A new decision looked as if it was missing.
- **A read ends after 100 s without a reply.** Before, one lost reply could stop the page from asking again until it was hidden or loaded again.

## 1.3.0

Upgrading from 1.2.2: run `install/install.sh` again, then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The plist does not change.

- **The finished work is part of Plan.** A third view, Done, lists it by day, with search. A finished task opens beside it with its text, what it waited for and what it unlocked. The link to the old graph page is gone; its address `./graph?project=<name>` still works.
- **A goal narrows the plan to what it needs**, in all three views, and says how much of it is done. A goal is a milestone, an objective, or the last task of a chain of open work.
- **Two fingers zoom the graph on a tablet or a phone**, around the point between them. The buttons now zoom around the middle.
- **Each state has a colour of its own.** The theme is Clear, not Ink. In the graph the whole card carries the colour of its state: orange needs you, green runs, blue is ready, white waits. Live marks its states the same way.
- **The dependencies are easier to see.** The list names the tasks that a task waits for. A task shows the finished ones that it waited for. A task whose dependencies are all finished no longer stands under "No dependencies". A small tablet held upright opens the graph, not the list.
- `./details.json` takes `&task=<id>` and then gives the text of that task only.

## 1.2.2

Upgrading from 1.2.1: run `install/install.sh` again, then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The plist does not change. Behind page-gate, update page-gate too: its own limit must be longer than the app's (180 s since 2026-12-26).

- **An answer has 120 s to be recorded, not 45 s.** The Manager's command first waits up to 30 s for its lock. On a busy computer the rest did not fit.
- **No reply is not "Not recorded".** When the connection ends before the reply, the page says that the answer may be recorded and how to see it.

## 1.2.1

Upgrading from 1.2.0: run `install/install.sh` again, then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The plist does not change. Behind page-gate, update page-gate too: before its version of 2026-12-26 it resets connections when a page asks for many things at once.

- **One lost connection is no longer an error.** The page tries a read twice more, after 0.5 s and 2 s, before it says that the server does not answer. An answer to a decision is never sent again by itself.

## 1.2.0

Upgrading from 1.1.1: run `install/install.sh` again, then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The plist does not change. Old links to `#/decisions/<id>` and `#/live/<id>` still work; the address without `?project=` now shows all projects.

- **The page is new.** The projects are in a sidebar with the number of decisions that wait, and "All projects" shows the decisions and the sessions of every project together. There is a light and a dark mode.
- **Decisions is a list beside one decision.** The recommended answer is selected, and the button names the answer that it sends. What you wrote stays while you look at another decision.
- **Live says one plain thing for each task**: what needs a look, what works, and what waits for the Manager. A session that stopped at a usage limit says so, and when the limit resets. The log opens on request.
- **Plan is part of the page.** It shows the open tasks of one project as a graph from left to right, or as a list, with search. A task opens beside it. The page with the timeline and the finished work is one link away.
- **A dropped decision is closed.** It was listed as open, and a dropped task counted as one that waits.
- **Many requests at once are answered.** The server reset connections when more than five came together.

## 1.1.1

Upgrading from 1.1.0: run `install/install.sh` again, then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The plist does not change. Update agentic-team to 0.55.3: an older one does not write the key.

- **A Manager under another Claude config directory shows in Live.** A registration can name `claude_config_dir`. The app starts the session provider and the decision handler of that project with `CLAUDE_CONFIG_DIR` set to it. Before, they ran without the variable and used the plugins and sessions of `~/.claude`, so Live said `provider: failed`, or showed no sessions, for a Manager that runs under another account.

## 1.1.0

Upgrading from 1.0.4: update the plugin first (`claude plugin update taskgraph@ronica-skills`, 1.30.0 or later), then run `install/install.sh` again and `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The plist does not change. With an older Taskgraph the app says that it is too old.

- **Live answers at once.** A session list younger than 15 s is served without a wait, and the provider runs in the background.
- **The Plan view loads less.** Done and dropped tasks come without their notes and most of their meta. `./details.json` gives them when a task is opened or searched.

## 1.0.4

Upgrading from 1.0.3: run `install/install.sh` again, then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The plist does not change.

- **Decisions History leaves out what nobody answered.** agentic-team 0.53.0 files the merge rules in force as a decision that `run.py` approves itself (`Via: run.py`). History showed it as an answered decision. It appears there only once the owner overrides it.

## 1.0.3

Upgrading from 1.0.2: run `install/install.sh` again, then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The plist does not change. Proof needs agentic-team 0.38.0; with an older Manager the Live view looks as before.

- **Live shows a worker session's Proof** (the `proof` field that `run.py session --json` sends, from the newest report of the latest attempt): a kind badge, the text and the ref. An `https://` ref is a link that opens in a new tab with `rel="noopener noreferrer"`; any other ref is plain text with a file icon and the file name. The page embeds nothing and serves no file.
- **`#/live/<id>` shows one task in any state**, from `./api/live?task=<id>`, with its proof. In Decisions History, the task numbers of a decision that waits for a re-plan link to it.

## 1.0.2

Upgrading from 1.0.1: run `install/install.sh` again, then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. The plist does not change. The description of a card needs Taskgraph 1.26.1 (`claude plugin update taskgraph@ronica-skills`); with 1.26.0 the cards show their `context` only.

- **Local trust (`[serve] trust_localhost`), on by default.** A page opened at `http://127.0.0.1:7777/` answers decisions with no page-gate: as `[serve] local_login`, else the first `[deciders] operator`. It needs no `[serve] origin`. A request with any page-gate header is checked by page-gate rules only. It trusts every process and every local user that can reach 127.0.0.1; `trust_localhost = false` turns it off. The page shows "Answering as <login> (trusted localhost)", and `--check` says whether it is on and as whom. See the README.
- **A card shows its description under the title**, before the options: `context`, else the notes of the decision without the `Decided #…` block, as safe Markdown, six lines with "Show more". Read-only cards show it too, History rows keep it collapsed. The evidence list stays collapsible.
- **`install.sh` writes a minimal `~/.taskgraph/serve.toml`** (the owner as the only operator) when the file is missing, and never touches an existing one. The README has an "Another Mac" section.

## 1.0.1

Upgrading from 1.0.0: run `install/install.sh` again (it rewrites the plist), then `launchctl bootout gui/$UID/local.taskgraph-app` and `launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.taskgraph-app.plist`, because launchd reads a changed plist only on bootstrap.

- **Live could not list sessions under launchd**: the provider (`run.py session`) runs `claude agents`, and the plist's `PATH` had no `~/.local/bin`, where Claude Code installs `claude`. The plist's `PATH` now starts with `~/.local/bin`. `--check` reports a problem when a registered project exists and `claude` is not in that `PATH`.
- **Live keeps each transcript closed until you open it**, so the page lists the tasks and their status badges first; the waiting prompt still shows without opening.
- **A decision with no options is read-only** (`read_only: "legacy"`, answered in the Manager session), as a decision with a free-text default already was. Before, its card offered only "Other answer", which turned any reply into a re-plan of a decision that never asked a question (seen on honest-router #1156 and #1270, decisions made before agentic-team 0.35.0).

## 1.0.0

The Plan, Live and Decisions app, moved out of the taskgraph plugin into this folder. It needs Taskgraph 1.26.0 or later (contract 1) and, for Live and Decisions, agentic-team 0.35.0 or later (0.36.0 for GitHub projects). Nothing in the taskgraph plugin changes yet: its own `tg serve` keeps working next to the app until the plugin drops it (taskgraph 1.27.0).

- **It reads Taskgraph only through `tg --json`**: `version`, `projects`, `graph-data`, `decisions` and `graph --live --out -`, with `--stale-ok`. It never imports Taskgraph's code. Replies are cached by the change token of `version`; identical calls share one process; at most 4 `tg` processes run at once and 1 per GitHub project; a call times out after 10 s (SQLite) or 45 s (GitHub).
- **One app for every store.** The default SQLite store, the `taskgraph_config` that agentic-team 0.36.0 writes into a provider registration, and `[[sources]]` in `~/.taskgraph/serve.toml` all show in a project switcher. A GitHub project shows its cache with an "Out of date" badge when its refresh fails.
- **Which `tg`**: `[app] tg` in `serve.toml`, `$TASKGRAPH_TG`, the plugin registry, the marketplace clone. A `tg` without contract 1 shows "Taskgraph is too old" with the command that updates it.
- **Install**: `install/install.sh` copies the app to `~/.taskgraph/app/versions/<version>-<commit>` and points `current` at it; `--check` and `--rollback`. `install/local.taskgraph-app.plist.in` is the launchd job `local.taskgraph-app` (port 7777, `PATH` with `/opt/homebrew/bin` so a GitHub project finds `gh`).
- **Security** is the session view spec's section 8: loopback only, the Host check, the CSP, the CSRF token, the page-gate proof, one set of identity headers, the identity map, no paths in errors. New: `tg` gets an allowlisted environment, config files must be owned by the user and not writable by others, and a project that no source lists never starts a process.
- **A port that is taken** says who holds it: the old `tg serve` (with the `launchctl bootout` line), another copy of the app, or something else.
- Docs: [README](README.md), [docs/api.md](docs/api.md).
