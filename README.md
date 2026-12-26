# ronica-skills

A marketplace of Claude Code plugins.

## Plugins

| Plugin | What it does |
| --- | --- |
| [`writing-editor`](plugins/writing-editor) | Writes, edits and reviews English emails, design documents, technical articles, executive reports and papers, and PR and MR descriptions so that the reader gets the point on the first read. One file holds the general principles, such as one message first, the pyramid and MECE, and one short file for each kind of text gives its reader, structure, form and final check. A new design document, technical article, or executive report or paper starts with a short outline for the user to approve. |
| [`architecture-design`](plugins/architecture-design) | Drafts and reviews architecture design documents and ADRs for a design review. Critiques the design itself (right problem first, then each goal traced to its mechanism, contradictions, structure, failure behaviour, decisions, and whether the team can run it), and checks the content a prose editor cannot: problem and measurable outcomes, ranked goals, trade-offs that name the losing goal, options including doing nothing, decisions with the alternative they rejected, failure modes, migration, and the review record. Compares architecture patterns against the context and recommends one, from a bundled catalogue of structure, data, integration, workflow and deployment patterns; each fit, cost and failure line of the catalogue cites a published definition and a public case, and a script checks that the citations are there. Ships a design document template, an ADR template and a reviewer checklist; a project's own template wins. Its second skill, `architecture-inputs`, runs before the design: it collects on one page what a high-level design depends on (users, product stage, who to defend against, the goal ranking, expected change, earlier decisions), asks only for what the repository cannot show, and labels every line with its source. Its third skill, `c4-diagrams`, keeps the C4 diagrams of a long-lived design as one Structurizr DSL model and exports each view to an SVG without a browser. Works best with `writing-editor` installed. |
| [`taskgraph`](plugins/taskgraph) | Tracks project tasks and dependencies in a SQLite DAG, optionally shared through GitHub Issues. Plan backwards from a goal, `ready` shows what can start now, and `graph` opens an interactive view with hover path highlighting and task details. |
| [`agentic-team`](plugins/agentic-team) | Provides a manager agent that assigns Taskgraph tasks to Claude sessions, monitors progress, and verifies results. |
| [`principles`](plugins/principles) | Seventeen short engineering skills any session can load by name, among them: start a project with checks that block (`project-foundation`), prove it works, explain the number, choose the long-term-right option, settle the data shape first, make operations idempotent, exhaust the design space, classify decision forks, find a change's blast radius, read the history before a change (`why`), and build a mental model of a large area (`how`). `agentic-team` depends on it. |
| [`telegram-send`](plugins/telegram-send) | Sends a Telegram message, file, or image from the terminal — notifications, status updates, completion summaries, and screenshots that reach a phone. Ships a wrapper script that reads credentials from a mode-600 file, keeps the bot token out of argv and the transcript, guards Telegram's size limits, and reports what the API's errors actually mean. |
| [`evidence-search`](plugins/evidence-search) | Finds and cites evidence in a project's code, requirements, design documents and configuration at low token cost. Searches in tiers (repo map, index pointers, line-range reads, bounded grep), makes a grep cross-check mandatory for enumeration and absence questions, and records an evidence ledger of `path:line` citations for design reviews, system design, and other skills that need evidence. Ships an optional local index: BM25 search with identifier-aware terms, tree-sitter method chunks for Java and JavaScript, heading sections for documents, related-chunk search across code and documents, and a fact table of SQL tables, URLs, JSP includes, queues, config keys and project ids; `/evidence-search:setup` builds it. Works on code that does not compile. |
| [`statechart`](plugins/statechart) | Checks a TLA+ model of a system that moves between states with TLC, and draws it as a Mermaid statechart with the shortest path to each state that breaks a rule. Adapted from the statechart skill in poteto's pstack (Lauren Tan, MIT). Adds a setup script that needs no mise, a Pele render script, and a method for modelling code you maintain. Call it as `/statechart`, or let Claude or another agent pick it up when a change touches state logic. |
| [`repo-healthcheck`](plugins/repo-healthcheck) | Measures how well an existing repository is guarded and where it needs work: lint, types, static analysis, tests, coverage, CI, setup, docs, agent instructions (does AGENTS.md or CLAUDE.md state the tech stack and point to the architecture decisions), dependencies, file sizes and git hotspots for Python, TypeScript/JavaScript, Rust, Java, Go and Kotlin. A documents repository (PRDs, a handbook) gets a Markdown lint and a check of its in-repository links instead of tests. Each dimension gets a level from absent to effective. Cheap checks run at once; running tools or tests and LLM code reading wait for your consent. Writes a ranked Markdown report and changes no project file. |
| [`reframe`](https://github.com/cursor/plugins/tree/main/pstack) | Teaches the expert words for what you are building, borrows words from neighboring fields that solved the same problem, and rewrites your description with them. By Lauren Tan (poteto's pstack, MIT), not copied here: the catalog loads it unchanged from its own repository at a fixed commit. It runs only when you type `/reframe`. |

## Install

### Claude Code

```text
/plugin marketplace add ronicayu/ronica-skills
/plugin install writing-editor@ronica-skills
/plugin install architecture-design@ronica-skills
/plugin install agentic-team@ronica-skills
/plugin install principles@ronica-skills
/plugin install telegram-send@ronica-skills
/plugin install taskgraph@ronica-skills
/plugin install evidence-search@ronica-skills
/plugin install statechart@ronica-skills
/plugin install repo-healthcheck@ronica-skills
/plugin install reframe@ronica-skills
```

Skills then trigger on their own descriptions, or explicitly via
`/writing-editor`, `/architecture-design`, `/telegram-send`, `/taskgraph`,
`/evidence-search`, and `/repo-healthcheck`.
The inputs skill of `architecture-design` runs as
`/architecture-design:architecture-inputs`.
`statechart` runs as `/statechart`, or when Claude or another agent picks it
up for a change to state logic; its setup and attribution are in the [statechart README](plugins/statechart/README.md).
After installing `agentic-team`, select `agentic-team:manager` in the agent
picker, invoke it with `@agent-agentic-team:manager`, or type
`/agentic-team:manager` in an existing session. In each repository
where you use the Manager, run `/agentic-team:setup` to create its
`.agentic-team.toml` project config. See the
[agentic-team README](plugins/agentic-team/README.md) for the quickstart and
the [reference](plugins/agentic-team/docs/reference.md) for every setting.

`telegram-send` reads its bot token and chat id from
`~/.config/telegram-send/credentials` (mode 600); its `references/setup.md`
walks through creating the bot and finding the chat id.

## Layout

```text
ronica-skills/
├── .claude-plugin/marketplace.json      # Claude Code catalog
├── plugins/<plugin>/
│   ├── .claude-plugin/plugin.json       # Claude Code manifest
│   ├── skills/<skill>/SKILL.md          # Claude Code skills
│   ├── agents/<agent>.md                # Claude Code subagents
│   ├── commands/<command>.md           # Claude Code commands
│   ├── hooks/hooks.json                # Claude Code lifecycle hooks
│   ├── .mcp.json / .lsp.json           # Claude Code tool servers
│   ├── output-styles/<style>.md        # Claude Code output styles
│   └── workflows/<workflow>.js         # Claude Code workflows
├── scripts/validate.sh
└── docs/                                # design notes
```

## Plugin components

Claude Code plugins can bundle skills, subagents, commands, hooks, MCP and LSP
servers, output styles, and workflows. A plugin can contain any combination of
these components, including no skills.

Use the conventional paths in the layout above, or declare custom component
paths in `.claude-plugin/plugin.json`. See
[plugin-components.md](docs/plugin-components.md) for examples, validation
scope, and notes on adding a component-only plugin.

Plugin sources in `marketplace.json` are bare names, resolved under
`metadata.pluginRoot` (`./plugins`). That resolution needs Claude Code 2.1.239
or newer; on older versions, spell sources out as `./plugins/<plugin>`.

## Adding a plugin

1. Copy the template:

   ```sh
   cp -R templates/plugin-template plugins/my-plugin
   ```

2. Add the components the plugin provides. Remove the sample skill if your
   plugin does not provide one.
3. For each skill, set its frontmatter `name` to match its directory. For each
   Claude Code agent, include `name` and `description` in its frontmatter.
4. Fill in `name`, `description`, and `version` in the Claude Code manifest.
   The plugin name and version must agree with the `marketplace.json` entry.
5. Register the plugin in `.claude-plugin/marketplace.json` with
   `"source": "my-plugin"`.
6. Run `./scripts/validate.sh`.

Write descriptions to say *when to use the skill*, not just what it is — that
text is the whole basis on which the model decides to load it. Keep it under
1024 characters.

## Validation

```sh
./scripts/validate.sh
```

Checks that the catalog parses, every `source` resolves, Claude Code manifests
are valid, required frontmatter is present, supported JSON configuration files
parse, and no plugin directory is left unregistered. Runs in CI on pushes and
PRs to `main`.

## License

MIT — see [LICENSE](LICENSE).
