"""The rules of a workflow instance's stages: the facts of an instance, which approvals are due and who may answer them, what a
hard rule that matches late raises, what another workflow or a split keeps and changes, and what an abandoned stage leaves.

Most rules are functions of their arguments. The ones that read and write in turns reach Taskgraph and the output only through
`ops` (StageOps); stages.py passes the shell that does the work."""

import datetime
import re
from collections.abc import Callable, Iterable, Iterator
from typing import Any, NamedTuple, Protocol

from add_rules import (LEVEL, RISK_RANK, approval_notes, asked_level, choice_text, is_file_path, listed_stages, matching_rules, meta_of,
                       numbers, root_reason, scope_overlaps)
from brief_reports import NOT_WRITE, write_paths
from clock import stamp_of
from lifecycle import (CLOSED, FINISHED, OWNER, REVISE, Refused, holds_for_owner, is_instance, meta_arg, ref_ids, task_phase,
                       verdict_of, wanted_attempt)
from workflows import Plan, Stage, Workflow


class StageOps(Protocol):
    """What the rules ask of an instance's tasks and do to them. A method that returns None is an act."""
    def read_task(self, tid: int) -> dict: ...
    def results(self, tid: int) -> list[dict]: ...
    def follow_ups(self, body: str | None) -> list[tuple[str, str]]: ...
    def now(self) -> str: ...
    def age_minutes(self, stamp: str) -> float: ...
    def say(self, event: str, tid: int, detail: str, next: str | None = None) -> None: ...
    def set_meta(self, tid: int, **meta: Any) -> None: ...
    def create_approval(self, instance: int, title: str, stage: str, tasks: list[int], level: str, hold: bool) -> int: ...
    def open_approval(self, stage: dict) -> None: ...
    def close_approval(self, decision: dict, text: str, outcome: str, by: str) -> None: ...
    def write_approval(self, decision: dict, unset: tuple[str, ...] = (), **meta: Any) -> None: ...
    def write_notes(self, did: int, notes: str) -> None: ...
    def ask_owner(self, decision: dict, action: str, default: str, due: str | None) -> None: ...
    def make_wait(self, later: int, node: int) -> None: ...


# ------------------------------------------------------------------- the facts of an instance

def record_of(node: dict) -> dict:
    record = meta_of(node).get("workflow_record")
    if not isinstance(record, dict):
        raise Refused(f"#{node['id']} is not a workflow instance; run.py add --workflow creates one")
    return record


def by_stage(tasks: list[dict]) -> dict[str, list[dict]]:
    """{stage id: the tasks of the stage}, from the tasks under an instance."""
    found: dict[str, list[dict]] = {}
    for task in tasks:
        if sid := meta_of(task).get("stage"):
            found.setdefault(sid, []).append(task)
    return found


def tasks_of(found: dict[str, list[dict]], stage: str, tid: int) -> list[dict]:
    if stage not in found:
        raise Refused(f"#{tid} has no stage {stage}; its stages are {', '.join(found) or 'none'}")
    return found[stage]


def stage_dict(task: dict, rows: list[dict], decisions: dict[int, dict], categories: Callable[[str], list[str]]) -> dict:
    """One stage task as the retro reads it: its place, its times, its attempts and revisions, its verifier verdicts and the
    `categories` of the blocking findings that failed it, and the outcome of its approval. Everything comes from Taskgraph."""
    meta = meta_of(task)
    rows = sorted(rows, key=lambda r: r["id"])
    verifiers = [r for r in rows if r["kind"] == "verify" and r.get("author") not in ("manager", "ci", OWNER)]
    attempts = [r["attempt"] for r in rows if r["kind"] == "task" and r.get("attempt")]
    node = decisions.get(meta.get("approval_id") or 0)
    approval = None
    if node:
        am = meta_of(node)
        approval = {"level": am.get("approval_level"), "outcome": am.get("approval_outcome"), "by": am.get("approved_by"),
                    "state": am.get("approval_state"), "on_timeout": am.get("on_timeout"), "opened_at": am.get("opened_at"),
                    "answered_at": am.get("answered_at")}
    return {"id": meta.get("stage"), "task": task["id"], "state": meta.get("stage_state"), "origin": meta.get("stage_origin"),
            "status": task["status"], "created_at": task.get("created_at"), "done_at": task.get("done_at"),
            "started_at": meta.get("started_at"),
            "attempts": max(attempts, default=0), "revisions": sum(1 for r in rows if r["kind"] == REVISE and r.get("author") == "manager"),
            "verdicts": [v for v in (verdict_of(r) for r in verifiers) if v],
            "failed": [c for r in verifiers if verdict_of(r) == "verify-failed" for c in categories(r.get("body") or "")],
            "approval": approval}


