"""The rules for changes to a workflow instance in flight: when a stage is escalated, downgraded, replaced, cancelled or expanded, and
what each does to the parts, the edges, the approvals and the record. A rule reaches Taskgraph, the workflow files and the
sessions only through its `ops` argument.

The TLA+ model checked the order of the acts (model/NOTES.md, "The workflow model"): an escalation checks every part before it
changes anything, and gives every part its new edges before it stops an attempt; a downgrade moves the edges of a stage to its
dependents before it marks the stage skipped; a cancel ends the stages that still run in parallel branches too."""
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, NamedTuple, Protocol

from brief_reports import write_paths
from briefs import parse_notes
from lifecycle import FINISHED, Refused, meta_arg, task_phase, wanted_attempt

NO_STAGE_ARG = ("recheck", "cancel", "expand")  # the actions whose command line has no stage, type or workflow name
ADJUSTMENTS = ("escalate", "downgrade")
FROM_ROW = re.compile(r"\d+(?:#\d+)?")
RULE_STAGE_ACTIONS = ("satisfied", "forced-with", "moved", "recheck-satisfied")
CANCELLED = "cancelled"  # the reason `stage cancel` abandons with; a command line does not take it, so no hint offers it
KEEP_ON_REPLACE = ("stage", "stage_part", "stage_origin", "role", "verify_kind", "scope", "verify", "estimate", "risk", "area", "workflow_notes",
                   "split_declined", "independent")
OF_THE_INSTANCE = ("workflow", "workflow_record", "risk", "independent", "stage")  # its meta that a new stage does not inherit


@dataclass(frozen=True)
class AdjustContext:
    max_adjustments: int
    max_replacements: int
    rules: tuple[dict, ...]  # the [[workflow_rule]] tables
    risk_rank: dict[str, int]
    ref_ids: Callable[[Any], list[int]]  # the ids of `depends_on` or `blocks` entries


class Instance(NamedTuple):
    id: int
    node: dict
    record: dict  # its `workflow_record`
    found: dict[str, list[dict]]  # the tasks of each stage id


class StageOptions(NamedTuple):
    """The options of `run.py stage`."""
    stage: str | None = None
    before: str | None = None
    why: str | None = None
    rule: str | None = None
    from_row: str | None = None
    workflow: str | None = None
    with_: list[str] = []
    skip: list[str] = []
    meta: dict[str, Any] = {}


@dataclass(frozen=True)
class Making:
    """What a new stage takes besides its own fields. `depends` holds for a stage with no upstream in `plan`; `upstream` names the
    dependencies outright."""
    workflow: Any
    plan: Any
    depends: list[int]
    risk: str | None
    rules: list[dict]
    scope: str
    verify: str
    passed: list[str]  # `key=<json>` meta of the instance
    why: str
    acceptance: list[str]
    upstream: list[int] | None = None
    origin: str | None = None
    extra: str = ""


class StageOps(Protocol):
    """What the rules ask about the instance and its tasks, and do to them."""
    def read_task(self, tid: int) -> dict: ...
    def rows(self, tid: int) -> list[dict]: ...
    def now(self) -> str: ...
    def catalog(self) -> Any: ...
    def library_stage(self, catalog: Any, kind: str | None, sid: str) -> Any: ...
    def unlisted_workflow(self, name: str) -> Any: ...
    def parse_plan(self, body: str) -> dict: ...
    def adhoc_workflow(self, catalog: Any, listed: Any) -> Any: ...
    def build_plan(self, workflow: Any) -> Any: ...
    def rule_kind(self, workflow: Any, kind: str) -> Any: ...
    def plan_with_rules(self, catalog: Any, workflow: Any, rules: list[dict], with_: list[str], skip: list[str]) -> tuple[Any, Any, list[dict]]: ...
    def matching_rules(self, paths: set[str], area: Any) -> list[dict]: ...
    def choice_text(self, applied: list[dict]) -> str: ...
    def check_escalation(self, part: dict) -> dict | None: ...
    def stop_attempt(self, part: dict, check: dict) -> None: ...
    def abandon(self, tid: int, mode: str, why: str) -> None: ...
    def mark_cancelling(self) -> None: ...
    def children(self) -> list[int]: ...
    def create_stage(self, stage: Any, making: Making, created: dict[str, int], decisions: dict[str, int], entries: list[dict]) -> int: ...
    def create_replacement(self, old: dict, depends: list[int], independent: str | None, meta: list[str]) -> int: ...
    def remove_task(self, tid: int) -> None: ...
    def add_dependency(self, tid: int, on: int) -> None: ...
    def remove_dependency(self, tid: int, on: int) -> None: ...
    def edit_task(self, tid: int, **meta: Any) -> None: ...
    def finish_task(self, tid: int) -> None: ...
    def take_out(self, tid: int, replaced_by: int) -> None: ...
    def close_approval(self, decision: dict, text: str, state: str) -> None: ...
    def drop_decision_notices(self, decisions: list[int]) -> None: ...
    def queue_notice(self, event: str, line: str, do: str) -> None: ...
    def event_count(self) -> int: ...
    def drop_events(self, since: int) -> None: ...
    def say(self, event: str, detail: str, next: str | None = None) -> None: ...


