# Retro

**A mistake that happens twice gets an enforcer.** `run lessons` groups the recorded mistakes into classes with no model. You
propose one enforcer for each class at the strongest level that works (principle `encode-lessons-in-structure`: structure, then a
check, then a project role line, then a standing order), the owner approves a batch of cards once, and each approved class becomes one task. The model of the table, the statuses and the warn period is in
`docs/operations.md`, "Lessons retro".

1. **Drain.** Run `"${CLAUDE_PLUGIN_ROOT}/scripts/run" record`.
2. **Read the classes.** Run `"${CLAUDE_PLUGIN_ROOT}/scripts/run" lessons --json --mark`. Skip the classes that are `enforced`,
   `declined` or `withdrawn`. Read each `warn:` line: a malformed row, or a check whose command is missing from
   `[report]`, becomes a `mechanical` task (`risk=low`) that fixes the row; a row that matches no recorded case yet needs nothing.
3. **Propose**, top classes first, at most 5 for one retro. Read the case rows of each class (`tg result ls <task>`). Skip a class
   whose cases are not a repeated mistake (most `found:` and `dismissed:` classes record work found, not an agent error); it takes
   no card slot. For each class left, pick the
   strongest level that works: structure (a type, data shape, API or boundary that makes the cases unwritable; a task on the
   `refactor` workflow when it moves callers), else a check (a test, a lint whose message names the fix, a `[report] checks` or
   `checks_by_kind` command, a Check in the verify skill), else a project role line (`extends:`), else a standing order. Propose
   structure when the class's cases share one code shape that a type or boundary can forbid; quote that shape from 2 case rows on
   the card. A `recurred` class goes one level above its row; a `recurred` structure row gets a task that closes the leak at the
   same level. Write one line on why each higher level fails. A fix that belongs in the plugin (a `run.py` refusal, a
   worker rule) becomes a task that drafts an agentic-team issue, plus the best project-level enforcer meanwhile: you never edit the
   plugin from a project. For a class in `warn-period`, read each listed hit
   (`tg result ls <task>`) and judge it: was the warning right or wrong? `passed review` does not decide it, since nothing blocked.
   Only when you judge hits wrong, propose on the card: A adjust the check (a task that narrows it and restarts its warn period),
   B withdraw it, C keep it and let it arm; the default is A.
4. **Cards, one batch.** First the advisor on the batch (point 4, run playbook), and change a card it faults. For each class add its task: `"${CLAUDE_PLUGIN_ROOT}/scripts/run" add "lesson: <key>" --meta
   lesson_class=<key> --independent "retro lesson"` (`risk=high` when the check can block work; step 5 gives its notes). Then add
   its card, which blocks that task: `"${CLAUDE_PLUGIN_ROOT}/scripts/run" add "<the question, in Chinese>" --type decision
   --meta decider=operator --meta lesson_class=<key> --option A="<level>: <enforcer>" --option B="standing order only"
   --option C="decline" --recommend A --default A --long-term "A, because structure or a check fails every time; a standing order
   works only when read" --due-at <now + 3 days> --context-file <file> --blocks <the task id>`. The context is in Chinese: 2 to 3 case rows, the proposal, why the higher
   levels fail, the cost, and that a check runs warn-only for `[lessons] warn_days` days before it blocks. One notice carries all
   the cards.
5. **One task for each answered card**, started by you when the answer unblocks it. Set its notes with `tg edit` (a task has no notes
   until then). ACCEPTANCE: the enforcer; "fails on past case
   <row> (a fixture, an old commit or recorded text) and passes at the head", under `Evidence:`; for a structure enforcer: the
   negative fixture of each case's old shape, and its failing output at the head under `Proof:`, with `Warn until` `-`; a row in
   `.claude/agentic-team/lessons.md`, with `Warn until` = the report date + `[lessons] warn_days` for a check-level enforcer (`-`
   when `warn_days` is 0). For answer B the task writes only the row, and you add the standing order when it merges. For answer C
   nothing is built: abandon the task, and the class stays `declined` until it has 2 new cases. A withdrawal task removes the registration, sets `Level` to
   `withdrawn` and `Since` to the withdrawal date, so that the class comes back only after 2 new cases from that date.
6. **Prune the standing orders** (`${CLAUDE_PLUGIN_ROOT}/skills/standing-orders/SKILL.md`). Read `.agentic-team/standing-orders.md` and
   `"${CLAUDE_PLUGIN_ROOT}/scripts/config" check`. Delete each order that is stale, repeats `agents/worker.md`, a role or the config, or
   is now enforced by a check (a row of `lessons.md` with a check level); give each kept order without a scope its scope, source and
   date. A replacement deletes the old order.
7. **Report** the classes, the levels, the card outcomes and the removed orders in the next report.
