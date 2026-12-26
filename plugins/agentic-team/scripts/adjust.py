"""Changes to work in flight: `stage` (escalate, downgrade, replace, cancel, expand), `abandon`, `drop`, `cleanup`.

docs/design/workflow-templates.md section 8, and the guidance for W4 in model/NOTES.md ("The workflow model"), which the
TLA+ model checked: an escalation never goes in front of a busy, merged or abandoned part, adds the new stage and its approval
to every part of the target, and stops the attempt it interrupts with a STOPPED row that has a Head line and says
`Reason: escalated`; a downgrade moves the stage's upstream edges to its dependents before it marks the stage skipped; replace
and cancel are for an orphan only, and cancel ends the stages that still run in parallel branches too.
"""

import argparse
import contextlib
import os
import re
import time

import board as brd
import host as codehost
import launch_rules as lrules
import workflows as wfl
from adding import choice_text, cmd_add, create_stage, matching_rules_for_paths, plan_with_rules
from attempts import adjustment_rows, pending_verifier, ref_ids
from brief_reports import write_paths
from briefs import parse_notes
from cleanup import (drop_proof, drop_scratch, drop_verifier_folders, remove_scratch, scratch_folders, scratch_root,
                     tree_stats)
from decisions import close_approval, meta_pairs, RISK_RANK, STAGE_STATUSES, workflow_lock
from delivery import carry_thread
from delivery_rules import Thread
from effects import CANCELLED, wt_kind
from holds import clear_merge_gate, withdraw_hold
from launching import settle_locked
from lifecycle import (ABANDON_MODES, awaiting, CLOSED, CLOSING, FINISHED, idle_kept, is_worker_result, lost_verifier,
                       MAX_ATTEMPTS, merge_gate, meta_arg, next_phase, recorded_sessions, Refused, revision_of, stop_reason,
                       stopped_next, stored_phase, task_branch, task_phase, task_rows, unmerged, verdict_of, VERIFY_WT,
                       wanted_attempt)
from mailfiles import drop_mailbox, ignore_reports, ignore_scratch
from mailrows import message_rows
from notices import drop_notices, queue_notice
from roles import load_workflows, role_status
from runtime import task_worktree
from sessions import (idle_and_filed, own_sessions, record_row, restore_lost_sessions, stop_kept, stop_session, task_lock,
                      transition)
from stages import instance_stages, orphan_note, stage_approve, stage_recheck, stage_rechoose, stage_split
from task_facts import drop_ci_refs
from textutil import first_line, human_bytes
from usage import try_cost
from worktrees import registered_worktrees


NO_STAGE_ARG = ("recheck", "cancel", "expand")  # the actions whose command line has no stage, type or workflow name


def cmd_stage(run, args):
    """`stage <instance> approve|split <stage>`: answer a stage's approval, or split a splittable stage into parts.
    `recheck` matches the hard rules again; `rechoose <workflow>` replaces the stages that have not started. The mid-flight
    changes (W4): `escalate <type> --before <stage>`, `downgrade <stage>`, `replace <stage>`, `cancel` and `expand`.

    Lock order is the one `record` takes: the task locks, then the workflow lock. Every action takes the locks of the
    instance's stage tasks first (they are re-entrant within the command) and settles their launch marks: an open task
    with a mark can have a live worker, and no action may read it as not started."""
    if args.action not in NO_STAGE_ARG and not args.stage:
        what = {"rechoose": "a workflow name", "escalate": "a stage type (spec) and --before <stage>"}.get(args.action, "a stage id")
        raise Refused(f"stage {args.action} needs {what}")
    with contextlib.ExitStack() as stack:
        locked = sorted(c["id"] for c in run.listing(parent=args.id))
        for child in locked:
            stack.enter_context(task_lock(run, child))
            settle_locked(run, child)
        stack.enter_context(workflow_lock(run))
        now = sorted(c["id"] for c in run.listing(parent=args.id))
        if now != locked:  # a task came or went while the locks were taken: the checks below would read a set that is not locked
            raise Refused(f"the tasks of #{args.id} changed while the locks were taken ({', '.join('#%d' % i for i in sorted(set(now) ^ set(locked)))}); run it again")
        action = {"approve": stage_approve, "split": stage_split, "recheck": stage_recheck, "rechoose": stage_rechoose,
                  "escalate": stage_escalate, "downgrade": stage_downgrade, "replace": stage_replace, "cancel": stage_cancel,
                  "expand": stage_expand}[args.action]
        action(run, args)


FROM_ROW = re.compile(r"\d+(?:#\d+)?")
RULE_STAGE_ACTIONS = ("satisfied", "forced-with", "moved", "recheck-satisfied")


def refuse_ended_instance(record, tid):
    ended = record.get("ended")
    if ended:
        raise Refused(f"instance #{tid} ended ({ended.get('kind')} at {ended.get('at')}: {ended.get('why')}); nothing changes in it now")


def rules_of_record(run, record):
    """The `[[workflow_rule]]` tables that the record holds a row for."""
    known = {a["rule"] for a in record.get("rules") or []}
    return [r for r in run.config.get("workflow_rule") or [] if r["name"] in known]


def workflow_of(catalog, record):
    """The workflow of a record for `create_stage`: the file's, else (an ad-hoc plan) a stub with no body."""
    return catalog.workflows.get(record.get("workflow")) or wfl.Workflow(str(record.get("workflow") or "adhoc"), "", "project")


def refuse_past_limit(run, record, tid, what):
    limit = run.config["workflow_policy"]["max_adjustments"]
    used = adjustment_rows(record)
    if len(used) >= limit:
        raise Refused(f"instance #{tid} has used its {limit} adjustment{'s' * (limit != 1)} "
                      f"({', '.join(a['kind'] + ' ' + str(a.get('stage')) for a in used) or 'none'}), so {what} is refused; put the need "
                      "in the report: the Manager never asks the owner about it")


def trigger_of(run, found, row, rule=None):
    """The retro category of what made an adjustment: `rule` (a hard rule that matched late), `verifier` or `worker` (the kind of
    the --from-row result), else `manager` (the Manager's own reading)."""
    if rule:
        return "rule"
    if not row:
        return "manager"
    wanted = int(row.partition("#")[0])
    for tasks in found.values():
        for t in tasks:
            for r in run.results_for(t["id"]):
                if r["id"] == wanted:
                    return "verifier" if r["kind"] == "verify" else "worker"
    return "manager"


