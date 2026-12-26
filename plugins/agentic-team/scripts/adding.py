"""`add`: a task with its links, or a workflow instance with its stages."""

import argparse
import re

import workflows as wfl
from brief_reports import PATH_EXTENSIONS, write_paths
from briefs import parse_notes
from decisions import answers_of, decision_fields, decision_line, default_text, LEVEL, meta_pairs, RISK_RANK, workflow_lock
from lifecycle import DECISION_CARD, meta_arg, OWNER, Refused, REVISE, verdict_of
from notices import queue_notice
from report_rules import BLOCKING_LINE, issue_lines
from roles import load_workflows
from textutil import read_text_file


def stage_dict(task, rows, decisions):
    """One stage task as the retro reads it: its place, its times, its attempts and revisions, its verifier verdicts and the
    categories of the blocking findings that failed it, and the outcome of its approval. Everything comes from Taskgraph."""
    meta = task.get("meta") or {}
    rows = sorted(rows, key=lambda r: r["id"])
    verifiers = [r for r in rows if r["kind"] == "verify" and r.get("author") not in ("manager", "ci", OWNER)]
    verdicts = [v for v in (verdict_of(r) for r in verifiers) if v]
    failed = [(m.group(1) or "uncategorised") for r in verifiers if verdict_of(r) == "verify-failed"
              for line in issue_lines(r.get("body") or "") if (m := BLOCKING_LINE.match(line))]
    attempts = [r["attempt"] for r in rows if r["kind"] == "task" and r.get("attempt")]
    node = decisions.get(meta.get("approval_id"))
    approval = None
    if node:
        am = node.get("meta") or {}
        approval = {"level": am.get("approval_level"), "outcome": am.get("approval_outcome"), "by": am.get("approved_by"),
                    "state": am.get("approval_state"), "on_timeout": am.get("on_timeout"), "opened_at": am.get("opened_at"),
                    "answered_at": am.get("answered_at")}
    return {"id": meta.get("stage"), "task": task["id"], "state": meta.get("stage_state"), "origin": meta.get("stage_origin"),
            "status": task["status"], "created_at": task.get("created_at"), "done_at": task.get("done_at"),
            "started_at": meta.get("started_at"),
            "attempts": max(attempts, default=0), "revisions": sum(1 for r in rows if r["kind"] == REVISE and r.get("author") == "manager"),
            "verdicts": verdicts, "failed": failed, "approval": approval}


TITLE_COMMON = frozenset("""with from that this into when then than also have will must should only each their there
about after before task tasks make adds add fix fixes update updates support using used uses new more less over under
between same other some none work""".split())
CJK_COMMON = frozenset("任务 修复 改为 支持 实现 添加 增加 更新 优化 相关 功能 处理 调整 新增 删除 使用 进行 需要".split())
CJK_RUN = re.compile(r"[㐀-䶿一-鿿]+")
ISSUE_REF = re.compile(r"(?:gh\s+(?:issue|pr)\s+view\s+|#)(\d+)")
MAX_CANDIDATES = 10
STRONG_SEGMENTS = 4  # a shared directory this deep names one area; a shallower one (apps/api/tests) names a layer of the repository


def shared_path(a, b):
    """The path that two write paths share (the shallower, when one lies inside the other), or None."""
    if a == b or a.startswith(b + "/"):
        return b
    return a if b.startswith(a + "/") else None


def is_file_path(path):
    return path.rsplit("/", 1)[-1].rsplit(".", 1)[-1] in PATH_EXTENSIONS and "." in path.rsplit("/", 1)[-1]


def scope_overlaps(mine, theirs):
    """(strong, shallow): the shared paths of two scopes. Strong: the same file, or a shared directory of 4 or more
    segments."""
    strong, shallow = set(), set()
    for a in mine:
        for b in theirs:
            if (shared := shared_path(a, b)) is None:
                continue
            (strong if (a == b and is_file_path(a)) or shared.count("/") + 1 >= STRONG_SEGMENTS else shallow).add(shared)
    return sorted(strong), sorted(shallow)


