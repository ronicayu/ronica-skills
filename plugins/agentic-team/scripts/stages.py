"""A workflow instance's stages: approve, recheck, choose again, split; and `workflows`."""

import argparse
import datetime
import re
import sys
import types

import workflow_stats as wst
import workflows as wfl
from adding import (approval_notes, choice_text, cmd_add, create_approval, create_stage, is_file_path, plan_with_rules,
                    scope_overlaps, stage_dict)
from answers import decide_core
from attempts import ref_ids
from brief_reports import NOT_WRITE, write_paths
from briefs import parse_notes
from decisions import answers_of, close_approval, decision_line, LEVEL, meta_pairs, open_approval, RISK_RANK, STAGE_STATUSES
from lifecycle import CLOSED, FINISHED, is_instance, meta_arg, Refused, task_phase, wanted_attempt
from notices import queue_notice
from report_rules import follow_ups
from roles import load_workflows
from textutil import due_time, first_line, minutes_since, parse_since


def collect_stats(run, since):
    """The instance dicts of `workflow_stats` for the instances created since `since` (None: all)."""
    rows = run.all_rows()
    tasks = run.listing(statuses=STAGE_STATUSES)
    decisions = {t["id"]: t for t in run.listing(("decision",), STAGE_STATUSES)}
    children: dict = {}
    for t in tasks:
        if (t.get("meta") or {}).get("stage") and t.get("parent") is not None and t["type"] == "task":
            children.setdefault(t["parent"], []).append(t)
    results: dict = {}
    for r in rows:
        results.setdefault(r["task_id"], []).append(r)
    found = []
    for t in sorted(tasks, key=lambda x: x["id"]):
        meta = t.get("meta") or {}
        record = meta.get("workflow_record")
        if not (is_instance(t) and isinstance(record, dict)):
            continue
        made = wst.parse_time(t.get("created_at"))
        if since is not None and (made is None or made < since):
            continue
        found.append({"id": t["id"], "title": t["title"], "created_at": t.get("created_at"), "record": record,
                      "stages": [stage_dict(c, results.get(c["id"], []), decisions) for c in sorted(children.get(t["id"], []), key=lambda x: x["id"])]})
    return found


def workflow_stats_command(run, args):
    """`workflows --stats [--since <date>] [--json]`: the retro read of the workflow records. Read only, deterministic, no model."""
    since = parse_since(args.since, run.run_dir) if args.since else None
    instances = collect_stats(run, since)
    stats = wst.compute(instances)
    proposals = wst.propose(instances, stats)
    label = since.date().isoformat() if since else None
    if run.json:
        run.payload = {"since": label, "stats": stats, "proposals": proposals}
    else:
        run.text = wst.render(stats, proposals, label)


