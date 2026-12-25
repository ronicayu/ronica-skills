# What version 2.7.0 removed, narrowed and took over

Version 2.5.1 checked a text rule by rule, and many of the rules pushed in one direction: shorter sentences, one fact each, everything sourced and defined. The operator read the results as clipped, as telling everything, and as not flowing. Version 2.7.0 starts from the core meaning and the reader, and two reviewers who did not write the text check the result. Most of the rules below stood in the way of that. The others were dropped or shortened to keep the skill within its old length, because another rule covers them, or because Claude already knows the method they explain.

The tables compare 2.5.1 with 2.7.0 file by file. A rule that is only worded more briefly, or that moved to another file with the same meaning, is not listed. "Room" means that the rule was sound and went to keep the length.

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
| Four tests run through every pass: could the reader stop a third of the way in, follow without scrolling back, tell proven from proposed, and act without asking | `SKILL.md` | The writer cannot answer them about their own text. The cold reader now reports each open question and reread, and pass 3 keeps decided apart from proposed. |
| Answer in every reply what should happen after the reading | `SKILL.md` | The core meaning includes what changes the reader's action. The brief block of a document still records the outcome. |
| An approver reads the first half page and wants what they own afterwards and the risk they sign for | `SKILL.md`, drafting | The form for a reader who decides replaces it: the ask, its date and the consequence of not acting. |
| For an implementer, give depth in the order the work happens | `SKILL.md` | Room. A how-to still runs in time order. |
| In review mode, say plainly that the structure needs reshaping before the line notes | `SKILL.md` | Room. *Reporting a review* puts structural findings first, but no longer asks for that sentence. |
| History that must stay goes in its own section or a linked record | `SKILL.md` | Room. The kinds of text that record change are still exempt. |
| Industry-universal terms need no expansion; expand what would belong in a glossary | `SKILL.md` | The reader decides which words are known, and the cold reader reports the others. |
| Drop a pointer that the reader needs nothing from | `SKILL.md` | Room. |
| The draft or agent that first proposed an idea is not a source; tag claims, not sections | `SKILL.md` | Room. The body still carries no trace of which draft or agent an idea came from. |
| Order the findings of a review as structure, ambiguity, bloat, rhythm | `SKILL.md` | Cost to the reader decides the order. Only structure has a fixed place, the first. |
| Distinctive phrasing that works is not an error; do not edit towards a house average | `SKILL.md` | Shortened to "keep the author's voice and terms". |
| Double negatives, *Sound* (except accidental rhyme), *Beauty without pretension*, *ensure* and *assure*, *literally*, restrictive *that* and *which*, and more than half of the swap table | checklist | They rarely change how a text reads, and removing them made room for the reviewers. |
| Split subclause overload by giving the main claim its own sentence | checklist | It read as an order to split. The example now joins the claim and its cause with *because* and leaves only the workaround separate. |
| The suffixes and verbs that betray a nominalization; hedge and hype in one sentence; an adverb that props up a weak verb; a caveat the sentence already implies | checklist | Room. The entries they belonged to keep the fault and its fix. |
| List items share a tense and are all fragments or all sentences | checklist | Room. "The same part of speech" covers part of it. |
| Do not skip what the audience does not know; use *who* for people; ask of every clause whether it has a second reading; ask how a comparison was measured | checklist | Room. The cold reader reports what is not explained. |
| Which entry replaced each retired tell | checklist | Room. The retired numbers are still listed. |
| A table needs two or more comparable columns | `SKILL.md` | Room. |
| State facts plainly, and never write "should be done" | technical docs | Room. Commands for instructions and "say who does what" cover it. |
| Text in parentheses is a full unit or its own sentence | technical docs | It turned short asides into separate sentences. An aside that needs explaining is a detail, and the rule for details covers it. |
| Never use "this" or "which" to point at a whole clause | technical docs | "Which" often carries the link between two ideas. The checklist still asks for a noun after "this". |
| Do not trade clarity for word count | technical docs | The checklist now says it for all text: concision never removes the words that connect ideas. |
| No colloquialisms | technical docs | It worked against sounding like a knowledgeable friend. Idioms and metaphors are still out. |
| A named pattern is fine once the text defines it | technical docs | Room. Pass 2 allows any defined term. |
| A PR body is read in under a minute | technical docs | It pushed towards cutting. The opening is short by its form, and below it stands only what an engineer needs to use or review the change. |
| Every heading of a PR or an issue states its conclusion | technical docs | A PR description with such headings did not read to the operator as written for technical people. They accepted one whose headings name the task or the topic, and that is now the rule here. |
| Include the command that regenerates a count | technical docs | The PR description that the operator accepted gives its test counts without one. A count must still be true at the commit that lands it. |
| The worked example of the cache settings | technical docs | The accepted PR description replaces it. The faults it showed have their own examples in the same file and in the checklist. |
| Issues, PRs and commits use simple tenses and the active voice | technical docs | "Say who does what" and the checklist cover the voice. The tense rule made the prose stiff. |
| An explanation's title tolerates "About..." in front; reference is dry and has no persuasion or opinion; examples of mixed modes | technical docs | Room. "Describe completely, and do nothing else" and "do not mix modes" remain. |
| This file wins over the checklist for technical text, and does not apply to other prose | technical docs | The rules that differed now hold only for steps and warnings, so there is little left to rank. |
| Everything the reader must accept before the answer belongs in the introduction | pyramid | It lengthened introductions. They now stay within a few sentences. |
| Keep the items of a group in the promised order; pick up in the next section the thread that a close hands over | pyramid | Room. |
| Why a pyramid: readers invent an order for an unsorted list, get the answer first and the reasoning only if they want it; sorting the ideas shows the writer whether the argument holds | pyramid | It argued for the method and told Claude nothing to do. The one reason that sets a limit, that a reader holds only a few ideas at once, now stands with the group size. |
| What each part of the introduction is, what MECE stands for, how induction and deduction work with an example of each, when each order fits, and what a broken grouping rule says about the argument | pyramid | Claude knows the method, so its terms carry the rules. Pass 1 still spells out MECE. |
| Headings, with the title and the opening, give the answer and the ask; the first sentence of a section carries the rest | `SKILL.md` | The opening alone now gives the answer and the ask. |
| Dig until you have the question | drafting | Room. A text without one is still called a topic, not a document. |
| A section that reads as a forced march is probably a deductive chain | pyramid | Room. The advice to prefer induction remains. |
| Degree order follows the rule of the group it ranks | pyramid | Room. It is rarely needed. |
| The worked example that opens with "Automate reconciliation before Q3" and groups three changes | pyramid | It recommends, but it does not say what the reader must approve or by when. The version the operator accepted replaces it. |
| A governing thought that cannot be wrong cannot be useful; stop when a message needs no breakdown to be defended | drafting | Room. "One declarative sentence, not a topic" and the target length remain. |
| Twenty pages support four heading levels | drafting | Room. |
| A new term gets its one concrete case as you write it, and you ask when there is none | drafting | Pass 2 keeps the case for longer documents, with a note where none exists. The order to ask went for room. |
| State the conclusion before the reasoning | drafting | Each section already opens with its message. |

