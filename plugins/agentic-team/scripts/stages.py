"""A workflow instance's stages: approve, recheck, choose again, split; and `workflows`."""

import argparse
import datetime
import sys
import types

import add_rules as arules
import stage_rules as rules
import workflow_stats as wst
import workflows as wfl
from adding import cmd_add, create_approval, create_stage
from answers import decide_core
from briefs import parse_notes
from decisions import answers_of, close_approval, decision_line, meta_pairs, open_approval, STAGE_STATUSES
from lifecycle import ref_ids, Refused
from notices import queue_notice
from report_rules import BLOCKING_LINE, follow_ups, issue_lines
from roles import load_workflows
from textutil import due_time, first_line, minutes_since, parse_since


class StageShell:
    """What stage_rules asks of the tasks of an instance and does to them."""

    def __init__(self, run):
        self.run = run

    def read_task(self, tid):
        return self.run.show(tid)

    def results(self, tid):
        return self.run.results_for(tid)

    def follow_ups(self, body):
        return follow_ups(body)

    def now(self):
        return self.run.now()

    def age_minutes(self, stamp):
        return minutes_since(stamp)

    def say(self, event, tid, detail, next=None):
        self.run.emit(event, tid, None, None, detail, next)

    def set_meta(self, tid, **meta):
        self.run.edit_meta(tid, **meta)

    def create_approval(self, instance, title, stage, tasks, level, hold):
        return create_approval(self.run, instance, title, stage, tasks, level, hold)

    def open_approval(self, stage):
        open_approval(self.run, stage)

    def close_approval(self, decision, text, outcome, by):
        close_approval(self.run, decision, text, outcome=outcome, by=by)

    def write_approval(self, decision, **meta):
        self.run.write_meta(decision, **meta)

    def write_notes(self, did, notes):
        self.run.board.edit(did, notes=notes)

    def ask_owner(self, decision, action, default, due):
        queue_notice(self.run, "decision", decision["id"], None, decision_line(self.run, decision["id"], decision["title"]), action, default, due)

    def make_wait(self, later, node):
        self.run.tg("dep", "add", str(later), str(node))


def blocking_categories(body):
    """The category of each blocking finding in the Issues field of a report."""
    return [m.group(1) or "uncategorised" for line in issue_lines(body) if (m := BLOCKING_LINE.match(line))]


def collect_stats(run, since):
    """The instance dicts of `workflow_stats` for the instances created since `since` (None: all)."""
    rows = run.all_rows()
    return rules.instance_facts(run.listing(statuses=STAGE_STATUSES), rows, run.listing(("decision",), STAGE_STATUSES), since, blocking_categories)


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
    if any(arules.meta_of(d).get("approval_state") for d in decisions):
        decisions = snap.decisions = run.listing(("decision",), ("open", "in_progress"))
    for d in list(decisions):
        stage = snap.by_id.get(arules.meta_of(d).get("approval_for"))
        if rules.opens_now(d, stage):
            open_approval(run, stage, run.show(d["id"]))
    decisions = snap.decisions = run.listing(("decision",), ("open", "in_progress"))
    now = datetime.datetime.now(datetime.timezone.utc)
    for d in list(decisions):
        if not rules.takes_default(d) or not rules.is_due(due_time(run, d["meta"]["due_at"], d["id"]), now):
            continue
        # decide takes the locks and reads the node again: `stage approve` or the page may have answered it since the list was read
        try:
            code, payload = decide_core(run, d["id"], types.SimpleNamespace(
                choice=None, custom=None, note=None, via="default", by="run.py", default=True, override=False, replanned=False))
        except Refused as exc:  # a lock timeout or a failing tg: the approval waits for the next drain, the others go on
            run.emit("warn", d["id"], None, None, f"approval #{d['id']}: the default could not be applied: {first_line(str(exc))}")
            continue
        snap.decisions.remove(d)
        if code == 0:
            run.edit_meta(d["id"], decided_seen=payload["row"])  # the approval-due line below is this drain's report of it
            run.emit("approval-due", d["id"], None, None, rules.default_applied(d))


def instance_stages(run, args):
    """(the instance node, its record, {stage id: [the tasks of the stage]}) for the id of `stage`."""
    node = run.show(args.id)
    record = rules.record_of(node)
    return node, record, rules.by_stage(run.listing(statuses=STAGE_STATUSES, parent=args.id))


def stage_approve(run, args):
    _, record, found = instance_stages(run, args)
    rules.approve(args.id, record, found, rules.ApproveOptions(args.stage, args.by, args.default, args.note, args.decline_split), StageShell(run))


def recheck_rules(run, tid):
    """Match the hard rules again against a running instance (stage_rules.recheck). Returns the new applications."""
    node, record, found = instance_stages(run, argparse.Namespace(id=tid))
    return rules.recheck(tid, record, found, arules.meta_of(node).get("area"), run.config.get("workflow_rule"), StageShell(run))