def instance_facts(tasks: list[dict], rows: list[dict], decisions: list[dict], since: datetime.datetime | None,
                   categories: Callable[[str], list[str]]) -> list[dict]:
    """The instances created since `since` (None: all), as `workflow_stats` reads them."""
    nodes = {t["id"]: t for t in decisions}
    children: dict[int, list[dict]] = {}
    for t in tasks:
        if meta_of(t).get("stage") and t.get("parent") is not None and t["type"] == "task":
            children.setdefault(t["parent"], []).append(t)
    results: dict[int, list[dict]] = {}
    for r in rows:
        results.setdefault(r["task_id"], []).append(r)
    found = []
    for t in sorted(tasks, key=lambda x: x["id"]):
        record = meta_of(t).get("workflow_record")
        if not (is_instance(t) and isinstance(record, dict)):
            continue
        made = stamp_of(t.get("created_at"))
        if since is not None and (made is None or made < since):
            continue
        found.append({"id": t["id"], "title": t["title"], "created_at": t.get("created_at"), "record": record,
                      "stages": [stage_dict(c, results.get(c["id"], []), nodes, categories)
                                 for c in sorted(children.get(t["id"], []), key=lambda x: x["id"])]})
    return found


# ------------------------------------------------------------------- the approval of a stage

class ApproveOptions(NamedTuple):
    """The options of `run.py stage <instance> approve <stage>`."""
    stage: str
    by: str
    default: bool
    note: str | None
    decline_split: str | None


def opens_now(decision: dict, stage: dict | None) -> bool:
    """A pending approval whose stage merged."""
    return bool(meta_of(decision).get("approval_state") == "pending" and stage and stage["status"] == "done")


def takes_default(decision: dict) -> bool:
    """An open approval with a due time. A `human` approval that holds waits for the owner whatever its due time."""
    meta = meta_of(decision)
    return bool(meta.get("approval_state") == "open" and meta.get("due_at")
                and not holds_for_owner(meta))


def is_due(due: datetime.datetime | None, now: datetime.datetime) -> bool:
    return due is not None and now >= due


def default_applied(decision: dict) -> str:
    meta = meta_of(decision)
    return (f"the {meta.get('approval_level')} approval of {meta.get('approval_stage')} passed its due time {meta['due_at']}; "
            "applied the default: approve")


def untriaged_decisions(rows: list[dict], ops: StageOps) -> list[str]:
    """The `decision:` follow-up lines of a task's reports that no `triage` row names, as `<result>#<line>`."""
    triaged = {m.group(1) for r in rows if r["kind"] == "triage" and (m := re.search(r"(?m)^Row: (\S+)$", r.get("body") or ""))}
    return [f"{r['id']}#{n}" for r in rows if r["kind"] in ("task", "verify")
            for n, (label, _) in enumerate(ops.follow_ups(r.get("body")), 1) if label == "decision" and f"{r['id']}#{n}" not in triaged]