def title_words(title):
    return {w for w in re.findall(r"[a-z]{4,}", title.lower()) if w not in TITLE_COMMON}


def title_bigrams(title):
    return {run[i:i + 2] for run in CJK_RUN.findall(title) for i in range(len(run) - 1)} - CJK_COMMON


def title_overlap(a, b):
    """The words (two or more of 4+ letters) or the CJK bigrams (three or more) that two titles share."""
    words, bigrams = sorted(title_words(a) & title_words(b)), sorted(title_bigrams(a) & title_bigrams(b))
    return words if len(words) >= 2 else bigrams if len(bigrams) >= 3 else []


def add_candidates(tasks, title, notes, scope):
    """(strength, task, reasons, weak) for each open or in-progress node that may be related to the new task, the
    strongest first. Strength: a shared file or a directory of 4 or more segments 4, a shared #n reference 3, a shallow shared directory 2,
    title words 1. A node that is not a task (an external, a decision) matches by a shared reference only."""
    mine, refs = write_paths(scope), set(ISSUE_REF.findall(notes or ""))
    found = []
    for task in tasks:
        if task["status"] not in ("open", "in_progress"):
            continue
        reasons, strength, shallow_only = [], 0, False
        if task.get("type", "task") == "task":
            strong, shallow = scope_overlaps(mine, write_paths((task.get("meta") or {}).get("scope")))
            if strong:
                reasons.append("SCOPE overlap: " + ", ".join(strong[:3]))
                strength = 4
            if shallow:
                reasons.append("SCOPE overlap (shared directory only): " + ", ".join(shallow[:3]))
                strength, shallow_only = strength or 2, not strong
        if same := sorted(refs & set(ISSUE_REF.findall(task.get("notes") or "")), key=int):
            reasons.append(f"same {', '.join('#' + n for n in same)} reference")
            strength, shallow_only = max(strength, 3), False
        if task.get("type", "task") == "task" and (shared := title_overlap(title, task["title"])):
            reasons.append("title words: " + ", ".join(shared[:4]))
            strength, shallow_only = strength or 1, False
        if reasons:
            found.append((strength, task, reasons, shallow_only))
    found.sort(key=lambda c: (-c[0], -len(c[2]), c[1]["id"]))
    return found[:MAX_CANDIDATES]


def link_paths(tasks, depends, blocks):
    """task id -> the given id it is reached through: along `depends_on` from each --depends id (what that task needs),
    and against it from each --blocks id (what needs that task), at any depth."""
    ids = lambda rows: [r["id"] if isinstance(r, dict) else r for r in rows or []]
    needs = {t["id"]: ids(t.get("depends_on")) for t in tasks}
    needed_by = {}
    for tid, deps in needs.items():
        for dep in deps:
            needed_by.setdefault(dep, []).append(tid)
    reached = {}
    for start, graph in [(d, needs) for d in depends] + [(b, needed_by) for b in blocks]:
        todo = list(graph.get(start, []))
        while todo:
            tid = todo.pop()
            if tid not in reached:
                reached[tid] = start
                todo += graph.get(tid, [])
    return reached


def candidate_detail(task, reasons, weak, link):
    phase = (task.get("meta") or {}).get("phase")
    kind = task.get("type", "task")
    where = (kind + ", " if kind != "task" else "") + task["status"] + (f", {phase}" if phase else "")
    mark = {None: "", True: "; linked", False: "; not linked"}.get(link, f"; linked (via #{link})")
    return f"{task['title']} [{where}]: {'; '.join(reasons)}{'; weak' if weak else ''}{mark}"


