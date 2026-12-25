# Technical docs

Extra rules for technical text: product and developer documentation (tutorials, how-tos, reference, explanation), READMEs, design documents, RFCs, PR descriptions, commit messages, and issues. Except in procedure steps and warnings, their text is connected prose like any other, with the core meaning first and the form that `SKILL.md` picks for the reader.

Contents: [Pick the mode first](#pick-the-mode-first-diátaxis) · [Sentences to the reader](#sentences-to-the-reader-google-developer-style) · [Procedure steps and warnings](#procedure-steps-and-warnings-ste) · [No double readings](#no-double-readings-global-english) · [The codebase is the word list](#the-codebase-is-the-word-list) · [PRs, commits, and issues](#prs-commits-and-issues) · [A model PR description](#a-model-pr-description)

Pick the mode (for documentation, not for PRs, commits or issues) in pass 0, before you change any text. Apply its shape in pass 1 of `SKILL.md`, and the sentence rules in passes 4 and 5.

## Pick the mode first (Diátaxis)

One document has one mode. Ask whether the content informs action or understanding, and whether it serves learning or work. You can ask the same of one sentence: a sentence in the wrong mode is the one to move.

**Tutorial: action, for learning.** The writer owns the learner's success. Open by saying what the learner will build. Make every step produce a visible result, and say what they should see. Cut explanation to one clause and a link. Write "we", and commands in the steps.

**How-to: action, for work.** Solve a problem a person has, not an operation the machine can do. Assume the reader is competent, give action only, and link to the background. Allow forks: "If you want x, do y." Name the guide by its task: "How to rotate an API key", not "API key rotation".

**Reference: understanding, for work.** Describe completely, and do nothing else. State facts, options, limits, and errors without hedging, mirror the structure of the thing described, and put each fact where the reader expects it. Generate the text from the code where you can.

**Explanation: understanding, for learning.** Cover one bounded topic, anchored on a real why question, that a reader can read away from the product. Give the reasons, constraints and alternatives behind it, and the decisions or history only as far as they answer that question. Of the four modes, only explanation allows opinion, so say what you make of the trade-offs. Be specific: "a column rename fails the build", not "schema changes can cause issues".

Do not mix modes. Split the document and link the parts instead.

**How the mode combines with the pyramid.** An explanation gives the answer first, then the reasons. A how-to states the goal, then gives the steps in time order, and a tutorial also runs in time order. Reference mirrors the thing it describes. Reports, proposals, design docs and RFCs are not Diátaxis docs. They use the pyramid, skip the mode step, and follow every other section of this file.

## Sentences to the reader (Google developer style)

- Talk to the reader as "you", in the present tense. Use "will" only for things that happen later.
- Say who does what: "the compiler checks the file", not "the file is checked".
- Write instructions as commands: "Click **Submit**." Put the condition before the instruction: "To delete the document, click **Delete**."
- Put the common case first and the exceptions after it.
- Sound like a knowledgeable friend, which includes contractions. Use no buzzwords. Never write "please", "simply", "easy", or "quickly" in a procedure. If the task were simple, the reader would not be reading.
- Do not pre-announce ("we will soon support..."), and do not start consecutive sentences with the same phrase.
- Make link text say where the link goes, never "click here". Prefer one sentence of context on the page over a link off it.
- Where pass 1 of `SKILL.md` asks for a heading that names the task or the topic, write a task as a bare verb phrase in sentence case ("Create an instance") and a topic usually as a noun phrase. Use one h1 per page and skip no heading levels.
- Use a numbered list for a sequence, and introduce a list with a full sentence unless its heading does that.
- Put code in code font and UI elements in bold. Use serial commas. Say up front that a list is partial, and do not write "etc.".

## Procedure steps and warnings (STE)

Someone who follows a step has their hands on the system and reads one line at a time, and a misread warning does damage. So the strict rules of Simplified Technical English apply here, and only here:

- Number the steps, with one action in each. A single action needs no number.
- Put each command that the reader will run in a code block of its own, so that it can be copied, even when it is the only one. Say what they get or see where that helps.
- Check each command against the source or the code, and never invent one. If it is not there, ask, or say that it is missing.
- Give one instruction per sentence, in about 20 words or fewer. A warning takes at most about 25.
- Put the warning or the condition before the step it guards: "If hot oil touches your skin, injuries can occur."
- Use no contractions, no semicolons and no dashes between clauses. Avoid "-ing" forms where you can.
- Use one word per action, and give each word one meaning. Write "start" every time, not "start" in one place and "initiate" in another.
- Keep "the" and "a". "Remove backup file" reads two ways.

## No double readings (Global English)

- Keep "only" and "not" next to the word they change. "It fails only on growth" and "It only fails on growth" say different things.
- Break up a noun string. "The cache eviction timeout script" becomes "the script that sets the cache eviction timeout".
- Make every "it", "they", and "this" point at one thing. Repeat the noun when in doubt.
- Do not drop verbs. "Phase 1 moves the converters and Phase 2 the runtime" leaves Phase 2 without a verb.
- Keep the small words that show structure, such as "that" in "Ensure that the switch is off", and repeat the article when a series could be misread: "the client and the host".
- Say which parts "and" or "or" joins when a sentence can group two ways. "Both...and", "either...or", and "if...then" remove the doubt.
- Do not write "(s)", "and/or", or a slash for "or". Avoid idioms, metaphors and Latin abbreviations, which many readers of English as a second language do not know.

## The codebase is the word list

When the reader has to find or type a symbol, file, flag, or command, write its real name in code font, with no synonym for it. In the opening of a PR or a README, say what the thing does for the reader, and name the symbol only if they will use it.

Do not invent jargon. Use the words a developer would say out loud: "move" and "delete", not "evacuate".

## PRs, commits, and issues

Engineers read a PR description to learn what changed for them, and many read no further than the opening. Write it as a few connected sentences in the form `SKILL.md` gives for a reader who wants to understand. Say what someone can do now, or what is true now, in words they know, and add a cost or limit only if it decides whether they want the change. It has no headings, setup, test counts or internals.

For a small change, such as most fixes, that is the whole description: one sentence, or one short paragraph that also gives the reason and ends on the test result. For a larger one, add what an engineer needs to use or review it, under short headings or bold lines. These are not sections to fill: each goes in only when the change has it, so a fix with nothing to run has no steps.

- How to use it, with steps and commands written as in [Procedure steps and warnings](#procedure-steps-and-warnings-ste).
- The behaviour that a reviewer could miss or be surprised by, such as what it deletes or how it fails. Routine facts would bury it, so leave them out.
- Why this choice, with what was wrong with the others.
- Limits, and what to watch after release.
- What was tested, in one or two sentences.

Do not walk through the files, because the diff shows them. Link logs and metric tables instead of pasting them, and make every count true at the commit that lands it.

- **The title** states the result: "Rollback is tested against a restored database", not "Rollback". The opening adds to the title and does not repeat it.
- **A commit body** says what is true after the commit and why, in a sentence or two. A commit is a record of a change, so it may name what it replaces when the reason depends on it.
- **An issue** opens with what goes wrong and for whom, then how to see it, then what should happen instead. An action item is a command, and a requirement says "must", not "should".
- **Product UI strings** follow the product's own copy guidelines.

## A model PR description

This change adds a feature with commands, a choice to defend and known limits, so it has every part. Most changes have fewer.

````markdown
Adds `c4-diagrams`, which keeps all C4 views of a design in one Structurizr DSL model and exports each view to SVG without a browser. `architecture-design` uses it for documents that are kept current and have two or more C4 views. Everything else stays on Mermaid.

**Export the diagrams**

1. Install the tools:
   ```
   brew install structurizr-cli graphviz
   ```
2. Copy `references/workspace-template.dsl` to `docs/architecture/workspace.dsl` and describe your system in it.
3. Export the views. You get one SVG per view:
   ```
   scripts/c4_export.py docs/architecture/workspace.dsl --out docs/architecture/diagrams
   ```
4. Commit the model and the SVGs together.

**Catch stale diagrams in CI**

Run the same command with `--check`. It fails and names the file if an SVG is missing or older than the model:
```
scripts/c4_export.py docs/architecture/workspace.dsl --out docs/architecture/diagrams --check
```

**Worth checking in review**

- Export deletes the SVG of a view that no longer exists. It leaves files it didn't write alone.
- `structurizr-cli` exits 0 on a parse error. The script exits 2 and prints the parser's message.

**Why DOT**

It was the only format we tried that kept the model's colours, stayed readable and needed no browser. Mermaid drew labels over the lines, C4-PlantUML dropped the colours, and styled PlantUML made one view 3,800 px wide. The static site needs a browser to produce an image.

**Limits**

Layout is automatic and there is no key. People are drawn as boxes, and a two-way exchange is a single arrow.

**Tests**

131 pass, 16 of them new. The new tests use stand-in tools, except one that runs the real ones and is skipped where they aren't installed (it ran here).
````
