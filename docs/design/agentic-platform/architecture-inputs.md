# Architecture inputs: agentic orchestration platform for teams

- **Status:** Draft, 3 blocking gaps
- **Covers:** the whole product across taskgraph (`plugins/taskgraph`), agentic-team (`plugins/agentic-team`) and the Taskgraph app (`apps/taskgraph-app`)
- **Last updated:** 2026-12-16
- **Sources read:** the owner's answers in the conversation of 2026-12-16; `docs/plans/2026-11-08-taskgraph-github-backend-adr.md`; `docs/design/taskgraph-app-standalone.md`; `plugins/agentic-team/docs/design/session-view-and-decisions.md`; `plugins/agentic-team/docs/architecture.md`; `plugins/taskgraph/skills/taskgraph/references/cli.md`; `docs/plans/2026-09-04-codex-copilot-installation-design.md`
- **Not found:** a product definition of the platform; any measure of success; team size or the number of projects; a statement of who the system must defend against; a downtime limit

Each line carries its source, in square brackets. `said`: the owner said it, on that date. `found`: read in that file. `found, proposed`: a document proposes it and nobody has accepted it. `default`: an assumption nobody has confirmed, followed by what it costs the design. `gap`: nobody knows yet. Under Decided, `fixed` means the design must keep the decision, `open` means the design may change it, `not asked` means it waits for the owner's answer, and a dash means the question does not apply. In section 4, `core` names the areas that are the product itself, `supporting` the areas that only this product needs, and `generic` the areas any product has and that can be bought or reused, such as login.

## Blocking questions

1. **(first)** Who could misuse the platform, and what can they reach? This covers team members, the agent sessions themselves (which read repository text that may carry instructions), and anyone on the network.
   Default: team members are trusted, technical colleagues who must not do admin actions; agent sessions are not trusted to follow only their brief; the web page and API are reachable only on the team's private network. If outsiders or the internet can reach it, it also needs hardened login, rate limits and tamper-evident records.
2. **(first)** Which earlier decisions stay fixed for this design, and which may it reopen (the list under Decided)? Is anything live that must keep working?
   Default: the owner's own projects are live and their data must carry over; the structure may be replaced; each decision as marked "default" below. If the structure must stay, the platform is built around today's per-project Manager and CLI boundaries.
3. **(first)** Which changes do you expect in the next year or two (section 7)?
   Default: as the rows marked `default` in section 7. A change confirmed as likely gets a boundary in the design; one marked unlikely gets nothing.

## Conflicts between sources

| About | Source A says | Source B says | Blocks the design? |
| --- | --- | --- | --- |
| Where shared task data lives | Shared plans are GitHub issues; the local database is a cache [found docs/plans/2026-11-08-taskgraph-github-backend-adr.md, 2026-11-08] | The platform database is the one source of truth; issues are an optional copy [said 2026-12-16] | Yes, until question 2 marks the ADR fixed or open |
| Where the app runs and for whom | One owner, on her Mac, `127.0.0.1:7777` behind page-gate [found docs/design/taskgraph-app-standalone.md, 2026-12-01] | Each team runs its own install for its members [said 2026-12-16] | Yes, until question 2 |

## 1 Goal and outcomes

- **Goal:** a team creates projects on one platform, manages tasks, goals and dependencies in each as Taskgraph does today, and agents carry out the work across several projects at once [said 2026-12-16]
- **Judged by:** the owner [default; costs nothing until a second team uses it]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Agent work across several projects from one place | gap | One Manager session per project, one operator [found plugins/agentic-team/docs/architecture.md] | gap | [gap: the owner] |

- A missing measure does not block the top-level design; it blocks the choice of what the first version does [default]

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Admin: creates projects, sets merge rules, manages runners | gap | gap | gap | [said 2026-12-16; numbers: gap, the owner] |
| Member: creates tasks, answers decisions, approves plans | gap | gap | gap | [said 2026-12-16; numbers: gap, the owner] |
| Agent session (Manager, worker, verifier) | Several per project | Yes | `run.py` and `tg` on the machine where it runs | [found plugins/agentic-team/docs/architecture.md] |
| Runner: a machine that runs agent sessions (member laptop, shared server, cloud session) | gap | Yes | Registers with the platform, which sends it ready tasks | [said 2026-12-16] |

**Key flows:**

1. **Plan**: a member creates a project, goals, tasks and dependencies. Unhappy paths: an unscoped task (refused at launch today), a dependency cycle (refused). [said 2026-12-16; found plugins/taskgraph/skills/taskgraph/references/cli.md]
2. **Run**: a ready task goes to a runner, an agent session works it, a verifier checks it, the result is recorded. Unhappy paths: two runners take the same task, a runner disappears mid-task, an attempt fails, the concurrent-session cap is reached. [said 2026-12-16; found plugins/agentic-team/docs/architecture.md]
3. **Decide**: an agent asks a question, a member answers on the page or a default applies at the deadline. Unhappy paths: two answers, an answer after the deadline, no Manager online. [found plugins/agentic-team/docs/design/session-view-and-decisions.md, 2026-11-30]
4. **Merge**: a verified change merges by the project's rule; the project setting says whether an agent may merge. Unhappy paths: CI red, conflict, merge refused. [said 2026-12-16]

