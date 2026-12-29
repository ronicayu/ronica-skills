"""The rules of the message thread (scripts/delivery_rules.py), with scripted answers in place of claude, the run's files
and Taskgraph: no test here starts a process.
Run: "$PY" plugins/rkit/tests/run_parallel.py (all tests, in parallel)"""

import ast
import copy
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rule_boundaries  # noqa: E402
import rule_script  # noqa: E402
sys.path.insert(0, SCRIPTS)

import decision_rules  # noqa: E402
import delivery_rules as rules  # noqa: E402
import lifecycle  # noqa: E402
import mailrows  # noqa: E402


OPS = rule_script.methods(rules.DeliveryOps)


def Script(task, protocol=rules.DeliveryOps, **answers):
    return rule_script.Script(task, protocol, **answers)


Case = rule_script.Case


def answers(*values):
    """An answer that gives `values` one after the other."""
    left = iter(values)
    return lambda *args, **kw: next(left)


def parse_answer(body):
    """A decision row of these cases: choice|label|note|custom|plan."""
    return dict(zip(("choice", "label", "note", "custom", "plan"), body.split("|")))


def context():
    return rules.DeliveryContext(10, 30, "CARD", "custom", lambda text: text.replace("<!--x-->", ""), parse_answer,
                                 lambda rows: (rows[0] if rows else None, None, rows[1] if len(rows) > 1 else None))


def task(attempt=2, **meta):
    return {"id": 1, "status": "in_progress", "title": "Make it", "meta": {"attempt": attempt, **meta}}


def entry(sid="s1", attempt=2, **more):
    return {"id": sid, "kind": "task", "attempt": attempt, "name": "task-1-2", "worktree": "task-1", "sessionId": "full-" + sid, **more}


def session(sid="s1", live=True, pid=7, status="idle", state="working", waiting=None, stuck=False, session_id="full", **more):
    row = {"pid": pid, "sessionId": session_id, "startedAt": 100000}
    return types.SimpleNamespace(sid=sid, live=live, row=row, status=status, state=state, waiting=waiting, stuck=stuck,
                                 label="task-1-2", name="task-1-2", wtname="task-1", describe=lambda: f"{sid} (s)", **more)


def message(rid=5, kind="steer", attempt=2, by="manager", body="Steer: go\n", **more):
    return {"id": rid, "kind": kind, "attempt": attempt, "author": by, "body": body, "status": "SENT", **more}


def ask(rid=3, attempt=2, body="Question: Which?\nDefault: A\n", by="task-1-2"):
    return message(rid, "ask", attempt, by, body, at="T0")


def listed(*ids, kind="steer", **entry_of):
    """The `mailbox` meta that lists `ids`."""
    return {str(i): {"kind": kind, "attempt": 2, **entry_of} for i in ids}


ADDR = {"at": 200, "session_id": "full", "socket": "/sock", "token": "tok"}
DOOR = "rkit: task 1 attempt 2 has message #5 (steer). Run: inbox"
NEW = ("now",)
WANT = [NEW, ("inbox_command", 2)]  # what every delivery reads first
FOUND = [("rows",), ("sessions_of", "task", 2)]
RESUMED = rules.Resumed(True, "", "", "s2")


def said(event, detail, next=None, attempt=2, session=None):
    kw = {"attempt": attempt, **({"session": session} if session else {})}
    return ("say", event, detail, *([next] if next is not None else []), kw)


def fell_back(detail, next=None, session="s1"):
    return said("deliver-fallback", detail, next, session=session)


def saved(table):
    return ("write", {"mailbox": table})


def entry_of(via="pending", **more):
    return {"kind": "steer", "attempt": 2, "via": via, "filed": "T0", **more}


class ThreadTest(Case):
    def test_only_listed_rows_of_the_manager_or_the_operator_count(self):
        rows = [ask(), message(4, "answer", body="Re: #3\n"), message(6, "answer", body="Re: #3\n", by="task-1-2"),
                message(7, "answer", body="Re: #3\n"), message(8), message(9, by="x"), message(10, "ack", body="Re: #8\n"),
                message(11, attempt=1), message(12)]
        th = rules.Thread(rows, task(mailbox={**listed(4, 6, kind="answer"), **listed(8, 9, 11)}), 2)
        self.assertEqual([r["id"] for r in th.answers], [4])
        self.assertEqual([r["id"] for r in th.steers], [8])
        self.assertEqual([r["id"] for r in th.sent], [4, 8])
        self.assertEqual([r["id"] for r in th.acks], [10])
        self.assertEqual(th.answer_of(3)["id"], 4)
        self.assertIsNone(th.answer_of(4))
        self.assertEqual(th.unanswered(), [])
        self.assertEqual([r["id"] for r in th.unacked()], [4])

    def test_an_earlier_attempt_reads_the_ids_that_were_listed_from_mailbox_ids(self):
        rows = [message(8, attempt=1), message(9, attempt=1)]
        t = task(mailbox_ids={"1": [8, "9"], "2": [9]})
        self.assertEqual([r["id"] for r in rules.Thread(rows, t, 1, durable=True).steers], [8])
        self.assertEqual(rules.Thread(rows, t, 1).steers, [])
        self.assertEqual(rules.durable_ids(task(mailbox_ids={"1": 8}), 1), set())

    def test_the_newest_answer_of_an_ask_counts(self):
        rows = [ask(), message(4, "answer", body="Re: #3\n"), message(7, "answer", body="Re: #3\n")]
        self.assertEqual(rules.Thread(rows, task(mailbox=listed(4, 7, kind="answer")), 2).answer_of(3)["id"], 7)

    def test_a_blocking_ask_holds_the_worker_until_the_answer_is_acked(self):
        t = task(mailbox=listed(4, kind="answer"))
        answer = message(4, "answer", body="Re: #3\n")
        for rows, blocking, holds in (([ask()], [3], True), ([ask(), answer], [3], True),
                                      ([ask(), answer, message(9, "ack", body="Re: #4\n")], [], False),
                                      ([ask(body="Question: q\nBlocking: no\n")], [], False),
                                      ([ask(body="Question: q\nBlocking: no\n"), answer], [], True)):
            th = rules.Thread(rows, t, 2)
            self.assertEqual(([a["id"] for a in th.blocking()], th.holds()), (blocking, holds), rows)

    def test_the_message_rows_and_the_mailbox_table(self):
        rows = [ask(), {"id": 1, "kind": "task"}, message(4, "ack"), message(5, "answer"), message(6)]
        self.assertEqual([r["id"] for r in mailrows.message_rows(rows)], [3, 4, 5, 6])
        self.assertEqual(mailrows.mailbox_table(task(mailbox=[1])), {})
        self.assertEqual(mailrows.mailbox_table({"meta": None}), {})


class CarryTest(Case):
    def test_open_asks_and_unacked_messages_are_marked_carried(self):
        t = task(mailbox=listed(5))
        ops = Script(t, rows=[ask(), message()])
        rules.carry_thread(t, ops, 2)
        self.assertEqual(ops.log, [("rows",), saved({"5": {"kind": "steer", "attempt": 2, "carried": True},
                                                     "3": {"kind": "ask", "attempt": 2, "carried": True}})])

    def test_nothing_is_written_when_all_are_carried_or_none_is_open(self):
        for rows, table in (([message()], listed(5, carried=True)), ([], {})):
            t = task(mailbox=table)
            ops = Script(t, rows=rows)
            rules.carry_thread(t, ops, 2)
            self.assertEqual(ops.log, [("rows",)])