## Narrowed

| Rule in 2.5.1 | Now | Reason |
|---|---|---|
| Give one instruction per sentence, word limits, no contractions, no semicolons, one word per action | Procedure steps and warnings only | There a misread line does damage. Elsewhere the rules clip the text. |
| Anything you drafted gets a rewrite pass before you hand it over | The two reviewers check it, and you write it again when they find a fault | A second look by the writer misses what the writer already knows. |
| Edit, tighten and simplify change the text | With "shorten", they mean writing the passage again from the core meaning. Only proofreading, or fixing spelling or grammar, corrects the faults and leaves the rest | Trimming the old sentences is what made the text clipped. |
| Stop before a rewrite that would move or delete sections, and offer a rebuild from the outline | For documents only | A PR description has no outline to approve, and its tour of the files should go without asking. |
| Check a document against its template, and never fill a section with placeholders | Flag the sections that do not fit instead of padding them | Room, and placeholders for missing money, dates and owners are now wanted. |
| One name per concept, in the document and its neighbours | In the text | Room. *House style* still brings in the convention of neighbouring documents. |
| *Current final state* names agent actions, corrections, prior counts, and the run or input an idea came from | Review rounds, earlier wording, and which draft or agent an idea came from | Shorter list of the same kind of thing. |
| Requirement, story, control and ticket IDs go in tables; rewrite a sentence that needs a lookup | Requirement and ticket IDs, with at most one in a sentence | Room. |
| Point to a fact instead of restating it; compare summaries, tables, glossaries and logs with the body | State each fact once; compare summaries and tables with the body | Room. |
| Say that a good draft is good, and give only what would still help; name a pattern with examples and a count | Say that it is good; name a pattern with a count | Room. |
| Groups stay at five or fewer | Ideas in an argument; steps and reference lists run as long as they need | A limit on steps splits a procedure for no reason. |
| Test each inline detail: does it answer a question or open one? | A rule of its own: ask first whether this reader needs the detail at this point. If not, it goes or moves; if so, it is explained on the spot | It is the operator's most frequent complaint, so it applies before the passes and not as one check in pass 2. The operator also rejected a passage in which every detail was explained, because the reader did not need them there. |
| "See section 5" alone leaves an open question | The example shows the result followed by the pointer | Room. |
| Ask what makes the governing thought false: a missing support, an unstated assumption or an overreach | Ask what could still make it false | Room. |
| The ideas in a group are ordered by time, structure or degree | Those three for an inductive group, and premises before the conclusion for a deductive one | The deductive order was missing, although the skill allows deductive groups. |
| Message headings for every section | For a reader who decides or who is led through an argument, a design document included. Other technical text names the task or the topic, and a short explanation usually has no headings | A technical reader who uses, looks up or checks something searches the headings for a task or a topic. In a short explanation, headings broke a few connected sentences into parts. |
| The outline gate for everything except a very casual message | Emails and documents. A PR description, commit message, issue or README paragraph has no outline to approve | Such a text carries one message, and the core meaning states it. |
| PR descriptions and commit messages are exempt from *Current final state* | A PR description is no longer exempt, and its opening says what is true now. A commit message still is, but it names what it replaces only when the reason depends on it | The operator does not want to read first how it used to be. |
| Load-bearing claims show their source; numbers carry a basis | Documents that argue. For a reader who decides, only the short basis they need, with the rest in the reply or an annex | In a short explanation, the basis of a number is one more detail that the reader may not need. The memo the operator accepted says "since launch" and no more. |
| One concrete case for each idea the reader must carry | Longer documents | In a few sentences it adds a detail the reader did not ask for. |
| Write the real symbol, file or flag name | Where the reader has to find or type it | Symbol names in an opening are internals. |
| Introduce a group by its count | Only when the reader will want to keep track of the count | It announced lists where prose was enough. |
| Buried lead: give the key idea its own sentence and its own line | Move it to the front of its paragraph, and drop what the reader did not ask for | One-line paragraphs break the flow, and the operator objected to texts that tell everything. |
| Tell 24, a colon between two clauses: make two sentences | Use the word that relates the clauses, or a new sentence | Splitting was one source of short flat statements. |
| Tell 4: write the sentence as a mechanism, a fact or a number | Say what the reader can do or know | A mechanism is often an internal the reader has no use for. |
| Tell 10: a bold lead-in is fine when it ends in a period | It is fine when new detail follows it | The punctuation does not decide whether it repeats the line. |
| Tell 9, italics on ordinary words; tells 12, 19, 20, 21 and 23, long word lists | Shorter lists of examples | A longer list of banned words did not make the text better. |
| Throat-clearing, redundancy, buzzwords, clichés and filler: long word lists | Shorter lists of examples | The same. |
| Front-loaded openings, also as a repeated pattern, with room for an occasional inversion | Long clauses before the subject | Room. |
| Word echoes, three times in a paragraph, with the usual offenders | Twice in a sentence | Repeating a word across a paragraph often helps the reader. |
| Tell 5, over-compression | Also covers rows of short flat statements | That is the form in which the operator met it most. |
| Keep "the" and "a"; give each word one meaning; avoid "-ing" forms, in all technical text | Procedure steps and warnings. Tell 5 still covers dropped articles everywhere | They belong to Simplified Technical English, which now holds only there. |
| No slashes at all | No "and/or", "(s)" or slash for "or" | Other slashes, as in a path, do no harm. |
| Bare verb phrases for task headings and noun phrases for concept headings, in all technical text | Wherever pass 1 asks for the name of the task or the topic. A topic is usually a noun phrase | Elsewhere they conflict with message headings. The accepted PR description also has the topic heading "Why DOT". |
| Never write "please" in an instruction | In a procedure | An instruction outside a procedure is rare in technical text. |
| A requirement says "must", and an action item is a command, in issues, PRs and commits | In issues | A PR and a commit describe a change and seldom demand one. |
| Link logs, SHA lists and metric tables; every count and tree claim is true | Logs, metric tables and counts | Shortened. |
| Tutorials promise early and frequent results and stay concrete; how-tos leave out completeness for its own sake | One short paragraph for each mode | Room. |
| Scanning or following decided for each section, with a heading every few points | Following is the default, and only the sections that will be scanned are named | Scannable text is the fragmented text the operator rejected. |
| A list for parallel items, prose for a relation, and one idea per line where the reader scans | The first two, and a list also for steps | One idea per line is the clipped form. |
| Name the obvious alternative and dispose of it first | Say why it loses, in any place | For a reader who decides, the ask comes first. |
| Context, decisions and history in an explanation | Only as far as they answer its question | History comes in only when the reader needs it. |
| Every section opens with its message as the first sentence | Where the heading already says the message, the first sentence adds to it | It caused tell 3, the heading echo. |

