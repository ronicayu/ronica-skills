---
name: clean-code
description: "Use when you write, change or review code: names, functions, comments, error handling, boundaries with outside code, classes and tests. Write for the next reader, who must not have to guess or jump around."
---

# Clean code

Code is read far more often than it is written. Optimize for the reader.

These rules hold inside the lines you are changing. When a task or a project
asks for a minimal diff, the minimal diff wins: leave the code around your
change as it is, and name what you would clean as a follow-up. A new type,
table or file format gets its shape first (`principles:foundational-thinking`).

## Names

- A name says what the thing is for: `elapsed_days`, not `d`. A good name
  removes the need for a comment.
- One word per concept across the code base: not `fetch` here and `get`
  there for the same act.
- Length follows scope: a loop index may be short; a module-level name is
  long enough to read without its definition.

## Functions

- A function does one thing, and its statements sit at one level of
  abstraction. If you can name a part of it as a separate step, it may be one.
- Few arguments. A boolean flag argument means two functions: split them.
- No hidden side effects. A function either changes state (a command) or
  returns a value (a query), not both.
- Do not split for the sake of size. A deep function (a small interface over
  a lot of work) reads better than a chain of two-line helpers the reader must
  jump between.

## Comments

- Comment only what the code cannot show: why it is this way, a workaround,
  a limit set outside the code, a warning. Never restate the code; rename
  instead.
- Delete stale comments and commented-out code. Git keeps the history.

## Errors

- Raise exceptions with their cause, not error codes. Never swallow one.
- Do not return null (`None`) where the caller expects a value, and do not
  pass one in: return an empty collection, raise, or use an explicit optional
  type the caller must check.
- Keep error handling apart from the main flow, so the main flow reads
  straight through.

## Boundaries

- Wrap a third-party library behind an interface of your own where its terms
  would otherwise spread through the code, or where it is likely to change.
- Pin its behaviour you rely on with small learning tests; an upgrade that
  breaks them tells you first.
- Humble object: at a boundary that is hard to test (UI, database, network,
  processes), move the logic into code you can test alone, and leave the
  boundary layer too thin to need tests.

## Objects and data

- An object hides its data and exposes behaviour; a data structure exposes
  data and has no behaviour. Do not build half of each.
- Talk to your neighbours, not theirs: avoid `a.b().c().do()` chains that tie
  the caller to the shape of objects it does not own.

## Classes and modules

- One reason to change (single responsibility). If you describe it with
  "and", it is probably two.
- High cohesion: most methods use most of the fields. A group of methods
  sharing a subset of fields is a class trying to get out.

## Tests

- Test code is held to the same standard as production code.
- One concept per test, through the public interface; a refactor of
  internals must not break it.
- Self-contained: a test does not read repository documents or the text of
  source files, does not depend on git history, does not import from another
  test module, does not depend on the order of other tests or the state they
  leave, and its failure message makes sense without an outside document.
- Fast, repeatable in any environment, and it decides pass or fail by itself.

## Simple design

In order of priority:

1. All tests pass.
2. No duplication of knowledge. Wait for the third copy before you extract:
   the wrong abstraction costs more than duplication.
3. The code states its intent.
4. As few classes and functions as the first three allow.

## Credit

Adapted, in our own words, from Robert C. Martin's *Clean Code* (2008) and,
for the humble object, *Clean Architecture* (2017). Two of the book's rules
are replaced: very small functions (see deep functions above) and passing
state through fields to cut arguments, which hides where data comes from.