class SessionTest(Case):
    def test_a_rowless_session_needs_a_recorded_full_id(self):
        for t in (task(), task(sessions=[entry(sessionId=None)])):
            ops = Script(t)
            self.assertIsNone(rules.rowless_session(t, ops, 2))
            self.assertEqual(ops.log, [])

    def test_a_rowless_session_is_built_from_the_newest_entry(self):
        for worktree, want in ((None, "task-1"), ("folder", "folder")):
            t = task(sessions=[entry("s0"), entry("s1", worktree=worktree, name=None)])
            made = session()
            ops = Script(t, worktree="/wt", session=made)
            self.assertIs(rules.rowless_session(t, ops, 2), made)
            self.assertTrue(made.rowless)
            row = {"id": "s1", "name": "", "cwd": "/wt", "sessionId": "full-s1", "state": "stopped"}
            self.assertEqual(ops.log, [("worktree",), ("session", row, (1, "task", 2, want))])

    def test_a_rowless_session_keeps_the_recorded_name(self):
        t = task(sessions=[entry("s1", name="first")])
        ops = Script(t, worktree="/wt", session=session())
        rules.rowless_session(t, ops, 2)
        row = {"id": "s1", "name": "first", "cwd": "/wt", "sessionId": "full-s1", "state": "stopped"}
        self.assertEqual(ops.log, [("worktree",), ("session", row, (1, "task", 2, "task-1"))])

    def test_the_newest_live_session_takes_a_message_else_the_newest_row(self):
        t = task(sessions=[entry("old"), entry("new")])
        for found, want in (([session("new", live=False), session("old")], "old"),
                            ([session("new", live=False), session("x", live=False), session("old", live=False)], "new"),
                            ([session("new"), session("old")], "new")):
            ops = Script(t, sessions_of=list(found))
            self.assertEqual(rules.worker_session(t, ops, 2).sid, want)
            self.assertEqual(ops.log, [("sessions_of", "task", 2)])

    def test_with_no_row_the_recorded_session_stands_in(self):
        t = task()
        ops = Script(t, sessions_of=[])
        self.assertIsNone(rules.worker_session(t, ops, 2))

    def test_the_resume_id_is_the_rows_else_the_recorded_one(self):
        t = task(sessions=[entry("s1")])
        self.assertEqual(rules.resume_id(t, session(session_id="row")), "row")
        self.assertEqual(rules.resume_id(t, session(session_id=None)), "full-s1")
        self.assertIsNone(rules.resume_id(t, session("other", session_id=None)))

    def test_working_is_a_live_busy_process_that_is_not_stuck(self):
        self.assertTrue(rules.working(session(status="busy")))
        self.assertTrue(rules.working(session(status="waiting")))
        for s in (session(), session(status="busy", live=False), session(status="busy", pid=None), session(status="busy", stuck=True)):
            self.assertFalse(rules.working(s))

    def test_the_socket_of_the_check_in_file(self):
        def address(s, **given):
            ops = Script(task(), **given)
            return rules.socket_address(ops, 2, s), ops.log
        none = session(session_id=None)
        self.assertEqual(address(none), ((None, None, "the agents row has no sessionId"), []))
        read = [("read_address", 2)]
        self.assertEqual(address(session(), read_address=None), ((None, None, "no check-in file"), read))
        self.assertEqual(address(session(), read_address=ADDR), (("/sock", "tok", None), read))
        stale = (None, None, "the check-in file is stale or for another session")
        for change in ({"at": 98}, {"session_id": "other"}, {"socket": ""}):
            self.assertEqual(address(session(), read_address={**ADDR, **change}), (stale, read))
        self.assertEqual(address(session(), read_address={**ADDR, "at": 99})[0][0], "/sock")
        unstarted = session()
        unstarted.row["startedAt"] = None
        self.assertEqual(address(unstarted, read_address={**ADDR, "at": 0})[0][0], "/sock")
        self.assertEqual(address(session(), read_address={"session_id": "full", "socket": "/sock"})[0], stale)

    def test_the_wait_for_an_exit_reads_again_until_the_process_is_gone(self):
        s = session()
        for row in (None, {"pid": None}):
            ops = Script(task(), agent_row=answers({"pid": 3}, row))
            self.assertTrue(rules.wait_for_exit(ops, s))
            self.assertEqual(ops.log, [("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1")])

    def test_the_wait_for_an_exit_gives_up(self):
        ops = Script(task(), agent_row={"pid": 3})
        self.assertFalse(rules.wait_for_exit(ops, session()))
        self.assertEqual(ops.log, [
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1")])

    def test_a_resumed_session_is_the_next_entry_of_the_chain(self):
        t = task(sessions=[entry("s1", model="opus", name="first")], revision=2)
        ops = Script(t, agent_row={"sessionId": "full-s2"}, plugin_field={"plugin": "1"})
        made = rules.record_resumed(t, ops, "task", 2, session(), "s2")
        want = {"id": "s2", "kind": "task", "attempt": 2, "name": "first", "worktree": "task-1", "model": "opus",
                "plugin": "1", "sessionId": "full-s2", "resumed_from": "s1", "revision": 2}
        self.assertEqual(made, want)
        self.assertEqual(ops.log, [("forget_sessions",), ("agent_row", "s2"), ("plugin_field",),
                                   ("write", {"sessions": [entry("s1", model="opus", name="first"), want]}), ("forget_sessions",)])

    def test_a_resumed_session_with_no_row_and_no_entry(self):
        t = task()
        ops = Script(t, agent_row=None, plugin_field={})
        made = rules.record_resumed(t, ops, "verify", 2, session(), "s2")
        self.assertEqual(made, {"id": "s2", "kind": "verify", "attempt": 2, "name": "task-1-2", "worktree": "task-1",
                                "model": None, "resumed_from": "s1", "revision": 0})

    def test_a_session_woken_under_its_own_id_moves_to_the_revision(self):
        t = task(revision=2, sessions=[entry("s1", revision=1), entry("s2")])
        ops = Script(t)
        rules.mark_revision(t, ops, "s1")
        self.assertEqual(ops.log, [("write", {"sessions": [entry("s1", revision=2), entry("s2")]}), ("forget_sessions",)])

    def test_no_revision_or_no_change_writes_nothing(self):
        for t in (task(sessions=[entry("s1", revision=1)]), task(revision=1, sessions=[entry("s1", revision=1)])):
            ops = Script(t)
            rules.mark_revision(t, ops, "s1")
            self.assertEqual(ops.log, [])


class DeliverTest(Case):
    def deliver(self, t=None, row=None, interrupt=False, name=None, drop="", **given):
        """(word, the calls after the two reads of every delivery)."""
        t = t or task()
        ops = Script(t, **rule_script.without({"now": "T1", "inbox_command": "inbox", "rows": [], **given}, drop))
        word = rules.deliver(t, context(), ops, row or message(), interrupt=interrupt, name=name)
        self.assertEqual(ops.log[:2], [NEW, ("inbox_command", (row or message())["attempt"])])
        return word, ops.log[2:]

    def one(self, s, **given):
        """The task whose one session is `s`, and the delivery to it."""
        return self.deliver(sessions_of=[s], **given)

    def new_entry(self, **more):
        return {"5": entry_of(**{"filed": "T1", **more})}

    def test_a_message_of_an_ended_attempt_is_carried(self):
        word, log = self.deliver(row=message(attempt=1), rows=[], drop="rows")
        self.assertEqual((word, log), ("carried", [saved({"5": {**entry_of(filed="T1", carried=True), "attempt": 1}})]))

    def test_an_attempt_with_a_report_carries_its_message(self):
        word, log = self.deliver(rows=[{"kind": "task", "attempt": 2, "status": "PASS"}])
        self.assertEqual((word, log), ("carried", [("rows",), saved(self.new_entry(carried=True))]))

    def test_no_session_leaves_it_pending(self):
        word, log = self.deliver(sessions_of=[])
        self.assertEqual((word, log), ("pending", FOUND + [said("deliver-fallback", "#5: no session row for attempt 2; record tries again")]))

    def test_a_failed_session_is_never_resumed(self):
        word, log = self.one(session(state="failed"))
        self.assertEqual(log, [
            ("rows",), ("sessions_of", "task", 2),
            said("deliver-fallback", "#5: session s1 failed; record ends the attempt", "run.py launch 1, or run.py abandon 1", session="s1")])
        self.assertEqual(word, "pending")

    def test_a_worker_on_a_permission_prompt_is_left_alone(self):
        word, log = self.one(session(waiting="permission"), interrupt=True)
        self.assertEqual(log, [
            ("rows",), ("sessions_of", "task", 2),
            said("deliver-fallback", "#5: the worker waits on a permission prompt (permission); no doorbell, no stop and no resume until it is answered", "claude attach s1", session="s1")])
        self.assertEqual(word, "pending")

    def test_a_dead_session_that_says_it_waits_is_resumed_not_left(self):
        word, log = self.one(session(live=False, waiting="permission", pid=None), ignore_scratch=lambda: (_ for _ in ()).throw(
            lifecycle.Refused("no")), worktree="/wt")
        self.assertEqual(word, "pending")
        self.assertEqual(log, [
            ("rows",), ("sessions_of", "task", 2), ("worktree",), ("ignore_scratch",),
            said("deliver-fallback", "#5: no; record tries again", session="s1")])

    def test_a_finished_session_whose_process_runs_is_not_posted_to(self):
        word, log = self.one(session(live=False), worktree="/wt", ignore_scratch=lambda: (_ for _ in ()).throw(
            lifecycle.Refused("no")))
        self.assertEqual((word, log), ("pending", [
            ("rows",), ("sessions_of", "task", 2), ("worktree",), ("ignore_scratch",),
            said("deliver-fallback", "#5: no; record tries again", session="s1")]))

    def test_a_post_that_works_settles_the_message_as_socket(self):
        word, log = self.one(session(), read_address=ADDR, post=(True, ""))
        self.assertEqual(log, [
            ("rows",), ("sessions_of", "task", 2), ("read_address", 2), ("post", "/sock", DOOR, "tok"), NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "socket", "filed": "T1", "at": "T1"}}})])
        self.assertEqual(word, "socket")

    def test_a_busy_worker_with_a_failed_post_stays_pending(self):
        word, log = self.one(session(status="busy"), read_address=ADDR, post=(False, "refused"))
        self.assertEqual(log, [
            ("rows",), ("sessions_of", "task", 2), ("read_address", 2), ("post", "/sock", DOOR, "tok"),
            said("deliver-fallback", "#5: the socket post did not work (refused); the worker is busy, so record tries again", session="s1")])
        self.assertEqual(word, "pending")

    def test_a_busy_worker_with_a_posted_message_waits_in_silence(self):
        word, log = self.one(session(status="busy"), t=task(mailbox=listed(5, via="socket")))
        self.assertEqual(log, [("rows",), ("sessions_of", "task", 2)])
        self.assertEqual(word, "pending")

    def resume(self, s=None, t=None, expect=("resume",), **given):
        """A delivery that resumes: the calls from resume_with on, after the fallback line."""
        s = s or session(live=False, pid=None)
        t = t or task()
        base = {"sessions_of": [s], "worktree": "/wt", "has_transcript": True, "has_worktree": True, "tier_choice": "std",
                "tier_model": {"model": "sonnet", "effort": "high"}, "worker_options": ["--x"], "clock": 50.0,
                "resume": RESUMED, "agent_row": None, "plugin_field": {}}
        word, log = self.deliver(t, **{k: v for k, v in {**base, **given}.items() if v is not ...})
        self.assertEqual((word,), expect)
        return log[2:]

    READY = [("worktree",), ("ignore_scratch",), ("has_transcript",), ("has_worktree",), ("clear_address", 2),
             ("tier_choice",), ("tier_model", "std"), ("worker_options", "task-1-2", "sonnet", "high", 2), ("clock",),
             ("resume", "full", ["--x"], DOOR, "/wt"), ("forget_sessions",)]

    def ready(self, s):
        return [c if c[0] != "has_transcript" else ("has_transcript", s) for c in self.READY]

    def test_an_idle_worker_without_a_check_in_file_is_resumed_and_copied(self):
        s = session()
        log = self.resume(s, read_address=None, agent_row=answers(None, {"sessionId": "x"}), stop_session=None,
                          has_transcript=True)
        self.assertEqual(log, [
            ("read_address", 2),
            said("deliver-fallback", "#5: the socket post did not work (no check-in file); resuming the session", session="s1"),
            ("worktree",), ("ignore_scratch",), ("stop_session", "s1"), ("agent_row", "s1"),
            ("has_transcript", rule_script.Like(sid="s1")), ("has_worktree",), ("clear_address", 2), ("tier_choice",),
            ("tier_model", "std"), ("worker_options", "task-1-2", "sonnet", "high", 2), ("clock",),
            ("resume", "full", ["--x"], DOOR, "/wt"), ("forget_sessions",), ("forget_sessions",), ("agent_row", "s2"),
            ("plugin_field",),
            ("write", {"sessions": [{"id": "s2", "kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": None, "sessionId": "x", "resumed_from": "s1", "revision": 0}]}),
            ("forget_sessions",), ("note_resumed", 2), NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "resume", "filed": "T1", "at": "T1"}}})])

    def test_a_copy_of_the_conversation_is_recorded_and_the_message_settles(self):
        s = session(live=False, pid=None)
        log = self.resume(s)
        self.assertEqual(log, [
            ("worktree",), ("ignore_scratch",), ("has_transcript", rule_script.Like(sid="s1")), ("has_worktree",),
            ("clear_address", 2), ("tier_choice",), ("tier_model", "std"), ("worker_options", "task-1-2", "sonnet", "high", 2),
            ("clock",), ("resume", "full", ["--x"], DOOR, "/wt"), ("forget_sessions",), ("forget_sessions",),
            ("agent_row", "s2"), ("plugin_field",),
            ("write", {"sessions": [{"id": "s2", "kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": None, "resumed_from": "s1", "revision": 0}]}),
            ("forget_sessions",), ("note_resumed", 2), NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "resume", "filed": "T1", "at": "T1"}}})])

    def test_a_posted_message_with_no_ack_is_resumed_and_the_reason_said(self):
        s = session(live=False, pid=None)
        log = self.resume(s, t=task(mailbox=listed(5, via="socket", filed="T0")))
        self.assertEqual(log, [
            said("deliver-fallback", "#5: no ack 10 minutes after the socket post; resuming the session", session="s1"),
            ("worktree",), ("ignore_scratch",), ("has_transcript", rule_script.Like(sid="s1")), ("has_worktree",),
            ("clear_address", 2), ("tier_choice",), ("tier_model", "std"), ("worker_options", "task-1-2", "sonnet", "high", 2),
            ("clock",), ("resume", "full", ["--x"], DOOR, "/wt"), ("forget_sessions",), ("forget_sessions",),
            ("agent_row", "s2"), ("plugin_field",),
            ("write", {"sessions": [{"id": "s2", "kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": None, "resumed_from": "s1", "revision": 0}]}),
            ("forget_sessions",), ("note_resumed", 2), NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "resume", "filed": "T0", "at": "T1"}}})])

    def test_an_interrupt_resumes_a_busy_worker_without_a_post(self):
        s = session(status="busy", pid=7)
        log = self.resume(s, interrupt=True, agent_row=None)
        self.assertEqual(log, [
            ("worktree",), ("ignore_scratch",), ("stop_session", "s1"), ("agent_row", "s1"),
            ("has_transcript", rule_script.Like(sid="s1")), ("has_worktree",), ("clear_address", 2), ("tier_choice",),
            ("tier_model", "std"), ("worker_options", "task-1-2", "sonnet", "high", 2), ("clock",),
            ("resume", "full", ["--x"], DOOR, "/wt"), ("forget_sessions",), ("forget_sessions",), ("agent_row", "s2"),
            ("plugin_field",),
            ("write", {"sessions": [{"id": "s2", "kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": None, "resumed_from": "s1", "revision": 0}]}),
            ("forget_sessions",), ("note_resumed", 2), NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "resume", "filed": "T1", "at": "T1"}}})])

    def test_a_process_that_does_not_exit_stays_pending(self):
        s = session(status="busy")
        log = self.resume(s, interrupt=True, expect=("pending",), agent_row={"pid": 7}, has_transcript=..., has_worktree=...,
                          tier_choice=..., tier_model=..., worker_options=..., clock=..., resume=..., plugin_field=...)
        self.assertEqual(log, [
            ("worktree",), ("ignore_scratch",), ("stop_session", "s1"), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"),
            said("deliver-fallback", "#5: the process (pid 7) did not exit after claude stop; record tries again", "run.py stop 1", session="s1")])

    def nothing_more(self):
        return dict(has_worktree=..., tier_choice=..., tier_model=..., worker_options=..., clock=..., resume=..., agent_row=...,
                    plugin_field=...)

    def test_no_full_session_id_stays_pending(self):
        s = session(live=False, pid=None, session_id=None)
        log = self.resume(s, expect=("pending",), has_transcript=..., **self.nothing_more())
        self.assertEqual(log, [("worktree",), fell_back("#5: no full session id on file to resume; record tries again")])

    def test_a_lost_transcript_or_worktree_files_died(self):
        for missing, why in (({"has_transcript": False, "has_worktree": ...}, "its transcript is gone"),
                             ({"has_worktree": False}, "its worktree is gone")):
            s = session(live=False, pid=None)
            log = self.resume(s, expect=("died",), rows=[], add_row={}, retry_next="RETRY", **{**{
                "tier_choice": ..., "tier_model": ..., "worker_options": ..., "clock": ..., "resume": ..., "agent_row": ...,
                "plugin_field": ...}, **missing})
            why = f"the conversation cannot be resumed: {why}"
            self.assertEqual(log, [
                ("worktree",), ("ignore_scratch",), ("has_transcript", rule_script.Like(sid="s1")),
                *([("has_worktree",)] if "has_worktree" in missing and missing["has_worktree"] is False else []),
                ("add_row", "task", 2, "manager", "DIED", f"session s1 idle/working, no result; {why}"), ("rows",),
                ("retry_next", 2, "died"), said("died", f"filed DIED ({why})", "RETRY", session="s1")])

    def test_a_resume_that_says_the_conversation_is_gone_files_died(self):
        for out in (rules.Resumed(False, "", "\nError: No conversation found\nmore", None),
                    rules.Resumed(False, "Session s not found", "", None)):
            said_first = [line for line in (out.stderr or out.stdout).splitlines() if line][0]
            log = self.resume(expect=("died",), resume=out, add_row={}, retry_next="RETRY", agent_row=..., plugin_field=...)
            self.assertEqual(log, [
                ("worktree",), ("ignore_scratch",), ("has_transcript", rule_script.Like(sid="s1")), ("has_worktree",),
                ("clear_address", 2), ("tier_choice",), ("tier_model", "std"),
                ("worker_options", "task-1-2", "sonnet", "high", 2), ("clock",), ("resume", "full", ["--x"], DOOR, "/wt"),
                ("forget_sessions",),
                ("add_row", "task", 2, "manager", "DIED", f"session s1 idle/working, no result; claude --resume failed: {said_first}"),
                ("rows",), ("retry_next", 2, "died"),
                said("died", f"filed DIED (claude --resume failed: {said_first})", "RETRY", session="s1")])

    def test_another_failure_of_resume_stays_pending(self):
        for out in (rules.Resumed(False, "", "out of credit", None), rules.Resumed(False, "out of credit", "", None)):
            log = self.resume(expect=("pending",), resume=out, agent_row=..., plugin_field=...)
            self.assertEqual(log, [
                ("worktree",), ("ignore_scratch",), ("has_transcript", rule_script.Like(sid="s1")), ("has_worktree",),
                ("clear_address", 2), ("tier_choice",), ("tier_model", "std"),
                ("worker_options", "task-1-2", "sonnet", "high", 2), ("clock",), ("resume", "full", ["--x"], DOOR, "/wt"),
                ("forget_sessions",),
                said("deliver-fallback", "#5: claude --resume failed (out of credit); record tries again", session="s1")])

    def test_with_no_printed_id_the_new_row_is_looked_up(self):
        log = self.resume(resume=rules.Resumed(True, "", "", None), new_row="s2")
        self.assertEqual(log, [
            ("worktree",), ("ignore_scratch",), ("has_transcript", rule_script.Like(sid="s1")), ("has_worktree",),
            ("clear_address", 2), ("tier_choice",), ("tier_model", "std"), ("worker_options", "task-1-2", "sonnet", "high", 2),
            ("clock",), ("resume", "full", ["--x"], DOOR, "/wt"), ("forget_sessions",), ("new_row", "/wt", 50.0, {'s1'}),
            ("forget_sessions",), ("agent_row", "s2"), ("plugin_field",),
            ("write", {"sessions": [{"id": "s2", "kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": None, "resumed_from": "s1", "revision": 0}]}),
            ("forget_sessions",), ("note_resumed", 2), NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "resume", "filed": "T1", "at": "T1"}}})])

    def test_a_copy_that_started_with_no_process_is_stopped(self):
        s = session(pid=None)
        log = self.resume(s, read_address=..., agent_row=None)
        self.assertEqual(log, [
            ("worktree",), ("ignore_scratch",), ("has_transcript", rule_script.Like(sid="s1")), ("has_worktree",),
            ("clear_address", 2), ("tier_choice",), ("tier_model", "std"), ("worker_options", "task-1-2", "sonnet", "high", 2),
            ("clock",), ("resume", "full", ["--x"], DOOR, "/wt"), ("forget_sessions",), ("forget_sessions",),
            ("agent_row", "s2"), ("plugin_field",),
            ("write", {"sessions": [{"id": "s2", "kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": None, "resumed_from": "s1", "revision": 0}]}),
            ("forget_sessions",), ("stop_session", "s1"), ("forget_sessions",), ("note_resumed", 2), NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "resume", "filed": "T1", "at": "T1"}}})])

    def test_the_same_id_means_the_conversation_went_on(self):
        for new in (rules.Resumed(True, "", "", "s1"), rules.Resumed(True, "", "", None)):
            log = self.resume(resume=new, plugin_field=..., agent_row=..., **({"new_row": None} if new.sid is None else {}))
            self.assertEqual(log, [
                ("worktree",), ("ignore_scratch",), ("has_transcript", rule_script.Like(sid="s1")), ("has_worktree",),
                ("clear_address", 2), ("tier_choice",), ("tier_model", "std"),
                ("worker_options", "task-1-2", "sonnet", "high", 2), ("clock",), ("resume", "full", ["--x"], DOOR, "/wt"),
                ("forget_sessions",), *([("new_row", "/wt", 50.0, {"s1"})] if new.sid is None else []), ("forget_stopped", "s1"),
                ("note_resumed", 2), NEW,
                ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "resume", "filed": "T1", "at": "T1"}}})])

    def test_a_rowless_session_that_agents_does_not_list_yet_is_said(self):
        t = task(sessions=[entry("s1")])
        rowless = session(live=False, pid=None, rowless=True)
        for row, lines in ((None, 1), ({"id": "s1"}, 0)):
            log = self.resume(rowless, t=copy.deepcopy(t), sessions_of=[], session=rowless, resume=rules.Resumed(True, "", "", "s1"),
                              agent_row=row, plugin_field=...)
            found = [c for c in log if c[0] == "say" and "does not list it yet" in c[2]]
            self.assertEqual(len(found), lines)
            if found:
                self.assertEqual(found[0], fell_back("#5: resumed s1, but claude agents does not list it yet"))

    def test_the_resume_passes_the_model_of_the_launch(self):
        for more, chosen, want in (({"model": "opus"}, {"model": "sonnet", "effort": "high"}, ("opus", None)),
                                   ({"model": "opus"}, {"model": "opus", "effort": "low"}, ("opus", "low")),
                                   ({}, None, ("sonnet", None)), ({}, {"model": "haiku", "effort": "low"}, ("haiku", "low"))):
            t = task(sessions=[entry("s1", attempt=2, **more)])
            ops = Script(t, tier_model=chosen, worker_options=["o"], **({} if more.get("tier") else {"tier_choice": "std"}))
            self.assertEqual(rules.resume_options(t, ops, session()), ["o"])
            self.assertEqual(ops.log, [("tier_choice",), ("tier_model", "std"), ("worker_options", "task-1-2", *want, 2)])

    def test_the_resume_takes_the_stored_tier_and_the_given_name(self):
        t = task(sessions=[entry("s1", tier="deep", verify_kind="code")])
        self.assertEqual(lifecycle.stored_choice(t)["tier"], "deep")
        ops = Script(t, tier_model=None, worker_options=[])
        rules.resume_options(t, ops, session(), name="r1")
        self.assertEqual(ops.log, [("tier_model", "deep"), ("worker_options", "r1", "sonnet", None, 2)])

    def test_the_recorded_name_comes_before_the_sessions_own(self):
        t = task(sessions=[entry("s1", name="first")])
        ops = Script(t, tier_choice="std", tier_model=None, worker_options=[])
        rules.resume_options(t, ops, session())
        self.assertEqual(ops.log, [("tier_choice",), ("tier_model", "std"), ("worker_options", "first", "sonnet", None, 2)])

    def test_the_options_fall_back_to_the_session_name_then_the_task(self):
        for name, want in (("s-name", "s-name"), ("", "task-1")):
            s = session()
            s.name = name
            ops = Script(task(), tier_choice="std", tier_model=None, worker_options=[])
            rules.resume_options(task(), ops, s)
            self.assertEqual(ops.log, [("tier_choice",), ("tier_model", "std"), ("worker_options", want, "sonnet", None, 2)])

    def test_one_resume_delivers_every_waiting_message_of_the_attempt(self):
        table = {**listed(5, via="pending"), "6": entry_of("socket"), "7": entry_of("pending", seen=True),
                 "8": {**entry_of("pending"), "attempt": 1}, "9": entry_of("resume", at="T0")}
        ops = Script(task(), now="T2")
        self.assertEqual(rules.settle(ops, table, table["5"], "resume"), "resume")
        self.assertEqual({k: (v["via"], v.get("at")) for k, v in table.items()},
                         {"5": ("resume", "T2"), "6": ("resume", "T2"), "7": ("pending", None), "8": ("pending", None),
                          "9": ("resume", "T0")})

    def test_a_socket_settles_only_its_own_message(self):
        table = {"5": entry_of(), "6": entry_of()}
        rules.settle(Script(task(), now="T2"), table, table["5"], "socket")
        self.assertEqual(table["6"], entry_of())