def hashes(ids):
    return ", ".join(f"#{i}" for i in ids)


def adjustment_rows(record):
    return [a for a in record.get("adjustments") or [] if a.get("kind") in ADJUSTMENTS]


# ------------------------------------------------- what refuses an action

def refuse_without_stage(action, stage):
    if action not in NO_STAGE_ARG and not stage:
        what = {"rechoose": "a workflow name", "escalate": "a stage type (spec) and --before <stage>"}.get(action, "a stage id")
        raise Refused(f"stage {action} needs {what}")


def refuse_changed_tasks(instance, locked, now):
    """A task that came or went while the locks were taken: the checks would read a set that is not locked."""
    if now != locked:
        raise Refused(f"the tasks of #{instance} changed while the locks were taken ({hashes(sorted(set(now) ^ set(locked)))}); run it again")


def refuse_ended(inst):
    ended = inst.record.get("ended")
    if ended:
        raise Refused(f"instance #{inst.id} ended ({ended.get('kind')} at {ended.get('at')}: {ended.get('why')}); nothing changes in it now")


def refuse_unknown_stage(inst, sid):
    if sid not in inst.found:
        raise Refused(f"#{inst.id} has no stage {sid}; its stages are {', '.join(inst.found) or 'none'}")


def refuse_broken_catalog(catalog):
    if catalog.problems:
        raise Refused("fix the workflow files first (`run.py workflows --check`):\n  " + "\n  ".join(catalog.problems))


def refuse_past_limit(inst, limit, what):
    used = adjustment_rows(inst.record)
    if len(used) >= limit:
        raise Refused(f"instance #{inst.id} has used its {limit} adjustment{'s' * (limit != 1)} "
                      f"({', '.join(a['kind'] + ' ' + str(a.get('stage')) for a in used) or 'none'}), so {what} is refused; put the need "
                      "in the report: the Manager never asks the owner about it")


def check_from_row(inst, from_row, ops: StageOps):
    """--from-row is `<result id>` or `<result id>#<line>`: a row of one of the instance's stage tasks."""
    row = (from_row or "").strip()
    if not row:
        return None
    if not FROM_ROW.fullmatch(row):
        raise Refused(f"--from-row takes <result id> or <result id>#<line>, for example 812 or 812#2, not {row!r}")
    wanted = int(row.partition("#")[0])
    if not any(r["id"] == wanted for tasks in inst.found.values() for t in tasks for r in ops.rows(t["id"])):
        raise Refused(f"--from-row {row}: no stage task of #{inst.id} has result #{wanted}")
    return row


def trigger_of(inst, ops: StageOps, row, rule=None):
    """The retro category of what made an adjustment: `rule` (a hard rule that matched late), `verifier` or `worker` (the kind of
    the --from-row result), else `manager` (the Manager's own reading)."""
    if rule:
        return "rule"
    if not row:
        return "manager"
    wanted = int(row.partition("#")[0])
    for tasks in inst.found.values():
        for t in tasks:
            for r in ops.rows(t["id"]):
                if r["id"] == wanted:
                    return "verifier" if r["kind"] == "verify" else "worker"
    return "manager"


# ------------------------------------------------- what the actions share

def highest_risk(rules, rank):
    return max((r["risk"] for r in rules if r.get("risk")), key=lambda v: rank[v], default=None)


def passed_meta(node, leave_out=OF_THE_INSTANCE):
    return [meta_arg(k, v) for k, v in (node.get("meta") or {}).items() if k not in leave_out]


def remove_tasks(ids, ops: StageOps):
    """Remove tasks that a failed command created; returns the ones that could not be removed."""
    failed = []
    for tid in sorted(ids, reverse=True):
        try:
            ops.remove_task(tid)
        except Refused as exc:
            failed.append(f"#{tid} ({exc})")
    return failed


