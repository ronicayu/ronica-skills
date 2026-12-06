---
name: principle-make-operations-idempotent
description: "Apply when you write or design a command, migration, lifecycle step, job or processing loop that changes state and can be retried, resumed or interrupted. It must reach the same end state however many times it runs and wherever the last run stopped."
disable-model-invocation: true
---

# Make operations idempotent

- **Work from the state that exists.** Read the current state, compare it to the
  goal, and apply only the difference. Never derive a step from what the last
  run meant to do.
- **Leftovers are recognisable.** A lock, temporary file, half-written record or
  claimed job that a run leaves behind must look stale to the next run, by
  evidence that holds wherever that run stopped (an owner pid that is gone, an
  expired lease, a missing marker). Write to a temporary path and rename it
  into place.
- **The test:** run it twice; stop it at each step and run it again. If the end
  state depends on what was left behind, add a reconciliation step. Cover the
  second run in a test.