def stage_recheck(run, args):
    if not recheck_rules(run, args.id):
        run.emit("workflow-rule", args.id, None, None, "no hard rule matches that the record does not hold")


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
    catalog = load_workflows(run)
    arules.check_catalog(catalog.problems)
    wf = arules.named_workflow(catalog, args.stage)
    rules.check_not_started(found)
    children = run.listing(statuses=STAGE_STATUSES, parent=args.id)
    child_ids = {c["id"] for c in children}
    rules.check_no_outside_waiter((run.show(c["id"]) for c in children), child_ids, args.id)
    external, independent = rules.outside_links((run.show(t["id"]) for tasks in found.values() for t in tasks), child_ids)
    why, acceptance = parse_notes(node.get("notes"))
    meta = arules.meta_of(node)
    verify = str(record.get("verify") or "")
    hard = arules.matching_rules(run.config.get("workflow_rule"), rules.instance_scope_paths(record, found), meta.get("area"),
                                 {a["rule"] for a in record.get("rules") or []})
    scope = rules.rechosen_scope(record, found, catalog.workflows.get(record.get("workflow")))
    wf, plan, applied = arules.plan_with_rules(catalog, wf, hard, args.with_, args.skip)
    arules.check_decided(wf, plan)
    rules.check_instance_scope(plan.stages, scope)
    created, decisions, entries = {}, {}, []
    root_note = independent if independent is not None and not external else arules.root_reason(args.id)
    maker = argparse.Namespace(title=node["title"], depends=external, priority=node.get("priority"))
    mark = len(run.events)
    try:
        for stage in plan.stages:
            created[stage.id] = create_stage(run, maker, wf, stage, plan, args.id, created, decisions, entries, rules.passed_on(meta),
                                             arules.highest_risk(hard), hard, scope, verify, why, acceptance,
                                             run.config["workflow_policy"]["design_dir"], wfl.slug(node["title"]), root_note)
    except BaseException:
        del run.events[mark:]
        fresh = [c["id"] for c in run.tg("ls", "--parent", str(args.id)) or [] if c["id"] not in child_ids]
        removed, failed = remove_tasks(run, fresh)
        run.emit("workflow-rollback", args.id, None, None, *rules.rechoose_rolled_back(wf.name, args.id, removed, failed))
        raise
    _, stuck = remove_tasks(run, child_ids)
    if stuck:
        run.emit("workflow-rollback", args.id, None, None, *rules.rechoose_stuck(wf.name, entries, stuck))
        raise Refused("rechoose stopped: some old stages could not be removed")
    new = rules.rechosen_record(record, wf, wfl.file_version(wf.path), plan, hard, applied, entries, scope, args.by, args.note, run.now())
    run.edit_meta(args.id, workflow=wf.name, workflow_record=new)
    run.emit("workflow-rechosen", args.id, None, None, *rules.rechosen_line(record.get("workflow"), wf.name, args.by, entries, applied))


def remove_tasks(run, ids):
    """Remove these tasks, the newest first: (the ids removed, `#id (why)` of each that could not be)."""
    removed, failed = [], []
    for tid in sorted(ids, reverse=True):
        try:
            run.tg("rm", str(tid))
            removed.append(tid)
        except Refused as exc:
            failed.append(f"#{tid} ({exc})")
    return removed, failed


def stage_split(run, args):
    node, record, found = instance_stages(run, args)
    tasks = rules.tasks_of(found, args.stage, args.id)
    scope = str(meta_pairs(args.meta).get("scope") or "").strip()
    entry = rules.split_entry(record, args.stage, args.part, scope)
    first = run.show(tasks[0]["id"])
    rules.check_split(args.stage, first, tasks, scope, args.depends)
    title = rules.part_title(node["title"], args.stage, args.part)
    others = [p["id"] for p in rules.split_parts(tasks)]
    number = len(others) + 1
    if number == 1:
        tid = first["id"]
        run.board.edit(tid, title=title, meta={"scope": scope, "stage_part": 1})
    else:
        part = rules.next_part(args.id, args.stage, first, number, args.part, scope, args.depends)
        tid = cmd_add(run, argparse.Namespace(
            title=title, notes=part.notes, depends=part.depends, blocks=[], independent=part.independent, parent=args.id, type=None,
            start=None, due=None, promised=None, priority=None, workflow=None, meta=part.meta))
        for later in rules.later_stages((run.show(b) for b in ref_ids(first.get("blocks"))), args.stage):
            run.tg("dep", "add", str(later), str(tid))
    run.emit("split", tid, None, None, *rules.split_line(args.id, args.stage, number, tid, args.part))
    entry["parts"] = [*others, tid]
    run.edit_meta(args.id, workflow_record=record)
    recheck_rules(run, args.id)  # a part may write paths that a rule matches and the instance SCOPE did not


def orphan_note(run, task):
    return rules.orphan_note(task, getattr(run, "cancelling", ()), StageShell(run))