def link_gate(run, args, is_decision, quiet=False):
    """The dependency gate of `add`: (independent reason or None, every node, the candidates, link_of). It refuses a task that
    settles no dependency and lists the candidates, so the Manager chooses at the moment of creation."""
    linked = set(args.depends) | set(args.blocks)
    independent = args.independent.strip() if args.independent is not None else None
    if independent == "":
        raise Refused('--independent takes the reason: --independent "<why no task is related>"')
    if independent is not None and linked:
        raise Refused("give --depends/--blocks or --independent, not both")
    everything = run.listing()  # no status filter: a milestone or a parent has a computed status that the filter skips
    found = [] if is_decision or quiet else add_candidates(everything, args.title, args.notes, meta_pairs(args.meta).get("scope"))
    reached = link_paths(everything, args.depends, args.blocks)

    def link_of(task):
        if independent is not None or not linked:
            return None
        return True if task["id"] in linked else reached.get(task["id"], False)

    if not (is_decision or linked or independent is not None):
        for _, task, reasons, weak in found:
            run.emit("candidate", task["id"], None, None, candidate_detail(task, reasons, weak, None))
        raise Refused('settle the dependencies of the new task: --depends <ids> (it needs their result or code), --blocks <ids> '
                      '(they need it), or --independent "<why no task is related>"; the candidates above may be related')
    return independent, found, link_of


def cmd_add(run, args):
    """Create a task with its dependencies settled: `--depends` and `--blocks`, or `--independent "<reason>"`. Without
    them it refuses and lists the open tasks that may be related, so the Manager chooses at the moment of creation. With
    `--workflow` it creates a whole workflow instance (add_workflow). Returns the new task's id.

    A workflow calls this for each task it creates, with the internal attributes `settled` (the gate ran once for the whole
    instance), `quiet` (no candidate lines) and `approval_for` (a decision that blocks nothing yet)."""
    if getattr(args, "notes_file", None):
        if args.notes:
            raise Refused("give --notes or --notes-file, not both")
        args.notes = read_text_file(args.notes_file)
    if getattr(args, "workflow", None) or getattr(args, "pick", None):
        return add_workflow(run, args)
    is_decision = args.type == "decision"
    if is_decision and not args.blocks and not getattr(args, "approval_for", None):
        raise Refused('a decision needs --blocks <ids>, the tasks that wait for the answer: run.py add "<question>" '
                      f"--type decision --meta decider=operator {DECISION_CARD} --blocks <ids>")
    if getattr(args, "settled", False):
        independent, found, link_of = args.independent, [], lambda task: None
    else:
        independent, found, link_of = link_gate(run, args, is_decision, getattr(args, "quiet", False))
    structured = {}
    if is_decision and meta_pairs(args.meta).get("decider") == "operator" and not getattr(args, "approval_for", None):
        structured = decision_fields(run, args)
    cmd = ["add", args.title]
    for flag, value in (("--notes", args.notes), ("--type", args.type), ("--parent", args.parent), ("--start", args.start),
                        ("--due", args.due or structured.get("decide_by")), ("--promised", args.promised), ("--priority", args.priority)):
        if value is not None:
            cmd += [flag, str(value)]
    meta = [m for m in args.meta if m.partition("=")[0] not in structured]
    meta += [meta_arg(k, v) for k, v in structured.items()] + ([meta_arg("independent", independent)] if independent is not None else [])
    if meta:
        cmd += ["--meta", *meta]
    for flag, ids in (("--depends", args.depends), ("--blocks", args.blocks)):
        if ids:
            cmd += [flag, *map(str, ids)]
    tid = run.tg(*cmd)["id"]
    links = [f"depends on {', '.join('#%d' % i for i in args.depends)}" if args.depends else "",
             f"blocks {', '.join('#%d' % i for i in args.blocks)}" if args.blocks else "",
             f"independent: {independent}" if independent is not None else ""]
    run.emit("added", tid, None, None, f"{args.title} ({'; '.join(l for l in links if l) or 'no links'})")
    if is_decision and meta_pairs(args.meta).get("decider") == "operator":
        have = {**meta_pairs(args.meta), **structured}
        queue_notice(run, "decision", tid, None, decision_line(run, tid, args.title),
                     "answer it" + ("; " + ", ".join(f"#{b}" for b in args.blocks) + " wait for it" if args.blocks else ""),
                     default_text({"meta": have}), args.due or structured.get("due_at"))
    for _, task, reasons, weak in found:
        run.emit("candidate", task["id"], None, None, candidate_detail(task, reasons, weak, link_of(task)))
    return tid


