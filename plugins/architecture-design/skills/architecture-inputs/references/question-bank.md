# Question bank

For each of the eight inputs: where to look, how to ask, the default a designer falls into when the input is missing, and what that default costs. Use the cost line when you write a `default` on the page and when you ask.

Contents: 1 Goal and outcomes · 2 Users and key flows · 3 Scope and design freedom · 4 Data and terms · 5 Quality goals, ranked · 6 Constraints and stage · 7 Expected change · 8 Decided and open · Where the eight inputs come from

## 1 Goal and outcomes

- **Look for:** a product definition, PRD, pitch or README opening; a metrics or OKR page; the "why" paragraph of earlier design documents.
- **Ask:** "What should be better once this exists, and how would you measure it?" · "What is the number today?" · "Who decides that it worked?"
- **Silent default:** the goal is "build the features". Cost: no mechanism can be judged unnecessary, so the design grows.
- **Watch for:** several documents that each define a different product. Record the conflict; it blocks the design.
- A missing baseline does not block a top-level design. It blocks the choice of what the first version does. Say which.

## 2 Users and key flows

- **Look for:** role lists, user guides, onboarding or training material; routes, commands, bots and pages in the code (these are the entry points); sequence diagrams.
- **Ask:** "Who uses it, and roughly how many people?" · "Are they technical?" · "Where do they touch it: a web page, a chat app, a command line, an API?" · "Which three or four flows matter most, from start to finish?" · "For each: what happens when someone says no, or two things happen at once?"
- **Silent default:** users are technical, each has a login, and they can reach every interface. Cost: per-person authentication, sessions, a permission model on every endpoint, and a user interface for each role.
- **Why entry points matter:** an interface that users cannot reach needs no defence against users. If people act only through one channel, the trust boundary is that channel.
- **Unhappy paths:** a flow drawn only as the happy path hides the states that drive the design: rejected, superseded, concurrent, late.

## 3 Scope and design freedom

- **Look for:** "non-goals", "out of scope", roadmap or phase lists; statements such as "pilot", "internal only", "first version".
- **Ask:** "What must the first version do, and what is it explicitly not doing?" · "When do you expect to need the next part?" · "May this design replace the current structure, or must it fit inside it?" · "Is this about one system, or the whole product across systems?"
- **Silent default:** stay inside today's repositories and boundaries, and cover the full eventual scope. Cost: the design patches around a boundary that only history put there, and carries features nobody will use in the first version.
- Design freedom is a gate item. A designer who is told "the whole product, existing structure may go" produces a different architecture from one who is told nothing.
- The answer is rarely all or nothing. Ask it together with the list of earlier structural decisions (input 8): the user marks each one fixed or open.

## 4 Data and terms

- **Look for:** schemas, storage code, data inventories; "system of record" or "owner" statements; places where the same data is stored twice; glossaries; the same word used differently in two documents.
- **Ask:** "For each kind of data, which one place may change it?" · "About how much of it, and how long must it be kept?" · "Does it arrive evenly, or in bursts with idle time between? How large is a burst?" · "Who may see it, and who must not?" · "When you say <term>, do you mean A or B?"
- **Silent default:** every component keeps its own copy and syncs. Cost: reconciliation, version checks and conflict handling between copies.
- **What to record, and no more:** one row per kind of data (owner, size, kept for, visible to). When the load is uneven, say so in the size: the burst, how often it comes, and the idle time between. Note which areas are the product's core, which support it, and which are generic (identity, messaging, file storage); effort belongs in the core.
- **Terms go in the glossary appendix,** which does not count towards the page. In the section itself, name only the terms that have several meanings: each one marks a place where two models meet.
- Record the groupings you observe today. Do not design new ones here.

## 5 Quality goals, ranked

- **Look for:** a "quality goals" or NFR section in earlier designs; incident notes; what users complain about; any stated threat model.
- **Ask for the ranking, not the list.** "If these two conflict, which wins?" is the useful question. Three to five goals are enough. A goal that changes no decision is not a goal.
- **Use this list only to check that nothing was forgotten** (it is the ISO/IEC 25010 set, plus two that it leaves out): correctness and traceability · performance · availability and recovery · security · ease of change · ease of use · compatibility with other systems · portability · safety · cost · ease of operation.
- **Write a goal as a scenario when you can:** who or what does something, under which conditions, and how the system responds, with a number. "A designer confirms a list; within ten minutes the drawings are in the group chat."
- **Silent default:** security and integrity first, with everything else "balanced". Cost: the heaviest mechanisms get built first, and no trade-off is ever decided.

### The adversary line

Ask this separately. It sizes every security mechanism, and it is almost never written down.