def cmd_workflows(run, args):
    """List every workflow with its source, description and stages. Read only. Exits 1 when a file is broken. With --check
    only the problems are printed; with --pick-prompt, the pick prompt."""
    if args.stats_json:
        run.json = True
    if args.stats:
        return workflow_stats_command(run, args)
    catalog = load_workflows(run)
    problems = catalog.problems
    if args.resolve:
        if problems:
            raise Refused("fix the workflow files first (`run.py workflows --check`):\n  " + "\n  ".join(problems), 1)
        answers, res = answers_of(run, catalog, args.resolve)
        run.emit("workflow-picked", None, None, None, f"answers {answers[0]} and {answers[1]} resolve to {res.workflow} by {res.rule}"
                 + (f"; unsure, so {run.config['workflow_policy']['when_unsure']}" if res.unsure else "") + " (nothing recorded)")
        return
    if args.pick_prompt:
        if args.seed is None:
            raise Refused("--pick-prompt needs --seed <n>: the same seed gives the same order of the options")
        shared = catalog.library.errors + catalog.errors
        if shared:
            raise Refused("fix the stage library first (`run.py workflows --check`):\n  " + "\n  ".join(shared), 1)
        usable = {n: w for n, w in catalog.workflows.items() if not w.errors}
        warnings = [f"workflow {n} is left out of the prompt: {w.errors[0]}" for n, w in sorted(catalog.workflows.items()) if w.errors]
        if not usable:
            raise Refused("no workflow is usable; fix the workflow files (`run.py workflows --check`):\n  " + "\n  ".join(problems), 1)
        notes = ""
        if args.notes_file:
            try:
                with open(args.notes_file, encoding="utf-8") as fh:
                    notes = fh.read()
            except (OSError, UnicodeDecodeError) as exc:
                raise Refused(f"cannot read --notes-file {args.notes_file}: {exc}")
        prompt, order = wfl.pick_prompt(wfl.Catalog(catalog.library, usable), args.seed, args.title or "", notes, args.scope or "")
        if run.json:
            run.payload = {"seed": args.seed, "options": order, "prompt": prompt, "warnings": warnings}
        else:
            for warning in warnings:
                print(f"warn: {warning}", file=sys.stderr)
            run.text = prompt
        return
    rows = []
    for name in sorted(catalog.workflows):
        wf = catalog.workflows[name]
        rows.append({"name": name, "source": wf.where, "path": wf.path, "description": wf.description,
                     "stages": [s.as_dict() for s in wf.stages], "chain": wf.chain, "words": None if wf.errors else wf.words,
                     "errors": wf.errors, "warnings": wf.warnings})
        for warning in wf.warnings:
            run.emit("warn", None, None, None, warning)
        if wf.errors:
            for error in wf.errors:
                run.emit("workflow-broken", None, None, None, f"{name} ({wf.where}): {error}")
        elif not args.check:
            run.emit("workflow", None, None, None, f"{name} ({wf.where}); {wf.description}; stages: {wf.chain}")
    for error in catalog.library.errors + catalog.errors:
        run.emit("workflow-broken", None, None, None, error)
    if args.check and not problems:
        run.emit("workflows-checked", None, None, None, f"{len(rows)} workflows and {len(catalog.library.types)} stage types: ok")
    if run.json:
        run.payload = rows
    if problems:
        raise Refused(f"{len(problems)} workflow problem{'s' * (len(problems) != 1)}; fix {'them' if len(problems) != 1 else 'it'} "
                      "before a workflow runs", 1)


def approve_due(run, snap):
    """Apply the default of each open approval decision whose due time has passed: `approve`, written in its notes."""
    if run.dry_run:
        return
    decisions = snap.decisions
    if any((d.get("meta") or {}).get("approval_state") for d in decisions):
        decisions = snap.decisions = run.listing(("decision",), ("open", "in_progress"))
    for d in list(decisions):
        meta = d.get("meta") or {}
        stage = snap.by_id.get(meta.get("approval_for"))
        if meta.get("approval_state") == "pending" and stage and stage["status"] == "done":
            open_approval(run, stage, run.show(d["id"]))
    decisions = snap.decisions = run.listing(("decision",), ("open", "in_progress"))
    now = datetime.datetime.now(datetime.timezone.utc)
    for d in list(decisions):
        meta = d.get("meta") or {}
        if meta.get("approval_state") != "open" or not meta.get("due_at") or meta.get("on_timeout") == "hold" and meta.get("approval_level") == "human":
            continue
        due = due_time(run, meta["due_at"], d["id"])
        if due is None or now < due:
            continue
        # decide takes the locks and reads the node again: `stage approve` or the page may have answered it since the list was read
        try:
            code, payload = decide_core(run, d["id"], types.SimpleNamespace(
                choice=None, custom=None, note=None, via="default", by="run.py", default=True, override=False, replanned=False))
        except Refused as exc:  # a lock timeout or a failing tg: the approval waits for the next drain, the others go on
            run.emit("warn", d["id"], None, None, f"approval #{d['id']}: the default could not be applied: {first_line(str(exc))}")
            continue
        answered = code != 0
        snap.decisions.remove(d)
        if not answered:
            run.edit_meta(d["id"], decided_seen=payload["row"])  # the approval-due line below is this drain's report of it
            run.emit("approval-due", d["id"], None, None,
                     f"the {meta.get('approval_level')} approval of {meta.get('approval_stage')} passed its due time {meta['due_at']}; "
                     "applied the default: approve")


def instance_stages(run, args):
    """(the instance node, its record, {stage id: [the tasks of the stage]}) for the id of `stage`."""
    node = run.show(args.id)
    record = (node.get("meta") or {}).get("workflow_record")
    if not isinstance(record, dict):
        raise Refused(f"#{args.id} is not a workflow instance; run.py add --workflow creates one")
    found = {}
    for task in run.listing(statuses=STAGE_STATUSES, parent=args.id):
        sid = (task.get("meta") or {}).get("stage")
        if sid:
            found.setdefault(sid, []).append(task)
    return node, record, found


