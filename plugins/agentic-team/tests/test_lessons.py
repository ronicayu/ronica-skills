"""Tests for the lessons retro: the table of rules and enforcers, the cases and classes that `run.py lessons` reads from the recorded
rows, their statuses, and the warn period of a new check.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)

The table and the classes are pure functions (scripts/lessons.py), tested on plain data with a fixed clock. The command test builds a
temporary git repository and a temporary Taskgraph database and runs run.py and the real tg.py against them, with a `claude` that
fails when anything calls it. Nothing here starts a Claude session or reaches the network.
"""

import datetime
import zoneinfo
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
RUN = os.path.join(PLUGIN, "scripts", "run.py")
TG = os.path.join(os.path.dirname(PLUGIN), "taskgraph", "skills", "taskgraph", "scripts", "tg.py")
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))

import lessons as lsn  # noqa: E402

TODAY = datetime.date(2026, 12, 10)
HEADER = "| Class | Rule | Level | Enforcer | Proof | Since | Warn until |\n|---|---|---|---|---|---|---|\n"


def row(rid, task, kind, status="PASS", body="", author="worker", attempt=1, at="2026-12-01T10:00:00Z"):
    return {"id": rid, "task_id": task, "kind": kind, "status": status, "body": body, "author": author, "attempt": attempt, "at": at}


def task(tid, type_="task", meta=None, status="done"):
    return {"id": tid, "type": type_, "status": status, "meta": meta or {}, "title": f"t{tid}"}


def verify_failed(rid, tid, *lines, at="2026-12-01T10:00:00Z", author="verifier"):
    issues = "".join(f"Issues: {line}\n" for line in lines)
    return row(rid, tid, "verify", "ISSUES", f"Task: {tid}\nStatus: ISSUES\nVerdict: verify-failed\n{issues}", author, at=at)


def table(*lines):
    return lsn.parse_table(HEADER + "\n".join(lines) + "\n")


def compute(rows, tasks=(), tbl=None, since=None, today=TODAY, tz=lsn.UTC):
    return lsn.compute({"rows": rows, "tasks": list(tasks)}, tbl or table(), today, since, None, tz)


def by_key(result):
    return {c["key"]: c for c in result["classes"]}


