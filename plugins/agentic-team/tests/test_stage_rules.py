"""The rules of a workflow instance's stages (scripts/stage_rules.py), with scripted answers in place of Taskgraph: no test here
starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import datetime
import unittest
import unittest.mock

import rule_boundaries
import rule_script  # first: it puts scripts/ on the path

import add_rules  # noqa: E402
import stage_rules as rules  # noqa: E402
import workflows as wfl  # noqa: E402

INST = 5
AT = "2026-01-02T03:04:05Z"


def node(tid, status="open", **fields):
    keys = {k: fields.pop(k) for k in ("title", "type", "parent", "blocks", "depends_on", "notes", "created_at", "done_at") if k in fields}
    return {"id": tid, "title": f"T{tid}", "type": "task", "status": status, "parent": INST, **keys, "meta": fields}


def task(tid, sid, status="open", **fields):
    return node(tid, status, stage=sid, **fields)


def entry(sid, tid, approval="auto", did=None, **fields):
    return {"id": sid, "type": sid, "task": tid, "approval": approval, "approval_id": did, "split": False, "after": [], **fields}


def rule(name="db", **fields):
    return {"name": name, "match_paths": ["db/**"], **fields}


def row(rid, kind="task", body="", author="w", attempt=1, tid=7):
    return {"id": rid, "kind": kind, "body": body, "author": author, "attempt": attempt, "task_id": tid}


def stage(sid, scope="instance", **fields):
    values = {"verify": "code", "approval": "auto", "optional": False, "split": False, "decides": False, **fields}
    return wfl.Stage(id=sid, type=sid, role="dev", estimate=None, scope=scope, verify_cmd=None, acceptance=[], after=[], path="", line=0, **values)


def workflow(name, *listed):
    wf = wfl.Workflow(name, f"{name}.md", "plugin")
    wf.stages = list(listed)
    return wf


class Case(rule_script.Case):
    def ops(self, *nodes, **answers):
        """The scripted `ops` of an instance whose tasks are `nodes`."""
        by_id = {n["id"]: n for n in nodes}
        if nodes:
            answers["read_task"] = by_id.__getitem__
        return rule_script.Script(node(INST), rules.StageOps, **answers)


def acts(ops):
    """The log without the reads."""
    return [call for call in ops.log if call[0] not in ("read_task", "results", "follow_ups", "now", "age_minutes")]


class InstanceTest(Case):
    def test_a_node_with_no_record_is_no_instance(self):
        self.assertEqual(rules.record_of(node(5, workflow_record={"a": 1})), {"a": 1})
        for bad in (node(5), node(5, workflow_record="x"), {"id": 5, "meta": None}):
            self.assertEqual(self.refused(lambda: rules.record_of(bad))[0], "#5 is not a workflow instance; run.py add --workflow creates one")

    def test_the_tasks_of_each_stage(self):
        a, b, c = task(1, "impl"), task(2, "impl"), task(3, "spec")
        found = rules.by_stage([a, b, c, node(4)])
        self.assertEqual(found, {"impl": [a, b], "spec": [c]})
        self.assertEqual(rules.tasks_of(found, "impl", 5), [a, b])
        self.assertEqual(self.refused(lambda: rules.tasks_of(found, "ux", 5))[0], "#5 has no stage ux; its stages are impl, spec")
        self.assertEqual(self.refused(lambda: rules.tasks_of({}, "ux", 5))[0], "#5 has no stage ux; its stages are none")

    def test_the_facts_of_a_stage(self):
        rows = [row(9, "verify", "Verdict: verify-failed", "v2", 2), row(3, "task", attempt=1), row(4, "verify", "Verdict: verify-failed", "v1"),
                row(5, "revise", author="manager"), row(16, "revise", author="manager"), row(6, "revise", author="w"), row(7, "task", attempt=2), row(8, "verify", "Verdict: check-only", "manager"),
                row(10, "verify", "Verdict: test-verified", "v3", 2), row(11, "verify", "Verdict: verify-failed", "ci"),
                row(12, "verify", "Verdict: verify-failed", "owner"), row(13, "verify", "no line", "v4", 3), row(14, "task", attempt=None), row(15, "note", "Verdict: verify-failed", attempt=8)]
        decision = node(20, "done", approval_level="human", approval_outcome="held", approved_by="operator", approval_state="done", on_timeout="hold",
                        opened_at="o", answered_at="a")
        given = task(7, "impl", "done", stage_state="s", stage_origin="with", started_at="st", approval_id=20, created_at="c", done_at="d")
        got = rules.stage_dict(given, rows, {20: decision}, lambda body: [f"seen {body[-6:]}"])
        self.assertEqual(got, {
            "id": "impl", "task": 7, "state": "s", "origin": "with", "status": "done", "created_at": "c", "done_at": "d", "started_at": "st", "attempts": 2,
            "revisions": 2, "verdicts": ["verify-failed", "verify-failed", "test-verified"], "failed": ["seen failed", "seen failed"],
            "approval": {"level": "human", "outcome": "held", "by": "operator", "state": "done", "on_timeout": "hold", "opened_at": "o", "answered_at": "a"}})

    def test_the_facts_of_a_stage_that_did_nothing_yet(self):
        got = rules.stage_dict(task(7, "impl", approval_id=20), [], {}, lambda body: ["never"])
        self.assertEqual((got["attempts"], got["revisions"], got["verdicts"], got["failed"], got["approval"]), (0, 0, [], [], None))

    def test_the_instances_since_a_time_with_their_stages(self):
        record = {"workflow": "fix"}
        tasks = [node(6, parent=None, workflow="fix", workflow_record=record, created_at="2026-01-05T00:00:00Z"),
                 node(5, parent=None, workflow="fix", workflow_record=record, created_at="2026-01-03T00:00:00Z"),
                 node(1, parent=None, workflow="fix", workflow_record=record, created_at="2026-01-01T00:00:00Z"),
                 node(2, parent=None, workflow="fix", workflow_record=record, created_at=None), node(3, workflow_record=record),
                 node(4, workflow="fix"), task(9, "test"), task(8, "impl", "done", approval_id=20), task(10, "impl", type="decision"), task(11, "impl", parent=None), node(12)]
        rows = [row(1, tid=8, attempt=3), row(2, tid=9, attempt=1), row(3, tid=8, attempt=4)]
        since = datetime.datetime(2026, 1, 3, tzinfo=datetime.timezone.utc)
        found = rules.instance_facts(tasks, rows, [node(20, approval_level="human")], since, lambda body: [])
        self.assertEqual([i["id"] for i in found], [5, 6])
        self.assertEqual([(s["task"], s["attempts"]) for s in found[0]["stages"]], [(8, 4), (9, 1)])
        self.assertEqual(found[0]["stages"][0]["approval"]["level"], "human")
        self.assertEqual({k: v for k, v in found[0].items() if k != "stages"}, {"id": 5, "title": "T5", "created_at": "2026-01-03T00:00:00Z", "record": record})
        self.assertEqual([i["id"] for i in rules.instance_facts(tasks, rows, [], None, lambda body: [])], [1, 2, 5, 6])


class DueTest(Case):
    def test_a_pending_approval_opens_when_its_stage_merged(self):
        pending = node(20, approval_state="pending")
        self.assertIs(rules.opens_now(pending, task(1, "spec", "done")), True)
        for decision, of in ((pending, task(1, "spec")), (pending, None), (node(20, approval_state="open"), task(1, "spec", "done")),
                             (node(20), task(1, "spec", "done"))):
            self.assertIs(rules.opens_now(decision, of), False)

    def test_which_approvals_take_their_default(self):
        for fields, takes in (({}, True), ({"approval_state": "pending"}, False), ({"due_at": None}, False), ({"on_timeout": "hold"}, True),
                              ({"approval_level": "human"}, True), ({"on_timeout": "hold", "approval_level": "human"}, False)):
            with self.subTest(fields):
                self.assertIs(rules.takes_default(node(20, **{"approval_state": "open", "due_at": AT, "approval_level": "manager", **fields})), takes)

    def test_a_default_applies_from_the_due_time_on(self):
        now = datetime.datetime(2026, 1, 2, tzinfo=datetime.timezone.utc)
        second = datetime.timedelta(seconds=1)
        self.assertEqual([rules.is_due(t, now) for t in (now - second, now, now + second, None)], [True, True, False, False])

    def test_the_line_of_an_applied_default(self):
        self.assertEqual(rules.default_applied(node(20, approval_level="manager", approval_stage="spec", due_at=AT)),
                         f"the manager approval of spec passed its due time {AT}; applied the default: approve")


class ApproveTest(Case):
    def approve(self, decision=None, found=None, entries=(), nodes=(), refuse=False, rows=(), labels=(), age=None, stage="spec", **options):
        decision = decision if decision is not None else self.decision()
        found = found or {"spec": [task(7, "spec", "done", approval_id=20)]}
        answers = {"now": AT} if not refuse and decision["status"] != "done" else {}
        if options.get("by", "manager") == "manager" and not options.get("default") and decision["status"] != "done" and rows is not None:
            answers["results"] = list(rows)
            if any(r["kind"] in ("task", "verify") for r in rows):
                answers["follow_ups"] = [(label, "") for label in labels]
        if age is not None:
            answers["age_minutes"] = age
        ops = self.ops(decision, *nodes, **answers)
        call = lambda: rules.approve(INST, {"stages": list(entries)}, found, rules.ApproveOptions(
            stage, options.get("by", "manager"), options.get("default", False), options.get("note"), options.get("decline_split")), ops)
        self.ops_ = ops
        return self.refused(call)[0] if refuse else (call(), acts(ops))[1]

    def decision(self, level="manager", status="open", state="open", **fields):
        return node(20, status, approval_level=level, approval_state=state, due_at=AT, **fields)

    def closed(self, text, outcome="approved", by="manager"):
        return [("close_approval", unittest.mock.ANY, text, outcome, by)]

    def test_a_stage_with_no_approval_or_no_task(self):
        ops = self.ops()
        options = rules.ApproveOptions("impl", "manager", False, None, None)
        self.assertEqual(self.refused(lambda: rules.approve(INST, {}, {"impl": [task(7, "impl")]}, options, ops))[0],
                         "stage impl of #5 has no approval to answer: its approval is auto")
        self.assertEqual(self.refused(lambda: rules.approve(INST, {}, {}, options, ops))[0], "#5 has no stage impl; its stages are none")

    def test_an_answered_approval_is_said_and_left(self):
        self.assertEqual(self.approve(self.decision(status="done"), found={"spec": [task(7, "spec", approval_id=20)]}),
                         [("say", "approved", 20, "spec of #5 is approved already")])

    def test_every_part_has_to_be_merged(self):
        found = {"spec": [task(7, "spec", "done", approval_id=20), task(8, "spec"), task(9, "spec", "in_progress")]}
        self.assertEqual(self.approve(found=found, refuse=True, rows=None),
                         "stage spec (#8, #9) is not merged yet; its approval opens when every part of it has merged")

    def test_the_manager_approves(self):
        self.assertEqual(self.approve(), [*self.closed(f"Approved by manager at {AT}."), ("say", "approved", 20, "spec of #5: approved by manager")])
        self.assertEqual(self.approve(note=" fine ")[0][2], f"Approved by manager at {AT}: fine")

    def test_the_owner_answers_a_human_approval(self):
        self.assertEqual(self.approve(self.decision("human", decider="operator"), by="operator"),
                         [*self.closed(f"Approved by operator at {AT}.", by="operator"), ("say", "approved", 20, "spec of #5: approved by operator")])
        self.assertEqual(self.approve(self.decision("human", on_timeout="hold"), by="operator")[0][3], "held")
        self.assertEqual(self.approve(self.decision(on_timeout="hold"))[0][3], "approved")
        self.assertEqual(self.approve(self.decision("human"), refuse=True, rows=None),
                         "the approval of spec is the owner's: run.py stage 5 approve spec --by operator once the owner has answered, "
                         "or --default after the due time")

    def test_the_owner_may_answer_for_the_manager_without_the_checks(self):
        self.assertEqual(self.approve(by="operator")[0],
                         ("say", "warn", 20, "--by operator answers the manager approval of spec without the triage and split checks"))

    def test_the_default_applies_after_the_due_time(self):
        self.assertEqual(self.approve(default=True, age=1), [*self.closed(f"Approved by default at {AT}: nobody answered by {AT}.", "defaulted", "run.py"),
                                                             ("say", "approved", 20, "spec of #5: approved by default")])
        self.assertEqual(self.ops_.log[1], ("age_minutes", AT))
        self.assertEqual(self.approve(default=True, age=0, refuse=True), f"the approval of spec is due {AT}; --default applies after it")
        unknown = self.decision()
        unknown["meta"]["due_at"] = None
        self.assertEqual(self.approve(unknown, default=True, age=0, refuse=True), "the approval of spec is due at an unknown time; --default applies after it")
        self.assertEqual(self.ops_.log[1], ("age_minutes", ""))

    def test_the_default_needs_an_open_approval_that_does_not_hold(self):
        self.assertEqual(self.approve(self.decision(state="pending"), default=True, refuse=True),
                         "the approval of spec is not open, so it is not due: run.py record opens it when it sees the merge")
        self.assertEqual(self.approve(self.decision("human", on_timeout="hold"), default=True, refuse=True),
                         'the approval of spec holds until the owner answers (its rule sets on_timeout = "hold"); run.py stage 5 approve spec '
                         "--by operator once the owner has")
        self.assertEqual(self.approve(self.decision("human"), default=True, age=1)[0][3], "defaulted")
        self.assertEqual(self.approve(self.decision(on_timeout="hold"), default=True, age=1)[0][3], "defaulted")

    def test_a_decision_follow_up_is_triaged_first(self):
        rows = [row(30, body="one"), row(31, "verify"), row(32, "triage", "Note\nRow: 30#2\n"), row(33, "revise", "Row: 31#2"), row(34, "triage", None)]
        self.assertEqual(self.approve(rows=rows, labels=("doc", "decision"), refuse=True),
                         "the approval of spec cannot be answered yet:\n  decision follow-up 31#2 is not triaged (run.py triage 7 --row 31#2 --to ...)")
        self.assertEqual([c for c in self.ops_.log if c[0] == "follow_ups"], [("follow_ups", "one"), ("follow_ups", "")])
        self.assertEqual(self.approve(rows=[*rows, row(35, "triage", "Row: 31#2")], labels=("doc", "decision"))[-1][1], "approved")

    def test_a_stage_after_it_that_may_be_split_is_split_or_declined(self):
        found = {"spec": [task(7, "spec", "done", approval_id=20)], "impl": [task(8, "impl")], "test": [task(9, "test")]}
        entries = [entry("impl", 8, split=True), entry("test", 9)]
        decision = self.decision(blocks=[{"id": 8}, 9, 10])
        more = {"found": found, "entries": entries, "nodes": [task(8, "impl"), task(9, "test"), node(10)]}
        self.assertEqual(self.approve(decision, refuse=True, **more),
                         'the approval of spec cannot be answered yet:\n  stage impl may be split and is not: run.py stage 5 split impl --part "<title>" '
                         '--meta scope=..., or --decline-split "<one line>"')
        self.assertEqual(self.approve(decision, decline_split=" one file ", **more),
                         [("set_meta", 8, {"split_declined": "one file"}), *self.closed(f"Approved by manager at {AT}."),
                          ("say", "approved", 20, "spec of #5: approved by manager")])

    def test_a_refused_answer_declines_no_split(self):
        found = {"spec": [task(7, "spec", "done", approval_id=20)], "impl": [task(8, "impl")]}
        self.assertIn("follow-up 30#1 is not triaged", self.approve(
            self.decision(blocks=[8]), decline_split="one file", refuse=True, rows=[row(30, body="one")], labels=("decision",),
            found=found, entries=[entry("impl", 8, split=True)], nodes=[task(8, "impl")]))
        self.assertEqual(acts(self.ops_), [])

    def test_a_waiting_stage_that_the_record_does_not_hold_asks_nothing(self):
        ops = self.ops(self.decision(blocks=[8]), task(8, "impl"), now=AT, results=[])
        rules.approve(INST, {}, {"spec": [task(7, "spec", "done", approval_id=20)]}, rules.ApproveOptions("spec", "manager", False, None, None), ops)
        self.assertEqual(acts(ops)[-1][1], "approved")

    def test_a_split_or_declined_stage_asks_nothing(self):
        given = entry("impl", 8, split=True)
        self.assertIs(rules.may_split(given, [task(8, "impl")]), True)
        for of, tasks in ((given, [task(8, "impl"), task(9, "impl", stage_part=2)]), (given, [task(8, "impl", split_declined="no")]),
                          (entry("impl", 8), [task(8, "impl")]), ({}, [])):
            self.assertIs(rules.may_split(of, tasks), False)

    def test_a_decline_with_nothing_to_decline_is_a_warning(self):
        warned = ("say", "warn", 20, "--decline-split ignored: no stage after spec may be split and is not split yet")
        self.assertEqual(self.approve(decline_split="no")[0], warned)
        self.assertEqual(self.approve(self.decision("human"), by="operator", decline_split="no")[0], warned)


class LateRuleTest(Case):
    def test_the_paths_of_an_instance_leave_out_a_skipped_stage(self):
        found = {"impl": [task(7, "impl", scope="b/x.py"), task(8, "impl", scope="c/")], "ux": [task(9, "ux", scope="d/", stage_state="skipped")], "t": [node(1)]}
        self.assertEqual(rules.instance_scope_paths({"scope": "a/; not b/"}, found), {"a", "b/x.py", "c"})

    def test_what_has_started(self):
        self.assertEqual([rules.has_started(t) for t in (node(1), node(1, attempt=1), node(1, "in_progress"), node(1, "done"))], [False, True, True, True])

    def raise_(self, given, record, found, *nodes, **answers):
        ops = self.ops(*nodes, **answers)
        return rules.raise_for_rule(given, record, found, ops), ops

    def test_a_new_approval_holds_the_stages_that_have_not_started(self):
        owner, impl = node(INST, title="Export"), [task(8, "impl", blocks=[9]), task(7, "impl", blocks=[{"id": 8}, 9, 10, 11, 20])]
        others = [task(9, "test"), task(10, "docs", attempt=1), task(11, "qa", "done")]
        record = {"stages": [entry("impl", 7)]}
        raised, ops = self.raise_(rule(approval={"impl": "manager"}), record, {"impl": [*impl, task(6, "impl", stage_state="skipped")]},
                                  owner, *impl, *others, node(20, approval_state="pending"), create_approval=20)
        self.assertEqual(raised, ([{"stage": "impl", "from": "auto", "to": "manager", "state": "created-pending"}], [], [], {"impl": [10, 11]}))
        self.assertEqual(acts(ops), [("create_approval", INST, "Export", "impl", [7, 8], "manager", False), ("set_meta", 7, {"approval_id": 20}),
                                     ("make_wait", 9, 20), ("make_wait", 9, 20),
                                     ("say", "workflow-rule", 20, "db: created the manager approval decision #20 of stage impl (pending)")])
        self.assertEqual((record["stages"][0]["approval"], record["stages"][0]["approval_id"]), ("manager", 20))

    def test_a_new_approval_of_a_merged_stage_opens(self):
        done = task(7, "impl", "done")
        for asked, timeout, hold in (("human", "hold", True), ("human", None, False), ("manager", "hold", False)):
            given = rule(approval={"impl": asked}, on_timeout=timeout)
            raised, ops = self.raise_(given, {"stages": [entry("impl", 7)]}, {"impl": [done]}, node(INST), done, node(20, approval_state="open"), create_approval=20)
            self.assertEqual(raised.approvals[0]["state"], "created-open")
            self.assertEqual((ops.log[1][-1], [c for c in ops.log if c[0] == "open_approval"]), (hold, [("open_approval", done)]))

    def test_a_stage_with_no_task_that_counts_has_nothing_to_approve(self):
        record = {"stages": [entry("ux", 7), entry("gone", 9)]}
        raised, ops = self.raise_(rule(approval={"ux": "human", "gone": "human"}), record, {"ux": [task(7, "ux", "done", stage_state="skipped")]})
        self.assertEqual((raised, ops.log), (([], [], ["ux", "gone"], {}), []))
        self.assertEqual(record["stages"][0]["approval"], "auto")

    def test_only_a_higher_level_raises(self):
        record = {"stages": [entry("impl", 7, "manager", 20), entry("spec", 8, "human", 21), entry("test", 9)]}
        raised, ops = self.raise_(rule(approval={"impl": "manager", "spec": "manager"}), record, {})
        self.assertEqual((raised, ops.log), (([], [], [], {}), []))

    def test_a_pending_approval_gets_the_level_the_timeout_and_the_notes(self):
        for asked, timeout, had, written in (("human", "hold", {}, ("hold", "hold")), ("human", None, {}, ("approve", "approve")),
                                             ("human", None, {"on_timeout": "hold", "default": "x"}, ("hold", "x")), ("manager", "hold", {}, ("approve", "approve"))):
            with self.subTest(asked, timeout=timeout, had=had):
                record = {"stages": [entry("spec", 7, did=20)]}
                raised, ops = self.raise_(rule(approval={"spec": asked}, on_timeout=timeout), record, {}, node(20, approval_state="pending", **had))
                self.assertEqual(raised.approvals, [{"stage": "spec", "from": "auto", "to": asked, "state": "pending"}])
                self.assertEqual(acts(ops), [
                    ("write_notes", 20, add_rules.approval_notes("spec", asked, timeout == "hold" and asked == "human")),
                    ("write_approval", unittest.mock.ANY, {"approval_level": asked, "on_timeout": written[0], "default": written[1]})])
                self.assertEqual(record["stages"][0]["approval"], asked)

    def test_an_open_approval_that_becomes_the_owners_is_told(self):
        record = {"stages": [entry("spec", 7, "manager", 20)]}
        ask = "answer it with run.py stage 5 approve spec --by operator (rule db raised it to human)"
        for had, default, due in (({"default": "approve", "due_at": AT}, "approve", AT), ({}, "approve", None)):
            record["stages"][0]["approval"] = "manager"
            raised, ops = self.raise_(rule(approval={"spec": "human"}), record, {}, node(20, approval_state="open", **had))
            self.assertEqual(raised.approvals, [{"stage": "spec", "from": "manager", "to": "human", "state": "open"}])
            self.assertEqual(acts(ops), [("write_approval", unittest.mock.ANY, {"approval_level": "human", "decider": "operator"}),
                                         ("ask_owner", unittest.mock.ANY, ask, default, due)])

    def test_an_open_approval_that_a_holding_rule_raises_has_no_due_time_and_takes_no_default(self):
        decision = node(20, approval_state="open", approval_level="manager", on_timeout="approve", default="approve", due_at=AT, decide_by="2026-01-01")
        _, ops = self.raise_(rule(approval={"spec": "human"}, on_timeout="hold"), {"stages": [entry("spec", 7, "manager", 20)]}, {}, decision)
        ask = "answer it with run.py stage 5 approve spec --by operator (rule db raised it to human)"
        self.assertEqual(acts(ops), [
            ("write_notes", 20, add_rules.approval_notes("spec", "human", True)),
            ("write_approval", unittest.mock.ANY, {"unset": ("due_at", "decide_by"), "approval_level": "human", "decider": "operator",
                                                   "on_timeout": "hold", "default": "hold"}),
            ("ask_owner", unittest.mock.ANY, ask, "hold", None)])

    def test_a_rule_names_a_stage_by_its_type_too(self):
        record = {"stages": [{**entry("design", 7, None, 20), "type": "spec"}]}
        raised, _ = self.raise_(rule(approval={"spec": "manager"}), record, {}, node(20, approval_state="open"))
        self.assertEqual(raised.approvals, [{"stage": "design", "from": None, "to": "manager", "state": "open"}])

    def test_an_open_approval_raised_to_the_manager_tells_no_one(self):
        _, ops = self.raise_(rule(approval={"spec": "manager"}), {"stages": [entry("spec", 7, did=20)]}, {}, node(20, approval_state="open"))
        self.assertEqual(acts(ops), [("write_approval", unittest.mock.ANY, {"approval_level": "manager"})])

    def test_an_answered_approval_is_not_raised(self):
        for decision in (node(20, "done", approval_state="open"), node(20, approval_state="skipped"), node(20)):
            record = {"stages": [entry("spec", 7, did=20)]}
            raised, ops = self.raise_(rule(approval={"spec": "human"}), record, {}, decision)
            self.assertEqual((raised, acts(ops), record["stages"][0]["approval"]), (([], [], [], {}), [], "auto"))

    def test_the_risk_goes_on_each_stage_that_has_not_started(self):
        found = {"impl": [task(1, "impl"), task(2, "impl", risk="low")], "spec": [task(3, "spec", attempt=1), task(4, "spec", "done")],
                 "test": [task(5, "test", risk="high"), task(6, "test", risk="medium")], "qa": [task(7, "qa", risk="odd")]}
        raised, ops = self.raise_(rule(risk="medium"), {}, found)
        self.assertEqual((raised.risked, ops.log), (["impl", "qa"], [("set_meta", t, {"risk": "medium"}) for t in (1, 2, 7)]))

    def test_the_lowest_risk_goes_on_a_stage_with_none(self):
        _, ops = self.raise_(rule(risk="low"), {}, {"impl": [task(1, "impl"), task(2, "impl", risk="low")]})
        self.assertEqual(ops.log, [("set_meta", 1, {"risk": "low"})])

    def test_the_way_to_a_missing_stage(self):
        listed = [entry("prd", 1), entry("impl", 2), entry("test", 3)]
        self.assertEqual(rules.missing_stage_next(5, "spec", "db", listed, {"impl": [task(2, "impl")]}),
                         "no stage has started: run.py stage 5 rechoose <workflow> --by operator re-expands it with the stage")
        found = {"prd": [task(1, "prd", "done")], "impl": [task(2, "impl")], "test": [task(3, "test")]}
        self.assertEqual(rules.missing_stage_next(5, "spec", "db", listed, found),
                         'run.py stage 5 escalate spec --before impl --rule db --why "<one line>"')
        self.assertEqual(rules.missing_stage_next(5, "spec", "db", listed[:1], found), "every stage is merged; put the missing spec stage in the report")

    def test_which_stages_take_another_in_front(self):
        self.assertIs(rules.takes_escalation([task(1, "a"), task(2, "a", "in_progress", attempt=1, phase="running")]), True)
        self.assertIs(rules.takes_escalation([]), False)
        for bad in (task(2, "a", "done"), task(2, "a", merged_at=AT), task(2, "a", "in_progress", attempt=1, phase="awaiting_merge"),
                    task(2, "a", stage_state="skipped"), task(2, "a", abandoned="superseded")):
            with self.subTest(bad):
                self.assertIs(rules.takes_escalation([task(1, "a"), bad]), False)

    def recheck(self, table, record, found, *nodes, area=None, **answers):
        ops = self.ops(*nodes, **answers)
        return rules.recheck(INST, record, found, area, table, ops), ops

    def test_a_rule_that_the_record_holds_or_that_does_not_match_changes_nothing(self):
        table = [rule(risk="high"), rule("other", match_paths=["x/**"], risk="high")]
        record = {"scope": "db/", "rules": [{"rule": "db"}]}
        new, ops = self.recheck(table, record, {"impl": [task(7, "impl")]})
        self.assertEqual((new, ops.log, record), ([], [], {"scope": "db/", "rules": [{"rule": "db"}]}))
        self.assertEqual(self.recheck(None, record, {})[0], [])

    def test_a_rule_that_asks_no_stage(self):
        record = {"scope": "a/"}
        new, ops = self.recheck([rule(match_area=["ui"], match_paths=[])], record, {}, area="ui", now=AT)
        self.assertEqual(new, [{"rule": "db", "at": AT, "action": "matched"}])
        self.assertEqual(record["rules"], new)
        self.assertEqual(ops.log[1:], [("say", "workflow-rule", 5, "db: newly matches the SCOPE or area of #5; it asks no stage", None),
                                       ("set_meta", 5, {"workflow_record": record})])

    def test_a_rule_whose_stage_is_there(self):
        for present in (entry("spec", 7), {**entry("design", 7), "type": "spec"}, {**entry("spec", 7), "type": "design"}):
            new, ops = self.recheck([rule(require_stage="spec")], {"scope": "db/", "stages": [present]}, {}, now=AT)
            self.assertEqual(new, [{"rule": "db", "at": AT, "action": "recheck-satisfied", "stage": present["id"]}])
            self.assertEqual(ops.log[1][3:], (f"db: newly matches the SCOPE or area of #5; stage {present['id']} is there", None))

    def test_a_rule_whose_stage_is_missing(self):
        new, ops = self.recheck([rule(require_stage="spec")], {"stages": [entry("impl", 7)]}, {"impl": [task(7, "impl", scope="db/")]}, now=AT)
        self.assertEqual(new, [{"rule": "db", "at": AT, "action": "recheck-missing", "stage": "spec"}])
        self.assertEqual(ops.log[1][3:], ("db: newly matches the SCOPE or area of #5; stage spec is missing",
                                          "no stage has started: run.py stage 5 rechoose <workflow> --by operator re-expands it with the stage"))

    def test_the_record_and_the_line_name_what_a_rule_raised(self):
        impl, test = task(7, "impl", blocks=[8]), task(8, "test", attempt=1)
        record = {"scope": "db/", "stages": [entry("impl", 7), entry("ux", 9)], "rules": [{"rule": "old"}]}
        new, ops = self.recheck([rule(approval={"impl": "human", "ux": "manager"}, risk="high")], record, {"impl": [impl], "test": [test]},
                                node(INST), impl, test, node(20, approval_state="pending"), create_approval=20, now=AT)
        self.assertEqual(new, [{"rule": "db", "at": AT, "action": "matched", "started_without": {"impl": [8]}, "risk": {"to": "high", "stages": ["impl"]},
                                "raised": [{"stage": "impl", "from": "auto", "to": "human", "state": "created-pending"}]}])
        self.assertEqual(record["rules"], [{"rule": "old"}, *new])
        self.assertEqual(ops.log[-2][3], "db: newly matches the SCOPE or area of #5; it asks no stage; raised impl auto -> human; risk high on impl; "
                                         "ux has no approval decision to raise (auto); #8 already started and run without the new approval of impl")


    def test_the_line_lists_every_stage(self):
        raised = rules.Raised([{"stage": s, "from": "auto", "to": "human"} for s in "ab"], ["c", "d"], ["e", "f"], {"g": [1, 2], "h": [3]})
        self.assertEqual(rules.raised_text(rule(risk="high"), raised),
                         "; raised a auto -> human, b auto -> human; risk high on c, d; e, f has no approval decision to raise (auto); "
                         "#1, #2 already started and run without the new approval of g; #3 already started and run without the new approval of h")


class RechooseTest(Case):
    def test_paths_go_before_the_first_marker(self):
        for scope, extra, merged in (("a/", {"a"}, "a/"), ("a/", {"b", "c/x.py"}, "a/ b/ c/x.py"), ("", {"b"}, "b/"), ("a/; not c/", {"b"}, "a/ b/; not c/"),
                                     ("a/ do not change c/", {"b"}, "a/ b/ do not change c/"), ("a/；不改 c/", {"b"}, "a/ b/；不改 c/"), ("a/", set(), "a/")):
            with self.subTest(scope):
                self.assertEqual(rules.merge_scope(scope, extra), merged)

    def test_no_stage_may_have_started(self):
        self.assertIsNone(rules.check_not_started({"spec": [task(6, "spec")]}))
        for started in (task(7, "impl", attempt=1), task(7, "impl", "done")):
            self.assertEqual(self.refused(lambda: rules.check_not_started({"spec": [task(6, "spec")], "impl": [started]}))[0],
                             "stage impl (#7) has started; rechoose replaces stages only before the first attempt")

    def test_a_task_outside_that_waits_for_a_stage_stops_it(self):
        self.assertIsNone(rules.check_no_outside_waiter([task(7, "impl", blocks=[{"id": 8}]), node(8)], {7, 8}, 5))
        for child, name in ((task(7, "impl", blocks=[8, 30]), "impl"), (node(7, blocks=[30]), "a stage")):
            self.assertEqual(self.refused(lambda: rules.check_no_outside_waiter([child], {7, 8}, 5))[0],
                             f"#30 depends on {name} (#7) of #5, and rechoose removes it: move the edge to the instance first (tg dep rm 30 7; "
                             "tg dep add 30 5)")

    def test_the_children_are_read_until_the_first_refusal(self):
        read = []
        children = (read.append(n["id"]) or n for n in (node(7, blocks=[30]), node(8)))
        self.refused(lambda: rules.check_no_outside_waiter(children, {7, 8}, 5))
        self.assertEqual(read, [7])

    def test_what_the_stages_wait_for_outside(self):
        listed = [task(7, "a", depends_on=[30, {"id": 31}]), task(8, "b", depends_on=[7, 31, 32], independent="x"), task(9, "c", independent="y")]
        self.assertEqual(rules.outside_links(listed, {7, 8, 9}), ([30, 31, 32], "x"))
        self.assertEqual(rules.outside_links([task(7, "a")], {7}), ([], None))

    def test_the_scope_keeps_what_the_removed_stages_held_alone(self):
        old = workflow("feature", stage("spec", scope="docs/{slug}.md"), stage("impl"))
        found = {"spec": [task(6, "spec", scope="docs/x.md")], "impl": [task(7, "impl", scope="b/"), task(8, "impl", scope="c/", stage_part=2)]}
        self.assertEqual(rules.rechosen_scope({"scope": "a/"}, found, old), "a/ b/ c/")
        self.assertEqual(rules.rechosen_scope({}, found, None), "b/ c/ docs/x.md")
        self.assertEqual(rules.rechosen_scope({"scope": "a/"}, {"spec": [task(6, "spec", scope="d/", stage_part=1)]}, old), "a/ d/")

    def test_a_stage_needs_the_scope_and_the_verify_that_it_takes_from_the_instance(self):
        self.assertIsNone(rules.check_instance_fields([stage("impl")], "a/", "make test"))
        self.assertIsNone(rules.check_instance_fields([stage("spec", scope="docs/", verify="design-doc")], "", ""))
        self.assertEqual(self.refused(lambda: rules.check_instance_fields([stage("impl")], "", "make test"))[0],
                         "stage impl writes the instance SCOPE, and the instance has none")
        self.assertEqual(self.refused(lambda: rules.check_instance_fields([stage("impl")], "a/", ""))[0],
                         "stage impl needs a VERIFY, and the instance has none")

    def test_the_meta_that_the_new_stages_get(self):
        self.assertEqual(rules.passed_on({"workflow": "a", "workflow_record": {}, "risk": "low", "independent": "x", "stage": "s", "area": "ui", "n": 1}),
                         ['area="ui"', "n=1"])
        self.assertEqual(rules.passed_on({"stage": "s", "area": "ui", "scope": "a/"}, "scope", "verify"), ['area="ui"'])

    def test_the_record_keeps_every_rule_and_notes_the_override(self):
        record = {"workflow": "fix", "rules": [{"rule": "old"}], "scope": "a/", "picked_at": "p", "overrides": [{"from": "x"}]}
        plan, entries, app = wfl.Plan([], {}, {"ux": "with"}), [entry("spec", 9)], {"rule": "db", "action": "matched"}
        got = rules.rechosen_record(record, workflow("change"), "v2", plan, [rule()], [app], entries, "a/ b/", "operator", " because ", AT)
        self.assertEqual(got, {"workflow": "change", "rules": [{"rule": "old"}, {**app, "at": AT, "via": "rechoose"}], "scope": "a/ b/", "picked_at": "p",
                               "overrides": [{"from": "x"}, {"from": "fix", "to": "change", "by": "operator", "why": "because", "at": AT}], "version": "v2",
                               "optional": {"ux": "with"}, "rule": "db", "stages": entries})
        bare = rules.rechosen_record({}, workflow("change"), "v2", plan, [], [], [], "", "operator", None, AT)
        self.assertEqual((bare["rule"], bare["rules"], bare["overrides"][0]["why"]), (None, [], ""))

    def test_the_lines_of_a_rechoose(self):
        entries = [entry("spec", 9), entry("impl", 10)]
        self.assertEqual(rules.rechosen_line("fix", "change", "operator", entries, [{"rule": "db", "action": "matched"}]),
                         ("fix -> change by operator; stages spec #9, impl #10; rule db: matched", "run.py launch 9"))
        self.assertIsNone(rules.rechosen_line("fix", "change", "operator", [], [])[1])
        self.assertEqual(rules.rechoose_rolled_back("change", 5, [9, 8], []),
                         ("rechoose to change failed; the old stages of #5 are untouched; removed the new #9, #8", None))
        self.assertEqual(rules.rechoose_rolled_back("change", 5, [], ["#9 (busy)", "#8 (busy)"]),
                         ("rechoose to change failed; the old stages of #5 are untouched; removed the new nothing; could not remove #9 (busy), #8 (busy)",
                          "remove them by hand: tg rm <id>"))
        self.assertEqual(rules.rechoose_stuck("change", entries, ["#7 (busy)", "#6 (busy)"]),
                         ("rechoose to change made the new stages #9, #10, and could not remove the old ones: #7 (busy), #6 (busy); the record still names the "
                          "old stages", "remove the old stages by hand (tg rm <id>), or the new ones, then run rechoose again"))


class SplitTest(Case):
    def test_what_a_split_needs(self):
        given = entry("impl", 7, split=True)
        record = {"stages": [entry("spec", 6), given]}
        self.assertIs(rules.split_entry(record, "impl", "One", "a/"), given)
        for args, message in ((("spec", "One", "a/"), "stage spec cannot be split: its workflow does not set `split: true` on it"),
                              (("ux", "One", "a/"), "stage ux cannot be split: its workflow does not set `split: true` on it"),
                              (("impl", None, "a/"), 'split needs --part "<title>" and --meta scope=<the files of the part>'),
                              (("impl", " ", "a/"), 'split needs --part "<title>" and --meta scope=<the files of the part>'),
                              (("impl", "One", ""), 'a part needs its own files: add --meta scope="<paths it may write; paths it may not>"')):
            with self.subTest(args):
                self.assertEqual(self.refused(lambda: rules.split_entry(record, *args))[0], message)
        self.assertIn("cannot be split", self.refused(lambda: rules.split_entry({}, "impl", "One", "a/"))[0])

    def test_a_stage_is_split_before_its_first_attempt(self):
        for first in (task(7, "impl", attempt=1), task(7, "impl", "done")):
            self.assertEqual(self.refused(lambda: rules.check_split("impl", first, [first], "a/", []))[0],
                             "stage impl has started (#7); a stage is split before its first attempt")

    def test_parts_that_write_the_same_file_wait_for_each_other(self):
        first, second = task(7, "impl", scope="a/1.py a/2.py a/3.py a/4.py", stage_part=1), task(8, "impl", scope="b/x.py", stage_part=2)
        check = lambda scope, depends=(): rules.check_split("impl", first, [first, second], scope, list(depends))
        self.assertIsNone(check("c/x.py"))
        self.assertIsNone(check("a/"))
        self.assertIsNone(check("a/1.py", [7]))
        self.assertEqual(self.refused(lambda: check("a/4.py a/1.py a/2.py a/3.py"))[0],
                         "part 1 (#7) writes a/1.py, a/2.py, a/3.py too; name it with --depends 7 so that the two parts do not run side by side")
        self.assertEqual(self.refused(lambda: check("a/1.py b/x.py", [7]))[0],
                         "part 2 (#8) writes b/x.py too; name it with --depends 8 so that the two parts do not run side by side")
        whole = task(7, "impl", scope="a/1.py")
        self.assertIsNone(rules.check_split("impl", whole, [whole], "a/1.py", []))
        self.assertEqual(rules.split_parts([whole, second]), [second])

    def test_the_task_of_a_later_part(self):
        meta = {"role": "dev", "verify_kind": "code", "verify": "make", "estimate": 2, "risk": "low", "area": "ui", "workflow_notes": "n"}
        first = task(7, "impl", notes="Why.", depends_on=[{"id": 6}], scope="a/", approval_id=20, stage_part=1, **meta)
        self.assertEqual(rules.next_part(5, "impl", first, 2, " Page ", "b/", [9]),
                         ("Why.\nPart 2 of stage impl: Page.", [6, 9], None,
                          ['stage="impl"', 'role="dev"', 'verify_kind="code"', 'verify="make"', "estimate=2", 'risk="low"', 'area="ui"', 'workflow_notes="n"',
                           'scope="b/"', "stage_part=2", 'stage_origin="split"']))
        self.assertEqual(rules.next_part(5, "impl", first, 2, "Page", "b/", [6, 9]).depends, [6, 9])
        root = rules.next_part(5, "impl", task(7, "impl"), 3, "Page", "b/", [])
        self.assertEqual((root.notes, root.depends, root.independent), ("\nPart 3 of stage impl: Page.", [], "root stage of workflow instance #5"))
        self.assertEqual(rules.next_part(5, "impl", task(7, "impl", independent="alone"), 3, "Page", "b/", []).independent, "alone")

    def test_the_texts_of_a_split(self):
        self.assertEqual(rules.part_title("Export", "impl", " Page "), "Export — impl: Page")
        self.assertEqual(rules.split_line(5, "impl", 1, 7, " Page "), ("impl of #5: part 1 is #7: Page", 'run.py stage 5 split impl --part "<title>" --meta scope=...'))
        self.assertEqual(rules.split_line(5, "impl", 2, 8, "Page"), ("impl of #5: part 2 is #8: Page", None))

    def test_only_another_stage_waits_for_the_new_part(self):
        self.assertEqual(list(rules.later_stages([task(8, "impl"), task(9, "test"), node(20)], "impl")), [9, 20])


class OrphanTest(Case):
    def test_an_abandoned_stage_stops_its_instance(self):
        orphan = task(7, "impl", "in_progress", abandoned="superseded")
        ops = self.ops(node(INST, workflow_record={}), {**orphan, "blocks": [{"id": 8}, 9, 20]}, task(8, "test"), task(9, "qa", "done"), node(20, approval_stage="impl"))
        advice = ("run.py stage 5 replace impl (a new task for the stage, with its dependents), or run.py stage 5 cancel --why \"<one line>\" "
                  "(end the instance: skip what has not started, abandon what runs)")
        self.assertEqual(rules.orphan_note(orphan, (), ops),
                         ("stage impl of #5 (#7) was abandoned; instance #5 cannot finish, and #8 (test), #20 (approval of impl) wait for it and never start", advice))
        self.assertEqual(rules.orphan_note(orphan, (), self.ops(node(INST), orphan)), ("stage impl of #5 (#7) was abandoned; instance #5 cannot finish", advice))

    def test_no_note_for_a_task_that_is_no_orphan(self):
        orphan = task(7, "impl", abandoned="superseded")
        for given, cancelling in ((task(7, "impl"), ()), (node(7, abandoned="x"), ()), (task(7, "impl", abandoned="x", parent=None), ()), (orphan, {INST})):
            self.assertIsNone(rules.orphan_note(given, cancelling, self.ops()))
        for instance in (node(INST, "done"), node(INST, workflow_record={"ended": {"kind": "cancelled"}})):
            self.assertIsNone(rules.orphan_note(orphan, (), self.ops(instance)))


# The shell methods that call a helper that prints: it belongs to another family.
SHELL_PRINTS = {"create_approval", "open_approval"}


class BoundaryTest(unittest.TestCase):
    MODULES = ("add_rules", "stage_rules")

    def test_what_they_take_from_the_workflow_files_module_reads_no_file(self):
        functions = rule_boundaries.functions("workflows")
        for module in self.MODULES:
            taken = {alias.name for item in rule_boundaries.tree(module).body if isinstance(item, ast.ImportFrom) and item.module == "workflows" for alias in item.names}
            self.assertTrue(taken)
            for name in taken & set(functions):
                used = {item.id for item in ast.walk(functions[name]) if isinstance(item, ast.Name)}
                self.assertFalse(used & {"open", "os", "glob", "load", "file_version", "load_library", "workflow_files"}, name)

    def test_only_listed_shell_methods_print_or_decide(self):
        methods = [m for m in rule_boundaries.shell_methods("StageShell") if m.name != "say"]
        for method in methods:
            decides = any(isinstance(item, (ast.Raise, ast.If, ast.IfExp)) for item in ast.walk(method))
            self.assertFalse(rule_boundaries.emits(method) or decides, f"StageShell.{method.name} prints or decides; a rule does that")
        self.assertEqual(rule_boundaries.printing_methods(methods), SHELL_PRINTS)


if __name__ == "__main__":
    unittest.main()