def untriaged_decisions(run, tid):
    """The `decision:` follow-up lines of the task's reports that no `triage` row names, as `<result>#<line>`."""
    rows = run.results_for(tid)
    triaged = {m.group(1) for r in rows if r["kind"] == "triage" and (m := re.search(r"(?m)^Row: (\S+)$", r.get("body") or ""))}
    return [f"{r['id']}#{n}" for r in rows if r["kind"] in ("task", "verify")
            for n, (label, _) in enumerate(follow_ups(r.get("body")), 1) if label == "decision" and f"{r['id']}#{n}" not in triaged]


def stage_node(run, args, found):
    if args.stage not in found:
        raise Refused(f"#{args.id} has no stage {args.stage}; its stages are {', '.join(found) or 'none'}")
    return found[args.stage][0]


def stage_approve(run, args):
    node, record, found = instance_stages(run, args)
    stage = stage_node(run, args, found)
    did = (stage.get("meta") or {}).get("approval_id")
    if not did:
        raise Refused(f"stage {args.stage} of #{args.id} has no approval to answer: its approval is auto")
    decision = run.show(did)
    dmeta = decision.get("meta") or {}
    if decision["status"] == "done":
        run.emit("approved", did, None, None, f"{args.stage} of #{args.id} is approved already")
        return
    unmerged_parts = [t["id"] for t in found[args.stage] if t["status"] != "done"]
    if unmerged_parts:
        raise Refused(f"stage {args.stage} ({', '.join('#%d' % i for i in unmerged_parts)}) is not merged yet; its approval opens "
                      "when every part of it has merged")
    level = dmeta.get("approval_level")
    if args.default:
        if dmeta.get("approval_state") != "open":
            raise Refused(f"the approval of {args.stage} is not open, so it is not due: run.py record opens it when it sees the merge")
        if dmeta.get("on_timeout") == "hold" and level == "human":
            raise Refused(f"the approval of {args.stage} holds until the owner answers (its rule sets on_timeout = \"hold\"); "
                          f"run.py stage {args.id} approve {args.stage} --by operator once the owner has")
        if minutes_since(dmeta.get("due_at") or "") <= 0:
            raise Refused(f"the approval of {args.stage} is due {dmeta.get('due_at') or 'at an unknown time'}; --default applies after it")
        close_approval(run, decision, f"Approved by default at {run.now()}: nobody answered by {dmeta['due_at']}.",
                       outcome="defaulted", by="run.py")
        run.emit("approved", did, None, None, f"{args.stage} of #{args.id}: approved by default")
        return
    if level == "human" and args.by != "operator":
        raise Refused(f"the approval of {args.stage} is the owner's: run.py stage {args.id} approve {args.stage} --by operator "
                      "once the owner has answered, or --default after the due time")
    declined = False
    if args.by == "operator" and level == "manager":
        run.emit("warn", did, None, None, f"--by operator answers the manager approval of {args.stage} without the triage and split checks")
    if args.by == "manager":
        problems = [f"decision follow-up {row} is not triaged (run.py triage {part['id']} --row {row} --to ...)"
                    for part in found[args.stage] for row in untriaged_decisions(run, part["id"])]
        later = [b["id"] if isinstance(b, dict) else b for b in decision.get("blocks") or []]
        entries = {e["id"]: e for e in record.get("stages") or []}
        for tid in later:
            sid = (run.show(tid).get("meta") or {}).get("stage")
            if sid and entries.get(sid, {}).get("split") and not any((t.get("meta") or {}).get("stage_part") for t in found.get(sid, [])) \
                    and not (found[sid][0].get("meta") or {}).get("split_declined"):
                if args.decline_split:
                    run.edit_meta(found[sid][0]["id"], split_declined=args.decline_split.strip())
                    declined = True
                else:
                    problems.append(f"stage {sid} may be split and is not: run.py stage {args.id} split {sid} --part \"<title>\" "
                                    f"--meta scope=..., or --decline-split \"<one line>\"")
        if problems:
            raise Refused(f"the approval of {args.stage} cannot be answered yet:\n  " + "\n  ".join(problems))
    if args.decline_split and not declined:
        run.emit("warn", did, None, None, f"--decline-split ignored: no stage after {args.stage} may be split and is not split yet")
    note = (args.note or "").strip()
    held = dmeta.get("on_timeout") == "hold" and level == "human"  # it had no deadline: it waited for the owner
    close_approval(run, decision, f"Approved by {args.by} at {run.now()}" + (f": {note}" if note else "."),
                   outcome="held" if held else "approved", by=args.by)
    run.emit("approved", did, None, None, f"{args.stage} of #{args.id}: approved by {args.by}")


