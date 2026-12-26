# Why version 3.0.0 is a short skill

The operator said that a skill this heavy is not needed, and that its structure should be better. It had grown to about 10,500 words in six files. They need it for emails, design documents, technical articles, executive reports or papers, and very simple PR and MR descriptions.

`SKILL.md` now only settles the reader and the kind of text, and asks for an outline before a new design document, technical article, or executive report or paper. Claude also reads two short files: `principles.md`, with the general principles, and the one file for the kind of text. A kind's file links to the principles it relies on and does not repeat them. Together the three come to at most 1087 words, without the example in the executive file.

`executive-report.md` was rebuilt around the argument after an independent review. It used to describe a report as slots to fill, such as a request, an owner, a cost and a next step, so where the sources had none, the report told the executive to supply them, and the opening gave only part of the answer. Claude now works out the question, the whole answer, its reasons, the rivals and the open points first, as version 2.5.1 did but without its stages, and the page follows from that.

These things no longer happen:

- **Staged drafting.** The four stages, the interview, and the brief block and `msg:` lines in the file are gone. Claude asks about the reader and the one thing to say only when the request and the sources don't tell. A light outline approval stays, for a new design document, technical article, or executive report or paper: Claude shows the message and the point of each section, and writes after the user approves. Emails and PRs have no outline step.
- **Passes.** The numbered passes and the line-editing checklist are gone. Claude checks the text once against the principles and the file for its kind. Only an executive report gets one more pass, for requests, owners and times that nobody set.
- **Reviewers.** Version 2.7.0, which never reached `main`, had two subagents check the text: a cold reader and a meaning checker. They, their test script and its results are gone.
- **Documentation modes and STE rules.** Claude no longer sorts technical text into the Diátaxis modes. The rules from Simplified Technical English, Global English and the Google style guide are gone too.

The [cases](cases/) stay as the record of what the operator accepted and rejected. Where a case says "cold reader", "meaning checker" or "hit", it describes the tests of version 2.7.0, which can no longer be run.
