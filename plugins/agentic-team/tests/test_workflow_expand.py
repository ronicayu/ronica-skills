"""Tests for workflow instances: `run.py add --workflow`, the approval decisions, `run.py stage` and the relay of upstream
results into a stage brief. Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)

Each test builds a temporary git repository and a temporary Taskgraph database, and runs run.py and the real tg.py against
them. A fake `claude` lists no sessions. Nothing here starts a Claude session or reaches the network.
"""

import datetime
import json
import os
import subprocess
import sys
import unittest

from workflow_case import NOTES, PLUGIN, SHA, TG, WorkflowCase
import record_rules  # noqa: E402
import run as runner  # noqa: E402
import workflows as wfl  # noqa: E402
import runtime  # noqa: E402
import sessions  # noqa: E402
import stages as stages_module  # noqa: E402

RUN = os.path.join(PLUGIN, "scripts", "launch.py")


def stamp(delta=datetime.timedelta()):
    return (datetime.datetime.now(datetime.timezone.utc) + delta).strftime("%Y-%m-%dT%H:%M:%SZ")


class Base(WorkflowCase):
    def add(self, workflow, title="Add export", *flags, notes=NOTES, meta=("scope=src/export/", "verify=make test"), link=("--independent", "alone")):
        events = self.events("add", title, "--workflow", workflow, "--notes", notes, "--meta", *meta, *link, *flags)
        return events

    def report(self, tid, body):
        self.tg("result", "add", str(tid), "--kind", "task", "--attempt", "1", "--by", "worker", "--status", "PASS",
                "--body-file", "-", stdin=body)

    def queue(self):
        return json.loads(self.run_cmd("--json", "notify-queue").stdout)


class ExpansionTest(Base):
    def test_with_and_skip_name_optional_stages_only(self):
        self.assertIn("stage impl is required", self.refused("add", "x", "--workflow", "fix", "--with", "impl", "--independent", "a",
                                                               "--notes", NOTES, "--meta", "scope=s/", "verify=v"))
        self.assertIn("has no stage nope", self.refused("add", "x", "--workflow", "fix", "--skip", "nope", "--independent", "a",
                                                          "--notes", NOTES, "--meta", "scope=s/", "verify=v"))
        self.assertIn("both --with and --skip", self.refused("add", "x", "--workflow", "fix", "--with", "spec", "--skip", "spec",
                                                               "--independent", "a", "--notes", NOTES, "--meta", "scope=s/", "verify=v"))
        self.assertEqual(self.tg("ls"), [])

    def test_workflows_off_and_unsettled_dependencies_refuse(self):
        self.config("", enabled=False)
        self.assertIn("workflows are off", self.refused("add", "x", "--workflow", "hotfix", "--independent", "a", "--notes", NOTES,
                                                         "--meta", "scope=s/", "verify=v"))
        self.config("")
        self.assertIn("settle the dependencies", self.refused("add", "x", "--workflow", "hotfix", "--notes", NOTES,
                                                               "--meta", "scope=s/", "verify=v"))
        self.assertIn("acceptance lines", self.refused("add", "x", "--workflow", "hotfix", "--independent", "a", "--notes", "Why: a.",
                                                        "--meta", "scope=s/", "verify=v"))
        self.assertIn("no workflow named", self.refused("add", "x", "--workflow", "nope", "--independent", "a", "--notes", NOTES))
        self.assertEqual(self.tg("ls"), [])


