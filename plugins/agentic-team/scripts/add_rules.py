"""The rules of `add`: which links a new task needs and which open tasks may be related, how a workflow is chosen, and the
tasks, links and approvals of a workflow instance. Every rule is a function of its arguments."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, NamedTuple

from brief_reports import PATH_EXTENSIONS, write_paths
from briefs import parse_notes
from lifecycle import DECISION_CARD, Refused, meta_arg, ref_ids
from vocabulary import APPROVAL_LEVELS
from workflows import Catalog, Plan, Resolution, Stage, Workflow, apply_rules, build_plan, rule_matches, stage_notes

LEVEL = {level: rank for rank, level in enumerate(APPROVAL_LEVELS)}
RISK_RANK = {level: rank for rank, level in enumerate(("low", "medium", "high"))}


def meta_of(task: dict) -> dict:
    return task.get("meta") or {}


def numbers(ids: Iterable[int]) -> str:
    return ", ".join(f"#{i}" for i in ids)


# ------------------------------------------------------------------- the tasks that may be related to a new one

TITLE_COMMON = frozenset("""with from that this into when then than also have will must should only each their there
about after before task tasks make adds add fix fixes update updates support using used uses new more less over under
between same other some none work""".split())
CJK_COMMON = frozenset("任务 修复 改为 支持 实现 添加 增加 更新 优化 相关 功能 处理 调整 新增 删除 使用 进行 需要".split())
CJK_RUN = re.compile(r"[㐀-䶿一-鿿]+")
ISSUE_REF = re.compile(r"(?:gh\s+(?:issue|pr)\s+view\s+|#)(\d+)")
MAX_CANDIDATES = 10
STRONG_SEGMENTS = 4  # a shared directory this deep names one area; a shallower one (apps/api/tests) names a layer of the repository


class Candidate(NamedTuple):
    """A node that may be related to the new task."""
    strength: int
    task: dict
    reasons: list[str]
    weak: bool


def shared_path(a: str, b: str) -> str | None:
    """The path that two write paths share (the shallower, when one lies inside the other), or None."""
    if a == b or a.startswith(b + "/"):
        return b
    return a if b.startswith(a + "/") else None


def is_file_path(path: str) -> bool:
    return path.rsplit("/", 1)[-1].rsplit(".", 1)[-1] in PATH_EXTENSIONS and "." in path.rsplit("/", 1)[-1]


def scope_overlaps(mine: Iterable[str], theirs: Iterable[str]) -> tuple[list[str], list[str]]:
    """(strong, shallow): the shared paths of two scopes. Strong: the same file, or a shared directory of 4 or more
    segments."""
    strong: set[str] = set()
    shallow: set[str] = set()
    for a in mine:
        for b in theirs:
            if (shared := shared_path(a, b)) is None:
                continue
            (strong if (a == b and is_file_path(a)) or shared.count("/") + 1 >= STRONG_SEGMENTS else shallow).add(shared)
    return sorted(strong), sorted(shallow)


def title_words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", title.lower()) if w not in TITLE_COMMON}


def title_bigrams(title: str) -> set[str]:
    return {run[i:i + 2] for run in CJK_RUN.findall(title) for i in range(len(run) - 1)} - CJK_COMMON


def title_overlap(a: str, b: str) -> list[str]:
    """The words (two or more of 4+ letters) or the CJK bigrams (three or more) that two titles share."""
    words, bigrams = sorted(title_words(a) & title_words(b)), sorted(title_bigrams(a) & title_bigrams(b))
    return words if len(words) >= 2 else bigrams if len(bigrams) >= 3 else []


def add_candidates(tasks: list[dict], title: str, notes: str | None, scope: Any) -> list[Candidate]:
    """The open or in-progress nodes that may be related to the new task, the strongest first. Strength: a shared file or a
    directory of 4 or more segments 4, a shared #n reference 3, a shallow shared directory 2, title words 1. A node that is
    not a task (an external, a decision) matches by a shared reference only."""
    mine, refs = write_paths(scope), set(ISSUE_REF.findall(notes or ""))
    found = []
    for task in tasks:
        if task["status"] not in ("open", "in_progress"):
            continue
        reasons: list[str] = []
        strength, shallow_only = 0, False
        if task.get("type", "task") == "task":
            strong, shallow = scope_overlaps(mine, write_paths(meta_of(task).get("scope")))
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
            found.append(Candidate(strength, task, reasons, shallow_only))
    found.sort(key=lambda c: (-c.strength, -len(c.reasons), c.task["id"]))
    return found[:MAX_CANDIDATES]


def link_paths(tasks: list[dict], depends: Iterable[int], blocks: Iterable[int]) -> dict[int, int]:
    """task id -> the given id it is reached through: along `depends_on` from each --depends id (what that task needs),
    and against it from each --blocks id (what needs that task), at any depth."""
    needs = {t["id"]: ref_ids(t.get("depends_on")) for t in tasks}
    needed_by: dict[int, list[int]] = {}
    for tid, deps in needs.items():
        for dep in deps:
            needed_by.setdefault(dep, []).append(tid)
    reached: dict[int, int] = {}
    for start, graph in [(d, needs) for d in depends] + [(b, needed_by) for b in blocks]:
        todo = list(graph.get(start, []))
        while todo:
            tid = todo.pop()
            if tid not in reached:
                reached[tid] = start
                todo += graph.get(tid, [])
    return reached


def candidate_link(tid: int, depends: list[int], blocks: list[int], independent: str | None, reached: dict[int, int]) -> bool | int | None:
    """How the new task is linked to the candidate: True (named), an id (through that one), False (not at all), or None when
    the new task names no task."""
    if independent is not None or not (depends or blocks):
        return None
    return True if tid in depends or tid in blocks else reached.get(tid, False)


def candidate_detail(found: Candidate, link: bool | int | None) -> str:
    task, phase, kind = found.task, meta_of(found.task).get("phase"), found.task.get("type", "task")
    where = (kind + ", " if kind != "task" else "") + task["status"] + (f", {phase}" if phase else "")
    # by identity: task #1 is equal to True
    mark = "" if link is None else "; linked" if link is True else "; not linked" if link is False else f"; linked (via #{link})"
    return f"{task['title']} [{where}]: {'; '.join(found.reasons)}{'; weak' if found.weak else ''}{mark}"


# ------------------------------------------------------------------- `add`: one task

UNSETTLED = ('settle the dependencies of the new task: --depends <ids> (it needs their result or code), --blocks <ids> '
             '(they need it), or --independent "<why no task is related>"; the candidates above may be related')


def independent_reason(independent: str | None, depends: list[int], blocks: list[int]) -> str | None:
    """The reason of --independent, or None without it. An empty reason and a reason beside a link are refused."""
    reason = independent.strip() if independent is not None else None
    if reason == "":
        raise Refused('--independent takes the reason: --independent "<why no task is related>"')
    if reason is not None and (depends or blocks):
        raise Refused("give --depends/--blocks or --independent, not both")
    return reason


def is_unsettled(is_decision: bool, depends: list[int], blocks: list[int], independent: str | None) -> bool:
    return not (is_decision or depends or blocks or independent is not None)


def check_notes_source(notes: str | None) -> None:
    if notes:
        raise Refused("give --notes or --notes-file, not both")


def check_decision_blocks(is_decision: bool, blocks: list[int], approval_for: int | None) -> None:
    """A decision with nothing that waits for it is refused; the approval of a stage blocks its followers later."""
    if is_decision and not blocks and not approval_for:
        raise Refused('a decision needs --blocks <ids>, the tasks that wait for the answer: run.py add "<question>" '
                      f"--type decision --meta decider=operator {DECISION_CARD} --blocks <ids>")


def add_arguments(args: Any, structured: dict, independent: str | None) -> list[str]:
    """The arguments of `tg` that create the task of these `add` options. `structured`: the checked fields of an operator
    decision, which win over the same keys of --meta."""
    cmd = ["add", args.title]
    for flag, value in (("--notes", args.notes), ("--type", args.type), ("--parent", args.parent), ("--start", args.start),
                        ("--due", args.due or structured.get("decide_by")), ("--promised", args.promised), ("--priority", args.priority)):
        if value is not None:
            cmd += [flag, str(value)]
    meta = without_keys(args.meta, *structured)
    meta += [meta_arg(k, v) for k, v in structured.items()] + ([meta_arg("independent", independent)] if independent is not None else [])
    if meta:
        cmd += ["--meta", *meta]
    for flag, ids in (("--depends", args.depends), ("--blocks", args.blocks)):
        if ids:
            cmd += [flag, *map(str, ids)]
    return cmd


def added_line(title: str, depends: list[int], blocks: list[int], independent: str | None) -> str:
    links = [f"depends on {numbers(depends)}" if depends else "", f"blocks {numbers(blocks)}" if blocks else "",
             f"independent: {independent}" if independent is not None else ""]
    return f"{title} ({'; '.join(l for l in links if l) or 'no links'})"


def answer_action(blocks: list[int]) -> str:
    return "answer it" + ("; " + numbers(blocks) + " wait for it" if blocks else "")


def without_keys(pairs: list[str], *skip: str) -> list[str]:
    """The raw `--meta` pairs whose key is not in `skip`."""
    return [p for p in pairs if p.partition("=")[0] not in skip]


# ------------------------------------------------------------------- the choice of a workflow

def check_workflow_options(enabled: bool, kind: str | None) -> None:
    if not enabled:
        raise Refused("workflows are off; set `enabled = true` under [workflow_policy] in .agentic-team.toml to use --workflow")
    if kind:
        raise Refused("--workflow creates tasks and decisions of its own; leave out --type")


def check_catalog(problems: list[str], code: int = 2) -> None:
    if problems:
        raise Refused("fix the workflow files first (`run.py workflows --check`):\n  " + "\n  ".join(problems), code)


def named_workflow(catalog: Catalog, name: str) -> Workflow:
    wf = catalog.workflows.get(name)
    if wf is None:
        raise Refused(f"no workflow named {name!r}; available workflows: {', '.join(sorted(catalog.workflows)) or 'none'}")
    return wf


def check_pick_options(workflow: str | None, seed: int | None) -> None:
    if workflow:
        raise Refused("--pick chooses the workflow from two answers; leave out --workflow, or leave out --pick to name it yourself")
    if seed is None:
        raise Refused("--pick needs --seed <n>, the seed of the Manager's own prompt; the subagent's prompt used n+1")


def named_pick(workflow: str, when_unsure: str) -> dict:
    """The `pick` of a workflow record for a workflow that --workflow names."""
    return {"answers": None, "seeds": None, "resolved": workflow, "rule": "named", "unsure": False, "when_unsure": when_unsure}


def resolved_pick(answers: list[str], seed: int, res: Resolution, when_unsure: str) -> dict:
    """The `pick` of a workflow record for the two answers of --pick."""
    return {"answers": answers, "seeds": [seed, seed + 1], "resolved": res.workflow, "rule": res.rule, "unsure": res.unsure,
            "when_unsure": when_unsure}


def matching_rules(table: list[dict] | None, paths: set[str], area: Any, recorded: Iterable[str] = ()) -> list[dict]:
    """The `[[workflow_rule]]` tables whose `match_paths` fit one of the write paths, whose `match_area` names the area, or
    whose name is in `recorded`."""
    return [r for r in table or [] if r["name"] in recorded or rule_matches(r, paths, area)]


def highest_risk(rules: list[dict]) -> str | None:
    return max((r["risk"] for r in rules if r.get("risk")), key=lambda v: RISK_RANK[v], default=None)


def plan_with_rules(catalog: Catalog, wf: Workflow, rules: list[dict], with_ids: list[str], skip_ids: list[str]) -> tuple[Workflow, Plan, list[dict]]:
    """(workflow, plan, applications): the plan of `wf` after the hard rules. A rule's stage that is optional is forced on
    (--with); one that `wf` lacks moves the work to the lightest workflow that has it; a rule's stage in --skip is refused."""
    try:
        moved, with_ids, applied = apply_rules(catalog.workflows, wf, rules, list(with_ids), list(skip_ids))
    except ValueError as exc:
        raise Refused(str(exc))
    try:
        return moved, build_plan(moved, with_ids, skip_ids), applied
    except ValueError as exc:
        named = next((a["rule"] for a in applied if a["action"] == "moved"), None)
        raise Refused((f"rule {named} moved the work from {wf.name} to {moved.name}: " if named else "") + str(exc))


