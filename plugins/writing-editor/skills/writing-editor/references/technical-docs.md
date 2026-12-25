# Technical docs

Extra rules for technical text: product and developer documentation (tutorials, how-tos, reference, explanation), READMEs, design documents, RFCs, PR descriptions, commit messages, and issues. Except in procedure steps and warnings, their text is connected prose like any other, with the core meaning first and the form that `SKILL.md` picks for the reader.

Contents: [Pick the mode first](#pick-the-mode-first-diátaxis) · [Sentences to the reader](#sentences-to-the-reader-google-developer-style) · [Procedure steps and warnings](#procedure-steps-and-warnings-ste) · [No double readings](#no-double-readings-global-english) · [The codebase is the word list](#the-codebase-is-the-word-list) · [PRs, commits, and issues](#prs-commits-and-issues) · [Worked example](#worked-example)

Pick the mode (for documentation, not for PRs, commits or issues) in pass 0, before you change any text. Apply its shape and heading forms in pass 1 of `SKILL.md`, and the sentence rules in passes 4 and 5.

## Pick the mode first (Diátaxis)

One document has one mode. Ask whether the content informs action or understanding, and whether it serves learning or work. You can ask the same of one sentence: a sentence in the wrong mode is the one to move.

**Tutorial: action, for learning.** The writer owns the learner's success. Open by saying what the learner will build. Make every step produce a visible result, and say what they should see. Cut explanation to one clause and a link. Write "we" and commands: "First, run x. Now, run y."

**How-to: action, for work.** Solve a problem a person has, not an operation the machine can do. Assume the reader is competent, give action only, and link to the background. Allow forks: "If you want x, do y." Name the guide by its task: "How to rotate an API key", not "API key rotation".

**Reference: understanding, for work.** Describe completely, and do nothing else. State facts, options, limits, and errors without hedging, mirror the structure of the thing described, and put each fact where the reader expects it. Generate the text from the code where you can.

**Explanation: understanding, for learning.** Cover one bounded topic, anchored on a real why question, that a reader can read away from the product. Give the reasons, constraints and alternatives behind it, and the decisions or history only as far as they answer that question. Of the four modes, only explanation allows opinion, so say what you make of the trade-offs. Be specific: "a column rename fails the build", not "schema changes can cause issues".

Do not mix modes. Split the document and link the parts instead.

**How the mode combines with the pyramid.** An explanation gives the answer first, then the reasons. A how-to states the goal, then gives the steps in time order, and a tutorial also runs in time order. Reference mirrors the thing it describes. Reports, proposals, design docs and RFCs are not Diátaxis docs. They use the pyramid, skip the mode step, and follow every other section of this file.

## Sentences to the reader (Google developer style)

- Talk to the reader as "you", in the present tense. Use "will" only for things that happen later.
- Say who does what: "the compiler checks the file", not "the file is checked". The passive is fine when the actor is unknown or does not matter.
- Write instructions as commands: "Click **Submit**." Put the condition before the instruction: "To delete the document, click **Delete**."
- Put the common case first and the exceptions after it.
- Sound like a knowledgeable friend, which includes contractions. Use no buzzwords. Never write "please", "simply", "easy", or "quickly" in a procedure. If the task were simple, the reader would not be reading.
- Do not pre-announce ("we will soon support..."), and do not start consecutive sentences with the same phrase.
- Make link text say where the link goes, never "click here". Prefer one sentence of context on the page over a link off it.
- In a tutorial, how-to, or reference page, a task heading is a bare verb phrase in sentence case ("Create an instance") and a concept heading is a noun phrase. These forms win over message headings there. Use one h1 per page and skip no heading levels.
- Use a numbered list for a sequence and a bulleted list for other parallel items. Introduce a list with a full sentence, and keep reasoning in prose.
- Put code in code font and UI elements in bold. Use serial commas. Say up front that a list is partial, and do not write "etc.".

## Procedure steps and warnings (STE)

Someone who follows a step has their hands on the system and reads one line at a time, and a misread warning does damage. So the strict rules of Simplified Technical English apply here, and only here:

- Give one instruction per sentence, in about 20 words or fewer. A warning takes at most about 25.
- Write direct commands: "Install the component", not "The component must be installed".
- Put the warning or the condition before the step it guards: "If hot oil touches your skin, injuries can occur."
- Use no contractions, no semicolons and no dashes between clauses. Avoid "-ing" forms where you can.
- Use one word per action, and give each word one meaning. Write "start" every time, not "start" in one place and "initiate" in another.
- Keep "the" and "a". "Remove backup file" reads two ways.

Do not carry these rules into the text around the steps.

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

The first readers of a PR are people who want to know what changed for them, and most read no further than the opening. Write that opening as a few connected sentences in the form `SKILL.md` gives for a reader who wants to understand. Say what someone can do now, or what is true now, name the thing in words they know, and add the cost or limit that affects them. It has no headings, test counts or internals.

What a code reviewer needs comes below, under headings if there is enough of it: how it works, the decisions worth checking, what was tested, and what to watch when it is released. Link logs and metric tables instead of pasting them. Make every count true at the commit that lands it, and give the command that regenerates it.

- **The title** states the result: "Rollback is tested against a restored database", not "Rollback". The opening adds to the title and does not repeat it.
- **A commit body** says what is true after the commit and why, in a sentence or two. A commit is a record of a change, so it may name what it replaces when the reason depends on it.
- **An issue** opens with what goes wrong and for whom, then how to see it, then what should happen instead. An action item is a command, and a requirement says "must", not "should".
- **Product UI strings** follow the product's own copy guidelines.

## Worked example

**Before**: a buried actor, a passive procedure, a noun string, a misplaced "only", and an "it" that could point at the flag, the disk or the cache.

> The cache eviction timeout and `max_size` configuration file parameters are set in `cache.toml` by the service. It is important to remember that the `--purge` flag, which deletes every cached entry, should only be used when the disk is full. If it is exceeded, requests will fail.

**After**: one connected sentence of explanation, then a warning and a step under the strict rules.

> The service reads the eviction timeout and `max_size` from `cache.toml`, and requests fail if the cache grows past `max_size`.
>
> **Warning:** `cache --purge` deletes every cached entry. Run it only when the disk is full.