class LinksTest(Base):
    def test_blocks_make_the_task_wait_for_the_whole_instance(self):
        later = self.tg("add", "Later", "--meta", "scope=l/")["id"]
        inst = self.instance(self.add("hotfix", link=("--blocks", str(later))))
        stages = self.stages(inst)
        self.assertEqual(self.deps(later), [inst])
        self.merge(stages["impl"])
        self.assertEqual(self.node(later)["derived_status"], "blocked")
        self.merge(stages["test"])
        self.assertEqual(self.node(later)["derived_status"], "ready")

    def test_launch_refuses_an_instance_and_a_stage_that_waits(self):
        inst = self.instance(self.add("change"))
        stages = self.stages(inst)
        self.assertIn("workflow instance", self.refused("launch", str(inst)))
        self.assertIn(f"#{stages['prd']}", self.refused("launch", str(stages["impl"])))
        self.merge(stages["prd"])
        message = self.refused("launch", str(stages["impl"]))
        self.assertIn(f"#{self.approval(inst, 'prd')} (decision)", message)
        self.events("stage", str(inst), "approve", "prd")
        self.assertNotIn("(decision)", self.run_cmd("launch", str(stages["impl"]), "--dry-run").stderr)

    def test_record_leaves_the_instance_out_of_the_unmanaged_list(self):
        events = []
        task = {"id": 5, "meta": {"workflow": "feature"}, "status": "in_progress"}
        record_rules.record_in_progress(task, None, None, events)
        self.assertEqual(events, [])
        record_rules.record_in_progress({"id": 6, "meta": {}, "status": "in_progress"}, None, None, events)
        self.assertEqual(events, [6])  # a task that run.py did not start is listed; an instance is not


class ApprovalTest(Base):
    def test_the_approval_floor_raises_a_stage_to_manager(self):
        self.project_workflow("plain", """\
            ---
            name: plain
            description: One stage.
            stages:
              - {id: impl}
            ---
            ## When to use
            Always.
            """)
        with open(os.path.join(self.root, ".agentic-team.toml"), "a") as fh:
            fh.write('approval_floor = { code = "manager" }\n')
        inst = self.instance(self.add("plain"))
        self.assertEqual(self.meta(self.approval(inst, "impl"))["approval_level"], "manager")

    def test_stage_approve_default_waits_for_the_due_time(self):
        inst = self.instance(self.add("change"))
        stages = self.stages(inst)
        self.assertIn("is not merged yet", self.refused("stage", str(inst), "approve", "prd"))
        self.merge(stages["prd"])
        self.assertIn("--default applies after it", self.refused("stage", str(inst), "approve", "prd", "--default"))
        self.tg("edit", str(self.approval(inst, "prd")), "--meta", f'due_at="{stamp(-datetime.timedelta(minutes=1))}"')
        self.events("stage", str(inst), "approve", "prd", "--default")
        self.assertEqual(self.node(self.approval(inst, "prd"))["status"], "done")
        self.assertEqual(self.events("stage", str(inst), "approve", "prd")[0]["detail"], "prd of #%d is approved already" % inst)

    def test_a_manager_approval_needs_the_decision_follow_ups_triaged(self):
        inst = self.instance(self.add("change"))
        stages = self.stages(inst)
        self.merge(stages["prd"])
        self.report(stages["prd"], "Status: PASS\nHead: " + SHA + "\nFollow-ups: decision: which format: owner call\n")
        message = self.refused("stage", str(inst), "approve", "prd")
        self.assertIn("decision follow-up", message)
        self.assertIn("is not triaged", message)
        row = message.split("--row ")[1].split(" ")[0]
        self.events("triage", str(stages["prd"]), "--row", row, "--to", "dismissed", "--why", "not needed")
        self.events("stage", str(inst), "approve", "prd")
        self.assertEqual(self.node(self.approval(inst, "prd"))["status"], "done")


class SplitTest(Base):
    def feature(self):
        inst = self.instance(self.add("feature"))
        stages = self.stages(inst)
        self.merge(stages["prd"])
        self.events("stage", str(inst), "approve", "prd", "--note", "ok")
        self.merge(stages["spec"])
        return inst, stages

    def test_parts_that_share_files_must_name_each_other_and_only_a_splittable_stage_splits(self):
        inst, stages = self.feature()
        self.events("stage", str(inst), "split", "impl", "--part", "api", "--meta", "scope=src/api/core/lexer/")
        message = self.refused("stage", str(inst), "split", "impl", "--part", "more", "--meta", "scope=src/api/core/lexer/x.py")
        self.assertIn(f"name it with --depends {stages['impl']}", message)
        self.events("stage", str(inst), "split", "impl", "--part", "more", "--meta", "scope=src/api/core/lexer/x.py", "--depends", str(stages["impl"]))
        self.assertIn("cannot be split", self.refused("stage", str(inst), "split", "test", "--part", "x", "--meta", "scope=t/"))
        self.assertIn("needs its own files", self.refused("stage", str(inst), "split", "impl", "--part", "x"))


