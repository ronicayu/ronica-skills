"""The rules of `record` (scripts/record_rules.py) and the readers of a task's state that they rely on
(scripts/lifecycle.py), with scripted answers in place of git, sessions and Taskgraph: no test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import datetime
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, SCRIPTS)

import lifecycle  # noqa: E402
import mailbox  # noqa: E402

HEAD = "a" * 40


def task(tid=1, status="in_progress", attempt=2, **meta):
    return {"id": tid, "status": status, "title": "Make it", "meta": {**({"attempt": attempt} if attempt else {}), **meta}}


def row(rid=5, status="PASS", kind="task", attempt=2, author="task-1-2", body="", at="2026-01-01T10:00:00Z"):
    return {"id": rid, "status": status, "kind": kind, "attempt": attempt, "author": author, "body": body, "at": at}


def session(kind="task", state="working", status="busy", sid="s1", label="", revision=0, recorded=True, attempt=2,
            waiting=None, started=None, pid=None, name="task-1-2"):
    """A session with the attributes that run.Session derives from a `claude agents` row."""
    finished = state == "stopped" or (state in ("done", "failed") and status in ("idle", None, ""))
    live = not finished
    stuck = live and (bool(waiting) or state == "blocked")
    data = {"id": sid, **({"startedAt": started} if started is not None else {}), **({"pid": pid} if pid else {})}
    return types.SimpleNamespace(
        row=data, sid=sid, name=name, status=status, state=state, waiting=waiting, kind=kind, attempt=attempt, label=label,
        revision=revision, recorded=recorded, wtname="task-1", live=live, stuck=stuck, unknown=live and not stuck and status != "busy",
        turn_over=finished or (state == "blocked" and not waiting and status in ("idle", None, "")),
        worktree=lambda root: f"{root}/.claude/worktrees/task-1", describe=lambda: f"{sid} ({name}, {status}/{state})")


class LifecycleReadersTest(unittest.TestCase):
    def test_tail_or_none_reads_an_empty_value_and_the_word_none_as_none(self):
        for text, found in (("Head: abc ", "abc"), ("Head: None", None), ("Head: ", None), ("x", None)):
            with self.subTest(text):
                self.assertEqual(lifecycle.tail_or_none(lifecycle.HEAD_ANY.search(text)), found)

    def test_next_phase_reads_the_table_and_raises_without_a_row(self):
        self.assertEqual(lifecycle.next_phase(task(phase="running"), "died"), "stopped")
        with self.assertRaisesRegex(lifecycle.TransitionError, "#1 has no transition for event launch from phase merged"):
            lifecycle.next_phase(task(phase="merged"), "launch")

    def test_the_message_kinds_are_the_mailbox_s(self):
        self.assertEqual(lifecycle.MESSAGE_KINDS, (mailbox.ASK, mailbox.ANSWER, mailbox.STEER, mailbox.ACK))
        rows = [row(kind="ask"), row(kind="task"), row(kind="ack")]
        self.assertEqual(lifecycle.message_rows(rows), [rows[0], rows[2]])

    def test_the_rows_of_a_revision(self):
        mark = row(2, kind="revise", author="manager")
        rows = [row(1), mark, row(3), row(4, attempt=1)]
        self.assertEqual(lifecycle.revision_rows(rows, 2, 0), [rows[0]])
        self.assertEqual(lifecycle.revision_rows(rows, 2, 1), [rows[2]])
        self.assertIsNone(lifecycle.revision_rows(rows, 2, 2))

    def test_an_idle_row_has_ended_its_turn_only_when_its_work_is_filed(self):
        idle = dict(state="working", status="idle")
        self.assertTrue(lifecycle.turn_ended(session(state="done", status="idle"), [], 2))
        self.assertFalse(lifecycle.turn_ended(session(), [row()], 2))
        self.assertFalse(lifecycle.turn_ended(session(**idle), [], 2))
        self.assertTrue(lifecycle.turn_ended(session(**idle), [row()], 2))
        self.assertFalse(lifecycle.turn_ended(session(recorded=False, **idle), [row()], 2))
        verifier = session("verify", label="verify-1-2", **idle)
        self.assertTrue(lifecycle.turn_ended(verifier, [row(kind="verify", author="verify-1-2")], 2))
        self.assertFalse(lifecycle.turn_ended(verifier, [row(kind="verify", author="verify-1-2-2")], 2))
        later = session(started=datetime.datetime(2026, 1, 2, tzinfo=datetime.timezone.utc).timestamp() * 1000, **idle)
        self.assertFalse(lifecycle.turn_ended(later, [row()], 2))
        self.assertTrue(lifecycle.turn_ended(later, [row(at="?")], 2))

    def test_idle_kept_needs_a_live_row_with_a_process_that_ended_by_its_filed_work(self):
        self.assertTrue(lifecycle.idle_kept(session(status="idle", pid=4), [row()], 2))
        self.assertFalse(lifecycle.idle_kept(session(status="idle"), [row()], 2))
        self.assertFalse(lifecycle.idle_kept(session(state="done", status="idle", pid=4), [row()], 2))
        self.assertFalse(lifecycle.idle_kept(session(state="blocked", status="idle", pid=4), [row()], 2))

    def test_the_latest_worker_is_the_last_report_of_a_worker(self):
        rows = [row(1), row(2, "DIED", author="manager"), row(3, kind="verify")]
        self.assertEqual(lifecycle.latest_worker(rows, 2), rows[0])
        self.assertIsNone(lifecycle.latest_worker(rows, 3))
        self.assertEqual(lifecycle.latest_worker(rows), rows[0])

    def test_the_verifier_rows_leave_out_the_manager(self):
        rows = [row(1, kind="verify", author="verify-1-2"), row(2, kind="verify", author="manager"), row(3)]
        self.assertEqual(lifecycle.verifier_rows(rows, 2), [rows[0]])

    def test_an_issues_or_blocked_status_outranks_the_verdict_line(self):
        for body, found in (("Verdict: test-verified", "test-verified"), ("Status: ISSUES\nVerdict: test-verified", "verify-failed"),
                            ("Status: BLOCKED\nVerdict: check-only", "verify-blocked"), ("Status: ISSUES\nVerdict: odd", "odd"),
                            ("Status: ISSUES", None)):
            with self.subTest(body):
                self.assertEqual(lifecycle.verdict_of({"body": body}), found)

    def test_the_next_step_of_a_round_cancels_it(self):
        t = task(round="rebase", round_from=HEAD)
        self.assertTrue(lifecycle.in_round(t))
        self.assertFalse(lifecycle.in_round(task(round_from=HEAD, abandoned="died")))
        self.assertEqual(lifecycle.cancel_next(t, "fix, then "), "fix, then run.py round 1 --cancel (the task waits again at aaaaaaa)")
        self.assertEqual(lifecycle.round_redo(t), "run.py round 1 --cancel (the task waits again at aaaaaaa), then run.py round 1 rebase for a new round")
        self.assertEqual(lifecycle.retry_next(1, 2, task=t), lifecycle.cancel_next(t))

    def test_a_retry_is_a_launch_below_the_cap_and_an_abandon_at_it(self):
        self.assertEqual(lifecycle.retry_next(1, 2, lead="fix round: ", before="x, then "), "fix round: x, then run.py launch 1")
        self.assertEqual(lifecycle.retry_next(1, 3, "stuck", before="b "),
                         'run.py abandon 1 stuck --why "<one line>" (the cap is 3 attempts), or b run.py launch 1 --attempt 4 to override')
        self.assertIn("abandon 1 <died|", lifecycle.retry_next(1, 3))

    def test_the_next_step_after_a_stop_depends_on_its_reason(self):
        stop = lambda why: row(status="STOPPED", body=f"Reason: {why}" if why else "")
        self.assertEqual(lifecycle.stop_reason(stop("pause")), "pause")
        self.assertIsNone(lifecycle.stop_reason(stop(None)))
        self.assertEqual(lifecycle.stopped_next(1, 2, stop("pause")), "run.py launch 1 after the pause")
        self.assertEqual(lifecycle.stopped_next(1, 2, stop("escalated"), before="x "),
                         "x run.py launch 1 once the stage that the escalation added is merged and approved")
        self.assertEqual(lifecycle.stopped_next(1, 2, stop("close"), task=task(verdict="verify-failed")), "run.py record")
        self.assertEqual(lifecycle.stopped_next(1, 2, stop("close"), task=task()), "run.py launch 1")
        self.assertEqual(lifecycle.stopped_next(1, 2, stop("close")), "run.py launch 1")
        round_task = task(round="rebase", round_from=HEAD)
        self.assertEqual(lifecycle.stopped_next(1, 2, stop("pause"), task=round_task), lifecycle.cancel_next(round_task))

    def test_a_verifier_is_covered_by_its_own_row_or_the_manager_s(self):
        name = "verify-1-2"
        filed = lambda **kw: lifecycle.verifier_filed([row(kind="verify", **kw)], 2, name, "s1")
        self.assertTrue(filed(author=name))
        self.assertTrue(filed(author="operator"))
        self.assertFalse(filed(author="verify-1-2-2"))
        self.assertTrue(filed(author="manager", body="Verdict: check-only"))
        self.assertTrue(filed(author="manager", body="Session: s1"))
        self.assertFalse(filed(author="manager", body="Session: s2"))
        self.assertEqual([lifecycle.verifier_rank(n) for n in ("verify-1-2", "verify-1-2-3", "x", None)], [1, 3, 0, 0])

    def test_work_is_filed_by_a_report_for_a_worker_and_a_covering_row_for_a_verifier(self):
        self.assertTrue(lifecycle.work_filed([row()], 2, session()))
        self.assertFalse(lifecycle.work_filed([row(status="STOPPED")], 2, session()))
        self.assertTrue(lifecycle.work_filed([row(kind="verify", author="v")], 2, session("verify", label="v")))
        self.assertFalse(lifecycle.work_filed([row()], 2, session("verify", label="v")))

    def test_the_lost_verifier_is_the_newest_of_the_revision_without_a_row(self):
        first = session("verify", sid="a", label="verify-1-2", revision=1)
        second = session("verify", sid="b", label="verify-1-2-2", revision=1)
        self.assertIs(lifecycle.lost_verifier([second, first], [], 2, 1), second)
        self.assertIsNone(lifecycle.lost_verifier([first, second], [row(kind="verify", author="verify-1-2-2")], 2, 0))
        self.assertIsNone(lifecycle.lost_verifier([first], [], 2, 2))

    def test_the_small_readers_of_meta(self):
        self.assertTrue(lifecycle.unmerged(task(phase="awaiting_merge", verdict_ref=HEAD)))
        for meta in ({"merged_at": "t"}, {"abandoned": "died"}, {"verdict_ref": "a file"}):
            with self.subTest(meta):
                self.assertFalse(lifecycle.unmerged(task(**{"phase": "awaiting_merge", "verdict_ref": HEAD, **meta})))
        self.assertEqual(lifecycle.mailbox_table(task(mailbox={"1": {}})), {"1": {}})
        self.assertEqual(lifecycle.mailbox_table(task(mailbox=[1])), {})
        self.assertEqual(lifecycle.hold_of(task(merge_hold={"a": 1})), {"a": 1})
        self.assertEqual(lifecycle.hold_of(task(merge_hold="x")), {})
        self.assertEqual(lifecycle.merge_gate(task(gates={"merge": {"label": "x"}})), {"label": "x"})
        self.assertIsNone(lifecycle.merge_gate(task(gates=["merge"])))
        self.assertIsNone(lifecycle.merge_gate(task(gates={"merge": True})))
        entries = [{"id": "s1", "model": "opus", "kind": "task", "attempt": 2}, {"id": None, "kind": "task", "attempt": 2}]
        self.assertEqual(lifecycle.session_model(task(sessions=entries), "s1"), "opus")
        self.assertIsNone(lifecycle.session_model(task(sessions=entries), "s2"))
        self.assertEqual(lifecycle.newest_entry(task(sessions=entries), "task", 2), entries[0])
        self.assertIsNone(lifecycle.newest_entry(task(sessions=entries), "verify", 2))
        self.assertEqual(lifecycle.carried_key(task(rounds=2), 3), "carried:3:2")
        self.assertTrue(lifecycle.is_instance({"meta": {"workflow": "x"}}))
        self.assertFalse(lifecycle.is_instance({"meta": {"workflow": "x", "stage": "impl"}}))

    def test_the_texts_and_times(self):
        self.assertEqual(lifecycle.ids_text([1, 2]), "#1 #2")
        self.assertEqual(lifecycle.ids_text([]), "none")
        self.assertEqual(lifecycle.one_line_text(" a\n  b "), "a b")
        self.assertEqual(lifecycle.hits_text(["a", "b", "c", "d"]), "a; b; c; and 1 more")
        self.assertEqual(lifecycle.hits_text(["a"]), "a")
        noon = datetime.datetime(2026, 1, 1, 12, tzinfo=datetime.timezone.utc)
        self.assertEqual(lifecycle.stamp_of("2026-01-01T12:00:00Z"), noon)
        self.assertEqual(lifecycle.stamp_of("2026-01-01T12:00:00"), noon)
        self.assertIsNone(lifecycle.stamp_of("soon"))
        marks = [row(kind="revise", author="manager", at="2026-01-01T12:00:00Z")]
        self.assertEqual(lifecycle.revise_start(marks, 2), noon)
        self.assertIsNone(lifecycle.revise_start(marks, 1))


if __name__ == "__main__":
    unittest.main()
