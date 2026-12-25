# Design document

## Reader

Engineers who review the design or build it. They want to test the choice themselves.

## Structure

1. **Summary:** what did you choose, and for which problem?
2. **Problem:** what goes wrong today, and for whom?
3. **Goals, in rank order:** which goal wins when two conflict?
4. **Options:** what else could we do, and why this one?
5. **Design, from the whole to the parts:** how does it work?
6. **Risks and open questions:** what can still go wrong, and what do you want from the review?

After the summary this departs from [Pyramid](principles.md#pyramid): the reader weighs the options before you argue the conclusion. The organisation's template sets section names and order.

## Form

Make it easy to scan: one fact per sentence, departing from [Sentences that connect](principles.md#sentences-that-connect); short headings; lists for parallel items; and a few words to explain each new term. Headings in the design section name its decisions. Lookup material goes in an appendix.

## Check

- Could the reader reach the same choice from the goals and the options?
- Could an engineer new to the project follow it?
- Can a reviewer find each decision from the headings?
