# Foundational thinking

- **Shape before logic.** Define the core types first. For each, list who
  reads and writes it, how often, and in what order; pick the structure that
  fits the dominant path. When the shape is right, the logic is short. Remove
  repetition in the structure, not in every line.
- **Shared state.** Before two actors (sessions, processes, requests, retries)
  share state, ask what happens if the other one changes it at the same time.
  If the answer is not "nothing", isolate it: one owner, a lock or lease, or a
  copy. A lifecycle or protocol with several actors is worth a model check
  (a TLA+ model, or a statechart).
- **Scaffold first.** Plan what every later task needs (shared types, the test
  harness, CI) as the first tasks, with the rest depending on them. Delete dead
  code before you build on it.