KEEP_ON_INSTANCE = ("scope", "verify", "estimate")  # --meta pairs that belong to the instance's record, not to its task node


def stage_meta_pairs(pairs, *skip):
    """The raw `--meta` pairs whose key is not in `skip`."""
    return [p for p in pairs if p.partition("=")[0] not in skip]


def fill_template(text, **values):
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), m.group(0))), text)


def stage_approval(run, stage, rules, path_set, area):
    """(approval level, on_timeout) of a stage: the highest of its workflow value, the `approval` of each matching rule and
    the `approval_floor` of its verify kind. A `human` approval holds only when a rule that asks this stage for `human` says so."""
    level = stage.approval
    floor = run.config["workflow_policy"]["approval_floor"].get(stage.verify)
    if floor and LEVEL[floor] > LEVEL[level]:
        level = floor
    for rule in rules:
        asked = (rule.get("approval") or {}).get(stage.id) or (rule.get("approval") or {}).get(stage.type)
        if asked and LEVEL[asked] > LEVEL[level]:
            level = asked
    hold = level == "human" and any(
        rule.get("on_timeout") == "hold" and ((rule.get("approval") or {}).get(stage.id) or (rule.get("approval") or {}).get(stage.type)) == "human"
        for rule in rules)  # only a rule that asks this stage for `human` may hold it
    return level, "hold" if hold else "approve"


def approval_notes(stage_id, level, hold):
    facts = ("Manager approval checks workflow facts only, never the work: the stage is merged, every `decision:` follow-up "
             "of it is triaged, and a splittable stage after it is split or declined in one line. " if level == "manager" else
             "The owner decides this. ")
    default = ("It has no deadline: it waits until the owner answers." if hold else
               "If nobody answers by the due time, `run.py record` approves it by default.")
    return (f"Approval of stage {stage_id}. The decision opens when the stage merges. {facts}{default} "
            f"Answer: run.py stage <instance> approve {stage_id}.")


