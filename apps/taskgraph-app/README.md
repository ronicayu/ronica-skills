# Taskgraph app

Plan, Live and Decisions for Taskgraph projects, in one page on `127.0.0.1:7777`: the graph, what each agent session does, and the decisions that wait for you, which you can answer. It runs as a launchd job and sits behind page-gate's `/taskgraph/` route.

It reads Taskgraph only by running the installed `tg.py --json` (taskgraph 1.26.0 or later) and calls agentic-team only through the commands it registers (`run.py session --json`, `run.py decide`). It never imports Taskgraph's code. The HTTP API, the provider and handler protocols and the decision card fields are in [docs/api.md](docs/api.md).

## Install

```bash
~/.claude/plugins/marketplaces/ronica-skills/apps/taskgraph-app/install/install.sh
launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.taskgraph-app.plist
```

`install.sh` needs Python 3.11 or later (`TASKGRAPH_APP_PYTHON` names one; `/opt/homebrew/bin/python3.11` is tried first). It copies `VERSION`, `server/` and `dist/` to `~/.taskgraph/app/versions/<version>-<commit>/`, points `~/.taskgraph/app/current` at it, writes `~/Library/LaunchAgents/local.taskgraph-app.plist` when it is missing or differs, runs the check, and prints the `launchctl` lines. It never runs `launchctl` itself. Node is not needed: the built UI is committed in `dist/`.

Moving from the old `tg serve` job: update the plugins first (`claude plugin update taskgraph@ronica-skills`, `claude plugin update agentic-team@ronica-skills`), run `install.sh`, then `launchctl bootout gui/$UID/local.taskgraph-serve` and `launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.taskgraph-app.plist`. The old plist stays where it is as the way back. The log is `~/.taskgraph/app/app.log`.

## Update and roll back

Claude Code updates the marketplace clone; the running app never changes under it. Run `install.sh` again, then `launchctl kickstart -k gui/$UID/local.taskgraph-app`. `install.sh --rollback` points `current` at the version before and prints the same kickstart line. The last three versions are kept.

## Check

`install.sh --check` (or `server/taskgraph-app --check`) resolves `tg`, reads the projects, and prints one line per finding: an old contract, a config it cannot use, a missing `gh` or `gh` without a login under a launchd-like environment (`PATH` of the plist, `HOME`). It exits 1 when a line starts with `problem`.

## Configuration

Everything is optional and lives in `~/.taskgraph/serve.toml`:

```toml
[app]
tg = "/path/to/tg.py"                    # default: $TASKGRAPH_TG, the plugin registry, the marketplace clone
python = "/opt/homebrew/bin/python3.11"  # the interpreter for tg; default: the app's own
default_db = "~/.taskgraph/tasks.db"     # the default SQLite store

[[sources]]                              # a .taskgraph.toml for a project that has no agentic-team registration
config = "/Users/me/projects/honest-router/.taskgraph.toml"

[serve]
origin = "https://host.example.ts.net"   # the page origin that page-gate forwards

[deciders]
operator = ["owner@example.com"]         # the logins that may answer decisions of this decider
```

Projects also come from `taskgraph_config` in `~/.taskgraph/providers/<project>.json`, which agentic-team 0.36.0 writes when `tg` finds a `.taskgraph.toml` from the project root. A GitHub project needs `gh` to find its login under launchd: `HOME` is set by launchd and the plist puts `/opt/homebrew/bin` in `PATH`; or set `GH_TOKEN` in the plist's `EnvironmentVariables`.

## Develop

```bash
cd apps/taskgraph-app
python3.11 -m pip install pytest==9.2.0
python3.11 -m pytest tests                  # the API, the tg client, the sources, install.sh and the end-to-end flow
cd web
corepack enable && pnpm install --frozen-lockfile
pnpm typecheck && pnpm test                 # Vitest
SOURCE_DATE_EPOCH=0 pnpm build              # writes ../dist; commit it
pnpm exec playwright install chromium && pnpm e2e   # Playwright and axe, at 375 and 1280 px, light and dark
```

The tests read through the plugin's own `tg.py` when it speaks contract 1, and through `tests/tg_shim.py` (the same contract over the plugin's internals) when it does not yet. `tests/fake_tg.py` is a scripted `tg` for the client and source tests. CI rebuilds the bundle and fails when it differs from `dist/`.

UI components are the shadcn CLI's own (`pnpm dlx shadcn@4.23.0 add <name>`), not edited. The project switcher is shadcn's `native-select`: Radix `select` writes an inline `<style>` that the page's CSP blocks.