def say_rolled_back(what, failed, ops: StageOps):
    ops.say("workflow-rollback", what + (f"; could not remove {', '.join(failed)}" if failed else ""),
            "remove them by hand: tg rm <id>" if failed else None)


def contract_edges(owners, approval, instance, ctx: AdjustContext, ops: StageOps):
    """Move the upstream edges of a stage (its tasks `owners` and their approval decision) to the stages that wait for it, as `add`
    does for a stage it leaves out: each dependent gets every upstream task and approval, loses the stage and its approval.
    A dependent left with nothing to wait for says why it has no dependency. Returns (dependents, upstream)."""
    inside = set(owners) | ({approval} if approval else set())
    shown = {t: ops.read_task(t) for t in owners}
    upstream: list[int] = []
    for tid in owners:
        upstream += [d for d in ctx.ref_ids(shown[tid].get("depends_on")) if d not in inside and d not in upstream]
    waiting: list[int] = []
    for tid in [*owners, *([approval] if approval else [])]:
        waiting += [b for b in ctx.ref_ids(ops.read_task(tid).get("blocks")) if b not in inside and b not in waiting]
    for d in waiting:
        have = set(ctx.ref_ids(ops.read_task(d).get("depends_on")))
        for u in upstream:
            if u not in have:
                ops.add_dependency(d, u)
        for gone in inside & have:
            ops.remove_dependency(d, gone)
        if not upstream and not ctx.ref_ids(ops.read_task(d).get("depends_on")):
            ops.edit_task(d, independent=f"root stage of workflow instance #{instance}")
    return waiting, upstream


def skip_task(tid, why, ops: StageOps):
    """End a task that never started: stage_state=skipped, then `tg done`. run.py treats a done task with no attempt and
    stage_state=skipped as terminal and never derives a merge for it."""
    ops.edit_task(tid, stage_state="skipped", skipped_why=why)
    ops.finish_task(tid)


# ------------------------------------------------- escalate

def escalated_id(kind, taken):
    """The stage id of an escalated stage: its type, or the first free `<type>-esc`, `<type>-esc2`, ..."""
    new_id, n = kind, 1
    while new_id in taken:
        n += 1
        new_id = f"{kind}-esc" if n == 2 else f"{kind}-esc{n - 1}"
    return new_id


def refuse_escalation(inst, asked: StageOptions, why, ctx: AdjustContext, ops: StageOps):
    """The gates on the command line and the record; returns the workflow catalog."""
    kind, target = asked.stage, asked.before
    if not target:
        raise Refused("escalate needs --before <stage>: the stage that waits for the new one")
    if not why:
        raise Refused('escalate needs --why "<one line: the design that is missing>"')
    refuse_unknown_stage(inst, target)
    catalog = ops.catalog()
    refuse_broken_catalog(catalog)
    if kind not in catalog.library.types:
        raise Refused(f"no stage type {kind!r} in the stage library; the types are {', '.join(sorted(catalog.library.types))}")
    names = [r["name"] for r in ctx.rules]
    if asked.rule and asked.rule not in names:
        raise Refused(f"--rule {asked.rule}: no [[workflow_rule]] of that name; the rules are {', '.join(names) or 'none'}")
    refuse_past_limit(inst, ctx.max_adjustments, f"an escalation to {kind}")
    if any(a.get("kind") == "escalate" and a.get("type") == kind for a in inst.record.get("adjustments") or []):
        raise Refused(f"instance #{inst.id} escalated a {kind} stage already; a stage type is escalated once per instance: put the "
                      "need in the report")
    return catalog


