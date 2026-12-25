# Drafting a document

The gated process for a new document: purpose and audience, sources, outline, content. The core meaning, the reader and the form come from `SKILL.md`, and the structure from `pyramid-principle.md`. This file adds the stages.

## Running the stages

- Stages 1 to 3 are a conversation. Ask one question at a time and give your recommended answer with it. A user corrects a wrong recommendation faster than they write an answer from nothing.
- Read the repo instead of asking when the repo can answer.
- Compress stages 1 and 2 into one confirmation when the request already gives purpose, audience and sources. Read them back, ask what is missing, move on. Never compress the approval in stage 3.
- Keep state in the target file, not the conversation. The brief block holds the stage 1 and 2 results and a `Draft stage:` line. After compaction, read the file and resume from `Draft stage:`.
- Write a large document in chunks, one section group per write.

## Stage 1: Purpose and audience

This stage is about the reader and the outcome, not the document. Settle these and write them into the brief block.

- **The core meaning.** One sentence that this reader must still have when everything else is forgotten, as `SKILL.md` describes it. If the sources change it in stage 2, change the line. The governing thought in stage 3 states it as a claim.
- **The question.** The one question the document answers, as one sentence ending in a question mark. If you cannot get one, you have a topic, not a document.
- **The readers.** Real roles. "Stakeholders" is not an audience. What they already know decides what you leave out.
- **The change.** What differs after reading: a decision, an approval, a belief, an action. "Informed" is not enough; say what they can do with it. If nothing is needed from them, write that down, and the opening will say so.
- **What the reader is doing.** Record the form that *Pick the form from the reader* in `SKILL.md` gives. For a reader who decides, ask for the money, the dates and the owner now.
- **Technical?** If pass 0 of `SKILL.md` sends you to `technical-docs.md`, read it now. For a tutorial, how-to or reference page, its heading forms and shape override message headings.
- **Scanning or following.** Someone who looks things up scans, and needs lists and frequent headings. Everyone else follows, and needs paragraphs whose sentences connect. Name the sections that will be scanned; all others are written to be followed.
- **Constraints and house style.** Format, deadline, a `CLAUDE.md`, a style guide, a document template or the convention of neighbouring documents. These override every default here. Do not copy the last document's structure by habit, because it answered another reader's question.
- **Size.** Agree a target length now, from the reader's job (pass 0 of `SKILL.md`). It sets heading depth: two pages supports two levels and three or four sections.

The brief block is the first thing in the file. Delete it before handover.

```markdown
<!-- DRAFT BRIEF, delete before handover
Core meaning: Wave 1 can cut over in October only if the data-sync gate gets an owner and the cutover is rehearsed.
Question: Can Wave 1 cut over in October?
Reader: delivery lead, programme director. Know the wave plan, not the gate status.
Outcome: October date approved and a gate owner named, or a new date set.
Reader activity: deciding -> what, so what, then what; the ask in the first paragraph
Length: 3 pages, 2 heading levels
House style: repo CLAUDE.md (no hard wrap, mermaid)
Sources: cutover-risk sheet [authoritative]; migration-plan.md [indicative]
Gaps: no rehearsal evidence; gate owner unnamed; date the decision is needed by
Draft stage: OUTLINE — not approved
-->
```

`Draft stage:` is one of `OUTLINE — not approved`, `OUTLINE APPROVED`, `DRAFTING <section>`, `DRAFT COMPLETE`.

## Stage 2: Sources

Do not skip this stage because the user seems to know it all; stage 4 would then state what nobody can trace. If there are no sources, say so in the brief, because that limits what stage 4 may assert.

- **Enumerate before reading.** List candidates and have the user confirm, add and cut.
- **Mark each source authoritative or indicative.** Authoritative sources settle facts. Indicative ones suggest and need a cross-check. Honour any confidence levels or corrections file the repo keeps.
- **Note what each source gives:** the claim or number you will draw from it, not a summary.
- **Write down what has no source.** Each unsupported claim becomes a question for the user or a named gap that stage 4 marks unverified.

Invent nothing, in any stage. No figures, no citations, no attributed positions.

## Stage 3: Outline

Build the pyramid, write it into the target file as a skeleton, then interview the user on it. Read `pyramid-principle.md` now for the mechanics.

### Build it