def may_split(entry: dict, tasks: list[dict]) -> bool:
    """A stage of the instance that its workflow lets the Manager split, and that is neither split nor declined."""
    return bool(entry.get("split") and not any(meta_of(t).get("stage_part") for t in tasks) and not meta_of(tasks[0]).get("split_declined"))


def approve(tid: int, record: dict, found: dict[str, list[dict]], options: ApproveOptions, ops: StageOps) -> None:
    """Answer the approval of a stage of instance `tid`. The Manager's answer needs every `decision:` follow-up triaged and each
    splittable stage after it split or declined; a `human` approval is the owner's; --default applies only past the due time."""
    stage, by = options.stage, options.by
    did = meta_of(tasks_of(found, stage, tid)[0]).get("approval_id")
    if not did:
        raise Refused(f"stage {stage} of #{tid} has no approval to answer: its approval is auto")
    decision = ops.read_task(did)
    meta = meta_of(decision)
    if decision["status"] == "done":
        ops.say("approved", did, f"{stage} of #{tid} is approved already")
        return
    if waiting := [t["id"] for t in found[stage] if t["status"] != "done"]:
        raise Refused(f"stage {stage} ({numbers(waiting)}) is not merged yet; its approval opens when every part of it has merged")
    level = meta.get("approval_level")
    holds = holds_for_owner(meta)
    if options.default:
        if meta.get("approval_state") != "open":
            raise Refused(f"the approval of {stage} is not open, so it is not due: run.py record opens it when it sees the merge")
        if holds:
            raise Refused(f"the approval of {stage} holds until the owner answers (its rule sets on_timeout = \"hold\"); "
                          f"run.py stage {tid} approve {stage} --by operator once the owner has")
        if ops.age_minutes(meta.get("due_at") or "") <= 0:
            raise Refused(f"the approval of {stage} is due {meta.get('due_at') or 'at an unknown time'}; --default applies after it")
        ops.close_approval(decision, f"Approved by default at {ops.now()}: nobody answered by {meta['due_at']}.", "defaulted", "run.py")
        ops.say("approved", did, f"{stage} of #{tid}: approved by default")
        return
    if level == "human" and by != "operator":
        raise Refused(f"the approval of {stage} is the owner's: run.py stage {tid} approve {stage} --by operator "
                      "once the owner has answered, or --default after the due time")
    if by == "operator" and level == "manager":
        ops.say("warn", did, f"--by operator answers the manager approval of {stage} without the triage and split checks")
    declined = by == "manager" and _manager_checks(tid, record, found, decision, options, ops)
    if options.decline_split and not declined:
        ops.say("warn", did, f"--decline-split ignored: no stage after {stage} may be split and is not split yet")
    note = (options.note or "").strip()
    ops.close_approval(decision, f"Approved by {by} at {ops.now()}" + (f": {note}" if note else "."), "held" if holds else "approved", by)
    ops.say("approved", did, f"{stage} of #{tid}: approved by {by}")


def _manager_checks(tid: int, record: dict, found: dict[str, list[dict]], decision: dict, options: ApproveOptions, ops: StageOps) -> bool:
    """Refuse the Manager's answer while the instance has work before it. True when --decline-split declined a split."""
    declined = []
    problems = [f"decision follow-up {row} is not triaged (run.py triage {part['id']} --row {row} --to ...)"
                for part in found[options.stage] for row in untriaged_decisions(ops.results(part["id"]), ops)]
    entries = {e["id"]: e for e in record.get("stages") or []}
    for later in ref_ids(decision.get("blocks")):
        sid = meta_of(ops.read_task(later)).get("stage")
        if not sid or sid not in entries or not may_split(entries[sid], found.get(sid, [])):
            continue
        if options.decline_split:
            declined.append(found[sid][0]["id"])
        else:
            problems.append(f"stage {sid} may be split and is not: run.py stage {tid} split {sid} --part \"<title>\" "
                            f"--meta scope=..., or --decline-split \"<one line>\"")
    if problems:
        raise Refused(f"the approval of {options.stage} cannot be answered yet:\n  " + "\n  ".join(problems))
    for task in declined:
        ops.set_meta(task, split_declined=(options.decline_split or "").strip())
    return bool(declined)


