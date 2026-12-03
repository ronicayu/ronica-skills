---
name: principle-explain-the-number
description: "Apply before you measure, and before you trust, report or act on a measured number: a speedup, a regression, a duration, a size, a count, a cost, a test or eval result. Find what limits it and rule out that it measured something else."
disable-model-invocation: true
---

# Explain the number

- **Decide first.** Before you run, name the result that would change what
  you do, and the noise floor. When the spread between runs is larger than the
  effect, the result is `no measurable difference`, not a win.
- **Ask "why not double?"** Name what bounds the number (the resource or code
  path), from a profile or counters taken during the run. A guess from reading
  the code is not a limiter.
- **Rule out the other readings.** Errors, skipped or cached work, code that
  never ran inside the timed region, a debug or untuned side, a warm cache on
  one side only, noise, a part too small to matter. Rule each out with
  evidence.
- **Keep the context with the number:** the run count, the spread (median and
  range), the limiter, and the command that produced it.
