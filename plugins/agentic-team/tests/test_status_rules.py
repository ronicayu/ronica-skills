"""The rules of `status` and `notify-queue` (scripts/status_rules.py), from facts written here: no test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import datetime
import unittest
from zoneinfo import ZoneInfo

import rule_boundaries
import rule_script

import status_rules as rules  # noqa: E402

SINCE = datetime.datetime(2026, 11, 10, 8, 30, tzinfo=datetime.timezone.utc)
BEFORE, AFTER = "2026-11-10T08:29:59Z", "2026-11-10T08:30:00Z"
HEAD = "a" * 40
TOKENS = "Token counts cover each session's own transcript only, not its sub-agents; run.py cost counts them too.\n"


def task(tid=1, status="in_progress", title=None, done_at=None, **meta):
    return {"id": tid, "status": status, "title": title or f"T{tid}", "done_at": done_at, "meta": meta}


def row(kind="task", status="PASS", attempt=1, author="worker", body="", at=AFTER):
    return {"id": 1, "kind": kind, "status": status, "attempt": attempt, "author": author, "body": body, "at": at}


def started(t, rows=(), verifier=None, unclosed=False, arrived=False):
    return rules.Started(t, list(rows), verifier, unclosed, arrived)


def facts(**more):
    base = dict(project="demo", since=SINCE, brief=False, limit=5, report={}, by_id={}, done=[], closed=[], started=[], results={},
                decisions=[], free=[], waits=[], unscoped=set(), instances=[], model_changes=[], model_next="tell the owner",
                request_mark="#", record_kinds=("check", "triage"), zone_time=lambda stamp: stamp and f"<{stamp}>",
                choice_text=lambda pick, applied: f"; pick {pick.get('answers')}, {len(applied)} rules")
    return rules.StatusFacts(**{**base, **more})


class TableTest(unittest.TestCase):
    def test_a_table_escapes_its_cells_and_counts_what_it_cuts(self):
        self.assertEqual(rules.table(["A", "B"], [], 3), "None.\n")
        self.assertEqual(rules.table(["A", "B"], [("x|y", None), ("a\nb", ""), (0, "c")], 3),
                         "| A | B |\n|---|---|\n| x\\|y | — |\n| a b | — |\n| 0 | c |\n")
        self.assertEqual(rules.table(["A"], [("1",), ("2",), ("3",)], 2), "| A |\n|---|\n| 1 |\n| 2 |\n\n…and 1 more.\n")


class RowsTest(unittest.TestCase):
    def test_the_last_checkpoint_and_the_label_of_a_result(self):
        rows = [row(body="Checkpoint: one \n"), row(body="Checkpoint: two\n"), row(body=None)]
        self.assertEqual((rules.last_checkpoint(rows), rules.last_checkpoint([row()])), ("two", None))
        self.assertEqual((rules.result_label(row()), rules.result_label(row("verify", "ISSUES"))), ("PASS", "verify ISSUES"))

    def test_a_task_in_progress_is_in_one_section(self):
        body = [row(body="Checkpoint: half\n"), row("check", "OK"), row("triage", "TASK")]
        verifier = {"name": "verify-1-2", "model": "opus"}
        for name, one, key, found in (
                ("abandoned first", started(task(attempt=2, abandoned="stuck"), body, verifier, True, True), "failed",
                 ("#1", "T1", "stuck", 2, "PASS", "half")),
                ("a verifier with no result", started(task(attempt=2, started_at="t"), body, verifier, True, True), "in_flight",
                 ("#1", "T1", "verify-1-2", "opus", 2, "<t>", "PASS", "verifier verify-1-2 has filed no result; run.py record checks it")),
                ("a verdict", started(task(attempt=2, verdict="test-verified"), body, None, True, True), "verdict_not_closed",
                 ("#1", "T1", "test-verified", 2, "PASS")),
                ("a result", started(task(attempt=2, session="s"), body, None, False, True), "waiting", ("#1", "T1", "PASS", "s", "half")),
                ("a session", started(task(attempt=2, session="s", model="sonnet", started_at="t"), body), "in_flight",
                 ("#1", "T1", "s", "sonnet", 2, "<t>", "PASS", "half")),
                ("a round", started(task(attempt=2, session="s", round_from="x", round="review")), "in_flight",
                 ("#1", "T1", "s (review round)", None, 2, None, None, None)),
                ("no session yet", started(task(attempt=2)), "in_flight", ("#1", "T1", None, None, 2, None, None, None)),
                ("not managed", started({"id": 1, "title": "T1"}), "in_flight", ("#1", "T1", "not managed", None, None, None, None, None))):
            with self.subTest(name):
                self.assertEqual(rules.started_rows(facts(started=[one])),
                                 {"in_flight": [], "waiting": [], "verdict_not_closed": [], "failed": [], key: [found]})

    def test_the_tasks_done_in_the_period(self):
        done = [task(1, "done", done_at=BEFORE, attempt=9), task(2, "done", done_at=AFTER, attempt=2, tokens="5/60/7", started_at="t", verdict="v"),
                task(3, "done", done_at=AFTER), task(4, "done", attempt=9)]
        rows = {2: [row("verify", author="old", attempt=1), row("verify", author="v1", attempt=2), row("verify", author="v2", attempt=2), row(attempt=2)]}
        self.assertEqual(rules.done_since(facts(done=done, results=rows)), ([
            ("#2", "T2", "<t>", f"<{AFTER}>", "5 / 60/7", "v", "v2"), ("#3", "T3", None, f"<{AFTER}>", None, None, None)], [2]))

    def test_the_closed_tasks_that_wait_for_their_merge(self):
        wait = dict(phase="awaiting_merge", verdict_ref=HEAD, verdict="v")
        merged = task(3, "done", phase="merged", verdict_ref=HEAD, merged_at="t", pr=9)
        closed = [task(1, **wait, pr=7), task(2, **wait), merged]
        self.assertEqual(rules.awaiting_merge(closed, "!"), [("#1", "T1", HEAD, "!7", "v"), ("#2", "T2", HEAD, None, "v")])
        self.assertIs(rules.names_a_request(closed), True)
        self.assertIs(rules.names_a_request(closed[1:]), False)

    def test_an_open_decision_names_what_it_still_blocks(self):
        by_id = {1: task(1, "done"), 2: task(2, "open"), 4: task(4, "dropped")}
        self.assertEqual(rules.decision_rows([{"id": 8, "title": "Which?", "due": "d", "meta": {"decider": "owner"}, "blocks": [1, 2, 3, 4]},
                                              {"id": 9, "title": "Why?"}], by_id),
                         [("#8 Which?", "owner", "d", "#2 #3"), ("#9 Why?", None, None, "none")])

    def test_the_ready_tasks_and_those_behind_a_merge(self):
        self.assertEqual(rules.ready_rows([1, 2, 5], [(3, 4)], {1: task(1), 2: task(2)}, {2}),
                         [("#1", "T1"), ("#2", "T2 (needs refine)"), ("#5", ""), ("#3", "waits: dependency #4 not merged")])

    def test_the_follow_ups_of_worker_reports_in_the_period_by_label(self):
        lines = "Follow-ups: found: a\ndoc: b\nodd\nfound: c\n"
        results = {1: [row(body=lines), row(body=lines, at=BEFORE), row(body=lines, at=None), row("verify", body=lines), row(status="DIED", body=lines)],
                   2: [row(body="Follow-ups: doc: d\n")]}
        self.assertEqual(rules.follow_up_counts(results, SINCE), [("doc", 2), ("found", 2), ("unlabelled", 1)])


class PicksTest(unittest.TestCase):
    def instance(self, tid=7, **record):
        return task(tid, workflow="feature", workflow_record={"picked_at": AFTER, "workflow": "feature", **record})

    def picks(self, *instances):
        return rules.workflow_picks(instances, SINCE, facts().choice_text)

    def test_the_parents_of_the_stage_tasks(self):
        tasks = [{**task(1, stage="spec"), "parent": 9}, {**task(2, stage="impl"), "parent": 9}, {**task(3, stage="x"), "parent": 4},
                 {**task(4), "parent": 5}, {**task(5, stage="x"), "parent": None}, {"id": 6, "parent": 8}]
        self.assertEqual(rules.picked_parents(tasks), [4, 9])

    def test_only_a_choice_to_look_at_is_shown(self):
        unsure, over = {"unsure": True, "answers": "ab"}, {"from": "a", "to": "b", "by": "owner"}
        for name, one, text in (
                ("unsure", self.instance(pick=unsure), "pick ab, 0 rules"),
                ("moved", self.instance(rules=[{"action": "moved"}, {"action": "again"}]), "pick None, 2 rules"),
                ("forced", self.instance(rules=[{"action": "forced-with"}]), "pick None, 1 rules"),
                ("overridden", self.instance(overrides=[over, over]), "pick None, 0 rules; overridden a -> b by owner; overridden a -> b by owner"),
                ("sure", self.instance(pick={"unsure": False}, rules=[{"action": "again"}]), None),
                ("earlier", self.instance(pick=unsure, picked_at=BEFORE), None), ("no time", self.instance(pick=unsure, picked_at=None), None),
                ("a stage", {**self.instance(pick=unsure), "meta": {**self.instance(pick=unsure)["meta"], "stage": "x"}}, None),
                ("a broken record", task(7, workflow="feature", workflow_record="x"), None), ("no meta", {"id": 7}, None)):
            with self.subTest(name):
                self.assertEqual(self.picks(one), [("#7", "feature T7", text)] if text else [])


class ViewTest(unittest.TestCase):
    maxDiff = None
    OPEN = ("## In flight (0)\n\nNone.\n\n## Waiting for verification or triage (0)\n\nNone.\n\n## Verdict recorded, not closed (0)\n\nNone.\n\n"
            "## Failed or abandoned (0)\n\nNone.\n\n## Closed, awaiting merge (0)\n\nNone.\n\n## Open decisions (0)\n\nNone.\n\n")
    KEYS = ["in_flight", "waiting", "verdict_not_closed", "failed", "awaiting_merge", "decisions"]

    def test_nothing_happened(self):
        text, payload = rules.status_view(facts())
        self.assertEqual(text, "# Status: demo\n\nOverall: UNKNOWN. Since 2026-11-10 08:30 UTC: no changes.\n\n## Done since last report (0)\n\n"
                               "None.\n\n" + self.OPEN + "## Ready (0)\n\nNone.\n\n## Follow-ups by label (0)\n\nNone.\n\n"
                               "Follow-ups by label counts the lines of the worker reports filed in the period. Attempts per task done in the "
                               "period: no task done.\n" + TOKENS)
        self.assertEqual(payload, {"project": "demo", "overall": "UNKNOWN", "since": "2026-11-10T08:30:00+00:00", "changes": {}, "done": [],
                                   **{key: [] for key in self.KEYS}, "ready": [], "follow_ups": [], "attempts": {"tasks": 0, "mean": None}})
        self.assertEqual(list(payload)[4:-1], ["done", *self.KEYS, "ready", "follow_ups"])

    def test_the_report_the_attempts_the_model_changes_and_the_picks(self):
        done = [task(n, "done", done_at=AFTER, attempt=n) for n in (1, 2, 2)]
        changes = {"tasks_done": 3, "new_risks": 0, "asks": 1}
        text, payload = rules.status_view(facts(
            done=done, model_changes=["opus: a -> b"], instances=[PicksTest().instance(pick={"unsure": True, "answers": "ab"})],
            report={"overall": "amber", "changes": changes, "risks": [1, 2], "issues": [], "asks": [3]}))
        self.assertIn("Overall: AMBER. Since 2026-11-10 08:30 UTC: tasks done 3, asks 1.\n\nModel changed: opus: a -> b. Next: tell the owner.\n\n"
                      "## Done since last report (3)\n", text)
        self.assertIn("## Workflow picks and rule changes (1)\n\n| Instance | Workflow | Choice |\n|---|---|---|\n| #7 | feature T7 | pick ab, 0 rules |\n",
                      text)
        self.assertTrue(text.endswith("Attempts per task done in the period: mean 1.67 over 3 tasks.\nTaskgraph risks: 2. See `tg report`.\n"
                                      "Taskgraph asks: 1. See `tg report`.\n" + TOKENS), text[-400:])
        self.assertEqual((payload["overall"], payload["changes"], payload["model_changes"], payload["attempts"]),
                         ("AMBER", changes, ["opus: a -> b"], {"tasks": 3, "mean": 1.67}))
        self.assertEqual(payload["workflow_picks"], [{"Instance": "#7", "Workflow": "feature T7", "Choice": "pick ab, 0 rules"}])
        one, _ = rules.status_view(facts(done=done[:1]))
        self.assertIn("mean 1.00 over 1 task.", one)

    def test_the_text_cuts_the_tables_and_the_payload_does_not(self):
        started_ = [started(task(n, attempt=1)) for n in range(12)]
        text, payload = rules.status_view(facts(started=started_, limit=2, free=list(range(12))))
        self.assertIn("## In flight (12)\n\n| Task | Title | Session | Model | Attempt | Started | Last result | Checkpoint |\n", text)
        self.assertIn("…and 10 more.", text)  # in flight: the limit
        self.assertIn("| #9 | — |\n\n…and 2 more.", text)  # ready: ten rows
        self.assertEqual((len(payload["in_flight"]), len(payload["ready"])), (12, 12))

    def test_brief_shows_the_open_work_only(self):
        text, payload = rules.status_view(facts(brief=True))
        self.assertEqual(text, "# Status: demo\n\n" + self.OPEN)
        self.assertEqual(payload, {"project": "demo", **{key: [] for key in self.KEYS}})
        text, payload = rules.status_view(facts(brief=True, model_changes=["m"], closed=[task(1, phase="awaiting_merge", verdict_ref=HEAD, pr=7)],
                                                decisions=[{"id": 8, "title": "Which?"}]))
        self.assertTrue(text.startswith("# Status: demo\n\nModel changed: m. Next: tell the owner.\n\n## In flight (0)\n"), text)
        self.assertEqual((payload["model_changes"], payload["decisions"], payload["awaiting_merge"]), (
            ["m"], [{"Decision": "#8 Which?", "Decider": None, "By": None, "Blocks": "none"}],
            [{"Task": "#1", "Title": "T1", "Commit": HEAD, "Request": "#7", "Verdict": None}]))

    def test_each_section_has_its_columns(self):
        everything = facts(
            started=[started(task(1, abandoned="stuck")), started(task(2, verdict="v"), unclosed=True), started(task(3), arrived=True)],
            closed=[], done=[task(4, "done", done_at=AFTER)], free=[1], results={1: [row(body="Follow-ups: doc: a\n")]})
        payload = rules.status_view(everything)[1]
        self.assertEqual({key: list(payload[key][0]) for key in ("done", "failed", "verdict_not_closed", "waiting", "ready", "follow_ups")}, {
            "done": ["Task", "Title", "Started", "Done", "Tokens out / in", "Verdict", "Verified by"],
            "failed": ["Task", "Title", "Abandoned", "Attempt", "Last result", "Checkpoint"],
            "verdict_not_closed": ["Task", "Title", "Verdict", "Attempt", "Last result"],
            "waiting": ["Task", "Title", "Result", "Session", "Checkpoint"], "ready": ["Task", "Title"], "follow_ups": ["Label", "Lines"]})


class QueueTest(rule_script.Case):
    def check(self, add=None, do=None, clear=False, digest=False, sent=False):
        return rules.check_queue_options(add, do, clear, digest, sent)

    def test_the_options_that_do_not_go_together(self):
        one = "give one of --add, --clear and --digest"
        for options, message in (
                (dict(add=["blocked", "x"], clear=True), one), (dict(add=["blocked", "x"], digest=True), one), (dict(clear=True, digest=True), one),
                (dict(do="x"), "--do goes with --add"), (dict(do="x", clear=True), "--do goes with --add"),
                (dict(sent=True), "--sent goes with --digest"),
                (dict(add=["abandon", "x"]), "--add takes all-done or blocked; the other events are queued by the command that causes them")):
            with self.subTest(options):
                self.assertEqual(self.refused(lambda: self.check(**options))[0], message)
        for options in ({}, dict(clear=True), dict(digest=True, sent=True), dict(add=["blocked", "x"], do="y"), dict(add=["all-done", "x"])):
            with self.subTest(options):
                self.assertIsNone(self.check(**options))

    def test_what_add_says(self):
        self.assertEqual([rules.notifies_once(event) for event in ("blocked", "all-done")], [True, False])
        self.assertEqual([rules.added_text("blocked", *said) for said in ((False, False), (True, True), (True, False))], [
            "blocked is not in notifications.events, or a dry run: not queued", "queued blocked", "blocked with this line is already queued"])

    def test_the_lines_of_the_queue(self):
        self.assertEqual(rules.queue_lines([]), [("notify-queue", None, None, None, "empty", None)])
        items = [{"event": "abandon", "task": 1, "attempt": 2, "line": "gone", "do": "look"}, {"event": "blocked", "line": "b", "do": ""},
                 {"event": "decision", "line": "Which?", "do": "answer", "default": "a", "due": "d"}, {"event": "decision", "line": "Why?", "do": "answer"}]
        self.assertEqual(rules.queue_lines(items), [
            ("notify", 1, 2, None, "[abandon] gone", "look"), ("notify", None, None, None, "[blocked] b", None),
            ("notify", None, None, None, "[decision] Which?", "answer; default if no answer: a; answer by: d"),
            ("notify", None, None, None, "[decision] Why?", "answer; default if no answer: none set; answer by: no deadline")])


class DigestTest(unittest.TestCase):
    def test_one_digest_a_day_in_the_time_zone_of_the_project(self):
        zone, utc = ZoneInfo("Asia/Singapore"), datetime.timezone.utc
        now = datetime.datetime(2026, 11, 10, 17, 0, tzinfo=utc)  # 01:00 on the 11th there
        for last, since in ((None, "1d"), (datetime.datetime(2026, 11, 10, 15, 59, tzinfo=utc), "2026-11-10T15:59:00+00:00"),
                            (datetime.datetime(2026, 11, 10, 16, 0, tzinfo=utc), None)):
            with self.subTest(last):
                self.assertEqual(rules.digest_today(last, now, zone), ("2026-11-11", since))

    def test_the_text_of_a_digest(self):
        payload = {"done": [{"Task": "#1", "Title": "Old"}, {"Task": "#2"}, {"Task": "#3", "Title": "x"}], "in_flight": [{"Task": "#4", "Title": "New"}],
                   "decisions": [{"Decision": "#9 Pick", "By": "d"}, {"Decision": "#10 Take", "By": None}]}
        lines = ["Daily digest day", "Merged or done in the last day: 3 (#1 Old; #2; and 1 more)", "In flight: 1 (#4 New)",
                 "Decisions waiting: 2 (#9 Pick by d; #10 Take no deadline)"]
        self.assertEqual(rules.digest_text("day", payload, cap=2), "\n".join(lines))
        picks = [{"Instance": "#7", "Workflow": "w", "Choice": "c"}]
        self.assertEqual(rules.digest_text("day", {**payload, "workflow_picks": picks}, cap=2),
                         "\n".join([*lines, "Workflow picks and rule changes: 1 (#7 w: c)"]))
        rows = [{"Task": f"#{n}"} for n in range(11)]
        self.assertIn("#9; and 1 more)", rules.digest_text("day", {"done": rows, "in_flight": [], "decisions": []}))


class BoundaryTest(unittest.TestCase):
    def test_the_module_imports_nothing_that_reaches_outside_takes_no_run_and_is_not_long(self):
        tree = rule_boundaries.tree("status_rules")
        for node in ast.walk(tree):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            self.assertFalse(set(names) & rule_boundaries.OUTSIDE, names)
            if isinstance(node, ast.FunctionDef):
                self.assertNotIn("run", [arg.arg for arg in node.args.args], f"{node.name} takes run")
        self.assertLessEqual(tree.body[-1].end_lineno, 900)


if __name__ == "__main__":
    unittest.main()
