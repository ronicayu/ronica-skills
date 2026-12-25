# Do the two reviewers find what the operator found?

**They found the main fault in all 22 runs on rejected versions, but the cold reader also reports a long list on versions the operator accepted.** So its findings show the writer where to look, and they do not show whether a text is good. The meaning checker is more selective, and it too reports something on every accepted version.

## How the test ran

The reviewers got the two prompts exactly as `references/reviewers.md` ships them, filled in from the files in [cases](cases/) by [run_reviewers.py](run_reviewers.py). There were 28 runs on 25 December 2026, one after the other, all on `claude-opus-5-6` (Claude Code 2.1.358, `--model opus`). Each was a headless `claude -p` call from an empty folder with no tools, plugins, `CLAUDE.md` or git status. No run failed, and none was repeated or left out. By the CLI's own figures they cost $1.16 together. To run the series again:

```sh
python3 plugins/writing-editor/docs/evaluation/run_reviewers.py --out <a new folder>
```

What counts as a hit was written in each case file before the first run. The author of the skill compared each output with it. The prompts were not changed after the runs.

## Rejected versions

| Case | Reviewer | The fault | Hits | How the reviewer marked it |
|---|---|---|---|---|
| A3 | cold reader | never says what the Live page is | 3 of 3 | MINOR in all three |
| A5 | cold reader | "up to three seconds" raises a question | 3 of 3 | MINOR in all three |
| B1 | cold reader | "two extra tools" raises a question | 3 of 3 | STOP once, MINOR twice |
| B2 | meaning checker | the single file behind the diagrams is lost | 3 of 3 | LOST in all three |
| C1 | cold reader | no ask, no date for it, no next step | 3 of 3 | STOP in all three |
| C2 | cold reader | the ask is not in the opening | 3 of 3 | STOP in all three |
| N1 | cold reader | "incomplete" is not explained | 2 of 2 | STOP in both |
| N2 | meaning checker | the 30-day limit is lost | 2 of 2 | LOST in both |

These are the words each run used:

- **A3.** Run 1: "'Live page'. It is not explained, and I needed that in the first paragraph." Run 2: "'the Live page'. Not explained, and not said to be part of the Taskgraph app." Run 3: "'Live page'. Not explained: neither what it shows nor, in the text itself, that it belongs to the Taskgraph app."
- **A5.** Run 1: "The text does not say when the wait happened (on opening the page or at every update), and 'the' assumes the reader knew of it." Run 2: "It is mentioned as if I already knew about it, and the text doesn't say when it happened." Run 3: "It does not say when this wait happened: on opening the page, or at each update."
- **B1.** Run 1: "The tools are not named, and neither their purpose nor their cost is given". Run 2: "The tools are not named, and nothing is said about what they do, their cost or what they require." Run 3: "They are not named, and their purpose, cost and size are not given."
- **B2.** Run 1: "The reader doesn't learn that there is one file behind the diagrams". Run 2: "the reader doesn't learn that there is a file to change". Run 3: "a reader does not learn that there is a single file behind the pictures."
- **C1.** All three say that the text does not tell the reader whether to decide, approve, fund or only be aware, and that it gives no date for a response.
- **C2.** Run 1: "The paragraph does not say that I must approve a budget and name an owner. That appears only in the last paragraph." Run 2: "The first paragraph does not say that anything is wanted from me." Run 3: "'Please approve [budget] and name an owner by [date]' comes only in the last paragraph."
- **N1.** Run 1: "The text does not say which details a row must have." Run 2: "The text does not say what makes a row incomplete."
- **N2.** Both runs report "The 30-day limit on restoring" and the permanent erasure after it.

**What they missed.** The operator's complaint about A3 had a second half, that it talks about internals. No finding says so in any of the three runs. The reviewers ask what "the last result" is a result of, and once where a new one is fetched from, but they do not say that a reader has no use for this. For C1, the runs report the missing ask, date and cost, and none asks for a next step by that name.

## False alarms on accepted versions

| Version | Cold reader | Meaning checker |
|---|---|---|
| A6, a pass and not a model | 2 STOP, 8 MINOR | 2 WRONG |
| B3, a model text | 5 STOP, 11 MINOR | 2 LOST, 1 WRONG |
| C3, a model text | 6 STOP, 17 MINOR | 1 WRONG |

All three accepted versions got at least one serious finding from each reviewer. The cold reader's counts do not separate good from bad: B3 got 5 STOP findings, and the rejected B1 got 3 or 4.

For two of the faults, the accepted version draws the same finding. The run on A6 also reports, as MINOR, that the Live page is not explained, and it asks, as STOP, what the reader used to wait for. So the hits on A3 and A5 show that the reader notices the question, and not that it can tell these versions from the one that passed.

The fault of B1 separates only in part. B3 no longer mentions the extra tools, but the run on it still asks whether a tool is needed: "The text does not say how to export, whether I or Claude does it, or whether a tool is needed." It marks this STOP. In B1 the words of the text raised the question, and in B3 the reader raised it without them.

The faults of B2, C1 and C2 do separate. The checker does not report the single file as lost from B3, and the cold reader does not report the ask as missing from the opening of C3. N1 and N2 have no accepted version to compare with.

Some of the false alarms are true statements. The checker is right that the status in A6 can be older than a few seconds, and that somebody who opens the page after a pause still waits. It is also right that B3 leaves out the tools. The operator accepted both texts all the same.

**What this changed in the skill.** The section *Act on what they find* in `references/reviewers.md` now tells the writer to expect more findings than they should act on. It asks what raised the question. The operator objected to a word or a detail that was in the text. Most of the cold reader's findings on B3 and C3 ask for things the text never mentions, and adding those would bring back the text that tells everything. The same section tells the writer to take a MINOR finding seriously when a detail in the text raised it, because 8 of the 9 runs on A3, A5 and B1 marked the operator's own complaint as MINOR. This advice was written after the runs and has not been tested. The same holds for the instructions on a text with two readers and on using a diff as the source.

## Limits

- One model ran everything. A smaller model may find less.
- There are two or three runs for each fault and one for each accepted version, so the counts show that a reviewer can find a fault and not how often it will.
- The author of the skill wrote the prompts, N1 and N2, and judged the hits. The author had read the operator's corrections before writing the prompts. The prompts quote no rejected version, but they ask about the things that the corrections were about, such as the first paragraph of a text for someone who decides.
- The reader line of each case is also the author's. It decides what the cold reader may be expected to know.
- C2 was rebuilt from C3, and the notes added to the sources of A and C are described in their case files.
- The test covers the reviewers. It does not test whether a writer who follows the skill produces a text that the operator accepts.
- The raw outputs are not in the repository, and this page quotes the lines it relies on.
