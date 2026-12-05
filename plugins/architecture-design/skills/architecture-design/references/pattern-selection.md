# Choosing an architecture pattern

How to go from the design's inputs to a recommended pattern. A pattern is a shape, not a product: "one deployable with module boundaries", not a framework. The catalogue in `patterns/` gives each shape's fit, cost and usual failure, so that the comparison rests on more than what the author happens to know. It heads each shape with the common name where one exists and gives the shape in plain words on the first line. Use the same name in the comparison, and say the shape in plain words the first time.

## Before you start

A pattern fits a context, so the context must be known. Read the architecture inputs page, or the document's own goals and constraints. You need at least:

- the ranked quality goals;
- the product stage and how much of the existing structure may be replaced;
- who the system must defend against;
- the expected changes, with their likelihood;
- team size, and where it runs.

If one of the first four is missing or is only the author's assumption, say so first. Then either stop and ask, or give a recommendation for each plausible answer and say which input decides between them. A firm recommendation on a guessed input is the failure this method exists to prevent.

Check the inputs page itself before you lean on it. A line that contradicts another line on the page, a source it cites that you cannot open, and a date older than the owner's newest statement each make the affected line open, not a fact. Name them first. A contradiction opens only what the two lines disagree on: the rest of each line stands.

## Step 1: Pick the questions that are open

A system design answers several structural questions. Not all are open in every design: an earlier decision the owner marked fixed closes one. List the open ones, in this order, and read only the catalogue files you need.

| Question | Catalogue file |
| --- | --- |
| How is the system split into parts, and how are they deployed? | `patterns/structure.md` |
| Who owns each kind of data, and how consistent must reads be? | `patterns/data.md` |
| How do the parts, and outside systems, talk to each other? | `patterns/integration.md` |
| How do long tasks, approvals and multi-step flows run? | `patterns/workflow.md` |
| How many copies run, for whom, and how are organisations kept apart? | `patterns/deployment.md` |

Patterns compose: one per question. `patterns/deployment.md` answers two questions, how many copies run and how organisations are kept apart, so it gives one pattern for each. A combination rule may also require a second pattern from the same file, as event sourcing requires CQRS. Decide the structure first, because it limits the others.

## Step 2: Shortlist

For each open question, name two to four candidates:

- the simplest shape that could meet the top two goals;
- keeping what exists, when something exists;
- the shapes whose "Fits when" lines match the inputs;
- any option the user already has in mind, in their words.

A candidate that is only there to lose is not a candidate. The catalogue is not complete: you may add a shape it lacks, written in the same fields.

## Step 3: Write the goals as scenarios

A goal such as "easy to change" or "reliable" cannot be compared against: every candidate claims it. Rewrite each ranked goal, and each likely change, as one scenario that a candidate either meets or does not. A scenario has six parts:

| Part | Says |
| --- | --- |
| Source of stimulus | who or what causes it: a user, another system, a developer, a fault |
| Stimulus | what happens |
| Artifact | the part of the system it hits |
| Environment | under what conditions: normal load, peak, during an upgrade, with a dependency down |
| Response | what the system does |
| Response measure | the number that says it did, so that the scenario can be tested |

- Use the inputs' own numbers. Where the inputs give none, write the scenario without a measure and mark it `no measure`. Do not invent one: a missing measure is a question for the owner.
- One scenario for each of the top two goals at least; three to six in all. Keep the rank order: S1 is the top goal's scenario.
- A scenario is one or two lines. Example: "S2: two staff confirm the same specification within a second (source of stimulus, stimulus) during normal work (environment); the approval record (artifact) keeps one confirmation and tells the second person the version is already confirmed (response); no duplicate records, checked by a test (response measure)."

## Step 4: Knock out, then compare

**Knock out first.** A candidate that breaks a fixed constraint is out: the team cannot run it, an earlier fixed decision forbids it, the stage rules it out. Give the reason in one line and keep the candidate in the table, so the reader sees it was considered.

