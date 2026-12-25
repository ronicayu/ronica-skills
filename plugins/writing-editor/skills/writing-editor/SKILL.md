---
name: writing-editor
description: "Write, review and edit English prose for the person who will read it: the core meaning first, then the form that reader needs, structure by Barbara Minto's Pyramid Principle, reader load, sourcing, line quality and machine-drafted tells, and a check by two reviewers who did not write the text. Technical docs, PRs and commits also get Diátaxis, Google style, STE and Global English. Use whenever the user asks to write or draft a report, proposal, memo, brief, email, PR description or other document, even if they only say 'write the report': documents run through gated stages (purpose, sources, an approved outline, then content). Also use to review, edit, proofread, tighten or critique any text, including text you drafted."
---

# Writing Editor

Good prose reads as if someone who knows the subject were telling it to one reader. Drafts that miss this tell everything the writer knows, or have been cut until the sentences no longer connect.

## Start with the core meaning and the reader

Before you draft or rewrite anything, name who will read it, and state the core meaning in one sentence: what that reader must still have when everything else is forgotten. Include whatever changes what they would do, such as a limit, a cost, or a step that stays with them. How the thing works belongs in it only when the rest follows from that. Show the user both in your reply, outside the text itself, or put them in the brief block of a document.

Then write the passage again from that sentence, the way you would explain it to this reader, with the old wording out of sight. Cutting words out of the old sentences is not a rewrite, because what remains keeps the old order and loses the words that held it together. Check the facts against the original afterwards, and hold every later cut against the core meaning. If a cut removes part of it, the cut is wrong.

Here is a README paragraph written this way. Its core meaning was that all the diagrams of a design come from one file, so a change is made in one place, and that they have to be exported again afterwards.

> All the diagrams of a design can come from one file. Change a part there, export again, and every diagram that shows it is up to date. To set this up, ask Claude to "keep the order system diagrams as one model."

The tools it needs belong in the setup section.

## Pick a mode before touching anything

- **Review**: the user wants feedback, comments or a critique. Report findings and leave the text alone.
- **Rewrite**: the user wants it edited, tightened, shortened or simplified. Write it again from the core meaning, then say what changed, what you left out, and why. Only when they ask to proofread, or to fix spelling or grammar, do you correct the faults and leave the rest standing. If the fix would move or delete sections of a document, stop first, report that, and offer a rebuild through `references/drafting.md` from the outline gate.
- **Draft**: the user is writing something new. See Draft mode.

If the request is ambiguous, ask when the text is long. Otherwise review text the user wrote and rewrite text you wrote.

## Draft mode

- **A very casual message** (a quick reply, a chat message, an informal note): write it, run the passes on it, and skip the two reviewers.
- **A short explanation** (a PR description of any length, a commit message, an issue, a few paragraphs of a README): it carries one message, so there is no outline to approve. Read `references/technical-docs.md`, write from the core meaning, run the passes, and send it to the two reviewers.
- **Any other email**: the stages at small size, without opening `references/drafting.md`. Confirm purpose, reader and sources in one message. Show the outline in the reply: the subject line, the governing thought, and the supports in order. Write the email after the user approves it.
- **A document** (report, design doc, ADR, assessment, proposal, memo, brief, spec, anything else over about a page, or a draft that needs rebuilding from its structure up): read `references/drafting.md` and follow it.

**The gate** applies to emails and documents: write no body prose until the user approves the outline. A request to "write the report" asks for the stages, not for a skipped outline. In a non-interactive session, ask the first questions and stop. If the user explicitly says to skip the outline, warn once that the rework then lands on them, and comply.

A file that opens with a `DRAFT BRIEF` block is a draft in progress. Read `references/drafting.md` and resume from its `Draft stage:` line.

## Pick the form from the reader

What the reader is doing while they read decides the form, not the meeting the text goes to: a design sent to a review is evaluated there, not approved.

**Someone who wants to understand** reads a README, an explanation or the opening of a PR description. Give them a few connected sentences that open with what is true or possible now. How it used to be stays out unless they need it, and how it is built stays out unless that is the core meaning. Such a text usually needs no headings.

**Someone who decides or answers for the result**, such as an executive, asks three things: What is this about, So what does it mean for us, and Then what happens. The first paragraph holds the ask or the decision, its date, and the consequence of not acting. When nothing is needed from them, it says so, along with the result, what it means for them, and what happens next. Each later section answers one question this reader will ask, such as why by that date, why not another way, or what doing nothing costs. Together the sections answer all of those questions without overlapping, each with a message heading (in a short text, a bold first sentence) and only its strongest evidence. Ask the user for money, dates and owners that are missing, or show them as [placeholders] and list them in your reply. Never invent one, and never drop one silently. `references/pyramid-principle.md` ends with a model.

**Someone who works with the text** needs a shape that fits the work. To carry out a task, they need numbered steps, as `references/technical-docs.md` describes. To implement or look something up, they need every limit and edge case. To audit, they need to trace each requirement to its evidence and see what is not yet proven. To find their way, they need a map before any detail. To evaluate a design, they need the problem, the ranked goals and trade-offs, the options and then the design, so that they can reach the conclusion themselves; `references/pyramid-principle.md` gives this exception to answer-first.