class RelayTest(Base):
    def test_a_downstream_brief_carries_the_upstream_summary_files_head_and_the_stage_notes(self):
        inst = self.instance(self.add("change"))
        stages = self.stages(inst)
        self.report(stages["prd"], f"Status: PASS\nSummary: The export has two formats.\nHead: {SHA}\nFiles: `docs/design/add-export-prd.md`\n")
        self.merge(stages["prd"])
        self.events("stage", str(inst), "approve", "prd", "--note", "the format is csv")
        out = self.run_cmd("launch", str(stages["impl"]), "--dry-run")
        text = out.stdout
        self.assertIn(f"- Workflow: change #{inst}, stage impl (2 of 3)", text)
        self.assertIn(f"- Upstream prd #{stages['prd']}: The export has two formats.; Files: `docs/design/add-export-prd.md`; Head aaaaaaa", text)
        self.assertIn("Decision #", text)
        self.assertIn("the format is csv", text)

class RuleConfigTest(Base):
    def problems(self, text):
        self.config(text)
        import config
        return config.problems(config.load(self.root))

    def test_a_valid_rule_and_floor_pass_and_bad_ones_are_named(self):
        self.assertEqual(self.problems('''
            approval_floor = { schema = "manager" }
            [[workflow_rule]]
            name = "billing"
            match_paths = ["src/billing/**"]
            approval = { spec = "human" }
            risk = "high"
            on_timeout = "hold"
            '''), [])
        found = self.problems('''
            approval_floor = { code = "sometimes" }
            [[workflow_rule]]
            name = "Bad Name"
            risk = "extreme"
            on_timeout = "never"
            approval = { spec = "whenever" }
            colour = "red"
            ''')
        text = "\n".join(found)
        for expected in ("approval_floor must be", "name must be lowercase", "needs match_paths or match_area", "risk must be one of",
                         "on_timeout must be one of", "approval must be a table", "unknown key colour"):
            self.assertIn(expected, text)


SPLITTY = """\
    ---
    name: splitty
    description: impl splits, manager approval on impl.
    stages:
      - {id: impl, split: true, approval: manager}
      - {id: test, after: [impl]}
    ---
    ## When to use
    Always.
    """
LATER = """\
    ---
    name: later
    description: spec, then an impl that splits with a manager approval.
    stages:
      - {id: spec}
      - {id: impl, after: [spec], split: true, approval: manager}
      - {id: test, after: [impl]}
    ---
    ## When to use
    Always.
    """
WRAPPER = """\
import os, subprocess, sys
args = sys.argv[1:]
words = [a for a in args if not a.startswith("-")]
count = os.environ["WRAP_COUNT"]
if "add" in words[:3] and "result" not in words[:3]:
    n = int(open(count).read()) + 1 if os.path.exists(count) else 1
    open(count, "w").write(str(n))
    if n == int(os.environ["WRAP_FAIL_ADD"]):
        sys.stderr.write("boom\\n")
        sys.exit(1)
if "rm" in words[:3] and os.environ.get("WRAP_FAIL_RM"):
    sys.stderr.write("cannot remove\\n")
    sys.exit(1)
sys.exit(subprocess.run([sys.executable, os.environ["WRAP_TG"], *args]).returncode)
"""