def escalate(inst, asked: StageOptions, ctx: AdjustContext, ops: StageOps):
    """`stage <inst> escalate <type> --before <stage> --why "..."`: put a new stage (normally spec) in front of a stage that is not
    done. Refused past `max_adjustments`, for a second escalation of the same type, and in front of a stage with a busy,
    merged, abandoned or skipped part. Every part of the target gets the new stage and its approval as dependencies; the
    attempt of a part that has reported is stopped (ending_rules.stop_for_escalation), and the next launch of it uses no attempt."""
    refuse_ended(inst)
    node, record = inst.node, inst.record
    kind, target, why = asked.stage, asked.before, (asked.why or "").strip()
    catalog = refuse_escalation(inst, asked, why, ctx, ops)
    row = check_from_row(inst, asked.from_row, ops)
    parts = [ops.read_task(t["id"]) for t in inst.found[target]]
    checks = [(part, ops.check_escalation(part)) for part in parts]  # every refusal comes before any change
    new_id = escalated_id(kind, {e["id"] for e in record.get("stages") or []})
    stage = ops.library_stage(catalog, kind, new_id)
    scope, verify = str(record.get("scope") or ""), str(record.get("verify") or "")
    if stage.scope == "instance" and not scope:
        raise Refused(f"stage {stage.id} writes the instance SCOPE, and the instance has none")
    part_ids = {p["id"] for p in parts}
    upstream: list[int] = []
    for part in parts:
        upstream += [d for d in ctx.ref_ids(part.get("depends_on")) if d not in part_ids and d not in upstream]
    goal, acceptance = parse_notes(node.get("notes"))
    known = {a["rule"] for a in record.get("rules") or []}
    rules = [r for r in ctx.rules if r["name"] in known]
    workflow = catalog.workflows.get(record.get("workflow")) or ops.unlisted_workflow(str(record.get("workflow") or "adhoc"))
    making = Making(workflow, None, [], highest_risk(rules, ctx.risk_rank), rules, scope, verify, passed_meta(node), goal, acceptance,
                    upstream=upstream, origin="escalate", extra=f"Added by an escalation before stage {target}: {why}")
    entries: list[dict] = []
    mark = ops.event_count()
    before = set(ops.children())
    try:
        new_task = ops.create_stage(stage, making, {}, {}, entries)
        entry = entries[0]
        for part in parts:
            ops.add_dependency(part["id"], new_task)
            if entry["approval_id"]:
                ops.add_dependency(part["id"], entry["approval_id"])
    except BaseException:
        ops.drop_events(mark)
        failed = remove_tasks([c for c in ops.children() if c not in before], ops)
        say_rolled_back(f"the escalation to {kind} failed; the stages of #{inst.id} are as they were", failed, ops)
        raise
    place_escalated(record, entry, target)
    record.setdefault("adjustments", []).append({"kind": "escalate", "type": kind, "stage": new_id, "before": target, "why": why,
                                                 "row": row, "rule": asked.rule, "at": ops.now(), "by": "manager",
                                                 "trigger": trigger_of(inst, ops, row, asked.rule)})
    ops.edit_task(inst.id, workflow_record=record)
    stopped = []
    for part, check in checks:
        if check and check["row"]:
            ops.stop_attempt(part, check)
            stopped.append(part["id"])
    ops.say("escalated",
            f"stage {new_id} (#{new_task}) goes before {target} ({hashes(sorted(part_ids))}): {why}; {target} waits for "
            f"it and for its approval" + (f" ({entry['approval']})" if entry["approval_id"] else "")
            + (f"; stopped the attempt of {hashes(stopped)}: the next launch of it uses no attempt" if stopped else "")
            + f"; adjustments used {len(adjustment_rows(record))} of {ctx.max_adjustments}",
            f"run.py launch {new_task}")


def place_escalated(record, entry, target):
    """Put the entry of the new stage before the one of the target, which now comes after it."""
    stages = record.setdefault("stages", [])
    found = next((e for e in stages if e["id"] == target), None)
    entry.update(after=list(found.get("after") or []) if found else [], escalated=True, before=target)
    stages.insert(stages.index(found) if found else len(stages), entry)
    if found:
        found["after"] = [*(found.get("after") or []), entry["id"]]


# ------------------------------------------------- downgrade

def refuse_downgrade(inst, sid, parts):
    """Only an optional stage that --with made and that has not started is left out."""
    record = inst.record
    origin = {(p.get("meta") or {}).get("stage_origin") for p in parts}
    if "escalate" in origin:
        raise Refused(f"stage {sid} was added by an escalation; it is not downgraded")
    rule = next((a["rule"] for a in record.get("rules") or [] if a.get("stage") == sid and a.get("action") in RULE_STAGE_ACTIONS), None)
    if rule:
        raise Refused(f"rule {rule} requires stage {sid}; a stage that a rule requires is not downgraded")
    if origin != {"with"}:
        raise Refused(f"stage {sid} is required by workflow {record.get('workflow')}; only an optional stage (one made with --with) is downgraded")
    for part in parts:
        if wanted_attempt(part) is not None or part["status"] != "open":
            raise Refused(f"stage {sid} (#{part['id']}) has started; a stage is downgraded only before its first attempt")