class TableTest(unittest.TestCase):
    def test_a_row_is_read_with_its_kind_and_target(self):
        tbl = table("| finding:stale-ref | A changed name leaves no stale mention | check | `report.checks: python scripts/check_refs.py` | fails on #3351 | 2026-12-10 | 2026-12-24 |")
        (r,) = tbl.rows
        self.assertEqual((r["class"], r["level"], r["kind"], r["target"], r["since"], r["warn_until"]),
                         ("finding:stale-ref", "check", "report.checks", "python scripts/check_refs.py",
                          datetime.date(2026, 12, 10), datetime.date(2026, 12, 24)))
        self.assertEqual(tbl.warnings, [])

    def test_the_four_check_kinds_and_a_pipe_in_a_command(self):
        tbl = table(
            "| a:1 | r | check | report.checks_by_kind.design-doc: python x.py | p | 2026-12-01 | - |",
            "| a:2 | r | check | verify-line.code: make lint | p | 2026-12-01 | - |",
            "| a:3 | r | check | verify-skill: Lint | p | 2026-12-01 | - |",
            "| a:4 | r | check | plugin: premise-gate | p | 2026-12-01 | - |",
            r"| a:5 | r | check | report.checks: cat a \| grep b | p | 2026-12-01 | - |")
        self.assertEqual([(r["kind"], r["arg"], r["target"]) for r in tbl.rows],
                         [("report.checks_by_kind", "design-doc", "python x.py"), ("verify-line", "code", "make lint"),
                          ("verify-skill", None, "Lint"), ("plugin", None, "premise-gate"), ("report.checks", None, "cat a | grep b")])

    def test_warn_only_before_the_date_and_blocking_on_it_and_with_a_dash(self):
        tbl = table("| a:1 | r | check | report.checks: x | p | 2026-12-01 | 2026-12-11 |",
                    "| a:2 | r | check | report.checks: y | p | 2026-12-01 | 2026-12-10 |",
                    "| a:3 | r | check | report.checks: z | p | 2026-12-01 | - |",
                    "| a:4 | r | check | report.checks: w | p | 2026-12-01 |  |")
        self.assertEqual([lsn.warn_only(r, TODAY) for r in tbl.rows], [True, False, False, False])
        self.assertEqual([r["class"] for r in lsn.warn_rows(tbl, TODAY)], ["a:1"])
        self.assertTrue(lsn.warn_only(tbl.rows[1], TODAY - datetime.timedelta(days=1)))  # the day before: still warning

    def test_a_malformed_date_warns_and_counts_as_blocking(self):
        tbl = table("| a:1 | r | check | report.checks: x | p | 2026-12-01 | next week |")
        self.assertEqual(len(tbl.warnings), 1)
        self.assertIn("Warn until 'next week' is not a date", tbl.warnings[0])
        self.assertIn("blocking", tbl.warnings[0])
        self.assertFalse(lsn.warn_only(tbl.rows[0], TODAY))

    def test_a_malformed_row_is_a_warning_and_is_left_out(self):
        tbl = table("| a:1 | r | check | report.checks: x |", "| a:2 | r | magic | report.checks: x | p | - | - |",
                    "|  | r | check | report.checks: x | p | - | - |", "| a:3 | r | role | `roles/x.md` | p | 2026-12-01 | 2026-12-20 |")
        self.assertEqual([r["class"] for r in tbl.rows], ["a:3"])
        self.assertEqual(len(tbl.warnings), 4)  # three malformed rows and the Warn until of a role row
        self.assertTrue(any("expected 7 cells, found 4" in w for w in tbl.warnings))
        self.assertTrue(any("Level 'magic'" in w for w in tbl.warnings))
        self.assertTrue(any("applies to a check" in w for w in tbl.warnings))
        self.assertFalse(lsn.warn_only(tbl.rows[0], TODAY))  # a role row never warns

    def test_text_around_the_table_is_ignored_and_a_withdrawn_row_never_warns(self):
        tbl = lsn.parse_table("# Lessons\n\nsome text\n\n" + HEADER + "| a:1 | gone | withdrawn | report.checks: x | p | 2026-12-01 | 2026-12-30 |\n\nmore\n")
        self.assertEqual([r["level"] for r in tbl.rows], ["withdrawn"])
        self.assertFalse(lsn.warn_only(tbl.rows[0], TODAY))

    def test_a_missing_file_is_an_empty_table(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(lsn.load_table(root).rows, [])
            os.makedirs(os.path.join(root, ".claude", "agentic-team"))
            with open(os.path.join(root, lsn.LESSONS_FILE), "w") as fh:
                fh.write(HEADER + "| a:1 | r | check | report.checks: x | p | 2026-12-01 | 2026-12-30 |\n")
            self.assertEqual([r["class"] for r in lsn.load_table(root).rows], ["a:1"])

    def test_the_class_of_a_lesson_warn_line_is_the_longest_table_key(self):
        keys = ["finding:stale-ref", "flake:pytest a:b"]
        self.assertEqual(lsn.hit_class("lesson-warn: finding:stale-ref: python x.py: docs/a.md:1 is stale", keys), "finding:stale-ref")
        self.assertEqual(lsn.hit_class("- lesson-warn: flake:pytest a:b: pytest: Failed", keys), "flake:pytest a:b")
        self.assertEqual(lsn.hit_class("lesson-warn: finding:other: cmd: x", keys), "finding:other")
        self.assertIsNone(lsn.hit_class("flake: pytest: x", keys))


STRUCTURE = "| finding:float-money | Money has no float amount | structure | structure: src/billing/money.py::Money | `pytest tests/test_money_shape.py::test_float_amount_refused` | 2026-12-05 | - |"


class StructureRowTest(unittest.TestCase):
    def test_a_structure_row_is_read_and_is_never_warn_only(self):
        (r,) = table(STRUCTURE).rows
        self.assertEqual((r["level"], r["kind"], r["arg"], r["target"]), ("structure", "structure", None, "src/billing/money.py::Money"))
        self.assertEqual(lsn.parse_table(HEADER + STRUCTURE + "\n").warnings, [])
        self.assertEqual(lsn.enforcer_parts("`structure: src/a.py::A`"), ("structure", None, "src/a.py::A"))
        self.assertFalse(lsn.warn_only(r, TODAY))
        self.assertEqual(lsn.enforced_from(r), datetime.date(2026, 12, 5))

    def test_a_date_in_warn_until_warns_and_is_ignored(self):
        tbl = table(STRUCTURE.replace("| - |", "| 2999-01-01 |"))
        self.assertTrue(any("applies to a check, not to a structure row" in w for w in tbl.warnings))
        self.assertFalse(lsn.warn_only(tbl.rows[0], TODAY))
        self.assertEqual(lsn.warn_rows(tbl, TODAY), [])

    def test_an_empty_proof_or_a_wrong_enforcer_warns_and_the_row_still_counts(self):
        tbl = table(STRUCTURE.replace("`pytest tests/test_money_shape.py::test_float_amount_refused`", " "),
                    "| a:2 | r | structure | src/x.py | `pytest x` | 2026-12-05 | - |")
        self.assertEqual(len([w for w in tbl.warnings if "a structure row needs `structure: <path or symbol>`" in w]), 2)
        self.assertEqual(len(tbl.rows), 2)

    def test_a_case_after_since_gives_recurred(self):
        tbl = table(STRUCTURE)
        rows = [verify_failed(1, 1, "blocking[float-money]: a", at="2026-12-01T10:00:00Z"),
                verify_failed(2, 2, "blocking[float-money]: b", at="2026-12-02T10:00:00Z")]
        self.assertEqual(by_key(compute(rows, tbl=tbl))["finding:float-money"]["status"], "enforced")
        later = rows + [verify_failed(3, 3, "blocking[float-money]: c", at="2026-12-06T10:00:00Z")]
        found = by_key(compute(later, tbl=tbl))["finding:float-money"]
        self.assertEqual((found["status"], found["after"]), ("recurred", 1))
        self.assertIn("recurred (structure since 2026-12-05; 1 after)", lsn.render(compute(later, tbl=tbl)))


class CaseTest(unittest.TestCase):
    def keys(self, rows, tasks=()):
        cases, _ = lsn.collect(rows, list(tasks))
        return sorted(c["key"] for c in cases)

    def test_a_blocking_line_of_a_failed_verify_gives_its_category(self):
        rows = [verify_failed(1, 1, "blocking[stale-ref]: a.md:1 names run_old()", "blocking: plain"),
                row(2, 1, "verify", "PASS", "Verdict: test-verified\n", "verifier")]
        self.assertEqual(self.keys(rows), ["finding:stale-ref", "finding:uncategorised"])

    def test_a_manager_or_ci_verify_row_is_no_finding_and_a_revise_row_marks_the_row(self):
        rows = [verify_failed(1, 1, "blocking[test]: x", author="manager"), verify_failed(2, 1, "blocking[test]: x", author="ci"),
                verify_failed(3, 1, "blocking[test]: y"), row(4, 1, "revise", "OPEN", "Revision: 1\nFrom: verify #3\n", "manager")]
        cases, _ = lsn.collect(rows, [])
        self.assertEqual([(c["row"], c["revised"]) for c in cases], [(3, True)])

    def test_a_worker_issues_report_is_a_case_of_its_role_unless_it_is_a_timebox_stop(self):
        tasks = [task(1, meta={"role": "software-engineer"}), task(2, meta={"sessions": [{"role": "architect"}]}), task(3)]
        rows = [row(1, 1, "task", "ISSUES", "Status: ISSUES\nIssues: the build fails\n"),
                row(2, 2, "task", "ISSUES", "Status: ISSUES\nIssues: gap\n"),
                row(3, 3, "task", "ISSUES", "Status: ISSUES\nIssues: none left\nFollow-ups: split: timebox: the rest\n"),
                row(4, 1, "task", "ISSUES", "Issues: filed\n", author="manager"), row(5, 3, "task", "ISSUES", "Issues: no role\n")]
        self.assertEqual(self.keys(rows, tasks), ["issues:architect", "issues:none", "issues:software-engineer"])

    def test_flake_and_found_follow_ups_are_normalised(self):
        rows = [row(1, 1, "task", "PASS", "Follow-ups:\n- flake: pytest tests/test_e2_api.py: failed once\n- found: src/x/y.py: a bug: why\n- found: README.md: typo\n"),
                row(2, 2, "verify", "PASS", "Verdict: test-verified\nFollow-ups: flake: Pytest tests/test_e17_api.py: timeout\n", "verifier")]
        self.assertEqual(self.keys(rows), ["flake:pytest tests/test_e#_api.py", "flake:pytest tests/test_e#_api.py",
                                           "found:README.md", "found:src/x"])
        long = "flake: " + "x" * 100 + ": why"
        self.assertEqual(len(lsn.flake_key(long)), len("flake:") + 60)

    def test_deviations_group_by_their_leading_label_and_skip_findings_and_steers(self):
        body = ("Deviations:\n- adjacent: own-lint: a.py\n- scope: answer #4: b/\n- long-term right: chose X: why\n- finding F1: fixed\n"
                "- finding P0: premise held\n- steer #9: applied\n- the build was slow\n")
        self.assertEqual(self.keys([row(1, 1, "task", "PASS", body)]),
                         ["deviation:adjacent", "deviation:long-term right", "deviation:scope"])  # free prose is no class

    def test_a_wrapped_item_counts_once_and_a_found_path_groups_by_its_directory(self):
        body = ("Deviations:\n- adjacent: own-lint: a.py,\n  wrapped on a second line\n  and a third\n- scope: answer #4: b/\n"
                "Follow-ups:\n- found: apps/api/app/x.py:345: a bug\n- found: apps/web/src/y.ts: another\n- found: README.md: typo\n"
                "- found: the build is slow: why\n")
        cases, _ = lsn.collect([row(1, 1, "task", "PASS", body)], [])
        self.assertEqual(sorted((c["key"], c["line"]) for c in cases if c["key"].startswith("deviation")),
                         [("deviation:adjacent", "adjacent: own-lint: a.py, wrapped on a second line and a third"),
                          ("deviation:scope", "scope: answer #4: b/")])
        self.assertEqual(sorted(c["key"] for c in cases if c["key"].startswith("found")),
                         ["found:README.md", "found:apps/api", "found:apps/web"])
        self.assertEqual(lsn.lines_of("Issues:\nblocking: one\nblocking[test]: two\n", "Issues"), ["blocking: one", "blocking[test]: two"])

    def test_triage_steer_answer_decision_override_workflow_and_abandon_rows(self):
        rows = [row(1, 1, "triage", "DISMISSED", "Row: 3#1\nLine: flake: pytest: x\nTo: dismissed\nWhy: noise\n", "manager"),
                row(2, 1, "triage", "TASK", "Line: flake: pytest: x\n", "manager"),
                row(3, 1, "steer", "SENT", "Steer: stop doing that\nKind: redirect\n", "operator"),
                row(4, 1, "steer", "SENT", "Steer: 1 finding\nKind: finding\n", "manager"),
                row(5, 1, "answer", "ANSWERED", "Re: #2\nAnswer: use X\n", "operator"),
                row(6, 9, "decision", "OVERRIDE", "Choice: B\n", "operator"),
                row(7, 9, "decision", "DECIDED", "Choice: custom\nLabel: my own\n", "operator"),
                row(8, 9, "decision", "DECIDED", "Choice: A\n", "operator"),
                row(9, 1, "verify", "PASS", "Verdict: test-verified\nOverrides: verify-failed (result #3 by verifier)\nReason: sure\n", "manager"),
                row(10, 1, "task", "ABANDONED", "Abandoned: scope-wrong\nWhy: moved\n", "manager")]
        tasks = [task(5, meta={"workflow_record": {"overrides": [{"from": "fix", "to": "change", "by": "operator", "at": "2026-12-02T00:00:00Z"}]}})]
        self.assertEqual(self.keys(rows, tasks),
                         ["abandoned:scope-wrong", "dismissed:flake", "operator:answer", "operator:steer-redirect", "override:custom",
                          "override:decision", "override:verdict-verify-failed", "override:workflow-fix-change"])

    def test_a_lesson_warn_follow_up_is_a_hit_not_a_case(self):
        rows = [row(1, 1, "task", "PASS", "Follow-ups: lesson-warn: finding:x: cmd: first line\n"),
                row(2, 1, "verify", "PASS", "Verdict: test-verified\nFollow-ups: lesson-warn: finding:x: Lint: line\n", "verifier"),
                row(3, 1, "task", "PASS", "Follow-ups: lesson-warn: finding:x: cmd: y\n", "manager")]
        cases, hits = lsn.collect(rows, [])
        self.assertEqual((cases, [h["row"] for h in hits]), ([], [1, 2]))


class ClassTest(unittest.TestCase):
    def two(self, key_line="blocking[stale-ref]: x", tasks=(1, 2), start=1, at="2026-12-01T10:00:00Z"):
        return [verify_failed(start + i, t, key_line, at=at) for i, t in enumerate(tasks)]

    def test_one_task_twice_is_no_class_and_two_tasks_are(self):
        once = compute(self.two(tasks=(1, 1)))
        self.assertEqual((once["classes"], once["singles"]), ([], 2))
        found = compute(self.two())
        (entry,) = found["classes"]
        self.assertEqual((entry["key"], entry["signal"], entry["status"], entry["tasks"], len(entry["cases"])),
                         ("finding:stale-ref", "finding", "new", 2, 2))
        self.assertEqual(found["singles"], 0)

    def test_a_decision_counts_as_its_own_task(self):
        rows = [row(1, 8, "decision", "OVERRIDE", "Choice: A\n", "operator"), row(2, 9, "decision", "OVERRIDE", "Choice: A\n", "operator")]
        self.assertEqual([c["key"] for c in compute(rows)["classes"]], ["override:decision"])

    def test_statuses_new_enforced_recurred_declined_withdrawn(self):
        rows = self.two(at="2026-12-01T10:00:00Z")
        enforced = table("| finding:stale-ref | r | role | roles/x.md | p | 2026-12-05 | - |")
        self.assertEqual(by_key(compute(rows, tbl=enforced))["finding:stale-ref"]["status"], "enforced")
        recurred = rows + [verify_failed(9, 3, "blocking[stale-ref]: z", at="2026-12-08T10:00:00Z")]
        found = by_key(compute(recurred, tbl=enforced))["finding:stale-ref"]
        self.assertEqual((found["status"], found["after"]), ("recurred", 1))
        same_day = rows + [verify_failed(9, 3, "blocking[stale-ref]: z", at="2026-12-05T00:00:00Z")]
        self.assertEqual(by_key(compute(same_day, tbl=enforced))["finding:stale-ref"]["status"], "recurred")  # Since is inclusive
        before = rows + [verify_failed(9, 3, "blocking[stale-ref]: z", at="2026-12-04T23:59:59Z")]
        self.assertEqual(by_key(compute(before, tbl=enforced))["finding:stale-ref"]["status"], "enforced")
        card = task(20, "decision", {"lesson_class": "finding:stale-ref", "decided_choice": "C", "decided_at": "2026-12-03T00:00:00Z"})
        self.assertEqual(by_key(compute(rows, [card]))["finding:stale-ref"]["status"], "declined")
        one_new = rows + [verify_failed(9, 3, "blocking[stale-ref]: z", at="2026-12-08T10:00:00Z")]
        self.assertEqual(by_key(compute(one_new, [card]))["finding:stale-ref"]["status"], "declined")  # one new case is not two
        two_new = one_new + [verify_failed(10, 4, "blocking[stale-ref]: z", at="2026-12-09T10:00:00Z")]
        self.assertEqual(by_key(compute(two_new, [card]))["finding:stale-ref"]["status"], "new")
        answered_a = task(20, "decision", {"lesson_class": "finding:stale-ref", "decided_choice": "A", "decided_at": "2026-12-03T00:00:00Z"})
        self.assertEqual(by_key(compute(rows, [answered_a]))["finding:stale-ref"]["status"], "new")

    def test_the_boundary_day_is_00_00_in_the_project_zone(self):
        zone = zoneinfo.ZoneInfo("Asia/Singapore")  # UTC+8
        tbl = table("| finding:stale-ref | r | role | roles/x.md | p | 2026-12-05 | - |")
        for at, status in (("2026-12-04T15:59:59Z", "enforced"), ("2026-12-04T16:00:00Z", "recurred"),
                           ("2026-12-04T23:00:00Z", "recurred")):  # 23:00Z is already 07:00 on the 5th in Singapore
            with self.subTest(at=at):
                rows = self.two(at="2026-12-01T10:00:00Z") + [verify_failed(9, 3, "blocking[stale-ref]: z", at=at)]
                self.assertEqual(by_key(compute(rows, tbl=tbl, tz=zone))["finding:stale-ref"]["status"], status)
        utc = self.two(at="2026-12-01T10:00:00Z") + [verify_failed(9, 3, "blocking[stale-ref]: z", at="2026-12-04T23:00:00Z")]
        self.assertEqual(by_key(compute(utc, tbl=tbl))["finding:stale-ref"]["status"], "enforced")  # the same row in UTC: still the 4th
        found = by_key(compute(utc, tbl=tbl, tz=zone))["finding:stale-ref"]
        self.assertEqual(found["last"], "2026-12-05")  # the day of the newest case is the local day
        self.assertIn("last 2026-12-05", lsn.render(compute(utc, tbl=tbl, tz=zone)))

    def test_a_case_recorded_while_a_check_only_warned_is_no_recurrence(self):
        tbl = table("| finding:stale-ref | r | check | report.checks: x | p | 2026-11-20 | 2026-12-05 |")
        rows = self.two(at="2026-12-01T10:00:00Z")  # between Since and the day it armed
        found = by_key(compute(rows, tbl=tbl))["finding:stale-ref"]
        self.assertEqual((found["status"], found["after"]), ("enforced", 0))
        later = rows + [verify_failed(9, 3, "blocking[stale-ref]: z", at="2026-12-06T10:00:00Z")]
        found = by_key(compute(later, tbl=tbl))["finding:stale-ref"]
        self.assertEqual((found["status"], found["after"]), ("recurred", 1))
        self.assertIn("recurred (check since 2026-12-05; 1 after)", lsn.render(compute(later, tbl=tbl)))

    def test_the_newest_card_decides_declined(self):
        rows = self.two()
        old = task(20, "decision", {"lesson_class": "finding:stale-ref", "decided_choice": "C", "decided_at": "2026-12-03T00:00:00Z"})
        new = task(21, "decision", {"lesson_class": "finding:stale-ref"}, status="open")
        found = by_key(compute(rows, [old, new]))["finding:stale-ref"]
        self.assertEqual((found["status"], found["decision"]["id"]), ("new", 21))

    def test_a_withdrawn_class_is_proposed_again_only_after_two_new_cases(self):
        tbl = table("| finding:stale-ref | too noisy | withdrawn | report.checks: x | p | 2026-12-05 | - |")
        rows = self.two()
        self.assertEqual(by_key(compute(rows, tbl=tbl))["finding:stale-ref"]["status"], "withdrawn")
        later = rows + [verify_failed(9, 3, "blocking[stale-ref]: z", at="2026-12-08T10:00:00Z")]
        self.assertEqual(by_key(compute(later, tbl=tbl))["finding:stale-ref"]["status"], "withdrawn")
        again = later + [verify_failed(10, 4, "blocking[stale-ref]: z", at="2026-12-09T10:00:00Z")]
        self.assertEqual(by_key(compute(again, tbl=tbl))["finding:stale-ref"]["status"], "new")

    def test_a_row_that_matches_no_key_and_a_malformed_row_give_warnings(self):
        tbl = table("| nothing:here | r | role | x | p | 2026-12-05 | - |", "| bad | r | magic | x | p | - | - |")
        result = compute(self.two(), tbl=tbl)
        self.assertEqual(len(result["warnings"]), 2)
        self.assertTrue(any("'nothing:here' matches no recorded case" in w for w in result["warnings"]))
        self.assertTrue(any("Level 'magic'" in w for w in result["warnings"]))

    def test_the_result_does_not_depend_on_the_order_of_the_rows(self):
        rows = self.two() + [verify_failed(5, 3, "blocking[test]: a"), verify_failed(6, 4, "blocking[test]: b"), verify_failed(7, 5, "blocking[test]: c")]
        self.assertEqual(compute(rows), compute(list(reversed(rows))))
        self.assertEqual([c["key"] for c in compute(rows)["classes"]], ["finding:test", "finding:stale-ref"])  # more tasks first

    def test_since_leaves_out_older_rows(self):
        rows = self.two(at="2026-11-01T10:00:00Z") + [verify_failed(5, 3, "blocking[stale-ref]: a", at="2026-12-02T10:00:00Z")]
        since = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)
        result = compute(rows, since=since)
        self.assertEqual((result["since"], result["rows"], result["classes"], result["singles"]), ("2026-12-01", 1, [], 1))
        self.assertEqual(len(compute(rows)["classes"]), 1)

    def test_the_json_shape_and_the_text(self):
        tasks = [task(1, meta={"role": "software-engineer"}), task(2, meta={"role": "architect"})]
        rows = self.two() + [row(3, 1, "revise", "OPEN", "Revision: 1\nFrom: verify #1\n", "manager")]
        result = compute(rows, tasks, since=datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc))
        self.assertEqual(sorted(result), ["classes", "rows", "since", "singles", "tasks", "warnings"])
        (entry,) = result["classes"]
        self.assertEqual(sorted(entry), ["cases", "decision", "enforcer", "key", "last", "roles", "signal", "status", "tasks"])
        self.assertEqual(sorted(entry["cases"][0]), ["at", "attempt", "line", "revised", "row", "source", "task"])
        self.assertEqual(entry["roles"], {"architect": 1, "software-engineer": 1})
        json.dumps(result)
        text = lsn.render(result)
        self.assertIn("lessons: 3 rows of 2 tasks since 2026-11-01; 1 classes, 0 single cases", text)
        self.assertIn("class finding:stale-ref  new  2 cases, 2 tasks  roles: architect 1, software-engineer 1  last 2026-12-01", text)
        self.assertIn("  #1 a1 verify #1 (revised): blocking[stale-ref]: x", text)

    def test_enforced_and_recurred_lines_in_the_text(self):
        tbl = table("| finding:stale-ref | r | check | report.checks: x | p | 2026-12-05 | 2026-12-05 |",
                    "| finding:test | r | role | roles/x.md | p | 2026-12-05 | - |")
        rows = self.two() + [verify_failed(5, 3, "blocking[test]: a"), verify_failed(6, 4, "blocking[test]: b"),
                             verify_failed(7, 5, "blocking[stale-ref]: z", at="2026-12-08T10:00:00Z")]
        text = lsn.render(compute(rows, tbl=tbl))
        self.assertIn("class finding:stale-ref  recurred (check since 2026-12-05; 1 after)", text)
        self.assertIn("enforced: finding:test (role since 2026-12-05)", text)