class ReviewFixTest(Base):
    """The fixes of the W2 review: split approvals, locks, hold, pending decisions, rollback, orphans and small points."""

    def split_two(self, workflow="splitty"):
        self.project_workflow(workflow, SPLITTY if workflow == "splitty" else LATER)
        inst = self.instance(self.add(workflow))
        stages = self.stages(inst)
        if "spec" in stages:
            self.merge(stages["spec"])
        self.events("stage", str(inst), "split", "impl", "--part", "api", "--meta", "scope=src/api/")
        events = self.events("stage", str(inst), "split", "impl", "--part", "web", "--meta", "scope=src/web/")
        return inst, stages, next(e["task"] for e in events if e["event"] == "split")

    def test_the_approval_of_a_split_stage_opens_only_when_every_part_has_merged(self):
        inst, stages, second = self.split_two()
        dec = self.approval(inst, "impl")
        self.merge(stages["impl"])
        self.assertEqual(self.meta(dec)["approval_state"], "pending")
        self.events("record")
        self.assertEqual(self.meta(dec)["approval_state"], "pending")
        self.assertIn("is not merged yet", self.refused("stage", str(inst), "approve", "impl"))
        self.tg("edit", str(dec), "--meta", f'due_at="{stamp(-datetime.timedelta(minutes=1))}"')
        self.events("record")
        self.assertNotEqual(self.node(dec)["status"], "done")  # a stale due time on a pending approval is no default
        self.merge(second)
        self.assertEqual(self.meta(dec)["approval_state"], "open")
        self.events("stage", str(inst), "approve", "impl", "--decline-split", "nothing to split")
        self.assertEqual(self.node(dec)["status"], "done")

    def test_the_part_that_merges_last_opens_the_approval_and_a_default_waits_for_every_part(self):
        inst, stages, second = self.split_two()
        dec = self.approval(inst, "impl")
        self.merge(second)
        self.assertEqual(self.meta(dec)["approval_state"], "pending")
        self.merge(stages["impl"])
        self.assertEqual(self.meta(dec)["approval_state"], "open")

    def test_a_default_that_record_applies_is_not_applied_over_a_manual_answer(self):
        inst = self.instance(self.add("change"))
        stages = self.stages(inst)
        self.merge(stages["prd"])
        dec = self.approval(inst, "prd")
        self.tg("edit", str(dec), "--meta", f'due_at="{stamp(-datetime.timedelta(minutes=1))}"')
        real = stages_module.due_time
        env = dict(self.env)

        def answered_meanwhile(run, value, tid):
            self.tg("edit", str(tid), "--notes", "Approved by manager: checked", "--meta", 'approval_state="done"')
            self.tg("done", str(tid))
            return real(run, value, tid)

        args = runner.build_parser().parse_args(["--root", self.root, "--tg", TG, "record"])
        old_env = dict(os.environ)
        os.environ.update(env)
        stages_module.due_time = answered_meanwhile
        try:
            run = runtime.Run(args)
            snap = sessions.Snapshot(run)
            stages_module.approve_due(run, snap)
            self.assertEqual([e["event"] for e in run.events if e["event"] == "approval-due"], [])
        finally:
            stages_module.due_time = real
            os.environ.clear()
            os.environ.update(old_env)
        self.assertEqual(self.node(dec)["notes"], "Approved by manager: checked")

    def test_a_hold_rule_holds_only_the_approval_it_raised(self):
        self.config("""
            [[workflow_rule]]
            name = "a"
            match_paths = ["src/**"]
            approval = { prd = "human" }
            [[workflow_rule]]
            name = "b"
            match_area = ["billing"]
            approval = { impl = "manager" }
            on_timeout = "hold"
            """)
        inst = self.instance(self.add("change", "T", meta=("scope=src/export/", "verify=make test", "area=billing")))
        meta = self.meta(self.approval(inst, "prd"))
        self.assertEqual((meta["approval_level"], meta["on_timeout"], meta["default"]), ("human", "approve", "approve"))
        record = self.meta(inst)["workflow_record"]
        self.assertEqual(record["rule"], "a")
        self.assertEqual([r["rule"] for r in record["rules"]], ["a", "b"])

    def test_a_pending_approval_is_not_listed_as_an_open_decision(self):
        inst = self.instance(self.add("feature", "F", "--with", "ux"))
        events = self.events("record")
        self.assertEqual([e for e in events if e["event"] == "decision"], [])
        status = json.loads(self.run_cmd("--json", "status").stdout)
        self.assertEqual(status["decisions"], [])
        stages = self.stages(inst)
        self.merge(stages["prd"])
        self.assertEqual(len(json.loads(self.run_cmd("--json", "status").stdout)["decisions"]), 1)

    def test_a_failed_add_rolls_back_and_prints_no_added_lines(self):
        wrap = os.path.join(self.dir, "tgwrap.py")
        with open(wrap, "w") as fh:
            fh.write(WRAPPER)
        self.env.update(WRAP_COUNT=os.path.join(self.dir, "count"), WRAP_TG=TG, WRAP_FAIL_ADD="4")
        ext = self.tg("add", "External", "--meta", 'independent="x"')["id"]
        out = subprocess.run([sys.executable, RUN, "--root", self.root, "--tg", wrap, "add", "Add export", "--workflow", "change", "--notes",
                              NOTES, "--meta", "scope=src/export/", "verify=make test", "--blocks", str(ext)],
                             capture_output=True, text=True, cwd=self.dir, env=self.env)
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)  # the failed tg call
        self.assertIn("workflow-rollback", out.stdout)
        self.assertIn("the instance was not created; removed", out.stdout)
        self.assertNotIn("added #", out.stdout)
        self.assertEqual([t["title"] for t in self.tg("ls")], ["External"])
        self.assertEqual(self.node(ext)["depends_on"], [])

    def test_a_rollback_that_cannot_remove_says_what_is_left(self):
        wrap = os.path.join(self.dir, "tgwrap.py")
        with open(wrap, "w") as fh:
            fh.write(WRAPPER)
        self.env.update(WRAP_COUNT=os.path.join(self.dir, "count"), WRAP_TG=TG, WRAP_FAIL_ADD="3", WRAP_FAIL_RM="1")
        out = subprocess.run([sys.executable, RUN, "--root", self.root, "--tg", wrap, "add", "Add export", "--workflow", "change", "--notes",
                              NOTES, "--meta", "scope=src/export/", "verify=make test", "--independent", "alone"],
                             capture_output=True, text=True, cwd=self.dir, env=self.env)
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)  # the failed tg call
        self.assertIn("could not remove", out.stdout)
        self.assertIn("tg rm <id>", out.stdout)

    def test_an_abandoned_stage_names_what_waits_for_it_in_the_abandon_and_in_record(self):
        inst = self.instance(self.add("change"))
        stages = self.stages(inst)
        self.tg("edit", str(stages["prd"]), "--meta", "attempt=1", "sessions=[]")
        self.tg("start", str(stages["prd"]))
        events = self.events("abandon", str(stages["prd"]), "superseded", "--why", "dropped")
        line = next(e for e in events if e["event"] == "stage-orphaned")
        self.assertIn(f"#{stages['impl']}", line["detail"])
        self.assertIn(f"#{self.approval(inst, 'prd')}", line["detail"])
        self.assertIn("never start", line["detail"])
        again = [e for e in self.events("record") if e["event"] == "stage-orphaned"]
        self.assertEqual(len(again), 1)

    def test_an_abandoned_last_stage_gives_the_hint_although_nothing_waits_for_it(self):
        inst = self.instance(self.add("change"))
        test = self.stages(inst)["test"]
        self.assertEqual(self.node(test)["blocks"], [])
        self.tg("edit", str(test), "--meta", "attempt=1", "sessions=[]")
        self.tg("start", str(test))
        events = self.events("abandon", str(test), "superseded", "--why", "dropped")
        line = next(e for e in events if e["event"] == "stage-orphaned")
        self.assertIn(f"stage test of #{inst} (#{test}) was abandoned", line["detail"])
        self.assertIn(f"instance #{inst} cannot finish", line["detail"])
        self.assertNotIn("wait for it", line["detail"])
        self.assertIn(f"run.py stage {inst} replace test", line["next"])
        self.assertIn(f"run.py stage {inst} cancel --why", line["next"])
        self.assertEqual(len([e for e in self.events("record") if e["event"] == "stage-orphaned"]), 1)

    def test_a_rechoose_that_fails_midway_leaves_the_old_stages_and_says_so(self):
        inst = self.instance(self.add("change"))
        old = sorted(self.stages(inst).values())
        wrap = os.path.join(self.dir, "tgwrap.py")
        with open(wrap, "w") as fh:
            fh.write(WRAPPER)
        self.env.update(WRAP_COUNT=os.path.join(self.dir, "count"), WRAP_TG=TG, WRAP_FAIL_ADD="2")
        out = subprocess.run([sys.executable, RUN, "--root", self.root, "--tg", wrap, "stage", str(inst), "rechoose", "fix", "--by", "operator"],
                             capture_output=True, text=True, cwd=self.dir, env=self.env)
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("rechoose to fix failed; the old stages", out.stdout)
        self.assertEqual(sorted(self.stages(inst).values()), old)
        self.assertEqual(self.meta(inst)["workflow"], "change")
        kids = {t["id"] for t in self.tg("ls", "--parent", str(inst))}
        self.assertTrue(set(old) <= kids)
        self.assertEqual(len([t for t in self.tg("ls", "--parent", str(inst)) if (t.get("meta") or {}).get("stage")]), len(old))

    def test_a_due_time_without_a_zone_is_read_as_utc_and_does_not_crash_record_or_approve(self):
        inst = self.instance(self.add("change"))
        stages = self.stages(inst)
        self.merge(stages["prd"])
        dec = self.approval(inst, "prd")
        self.tg("edit", str(dec), "--meta", 'due_at="2020-01-01T00:00:00"')
        self.events("stage", str(inst), "approve", "prd", "--default")
        self.assertEqual(self.node(dec)["status"], "done")
        inst2 = self.instance(self.add("change", "Second"))
        stages2 = self.stages(inst2)
        self.merge(stages2["prd"])
        dec2 = self.approval(inst2, "prd")
        self.tg("edit", str(dec2), "--meta", 'due_at="2020-01-01T00:00:00"')
        events = self.events("record")
        self.assertTrue([e for e in events if e["event"] == "warn" and "no time zone" in e["detail"]])
        self.assertEqual(self.node(dec2)["status"], "done")

    def test_the_relay_leaves_out_an_upstream_line_with_no_fields(self):
        inst = self.instance(self.add("change"))
        stages = self.stages(inst)
        self.report(stages["prd"], "Status: PASS\n")
        self.merge(stages["prd"])
        self.events("stage", str(inst), "approve", "prd")
        text = self.run_cmd("launch", str(stages["impl"]), "--dry-run").stdout
        self.assertNotIn("- Upstream prd", text)

    def test_the_notes_check_names_what_it_accepts(self):
        refused = self.run_cmd("add", "N", "--workflow", "change", "--notes", "Why: x\n1. works\n2. also", "--meta", "scope=src/",
                               "verify=make", "--independent", "a")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("`- [ ] <line>` or `Acceptance: <line>`", refused.stderr)
        ok = self.run_cmd("add", "N", "--workflow", "change", "--notes", "Users need it.\nAcceptance: it works", "--meta", "scope=src/",
                          "verify=make", "--independent", "a")
        self.assertEqual(ok.returncode, 0, ok.stderr)