# ------------------------------------------------------------------- a hard rule that matches late

def instance_scope_paths(record: dict, found: dict[str, list[dict]]) -> set[str]:
    """The write paths of an instance now: the SCOPE of its record and the SCOPE of every stage task that is not skipped."""
    paths = set(write_paths(record.get("scope")))
    for tasks in found.values():
        for task in tasks:
            if meta_of(task).get("stage_state") != "skipped":
                paths |= write_paths(meta_of(task).get("scope"))
    return paths


def has_started(task: dict) -> bool:
    return wanted_attempt(task) is not None or task["status"] != "open"


def add_rule_approval(rule: dict, entry: dict, asked: str, found: dict[str, list[dict]], started: dict[str, list[int]], ops: StageOps) -> str | None:
    """A rule raised the approval of a stage that had none (`auto`): create its decision as `add` would, a decision under
    the instance that depends on every part of the stage, pending or, when every part has merged, open. The stages that wait
    for the stage and have not started wait for it too. Returns its state (`created-pending` or `created-open`), or None
    when the stage has no task that counts. A stage after it that has started gets no edge (it cannot wait for what it began
    without); its id goes into `started` (stage id -> task ids) for the report."""
    tasks = sorted((t for t in found.get(entry["id"], []) if meta_of(t).get("stage_state") != "skipped"), key=lambda t: t["id"])
    if not tasks:
        return None
    ids, instance = [t["id"] for t in tasks], tasks[0]["parent"]
    node = ops.create_approval(instance, ops.read_task(instance)["title"], entry["id"], ids, asked,
                               asked == "human" and rule.get("on_timeout") == "hold")
    ops.set_meta(ids[0], approval_id=node)
    entry["approval_id"] = node
    for tid in ids:
        for later in ref_ids(ops.read_task(tid).get("blocks")):
            if later in ids or later == node:
                continue
            if has_started(ops.read_task(later)):
                started.setdefault(entry["id"], []).append(later)
            else:
                ops.make_wait(later, node)
    if all(t["status"] == "done" for t in tasks):
        ops.open_approval(ops.read_task(ids[0]))
    state = meta_of(ops.read_task(node)).get("approval_state")
    ops.say("workflow-rule", node, f"{rule['name']}: created the {asked} approval decision #{node} of stage {entry['id']} ({state})")
    return f"created-{state}"


def raise_approval(rule: dict, entry: dict, asked: str, ops: StageOps) -> str | None:
    """Raise the approval decision that a stage has to the level a rule asks. Returns its state, or None when it is answered. An
    open one that becomes the owner's is told to them. It keeps its deadline and its default, unless the rule holds: then no
    due time answers it."""
    node = ops.read_task(entry["approval_id"])
    meta = meta_of(node)
    state = meta.get("approval_state")
    if node["status"] == "done" or state not in ("pending", "open"):
        return None
    hold = asked == "human" and rule.get("on_timeout") == "hold"
    if state == "pending":
        ops.write_notes(node["id"], approval_notes(entry["id"], asked, hold))
        ops.write_approval(node, approval_level=asked, on_timeout="hold" if hold else meta.get("on_timeout") or "approve",
                           default="hold" if hold else meta.get("default") or "approve")
    elif asked == "human":
        default, due = meta.get("default") or "approve", meta.get("due_at")
        if hold:
            default, due = "hold", None
            ops.write_notes(node["id"], approval_notes(entry["id"], asked, hold))
            ops.write_approval(node, unset=("due_at", "decide_by"), approval_level=asked, decider="operator", on_timeout="hold", default="hold")
        else:
            ops.write_approval(node, approval_level=asked, decider="operator")
        ops.ask_owner(node, f"answer it with run.py stage {node.get('parent')} approve {entry['id']} --by operator "
                            f"(rule {rule['name']} raised it to human)", default, due)
    else:
        ops.write_approval(node, approval_level=asked)
    return state


