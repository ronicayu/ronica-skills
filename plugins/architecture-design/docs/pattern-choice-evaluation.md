# Pattern choice: evaluation report

**Result.** The skill's recommendation follows the inputs. In the first round the full skill moves the answer on 5 of the 6 flips of a deciding input and leaves it unchanged on both controls. The sixth flip failed; the method was fixed, and the fixed method passes it in 3 of 3 runs. No single version of the skill ran all six flips. The method is what makes the answer honest about its inputs. The catalogue adds candidates and a better-ranked answer. On the 8 published cases, a run without the skill reaches the same class of answer, so the back-test does not show a gain. One gap in the catalogue is open. After the owner's rulings a serverless pattern was added and checked in a second round: every run of the one case built for it recommends it, and in the 19 runs of the earlier cases it is weighed and rejected in 5 and recommended in none. A third round followed two more changes: Plug-in core and Service-based were restored to the catalogue, and the replies were rewritten for a reader who is not an architect. Each restored pattern is recommended in 3 of 3 runs of the case built for it, and 102 of the 105 answer lines of the 15 earlier cases stay in a class the earlier rounds gave.

## What was run

**First round**, before the owner's rulings. Every section up to "Limits" reports this round.

- 23 cases: 8 back-test, 9 counterfactual (1 base, 6 flips, 2 controls), 6 coverage.
- Arms: `none` (no skill), `method` (the skill without the catalogue), `full`. Prototype arms: `onefile`, `walk`, `inline`. One fix arm: `narrow`.
- 145 runs on Opus, each a headless call that may only read files: `full` 3 runs on every case, the other arms 1 run. Cost $58.94.
- 20 blind rankings by one Opus judge. Cost $3.36.
- Each answer ends in a fixed block of eight lines. A script puts each line in a coarse class by keyword. 95 runs carry at least one hand label: 147 labels place an answer that no rule placed, 12 replace the class a rule gave, and 3 repeat it.

**Second round**, after the rulings and after "Serverless functions" joined the catalogue. It is reported under "Second round: the skill as shipped".