class AskEventsTest(Case):
    def events(self, rows, t, **given):
        ops = Script(t, **{"minutes_since": 0, **given})
        dirty = rules.ask_events(t, context(), ops, 2, rules.Thread(rows, t, 2), mailrows.mailbox_table(t))
        return dirty, ops.log

    def test_a_new_ask_is_said_and_marked_seen(self):
        t = task()
        table = mailrows.mailbox_table(t)
        ops = Script(t, minutes_since=0)
        self.assertTrue(rules.ask_events(t, context(), ops, 2, rules.Thread([ask()], t, 2), table))
        self.assertEqual(table, {"3": {"kind": "ask", "attempt": 2, "seen": True}})
        self.assertEqual(ops.log, [said(
            "asked", "#3 by task-1-2: Which?",
            "run.py answer 1 --ask 3 --file <answer.md>; or, when only the operator can answer, run.py add \"<question>\" "
            "--type decision --meta decider=operator --meta ask=3 CARD --blocks 1, then run.py answer 1 --ask 3 --decision <id>"),
            ("minutes_since", "T0")])

    def test_an_ask_that_does_not_block_says_so(self):
        dirty, log = self.events([ask(body="Question: Which?\nBlocking: no\n")], task())
        self.assertEqual(log, [
            said("asked", "#3 by task-1-2: Which? (does not block; the worker goes on with its Default)", 'run.py answer 1 --ask 3 --file <answer.md>; or, when only the operator can answer, run.py add "<question>" --type decision --meta decider=operator --meta ask=3 CARD --blocks 1, then run.py answer 1 --ask 3 --decision <id>'),
            ("minutes_since", "T0")])

    def test_a_seen_blocking_ask_is_asked_again_and_due_after_the_minutes(self):
        t = task(mailbox={"3": {"seen": True}})
        dirty, log = self.events([ask()], t, minutes_since=30)
        self.assertEqual((dirty, log), (False, [
            said("asking", "#3 waits for an answer: Which?"), ("minutes_since", "T0"),
            said("ask-due", "#3 has had no answer for 30 minutes", "run.py answer 1 --ask 3 --default (the worker's Default: A)")]))

    def test_a_seen_ask_that_does_not_block_is_silent_until_due(self):
        t = task(mailbox={"3": {"seen": True}})
        self.assertEqual(self.events([ask(body="Question: q\nBlocking: no\n")], t, minutes_since=29),
                         (False, [("minutes_since", "T0")]))

    def test_a_carried_ask_is_left(self):
        t = task(mailbox={"3": {"carried": True}})
        ops = Script(t)
        self.assertFalse(rules.ask_events(t, context(), ops, 2, rules.Thread([ask()], t, 2), mailrows.mailbox_table(t)))
        self.assertEqual(ops.log, [])