1. **Governing thought.** One declarative sentence, not a title or a topic. "Wave 1 can cut over in October" is a governing thought. "Wave 1 cutover readiness" is a filing label. The governing thought becomes the H1 or the opening line.
2. **Introduction.** For a reader who decides, it is the ask, its date and the consequence of not acting. For others, pick the order that *The opening* in `pyramid-principle.md` gives for this reader.
3. **Supports.** As many as the argument has, at most five, each a claim that answers a question the governing thought raises. For a reader who decides, list the questions they will ask first, and give each one support.
4. **Group type and ordering.** Name them for each group: inductive or deductive, and time, structure or degree. If you cannot name the ordering, there is none.
5. **Recurse** one level at a time, only where the target length supports it.
6. **A source per support**, from stage 2. A support with none carries `GAP:` now.

### Write the skeleton

Write it in the real target file, not a separate outline. Each heading states a message. Under it goes one HTML comment with `msg:` (one point, the intent) and `src:`. A comment under the H1 names the opening, the group type and the ordering. If a heading and its message differ, the heading is wrong. No prose goes below a heading while `Draft stage` is `OUTLINE — not approved`; when you want to draft, make the outline more specific instead. Stage 4 turns each message into the section's first sentence, so the approved structure is the one that ships.

Heading length follows pass 1 of `SKILL.md`. Where house style forbids section numbers, the heading is the only way to cite a section, so it must fit in a sentence.

```markdown
# Wave 1 can cut over in October, once two gates close

<!-- OUTLINE, expand only when Draft stage says OUTLINE APPROVED. Opening: approve the October date and name
     the gate owner by [date], or Wave 1 slips.
     Body: inductive, 3 supports, ordered by degree (most binding first). -->

## The data-sync gate is the binding one, and its owner is unnamed
<!-- msg: this gate decides the date, and no one is working it.
     src: cutover-risk sheet, row 14. GAP: owner unnamed. -->

## Rollback is ruled out, so the gate becomes a rehearsal gate
<!-- msg: with no rollback, the only assurance is a rehearsed forward path.
     src: steering committee minutes 2026-08-12. GAP: no rehearsal evidence. -->

## Everything else on the critical path has landed
<!-- msg: the reassuring support, which earns the "can" in the governing thought.
     src: migration-plan.md, Wave 1 sequencing. -->
```

The skeleton shows the argument before any prose exists. The first two supports earn the *once* in the governing thought, the third earns the *can*, and the gaps are on the page.

### Interview the user on the structure

Scope it to the outline, not implementation or wording. Work down the tree, one question at a time, with a recommendation. Update the skeleton in the file as each answer lands. When an answer weakens the governing thought, narrow the governing thought to the evidence. Ask in this order:

1. Does the governing thought follow if every support is true, with nothing left over and nothing missing?
2. Is each group the same kind of thing? Reasons mixed with risks mixed with steps mean the thinking is not done.
3. Is each group MECE: no overlap, and no gap in what it claims to cover?
4. Does each section answer a question raised above it, and does every question this reader will ask have a section?
5. Read the headings alone. Do they carry the argument? Does any name a category?
6. Would a reader who stops after the introduction have the answer and the ask?
7. Which supports rest on gaps, and can the document still make its claim with them marked?
8. What did the user leave out because it was inconvenient? Ask directly.

### Gate

Show the skeleton and ask in plain words: *this is the structure. Approved, or what changes?* On approval, set `Draft stage: OUTLINE APPROVED`. Silence is not approval. Neither is the answer to the last question.

## Stage 4: Content

Write section by section in document order, setting `Draft stage: DRAFTING <section>` as you go.

- **Open each section with its skeleton message,** as a sentence. Where the heading already says it, the first sentence adds to the heading. If expanding it needs a fact you lack, stop and ask.
- **Delete each `<!-- msg: -->` comment as you expand it.**
- **Write each section from its message, as you would explain it to this reader.** Each detail is explained on the spot or left out, as `SKILL.md` says.
- **Name the answer the reader will have thought of.** Where an obvious alternative exists, say why it loses, or the reader keeps arguing for it.
- **A list shows a count, and prose shows a relation.** Use a list when the items are parallel and their number is the point, and prose when the point is how they differ.
- **Use a diagram** where it carries the content better than prose, in the house format.

Set `Draft stage: DRAFT COMPLETE`. Then run passes 2 to 6 of `SKILL.md` on the draft. Check that no outline comment remains, that the target length held or you can say why it moved, and that the body carries no trace of the outline rounds. Delete the brief block, and keep its core meaning and reader lines for your reply. Then send the text to the two reviewers in `reviewers.md`, with the sources from stage 2 for the meaning checker.