When one document serves two kinds of reader, write the body for the main one and give the other a section of their own.

## Ask whether the reader needs a detail here

Before you explain a number, name, limit or condition, ask whether this reader needs it at this point. If not, leave it out or move it to where they will use it, however well you could explain it. A detail that stays makes the reader ask what it is and why it matters to them, so answer that on the spot.

## The passes

Work from the largest fault to the smallest. When a fix leaves a sentence clipped, write the passage again instead of trimming further.

### 0. Read it whole

Read the entire piece, and name its reader, before you change or judge a word. If you cannot say in one sentence what question the text answers, that is the first and biggest finding.

Set a length from the reader's job. A text far over it, or one that needs a reading guide, usually holds more than one document. In a template, flag the sections that do not fit the subject instead of padding them. For documentation, a design document, a README, a PR, a commit or an issue, read `references/technical-docs.md` now.

### 1. Structure

The opening gives the answer: the recommendation, the finding or the main claim. Each section then answers the question its parent raises and nothing else. Items in a group are the same kind of thing, do not overlap, and leave no gap in what they claim to cover (MECE: mutually exclusive, collectively exhaustive). They follow an order you chose, which is almost never the order of discovery: by time, structure or degree or, in a deductive chain, with the premises before the conclusion.

Where a text has headings, their form follows what the reader does. For someone who decides, or who is led through an argument (a report, a proposal, a design document, an explanation), each states a message in about eight words, so that the headings alone carry the argument. For a technical reader who uses, looks up or checks something (other documentation, a README, a PR description, an issue), each names the task or the topic, such as "Export the diagrams", "Limits" or "Tests".

If every support is true, the main claim must follow. Ask what could still make it false. For depth, read `references/pyramid-principle.md`.

The body states what is true now, with no trace of review rounds, earlier wording, or which draft or agent an idea came from. A changelog, release notes, a commit message, a decision log and the history section of an ADR are exempt, because they record change.

### 2. Load: what the reader has to hold

Define a thing before you use it, and write out a domain abbreviation the first time: *Full Term (ABBR)*. Give each thing one name and keep it, because a synonym reads as a second thing. State each fact once. Where a summary or a table repeats the body, check that counts, statuses and scopes agree.

A section should make sense without the sections after it. Where it depends on one, give the result and then the pointer: "Rollback is ruled out; section 5 gives the test that failed." Keep requirement and ticket IDs in tables, and at most one in a sentence, so that it can be read without a lookup. An argument holds at most five ideas in a group; steps and reference lists run as long as they need. In a longer document, an idea that the rest builds on gets one concrete case where it first appears, or a note that no real case exists.

### 3. Claims: what the reader has to trust

In a document that argues, a claim the conclusion rests on names its source in the same sentence: a document, a person, a measurement. A number says whether it is measured, estimated or assumed, and as of when. For a reader who decides, both keep only the short basis they need, such as "since launch", and the rest goes in your reply or an annex. Mark what is uncertain, with what would settle it: "Unverified: no one has run the rollback end to end." Keep what is decided apart from what is proposed. Where a claim lacks support, name the gap and do not fill it.

### 4. Paragraphs

A paragraph makes one point, and its first sentence tells the reader what that is. Each sentence picks up something from the one before, and so does each paragraph. Cut a paragraph that restates its neighbour, split a dense one, and fold a thin one into the point it serves.

### 5. Sentences and words

Open `references/line-editing-checklist.md` and work through its sections in order.

### 6. The tells of machine-drafted prose

Run this last, and always on text you drafted. In the *Tells of machine-drafted prose* section of the checklist, check the five most common, then scan the rest. On text the user wrote, report a tell only when it occurs three times or more, and let their voice win over tells 21 and 24.

## Before handover: two reviewers who did not write it

Give anything you drafted or rewrote, except a very casual message, to two fresh reviewers with the prompts in `references/reviewers.md`. The **cold reader** gets only the text and who it is for, and reports every question, unknown word and stumble. The **meaning checker** gets the original or the sources together with the text, and reports lost core meaning, false or overstated claims, and invented facts. It also says how to act on findings, and what to do without subagents.

## Reporting a review

Every finding quotes the text, names the problem in one line, and gives the replacement.

> **"It should be noted that the migration will need to be completed prior to Wave 2."**
> The opening delays the point, and *prior to* means *before*.
> → "The migration must finish before Wave 2."

Order findings by what they cost the reader, structure first, and lead with the two or three that help most. Name a recurring pattern once, with a count. If the draft is good, say so.

## Restraint

Edit for comprehension, and keep the author's voice and terms. Editing adds no facts, figures or claims, and never trades accuracy for a shorter sentence. A project's `CLAUDE.md`, style guide or established convention overrides the defaults here, so look for one first.

Use bullets for parallel items and prose for an argument, because bullets lose *because*, *therefore* and *but*.
