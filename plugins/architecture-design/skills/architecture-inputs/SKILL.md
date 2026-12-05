---
name: architecture-inputs
description: "Collect the facts a high-level architecture depends on, before any design is written, on one page in the repository: the goal and its measure, the users and how they reach the system, scope and how much of the existing structure may be replaced, who owns which data, the quality goals in rank order with who the system must defend against, constraints and product stage, expected change, and what is already decided. Reads the repository and the conversation first, asks only for what the sources cannot show, gives each question a default and its cost, and labels every line with its source. Use before a system or top-level design, an HLD or a large redesign; when a design request states no users, threat model, product stage or goal ranking; when a design looks over-engineered; before briefing another agent to design. Triggers: architecture inputs, design brief, 架构输入, 顶层设计之前, 架构设计需要哪些信息. Not for writing or reviewing the design itself: use architecture-design."
---

# Architecture Inputs

This skill collects what a high-level architecture depends on and writes it on one page in the repository. It runs before the design. It does not design: it records facts, rankings, decisions and gaps.

**Why it exists.** When a design request leaves a fact out, the designer fills the hole with the safest-looking assumption: a capable attacker, many tenants, live data to migrate, an existing structure that must stay. Each assumption adds mechanisms. Nobody wrote the assumption down, so nobody removes the mechanisms later. Most of the facts that prevent this are not in the code: who the users are, what stage the product is at, who the system must defend against, which goal wins a conflict, what is expected to change. The job here is to make each such fact either sourced, or a visible default with its cost.

## Pick the mode

- **Collect**: no inputs page exists for this product.
- **Update**: a page exists and the user gives new facts or decisions, or a design is about to start and the page may be stale.
- **Check**: the user asks whether there is enough to start designing. Report the gaps. Change nothing.

If the request is ambiguous, ask.

## Find the page and the sources

1. **Look for an existing page.** `**/architecture-inputs*.md`, `docs/**/*constraints*`, `docs/**/*drivers*`, and any pointer in `CLAUDE.md` or `AGENTS.md`. If one exists, use Update mode on it.
2. **Otherwise choose the path.** Use the folder where the project keeps design documents or ADRs, and name the file `architecture-inputs.md`. Say the path before you write. Follow the repository's own rules for adding a document (branch, review, language). If you cannot write there, write where the user says and state that the page is not yet in the repository.
3. **Settle the scope of "the product".** A product may span several repositories or systems. If the request is about the whole product, the page covers the whole product. If that is unclear, ask this first: it decides which sources you read.
4. **Read the sources before asking anything.** Product definition, PRD or README; existing design documents and ADRs, with their status; project instruction files; task or issue notes you can reach; the conversation so far; deployment and configuration files for where it runs. Read code only for cheap facts: entry points, storage, external calls. Do not audit the code.
5. **Say what you could not find, and ask for sources before facts.** If one part of the product has thin sources (one undated specification, say), the cheapest question is "is there a document on this?". A section that would be more than half defaults is not worth filling: write one `gap` line that names the source or the person who would have it.

## The eight inputs

`references/question-bank.md` gives, for each input, what to look for, how to ask, the default a designer falls into when it is missing, and what that default costs. Read it before the first question.

| # | Input | Holds | Why the design needs it |
| --- | --- | --- | --- |
| 1 | Goal and outcomes | The result to improve, its measure, baseline and target, and who judges success | Without a measure, every mechanism looks justified |
| 2 | Users and key flows | Who uses it, how many, how technical, through which entry points; the few end-to-end flows that matter, with their unhappy paths | Entry points fix the trust boundary; flows fix what must be fast and consistent |
| 3 | Scope and design freedom | What the first version does and does not do; the horizon for the rest; whether the design may replace the existing structure | A designer who is not told otherwise patches inside today's boundaries |
| 4 | Data and terms | Each kind of data: its one owner, its size, how long it is kept, who may see it. The terms that carry more than one meaning | Ownership is where boundaries go; a term with two meanings hides two models |
| 5 | Quality goals, ranked | Three to five goals in order, which one loses in a conflict, and one line on who the system must defend against | The ranking breaks every tie. The adversary line sizes every security mechanism |
| 6 | Constraints and stage | Whether it is live; what must stay compatible; existing parts that must be kept; limits of external systems; where it runs and who operates it; team, time, money, regulation | A product that is not live needs no migration, no compatibility layer, no transition period |
| 7 | Expected change | The directions it may grow or change, each with likelihood and horizon | Boundaries belong where change is likely. Making an unlikely change easy is waste |
| 8 | Decided and open | Decisions already made, with who and when; decisions still open; questions only an experiment can answer | Stops a design from reopening settled points or silently settling open ones |

## Read before asking