def check_from_row(run, args, found):
    """--from-row is `<result id>` or `<result id>#<line>`: a row of one of the instance's stage tasks."""
    row = (args.from_row or "").strip()
    if not row:
        return None
    if not FROM_ROW.fullmatch(row):
        raise Refused(f"--from-row takes <result id> or <result id>#<line>, for example 812 or 812#2, not {row!r}")
    wanted = int(row.partition("#")[0])
    if not any(r["id"] == wanted for tasks in found.values() for t in tasks for r in run.results_for(t["id"])):
        raise Refused(f"--from-row {row}: no stage task of #{args.id} has result #{wanted}")
    return row


def wip_problem(run, tid):
    """Why the WIP of the task worktree cannot be committed, or None. A Head line over a dirty tree would be a lie
    (the model's PausedWipCommitted), so the escalation refuses before it changes anything."""
    wt = task_worktree(run, tid)
    if not os.path.isdir(wt):
        return f"its worktree {os.path.relpath(wt, run.root)} is gone"
    if os.path.realpath(wt) not in registered_worktrees(run):
        return f"{os.path.relpath(wt, run.root)} is a plain folder, not a git worktree"
    on = run.git("branch", "--show-current", cwd=wt, check=False).stdout.strip()
    if on != task_branch(tid):
        return f"its worktree is on {on or 'a detached HEAD'}, not {task_branch(tid)}"
    return None


def escalation_check(run, part):
    """Refuse an escalation in front of this stage task, or say what it needs: None when the task has not started; else
    {"attempt", "row", "was"}, where `row` is True when a worker result is the newest row and the attempt must be stopped."""
    tid, meta = part["id"], part.get("meta") or {}
    sid = meta.get("stage")
    if meta.get("stage_state") == "skipped":
        raise Refused(f"stage {sid} (#{tid}) was skipped; there is nothing to put a stage in front of")
    if meta.get("abandoned"):
        raise Refused(f"stage {sid} (#{tid}) was abandoned; run.py stage <instance> replace {sid} puts a new task in its place first")
    if part["status"] == "done" or meta.get("merged_at") or task_phase(part) in CLOSED:
        raise Refused(f"stage {sid} (#{tid}) is merged or waits for its merge: it ran without the new stage, and a stage is never "
                      "put in front of work that already ran")
    attempt = wanted_attempt(part)
    if attempt is None and part["status"] == "open":
        return None
    restore_lost_sessions(run, part)
    lrules.refuse_round(part)
    rows = run.results_for(tid)
    judged = [v for v in (verdict_of(r) for r in task_rows(rows, attempt, "verify")) if v]
    if meta.get("verdict") in CLOSING or (judged and judged[-1] in CLOSING):
        raise Refused(f"stage {sid} (#{tid}) has a passing verdict ({meta.get('verdict') or judged[-1]}): the work passed verify, and an "
                      f"escalation would throw it away; run.py close {tid}")
    for s in own_sessions(run, tid):
        if s.live and not (idle_kept(s, rows, attempt) or idle_and_filed(run, tid, attempt, rows, s)):
            raise Refused(f"#{tid} has a busy session {s.describe()}: a stage is not put in front of a session whose turn is not "
                          "over; wait for its report (run.py record)")
    lost = lost_verifier(own_sessions(run, tid, "verify", attempt), rows, attempt, revision_of(part))
    pending = pending_verifier(part, rows)
    if lost or pending:
        name = lost.label if lost else pending.get("name") or pending.get("worktree")
        raise Refused(f"#{tid}: verifier {name} has filed no row yet, and stopping it would lose its verdict: wait for it, or "
                      "run.py record (it salvages a verdict from the report file)")
    latest = task_rows(rows, attempt)
    if not latest:
        raise Refused(f"#{tid} attempt {attempt} has no result yet: wait for the worker's report (run.py record)")
    if not is_worker_result(latest[-1]):
        if attempt >= MAX_ATTEMPTS and not (latest[-1]["status"] == "STOPPED" and stop_reason(latest[-1]) in ("pause", "escalated")):
            # no worker report to stop, so no `escalated` row to exempt the next launch: it would pass the cap and the stage would be stuck
            raise Refused(f"#{tid}: attempt {attempt} has already failed and is the last the cap allows ({MAX_ATTEMPTS}); a launch after "
                          f"the escalation would be refused, and `launch --attempt {attempt + 1}` would run without the new stage. The Manager "
                          f"takes the path that works: run.py abandon {tid} superseded --why \"<one line>\", then run.py stage <instance> replace "
                          f"{sid}, then run.py stage <instance> escalate <type> --before {sid} --why \"<one line>\" (it asks no one)")
        return {"attempt": attempt, "row": False, "was": stored_phase(part)}  # stopped or died already: nothing to stop
    phase = stored_phase(part)
    if phase not in ("reported", "verifying", "verdict_failed"):
        raise Refused(f"#{tid} reads as phase {phase or 'none'}, not reported, verifying or verdict_failed: run.py record settles it first")
    if problem := wip_problem(run, tid):
        raise Refused(f"#{tid}: {problem}, so its WIP cannot be committed; fix that first")
    return {"attempt": attempt, "row": True, "was": phase}