def downgrade(inst, asked: StageOptions, ctx: AdjustContext, ops: StageOps):
    """`stage <inst> downgrade <stage> --why "..."`: leave out an optional stage that has not started. Only a stage made by `--with`
    (never a required one, one a rule requires, or one an escalation added); it counts in `max_adjustments`. The edges of the
    stage, tasks and approval decisions, move to its dependents first (contract_edges); only then is it marked skipped and its
    approval closed. Marking it done alone would let a dependent start before the stage's upstream was merged and approved."""
    refuse_ended(inst)
    record, sid, why = inst.record, asked.stage, (asked.why or "").strip()
    if not why:
        raise Refused('downgrade needs --why "<one line: why the stage is not needed>"')
    refuse_unknown_stage(inst, sid)
    parts = [ops.read_task(t["id"]) for t in inst.found[sid]]
    refuse_downgrade(inst, sid, parts)
    refuse_past_limit(inst, ctx.max_adjustments, f"a downgrade of {sid}")
    row = check_from_row(inst, asked.from_row, ops)
    owners = [p["id"] for p in parts]
    approval = next((p["meta"]["approval_id"] for p in parts if (p.get("meta") or {}).get("approval_id")), None)
    waiting, upstream = contract_edges(owners, approval, inst.id, ctx, ops)
    if approval:
        decision = ops.read_task(approval)
        if decision["status"] != "done":
            ops.close_approval(decision, f"Skipped with stage {sid}: it was downgraded ({why}).", "skipped")
    for tid in owners:
        for up in ctx.ref_ids(ops.read_task(tid).get("depends_on")):
            ops.remove_dependency(tid, up)  # tg done would warn about an upstream that is not done
        skip_task(tid, why, ops)
    leave_out(record, sid)
    record.setdefault("optional", {})[sid] = "downgraded"
    record.setdefault("adjustments", []).append({"kind": "downgrade", "stage": sid, "why": why, "row": row, "at": ops.now(), "by": "manager",
                                                 "trigger": trigger_of(inst, ops, row)})
    ops.edit_task(inst.id, workflow_record=record)
    ops.say("downgraded",
            f"stage {sid} ({hashes(owners)}) is skipped: {why}; "
            + (f"{hashes(waiting)} now wait for {hashes(upstream) or 'nothing'}" if waiting else "nothing waited for it")
            + f"; adjustments used {len(adjustment_rows(record))} of {ctx.max_adjustments}")


def leave_out(record, sid):
    """Mark the stage skipped in the record; the stages after it come after its upstream."""
    stages = record.get("stages") or []
    entry = next((e for e in stages if e["id"] == sid), {})
    entry["skipped"] = True
    for other in stages:
        if sid in (other.get("after") or []):
            other["after"] = [a for a in other["after"] if a != sid] + [a for a in entry.get("after") or [] if a not in other["after"]]


# ------------------------------------------------- replace

def replace(inst, asked: StageOptions, ctx: AdjustContext, ops: StageOps):
    """`stage <inst> replace <stage>`: a new task takes the place of an abandoned stage task (the hint of `stage-orphaned`): the same
    stage, dependencies and approval decision, and the tasks that waited for the old one wait for it. The old task leaves the
    instance. At most `max_replacements` times per stage."""
    refuse_ended(inst)
    record, sid, limit = inst.record, asked.stage, ctx.max_replacements
    refuse_unknown_stage(inst, sid)
    old = next((t for t in (ops.read_task(x["id"]) for x in inst.found[sid]) if (t.get("meta") or {}).get("abandoned")), None)
    if old is None:
        raise Refused(f"stage {sid} of #{inst.id} has no abandoned task: replace is for the hint of `stage-orphaned`, which an abandon or record prints")
    entry = next((e for e in record.get("stages") or [] if e["id"] == sid), None)
    if entry is None:
        raise Refused(f"the record of #{inst.id} has no stage {sid}")
    if (entry.get("replaced") or 0) >= limit:
        raise Refused(f"stage {sid} was replaced {entry.get('replaced')} time{'s' * (entry.get('replaced') != 1)} already (max_replacements = {limit}): "
                      f"run.py stage {inst.id} cancel --why \"<one line>\", or put the need in the report")
    meta = old.get("meta") or {}
    upstream, approval = ctx.ref_ids(old.get("depends_on")), meta.get("approval_id")
    kept = [meta_arg(k, meta[k]) for k in KEEP_ON_REPLACE if k in meta and k != "independent"] + [meta_arg("replaced_from", old["id"])]
    mark = ops.event_count()
    new = None
    try:
        new = ops.create_replacement(
            old, upstream, None if upstream else (meta.get("independent") or f"root stage of workflow instance #{inst.id}"), kept)
        for later in ctx.ref_ids(old.get("blocks")):
            ops.remove_dependency(later, old["id"])
            ops.add_dependency(later, new)
        if approval:
            ops.edit_task(approval, approval_for=new)
            ops.edit_task(new, approval_id=approval)
    except BaseException:
        ops.drop_events(mark)
        if new is not None:
            remove_tasks([new], ops)
        raise
    ops.take_out(old["id"], new)
    if entry.get("task") == old["id"]:
        entry["task"] = new
    if entry.get("parts"):
        entry["parts"] = [new if p == old["id"] else p for p in entry["parts"]]
    entry["replaced"] = (entry.get("replaced") or 0) + 1
    entry.setdefault("replaced_tasks", []).append(old["id"])
    record.setdefault("adjustments", []).append({"kind": "replace", "stage": sid, "task": old["id"], "new": new, "why": meta.get("abandoned_why"),
                                                 "row": None, "at": ops.now(), "by": "manager", "trigger": "orphan"})
    ops.edit_task(inst.id, workflow_record=record)
    ops.say("stage-replaced",
            f"stage {sid}: #{new} replaces the abandoned #{old['id']}; it has the same dependencies"
            + (f" and the approval decision #{approval}" if approval else "") + f"; replacement {entry['replaced']} of {limit}",
            f"run.py launch {new}")