def add_workflow(run, args):
    """`add --workflow <name>`: one instance task, one task for each stage that is created, and one decision for each
    stage whose approval is not `auto`, in one locked run. Every stage task goes through cmd_add with real --depends: its
    upstream stage tasks and their approvals; a root stage takes the external --depends."""
    policy = run.config["workflow_policy"]
    if not policy["enabled"]:
        raise Refused("workflows are off; set `enabled = true` under [workflow_policy] in .agentic-team.toml to use --workflow")
    if args.type:
        raise Refused("--workflow creates tasks and decisions of its own; leave out --type")
    catalog = load_workflows(run)
    if catalog.problems:
        raise Refused("fix the workflow files first (`run.py workflows --check`):\n  " + "\n  ".join(catalog.problems))
    pick = resolve_choice(run, catalog, args)
    wf = catalog.workflows.get(pick["resolved"])
    if wf is None:
        raise Refused(f"no workflow named {pick['resolved']!r}; available workflows: {', '.join(sorted(catalog.workflows)) or 'none'}")
    meta = meta_pairs(args.meta)
    scope, verify = str(meta.get("scope") or "").strip(), str(meta.get("verify") or "").strip()
    rules = matching_rules(run, scope, meta.get("area"))
    wf, plan, applied = plan_with_rules(catalog, wf, rules, args.with_, args.skip)
    if any(s.decides for s in plan.stages) and len(plan.stages) > 1:
        raise Refused(f"workflow {wf.name} decides its remaining stages; run.py stage <instance> expand creates them")
    why, acceptance = parse_notes(args.notes)
    if not (why and acceptance):
        raise Refused("the notes need a sentence on why the work is needed and acceptance lines, written as `- [ ] <line>` or "
                      "`Acceptance: <line>` (a numbered list does not count): every stage task starts from them")
    for stage in plan.stages:
        if stage.scope == "instance" and not scope:
            raise Refused(f'stage {stage.id} writes the instance SCOPE: add --meta scope="<paths it may write; paths it may not>"')
        if stage.verify != "design-doc" and not (verify or stage.verify_cmd):
            raise Refused(f'stage {stage.id} needs a VERIFY: add --meta verify="<exact commands or checks>"')
    independent, found_candidates, link_of = link_gate(run, args, False)
    risk = max((r["risk"] for r in rules if r.get("risk")), key=lambda v: RISK_RANK[v], default=None)
    design_dir = policy["design_dir"]
    base = wfl.slug(args.title)
    passed = stage_meta_pairs(args.meta, *KEEP_ON_INSTANCE, "workflow", "workflow_record", "stage", "role", "verify_kind", "risk")
    version = wfl.file_version(wf.path)
    created, decisions, entries, root_note = {}, {}, [], None
    instance = None
    mark = len(run.events)
    with workflow_lock(run):
        try:
            record = {"workflow": wf.name, "version": version, "optional": plan.optional, "rule": rules[0]["name"] if rules else None,
                      "pick": pick, "rules": applied, "picked_at": run.now(), "overrides": [],
                      "adjustments": [], "ended": None, "scope": scope, "verify": verify, "stages": entries}
            instance = cmd_add(run, argparse.Namespace(
                title=args.title, notes=args.notes, depends=[], blocks=args.blocks, independent=args.independent, parent=args.parent,
                type=None, start=args.start, due=args.due, promised=None, priority=args.priority, workflow=None, settled=True,
                meta=[meta_arg("workflow", wf.name), *passed, *([meta_arg("risk", risk)] if risk else [])]))
            root_note = independent if independent is not None else f"root stage of workflow instance #{instance}"
            for stage in plan.stages:
                created_id = create_stage(run, args, wf, stage, plan, instance, created, decisions, entries, passed, risk, rules,
                                          scope, verify, why, acceptance, design_dir, base, root_note)
                created[stage.id] = created_id
            run.edit_meta(instance, workflow_record=record)
        except BaseException:
            roll_back(run, instance, mark)
            raise
    skipped = ", ".join(f"{k} ({'--skip' if v == 'skipped' else 'not asked for'})" for k, v in plan.optional.items() if v != "with")
    approvals = ", ".join(f"{e['id']} {e['approval']}" for e in entries if e["approval"] != "auto")
    roots = [created[s.id] for s in plan.stages if not plan.after[s.id]]
    listed = ", ".join(f"{e['id']} #{e['task']}" for e in entries)
    report_choice(run, instance, wf, args.title, pick, applied)
    run.emit("workflow-added", instance, None, None,
             f"{wf.name}: {args.title}; stages {listed}"
             + (f"; left out: {skipped}" if skipped else "") + (f"; approvals: {approvals}" if approvals else "")
             + choice_text(pick, applied),
             f"run.py launch {roots[0]}" if roots else None)
    for _, task, reasons, weak in found_candidates:
        run.emit("candidate", task["id"], None, None, candidate_detail(task, reasons, weak, link_of(task)))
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
    run.emit("workflow-rollback", instance, None, None,
             "the instance was not created; removed " + (", ".join(f"#{t}" for t in removed) or "nothing")
             + (f"; could not remove {', '.join(failed)}" if failed else ""),
             f"remove them by hand: tg rm <id>" if failed else None)


def resolve_choice(run, catalog, args):
    """The `pick` of a workflow record: how the workflow was chosen. `--pick` resolves the two answers; `--workflow` names it."""
    if not getattr(args, "pick", None):
        return {"answers": None, "seeds": None, "resolved": args.workflow, "rule": "named", "unsure": False,
                "when_unsure": run.config["workflow_policy"]["when_unsure"]}
    if args.workflow:
        raise Refused("--pick chooses the workflow from two answers; leave out --workflow, or leave out --pick to name it yourself")
    if getattr(args, "seed", None) is None:
        raise Refused("--pick needs --seed <n>, the seed of the Manager's own prompt; the subagent's prompt used n+1")
    answers, res = answers_of(run, catalog, args.pick)
    return {"answers": answers, "seeds": [args.seed, args.seed + 1], "resolved": res.workflow, "rule": res.rule, "unsure": res.unsure,
            "when_unsure": run.config["workflow_policy"]["when_unsure"]}