- **Ask:** "Who could misuse this, and what can they reach?" Offer the ladder:
  1. Anyone on the internet can reach it.
  2. Outside parties log in (customers, suppliers); they are not trusted with each other's data.
  3. Only our own staff, and some are technical; they must not see or change certain things.
  4. Only our own staff, non-technical, through one channel; the risk is mistakes, not attacks.
- **Write it in three parts:** defends against · does not defend against · what is exposed.
- **One line per entry point when they differ.** The ladder applies to an entry point, not to the whole product. "Staff through the chat app: rung 4. Partner systems through the API: rung 2." If an entry point is closed to users (an API that only our own services call), say so: it needs service credentials and a private network, and nothing per person.
- **What each rung adds:** rung 4 needs checks against mistakes (confirming the wrong version, double clicks) and a record of who did what. Rung 3 adds separation of permissions. Rung 2 adds per-person login and tenant isolation. Rung 1 adds everything else. Designing for rung 1 when the truth is rung 4 is the commonest over-design.
- **Separate two needs that both get called "security":** keeping people out, and keeping different people's permissions apart. A product can need little of the first and still need the second.

## 6 Constraints and stage

- **Look for:** deployment files, CI configuration, runbooks; version tags and release notes; data that already exists in production; limits in the documentation of external systems; team and process notes in project instruction files.
- **Ask:** "Is it live? Is there data or an interface that must keep working?" · "Which existing parts must stay?" · "Where will it run, and who looks after it?" · "If it is down for half a day, what happens?" · "Who builds it, and by when?" · "Any law, contract or company rule it must meet?"
- **Silent default:** it is live, with users and data. Cost: migration batches, compatibility layers, transition periods, dual writes.
- **External systems:** record the limits that shape a design (rate limits, size limits, callback deadlines, what the vendor's plan allows), each with its source. Mark the ones nobody has tested.
- Product stage is a gate item.

## 7 Expected change

- **Look for:** roadmap items, "later" and "next phase" notes, sales plans, things the team has changed its mind about more than once.
- **Ask:** "What do you expect to add or change in the next year or two?" Then test the usual directions one by one, each with "likely, possible or unlikely":
  - more users, or a different kind of user (outside parties);
  - other organisations using it (it gets sold, or shared);
  - another channel or front end;
  - another data source or supplier, or a different format of input;
  - rules or regulations that change often;
  - a part of the flow that is still being worked out.
- **Silent default:** everything may change. Cost: an interface, an adapter and a configuration point at every seam.
- **How the design uses it:** a likely change gets a boundary and a change scenario. An unlikely one gets nothing, and is listed so that the choice is visible. An area that has changed several times recently is a likely change, whatever the plan says.

## 8 Decided and open

- **Look for:** ADRs with their status; decision tables in design documents; decision items in the task tracker; dated statements by the user in the conversation.
- **Record for each decision:** what was decided, by whom, when, and where it is written. If a later decision replaced it, say which.
- **Ask:** "Which of these are settled, and which would you still change?" Read the list back instead of asking for it.
- **Earlier decisions that are solutions.** Pick the ones that shape the top-level structure: storage, the boundary between systems, identity and login, the tenant model, deployment, the main contracts. Show them as one list and ask: "For this design, which of these stay fixed, and which may it reopen?" Give a default for each. A reasonable default: fixed, if the user made it recently and its premise still holds; open, if it predates a change in the goal, the users or the scope. Say the cost each way: fixed means the design works around it; open means earlier work may be redone. Never settle this yourself: a page that records such a decision as a plain fact has made the choice for the user.
- **Open decisions:** each with the options already named, and what it blocks.
- **Questions for an experiment:** things no one can answer by thinking (does the phone app preview this file type; does regeneration give the same result twice). Name the smallest test.
- **Silent default:** either everything earlier is binding, or nothing is. Cost: the design is built on a decision the user has already reversed, or reopens one they consider closed.

## Where the eight inputs come from

Use these names if the user asks for the method, or wants to go deeper on one input.

| Input | Source |
| --- | --- |
| 1, 2, 3, 6 | arc42 sections 1 to 3: goals and stakeholders, constraints, context and scope |
| 1 to 3, 5, 6 | Architectural drivers in Attribute-Driven Design (SEI): purpose, primary functionality, quality attributes, constraints, concerns |
| 5, 7 | Quality attribute scenarios (SEI); ISO/IEC 25010 as the checklist |
| 5, adversary line | Threat modelling, reduced to one line |
| 4 | Strategic domain-driven design: subdomains, ubiquitous language, bounded contexts, context map; "system of record" |
| 7 | Information hiding (Parnas); volatility-based decomposition |
| 8 | Architecture decision records |