# ------------------------------------------------- cancel

def cancel_fate(task):
    """What `cancel` does with a stage task: "keep" what has ended, "abandon" what runs, "skip" what has not started."""
    meta = task.get("meta") or {}
    if task["status"] in FINISHED or meta.get("abandoned") or meta.get("merged_at") or task_phase(task) == "merged":
        return "keep"
    return "abandon" if task["status"] == "in_progress" else "skip"


def cancel(inst, asked: StageOptions, ctx: AdjustContext, ops: StageOps):
    """`stage <inst> cancel --why "..."`: end the instance after an orphan. Every stage that has not started is skipped, every stage
    that still runs, in a parallel branch too, is abandoned (its sessions stop), every approval decision ends, and the instance
    is marked ended. The instance is not marked done: a task that waits for it never starts, as after an abandon."""
    refuse_ended(inst)
    record, why = inst.record, (asked.why or "").strip()
    if not why:
        raise Refused('cancel needs --why "<one line>"')
    tasks = [ops.read_task(t["id"]) for ts in inst.found.values() for t in ts]
    if not any((t.get("meta") or {}).get("abandoned") for t in tasks):
        raise Refused(f"no stage of #{inst.id} is abandoned: cancel is for the hint of `stage-orphaned`, which an abandon or record prints")
    fates: dict[str, list[int]] = {"keep": [], "abandon": [], "skip": []}
    because = f"instance #{inst.id} was cancelled: {why}"
    ops.mark_cancelling()
    for t in sorted(tasks, key=lambda x: x["id"]):
        fate = cancel_fate(t)
        if fate == "abandon":
            ops.abandon(t["id"], CANCELLED, because)
        elif fate == "skip":
            skip_task(t["id"], because, ops)
        fates[fate].append(t["id"])
    approvals = []
    for entry in record.get("stages") or []:
        if entry.get("approval_id"):
            decision = ops.read_task(entry["approval_id"])
            if decision["status"] != "done":
                ops.close_approval(decision, f"Cancelled with instance #{inst.id}: {why}.", "cancelled")
                approvals.append(decision["id"])
    waiting = [b for b in ctx.ref_ids(ops.read_task(inst.id).get("blocks")) if ops.read_task(b)["status"] not in FINISHED]
    now = ops.now()
    record["ended"] = {"kind": "cancelled", "why": why, "at": now, "abandoned": fates["abandon"], "skipped": fates["skip"], "approvals": approvals}
    record.setdefault("adjustments", []).append({"kind": "cancel", "stage": None, "why": why, "row": None, "at": now,
                                                 "by": "manager", "trigger": "orphan"})
    ops.edit_task(inst.id, workflow_record=record, abandoned=CANCELLED, abandoned_why=why)
    ops.drop_decision_notices(approvals)
    ops.queue_notice("workflow-cancelled", f"Workflow instance #{inst.id} {inst.node['title']} was cancelled: {why}"
                     + (f"; {hashes(waiting)} wait for it and never start" if waiting else ""),
                     "nothing is waiting for it" if not waiting else f"decide for {hashes(waiting)}: create the work again, or drop them")
    ops.say("workflow-cancelled",
            f"{why}: abandoned {hashes(fates['abandon']) or 'none'} (still running or waiting for their merge), "
            f"skipped {hashes(fates['skip']) or 'none'} (not started), closed the approvals {hashes(approvals) or 'none'}; "
            f"already merged, skipped or abandoned: {hashes(fates['keep']) or 'none'}"
            + (f"; {hashes(waiting)} wait for the instance and never start" if waiting else ""),
            "put it in the report" + (f"; decide for {hashes(waiting)}: create the work again, or drop them" if waiting else ""))