def instance_scope_paths(node, record, found):
    """The write paths of an instance now: the SCOPE of its record and the SCOPE of every stage task that is not skipped."""
    paths = set(write_paths(record.get("scope")))
    for tasks in found.values():
        for task in tasks:
            if (task.get("meta") or {}).get("stage_state") != "skipped":
                paths |= write_paths((task.get("meta") or {}).get("scope"))
    return paths


def add_rule_approval(run, rule, entry, asked, found, started=None):
    """A rule raised the approval of a stage that had none (`auto`): create its decision as `create_stage` would, a decision under
    the instance that depends on every part of the stage, pending or, when every part has merged, open. The stages that wait
    for the stage and have not started wait for it too. Returns its state (`created-pending` or `created-open`), or None
    when the stage has no task that counts. A stage after it that has started gets no edge (it cannot wait for what it began
    without); its id goes into `started` (stage id -> task ids) for the report."""
    tasks = sorted((t for t in found.get(entry["id"], []) if (t.get("meta") or {}).get("stage_state") != "skipped"), key=lambda t: t["id"])
    if not tasks:
        return None
    ids, instance = [t["id"] for t in tasks], tasks[0]["parent"]
    node = create_approval(run, instance, run.show(instance)["title"], entry["id"], ids, asked, asked == "human" and rule.get("on_timeout") == "hold")
    run.edit_meta(ids[0], approval_id=node)
    entry["approval_id"] = node
    for tid in ids:
        for later in ref_ids(run.show(tid).get("blocks")):
            follower = run.show(later) if later not in ids and later != node else None
            if follower and wanted_attempt(follower) is None and follower["status"] == "open":
                run.tg("dep", "add", str(later), str(node))
            elif follower and started is not None:
                started.setdefault(entry["id"], []).append(later)
    if all(t["status"] == "done" for t in tasks):
        open_approval(run, run.show(ids[0]))
    state = (run.show(node).get("meta") or {}).get("approval_state")
    run.emit("workflow-rule", node, None, None, f"{rule['name']}: created the {asked} approval decision #{node} of stage {entry['id']} ({state})")
    return f"created-{state}"


def raise_for_rule(run, rule, record, found, started=None):
    """Apply what a rule that matched late asks of the stages the instance has: raise each approval that is not done to the
    rule's level, and set the rule's `risk` on each stage that has not started. Returns (raised, risked) for the record: one
    dict for each approval raised, and the stage ids that got the risk."""
    raised, risked, no_node = [], [], []
    by_id = {e["id"]: e for e in record.get("stages") or []}
    for entry in by_id.values():
        asked = (rule.get("approval") or {}).get(entry["id"]) or (rule.get("approval") or {}).get(entry.get("type"))
        if not asked or LEVEL[asked] <= LEVEL.get(entry.get("approval"), 0):
            continue
        if not entry.get("approval_id"):
            made = add_rule_approval(run, rule, entry, asked, found, started)  # an `auto` stage has no decision yet: a rule's approval takes effect
            if made is None:
                no_node.append(entry["id"])
            else:
                raised.append({"stage": entry["id"], "from": entry.get("approval"), "to": asked, "state": made})
                entry["approval"] = asked
            continue
        node = run.show(entry["approval_id"])
        nmeta = node.get("meta") or {}
        state = nmeta.get("approval_state")
        if node["status"] == "done" or state not in ("pending", "open"):
            continue
        hold = asked == "human" and rule.get("on_timeout") == "hold"
        fields = {"approval_level": asked}
        if state == "open":
            if asked == "human":
                fields["decider"] = "operator"
        else:
            fields.update(on_timeout="hold" if hold else nmeta.get("on_timeout") or "approve", default="hold" if hold else nmeta.get("default") or "approve")
            run.board.edit(node["id"], notes=approval_notes(entry["id"], asked, hold))
        run.write_meta(node, **fields)
        if state == "open" and asked == "human":
            queue_notice(run, "decision", node["id"], None, decision_line(run, node["id"], node["title"]),
                         f"answer it with run.py stage {node.get('parent')} approve {entry['id']} --by operator (rule {rule['name']} raised it to human)",
                         nmeta.get("default") or "approve", nmeta.get("due_at"))
        raised.append({"stage": entry["id"], "from": entry.get("approval"), "to": asked, "state": state})
        entry["approval"] = asked
    if rule.get("risk"):
        for sid, tasks in found.items():
            for task in tasks:
                held = (task.get("meta") or {}).get("risk")
                if wanted_attempt(task) is None and task["status"] == "open" and (held is None or RISK_RANK[rule["risk"]] > RISK_RANK.get(held, 0)):
                    run.edit_meta(task["id"], risk=rule["risk"])
                    if sid not in risked:
                        risked.append(sid)
    return raised, risked, no_node


