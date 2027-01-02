#!/usr/bin/env python3
"""Run the Agentic Team workflow: one command per state change.

Usage:
    run.py [--root DIR] [--tg PATH] [--run-dir DIR] [--json] <command> ...

    add "<title>"  create a task and settle its dependencies in the same call:
                   --depends/--blocks, or --independent "<reason>"; lists the
                   open tasks that may be related
    launch <id>    render the brief, create the task worktree at the base (or
                   continue in it), start the worker, record the start
    adopt <id>     bring a branch started outside run.py under the Manager
    verify <id>    start a verifier session, in a worktree at the commit, for a
                   PASS result, or find the CI run on the pushed branch
                   (verify_mode ci:<name>)
    prime          a new Manager session's restart read: note the session as the
                   Manager, print each task in flight as `record` would, the open
                   decisions and asks, and the orders; writes nothing else
    record         read the queue: results, dead and stuck sessions, merges,
                   open decisions, free slots, ready tasks
    close <id>     record the verdict and tokens, merge (local) or push the
                   branch and open a request (pr); the task is done once its
                   change is merged, and waits as awaiting_merge until then
    merged <id>    record that the operator merged a task branch; marks it done
    round <id> <kind>
                   start a new attempt of a task that waits for its merge, on
                   the same branch and request (kind `rebase`: its change
                   conflicts with its target); `round <id> --cancel` ends it
                   and the task waits again at its verified head
    stop <id>      stop a worker for a pause and file a STOPPED result
    abandon <id> <reason> --why <text>
                   mark a task abandoned after attempt 3 failed; the reason
                   code and the words are recorded
    drop <id> --why <text>
                   retire a task that will not be done: stop its sessions,
                   clean up as abandon does, mark it dropped in Taskgraph
    status         print the status report (tables), with the Follow-ups
                   lines of the worker reports counted by label and the mean
                   attempts of the tasks done in the period
    roles          list the task roles (the plugin's and the project's) with
                   their tier, verify kind and skills; read only; exit 1 when
                   a role file is broken
    workflows      list the workflows (the plugin's and the project's) with
                   their stages; `--check` validates every file and the stage
                   library; `--pick-prompt` prints the prompt that picks one;
                   read only; exit 1 when a file is broken
    check-report <file>
                   check a report file before a session files it: Status,
                   Checkpoint, a label on each Follow-ups line, the paths
                   quoted in a worker report (--verifier: the blocking
                   labels of a verifier report); needs no config, Taskgraph
                   or repository
    wait           poll until something changes that wakes the Manager, or a
                   time limit passes; it writes nothing
    notify-to      set, clear, or show a session name; no brief uses it
    notify-queue   show the operator notices that events queued, or clear
                   them (--clear), queue one (--add), or print the daily
                   digest (--digest); it sends nothing
    answer <id>    answer a worker's ask (--file, --default or --decision); files
                   an answer row and rings the worker's doorbell
    steer <id>     send a running worker a steer; --interrupt stops and resumes it
    inbox <id>     show the task's messages and their delivery state; read only
    depcheck <id>  record the verdict of the dependency check before a launch
                   (ok, missing, not-checked) as a `check` row
    advisor-brief <id>  print the index brief for the advisor subagent
                   (advisor.mode = agent); advise <id> records its answer
    triage <id>    record where a Follow-ups line of a result went (a task, an
                   issue, or dismissed with a reason) as a `triage` row
    cost           the tokens per merged task, by tier, role, verify kind,
                   model or cause, with the Manager's share; read only
    models         the model that serves each tier; `--ack` ends the
                   `model-changed` line of `status`

Run from the repository root. Taskgraph is the only source of task content;
this script copies it and never invents it. Only `wait` and the host
catch-up in `close` sleep or poll, and `wait` writes nothing: `claude --bg`
returns at once, and the Manager runs `record` when a session's message or
the end of `wait` wakes it.

merge.mode "local" merges a closed branch into the main checkout under a
MERGE: line. merge.mode "pr" pushes the branch `[merge] branch` (default `task-<id>`) to merge.remote and
opens a pull request (gh) or merge request (glab) through host.py; `record`
merges it under the same MERGE: line once the host reports it clean, and
records a merge anyone else did. A closed task stays in progress with phase
awaiting_merge until its change is merged; then it is done. When the request
is behind its target, `close` asks the host to rebase it (merge.catch_up
"host", the default), or rebases the branch in its worktree and pushes it
again (merge.catch_up "local"). Local mode never runs gh or glab.

A worker may ask the Manager, and the Manager may answer or steer it (`answer`, `steer`, `inbox`). Every message is a
Taskgraph result row (kind ask, answer, steer, ack); the row id is the message id. `run.py` lists the id of each
answer and steer row it files in the task's `mailbox` meta, with its delivery state, and the worker acts only on listed
ids. A doorbell wakes the receiver and carries no instructions: a socket post to the worker's inbox socket (when its
process runs and its session id is matched), else `claude stop` plus `claude --bg --resume <sessionId>`. A busy worker is
resumed only with --interrupt; its message stays pending until a post works. Only the worker's ack row proves
delivery. A worker that waits for an answer is `asking` in `record`, never `stuck` or `DIED`. Attempts stay fresh
sessions: a resume happens only inside an attempt, through `answer` and `steer`.

Text output is one line per event: `<event> #<id> attempt <n>: <detail>`, with
` | next: <step>` when a step follows. `--json` prints one JSON array of
{"event", "task", "attempt", "session", "detail", "next"} and nothing else
on stdout (`status --json` prints one object).

Exit codes: 0 the command ran (an event may still say `died` or `kept`);
1 a tool failed (tg, git, claude); 2 refused, the message names the fix;
3 the standing orders say STOP (launch, revise and a new round refuse);
6 another writer changed what a write was built from (a conflict): nothing of that write was made, run the command again.

A session row belongs to a task by its session id. run.py records the id in the
task's `sessions` meta when it starts the session (the `<id>` that `claude --bg`
prints, checked against `claude agents --json --all`). A live or finished row
whose id is not recorded, and whose working directory is a worktree folder of
this repository (`.claude/worktrees/task-<id>` or `verify-<id>-<attempt>`),
belongs to the task of that folder, current attempt. A session that `claude stop`
ended shows `state` "stopped", no status, and the repository root as its
directory; only its recorded id ties it to a task. A stopped row that is not
recorded belongs to nobody. Names are never used: `claude agents --all` lists
every project on the machine. A task has one worktree and one branch for its
whole life (`.claude/worktrees/task-<id>`, `worktree-task-<id>`); every attempt
runs in it, on top of the earlier attempts' commits. The worktree path is always
derived from the task, never read from a row. The `Session:` lines in result
bodies are a record, not the match.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board as brd  # noqa: E402
import cost_stats as cst  # noqa: E402
import host as codehost  # noqa: E402
import launch_rules as lrules  # noqa: E402
from adding import cmd_add  # noqa: E402
from adjust import cmd_abandon, cmd_cleanup, cmd_drop, cmd_stage  # noqa: E402
from advisor import ADVISOR_POINTS, cmd_advise, cmd_advisor_brief, cmd_triage  # noqa: E402
from answers import add_premise_flags, cmd_decide  # noqa: E402
from attempts import ROUND_KINDS  # noqa: E402
from closing import cmd_close, cmd_depcheck, cmd_merged, cmd_pr_merge, cmd_stop, DEPCHECK_VERDICTS  # noqa: E402
from config import SCHEMA  # noqa: E402
from decision_rules import VIAS  # noqa: E402
from delivery import cmd_answer, cmd_steer  # noqa: E402
from launching import cmd_adopt, cmd_launch, settle_locked  # noqa: E402
from lifecycle import ABANDON_MODES, VERDICTS  # noqa: E402
from mailfiles import cmd_inbox, refresh_manager_addr, refresh_manager_session  # noqa: E402
from recording import cmd_record  # noqa: E402
from reports import cmd_check_report  # noqa: E402
from roles import cmd_roles  # noqa: E402
from rounds import cmd_round  # noqa: E402
from runtime import Run, WAIT_HOST_INTERVAL, WAIT_INTERVAL, WAIT_TIMEOUT, WAIT_TIMEOUT_MAX  # noqa: E402
from session_view import cmd_session, register_provider  # noqa: E402
from sessions import task_lock  # noqa: E402
from stages import cmd_workflows  # noqa: E402
from status import cmd_notify_queue, cmd_status  # noqa: E402
from usage import cmd_cost, cmd_models  # noqa: E402
from verifying import cmd_revise, cmd_verify  # noqa: E402
from watching import cmd_notify_to, cmd_prime, cmd_wait  # noqa: E402
import names  # noqa: E402


def build_parser():
    parser = argparse.ArgumentParser(prog="run.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=".", help="repository root holding .rkit.toml (default: .)")
    parser.add_argument("--tg", help="path to tg.py (default: $TASKGRAPH_TG, else scripts/tg-path.sh)")
    parser.add_argument("--run-dir", help="default: <root>/.rkit")
    parser.add_argument("--json", action="store_true", help="print events as one JSON array")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{add,launch,adopt,verify,record,close,revise,round,merged,stop,abandon,status,roles,workflows,stage,check-report,wait,notify-to,notify-queue,answer,steer,inbox,depcheck,advisor-brief,advise,triage,cost,models,session,decide,pr-merge,migrate}")

    p = sub.add_parser("launch", help="start a worker for a task")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--keyword", help="one or two hyphenated words added to the session name")
    p.add_argument("--tier", help="a tier or a models.overrides key (overrides the task's tier meta)")
    p.add_argument("--model", help="model alias (overrides the tier)")
    p.add_argument("--effort", help="effort level (with --model, or to override the tier's)")
    p.add_argument("--attempt", type=int, help="override the next attempt and lift the cap")
    p.add_argument("--dry-run", action="store_true", help="print the brief and the claude command; write nothing")
    p.add_argument("--base", help="start from this commit or branch instead of the default (a fix on an unmerged branch)")
    p.add_argument("--cause", choices=lrules.LAUNCH_CAUSES, help="why this attempt starts, recorded in its sessions entry "
                   "(default: derived from the state of the attempt before it)")
    add_premise_flags(p)

    p = sub.add_parser("adopt", help="bring a branch started outside run.py under the Manager")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--branch", required=True, help="the local branch that holds the work")
    p.add_argument("--head", required=True, help="the branch tip (7 to 40 hex characters)")
    p.add_argument("--pr", type=int, help="its open pull or merge request (merge.mode = pr)")
    p.add_argument("--base", help="the commit the work started from (default: the merge base with the target)")

    p = sub.add_parser("verify", help="start a verifier for a PASS result")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--ref", help="the output under review (default: the result's Head:)")
    p.add_argument("--result", type=int, help="worker result id (default: the latest for the current attempt)")
    p.add_argument("--model", help="model alias (overrides the tier)")
    p.add_argument("--effort", help="effort level (with --model, or to override the tier's)")
    p.add_argument("--again", action="store_true", help="start a new verifier after a verify-blocked verdict or a no-verdict line")
    p.add_argument("--ci-ref", action="store_true",
                   help="push the worker's head to the scratch branch <[verify] ci_ref_prefix><id>-<attempt> (not the "
                        "request's branch) so the verifier judges its CI runs; merge.mode = pr")
    p.add_argument("--dry-run", action="store_true", help="print the brief and the claude command; write nothing")

    p = sub.add_parser("record", help="read the queue and print one line per event")
    p.add_argument("--manager", action="store_true",
                   help="this session is the Manager: note its session id for the compaction hook, replacing an earlier one")

    p = sub.add_parser("prime", help="a new Manager session's restart read: record this session's id as the Manager, then print "
                                     "the state (tasks in flight as `record` would print them, decisions, asks, queue, last "
                                     "record) and the orders; writes nothing else, no host call. Run it only in the Manager session")

    p = sub.add_parser("cost", help="the tokens per merged task, by group, with the Manager's share; read only, no money")
    p.add_argument("--since", metavar="WHEN", default="30d", help="7d, 4w or a date such as 2026-11-01 (default 30d)")
    p.add_argument("--by", choices=tuple(cst.BY), default="tier", help="the groups (default tier)")
    p.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print the figures as one JSON object")

    p = sub.add_parser("models", help="the models that served each tier, and how many tasks a verifier checked for each new one")
    p.add_argument("--ack", action="store_true", help="the owner has answered: status stops showing the change")

    p = sub.add_parser("revise", help="after a verifier's verify-failed verdict, send its blocking findings to the same "
                                      "worker session, which fixes them in the same attempt (a revision)")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--drop", nargs=2, action="append", default=[], metavar=("F<n>", "REASON"),
                   help="leave out the n-th blocking: line of the verdict, with the reason (repeatable; never all of them)")
    add_premise_flags(p)

    p = sub.add_parser("close", help="record the verdict and tokens, merge or open a request; done once merged")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--verdict", choices=VERDICTS, help="the verdict to record, when no verifier gave one (or to override it with --override-verifier)")
    p.add_argument("--ref", help="the output the verdict is about (default: the Head: of the worker's result)")
    p.add_argument("--ran", help="what you ran and saw (stored in your verify result)")
    p.add_argument("--override-verifier", metavar="REASON", help="change the verifier's verdict; an upgrade needs a run id or link in --ran")

    p = sub.add_parser("round", help="start a new attempt of a task that waits for its merge, on the same branch and request; "
                                     "--cancel ends it")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("kind", nargs="?", choices=sorted(ROUND_KINDS), help="what the round is for; its role file has this name")
    p.add_argument("--cancel", action="store_true", help="end the round: the task waits again at its verified head")
    p.add_argument("--keyword", help="one or two hyphenated words added to the session name")
    p.add_argument("--tier", help="a tier or a models.overrides key (overrides the role's and the last attempt's)")
    p.add_argument("--model", help="model alias (overrides the tier)")
    p.add_argument("--effort", help="effort level (with --model, or to override the tier's)")
    p.add_argument("--attempt", type=int, help="the attempt number; it also lifts the [rounds] cap")
    p.add_argument("--dry-run", action="store_true", help="print the brief and the claude command; write nothing")

    p = sub.add_parser("merged", help="record that a task branch is merged")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--by", choices=("operator", "manager"), default="operator", help="who merged it")

    p = sub.add_parser("add", help="create a task with its dependencies settled: --depends/--blocks or --independent")
    p.add_argument("title", help="the task title")
    p.add_argument("--depends", type=int, nargs="+", action="extend", default=[], metavar="ID", help="tasks this one needs first")
    p.add_argument("--blocks", type=int, nargs="+", action="extend", default=[], metavar="ID", help="tasks that need this one first")
    p.add_argument("--independent", metavar="REASON", help="no task is related; recorded as meta independent=<reason>")
    p.add_argument("--notes", default="", help="the task notes: purpose and acceptance criteria (passed to tg add)")
    p.add_argument("--notes-file", metavar="FILE", help="read the task notes from this file instead of --notes (a template such as "
                   "templates/maintenance-verify-skill.md)")
    p.add_argument("--meta", nargs="+", action="extend", default=[], metavar="KEY=VALUE",
                   help="meta pairs for the task, such as scope=, verify= and tier= (passed to tg add)")
    for flag in ("type", "parent", "start", "due", "promised", "priority"):
        p.add_argument("--" + flag, type=int if flag == "parent" else None, help=f"passed to tg add --{flag}")
    p.add_argument("--workflow", metavar="NAME", help="create one task for each stage of this workflow, under an instance task "
                   "(`run.py workflows` lists them); --meta scope= and verify= are the instance's")
    p.add_argument("--pick", metavar="A,B", help="choose the workflow from two typed answers, the Manager's and the subagent's "
                   '("feature,unsure"); needs --seed; leave out --workflow (`run.py workflows --pick-prompt` makes the prompts)')
    p.add_argument("--seed", type=int, help="with --pick: the seed of the Manager's own prompt; the subagent's prompt used seed+1")
    p.add_argument("--with", dest="with_", nargs="+", action="extend", default=[], metavar="STAGE",
                   help="with --workflow: create this optional stage (it is left out otherwise)")
    p.add_argument("--skip", nargs="+", action="extend", default=[], metavar="STAGE",
                   help="with --workflow: leave this optional stage out, and say so in the record")
    p.add_argument("--option", action="append", metavar="KEY=LABEL",
                   help="an operator decision: one choice the owner can take (2 to 6; repeat the flag)")
    p.add_argument("--detail", action="append", metavar="KEY=TEXT", help="an operator decision: a line of detail under the option KEY")
    p.add_argument("--recommend", metavar="KEY", help="an operator decision: the recommended option")
    p.add_argument("--default", metavar="KEY", help="an operator decision: the option that applies at the deadline, or hold")
    p.add_argument("--long-term", metavar="TEXT", help='an operator decision: "<option>, because <reason>", the long-term-right line')
    p.add_argument("--due-at", metavar="TIME", help="an operator decision: the deadline, an ISO time (no zone: the project's zone)")
    p.add_argument("--context-file", metavar="FILE", help="an operator decision: the description shown under the title of the card (a Markdown subset); required unless --notes says it")

    p = sub.add_parser("session", help="the session provider that Taskgraph calls: a JSON request on stdin, a JSON reply on stdout")
    p.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="accepted; the reply is always JSON")

    p = sub.add_parser("decide", help="record the answer to an operator decision; the one path of the page, the Manager and the default")
    p.add_argument("id", type=int, help="the decision id")
    p.add_argument("--choice", metavar="KEY", help="the option the owner took")
    p.add_argument("--note-file", metavar="FILE", help="with --choice: a note; with --replanned: the plan")
    p.add_argument("--custom-file", metavar="FILE", help="the owner's own answer; it excludes --choice and --note-file")
    p.add_argument("--by", metavar="LOGIN", help="who answers; the page passes the login, checked against ~/.taskgraph/serve.toml; never stored")
    p.add_argument("--via", choices=VIAS, default="cli", help="where the answer came from (default cli)")
    p.add_argument("--default", action="store_true", help="apply the decision's default; its deadline must have passed (record does it)")
    p.add_argument("--override", action="store_true", help="send an answer after another answer won: filed as an OVERRIDE row, nothing else changes")
    p.add_argument("--replanned", action="store_true", help="the Manager's re-plan after a custom answer (--note-file: the plan); Manager session only")
    p.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print the JSON of the result")

    p = sub.add_parser("pr-merge", help="merge a request for the pr-manager, after the permission and the merge rules pass")
    p.add_argument("number", type=int, help="the request number; for a batch, the combined request")
    p.add_argument("--head", required=True, metavar="SHA", help="the full head SHA to merge; another head refuses")
    p.add_argument("--member", action="append", metavar="N:SHA", help="one task's request inside a combined request, and its "
                   "full head SHA; repeat for each")
    p.add_argument("--method", choices=("merge", "squash", "rebase"), help="default: [merge] method")

    p = sub.add_parser("stop", help="stop a worker for a pause")
    p.add_argument("id", type=int, help="the task id")

    p = sub.add_parser("abandon", help="abandon a task after attempt 3 failed")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("mode", choices=ABANDON_MODES, metavar="reason", help="the reason code: " + ", ".join(ABANDON_MODES))
    p.add_argument("--why", help="one line of free text: what happened and why the task is dropped (required)")

    p = sub.add_parser("drop", help="retire a task that will not be done: stop its sessions, clean up, mark it dropped in Taskgraph")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--why", help="one line of free text: why the task will not be done (required)")

    p = sub.add_parser("cleanup", help="list, or with --apply remove, the scratch folders of finished verifiers")
    p.add_argument("--scratch", action="store_true", help="the scratch folders under the run directory (required)")
    p.add_argument("--older-than", type=float, metavar="DAYS", help="also the folders with no change for this many days "
                   "(newest file in the tree); never those of a task with a running session or in progress and not closed")
    p.add_argument("--apply", action="store_true", help="remove them; without it the command only lists")

    p = sub.add_parser("depcheck", help="record the verdict of the dependency check before a launch as a `check` row")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--verdict", required=True, choices=DEPCHECK_VERDICTS, help="the subagent's verdict: ok, missing (a "
                   "`missing:` line) or not-checked (a `not checked:` or `ask:` line)")
    p.add_argument("--body-file", required=True, help="the subagent's answer")

    p = sub.add_parser("advisor-brief", help="print the index brief for the advisor subagent (advisor.mode = agent)")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--point", required=True, type=int, choices=ADVISOR_POINTS, help="the decision point: 1 a second failed fix round, "
                   "2 a re-plan, 3 a one-way door, 4 retro proposals")
    p.add_argument("--question-file", help="the question and its options, one line each (default: the question of the point)")
    p.add_argument("--leaning", help="the caller's leaning, printed last and marked as such; left out at points 2 and 4")

    p = sub.add_parser("advise", help="record the advisor subagent's answer as a `check` row of author `advisor`")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--point", required=True, type=int, choices=ADVISOR_POINTS, help="the decision point of the brief")
    p.add_argument("--file", required=True, help="the advisor's answer: Verdict:, Deciding fact:, Evidence:")

    p = sub.add_parser("triage", help="record where a Follow-ups line of a result went, as a `triage` row")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--row", required=True, metavar="RESULT#LINE", help="a result id and the number of one of its Follow-ups lines, 3352#2")
    p.add_argument("--to", required=True, nargs="+", metavar="KIND [ID]", help="`task <id>`, `issue <n>` or `dismissed`")
    p.add_argument("--why", help="the reason (required for dismissed)")

    p = sub.add_parser("status", help="print the status report")
    p.add_argument("--since", help="7d, 2w, or an ISO date (default: last --mark, else 7d)")
    p.add_argument("--limit", type=int, default=25, help="max rows per table (default 25)")
    p.add_argument("--mark", action="store_true", help="save now as the start of the next report; not with --brief")
    p.add_argument("--brief", action="store_true", help="only the work not yet closed: in flight, waiting, verdict "
                   "not closed, failed, awaiting merge")

    sub.add_parser("roles", help="list the task roles: the plugin's and the project's, with their defaults; exit 1 when a file is broken")

    p = sub.add_parser("workflows", help="list the workflows: the plugin's and the project's, with their stages; exit 1 when a file is broken")
    p.add_argument("--check", action="store_true", help="print only the problems of the workflow files and the stage library, or ok")
    p.add_argument("--pick-prompt", action="store_true", help="print the prompt that picks a workflow for a piece of work")
    p.add_argument("--seed", type=int, help="with --pick-prompt: the seed that shuffles the options (required)")
    p.add_argument("--title", help="with --pick-prompt: the title of the work")
    p.add_argument("--notes-file", metavar="FILE", help="with --pick-prompt: a file that holds the notes of the work")
    p.add_argument("--scope", help="with --pick-prompt: the SCOPE paths or areas of the work")
    p.add_argument("--stats", action="store_true", help="the retro read of the workflow records: per workflow and stage, instances, "
                   "completion, escalations, first-pass verify, stage time, approvals and pick accuracy, then the candidate changes "
                   "that follow (nothing is applied); read only, no model")
    p.add_argument("--since", help="with --stats: only instances created since 30d, 4w, or an ISO date (default: all)")
    p.add_argument("--json", dest="stats_json", action="store_true", help="with --stats: print the statistics and proposals as JSON")
    p.add_argument("--resolve", metavar="A,B", help="resolve two typed answers (names or unsure) to one workflow, as `add --pick` does; "
                   "read only")

    p = sub.add_parser("stage", help="answer the approval of a workflow stage, or split a stage into parts")
    p.add_argument("id", type=int, help="the id of the workflow instance task")
    p.add_argument("action", choices=("approve", "split", "recheck", "rechoose", "escalate", "downgrade", "replace", "cancel", "expand"),
                   help="approve: answer the stage's approval decision; split: add a part to a stage that may be split; recheck: match "
                   "the hard rules again; rechoose: replace the stages with those of another workflow, before any stage has started; "
                   "escalate <type> --before <stage>: put a stage (normally spec) in front of a stage that is not done; downgrade <stage>: "
                   "leave out an optional stage that has not started; replace <stage>: a new task for an abandoned stage; cancel: end "
                   "an instance with an abandoned stage; expand: create the stages that a figure-it-out investigation decided")
    p.add_argument("stage", nargs="?", help="the stage id, for example spec or impl (rechoose: the workflow name; escalate: the stage type to add; "
                   "recheck, cancel and expand: none)")
    p.add_argument("--before", metavar="STAGE", help="escalate: the stage that waits for the new one")
    p.add_argument("--why", help="escalate, downgrade, cancel: one line that says why; it goes into the record")
    p.add_argument("--from-row", metavar="ROW", help="escalate, downgrade: the result row that shows the need, <result id> or <result id>#<line>; "
                   "expand: the investigate report that holds the workflow-plan block")
    p.add_argument("--rule", metavar="NAME", help="escalate: the hard rule that asks for the stage")
    p.add_argument("--workflow", metavar="NAME", help="expand: the workflow that does the work (instead of --from-row)")
    p.add_argument("--with", dest="with_", nargs="+", action="extend", default=[], metavar="STAGE", help="rechoose, expand: create this optional stage")
    p.add_argument("--skip", nargs="+", action="extend", default=[], metavar="STAGE", help="rechoose, expand: leave this optional stage out")
    p.add_argument("--default", action="store_true", help="approve: apply the default of an approval that is past its due time")
    p.add_argument("--by", choices=("manager", "operator"), default="manager", help="approve: who answers; a `human` approval needs operator. rechoose: who overrides")
    p.add_argument("--note", help="approve: one line for the decision's notes; rechoose: why")
    p.add_argument("--decline-split", metavar="REASON", help="approve: one line on why a splittable stage after this one is not split")
    p.add_argument("--part", metavar="TITLE", help="split: the title of the part; the first call names part 1, the stage's own task")
    p.add_argument("--meta", nargs="+", action="extend", default=[], metavar="KEY=VALUE", help="split: meta of the part; scope= is required. expand: scope= and verify= of the instance, when its record has none")
    p.add_argument("--depends", type=int, nargs="+", action="extend", default=[], metavar="ID", help="split: sibling parts that this part waits for; needed when their files overlap")

    p = sub.add_parser("migrate", help="move a project from the .agentic-team names to the .rkit names; commits nothing")
    p.add_argument("--links", action="store_true", help="also leave links at the old config names, for a machine that "
                   "still runs an rkit before 0.61.0 (the state folder gets its link in every case)")

    p = sub.add_parser("check-report", help="check a report file before a session files it; needs no config, "
                                            "Taskgraph or repository")
    p.add_argument("file", help="the report file that the brief's REPORT section names")
    p.add_argument("--mailbox", metavar="CTX", help="a worker's context file: also name a steer of its attempt that "
                   "has no ack (reads Taskgraph through the file's tg.py)")
    p.add_argument("--verifier", action="store_true", help="the report is a verifier's: an ISSUES report needs a "
                   "`blocking:` label on every Issues line, and a report with only non-blocking findings is a PASS")
    p.add_argument("--acceptance", type=int, metavar="N", help="a PASS report needs at least N non-empty lines "
                   "under Evidence:, one for each ACCEPTANCE line of the task")
    p.add_argument("--proof", action="store_true", help="a worker PASS report needs 1 to 3 `Proof:` lines (the brief passes it "
                   "for a code task); without it, a present `Proof:` field is checked for its format only")
    p.add_argument("--proof-dir", metavar="DIR", help="the folder for the files of `Proof:`: an absolute path in a `Proof:` "
                   "line must be a file under it")
    p.add_argument("--require-ran", action="append", default=[], metavar="PREFIX", help="a worker PASS report needs "
                   "a `Ran:` line that starts with PREFIX (repeat it; the brief passes [report] require_ran)")
    p.add_argument("--check", action="append", default=[], metavar="COMMAND", help="a worker PASS report needs this "
                   "command to exit 0 in the worktree (repeat it; the brief passes [report] checks)")
    p.add_argument("--check-timeout", type=int, default=SCHEMA["report"]["check_timeout_seconds"][1], metavar="SECONDS",
                   help="the time each --check command may take (default: the [report] check_timeout_seconds default; "
                   "the brief passes the project's value)")
    p.add_argument("--base", metavar="SHA", help="the commit the task's own change starts from: a worker PASS report "
                   "must name under `Files:` each file that `git diff --name-only <start>...HEAD` lists, <start> being "
                   "the newer of SHA and the merge base of HEAD with --target")
    p.add_argument("--target", metavar="REF", help="the branch the task merges into (with --base)")
    p.add_argument("--neutral", action="store_true", help="with --base: a worker PASS is refused when a message of its "
                   "own commits names rkit, agentic-team, Taskgraph or a numbered task ([merge] neutral_requests)")

    p = sub.add_parser("wait", help="poll until something changes that wakes the Manager, or a time limit; writes nothing")
    p.add_argument("--timeout", type=float, default=WAIT_TIMEOUT,
                   help=f"seconds to wait at most (default {WAIT_TIMEOUT}, at most {WAIT_TIMEOUT_MAX})")
    p.add_argument("--interval", type=float, default=WAIT_INTERVAL,
                   help=f"seconds between two reads of claude agents (default {WAIT_INTERVAL})")
    p.add_argument("--tg-interval", type=float, default=None,
                   help="seconds between two reads of Taskgraph (default: [messaging] tg_poll_seconds, 5); "
                        "claude agents is still read every --interval")
    p.add_argument("--host-interval", type=float, default=WAIT_HOST_INTERVAL,
                   help=f"pr mode: seconds between two reads of the code host (default {WAIT_HOST_INTERVAL}; "
                        "the host limits its rate, so keep the default)")

    p = sub.add_parser("answer", help="answer a worker's ask: the answer is a Taskgraph row, and a doorbell wakes the worker")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--ask", type=int, help="the ask row id (default: the newest open ask of the current attempt)")
    how = p.add_mutually_exclusive_group(required=True)
    how.add_argument("--file", help="the answer text")
    how.add_argument("--default", action="store_true", help="answer with the ask's own Default line")
    how.add_argument("--decision", type=int, help="a decision that is done and has --meta ask=<ask id>: its notes are the answer")
    p.add_argument("--supersede", action="store_true", help="answer an ask that is already answered")
    p.add_argument("--anyway", action="store_true",
                   help="send a text that names a step a worker may not do (merge, rebase, push, amend, squash, reset), because it only mentions it")
    p.add_argument("--by", choices=("manager", "operator"), default="manager", help="who sends it, as the row's author")

    p = sub.add_parser("steer", help="send a running worker a message: change its focus, order or approach inside SCOPE")
    p.add_argument("id", type=int, help="the task id")
    p.add_argument("--file", required=True, help="the steer text")
    p.add_argument("--kind", choices=("info", "redirect", "wrap-up", "finding"), default="info",
                   help="info, redirect or wrap-up; finding is refused here, because only revise files it")
    p.add_argument("--anyway", action="store_true",
                   help="send a text that names a step a worker may not do (merge, rebase, push, amend, squash, reset), because it only mentions it")
    p.add_argument("--interrupt", action="store_true", help="stop the worker and resume it with the doorbell, even when busy")
    p.add_argument("--by", choices=("manager", "operator"), default="manager", help="who sends it, as the row's author")

    p = sub.add_parser("inbox", help="show the messages of a task: asks, answers, steers, acks and their delivery state")
    p.add_argument("id", type=int, help="the task id")

    p = sub.add_parser("notify-queue", help="show or clear the operator notices that events queued; it sends nothing")
    p.add_argument("--clear", action="store_true", help="show the notices, then count them as sent and empty the queue")
    p.add_argument("--add", nargs=2, metavar=("EVENT", "LINE"),
                   help="queue a notice for an event that has no run.py line: all-done or blocked, with one plain line")
    p.add_argument("--do", help="with --add: what the operator can do")
    p.add_argument("--digest", action="store_true", help="print the daily digest once a day when notifications.digest is daily")
    p.add_argument("--sent", action="store_true", help="with --digest: the digest was sent; count it as made")
    p.add_argument("--dry-run", action="store_true", help=argparse.SUPPRESS)

    p = sub.add_parser("notify-to", help="set, clear, or show a session name; no brief uses it")
    p.add_argument("name", nargs="?", help="the bare session name from the first line of ListAgents")
    p.add_argument("--clear", action="store_true", help="remove the name")
    return parser


COMMANDS = {"launch": cmd_launch, "adopt": cmd_adopt, "verify": cmd_verify, "record": cmd_record, "close": cmd_close,
            "round": cmd_round, "revise": cmd_revise,
            "merged": cmd_merged, "add": cmd_add, "stop": cmd_stop, "abandon": cmd_abandon, "drop": cmd_drop, "cleanup": cmd_cleanup, "status": cmd_status,
            "roles": cmd_roles, "workflows": cmd_workflows, "stage": cmd_stage, "depcheck": cmd_depcheck, "advisor-brief": cmd_advisor_brief, "advise": cmd_advise, "triage": cmd_triage, "wait": cmd_wait, "notify-to": cmd_notify_to, "notify-queue": cmd_notify_queue, "answer": cmd_answer, "steer": cmd_steer, "inbox": cmd_inbox,
            "cost": cmd_cost, "models": cmd_models, "session": cmd_session, "decide": cmd_decide, "prime": cmd_prime,
            "pr-merge": cmd_pr_merge}
ADDR_COMMANDS = ("record", "launch", "round", "revise", "notify-to")  # the only commands that note the Manager's socket: the Manager runs them, and
# `status`, `inbox`, `steer --by operator` and the like may run in another Claude session, whose socket must not replace it
# `status`, `inbox`, `steer --by operator` and the like may run in another Claude session, whose socket must not replace it
LOCKED = ("launch", "adopt", "verify", "close", "revise", "round", "merged", "stop", "abandon", "drop", "answer", "steer")  # the commands that take a task id and change it


def execute(run, args):
    """Run the command and send its writes. A Conflict (another writer changed what a write was built from) before any outside
    effect ran starts the command over once, from a new snapshot; the events it made are dropped, and the files it wrote are
    written again, as a repeat of a command does. After an outside effect the Conflict ends the command (exit 6): what the
    effect did cannot be taken back, and the Manager runs the command again."""
    mark = len(run.events)
    for restarted in (False, True):
        run.board.effects = 0
        try:
            if args.command in LOCKED:  # one lock per task, so two run.py commands cannot interleave a stop with a resume
                with task_lock(run, args.id):
                    if not getattr(args, "dry_run", False):
                        settle_locked(run, args.id, fresh=args.command == "launch")
                    COMMANDS[args.command](run, args)
            else:
                COMMANDS[args.command](run, args)
            run.board.flush()
            return
        except brd.Conflict:
            if restarted or run.board.effects:
                raise
            del run.events[mark:]
            run.reset_command()
            run.board.restart()


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "migrate":  # before Run: it moves the files that Run reads
        ok, lines = names.migrate(os.path.abspath(args.root), args.links)
        print("\n".join(lines if ok else [f"run.py: {line}" for line in lines]), file=sys.stdout if ok else sys.stderr)
        sys.exit(0 if ok else 2)
    if args.command == "check-report":  # before Run: a session runs it in its worktree, with no config or Taskgraph
        cmd_check_report(args)
        return
    run = None
    try:
        run = Run(args)
        if args.command == "prime":  # before anything can write: the session id below is its one write
            run.read_only()
        register_provider(run)
        if args.command in ADDR_COMMANDS and not getattr(args, "dry_run", False):  # a dry run writes nothing
            refresh_manager_addr(run)
        if args.command in ("record", "notify-to", "prime") and not getattr(args, "dry_run", False):
            # printing the name replaces nothing
            replaced = refresh_manager_session(run, replace=(args.command == "notify-to" and (args.name is not None or args.clear))
                                               or (args.command == "record" and args.manager) or args.command == "prime")
            if args.command == "prime":
                args.replaced = replaced
        execute(run, args)
    except codehost.HostError as exc:  # Refused is one
        if run is not None:
            try:  # a write made before the refusal lands, as it did when each write was its own call
                run.board.flush()
            except codehost.HostError as late:
                print(f"run.py: {late}", file=sys.stderr)
            run.flush()
        elif args.json:
            print("[]")
        print(f"run.py: {exc}", file=sys.stderr)
        sys.exit(exc.code)
    except BaseException:  # an interrupt or a bug: a write the command made lands, as it did when each write was its own call
        if run is not None:
            try:
                run.board.flush()
            except codehost.HostError as late:
                print(f"run.py: {late}", file=sys.stderr)
        raise
    run.flush()
    if run.exit_code:
        sys.exit(run.exit_code)
    if run.host_failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