class AckSeenTest(Case):
    def seen(self, entry, rows, row=None):
        t = task(mailbox=listed(5))
        ops = Script(t)
        out = rules.ack_seen(context(), ops, 2, rules.Thread(rows, t, 2), row or message(), entry)
        return out, entry, ops.log

    def test_an_ack_is_said_once(self):
        ack = message(9, "ack", body="Re: #5\nAction: done\n", by="task-1-2")
        self.assertEqual(self.seen({"via": "socket"}, [ack]), (True, {"via": "socket", "seen": True}, [
            said("steer-seen", "#5 acked by task-1-2 (via socket): done")]))
        self.assertEqual(self.seen({"seen": True}, [ack]), (False, {"seen": True}, []))

    def test_an_answer_settled_without_an_ack_is_seen_in_silence(self):
        self.assertEqual(self.seen({}, [message(9, "ack", body="Re: #6\n")]), (True, {"seen": True}, []))
        out, _, log = self.seen({"via": "resume"}, [message(9, "ack", body="Re: #5\nAction: a\n", by="w")],
                                row=message(5, "answer"))
        self.assertEqual(log, [said("answer-seen", "#5 acked by w (via resume): a")])


class MailboxEventsTest(Case):
    def events(self, rows, t, deliver_ok=True, drop="", **given):
        ops = Script(t, **rule_script.without({"minutes_since": 0, **given}, drop))
        out = rules.mailbox_events(t, context(), ops, 2, rules.Thread(rows, t, 2), deliver_ok=deliver_ok)
        return out, ops.log

    def test_a_carried_or_unlisted_message_is_left_and_a_new_ask_is_written(self):
        t = task(mailbox=listed(5, carried=True))
        out, log = self.events([message()], t, drop="minutes_since")
        self.assertEqual((out, log), (False, []))

    def test_an_acked_message_is_written_as_seen(self):
        t = task(mailbox=listed(5, via="socket"))
        rows = [message(), message(9, "ack", body="Re: #5\nAction: ok\n", by="w")]
        out, log = self.events(rows, t, drop="minutes_since")
        self.assertEqual((out, log), (False, [said("steer-seen", "#5 acked by w (via socket): ok"),
                                              saved(listed(5, via="socket", seen=True))]))

    def test_a_resume_with_no_ack_is_said_and_not_delivered_again(self):
        t = task(mailbox=listed(5, via="resume", at="T0"))
        out, log = self.events([message()], t, minutes_since=10)
        self.assertEqual(log, [("minutes_since", "T0"), said(
            "steer-pending", "#5 (steer) has no ack 10 minutes after the resume; it is not delivered again",
            "run.py stop 1 and look at the session; the message stays in the thread")])
        self.assertEqual(self.events([message()], t, minutes_since=9)[1], [("minutes_since", "T0")])

    def test_nothing_is_delivered_when_record_must_not(self):
        t = task(mailbox=listed(5, via="pending"))
        self.assertEqual(self.events([message()], t, deliver_ok=False)[1], [("minutes_since", None)])

    def test_a_socket_post_is_retried_only_once_late(self):
        t = task(mailbox=listed(5, via="socket", at="T0"))
        self.assertEqual(self.events([message()], t, minutes_since=9)[1], [("minutes_since", "T0")])

    def test_a_retry_writes_what_is_pending_first_and_then_delivers(self):
        t = task(mailbox=listed(5, via="pending", filed="T0"))
        stop = RuntimeError("delivery is not allowed here")
        with self.assertRaises(RuntimeError):
            self.events([ask(), message()], t, check_can_deliver=stop)
        self.assertEqual(rule_script.SCRIPTS_MADE[-1].log, [
            said("asked", "#3 by task-1-2: Which?", 'run.py answer 1 --ask 3 --file <answer.md>; or, when only the operator can answer, run.py add "<question>" --type decision --meta decider=operator --meta ask=3 CARD --blocks 1, then run.py answer 1 --ask 3 --decision <id>'),
            ("minutes_since", "T0"), ("minutes_since", None),
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "pending", "filed": "T0"}, "3": {"kind": "ask", "attempt": 2, "seen": True}}}),
            ("check_can_deliver",)])
        rule_script.SCRIPTS_MADE.clear()

    def retry(self, via="pending", minutes=10, word="pending", drop="", **given):
        t = task(mailbox=listed(5, via=via, filed="T0", at="T0"))
        ops = Script(t, **rule_script.without({"minutes_since": minutes, **given}, drop))
        original = rules.deliver
        rules.deliver = lambda *args, **kw: word
        self.addCleanup(setattr, rules, "deliver", original)
        out = rules.retry_delivery(t, context(), ops, 2, message(), mailrows.mailbox_table(t)["5"])
        return out, ops.log

    def test_a_retry_that_ends_the_attempt_says_nothing_more(self):
        self.assertEqual(self.retry(word="died", drop="minutes_since"), (True, []))

    def test_a_message_that_stays_undelivered_too_long_is_said(self):
        stop = "run.py stop 1 and look at the session; the message stays in the thread"
        self.assertEqual(self.retry(sessions_of=[]), (False, [
            ("minutes_since", "T0"), ("sessions_of", "task", 2),
            said("steer-pending", "#5 (steer) is not delivered after 10 minutes", stop)]))
        log = self.retry(via="socket", sessions_of=[session(status="busy")])[1]
        self.assertEqual(log, [
            ("minutes_since", "T0"), ("sessions_of", "task", 2),
            said("steer-pending", "#5 (steer) was posted and has no ack after 10 minutes", "run.py steer 1 --file <same text> --interrupt, to stop and resume the worker")])
        self.assertEqual(self.retry(sessions_of=[session()])[1][-1][3], stop)

    def test_a_delivered_or_young_message_is_not_said(self):
        self.assertEqual(self.retry(via="resume", drop="minutes_since"), (False, []))
        self.assertEqual(self.retry(minutes=9), (False, [("minutes_since", "T0")]))

    def test_a_retry_in_the_loop(self):
        t = task(mailbox=listed(5, via="pending", filed="T0"))
        ops = Script(t, minutes_since=0, now="T1", inbox_command="inbox", rows=[{"kind": "task", "attempt": 2, "status": "PASS"}])
        out = rules.mailbox_events(t, context(), ops, 2, rules.Thread([message()], t, 2))
        log = ops.log
        self.assertEqual(log, [
            ("minutes_since", None), ("check_can_deliver",), NEW, ("inbox_command", 2), ("rows",),
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "pending", "filed": "T0", "carried": True}}})])
        self.assertFalse(out)


