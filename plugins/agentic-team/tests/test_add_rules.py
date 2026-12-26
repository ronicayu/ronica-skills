"""The rules of `add` (scripts/add_rules.py): links and candidates, the choice of a workflow, the tasks of an instance. No test here
starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import types
import unittest

import rule_script  # first: it puts scripts/ on the path

import add_rules as rules  # noqa: E402
import workflows as wfl  # noqa: E402

DEEP = "apps/api/src/billing"


def node(tid=1, title="Unlike", status="open", type="task", notes="", depends=(), **meta):
    return {"id": tid, "title": title, "status": status, "type": type, "notes": notes, "depends_on": list(depends), "meta": meta}


def stage(sid, after=(), kind=None, approval="auto", verify="code", scope="instance", **fields):
    values = {"role": "dev", "estimate": None, "verify_cmd": None, "acceptance": [], "optional": False, "split": False, "decides": False, **fields}
    return wfl.Stage(id=sid, type=kind or sid, verify=verify, approval=approval, scope=scope, after=list(after), path="", line=0, **values)


def workflow(name, *stages, body=""):
    wf = wfl.Workflow(name, f"{name}.md", "plugin")
    wf.stages, wf.body = list(stages), body
    return wf


def catalog(*workflows):
    return wfl.Catalog(wfl.Library(), {wf.name: wf for wf in workflows})


def rule(name="r", **fields):
    return {"name": name, **fields}


PLAIN = rules.named_pick("fix", "lighter")
MOVED = {"rule": "db", "action": "moved", "from": "fix", "to": "change", "stage": "spec"}
FORCED = {"rule": "ui", "action": "forced-with", "stage": "ux"}
MATCHED = {"rule": "any", "action": "matched"}
UNSURE = {"answers": ["fix", "unsure"], "seeds": [3, 4], "resolved": "fix", "rule": "name-over-unsure", "unsure": True, "when_unsure": "lighter"}


class CandidateTest(rule_script.Case):
    def test_two_paths_share_the_shallower_one(self):
        for a, b, shared in (("a/b", "a/b", "a/b"), ("a/b/c", "a/b", "a/b"), ("a/b", "a/b/c", "a/b"), ("a/bc", "a/b", None), ("a/b", "a/bc", None)):
            with self.subTest(a, b=b):
                self.assertEqual(rules.shared_path(a, b), shared)

    def test_a_file_has_a_known_extension(self):
        self.assertEqual([p for p in ("a/x.py", "x.md", "a/py", "a.py/b", "a.b/py", "a/x.zzz", "py") if rules.is_file_path(p)], ["a/x.py", "x.md"])

    def test_an_overlap_is_strong_for_the_same_file_or_a_deep_directory(self):
        for a, b, expected in (("a/x.py", "a/x.py", (["a/x.py"], [])), ("a/x.py", "a", ([], ["a"])), ("a/b", "a/b", ([], ["a/b"])),
                               ("a/b/c", "a/b/c", ([], ["a/b/c"])), (DEEP, DEEP + "/x.py", ([DEEP], [])), ("a", "b", ([], []))):
            with self.subTest(a, b=b):
                self.assertEqual(rules.scope_overlaps({a}, {b}), expected)

    def test_titles_share_two_words_or_three_bigrams(self):
        for a, b, shared in (("Export the billing report", "Billing export", ["billing", "export"]), ("Billing page", "Billing run", []),
                             ("Fix with update", "Fix with update", []), ("Add tax and vat", "Add tax and vat", []),
                             ("导出账单报表", "账单报表导出", ["导出", "账单", "单报", "报表"]), ("导出账单", "导出账单", ["出账", "导出", "账单"]), ("账单页", "账单", []), ("修复 实现 添加", "修复 实现 添加", [])):
            with self.subTest(a, b=b):
                self.assertEqual(sorted(rules.title_overlap(a, b)), sorted(shared))

    def found(self, *tasks, title="Something", notes="", scope=None):
        return [(c.strength, c.task["id"], c.reasons, c.weak) for c in rules.add_candidates(list(tasks), title, notes, scope)]

    def test_each_reason_has_its_strength(self):
        for task, wanted, expected in (
                (node(scope="a/x.py"), {"scope": "a/x.py"}, (4, 1, ["SCOPE overlap: a/x.py"], False)),
                (node(scope="a/b/"), {"scope": "a/b/x.py"}, (2, 1, ["SCOPE overlap (shared directory only): a/b"], True)),
                (node(scope="a/x.py a/"), {"scope": "a/x.py"}, (4, 1, ["SCOPE overlap: a/x.py", "SCOPE overlap (shared directory only): a"], False)),
                (node(notes="see #12, #7"), {"notes": "gh issue view 12 and #7"}, (3, 1, ["same #7, #12 reference"], False)),
                (node(scope="a/b/", notes="#7"), {"scope": "a/b/x.py", "notes": "#7"},
                 (3, 1, ["SCOPE overlap (shared directory only): a/b", "same #7 reference"], False)),
                (node(scope="a/x.py", notes="#7"), {"scope": "a/x.py", "notes": "#7"}, (4, 1, ["SCOPE overlap: a/x.py", "same #7 reference"], False)),
                (node(title="Billing export"), {"title": "Export billing"}, (1, 1, ["title words: billing, export"], False)),
                (node(title="Billing export", scope="a/b/"), {"title": "Export billing", "scope": "a/b/"},
                 (2, 1, ["SCOPE overlap (shared directory only): a/b", "title words: billing, export"], False)),
                (node(type="external", notes="#7", title="Billing export"), {"notes": "#7", "title": "Billing export"}, (3, 1, ["same #7 reference"], False)),
                (node(status="in_progress", notes="#7"), {"notes": "#7"}, (3, 1, ["same #7 reference"], False))):
            with self.subTest(expected):
                self.assertEqual(self.found(task, **wanted), [expected])

    def test_what_is_not_related_or_not_open_is_left_out(self):
        self.assertEqual(self.found(node(), node(2, status="done", notes="#7"), node(3, type="decision", scope="a/x.py"), notes="#7", scope="a/x.py"), [])

    def test_at_most_three_paths_and_four_words_are_named(self):
        scope = "a/1.py a/2.py a/3.py a/4.py"
        self.assertEqual(self.found(node(scope=scope), scope=scope), [(4, 1, ["SCOPE overlap: a/1.py, a/2.py, a/3.py"], False)])
        title = "alpha bravo charlie delta echoes"
        self.assertEqual(self.found(node(title=title), title=title), [(1, 1, ["title words: alpha, bravo, charlie, delta"], False)])

        scope = "a/ b/ c/ d/"
        self.assertEqual(self.found(node(scope=scope), scope=scope), [(2, 1, ["SCOPE overlap (shared directory only): a, b, c"], True)])

    def test_a_node_with_no_type_is_a_task_and_notes_may_be_absent(self):
        bare = {"id": 1, "title": "Billing export", "status": "open", "notes": None, "meta": {"scope": "a/x.py"}}
        self.assertEqual(self.found(bare, title="Export billing", notes=None, scope="a/x.py"),
                         [(4, 1, ["SCOPE overlap: a/x.py", "title words: billing, export"], False)])
        self.assertEqual(rules.candidate_detail(rules.Candidate(4, bare, ["one"], False), None), "Billing export [open]: one")

    def test_the_strongest_come_first_then_more_reasons_then_the_lower_id_and_ten_at_most(self):
        tasks = [node(3, notes="#7"), node(2, notes="#7"), node(5, notes="#7", title="Billing export"), node(9, scope="a/x.py")]
        self.assertEqual([c[1] for c in self.found(*tasks, notes="#7", scope="a/x.py", title="Billing export")], [9, 5, 2, 3])
        self.assertEqual(len(self.found(*(node(i, notes="#7") for i in range(12)), notes="#7")), 10)

    def test_a_link_reaches_what_the_task_needs_and_what_needs_it_at_any_depth(self):
        tasks = [node(1), node(2, depends=[1]), node(3, depends=[{"id": 2}]), node(4, depends=[3]), node(5)]
        self.assertEqual(rules.link_paths(tasks, [3], []), {2: 3, 1: 3})
        self.assertEqual(rules.link_paths(tasks, [], [2]), {3: 2, 4: 2})
        self.assertEqual(rules.link_paths(tasks, [2], [4]), {1: 2})

    def test_how_a_candidate_is_linked(self):
        for args, link in (((3, [3], [], None, {}), True), ((3, [], [3], None, {}), True), ((2, [3], [], None, {2: 3}), 3), ((9, [3], [], None, {2: 3}), False),
                           ((3, [], [], None, {}), None), ((3, [], [], "alone", {}), None)):
            with self.subTest(args):
                self.assertIs(rules.candidate_link(*args), link)

    def test_the_line_of_a_candidate(self):
        plain = rules.Candidate(4, node(title="Export"), ["one", "two"], False)
        for link, mark in ((None, ""), (True, "; linked"), (False, "; not linked"), (7, "; linked (via #7)"), (1, "; linked (via #1)")):
            self.assertEqual(rules.candidate_detail(plain, link), f"Export [open]: one; two{mark}")
        weak = rules.Candidate(2, node(title="Export", type="external", status="in_progress", phase="running"), ["one"], True)
        self.assertEqual(rules.candidate_detail(weak, False), "Export [external, in_progress, running]: one; weak; not linked")


class AddTest(rule_script.Case):
    def args(self, **fields):
        return types.SimpleNamespace(**{**dict.fromkeys(("notes", "type", "parent", "start", "due", "promised", "priority")), "title": "T", "meta": [],
                                        "depends": [], "blocks": [], **fields})

    def test_the_reason_of_independent(self):
        self.assertIsNone(rules.independent_reason(None, [1], []))
        self.assertEqual(rules.independent_reason(" alone ", [], []), "alone")
        self.assertEqual(self.refused(lambda: rules.independent_reason(" ", [1], [])),
                         ('--independent takes the reason: --independent "<why no task is related>"', 2))
        for links in (([1], []), ([], [1])):
            self.assertEqual(self.refused(lambda: rules.independent_reason("alone", *links))[0], "give --depends/--blocks or --independent, not both")

    def test_a_task_with_no_link_and_no_reason_is_unsettled(self):
        self.assertIs(rules.is_unsettled(False, [], [], None), True)
        for args in ((True, [], [], None), (False, [1], [], None), (False, [], [1], None), (False, [], [], "alone")):
            self.assertIs(rules.is_unsettled(*args), False)
        self.assertEqual(rules.UNSETTLED, "settle the dependencies of the new task: --depends <ids> (it needs their result or code), --blocks <ids> (they need "
                                          'it), or --independent "<why no task is related>"; the candidates above may be related')

    def test_notes_come_from_one_place(self):
        self.assertIsNone(rules.check_notes_source(None))
        self.assertEqual(self.refused(lambda: rules.check_notes_source("x"))[0], "give --notes or --notes-file, not both")

    def test_a_decision_needs_a_task_that_waits(self):
        for args in ((False, [], None), (True, [1], None), (True, [], 4)):
            self.assertIsNone(rules.check_decision_blocks(*args))
        self.assertEqual(self.refused(lambda: rules.check_decision_blocks(True, [], None))[0],
                         'a decision needs --blocks <ids>, the tasks that wait for the answer: run.py add "<question>" --type decision --meta '
                         f"decider=operator {rules.DECISION_CARD} --blocks <ids>")

    def test_the_arguments_of_tg(self):
        self.assertEqual(rules.add_arguments(self.args(), {}, None), ["add", "T"])
        self.assertEqual(rules.add_arguments(self.args(notes="n", type="task", parent=3, start="s", due="d", promised="p", priority=0, meta=["a=1"],
                                                       depends=[1, 2], blocks=[4]), {}, "alone"),
                         ["add", "T", "--notes", "n", "--type", "task", "--parent", "3", "--start", "s", "--due", "d", "--promised", "p", "--priority", "0",
                          "--meta", "a=1", 'independent="alone"', "--depends", "1", "2", "--blocks", "4"])

    def test_the_checked_fields_of_a_decision_win_over_meta(self):
        self.assertEqual(rules.add_arguments(self.args(meta=["default=A", "decider=operator"]), {"default": "B", "decide_by": "2026-01-02"}, None),
                         ["add", "T", "--due", "2026-01-02", "--meta", "decider=operator", 'default="B"', 'decide_by="2026-01-02"'])
        self.assertEqual(rules.add_arguments(self.args(due="d"), {"decide_by": "x"}, None)[:4], ["add", "T", "--due", "d"])

    def test_the_meta_that_the_stages_of_an_instance_get_from_add(self):
        pairs = [f"{k}=x" for k in ("scope", "verify", "estimate", "workflow", "workflow_record", "stage", "role", "verify_kind", "risk", "area", "scopes")]
        self.assertEqual(rules.without_keys(pairs, *rules.KEEP_ON_INSTANCE, *rules.OWN_KEYS), ["area=x", "scopes=x"])

    def test_the_added_line_names_the_links(self):
        self.assertEqual(rules.added_line("T", [], [], None), "T (no links)")
        self.assertEqual(rules.added_line("T", [1, 2], [3], None), "T (depends on #1, #2; blocks #3)")
        self.assertEqual(rules.added_line("T", [], [], "alone"), "T (independent: alone)")

    def test_what_the_owner_does(self):
        self.assertEqual(rules.answer_action([]), "answer it")
        self.assertEqual(rules.answer_action([1, 2]), "answer it; #1, #2 wait for it")


class ChoiceTest(rule_script.Case):
    def test_the_options_of_add_workflow(self):
        self.assertIsNone(rules.check_workflow_options(True, None))
        self.assertEqual(self.refused(lambda: rules.check_workflow_options(False, "decision"))[0],
                         "workflows are off; set `enabled = true` under [workflow_policy] in .agentic-team.toml to use --workflow")
        self.assertEqual(self.refused(lambda: rules.check_workflow_options(True, "task"))[0],
                         "--workflow creates tasks and decisions of its own; leave out --type")

    def test_a_broken_file_stops_the_choice(self):
        self.assertIsNone(rules.check_catalog([]))
        self.assertEqual(self.refused(lambda: rules.check_catalog(["a", "b"]))[0], "fix the workflow files first (`run.py workflows --check`):\n  a\n  b")

    def test_a_workflow_by_name(self):
        fix = workflow("fix")
        self.assertIs(rules.named_workflow(catalog(fix), "fix"), fix)
        self.assertEqual(self.refused(lambda: rules.named_workflow(catalog(fix, workflow("change")), "no"))[0],
                         "no workflow named 'no'; available workflows: change, fix")
        self.assertEqual(self.refused(lambda: rules.named_workflow(catalog(), "no"))[0], "no workflow named 'no'; available workflows: none")

    def test_the_options_of_a_pick(self):
        self.assertIsNone(rules.check_pick_options(None, 0))
        self.assertEqual(self.refused(lambda: rules.check_pick_options("fix", None))[0],
                         "--pick chooses the workflow from two answers; leave out --workflow, or leave out --pick to name it yourself")
        self.assertEqual(self.refused(lambda: rules.check_pick_options(None, None))[0],
                         "--pick needs --seed <n>, the seed of the Manager's own prompt; the subagent's prompt used n+1")

    def test_the_pick_of_the_record(self):
        self.assertEqual(PLAIN, {"answers": None, "seeds": None, "resolved": "fix", "rule": "named", "unsure": False, "when_unsure": "lighter"})
        self.assertEqual(rules.resolved_pick(["fix", "unsure"], 3, wfl.Resolution("fix", "name-over-unsure", True), "lighter"), UNSURE)

    def test_a_rule_matches_by_path_by_area_or_by_the_record(self):
        table = [rule("path", match_paths=["db/**"]), rule("area", match_area=["ui"]), rule("kept")]
        for args, names in ((({"db/x.sql"}, None), ["path"]), ((set(), "UI"), ["area"]), ((set(), None, {"kept", "gone"}), ["kept"]), ((set(), None), [])):
            with self.subTest(names):
                self.assertEqual([r["name"] for r in rules.matching_rules(table, *args)], names)
        self.assertEqual(rules.matching_rules(None, {"a"}, "x"), [])

    def test_the_highest_risk(self):
        self.assertEqual(rules.highest_risk([rule(risk="medium"), rule(), rule(risk="high"), rule(risk="low")]), "high")
        self.assertIsNone(rules.highest_risk([rule()]))

    def test_a_plan_follows_the_rules(self):
        fix = workflow("fix", stage("impl"))
        change = workflow("change", stage("spec"), stage("ux", ["spec"], optional=True), stage("impl", ["spec"]))
        found = catalog(fix, change)
        wf, plan, applied = rules.plan_with_rules(found, change, [rule("ui", require_stage="ux")], [], [])
        self.assertEqual((wf.name, [s.id for s in plan.stages], applied), ("change", ["spec", "ux", "impl"], [FORCED]))
        wf, plan, applied = rules.plan_with_rules(found, fix, [rule("db", require_stage="spec")], [], [])
        self.assertEqual((wf.name, [s.id for s in plan.stages], applied), ("change", ["spec", "impl"], [MOVED]))
        self.assertEqual(self.refused(lambda: rules.plan_with_rules(found, change, [rule("ui", require_stage="ux")], [], ["ux"]))[0],
                         "--skip ux: rule ui requires stage ux; a stage that a rule requires cannot be skipped")
        problem = "--with qa: workflow change has no stage qa; its stages are spec, ux, impl"
        self.assertEqual(self.refused(lambda: rules.plan_with_rules(found, change, [], ["qa"], []))[0], problem)
        self.assertEqual(self.refused(lambda: rules.plan_with_rules(found, fix, [rule("db", require_stage="spec")], ["qa"], []))[0],
                         f"rule db moved the work from fix to change: {problem}")

    def test_a_workflow_that_decides_is_one_stage_until_it_is_expanded(self):
        one = workflow("figure", stage("look", decides=True))
        self.assertIsNone(rules.check_decided(one, wfl.build_plan(one, [], [])))
        two = workflow("two", stage("a"), stage("b", ["a"]))
        self.assertIsNone(rules.check_decided(two, wfl.build_plan(two, [], [])))
        both = workflow("figure", stage("look", decides=True), stage("impl", ["look"]))
        self.assertEqual(self.refused(lambda: rules.check_decided(both, wfl.build_plan(both, [], [])))[0],
                         "workflow figure decides its remaining stages; run.py stage <instance> expand creates them")

    def test_the_notes_need_a_reason_and_acceptance(self):
        self.assertEqual(rules.instance_notes("Why: users.\n- [ ] one\nAcceptance: two"), ("Why: users.", ["one", "two"]))
        for notes in ("Why: users.", "- [ ] one", None):
            self.assertEqual(self.refused(lambda: rules.instance_notes(notes))[0],
                             "the notes need a sentence on why the work is needed and acceptance lines, written as `- [ ] <line>` or `Acceptance: <line>` "
                             "(a numbered list does not count): every stage task starts from them")

    def test_the_stages_need_a_scope_and_a_verify(self):
        design = stage("spec", verify="design-doc", scope="docs/{slug}.md")
        self.assertIsNone(rules.check_stage_fields([design, stage("pin", scope="t/", verify_cmd="make")], "", ""))
        self.assertIsNone(rules.check_stage_fields([stage("impl")], "a/", "make"))
        self.assertEqual(self.refused(lambda: rules.check_stage_fields([design, stage("impl")], "", "make"))[0],
                         'stage impl writes the instance SCOPE: add --meta scope="<paths it may write; paths it may not>"')
        self.assertEqual(self.refused(lambda: rules.check_stage_fields([stage("impl")], "a/", ""))[0],
                         'stage impl needs a VERIFY: add --meta verify="<exact commands or checks>"')

    def test_the_text_of_a_choice(self):
        self.assertEqual(rules.choice_text(PLAIN, []), "")
        self.assertEqual(rules.choice_text({**UNSURE, "unsure": False}, []), "; pick fix/unsure -> fix (name-over-unsure)")
        self.assertEqual(rules.choice_text(UNSURE, [MOVED, FORCED, MATCHED]),
                         "; pick fix/unsure -> fix (name-over-unsure; unsure -> lighter); rule db moved the work from fix to change (stage spec on); "
                         "rule ui forced stage ux on; rule any: matched")

    def test_the_lines_of_a_choice(self):
        self.assertEqual(rules.choice_events("fix", PLAIN, []), [])
        picked = "fix: answers fix and unsure (seeds 3, 4); resolved by name-over-unsure"
        self.assertEqual(rules.choice_events("fix", {**UNSURE, "unsure": False}, []), [("workflow-picked", picked)])
        self.assertEqual(rules.choice_events("fix", UNSURE, [MOVED, FORCED, MATCHED]),
                         [("workflow-picked", picked + "; unsure, so lighter"), ("workflow-rule", "db: moved stage spec, fix -> change"),
                          ("workflow-rule", "ui: forced-with stage ux"), ("workflow-rule", "any: matched")])

    def test_the_owner_hears_of_an_unsure_pick_and_of_a_rule_that_changed_the_work(self):
        self.assertIsNone(rules.choice_notice(5, "T", "fix", PLAIN, [MATCHED]))
        self.assertEqual(rules.choice_notice(5, "T", "fix", UNSURE, []), "Workflow of #5 T: fix; pick fix/unsure -> fix (name-over-unsure; unsure -> lighter)")
        self.assertEqual(rules.choice_notice(5, "T", "change", PLAIN, [FORCED]), "Workflow of #5 T: change; rule ui forced stage ux on")
        self.assertEqual(rules.choice_notice(5, "T", "change", PLAIN, [MOVED]),
                         "Workflow of #5 T: change; rule db moved the work from fix to change (stage spec on)")


class InstanceTest(rule_script.Case):
    def instance(self, **fields):
        return rules.Instance(**{"id": 5, "title": "Export", "scope": "src/", "verify": "make", "why": "users ask.", "acceptance": ["one", "two"],
                                 "design_dir": "docs/design", "slug": "export", "rules": [], "floors": {}, "risk": None, "passed": [], **fields})

    def test_the_level_of_an_approval_is_the_highest_asked(self):
        human = rule(approval={"spec": "human"})
        for given, rows, floors, expected in (
                ("auto", [], {}, ("auto", False)), ("manager", [], {}, ("manager", False)), ("human", [], {}, ("human", False)),
                ("auto", [], {"schema": "manager"}, ("auto", False)), ("auto", [], {"code": "manager"}, ("manager", False)),
                ("human", [], {"code": "manager"}, ("human", False)), ("manager", [rule(approval={"spec": "auto"})], {}, ("manager", False)),
                ("auto", [human], {}, ("human", False)), ("auto", [rule(approval={"design": "manager"})], {}, ("manager", False)),
                ("auto", [rule(approval={"other": "human"})], {}, ("auto", False)), ("auto", [{**human, "on_timeout": "hold"}], {}, ("human", True)),
                ("human", [rule(on_timeout="hold")], {}, ("human", False)),
                ("human", [rule(approval={"spec": "manager"}, on_timeout="hold")], {}, ("human", False)),
                ("manager", [rule(approval={"spec": "manager"}, on_timeout="hold")], {}, ("manager", False))):
            with self.subTest(given, rows=rows, floors=floors):
                self.assertEqual(rules.stage_approval(stage("spec", kind="design", approval=given), rows, floors), expected)

    def test_a_stage_id_comes_before_its_type(self):
        self.assertEqual(rules.asked_level(rule(approval={"spec": "manager", "design": "human"}), "spec", "design"), "manager")
        self.assertIsNone(rules.asked_level(rule(), "spec", None))

    def test_the_approval_decision(self):
        made = rules.approval_task("Export", "spec", [7, 8], "manager", False)
        self.assertEqual(made, ("Approve spec of Export",
                                "Approval of stage spec. The decision opens when the stage merges. Manager approval checks workflow facts only, never the work: "
                                "the stage is merged, every `decision:` follow-up of it is triaged, and a splittable stage after it is split or declined in one "
                                "line. If nobody answers by the due time, `run.py record` approves it by default. Answer: run.py stage <instance> approve spec.",
                                ["decider=manager", "approval_for=7", 'approval_stage="spec"', 'approval_level="manager"', 'approval_state="pending"',
                                 'on_timeout="approve"', 'default="approve"']))
        held = rules.approval_task("Export", "spec", [7], "human", True)
        self.assertEqual(held.notes, "Approval of stage spec. The decision opens when the stage merges. The owner decides this. It has no deadline: it waits "
                                     "until the owner answers. Answer: run.py stage <instance> approve spec.")
        self.assertEqual(held.meta[-2:], ['on_timeout="hold"', 'default="hold"'])

    def test_a_code_stage_has_the_scope_verify_and_acceptance_of_the_instance(self):
        made = rules.stage_task(workflow("fix"), stage("impl"), self.instance())
        self.assertEqual(made, ("Export — impl", "Why: users ask. (stage impl of the fix workflow, instance #5).\n- [ ] one\n- [ ] two",
                                ['stage="impl"', 'stage_origin="expand"', 'role="dev"', 'verify_kind="code"', 'scope="src/"', 'verify="make"'], "auto", False))

    def test_a_design_stage_writes_one_document_with_its_own_acceptance(self):
        spec = stage("spec", verify="design-doc", scope="{design_dir}/{slug}{other}.md", acceptance=["States the plan."])
        made = rules.stage_task(workflow("fix"), spec, self.instance())
        self.assertEqual(made.notes, "Why: users ask. (stage spec of the fix workflow, instance #5). Instance acceptance: one; two.\n- [ ] States the plan.\n"
                                     "- [ ] Covers every instance acceptance line.")
        path = "docs/design/export-spec{other}.md"
        self.assertEqual(made.meta[4:], [f'scope="{path}; do not change anything else"', f'verify="The document {path} meets every ACCEPTANCE line."'])
        spec.acceptance = ["Covers each Instance Acceptance line."]
        self.assertTrue(rules.stage_task(workflow("fix"), spec, self.instance()).notes.endswith("two.\n- [ ] Covers each Instance Acceptance line."))
        spec.verify_cmd = "check {path} {slug}"
        self.assertEqual(rules.stage_task(workflow("fix"), spec, self.instance()).meta[5], f'verify="check {path} export-spec"')
        spec.scope, spec.verify_cmd = "instance", None
        self.assertEqual(rules.stage_task(workflow("fix"), spec, self.instance()).meta[4:], ['scope="src/"', 'verify="make"'])

    def test_a_code_stage_with_a_path_keeps_the_verify_of_the_instance(self):
        self.assertEqual(rules.stage_task(workflow("fix"), stage("pin", scope="t/{slug}.py"), self.instance()).meta[4:],
                         ['scope="t/export-pin.py; do not change anything else"', 'verify="make"'])

    def test_a_stage_flagged_own_acceptance_is_judged_by_its_own_lines(self):
        pin = stage("pin", acceptance=["Fails today."], own_acceptance=True)
        self.assertEqual(rules.stage_task(workflow("fix"), pin, self.instance()).notes,
                         "Why: users ask. (stage pin of the fix workflow, instance #5). Instance acceptance: one; two.\n- [ ] Fails today.")
        for other in (stage("pin", acceptance=["Fails today."]), stage("pin", own_acceptance=True)):
            self.assertTrue(rules.stage_task(workflow("fix"), other, self.instance()).notes.endswith("#5).\n- [ ] one\n- [ ] two"))

    def test_what_a_stage_task_carries(self):
        wf = workflow("fix", body="## Stage notes\n### impl\nMind the gap.\n")
        made = rules.stage_task(wf, stage("impl", optional=True, estimate=2, approval="manager"),
                                self.instance(risk="high", passed=['area="ui"'], rules=[rule(approval={"impl": "human"}, on_timeout="hold")]))
        self.assertEqual(made.meta[1], 'stage_origin="with"')
        self.assertEqual(made.meta[6:], ['area="ui"', "estimate=2", 'risk="high"', 'workflow_notes="Mind the gap."'])
        self.assertEqual((made.level, made.hold), ("human", True))
        added = rules.stage_task(wf, stage("impl", optional=True), self.instance(floors={"code": "manager"}), "escalate", "Added late.")
        self.assertEqual((added.meta[1], added.level), ('stage_origin="escalate"', "manager"))
        self.assertTrue(added.notes.startswith("Why: users ask. (stage impl of the fix workflow, instance #5). Added late.\n"))

    def test_a_stage_waits_for_the_stages_before_it_and_their_approvals(self):
        created, decisions = {"prd": 1, "ux": 3}, {"prd": 2}
        self.assertEqual(rules.stage_depends(["prd", "ux"], created, decisions, [9]), [1, 2, 3])
        self.assertEqual(rules.stage_depends([], created, decisions, [9]), [9])

    def test_the_record_of_an_instance(self):
        plan = wfl.Plan([], {}, {"ux": "skipped"})
        entries = [rules.stage_entry(stage("impl", kind="code", split=True), 7, "auto", ["spec"])]
        self.assertEqual(entries, [{"id": "impl", "type": "code", "task": 7, "approval": "auto", "approval_id": None, "split": True, "after": ["spec"]}])
        record = rules.new_record(workflow("fix"), "abc", plan, [rule("db"), rule("ui")], PLAIN, [MATCHED], "now", "src/", "make", entries)
        self.assertEqual(record, {"workflow": "fix", "version": "abc", "optional": {"ux": "skipped"}, "rule": "db", "pick": PLAIN, "rules": [MATCHED],
                                  "picked_at": "now", "overrides": [], "adjustments": [], "ended": None, "scope": "src/", "verify": "make", "stages": entries})
        self.assertIs(record["stages"], entries)
        self.assertIsNone(rules.new_record(workflow("fix"), "abc", plan, [], PLAIN, [], "now", "", "", [])["rule"])

    def test_the_workflow_added_line(self):
        plan = wfl.Plan([], {"spec": [], "impl": ["spec"]}, {"ux": "skipped", "test": "default-skipped", "qa": "with"})
        entries = [{"id": "spec", "task": 7, "approval": "manager"}, {"id": "impl", "task": 9, "approval": "auto"}]
        self.assertEqual(rules.workflow_added("fix", "Export", plan, entries, PLAIN, [FORCED]),
                         ("fix: Export; stages spec #7, impl #9; left out: ux (--skip), test (not asked for); approvals: spec manager; rule ui forced stage ux on",
                          "run.py launch 7"))
        self.assertEqual(rules.workflow_added("fix", "Export", wfl.Plan([], {"impl": ["x"]}, {}), entries[1:], PLAIN, []), ("fix: Export; stages impl #9", None))
        both = [entries[0], {**entries[1], "approval": "human"}]
        self.assertIn("; approvals: spec manager, impl human", rules.workflow_added("fix", "Export", plan, both, PLAIN, [])[0])

    def test_the_line_after_a_failed_add(self):
        self.assertEqual(rules.add_rolled_back([1, 2], []), ("the instance was not created; removed #1, #2", None))
        self.assertEqual(rules.add_rolled_back([], ["#1 (busy)", "#2 (busy)"]),
                         ("the instance was not created; removed nothing; could not remove #1 (busy), #2 (busy)", "remove them by hand: tg rm <id>"))

    def test_the_reason_of_a_root_stage(self):
        self.assertEqual(rules.root_reason(5), "root stage of workflow instance #5")


if __name__ == "__main__":
    unittest.main()