def stop_for_escalation(run, part, check):
    """The attempt of an in-flight part ends: stop its idle sessions (kept for a revision too), commit the WIP, and file one
    STOPPED row with the Head and `Reason: escalated`, in that order. The phase goes to `stopped`, except after a failed
    verdict, which `derive_phase` reads first."""
    tid, attempt = part["id"], check["attempt"]
    stop_kept(run, part, attempt, "the stage is escalated: no revision can follow once an upstream is added")
    run._sessions = None
    for s in own_sessions(run, tid):
        if s.live:
            stop_session(run, s.sid, check=False)
            record_row(run, part, s, attempt)
    run._sessions = None
    ignore_reports(run)
    ignore_scratch(run)
    wt = task_worktree(run, tid)
    porcelain = run.git("status", "--porcelain", cwd=wt).stdout.rstrip("\n")
    if porcelain:
        run.git("add", "-A", cwd=wt)
        run.git("commit", "-q", "-m", f"WIP task {tid} attempt {attempt}: stopped by escalation", cwd=wt)
    head = run.git("rev-parse", "HEAD", cwd=wt).stdout.strip()
    branch = run.git("branch", "--show-current", cwd=wt).stdout.strip() or "None"
    workers = own_sessions(run, tid, "task", attempt)
    named = [e["id"] for e in recorded_sessions(part) if e.get("kind") == "task" and e.get("attempt") == attempt and e.get("id")]
    sid = workers[-1].sid if workers else named[-1] if named else "none"
    body = (f"Session: {sid}\nWorktree: {wt}\nBranch: {branch}\nHead: {head}\nStopped: {run.now()}\nReason: escalated\n"
            f"Files: {porcelain or 'None'}")
    run.add_result(tid, "task", attempt, "manager", "STOPPED", body)
    carry_thread(run, part, attempt)
    if check["was"] in ("reported", "verifying"):
        transition(run, part, "escalated")
    run.emit("stopped", tid, attempt, sid, "escalated: " + (f"WIP committed {head} on {branch}" if porcelain else f"worktree clean at {head} on {branch}"),
             stopped_next(tid, attempt, {"body": body}, task=part))


def rm_new(run, ids):
    """Remove tasks that a failed command created; returns the ones that could not be removed."""
    failed = []
    for tid in sorted(ids, reverse=True):
        try:
            run.tg("rm", str(tid))
        except Refused as exc:
            failed.append(f"#{tid} ({exc})")
    return failed


def stage_escalate(run, args):
    """`stage <inst> escalate <type> --before <stage> --why "..."`: put a new stage (normally spec) in front of a stage that is not
    done. Refused past `max_adjustments`, for a second escalation of the same type, and in front of a stage with a busy,
    merged, abandoned or skipped part. Every part of the target gets the new stage and its approval as dependencies; the
    attempt of a part that has reported is stopped (stop_for_escalation), and the next launch of it uses no attempt."""
    node, record, found = instance_stages(run, args)
    refuse_ended_instance(record, args.id)
    kind, target = args.stage, args.before
    why = (args.why or "").strip()
    if not target:
        raise Refused("escalate needs --before <stage>: the stage that waits for the new one")
    if not why:
        raise Refused('escalate needs --why "<one line: the design that is missing>"')
    if target not in found:
        raise Refused(f"#{args.id} has no stage {target}; its stages are {', '.join(found) or 'none'}")
    catalog = load_workflows(run)
    if catalog.problems:
        raise Refused("fix the workflow files first (`run.py workflows --check`):\n  " + "\n  ".join(catalog.problems))
    if kind not in catalog.library.types:
        raise Refused(f"no stage type {kind!r} in the stage library; the types are {', '.join(sorted(catalog.library.types))}")
    if args.rule and args.rule not in {r["name"] for r in run.config.get("workflow_rule") or []}:
        raise Refused(f"--rule {args.rule}: no [[workflow_rule]] of that name; the rules are "
                      f"{', '.join(r['name'] for r in run.config.get('workflow_rule') or []) or 'none'}")
    refuse_past_limit(run, record, args.id, f"an escalation to {kind}")
    if any(a.get("kind") == "escalate" and a.get("type") == kind for a in record.get("adjustments") or []):
        raise Refused(f"instance #{args.id} escalated a {kind} stage already; a stage type is escalated once per instance: put the "
                      "need in the report")
    row = check_from_row(run, args, found)
    parts = [run.show(t["id"]) for t in found[target]]
    checks = [(part, escalation_check(run, part)) for part in parts]  # every refusal comes before any change
    taken = {e["id"] for e in record.get("stages") or []}
    new_id, n = kind, 1
    while new_id in taken:
        n += 1
        new_id = f"{kind}-esc" if n == 2 else f"{kind}-esc{n - 1}"
    stage = wfl.library_stage(catalog.library, kind, new_id)
    scope, verify = str(record.get("scope") or ""), str(record.get("verify") or "")
    if stage.scope == "instance" and not scope:
        raise Refused(f"stage {stage.id} writes the instance SCOPE, and the instance has none")
    part_ids = {p["id"] for p in parts}
    upstream = []
    for part in parts:
        upstream += [d for d in ref_ids(part.get("depends_on")) if d not in part_ids and d not in upstream]
    why_text, acceptance = parse_notes(node.get("notes"))
    rules = rules_of_record(run, record)
    risk = max((r["risk"] for r in rules if r.get("risk")), key=lambda v: RISK_RANK[v], default=None)
    meta_node = node.get("meta") or {}
    passed = [meta_arg(k, v) for k, v in meta_node.items() if k not in ("workflow", "workflow_record", "risk", "independent", "stage")]
    maker = argparse.Namespace(title=node["title"], depends=[], priority=node.get("priority"))
    entries, decisions, created = [], {}, {}
    mark = len(run.events)
    before = {c["id"] for c in run.tg("ls", "--parent", str(args.id)) or []}
    try:
        new_task = create_stage(run, maker, workflow_of(catalog, record), stage, None, args.id, created, decisions, entries, passed, risk,
                                rules, scope, verify, why_text, acceptance, run.config["workflow_policy"]["design_dir"],
                                wfl.slug(node["title"]), f"root stage of workflow instance #{args.id}", depends=upstream, origin="escalate",
                                extra=f"Added by an escalation before stage {target}: {why}")
        entry = entries[0]
        for part in parts:
            run.tg("dep", "add", str(part["id"]), str(new_task))
            if entry["approval_id"]:
                run.tg("dep", "add", str(part["id"]), str(entry["approval_id"]))
    except BaseException:
        del run.events[mark:]
        failed = rm_new(run, [c["id"] for c in run.tg("ls", "--parent", str(args.id)) or [] if c["id"] not in before])
        run.emit("workflow-rollback", args.id, None, None, f"the escalation to {kind} failed; the stages of #{args.id} are as they were"
                 + (f"; could not remove {', '.join(failed)}" if failed else ""), "remove them by hand: tg rm <id>" if failed else None)
        raise
    target_entry = next((e for e in record.get("stages") or [] if e["id"] == target), None)
    entry["after"] = list(target_entry.get("after") or []) if target_entry else []
    entry["escalated"] = True
    entry["before"] = target
    stages = record.setdefault("stages", [])
    stages.insert(stages.index(target_entry) if target_entry in stages else len(stages), entry)
    if target_entry is not None:
        target_entry["after"] = [*(target_entry.get("after") or []), new_id]
    record.setdefault("adjustments", []).append({"kind": "escalate", "type": kind, "stage": new_id, "before": target, "why": why,
                                                 "row": row, "rule": args.rule, "at": run.now(), "by": "manager",
                                                 "trigger": trigger_of(run, found, row, args.rule)})
    run.edit_meta(args.id, workflow_record=record)
    for part, check in checks:
        if check and check["row"]:
            stop_for_escalation(run, part, check)
    stopped = [p["id"] for p, c in checks if c and c["row"]]
    run.emit("escalated", args.id, None, None,
             f"stage {new_id} (#{new_task}) goes before {target} ({', '.join('#%d' % i for i in sorted(part_ids))}): {why}; {target} waits for "
             f"it and for its approval" + (f" ({entry['approval']})" if entry["approval_id"] else "")
             + (f"; stopped the attempt of {', '.join('#%d' % i for i in stopped)}: the next launch of it uses no attempt" if stopped else "")
             + f"; adjustments used {len(adjustment_rows(record))} of {run.config['workflow_policy']['max_adjustments']}",
             f"run.py launch {new_task}")