class PlanTest(unittest.TestCase):
    def test_stage_notes_cut_at_a_heading_and_at_150_words(self):
        body = "## Stage notes\n### a\none two\n### b\n" + "w " * 200 + "\n## Other\ntext\n"
        self.assertEqual(wfl.stage_notes(body, "a"), "one two")
        self.assertEqual(len(wfl.stage_notes(body, "b").split()), 150)
        self.assertEqual(wfl.stage_notes(body, "c"), "")
        self.assertEqual(wfl.stage_notes("## Steps\nx", "a"), "")

    def test_rule_matching_is_by_scope_glob_or_area(self):
        rule = {"name": "r", "match_paths": ["apps/api/billing/**", "db/migrations/*.sql"], "match_area": ["payments"]}
        self.assertTrue(wfl.rule_matches(rule, {"apps/api/billing/invoice.py"}, None))
        self.assertTrue(wfl.rule_matches(rule, {"apps/api/billing"}, None))
        self.assertTrue(wfl.rule_matches(rule, {"db/migrations/001.sql"}, None))
        self.assertFalse(wfl.rule_matches(rule, {"db/migrations/sub/001.sql"}, None))
        self.assertFalse(wfl.rule_matches(rule, {"apps/api/other.py"}, "Billing words"))
        self.assertTrue(wfl.rule_matches(rule, set(), "Payments"))


if __name__ == "__main__":
    unittest.main()