**Compare the rest** in one table per question. The columns are the scenarios in rank order, then the cost to build and to run with the stated team. Leave out a scenario that the question cannot affect.

| Candidate | S1 | S2 | S3 | S4 (likely change) | Build and run |
| --- | --- | --- | --- | --- | --- |

- Each cell says **helps**, **neutral** or **hurts**, with the reason in a few words: what this candidate does when the scenario happens.
- Each reason points to an input: a constraint, a number, a line of the inputs page. A reason with no input behind it is an opinion.
- Do not score with numbers. A weighted sum hides the one cell that decides.
- A change the inputs call unlikely earns no credit. Paying for it is a cost.
- A change the inputs call possible gets no scenario. Name it under "What would change the answer".
- A likely change that restates a goal shares that goal's scenario.
- A ranked goal that asks for a part to be replaceable counts like a likely change: it can earn a boundary.

## Step 5: Check that the choices combine

Patterns compose, one per question, but not every set fits together. Before you recommend, check the set you are about to recommend against `patterns/combinations.md`. A set that breaks a rule there is not a recommendation: change the lower-ranked choice, and say which rule decided it.

## Step 6: Recommend

Recommend one candidate for each question: the one that serves the highest-ranked goal without failing a lower one outright. When two are close, or the inputs fall between two shapes' "Fits when" lines, choose the simpler: fewer deployables, fewer stores, fewer moving parts to run. Name the measure that would move the choice to the heavier one.

State with the recommendation:

- **Why it wins**, in one sentence that names the goal and the input.
- **What it loses**: the lower goal or the change it makes harder.
- **Considered and rejected**: every other candidate on the shortlist, the knocked-out ones included, closest first. Give each one line: the scenario or the constraint it lost on, and the input behind it. "Rejected: microservices, because one team of three cannot run five deployables (inputs, team)." The reader must be able to see what was weighed without reading the table.
- **Sensitivity points**: the one or two properties of the recommended shape that a scenario's result depends on, for example "the version check and the approval share one transaction". If the design later changes such a property, walk that scenario again.
- **Trade-off points**: a property that helps one scenario and hurts another. Name both scenarios and say which the ranking lets win.
- **What would change the answer**: the input that, if it moved, would make another candidate win. Write it as a fitness function, a check that can run and fail: what is measured, the threshold, and where it runs (a build rule, a test, a monitor, a count taken each quarter). "When the team grows" is not a check. "Releases blocked by another team's change, counted each month: more than zero for two months" is. This becomes the decision's "Revisit when".
- **Start with**: the smallest version that still has the shape.

## Step 7: Hand the choice to the user

Show the scenarios, the candidates, the tables and the recommendation, and stop. The user chooses. In draft mode this is the stop after Fundamental options: write nothing that depends on the choice until they agree. Record the choice as a key decision. Its alternatives are the rejected candidates, each with the reason it was rejected.

## Rules

- **No technology.** Name the shape. A product name appears only when the inputs already fix it.
- **No pattern for its own sake.** If the simplest shape meets the goals, recommend it, and say what the heavier shapes would have bought and why the inputs do not ask for it.
- **Say when the inputs are thin.** A recommendation that rests on a `default` line says which line.
- **In review mode**, use the catalogue to check the document's options: a realistic shape it left out, the simpler one above all, is your challenge.

## Sources of the method's terms

- The six parts of a quality attribute scenario: Bass, Clements and Kazman, *Software Architecture in Practice*, 3rd edition, 2012, section 4.4 (https://ptgmedia.pearsoncmg.com/images/9780321815736/samplepages/0321815734.pdf).
- Sensitivity points and trade-off points: Kazman, Klein and Clements, *ATAM: Method for Architecture Evaluation*, CMU/SEI-2000-TR-004, 2000, section 7.2, where the second is spelled "tradeoff point" (https://www.sei.cmu.edu/documents/629/2000_005_001_13706.pdf).
- Fitness function: Ford, Parsons and Kua, *Building Evolutionary Architectures*, 2017, in the authors' own summary (https://evolutionaryarchitecture.com/precis.html).