def contract_edges(run, owners, approval, instance):
    """Move the upstream edges of a stage (its tasks `owners` and their approval decision) to the stages that wait for it, as `add`
    does for a stage it leaves out: each dependent gets every upstream task and approval, loses the stage and its approval.
    A dependent left with nothing to wait for says why it has no dependency. Returns (dependents, upstream)."""
    inside = set(owners) | ({approval} if approval else set())
    shown = {t: run.show(t) for t in owners}
    upstream = []
    for tid in owners:
        upstream += [d for d in ref_ids(shown[tid].get("depends_on")) if d not in inside and d not in upstream]
    waiting = []
    for tid in [*owners, *([approval] if approval else [])]:
        waiting += [b for b in ref_ids(run.show(tid).get("blocks")) if b not in inside and b not in waiting]
    for d in waiting:
        have = set(ref_ids(run.show(d).get("depends_on")))
        for u in upstream:
            if u not in have:
                run.tg("dep", "add", str(d), str(u))
        for gone in inside & have:
            run.tg("dep", "rm", str(d), str(gone))
        if not upstream and not (set(ref_ids(run.show(d).get("depends_on")))):
            run.edit_meta(d, independent=f"root stage of workflow instance #{instance}")
    return waiting, upstream


def skip_task(run, tid, why):
    """End a task that never started: stage_state=skipped, then `tg done`. run.py treats a done task with no attempt and
    stage_state=skipped as terminal and never derives a merge for it."""
    run.edit_meta(tid, stage_state="skipped", skipped_why=why)
    run.board.done(tid)
    run.marked_done.append(tid)


def stage_downgrade(run, args):
    """`stage <inst> downgrade <stage> --why "..."`: leave out an optional stage that has not started. Only a stage made by `--with`
    (never a required one, one a rule requires, or one an escalation added); it counts in `max_adjustments`. The edges of the
    stage, tasks and approval decisions, move to its dependents first (contract_edges); only then is it marked skipped and its
    approval closed. Marking it done alone would let a dependent start before the stage's upstream was merged and approved."""
    node, record, found = instance_stages(run, args)
    refuse_ended_instance(record, args.id)
    sid = args.stage
    why = (args.why or "").strip()
    if not why:
        raise Refused('downgrade needs --why "<one line: why the stage is not needed>"')
    if sid not in found:
        raise Refused(f"#{args.id} has no stage {sid}; its stages are {', '.join(found) or 'none'}")
    parts = [run.show(t["id"]) for t in found[sid]]
    origin = {(p.get("meta") or {}).get("stage_origin") for p in parts}
    if "escalate" in origin:
        raise Refused(f"stage {sid} was added by an escalation; it is not downgraded")
    entry = next((e for e in record.get("stages") or [] if e["id"] == sid), {})
    ruled = next((a["rule"] for a in record.get("rules") or [] if a.get("stage") == sid and a.get("action") in RULE_STAGE_ACTIONS), None)
    if ruled:
        rule = ruled
        raise Refused(f"rule {rule} requires stage {sid}; a stage that a rule requires is not downgraded")
    if origin != {"with"}:
        raise Refused(f"stage {sid} is required by workflow {record.get('workflow')}; only an optional stage (one made with --with) is downgraded")
    for part in parts:
        if wanted_attempt(part) is not None or part["status"] != "open":
            raise Refused(f"stage {sid} (#{part['id']}) has started; a stage is downgraded only before its first attempt")
    refuse_past_limit(run, record, args.id, f"a downgrade of {sid}")
    row = check_from_row(run, args, found)
    owners = [p["id"] for p in parts]
    approval = next((p["meta"]["approval_id"] for p in parts if (p.get("meta") or {}).get("approval_id")), None)
    waiting, upstream = contract_edges(run, owners, approval, args.id)
    if approval:
        dec = run.show(approval)
        if dec["status"] != "done":
            close_approval(run, dec, f"Skipped with stage {sid}: it was downgraded ({why}).", state="skipped")
    for tid in owners:
        for up in ref_ids(run.show(tid).get("depends_on")):
            run.tg("dep", "rm", str(tid), str(up))  # tg done would warn about an upstream that is not done
        skip_task(run, tid, why)
    by_id = {e["id"]: e for e in record.get("stages") or []}
    entry["skipped"] = True
    for other in by_id.values():
        if sid in (other.get("after") or []):
            other["after"] = [a for a in other["after"] if a != sid] + [a for a in entry.get("after") or [] if a not in other["after"]]
    record.setdefault("optional", {})[sid] = "downgraded"
    record.setdefault("adjustments", []).append({"kind": "downgrade", "stage": sid, "why": why, "row": row, "at": run.now(), "by": "manager",
                                                   "trigger": trigger_of(run, found, row)})
    run.edit_meta(args.id, workflow_record=record)
    run.emit("downgraded", args.id, None, None,
             f"stage {sid} ({', '.join('#%d' % i for i in owners)}) is skipped: {why}; "
             + (f"{', '.join('#%d' % i for i in waiting)} now wait for {', '.join('#%d' % i for i in upstream) or 'nothing'}" if waiting
                else "nothing waited for it")
             + f"; adjustments used {len(adjustment_rows(record))} of {run.config['workflow_policy']['max_adjustments']}")