## 3 Scope and design freedom

- **First version does:** teams, admin and member roles, projects with tasks, goals and dependencies, registered runners, a team-wide cap on concurrent agent sessions, team-wide model routing that a project may override [said 2026-12-16]
- **Not chosen as cross-project controls:** per-project token or cost budgets; dependencies between projects. Whether later is unknown [said 2026-12-16]. Taskgraph already lets dependencies cross projects; whether that stays is under Decided [found plugins/taskgraph/skills/taskgraph/references/cli.md]
- **Not doing:** one hosted service for many teams [said 2026-12-16]
- **Next parts, and when:** gap [gap: the owner]
- **Design freedom:** not settled; see blocking question 2 [gap: the owner]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Projects, tasks, goals, dependencies | The platform database | gap | gap | The team | [said 2026-12-16; size and retention: gap, the owner] |
| Copies of tasks as GitHub or GitLab issues | Written from the platform; optional | gap | gap | Whoever can see the repository | [said 2026-12-16] |
| Agent state: sessions, attempts, branches | Kept today as untyped meta keys that `run.py` writes into Taskgraph | gap | gap | The team | [found plugins/agentic-team/docs/architecture.md] |
| Results, verdicts, decisions and answers | Taskgraph today | gap | gap | The team | [found plugins/agentic-team/docs/design/session-view-and-decisions.md] |
| Code and pull requests | The code host (GitHub, GitLab) | gap | Host's rules | Repository members | [found plugins/agentic-team/docs/architecture.md] |
| Session transcripts | The runner's machine | gap | gap | gap | [gap: the owner] |
| Users, roles, runner registrations | gap | gap | gap | Admins | [said 2026-12-16 for roles; rest gap] |
| Model routing and the session cap | Team setting, overridable per project | Small | Until changed | Admins | [said 2026-12-16] |

**Core, supporting, generic:** core: planning (tasks, goals, dependencies) and orchestration (dispatch, attempts, verification, decisions); supporting: runner registration, issue sync, the code-host connection; generic: login, identity, notifications [default; costs nothing, it only directs effort]

**Terms with more than one meaning:** project, session, runner, result, Manager, decision; see Appendix A.

## 5 Quality goals, ranked

1. **State correctness**: no task starts twice, no result is lost [said 2026-12-16]
2. **Human control and visibility**: one view of every project, and a pause that works at any time [said 2026-12-16]
3. **Throughput**: several projects run in parallel [said 2026-12-16]
4. **Cost** [said 2026-12-16]
5. **Portability** [said 2026-12-16]

- **When they conflict:** the higher goal wins [said 2026-12-16]
- **Defends against:** gap; see blocking question 1 [gap: the owner]
- **Does not defend against:** gap [gap: the owner]
- **Exposed:** gap [gap: the owner]

## 6 Constraints and stage

- **Stage:** not live as a team platform; taskgraph, agentic-team and the app are in daily use by the owner on her own projects [found plugins/agentic-team/docs/architecture.md; found docs/design/taskgraph-app-standalone.md]
- **Must be kept:** gap; see blocking question 2 [gap: the owner]
- **Language:** Taskgraph stays Python; a rewrite in Go was considered and rejected [said 2026-12-16]
- **External systems and their limits** (each item has its own source) [found, see each item]:
  - GitHub API: 5,000 points an hour per user, shared with every `gh` session of the account; no compare-and-set on issues [found docs/plans/2026-11-08-taskgraph-github-backend-adr.md]
  - GitLab: whether blocking links and epics need a paid tier is untested [gap: a live test]
  - Claude Code installs plugins by copying `plugins/<name>/` only [found docs/design/taskgraph-app-standalone.md]