def check_decided(wf: Workflow, plan: Plan) -> None:
    if any(s.decides for s in plan.stages) and len(plan.stages) > 1:
        raise Refused(f"workflow {wf.name} decides its remaining stages; run.py stage <instance> expand creates them")


def instance_notes(notes: str | None) -> tuple[str, list[str]]:
    """(why, acceptance lines) of the notes of a new instance; notes without both are refused."""
    why, acceptance = parse_notes(notes)
    if not (why and acceptance):
        raise Refused("the notes need a sentence on why the work is needed and acceptance lines, written as `- [ ] <line>` or "
                      "`Acceptance: <line>` (a numbered list does not count): every stage task starts from them")
    return why, acceptance


def check_stage_fields(stages: list[Stage], scope: str, verify: str) -> None:
    for stage in stages:
        if stage.scope == "instance" and not scope:
            raise Refused(f'stage {stage.id} writes the instance SCOPE: add --meta scope="<paths it may write; paths it may not>"')
        if stage.verify != "design-doc" and not (verify or stage.verify_cmd):
            raise Refused(f'stage {stage.id} needs a VERIFY: add --meta verify="<exact commands or checks>"')


def choice_text(pick: dict, applied: list[dict]) -> str:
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


def choice_events(name: str, pick: dict, applied: list[dict]) -> list[tuple[str, str]]:
    """(event, detail) of the lines that say how the workflow `name` was chosen: the pick, and each rule that matched."""
    lines = []
    if pick["answers"]:
        lines.append(("workflow-picked",
                      f"{name}: answers {pick['answers'][0]} and {pick['answers'][1]} (seeds {pick['seeds'][0]}, {pick['seeds'][1]}); "
                      f"resolved by {pick['rule']}" + (f"; unsure, so {pick['when_unsure']}" if pick["unsure"] else "")))
    for app in applied:
        lines.append(("workflow-rule", f"{app['rule']}: {app['action']}" + (f" stage {app['stage']}" if app.get("stage") else "")
                      + (f", {app['from']} -> {app['to']}" if app["action"] == "moved" else "")))
    return lines


