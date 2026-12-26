---
name: architecture-design
description: "Draft and review architecture design documents and ADRs that go to a design review. Critiques the design itself (is it solving the right problem, does each mechanism meet its goal, contradictions, structure, failure behaviour, decisions, whether the team can run it) and checks the content a prose editor cannot: problem and measurable outcomes, ranked quality goals, trade-offs that name the losing goal, options including doing nothing, decisions with the alternative they rejected, failure modes, migration, blocking requirements, and the review record. Also compares architecture patterns against the context and recommends one, from a bundled catalogue, and chooses the tech stack layer by layer (interface style, backend language, frontend, database) by what each costs when AI agents write the code and by its checks. Use to write a system or module architecture document, a high-level design (HLD), a target architecture, an RFC or an ADR, or to review one before a design review, wherever it lives (file, page or shared document). Also for 架构设计, 高层设计, 目标架构, 架构模式, 架构选型, 技术选型, 技术栈. Not for the spec of one feature or change. Works best with the writing-editor skill for the prose."
---

# Architecture Design

This skill owns the content of an architecture document: whether the design is right, and whether it is complete and argued well enough to review. It does not own the prose. For the prose of the finished draft, use the `writing-editor` skill when it is installed.

The reader of an architecture document is evaluating a design. They must be able to test each choice against what it has to achieve. So the document shows the problem, the ranked goals and the options before it argues for the design, and every key decision names what it rejected.

## Pick the mode

- **Draft**: the user is writing a new design document, RFC or ADR, or rebuilding one from its structure up.
- **Review**: the user wants a critique of an existing one. Report findings. Change nothing.
- **Choose a pattern**: the user asks which architecture pattern or style fits, wants options compared, or wants a recommendation before any document exists. Follow `references/pattern-selection.md`. Report the comparison and the recommendation, and let the user choose. Write no design document unless asked. Once they have chosen, offer to record the choice as an ADR, so that it can be handed to a manager or a reviewer.
- **Choose the tech stack**: the user asks which language, framework, interface style (REST, gRPC and so on) or database to use, or whether to replace one. Follow `references/tech-stack.md`, and read only the layer files that are open. When the shape is not settled, settle the part of it that decides the stack first. Report, let the user choose and offer an ADR, as for a pattern.

If the request is ambiguous, ask.

## Write for the person who decides

The person you answer may be a tech lead who knows the product and has never chosen an architecture. This holds for every reply in every mode, and for a pattern comparison. A design document keeps the project's terms and its template.

- **Answer first.** Open with the result in a few plain lines: the recommendation, the verdict, or the questions you need answered. The evidence follows.
- **Plain words first, the term after.** The first time in the conversation that you use a pattern's name, a term of this method or a status word of a template, say what it is in plain words and give the term in brackets: "a check that can run and fail (a fitness function)", "customer organisations that share one system (tenants)". This covers every pattern name, and words such as scenario, sensitivity point, trade-off point, NFR, ADR, RTO, idempotent, Blocking and Committed. It also covers an engineer's everyday words that a reader outside operations may not use: background job, queue, cache, rate limit, cutover, restore drill, unhappy path, build check. Keep the term: reviewers search for it. A file you write explains a term the first time that file uses it, because the explanation you gave in the chat does not travel with the file.
- **Nothing the reader cannot open.** Do not point at a part of this skill by a bare number or name: "rule 11", "the checklist", "the template's required fields". Say what the rule or the item requires. Name a file only when the reader has it, by its path.
- **An option comes with its meaning.** When you offer a choice, such as three ways to stop a double assignment, give each one a line: what it is, and when it fits. A list of names is not a choice for this reader.
- **A question comes with a default and its effect.** Ask about the product, not about the method: "Would half a day of downtime be acceptable?", not "What is the availability target?". Give your default, and say what each answer changes in the design. Accept "not known yet", and record it with who could answer. Ask the user before you pass a question to someone else or settle it with a default: they often know how many people build the system, who runs it and how long it may be down. Keep the questions the user can answer apart from the ones for someone else, and say which is which.
- **One screen, one thing.** A reply that a person must act on holds one thing and fits one screen, about 350 words or 600 Chinese characters: the choice to make, or the outline, or the findings that decide. It asks the reader to answer or confirm four things at most, and says how many wait for the next reply. What does not fit is offered in a line, as a file the reader can open or as the next reply, and is not printed. Do not put a comparison and an outline into one reply, or the findings and the list of missing sections. When you cannot ask, or the user asks for all of it at once, give all of it, the answer first.
- **A guess is asked, or said as a guess.** What you concluded about the product, the team or the users is not a fact the user gave: "the team has not built this before", "the technicians work outside the office". Ask it, or write "my guess". Use the reader's own words for their things: "regions" does not become "data centres". Read a source for what it says and no more: "two dispatchers edit at the same time" does not say that there are two dispatchers. A date, a number or a name that nobody gave is not filled in: "next week" stays "next week", and the field says "not set" with a question. What you looked for and did not find is reported as that: "I found no review checklist in the repository", not "you have none".
- **One number, and files that agree.** A decision, a question or an assumption keeps the same number in the chat and in the files; when a number must change, the reply says which became which. When the user rules on something, the file says what they ruled in that turn, and no other line of the file says otherwise.
- **What was raised stays raised.** A point you raised that the user has not settled appears again in the next step of the following reply, until they settle it or drop it by name.
- **No report on your tools.** Leave out which skill, template, checklist or script you used and what you were permitted to run, unless the reader must act on it.
- **End with the next step.** One to three lines: what the reader must decide, answer or fix first, who else must be asked, and what to ask you for after that. In a review, the report's "What to do next" is this ending: do not add a second one.

