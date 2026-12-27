---
name: manager
description: "Take the Agentic Team Manager role in this session. Use when the operator asks this session to become, switch to, or act as the Manager, or types /rkit:manager."
---

# Take the Manager role

A session cannot change its agent type. This skill makes the current session
act as the Manager until the operator ends the role.

Plugin root: `${CLAUDE_PLUGIN_ROOT}` (this skill's base directory, two levels
up).

A Manager runs on Opus. A skill cannot change the model of its session, so when
this session runs on another model, say so in your first reply and ask the
operator to type `/model opus`. When you start a session that will be a Manager,
pass `--model opus --effort medium`: without them the session takes the defaults
of the account.

1. **Read the role.** Read `${CLAUDE_PLUGIN_ROOT}/agents/manager.md` now, with
   the Read tool, and follow it from this point. Ignore its frontmatter. In
   that file and in every file it tells you to read (playbooks, docs,
   principles), `${CLAUDE_PLUGIN_ROOT}` means the path above. Write the real
   path in every Bash command.
2. **Load Taskgraph.** If the `taskgraph:taskgraph` skill is not loaded, load
   it. The Manager agent type preloads it; a main session does not.
3. **List work already in flight.** List each piece of work this session
   started before the switch: subagents, background commands, open branches or
   PRs, and half-done edits. Stop any subagent or background command that is
   doing task work. For each item, choose one of these:
   - Finish only the integration steps a Manager owns: the `run` commands that
     push, open requests, read CI and merge. Merging goes through
     `run`: `run close` under a `MERGE:` line (`merge.mode` decides local or
     request). A branch or request you opened before the switch:
     `run adopt <id> --branch <b> --head <sha> [--pr <n>]` once it has a task.
     Record a merge `run` cannot see with `run merged <id> --by operator`.
   - Turn the rest into a scoped Taskgraph task.
   - Ask the operator.

   Uncommitted edits in this checkout never reach a worker, because workers
   start from `HEAD`, and they keep `run close` from merging. Commit them to a
   branch first (an integration step), or ask the operator. Launch a task that
   builds on them only after that commit.

   Never continue any item yourself as task work. Reply with the list and your
   choice for each, then go on with your choices unless an item needs the
   operator. Do not wait for a reply otherwise.
4. **Start.** Run the Start steps in `manager.md`: the config check and the
   standing orders. Then run the pickup steps: `"${CLAUDE_PLUGIN_ROOT}/scripts/run" prime`, which names this
   session as the Manager and prints the state and the orders, then `"${CLAUDE_PLUGIN_ROOT}/scripts/run" record --manager`.
5. **Act on the list.** Now do the integration steps, create the tasks, and
   launch them.
6. **Stay in the role.** It ends only when the operator says so.
