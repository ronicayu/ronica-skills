# Retro

**A mistake that happens twice gets an enforcer.** Run this when the operator asks for a retro. You read the recorded mistakes of a
period, group them by judgement, and propose one enforcer for each repeated mistake at the strongest level that works (principle
`encode-lessons-in-structure`). The owner approves one batch of cards, and each approved card becomes one task.

1. **Drain.** Run `"${CLAUDE_PLUGIN_ROOT}/scripts/run" record`. Take the period from the operator, else the last 30 days.
2. **Read the rows** of the period: the failed verdicts (kind `verify`), the worker reports with status `ISSUES` (kind `task`), and the operator's steers.

   ```
   "${CLAUDE_PLUGIN_ROOT}/scripts/tg" --project <project> --json result ls | python3 -c '
   import json, sys
   for r in json.load(sys.stdin):
       if r["at"] >= sys.argv[1] and (r["status"] == "ISSUES" and r["kind"] in ("verify", "task") or r["kind"] == "steer" and r["author"] == "operator"):
           print("== row", r["id"], "task", r["task_id"], r["kind"], "by", r["author"], r["at"][:10], r["title"])
           print(r["body"][:1500])' <YYYY-MM-DD>
   ```

   When a group needs the role, verify kind or risk of its tasks, read the meta with
   `"${CLAUDE_PLUGIN_ROOT}/scripts/tg" --project <project> --json ls --type task --status open in_progress done dropped` (without
   `--status` it leaves out the tasks that are done). All rows of one task:
   `"${CLAUDE_PLUGIN_ROOT}/scripts/tg" --project <project> result ls <task>`.
3. **Group and propose.** A group is the same mistake in 2 or more tasks. Two failures of one task are a premise question (run
   playbook, `premise-hint`), not a group. Skip work that was found and is not an agent error. Order by how often it happened and
   what it cost, and take at most 5. For each, pick the strongest level: structure (a type, data shape, API or boundary that makes
   the mistake impossible), else a check (a test, a lint whose message names the fix, a `[report] checks` or `checks_by_kind`
   command, a Check in the verify skill), else a project role line (`extends:`), else a standing order. When an enforcer exists and
   the mistake came back, go one level higher. Write one line on why each higher level fails. A fix that belongs in the plugin
   becomes a task that drafts an agentic-team issue: you never edit the plugin from a project.
4. **Cards, one batch.** First ask the advisor about the batch (point 4, run playbook), and change a card it faults. For each proposal
   add its task: `"${CLAUDE_PLUGIN_ROOT}/scripts/run" add "retro: <the mistake>" --independent "retro proposal"` (with `--meta
   risk=high` when the enforcer can block work). Then add its card, which blocks that task: `"${CLAUDE_PLUGIN_ROOT}/scripts/run"
   add "<the question, in Chinese>" --type decision --meta decider=operator --option A="<level>: <enforcer>" --option B="standing
   order only" --option C="decline" --recommend A --default A --long-term "A, because structure or a check fails every time; a
   standing order works only when read" --due-at <now + 3 days> --context-file <file> --blocks <the task id>`. The context is in
   Chinese: 2 or 3 rows, the proposal, why the higher levels fail, the cost, and that a check blocks from its merge.
5. **One task for each approved card**, started by you when the answer unblocks it. Set its notes with `tg edit` first. ACCEPTANCE:
   the enforcer; and "fails on the past case of row <id> (a fixture, an old commit or recorded text) and passes at the head", with
   both outputs under `Evidence:`. For answer B, add the standing order yourself. For answers B and C,
   end the task: `"${CLAUDE_PLUGIN_ROOT}/scripts/run" drop <id> --why "<the answer>"`.
6. **Prune the standing orders** (`${CLAUDE_PLUGIN_ROOT}/skills/standing-orders/SKILL.md`). Read `.agentic-team/standing-orders.md` and
   run `"${CLAUDE_PLUGIN_ROOT}/scripts/config" check`. Delete each order that is stale, repeats `agents/worker.md`, a role or the
   config, or is now enforced by a check. Give each kept order its scope, source and date.
7. **Report** the groups, the proposals, the card outcomes and the removed orders in the next report.
