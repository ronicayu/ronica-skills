# Changelog

Each entry says what a version changes and how to upgrade from the version before it. The newest version is first.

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