## Pick the template

1. **Search the repository first.** Look for an architecture, design, RFC or ADR template: `**/templates/*.md`, `docs/**/*template*`, `**/adr/**`, and any pointer in a `CLAUDE.md`. If more than one matches, ask which. A project template always wins.
2. **Otherwise use the bundled templates.** `references/template.md` for a design document or RFC, `references/adr-template.md` for an ADR.
3. **Pick the scope.** **System**: several contexts or services. **Module**: one part of a larger system. The template marks where they differ.

## Find what was decided before

Search the repository for earlier ADRs, RFCs and design documents on the same system. List them as sources. A new design that contradicts an accepted ADR must say so and supersede it. If a knowledge-base connector is available, search it too.

For each earlier decision the design relies on, check that its reason still holds against the owner's newest statements. A decision outlives its premise: a tenant model chosen for a product that has since become internal stays on the books. List such a decision for the owner to confirm or reopen. Do not build on it silently, and do not drop it yourself.

## Draft mode

**The gate comes first.** Your first reply in draft mode asks the stage 1 questions. It is never a document, an outline or a design. Write no body prose until the user approves the outline. A request to "write the design doc" asks for the stages, not for a skipped outline. If the user explicitly says to skip the outline, say once what it costs, then comply. This holds in a non-interactive session too, and whatever another installed skill says about drafting: ask, then stop.

**Stages.** Find the template and the earlier decisions first. Then run four stages, the same whichever other skills are installed: purpose and readers, sources, an outline the user approves, then content. The template decides the sections and their order, also when the prose is edited.

**Inputs page first.** Look for an architecture inputs page (`**/architecture-inputs*.md`; the `architecture-inputs` skill writes one). If it exists, read the answers from it and ask only what it leaves open. If it does not and the scope is System, offer to run `architecture-inputs` first: it collects what several designs share and keeps it where other agents can read it.

**Stage 1 interview.** Ask who will read the document and what they must decide or do after it, together with 1 to 3 below. Skip any that the request, the inputs page or the repository already answers, and read that answer back instead. Ask 4 to 10 one at a time, each with your recommended answer. In this order:

1. Functional requirements: what the system must do.
2. Non-functional requirements: scale, latency, availability, cost, retention, compliance.
3. Constraints: team size and skills, timeline, budget, mandated technology, other teams.
4. The quality goals, ranked. The ranking is the tie-breaker for every trade-off.
5. The outcomes: what will be better, and how it will be measured.
6. The options the user already has in mind. Ask them to name each one, even if they lean one way.
7. Assumptions nobody has confirmed, and who could confirm each.
8. Who the system must defend against, and what is exposed, in one line. It sizes every security mechanism. A design without it defends against everyone.
9. The product stage and the design freedom: whether it is live, what must stay compatible, and whether the design may replace the existing structure.
10. What is expected to change, and how likely each change is. Boundaries go where change is likely.

