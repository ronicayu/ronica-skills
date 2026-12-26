---
name: principle-clean-code
description: "Use when you write or review code that adds comments, handles errors or fallbacks, puts logic behind a database, network or UI boundary, or adds tests. Avoid what makes code harder to read later: comments that point into the work process (spec sections, decision ids, review rounds) or narrate history and steps, errors hidden behind broad catches or defaults, tests tied to internals or to the repository, and rules buried in a boundary layer that only a fake can test."
disable-model-invocation: true
---

# Clean code

Code is read far more often than it is written, by people who never saw
your brief. These rules target what most often makes it harder to read.

## Comments

A comment must stand on its own for a reader who has only the code. Keep it
only if deleting it would let that reader misread or break the code. Then say
why, in full words: a reason the code cannot show, a workaround, a limit set
outside the code.

Do not write:

- **Pointers into the work process**: spec sections (`§4.1`), decision ids
  (`D-514-3`), acceptance criteria (`AC-5`), plan rows, review rounds or
  findings, task numbers, names of people or agent roles, "per the spec",
  in comments and in test names (`test_ac1_window`).
  Your brief is not in the reader's hands, and those documents move or go.
  If the reason matters, write the reason itself. A regression test may add
  an issue number after a reason that stands without it.
- **History**: "fixed", "was X, now Y", "changed to", "no longer", "new".
  The code says what is; git says what was.
- **Narration**: a line per step that says what the next lines do
  (`# Load the file`, `# Return the result`), or a docstring that repeats
  the signature.
- **Banners and dividers**: `# ---------`, `# ==== Helpers ====`.
- **Commented-out code**: git keeps it.

## Errors

- Let an error surface, with its cause. Catch only an error you can handle
  here, and only that type: no bare or broad `except`, no `catch (e) {}`.
- Do not hide a failure behind a default: returning `None`, `[]`, `0`, `""`
  or `False` on error makes the caller unable to tell failure from a real
  empty result. Raise, or return an explicit result type the caller must
  check.
- No fallback path for a case nobody asked for. A fallback is a second code
  path to keep correct.

## Tests

- Test behaviour through the public interface of the module that owns it, at
  the lowest level that can show it. The entry point of the whole system is
  the right place only for a flow. Do not mock your own private functions or
  assert on call order or internal state: a refactor of internals must not
  break the test.
- Self-contained: a test does not read repository documents or the text of
  source files, does not depend on git history, does not import from another
  test module, and does not depend on the order or leftovers of other tests.
  Its failure message makes sense without an outside document.

## Boundaries

- At a boundary that is hard to test (database, network, processes, UI),
  move the rules into plain functions that take data and return data, and
  keep the boundary layer thin: fetch, call the rules, write, respond.
- Test the rules on those functions directly. Tests that go through the
  boundary only check the wiring, one per outcome; a stand-in that matches
  on SQL text or call order breaks as soon as the query is reworded.

## Credit

Draws on Robert C. Martin's *Clean Code* and, for the boundaries (a humble
object), *Clean Architecture*, restated in our own words and narrowed to what
models still get wrong. The comment rules come from comments
removed in clean-ups of real projects; the rest of the book is what models
already do by default.
