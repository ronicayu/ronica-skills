"""The readers of a task, its result rows and its sessions (scripts/lifecycle.py), from data written here: no test
starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import clock  # noqa: E402
import lifecycle  # noqa: E402

HEAD, OTHER = "a" * 40, "b" * 40


def task(status="in_progress", attempt=2, **meta):
    return {"id": 1, "status": status, "meta": {**({"attempt": attempt} if attempt else {}), **meta}}


BARE = {"id": 1, "status": "in_progress"}


def row(rid=1, status="PASS", kind="task", attempt=2, author="task-1-2", body="", at="2026-01-01T10:00:00Z"):
    return {"id": rid, "status": status, "kind": kind, "attempt": attempt, "author": author, "body": body, "at": at}


def verify_row(rid=2, author="verify-1-2", **more):
    return row(rid, kind="verify", author=author, **more)


def mark(rid=9, author="manager", **more):
    return row(rid, "OPEN", "revise", author=author, **more)


def entry(kind="verify", attempt=2, sid="v1", **more):
    return {"id": sid, "kind": kind, "attempt": attempt, **more}


def session(kind="task", status="idle", live=True, turn_over=False, stuck=False, recorded=True, attempt=2, revision=0,
            label="verify-1-2", pid=None, sid="s1"):
    return types.SimpleNamespace(kind=kind, status=status, live=live, turn_over=turn_over, stuck=stuck, recorded=recorded,
                                 attempt=attempt, revision=revision, label=label, sid=sid, row={"pid": pid} if pid else {})


class MetaTest(unittest.TestCase):
    def test_a_task_with_no_meta_reads_as_having_nothing(self):
        self.assertIsNone(lifecycle.wanted_attempt(BARE))
        self.assertEqual((lifecycle.round_count(BARE), lifecycle.revision_of(BARE)), (0, 0))
        self.assertEqual(lifecycle.merged_by_of(BARE, HEAD), "operator")
        self.assertIsNone(lifecycle.known_kind(BARE))
        self.assertFalse(lifecycle.unmerged(BARE))
        self.assertIsNone(lifecycle.merge_gate(BARE))
        self.assertEqual(lifecycle.stopped_next(1, 1, row(body="Reason: close"), task=BARE), "run.py launch 1")

    def test_the_merge_mark_names_who_only_when_it_has_a_name_and_the_head(self):
        for merge_requested, by in (({"head": HEAD, "by": "x"}, "x"), ({"head": HEAD}, "d"), ({"head": OTHER, "by": "x"}, "d")):
            self.assertEqual(lifecycle.merged_by_of(task(merge_requested=merge_requested), HEAD, "d"), by)

    def test_a_task_with_no_attempt_is_redone_as_its_second(self):
        t = task(attempt=None, rounds=3)
        self.assertTrue(lifecycle.redo_text(t).endswith("run.py launch 1 --attempt 2"))
        self.assertEqual(lifecycle.round_next(t, 3), "run.py round 1 rebase --attempt 2 to override the cap of 3 rounds")

    def test_the_kind_is_a_known_word_of_the_meta_or_of_the_launch(self):
        stored = [entry("task", verify_kind="code")]
        self.assertEqual(lifecycle.known_kind(task(verify_kind="code")), "code")
        self.assertEqual(lifecycle.known_kind(task(verify_kind="odd", sessions=stored)), "code")
        self.assertIsNone(lifecycle.known_kind(task()))
        self.assertIsNone(lifecycle.known_kind(task(sessions=[entry("task", verify_kind="odd")])))

    def test_the_stored_choice_is_the_launch_entry_of_the_attempt(self):
        wanted = entry("task", verify_kind="code")
        others = [entry("verify", verify_kind="x"), entry("task", 1, verify_kind="x"), entry("task")]
        self.assertIs(lifecycle.stored_choice(task(sessions=[wanted, *others])), wanted)
        self.assertIsNone(lifecycle.stored_choice(task(sessions=others)))

    def test_a_stored_phase_is_a_phase_and_no_flight_phase_of_a_done_task(self):
        self.assertIsNone(lifecycle.stored_phase(task(phase="odd")))
        self.assertIsNone(lifecycle.stored_phase(task("done", phase="running")))
        self.assertEqual(lifecycle.stored_phase(task("done", phase="merged")), "merged")
        self.assertEqual(lifecycle.stored_phase(task(phase="running")), "running")

    def test_only_a_task_in_progress_waits_for_its_merge(self):
        self.assertTrue(lifecycle.awaiting(task(phase="awaiting_merge")))
        self.assertFalse(lifecycle.awaiting(task("done", phase="awaiting_merge")))

    def test_the_newest_entry_and_the_model_of_a_session(self):
        sessions = [entry(sid="a"), entry(attempt=1, sid="b")]
        self.assertEqual(lifecycle.newest_entry(task(sessions=sessions), "verify", 2)["id"], "a")
        self.assertIsNone(lifecycle.session_model(task(sessions=[entry(sid="a", model="")]), "a"))


class DeriveTest(unittest.TestCase):
    def test_only_a_task_in_progress_with_an_attempt_has_a_flight_phase(self):
        self.assertIsNone(lifecycle.derive_phase(task("pending"), []))
        self.assertIsNone(lifecycle.derive_phase(task(attempt=None), []))

    def test_a_verdict_with_a_ref_needs_the_kind_of_the_task(self):
        t = task(verdict="test-verified", verdict_ref=HEAD)
        self.assertIsNone(lifecycle.derive_phase(t))
        t["meta"]["verify_kind"] = "code"
        self.assertEqual(lifecycle.derive_phase(t), "awaiting_merge")

    def test_the_rows_of_this_attempt_only_say_where_it_is(self):
        for rows, phase in (([row(attempt=1)], "running"), ([row(1, "DIED"), row(2)], "reported"),
                            ([row(1), row(2, "DIED")], "stopped"), ([row(), verify_row()], "verifying"),
                            ([row(), verify_row(attempt=1)], "reported")):
            with self.subTest(phase, rows=rows):
                self.assertEqual(lifecycle.derive_phase(task(), rows), phase)

    def test_a_verifier_session_of_this_revision_means_verifying(self):
        for sessions, revision, phase in (([entry()], 0, "verifying"), ([entry("task")], 0, "reported"),
                                          ([entry(attempt=1)], 0, "reported"), ([entry()], 1, "reported"),
                                          ([entry(revision=1)], 1, "verifying")):
            with self.subTest(sessions=sessions, revision=revision):
                t = task(sessions=sessions, revision=revision)
                rows = [mark(), row()] if revision else [row()]
                self.assertEqual(lifecycle.derive_phase(t, rows), phase)


class RowTest(unittest.TestCase):
    def test_a_note_of_the_manager_that_blocks_is_no_worker_result(self):
        self.assertFalse(lifecycle.is_worker_result(row(status="BLOCKED", author="manager")))
        self.assertTrue(lifecycle.is_worker_result(row(status="BLOCKED")))

    def test_the_rows_of_one_kind_of_one_attempt_or_of_all(self):
        rows = [row(1, attempt=1), row(2), mark(), row(3), verify_row()]
        ids = lambda found: [r["id"] for r in found]
        self.assertEqual(ids(lifecycle.task_rows(rows)), [1, 2, 3])
        self.assertEqual(ids(lifecycle.task_rows(rows, 2)), [3])
        self.assertEqual(ids(lifecycle.task_rows(rows, 2, history=True)), [2, 3])
        self.assertEqual(ids(lifecycle.verifier_rows([verify_row(attempt=1), verify_row(5)], 2)), [5])

    def test_only_a_revise_row_of_the_manager_starts_a_revision(self):
        for other in (mark(author="task-1-2"), row(9, author="manager")):
            rows = [row(1), other, row(3)]
            self.assertEqual(lifecycle.current_rows(rows, 2), rows)
            self.assertEqual(lifecycle.revision_rows(rows, 2, 0), rows)
            self.assertIsNone(lifecycle.revise_start(rows, 2))

    def test_a_report_counts_from_the_newest_revise_row(self):
        rows = [mark(1, at="2026-01-01T10:00:00Z"), mark(2, at="2026-01-02T10:00:00Z")]
        self.assertEqual(lifecycle.revise_start(rows, 2), clock.stamp_of("2026-01-02T10:00:00Z"))

    def test_a_row_with_no_body_or_author_is_read_as_empty(self):
        self.assertIsNone(lifecycle.stop_reason(row(body=None)))
        self.assertIsNone(lifecycle.verdict_of(row(body=None)))
        self.assertTrue(lifecycle.verifier_filed([verify_row(author=None)], 2, "verify-1-2", "v1"))
        self.assertFalse(lifecycle.verifier_filed([verify_row(author="manager", body=None)], 2, "verify-1-2", "v1"))

    def test_only_a_close_stop_of_a_failed_verdict_goes_to_record(self):
        t = task(verdict="verify-failed")
        self.assertEqual(lifecycle.stopped_next(1, 1, row(body="Reason: close"), task=t), "run.py record")
        self.assertEqual(lifecycle.stopped_next(1, 1, row(body="Reason: recover"), task=t), "run.py launch 1")


class SessionTest(unittest.TestCase):
    def ended(self, s, rows, attempt=2):
        return lifecycle.turn_ended(s, rows, attempt)

    def test_only_a_live_idle_session_that_waits_on_nothing_ends_by_its_work(self):
        self.assertTrue(self.ended(session(), [row()]))
        for s in (session(live=False), session(stuck=True), session(status="busy")):
            self.assertFalse(self.ended(s, [row()]))

    def test_the_work_is_read_in_the_attempt_of_the_session_else_in_the_one_asked(self):
        self.assertTrue(self.ended(session(attempt=1), [row(attempt=1)]))
        self.assertTrue(self.ended(session(attempt=None), [row()]))

    def test_a_recorded_verifier_reads_its_revision_and_another_the_current_one(self):
        rows = [verify_row(), mark()]
        self.assertTrue(self.ended(session("verify"), rows))
        self.assertFalse(self.ended(session("verify", recorded=False), rows))
        self.assertTrue(self.ended(session("verify", recorded=False), [verify_row()]))
        self.assertFalse(self.ended(session("verify", recorded=False), [verify_row(attempt=1)]))

    def test_a_revision_with_no_revise_row_has_no_work(self):
        self.assertFalse(self.ended(session(revision=1), [row()]))

    def test_a_row_of_another_kind_under_its_name_is_not_a_verifier_s_work(self):
        self.assertFalse(self.ended(session("verify"), [row(author="verify-1-2")]))

    def test_a_kept_session_needs_the_work_of_the_attempt_asked(self):
        self.assertTrue(lifecycle.idle_kept(session(attempt=None, pid=3), [row()], 2))
        self.assertFalse(lifecycle.idle_kept(session(pid=3), [], 2))

    def test_work_is_filed_only_by_rows_of_the_attempt(self):
        self.assertFalse(lifecycle.work_filed([row(attempt=1)], 2, session()))
        self.assertFalse(lifecycle.work_filed([verify_row(attempt=1)], 2, session("verify")))
        self.assertFalse(lifecycle.verifier_filed([verify_row(attempt=1)], 2, "verify-1-2", "v1"))
        s = session("verify")
        self.assertIs(lifecycle.lost_verifier([s], [verify_row(attempt=1)], 2), s)


if __name__ == "__main__":
    unittest.main()
