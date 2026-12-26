# architecture-design

Helps a tech lead prepare, choose, write and check a system design with Claude.

You do not need to be an architect to use it. You need to know your product: who uses it, what must not go wrong, and what is likely to change. The skills read your repository, ask for what it cannot show, a few questions at a time, and say what each answer changes in the design.

## The four jobs

| Job | Use it when | Say something like | You get |
| --- | --- | --- | --- |
| 1. Collect the inputs | Before you design a system or a large change | "Collect the architecture inputs for the order system." | One page in your repository, `architecture-inputs.md`. Every fact on it names its source. A short list of questions for you is at the top |
| 2. Choose a pattern | You ask "one service or several?", "do we need a queue?", "how do we keep customers apart?" | "Which architecture pattern fits the order system? Use the inputs page." | Two to four candidate shapes for each open question, one recommendation, and the reason each other shape was rejected. Once you have chosen, ask for the one-page record of the decision to hand to your manager or a reviewer |
| 2b. Choose the tech stack | You ask "Go or Rust?", "REST or gRPC?", "which database?", or "should we replace what we have?" | "Choose the tech stack for the order system. Use the inputs page." | For each open layer, at most three options and one recommendation: what each costs when AI agents write the code, and which checks it has. Choices that are hard to undo can go into a one-page record |
| 3. Draft the design | You need a design document, an RFC (a design proposal sent to others for comment) or an ADR (a short record of one decision) | "Write the architecture design for the order system." | Questions first, then the choice of structure, then an outline for you to approve, then the document |
| 4. Review a design | Before a design review, of your document or someone else's | "Review docs/design/order-system.md before the design review." | Findings: where the design fails or is at risk, and what the document does not yet show. Nothing is changed |

A fifth job is optional: **keep the diagrams as one model**. When a design will be kept current and shows the system in two or more C4 diagrams (the system among its users, its parts, where it runs), say "Keep the C4 diagrams of the order system as one model." You get one file, `workspace.dsl`, that defines every part once, one SVG picture per diagram, and a check that fails when a picture is older than the file. It needs `structurizr-cli` (which needs Java) and Graphviz on your computer; no browser. For one diagram in a short document, the design skill writes Mermaid and you need none of this.

For a new system, do them in this order. For a change to a system that already has a design, start at 3: it reads the inputs page, or offers job 1 if there is none.

Every reply opens with the answer, explains a term the first time it uses it, fits about one screen, and ends with what to do next. What does not fit is offered as a file or as the next reply: ask for it when you want it. If a reply uses a word you do not know or asks something you cannot answer, say so: "I don't know what that means" and "I don't know yet" are both answers it works with.

## Install

Type these two lines in Claude Code, one after the other:

```text
/plugin marketplace add ronicayu/ronica-skills
/plugin install architecture-design@ronica-skills
```

The skills start on their own when you ask in words like the ones in the table. To start one by name, type `/architecture-design:architecture-inputs` for job 1, `/architecture-design:architecture-design` for jobs 2 to 4, or `/architecture-design:c4-diagrams` for the diagrams.

Install the `writing-editor` plugin as well if you can, with `/plugin install writing-editor@ronica-skills`. It checks the prose of the document; this plugin checks the design.

## What it asks you

Most answers are in your repository, and the skills read it before they ask anything. Four answers must come from you, because a wrong guess at any of them changes the whole design.

| It asks | In plain words | What the answer changes |
| --- | --- | --- |
| Who must the system defend against, and what is exposed? | Who could misuse it: careless staff, a logged-in customer, anyone on the internet? Which parts can they reach? | Every security mechanism. With no answer a design defends against everyone, and each defence must be built and run |
| What stage is the product at, and how free is the design? | Is it live? Which data or interfaces must keep working? May the design replace what exists, or must it fit inside it? | A product that is not live needs no plan for moving old data and no code that keeps old interfaces working |
| Which quality goals come first? | When two goals pull apart, which wins: no lost data, a fast answer, low cost, easy change? | The ranking settles every choice in the design that helps one goal and hurts another (a trade-off) |
| What is likely to change? | More users, a second customer, another way in, such as a mobile app or a partner's system? How likely is each, and when? | A boundary between two parts costs effort. It pays only where change is likely |

How the questions work:

- You get at most three in a round. Each comes with a default answer and one line on what a different answer would change.
- If the default is right, say so. If you do not know yet, say that: it is recorded as open, with who could answer it.
- A rough size is enough: five projects or five hundred.
- Earlier technical decisions, such as the database or a login method, are listed for you to mark **fixed** (the design must keep it) or **open** (the design may change it). The skill does not decide that for you.