def recheck_rules(run, tid):
    """Match the hard rules again against the paths and the `area` of a running instance. A rule that matches and is not in the
    record is written to it, with a `workflow-rule` line. A rule whose stage the instance lacks is reported with the way
    out. A rule that asks a higher approval or sets a risk is applied to the approvals that are not done and the stages that
    have not started (`raise_for_rule`). Returns the new applications."""
    node, record, found = instance_stages(run, argparse.Namespace(id=tid))
    paths = instance_scope_paths(node, record, found)
    area = (node.get("meta") or {}).get("area")
    known = {a["rule"] for a in record.get("rules") or []}
    have = [e for e in record.get("stages") or []]
    started = any(wanted_attempt(t) is not None or t["status"] != "open" for ts in found.values() for t in ts)
    new = []
    for rule in run.config.get("workflow_rule") or []:
        if rule["name"] in known or not wfl.rule_matches(rule, paths, area):
            continue
        kind = rule.get("require_stage")
        app = {"rule": rule["name"], "at": run.now(), "action": "matched"}
        hint = None
        if kind:
            present = next((e["id"] for e in have if e["id"] == kind or e.get("type") == kind), None)
            app.update(stage=present or kind, action="recheck-satisfied" if present else "recheck-missing")
            if not present:
                target = next((e["id"] for e in have if found.get(e["id"])
                               and not any(t["status"] == "done" or (t.get("meta") or {}).get("merged_at") or task_phase(t) in CLOSED
                                           or (t.get("meta") or {}).get("stage_state") == "skipped" or (t.get("meta") or {}).get("abandoned")
                                           for t in found[e["id"]])), None)  # escalate refuses a merged, waiting, skipped or abandoned part
                hint = ("no stage has started: run.py stage %d rechoose <workflow> --by operator re-expands it with the stage" % tid
                        if not started else
                        f"run.py stage {tid} escalate {kind} --before {target} --rule {rule['name']} --why \"<one line>\"" if target else
                        f"every stage is merged; put the missing {kind} stage in the report")
        late = {}
        raised, risked, no_node = raise_for_rule(run, rule, record, found, late)
        if raised:
            app["raised"] = raised
        if late:
            app["started_without"] = late
        if risked:
            app["risk"] = {"to": rule["risk"], "stages": risked}
        new.append(app)
        record.setdefault("rules", []).append(app)
        done = ("; raised " + ", ".join(f"{r['stage']} {r['from']} -> {r['to']}" for r in raised) if raised else "") + \
               (f"; risk {rule['risk']} on {', '.join(risked)}" if risked else "") + \
               (f"; {', '.join(no_node)} has no approval decision to raise (auto)" if no_node else "") + \
               "".join(f"; {', '.join('#%d' % t for t in tasks)} already started and run without the new approval of {sid}"
                       for sid, tasks in late.items())
        run.emit("workflow-rule", tid, None, None,
                 f"{rule['name']}: newly matches the SCOPE or area of #{tid}; " +
                 (f"stage {app['stage']} {'is there' if app['action'] == 'recheck-satisfied' else 'is missing'}" if kind else
                  "it asks no stage") + done, hint)
    if new:
        run.edit_meta(tid, workflow_record=record)
    return new


