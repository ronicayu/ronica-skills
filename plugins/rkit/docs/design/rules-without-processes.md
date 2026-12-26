# Design: rules that run without processes

Status: accepted direction, 2026-12-25; the split into modules (section 4) accepted 2026-12-26. The steps in section 6 carry it out.

## 1. Decision

Each command's rules move out of `run.py` into modules that reach nothing outside themselves. A rule is a plain function. Everything
it needs from the world, and everything it does to it, goes through one argument, `ops`: an object with methods named for the domain
(`ops.same_change(old, new)`, `ops.say(event, ...)`, `ops.host_merge(number, method, head)`). In the module of the command the object is the shell: its methods
call git, the code host, `claude` and the Board, as the code does today. In a rule test the object is a script: it gives prepared
answers and records what the rule did, so the test starts no process.

```mermaid
flowchart LR
  C[cmd_*: locks, settle] --> R[rule function]
  R -->|ops.method| S[Shell of the command: git, host.py, claude, Board]
  T[rule test] --> R
  R -.->|ops.method| P[Script in tests: answers, record of acts]
  K[contract tests] --> S
```

Rules that need no step stay plain functions over values, as in `merge_rules.py`. Real git is tested once for each shell method, not
once for each rule.

## 2. How the code was shaped at the start

`run.py` has 729 top-level functions, and 454 take `run`. 117 functions call git, `claude` or the host directly, and 55 of those also
print an event or refuse. 283 functions (2,391 lines) already reach no I/O, but they live in `run.py`.

| Command | Shape | How mixed |
| --- | --- | --- |
| `cmd_launch` | About 20 refusals with git reads between them, then the commit of a dirty worktree, `restack`, `mark_launching`, `start_worker` | High: the mode depends on git reads, and the brief is rendered again when an effect moves the base |
| `cmd_record` | A lock and a re-read per task, then `record_in_progress` (16 events, no direct git) or `record_closed` | Medium: salvage, stop and delivery change the rows that the choice depends on |
| `cmd_close` | `choose_verdict`, verdict row, meta, `stop_live`, then `publish` or `merge_branch` | High in `publish`: each push result selects the next step |
| `cmd_pr_merge` | Checks, `check_members`, mark, `try_merge`, unmark | Low in the command, high in `check_members` |
| `start_round` | 26 refusals, every check before the first write, then the launch tail | Medium: the gate is already apart from the effects |

`pr_status` shows the pattern. It is a table over `host.PR` and the task's meta, but it reads on demand: the hold, the check for a
rebase by someone else, and the blockers are read only in the case that needs them. Those reads fetch, call the host and print.
Reading them all first would change behaviour.

What the tests assert, from 40 tests of each class read by hand:

| Class | Only a rule | A rule and one general effect | A real git, host or process effect |
| --- | --- | --- | --- |
| PrTest | 18 | 6 | 16 |
| RunTest | 20 | 10 | 10 |

- A rule: the text of an event or its next step, a refusal, the text of a brief.
- A real effect: a rebase, a squash that is recognised, a push with a lease, the removal of a worktree.
- 128 tests carry `@both_hosts`, so each one runs twice. `run.py` branches on the kind of host in two places, and `tests/test_host.py`
  covers both dialects without a process.
- The fake `claude`, `gh`, `glab` and `docker` are Python scripts, so each call of a fake starts an interpreter.

## 3. Options

| | A: gather, decide, apply | B: a fake git in memory | C: predicates only | D: rules yield operations | **E: rules call `ops`** |
| --- | --- | --- | --- | --- | --- |
| Processes left in a moved test | None | None | None, for the few rules that are predicates | None | None |
| Bugs the new tests miss | Wrong gathering, wrong apply | Every difference between the fake and git: patch identity, `merge-tree`, leases, worktree locks | Order, retry, which step follows | A wrong answer from a shell method | A wrong answer from a shell method |
| Change to `run.py` | Large: reads on demand and steps that depend on an outcome split each command into many pairs | Medium, and a second git to maintain | Small | Medium: `x = run.git(...)` becomes `x = yield SameHead(...)`, plus a driver | Medium: `x = run.git(...)` becomes `x = ops.same_change(...)` |
| In steps | Per command | All git calls of a flow at once | Yes | Per function | Per function |