class FileTest(Case):
    def test_an_answer_that_was_filed_and_not_listed_is_adopted(self):
        rows = [message(4, "answer", body="Re: #3\nAnswer: A\n"), message(8, "answer", body="Re: #3\nAnswer: A\n")]
        t = task(mailbox=listed(4, kind="answer"))
        ops = Script(t, now="T1")
        row = rules.file_message(t, ops, 2, "answer", "manager", "ANSWERED", "Re: #3\nAnswer: A", rows=rows)
        self.assertEqual(row["id"], 8)
        entry = {"kind": "answer", "attempt": 2, "via": "pending", "filed": "T1", "at": "T1"}
        self.assertEqual(ops.log, [("now",), ("now",), ("write", {"mailbox": {**listed(4, kind="answer"), "8": entry},
                                                                  "mailbox_ids": {"2": [8]}})])

    def test_only_an_unlisted_row_of_this_text_and_author_newer_than_the_listed_one_is_adopted(self):
        t = task(mailbox=listed(5, kind="answer"))
        rows = [message(5, "answer", body="Re: #3\nA"), message(2, "answer", body="Re: #3\nA"),
                message(7, "answer", body="Re: #3\nB"), message(8, "answer", body="Re: #3\nA", by="operator"),
                message(9, "steer", body="Re: #3\nA"), message(10, "answer", attempt=1, body="Re: #3\nA")]
        self.assertIsNone(rules.unlisted_message(rows, t, 2, "answer", "manager", "Re: #3\nA"))
        rows.append(message(11, "answer", body=" Re: #3\nA\n"))
        self.assertEqual(rules.unlisted_message(rows, t, 2, "answer", "manager", "Re: #3\nA")["id"], 11)

    def test_a_listed_row_of_another_kind_or_ask_does_not_hide_an_unlisted_answer(self):
        rows = [message(8, "answer", body="Re: #3\nA"), message(9, "steer", body="Re: #3\nA"),
                message(10, "answer", body="Re: #4\nA")]
        t = task(mailbox={**listed(9), **listed(10, kind="answer")})
        self.assertEqual(rules.unlisted_message(rows, t, 2, "answer", "manager", "Re: #3\nA")["id"], 8)

    def test_only_an_answer_with_rows_to_look_at_is_adopted(self):
        for kind, rows in (("answer", None), ("steer", [message(8, body="Steer: go\n")])):
            ops = Script(task(), now="T1", add_row={"id": 9})
            self.assertEqual(rules.file_message(ops.task, ops, 2, kind, "manager", "SENT", "Steer: go\n", rows=rows)["id"], 9)
            entry = {"kind": kind, "attempt": 2, "via": "pending", "filed": "T1", "at": "T1"}
            self.assertEqual(ops.log, [("add_row", kind, 2, "manager", "SENT", "Steer: go\n"), NEW, NEW,
                                       ("write", {"mailbox": {"9": entry}, "mailbox_ids": {"2": [9]}})])

    def test_a_steer_is_always_filed_anew_and_the_ids_are_kept(self):
        t = task(mailbox_ids={"1": [2], "2": [3]})
        ops = Script(t, now=answers("T1", "T2"), add_row={"id": 9})
        rules.file_message(t, ops, 2, "steer", "operator", "SENT", "Steer: go\n", rows=[message(8, body="Steer: go\n")])
        self.assertEqual(ops.log, [
            ("add_row", "steer", 2, "operator", "SENT", "Steer: go\n"), NEW, NEW,
            ("write", {"mailbox": {"9": {"kind": "steer", "attempt": 2, "via": "pending", "filed": "T1", "at": "T2"}}, "mailbox_ids": {"1": [2], "2": [3, 9]}})])


def args(**more):
    return types.SimpleNamespace(**{"ask": None, "supersede": False, "default": False, "decision": None, "file": "f.md",
                                    "by": "manager", "kind": "info", "interrupt": False, "anyway": False, **more})


class ForbiddenStepTest(Case):
    def check(self, text, t=None, anyway=False):
        rules.refuse_forbidden_step(t or task(), text, anyway)

    def test_a_step_that_a_worker_may_not_do_is_refused(self):
        for text, step in (("Merge origin/main into your branch to clear the conflict.", "merge"), ("Then run git merge main", "merge"),
                           ("When main has moved, merge main into it.", "merge"), ("Please rebase onto main first.", "rebase"),
                           ("Fix it and push the branch.", "push"), ("git push -f", "push"), ("force-push when done", "push"),
                           ("Amend the last commit.", "amend"), ("git commit --amend", "amend"), ("Squash your commits into one.", "squash"),
                           ("git reset --hard HEAD~1", "reset"), ("Do not wait. Rebase now.", "rebase")):
            with self.subTest(text):
                message, _ = self.refused(lambda: self.check(text))
                self.assertIn(f"asks the worker to {step} ", message)
                self.assertIn("--anyway", message)
                self.check(text, anyway=True)

    def test_a_text_that_only_mentions_a_step_goes_out(self):
        for text in ("Do not merge main into your branch.", "Don't rebase, amend the commit, or push the branch.", "Never git push.",
                     "The merge conflict is in a.py; keep both lines.", "After the rebase, a.py has two imports.", "I will merge main into the branch later.",
                     "Merge the two functions into one.", "Push the check down into the model.", "Reset the counter in the test.",
                     "Amend the docs.", "Look at a.py first."):
            with self.subTest(text):
                self.check(text)

    def test_a_rebase_round_may_speak_of_its_own_work(self):
        t = task(round="rebase", round_from="a" * 40)
        self.check("Rebase onto main and merge origin/main where it conflicts.", t)
        self.assertIn("push", self.refused(lambda: self.check("Push the branch.", t))[0])
        self.assertIn("rebase", self.refused(lambda: self.check("Rebase onto main.", task(round="ci-fix", round_from="a" * 40)))[0])