def stage_recheck(run, args):
    if not recheck_rules(run, args.id):
        run.emit("workflow-rule", args.id, None, None, "no hard rule matches that the record does not hold")


def merge_scope(scope, extra):
    """`scope` with the write paths `extra` added to the part before the first `;` or "do not change" marker."""
    extra = sorted(extra - write_paths(scope))
    if not extra:
        return scope
    cut = NOT_WRITE.search(scope)
    head, tail = (scope[:cut.start()], scope[cut.start():]) if cut else (scope, "")
    added = " ".join(p if is_file_path(p) else p + "/" for p in extra)
    return (head.rstrip() + " " + added).strip() + ((" " if not tail.startswith((";", "；")) else "") + tail if tail else "")


def stage_rechoose(run, args):
    """The owner's override: replace the stages with those of another workflow. Only while no stage has started. It is recorded
    as an override and does not count as an adjustment.

    The rules apply again to the paths of the whole instance now: the record SCOPE and the SCOPE of every stage and part. Every
    rule the record holds stays, and the new application rows are appended to `rules`, never written over them. The stages and
    parts are removed, so the write paths that they held alone (a part's SCOPE, a stage SCOPE that the Manager changed) are
    merged into the SCOPE of the instance record, and the new stages that write the instance SCOPE get them. The new stages
    are made first; only when every one exists are the old ones removed. A stage task outside the instance that depends on a
    stage of it is refused: the edge has to move to the instance first."""
    node, record, found = instance_stages(run, args)
    policy = run.config["workflow_policy"]
    catalog = load_workflows(run)
    if catalog.problems:
        raise Refused("fix the workflow files first (`run.py workflows --check`):\n  " + "\n  ".join(catalog.problems))
    wf = catalog.workflows.get(args.stage)
    if wf is None:
        raise Refused(f"no workflow named {args.stage!r}; available workflows: {', '.join(sorted(catalog.workflows)) or 'none'}")
    for sid, tasks in found.items():
        for task in tasks:
            if wanted_attempt(task) is not None or task["status"] != "open":
                raise Refused(f"stage {sid} (#{task['id']}) has started; rechoose replaces stages only before the first attempt")
    children = run.listing(statuses=STAGE_STATUSES, parent=args.id)
    child_ids = {c["id"] for c in children}
    stage_tasks = [t for ts in found.values() for t in ts]
    external, independent = [], None
    for child in children:
        full = run.show(child["id"])
        for later in [b["id"] if isinstance(b, dict) else b for b in full.get("blocks") or []]:
            if later not in child_ids:
                raise Refused(f"#{later} depends on {(full.get('meta') or {}).get('stage') or 'a stage'} (#{child['id']}) of #{args.id}, "
                              f"and rechoose removes it: move the edge to the instance first (tg dep rm {later} {child['id']}; "
                              f"tg dep add {later} {args.id})")
    for task in stage_tasks:
        full = run.show(task["id"])
        outside = [d["id"] if isinstance(d, dict) else d for d in full.get("depends_on") or []]
        outside = [d for d in outside if d not in child_ids]
        external += [d for d in outside if d not in external]
        independent = independent or (full.get("meta") or {}).get("independent")
    why, acceptance = parse_notes(node.get("notes"))
    meta_node = node.get("meta") or {}
    scope, verify = str(record.get("scope") or ""), str(record.get("verify") or "")
    paths = instance_scope_paths(node, record, found)
    area = meta_node.get("area")
    recorded = {a["rule"] for a in record.get("rules") or []}
    rules = [r for r in run.config.get("workflow_rule") or [] if r["name"] in recorded or wfl.rule_matches(r, paths, area)]
    old_wf = catalog.workflows.get(record.get("workflow"))
    own = {s.id for s in old_wf.stages if s.scope != "instance"} if old_wf else set()
    lost = set()
    for sid, tasks in found.items():
        for task in tasks:
            if sid not in own or (task.get("meta") or {}).get("stage_part"):
                lost |= write_paths((task.get("meta") or {}).get("scope"))
    scope = merge_scope(scope, lost)
    wf, plan, applied = plan_with_rules(catalog, wf, rules, args.with_, args.skip)
    if any(s.decides for s in plan.stages) and len(plan.stages) > 1:
        raise Refused(f"workflow {wf.name} decides its remaining stages; run.py stage <instance> expand creates them")
    for stage in plan.stages:
        if stage.scope == "instance" and not scope:
            raise Refused(f"stage {stage.id} writes the instance SCOPE, and the instance has none")
    risk = max((r["risk"] for r in rules if r.get("risk")), key=lambda v: RISK_RANK[v], default=None)
    passed = [meta_arg(k, v) for k, v in meta_node.items() if k not in ("workflow", "workflow_record", "risk", "independent", "stage")]
    old = record.get("workflow")
    created, decisions, entries = {}, {}, []
    root_note = independent if independent is not None and not external else f"root stage of workflow instance #{args.id}"
    maker = argparse.Namespace(title=node["title"], depends=external, priority=node.get("priority"))
    mark = len(run.events)
    try:
        for stage in plan.stages:
            created[stage.id] = create_stage(run, maker, wf, stage, plan, args.id, created, decisions, entries, passed, risk, rules, scope,
                                             verify, why, acceptance, policy["design_dir"], wfl.slug(node["title"]), root_note)
    except BaseException:
        del run.events[mark:]
        fresh = [c["id"] for c in run.tg("ls", "--parent", str(args.id)) or [] if c["id"] not in child_ids]
        removed, failed = [], []
        for tid in sorted(fresh, reverse=True):
            try:
                run.tg("rm", str(tid))
                removed.append(tid)
            except Refused as exc:
                failed.append(f"#{tid} ({exc})")
        run.emit("workflow-rollback", args.id, None, None,
                 f"rechoose to {wf.name} failed; the old stages of #{args.id} are untouched; removed the new "
                 + (", ".join(f"#{t}" for t in removed) or "nothing") + (f"; could not remove {', '.join(failed)}" if failed else ""),
                 "remove them by hand: tg rm <id>" if failed else None)
        raise
    stuck = []
    for task in sorted(children, key=lambda c: -c["id"]):
        try:
            run.tg("rm", str(task["id"]))
        except Refused as exc:
            stuck.append(f"#{task['id']} ({exc})")
    if stuck:
        run.emit("workflow-rollback", args.id, None, None,
                 f"rechoose to {wf.name} made the new stages " + ", ".join(f"#{e['task']}" for e in entries)
                 + f", and could not remove the old ones: {', '.join(stuck)}; the record still names the old stages",
                 "remove the old stages by hand (tg rm <id>), or the new ones, then run rechoose again")
        raise Refused("rechoose stopped: some old stages could not be removed")
    now = run.now()
    rows = [dict(app, at=now, via="rechoose") for app in applied]
    record.update(workflow=wf.name, version=wfl.file_version(wf.path), optional=plan.optional, rule=rules[0]["name"] if rules else None,
                  rules=[*(record.get("rules") or []), *rows], stages=entries, scope=scope)
    record.setdefault("overrides", []).append({"from": old, "to": wf.name, "by": args.by, "why": (args.note or "").strip(), "at": now})
    run.edit_meta(args.id, workflow=wf.name, workflow_record=record)
    run.emit("workflow-rechosen", args.id, None, None,
             f"{old} -> {wf.name} by {args.by}; stages " + ", ".join(f"{e['id']} #{e['task']}" for e in entries) + choice_text({"answers": None}, applied),
             f"run.py launch {created[plan.stages[0].id]}" if plan.stages else None)