**E, with C for tables and texts.**

- A fits a command with one decision. `publish`, `host_catch_up` and `cmd_launch` have several, each after an effect.
- B is rejected for git: the effect tests of PrTest check exactly what a fake git would have to imitate.
- D and E give the same tests and keep the order of statements, which is what "behaviour must not change" needs. E is chosen
  because it needs no driver: a rule is an ordinary call, an exception travels as it does today, and a traceback shows the rule and
  the shell method. D's gain, that a rule module cannot reach I/O by construction, E gets from the import check of section 4.

The cost of D and E is that a test names the answers a rule asks for. The methods of `ops` are therefore named for the domain and
never for a git command, so a change of git technique changes no rule test.

## 4. Modules and types

| File | Holds |
| --- | --- |
| `lifecycle.py` | `TRANSITIONS`, `stored_phase`, `next_phase`, `derive_phase`, the readers of rows and verdicts, `redo_text`, `conflict_next`, `decision_text` |
| `request_rules.py` | The rules of `pr_status`, `publish`, catch-up, pushes, `pr-merge` |
| `close_rules.py` | The choice of a verdict, no-change, the local merge, holds |
| `record_rules.py` | `record_in_progress`, `record_closed`, `settle_phase` |
| `launch_rules.py` | The gates and modes of launch and round, what a launch mark settles to |
| `verify_rules.py`, `delivery_rules.py` | `verify` and `revise`; the message thread of a task |
| `decision_rules.py` | The fields, answers, state and default of a decision |
| `add_rules.py`, `stage_rules.py`, `adjust_rules.py` | `add` and `--workflow`; the stages of an instance; the changes to one in flight |
| `ending_rules.py`, `cleanup_rules.py` | `abandon`, `drop`, the stop of an escalation; what `cleanup` may remove |
| `report_rules.py`, `status_rules.py` | `check-report`; what `status` and `notify-queue` show |
| `clock.py`, `vocabulary.py` | Times; the words that several modules accept |
| `briefs.py` | `render` over a `BriefFacts` value |
| `run.py` | The parser, the table of commands, `main` |
| 32 modules behind `run.py` | `Run`, the shell classes, the commands and their helpers, in layers |