class Raised(NamedTuple):
    """What a rule that matched late changed, for the record and the report."""
    approvals: list[dict]
    risked: list[str]  # the stages that got the rule's risk
    no_node: list[str]  # the stages with no task to approve
    started: dict[str, list[int]]  # stage id -> the tasks after it that run without its new approval


def raise_for_rule(rule: dict, record: dict, found: dict[str, list[dict]], ops: StageOps) -> Raised:
    """Apply what a rule that matched late asks of the stages the instance has: raise each approval that is not done to the
    rule's level, and set the rule's `risk` on each stage that has not started."""
    raised = Raised([], [], [], {})
    for entry in {e["id"]: e for e in record.get("stages") or []}.values():
        asked = asked_level(rule, entry["id"], entry.get("type"))
        if not asked or LEVEL[asked] <= LEVEL.get(entry.get("approval") or "", 0):
            continue
        if entry.get("approval_id"):
            state = raise_approval(rule, entry, asked, ops)
        elif (state := add_rule_approval(rule, entry, asked, found, raised.started, ops)) is None:
            raised.no_node.append(entry["id"])
        if state is not None:
            raised.approvals.append({"stage": entry["id"], "from": entry.get("approval"), "to": asked, "state": state})
            entry["approval"] = asked
    if risk := rule.get("risk"):
        for sid, tasks in found.items():
            for task in tasks:
                held = meta_of(task).get("risk")
                if not has_started(task) and (held is None or RISK_RANK[risk] > RISK_RANK.get(held, 0)):
                    ops.set_meta(task["id"], risk=risk)
                    if sid not in raised.risked:
                        raised.risked.append(sid)
    return raised


def takes_escalation(tasks: list[dict]) -> bool:
    """True for a stage that `stage escalate` can put another in front of: no part of it is merged, waits for its merge, was
    skipped or abandoned."""
    return bool(tasks) and not any(t["status"] == "done" or meta_of(t).get("merged_at") or task_phase(t) in CLOSED
                                   or meta_of(t).get("stage_state") == "skipped" or meta_of(t).get("abandoned") for t in tasks)


def missing_stage_next(tid: int, kind: str, rule: str, stages: list[dict], found: dict[str, list[dict]]) -> str:
    """The way to the stage that a rule requires and the instance lacks."""
    if not any(has_started(t) for tasks in found.values() for t in tasks):
        return f"no stage has started: run.py stage {tid} rechoose <workflow> --by operator re-expands it with the stage"
    target = next((e["id"] for e in stages if takes_escalation(found.get(e["id"], []))), None)
    if target:
        return f"run.py stage {tid} escalate {kind} --before {target} --rule {rule} --why \"<one line>\""
    return f"every stage is merged; put the missing {kind} stage in the report"


def recheck(tid: int, record: dict, found: dict[str, list[dict]], area: Any, table: list[dict] | None, ops: StageOps) -> list[dict]:
    """Match the hard rules again against the paths and the `area` of a running instance. A rule that matches and is not in the
    record is written to it, with a `workflow-rule` line. A rule whose stage the instance lacks is reported with the way
    out. A rule that asks a higher approval or sets a risk is applied to the approvals that are not done and the stages that
    have not started (`raise_for_rule`). Returns the new applications."""
    known = {a["rule"] for a in record.get("rules") or []}
    stages = list(record.get("stages") or [])
    new = []
    for rule in matching_rules(table, instance_scope_paths(record, found), area):
        if rule["name"] in known:
            continue
        kind = rule.get("require_stage")
        app: dict[str, Any] = {"rule": rule["name"], "at": ops.now(), "action": "matched"}
        asks, hint = "it asks no stage", None
        if kind:
            present = next((e["id"] for e in stages if e["id"] == kind or e.get("type") == kind), None)
            app.update(stage=present or kind, action="recheck-satisfied" if present else "recheck-missing")
            asks = f"stage {app['stage']} {'is there' if present else 'is missing'}"
            if not present:
                hint = missing_stage_next(tid, kind, rule["name"], stages, found)
        raised = raise_for_rule(rule, record, found, ops)
        if raised.approvals:
            app["raised"] = raised.approvals
        if raised.started:
            app["started_without"] = raised.started
        if raised.risked:
            app["risk"] = {"to": rule["risk"], "stages": raised.risked}
        new.append(app)
        record.setdefault("rules", []).append(app)
        ops.say("workflow-rule", tid, f"{rule['name']}: newly matches the SCOPE or area of #{tid}; {asks}{raised_text(rule, raised)}", hint)
    if new:
        ops.set_meta(tid, workflow_record=record)
    return new


