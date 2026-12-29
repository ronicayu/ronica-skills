"""`add`: a task with its links, or a workflow instance with its stages."""

import argparse

import add_rules as arules
import workflows as wfl
from brief_reports import write_paths
from decision_rules import card_notes, decision_fields, default_text
from decisions import answers_of, decision_line, meta_pairs, workflow_lock
from lifecycle import meta_arg, Refused
from notices import queue_notice
from roles import load_workflows
from textutil import read_text, read_text_file


def link_gate(run, args, is_decision, quiet=False):
    """The dependency gate of `add`: (independent reason or None, the lines of the candidates). It refuses a task that settles no
    dependency and lists the candidates, so the Manager chooses at the moment of creation."""
    independent = arules.independent_reason(args.independent, args.depends, args.blocks)
    everything = run.listing()  # no status filter: a milestone or a parent has a computed status that the filter skips
    found = [] if is_decision or quiet else arules.add_candidates(everything, args.title, args.notes, meta_pairs(args.meta).get("scope"))
    reached = arules.link_paths(everything, args.depends, args.blocks)
    lines = [(c.task["id"], arules.candidate_detail(c, arules.candidate_link(c.task["id"], args.depends, args.blocks, independent, reached)))
             for c in found]
    if arules.is_unsettled(is_decision, args.depends, args.blocks, independent):
        emit_candidates(run, lines)
        raise Refused(arules.UNSETTLED)
    return independent, lines


def emit_candidates(run, lines):
    for tid, detail in lines:
        run.emit("candidate", tid, None, None, detail)


def cmd_add(run, args):
    """Create a task with its dependencies settled: `--depends` and `--blocks`, or `--independent "<reason>"`. Without
    them it refuses and lists the open tasks that may be related, so the Manager chooses at the moment of creation. With
    `--workflow` it creates a whole workflow instance (add_workflow). Returns the new task's id.

    A workflow calls this for each task it creates, with the internal attributes `settled` (the gate ran once for the whole
    instance), `quiet` (no candidate lines) and `approval_for` (a decision that blocks nothing yet)."""
    if getattr(args, "notes_file", None):
        arules.check_notes_source(args.notes)
        args.notes = read_text_file(args.notes_file)
    if getattr(args, "workflow", None) or getattr(args, "pick", None):
        return add_workflow(run, args)
    is_decision, approval_for = args.type == "decision", getattr(args, "approval_for", None)
    arules.check_decision_blocks(is_decision, args.blocks, approval_for)
    if getattr(args, "settled", False):
        independent, candidates = args.independent, []
    else:
        independent, candidates = link_gate(run, args, is_decision, getattr(args, "quiet", False))
    for_owner = is_decision and meta_pairs(args.meta).get("decider") == "operator"
    structured = decision_fields(args, meta_pairs(args.meta), run.config["sessions"]["timezone"], read_text) if for_owner and not approval_for else {}
    if structured and args.context_file and not (args.notes or "").strip():
        args.notes = card_notes(structured)
    tid = run.tg(*arules.add_arguments(args, structured, independent))["id"]
    run.emit("added", tid, None, None, arules.added_line(args.title, args.depends, args.blocks, independent))
    if for_owner:
        queue_notice(run, "decision", tid, None, decision_line(run, tid, args.title), arules.answer_action(args.blocks),
                     default_text({"meta": {**meta_pairs(args.meta), **structured}}), args.due or structured.get("due_at"))
    emit_candidates(run, candidates)
    return tid


def add_workflow(run, args):
    """`add --workflow <name>`: one instance task, one task for each stage that is created, and one decision for each
    stage whose approval is not `auto`, in one locked run. Every stage task goes through cmd_add with real --depends: its
    upstream stage tasks and their approvals; a root stage takes the external --depends."""
    policy = run.config["workflow_policy"]
    arules.check_workflow_options(policy["enabled"], args.type)
    catalog = load_workflows(run)
    arules.check_catalog(catalog.problems)
    pick = resolve_choice(run, catalog, args)
    wf = arules.named_workflow(catalog, pick["resolved"])
    meta = meta_pairs(args.meta)
    scope, verify = str(meta.get("scope") or "").strip(), str(meta.get("verify") or "").strip()
    rules = arules.matching_rules(run.config.get("workflow_rule"), write_paths(scope), meta.get("area"))
    wf, plan, applied = arules.plan_with_rules(catalog, wf, rules, args.with_, args.skip)
    arules.check_decided(wf, plan)
    why, acceptance = arules.instance_notes(args.notes)
    arules.check_stage_fields(plan.stages, scope, verify)
    independent, candidates = link_gate(run, args, False)
    risk = arules.highest_risk(rules)
    passed = arules.without_keys(args.meta, *arules.KEEP_ON_INSTANCE, *arules.OWN_KEYS)
    version = wfl.file_version(wf.path)
    created, decisions, entries = {}, {}, []
    instance = None
    mark = len(run.events)
    with workflow_lock(run):
        try:
            record = arules.new_record(wf, version, plan, rules, pick, applied, run.now(), scope, verify, entries)
            instance = cmd_add(run, argparse.Namespace(
                title=args.title, notes=args.notes, depends=[], blocks=args.blocks, independent=args.independent, parent=args.parent,
                type=None, start=args.start, due=args.due, promised=None, priority=args.priority, workflow=None, settled=True,
                meta=[meta_arg("workflow", wf.name), *passed, *([meta_arg("risk", risk)] if risk else [])]))
            root_note = independent if independent is not None else arules.root_reason(instance)
            for stage in plan.stages:
                created[stage.id] = create_stage(run, args, wf, stage, plan, instance, created, decisions, entries, passed, risk, rules,
                                                 scope, verify, why, acceptance, policy["design_dir"], wfl.slug(args.title), root_note)
            run.edit_meta(instance, workflow_record=record)
        except BaseException:
            roll_back(run, instance, mark)
            raise
    for event, detail in arules.choice_events(wf.name, pick, applied):
        run.emit(event, instance, None, None, detail)
    if notice := arules.choice_notice(instance, args.title, wf.name, pick, applied):
        queue_notice(run, "workflow-pick", instance, None, notice,
                     "nothing to do: the Manager chose; override with run.py stage <instance> rechoose <workflow> --by operator")
    run.emit("workflow-added", instance, None, None, *arules.workflow_added(wf.name, args.title, plan, entries, pick, applied))
    emit_candidates(run, candidates)
    return instance