The [architecture guide](../architecture.md#modules-behind-runpy) draws the layers. The split was a move: a script compared each of the
754 top-level definitions before and after it. Two knots had to be untied first:

- **The shells.** `VerifyShell`, `RequestShell` and `RecordShell` built each other to reach one method, which tied 32 functions into a cycle.
  What they shared is now in small classes that each extends: `TaskShell`, `CheckShell`, `SalvageShell`, `HoldShell`. One question
  has one name in every Protocol that asks it, so one method answers it.
- **The orders.** `Run.orders()` read the owner's decisions, so the base needed a module far above it. `standing_orders.current_orders(run)`
  replaced it, and `runtime.stop_order(run)` reads the STOP line alone.

Limits, each held by a test:

- `run.py` holds `build_parser`, `execute` and `main`, and no other function.
- A module behind `run.py` imports only modules before it in `LAYERS`, and no other script imports one, except the two uses that
  `tests/test_layers.py` names.
- A function rebinds (`global`) only a name of its own module, and no module imports such a name by value.
- No rules module and no module behind `run.py` above 900 lines.
- No two functions of the scripts with the same code, except the groups that `tests/test_duplicates.py` lists with their reason.
- An alias of a rules module stands for one module in every file. The check that a shell method prints nothing of its own follows
  the aliases, and it was blind to two modules while they shared one.
- A rules module imports none of `run`, `board`, `host` (except its value types), `subprocess`, `os`, `socket`, and has no parameter
  named `run`.

Inputs of a rule:

- **`task`**: the plain dict of today.
- **`host.PR`**: unchanged.
- **A context value** per family, frozen, filled once from the config, the orders and the host class. For requests:
  `remote, method, catch_up, rules_on, stop, may_merge, pr_manager_merges, rounds_cap`, and `label(number)` as text.
- **`ops`**: one class per family, declared as a `typing.Protocol` in the rules module. Three kinds of method:

| Kind | Examples | Returns |
| --- | --- | --- |
| Ask | `landed_in_batch(p)`, `hold(head, target)`, `same_change(old, new)`, `blockers(number)`, `read_request(number)` | a value |
| Act with a result | `host_merge(number, method, head)`, `push(branch, to, expect, head)`, `rebase(onto, base)` | a small result type |
| Act | `say(event, detail, next)`, `write(meta, unset)`, `mark_merged(by, pushed, landed)`, `cleanup()` | nothing |

How today's guarantees carry over:

- **Failures.** A shell method raises what the code raises today. `Refused` moves to `lifecycle.py`, and a rule may raise it at any point.
- **A read after a write.** `ops.write` changes the `task` dict that the rule holds, in the shell and in the script alike. A rule
  keeps no answer across an act that can change it: it asks again.
- **The Board.** Shell methods keep calling `effect()`, so the points where writes are sent do not move. A restart after a
  `Conflict` calls the rule again from the start, as today.
- **Guarded keys.** `ops.write` refuses the Board's guarded keys. For those the rule calls an act of the shell, which builds the
  value from the Board's newest copy.
- **A launch that stopped halfway.** `mark_launching` stays the last write sent before the session starts. What a mark settles to
  becomes a rule over the mark, its age, the sessions that match and the row ids.

## 5. Tests

A new test is a flow test (a whole command on a real repository) only if it proves one of these:

1. The wiring of the command on its main path.
2. A crash or a conflict between two real effects.
3. A lock, or two processes at once.
4. An outcome that depends on several real git operations together.

A rule is proved by a rule case, without a process.

A rule case names a situation, the answers and every call expected, asks and acts in one list:

```python
def test_a_refused_merge_takes_the_mark_off(self):
    log = self.judge(pr(), orders=orders(), host_merge=(False, "not mergeable"), read_request=pr())
    self.assertEqual(log, [ORDERS, ORDERS, ("mark_merge", HEAD, "manager"), ("host_merge", 7, "squash", HEAD), ("read_request", 7),
                           ("write", {"unset": ("merge_requested",)}), ("say", "merge-failed", "PR #7: not mergeable", "fix the cause ...")])
```

`Script` checks the signature of each call, mirrors on the task what an act writes, and fails on an ask with no answer and on an
answer that nothing asked for. Texts are compared in full where the flow test did so.

**The reduction of the old flow tests.** The old flow tests were cut in one pass, by measurement. The part of the code that
is not in a rules module (`run.py`, `board.py`, `host.py`, `merge_rules.py`, the other scripts and `tg` as the tests call it)
was measured for each test, with branch coverage. A flow test stays when one of these holds:

- It starts `run.py` or another script as a process, or uses a thread, a signal, a lock or a sleep. These were not analysed.
- It runs on both hosts, checks the process budget, or is newer than the in-process fakes.
- It is needed so that each branch arc is run by two kept flow tests where two ran it before, and by one where one did.
- It is needed so that each event name and each step between phases still comes from a kept test.
- A sampled mutant was caught by it and by no kept test.

The mutants change one place each: a condition is negated, a call is dropped, two arguments change places, or a text changes.
Each mutant ran against the kept tests and the rule tests that run its line, and then against the deleted tests that run it. A
deleted test that caught a mutant went back. A second sample, drawn after that, measured what is still missed:

| Sample | Mutants outside the rules modules | Caught by all tests | Of those, only by a deleted test | Mutants in the rules modules | Of those caught, only by a deleted test |
| --- | --- | --- | --- | --- | --- |
| First | 480 | 405 | 9 | 230 | 0 |
| Second | 300 | 245 | 4 | 60 | 0 |

All 13 tests found this way are kept. The second sample says that about 2 in 100 mutants that the old tests caught outside the
rules modules could pass the kept tests before that sample's own 4 went back, and fewer now. The proof has these limits:

- Coverage and mutants see what a test runs and what its mutant breaks. A fault that needs a certain order or a certain value
  on a line that other tests run is not in them.
- A line that very many tests run had its mutants tried on at most 150 kept and 150 deleted tests.
- Tests that run a process were not measured, so no deletion relies on them.

**The second reduction.** After the rules of decisions, stages, stage changes, cleanup, reports and status moved to rules
modules, the same method ran again on the 856 flow tests that were left. 221 went and 635 stay. The kept tests run every branch
arc outside the rules modules that the 856 ran. "Caught" here means by a kept or by a deleted test:

| Sample | Mutants outside the rules modules | Caught | Of those, not by a kept test | Mutants in the rules modules | Caught | Of those, not by a kept test |
| --- | --- | --- | --- | --- | --- | --- |
| First | 420 | 317 | 7 | 200 | 195 | 1 |
| Second | 300 | 232 | 6 | 60 | 58 | 0 |

The 14 tests found this way stay. The second sample says that 3 in 100 caught mutants could pass the kept tests before its own 6
tests went back. The limits above hold here too. One mutant of the first sample ran out of time in a deleted test: it counts as caught.

A later deletion needs the same kind of evidence. It will not bring the CPU time down much: the flow tests that remain run a
process, or prove the wiring of a command and real git operations.

**Contract tests.** Each shell method that runs git has a test on a real repository, without Taskgraph and without a whole command:
`same_change`, for one, on a rebase, on an amended change and on a missing commit. A test compares the shell class with the Protocol,
and `Script` with the Protocol, so neither side can drift. The request shell's are in
`tests/test_request_shell.py`; `hold`, `gate`, `cleanup` and the merge record need Taskgraph, and the flow tests cover them. Host answers come through the parsers that `test_host.py` covers.

## 6. Order of work

Each step moves every caller and deletes the old path. The suite is green after each one.

0. **Tests only.** Run the four fakes in the test process, the way tg runs there now; a fake that kills its caller keeps its
   process. Take `@both_hosts` off every test but the three GitLab flows, after each `self.host ==` branch is checked against
   `test_host.py`.
1. **Requests, part 1.** `lifecycle.py` as a move. Then `pr_status` becomes `request_rules.on_request` and `try_merge` becomes
   `request_rules.merge_request`, with `RequestShell` in `run.py`. Their cases leave PrTest and PhaseTest for `tests/test_request_rules.py`.
2. **Requests, part 2.** `publish`, `push_refused`, `push_over_foreign`, `rebase_branch`, `host_catch_up`, `take_host_head`,
   `accept_foreign`, `restack`. The git facts (`stale_base`, `in_target`, `same_change`) stay in the shell with contract tests.
3. **Close.** `choose_verdict`, the body of `cmd_close`, `merge_branch`, `check_hold`, `check_members`.
4. **Record.** `record_in_progress`, `record_closed`, `settle_phase`, `record_round`.
5. **Launch and round.** The gates, the choice of mode, `settle_launch`.
6. **Verify, revise, delivery of messages.**
7. **Briefs.** `BriefFacts` and `briefs.py`.

## 7. Risks

| Risk | Answer |
| --- | --- |
| A rule test repeats the implementation | A case states every call, so a rule is kept small: a typical case that needs more than six answers means the rule is split |
| `ops` grows into a second git interface | A method named for a git command is refused in review |
| A shell method hides a rule | A shell method prints no event. The ones that still do are listed in a test, and the list only gets shorter |
| A moved name breaks a patch in a test or a late import | The move of `lifecycle.py` is a commit of its own with the whole suite |
| A text changes during a move | The flow tests stay until the new cases pass and the proof of section 5 is done |

The design is looked at again if one of these happens:

- Step 1 needs a change in the order of events, the number of host calls or the points where writes are sent.
- Step 2 leaves most of PrTest's effect tests as whole commands. Then the git facts cannot be parted from the rules, and that
  family stays on real git with a cheaper set-up.
- A fault reaches use that a deleted flow test caught and the proof missed. Then deletions stop until the proof is fixed.
