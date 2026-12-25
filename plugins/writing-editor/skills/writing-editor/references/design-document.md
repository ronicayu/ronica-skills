# Design document

## Reader

Engineers who review or build the design. They want to test the choice themselves.

## Structure

1. **Summary:** what did you choose, for which problem, and which open questions must reviewers answer?
2. **Problem:** what goes wrong today, and for whom?
3. **Goals, in rank order:** which goal wins when two conflict?
4. **Options:** what else could we do, and why this one?
5. **Design, from the whole to the parts:** who does what, in which order, with which data? What happens when a step fails or is repeated, or two run at once? What changes for existing users?
6. **Risks and open questions:** what can still go wrong? For each open question, what do you propose, or why can't you?

If the sources leave any of this open, say there what you propose: a reviewer can't test a gap.

After the summary this departs from [Pyramid](principles.md#pyramid): the reader weighs options before you argue the conclusion. The organisation's template sets section names and order.

## Form

Make it easy to scan: one fact per sentence, departing from [Sentences that connect](principles.md#sentences-that-connect); short headings; lists for parallel items; [sequence diagrams](principles.md#only-what-the-reader-needs-here) where order matters; and each new term explained. Headings in the design section name its decisions. Lookup material goes in an appendix.

## Check

- Could the reader reach the same choice from the goals and options?
- Could an engineer new to the project follow it?
- Can a reviewer find each decision from the headings?