class AskedRowTest(Case):
    def asked(self, rows, **more):
        t = task(mailbox=listed(4, kind="answer"))
        return rules.asked_row(t, args(**more), rows, rules.Thread(rows, t, 2), 2)

    def refusal(self, rows, **more):
        return self.refused(lambda: self.asked(rows, **more))[0]

    def test_the_last_open_ask_or_the_named_one(self):
        rows = [ask(1), ask(3)]
        self.assertEqual(self.asked(rows)["id"], 3)
        self.assertEqual(self.asked(rows, ask=1)["id"], 1)
        self.assertEqual(self.asked([ask(1), ask(3), ask(5)], ask=3)["id"], 3)

    def test_refusals(self):
        self.assertEqual(self.refusal([], ask=3), "#1 has no ask #3; run.py inbox 1 lists them")
        self.assertEqual(self.refusal([message(3)], ask=3), "#1 has no ask #3; run.py inbox 1 lists them")
        self.assertEqual(self.refusal([]), "#1 attempt 2 has no open ask; run.py inbox 1 shows its thread")
        self.assertEqual(self.refusal([ask(3, attempt=1)], ask=3),
                         "ask #3 is of attempt 1; #1 is on attempt 2, so that worker is gone. Its thread is pasted into the next "
                         "brief; put the answer in the task notes (tg edit 1 --notes ...) if it still matters")
        self.assertEqual(self.refusal([ask(), {"id": 9, "kind": "task", "attempt": 2, "status": "PASS"}], ask=3),
                         "#1 attempt 2 has ended; write the text in the task notes (tg edit 1 --notes ...) so the next brief "
                         "carries it")
        rows = [ask(), message(4, "answer", body="Re: #3\n")]
        self.assertEqual(self.refusal(rows, ask=3), "ask #3 is already answered by #4; --supersede files a new answer")
        self.assertEqual(self.asked(rows, ask=3, supersede=True)["id"], 3)


def row(body):
    return {"body": body}


class DecisionTest(Case):
    def text(self, *rows):
        ops = Script(task(), decision_rows=list(rows))
        return rules.decision_answer_text(context(), ops, {"id": 9}), ops.log

    def test_the_chosen_option_with_its_label_and_note(self):
        self.assertEqual(self.text(), ("", [("decision_rows", 9)]))
        self.assertEqual(self.text(row("A||||"))[0], "A")
        self.assertEqual(self.text(row("A|Lab|Note||"))[0], "A: Lab\nNote")

    def test_a_custom_answer_with_the_plan(self):
        self.assertEqual(self.text(row("custom|||Mine|"))[0], "Mine")
        self.assertEqual(self.text(row("custom|||Mine|"), row("||||P"))[0], "Mine\n\nPlan: P")

    def node(self, **more):
        return {"id": 9, "type": "decision", "status": "done", "meta": {"ask": 3}, "notes": " <!--x-->N ", **more}

    def source(self, node, *rows):
        ops = Script(task(), show=node, **({"decision_rows": list(rows)} if node["type"] == "decision" else {}))
        return rules.decision_source(context(), ops, 9, ask()), ops.log

    def test_the_decision_answer_or_its_notes(self):
        out, log = self.source(self.node(), row("A||||"))
        self.assertEqual((out, log), (("A", "decision #9"), [("show", 9), ("decision_rows", 9), ("decision_rows", 9)]))
        self.assertEqual(self.source(self.node(status="todo"), row("A||||"))[0][0], "A")
        self.assertEqual(self.source(self.node())[0][0], "N")

    def test_refusals(self):
        def refusal(node, *rows):
            return self.refused(lambda: self.source(node, *rows))[0]
        self.assertEqual(refusal(self.node(type="task")), "#9 is not a decision")
        self.assertEqual(refusal(self.node(), row("custom|||Mine|")),
                         "decision #9 was answered in the owner's own words and waits for your re-plan: run.py decide 9 "
                         "--replanned --note-file <plan>, then answer the worker")
        self.assertEqual(refusal(self.node(status="todo")),
                         "#9 is not a decision that is done; answer it first (run.py decide 9 --choice <key>)")
        self.assertEqual(refusal(self.node(meta={"ask": 4})), "decision #9 was not made for ask #3: it needs --meta ask=3")
        self.assertEqual(refusal(self.node(meta=None)), "decision #9 was not made for ask #3: it needs --meta ask=3")
        self.assertEqual(refusal(self.node(notes="<!--x-->")), "decision #9 has no notes; the answer goes in them")
        self.assertEqual(refusal(self.node(notes=None)), "decision #9 has no notes; the answer goes in them")
        card = {"ask": 3, "context": "Why.", "options": [{"key": "A", "label": "Go"}], "recommended": "A", "default": "hold", "long_term": "A."}
        notes = decision_rules.card_notes(card)
        self.assertEqual(refusal(self.node(meta=card, notes=notes)), "decision #9 has no notes; the answer goes in them")
        self.assertEqual(self.source(self.node(meta=card, notes=notes + "\n\nTake A."))[0][0], "Take A.")
        self.assertEqual(self.source(self.node(), row("custom|||Mine|"), row("||||P"))[0][0], "Mine\n\nPlan: P")


class CommandTest(Case):
    def setUp(self):
        super().setUp()
        self.delivered = []
        original = rules.deliver

        def deliver(t, ctx, ops, row, interrupt=False, name=None):
            self.delivered.append((row, interrupt))
            return self.word
        rules.deliver, self.word = deliver, "socket"
        self.addCleanup(setattr, rules, "deliver", original)

    def answer(self, a, rows=None, **given):
        t = task()
        ops = Script(t, **{"refuse_unless_running": 2, "rows": rows or [ask()], "now": "T1",
                           "add_row": {"id": 4}, **given})
        rules.answer(t, context(), ops, a)
        return ops.log

    def filed(self, log):
        return next(c[1:] for c in log if c[0] == "add_row")

    def test_an_answer_from_a_file(self):
        log = self.answer(args(), read_text="Yes")
        self.assertEqual(log, [
            ("restore_sessions",), ("refuse_unless_running",), ("rows",), ("read_text", "f.md"),
            ("add_row", "answer", 2, "manager", "ANSWERED", "Re: #3\nAnswer: Yes\nSource: manager\n"), NEW, NEW,
            ("write", {"mailbox": {"4": {"kind": "answer", "attempt": 2, "via": "pending", "filed": "T1", "at": "T1"}}, "mailbox_ids": {"2": [4]}}),
            said("answered", "#4 answers ask #3 (manager); posted to its socket; the worker's ack proves delivery", "run.py record shows answer-seen when the worker acks")])

    def test_the_default_of_the_worker_and_a_decision(self):
        filed = self.filed(self.answer(args(default=True)))
        self.assertEqual(filed, ("answer", 2, "manager", "ANSWERED", "Re: #3\nAnswer: A\nSource: default\n"))
        node = {"id": 9, "type": "decision", "status": "done", "meta": {"ask": 3}, "notes": "N"}
        log = self.answer(args(decision=9), show=node, decision_rows=[])
        self.assertEqual(log, [
            ("restore_sessions",), ("refuse_unless_running",), ("rows",), ("show", 9), ("decision_rows", 9),
            ("decision_rows", 9), ("add_row", "answer", 2, "manager", "ANSWERED", "Re: #3\nAnswer: N\nSource: decision #9\n"),
            NEW, NEW,
            ("write", {"mailbox": {"4": {"kind": "answer", "attempt": 2, "via": "pending", "filed": "T1", "at": "T1"}}, "mailbox_ids": {"2": [4]}}),
            said("answered", "#4 answers ask #3 (decision #9); posted to its socket; the worker's ack proves delivery", "run.py record shows answer-seen when the worker acks")])

    def test_a_died_session_has_no_next_step(self):
        self.word = "died"
        log = self.answer(args(default=True))
        self.assertEqual(log, [
            ("restore_sessions",), ("refuse_unless_running",), ("rows",),
            ("add_row", "answer", 2, "manager", "ANSWERED", "Re: #3\nAnswer: A\nSource: default\n"), NEW, NEW,
            ("write", {"mailbox": {"4": {"kind": "answer", "attempt": 2, "via": "pending", "filed": "T1", "at": "T1"}}, "mailbox_ids": {"2": [4]}}),
            ("say", "answered", "#4 answers ask #3 (default); the session could not be resumed; filed DIED", None, {"attempt": 2})])

    def steer(self, a=None, s=..., verifiers=(), rows=None, **given):
        t = task()
        sessions = {("task",): [] if s is None else [s if s is not ... else session()], ("verify",): list(verifiers)}
        ops = Script(t, **{"refuse_unless_running": 2, "rows": rows or [], "sessions_of": lambda kind, attempt=None: sessions[(kind,)],
                           **given})
        rules.steer(t, context(), ops, a or args())
        return ops.log

    def test_a_steer_is_filed_and_delivered(self):
        log = self.steer(args(interrupt=True, by="operator"), read_text="go", add_row={"id": 5}, now="T1")
        self.assertEqual(log, [
            ("restore_sessions",), ("refuse_unless_running",), ("rows",), ("sessions_of", "task", 2),
            ("sessions_of", "verify"), ("read_text", "f.md"),
            ("add_row", "steer", 2, "operator", "SENT", "Steer: go\nKind: info\n"), NEW, NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "pending", "filed": "T1", "at": "T1"}}, "mailbox_ids": {"2": [5]}}),
            said("steered", "#5 info by operator; posted to its socket; the worker's ack proves delivery", "run.py record shows steer-seen when the worker acks")])
        self.assertEqual(self.delivered, [({"id": 5}, True)])
        self.word = "died"
        log = self.steer(read_text="go", add_row={"id": 5}, now="T1")
        self.assertEqual(log, [
            ("restore_sessions",), ("refuse_unless_running",), ("rows",), ("sessions_of", "task", 2),
            ("sessions_of", "verify"), ("read_text", "f.md"),
            ("add_row", "steer", 2, "manager", "SENT", "Steer: go\nKind: info\n"), NEW, NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "pending", "filed": "T1", "at": "T1"}}, "mailbox_ids": {"2": [5]}}),
            ("say", "steered", "#5 info by manager; the session could not be resumed; filed DIED", None, {"attempt": 2})])

    GONE = "#1 has no live worker in attempt 2; write it in the task notes for the next brief (tg edit 1 --notes ...)"

    def test_a_verifier_takes_no_steer(self):
        message_, _ = self.refused(lambda: self.steer(s=session(live=False), verifiers=[session("v")]))
        self.assertEqual(message_, "#1 has a verifier session v (s); a verifier is read only and takes no steer. Stop it with "
                         "run.py record, or start another with run.py verify 1 --again")
        self.assertEqual(self.refused(lambda: self.steer(s=None, verifiers=[session("v", live=False)]))[0], self.GONE)

    def test_a_verifier_with_no_worker_takes_no_steer(self):
        message_, _ = self.refused(lambda: self.steer(s=None, verifiers=[session("v")]))
        self.assertEqual(message_, "#1 has a verifier session v (s); a verifier is read only and takes no steer. Stop it with "
                         "run.py record, or start another with run.py verify 1 --again")

    def test_a_verifier_beside_a_live_worker_does_not_stop_the_steer(self):
        log = self.steer(verifiers=[session("v")], read_text="go", add_row={"id": 5}, now="T1")
        self.assertEqual(log, [
            ("restore_sessions",), ("refuse_unless_running",), ("rows",), ("sessions_of", "task", 2),
            ("sessions_of", "verify"), ("read_text", "f.md"),
            ("add_row", "steer", 2, "manager", "SENT", "Steer: go\nKind: info\n"), NEW, NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "pending", "filed": "T1", "at": "T1"}}, "mailbox_ids": {"2": [5]}}),
            said("steered", "#5 info by manager; posted to its socket; the worker's ack proves delivery", "run.py record shows steer-seen when the worker acks")])

    def test_no_worker_to_steer(self):
        report = {"id": 2, "kind": "task", "attempt": 2, "status": "PASS"}
        self.assertEqual(self.refused(lambda: self.steer(rows=[report]))[0], self.GONE)
        self.assertEqual(self.refused(lambda: self.steer(s=None))[0], self.GONE)
        self.assertEqual(self.refused(lambda: self.steer(s=session(live=False)))[0], self.GONE)
        log = self.steer(s=session(live=False), rows=[ask()], read_text="go", add_row={"id": 5}, now="T1")
        self.assertEqual(log, [
            ("restore_sessions",), ("refuse_unless_running",), ("rows",), ("sessions_of", "task", 2),
            ("sessions_of", "verify"), ("read_text", "f.md"),
            ("add_row", "steer", 2, "manager", "SENT", "Steer: go\nKind: info\n"), NEW, NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "pending", "filed": "T1", "at": "T1"}}, "mailbox_ids": {"2": [5]}}),
            said("steered", "#5 info by manager; posted to its socket; the worker's ack proves delivery", "run.py record shows steer-seen when the worker acks")])

    def test_a_finding_steer_comes_only_from_revise(self):
        self.assertEqual(self.refused(lambda: rules.refuse_finding_steer(1, "finding"))[0],
                         "a finding steer comes only from run.py revise 1, which relays a verifier's blocking lines")
        self.assertIsNone(rules.refuse_finding_steer(1, "info"))