def choice_notice(instance: int, title: str, name: str, pick: dict, applied: list[dict]) -> str | None:
    """The owner's notice for an unsure pick or a rule that changed the work; None when the choice was plain."""
    if not (pick["unsure"] or any(a["action"] in ("moved", "forced-with") for a in applied)):
        return None
    return f"Workflow of #{instance} {title}: {name}{choice_text(pick, applied)}"


# ------------------------------------------------------------------- the tasks of an instance

KEEP_ON_INSTANCE = ("scope", "verify", "estimate")  # --meta pairs that belong to the instance's record, not to its task node
OWN_KEYS = ("workflow", "workflow_record", "stage", "role", "verify_kind", "risk")  # the meta that `add` sets itself


@dataclass(frozen=True)
class Instance:
    """What each stage of an instance is made from."""
    id: int
    title: str
    scope: str
    verify: str
    why: str
    acceptance: list[str]
    design_dir: str
    slug: str
    rules: list[dict]  # the hard rules that apply to it
    floors: dict[str, str]  # [workflow_policy] approval_floor
    risk: str | None
    passed: list[str]  # the --meta pairs that every stage gets


class StageTask(NamedTuple):
    title: str
    notes: str
    meta: list[str]
    level: str
    hold: bool


class ApprovalTask(NamedTuple):
    title: str
    notes: str
    meta: list[str]