def raised_text(rule: dict, raised: Raised) -> str:
    return (("; raised " + ", ".join(f"{r['stage']} {r['from']} -> {r['to']}" for r in raised.approvals) if raised.approvals else "")
            + (f"; risk {rule['risk']} on {', '.join(raised.risked)}" if raised.risked else "")
            + (f"; {', '.join(raised.no_node)} has no approval decision to raise (auto)" if raised.no_node else "")
            + "".join(f"; {numbers(tasks)} already started and run without the new approval of {sid}" for sid, tasks in raised.started.items()))


# ------------------------------------------------------------------- another workflow for an instance

class Outside(NamedTuple):
    """What the stages of an instance wait for outside it."""
    depends: list[int]
    independent: str | None


def merge_scope(scope: str, extra: set[str]) -> str:
    """`scope` with the write paths `extra` added to the part before the first `;` or "do not change" marker."""
    added = sorted(extra - write_paths(scope))
    if not added:
        return scope
    cut = NOT_WRITE.search(scope)
    head, tail = (scope[:cut.start()], scope[cut.start():]) if cut else (scope, "")
    paths = " ".join(p if is_file_path(p) else p + "/" for p in added)
    return (head.rstrip() + " " + paths).strip() + ((" " if not tail.startswith((";", "；")) else "") + tail if tail else "")


def check_not_started(found: dict[str, list[dict]]) -> None:
    for sid, tasks in found.items():
        for task in tasks:
            if has_started(task):
                raise Refused(f"stage {sid} (#{task['id']}) has started; rechoose replaces stages only before the first attempt")


def check_no_outside_waiter(children: Iterable[dict], child_ids: set[int], tid: int) -> None:
    """Refuse when a task outside the instance waits for one of its `children`: rechoose removes them."""
    for child in children:
        for later in ref_ids(child.get("blocks")):
            if later not in child_ids:
                raise Refused(f"#{later} depends on {meta_of(child).get('stage') or 'a stage'} (#{child['id']}) of #{tid}, "
                              f"and rechoose removes it: move the edge to the instance first (tg dep rm {later} {child['id']}; "
                              f"tg dep add {later} {tid})")


def outside_links(stages: Iterable[dict], child_ids: set[int]) -> Outside:
    depends: list[int] = []
    independent = None
    for task in stages:
        depends += [d for d in ref_ids(task.get("depends_on")) if d not in child_ids and d not in depends]
        independent = independent or meta_of(task).get("independent")
    return Outside(depends, independent)


def rechosen_scope(record: dict, found: dict[str, list[dict]], old: Workflow | None) -> str:
    """The SCOPE of the record with the write paths that the removed stages held alone: those of each part, and of each stage
    except one whose type gives it a SCOPE of its own (a design document)."""
    own = {s.id for s in old.stages if s.scope != "instance"} if old else set()
    lost: set[str] = set()
    for sid, tasks in found.items():
        for task in tasks:
            if sid not in own or meta_of(task).get("stage_part"):
                lost |= write_paths(meta_of(task).get("scope"))
    return merge_scope(str(record.get("scope") or ""), lost)