KEEP_ON_REPLACE = ("stage", "stage_part", "stage_origin", "role", "verify_kind", "scope", "verify", "estimate", "risk", "area", "workflow_notes",
                   "split_declined", "independent")


def stage_replace(run, args):
    """`stage <inst> replace <stage>`: a new task takes the place of an abandoned stage task (the hint of `stage-orphaned`): the same
    stage, dependencies and approval decision, and the tasks that waited for the old one wait for it. The old task leaves the
    instance. At most `max_replacements` times per stage."""
    node, record, found = instance_stages(run, args)
    refuse_ended_instance(record, args.id)
    sid = args.stage
    if sid not in found:
        raise Refused(f"#{args.id} has no stage {sid}; its stages are {', '.join(found) or 'none'}")
    old = next((t for t in (run.show(x["id"]) for x in found[sid]) if (t.get("meta") or {}).get("abandoned")), None)
    if old is None:
        raise Refused(f"stage {sid} of #{args.id} has no abandoned task: replace is for the hint of `stage-orphaned`, which an abandon or record prints")
    entry = next((e for e in record.get("stages") or [] if e["id"] == sid), None)
    if entry is None:
        raise Refused(f"the record of #{args.id} has no stage {sid}")
    limit = run.config["workflow_policy"]["max_replacements"]
    if (entry.get("replaced") or 0) >= limit:
        raise Refused(f"stage {sid} was replaced {entry.get('replaced')} time{'s' * (entry.get('replaced') != 1)} already (max_replacements = {limit}): "
                      f"run.py stage {args.id} cancel --why \"<one line>\", or put the need in the report")
    ometa = old.get("meta") or {}
    upstream = ref_ids(old.get("depends_on"))
    approval = ometa.get("approval_id")
    pairs = [meta_arg(k, ometa[k]) for k in KEEP_ON_REPLACE if k in ometa and k != "independent"] + [meta_arg("replaced_from", old["id"])]
    mark = len(run.events)
    new = None
    try:
        new = cmd_add(run, argparse.Namespace(
            title=old["title"], notes=old.get("notes"), depends=upstream, blocks=[],
            independent=None if upstream else (ometa.get("independent") or f"root stage of workflow instance #{args.id}"),
            parent=args.id, type=None, start=None, due=None, promised=None, priority=old.get("priority"), workflow=None, quiet=True, meta=pairs))
        for later in ref_ids(old.get("blocks")):
            run.tg("dep", "rm", str(later), str(old["id"]))
            run.tg("dep", "add", str(later), str(new))
        if approval:
            run.edit_meta(approval, approval_for=new)
            run.edit_meta(new, approval_id=approval)
    except BaseException:
        del run.events[mark:]
        if new is not None:
            rm_new(run, [new])
        raise
    run.board.edit(old["id"], meta={"replaced_by": new}, parent=None)
    if entry.get("task") == old["id"]:
        entry["task"] = new
    if entry.get("parts"):
        entry["parts"] = [new if p == old["id"] else p for p in entry["parts"]]
    entry["replaced"] = (entry.get("replaced") or 0) + 1
    entry.setdefault("replaced_tasks", []).append(old["id"])
    record.setdefault("adjustments", []).append({"kind": "replace", "stage": sid, "task": old["id"], "new": new, "why": ometa.get("abandoned_why"),
                                                 "row": None, "at": run.now(), "by": "manager", "trigger": "orphan"})
    run.edit_meta(args.id, workflow_record=record)
    run.emit("stage-replaced", args.id, None, None,
             f"stage {sid}: #{new} replaces the abandoned #{old['id']}; it has the same dependencies"
             + (f" and the approval decision #{approval}" if approval else "") + f"; replacement {entry['replaced']} of {limit}",
             f"run.py launch {new}")


def stage_cancel(run, args):
    """`stage <inst> cancel --why "..."`: end the instance after an orphan. Every stage that has not started is skipped, every stage
    that still runs, in a parallel branch too, is abandoned (its sessions stop), every approval decision ends, and the instance
    is marked ended. The instance is not marked done: a task that waits for it never starts, as after an abandon."""
    node, record, found = instance_stages(run, args)
    refuse_ended_instance(record, args.id)
    why = (args.why or "").strip()
    if not why:
        raise Refused('cancel needs --why "<one line>"')
    tasks = [run.show(t["id"]) for ts in found.values() for t in ts]
    orphans = [t for t in tasks if (t.get("meta") or {}).get("abandoned")]
    if not orphans:
        raise Refused(f"no stage of #{args.id} is abandoned: cancel is for the hint of `stage-orphaned`, which an abandon or record prints")
    abandoned, skipped, kept, approvals = [], [], [], []
    run.cancelling = {*getattr(run, "cancelling", set()), args.id}
    for t in sorted(tasks, key=lambda x: x["id"]):
        meta = t.get("meta") or {}
        if t["status"] in FINISHED or meta.get("abandoned") or meta.get("merged_at") or task_phase(t) == "merged":
            kept.append(t["id"])
        elif t["status"] == "in_progress":
            cmd_abandon(run, argparse.Namespace(id=t["id"], mode=CANCELLED, why=f"instance #{args.id} was cancelled: {why}"))
            abandoned.append(t["id"])
        else:
            skip_task(run, t["id"], f"instance #{args.id} was cancelled: {why}")
            skipped.append(t["id"])
    for entry in record.get("stages") or []:
        if entry.get("approval_id"):
            dec = run.show(entry["approval_id"])
            if dec["status"] != "done":
                close_approval(run, dec, f"Cancelled with instance #{args.id}: {why}.", state="cancelled")
                approvals.append(dec["id"])
    waiting = [b for b in ref_ids(run.show(args.id).get("blocks")) if run.show(b)["status"] not in FINISHED]
    record["ended"] = {"kind": "cancelled", "why": why, "at": run.now(), "abandoned": abandoned, "skipped": skipped, "approvals": approvals}
    record.setdefault("adjustments", []).append({"kind": "cancel", "stage": None, "why": why, "row": None, "at": record["ended"]["at"],
                                                 "by": "manager", "trigger": "orphan"})
    run.edit_meta(args.id, workflow_record=record, abandoned=CANCELLED, abandoned_why=why)
    ids = lambda rows: ", ".join(f"#{i}" for i in rows) or "none"
    drop_notices(run, "decision", set(approvals))
    queue_notice(run, "workflow-cancelled", args.id, None, f"Workflow instance #{args.id} {node['title']} was cancelled: {why}"
                 + (f"; {ids(waiting)} wait for it and never start" if waiting else ""),
                 "nothing is waiting for it" if not waiting else f"decide for {ids(waiting)}: create the work again, or drop them")
    run.emit("workflow-cancelled", args.id, None, None,
             f"{why}: abandoned {ids(abandoned)} (still running or waiting for their merge), skipped {ids(skipped)} (not started), "
             f"closed the approvals {ids(approvals)}; already merged, skipped or abandoned: {ids(kept)}"
             + (f"; {ids(waiting)} wait for the instance and never start" if waiting else ""),
             "put it in the report" + (f"; decide for {ids(waiting)}: create the work again, or drop them" if waiting else ""))