def new_record(wf: Workflow, version: str, plan: Plan, rules: list[dict], pick: dict, applied: list[dict], at: str, scope: str,
               verify: str, entries: list[dict]) -> dict:
    """The `workflow_record` of a new instance."""
    return {"workflow": wf.name, "version": version, "optional": plan.optional, "rule": rules[0]["name"] if rules else None,
            "pick": pick, "rules": applied, "picked_at": at, "overrides": [],
            "adjustments": [], "ended": None, "scope": scope, "verify": verify, "stages": entries}


def fill_template(text: str, **values: str) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), m.group(0))), text)


def asked_level(rule: dict, stage: str, kind: str | None) -> str | None:
    """The approval that a rule asks of a stage, by its id, else by its type."""
    levels = rule.get("approval") or {}
    return levels.get(stage) or levels.get(kind)


def stage_approval(stage: Stage, rules: list[dict], floors: dict[str, str]) -> tuple[str, bool]:
    """(level, hold) of a stage's approval: the highest of its workflow value, the `approval` of each rule and the floor of its
    verify kind. A `human` approval holds only when a rule that asks this stage for `human` says so."""
    level = stage.approval
    for asked in (floors.get(stage.verify), *(asked_level(r, stage.id, stage.type) for r in rules)):
        if asked and LEVEL[asked] > LEVEL[level]:
            level = asked
    return level, level == "human" and any(r.get("on_timeout") == "hold" and asked_level(r, stage.id, stage.type) == "human" for r in rules)


def approval_notes(stage: str, level: str, hold: bool) -> str:
    facts = ("Manager approval checks workflow facts only, never the work: the stage is merged, every `decision:` follow-up "
             "of it is triaged, and a splittable stage after it is split or declined in one line. " if level == "manager" else
             "The owner decides this. ")
    default = ("It has no deadline: it waits until the owner answers." if hold else
               "If nobody answers by the due time, `run.py record` approves it by default.")
    return (f"Approval of stage {stage}. The decision opens when the stage merges. {facts}{default} "
            f"Answer: run.py stage <instance> approve {stage}.")


