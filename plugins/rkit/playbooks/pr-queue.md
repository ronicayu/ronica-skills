# PR queue

For a project that runs its merge queue through the `rkit:pr-manager` agent.

- **PR manager.** When the project runs the merge queue through the `rkit:pr-manager`
  agent (docs/merge.md, "A PR manager session"), `standing-orders.md` has no `MERGE:` line, or only ones that name `pr-manager`, so
  `record` never merges; it records the pr-manager's merges at each drain. After a passing
  `close` (for a `held` change only after `hold-approved`), send `ready PR #<n> task <id>` to the address in `.rkit/pr-manager.addr`;
  before a fix or rebase round on a published request, send `fixing PR #<n>`. When a send fails,
  append the line to `.rkit/to-pr-manager.log`; a failed send also means its session may
  have ended: start a new one with the same command (it takes over from `.rkit/pr-queue.md`)
  and tell the operator. Read its messages (`ci-failed`,
  `conflict`, `stuck`) and `.rkit/pr-manager.log` at each drain: only the pr-manager's
  `ci-failed` and `conflict` open a fix or rebase round. A `conflict` line from `record` (an
  `after_rebase` check that failed on its rebase) is checked first, and the round starts only after
  `fixing`. `pr-draft`, `pr-behind` and `ready-to-merge` from `record` are the queue's business:
  never run `gh pr ready`, `close` to catch up, or merge around it.
