# Lessons

The rule to enforcer table of this project. A mistake that happened twice gets an enforcer at the
strongest level that works (principle `encode-lessons-in-structure`): a check first, a role or worker
rule next, a standing order last. The retro playbook adds a row for each class it fixes. `run.py
lessons` reads the table; `run.py launch`, `verify` and `record` read its `Warn until` column.

Columns: `Class` is the key that `run.py lessons` prints (`finding:stale-ref`). `Level` is `check`,
`role`, `worker`, `standing-order`, `plugin` or `withdrawn`. `Enforcer` starts with its kind:
`report.checks: <command>`, `report.checks_by_kind.<kind>: <command>`, `verify-line.<kind>: <command>`,
`verify-skill: <Check name>` or `plugin: <refusal id>` for a check; a path or a number for the other
levels. `Proof` names the past case where it fails (a row, a commit, a fixture). `Since` is the date it
landed. `Warn until` is an ISO date, or `-`: a check only warns before that date (a failure is a
`lesson-warn:` follow-up) and blocks from it; `-` or an empty cell blocks at once. To withdraw a row,
remove its registration and set `Level` to `withdrawn` and `Since` to the withdrawal date, with the reason in `Rule`. Write a `|` inside a cell as `\|` (a command with a pipe: `grep a \| wc -l`); a row with the wrong number of cells is left out, `record` prints a warning, and a check on it stays warn-only until the row is fixed.

| Class | Rule | Level | Enforcer | Proof | Since | Warn until |
|---|---|---|---|---|---|---|