## What a first session looks like

Part of the skill's first reply in a test conversation about an invented stock system, after it had read a one-page brief:

> **Where the page stands:** it's a draft with 4 open questions. Each line says where it came from. Anything I assumed is marked as an assumption, and says what it would add to the design if it turns out wrong.
>
> **Questions to answer first** (a short answer here in the chat is enough):
>
> 2. **Who must it guard against, and where will staff use it?** Office computers only, phones or scanners at the shelves, or also from outside the building?
>    *My default:* honest mistakes by our own staff, inside the building. *If it must also stop someone hiding a loss by changing figures, or be reachable from outside:* it needs a strict split between who enters and who approves, and stronger sign-in.
>
> **Who else to ask:** the warehouse manager probably has to answer questions 1 to 3.
>
> Once the four questions are answered, ask me for step 2, the comparison of ways to build it.

You answer in your own words, in the chat. Three or four such rounds take a new system from a brief to a chosen structure with a one-page record of the decision.

## How to read what comes back

### The inputs page

- **The status line.** `Draft, 3 blocking gaps` means three questions are still open, for you or for someone you must ask. `Ready for design` means the four answers above are yours and nothing blocks a design.
- **The labels.** A short paragraph at the top of the page explains them. Every line ends with one: `[said 2026-03-02]` is what you said, with the date. `[found docs/x.md]` was read in a file. `[default]` is the skill's assumption, with what it costs. `[gap]` means nobody knows yet.
- **Blocking questions**, at the top. Answer these first.
- **Defaults in force**, near the end. Read this table before you accept the page. Each row is something the design would be built on that nobody has confirmed.

### The pattern recommendation

- **The recommendation** names one shape for each question, by its common name, with the shape in plain words the first time.
- **What it loses** says what the choice makes harder. Every shape costs something. A recommendation that claims no cost has not been thought through.
- **Considered and rejected** lists every other candidate with the reason it lost. Check that the shape you had in mind is there.
- **What would change the answer** is a check you can run later, for example "releases blocked by another team's change, counted each month". When it trips, open the decision again.
- When the inputs are not confirmed, the answer says so, gives no firm recommendation, and names the input that decides. Answer that input first.
- The choice is yours. Nothing goes into a design document until you agree.

### The review

- The first line says whether the design solves the right problem. If it does not, the review stops there, because no other finding matters yet.
- Each finding names the situation in which the design breaks. **Design fails** means a goal is not met. **Risky** means the design depends on something fragile. **Verified** means the document's own numbers show it. **Suspected** means it needs evidence, and the finding says which.
- **Blocks the review** lists what the reviewers need before they can judge the design. **Weakens the design case** lists what they will challenge.
- **Suspected over-design** marks a mechanism built for a situation nobody confirmed, such as isolation between customers when only one exists.

## What it will not do

- When it compares patterns, it names shapes, not products. "A work queue", not a product that provides one. Products and languages come in the next step, the tech stack.
- It does not choose for you. It recommends, shows what it rejected, and waits.
- It does not invent facts. What nobody knows stays a gap, with who could close it where that is known.
- It does not write code.
- It does not write the spec of one feature or change: its stages are sized for a design that goes to a review. Bring it a decision from a spec only when the decision is hard to reverse, binds code outside the change, or contradicts a recorded decision. It then writes the ADR, and the spec links it.

## Words you will meet

| Word | Meaning |
| --- | --- |
| Pattern | A shape for part of a system, such as "one program that is deployed as a whole, with boundaries between its modules". Not a product and not a framework |
| Quality goal | Something the system must be good at besides its features: no lost data, speed, availability, low cost, easy change |
| Trade-off | A choice that helps one goal and hurts another. The design must say which goal loses |
| Scenario | One concrete situation with a result you can test: "two people confirm the same order within a second; one confirmation is kept" |
| Sensitivity point | A property of the design that a scenario's result depends on. Change it, and check that scenario again |
| Trade-off point | A property that helps one scenario and hurts another |
| Fitness function | A check that can run and fail, and that tells you when to open a decision again |
| NFR | Non-functional requirement: a quality goal with a number, such as "an answer within 800 ms for 95 of 100 requests" |
| ADR | Architecture decision record: one page for one decision, with the options and the reason |
| RFC | A design proposal sent to others for comment |
| HLD | High-level design: the system's parts and how they connect, without the detail of each part |
| Tenant | One customer organisation that shares a system with others and must not see their data |
| Stage | Whether the product is live, and what must keep working if it is |
| Design freedom | Whether the design may replace the existing structure or must fit inside it |
| Default | An assumption the skill made because nobody answered. It always shows its cost |