def stage_expand(run, args):
    """`stage <inst> expand --from-row <result> | --workflow <name>`: the investigate stage of a `figure-it-out` instance decided the
    rest. The `workflow-plan` block of its report names a workflow, or lists stages (an ad-hoc plan). The hard rules are applied
    now (the `deferred-to-expand` rows of the record); every new root stage depends on the investigate stage and its approval."""
    node, record, found = instance_stages(run, args)
    refuse_ended_instance(record, args.id)
    catalog = load_workflows(run)
    if catalog.problems:
        raise Refused("fix the workflow files first (`run.py workflows --check`):\n  " + "\n  ".join(catalog.problems))
    base = catalog.workflows.get(record.get("workflow"))
    deciding = next((s for s in base.stages if s.decides), None) if base else None
    decider = next((e for e in record.get("stages") or [] if deciding and e["id"] == deciding.id), None)
    if record.get("expanded"):
        raise Refused(f"instance #{args.id} was expanded already ({record['expanded'].get('workflow')} at {record['expanded'].get('at')})")
    if decider is None or decider["id"] not in found:
        raise Refused(f"#{args.id} is not an instance of a workflow that decides its stages (figure-it-out); expand is for it")
    inv = decider["id"]
    parts = found[inv]
    if any(t["status"] != "done" for t in parts):
        raise Refused(f"stage {inv} is not merged yet; expand reads its report: run it at the approval of {inv}")
    if bool(args.workflow) == bool(args.from_row):
        raise Refused("expand needs one of --from-row <result id> (the investigate report with the workflow-plan block) or --workflow <name>")
    plan_row, plan_why, named, listed = None, "", None, None
    if args.from_row:
        row = check_from_row(run, args, found)
        wanted = int(row.partition("#")[0])
        result = next((r for t in parts for r in run.results_for(t["id"]) if r["id"] == wanted and r["kind"] == "task"), None)
        if result is None:
            raise Refused(f"--from-row {wanted} is not a report of stage {inv}")
        try:
            plan = wfl.parse_plan(result.get("body") or "")
        except ValueError as exc:
            raise Refused(str(exc))
        plan_row, plan_why = row, plan.get("why") or ""
        named, listed = plan.get("workflow"), plan.get("stages")
    else:
        named = args.workflow
    if named is not None:
        wf = catalog.workflows.get(named)
        if wf is None or wf.errors:
            raise Refused(f"no workflow named {named!r}; available workflows: {', '.join(sorted(n for n, w in catalog.workflows.items() if not w.errors)) or 'none'}")
        if any(s.decides for s in wf.stages):
            raise Refused(f"workflow {named} decides its own stages; a plan names the workflow that does the work")
    else:
        wf = wfl.adhoc_workflow(listed, catalog.library, role_status(run))
        if wf.errors:
            raise Refused("the plan is not a workflow:\n  " + "\n  ".join(wf.errors))
    taken = {e["id"] for e in record.get("stages") or []}
    meta = meta_pairs(args.meta)
    scope = str(meta.get("scope") or record.get("scope") or "").strip()
    verify = str(meta.get("verify") or record.get("verify") or "").strip()
    area = (node.get("meta") or {}).get("area")
    deferred = {a["rule"] for a in record.get("rules") or [] if a.get("action") == "deferred-to-expand"}
    rules = matching_rules_for_paths(run, write_paths(scope) | write_paths(record.get("scope")), area)  # the paths of the instance, new and old
    rules += [r for r in run.config.get("workflow_rule") or [] if r["name"] in deferred and r not in rules]  # a deferred rule applies whatever the new SCOPE
    if named is not None:
        wf, plan, applied = plan_with_rules(catalog, wf, rules, args.with_, args.skip)
    else:
        plan, applied = wfl.build_plan(wf, [], []), []
        for r in rules:
            kind = r.get("require_stage")
            stage = wfl.rule_kind(wf, kind) if kind else None
            if kind and stage is None:
                raise Refused(f"rule {r['name']} requires a {kind} stage and the plan has none: add {{id: {kind}}} to it, or name a workflow "
                              "that has it with --workflow")
            applied.append({"rule": r["name"], "action": "satisfied", "stage": stage.id} if stage else {"rule": r["name"], "action": "matched"})
    clash = [s.id for s in plan.stages if s.id in taken]
    if clash:
        raise Refused(f"the plan has a stage named {clash[0]}, which the instance has already")
    for stage in plan.stages:
        if stage.scope == "instance" and not scope:
            raise Refused(f'stage {stage.id} writes the instance SCOPE: add --meta scope="<paths it may write; paths it may not>"')
        if stage.verify != "design-doc" and not (verify or stage.verify_cmd):
            raise Refused(f'stage {stage.id} needs a VERIFY: add --meta verify="<exact commands or checks>"')
    why, acceptance = parse_notes(node.get("notes"))
    risk = max((r["risk"] for r in rules if r.get("risk")), key=lambda v: RISK_RANK[v], default=None)
    meta_node = node.get("meta") or {}
    passed = [meta_arg(k, v) for k, v in meta_node.items() if k not in ("workflow", "workflow_record", "risk", "independent", "stage", "scope", "verify", "estimate")]
    gate = [decider["task"], *([decider["approval_id"]] if decider.get("approval_id") else [])]
    maker = argparse.Namespace(title=node["title"], depends=gate, priority=node.get("priority"))
    created, decisions, entries = {}, {}, []
    mark = len(run.events)
    try:
        for stage in plan.stages:
            created[stage.id] = create_stage(run, maker, wf, stage, plan, args.id, created, decisions, entries, passed, risk, rules, scope, verify,
                                             why, acceptance, run.config["workflow_policy"]["design_dir"], wfl.slug(node["title"]),
                                             f"root stage of workflow instance #{args.id}")
    except BaseException:
        del run.events[mark:]
        failed = rm_new(run, [*created.values(), *decisions.values()])
        run.emit("workflow-rollback", args.id, None, None, f"expand failed; the instance #{args.id} is as it was"
                 + (f"; could not remove {', '.join(failed)}" if failed else ""), "remove them by hand: tg rm <id>" if failed else None)
        raise
    now = run.now()
    record["stages"] = [*(record.get("stages") or []), *entries]
    effect = {a["rule"]: a for a in applied}
    for row in record.get("rules") or []:
        if row.get("action") == "deferred-to-expand" and row["rule"] in effect:  # the deferred row names what it did at last
            row["resolved"] = {"action": effect[row["rule"]]["action"], "stage": effect[row["rule"]].get("stage"), "at": now}
    record["rules"] = [*(record.get("rules") or []), *[dict(a, at=now, via="expand") for a in applied]]
    record["scope"], record["verify"] = scope, verify
    record["expanded"] = {"workflow": wf.name if named is not None else "adhoc", "from": base.name, "row": plan_row, "why": plan_why, "at": now,
                          "stages": [s.id for s in plan.stages]}
    record["workflow"] = wf.name if named is not None else "adhoc"
    run.edit_meta(args.id, workflow_record=record, workflow=record["workflow"])
    approval = decider.get("approval_id")
    state = (run.show(approval).get("meta") or {}).get("approval_state") if approval else None
    roots = [created[s.id] for s in plan.stages if not plan.after[s.id]]
    run.emit("workflow-expanded", args.id, None, None,
             f"{record['workflow']}: stages " + ", ".join(f"{e['id']} #{e['task']}" for e in entries) + choice_text({"answers": None}, applied)
             + (f"; {plan_why}" if plan_why else "") + f"; every first stage waits for {inv}" + (" and its approval" if approval else ""),
             (f"run.py stage {args.id} approve {inv}" if approval and run.show(approval)["status"] != "done" and state in ("pending", "open")
              else f"run.py launch {roots[0]}" if roots else None))
    for app in applied:
        run.emit("workflow-rule", args.id, None, None, f"{app['rule']}: {app['action']}" + (f" stage {app['stage']}" if app.get("stage") else ""))