class WarnPeriodTest(unittest.TestCase):
    CHECK = "| finding:stale-ref | r | check | `report.checks: python scripts/check_refs.py` | p | 2026-12-05 | 2026-12-20 |"

    def hit(self, rid, tid, attempt=1, key="finding:stale-ref", author="worker", kind="task", at="2026-12-08T10:00:00Z"):
        body = f"Follow-ups: lesson-warn: {key}: python scripts/check_refs.py: docs/a.md:1 is stale\n"
        return row(rid, tid, kind, "PASS", body, author, attempt, at)

    def test_a_class_in_its_warn_period_lists_each_hit_with_how_its_attempt_ended(self):
        rows = [self.hit(1, 1), row(2, 1, "verify", "PASS", "Verdict: test-verified\n", "verifier"),            # passed review
                self.hit(3, 2), verify_failed(4, 2, "blocking[test]: x"),                                     # failed review
                self.hit(5, 3), row(6, 3, "task", "ABANDONED", "Abandoned: failed\n", "manager"),            # abandoned
                self.hit(7, 4)]                                                                               # still open
        tasks = [task(1), task(2), task(3), task(4, status="in_progress")]
        found = by_key(compute(rows, tasks, table(self.CHECK)))["finding:stale-ref"]
        self.assertEqual(found["status"], "warn-period")
        warn = found["warn"]
        self.assertEqual((warn["until"], len(warn["hits"]), warn["passed"], warn["failed"], warn["open"]), ("2026-12-20", 4, 1, 2, 1))
        self.assertEqual([h["outcome"] for h in warn["hits"]], ["passed review", "failed review", "failed review", "open"])
        self.assertNotIn("proposal", found)  # nothing blocked, so no hit is called a false positive: the Manager judges

    def test_a_task_closed_with_a_passing_verdict_without_a_verify_row_passed_review(self):
        tasks = [task(1, meta={"attempt": 1, "verdict": "test-verified"}), task(2, meta={"attempt": 1, "verdict": "verify-failed"})]
        found = by_key(compute([self.hit(1, 1), self.hit(2, 2)], tasks, table(self.CHECK)))["finding:stale-ref"]["warn"]
        self.assertEqual([h["outcome"] for h in found["hits"]], ["passed review", "failed review"])

    def test_the_verdict_row_of_the_hit_row_itself_counts(self):
        rows = [self.hit(1, 1, kind="verify", author="verifier")]
        rows[0]["body"] = "Verdict: test-verified\n" + rows[0]["body"]
        found = by_key(compute(rows, [task(1)], table(self.CHECK)))["finding:stale-ref"]["warn"]
        self.assertEqual([h["outcome"] for h in found["hits"]], ["passed review"])

    def test_after_the_date_the_check_is_no_longer_in_the_warn_period(self):
        rows = [self.hit(1, 1)]
        late = datetime.date(2026, 12, 20)
        self.assertEqual(compute(rows, [task(1)], table(self.CHECK), today=late)["classes"], [])
        self.assertEqual(by_key(compute(rows, [task(1)], table(self.CHECK), today=late - datetime.timedelta(days=1)))["finding:stale-ref"]["status"],
                         "warn-period")

    def test_a_warn_period_row_with_no_case_and_no_hit_still_shows(self):
        found = compute([], [], table(self.CHECK))
        self.assertEqual([(c["key"], c["status"], c["cases"]) for c in found["classes"]], [("finding:stale-ref", "warn-period", [])])
        self.assertEqual(found["warnings"], ["lessons.md line 3: the row for 'finding:stale-ref' matches no recorded case"])
        text = lsn.render(found)
        self.assertIn("class finding:stale-ref  warn-period (until 2026-12-20; 0 hits: 0 passed review, 0 failed review, 0 open)", text)

    def test_no_match_warning_is_skipped_inside_a_since_window_and_for_withdrawn_and_plugin_rows(self):
        tbl = table("| a:1 | r | role | x | p | 2026-12-01 | - |", "| a:2 | r | withdrawn | x | p | 2026-12-01 | - |",
                    "| a:3 | r | plugin | plugin: gate | p | 2026-12-01 | - |")
        warnings = compute([], [], tbl)["warnings"]
        self.assertEqual(len(warnings), 1)
        self.assertIn("'a:1' matches no recorded case", warnings[0])
        self.assertEqual(compute([], [], tbl, since=datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc))["warnings"], [])

    def test_the_text_lists_the_hits(self):
        rows = [self.hit(1, 1), row(2, 1, "verify", "PASS", "Verdict: test-verified\n", "verifier")]
        text = lsn.render(compute(rows, [task(1)], table(self.CHECK)))
        self.assertIn("warn #1 a1 row #1 (passed review): lesson-warn: finding:stale-ref:", text)
        self.assertNotIn("proposal", text)

    def test_the_date_a_retro_task_writes(self):
        self.assertEqual(lsn.warn_until_text(datetime.date(2026, 12, 10), 14), "2026-12-24")
        self.assertEqual(lsn.warn_until_text(datetime.date(2026, 12, 10), 0), "-")

    def test_a_row_that_cannot_be_read_names_the_pipe_escape_and_finds_its_command(self):
        tbl = table("| finding:pipe | r | check | report.checks: grep a | wc -l | p | 2026-12-01 | 2026-12-20 |")
        self.assertEqual(tbl.rows, [])
        self.assertIn("write a `|` inside a cell as `\\|`", tbl.warnings[0])
        self.assertEqual(tbl.broken_for("grep a | wc -l")["class"], "finding:pipe")
        self.assertIsNone(tbl.broken_for("make other"))
        escaped = table(r"| finding:pipe | r | check | report.checks: grep a \| wc -l | p | 2026-12-01 | 2026-12-20 |")
        self.assertEqual((escaped.warnings, escaped.rows[0]["target"]), ([], "grep a | wc -l"))