- **Label every line with its source.** A line without a label is treated as invented. Four labels:
  - `said`: the user's own statement, with the date. A dated answer by the user that a document records counts: `[said 2026-11-15, in docs/x.md]`. A recorded answer with no date, or with no named person, is `found`.
  - `found`: a path, with the document's date if it has one, or `undated`. A decision in a design document counts as the user's only if the document records that they accepted it; otherwise write `found, proposed`.
  - `default`: your assumption, unconfirmed, with its cost. What you concluded from a statement is a `default`, however likely: a data set, a role, a step or a place that the user did not name is not `said`. A `said` line keeps the strength of the statement: "more than 100 users is unlikely" does not become "never more than 100", and "two dispatchers edit at the same time" does not become "there are two dispatchers".
  - `gap`: nothing known and no sensible default. Name the source or the person who would have it.
- **A statement may settle only part of a line.** Label the part it settles `said` and leave the rest `default` or `gap`. "Only our own staff use it, through the chat app" says who the users are. It does not say what the design guards against: record it under Users, and the "Defends against" line stays `default` or `gap`, with a narrower assumption. When a statement does answer part of a gate line, keep that part on the line and put what is still unknown below it, as an indented `- ` item with its own label. The page stays a `Draft` while such an item is a `default` or a `gap`: the gate item is not settled until the owner has answered all of it.
- **Read back, do not re-ask.** If a source answers a question, write the answer and its source. Ask for confirmation only when the line is one the gate below requires to be confirmed.
- **When sources disagree, record both.** Put the pair under Conflicts and do not pick one. A conflict blocks the design when it is about the goal, the users, the scope or one of the four gate items, or when two sources name different owners for the same data. Other conflicts are recorded and do not block.
- **Prefer the newest statement.** A later statement by the user replaces an older document. When it replaces a fact, write the new line and name the older source in its label: `[said 2026-12-05; replaces docs/x.md]`. When it names a decision or plainly reverses it, keep the decision under Decided as superseded, with what replaced it. A statement that only removes a decision's reason is the next rule's case.
- **Check old decisions against new facts.** A decision stays on the books after the reason for it has gone: tenant isolation decided when the product was to be sold, still there after it became internal. When a recorded decision rests on a premise that a newer fact contradicts, list the pair under Conflicts so the user can confirm the decision or reopen it. Do not drop it yourself. The pair needs no question of its own: it joins the fixed-or-open list below. A decision the owner has already marked, one by one or through a general answer, is settled and is not a conflict.
- **Collect terms as you read.** When one word is used for two things (for example "version", "project", "confirm"), add it to the glossary appendix with each meaning and where it appears.

## Ask

The user's time is the scarce resource, and a long interview gets short answers. So:

- **Ask only what the sources cannot answer.**
- **Ask in the order that changes the design most.** A conflict about the goal, the users or the scope goes first, because no other answer is safe before it. Then usually: who it must defend against and what is exposed; product stage and design freedom; the ranking; expected change; users and scale. Then the rest.
- **At most three questions in one round.** Give each one your default and, in one line, what changes if the answer is different. Example: "Default: only our own staff use it, through the chat app; the design guards against mistakes, not attacks. If outsiders can reach the API, it also needs per-person login, tamper-evident records and rate limits."
- **Offer choices in plain words.** The person answering may not be an architect. "Would half a day of downtime be acceptable?" works better than "What is the availability target?"
- **Ask for orders of magnitude,** not precise numbers: five projects or five hundred.
- **Ask the user first.** Before a question goes to someone else or becomes a default, ask the user: they often know the size of the team, who runs the system and how long it may be down. In the list of questions, keep the ones the user can answer apart from the ones for someone else.
- **Accept "not known yet".** Record it as open, with who could answer it or which experiment would. Name a person or a role only when the owner or a file named them; your own guess at who would know says so: `[gap: my guess, whoever runs the server]`. A default or an option that you proposed and the owner accepted is the owner's from then on, and says where it came from: `[said 2026-03-02, accepting the proposed default]`.
- **Stop when the remaining gaps would not change a top-level decision.** List those as non-blocking.
- **If you cannot ask** (a non-interactive run): write the page with your defaults and put every blocking question at the top, in the same order, two lines each at most: the question, then the default and what changes if the answer differs. Mark the first three as the ones to answer first. Then stop. Do not go on to design.

## Write the page

Use `references/inputs-template.md`, unless the project has its own.

- **One page: about 120 lines, not counting the glossary appendix.** One line per fact. Link to a source instead of copying it. Detail belongs in the design document. The page is read on a phone and by agents with a limited context, so cut before you add:
  - Data: only the kinds whose owner or visibility shapes the top-level structure (shared between parts, or restricted). About ten rows.
  - A table row that is "unknown" in every column is a `gap` line, not a row.