def check_instance_fields(stages: list[Stage], scope: str, verify: str) -> None:
    for stage in stages:
        if stage.scope == "instance" and not scope:
            raise Refused(f"stage {stage.id} writes the instance SCOPE, and the instance has none")
        if stage.verify != "design-doc" and not (verify or stage.verify_cmd):
            raise Refused(f"stage {stage.id} needs a VERIFY, and the instance has none")


def passed_on(meta: dict, *skip: str) -> list[str]:
    """The meta of the instance node that its new stages get, without the keys in `skip`."""
    return [meta_arg(k, v) for k, v in meta.items() if k not in ("workflow", "workflow_record", "risk", "independent", "stage", *skip)]


def rechosen_record(record: dict, wf: Workflow, version: str, plan: Plan, rules: list[dict], applied: list[dict], entries: list[dict],
                    scope: str, by: str, why: str | None, at: str) -> dict:
    """The record after the owner chose `wf`: its stages and plan are new, every rule row stays, and the choice is an override."""
    override = {"from": record.get("workflow"), "to": wf.name, "by": by, "why": (why or "").strip(), "at": at}
    return {**record, "workflow": wf.name, "version": version, "optional": plan.optional, "rule": rules[0]["name"] if rules else None,
            "rules": [*(record.get("rules") or []), *(dict(app, at=at, via="rechoose") for app in applied)], "stages": entries, "scope": scope,
            "overrides": [*(record.get("overrides") or []), override]}


def rechosen_line(old: str | None, new: str, by: str, entries: list[dict], applied: list[dict]) -> tuple[str, str | None]:
    """(detail, next) of the `workflow-rechosen` line."""
    return (f"{old} -> {new} by {by}; stages {listed_stages(entries)}" + choice_text({"answers": None}, applied),
            f"run.py launch {entries[0]['task']}" if entries else None)


def rechoose_rolled_back(name: str, tid: int, removed: list[int], failed: list[str]) -> tuple[str, str | None]:
    """(detail, next) of the line after the new stages could not all be made."""
    return (f"rechoose to {name} failed; the old stages of #{tid} are untouched; removed the new " + (numbers(removed) or "nothing")
            + (f"; could not remove {', '.join(failed)}" if failed else ""), "remove them by hand: tg rm <id>" if failed else None)


def rechoose_stuck(name: str, entries: list[dict], stuck: list[str]) -> tuple[str, str]:
    """(detail, next) of the line after some old stages could not be removed."""
    return (f"rechoose to {name} made the new stages {numbers(e['task'] for e in entries)}, and could not remove the old ones: "
            f"{', '.join(stuck)}; the record still names the old stages",
            "remove the old stages by hand (tg rm <id>), or the new ones, then run rechoose again")


# ------------------------------------------------------------------- the parts of a stage

KEEP_ON_PART = ("stage", "role", "verify_kind", "verify", "estimate", "risk", "area", "workflow_notes")


class Part(NamedTuple):
    """A part after the first: the task to add."""
    notes: str
    depends: list[int]
    independent: str | None
    meta: list[str]


def split_entry(record: dict, stage: str, part: str | None, scope: str) -> dict:
    """The record entry of a stage that may be split into the part asked for."""
    entry: dict = next((e for e in record.get("stages") or [] if e["id"] == stage), {})
    if not entry.get("split"):
        raise Refused(f"stage {stage} cannot be split: its workflow does not set `split: true` on it")
    if not part or not part.strip():
        raise Refused('split needs --part "<title>" and --meta scope=<the files of the part>')
    if not scope:
        raise Refused("a part needs its own files: add --meta scope=\"<paths it may write; paths it may not>\"")
    return entry