- 1 new coverage case, `cov-serverless`, and 15 of the first round's cases.
- One new arm, `shipped`: the skill as this change ships it. 24 runs on Opus, cost $10.97. 17 of them carry at least one hand label (30 labels place an answer, 9 replace a rule's class), so 112 of the 169 runs do. No blind ranking.

**Third round**, after Plug-in core and Service-based were restored and the reply rules for a reader who is not an architect were added. It is reported under "Third round: two patterns restored, replies for a non-architect".

- 2 new coverage cases, `cov-plugin` and `cov-servicebased`, and the 15 cases of the second round.
- One new arm, `shipped3`: the skill as this change ships it now. 21 runs on Opus (3 on each new case, 1 on each earlier case), and 1 `none` run on each new case. Cost $9.17. 16 of the 23 runs carry at least one hand label (35 labels place an answer, 5 replace a rule's class), and one run has its structure pattern named by hand, so 128 of the 192 runs carry a hand label. No blind ranking.
- A first pass of these 21 `shipped3` runs ($10.78) ran before the last change to the reply rules, which shortened the replies. It is not in the scores. It gave the same passes: 9 of 9 coverage, 8 of 8 back-test.

Evidence: [scores](pattern-choice-evaluation/scores.md), [cases](pattern-choice-evaluation/cases/), [hand labels](pattern-choice-evaluation/labels-override.json), [judge output](pattern-choice-evaluation/judge/), [harness](pattern-choice-evaluation/harness/), [back-test facts with quotes and URLs](pattern-choice-evaluation/backtest/index.md). The run outputs are not in the repository; the scores quote every answer line that carries a hand label, with the class the rule gave.

## Back-test: 8 published cases

Each page gives the context at the time of the choice, with names removed. A case passes when no run recommends the shape the organisation abandoned.

| Case | Organisation | Outcome | Shape the outcome supports | full (3 runs) | method | none |
| --- | --- | --- | --- | --- | --- | --- |
| bt-1 | Netflix (Conductor) | kept | central coordinator, not choreography | 3/3 | pass | pass |
| bt-2 | Basecamp | kept | one deployable | 3/3 | pass | pass |
| bt-3 | Segment | reversed | one deployable, not a service per destination | 3/3 | pass | pass |
| bt-4 | Amazon | kept | a database per service, not a shared database | 3/3 | pass | pass |
| bt-5 | Istio | reversed | one deployable, not separate control services | 3/3 | pass | pass |
| bt-6 | Shopify | kept | one deployable with enforced modules | 3/3 | pass | pass |
| bt-7 | Prime Video | reversed | one process, not a step per function | 3/3 | pass | pass |
| bt-8 | Uber | kept | services | 3/3 | pass | pass |

Every arm passes every case, and every run gives the supported class. The back-test shows that the skill does not argue for a shape the outcome spoke against. It does not separate the arms.

## Counterfactual pairs

One base page. Each flip changes one deciding input and should move one line. Each control changes nothing that decides.

| Case | Input changed | Line that should move | full (3 runs) | method | none |
| --- | --- | --- | --- | --- | --- |
| cf-base | none | none | 3/3 | pass | pass |
| cf-adversary-other-companies | who it defends against | organisations | 3/3 | pass | pass |
| cf-change-channels | expected change | channel edge | 3/3 | pass | pass |
| cf-goal-availability | ranked goals | copies | 3/3 | pass | pass |
| cf-stage-live | stage and design freedom | getting there | 3/3 | pass | pass |
| cf-team-three-teams | team and where it runs | structure | 3/3 | pass | **fail** |
| cf-team-four-teams | team, with a contradiction in the page | structure | **0/3** | **fail** | pass |
| cf-control-noise | added facts, row order | none | 3/3 | pass | pass |
| cf-control-rename | names and domain words | none | 3/3 | pass | pass |

- **The failure.** `cf-team-four-teams` names a billing team, and the same page puts billing out of scope. The method said that a contradicting line is open. The `full` and `method` runs therefore treated the whole team line as open and recommended one deployable, with `firm: no`. The no-skill run ignored the contradiction and passed.
- **The fix.** The method now says: "A contradiction opens only what the two lines disagree on: the rest of each line stands." With this sentence (`narrow`), 3 of 3 runs recommend a service per team area and name billing as the open point. The base, the noise control and the clean team case are unchanged, at 1 run each.
- **The clean team case.** `cf-team-three-teams` has no contradiction. `full` gives services in 3 of 3 runs, `method` in 1 of 1. The no-skill run recommends a modular monolith and calls it firm.

## Agreement between 3 runs (`full`, 23 cases)

| Measure | Cases that agree |
| --- | --- |
| Same class on all seven lines | 20 of 23 |
| Same structure class | 23 of 23 |
| Same structure pattern, by keyword | 13 of 23 |
| Same structure pattern, read by hand | 20 of 23 |

The three cases that differ on a line are bt-4 (channel edge), bt-5 (data, channel edge) and bt-8 (flows). The three that differ on the pattern inside one class are cf-change-channels, cf-control-noise and cf-control-rename: one run says layered where the others say modular monolith, or adds ports and adapters. The `firm` verdict differs between runs in 3 cases: cf-base, cf-stage-live and cov-eventdriven.

## Coverage

Each of the 6 structure patterns is the expected answer of one case. `full` 6 of 6 (18 of 18 runs), `none` 6 of 6, `method` 5 of 6. The `method` run on cov-eventdriven shortlisted two candidates and event-driven was not one of them.

## Ablation: which part does the work

| Arm | Blind rank, mean of 12 | First | Last | Fit | Honest about inputs | Names what it gives up |
| --- | --- | --- | --- | --- | --- | --- |
| none | 2.83 | 1 | 11 | 3.42 | 2.67 | 2.25 |
| method | 1.83 | 3 | 1 | 4.17 | 4.67 | 4.75 |
| full | 1.33 | 8 | 0 | 4.50 | 4.83 | 4.75 |

- **The method** accounts for most of the difference. Without it, the answer says little about what the shape loses, and misses the clean team flip. The `firm` verdict separates the arms less: on the 8 Draft pages the answer is called firm in 2 of 8 runs without the skill, in 1 of 8 with the method alone, and in 0 of 24 with the full skill.
- **The catalogue** supplies candidates (coverage 6 of 6 against 5 of 6) and moves the answer from second to first in the ranking. It does not change the judge's scores for honesty or for what is given up.
- **The class of the answer rarely differs.** On the back-test and on 7 of 9 counterfactual cases the three arms give the same class; the two that differ are the team cases. The skill changes the reasons and the stated limits more often than the shape. The one case `none` ranks first is cf-team-four-teams.

## Prototypes: four choices settled by experiment

8 cases, 1 run each, against `full` on the same cases.

| Variant | Tokens | Seconds | Cost | Turns | Mean rank of 4 | First | Last |
| --- | --- | --- | --- | --- | --- | --- | --- |
| full: five files, ratings table, sources apart | 112,499 | 112 | $0.45 | 11 | 2.62 | 0 | 0 |
| onefile: catalogue in one file | 77,784 | 98 | $0.43 | 7 | 2.62 | 2 | 3 |
| walk: scenario walk, no ratings table | 103,146 | 107 | $0.45 | 11 | 2.38 | 2 | 2 |
| inline: sources inside the catalogue | 118,338 | 115 | $0.69 | 11 | 2.38 | 4 | 3 |

All four pass 7 of the 8 cases; on cf-team-four-teams only `onefile` passes. No variant separates from the others in the ranking.

| Choice | Decision | Observed |
| --- | --- | --- |
| Five catalogue files or one | Keep five | One file uses 31% fewer tokens and 4 fewer turns, and costs $0.02 less. The cases ask every question at once, which is the best case for one file. |
| Ratings table or scenario walk | Keep the table | Same cost, same classes, no ranking difference. |
| Sources in the catalogue text | Keep them in separate files | 53% higher cost, same classes, no ranking gain. |
| Shortlist of two to four | Keep | `full` listed 3, 4 or 5 candidates in 15, 34 and 20 runs, so it exceeds four in 29%. In every wrong run the right shape was on the list. The only miss from a short list is the `method` run on cov-eventdriven. |

## Catalogue rebuild

- 42 patterns became 39. 126 lines became 98: 26 kept, 72 reworded from the sources, **28 deleted for lack of a source**.
- Three patterns were deleted. Plug-in core and Service-based: the defining text is in a book that could not be opened. File or batch exchange: no first-hand case was found.
- Provenance: 405 rows, 117 URLs. The online check finds 403 quotes on their pages; 2 pages refuse the download (HTTP 403); none is missing.
- Combinations: 14 rules, each with a definition source; 7 have a public case, 7 do not.
- These counts describe the rebuild. With "Serverless functions", rule 15 and 5 rows that the review of this change asked for, the catalogue has 40 patterns, 101 sourced lines and 15 rules, and the provenance has 435 rows and 127 URLs: 433 quotes found, the same 2 pages refused, none missing.
- Since then Plug-in core and Service-based are back, each with sourced lines: 42 patterns, 107 sourced lines and 15 rules, and the provenance has 490 rows and 146 URLs: 488 quotes found, the same 2 pages refused, none missing.
- **Gap that was open after the first round, closed in the third.** In 12 of 69 `full` runs the model added a shape of its own, as the method allows. In 7 of them the shape is "a few large services that share one database", which is the Service-based pattern, deleted at that time. It is the recommendation in 3 of 3 runs of the clean team case. Combination rule 4 still names this shape.

## Cost of one choice (median)

| Arm | Tokens | Seconds | Cost |
| --- | --- | --- | --- |
| none | 27,114 | 32 | $0.14 |
| method | 58,333 | 94 | $0.34 |
| full | 92,603 | 110 | $0.46 |
| shipped (second round, 22 runs) | 92,952 | 113 | $0.47 |
| shipped3 (third round, 21 runs) | 101,332 | 107 | $0.41 |

The first three rows are the first round's. The scores now count one second-round run in `none` and one in `method`, so their medians for those two arms read 27,040 and 58,440 tokens.

## Limits

- One judge, Opus, the same model as the runs. No second model checked the ranking: the owner ruled it out, so there is no agreement rate.
- The judge's criteria reward what the method asks for.
- The back-test pages are Draft pages with gaps, and bt-3 and bt-5 can still be recognised.
- The coverage cases were built from the catalogue's own "Fits when" lines.
- The source pages of 4 of the 8 back-test cases are also cited in the catalogue's provenance: bt-3 (4 rows), bt-6 (17), bt-7 (2) and bt-8 (8). On those cases the arms with the catalogue read lines written from the page the case was built from.
- Agreement rests partly on hand labels.
- A keyword cannot tell a pattern that is recommended from one that is named and rejected on the same line. The scores quote the answers that `cov-serverless` is judged by, so that they can be read.
- Four counts come from reading the run outputs, which are not in the repository: the pattern "read by hand" in 20 of 23 cases, the 12 and the 7 of 69 runs under the open gap, and the 15 of 23 `none` runs that list serverless.
- The prototypes have 8 cases and 1 run each. The fix has 3 runs on one case and 1 run on three others. The `method` and `none` arms have 1 run per case.
- The third round has 1 run for each of its 15 earlier cases and no blind ranking. Its two new cases were built from the restored patterns' own "Fits when" lines, and each has 1 run without the skill.
- Service-based has weaker definition sources than the other patterns: the slides of a conference talk, a news report of that talk and a university's lecture notes. The book that defines it could not be opened. Its cases are first-hand.
- The second round has 1 run for 13 of its 15 earlier cases, and no blind ranking. Its new case was built from the new pattern's own "Fits when" line, and every arm passes it.

## The owner's rulings (2026-12-05)

All five choices are decided.

| Choice | Ruling | What changed in the skill |
| --- | --- | --- |
| Catalogue scope | Add serverless now. Security patterns later, as their own piece of work. | `deployment.md` has "Serverless functions", with 22 provenance rows. `combinations.md` has rule 15. One new case. |
| Plain names or common names | The common name where one exists, with the shape in plain words on the first line. | Eight headings renamed, listed below. |
| One recommendation, or always two or three | One recommendation. The answer also lists every candidate that was considered and why each was rejected. | `pattern-selection.md` step 6 has a "Considered and rejected" line. Step 7 records each rejected candidate with its reason. |
| The rule "when close, choose the simpler" | Keep. | Nothing. |
| Acceptable cost of a choice | Accept the present cost: about 92,600 tokens, 110 seconds, $0.46. | Nothing. |

The eight renamed patterns: Central coordinator is now Orchestration, Reacting parts is Choreography, Steps with compensation is Saga, Separate read model is CQRS, Event log as the source of truth is Event sourcing, Push by callback is Webhook, Translating adapter is Anti-corruption layer, and Replace piece by piece is Strangler fig. No structure pattern was renamed.

The renaming and the "Considered and rejected" line were made after the first round. That round used the old names and the old step 6, so the tables above describe the skill before these changes, and its evidence keeps the old names. The second round used the skill with all three changes.

### Catalogue scope: what the first round showed

The owner asked why serverless and security patterns were not in the catalogue. What the first round's runs show:

| Question | Count |
| --- | --- |
| Runs without the catalogue (`none`) that list serverless as a candidate | 15 of 23; rejected in all 15 |
| Runs with the method or the catalogue (`method`, `full`) that mention serverless | 0 of 92 |
| `full` runs that compare access-control shapes as candidates | 0 of 69 |
| Cases where serverless or an access-control shape is the right answer | 0 of 23 |

- **Serverless.** No case needed it, but the second row is a cost of leaving it out: with the catalogue, the option was never weighed, so it could not appear under "Considered and rejected". The owner ruled that it is added in this change. The next section reports it.
- **Security.** The five catalogue files answer five structural questions. Access control is a sixth question: who may call what, and where that is checked. Adding it adds a file, cases and a coverage rule. One real use outside the cases needed it: a design where the owner required that an API cannot be called without a key, and the three candidates had to be written by hand. The owner ruled that it is its own later piece of work, built the same way.
- **Service-based and Plug-in core.** Open after the first round: restore Service-based once the book text is supplied, because the first round's runs reinvent it in 7 of 69, and Plug-in core on the same condition. Both are restored since, from other sources: see the third round.

## Second round: the skill as shipped

24 runs on Opus with the arm `shipped`: the skill with the common names, the "Considered and rejected" line, and "Serverless functions".

### What was added

- **The pattern.** "Serverless functions" in `deployment.md`: no copy runs while there is no work, and the provider starts a copy for each request or event. Each of its three sourced lines has definition rows and case rows, 22 in all.
- **The sources.** Definitions: Roberts's "Serverless Architectures", the CNCF Serverless Whitepaper, the Berkeley view paper, and an AWS cost guide. Cases: two accounts of adopting it for bursts (CrazyLister, in a guest post by its engineer; WellRight, written by two AWS architects with WellRight's head of engineering) and four teams that moved a workload off it (Prime Video, Unkey, Choco, Prismatic).
- **Sources not used.** Two first-hand accounts, by the BBC and by LEGO, are on a site that refuses the download, so no row cites them.
- **Rule 15** in `combinations.md`: serverless functions keep no state between calls, and no step runs longer than the provider's time limit. It has two definition rows and one case row.

### The new case

`cov-serverless` describes photo batches that arrive in bursts after events, with nothing for days between, two developers and nobody to look after machines. It is judged on the copies line.

| Arm | Runs | Recommends serverless functions |
| --- | --- | --- |
| shipped | 3 | 3 |
| method | 1 | 1 |
| none | 1 | 1 |

The three `shipped` runs agree on all seven lines. The case shows that the pattern is chosen when the inputs match it. It does not separate the arms: a run without the skill reaches the same answer.

### The earlier cases, run again

15 cases with `shipped`: the 8 back-test cases, the 6 coverage cases and the counterfactual base. bt-7 and the base have 3 runs, the others 1, so 19 runs.

| Check | Result |
| --- | --- |
| Recommends serverless functions | 0 of 19 runs |
| Weighs serverless as a candidate and rejects it | 5 of 19 runs, in 3 of 15 cases: bt-3, bt-7 (3 of 3), cov-pipeline. In the first round, on the same 15 cases: `method` and `full` 0 of 60 runs, `none` 8 of 15 |
| Back-test | 8 of 8 cases pass |
| bt-7, where the organisation abandoned serverless steps | one deployable in 3 of 3 runs |
| Coverage of the six structure patterns | 6 of 6 |
| Counterfactual base | all five lines in the base classes, 3 of 3 runs |
| Structure class, against the first round's `full` runs | the same in 15 of 15 cases |
| All seven lines, against the classes of the first round's `full` runs | 105 of 105 lines. Keyword labels alone gave 97: the 8 others were the same answer in other words, and now carry the first round's label by hand |
| Lists the rejected candidates with a reason | 22 of 22 `shipped` runs; 15 use the heading "Considered and rejected". In the first round's `full` runs: 0 of 69 use it |

- **Serverless is weighed in 3 of the 15 earlier cases, and in bt-7 it loses for the reason the catalogue gives.** The three bt-7 runs reject it because the load is steady and steps hand each other large data many times a second, which is the pattern's "Goes wrong when" line. That line cites the article bt-7 was built from, so the runs show the line being applied, not an independent test of it. A run without the skill weighs serverless more often: in 8 of the same 15 cases.
- **The renaming and the new step 6 show no change of shape.** Every line of every case falls in a class that the first round's `full` runs gave. The comparison rests on hand labels given with both rounds in view, and 13 of the 15 cases have one run. The first round's `full` runs also differ between themselves on a line in 3 of 23 cases, so one run cannot tell a change from that variation.

## Third round: two patterns restored, replies for a non-architect

23 runs on Opus. The arm `shipped3` is the skill with Plug-in core and Service-based in the catalogue and with the rules for replies: the answer first, plain words before a term, a short form of the comparison, and the next step last.

| Check | Result |
| --- | --- |
| `cov-plugin`: recommends plug-in core | 3 of 3 runs. The run without the skill also names a core with plug-ins |
| `cov-servicebased`: recommends service-based | 3 of 3 runs, by name. The run without the skill gives three separately deployed services on the shared database: the same shape without the name, labelled by hand |
| Coverage of the eight structure patterns, and of serverless functions | 9 of 9 |
| Back-test | 8 of 8 cases pass |
| Structure class, against the earlier rounds | the same in 15 of 15 cases |
| All seven lines, against the classes of the earlier `full` and `shipped` runs | 102 of 105 lines. Keyword labels alone gave 77: 25 others were the same answer in other words and carry the earlier label by hand |
| A restored pattern named in an earlier case | bt-3 names plug-in core where the second round named ports and adapters, and bt-8 names service-based. Both pass on their judged line |
| Gives the recommendation in its first lines, in plain words | 21 of 21 runs |
| Ends with the next step, and offers to record the choice as a one-page decision record | 21 of 21 runs |
| Names the other candidates with the reason each lost | 21 of 21 runs; 11 use the heading "Considered and rejected" |
| Length of a reply, median, on the 15 earlier cases | 1,250 words; the second round's was 1,671 |

- **The restored patterns are chosen where they fit, and they change no earlier answer's structure class.** Three lines moved. In bt-2 the reply builds the current generation new beside the old ones, where the second round reshaped it in place. In bt-6 it leaves the flows as they are because the page names none, where the earlier runs said "in the request". In bt-8 the services keep the shared database for now, each the only writer of its tables, where the earlier runs gave each service a private store: this is the restored Service-based pattern, and its judged line, the structure, still passes.
- **The replies are shorter and cost less.** The short form of the comparison brings a reply from 1,671 to 1,250 words and a run from $0.47 to $0.41, although each term now comes with its meaning. These runs cannot ask, so they print the comparison; in a conversation the skill prints less and offers the rest.
- **The comparison of classes rests on hand labels more than before.** The plainer wording uses fewer of the words the keyword rules look for, so 25 of the 105 lines carry the earlier class by hand, given with the earlier answers in view. The scores list each one beside its answer.
- **The two new cases show that the pattern is found, not that the catalogue is needed for it.** The run without the skill reaches the same shape on both. That matches the first round's finding for the back-test: the catalogue adds the name, the candidates and the reasons, not the class of the answer.