class WholeLogTest(Case):
    """Every call of the long paths, in order."""

    def resume(self, s, t, out, table_after, **given):
        given = {"sessions_of": [s], "worktree": "/wt", "has_transcript": True, "has_worktree": True, "tier_choice": "std",
                 "tier_model": None, "worker_options": ["--x"], "clock": 50.0, "resume": out, "now": "T1", "inbox_command": "inbox",
                 "rows": [], **given}
        ops = Script(t, **given)
        rules.deliver(t, context(), ops, message())
        self.assertEqual(mailrows.mailbox_table(t), table_after)
        return ops.log

    def head(self, s):
        return [NEW, ("inbox_command", 2), ("rows",), ("sessions_of", "task", 2), ("worktree",), ("ignore_scratch",),
                ("has_transcript", s), ("has_worktree",), ("clear_address", 2), ("tier_choice",), ("tier_model", "std"),
                ("worker_options", "task-1-2", "sonnet", None, 2), ("clock",), ("resume", "full", ["--x"], DOOR, "/wt"),
                ("forget_sessions",)]

    PENDING = {"5": {"kind": "steer", "attempt": 2, "via": "pending", "filed": "T1"}}
    SETTLED = {"5": {"kind": "steer", "attempt": 2, "via": "resume", "filed": "T1", "at": "T1"}}

    def test_a_copy_of_the_conversation_with_no_printed_id(self):
        s, t = session(live=False, pid=None), task()
        log = self.resume(s, t, rules.Resumed(True, "", "", None), self.SETTLED, new_row="s2", agent_row=None, plugin_field={})
        entry_ = {"id": "s2", "kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": None,
                  "resumed_from": "s1", "revision": 0}
        self.assertEqual(log, self.head(s) + [
            ("new_row", "/wt", 50.0, {"s1"}), ("forget_sessions",), ("agent_row", "s2"), ("plugin_field",),
            ("write", {"sessions": [entry_]}), ("forget_sessions",), ("note_resumed", 2), NEW, saved(self.SETTLED)])

    def test_the_conversation_goes_on_under_its_own_id_in_a_revision(self):
        s = session(live=False, pid=None, rowless=True)
        t = task(revision=1, sessions=[entry("s1")])
        log = self.resume(s, t, rules.Resumed(True, "", "", "s1"), self.SETTLED, agent_row=None,
                          worker_options=["--x"], tier_model=None)
        self.assertEqual(log, [
            NEW, ("inbox_command", 2), ("rows",), ("sessions_of", "task", 2), ("worktree",), ("ignore_scratch",),
            ("has_transcript", rule_script.Like(sid="s1")), ("has_worktree",), ("clear_address", 2), ("tier_choice",),
            ("tier_model", "std"), ("worker_options", "task-1-2", "sonnet", None, 2), ("clock",),
            ("resume", "full", ["--x"], DOOR, "/wt"), ("forget_sessions",), ("agent_row", "s1"),
            said("deliver-fallback", "#5: resumed s1, but claude agents does not list it yet", session="s1"),
            ("forget_stopped", "s1"),
            ("write", {"sessions": [{"id": "s1", "kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "sessionId": "full-s1", "revision": 1}]}),
            ("forget_sessions",), ("note_resumed", 2), NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "resume", "filed": "T1", "at": "T1"}}})])

    def test_a_resume_that_fails_for_another_reason(self):
        s, t = session(live=False, pid=None), task()
        log = self.resume(s, t, rules.Resumed(False, "", "no credit", None), {})
        self.assertEqual(log, self.head(s) + [fell_back("#5: claude --resume failed (no credit); record tries again")])

    def test_a_lost_transcript(self):
        s, t = session(live=False, pid=None), task()
        ops = Script(t, sessions_of=[s], worktree="/wt", has_transcript=False, now="T1", inbox_command="inbox", rows=[],
                     add_row={}, retry_next="R")
        self.assertEqual(rules.deliver(t, context(), ops, message()), "died")
        self.assertEqual(ops.log, [
            NEW, ("inbox_command", 2), ("rows",), ("sessions_of", "task", 2), ("worktree",), ("ignore_scratch",),
            ("has_transcript", rule_script.Like(sid="s1")),
            ("add_row", "task", 2, "manager", "DIED", "session s1 idle/working, no result; the conversation cannot be resumed: its transcript is gone"),
            ("rows",), ("retry_next", 2, "died"),
            said("died", "filed DIED (the conversation cannot be resumed: its transcript is gone)", "R", session="s1")])

    def test_a_process_that_stays(self):
        s, t = session(status="busy"), task()
        ops = Script(t, sessions_of=[s], worktree="/wt", agent_row={"pid": 7}, now="T1", inbox_command="inbox", rows=[])
        rules.deliver(t, context(), ops, message(), interrupt=True)
        self.assertEqual(ops.log, [
            NEW, ("inbox_command", 2), ("rows",), ("sessions_of", "task", 2), ("worktree",), ("ignore_scratch",),
            ("stop_session", "s1"), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5),
            ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"), ("wait", 0.5), ("agent_row", "s1"),
            said("deliver-fallback", "#5: the process (pid 7) did not exit after claude stop; record tries again", "run.py stop 1", session="s1")])

    def test_a_failed_session_that_waits_is_said_to_be_failed(self):
        s, t = session(state="failed", waiting="permission"), task()
        ops = Script(t, sessions_of=[s], now="T1", inbox_command="inbox", rows=[])
        rules.deliver(t, context(), ops, message())
        self.assertEqual(ops.log, [
            NEW, ("inbox_command", 2), ("rows",), ("sessions_of", "task", 2),
            said("deliver-fallback", "#5: session s1 failed; record ends the attempt", "run.py launch 1, or run.py abandon 1", session="s1")])

    def command(self, function, a, t, **given):
        original = rules.deliver
        rules.deliver = lambda *x, **k: "socket"
        self.addCleanup(setattr, rules, "deliver", original)
        ops = Script(t, **given)
        function(t, context(), ops, a)
        return ops.log

    def test_answer(self):
        t = task()
        log = self.command(rules.answer, args(), t, refuse_unless_running=2, rows=[ask()], read_text="Yes", add_row={"id": 4},
                           now="T1")
        table = {"4": {"kind": "answer", "attempt": 2, "via": "pending", "filed": "T1", "at": "T1"}}
        self.assertEqual(log, [
            ("restore_sessions",), ("refuse_unless_running",), ("rows",), ("read_text", "f.md"),
            ("add_row", "answer", 2, "manager", "ANSWERED", "Re: #3\nAnswer: Yes\nSource: manager\n"), NEW, NEW,
            ("write", {"mailbox": table, "mailbox_ids": {"2": [4]}}),
            said("answered", "#4 answers ask #3 (manager); posted to its socket; the worker's ack proves delivery",
                 "run.py record shows answer-seen when the worker acks")])

    def test_steer(self):
        t = task()
        sessions = {("task",): [session()], ("verify",): []}
        log = self.command(rules.steer, args(), t, refuse_unless_running=2, rows=[], read_text="go", add_row={"id": 5}, now="T1",
                           sessions_of=lambda kind, attempt=None: sessions[(kind,)])
        table = {"5": {"kind": "steer", "attempt": 2, "via": "pending", "filed": "T1", "at": "T1"}}
        self.assertEqual(log, [
            ("restore_sessions",), ("refuse_unless_running",), ("rows",), ("sessions_of", "task", 2), ("sessions_of", "verify"),
            ("read_text", "f.md"), ("add_row", "steer", 2, "manager", "SENT", "Steer: go\nKind: info\n"), NEW, NEW,
            ("write", {"mailbox": table, "mailbox_ids": {"2": [5]}}),
            said("steered", "#5 info by manager; posted to its socket; the worker's ack proves delivery",
                 "run.py record shows steer-seen when the worker acks")])

    def loop(self, rows, t, **given):
        ops = Script(t, **given)
        rules.mailbox_events(t, context(), ops, 2, rules.Thread(rows, t, 2))
        return ops.log

    def test_record_writes_what_it_saw_before_it_delivers(self):
        t = task(mailbox=listed(5, via="pending", filed="T0"))
        sent = []
        original = rules.retry_delivery
        rules.retry_delivery = lambda *x: sent.append(x[4]["id"]) or False
        self.addCleanup(setattr, rules, "retry_delivery", original)
        log = self.loop([ask(), message()], t, minutes_since=0)
        self.assertEqual(log, [
            said("asked", "#3 by task-1-2: Which?", 'run.py answer 1 --ask 3 --file <answer.md>; or, when only the operator can answer, run.py add "<question>" --type decision --meta decider=operator --meta ask=3 CARD --blocks 1, then run.py answer 1 --ask 3 --decision <id>'),
            ("minutes_since", "T0"), ("minutes_since", None),
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 2, "via": "pending", "filed": "T0"}, "3": {"kind": "ask", "attempt": 2, "seen": True}}}),
            ("check_can_deliver",)])
        self.assertEqual(sent, [5])

    def test_a_late_socket_post_is_delivered_again(self):
        t = task(mailbox=listed(5, via="socket", at="T0"))
        sent = []
        original = rules.retry_delivery
        rules.retry_delivery = lambda *x: sent.append(x[4]["id"]) or True
        self.addCleanup(setattr, rules, "retry_delivery", original)
        self.assertEqual(self.loop([message()], t, minutes_since=10), [("minutes_since", "T0"), ("check_can_deliver",)])
        self.assertEqual(sent, [5])

    def test_a_row_that_changed_nothing_keeps_what_an_earlier_one_changed(self):
        t = task(mailbox={**listed(5), **listed(6, seen=True)})
        rows = [message(5), message(6), message(9, "ack", body="Re: #5\n"), message(10, "ack", body="Re: #6\n")]
        self.assertEqual(self.loop(rows, t), [said("steer-seen", "#5 acked by manager (via None): "),
                                              saved({**listed(5, seen=True), **listed(6, seen=True)})])

    def test_the_newest_ack_is_said(self):
        t = task(mailbox=listed(5))
        rows = [message(5), message(9, "ack", body="Re: #5\nAction: one\n", by="a"), message(10, "ack", body="Re: #5\nAction: two\n", by="b")]
        self.assertEqual(self.loop(rows, t)[0], said("steer-seen", "#5 acked by b (via None): two"))

    def retry(self, t, entry_, **given):
        original = rules.deliver
        rules.deliver = lambda *x, **k: "pending"
        self.addCleanup(setattr, rules, "deliver", original)
        ops = Script(t, **given)
        rules.retry_delivery(t, context(), ops, 2, message(), entry_)
        return ops.log

    def test_the_age_of_a_pending_message_is_counted_from_its_filing(self):
        for via, stamp in (("pending", "filed"), ("socket", "at")):
            t = task(mailbox={"5": {"via": via, "filed": "filed", "at": "at"}})
            self.assertEqual(self.retry(t, {"via": "resume"}, minutes_since=0), [("minutes_since", stamp)])

    def test_the_entry_of_the_mailbox_counts_else_the_one_given(self):
        self.assertEqual(self.retry(task(), {"via": "pending", "filed": "g"}, minutes_since=0), [("minutes_since", "g")])
        self.assertEqual(self.retry(task(mailbox={"5": {"via": "resume"}}), {"via": "pending"}), [])

    def test_a_gone_conversation_is_died_with_no_word_of_a_retry(self):
        s, t = session(live=False, pid=None), task()
        out = rules.Resumed(False, "", "No conversation found with session ID: full", None)
        self.assertTrue(rules.GONE_CONVERSATION.search(out.stderr))
        log = self.resume(s, t, out, {}, add_row={}, retry_next="R")
        self.assertEqual(log, [
            NEW, ("inbox_command", 2), ("rows",), ("sessions_of", "task", 2), ("worktree",), ("ignore_scratch",),
            ("has_transcript", rule_script.Like(sid="s1")), ("has_worktree",), ("clear_address", 2), ("tier_choice",),
            ("tier_model", "std"), ("worker_options", "task-1-2", "sonnet", None, 2), ("clock",),
            ("resume", "full", ["--x"], DOOR, "/wt"), ("forget_sessions",),
            ("add_row", "task", 2, "manager", "DIED", "session s1 idle/working, no result; claude --resume failed: No conversation found with session ID: full"),
            ("rows",), ("retry_next", 2, "died"),
            said("died", "filed DIED (claude --resume failed: No conversation found with session ID: full)", "R", session="s1")])

    def test_a_resume_writes_every_message_it_delivers(self):
        table = {"5": entry_of(), "6": entry_of()}
        ops = Script(task(), now="T2")
        rules.settle(ops, table, table["5"], "resume")
        woken = entry_of("resume", at="T2")
        self.assertEqual(ops.log, [NEW, saved({"5": woken, "6": woken})])

    def test_a_task_without_meta_takes_a_first_message(self):
        ops = Script({"id": 1}, add_row={"id": 5}, now="T1")
        rules.file_message(ops.task, ops, 1, "steer", "manager", "SENT", "Steer: go\n")
        self.assertEqual(ops.log, [
            ("add_row", "steer", 1, "manager", "SENT", "Steer: go\n"), NEW, NEW,
            ("write", {"mailbox": {"5": {"kind": "steer", "attempt": 1, "via": "pending", "filed": "T1", "at": "T1"}}, "mailbox_ids": {"1": [5]}})])


