# Plan

**You own the execution plan, never the work.** Use Taskgraph's planning
guidance for structure, dependencies, dates, and critical path. This playbook
adds what Taskgraph cannot decide.

1. **Check what exists.** List every task in the project with its status.
   Reuse or update an existing task. Never create a duplicate.
2. **Scope each implementation task in Taskgraph.** Taskgraph holds the task
   content; `run.py` only copies it. Fix the task, never the brief.
   **A task that will not launch soon gets a skeleton:** the title, the why
   sentence, goal-level `- [ ]` lines, dependencies, estimate, risk and tier. No
   SCOPE, VERIFY, line numbers, counts or commit ids: they go stale before the
   launch. Fill them in on the current base when the task's dependencies are merged
   and a slot is about to free up. Until then `record` lists the task under
   `needs-refine`, and `launch` refuses it. A task that launches next gets all of:
   - notes: a sentence on why the task is needed, then its acceptance
     criteria as `- [ ]` items or an `Exit test:` line, one checkable
     criterion per item;
     a sweep task names its codemod or script in ACCEPTANCE, with a rerun that finds
     nothing left;
   - `--meta scope="<paths it may write; paths it may not>"`;
   - `--meta verify="<exact commands or checks>"`;
   - `--meta estimate=<hours>`. The worker's timebox is twice the estimate;
   - `--meta slug=<english-words> branch_type=<feat|fix|docs|refactor|chore|...>` if `[merge] branch`
     has `{slug}` or `{type}`, or `neutral_requests` is on: they name the branch;
   - `--priority P0|P1|P2|P3` (optional; P0 is the highest, no priority is the
     default). `record` lists ready tasks in priority order, then by id. Never
     pass it with `--meta`;
   - `--meta role=<name>`: run `"${CLAUDE_PLUGIN_ROOT}/scripts/run" roles` once while
     planning and pick the role whose `fits` matches the task. Set `tier` or
     `verify_kind` only to depart from the role's defaults. A task that needs two
     roles is two tasks. No role is fine for work no role fits.
   - `--meta tier=<mechanical|implementation|judgement|override key>`;
   - `--meta risk=low|high`. Use `high` when the task crosses a one-way door
     (`rkit:principle-one-way-door`; advisor point 3, run playbook), when a check is expensive or needs
     judgement, when other work builds on the output, or when readers rely on it;
   - `--meta verify_mode=ci:<workflow>` when CI on the pushed branch is the
     right verifier (GitLab: `ci:pipeline` or `ci:<job>`); needs
     `merge.mode = "pr"`. Default: a verifier session.
   - `--meta asks=<n>` (optional): how many questions the worker may ask the Manager in one
     attempt. `0` forbids asks, as for a mechanical sweep (the mechanical tier defaults to 0);
     unset takes `[messaging] asks_per_attempt` (3).
   - `--meta verify_kind=code|schema|design-doc` (default: the config's
     `verify.kind`, else `code`). `schema`: a data model, DDL or migration; the
     verifier recomputes numbers and runs the DDL. `design-doc`: an ADR, RFC or
     architecture document; the verifier checks sources, completeness and
     contradictions. A `design-doc` task's
     ACCEPTANCE lists the full template in round 1, unless its role names its own structure
     (`product-manager`, `ux-designer`): the problem statement with measurable
     outcomes, ranked quality goals, options with "do nothing" and why each lost, the
     rejected alternative of each decision, failure modes (half-migrated, rolled back),
     migration steps, and a closed checklist for the coders who follow. The checklist
     refers to no git-ignored scratch file; census scripts go into the repository.
   **With workflows on** (`[workflow_policy] enabled = true`): create the work as
   `${CLAUDE_PLUGIN_ROOT}/playbooks/workflows.md` says, not as one task per stage.
3. **Separate shared writes.** First try to give each task its own files. When
   tasks must write the same file or area, record the order as a dependency.
   Tasks that every later task needs (shared types, the test harness, CI) go
   first (`rkit:principle-foundational-thinking`).
   Record only a dependency that is real. Size tasks for agents, not people
   (`rkit:principle-size-for-agents`); split one that is too large to
   finish in one attempt (every slot busy: the run playbook, step 4).
   Settle both when you create the task, with `run.py add "<title>" ...`
   (`"${CLAUDE_PLUGIN_ROOT}/scripts/run" add`): it takes the options of `tg add`,
   needs `--depends`, `--blocks` or `--independent "<reason>"`, and lists the open
   tasks that may be related, with the reason (same SCOPE path, same issue or
   request, similar title). Read the list; a candidate shown as `not linked` is
   one you may have missed. Never create a task with `tg add`.
4. **Relay context through dependencies.** A task that needs an upstream
   result depends on that task. The brief pastes the upstream result.
   A task that builds on code in an open request or another task's branch
   depends on that task too. Look the other way as well: which existing tasks
   must come after the new one (they read its output or write after it)? Name
   them with `--blocks`. The dependency check (the run
   playbook, step 4) finds one that you missed; it does not replace this step.
5. **Ask through decisions.** A question only the operator can answer is a
   `decision` node, written as Escalation in the Manager index says.
6. **Size the plan.** Show the operator a short plan before you add more than
   three tasks. For work the operator already asked for, add one or two tasks
   without asking again.
7. **Re-plan on evidence.** When a report changes scope, assumptions, or
   dependencies, update Taskgraph first, then continue. A started task's brief stays
   frozen (Task rules in the Manager index).

**Reply:** tasks added or changed, the critical path, and the first tasks you
will launch, with tier and risk for each.
