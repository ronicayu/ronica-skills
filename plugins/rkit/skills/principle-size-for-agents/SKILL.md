---
name: principle-size-for-agents
description: "Use when you split work into tasks, estimate one, or judge a plan: size each task by what an agent can finish and prove in one attempt, not by what a person could do in a day."
disable-model-invocation: true
---

# Size tasks for agents

A task is one outcome that one agent session can finish and prove in one
attempt. How long a person would need, and how a team would divide it, say
nothing about that.

## Default to one task

An agent reads a large code area in minutes, writes across many files and
layers, and writes tests with the change. Keep together what ships and is
checked together: interface, implementation, callers, tests and docs. Do not
split by layer, file, job title or working day.

Each task also has a fixed cost: a brief, a fresh session that reads the code
again, a verification and a merge. A task smaller than that cost belongs in its
neighbour.

## Split only at a real boundary

- **Proof.** A part can be checked alone, and later work depends on its being
  right.
- **Decision.** Someone must answer before the rest can go on.
- **One-way door.** The irreversible step gets its own task and check.
- **Parallel.** The parts write different files and can run at once.
- **Waiting.** Something outside must happen: a CI run on the target branch, a
  deploy, a soak, an approval.
- **Context.** The work does not fit one session: a sweep too large to hold,
  or two unrelated areas.

Name the boundary for each split. When you cannot, merge the parts.

## Where an agent is weaker than a person

An agent forgets everything between sessions and cannot see what it cannot run.
So each task needs:

- its context written down, not assumed;
- a check the agent can run itself. A result only a person can judge (looks,
  taste, a physical device) is a decision, not part of the task;
- access to what it touches. A step that needs credentials or a machine the
  agent lacks is the operator's.

## Estimate

Estimate the agent's own hours, from finished tasks when there are any. A
person's estimate is usually far too high. Waiting time is not work time.
