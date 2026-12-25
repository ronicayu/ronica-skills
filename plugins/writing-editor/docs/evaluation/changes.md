# Why version 3.0.0 is a short skill

The operator said that a skill this heavy is not needed, and that its structure should be better. It had grown to about 10,500 words in six files. They need it for emails, design documents, technical articles, executive reports or papers, and very simple PR and MR descriptions.

`SKILL.md` now only settles the reader and the kind of text. Claude then reads two short files: `principles.md`, with the general principles, and the one file for the kind of text. A kind's file links to the principles it relies on and does not repeat them. Together the three come to at most 700 words, without the example in the executive file.

These things no longer happen:

- **Staged drafting.** Claude no longer stops for an approved outline or keeps a brief block and `msg:` lines. It asks about the reader and the one thing to say only when the request and the sources don't tell, and then writes.
- **Passes.** The numbered passes and the line-editing checklist are gone. Claude checks the text once against the principles and the file for its kind.
- **Reviewers.** Version 2.7.0, which never reached `main`, had two subagents check the text: a cold reader and a meaning checker. They, their test script and its results are gone.
- **Documentation modes and STE rules.** Claude no longer sorts technical text into the Diátaxis modes. The rules from Simplified Technical English, Global English and the Google style guide are gone too.

The [cases](cases/) stay as the record of what the operator accepted and rejected. Where a case says "cold reader", "meaning checker" or "hit", it describes the tests of version 2.7.0, which can no longer be run.