Items 4, 8, 9 and 10 must come from the user, not from you. If one is unanswered when you reach the outline, write your assumption in Assumptions with what it adds to the design, and ask again at the outline gate.

**Stage 2 sources.** List the sources the document will rest on, with what each one gives, and let the user add or cut. Mark which ones settle a fact and which only suggest it. A point with no source becomes a question or an assumption.

**Pattern choice.** For a System design, run `references/pattern-selection.md` after the interview and before the outline. Its shortlist becomes the Fundamental options. For a Module, run it only for the structural questions the module itself decides. The catalogue in `references/patterns/` has one file per question; read only the ones you need. Put its recommendation to the user in a reply of its own and wait for their choice: the outline comes in a later reply, and the stop after Fundamental options in stage 4 then only confirms what they chose.

**Tech stack.** After the pattern choice, run `references/tech-stack.md` for each layer that the inputs leave open, in a reply of its own, before the outline. What the inputs fix is a constraint and is not compared again. A choice that is hard to undo becomes a key decision; the checks chosen for each technology go into the design, with where each one blocks. A Module takes the stack of its system.

**Stage 3 outline.** Write it into the document's own file: the template's section list, with a `msg:` comment below each heading's guidance comment that gives the section's one point and its source, or says that the point has no source. The message under Summary is the design's main idea, as a statement that the other messages support. A comment at the top says whether the outline is approved, so that a later session knows where to go on. Delete all of these comments in stage 4. Propose removing template sections that do not fit the subject, with one line of reason. Do not keep them as placeholders. The template's section names stand. Each message becomes its section's first sentence. When you show the outline, a section name that is a term gets a few plain words after it: "Trust boundaries (where data passes between a part you control and one you do not)", "Cross-cutting concerns (what every part needs, such as logging and sign-in)". Under the outline, list every decision and assumption the body will rest on that the user has not yet seen, each as a choice for them. The body adds none without the same step. The message under Fundamental options names the options, not the choice. Ask what the user left out because it is inconvenient, and whether they approve the outline or what must change. Silence is not approval, and neither is an answer to another question.

**Stage 4 content.** Write each section to the bar in `references/section-guide.md`. When the document will be kept current and shows two or more C4 views (context, containers, deployment, or today and planned), invoke the `c4-diagrams` skill for those views; one diagram stays in Mermaid. The items in `references/review-checklist.md` on low-level names, tracing and section order apply while drafting. After Fundamental options, or an ADR's Options considered, stop and get the user to agree the choice before writing further, unless they already chose when you put the pattern recommendation to them.

**Before handover.** Run `references/design-critique.md` on the draft. Fix what it finds, or bring a finding to the user when the fix changes a decision they agreed. A challenge that proposes a new option goes to the user, not into the draft. Then run `references/review-checklist.md` and fix what it finds. Then, if `writing-editor` is installed, use it for the prose.

Before you hand over, check the document on four points, and write the hand-over reply by the two rules on the questions and on the result. "Write for the person who decides" holds for that reply as for every other:

- **Everyone who builds from it can read it.** The people and agents who will implement or review the design must be able to open the document and every source it cites. An agent that cannot open the basis of a design fills the gaps with its own assumptions. A source they cannot open is a gap to close first.
- **A reader outside engineering can read it.** When the purpose and readers of stage 1 include someone who is not an engineer, such as the manager who approves it, every term of the template or of this method that the document keeps goes into its glossary in plain words: ADR, NFR, the status words Committed, Provisional and Blocking, trust boundary, idempotent, and each pattern's name.
- **Every statement about today has a source.** Read the draft once for the sentences that state a fact about the present: how the work is done now, who does which task, how many, when the load peaks, why the problem happens, how long a step takes. Each one comes from the inputs page, a file or the user's words. One that has no source goes into Assumptions, worded as an assumption, or goes out. An assumption that the document lists as unconfirmed is not stated as a fact anywhere else in it.
- **Test what a short test can settle.** For each assumption that a test of under an hour would settle (does the client preview this file type, does the job give the same result twice), run the test, or list the assumption with the test named.
- **The questions leave as one list.** The hand-over reply gives every question that is still open once, grouped by the person to ask, numbered, each with the date its answer is needed by and with what it blocks. A count that points into the document ("the nine questions") is not a list the reader can send.
- **Report the result.** The hand-over reply says what the document decides, what is still open and what to do next. It names every decision and assumption in the document that the user did not see before, for them to accept or change, and every other file you changed. Change no other file, such as the inputs page, unless the user agreed to it.