def check_split(stage: str, first: dict, tasks: list[dict], scope: str, depends: list[int]) -> None:
    """Refuse a split after the first attempt, and a part that writes what another part writes and does not wait for it."""
    if has_started(first):
        raise Refused(f"stage {stage} has started (#{first['id']}); a stage is split before its first attempt")
    mine = write_paths(scope)
    for sibling in split_parts(tasks):
        if sibling["id"] in depends:
            continue
        strong, _ = scope_overlaps(mine, write_paths(meta_of(sibling).get("scope")))
        if strong:
            raise Refused(f"part {meta_of(sibling)['stage_part']} (#{sibling['id']}) writes {', '.join(strong[:3])} too; name it with "
                          f"--depends {sibling['id']} so that the two parts do not run side by side")


def split_parts(tasks: list[dict]) -> list[dict]:
    return [t for t in tasks if meta_of(t).get("stage_part")]


def part_title(title: str, stage: str, part: str) -> str:
    return f"{title} — {stage}: {part.strip()}"


def next_part(tid: int, stage: str, first: dict, number: int, part: str, scope: str, depends: list[int]) -> Part:
    """Part `number` of a stage: it waits for what the first part waits for and for `depends`, and keeps the first part's role
    and checks."""
    meta, upstream = meta_of(first), ref_ids(first.get("depends_on"))
    waits = upstream + [d for d in depends if d not in upstream]
    return Part((first.get("notes") or "") + f"\nPart {number} of stage {stage}: {part.strip()}.", waits,
                None if waits else meta.get("independent") or root_reason(tid),
                [*(meta_arg(k, meta[k]) for k in KEEP_ON_PART if k in meta), meta_arg("scope", scope), meta_arg("stage_part", number),
                 meta_arg("stage_origin", "split")])


def later_stages(followers: Iterable[dict], stage: str) -> Iterator[int]:
    """The ids of the followers of a part that belong to another stage (a part may wait for a part)."""
    return (t["id"] for t in followers if meta_of(t).get("stage") != stage)


def split_line(tid: int, stage: str, number: int, task: int, part: str) -> tuple[str, str | None]:
    """(detail, next) of the `split` line."""
    return (f"{stage} of #{tid}: part {number} is #{task}: {part.strip()}",
            f'run.py stage {tid} split {stage} --part "<title>" --meta scope=...' if number == 1 else None)


# ------------------------------------------------------------------- an abandoned stage

def orphan_note(task: dict, cancelling: Iterable[int], ops: StageOps) -> tuple[str, str] | None:
    """(detail, next) for an abandoned stage task of an instance that is not done, or None. The instance cannot finish while
    a stage is abandoned, whether or not another task waits for it; the dependents that wait are named too. The next step is
    `stage replace` (a new task for the stage, once per `max_replacements`) or `stage cancel` (end the instance). An instance in
    `cancelling` gets none: `stage cancel` is abandoning its stages."""
    meta, tid = meta_of(task), task.get("parent")
    if not (meta.get("abandoned") and meta.get("stage") and tid is not None) or tid in cancelling:
        return None
    instance = ops.read_task(tid)
    if instance["status"] == "done" or (meta_of(instance).get("workflow_record") or {}).get("ended"):
        return None
    waiting = []
    for later in ref_ids(ops.read_task(task["id"]).get("blocks")):
        node = ops.read_task(later)
        if node["status"] not in FINISHED:
            waiting.append(f"#{node['id']} ({meta_of(node).get('stage') or 'approval of ' + str(meta_of(node).get('approval_stage'))})")
    return (f"stage {meta['stage']} of #{tid} (#{task['id']}) was abandoned; instance #{tid} cannot finish"
            + (f", and {', '.join(waiting)} wait for it and never start" if waiting else ""),
            f"run.py stage {tid} replace {meta['stage']} (a new task for the stage, with its dependents), or "
            f"run.py stage {tid} cancel --why \"<one line>\" (end the instance: skip what has not started, abandon what runs)")
