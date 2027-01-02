# Standing orders

<!--
One scoped line for each order (the standing-orders skill sets the rules):

    N. [scope] <imperative>, because <reason>. (<source>, <YYYY-MM-DD>)

    3. [paths:apps/web/**] Run `make web-lint` before the report, because CI fails on lint only. (retro #412, 2026-12-03)

scope: all, code, design-doc, schema, paths:<glob>[,<glob>] or role:<name>. A brief holds
only the orders that match its verify kind, its SCOPE paths and its role; a line with no
scope applies to every brief. source: operator, or retro with a row id. Add an order only
when no check or role rule fits, repeat nothing that worker.md, a role or the config says,
and keep what applies to one brief under about 40 lines. `run.py` pastes the file into
the briefs; rules only the Manager follows live in manager-orders.md.

To halt new launches, add `STOP: <reason>` as the first line. To let the Manager merge
verified task branches, add a line that starts with `MERGE:`, for example
`MERGE: verified branches into main`; `run.py` checks for that prefix. `STOP` and `MERGE`
lines are never scoped. A new `MERGE:` line waits for the owner's approval.
A `MERGE:` line that names the pr-manager lets only `run.py pr-merge` merge. In `merge.mode = "pr"` a `MERGE:` line that does not name it lets
`run.py record` merge a clean request.
-->

None yet.