def stage_split(run, args):
    node, record, found = instance_stages(run, args)
    stage = stage_node(run, args, found)
    entry = next((e for e in record.get("stages") or [] if e["id"] == args.stage), {})
    if not entry.get("split"):
        raise Refused(f"stage {args.stage} cannot be split: its workflow does not set `split: true` on it")
    if not args.part or not args.part.strip():
        raise Refused('split needs --part "<title>" and --meta scope=<the files of the part>')
    meta = meta_pairs(args.meta)
    scope = str(meta.get("scope") or "").strip()
    if not scope:
        raise Refused("a part needs its own files: add --meta scope=\"<paths it may write; paths it may not>\"")
    parts = found[args.stage]
    first = run.show(parts[0]["id"])
    if wanted_attempt(first) is not None or first["status"] != "open":
        raise Refused(f"stage {args.stage} has started (#{first['id']}); a stage is split before its first attempt")
    mine = write_paths(scope)
    for sibling in parts:
        if (sib := (sibling.get("meta") or {}).get("stage_part")) and sibling["id"] not in args.depends:
            strong, _ = scope_overlaps(mine, write_paths((sibling.get("meta") or {}).get("scope")))
            if strong:
                raise Refused(f"part {sib} (#{sibling['id']}) writes {', '.join(strong[:3])} too; name it with --depends {sibling['id']} "
                              "so that the two parts do not run side by side")
    title = f"{node['title']} — {args.stage}: {args.part.strip()}"
    others = [p for p in parts if (p.get("meta") or {}).get("stage_part")]
    number = len(others) + 1
    if number == 1:
        run.board.edit(first["id"], title=title, meta={"scope": scope, "stage_part": 1})
        run.emit("split", first["id"], None, None, f"{args.stage} of #{args.id}: part 1 is #{first['id']}: {args.part.strip()}",
                 f'run.py stage {args.id} split {args.stage} --part "<title>" --meta scope=...')
        parts_ids = [first["id"]]
    else:
        upstream = [d["id"] if isinstance(d, dict) else d for d in first.get("depends_on") or []]
        extra = [d for d in args.depends if d not in upstream]
        keep = [meta_arg(k, (first.get("meta") or {})[k]) for k in ("stage", "role", "verify_kind", "verify", "estimate", "risk", "area", "workflow_notes")
                if k in (first.get("meta") or {})]
        tid = cmd_add(run, argparse.Namespace(
            title=title, notes=(first.get("notes") or "") + f"\nPart {number} of stage {args.stage}: {args.part.strip()}.", depends=upstream + extra,
            blocks=[], independent=None if upstream + extra else ((first.get("meta") or {}).get("independent")
                                                                  or f"root stage of workflow instance #{args.id}"),
            parent=args.id, type=None, start=None, due=None, promised=None, priority=None, workflow=None,
            meta=[*keep, meta_arg("scope", scope), meta_arg("stage_part", number), meta_arg("stage_origin", "split")]))
        followers = [b["id"] if isinstance(b, dict) else b for b in first.get("blocks") or []]
        for later in followers:
            if (run.show(later).get("meta") or {}).get("stage") != args.stage:
                run.tg("dep", "add", str(later), str(tid))
        parts_ids = [p["id"] for p in others] + [tid]
        run.emit("split", tid, None, None, f"{args.stage} of #{args.id}: part {number} is #{tid}: {args.part.strip()}")
    entry["parts"] = parts_ids
    run.edit_meta(args.id, workflow_record=record)
    recheck_rules(run, args.id)  # a part may write paths that a rule matches and the instance SCOPE did not