def matching_rules(run, scope, area):
    """The `[[workflow_rule]]` tables whose `match_paths` fit a write path of the SCOPE, or whose `match_area` names the area."""
    return matching_rules_for_paths(run, write_paths(scope), area)


def matching_rules_for_paths(run, paths, area):
    return [r for r in run.config.get("workflow_rule") or [] if wfl.rule_matches(r, paths, area)]


def plan_with_rules(catalog, wf, rules, with_ids, skip_ids):
    """(workflow, plan, applications): the plan of `wf` after the hard rules. A rule's stage that is optional is forced on
    (--with); one that `wf` lacks moves the work to the lightest workflow that has it; a rule's stage in --skip is refused."""
    try:
        moved, with_ids, applied = wfl.apply_rules(catalog.workflows, wf, rules, list(with_ids), list(skip_ids))
    except ValueError as exc:
        raise Refused(str(exc))
    try:
        return moved, wfl.build_plan(moved, with_ids, skip_ids), applied
    except ValueError as exc:
        named = next((a["rule"] for a in applied if a["action"] == "moved"), None)
        raise Refused((f"rule {named} moved the work from {wf.name} to {moved.name}: " if named else "") + str(exc))


def choice_text(pick, applied):
    """The choice as a clause of the `workflow-added` line: the pick, and each rule that changed the work."""
    parts = []
    if pick["answers"]:
        parts.append(f"pick {'/'.join(pick['answers'])} -> {pick['resolved']} ({pick['rule']}" +
                     (f"; unsure -> {pick['when_unsure']}" if pick["unsure"] else "") + ")")
    for app in applied:
        if app["action"] == "moved":
            parts.append(f"rule {app['rule']} moved the work from {app['from']} to {app['to']} (stage {app['stage']} on)")
        elif app["action"] == "forced-with":
            parts.append(f"rule {app['rule']} forced stage {app['stage']} on")
        else:
            parts.append(f"rule {app['rule']}: {app['action']}")
    return "".join(f"; {p}" for p in parts)


def report_choice(run, instance, wf, title, pick, applied):
    """Say after the fact how the workflow was chosen: a `workflow-picked` line for a pick, a `workflow-rule` line for each rule
    that matched, and, for an unsure pick or a rule that changed the work, one `workflow-pick` notice when notifications ask for it."""
    changed = [a for a in applied if a["action"] in ("moved", "forced-with")]
    if pick["answers"]:
        run.emit("workflow-picked", instance, None, None,
                 f"{wf.name}: answers {pick['answers'][0]} and {pick['answers'][1]} (seeds {pick['seeds'][0]}, {pick['seeds'][1]}); "
                 f"resolved by {pick['rule']}" + (f"; unsure, so {pick['when_unsure']}" if pick["unsure"] else ""))
    for app in applied:
        run.emit("workflow-rule", instance, None, None, f"{app['rule']}: {app['action']}"
                 + (f" stage {app['stage']}" if app.get("stage") else "")
                 + (f", {app['from']} -> {app['to']}" if app["action"] == "moved" else ""))
    if pick["unsure"] or changed:
        queue_notice(run, "workflow-pick", instance, None, f"Workflow of #{instance} {title}: {wf.name}{choice_text(pick, applied)}",
                     "nothing to do: the Manager chose; override with run.py stage <instance> rechoose <workflow> --by operator")


