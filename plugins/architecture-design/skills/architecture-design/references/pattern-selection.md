# Choosing an architecture pattern

How to go from the design's inputs to a recommended pattern. A pattern is a shape, not a product: "one deployable with module boundaries", not a framework. The catalogue in `patterns/` gives each shape's fit, cost and usual failure, so that the comparison rests on more than what the author happens to know.

## Before you start

A pattern fits a context, so the context must be known. Read the architecture inputs page, or the document's own goals and constraints. You need at least:

- the ranked quality goals;
- the product stage and how much of the existing structure may be replaced;
- who the system must defend against;
- the expected changes, with their likelihood;
- team size, and where it runs.

If one of the first four is missing or is only the author's assumption, say so first. Then either stop and ask, or give a recommendation for each plausible answer and say which input decides between them. A firm recommendation on a guessed input is the failure this method exists to prevent.

Check the inputs page itself before you lean on it. A line that contradicts another line on the page, a source it cites that you cannot open, and a date older than the owner's newest statement each make the affected line open, not a fact. Name them first.

## Step 1: Pick the questions that are open

A system design answers several structural questions. Not all are open in every design: an earlier decision the owner marked fixed closes one. List the open ones, in this order, and read only the catalogue files you need.

| Question | Catalogue file |
| --- | --- |
| How is the system split into parts, and how are they deployed? | `patterns/structure.md` |
| Who owns each kind of data, and how consistent must reads be? | `patterns/data.md` |
| How do the parts, and outside systems, talk to each other? | `patterns/integration.md` |
| How do long tasks, approvals and multi-step flows run? | `patterns/workflow.md` |
| How many copies run, for whom, and how are organisations kept apart? | `patterns/deployment.md` |

Patterns compose: one per question. Decide the structure first, because it limits the others.

## Step 2: Shortlist

For each open question, name two to four candidates:

- the simplest shape that could meet the top two goals;
- keeping what exists, when something exists;
- the shapes whose "Fits when" lines match the inputs;
- any option the user already has in mind, in their words.

A candidate that is only there to lose is not a candidate. The catalogue is not complete: you may add a shape it lacks, written in the same fields.

## Step 3: Knock out, then compare

**Knock out first.** A candidate that breaks a fixed constraint is out: the team cannot run it, an earlier fixed decision forbids it, the stage rules it out. Give the reason in one line and keep the candidate in the table, so the reader sees it was considered.

**Compare the rest** in one table per question. The columns are the ranked goals in order, then the likely changes, then the cost to build and to run with the stated team.

| Candidate | Goal 1 | Goal 2 | Goal 3 | Likely change: … | Build and run |
| --- | --- | --- | --- | --- | --- |

- Each cell says **helps**, **neutral** or **hurts**, with the reason in a few words.
- Each reason points to an input: a goal, a constraint, a number, a change. A reason with no input behind it is an opinion.
- Do not score with numbers. A weighted sum hides the one cell that decides.
- A change the inputs call unlikely earns no credit. Paying for it is a cost.
- A change the inputs call possible gets no column. Name it under "What would change the answer".
- A likely change that restates a goal shares that goal's column.
- A ranked goal that asks for a part to be replaceable counts like a likely change: it can earn a boundary.

## Step 4: Recommend

Recommend, for each question, the candidate that serves the highest-ranked goal without failing a lower one outright. When two are close, or the inputs fall between two shapes' "Fits when" lines, choose the simpler: fewer deployables, fewer stores, fewer moving parts to run. Name the measure that would move the choice to the heavier one.

State with the recommendation:

- **Why it wins**, in one sentence that names the goal and the input.
- **What it loses**: the lower goal or the change it makes harder.
- **What would change the answer**: the input that, if it moved, would make another candidate win. This becomes the decision's "Revisit when".
- **Start with**: the smallest version that still has the shape.

## Step 5: Hand the choice to the user

Show the candidates, the table and the recommendation, and stop. The user chooses. In draft mode this is the stop after Fundamental options: write nothing that depends on the choice until they agree. Record the choice as a key decision, with the rejected candidates as its alternatives.

## Rules

- **No technology.** Name the shape. A product name appears only when the inputs already fix it.
- **No pattern for its own sake.** If the simplest shape meets the goals, recommend it, and say what the heavier shapes would have bought and why the inputs do not ask for it.
- **Say when the inputs are thin.** A recommendation that rests on a `default` line says which line.
- **In review mode**, use the catalogue to check the document's options: a realistic shape it left out, the simpler one above all, is your challenge.
