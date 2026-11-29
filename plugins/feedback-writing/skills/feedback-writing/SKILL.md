---
name: feedback-writing
description: Write short, evidence-backed feedback about a colleague for a half-year or year-end performance review — direct report, peer, cross-team collaborator, manager or mentor. Picks the one or two most impactful situations, weaves STARS (Situation, Task, Action, Result, Suggestion) into plain prose without labels, and sets the voice by relationship so a peer is never graded. Use when the user wants to write, draft or tighten feedback, a review, 360 input or peer appreciation for someone, or asks what to say about a colleague. Company-neutral: a company-specific skill or the user supplies the evidence, any selection criteria (such as a rubric) and the form. Not for self-evaluations or promotion cases.
---

# Feedback Writing

Write feedback that works for two readers at once: the recipient, who wants to feel
seen and to know where to grow, and the panel, who need level-appropriate behaviour, not
adjectives.

This skill covers **how to write**. It does not know where evidence lives, which rubric
a company uses, or how a company ranks what matters. A company skill (or the user) hands those over; see
[Inputs](#inputs).

## Inputs

You need these before drafting. Look in the workspace and in what the caller passed
first. Ask only for what is still missing, in **one** batch.

| # | Input | Why |
|---|-------|-----|
| 1 | **Name**, and pronouns | Used verbatim. Never guess pronouns from a name. |
| 2 | **Role and current level** | Picks which rubric levels apply. |
| 3 | **Relationship**: direct report, peer, cross-team, manager, mentor | Sets the voice. A wrong guess ruins the draft. |
| 4 | **Audience**: recipient only, or recipient and panel | Sets person (you/they) and formality. |
| 5 | **Evidence**: dated, sourced notes of what they did | Every claim traces here. Without it, stop and say so. |
| 6 | **Selection signal** (optional): an extra criterion the caller wants evidence ranked by, and where it ranks | Applied in step 1. This skill defines none. |
| 7 | **Form** (optional): the company's template, with any private or panel-only section and how to use it; length cap; output path | Overrides the defaults below. |

## Process

### 1. Select: pick one or two situations

Do not list everything that happened. From the evidence, build a shortlist of three
candidates, then keep one or two.

Rank candidates by, in order:

1. **Impact**: a changed outcome, with a number if one exists, not volume of activity.
   Commit, ticket and meeting counts only show scope.
2. **Corroboration**: an item backed by two independent sources beats one that rests on
   a single message.
3. **Specificity**: only this person could have done it, in this way.

If the caller supplied a **selection signal**, apply it at the rank the caller gave. If
an item could fit it two ways, or the signal is unclear, ask rather than guess.

Show the user the shortlist, with a one-line reason each item was kept or dropped,
before you draft:

```markdown
| Evidence | Why it matters | Kept? |
|----------|----------------|-------|
| Led the data-quality study across 3 engineers | Cut rework from 12 to 3 tickets a month | yes |
```

Two strong themes beat five thin ones.

### 2. Set the voice by relationship

Tone follows **relationship**, not seniority alone. Evaluative language aimed upward or
sideways reads as presumptuous.

| Relationship | Stance | Do | Never |
|---|---|---|---|
| **Direct report / more junior** | Evaluative and developmental | Name the level-appropriate behaviour; give a growth edge | Faint praise; "keep it up" with no substance |
| **Peer** | Appreciative, non-hierarchical | "Working with X made Y possible"; describe joint outcomes | Grading: "X demonstrated the ability to…", "X has grown into…" |
| **Cross-team** | Appreciative; impact on *your* team | Say what their help unblocked for you | Speaking as if you own their performance |
| **Manager / more senior** | Appreciative, gratitude-led | "Your decision to pivot… gave the team a viable path" | Assessment verbs ("demonstrated", "showed capability", "has improved"); assigning a level |
| **Mentor** | Personal and concrete | What advice you took and what changed | Generic thanks with no applied outcome |

**Person.** Recipient only: second person ("you"), warmer. Recipient and panel: third
person throughout, which reads professionally and stays respectful. Match pronouns to
the person.

### 3. Write it in STARS, without labels

STARS is **S**ituation, **T**ask, **A**ction, **R**esult, **S**uggestion. Weave it into
prose. Never print "Situation:", "Action:", "Result:" or one paragraph per letter; that
reads like a form, not a colleague.

- **Situation and Task**: compress to one clause.
- **Action**: what *they* specifically did.
- **Result**: the outcome, with a number when you have one and can source it.
- **Suggestion**: see below.

Use the caller's form, headings and all. If it gave none, write plain prose under a short
header block (name, role, cycle, relationship, pronouns). Write the draft to a **file**,
at the caller's path or else `<cycle>/<name-slug>.md`, and tell the user the path. Do
not paste the full draft in chat. Show only the shortlist table and a two-to-four-line
summary of the themes. If a file for that person and cycle already exists, update it.

### 4. Add one suggestion

One item, specific, forward-looking and framed as the next lever. Best: a gap the
caller's selection signal points to, if it gave one. Phrase it as "do more or less of
X", never as a character flaw. Never invent a weakness to look balanced, and never use filler ("be
more proactive").

- **Manager or senior**: a wish or request: "It would help me if…", never "He needs to…".
- **Peer**: an invitation: "I'd love to see more of X across the other squads."
- If the user has nothing developmental, confirm that, then omit it or say so in one line.

### 5. Check length and wording

| Case | Target |
|---|---|
| Peer, cross-team, mentor | 150–250 words |
| Direct report, standard cycle | 250–350 words |
| Promotion-supporting | up to 400 words |

The caller's cap wins. Nobody reads long feedback: cut any theme that carries no result.
For wording rules (strong verbs, keeping the rubric implicit, banned fillers), see
[references/wording.md](references/wording.md).

## Evidence rules

- **Never invent.** If a number cannot be traced to a source or the user's own words,
  leave it out or ask. A made-up metric in a review is worse than a vague one.
- **Prefer deltas.** "12% to 85% rule coverage" beats "improved coverage".
- **Attribute honestly.** When someone contributed to a team-level outcome, say "led the
  workstream that…", not "delivered the programme".
- **Keep links in working notes**, not in the final prose.
- **Absence is not a verdict.** If a source was missing or failed, say so to the user.
  Missing evidence does not mean the person did nothing.
- **Keep it work-only.** Leave out anything personal, medical, or about third parties,
  and any secret that appears in the source material. Paraphrase chat messages; do not
  quote them or name unrelated participants.

## Quality checklist

Run this before handing over the draft.

- [ ] One or two situations, each with an outcome; nothing else listed
- [ ] Specific: dates, projects or situations, and it could only apply to this person
- [ ] Observable behaviour, not personality traits
- [ ] At least one sourced number, or a stated reason there is none
- [ ] The caller's selection signal, if any, was applied
- [ ] Criteria language is embodied, not quoted; no level numbers in the shared sections
- [ ] No STARS labels
- [ ] One suggestion, or a stated reason for none
- [ ] Voice matches the relationship row; no assessment verbs aimed at a peer or manager
- [ ] No vague fillers ("strong", "effective", "solid", "great", "always", "never")
- [ ] Person and pronouns consistent; within the length cap
- [ ] Reads like the user wrote it: plain and direct, no corporate inflation
- [ ] Written to a file; the user has the path and a short theme summary
- [ ] Offer once: "Want me to adjust tone, length or emphasis?"

A worked example is in [references/example.md](references/example.md).