- **The glossary is an appendix.** It is reference material: a reader looks a word up, and does not read it through, so it may be as long as the product needs and does not count towards the page. It lists the terms a designer or a new agent could misread: domain words, and words used in more than one part of the product. A term with one settled meaning gets one line. A term in use with several meanings lists each meaning and where it appears. Section 4 keeps one line that names the terms with several meanings, because those are the ones that point at a boundary.
- **The project's language and terms.** Keep framework terms that have no settled translation in English. Keep the template's headings, its field names and the four source labels exactly as they are, in English, with the labels in square brackets: the checker reads them.
- **Run the checker before you hand over.** `scripts/check_inputs_page.py <page>` checks what a script can check: the status line and its count, a source label on every line, the gate items of a page that claims to be ready, the defaults summary, leftover template text, and the length. Fix every error. A warning is for you to judge: fix it, or leave it when the page is right as it is. It cannot tell whether a line is true, so it does not replace reading the page.
- **No new solutions.** Propose no components, mechanisms or technology choices. An option the user already has in mind goes under Open decisions as an option, without an argument for it.
- **Earlier technical decisions: ask, do not choose.** The sources will hold decisions that are themselves solutions: a database, a boundary between two systems, a login method, a tenant model. Whether such a decision binds the new design is the user's call, not yours. Treating it as a fact builds the new design around a choice the user may want to revisit; leaving it out reopens something they consider closed. So list the ones that shape the top-level structure (usually five to ten) under Decided, one line each with a pointer, and ask the user to mark each as **fixed** for this design or **open** to it. Ask it together with the design-freedom question, as one list, with your default for each and what the default costs: fixed means the design must work around it; open means earlier work may be redone. Until the user answers, the line reads `not asked`. Decisions that do not shape the structure stay as one `found` line and need no answer.
  - One question carries the whole list. Do not ask once per decision. The question says what each mark leads to: fixed, and the design must work around the decision; open, and earlier work may be redone.
  - An earlier decision is no evidence for one of the four gate items. "Isolation between companies is required" is a decision to list. It is not the owner's statement of who the system must defend against: that line stays `default` or `gap` until the owner says it.
  - A general answer about the structure covers structural decisions only. A product rule (what the product does or never does) is not one: it keeps its dash.
  - When the owner has already answered in general (the design may replace the existing structure, or must keep it), apply that answer to the decisions they did not mark one by one, and say on the line that it follows from the general answer. Do not hold the page at Draft for a decision the general answer covers.
- **Every default shows its cost.** Write what the assumption adds to or removes from the design. A default without a cost reads like a fact.
- **Nothing invented.** No number, name or owner without a source. A gap is written as a gap.
- **The project's privacy rules apply** to customer names and similar material.

## The gate: when the page is ready for design

The page says `Ready for design` only when all four hold. Otherwise it says `Draft` and counts the blocking gaps. A blocking gap is one unmet condition below, written as one question; the count is the number of blocking questions at the top of the page. One question may settle several conflicts: count the questions, not the conflicts.

1. Every section has entries, or one line saying why it does not apply.
2. These four are `said`, or `found` and confirmed by the user, never `default`:
   - who the system must defend against, and what is exposed;
   - the product stage and the design freedom, including which earlier structural decisions are fixed and which are open;
   - the top three quality goals and which loses when two conflict;
   - the expected changes.
3. No open conflict about the goal, the users or the scope.
4. Every remaining `default` shows its cost.

These four are the ones a designer most often guesses wrong, and they decide the structure. A wrong guess elsewhere costs a section; a wrong guess here costs the design.

The page agrees with itself: one fact has one value in every section, and "I don't know" is recorded as not known, never as "none". The status line names who gave the four answers. It does not say that anyone approved the page: nobody has, until they say so.

A run that cannot ask the user reaches `Ready for design` only if the sources already hold the user's own dated statements for all four. That is rare, and a `Draft` with ordered questions is the expected result of such a run.

## Hand over

- **Report in the reply, briefly:** the path, the status, the blocking gaps in order, the defaults that would add the most mechanisms, any conflicts, and the date of the owner's newest statement the page rests on. That statement stands until a newer one exists; the date lets the reader judge its age. Do not paste the page.
- **Write the reply for a reader who is not an architect.** One screen, about 350 words or 600 Chinese characters. Plain words first and the term after: "customer organisations that share one system (tenants)". Use none of this skill's own words without their meaning: say "the four answers that must be the owner's", not "the gate lines"; say "a script that checks the page's form, not whether its lines are true", not "the checker". Report a warning of that script only when the reader must act on it, and leave out which commands you ran or could not run.
- **End with the next step.** Which of the listed questions to answer first, three at most, and that a short answer in the chat is enough; who else must be asked; and, once the page is `Ready for design`, what to ask for next: a pattern choice or the design document.
- **To a design document.** The `architecture-design` skill's draft mode asks for requirements, constraints, ranked goals, outcomes and assumptions; it reads this page and skips what the page answers. Inputs 1, 2, 3, 5 and 6 feed its Context and "Problem, outcomes and goals" sections; 4 feeds Data model and Glossary; 7 feeds the change scenarios in Measurable NFRs; 8 feeds "Decisions inside this design" and "Risks and open questions".
- **To another agent.** Put the page's path in the brief. An agent that cannot read the basis of a design fills the gaps with its own assumptions.
- **Keep it current.** A decision made during the design goes back under Decided, with its date. A fact that changes replaces the old line, and the new label names what it replaces.

## Restraint

- This page is not a design. If you notice a design idea, give it to the user in the reply, labelled as yours; keep it off the page.
- Do not rank the goals yourself and present the ranking as the user's. Propose an order as a `default` and ask.
- House rules win: the project's template, terms and review process come before this skill's defaults.