class EdgeTest(Case):
    def test_a_task_with_no_meta_has_no_listed_ids(self):
        self.assertEqual(rules.durable_ids({"meta": None}, 1), set())
        self.assertEqual(rules.durable_ids(task(), 1), set())

    def test_the_name_of_a_resumed_entry_falls_back_to_the_label_then_the_name(self):
        for label, name, want in (("l", "n", "l"), ("", "n", "n")):
            s = session()
            s.label, s.name = label, name
            ops = Script(task(sessions=[entry("s1", name=None)]), agent_row=None, plugin_field={})
            self.assertEqual(rules.record_resumed(ops.task, ops, "task", 2, s, "s2")["name"], want)

    def test_only_the_entry_of_the_woken_session_moves(self):
        t = task(revision=2, sessions=[entry("other"), entry("s1", revision=2)])
        ops = Script(t)
        rules.mark_revision(t, ops, "s1")
        self.assertEqual(ops.log, [])

    def test_a_row_with_no_body_is_not_adopted(self):
        rows = [message(8, "answer", body=None), message(9, "answer", body=None)]
        self.assertIsNone(rules.unlisted_message(rows, task(), 2, "answer", "manager", "A"))


class BoundaryTest(unittest.TestCase):
    """What keeps the rule module apart from the shell."""

    def test_only_listed_shell_methods_print_or_decide(self):
        found = rule_boundaries.shell_methods("DeliveryShell", inherited=False)
        for method in [n for n in found if n.name != "say"]:
            self.assertFalse(rule_boundaries.emits(method), f"DeliveryShell.{method.name} prints; a rule does that")
        self.assertEqual(rule_boundaries.printing_methods([m for m in found if m.name != "say"]), SHELL_PRINTS)
        self.assertEqual({m.name for m in found if any(isinstance(n, ast.Raise) for n in ast.walk(m))}, {"check_can_deliver"})


# restore_lost_sessions and choose are outside this family and print themselves
SHELL_PRINTS = {"restore_sessions", "tier_choice"}


if __name__ == "__main__":
    unittest.main()