- **Runs on, operated by:** each team on its own server [said 2026-12-16]; who operates it is a gap [gap: the owner]
- **Acceptable downtime:** gap [gap: the owner]
- **Team, time, money:** gap [gap: the owner]
- **Law, contract, company rule:** none known [gap: the owner]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| Another issue tracker (GitLab, Jira) | Possible | gap | [found docs/plans/2026-11-08-taskgraph-github-backend-adr.md; default for likelihood] |
| Two Managers or runners on one project at once | Likely | gap | [default; follows from registered runners; adds claim and conflict handling] |
| Other agent tools than Claude Code (Codex, Copilot) | Possible | gap | [found docs/plans/2026-09-04-codex-copilot-installation-design.md; default for likelihood] |
| One service for many teams | Unlikely | gap | [default; owner chose per-team installs on 2026-12-16] |
| Budgets and cross-project dependencies | Possible | gap | [default; not chosen for now on 2026-12-16] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| Taskgraph storage behind a `Store` interface; cached GitHub backend | owner | 2026-11-08 | docs/plans/2026-11-08-taskgraph-github-backend-adr.md | not asked (default: open, the platform database replaces GitHub as the record) | |
| The app is standalone in `apps/taskgraph-app`, one install on the owner's Mac behind page-gate | owner | 2026-12-01 | docs/design/taskgraph-app-standalone.md | not asked (default: open, a team server replaces the single Mac) | |
| The app reads Taskgraph only through `tg --json`, never imports `tgstore` | owner | 2026-12-01 | docs/design/taskgraph-app-standalone.md | not asked (default: open) | |
| Decisions are recorded in Taskgraph first and answered through `run.py decide` | owner | 2026-11-30 | plugins/agentic-team/docs/design/session-view-and-decisions.md | not asked (default: fixed) | |
| One Manager session per project drives `run.py`; workers are local `claude --bg --worktree` sessions | owner | before 2026-12-12 | plugins/agentic-team/docs/architecture.md | not asked (default: open, runners change where sessions start) | |
| Access through page-gate: Tailscale login plus passkey | owner | 2026-11-30 | plugins/agentic-team/docs/design/session-view-and-decisions.md | not asked (default: open) | |
| Dependencies may cross projects; `settle` covers every project of the store | owner | before 2026-12-16 | plugins/taskgraph/skills/taskgraph/references/cli.md | not asked (default: fixed) | |
| Taskgraph stays Python | owner | 2026-12-16 | this conversation | fixed [said 2026-12-16] | |
| Self-hosted per team; platform database is the source of truth; registered runners; admin and member roles | owner | 2026-12-16 | this conversation | fixed [said 2026-12-16] | |

**Open:**

| Decision | Options already named | Blocks | Source |
| --- | --- | --- | --- |
| How `run.py` reads and writes Taskgraph | Per-call processes (today); one snapshot read and one guarded batch write per command | The orchestration module design | [found, proposed in the conversation of 2026-12-16] |
| What tg owns and what agentic-team owns | tg as the state and protocol layer with typed sessions and attempts; status quo; tg absorbs orchestration | The platform's module boundaries | [found, proposed in the conversation of 2026-12-16] |

**For an experiment:**

| Question | Smallest test |
| --- | --- |
| Do GitLab blocking links and epics work on the free tier? | Create two issues and a blocking link on a free GitLab project |

## Defaults in force

| Default | Costs the design |
| --- | --- |
| The owner judges success | Nothing until a second team uses it |
| Core, supporting and generic areas as in section 4 | Nothing; it only directs effort |
| A missing success measure does not block the top-level design | The first version's scope stays open until a measure exists |
| Two Managers or runners on one project is likely | Claim and conflict handling on every write |
| Another issue tracker is possible | The issue sync stays behind an interface |
| Other agent tools than Claude Code are possible | The agent runner stays behind an interface |
| One service for many teams is unlikely | No boundary for multi-tenancy; adding it later means rework |
| Budgets and cross-project dependencies as controls are possible later | No budget or cross-project control in the first version |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| project | A Taskgraph project: a name, by default the git repository's folder name | plugins/taskgraph/skills/taskgraph/references/cli.md |
| project | A repository that agentic-team runs on, with `.agentic-team.toml` | plugins/agentic-team/docs/architecture.md |
| project | A team's unit of work on the platform, holding tasks, goals and dependencies | the owner, 2026-12-16 |
| session | A Claude Code session that works a task (worker, verifier, Manager) | plugins/agentic-team/docs/architecture.md |
| session | A login on the web page | docs/design/taskgraph-app-standalone.md |
| runner | A machine that registers with the platform and runs agent sessions | the owner, 2026-12-16 |
| runner | A CI machine that runs workflow jobs | .github/workflows/validate.yml |
| result | A row a worker or verifier files with `tg result add` | plugins/agentic-team/docs/architecture.md |
| result | A test or CI outcome | general use |
| Manager | The Claude session that plans and runs one project through `run.py` | plugins/agentic-team/docs/architecture.md |
| decision | A question an agent files for a person to answer, with options and a deadline default | plugins/agentic-team/docs/design/session-view-and-decisions.md |
| decision | An architecture decision recorded in an ADR | docs/plans/ |
| goal | What tasks lead to: a Taskgraph milestone or objective (`why`, `tree`); also the platform's word for a project's aims | plugins/taskgraph/skills/taskgraph/references/cli.md; the owner, 2026-12-16 |
| attempt | One try at a task; `run.py` refuses a fourth | plugins/agentic-team/docs/architecture.md |
