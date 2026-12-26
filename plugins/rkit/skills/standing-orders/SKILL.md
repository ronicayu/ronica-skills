---
name: standing-orders
description: "Use whenever you add, edit or prune a standing order in .agentic-team/standing-orders.md: the line format, its scope, and the rules that keep the file short."
disable-model-invocation: true
---

# Standing orders

Add an order only when nothing stronger fits: apply `rkit:principle-encode-lessons-in-structure` first (structure, a check, then a role or worker rule). Never repeat `agents/worker.md`, a role or the config: a duplicate goes stale, and a stale order wins.

One line for each order:

`N. [scope] <imperative>, because <reason>. (<source>, <YYYY-MM-DD>)`

- **scope**: `all`, `code`, `design-doc`, `schema`, `paths:<glob>[,<glob>]` or `role:<name>`. A brief gets only the orders that match its verify kind, its SCOPE paths and its role. A line with no scope applies to every brief.
- **source**: `operator`, or `retro` with the row that shows the mistake (`retro #412`).
- One rule for each order, and no two orders that conflict.
- No history or narrative in an order. A decision goes in its decision record. A directive for the Manager alone goes in `manager-orders.md`, never in a brief.
- A replacement deletes the old order. Never write "supersedes". A retired number is not reused.
- Prune at every retro: remove each order that is stale, duplicated, or now enforced by a check, and list the removals in the retro report.
- Budget: the orders that apply to one brief stay under about 40 lines. `config.py check` warns above that.
- `STOP:` and `MERGE:` lines keep their meaning and stay unscoped.