def end_attempt(run, task, mode, why, outcome="abandoned"):
    """Stop the live sessions of an in-progress task, record the attempt as abandoned with `mode` and `why` and the `cost` of the
    task (`outcome`: abandoned or dropped; an earlier one stays), and clean up what
    the task left (mailbox, verifier folders, scratch, proof, ci refs, merge gate). Returns the words that the abandon and drop
    lines share: (attempt, what the line says about the kept worktrees and the open request)."""
    tid = task["id"]
    phase = next_phase(task, "abandon")  # before any session stops
    meta = task.get("meta") or {}
    attempt = wanted_attempt(task)
    closed = unmerged(task)
    withdraw_hold(run, task, "the attempt was abandoned")
    for s in own_sessions(run, tid, "task"):
        if s.live:
            stop_session(run, s.sid)
            run.add_result(tid, "task", attempt, "manager", "ABANDONED",
                           f"Session: {s.sid}\nWorktree: {s.worktree(run.root)}\nAbandoned: {mode}\nWhy: {why}")
    for s in own_sessions(run, tid, "verify"):  # a verifier gets no row, only its session recorded
        if s.live:
            record_row(run, task, s, attempt)
            stop_session(run, s.sid)
    stop_kept(run, task, attempt, "the task is abandoned")
    rows = run.results_for(tid) if attempt is not None else []
    if message_rows(rows):
        if not task_rows(rows, attempt) and Thread(rows, task, attempt).holds():
            # a parked asker (or a session whose row is gone) holds an open thread and has no live process: abandon ends
            # the attempt as stop does, so that `launch --attempt` is not refused for an ask nobody can answer
            run.add_result(tid, "task", attempt, "manager", "ABANDONED", f"Worktree: {task_worktree(run, tid)}\nAbandoned: {mode}\nWhy: {why}")
        carry_thread(run, task, attempt)
    if closed or merge_gate(task):  # first: a crash before the abandoned write leaves a waiting task, and record gates it again
        clear_merge_gate(run, task)
    run._sessions = None  # the sessions stopped above
    cost, sessions = (None, None) if meta.get("cost") else try_cost(run, task, outcome)
    run.edit_args(tid, [meta_arg("abandoned", mode), meta_arg("abandoned_why", why), meta_arg("phase", phase),
                        *([meta_arg("cost", cost)] if cost else [])])
    if sessions:
        run.edit_meta(tid, sessions=sessions)
    drop_mailbox(run, task, history=False)
    removed = set(drop_verifier_folders(run, task))
    drop_scratch(run, task, folder_gone=False)
    drop_proof(run, task, folder_gone=False)
    drop_ci_refs(run, task)
    names = {s.wtname for s in own_sessions(run, tid)}
    if os.path.isdir(run.wt_dir):
        names |= {e for e in os.listdir(run.wt_dir) if (wt_kind(e) or (None, None))[1] == tid}
    names = {n for n in names if n not in removed}
    request = (f"; request {run.label(int(meta['pr']))} stays open"
               + (" and record no longer follows it" if closed else "") + ", close it on the host by hand"
               if run.pr_mode and meta.get("pr") else "")
    if closed and not request:  # it was closed and waited for its merge
        request = f"; branch {task_branch(tid)} at {str(meta['verdict_ref'])[:7]} is not merged and stays"
    return attempt, (f"worktrees kept: {', '.join(sorted(names)) or 'none'}; "
                     "list them in the report for the operator to remove" + request)