The catalogue explains each pattern's own name, such as CQRS, saga or strangler fig, on the first line of its entry. Its files are in [`skills/architecture-design/references/patterns/`](skills/architecture-design/references/patterns/).

## The pattern catalogue

Job 2 compares shapes from a catalogue, one file for each structural question. The table lists the patterns of each file, separated by semicolons. Each entry says what the shape is, when it fits, what it costs, how it goes wrong, and the smallest version to start with.

| Question | Patterns |
| --- | --- |
| How is the system split into parts, and how are they deployed? | Layered single deployable; modular monolith; ports and adapters; plug-in core; pipeline; service-based; microservices; event-driven |
| Who owns each kind of data, and how consistent must reads be? | One database with owned schemas; shared database between systems; database per service; system of record with versioned copies; CQRS; event sourcing; artefact store with a metadata database; cache or read replica |
| How do the parts, and outside systems, talk to each other? | In-process call; request and response; work queue; publish and subscribe; pull by polling; webhook; events over a connection you open; anti-corruption layer; transactional outbox; strangler fig |
| How do long tasks, approvals and multi-step flows run? | Do the work in the request; job with a status; orchestration; choreography; saga; approval on a version; model proposes, code checks, person confirms |
| How many copies run, and how are organisations kept apart? | Single node; standby copy; several stateless copies; serverless functions; several regions; installed at the customer; one copy per organisation; shared copy, tenant column; shared application, separate data |

Each "fits when", "costs" and "goes wrong when" line cites a published definition and a public case. The citations are in `skills/architecture-design/references/patterns/provenance/`, and a script checks that each one is there. The catalogue is not complete: the skill may add a shape it lacks and says so when it does.

## The tech stack files

Job 2b first separates two questions: what to choose when nothing exists, and whether something that exists is worth replacing. The second needs a measurement that shows the limit. Then it compares by what an option costs an AI agent: mistakes found late, the length of one edit-and-check round, outdated or hidden behaviour, and the disk and processor time of many working copies. How hard a language is for people to learn does not count. Speed counts only when you give a number.

| File | Holds |
| --- | --- |
| [`tech-stack.md`](skills/architecture-design/references/tech-stack.md) | The steps, and the list of checks to fill in for every option: lint, types, static analysis, architecture rules and more |
| [`api.md`](skills/architecture-design/references/tech-stack/api.md) | REST, operation-style HTTP, Connect, gRPC, GraphQL, shared types, events, WebSocket, webhooks, MCP, and the standard and checks of each |
| [`backend.md`](skills/architecture-design/references/tech-stack/backend.md) | Go, Rust, TypeScript, Python, Java and Kotlin, with a table of checks for each |
| [`frontend.md`](skills/architecture-design/references/tech-stack/frontend.md) | Server-rendered pages, content sites, single-page applications, full-stack frameworks, phone applications |
| [`database.md`](skills/architecture-design/references/tech-stack/database.md) | PostgreSQL first, and when another store earns its place |
| [`combinations.md`](skills/architecture-design/references/tech-stack/combinations.md) | Which choices force or exclude another |

Sources are linked in the text. A line that is only a judgement says so. Each file carries the date it was checked, and the skill looks the facts up again when that is more than six months ago. Background jobs, sign-in, hosting and monitoring have no file yet.

## For maintainers

- `skills/architecture-inputs/scripts/check_inputs_page.py PAGE.md` checks an inputs page: the status line, the source labels, the gate, the defaults, leftover template text and the length.
- `skills/architecture-design/scripts/check_provenance.py` checks the catalogue against its sources. With `--online` it fetches every cited page and looks for each quote.
- `skills/c4-diagrams/scripts/c4_export.py WORKSPACE.dsl --out FOLDER` exports each view of a Structurizr DSL model to an SVG; with `--check` it needs no tool and fails when an SVG is older than the model.
- `python3 -m unittest discover -s plugins/architecture-design/tests` runs the tests of the three scripts and of the tech stack files, from the repository root. The one test that runs the real tools is skipped when they are not installed.
- `evals/` holds nine cases in the `claude plugin eval` layout.
- [`docs/pattern-choice-evaluation.md`](docs/pattern-choice-evaluation.md) reports how the pattern choice was tested, with its limits.