class CommandTest(unittest.TestCase):
    """`run.py lessons` against a temporary repository, Taskgraph database and the real tg.py. The fake `claude` fails when called."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.root, self.home, self.bin = (os.path.join(self.dir, n) for n in ("repo", "home", "bin"))
        for path in (self.root, self.home, self.bin):
            os.makedirs(path)
        for args in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@example.com"],
                     ["commit", "-q", "--allow-empty", "-m", "base", "--no-gpg-sign"]):
            subprocess.run(["git", "-C", self.root, *args], check=True, capture_output=True)
        self.called = os.path.join(self.dir, "claude-called")
        with open(os.path.join(self.bin, "claude"), "w") as fh:
            fh.write(f"#!/bin/sh\necho called >> {self.called}\nexit 1\n")
        os.chmod(os.path.join(self.bin, "claude"), 0o755)
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write('[taskgraph]\nproject = "demo"\n[sessions]\ntimezone = "UTC"\n')
        self.env = {**os.environ, "HOME": self.home, "TASKGRAPH_DB": os.path.join(self.dir, "tasks.db"),
                    "PATH": self.bin + os.pathsep + os.environ.get("PATH", ""), "CLAUDE_CONFIG_DIR": os.path.join(self.home, "claude")}
        self.env.pop("TASKGRAPH_TG", None)

    def tg(self, *args, stdin=None):
        out = subprocess.run([sys.executable, TG, "--project", "demo", "--json", *args], input=stdin, capture_output=True, text=True, env=self.env)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def task(self, title, **meta):
        pairs = [f"{k}={json.dumps(v)}" for k, v in meta.items()]
        return self.tg("add", title, "--notes", "Why: x", *(["--meta", *pairs] if pairs else []))["id"]

    def result(self, tid, status, body, kind="task", by="worker", attempt=1):
        return self.tg("result", "add", str(tid), "--kind", kind, "--attempt", str(attempt), "--by", by, "--status", status,
                       "--body-file", "-", stdin=body)["id"]

    def lessons(self, *args):
        out = subprocess.run([sys.executable, RUN, "--root", self.root, "--tg", TG, *args], capture_output=True, text=True,
                             cwd=self.dir, env=self.env)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return out.stdout

    def table(self, text):
        os.makedirs(os.path.join(self.root, ".claude", "agentic-team"), exist_ok=True)
        with open(os.path.join(self.root, lsn.LESSONS_FILE), "w") as fh:
            fh.write(HEADER + text)

    def two_findings(self):
        a, b = self.task("A", role="software-engineer"), self.task("B", role="architect")
        for tid in (a, b):
            self.result(tid, "ISSUES", f"Task: {tid}\nStatus: ISSUES\nVerdict: verify-failed\nIssues: blocking[stale-ref]: docs/run.md:12 names run_old()\n",
                        kind="verify", by="verify-1-1")
        return a, b

    def test_it_reads_taskgraph_prints_the_classes_and_calls_no_model(self):
        self.two_findings()
        data = json.loads(self.lessons("--json", "lessons"))
        self.assertEqual((data["since"], data["rows"], data["tasks"], data["singles"]), (None, 2, 2, 0))
        (entry,) = data["classes"]
        self.assertEqual((entry["key"], entry["status"], entry["tasks"], entry["roles"]),
                         ("finding:stale-ref", "new", 2, {"architect": 1, "software-engineer": 1}))
        text = self.lessons("lessons")
        self.assertIn("lessons: 2 rows of 2 tasks; 1 classes, 0 single cases", text)
        self.assertIn("class finding:stale-ref  new  2 cases, 2 tasks", text)
        self.assertFalse(os.path.exists(self.called))
        self.assertFalse(os.path.exists(os.path.join(self.root, ".agentic-team", "last-retro")))

    def test_since_and_mark(self):
        self.two_findings()
        self.assertEqual(json.loads(self.lessons("--json", "lessons", "--since", "2999-01-01"))["classes"], [])
        self.assertEqual(len(json.loads(self.lessons("--json", "lessons", "--since", "2000-01-01"))["classes"]), 1)
        self.assertEqual(len(json.loads(self.lessons("--json", "lessons", "--since", "7d"))["classes"]), 1)
        self.lessons("lessons", "--mark")
        with open(os.path.join(self.root, ".agentic-team", "last-retro")) as fh:
            self.assertRegex(fh.read(), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\n$")

    def test_it_reads_the_table_and_the_cards_and_warns_about_a_bad_row(self):
        self.two_findings()
        self.table("| finding:stale-ref | r | role | roles/x.md | p | 2000-01-01 | - |\n| bogus | r | role | x | p | 2000-01-01 | - |\n")
        data = json.loads(self.lessons("--json", "lessons"))
        (entry,) = data["classes"]
        self.assertEqual((entry["status"], entry["after"]), ("recurred", 2))
        self.assertEqual(entry["enforcer"]["level"], "role")
        self.assertTrue(any("'bogus' matches no recorded case" in w for w in data["warnings"]))
        self.assertIn("warn: lessons.md line 4", self.lessons("lessons"))

    def test_a_check_row_whose_command_is_not_in_report_checks_is_a_warning(self):
        self.table("| a:1 | r | check | report.checks: make lint | p | 2000-01-01 | - |\n| a:2 | r | check | report.checks: make other | p | 2000-01-01 | - |\n"
                   "| a:3 | r | withdrawn | report.checks: make gone | p | 2000-01-01 | - |\n")
        with open(os.path.join(self.root, ".agentic-team.toml"), "a") as fh:
            fh.write('[report]\nchecks = ["make lint"]\n')
        warnings = json.loads(self.lessons("--json", "lessons"))["warnings"]
        self.assertIn("lessons.md line 4: the row for 'a:2' names `make other`, which is not in [report] checks; the check does not run", warnings)
        self.assertFalse(any("'a:1'" in w and "does not run" in w for w in warnings))
        self.assertFalse(any("'a:3'" in w and "does not run" in w for w in warnings))

    def test_a_check_in_its_warn_period_shows_its_hits(self):
        today = datetime.datetime.now(datetime.timezone.utc).date()
        until = (today + datetime.timedelta(days=5)).isoformat()
        self.table(f"| finding:stale-ref | r | check | report.checks: python x.py | p | 2000-01-01 | {until} |\n")
        tid = self.task("A", attempt=1, verdict="test-verified")
        self.result(tid, "PASS", "Task: 1\nStatus: PASS\nFollow-ups: lesson-warn: finding:stale-ref: python x.py: line one\n")
        data = json.loads(self.lessons("--json", "lessons"))
        (entry,) = data["classes"]
        self.assertEqual((entry["status"], entry["warn"]["until"], entry["warn"]["passed"]), ("warn-period", until, 1))
        self.assertNotIn("proposal", entry)


if __name__ == "__main__":
    unittest.main()