def cmd_abandon(run, args):
    tid = args.id
    why = (args.why or "").strip()
    if not why:
        raise Refused(f"abandon needs --why \"<one line: what happened and why the task is dropped>\" besides the reason code "
                      f"{args.mode}; the codes are {', '.join(ABANDON_MODES)}")
    task = run.show(tid)
    if task["status"] != "in_progress":
        raise Refused(f"#{tid} is not in progress" + (f"; run.py drop {tid} --why \"<one line>\" retires a task that will not be done"
                                                      if task["status"] == "open" else ""))
    if task_phase(task) == "merged":
        raise Refused(f"#{tid} is merged and not yet done; run.py record finishes it")
    restore_lost_sessions(run, task)
    attempt, kept = end_attempt(run, task, args.mode, why)
    run.emit("abandoned", tid, attempt, None, f"({args.mode}: {why}): {kept}")
    if note := orphan_note(run, run.show(tid)):
        run.emit("stage-orphaned", tid, None, None, *note)


def cmd_drop(run, args):
    tid = args.id
    why = (args.why or "").strip()
    if not why:
        raise Refused("drop needs --why \"<one line: why the task will not be done>\"")
    task = run.show(tid)
    if task["status"] == "dropped":
        meta = task.get("meta") or {}
        if not any(s.live for s in own_sessions(run, tid)) and (meta.get("abandoned") or not meta.get("attempt")):
            raise Refused(f"#{tid} is dropped already; tg reopen {tid} brings it back")
        restore_lost_sessions(run, task)  # a drop that stopped before its sessions did: finish it
        attempt, kept = end_attempt(run, task, "operator", why, "dropped")
        run.emit("dropped", tid, attempt, None, f"({why}): {kept}")
        return
    if task["status"] == "done":
        raise Refused(f"#{tid} is done; tg reopen {tid} first if it must be dropped")
    if task_phase(task) == "merged":
        raise Refused(f"#{tid} is merged and not yet done; run.py record finishes it")
    if (task.get("meta") or {}).get("stage") and task.get("parent") is not None:
        raise Refused(f"#{tid} is stage {task['meta']['stage']} of workflow instance #{task['parent']}; a stage cannot be dropped alone: "
                      f"re-plan the instance (run.py stage {task['parent']} replace {task['meta']['stage']}, or "
                      f"run.py stage {task['parent']} cancel --why \"<one line>\")")
    if task["type"] == "milestone" or task.get("parts"):
        raise Refused(f"#{tid} is a {'milestone' if task['type'] == 'milestone' else 'summary'}: its status is derived, so it cannot be dropped")
    started = task["status"] == "in_progress"
    if started:
        restore_lost_sessions(run, task)
    run.board.drop_task(tid, why)
    try:
        run.board.flush()  # Taskgraph's own check of the dependents comes first: a refusal leaves every session running
    except codehost.HostError as e:
        if isinstance(e, brd.Conflict) or f"#{tid} is needed by" not in str(e):
            raise
        raise Refused(str(e).split("tg apply failed:", 1)[-1].strip().removeprefix("error:").strip()) from None
    detail, attempt = f"({why})", None
    if started:
        attempt, kept = end_attempt(run, task, "operator", why, "dropped")
        detail += f": {kept}"
    run.emit("dropped", tid, attempt, None, detail)


def scratch_state(run, tid, known):
    """(state, why) of the task behind a scratch folder. `known` is the set of task ids of Taskgraph. The state is
    `running` (a session runs, or the task is in progress and not closed), `done`, `dropped`, `abandoned`, `waiting` (closed, waits
    for its merge), `unknown` (Taskgraph has no such task) or `failed` (the `tg show` of the task failed; `why` says how)."""
    if tid not in known:
        return "unknown", None
    try:
        task = run.show(tid)
    except Refused as exc:
        return "failed", first_line(str(exc))
    meta = task.get("meta") or {}
    if any(s.live and not s.ghost for s in own_sessions(run, tid)):
        return "running", None
    if meta.get("abandoned"):
        return "abandoned", None
    if task["status"] == "done" or task_phase(task) == "merged":
        return "done", None
    if task["status"] == "dropped":
        return "dropped", None
    return ("waiting" if awaiting(task) else "running"), None


def cmd_cleanup(run, args):
    """List, or with --apply remove, the scratch folders of in-task verifiers under <run dir>/scratch whose task is done
    or abandoned, or that nothing changed in for --older-than days (the newest file or folder time in the tree) when no
    session of their task runs and the task is not in progress. Keeps the small files like remove_scratch. Never touches
    a task that runs; ignores merge.remove_worktrees, because the operator asked."""
    if not args.scratch:
        raise Refused("cleanup needs --scratch: the only thing it cleans")
    if args.older_than is not None and args.older_than < 0:
        raise Refused("--older-than takes a number of days, 0 or more")
    run._sessions = None
    names = scratch_folders(run)
    known = {t["id"] for t in run.listing(statuses=STAGE_STATUSES)} if names else set()  # every status
    found = removed = 0
    for name in names:
        tid = int(VERIFY_WT.match(name).group(1))
        path = os.path.join(scratch_root(run), name)
        try:
            size, newest = tree_stats(path)
        except OSError:  # gone since the listing
            continue
        state, why = scratch_state(run, tid, known)
        old = args.older_than is not None and time.time() - newest >= args.older_than * 86400
        label = f"{name} ({human_bytes(size)})"
        if state == "failed":
            run.emit("scratch", tid, None, None, f"{label}: kept, tg failed: {why}")
        elif state == "running":
            run.emit("scratch", tid, None, None, f"{label}: kept, task running")
        elif state in ("done", "abandoned", "dropped") or old:
            found += size
            if not args.apply:
                because = state if state in ("done", "abandoned", "dropped") else f"older than {args.older_than:g} days, task {state}"
                run.emit("scratch", tid, None, None, f"{label}: would remove ({because})")
            else:
                removed += remove_scratch(run, tid, name)
        else:
            run.emit("scratch", tid, None, None, f"{label}: kept, task {state}")
    run.emit("scratch", None, None, None,
             f"{human_bytes(removed) + ' removed' if args.apply else human_bytes(found) + ' would be removed'}"
             + ("" if args.apply else "; rerun with --apply to remove them"))
