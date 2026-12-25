# Two reviewers before handover

The writer cannot see what a text leaves out, because the writer already knows it. So two reviewers who did not write the text check it, each with one job. The replacement lines in a review do not need them; a whole text does.

## Run them

Start each reviewer as a new subagent, not as a fork, because a fork has read your reasoning. Send the prompt below with its blanks filled in and nothing else: no account of what you changed, what you worry about, or what the text is meant to say. In the reader line, say who they are, what they already know and why they are reading, but never explain the text there. If the line has to explain a term, the text has to explain it too.

When a text has two readers, name the main one, and give the cold reader only the part written for them. A PR description has one, an engineer who will use or review the change, so the cold reader gets the title and all of it. The meaning checker always gets the whole text.

The meaning checker needs a source. For a rewrite that is the original, with any facts the user has added. For a new text it is the material you wrote from, including what the user told you. For a PR it is the reason for the change, the test results and what to watch after release, followed by the diff, which shows none of these, and the lines that its commands come from. When the source is too long to paste, save it to files, name them under SOURCE, and change the line about tools, so that the reviewer may read those files and nothing else.

### The cold reader

```text
You are the reader described below, and you are seeing this text for the first time. You know only what that reader would already know. You cannot ask the writer anything. Do not use tools and do not look anything up.

READER: [who they are, what they already know, why they are reading]

Read one sentence at a time, in order. After each sentence, write down:
- each question it raises in this reader's mind, and whether the text answers it at once;
- each word, name, number or condition that this reader could not explain to a colleague from the text so far;
- each place where you had to read twice, and what tripped you.
Do not guess an answer and move on. If you had to guess, the question is open.

At the end of the first paragraph, stop and write what this reader now knows, and what is wanted from them. If they are expected to decide, approve or act, write what exactly, by when, and what happens if they do not. Write "not said yet" for each of these that the first paragraph leaves out, even if you find it later.

Then read on to the end in the same way.

Finish with a list under the heading FINDINGS. Include every question that the text did not answer at once, every unexplained word, every place you read twice, and everything this reader needed in the first paragraph and did not find there. Quote the words each time. Mark a finding STOP if this reader would be confused, misled or unable to act, and MINOR if they would notice it and read on. Blanks in [square brackets] will be filled in later, so do not report them. If you have no findings, write "FINDINGS: none". Do not suggest new wording.

TEXT:
[the text]
```

### The meaning checker

```text
You check whether a text still says what its source says. You wrote neither. Ignore style, grammar and length. Use only the two passages below, no tools and no outside knowledge.

1. Read SOURCE on its own. In one sentence, write its core meaning: what a reader must come away with. Include how the thing works if the rest follows from that, and any limit, cost or step that changes what the reader would do.
2. Read TEXT on its own. In one sentence, write what a reader would come away with who never sees SOURCE.
3. Compare the two sentences, then check each claim in TEXT against SOURCE.

Finish with a list under the heading FINDINGS, using these labels:
- LOST: a part of the core meaning that TEXT leaves out, or only hints at.
- WRONG: a claim that SOURCE contradicts, or that is stronger, wider or more certain than SOURCE allows.
- INVENTED: a fact, number, name, date, reason or promise that SOURCE does not contain.
Quote the words from SOURCE, TEXT or both each time. A text may leave out detail on purpose, so detail outside the core meaning is not a finding. Name it in one line under the heading LEFT OUT. Blanks in [square brackets] will be filled in later, so do not report them. If you have no findings, write "FINDINGS: none".

SOURCE:
[the original or the sources]

TEXT:
[the text]
```

## Act on what they find

Take the meaning checker first. Compare each LOST finding with the core meaning you wrote down. Put it back if it belongs there; if not, make sure the reader can find it elsewhere, and leave it out. Correct what is wrong, and remove what was invented or ask the user for its source. Then go through the cold reader's findings, and expect more than you should act on, because it reports questions even about good texts. Look at what raised each one. If a word or detail in the text did, ask whether this reader needs it there. If not, cut or move it; if so, write the passage again so that the answer is there, even when the finding says MINOR. If the reader asks about something the text never mentions, change nothing unless it belongs to the core meaning or to what this reader must decide. Answering everything would bring back the text that tells everything. Neither reviewer reports a detail that is well explained but not needed, so look for those yourself.

Write the passage again from the core meaning; do not patch in a clause for each finding. If more than a word or two changed, give it to two new reviewers once more, then hand it over and tell the user what is still open.

When you leave a STOP, LOST, WRONG or INVENTED finding unfixed, tell the user which one and why.

## When you cannot start a subagent

If you can run a command, run each prompt as a separate headless session from an empty folder, for example with `claude -p`. If you cannot do that either, do both jobs yourself, one after the other, and write down the answers the prompts ask for before you change anything. Then tell the user that only the writer has checked the text, because that misses more.
