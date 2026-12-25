# What version 2.7.0 removed, narrowed and took over

Version 2.5.1 checked a text rule by rule, and many of the rules pushed in one direction: shorter sentences, one fact each, everything sourced and defined. The operator read the results as clipped, as telling everything, and as not flowing. Version 2.7.0 starts from the core meaning and the reader, and two reviewers who did not write the text check the result. The rules below stood in the way of that.

## Removed

| Rule in 2.5.1 | File | Reason |
|---|---|---|
| One job per sentence: a sentence with two claims "usually wants to be two sentences" | checklist | It split related ideas and removed the word that related them. |
| Vary length; "short sentences land hardest" | checklist | It invited short sentences for effect. *Connected sentences* replaces it. |
| Check every sentence over about 30 words | checklist | A long sentence that runs in reading order is easy to read. The test is now whether the reader has to read it twice. |
| Delete *that* where the sentence reads without it | checklist | It clipped sentences, and it contradicted the Global English rule to keep small words. |
| One thought per sentence everywhere, about 25 words at most | technical docs | It produced the lists of flat statements that the operator rejected. |
| Use periods, not semicolons, and no em dashes, in all technical text | technical docs | It now holds for procedure steps and warnings only. Tell 9 still covers overused em dashes. |
| Write issues, PRs and commit bodies in ASD-STE100 sentences of about 20 words with no contractions | technical docs | A PR opening is an explanation, so it is connected prose. |
| The first lines of a PR body repeat the title in full | technical docs | The reader had just read the title. The opening now adds to it. |
| Order a PR as grouped reasons, then evidence, then actions | technical docs | It put evidence and internals in the opening. |
| Technical rules take precedence over voice | technical docs, `SKILL.md` | It let the sentence rules win over how the text reads. |
| Compress in a fixed order: duplication, long-windedness, examples, explanation | `SKILL.md` | It described a rewrite as cutting. A rewrite now starts again from the core meaning. |
| Situation, Complication, Question, Answer as the default introduction of every document | pyramid, drafting | It opened with history. A reader who decides now gets the ask first. |
| Double negatives, *Sound*, *Beauty without pretension*, *ensure* and *assure*, and more than half of the swap table | checklist | They rarely change how a text reads, and removing them made room for the reviewers. |
| A table needs two or more comparable columns | `SKILL.md` | The same. |
| Deal first with the obvious alternative; the test for a list or prose in full; heading depth for a 20-page document | drafting | Shortened to one line each, for the same reason. |

## Narrowed

| Rule in 2.5.1 | Now | Reason |
|---|---|---|
| Give one instruction per sentence, word limits, no contractions, no semicolons, one word per action | Procedure steps and warnings only | There a misread line does damage. Elsewhere the rules clip the text. |
| Message headings for every section | Only where a text has headings; a short explanation usually has none | Headings broke a few connected sentences into parts. |
| The outline gate for everything except a very casual message | Emails and documents. A PR description, commit message, issue or README paragraph has no outline to approve | Such a text carries one message, and the core meaning states it. |
| PR descriptions and commit messages are exempt from *Current final state* | A PR opening says what is true now. A commit body may name what it replaces when the reason depends on it | The operator does not want to read first how it used to be. |
| Load-bearing claims show their source; numbers carry a basis | Documents that argue | In a short explanation, the basis of a number is one more detail to explain or leave out. |
| One concrete case for each idea the reader must carry | Longer documents | In a few sentences it adds a detail the reader did not ask for. |
| Write the real symbol, file or flag name | Where the reader has to find or type it | Symbol names in an opening are internals. |
| Introduce a group by its count | Only when the reader will want to keep track of the count | It announced lists where prose was enough. |
| Buried lead: give the key idea its own sentence and its own line | Move it to the front of its paragraph | One-line paragraphs break the flow. |
| Tell 5, over-compression | Also covers rows of short flat statements | That is the form in which the operator met it most. |
| Context, decisions and history in an explanation | Only as far as they answer its question | History comes in only when the reader needs it. |
| Every section opens with its message as the first sentence | Where the heading already says the message, the first sentence adds to it | It caused tell 3, the heading echo. |

The stages, the outline gate for documents, the brief block, the `msg:` skeleton, the three modes, the numbers of the passes and the numbers of the tells are unchanged. The brief block has one new line, `Core meaning:`.

## Taken from pull request #96

Pull request #96 is open and proposes version 2.6.0 of the same skill. These ideas came from it:

- **Read as the person who must act on the text, and treat every open question as a finding.** This became the cold reader.
- **Give the draft to a subagent without your reasoning.** Both reviewers work this way.
- **An ask carries its date and its owner, and money is always stated.** This is part of the form for a reader who decides, with placeholders for what is missing.
- **Answer the objection this reader will raise.** It became the rule that each section answers one question the executive will ask.
- **Tell 28, commentary on the text** (*Why this matters*, *Key takeaways*). It keeps the same number, so that the two versions do not give one number two meanings.
- **X, not Y, where nobody proposed Y.** It is now part of tell 2.

## Left out of pull request #96

- **`references/genres.md` as a file.** Its decision paper section became the form for a reader who decides. The sections on results reports, incident reports and messages about jobs or pay cover texts that this work did not test, and the skill had to become shorter.
- **Tell 29, the add-on explanation.** A claim that goes further than the fact is what the meaning checker reports. The rest of the tell would work against explaining a detail on the spot. The number stays free for #96.
- **The audit that names each sentence's job.** It is another check of the text sentence by sentence by the person who wrote it, and the two reviewers replace it.
- **Write every limit forward, with a date.** The version of case A that the operator passed states its limit plainly: "The status may be a few seconds old."
- **The Negative form and Analogy entries, and the exception for one image that carries the whole argument.** They are matters of wording, and the operator's corrections were not about wording.
- **Define a term by its purpose first, and the rules for asking the author about names.** The rule to explain a detail on the spot covers most of it.
- **The rule about naming an AI service or vendor that received data.** It is about approval and not about how a text reads.