def create_stage(run, args, wf, stage, plan, instance, created, decisions, entries, passed, risk, rules, scope, verify, why,
                 acceptance, design_dir, base, root_note, depends=None, origin=None, extra=""):
    """Create the task of one stage, and its approval decision when it has one; returns the task id. `depends` names the
    dependencies outright (`stage escalate`: the upstream of the stage it goes in front of), instead of those of `plan`;
    `origin` is the `stage_origin` meta (default: `with` for an optional stage, else `expand`); `extra` is added to the goal."""
    design = stage.verify == "design-doc"
    slug = f"{base}-{stage.id}"
    values = {"design_dir": design_dir, "slug": slug}
    path = fill_template(stage.scope, **values) if stage.scope != "instance" else ""
    stage_scope = f"{path}; do not change anything else" if path else scope
    stage_verify = (fill_template(stage.verify_cmd, path=path, **values) if stage.verify_cmd else
                    f"The document {path} meets every ACCEPTANCE line." if design and path else verify)
    level, on_timeout = stage_approval(run, stage, rules, write_paths(scope), None)
    own = stage.own_acceptance and bool(stage.acceptance)  # a code stage type flagged `own_acceptance` (`pin`) is judged by its lines, not the instance's
    lines = list(stage.acceptance) if design or own else []
    if design:
        if not any("instance acceptance" in l.lower() for l in lines):
            lines.append("Covers every instance acceptance line.")
    elif not own:
        lines += acceptance
    goal = f"Why: {why} (stage {stage.id} of the {wf.name} workflow, instance #{instance})." + (f" {extra}" if extra else "")
    if design or own:
        goal += " Instance acceptance: " + "; ".join(acceptance) + "."
    notes = goal + "\n" + "\n".join(f"- [ ] {l}" for l in lines)
    notes_text = wfl.stage_notes(wf.body, stage.id)
    pairs = [meta_arg("stage", stage.id), meta_arg("stage_origin", origin or ("with" if stage.optional else "expand")), meta_arg("role", stage.role),
             meta_arg("verify_kind", stage.verify), meta_arg("scope", stage_scope), meta_arg("verify", stage_verify), *passed]
    if stage.estimate is not None:
        pairs.append(f"estimate={stage.estimate}")
    if risk:
        pairs.append(meta_arg("risk", risk))
    if notes_text:
        pairs.append(meta_arg("workflow_notes", notes_text))
    if depends is None:
        depends = []
        for up in plan.after[stage.id]:
            depends += [created[up]] + ([decisions[up]] if up in decisions else [])
        external = [] if depends else list(args.depends)
        depends = depends or external
    tid = cmd_add(run, argparse.Namespace(
        title=f"{args.title} — {stage.id}", notes=notes, depends=depends, blocks=[], independent=None if depends else root_note,
        parent=instance, type=None, start=None, due=None, promised=None, priority=args.priority, workflow=None, quiet=True, meta=pairs))
    entry = {"id": stage.id, "type": stage.type, "task": tid, "approval": level, "approval_id": None, "split": stage.split,
             "after": plan.after[stage.id] if plan is not None else []}
    entries.append(entry)
    if level != "auto":
        node = create_approval(run, instance, args.title, stage.id, [tid], level, on_timeout == "hold")
        decisions[stage.id] = node
        entry["approval_id"] = node
        run.edit_meta(tid, approval_id=node)
    return tid


def create_approval(run, instance, title, stage_id, task_ids, level, hold):
    """The approval decision of a stage, under the instance: pending until the stage merges, and it depends on the stage's
    tasks (every part of a split stage). Returns its id."""
    return cmd_add(run, argparse.Namespace(
        title=f"Approve {stage_id} of {title}", notes=approval_notes(stage_id, level, hold), depends=list(task_ids), blocks=[],
        independent=None, parent=instance, type="decision", start=None, due=None, promised=None, priority=None, workflow=None,
        approval_for=task_ids[0], quiet=True,
        meta=["decider=manager", meta_arg("approval_for", task_ids[0]), meta_arg("approval_stage", stage_id), meta_arg("approval_level", level),
              meta_arg("approval_state", "pending"), meta_arg("on_timeout", "hold" if hold else "approve"),
              meta_arg("default", "hold" if hold else "approve")]))