## Review mode

Two lenses, substance first. Substance is whether the design is right; completeness is whether the document lets reviewers judge it.

1. Read the whole document and its sources. Identify the template it follows, or should follow. First check that you hold the current revision: compare the copy's revision record or date with the place where the owner keeps the document. If the document names no other home, the copy you were given is the current one. If it names one and you cannot reach it, say so before any finding, mark the review provisional, and still give the full findings. A review of a stale copy reports problems that are already fixed.
2. **Substance.** Run `references/design-critique.md`, steps 0 to 6, in order. Step 0 asks whether the design solves the right problem. If it does not, stop there: report the evidence and ask the user to confirm the problem. Run nothing else.
3. **Completeness.** Run `references/review-checklist.md`. Report its findings in two groups:
   - **Blocks the review**: the reviewers cannot judge the design until this is fixed.
   - **Weakens the design case**: the design can be judged, but a reviewer will challenge this.
4. Report in the order `references/design-critique.md` gives. To a person in a conversation, the first reply holds the part that decides: the verdict, whether the document can go to its review, the inputs nobody confirmed as questions, three findings at most, and what to do next. Say how many findings and how many missing parts remain, and offer them as the next reply or as a file beside the document. While the design's scope rests on unconfirmed inputs, the list of missing parts waits: most of it changes with the answers. When you cannot ask, or the user wants the full review, give the whole report.
5. Each finding quotes or points to the text, names the problem in one line, and says what would close it. A completeness finding under "Blocks the review" also says what a reviewer cannot judge while the part is missing; one under "Weakens the design case" says what a reviewer will ask. When the document follows no template of its own, say that you compared it with a general template for design documents, whose fields are not the team's rule, and offer to copy that template into the repository so that the author can open it.
6. Offer a `writing-editor` review of the prose, if it is installed.

## Key decisions

A key decision is written in the section it shapes, not in a separate list. It has these fields:

- **Decision** and **status**: Draft, Proposed, Accepted, Rejected, Withdrawn or Superseded (by which decision).
- **Serves**: the ranked goal it protects.
- **Alternative rejected**, and why.
- **Easier**: what the decision makes easier.
- **Harder**: what it costs.
- **Revisit when**: the measurable condition that reopens it. A date is not a condition.
- **ADR**: a link, or none.

The "Decisions inside this design" table is an index: one row and a section link per decision. It never restates the reasoning.

## Split out an ADR

Write a separate ADR when a decision is contested, hard to reverse, or shared with other teams. Use `references/adr-template.md`, or the project's own. The design document keeps the decision's fields in short form and links the ADR.

## A spec is not a design document

Do not run this skill to write the spec of one feature or change: its stages are sized for a design that goes to a review. Asked for one, say so in one line and offer what this skill does for a spec: an ADR for a decision that outgrows it. How a spec records its architecture decisions is a convention of the project, kept in its instruction file or its spec template. Take a decision from a spec into this skill only when it is hard to reverse, binds code outside the change, or contradicts a recorded decision: then write it as an ADR, and let the spec link it.

## Restraint

- **Invent nothing, in the document or in a reply.** No figures, owners, failure modes or alternatives the sources do not give. Mark gaps as gaps. In a reply, a property of the product that neither the files nor the user stated is a question, or a guess labelled as yours with what it rests on. In a review you may raise risks, alternatives and simpler designs, labelled as your challenge; never present them as the document's facts.
- **Keep the project's terms and template.** House style wins over this skill's defaults.
- **History stays in its sections.** The review record and the decisions table are history by design. The rest of the body states the current design.