# ------------------------------------------------- expand

class PlanSource(NamedTuple):
    """What decided the rest of the instance: a workflow name or listed stages."""
    row: str | None  # the --from-row that holds the plan
    why: str
    named: str | None
    listed: Any


def deciding_stage(inst, catalog):
    """(the workflow that decides its stages, the record's entry of the stage that does); refused where there is none."""
    record = inst.record
    base = catalog.workflows.get(record.get("workflow"))
    deciding = next((s for s in base.stages if s.decides), None) if base else None
    decider = next((e for e in record.get("stages") or [] if deciding and e["id"] == deciding.id), None)
    if record.get("expanded"):
        raise Refused(f"instance #{inst.id} was expanded already ({record['expanded'].get('workflow')} at {record['expanded'].get('at')})")
    if decider is None or decider["id"] not in inst.found:
        raise Refused(f"#{inst.id} is not an instance of a workflow that decides its stages (figure-it-out); expand is for it")
    return base, decider


def plan_source(inst, decider, asked: StageOptions, ops: StageOps):
    """Read --workflow, or the `workflow-plan` block of the report that --from-row names."""
    sid = decider["id"]
    if any(t["status"] != "done" for t in inst.found[sid]):
        raise Refused(f"stage {sid} is not merged yet; expand reads its report: run it at the approval of {sid}")
    if bool(asked.workflow) == bool(asked.from_row):
        raise Refused("expand needs one of --from-row <result id> (the investigate report with the workflow-plan block) or --workflow <name>")
    if not asked.from_row:
        return PlanSource(None, "", asked.workflow, None)
    row = check_from_row(inst, asked.from_row, ops)
    wanted = int(row.partition("#")[0])
    result = next((r for t in inst.found[sid] for r in ops.rows(t["id"]) if r["id"] == wanted and r["kind"] == "task"), None)
    if result is None:
        raise Refused(f"--from-row {wanted} is not a report of stage {sid}")
    try:
        plan = ops.parse_plan(result.get("body") or "")
    except ValueError as exc:
        raise Refused(str(exc))
    return PlanSource(row, plan.get("why") or "", plan.get("workflow"), plan.get("stages"))


def planned_workflow(source: PlanSource, catalog, ops: StageOps):
    if source.named is None:
        workflow = ops.adhoc_workflow(catalog, source.listed)
        if workflow.errors:
            raise Refused("the plan is not a workflow:\n  " + "\n  ".join(workflow.errors))
        return workflow
    workflow = catalog.workflows.get(source.named)
    if workflow is None or workflow.errors:
        usable = sorted(n for n, w in catalog.workflows.items() if not w.errors)
        raise Refused(f"no workflow named {source.named!r}; available workflows: {', '.join(usable) or 'none'}")
    if any(s.decides for s in workflow.stages):
        raise Refused(f"workflow {source.named} decides its own stages; a plan names the workflow that does the work")
    return workflow


def rules_on_adhoc(workflow, rules, ops: StageOps):
    """What each hard rule does to an ad-hoc plan: the plan must already have the stage that a rule requires."""
    applied = []
    for r in rules:
        kind = r.get("require_stage")
        stage = ops.rule_kind(workflow, kind) if kind else None
        if kind and stage is None:
            raise Refused(f"rule {r['name']} requires a {kind} stage and the plan has none: add {{id: {kind}}} to it, or name a workflow "
                          "that has it with --workflow")
        applied.append({"rule": r["name"], "action": "satisfied", "stage": stage.id} if stage else {"rule": r["name"], "action": "matched"})
    return applied


def refuse_expanded_plan(plan, taken, scope, verify):
    clash = [s.id for s in plan.stages if s.id in taken]
    if clash:
        raise Refused(f"the plan has a stage named {clash[0]}, which the instance has already")
    for stage in plan.stages:
        if stage.scope == "instance" and not scope:
            raise Refused(f'stage {stage.id} writes the instance SCOPE: add --meta scope="<paths it may write; paths it may not>"')
        if stage.verify != "design-doc" and not (verify or stage.verify_cmd):
            raise Refused(f'stage {stage.id} needs a VERIFY: add --meta verify="<exact commands or checks>"')


