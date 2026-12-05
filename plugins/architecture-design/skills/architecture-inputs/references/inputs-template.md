# Architecture inputs: {product}

<!-- How to use this template
1. One page, about 120 lines, not counting Appendix A. One line per fact. Link to a source instead of copying it.
2. Every line carries its source: [said YYYY-MM-DD], [found path, date], [default] or [gap: who or what would have it]. A default the owner accepted becomes [said YYYY-MM-DD, accepting the proposed default]. A guess of yours at who would know is [gap: my guess, …].
3. A [default] line also says what it costs: what the assumption adds to or removes from the design. In a table row, the cost goes in the Source cell, after the label.
4. No new components, mechanisms or technology choices. This page holds inputs, not a design. Decisions the project already made go under Decided, one line each.
5. Write in the project's language, but keep the headings, the field names and the four labels as they are: scripts/check_inputs_page.py reads them.
6. Keep the paragraph under the header lines: it tells a first-time reader how to read the labels. Translate it with the page; the label words stay as they are.
7. Delete every comment before you hand the page over, then run the checker. -->

- **Status:** Draft, {n} blocking gaps | Ready for design ({date}, the four owner's answers given by {who})
- **Covers:** {one system | the whole product across {systems}}
- **Last updated:** YYYY-MM-DD
- **Sources read:** {paths and links}
- **Not found:** {what you looked for and did not find, for example "no document on how the two systems connect"}

Each line carries its source, in square brackets. `said`: the owner said it, on that date. `found`: read in that file. `found, proposed`: a document proposes it and nobody has accepted it. `default`: an assumption nobody has confirmed, followed by what it costs the design. `gap`: nobody knows yet. Under Decided, `fixed` means the design must keep the decision, `open` means the design may change it, `not asked` means it waits for the owner's answer, and a dash means the question does not apply. In section 4, `core` names the areas that are the product itself, `supporting` the areas that only this product needs, and `generic` the areas any product has and that can be bought or reused, such as login.

## Blocking questions

<!-- Only while the status is Draft. In the order that changes the design most. Two lines each at most: the question in plain words, then the default and what changes if the answer differs. Mark the first three. Remove the section when it is empty. -->

1. **(first)** {Question}
   Default: {…}. If different: {…}.

## Conflicts between sources

<!-- Two sources that disagree. Do not pick one. Remove the section when it is empty. -->

| About | Source A says | Source B says | Blocks the design? |
| --- | --- | --- | --- |

## 1 Goal and outcomes

- **Goal:** {the result to improve} [source]
- **Judged by:** {who decides it worked} [source]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |

**Key flows** (the few that matter, each with its unhappy paths):

1. **{Flow}**: {trigger → result}. Unhappy paths: {rejected, superseded, concurrent, late}. [source]

## 3 Scope and design freedom

- **First version does:** {…} [source]
- **Not doing:** {…} [source]
- **Next parts, and when:** {…} [source]
- **Design freedom:** {may replace the existing structure | must fit inside {boundary}} [source]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |

**Core, supporting, generic:** {core: the areas that are the product itself, where the effort belongs; supporting: the areas that only this product needs but that are not its point; generic: the areas any product has and that can be bought or reused, such as login} [source]

**Terms with more than one meaning:** {term, term, …}; see Appendix A.

## 5 Quality goals, ranked

1. **{Goal}**: {scenario with a number, if there is one} [source]
2. **{Goal}** [source]
3. **{Goal}** [source]

- **When they conflict:** {higher goal} wins over {lower goal} [source]
<!-- One set of three lines per entry point when the entry points differ. -->

- **Defends against:** {…} [source]
- **Does not defend against:** {…} [source]
- **Exposed:** {the interfaces someone outside the system can reach} [source]

## 6 Constraints and stage

- **Stage:** {not live | live with {users, data, interfaces} that must keep working} [source]
- **Must be kept:** {existing parts that stay} [source]
- **External systems and their limits:** {system: limit [source]; mark the untested ones}
- **Runs on, operated by:** {…} [source]
- **Acceptable downtime:** {…} [source]
- **Team, time, money:** {…} [source]
- **Law, contract, company rule:** {…} [source]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |

## 8 Decided and open

**Decided:**

<!-- "For this design" applies to earlier decisions that are themselves solutions and shape the top-level structure. The user marks each one: fixed (the design must keep it) or open (the design may revisit it). Until they answer, write "not asked". For other decisions, write a dash. -->

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |

**Open:**

| Decision | Options already named | Blocks | Source |
| --- | --- | --- | --- |

**For an experiment:**

| Question | Smallest test |
| --- | --- |

## Defaults in force

<!-- Every line above that is still [default], collected here with its cost, so the reader sees in one place what the design would be built on. The default offered under a blocking question is the same assumption as the line it would settle: list it once. -->

| Default | Costs the design |
| --- | --- |

## Appendix A: Glossary

<!-- Reference material; it does not count towards the page length. List the terms a designer or a new agent could misread: domain words, and words used in more than one part of the product. One line for a term with one settled meaning. For a term with several meanings, one line per meaning. "Where it appears" is the source. -->

| Term | Meaning | Where it appears |
| --- | --- | --- |