def orphan_note(run, task):
    """(detail, next) for an abandoned stage task of an instance that is not done, or None. The instance cannot finish while
    a stage is abandoned, whether or not another task waits for it; the dependents that wait are named too. The next step is
    `stage replace` (a new task for the stage, once per `max_replacements`) or `stage cancel` (end the instance)."""
    meta = task.get("meta") or {}
    if not (meta.get("abandoned") and meta.get("stage") and task.get("parent") is not None):
        return None
    if task["parent"] in getattr(run, "cancelling", ()):
        return None  # `stage cancel` is abandoning the stages of this instance: the orphan is its doing
    instance = run.show(task["parent"])
    if instance["status"] == "done" or (((instance.get("meta") or {}).get("workflow_record") or {}).get("ended")):
        return None
    waiting = []
    for b in run.show(task["id"]).get("blocks") or []:
        node = run.show(b["id"] if isinstance(b, dict) else b)
        if node["status"] not in FINISHED:
            waiting.append(f"#{node['id']} ({(node.get('meta') or {}).get('stage') or 'approval of ' + str((node.get('meta') or {}).get('approval_stage'))})")
    return (f"stage {meta['stage']} of #{task['parent']} (#{task['id']}) was abandoned; instance #{task['parent']} cannot finish"
            + (f", and {', '.join(waiting)} wait for it and never start" if waiting else ""),
            f"run.py stage {task['parent']} replace {meta['stage']} (a new task for the stage, with its dependents), or "
            f"run.py stage {task['parent']} cancel --why \"<one line>\" (end the instance: skip what has not started, abandon what runs)")
