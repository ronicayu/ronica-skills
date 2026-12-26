# Taskgraph app

Plan, Live and Decisions for Taskgraph projects, in one page on `127.0.0.1:7777`: the graph, what each agent session does, and the decisions that wait for you, which you can answer. It runs as a launchd job and sits behind page-gate's `/taskgraph/` route.

It reads Taskgraph only by running the installed `tg.py --json` (taskgraph 1.30.0 or later) and calls agentic-team only through the commands it registers (`run.py session --json`, `run.py decide`). It never imports Taskgraph's code. The HTTP API, the provider and handler protocols and the decision card fields are in [docs/api.md](docs/api.md).

## Install

```bash
~/.claude/plugins/marketplaces/ronica-skills/apps/taskgraph-app/install/install.sh
launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.taskgraph-app.plist
```

`install.sh` needs Python 3.11 or later (`TASKGRAPH_APP_PYTHON` names one; `/opt/homebrew/bin/python3.11` is tried first). It copies `VERSION`, `server/` and `dist/` to `~/.taskgraph/app/versions/<version>-<commit>/`, points `~/.taskgraph/app/current` at it, writes `~/Library/LaunchAgents/local.taskgraph-app.plist` when it is missing or differs, writes a minimal `~/.taskgraph/serve.toml` when there is none, runs the check, and prints the `launchctl` lines. It never runs `launchctl` itself. Node is not needed: the built UI is committed in `dist/`.

Moving from the old `tg serve` job: update the plugins first (`claude plugin update taskgraph@ronica-skills`, `claude plugin update agentic-team@ronica-skills`), run `install.sh`, then `launchctl bootout gui/$UID/local.taskgraph-serve` and `launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.taskgraph-app.plist`. The old plist can be deleted: since taskgraph 1.31.0 `tg serve` has no Live and no Decisions view, so it is no way back. The log is `~/.taskgraph/app/app.log`.

## Another Mac

On a Mac that has the projects as local SQLite stores and no page-gate:

1. Update the marketplace and the plugins: `claude plugin marketplace update ronica-skills`, `claude plugin update taskgraph@ronica-skills` and `claude plugin update agentic-team@ronica-skills`.
2. Run `~/.claude/plugins/marketplaces/ronica-skills/apps/taskgraph-app/install/install.sh`. When `~/.taskgraph/serve.toml` is missing it writes one with the owner as the only operator (`git config --global user.email`, else `$USER`, mode 0600) and says so; an existing file is never touched.
3. `launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.taskgraph-app.plist`
4. Open <http://127.0.0.1:7777/>.

A project appears after its Manager has run `run.py record` on agentic-team 0.36.0 or later (that writes the registration the app reads).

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
origin = "https://host.example.ts.net"   # the page origin that page-gate forwards (only page-gate POSTs need it)
trust_localhost = true                   # default: on. false makes the page at 127.0.0.1 read-only
local_login = "owner@example.com"        # the login of a local request; default: the first [deciders] operator

[deciders]
operator = ["owner@example.com"]         # the logins that may answer decisions of this decider
```

### Local trust

`trust_localhost` is **on by default**: a request that comes straight to `http://127.0.0.1:7777/` (or `localhost`), with no page-gate header, may answer decisions as `local_login`, else as the first `[deciders] operator`; the page says "You answer as <login> (trusted localhost)". The login must still be a decider, and CSRF, the content type, the body limit and the `Origin` check (exactly the page's own address) still apply. A request with a page-gate header is never a local one.

This trusts **every process and every local user that can reach 127.0.0.1** on that Mac: anyone who can run `curl` there can answer a decision as that login. The app does not count accounts and does not check the OS. On a shared Mac, turn it off:

```toml
[serve]
trust_localhost = false
```

Then answers need page-gate, or `run.py decide <id> --choice <key>` in the Manager session. `server/taskgraph-app --check` prints one line that says whether local trust is on and as whom.

Projects also come from `taskgraph_config` in `~/.taskgraph/providers/<project>.json`, which agentic-team 0.36.0 writes when `tg` finds a `.taskgraph.toml` from the project root. A GitHub project needs `gh` to find its login under launchd: `HOME` is set by launchd and the plist puts `/opt/homebrew/bin` in `PATH`; or set `GH_TOKEN` in the plist's `EnvironmentVariables`.

## Develop

```bash
cd apps/taskgraph-app
python3.11 -m pip install pytest==9.2.0 pytest-xdist==3.9.0
python3.11 -m pytest -n 4 --dist loadgroup tests   # the API, the tg client, the sources, install.sh and the end-to-end flow
cd web
corepack enable && pnpm install --frozen-lockfile
pnpm typecheck && pnpm test                 # Vitest
SOURCE_DATE_EPOCH=0 pnpm build              # writes ../dist; commit it
pnpm exec playwright install chromium && pnpm e2e   # Playwright and axe, at 375 and 1280 px, light and dark
```

The tests run against the plugin's own `tg.py` (`TASKGRAPH_TEST_TG=<tg.py>` names another). `tests/fake_tg.py` is a scripted `tg` for the client and source tests. CI rebuilds the bundle and fails when it differs from `dist/`.

The address says what is on screen: `./?project=<name>#/<view>/<id>`, where the view is `plan`, `live` or `decisions`. Without `project` the page shows all projects.

The rules of the page are plain functions without a browser: what a task's state is (`src/lib/live.ts`), what a plan shows and how it is drawn (`src/lib/plan.ts`, `src/lib/layout.ts`), the address (`src/lib/route.ts`). ELK draws the plan. It is larger than the rest of the page, so it is a chunk of its own that loads only with the graph and has its own limit in `scripts/check-size.mjs`.

UI components are copies: `components/ui/registry-*.tsx`, `app-shell.tsx`, `notice.tsx`, `empty-state.tsx`, `error-text.tsx`, `theme-menu.tsx` and the colours in `index.css` come from the owner's own component registry, the other files in `components/ui/` from shadcn, and `shadcn.css` from the `shadcn` package. Do not edit a copy: change it at its source and copy it again. Radix `select` writes an inline `<style>` that the page's CSP blocks, so do not use it.
