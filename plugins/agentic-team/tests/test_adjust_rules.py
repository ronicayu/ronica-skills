"""The rules for changes to a workflow instance in flight (scripts/adjust_rules.py), with scripted answers in place of Taskgraph, the
workflow files and claude: no test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import copy
import inspect
import types
import unittest

import rule_boundaries
import rule_script  # puts scripts/ on the path
from rule_script import Case

import adjust  # noqa: E402
import adjust_rules as rules  # noqa: E402
import attempts  # noqa: E402
import lifecycle  # noqa: E402

INST = 1
RISK = {"low": 0, "medium": 1, "high": 2}
NOTES = "Why: users need it.\n- [ ] first behaviour"
Options = rules.StageOptions


def context(adjustments=2, replacements=1, rules_=()):
    return rules.AdjustContext(adjustments, replacements, tuple(rules_), RISK, attempts.ref_ids)


def stage_task(tid, stage, status="open", depends_on=(), blocks=(), **meta):
    return {"id": tid, "type": "task", "title": f"Add export: {stage}", "status": status, "parent": INST, "priority": 2, "notes": "n",
            "depends_on": [{"id": d} for d in depends_on], "blocks": [{"id": b} for b in blocks], "meta": {"stage": stage, **meta}}


def decision(tid, status="open", depends_on=(), blocks=()):
    return {"id": tid, "type": "decision", "title": "Approve", "status": status, "depends_on": list(depends_on), "blocks": list(blocks), "meta": {}}


def entry(sid, tid, after=(), **more):
    return {"id": sid, "type": sid, "task": tid, "approval": "auto", "approval_id": None, "after": list(after), **more}


def rule(name, **more):
    return {"name": name, **more}


class Graph:
    """The tasks of one instance. `answers(...)` gives the named answers over them; an edge that a rule adds or removes is there at
    the next read."""

    def __init__(self, *tasks, node_meta=None, blocks=(), notes=NOTES, **record):
        node = {"id": INST, "type": "task", "title": "Add export", "status": "open", "priority": 2, "notes": notes, "depends_on": [],
                "blocks": list(blocks), "meta": node_meta or {}}
        self.tasks = {t["id"]: t for t in (node, *tasks)}
        self.record = record
        found = {}
        for t in tasks:
            if t["meta"].get("stage"):
                found.setdefault(t["meta"]["stage"], []).append({k: t[k] for k in ("id", "status")})
        self.inst = rules.Instance(INST, node, record, found)

    def read_task(self, tid):
        return copy.deepcopy(self.tasks[tid])

    def add_dependency(self, tid, on):
        self.tasks[tid]["depends_on"].append({"id": on})

    def remove_dependency(self, tid, on):
        self.tasks[tid]["depends_on"] = [d for d in self.tasks[tid]["depends_on"] if d["id"] != on]

    def ops(self, names="read_task", **more):
        return rule_script.Script({}, rules.StageOps, **{n: getattr(self, n) for n in names.split()}, **more)


def read(tid):
    return ("read_task", tid)


class RefusalTest(Case):
    def test_an_action_that_needs_a_stage_says_what(self):
        for action, what in (("rechoose", "a workflow name"), ("escalate", "a stage type (spec) and --before <stage>"), ("replace", "a stage id")):
            self.assertEqual(self.refused(lambda: rules.refuse_without_stage(action, None)), (f"stage {action} needs {what}", 2))
            rules.refuse_without_stage(action, "spec")
        for action in ("recheck", "cancel", "expand"):
            rules.refuse_without_stage(action, None)

    def test_a_task_that_came_or_went_while_the_locks_were_taken(self):
        rules.refuse_changed_tasks(1, [2, 3], [2, 3])
        self.assertEqual(self.refused(lambda: rules.refuse_changed_tasks(1, [2, 3], [3, 9])),
                         ("the tasks of #1 changed while the locks were taken (#2, #9); run it again", 2))

    def test_an_ended_instance_takes_no_change(self):
        graph = Graph(ended={"kind": "cancelled", "at": "T", "why": "no use"})
        for action in (rules.escalate, rules.downgrade, rules.replace, rules.cancel, rules.expand):
            ops = graph.ops("")
            self.assertEqual(self.refused(lambda: action(graph.inst, Options(), context(), ops)),
                             ("instance #1 ended (cancelled at T: no use); nothing changes in it now", 2))
            self.assertEqual(ops.log, [])

    def test_the_limit_counts_escalations_and_downgrades(self):
        used = [{"kind": "escalate", "stage": "spec"}, {"kind": "replace", "stage": "prd"}, {"kind": "downgrade", "stage": "ux"}, {"kind": "cancel"}]
        inst = Graph(adjustments=used).inst
        self.assertEqual(rules.adjustment_rows(inst.record), [used[0], used[2]])
        self.assertEqual(rules.adjustment_rows({"adjustments": None}), [])
        rules.refuse_past_limit(inst, 3, "x")
        said = ("instance #1 has used its {}, so x is refused; put the need in the report: the Manager never asks the owner about it")
        self.assertEqual(self.refused(lambda: rules.refuse_past_limit(inst, 2, "x"))[0], said.format("2 adjustments (escalate spec, downgrade ux)"))
        self.assertEqual(self.refused(lambda: rules.refuse_past_limit(inst, 1, "x"))[0], said.format("1 adjustment (escalate spec, downgrade ux)"))
        self.assertEqual(self.refused(lambda: rules.refuse_past_limit(Graph().inst, 0, "x"))[0], said.format("0 adjustments (none)"))


ROWS = {10: [{"id": 812, "kind": "task"}], 11: [{"id": 813, "kind": "verify"}, {"id": 814, "kind": "ask"}]}


class FromRowTest(Case):
    def setUp(self):
        super().setUp()
        self.graph = Graph(stage_task(10, "spec"), stage_task(11, "impl"))

    def test_a_row_of_a_stage_task(self):
        for given, row in (("812", "812"), (" 813#2 ", "813#2")):
            self.assertEqual(rules.check_from_row(self.graph.inst, given, self.graph.ops("", rows=ROWS.get)), row)
        for given in (None, " "):
            self.assertIsNone(rules.check_from_row(self.graph.inst, given, self.graph.ops("")))

    def test_another_row_or_no_row_is_refused(self):
        self.assertEqual(self.refused(lambda: rules.check_from_row(self.graph.inst, "8a", self.graph.ops(""))),
                         ("--from-row takes <result id> or <result id>#<line>, for example 812 or 812#2, not '8a'", 2))
        ops = self.graph.ops("", rows=ROWS.get)
        self.assertEqual(self.refused(lambda: rules.check_from_row(self.graph.inst, "9#1", ops)), ("--from-row 9#1: no stage task of #1 has result #9", 2))
        self.assertEqual(ops.log, [("rows", 10), ("rows", 11)])

    def test_what_made_an_adjustment(self):
        for row, name, want, reads in ((None, None, "manager", 0), ("812", "r", "rule", 0), ("812#1", None, "worker", 1), ("813", None, "verifier", 2),
                                       ("814", None, "worker", 2), ("9", None, "manager", 2)):
            with self.subTest(row=row, rule=name):
                ops = self.graph.ops("", **({"rows": ROWS.get} if reads else {}))
                self.assertEqual(rules.trigger_of(self.graph.inst, ops, row, name), want)
                self.assertEqual(len(ops.log), reads)


class ShapeTest(Case):
    def test_the_highest_risk_of_the_rules(self):
        self.assertEqual(rules.highest_risk([rule("a", risk="low"), rule("b", risk="high"), rule("c", risk="medium"), rule("d")], RISK), "high")
        self.assertIsNone(rules.highest_risk([rule("d")], RISK))

    def test_the_meta_a_new_stage_inherits(self):
        node = {"meta": {"area": "web", "risk": "low", "stage": "x", "workflow": "fix", "workflow_record": {}, "independent": "y", "scope": "src/"}}
        self.assertEqual(rules.passed_meta(node), ['area="web"', 'scope="src/"'])
        self.assertEqual(rules.passed_meta(node, ("area",))[0], 'risk="low"')
        self.assertEqual(rules.passed_meta({}), [])

    def test_the_id_of_an_escalated_stage(self):
        for taken, want in ((set(), "spec"), ({"spec"}, "spec-esc"), ({"spec", "spec-esc"}, "spec-esc2"), ({"spec", "spec-esc", "spec-esc2"}, "spec-esc3")):
            self.assertEqual(rules.escalated_id("spec", taken), want)

    def test_the_new_entry_goes_before_the_target(self):
        record = {"stages": [entry("prd", 2), entry("impl", 3, ["prd"])]}
        rules.place_escalated(record, entry("spec", 4), "impl")
        self.assertEqual(record["stages"], [entry("prd", 2), entry("spec", 4, ["prd"], escalated=True, before="impl"), entry("impl", 3, ["prd", "spec"])])
        record = {}
        rules.place_escalated(record, entry("spec", 4), "impl")
        self.assertEqual(record["stages"], [entry("spec", 4, escalated=True, before="impl")])

    def test_a_stage_left_out_of_the_record(self):
        record = {"stages": [entry("prd", 2), entry("ux", 3, ["prd"]), entry("spec", 4, ["prd", "ux"]), entry("impl", 5, ["ux", "qa"])]}
        rules.leave_out(record, "ux")
        self.assertEqual([(e["after"], e.get("skipped")) for e in record["stages"]], [([], None), (["prd"], True), (["prd"], None), (["qa", "prd"], None)])


class RemoveTasksTest(Case):
    def test_the_newest_goes_first_and_one_that_stays_is_named(self):
        def remove(tid):
            if tid == 5:
                raise lifecycle.Refused("busy")
        ops = Graph().ops("", remove_task=remove)
        self.assertEqual(rules.remove_tasks([4, 6, 5], ops), ["#5 (busy)"])
        self.assertEqual(ops.log, [("remove_task", 6), ("remove_task", 5), ("remove_task", 4)])

    def test_the_line_of_a_rollback(self):
        ops = Graph().ops("")
        rules.say_rolled_back("it failed", [], ops)
        rules.say_rolled_back("it failed", ["#5 (busy)", "#4 (x)"], ops)
        self.assertEqual(ops.log, [("say", "workflow-rollback", "it failed", None),
                                   ("say", "workflow-rollback", "it failed; could not remove #5 (busy), #4 (x)", "remove them by hand: tg rm <id>")])


def library_stage(catalog, kind, sid, scope="docs/"):
    return types.SimpleNamespace(id=sid, type=kind, scope=scope)


class EscalateTest(Case):
    ASKED = Options(stage="spec", before="impl", why=" no design ")
    CATALOG = types.SimpleNamespace(problems=[], library=types.SimpleNamespace(types={"spec": {}, "impl": {}}), workflows={"fix": "the fix workflow"})

    def graph(self, *parts, **record):
        parts = parts or (stage_task(10, "impl", depends_on=[8, 9]),)
        return Graph(*parts, node_meta={"area": "web"}, **{"workflow": "fix", "scope": "src/", "verify": "make test",
                                                         "stages": [entry("prd", 8), entry("impl", 10, ["prd"])], **record})

    def refusal(self, asked, graph=None, ctx=context(), names="", **answers):
        graph = graph or self.graph()
        ops = graph.ops(names, **answers)
        text, code = self.refused(lambda: rules.escalate(graph.inst, asked, ctx, ops))
        self.assertEqual(code, 2)
        self.assertFalse({c[0] for c in ops.log} & {"create_stage", "edit_task", "add_dependency"}, "a refusal comes before any change")
        return text

    def test_what_the_command_line_and_the_record_refuse(self):
        self.assertEqual(self.refusal(Options(stage="spec", why="x")), "escalate needs --before <stage>: the stage that waits for the new one")
        self.assertEqual(self.refusal(Options(stage="spec", before="impl", why=" ")), 'escalate needs --why "<one line: the design that is missing>"')
        self.assertEqual(self.refusal(self.ASKED._replace(before="no")), "#1 has no stage no; its stages are impl")
        broken = types.SimpleNamespace(problems=["a:1: x", "b:2: y"])
        self.assertEqual(self.refusal(self.ASKED, catalog=broken), "fix the workflow files first (`run.py workflows --check`):\n  a:1: x\n  b:2: y")
        self.assertEqual(self.refusal(self.ASKED._replace(stage="bad"), catalog=self.CATALOG),
                         "no stage type 'bad' in the stage library; the types are impl, spec")
        named = self.ASKED._replace(rule="r3")
        self.assertEqual(self.refusal(named, catalog=self.CATALOG), "--rule r3: no [[workflow_rule]] of that name; the rules are none")
        self.assertEqual(self.refusal(named, ctx=context(rules_=[rule("r1"), rule("r2")]), catalog=self.CATALOG),
                         "--rule r3: no [[workflow_rule]] of that name; the rules are r1, r2")
        done = {"kind": "escalate", "type": "spec", "stage": "spec"}
        self.assertEqual(self.refusal(self.ASKED, self.graph(adjustments=[done]), context(1), catalog=self.CATALOG),
                         "instance #1 has used its 1 adjustment (escalate spec), so an escalation to spec is refused; put the need in the report: "
                         "the Manager never asks the owner about it")
        self.assertEqual(self.refusal(self.ASKED, self.graph(adjustments=[done]), catalog=self.CATALOG),
                         "instance #1 escalated a spec stage already; a stage type is escalated once per instance: put the need in the report")

    def test_a_part_that_refuses_changes_nothing(self):
        graph = self.graph(stage_task(10, "impl"), stage_task(11, "impl"))

        def check(part):
            if part["id"] == 11:
                raise lifecycle.Refused("busy")
            return {"attempt": 1, "row": True, "was": "reported"}
        self.assertEqual(self.refusal(self.ASKED, graph, names="read_task", catalog=self.CATALOG, check_escalation=check), "busy")

    def test_a_stage_that_writes_the_instance_scope_needs_one(self):
        self.assertEqual(self.refusal(self.ASKED, self.graph(scope=None), names="read_task", catalog=self.CATALOG, check_escalation=None,
                                      library_stage=lambda *a: library_stage(*a, scope="instance")),
                         "stage spec writes the instance SCOPE, and the instance has none")

    def escalate(self, graph, asked=ASKED, ctx=context(), approval=21, check=None, **answers):
        def create(stage, making, created, decisions, entries):
            entries.append({**entry(stage.id, 20), "approval": "manager", "approval_id": approval})
            return 20
        ops = graph.ops("read_task", **{"catalog": self.CATALOG, "check_escalation": check, "library_stage": library_stage, "event_count": 3,
                                        "children": [10], "create_stage": create, "now": "NOW", **answers})
        rules.escalate(graph.inst, asked, ctx, ops)
        return ops

    def test_the_new_stage_then_the_edges_then_the_record_then_the_stops(self):
        graph = self.graph(stage_task(10, "impl", depends_on=[8, 9]), stage_task(11, "impl", depends_on=[9, 10, 12]), stage_task(12, "impl"))
        checks = {10: {"attempt": 2, "row": True, "was": "reported"}, 11: None, 12: {"attempt": 1, "row": False, "was": "stopped"}}
        parts = [graph.read_task(tid) for tid in (10, 11, 12)]
        ops = self.escalate(graph, check=lambda part: checks[part["id"]])
        record = {"workflow": "fix", "scope": "src/", "verify": "make test",
                  "stages": [entry("prd", 8), {**entry("spec", 20, ["prd"]), "approval": "manager", "approval_id": 21, "escalated": True, "before": "impl"},
                             entry("impl", 10, ["prd", "spec"])],
                  "adjustments": [{"kind": "escalate", "type": "spec", "stage": "spec", "before": "impl", "why": "no design", "row": None,
                                   "rule": None, "at": "NOW", "by": "manager", "trigger": "manager"}]}
        making = rules.Making(
            "the fix workflow", None, [], None, [], "src/", "make test", ['area="web"'], "Why: users need it.", ["first behaviour"],
            upstream=[8, 9], origin="escalate", extra="Added by an escalation before stage impl: no design")
        self.assertEqual(ops.log, [
            ("catalog",), read(10), read(11), read(12), *[("check_escalation", p) for p in parts],
            ("library_stage", self.CATALOG, "spec", "spec"), ("event_count",), ("children",),
            ("create_stage", library_stage(None, "spec", "spec"), making, {}, {}, []),
            *[("add_dependency", tid, on) for tid in (10, 11, 12) for on in (20, 21)], ("now",),
            ("edit_task", 1, {"workflow_record": record}), ("stop_attempt", parts[0], checks[10]),
            ("say", "escalated", "stage spec (#20) goes before impl (#10, #11, #12): no design; impl waits for it and for its approval (manager); "
             "stopped the attempt of #10: the next launch of it uses no attempt; adjustments used 1 of 2", "run.py launch 20")])

    def test_a_stage_with_no_approval_gives_one_edge(self):
        ops = self.escalate(self.graph(), approval=None)
        self.assertEqual([c for c in ops.log if c[0] == "add_dependency"], [("add_dependency", 10, 20)])
        self.assertEqual(ops.log[-1][2], "stage spec (#20) goes before impl (#10): no design; impl waits for it and for its approval; adjustments used 1 of 2")

    def test_the_rules_of_the_record_the_row_and_an_unlisted_workflow(self):
        table = [rule("r1", risk="medium"), rule("r2", risk="high"), rule("r3", risk="low")]
        graph = self.graph(workflow=None, rules=[{"rule": "r1"}, {"rule": "r3"}])
        ops = self.escalate(graph, self.ASKED._replace(rule="r2", from_row="812"), context(rules_=table), rows=ROWS.get, unlisted_workflow=lambda name: name)
        made = next(c for c in ops.log if c[0] == "create_stage")[2]
        self.assertEqual((made.workflow, made.rules, made.risk), ("adhoc", [table[0], table[2]], "medium"))
        self.assertEqual({k: graph.record["adjustments"][0][k] for k in ("row", "rule", "trigger")}, {"row": "812", "rule": "r2", "trigger": "rule"})

    def test_an_earlier_stage_of_the_type_and_an_escalation_of_another_type_do_not_refuse(self):
        graph = self.graph(scope=None, stages=[entry("spec", 8), entry("impl", 10, ["spec"])], adjustments=[{"kind": "escalate", "type": "ux", "stage": "ux"}])
        ops = self.escalate(graph)
        self.assertEqual([e["id"] for e in graph.record["stages"]], ["spec", "spec-esc", "impl"])
        self.assertIn("stage spec-esc (#20) goes before impl", ops.log[-1][2])
        self.assertIn("adjustments used 2 of 2", ops.log[-1][2])

    def test_a_failure_removes_what_was_made_and_says_so(self):
        for failure in (lifecycle.Refused("no"), KeyboardInterrupt()):
            graph = self.graph()
            children = iter([[10], [10, 20, 21]])
            stages = copy.deepcopy(graph.record)
            ops = graph.ops("read_task", catalog=self.CATALOG, check_escalation={"attempt": 1, "row": True, "was": "reported"}, library_stage=library_stage,
                            event_count=3, children=lambda: next(children), create_stage=failure)
            with self.assertRaises(type(failure)):
                rules.escalate(graph.inst, self.ASKED, context(), ops)
            self.assertEqual(ops.log[-5:], [
                ("drop_events", 3), ("children",), ("remove_task", 21), ("remove_task", 20),
                ("say", "workflow-rollback", "the escalation to spec failed; the stages of #1 are as they were", None)])
            self.assertEqual(graph.record, stages)


class ContractEdgesTest(Case):
    def test_the_upstream_goes_to_the_dependents_before_the_stage_leaves_them(self):
        graph = Graph(stage_task(2, "prd"), decision(3), stage_task(10, "ux", depends_on=[2, 3], blocks=[11, 12]),
                      stage_task(11, "ux", depends_on=[2, 10], blocks=[12, 20]), decision(12, depends_on=[10, 11], blocks=[20]),
                      stage_task(20, "spec", depends_on=[3, 11, 12]))
        ops = graph.ops("read_task add_dependency remove_dependency")
        self.assertEqual(rules.contract_edges([10, 11], 12, INST, context(), ops), ([20], [2, 3]))
        self.assertEqual(ops.log, [read(10), read(11), read(10), read(11), read(12), read(20), ("add_dependency", 20, 2),
                                   ("remove_dependency", 20, 11), ("remove_dependency", 20, 12)])
        self.assertEqual(attempts.ref_ids(graph.tasks[20]["depends_on"]), [3, 2])

    def test_a_dependent_left_with_nothing_to_wait_for_says_why(self):
        for others, more in (([], [("edit_task", 20, {"independent": "root stage of workflow instance #1"})]), ([30], [])):
            graph = Graph(stage_task(10, "ux", blocks=[20]), stage_task(20, "spec", depends_on=[10, *others]))
            ops = graph.ops("read_task remove_dependency")
            self.assertEqual(rules.contract_edges([10], None, INST, context(), ops), ([20], []))
            self.assertEqual(ops.log, [read(10), read(10), read(20), ("remove_dependency", 20, 10), read(20), *more])


class DowngradeTest(Case):
    ASKED = Options(stage="ux", why=" not needed ")

    def refusal(self, asked, graph, ctx=context(), names="read_task"):
        ops = graph.ops(names)
        text, code = self.refused(lambda: rules.downgrade(graph.inst, asked, ctx, ops))
        self.assertEqual((code, {c[0] for c in ops.log} - {"read_task"}), (2, set()))
        return text

    def test_what_is_not_downgraded(self):
        ux = stage_task(10, "ux", stage_origin="with")
        graph = lambda t=ux, **record: Graph(t, workflow="feature", **record)
        self.assertEqual(self.refusal(Options(stage="ux"), graph(), names=""), 'downgrade needs --why "<one line: why the stage is not needed>"')
        self.assertEqual(self.refusal(self.ASKED._replace(stage="qa"), graph(), names=""), "#1 has no stage qa; its stages are ux")
        self.assertEqual(self.refusal(self.ASKED._replace(stage="qa"), Graph(), names=""), "#1 has no stage qa; its stages are none")
        self.assertEqual(self.refusal(self.ASKED, graph(stage_task(10, "ux", stage_origin="escalate"))), "stage ux was added by an escalation; it is not downgraded")
        for action in ("satisfied", "forced-with", "moved", "recheck-satisfied"):
            ruled = [{"rule": "r0", "stage": "ux", "action": "matched"}, {"rule": "r1", "stage": "qa", "action": action}, {"rule": "r2", "stage": "ux", "action": action}]
            self.assertEqual(self.refusal(self.ASKED, graph(rules=ruled)), "rule r2 requires stage ux; a stage that a rule requires is not downgraded")
        for origin in ({}, {"stage_origin": "expand"}):
            self.assertEqual(self.refusal(self.ASKED, graph(stage_task(10, "ux", **origin))),
                             "stage ux is required by workflow feature; only an optional stage (one made with --with) is downgraded")
        for started in (stage_task(10, "ux", stage_origin="with", attempt=1), stage_task(10, "ux", "in_progress", stage_origin="with")):
            self.assertEqual(self.refusal(self.ASKED, graph(started)), "stage ux (#10) has started; a stage is downgraded only before its first attempt")
        self.assertIn("has used its 0 adjustments (none), so a downgrade of ux is refused", self.refusal(self.ASKED, graph(), context(0)))

    def test_the_edges_move_before_the_approval_closes_and_the_stage_is_skipped(self):
        graph = Graph(stage_task(2, "prd"), stage_task(10, "ux", depends_on=[2], blocks=[12], stage_origin="with", approval_id=12),
                      decision(12, depends_on=[10], blocks=[20]), stage_task(20, "spec", depends_on=[12]),
                      stages=[entry("prd", 2), entry("ux", 10, ["prd"], approval_id=12), entry("spec", 20, ["ux"])])
        approval = graph.read_task(12)
        ops = graph.ops("read_task add_dependency remove_dependency", now="NOW", rows={2: [{"id": 812, "kind": "verify"}]}.get)
        rules.downgrade(graph.inst, self.ASKED._replace(from_row="812"), context(), ops)
        record = {"stages": [entry("prd", 2), entry("ux", 10, ["prd"], approval_id=12, skipped=True), entry("spec", 20, ["prd"])],
                  "optional": {"ux": "downgraded"},
                  "adjustments": [{"kind": "downgrade", "stage": "ux", "why": "not needed", "row": "812", "at": "NOW", "by": "manager", "trigger": "verifier"}]}
        self.assertEqual(ops.log, [
            read(10), ("rows", 2), read(10), read(10), read(12), read(20), ("add_dependency", 20, 2), ("remove_dependency", 20, 12), read(12),
            ("close_approval", approval, "Skipped with stage ux: it was downgraded (not needed).", "skipped"),
            read(10), ("remove_dependency", 10, 2), ("edit_task", 10, {"stage_state": "skipped", "skipped_why": "not needed"}), ("finish_task", 10),
            ("now",), ("rows", 2), ("edit_task", 1, {"workflow_record": record}),
            ("say", "downgraded", "stage ux (#10) is skipped: not needed; #20 now wait for #2; adjustments used 1 of 2")])

    def test_a_closed_approval_stays_and_a_stage_that_nothing_waits_for(self):
        graph = Graph(stage_task(10, "ux", stage_origin="with", approval_id=12), decision(12, "done"), stages=[entry("ux", 10)])
        ops = graph.ops("read_task", now="NOW")
        rules.downgrade(graph.inst, self.ASKED, context(), ops)
        self.assertNotIn("close_approval", [c[0] for c in ops.log])
        self.assertEqual(ops.log[-1], ("say", "downgraded", "stage ux (#10) is skipped: not needed; nothing waited for it; adjustments used 1 of 2"))

    def test_a_first_stage_leaves_its_dependents_with_nothing(self):
        graph = Graph(stage_task(10, "ux", blocks=[20], stage_origin="with"), stage_task(20, "spec", depends_on=[10]), stages=[entry("ux", 10)])
        ops = graph.ops("read_task remove_dependency", now="NOW")
        rules.downgrade(graph.inst, self.ASKED, context(), ops)
        self.assertEqual(ops.log[-1][2], "stage ux (#10) is skipped: not needed; #20 now wait for nothing; adjustments used 1 of 2")


class ReplaceTest(Case):
    ASKED = Options(stage="impl")

    def graph(self, *others, old=None, **more):
        old = old or stage_task(10, "impl", "in_progress", depends_on=[2], blocks=[20, 21], abandoned="died", abandoned_why="it hung", approval_id=12,
                                scope="src/", attempt=3, independent="alone")
        return Graph(old, *others, stages=[entry("impl", 10, **more)])

    def refusal(self, graph, asked=ASKED, names="read_task"):
        ops = graph.ops(names)
        text, code = self.refused(lambda: rules.replace(graph.inst, asked, context(), ops))
        self.assertEqual((code, {c[0] for c in ops.log} - {"read_task"}), (2, set()))
        return text

    def test_what_is_not_replaced(self):
        self.assertEqual(self.refusal(self.graph(), Options(stage="qa"), names=""), "#1 has no stage qa; its stages are impl")
        self.assertEqual(self.refusal(self.graph(old=stage_task(10, "impl"))),
                         "stage impl of #1 has no abandoned task: replace is for the hint of `stage-orphaned`, which an abandon or record prints")
        self.assertEqual(self.refusal(Graph(stage_task(10, "impl", abandoned="died"))), "the record of #1 has no stage impl")
        self.assertEqual(self.refusal(self.graph(replaced=1)),
                         "stage impl was replaced 1 time already (max_replacements = 1): run.py stage 1 cancel --why \"<one line>\", or put the need in the report")
        self.assertIn("was replaced 2 times already", self.refusal(self.graph(replaced=2)))

    def test_the_new_task_takes_the_edges_and_the_approval_before_the_old_one_leaves(self):
        graph = self.graph(parts=[9, 10])
        old = graph.read_task(10)
        ops = graph.ops("read_task", event_count=3, create_replacement=30, now="NOW")
        rules.replace(graph.inst, self.ASKED, context(), ops)
        record = {"stages": [entry("impl", 30, parts=[9, 30], replaced=1, replaced_tasks=[10])],
                  "adjustments": [{"kind": "replace", "stage": "impl", "task": 10, "new": 30, "why": "it hung", "row": None, "at": "NOW", "by": "manager",
                                   "trigger": "orphan"}]}
        self.assertEqual(ops.log, [
            read(10), ("event_count",), ("create_replacement", old, [2], None, ['stage="impl"', 'scope="src/"', "replaced_from=10"]),
            ("remove_dependency", 20, 10), ("add_dependency", 20, 30), ("remove_dependency", 21, 10), ("add_dependency", 21, 30),
            ("edit_task", 12, {"approval_for": 30}), ("edit_task", 30, {"approval_id": 12}), ("take_out", 10, 30), ("now",),
            ("edit_task", 1, {"workflow_record": record}),
            ("say", "stage-replaced", "stage impl: #30 replaces the abandoned #10; it has the same dependencies and the approval decision #12; "
             "replacement 1 of 1", "run.py launch 30")])

    def test_a_first_stage_keeps_the_reason_why_it_has_no_dependency(self):
        for meta, why in (({"independent": "alone"}, "alone"), ({}, "root stage of workflow instance #1")):
            graph = self.graph(stage_task(11, "impl"), old=stage_task(10, "impl", abandoned="died", **meta))
            graph.record["stages"][0]["task"] = 11  # the stage's own task is another part
            ops = graph.ops("read_task", event_count=0, create_replacement=30, now="NOW")
            rules.replace(graph.inst, self.ASKED, context(), ops)
            self.assertEqual(ops.log[2], ("create_replacement", graph.read_task(10), [], why, ['stage="impl"', "replaced_from=10"]))
            self.assertEqual((ops.log[3], graph.record["stages"][0]["task"]), (("take_out", 10, 30), 11))
            self.assertEqual(ops.log[-1][2], "stage impl: #30 replaces the abandoned #10; it has the same dependencies; replacement 1 of 1")

    def test_a_failure_removes_the_new_task(self):
        for failing, removed in (({"create_replacement": lifecycle.Refused("no")}, []),
                                 ({"create_replacement": 30, "add_dependency": lifecycle.Refused("no")}, [("remove_task", 30)])):
            graph = self.graph()
            before = copy.deepcopy(graph.record)
            ops = graph.ops("read_task", event_count=3, **failing)
            self.assertEqual(self.refused(lambda: rules.replace(graph.inst, self.ASKED, context(), ops)), ("no", 2))
            self.assertEqual(ops.log[-1 - len(removed):], [("drop_events", 3), *removed])
            self.assertEqual(graph.record, before)


class CancelTest(Case):
    ASKED = Options(why=" no use ")

    def test_what_happens_to_a_stage_task(self):
        for t, want in ((stage_task(1, "a", "done"), "keep"), (stage_task(1, "a", "dropped"), "keep"), (stage_task(1, "a", "in_progress", abandoned="died"), "keep"),
                        (stage_task(1, "a", "in_progress", merged_at="T"), "keep"), (stage_task(1, "a", "in_progress", phase="merged"), "keep"),
                        (stage_task(1, "a", "in_progress", attempt=1), "abandon"), (stage_task(1, "a", "in_progress", phase="awaiting_merge"), "abandon"),
                        (stage_task(1, "a"), "skip")):
            with self.subTest(t=t):
                self.assertEqual(rules.cancel_fate(t), want)

    def test_only_an_instance_with_an_orphan_is_cancelled(self):
        graph = Graph(stage_task(10, "impl"))
        self.assertEqual(self.refused(lambda: rules.cancel(graph.inst, Options(), context(), graph.ops(""))), ('cancel needs --why "<one line>"', 2))
        self.assertEqual(self.refused(lambda: rules.cancel(graph.inst, self.ASKED, context(), graph.ops())),
                         ("no stage of #1 is abandoned: cancel is for the hint of `stage-orphaned`, which an abandon or record prints", 2))

    def test_every_branch_ends_before_the_approvals_and_the_record(self):
        graph = Graph(stage_task(14, "spec"), stage_task(10, "prd", "in_progress", abandoned="died"), stage_task(12, "ux", "in_progress", attempt=1),
                      stage_task(8, "impl", "done"), decision(21), decision(22, "done"), stage_task(40, None), stage_task(41, None, "done"), blocks=[40, 41],
                      stages=[entry("prd", 10, approval_id=21), entry("ux", 12, approval_id=22), entry("spec", 14)])
        ops = graph.ops(now="NOW")
        rules.cancel(graph.inst, self.ASKED, context(), ops)
        because = "instance #1 was cancelled: no use"
        record = {"stages": graph.record["stages"],
                  "ended": {"kind": "cancelled", "why": "no use", "at": "NOW", "abandoned": [12], "skipped": [14], "approvals": [21]},
                  "adjustments": [{"kind": "cancel", "stage": None, "why": "no use", "row": None, "at": "NOW", "by": "manager", "trigger": "orphan"}]}
        self.assertEqual(ops.log, [
            read(14), read(10), read(12), read(8), ("mark_cancelling",), ("abandon", 12, "cancelled", because),
            ("edit_task", 14, {"stage_state": "skipped", "skipped_why": because}), ("finish_task", 14),
            read(21), ("close_approval", graph.read_task(21), "Cancelled with instance #1: no use.", "cancelled"), read(22),
            read(1), read(40), read(41), ("now",),
            ("edit_task", 1, {"workflow_record": record, "abandoned": "cancelled", "abandoned_why": "no use"}), ("drop_decision_notices", [21]),
            ("queue_notice", "workflow-cancelled", "Workflow instance #1 Add export was cancelled: no use; #40 wait for it and never start",
             "decide for #40: create the work again, or drop them"),
            ("say", "workflow-cancelled", "no use: abandoned #12 (still running or waiting for their merge), skipped #14 (not started), closed the "
             "approvals #21; already merged, skipped or abandoned: #8, #10; #40 wait for the instance and never start",
             "put it in the report; decide for #40: create the work again, or drop them")])

    def test_an_instance_that_nothing_waits_for(self):
        graph = Graph(stage_task(10, "prd", abandoned="died"))
        ops = graph.ops(now="NOW")
        rules.cancel(graph.inst, self.ASKED, context(), ops)
        self.assertEqual(ops.log[-2:], [
            ("queue_notice", "workflow-cancelled", "Workflow instance #1 Add export was cancelled: no use", "nothing is waiting for it"),
            ("say", "workflow-cancelled", "no use: abandoned none (still running or waiting for their merge), skipped none (not started), closed the "
             "approvals none; already merged, skipped or abandoned: #10", "put it in the report")])


def planned(sid, scope="src/", verify="code", verify_cmd="make", decides=False):
    return types.SimpleNamespace(id=sid, scope=scope, verify=verify, verify_cmd=verify_cmd, decides=decides)


def workflow(name, *stages, errors=()):
    return types.SimpleNamespace(name=name, stages=list(stages), errors=list(errors))


class ExpandTest(Case):
    FIX = workflow("fix", planned("impl"), planned("test"))
    CATALOG = types.SimpleNamespace(problems=[], workflows={
        "figure": workflow("figure", planned("other"), planned("look", decides=True)), "fix": FIX, "bad": workflow("bad", errors=["x"])})
    PLAN = types.SimpleNamespace(stages=FIX.stages, after={"impl": [], "test": ["impl"]})
    BY_NAME = Options(workflow="fix", with_=["a"], skip=["b"])

    def graph(self, status="done", **record):
        return Graph(stage_task(10, "look", status), decision(11), node_meta={"area": "web", "scope": "src/", "estimate": 2},
                     **{"workflow": "figure", "scope": "src/old.py", "verify": "make test", "stages": [entry("look", 10, approval_id=11)], **record})

    def refusal(self, asked, graph=None, names="", ctx=context(), **answers):
        graph = graph or self.graph()
        ops = graph.ops(names, **{"catalog": self.CATALOG, **answers})
        text, code = self.refused(lambda: rules.expand(graph.inst, asked, ctx, ops))
        self.assertEqual((code, "create_stage" in [c[0] for c in ops.log]), (2, False))
        return text

    def test_which_instance_expands(self):
        self.assertEqual(self.refusal(self.BY_NAME, catalog=types.SimpleNamespace(problems=["a:1: x"])),
                         "fix the workflow files first (`run.py workflows --check`):\n  a:1: x")
        said = "#1 is not an instance of a workflow that decides its stages (figure-it-out); expand is for it"
        for record in ({"workflow": "fix"}, {"workflow": "gone"}, {"stages": []}):
            self.assertEqual(self.refusal(self.BY_NAME, self.graph(**record)), said)
        left = Graph(stage_task(9, "impl"), workflow="figure", stages=[entry("look", 10)])
        self.assertEqual(self.refusal(self.BY_NAME, left), said)
        self.assertEqual(self.refusal(self.BY_NAME, self.graph(expanded={"workflow": "fix", "at": "T"})), "instance #1 was expanded already (fix at T)")

    def test_what_decides_the_plan(self):
        self.assertEqual(self.refusal(self.BY_NAME, self.graph("in_progress")),
                         "stage look is not merged yet; expand reads its report: run it at the approval of look")
        for asked in (Options(), Options(workflow="fix", from_row="812")):
            self.assertEqual(self.refusal(asked), "expand needs one of --from-row <result id> (the investigate report with the workflow-plan block) "
                                                  "or --workflow <name>")
        verified = {10: [{"id": 812, "kind": "verify"}]}
        self.assertEqual(self.refusal(Options(from_row="812#3"), rows=verified.get), "--from-row 812 is not a report of stage look")
        self.assertEqual(self.refusal(Options(from_row="812"), rows=ROWS.get, parse_plan=ValueError("no block")), "no block")

    def test_a_row_of_another_stage_is_not_the_plan(self):
        graph = self.graph()
        graph.inst.found["impl"] = [{"id": 11, "status": "open"}]
        self.assertEqual(self.refusal(Options(from_row="814"), graph, rows=ROWS.get), "--from-row 814 is not a report of stage look")

    def test_which_workflow_a_plan_names(self):
        for name in ("gone", "bad"):
            self.assertEqual(self.refusal(Options(workflow=name)), f"no workflow named {name!r}; available workflows: figure, fix")
        self.assertEqual(self.refusal(Options(workflow="figure")), "workflow figure decides its own stages; a plan names the workflow that does the work")
        self.assertEqual(self.refusal(Options(from_row="812"), rows=ROWS.get, parse_plan={"stages": [{"id": "x"}]},
                                      adhoc_workflow=workflow("adhoc", errors=["1: x", "2: y"])), "the plan is not a workflow:\n  1: x\n  2: y")

    def test_what_the_plan_lacks(self):
        def plan(*stages):
            return {"matching_rules": [], "plan_with_rules": (self.FIX, types.SimpleNamespace(stages=list(stages), after={}), [])}
        self.assertEqual(self.refusal(self.BY_NAME, **plan(planned("impl"), planned("look"))), "the plan has a stage named look, which the instance has already")
        bare = self.graph(scope=None, verify=None)
        self.assertEqual(self.refusal(self.BY_NAME, bare, **plan(planned("spec", "instance"))),
                         'stage spec writes the instance SCOPE: add --meta scope="<paths it may write; paths it may not>"')
        self.assertEqual(self.refusal(self.BY_NAME, bare, **plan(planned("spec", verify="design-doc", verify_cmd=None), planned("impl", verify_cmd=None))),
                         'stage impl needs a VERIFY: add --meta verify="<exact commands or checks>"')
        rules.refuse_expanded_plan(types.SimpleNamespace(stages=[planned("impl", "instance", verify_cmd=None)]), set(), "src/", "make")

    def test_the_rules_on_an_ad_hoc_plan(self):
        ops = Graph().ops("", rule_kind=lambda wf, kind: planned("my-spec") if kind == "spec" else None)
        self.assertEqual(rules.rules_on_adhoc("wf", [rule("r1"), rule("r2", require_stage="spec")], ops),
                         [{"rule": "r1", "action": "matched"}, {"rule": "r2", "action": "satisfied", "stage": "my-spec"}])
        self.assertEqual(self.refused(lambda: rules.rules_on_adhoc("wf", [rule("r3", require_stage="qa")], ops))[0],
                         "rule r3 requires a qa stage and the plan has none: add {id: qa} to it, or name a workflow that has it with --workflow")

    def create(self, stage, making, created, decisions, entries):
        tid = 30 + len(entries)
        entries.append(entry(stage.id, tid))
        return tid

    def expand(self, graph, asked, ctx=context(), create=None, **answers):
        ops = graph.ops("read_task" if graph.record["stages"][0]["approval_id"] else "",
                        **{"catalog": self.CATALOG, "matching_rules": [], "event_count": 3, "create_stage": create or self.create, "now": "NOW",
                           "choice_text": "; the choice", **answers})
        rules.expand(graph.inst, asked, ctx, ops)
        return ops

    def test_a_named_workflow(self):
        table = [rule("r1", risk="high"), rule("r2"), rule("r3")]
        deferred = [{"rule": "r1", "action": "deferred-to-expand"}, {"rule": "r2", "action": "matched"}, {"rule": "r3", "action": "deferred-to-expand"}]
        applied = [{"rule": "r1", "action": "forced-with", "stage": "test"}, {"rule": "r2", "action": "matched"}]
        graph = self.graph(rules=deferred)
        moved = workflow("moved")
        ops = self.expand(graph, self.BY_NAME._replace(meta={"scope": " src/new.py ", "verify": "make all"}), context(rules_=table),
                          matching_rules=[table[1], table[2]], plan_with_rules=(moved, self.PLAN, applied))
        matched = [table[1], table[2], table[0]]
        making = rules.Making(moved, self.PLAN, [10, 11], "high", matched, "src/new.py", "make all", ['area="web"'], "Why: users need it.", ["first behaviour"])
        impl, test = entry("impl", 30), entry("test", 31)
        record = {
            "workflow": "moved", "scope": "src/new.py", "verify": "make all", "stages": [entry("look", 10, approval_id=11), impl, test],
            "rules": [{**deferred[0], "resolved": {"action": "forced-with", "stage": "test", "at": "NOW"}}, {"rule": "r2", "action": "matched"},
                      {"rule": "r3", "action": "deferred-to-expand"}, {**applied[0], "at": "NOW", "via": "expand"}, {**applied[1], "at": "NOW", "via": "expand"}],
            "expanded": {"workflow": "moved", "from": "figure", "row": None, "why": "", "at": "NOW", "stages": ["impl", "test"]}}
        self.assertEqual(ops.log, [
            ("catalog",), ("matching_rules", {"src/new.py", "src/old.py"}, "web"),
            ("plan_with_rules", self.CATALOG, self.FIX, matched, ["a"], ["b"]), ("event_count",),
            ("create_stage", self.PLAN.stages[0], making, {}, {}, []), ("create_stage", self.PLAN.stages[1], making, {"impl": 30}, {}, [impl]), ("now",),
            ("edit_task", 1, {"workflow_record": record, "workflow": "moved"}), read(11), ("choice_text", applied),
            ("say", "workflow-expanded", "moved: stages impl #30, test #31; the choice; every first stage waits for look and its approval", "run.py launch 30"),
            ("say", "workflow-rule", "r1: forced-with stage test"), ("say", "workflow-rule", "r2: matched")])

    def test_the_next_step_is_the_approval_while_it_is_open(self):
        named = {"plan_with_rules": (self.FIX, self.PLAN, [])}
        for state, status, step in (("pending", "open", "run.py stage 1 approve look"), ("open", "open", "run.py stage 1 approve look"),
                                    ("open", "done", "run.py launch 30"), ("skipped", "open", "run.py launch 30")):
            graph = self.graph()
            graph.tasks[11].update(status=status, meta={"approval_state": state})
            self.assertEqual(self.expand(graph, self.BY_NAME, **named).log[-1][3], step)
        graph = self.graph(stages=[entry("look", 10)])
        ops = self.expand(graph, self.BY_NAME, **named)
        self.assertEqual(ops.log[-1], ("say", "workflow-expanded", "fix: stages impl #30, test #31; the choice; every first stage waits for look", "run.py launch 30"))
        self.assertEqual(next(c for c in ops.log if c[0] == "create_stage")[2].depends, [10])

    def test_the_plan_of_a_report(self):
        adhoc = workflow("workflow-plan", planned("impl"))
        ops = self.expand(self.graph(), Options(from_row="812#1"), rows=ROWS.get, parse_plan={"stages": [{"id": "impl"}], "why": "small"},
                          adhoc_workflow=adhoc, build_plan=types.SimpleNamespace(stages=adhoc.stages, after={"impl": []}))
        self.assertEqual(ops.log[1:7], [("rows", 10), ("rows", 10), ("parse_plan", ""), ("adhoc_workflow", self.CATALOG, [{"id": "impl"}]),
                                        ("matching_rules", {"src/old.py"}, "web"), ("build_plan", adhoc)])
        self.assertEqual(ops.log[-1][2], "adhoc: stages impl #30; the choice; small; every first stage waits for look and its approval")
        written = next(c for c in ops.log if c[0] == "edit_task")[2]
        self.assertEqual((written["workflow"], written["workflow_record"]["expanded"]),
                         ("adhoc", {"workflow": "adhoc", "from": "figure", "row": "812#1", "why": "small", "at": "NOW", "stages": ["impl"]}))
        ops = self.expand(self.graph(), Options(from_row="812"), rows=ROWS.get, parse_plan={"workflow": "fix"}, plan_with_rules=(self.FIX, self.PLAN, []))
        self.assertIn(("plan_with_rules", self.CATALOG, self.FIX, [], [], []), ops.log)

    def test_a_failure_removes_the_stages_and_decisions_made(self):
        def create(stage, making, created, decisions, entries):
            if stage.id == "test":
                raise lifecycle.Refused("no")
            decisions[stage.id] = 31
            return self.create(stage, making, created, decisions, entries)
        graph = self.graph()
        before = copy.deepcopy(graph.record)
        ops = graph.ops("", catalog=self.CATALOG, matching_rules=[], plan_with_rules=(self.FIX, self.PLAN, []), event_count=3, create_stage=create)
        self.assertEqual(self.refused(lambda: rules.expand(graph.inst, self.BY_NAME, context(), ops)), ("no", 2))
        self.assertEqual(ops.log[-4:], [("drop_events", 3), ("remove_task", 31), ("remove_task", 30),
                                        ("say", "workflow-rollback", "expand failed; the instance #1 is as it was", None)])
        self.assertEqual(graph.record, before)


class BoundaryTest(unittest.TestCase):
    def test_the_rule_module_imports_nothing_that_reaches_outside_takes_no_run_and_is_not_long(self):
        for node in ast.walk(rule_boundaries.tree("adjust_rules")):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            self.assertFalse(set(names) & (rule_boundaries.OUTSIDE | {"workflows"}), names)
            if isinstance(node, ast.FunctionDef):
                self.assertNotIn("run", [arg.arg for arg in node.args.args + node.args.kwonlyargs], f"{node.name} takes run")
        with open(rules.__file__) as fh:
            self.assertLessEqual(sum(1 for _ in fh), 900)

    def test_the_shell_has_the_methods_of_the_protocol_with_their_signatures(self):
        def parameters(function):
            return [(p.name, p.kind, p.default) for p in inspect.signature(function).parameters.values()]
        shell, declared = rule_boundaries.members(adjust.StageShell), rule_script.methods(rules.StageOps)
        self.assertEqual(set(shell), set(declared))
        for name in declared:
            with self.subTest(name):
                self.assertEqual(parameters(shell[name]), parameters(declared[name]))

    def test_only_listed_shell_methods_print(self):
        found = [m for m in rule_boundaries.shell_methods("StageShell") if m.name != "say"]
        self.assertFalse([m.name for m in found if rule_boundaries.emits(m)])
        self.assertEqual(rule_boundaries.printing_methods(found), {"abandon", "create_replacement", "create_stage", "stop_attempt"})


if __name__ == "__main__":
    unittest.main()