The stages, the outline gate for documents, the brief block, the `msg:` skeleton, the names of the three modes, the numbers of the passes and the numbers of the tells are unchanged. The brief block has one new line, `Core meaning:`.

## Taken from pull request #96

Pull request #96 is open and proposes version 2.6.0 of the same skill. These ideas came from it:

- **Read as the person who must act on the text, and treat every open question as a finding.** This became the cold reader.
- **Give the draft to a subagent without your reasoning.** Both reviewers work this way.
- **An ask carries its date, its owner and its money.** The form for a reader who decides puts the date in the first paragraph, and has the writer ask for a missing budget, date or owner or show a placeholder. It does not ask for the words "no cost".
- **A deadline carries its reason, and the options include doing nothing.** Both are among the questions that the sections for this reader answer.
- **A number's basis is a short qualifier in its own sentence.** It holds for a reader who decides.
- **Answer the objection this reader will raise.** It became the rule that each section answers one question the executive will ask.
- **Tell 28, commentary on the text** (*Why this matters*, *Key takeaways*). It keeps the same number, so that the two versions do not give one number two meanings.
- **X, not Y, where nobody proposed Y.** It is now part of tell 2.

## Left out of pull request #96

- **`references/genres.md` as a file.** Its decision paper section became the form for a reader who decides, without these rules: ask for the decision and not for a meeting; word each ask for a yes or a no; give it a size; list asks by group; name the checkpoint of a standing rule; separate what can wait; name the approvals and who has agreed; put background in annexes; the shape of an escalated risk; headings as commands. They suit formal submissions, and the operator's memo needed none of them. The rule to pick a genre by what should happen after the reading is not needed without genres. The sections on results reports, incident reports and messages about jobs or pay cover texts that this work did not test, and the skill had to become shorter.
- **Tell 29, the add-on explanation.** A claim that goes further than the fact is what the meaning checker reports. The rest of the tell would work against explaining a detail on the spot. The number stays free for #96.
- **The audit that names each sentence's job.** It is another check of the text sentence by sentence by the person who wrote it, and the two reviewers replace it.
- **Write every limit forward, with a date.** The version of case A that the operator passed states its limit plainly: "The status may be a few seconds old."
- **State each limit once, after the claim, and move one that changes nothing to an appendix.** The rules to state each fact once and to ask whether the reader needs a detail cover most of it. The place of a caveat and the care with a user's own caveats are left to #96.
- **Disagreement shows who said what, with the figures side by side.** It is a good rule for a report that weighs sources. None of the operator's cases has sources that disagree, and the skill had no room for it. It can come back with #96.
- **The subject divides the body, the way practitioners divide the work.** The form now comes from the reader's questions, and for a reader who decides the two would conflict. Reference still mirrors the thing it describes. The rule to ask before reordering an author's sequence went with it.
- **Do not open on one striking example.** The opening gives the answer, and the core meaning is written before it, so an example cannot take its place.
- **Every section and subsection opens with its result, the after before the before.** The skeleton message and the rule to open with what is true now cover most of it.
- **The items of a group also answer the same question.** Each section already answers one question, and the items must be the same kind of thing.
- **When to ask the author in review, rewrite and non-interactive mode.** The placeholders and the list of open points in the reply cover the case that the operator met.
- **Explain a mechanism with the smallest real case, step by step.** The skill keeps one concrete case for an idea the rest builds on.
- **The Negative form and Analogy entries, and the exception for one image that carries the whole argument.** They are matters of wording, and the operator's corrections were not about wording.
- **Define a term by its purpose first, and the rules for asking the author about names.** The rule to explain a detail on the spot covers most of it.
- **The rule about naming an AI service or vendor that received data.** It is about approval and not about how a text reads.
