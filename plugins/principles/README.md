# principles

Sixteen short principles for engineering judgment behind one skill, `principles`, and a second skill, `project-foundation`, that starts a repository.

`principles` is an index: it says which principle fits which situation, and Claude reads only those files. Claude loads it by itself when a situation comes up or when an instruction names `principles:<name>`. You can call it as `/principles`, or with a name: `/principles prove-it-works`. [agentic-team](../agentic-team) depends on this plugin, and its roles and briefs name the principles that a task needs.

| Principle | Use it to |
|-------|-----------|
| `prove-it-works` | Check the real artifact before you call anything done; a proxy or a self-report is not proof. |
| `explain-the-number` | Name what limits a measured number, and rule out that it measured something else, before you trust it. |
| `long-term-right` | Pick the option that is right over years, and say what it costs now. |
| `one-way-door` | Classify a change as a two-way door (pass now, roll back cheaply) or a one-way door (prove it holds over time first). |
| `redesign-from-first-principles` | When a requirement lands on an existing design, design as if it had been known from the start, then deliver in steps. |
| `foundational-thinking` | Settle the data shape and isolate shared state before you write logic. |
| `make-operations-idempotent` | Make a retried or interrupted operation reach the same end state. |
| `clean-code` | Keep the work process out of comments, never hide errors, keep tests off internals, and keep boundary layers thin. |
| `exhaust-the-design-space` | Prototype 2 or 3 designs that differ in kind before you commit when no precedent exists. |
| `attack-the-premise` | When a second fix fails the same check, name and test what both fixes assumed before a third. |
| `encode-lessons-in-structure` | When a mistake recurs, enforce the lesson in structure or a check, not in text. |
| `no-compat-layers` | When code replaces an API, move every caller and delete the old one; no shims unless outside users depend on it. |
| `decision-forks` | Classify a question as observe, investigate or ask before you ask the user. |
| `blast-radius` | Find what a change breaks outside its diff and prove the one fact it is safe because of. |
| `why` | Answer from the commit and PR record before you change or remove code that looks wrong. |
| `how` | Build the mental model of a large unfamiliar area with one read-only subagent. |

The skill `project-foundation` starts a repository with a half-page design, layers, one check command and CI, and proves that each check refuses bad code. It has a tested set for Python and TypeScript.

## Install

```text
/plugin install principles@ronica-skills
```

Installing agentic-team installs this plugin too.

## Credit

`prove-it-works`, `explain-the-number`, `foundational-thinking`, `make-operations-idempotent`, `exhaust-the-design-space`, `redesign-from-first-principles`, `blast-radius`, `attack-the-premise`, `encode-lessons-in-structure`, `no-compat-layers`, `why` and `how` adapt rules from poteto's pstack plugin (Lauren Tan, MIT). `clean-code` restates, in its own words, rules from Robert C. Martin's *Clean Code* and *Clean Architecture*.