def roll_back(run, instance, mark):
    """`add --workflow` failed: remove what it created and say so. The `added` lines of the tasks already made are dropped
    from the output; one `workflow-rollback` line lists what was removed and what could not be."""
    del run.events[mark:]
    if instance is None:
        return
    try:
        kids = [c["id"] for c in run.tg("ls", "--parent", str(instance)) or []]
    except Refused:
        kids = []
    removed, failed = [], []
    try:
        run.tg("rm", str(instance), "--recursive")
        removed = sorted(kids) + [instance]
    except Refused:
        for tid in sorted(kids, reverse=True) + [instance]:
            try:
                run.tg("rm", str(tid))
                removed.append(tid)
            except Refused as exc:
                failed.append(f"#{tid} ({exc})")
    run.emit("workflow-rollback", instance, None, None, *arules.add_rolled_back(removed, failed))


def resolve_choice(run, catalog, args):
    """The `pick` of a workflow record: how the workflow was chosen. `--pick` resolves the two answers; `--workflow` names it."""
    when_unsure = run.config["workflow_policy"]["when_unsure"]
    if not getattr(args, "pick", None):
        return arules.named_pick(args.workflow, when_unsure)
    seed = getattr(args, "seed", None)
    arules.check_pick_options(args.workflow, seed)
    answers, res = answers_of(run, catalog, args.pick)
    return arules.resolved_pick(answers, seed, res, when_unsure)


def create_stage(run, args, wf, stage, plan, instance, created, decisions, entries, passed, risk, rules, scope, verify, why,
                 acceptance, design_dir, base, root_note, depends=None, origin=None, extra=""):
    """Create the task of one stage, and its approval decision when it has one; returns the task id. `depends` names the
    dependencies outright (`stage escalate`: the upstream of the stage it goes in front of), instead of those of `plan`;
    `origin` and `extra`: see add_rules.stage_task."""
    work = arules.stage_task(wf, stage, arules.Instance(
        id=instance, title=args.title, scope=scope, verify=verify, why=why, acceptance=acceptance, design_dir=design_dir, slug=base,
        rules=rules, floors=run.config["workflow_policy"]["approval_floor"], risk=risk, passed=passed), origin, extra)
    after = plan.after[stage.id] if plan is not None else []
    if depends is None:
        depends = arules.stage_depends(after, created, decisions, args.depends)
    tid = cmd_add(run, argparse.Namespace(
        title=work.title, notes=work.notes, depends=depends, blocks=[], independent=None if depends else root_note,
        parent=instance, type=None, start=None, due=None, promised=None, priority=args.priority, workflow=None, quiet=True, meta=work.meta))
    entry = arules.stage_entry(stage, tid, work.level, after)
    entries.append(entry)
    if work.level != "auto":
        node = create_approval(run, instance, args.title, stage.id, [tid], work.level, work.hold)
        decisions[stage.id] = node
        entry["approval_id"] = node
        run.edit_meta(tid, approval_id=node)
    return tid


def create_approval(run, instance, title, stage_id, task_ids, level, hold):
    """The approval decision of a stage, under the instance: pending until the stage merges, and it depends on the stage's
    tasks (every part of a split stage). Returns its id."""
    work = arules.approval_task(title, stage_id, task_ids, level, hold)
    return cmd_add(run, argparse.Namespace(
        title=work.title, notes=work.notes, depends=list(task_ids), blocks=[], independent=None, parent=instance, type="decision",
        start=None, due=None, promised=None, priority=None, workflow=None, approval_for=task_ids[0], quiet=True, meta=work.meta))