def approval_task(title: str, stage: str, tasks: list[int], level: str, hold: bool) -> ApprovalTask:
    """The approval decision of a stage of the instance `title`: pending until the stage merges."""
    timeout = "hold" if hold else "approve"
    return ApprovalTask(f"Approve {stage} of {title}", approval_notes(stage, level, hold),
                        ["decider=manager", meta_arg("approval_for", tasks[0]), meta_arg("approval_stage", stage),
                         meta_arg("approval_level", level), meta_arg("approval_state", "pending"), meta_arg("on_timeout", timeout),
                         meta_arg("default", timeout)])


def stage_task(wf: Workflow, stage: Stage, instance: Instance, origin: str | None = None, extra: str = "") -> StageTask:
    """The task of one stage. `origin` is the `stage_origin` meta (default: `with` for an optional stage, else `expand`); `extra`
    is added to the goal. A design stage, and one flagged `own_acceptance`, is judged by its own acceptance lines."""
    design = stage.verify == "design-doc"
    values = {"design_dir": instance.design_dir, "slug": f"{instance.slug}-{stage.id}"}
    path = fill_template(stage.scope, **values) if stage.scope != "instance" else ""
    scope = f"{path}; do not change anything else" if path else instance.scope
    verify = (fill_template(stage.verify_cmd, path=path, **values) if stage.verify_cmd else
              f"The document {path} meets every ACCEPTANCE line." if design and path else instance.verify)
    own = stage.own_acceptance and bool(stage.acceptance)
    lines = list(stage.acceptance) if design or own else list(instance.acceptance)
    if design and not any("instance acceptance" in l.lower() for l in lines):
        lines.append("Covers every instance acceptance line.")
    goal = f"Why: {instance.why} (stage {stage.id} of the {wf.name} workflow, instance #{instance.id})." + (f" {extra}" if extra else "")
    if design or own:
        goal += " Instance acceptance: " + "; ".join(instance.acceptance) + "."
    pairs = [meta_arg("stage", stage.id), meta_arg("stage_origin", origin or ("with" if stage.optional else "expand")),
             meta_arg("role", stage.role), meta_arg("verify_kind", stage.verify), meta_arg("scope", scope), meta_arg("verify", verify),
             *instance.passed]
    if stage.estimate is not None:
        pairs.append(f"estimate={stage.estimate}")
    if instance.risk:
        pairs.append(meta_arg("risk", instance.risk))
    if notes := stage_notes(wf.body, stage.id):
        pairs.append(meta_arg("workflow_notes", notes))
    level, hold = stage_approval(stage, instance.rules, instance.floors)
    return StageTask(f"{instance.title} — {stage.id}", goal + "\n" + "\n".join(f"- [ ] {l}" for l in lines), pairs, level, hold)


def stage_depends(upstream: list[str], created: dict[str, int], decisions: dict[str, int], external: list[int]) -> list[int]:
    """What the task of a stage waits for: the task and the approval of each upstream stage. A root stage waits for `external`."""
    found: list[int] = []
    for up in upstream:
        found += [created[up]] + ([decisions[up]] if up in decisions else [])
    return found or list(external)


def root_reason(tid: int) -> str:
    return f"root stage of workflow instance #{tid}"


def stage_entry(stage: Stage, task: int, level: str, after: list[str]) -> dict:
    """The entry of a stage in the workflow record."""
    return {"id": stage.id, "type": stage.type, "task": task, "approval": level, "approval_id": None, "split": stage.split, "after": after}


def listed_stages(entries: list[dict]) -> str:
    return ", ".join(f"{e['id']} #{e['task']}" for e in entries)


def workflow_added(name: str, title: str, plan: Plan, entries: list[dict], pick: dict, applied: list[dict]) -> tuple[str, str | None]:
    """(detail, next) of the `workflow-added` line."""
    skipped = ", ".join(f"{k} ({'--skip' if v == 'skipped' else 'not asked for'})" for k, v in plan.optional.items() if v != "with")
    approvals = ", ".join(f"{e['id']} {e['approval']}" for e in entries if e["approval"] != "auto")
    roots = [e["task"] for e in entries if not plan.after[e["id"]]]
    return (f"{name}: {title}; stages {listed_stages(entries)}" + (f"; left out: {skipped}" if skipped else "")
            + (f"; approvals: {approvals}" if approvals else "") + choice_text(pick, applied),
            f"run.py launch {roots[0]}" if roots else None)


def add_rolled_back(removed: list[int], failed: list[str]) -> tuple[str, str | None]:
    """(detail, next) of the line after a failed `add --workflow`."""
    return ("the instance was not created; removed " + (numbers(removed) or "nothing")
            + (f"; could not remove {', '.join(failed)}" if failed else ""), "remove them by hand: tg rm <id>" if failed else None)
