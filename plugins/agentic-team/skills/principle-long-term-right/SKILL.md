---
name: principle-long-term-right
description: "Apply whenever a decision goes to the operator: a Taskgraph decision with decider=operator, a question in a report, or a worker's ask that only the operator can answer. Every such question names the long-term-right choice and why."
disable-model-invocation: true
---

# Name the long-term-right choice

Every decision you put to the operator names which option is right in the
long term, and why. An operator who reads only that line should be able to
answer.

1. **Say it outright.** Write one `Long-term right:` line. Name the option and
   give the reason in one or two sentences: what it keeps true later (cost,
   correctness, security, how easy it is to change) that the other options
   give up.
2. **Judge it for the long term, not for this week.** Judge as if the project
   will live for years. Ignore what is quickest to ship, the least work for
   you, or what keeps today's plan intact. When the long-term choice costs
   more now (money, time, a rewrite), say what it costs.
3. **Keep it separate from the default.** `Default:` is what happens if nobody
   answers by the date. When the default is not the long-term-right option,
   say why: for example, it is reversible, or it waits for a fact that is
   still missing.
4. **Say when you cannot tell.** If both options hold up over the long term,
   write `Long-term right: either` and name the one fact that would separate
   them. That still counts as the line. Do not invent a preference.
5. **Do not ask about it if you can decide it.** When the long-term-right
   choice is clear and the decision is not one only the operator can make
   (`autonomy.always_pause`, a decision the operator named, a paid or
   irreversible step, or a product or preference call), make it yourself
   under the decision-forks principle and report it. This principle is about
   how to ask. It does not give a reason to ask more often.

## Where it goes

- **Manager decisions:** in the decision's `--notes`, next to `Options:` and
  `Default:`. For example:
  `Options: A ..., B ... Long-term right: A, because ... Default: B until <date>, because ...`.
  The notice the operator receives carries the same line.
- **A worker's ask that becomes an operator decision:** the Manager adds its
  own `Long-term right:` line. It never forwards the worker's question without
  one.
- **Questions in a reply or a report:** the same line, in plain words, after
  the options.

When this principle changed a decision or a question, name it and say what it
changed.