def expand(inst, asked: StageOptions, ctx: AdjustContext, ops: StageOps):
    """`stage <inst> expand --from-row <result> | --workflow <name>`: the investigate stage of a `figure-it-out` instance decided the
    rest. The `workflow-plan` block of its report names a workflow, or lists stages (an ad-hoc plan). The hard rules are applied
    now (the `deferred-to-expand` rows of the record); every new root stage depends on the investigate stage and its approval."""
    refuse_ended(inst)
    node, record = inst.node, inst.record
    catalog = ops.catalog()
    refuse_broken_catalog(catalog)
    base, decider = deciding_stage(inst, catalog)
    source = plan_source(inst, decider, asked, ops)
    workflow = planned_workflow(source, catalog, ops)
    scope = str(asked.meta.get("scope") or record.get("scope") or "").strip()
    verify = str(asked.meta.get("verify") or record.get("verify") or "").strip()
    deferred = {a["rule"] for a in record.get("rules") or [] if a.get("action") == "deferred-to-expand"}
    # the paths of the instance, new and old; a deferred rule applies whatever the new SCOPE
    rules = ops.matching_rules(write_paths(scope) | write_paths(record.get("scope")), (node.get("meta") or {}).get("area"))
    rules = [*rules, *(r for r in ctx.rules if r["name"] in deferred and r not in rules)]
    if source.named is not None:
        workflow, plan, applied = ops.plan_with_rules(catalog, workflow, rules, asked.with_, asked.skip)
    else:
        plan = ops.build_plan(workflow)
        applied = rules_on_adhoc(workflow, rules, ops)
    refuse_expanded_plan(plan, {e["id"] for e in record.get("stages") or []}, scope, verify)
    goal, acceptance = parse_notes(node.get("notes"))
    approval = decider.get("approval_id")
    making = Making(workflow, plan, [decider["task"], *([approval] if approval else [])], highest_risk(rules, ctx.risk_rank), rules, scope, verify,
                    passed_meta(node, (*OF_THE_INSTANCE, "scope", "verify", "estimate")), goal, acceptance)
    created: dict[str, int] = {}
    decisions: dict[str, int] = {}
    entries: list[dict] = []
    mark = ops.event_count()
    try:
        for stage in plan.stages:
            created[stage.id] = ops.create_stage(stage, making, created, decisions, entries)
    except BaseException:
        ops.drop_events(mark)
        failed = remove_tasks([*created.values(), *decisions.values()], ops)
        say_rolled_back(f"expand failed; the instance #{inst.id} is as it was", failed, ops)
        raise
    record_expansion(record, entries, applied, scope, verify, {
        "workflow": workflow.name if source.named is not None else "adhoc", "from": base.name, "row": source.row, "why": source.why,
        "at": ops.now(), "stages": [s.id for s in plan.stages]})
    ops.edit_task(inst.id, workflow_record=record, workflow=record["workflow"])
    decision = ops.read_task(approval) if approval else None
    waits = decision and decision["status"] != "done" and (decision.get("meta") or {}).get("approval_state") in ("pending", "open")
    roots = [created[s.id] for s in plan.stages if not plan.after[s.id]]
    ops.say("workflow-expanded",
            f"{record['workflow']}: stages " + ", ".join(f"{e['id']} #{e['task']}" for e in entries) + ops.choice_text(applied)
            + (f"; {source.why}" if source.why else "") + f"; every first stage waits for {decider['id']}" + (" and its approval" if approval else ""),
            (f"run.py stage {inst.id} approve {decider['id']}" if waits else f"run.py launch {roots[0]}" if roots else None))
    for app in applied:
        ops.say("workflow-rule", f"{app['rule']}: {app['action']}" + (f" stage {app['stage']}" if app.get("stage") else ""))


def record_expansion(record, entries, applied, scope, verify, expanded):
    """The new stages and rule rows in the record. A `deferred-to-expand` row names what its rule did at last."""
    now = expanded["at"]
    record["stages"] = [*(record.get("stages") or []), *entries]
    effect = {a["rule"]: a for a in applied}
    for row in record.get("rules") or []:
        if row.get("action") == "deferred-to-expand" and row["rule"] in effect:
            row["resolved"] = {"action": effect[row["rule"]]["action"], "stage": effect[row["rule"]].get("stage"), "at": now}
    record["rules"] = [*(record.get("rules") or []), *[dict(a, at=now, via="expand") for a in applied]]
    record["scope"], record["verify"] = scope, verify
    record["expanded"] = expanded
    record["workflow"] = expanded["workflow"]
