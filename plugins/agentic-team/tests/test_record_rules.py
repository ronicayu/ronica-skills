"""The rules of `record` (scripts/record_rules.py) and the readers of a task's state that they rely on
(scripts/lifecycle.py), with scripted answers in place of git, sessions and Taskgraph: no test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import copy
import datetime
import inspect
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, SCRIPTS)

import events  # noqa: E402
import lifecycle  # noqa: E402
import mailbox  # noqa: E402
import record_rules as rules  # noqa: E402

HEAD, OTHER = "a" * 40, "b" * 40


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


def methods(protocol):
    """{name: function} of the methods that `protocol` declares."""
    return {name: value for cls in reversed(protocol.__mro__) for name, value in vars(cls).items()
            if callable(value) and not name.startswith("_")}


OPS = methods(rules.RecordOps)
ACTS = {name for name, value in OPS.items() if inspect.signature(value).return_annotation is None}
SCRIPTS_MADE = []  # the scripts of the case that runs now


class Script:
    """The `ops` of a rule test for `task`. `log` holds every call in order, as (name, arguments...) with the keyword
    arguments in a last dict. An ask gives its prepared answer (an exception is raised, a function is called with the
    arguments); an act changes the meta of `task` as run.py does, and needs no answer. An ask with no answer fails, and so
    does an answer that the rule never asked for (Case.tearDown)."""

    def __init__(self, task, **answers):
        assert not set(answers) - set(OPS), f"not a method of RecordOps: {set(answers) - set(OPS)}"
        self.task, self.answers, self.log, self.asked = task, answers, [], set()
        SCRIPTS_MADE.append(self)

    def __getattr__(self, name):
        if name not in OPS:
            raise AttributeError(name)

        def call(*args, **kw):
            inspect.signature(OPS[name]).bind(self, *args, **kw)
            self.log.append(copy.deepcopy((name, *args, *([kw] if kw else []))))
            if name not in self.answers:
                if name not in ACTS:
                    raise AssertionError(f"the rule asked {name}{args}, which this case does not expect")
                self.mirror(name, *args, **kw)
                return None
            self.asked.add(name)
            answer = self.answers[name]
            if isinstance(answer, BaseException):
                raise answer
            answer = answer(*args, **kw) if callable(answer) else answer
            if name == "say":
                raise AssertionError("say takes no answer")
            if name in ACTS:
                self.mirror(name, *args, **kw)
            return answer
        return call

    def mirror(self, name, *args, **kw):
        """What run.py writes into the task dict for the act `name`."""
        meta = self.task.setdefault("meta", {})
        if name == "say":
            assert args[0] in events.EVENTS, f"event {args[0]!r} is not in scripts/events.py"
        elif name == "advance":
            phase = lifecycle.next_phase(self.task, args[0])
            unset = kw.pop("unset", ())
            meta.update(kw, phase=phase)
            for key in unset:
                meta.pop(key, None)
        elif name == "keep_hold":
            meta["merge_hold"] = args[0]
        elif name == "record_row":
            s = args[0]
            if not s.recorded:
                meta["sessions"] = meta.get("sessions", []) + [{"id": s.sid, "kind": s.kind, "attempt": args[1]}]
        elif name == "mark_merged":
            self.merged(meta, *args, **kw)
        elif name == "finish_merged":
            meta.pop("gates", None)
            if not meta.get("abandoned"):
                meta["phase"] = "merged"
            self.task["status"] = "done"
        elif name == "branch_gate":
            meta["gates"] = {"merge": {"label": f"merge of {args[0]}"}}
        elif name == "request_gate":
            meta["gates"] = {"merge": {"label": f"PR #{args[0]}", "ref": args[1]}}
        elif name == "clear_gate":
            meta.pop("gates", None)

    def merged(self, meta, by, unset=(), landed=None, **extra):
        for key in (*unset, "merge_requested", "gates"):
            meta.pop(key, None)
        if not meta.get("merged_at"):
            meta.update(merged_at="now", merged_by=by)
        meta.update(extra)
        if not meta.get("abandoned"):
            meta["phase"] = "merged"
        self.task["status"] = "done"


class Case(unittest.TestCase):
    def setUp(self):
        SCRIPTS_MADE.clear()

    def tearDown(self):
        for ops in SCRIPTS_MADE:
            self.assertEqual(set(ops.answers) - ops.asked, set(), "answers that the rule never asked for")


def context(pr_mode=False, cap=2, verify="always", keep=30, readonly=False, dry_run=False, sweep=False, kinds=("rebase",)):
    return rules.RecordContext(lambda number: f"PR #{number}", pr_mode, "/repo", cap, verify, keep, readonly, dry_run, sweep, kinds)


def say(event, detail, next=None, **kw):
    """The log entry of one `say`."""
    return ("say", event, detail, *([next] if next is not None else []), *([kw] if kw else []))


def orders(merge=True, stop=None, enabled=False):
    return types.SimpleNamespace(merge=merge, stop=stop, rules={"enabled": enabled})


def pr(state="OPEN", head=HEAD, number=7, merge_commit=None):
    return types.SimpleNamespace(number=number, url=f"https://host/{number}", state=state, head=head, merge_commit=merge_commit)


def thread(blocking=(), unanswered=(), unacked=()):
    return types.SimpleNamespace(blocking=lambda: list(blocking), unanswered=lambda: list(unanswered), unacked=lambda: list(unacked))


def by_kind(task=(), verify=()):
    """An answer of `sessions`."""
    return lambda kind, attempt: list(task if kind == "task" else verify)


def filed(rid=90):
    return {"id": rid, "status": "?", "kind": "task", "author": "manager", "body": ""}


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


class RecordTaskTest(Case):
    def test_a_revision_gap_is_the_whole_line(self):
        ops = Script(task(), revision_gap=(2, 1, 0))
        rules.record_task(ops.task, context(), ops, [])
        self.assertEqual(ops.log, [("revision_gap",), say(
            "revision-gap", "revision 1, but this machine has 0 `revise` row(s); record takes no action on it", lifecycle.GAP_FIX, attempt=2)])

    def test_a_task_whose_phase_disagrees_is_left_alone(self):
        ops = Script(task(phase="merged"), revision_gap=None, rows=[])
        rules.record_task(ops.task, context(), ops, [])
        self.assertEqual([entry[1] for entry in ops.log if entry[0] == "say"], ["phase-mismatch"])
        self.assertEqual(ops.log[:2], [("revision_gap",), ("rows",)])
        self.assertEqual(len(ops.log), 3)

    def test_a_closed_task_that_the_backfill_finds_is_left_to_record_closed(self):
        ops = Script(task(verdict="test-verified", verdict_ref=HEAD), revision_gap=None, verify_kind="code", rows=[])
        rules.record_task(ops.task, context(), ops, [])
        self.assertEqual(ops.log, [("revision_gap",), ("verify_kind",), ("rows",), ("advance", "seen_awaiting_merge")])

    def test_a_task_that_record_does_not_manage_is_listed_and_its_kept_sessions_are_looked_at(self):
        unmanaged = []
        ops = Script(task(attempt=None), revision_gap=None, rows=[], kept_sessions=[])
        rules.record_task(ops.task, context(), ops, unmanaged)
        self.assertEqual(ops.log, [("revision_gap",), ("rows",), ("kept_sessions", None)])
        self.assertEqual(unmanaged, [1])

    def test_a_round_whose_request_merged_ends_the_task_s_part(self):
        ops = Script(task(phase="running", round="rebase", round_from=HEAD, pr=7), revision_gap=None, rows=[],
                     read_request=pr("MERGED"), landed=None, file_result=filed())
        rules.record_task(ops.task, context(pr_mode=True), ops, [])
        self.assertEqual(ops.log[-1], ("cleanup",))
        self.assertNotIn("cache_lost", [entry[0] for entry in ops.log])

    def test_a_round_that_goes_on_is_followed_like_any_attempt(self):
        ops = Script(task(phase="running", round="rebase", round_from=HEAD), revision_gap=None, rows=[], commit_of=None,
                     cache_lost=True, restore_sessions=("lost", "do this"), kept_sessions=[])
        rules.record_task(ops.task, context(), ops, [])
        self.assertEqual(ops.log, [("revision_gap",), ("rows",), ("commit_of", HEAD), ("cache_lost",), ("restore_sessions",),
                                   say("sessions-lost", "lost", "do this", attempt=2), ("kept_sessions", 2)])


class SettlePhaseTest(Case):
    def settle(self, t, rows=(), **given):
        ops = Script(t, rows=list(rows), **given)
        return rules.settle_phase(ops.task, ops), ops.log

    def test_a_task_with_no_phase_gets_the_derived_one(self):
        self.assertEqual(self.settle(task()), (True, [("rows",), ("advance", "seen_running")]))

    def test_a_phase_that_agrees_or_cannot_be_derived_is_left(self):
        self.assertEqual(self.settle(task(phase="running")), (True, [("rows",)]))
        self.assertEqual(self.settle(task(attempt=None, phase="running")), (True, [("rows",)]))

    def test_an_in_flight_phase_follows_the_rows(self):
        self.assertEqual(self.settle(task(phase="running"), [row()]), (True, [("rows",), ("advance", "seen_reported")]))

    def test_the_differences_that_the_rows_cannot_show_are_accepted(self):
        verify_row = row(kind="verify", author="verify-1-2")
        for t, rows in ((task(phase="verifying"), [row()]),
                        (task(phase="verifying", revision=1), []),
                        (task(status="done", merged_at="t"), [])):
            with self.subTest(t["meta"]):
                self.assertEqual(self.settle(t, rows), (True, [("rows",)]))
        for phase in ("verifying", "stopped"):
            with self.subTest(phase):
                self.assertEqual(self.settle(task(phase=phase, verdict="check-only"), [verify_row], verify_kind="code"),
                                 (True, [("verify_kind",), ("rows",)]))

    def test_the_same_differences_elsewhere_are_a_mismatch(self):
        mismatch = lambda stored, derived, status="in_progress", verdict="none", ref="none", merged="none": say(
            "phase-mismatch", f"stored phase {stored}, but the fields say {derived} (status {status}, verdict {verdict}, "
            f"verdict_ref {ref}, merged_at {merged}, abandoned none); record leaves it",
            "check #1, then tg edit 1 --meta phase=<the right phase>", attempt=2)
        with self.assertRaises(lifecycle.TransitionError):  # without a revision the table has no step back to running
            self.settle(task(phase="verifying"))
        self.assertEqual(self.settle(task(status="done", phase="awaiting_merge")), (True, [("rows",)]))
        self.assertEqual(self.settle(task(phase="reported", verdict="check-only"), verify_kind="code"),
                         (False, [("verify_kind",), ("rows",), mismatch("reported", "verdict_failed", verdict="check-only")]))
        self.assertEqual(self.settle(task(phase="merged"), [row()]), (False, [("rows",), mismatch("merged", "reported")]))
        self.assertEqual(self.settle(task(status="done", phase="abandoned", merged_at="t")),
                         (False, [("rows",), mismatch("abandoned", "merged", status="done", merged="t")]))
        self.assertEqual(self.settle(task(phase="awaiting_merge", merged_at="t")),
                         (True, [("rows",), ("advance", "seen_merged")]))

    def test_a_done_task_with_no_phase_is_not_written_only_when_it_reads_as_merged(self):
        self.assertEqual(self.settle(task(status="done", verdict_ref="a file")), (True, [("rows",)]))
        self.assertEqual(self.settle(task(status="done", verdict_ref=HEAD)), (True, [("rows",), ("advance", "seen_awaiting_merge")]))
        self.assertEqual(self.settle(task(phase="running", merged_at="t")),
                         (False, [("rows",), say("phase-mismatch", "stored phase running, but the fields say merged (status in_progress, "
                                                 "verdict none, verdict_ref none, merged_at t, abandoned none); record leaves it",
                                                 "check #1, then tg edit 1 --meta phase=<the right phase>", attempt=2)]))


class InProgressTest(Case):
    """record_in_progress: the order of its steps."""

    def follow(self, t=None, ctx=None, unmanaged=None, **given):
        usual = {"cache_lost": False, "rows": [], "sessions": by_kind(), "resumed_now": False}
        ops = Script(t or task(), **{**usual, **given})
        rules.record_in_progress(ops.task, ctx or context(), ops, [] if unmanaged is None else unmanaged)
        for name in set(usual) - set(given) - ops.asked:
            del ops.answers[name]
        return ops.log

    START = [("cache_lost",), ("rows",), ("sessions", "task", 2)]
    THEN = [("resumed_now", 2), ("sessions", "verify", 2)]

    def test_an_abandoned_task_an_instance_and_a_task_with_no_attempt_ask_nothing(self):
        unmanaged = []
        for t in (task(abandoned="died"), {"id": 3, "status": "in_progress", "meta": {"workflow": "x"}}, task(9, attempt=None)):
            ops = Script(t)
            rules.record_in_progress(t, context(), ops, unmanaged)
            self.assertEqual(ops.log, [])
        self.assertEqual(unmanaged, [9])

    def test_a_running_worker_is_the_line(self):
        s = session(sid="s1")
        log = self.follow(sessions=by_kind([s]), ci_target=None)
        self.assertEqual(log, [*self.START, *self.THEN, ("ci_target", []),
                               say("running", "session s1 (task-1-2)", attempt=2, session="s1")])

    def test_sessions_that_are_restored_let_record_go_on(self):
        log = self.follow(cache_lost=True, restore_sessions=None, ci_target=None, sessions=by_kind([session()]))
        self.assertEqual(log[:3], [("cache_lost",), ("restore_sessions",), ("rows",)])

    def test_a_stopped_row_without_a_head_is_finished_first(self):
        stopped = row(status="STOPPED", body="Reason: pause")
        log = self.follow(rows=[stopped], sessions=by_kind([session(status="busy")]))
        self.assertEqual(log, [*self.START[:1], ("rows",), ("sessions", "task", 2),
                               say("stopping", "session s1 has not exited yet", attempt=2)])

    def test_an_escalated_attempt_is_read_before_its_verdict(self):
        older = row(1, status="STOPPED", body="Head: old", author="manager")
        stopped = row(status="STOPPED", body="Head: abc\nReason: escalated", author="manager")
        log = self.follow(task(verdict="verify-failed"), rows=[older, stopped])
        step = "run.py launch 1 once the stage that the escalation added is merged and approved"
        self.assertEqual(log, [*self.START, say("stopped", "escalated; head abc", step, attempt=2)])
        stopped = row(status="STOPPED", body="Head: None\nReason: escalated", author="manager")
        self.assertEqual(self.follow(rows=[stopped])[-1], say("stopped", "escalated; head None", step, attempt=2))

    def test_an_escalated_stop_with_no_head_is_finished_first(self):
        stopped = row(status="STOPPED", body="Reason: escalated", author="manager")
        self.assertEqual(self.follow(rows=[stopped], sessions=by_kind([session()]))[-1][1], "stopping")
        ops = Script(task())
        for rows in ([row(status="STOPPED", body="Head: x")], [row(body="Reason: escalated")], []):
            self.assertFalse(rules.record_stopped_before_verdict(task(), context(), ops, 2, rows, []))

    def test_messages_are_followed_and_a_delivery_that_ends_the_attempt_ends_the_line(self):
        rows = [row(1, kind="ask", status="OPEN")]
        log = self.follow(task(phase="running"), rows=rows, thread=thread(), deliver_messages=True)
        self.assertEqual([entry[0] for entry in log], ["cache_lost", "rows", "sessions", "thread", "deliver_messages", "advance"])
        self.assertEqual(log[3], ("thread", rows, 2))

    def test_messages_that_are_delivered_go_on_to_the_verifiers(self):
        rows = [row(1, kind="ask", status="OPEN")]
        log = self.follow(rows=rows, thread=thread(blocking=[rows[0]]), deliver_messages=False, sessions=by_kind([session(state="done", status="idle")]),
                          ci_target=None)
        self.assertEqual([entry[0] for entry in log][-4:], ["sessions", "resumed_now", "sessions", "ci_target"])

    def test_a_worker_that_this_command_resumed_is_not_dead(self):
        log = self.follow(resumed_now=True, ci_target=None, sessions=by_kind([session(state="done", status="idle")]))
        self.assertEqual(log, [*self.START, *self.THEN, ("ci_target", [])])

    def test_a_running_verifier_holds_the_line(self):
        v = session("verify", sid="v1", name="verify-1-2")
        log = self.follow(sessions=by_kind(verify=[v]), verifier_over=False)
        self.assertEqual(log, [*self.START, *self.THEN, ("verifier_over", v),
                               say("verifying", "session v1 (verify-1-2, busy)", attempt=2, session="v1")])

    def test_a_verifier_that_is_over_or_has_ended_is_not_watched(self):
        over = session("verify", sid="v1", label="verify-1-2")
        ended = session("verify", sid="v2", label="verify-1-2-2", state="done", status="idle")
        log = self.follow(sessions=by_kind(verify=[over, ended]), verifier_over=True, report_path="/r/report.md", fresh_rows=[],
                          read_report=None)
        self.assertEqual([entry[0] for entry in log][3:], ["resumed_now", "sessions", "verifier_over", "report_path", "fresh_rows",
                                                          "read_report", "record_row", "say"])
        self.assertEqual(log[-1][1], "no-verdict")

    def test_a_lost_verifier_of_this_revision_only_counts(self):
        ended = session("verify", sid="v2", label="verify-1-2", state="done", status="idle")
        log = self.follow(task(revision=1), sessions=by_kind([session()], [ended]), ci_target=None)
        self.assertEqual([entry[0] for entry in log][-2:], ["ci_target", "say"])

    def test_a_salvaged_verdict_joins_the_rows(self):
        lost = session("verify", sid="v2", label="verify-1-2", state="done", status="idle")
        added = row(9, "PASS", "verify", author="verify-1-2", body="Verdict: check-only")
        report = "Task: 1\nStatus: PASS\nVerdict: check-only\nCheckpoint: x\n"
        log = self.follow(sessions=by_kind(verify=[lost]), report_path="/r/report.md", fresh_rows=[], read_report=report,
                          file_result=added, ci_target=None)
        self.assertEqual(log[-2], ("ci_target", [added]))
        self.assertEqual(log[-1], ("say_verified", 2, added))

    def test_the_ci_runs_replace_the_rows_and_no_answer_ends_the_line(self):
        ran = row(7, "PASS", "verify", author="ci", body="Verdict: test-verified")
        target = ("task-1", HEAD, "ci.yml")
        log = self.follow(ci_target=target, ci_runs=["run"], ci_evaluate=[ran])
        self.assertEqual(log[-3:], [("ci_runs", "task-1", HEAD, "ci.yml"), ("ci_evaluate", [], 2, "ci.yml", HEAD, "task-1", ["run"]),
                                    ("say_verified", 2, ran)])
        self.assertEqual(self.follow(ci_target=target, ci_runs=["run"], ci_evaluate=None)[-1][0], "ci_evaluate")

    def test_a_pending_ci_run_says_so(self):
        log = self.follow(ci_target=("task-1", HEAD, "ci.yml"), ci_runs=[])
        self.assertEqual(log, [*self.START, *self.THEN, ("ci_target", []), ("ci_runs", "task-1", HEAD, "ci.yml"),
                               say("ci-waiting", "no run for aaaaaaa on ci.yml yet", "run.py record later, or run.py verify 1 --again", attempt=2)])

    def test_the_newest_result_is_the_line_after_no_verdict(self):
        died = row(status="DIED", author="manager")
        log = self.follow(rows=[died], ci_target=None)
        self.assertEqual(log, [*self.START, *self.THEN, ("ci_target", [died]), say("died", "filed earlier", "run.py launch 1", attempt=2)])


class VerifierTest(Case):
    def watch(self, running, t=None, rows=(), **given):
        ops = Script(t or task(), **given)
        held = rules.watch_verifiers(ops.task, context(), ops, 2, list(rows), running)
        return held, ops.log

    def test_a_stuck_verifier_with_its_verdict_filed_is_stopped_and_holds_nothing(self):
        s = session("verify", sid="v1", label="verify-1-2", waiting="permission prompt", name="verify-1-2")
        held, log = self.watch([s], rows=[row(kind="verify", author="verify-1-2")])
        self.assertFalse(held)
        self.assertEqual(log, [("record_row", s, 2), ("stop_session", "v1"), ("forget_sessions",), say(
            "stopped-idle", "verifier v1 (verify-1-2, busy/working) waited on permission prompt with its verdict filed; stopped it",
            attempt=2, session="v1")])

    def test_a_blocked_one_with_its_verdict_filed_names_its_state(self):
        s = session("verify", sid="v1", label="verify-1-2", state="blocked", status="idle", name="v")
        log = self.watch([s], rows=[row(kind="verify", author="verify-1-2")])[1]
        self.assertIn("waited on blocked with", log[-1][2])

    def test_a_stuck_verifier_with_nothing_filed_is_stopped_and_filed_blocked(self):
        s = session("verify", sid="v1", label="verify-1-2", waiting="permission prompt")
        t = task(sessions=[{"id": "v1", "model": "claude-opus-4"}])
        held, log = self.watch([s], t, last_output=["a", "b"], file_result=filed())
        self.assertTrue(held)
        self.assertEqual([entry[0] for entry in log], ["record_row", "last_output", "stop_session", "file_result", "say"])
        self.assertEqual(log[0], ("record_row", s, 2))
        self.assertEqual(log[-1], say("stuck", "stopped verifier v1; filed verify BLOCKED (permission prompt)",
                                      rules.PROMPT_HINT.format(sid="v1", cmd="run.py verify 1 --again")
                                      + lifecycle.pinned_hint("claude-opus-4"), attempt=2, session="v1"))
        self.assertEqual(log[3][1:3], ("verify", 2))

    def test_a_verifier_that_works_holds_the_line(self):
        running = [session("verify", sid="v1", name="a"), session("verify", sid="v2", name="b", status="idle")]
        held, log = self.watch(running)
        self.assertTrue(held)
        self.assertEqual(log, [say("verifying", "session v1 (a, busy)", attempt=2, session="v1"),
                               say("verifying", "session v2 (b, idle)", attempt=2, session="v2")])

    def test_the_report_of_an_ended_verifier_is_filed_in_its_name(self):
        report = "Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nCheckpoint: c\n"
        s = session("verify", sid="v1", label="verify-1-2")
        marks = [row(kind="revise", author="manager", at="2026-01-01T12:00:00Z")]
        ops = Script(task(), report_path="/wt/.agentic-team/report-verify-1-2.md", fresh_rows=marks, read_report=report,
                     file_result={"id": 9})
        self.assertEqual(rules.salvage_verifier(ops.task, ops, 2, s), {"id": 9})
        self.assertEqual(ops.log, [
            ("report_path", "task-1", "verify-1-2"), ("fresh_rows",),
            ("read_report", "/wt/.agentic-team/report-verify-1-2.md", datetime.datetime(2026, 1, 1, 12, tzinfo=datetime.timezone.utc)),
            ("record_row", s, 2), ("file_result", "verify", 2, "ISSUES", report, {"author": "verify-1-2"}),
            say("salvaged", "ISSUES from report-verify-1-2.md (result #9)", attempt=2, session="v1"),
            ("stop_session", "v1", {"check": False}), ("forget_sessions",)])

    def test_a_verifier_that_has_ended_is_not_stopped(self):
        report = "Task: 1\nStatus: PASS\nVerdict: check-only\nCheckpoint: c\n"
        s = session("verify", sid="v1", label="verify-1-2", state="done", status="idle")
        ops = Script(task(), report_path="/r", fresh_rows=[], read_report=report, file_result={"id": 9})
        rules.salvage_verifier(ops.task, ops, 2, s)
        self.assertEqual([entry[0] for entry in ops.log][-2:], ["file_result", "say"])

    def test_a_verifier_that_left_no_report_files_nothing(self):
        ops = Script(task(), report_path="/r", fresh_rows=[], read_report=None)
        self.assertIsNone(rules.salvage_verifier(ops.task, ops, 2, session("verify")))
        self.assertEqual(ops.log[-1], ("read_report", "/r", None))

    def test_no_verdict_names_the_two_ways_on(self):
        s = session("verify", sid="v1", label="verify-1-2", state="done", status="idle")
        ops = Script(task())
        rules.report_no_verdict(ops.task, ops, 2, s)
        self.assertEqual(ops.log, [("record_row", s, 2), say(
            "no-verdict", "verifier v1 (verify-1-2, idle/done) filed no result and left no report",
            "run.py verify 1 --again; or, with its report in a file, tg result add 1 --kind verify --attempt 2 --by verify-1-2 "
            "--status <STATUS> --body-file <path>", attempt=2, session="v1")])


class VerdictTest(Case):
    def report(self, rows, t=None, **given):
        ops = Script(t or task(), **given)
        return rules.report_verdict(ops.task, ops, 2, rows), ops.log

    def verify(self, rid, body="Verdict: test-verified", author="verify-1-2"):
        return row(rid, "PASS", "verify", author=author, body=body)

    def test_a_new_verdict_is_said(self):
        first, v = self.verify(4), self.verify(5)
        self.assertEqual(self.report([first, v]), (True, [("say_verified", 2, v)]))
        self.assertEqual(self.report([v], task(verdict="check-only")), (True, [("say_verified", 2, v)]))

    def test_a_new_failure_brings_the_premise_hint(self):
        v = self.verify(5, "Verdict: verify-failed")
        self.assertEqual(self.report([v], premise_state=None), (True, [("say_verified", 2, v), ("premise_state", [v])]))

    def test_a_manager_verdict_outranks_older_rows_but_a_row_without_one_hides_none(self):
        old, manager = self.verify(5), self.verify(6, "Verdict: check-only", "manager")
        t = task(verdict="check-only")
        log = self.report([old, manager], t, unclosed_next="next", escalation_hint=None)[1]
        self.assertEqual(log, [("unclosed_next", "check-only", 2), say("unclosed", "verdict check-only", "next", attempt=2), ("escalation_hint", 2, old)])
        blocked = self.verify(6, "", "manager")
        self.assertEqual(self.report([old, blocked]), (True, [("say_verified", 2, old)]))
        later = self.verify(7)
        self.assertEqual(self.report([manager, later]), (True, [("say_verified", 2, later)]))

    def test_rows_with_no_verdict_line_ask_for_one(self):
        rows = [self.verify(4, "no", "other"), self.verify(5, "done")]
        self.assertEqual(self.report(rows), (True, [say(
            "verified", "no Verdict line (result #5 by verify-1-2)", "run run.py close 1 --verdict L", attempt=2)]))

    def test_a_verdict_of_the_task_is_unclosed(self):
        t = task(verdict="verify-failed")
        first, v = self.verify(4, "Verdict: verify-failed"), self.verify(5, "Verdict: verify-failed")
        log = self.report([first, v], t, unclosed_next="next", escalation_hint=None, premise_state=None)[1]
        self.assertEqual(log, [("unclosed_next", "verify-failed", 2), say("unclosed", "verdict verify-failed", "next", attempt=2),
                               ("escalation_hint", 2, v), ("premise_state", [first, v])])
        self.assertEqual(self.report([], task(verdict="check-only"), unclosed_next="n")[1],
                         [("unclosed_next", "check-only", 2), say("unclosed", "verdict check-only", "n", attempt=2)])
        self.assertEqual(self.report([self.verify(5, "no line")], task(verdict="check-only"), unclosed_next="n", escalation_hint=None)[1][-1][0],
                         "escalation_hint")

    def test_nothing_to_say(self):
        self.assertEqual(self.report([]), (False, []))


class SilentTest(Case):
    """An attempt with no result."""

    def silent(self, sessions=(), t=None, holds=False, failed=False, steers=(), rows=(), **given):
        ops = Script(t or task(phase="running"), **given)
        rules.record_silent(ops.task, context(), ops, 2, list(rows), rules.Waiting(list(sessions), holds, failed, tuple(steers)))
        return ops.log

    def test_a_worker_that_waits_is_not_dead(self):
        self.assertEqual(self.silent(holds=True), [])
        self.assertEqual(self.silent([session(waiting="permission prompt")], holds=True), [])
        self.assertEqual(self.silent([session(state="done", status="idle")], holds=True), [])

    def test_a_worker_that_waits_and_works_is_running(self):
        log = self.silent([session(sid="s1")], holds=True)
        self.assertEqual(log, [say("running", "session s1 (task-1-2)", attempt=2, session="s1")])

    def test_a_stuck_worker_is_stopped_and_filed(self):
        s = session(sid="s1", waiting="permission prompt")
        log = self.silent([session(sid="s0"), s], last_output=[], file_result=filed())
        self.assertEqual(log, [
            ("record_row", s, 2), ("last_output", "s1"), ("stop_session", "s1"),
            ("file_result", "task", 2, "BLOCKED", "Session: s1\nWorktree: /repo/.claude/worktrees/task-1\n"
             "Session s1 stopped: waiting on permission prompt\nWaiting for: \"permission prompt\"\nModel: unknown\nLast output:\n"),
            ("carry_thread", 2), ("advance", "stopped"), say(
                "stuck", "stopped s1; filed BLOCKED (permission prompt)",
                rules.PROMPT_HINT.format(sid="s1", cmd=lifecycle.retry_next(1, 2, "stuck")), attempt=2, session="s1")])

    def test_a_session_in_no_known_state_is_not_filed_as_died(self):
        s = session(sid="s1", status="idle")
        self.assertEqual(self.silent([s]), [say(
            "unknown", "session s1 status=idle state=working; not filed as DIED",
            "claude logs s1; if it has stopped working, run.py stop 1, then run.py record and run.py launch 1", attempt=2, session="s1")])

    def test_no_session_and_no_report_is_died(self):
        log = self.silent(report_path="/r/x.md", read_report=None, file_result=filed())
        self.assertEqual(log, [
            ("report_path", "task-1", "task-1-2"), ("read_report", "/r/x.md", None),
            ("file_result", "task", 2, "DIED", "no session recorded for attempt 2, no result"), ("carry_thread", 2), ("advance", "died"),
            say("died", "filed DIED", "run.py launch 1", attempt=2, session=None)])


class GoneTest(Case):
    def gone(self, sessions=(), t=None, failed=False, steers=(), rows=(), **given):
        ops = Script(t or task(phase="running"), **{"report_path": "/r/report-x.md", "read_report": None, "file_result": filed(), **given})
        rules.record_gone(ops.task, context(), ops, 2, list(rows), rules.Waiting(list(sessions), False, failed, tuple(steers)))
        return ops.log

    def test_the_newest_recorded_session_names_the_death(self):
        t = task(phase="running", session="task-1-2-b", sessions=[{"id": "a"}, {"id": "b"}])
        a, b = session(sid="a", state="done", status="idle"), session(sid="b", state="failed", status="idle")
        other = session(sid="z", state="done", status="idle")
        log = self.gone([b, other, a], t, failed=True)
        self.assertEqual(log, [
            ("report_path", "task-1", "task-1-2-b"), ("read_report", "/r/report-x.md", None), ("record_row", b, 2),
            ("file_result", "task", 2, "DIED", "session b idle/failed, no result"), ("carry_thread", 2), ("advance", "died"),
            say("died", "filed DIED (failed)", "run.py launch 1; a failed session may be an account problem: the open thread goes "
                "into the next brief, so relaunch (run.py launch 1) or abandon", attempt=2, session="b")])

    def test_a_failed_round_gets_no_relaunch_advice(self):
        t = task(phase="running", round="rebase", round_from=HEAD)
        s = session(sid="a", state="failed", status="idle")
        self.assertEqual(self.gone([s], t, failed=True)[-1][3], lifecycle.cancel_next(t))

    def test_a_report_behind_an_unacked_steer_is_not_salvaged(self):
        report = "Task: 1\nStatus: PASS\nCheckpoint: c\n"
        steer, rows = row(3, kind="steer"), [row(kind="revise", author="manager", at="2026-01-01T12:00:00Z")]
        s = session(sid="a", state="done", status="idle")
        log = self.gone([s], steers=[steer, row(4)], rows=rows, read_report=report, unacked_text="steer #3 has no ack")
        since = datetime.datetime(2026, 1, 1, 12, tzinfo=datetime.timezone.utc)
        self.assertEqual(log[1:5], [("read_report", "/r/report-x.md", since), ("record_row", s, 2), ("unacked_text", steer, rows),
                                    ("file_result", "task", 2, "DIED",
                                     "session a idle/done; a report was found, but steer #3 has no ack, no result")])

    def test_a_steer_with_no_report_is_a_plain_death(self):
        log = self.gone(steers=[row(3)])
        self.assertEqual(log[2][4], "no session recorded for attempt 2, no result")

    def test_a_report_that_was_left_is_filed_and_read_as_arrived(self):
        report = "Task: 1\nStatus: BLOCKED\nCheckpoint: c\n"
        s = session(sid="a", state="done", status="idle")
        added = row(9, "BLOCKED", author="manager")
        log = self.gone([s], read_report=report, file_result=added, waiting_decisions=[(4, "Which?")])
        self.assertEqual(log[2:], [("record_row", s, 2), ("file_result", "task", 2, "BLOCKED", report), ("carry_thread", 2),
                                   ("advance", "worker_reported"),
                                   say("salvaged", "BLOCKED from report-x.md (result #9)", attempt=2, session="a"),
                                   ("waiting_decisions",), say("gated", 'BLOCKED; waits for decision #4 "Which?"', attempt=2)])

    def test_a_report_with_no_session_is_filed_too(self):
        report = "Task: 1\nStatus: BLOCKED\nCheckpoint: c\n"
        log = self.gone(read_report=report, file_result=row(9, "BLOCKED", author="manager"), waiting_decisions=[(4, "Which?")])
        self.assertNotIn("record_row", [entry[0] for entry in log])
        self.assertEqual(log[5], say("salvaged", "BLOCKED from report-x.md (result #9)", attempt=2, session=None))


class ThreadTest(Case):
    def follow(self, th, rows=(), mine=(), t=None, **given):
        ops = Script(t or task(phase="running"), thread=th, **given)
        return rules.follow_thread(ops.task, ops, 2, list(rows), list(mine)), ops.log

    def test_an_ended_attempt_carries_what_is_still_open(self):
        open_row = row(3, kind="ask")
        rows = [row()]
        for th in (thread(blocking=[open_row]), thread(unanswered=[open_row]), thread(unacked=[open_row])):
            waiting, log = self.follow(th, rows, ["mine"])
            self.assertEqual((waiting, log), (rules.Waiting(["mine"]), [("thread", rows, 2), ("carry_thread", 2)]))
        carried = task(mailbox={"3": {"carried": True}})
        self.assertEqual(self.follow(thread(blocking=[open_row]), rows, t=carried)[1], [("thread", rows, 2)])
        self.assertEqual(self.follow(thread(), rows)[1], [("thread", rows, 2)])

    def test_a_delivery_that_ends_the_attempt_files_its_phase(self):
        waiting, log = self.follow(thread(), deliver_messages=True)
        self.assertIsNone(waiting)
        self.assertEqual([entry[0] for entry in log], ["thread", "deliver_messages", "advance"])

    def test_a_worker_on_a_prompt_or_a_failed_one_gets_no_delivery(self):
        for mine, ok in ((session(), True), (session(waiting="prompt"), False), (session(state="failed", status="idle"), False),
                         (session(state="done", status="idle", waiting="x"), True)):
            with self.subTest(state=mine.state, waiting=mine.waiting):
                waiting, log = self.follow(thread(), mine=[mine], deliver_messages=False, sessions=[mine])
                self.assertEqual((log[1][1], log[1][3], log[2], waiting.failed), (2, ok, ("sessions", "task", 2), mine.state == "failed"))

    def waits(self, th, mine, t=None, **given):
        waiting, log = self.follow(th, mine=mine, t=t, deliver_messages=False, sessions=mine, **given)
        return waiting, [entry[0] for entry in log][2:]

    def test_an_attempt_holds_while_it_is_alive_and_has_something_open(self):
        ask = row(3, kind="ask")
        waiting, asked = self.waits(thread(blocking=[ask]), [session()])
        self.assertEqual((waiting.holds, asked), (True, ["sessions"]))
        for via in ("pending", "socket"):
            t = task(mailbox={"3": {"via": via}})
            self.assertTrue(self.waits(thread(unacked=[ask]), [session()], t)[0].holds, via)
        self.assertFalse(self.waits(thread(unacked=[ask]), [session()], task(mailbox={"3": {"via": "resume"}}))[0].holds)
        self.assertFalse(self.waits(thread(), [session()])[0].holds)
        self.assertFalse(self.waits(thread(blocking=[ask]), [session(waiting="prompt")])[0].holds)
        self.assertFalse(self.waits(thread(blocking=[ask]), [session(state="failed", status="idle")])[0].holds)

    def test_the_steers_with_no_ack_are_kept(self):
        steer, answer = row(3, kind="steer"), row(4, kind="answer")
        self.assertEqual(self.waits(thread(unacked=[answer, steer]), [session()])[0].open_steers, (steer,))

    def test_a_removed_row_still_holds_while_its_transcript_and_worktree_exist(self):
        ask, ghost = row(3, kind="ask"), session(sid="g")
        waiting, asked = self.waits(thread(blocking=[ask]), [], rowless_session=ghost, has_worktree=True, has_transcript=True)
        self.assertEqual((waiting.holds, asked), (True, ["sessions", "rowless_session", "has_worktree", "has_transcript"]))
        self.assertIn(("rowless_session", 2), SCRIPTS_MADE[-1].log)
        self.assertFalse(self.waits(thread(blocking=[ask]), [], rowless_session=ghost, has_worktree=True, has_transcript=False)[0].holds)
        waiting, asked = self.waits(thread(blocking=[ask]), [], rowless_session=ghost, has_worktree=False)
        self.assertEqual((waiting.holds, asked), (False, ["sessions", "rowless_session", "has_worktree"]))
        waiting, asked = self.waits(thread(blocking=[ask]), [], rowless_session=None)
        self.assertEqual((waiting.holds, asked), (False, ["sessions", "rowless_session"]))


class ResultTest(Case):
    def result(self, latest, **given):
        ops = Script(task(), **given)
        rules.record_result(ops.task, context(), ops, 2, [latest], latest, [])
        return ops.log

    def test_a_stopped_row_with_a_head_says_the_next_step(self):
        log = self.result(row(status="STOPPED", body="Head: abc\nReason: pause"))
        self.assertEqual(log, [say("stopped", "head abc", "run.py launch 1 after the pause", attempt=2)])
        self.assertEqual(self.result(row(status="STOPPED", body="Head: None"))[0][2], "head None")

    def test_a_stopped_row_without_a_head_is_committed(self):
        log = self.result(row(status="STOPPED", body=""), has_worktree=False, file_result=filed())
        self.assertEqual([entry[0] for entry in log], ["has_worktree", "file_result", "say"])

    def test_a_died_row_and_a_report(self):
        self.assertEqual(self.result(row(status="DIED"))[0][1], "died")
        self.assertEqual(self.result(row(status="BLOCKED"), waiting_decisions=[(3, "t")])[-1][1], "gated")


class CommitStoppedTest(Case):
    ROWS = [row(status="STOPPED", body="Session: s9\nReason: pause", author="manager")]

    def commit(self, sessions=(), t=None, rows=None, **given):
        ops = Script(t or task(), **given)
        rules.commit_stopped(ops.task, context(), ops, 2, rows or self.ROWS, list(sessions))
        return ops.log

    def body(self, sid="s9", branch="None", head="None", files="None", reason="Reason: pause\n"):
        return f"Session: {sid}\nWorktree: /repo/.claude/worktrees/task-1\nBranch: {branch}\nHead: {head}\n{reason}Files: {files}"

    NEXT = "run.py launch 1 after the pause"

    def test_a_session_that_has_not_exited_is_waited_for(self):
        for status in ("busy", "waiting"):
            self.assertEqual(self.commit([session(sid="a", status="idle"), session(status=status)]),
                             [say("stopping", "session a has not exited yet", attempt=2)])

    def test_a_missing_worktree_files_the_row_with_nothing(self):
        log = self.commit([session(sid="a", status=None)], has_worktree=False, file_result=filed())
        self.assertEqual(log, [("has_worktree",), ("file_result", "task", 2, "STOPPED", self.body("a")),
                               say("stopped", "worktree missing; nothing to commit", attempt=2, session="a")])
        log = self.commit(rows=[row(status="STOPPED", body="")], has_worktree=False, file_result=filed())
        self.assertEqual(log[1][4], self.body("none", reason=""))

    def test_a_plain_folder_is_not_committed(self):
        log = self.commit(has_worktree=True, is_git_worktree=False, file_result=filed())
        self.assertEqual(log, [("has_worktree",), ("is_git_worktree",), ("file_result", "task", 2, "STOPPED", self.body()), say(
            "stopped", "folder .claude/worktrees/task-1 is a plain folder, not a git worktree; move or delete it yourself; "
            "nothing committed", self.NEXT, attempt=2, session="s9")])

    def test_uncommitted_work_is_committed(self):
        log = self.commit(has_worktree=True, is_git_worktree=True, current_branch="worktree-task-1", changed_files=" M a", head=HEAD,
                          file_result=filed())
        self.assertEqual(log[2:], [
            ("current_branch", {"required": False}), ("changed_files",), ("commit_wip", "WIP task 1 attempt 2: stopped by pause"),
            ("head",), ("current_branch", {"required": True}),
            ("file_result", "task", 2, "STOPPED", self.body(branch="worktree-task-1", head=HEAD, files=" M a")),
            say("stopped", f"WIP committed {HEAD} on worktree-task-1", self.NEXT, attempt=2, session="s9")])

    def test_a_clean_worktree_is_not_committed(self):
        branches = lambda required: "" if required else "worktree-task-1"
        log = self.commit(has_worktree=True, is_git_worktree=True, current_branch=branches, changed_files="", head=HEAD, file_result=filed())
        self.assertEqual([entry[0] for entry in log][3:], ["changed_files", "head", "current_branch", "file_result", "say"])
        self.assertEqual(log[-2][4], self.body(branch="None", head=HEAD))
        self.assertEqual(log[-1][2], f"worktree clean at {HEAD} on None")

    def test_another_branch_is_left_as_it_is(self):
        log = self.commit(has_worktree=True, is_git_worktree=True, current_branch="main", head_if_any=HEAD, file_result=filed())
        self.assertEqual(log[3:], [("head_if_any",), ("file_result", "task", 2, "STOPPED", self.body(branch="main")), say(
            "stopped", ".claude/worktrees/task-1 is on main, not worktree-task-1; nothing committed; its uncommitted work stays there",
            "fix the branch (launch says how), then run.py launch 1 after the pause", attempt=2, session="s9")])

    def test_a_detached_head_in_a_round_names_the_fix(self):
        t = task(round="rebase", round_from=HEAD)
        log = self.commit(t=t, has_worktree=True, is_git_worktree=True, current_branch="", head_if_any=HEAD, branch_fix="switch back",
                          file_result=filed())
        self.assertEqual(log[3:], [("head_if_any",), ("file_result", "task", 2, "STOPPED", self.body()), ("branch_fix", ""), say(
            "stopped", ".claude/worktrees/task-1 is on a detached HEAD at aaaaaaa, not worktree-task-1; nothing committed; "
            "its uncommitted work stays there", lifecycle.stopped_next(1, 2, self.ROWS[0], before="fix the branch (switch back), then ", task=t),
            attempt=2, session="s9")])

    def test_the_newest_stop_row_names_the_next_step(self):
        rows = [row(1, status="STOPPED", body="Reason: recover"), *self.ROWS]
        for given in (dict(is_git_worktree=False), dict(is_git_worktree=True, current_branch="main", head_if_any=HEAD),
                      dict(is_git_worktree=True, current_branch="worktree-task-1", changed_files="", head=HEAD)):
            log = self.commit(rows=rows, has_worktree=True, file_result=filed(), **given)
            self.assertTrue(log[-1][3].endswith(self.NEXT), log[-1])


class ReportTest(unittest.TestCase):
    def test_the_last_complete_report_of_the_task_is_read(self):
        text = "Task: 1\nStatus: ISSUES\nCheckpoint: a\nTask: 1\nStatus: PASS\nCheckpoint: b\nmore\n"
        self.assertEqual(lifecycle.parse_report(text, 1), ("PASS", "Task: 1\nStatus: PASS\nCheckpoint: b\n"))
        self.assertIsNone(lifecycle.parse_report(text, 2))
        self.assertIsNone(lifecycle.parse_report("Task: 1\nStatus: PASS\n", 1))
        self.assertIsNone(lifecycle.parse_report("Task: 1\nCheckpoint: x\n", 1))
        self.assertIsNone(lifecycle.parse_report("Task: 1\nStatus: PASS\nCheckpoint: x\n", 1, verifier=True))
        self.assertIsNotNone(lifecycle.parse_report("Task: 1\nStatus: PASS\nVerdict: check-only\nCheckpoint: x", 1, verifier=True))
        self.assertIsNone(lifecycle.parse_report("Task: 1\nStatus: PASS\nVerdict: odd\nCheckpoint: x", 1, verifier=True))

    def test_the_hints_of_a_stuck_session(self):
        self.assertEqual(lifecycle.stuck_hint(session(sid="s", waiting="x"), "c"), rules.PROMPT_HINT.format(sid="s", cmd="c"))
        self.assertEqual(lifecycle.stuck_hint(session(sid="s", state="blocked"), "c"), lifecycle.NO_PROMPT_HINT.format(sid="s", cmd="c"))
        self.assertEqual(lifecycle.pinned_hint("opus"), "")
        self.assertEqual(lifecycle.pinned_hint(None), "")
        self.assertIn("claude-x;", lifecycle.pinned_hint("claude-x"))


class FileStuckTest(Case):
    def file(self, s, model=None, **given):
        ops = Script(task(), last_output=["one", "two"], file_result=filed(), **given)
        return rules.file_stuck(context(), ops, 2, "task", s, "Session", model), ops.log

    def test_a_prompt_is_quoted_and_the_log_is_read_before_the_stop(self):
        why, log = self.file(session(sid="s", waiting='permission "prompt"'), "opus")
        self.assertEqual(why, "permission prompt")
        self.assertEqual(log, [("last_output", "s"), ("stop_session", "s"), ("file_result", "task", 2, "BLOCKED",
            'Session: s\nWorktree: /repo/.claude/worktrees/task-1\nSession s stopped: waiting on permission "prompt"\n'
            'Waiting for: "permission \\"prompt\\""\nModel: opus\nLast output:\n    one\n    two')])

    def test_other_waits_and_a_blocked_state(self):
        self.assertEqual(self.file(session(sid="s", waiting="input"))[0], "waiting on input")
        why, log = self.file(session(sid="s", state="blocked", status=None))
        self.assertEqual(why, "blocked, no prompt")
        self.assertIn("Waiting for: no prompt recorded (state blocked, status none)\nModel: unknown\n", log[-1][4])


class ArrivedTest(Case):
    def arrived(self, result, t=None, ctx=None, **given):
        ops = Script(t or task(), **{"waiting_decisions": [], **given})
        rules.record_arrived(ops.task, ctx or context(), ops, 2, result)
        return ops.log[1:]

    def test_a_decision_holds_the_line(self):
        self.assertEqual(self.arrived(row(), waiting_decisions=[(3, "Which?"), (4, "x")]),
                         [say("gated", 'PASS; waits for decision #3 "Which?"', attempt=2)])

    def test_a_stuck_row_of_the_manager_repeats_its_hint(self):
        hint = lambda sid: rules.PROMPT_HINT.format(sid=sid, cmd=lifecycle.retry_next(1, 2, "stuck"))
        pinned = task(sessions=[{"id": "s1", "model": "claude-opus"}])
        cases = (("Session: s1\nModel: opus", task(), hint("s1")),
                 ("Session: s1\nModel: unknown", pinned, hint("s1")),
                 ("Session: s1", pinned, hint("s1") + lifecycle.pinned_hint("claude-opus")),
                 ("Model: claude-x", task(), hint("<sid>") + lifecycle.pinned_hint("claude-x")),
                 ("", task(), hint("<sid>")))
        for body, t, step in cases:
            with self.subTest(body):
                self.assertEqual(self.arrived(row(status="BLOCKED", author="manager", body=body), t),
                                 [say("stuck", "filed earlier", step, attempt=2)])

    def test_a_blocked_report_whose_decision_was_answered_is_retried(self):
        log = self.arrived(row(status="BLOCKED", author=None), answered_decisions=[8, 9])
        self.assertEqual(log, [("answered_decisions",), say("arrived", "BLOCKED by unknown (result #5)",
                                                            "decision #8 answered; run.py launch 1", attempt=2)])

    def test_a_blocked_report_asks_the_question_on(self):
        log = self.arrived(row(status="BLOCKED"), answered_decisions=[], verifier_reasons=[])
        self.assertEqual(log, [("answered_decisions",), ("verifier_reasons", None), say(
            "arrived", "BLOCKED by task-1-2 (result #5)",
            f'answer it and run.py launch 1, or run.py add "<question>" --type decision --meta decider=operator '
            f"{lifecycle.DECISION_CARD} --blocks 1", attempt=2), ("escalation_hint", 2, row(status="BLOCKED"))])

    def test_a_pass_of_a_worker_is_checked_and_brings_the_escalation_hint(self):
        result = row(body=f"Head: {HEAD}\nWorktree: None")
        log = self.arrived(result, frozen_checks=[], checked_row=None, verifier_reasons=[], round_carry=None, verify_kind="code")
        self.assertEqual(log, [("frozen_checks", 2), ("checked_row", 2), ("verifier_reasons", HEAD), ("round_carry", HEAD),
                               ("verify_kind",), say("arrived", "PASS by task-1-2 (result #5); adopted",
                                                     'rerun VERIFY in <Worktree:>, then run.py close 1 --verdict L --ran "..."', attempt=2),
                               ("escalation_hint", 2, result)])

    def test_a_pass_that_a_verifier_row_carries_is_not_checked(self):
        result = row(kind="verify", body="Worktree: /x", author=None)
        log = self.arrived(result, verifier_reasons=["why"], round_carry=None)
        self.assertEqual(log, [("verifier_reasons", None), ("round_carry", None),
                               say("arrived", "PASS by unknown (result #5)", "run.py verify 1 (why)", attempt=2)])

    def test_checks_left_out_by_a_read_only_command_are_said(self):
        log = self.arrived(row(), ctx=context(readonly=True), frozen_checks=["make"], checked_row=None, verifier_reasons=["a", "b"],
                           round_carry=None, escalation_hint=None)
        self.assertEqual(log[-2], say("arrived", "PASS by task-1-2 (result #5); report checks not run", "run.py verify 1 (a; b)", attempt=2))

    def test_failed_checks_make_the_line_issues_with_a_premise_hint(self):
        added = row(12, "ISSUES", author="manager")
        log = self.arrived(row(body=f"Status: PASS\nHead: {HEAD}"), frozen_checks=["make"], checked_row=None, sessions=[],
                           has_worktree=True, head_if_any=HEAD, commit_of=HEAD, check_problems=["boom"], file_result=added,
                           verifier_reasons=[], rows=[added], premise_state=None)
        self.assertEqual(log[-4:], [say("arrived", "ISSUES by manager (result #12)", "fix round: run.py launch 1", attempt=2),
                                    ("escalation_hint", 2, added), ("rows",), ("premise_state", [added])])


class RecheckTest(Case):
    def recheck(self, result=None, t=None, ctx=None, **given):
        ops = Script(t or task(), **{"frozen_checks": ["make"], "checked_row": None, **given})
        found = rules.recheck_pass(ops.task, ctx or context(), ops, 2, result or row(body=f"Status: PASS\nHead: {HEAD}"))
        return found, ops.log[2:]

    def test_a_row_is_checked_once_and_only_with_checks(self):
        self.assertEqual(self.recheck(checked_row="5"), ((None, False), []))
        self.assertEqual(self.recheck(checked_row="4", frozen_checks=[]), ((None, False), []))

    def test_a_round_has_no_report_checks(self):
        ops = Script(task(round="rebase", round_from=HEAD), checked_row=None)
        self.assertEqual(rules.recheck_pass(ops.task, context(), ops, 2, row()), (None, False))
        self.assertEqual(ops.log, [("checked_row", 2)])

    def test_a_read_only_command_leaves_the_checks_out(self):
        self.assertEqual(self.recheck(ctx=context(readonly=True)), ((None, True), []))

    def test_a_busy_worker_is_left_to_the_next_record(self):
        self.assertEqual(self.recheck(sessions=[session()]), ((None, False), [("sessions", "task", 2)]))
        for s in (session(status="idle"), session(state="done", status="idle")):
            self.assertEqual(self.recheck(sessions=[s], has_worktree=False)[1][-1][1], "checks-skipped")

    def test_the_checks_are_skipped_where_they_cannot_run(self):
        found, log = self.recheck(sessions=[], has_worktree=False)
        self.assertEqual(log[1:], [("has_worktree",), say("checks-skipped", "result #5: the task worktree is gone, so the report checks did not run", attempt=2)])
        not_there = "result #5: the task worktree is not at the reported Head aaaaaaa, so the report checks did not run"
        found, log = self.recheck(sessions=[], has_worktree=True, head_if_any=OTHER, commit_of=HEAD)
        self.assertEqual(log[1:], [("has_worktree",), ("head_if_any",), ("commit_of", HEAD), say("checks-skipped", not_there, attempt=2)])
        found, log = self.recheck(row(body="Head: odd"), sessions=[], has_worktree=True)
        self.assertEqual(log[-1][2], "result #5: the task worktree is not at the reported Head odd, so the report checks did not run")
        self.assertEqual(found, (None, False))

    def run_checks(self, problems, result=None, **given):
        ops = Script(task(), check_problems=problems, **given)
        result = result or row(body=f"Status: PASS\nHead: {HEAD}")
        return rules.run_checks_on(ops, 2, result, ["make"], HEAD), ops.log

    def test_passing_checks_are_remembered(self):
        self.assertEqual(self.run_checks([]), (None, [("check_problems", ["make"]), ("mark_checked", 2, 5)]))

    def test_a_report_with_no_body_is_filed_as_it_is(self):
        found, log = self.run_checks(["x"], row(body=None), file_result=row(12))
        self.assertEqual(log[1], ("file_result", "task", 2, "ISSUES", ""))
        self.assertEqual(self.recheck(row(body=None), sessions=[], has_worktree=False)[0], (None, False))

    def test_a_failing_check_files_issues(self):
        added = row(12, "ISSUES")
        found, log = self.run_checks(["make failed:\nx", "other"], file_result=added)
        self.assertEqual(found, added)
        filed_body = ("Status: ISSUES\nAsked: none: filed by run.py record, not by the worker\nIssues: blocking: record ran the "
                      f"[report] checks at aaaaaaa and refused the PASS: make failed:\n  x\nHead: {HEAD}")
        self.assertEqual(log[1:], [("file_result", "task", 2, "ISSUES", filed_body), ("carry_thread", 2), say(
            "checks-failed", "result #5 said PASS, but the report checks fail at aaaaaaa; filed ISSUES (result #12)", attempt=2)])

    def test_a_passing_check_of_the_whole_flow(self):
        found, log = self.recheck(sessions=[], has_worktree=True, head_if_any=HEAD, commit_of=HEAD, check_problems=[])
        self.assertEqual((found, log[-1]), ((None, False), ("mark_checked", 2, 5)))


class ArrivedNextTest(Case):
    def step(self, status="PASS", t=None, ctx=None, body=f"Head: {HEAD}", **given):
        ops = Script(t or task(), **{"verifier_reasons": [], **given})
        said = rules.arrived_next(ops.task, ctx or context(), ops, 2, row(status=status, body=body))
        return said, [entry[0] for entry in ops.log]

    def test_a_carried_verdict_closes(self):
        t = task(round="rebase", round_from=HEAD)
        self.assertEqual(self.step(t=t, round_carry="same", verifier_reasons=["r"]),
                         ("run.py close 1 (the verdict of aaaaaaa carries over: same)", ["verifier_reasons", "round_carry"]))

    def test_each_reason_for_a_verifier(self):
        verify = "run.py verify 1"
        for t, ctx in ((task(round="x", round_from=HEAD), context()), (task(verify_mode="ci:ci.yml"), context()),
                       (task(risk="high"), context()), ):
            with self.subTest(t["meta"]):
                self.assertEqual(self.step(t=t, ctx=ctx, round_carry=None), (verify, ["verifier_reasons", "round_carry"]))
        self.assertEqual(self.step(round_carry=None, verify_kind="schema")[0], verify)
        self.assertEqual(self.step(t=task(revision=1), round_carry=None, verify_kind="code")[0], verify)

    def test_a_round_that_verifies_by_risk_only_is_like_any_task(self):
        t = task(round="x", round_from=HEAD)
        self.assertEqual(self.step(t=t, ctx=context(verify="risk"), round_carry=None, verify_kind="code")[0],
                         'rerun VERIFY in <Worktree:>, then run.py close 1 --verdict L --ran "..."')

    def test_issues_start_a_fix_round(self):
        self.assertEqual(self.step("ISSUES"), ("fix round: run.py launch 1", ["verifier_reasons"]))


class PremiseTest(Case):
    def hint(self, state, t=None, **given):
        ops = Script(t or task(), premise_state=state, **given)
        rules.premise_hint(ops.task, ops, 2, ["rows"])
        return ops.log[1:]

    def said(self, step):
        return say("premise-hint", "twice", step, attempt=2)

    def test_no_hint_when_nothing_repeats(self):
        self.assertEqual(self.hint(None), [])

    def test_a_report_twice_is_retried_with_the_flag(self):
        self.assertEqual(self.hint((9, "twice", "task"), task(verdict="verify-failed")),
                         [self.said('fix round: run.py launch 1 --premise "<one sentence>"')])

    def test_a_recorded_failure_is_revised_when_it_can_be(self):
        t = task(verdict="verify-failed")
        self.assertEqual(self.hint((9, "twice", "verify"), t, revision_possible=(True, "")),
                         [("revision_possible", ["rows"]), self.said('run.py revise 1 --premise "<one sentence>"')])
        self.assertEqual(self.hint((9, "twice", "verify"), t, revision_possible=(False, "no"))[-1],
                         self.said('fix round: run.py launch 1 --premise "<one sentence>"'))

    def test_a_failure_that_is_not_closed_is_closed_first(self):
        self.assertEqual(self.hint((9, "twice", "verify")), [self.said(
            'run.py close 1, then run.py revise 1 --premise "<one sentence>" (run.py launch 1 --premise "<one sentence>" when no '
            "revision is possible)")])


class KeptTest(Case):
    ENTRY = {"kind": "verify", "attempt": 2, "id": "v", "name": "verify-1-2"}

    def release(self, rows=(), t=None, ctx=None, **given):
        ops = Script(t or task(sessions=[self.ENTRY]), **{"kept_sessions": ["s"], "fresh_rows": list(rows), **given})
        rules.release_kept(ops.task, ctx or context(), ops)
        self.assertEqual(ops.log[:2], [("kept_sessions", 2), ("fresh_rows",)])
        return ops.log[2:]

    def test_with_nothing_kept_nothing_is_read(self):
        ops = Script(task(), kept_sessions=[])
        rules.release_kept(ops.task, context(), ops)
        self.assertEqual(ops.log, [("kept_sessions", 2)])

    def test_a_worker_that_did_not_pass_is_stopped_at_once(self):
        self.assertEqual(self.release([row(status="ISSUES")], age_minutes=0),
                         [("stop_kept", 2, "no revision follows a worker ISSUES", {"only": ("task",)}), ("age_minutes", "2026-01-01T10:00:00Z")])

    def test_a_failed_verdict_with_no_revision_stops_both(self):
        t = task(verdict="verify-failed")
        log = self.release([row()], t, orders=orders(), revision_possible=(False, "off"))
        self.assertEqual(log, [("orders",), ("revision_possible", [row()]), ("stop_kept", 2, "no revision (off)")])

    def test_a_possible_revision_and_a_stop_order_release_nothing_yet(self):
        t = task(verdict="verify-failed")
        self.assertEqual(self.release([row()], t, orders=orders(), revision_possible=(True, ""), age_minutes=29)[2:], [("age_minutes", "2026-01-01T10:00:00Z")])
        self.assertEqual(self.release([row()], t, orders=orders(stop="STOP"), age_minutes=29), [("orders",), ("age_minutes", "2026-01-01T10:00:00Z")])

    def test_each_kind_is_stopped_once_its_newest_row_is_old(self):
        rows = [row(0, at="T0"), row(1, at="T1"), row(2, kind="verify", author="verify-1-2", at="T2a"),
                row(3, kind="verify", author="verify-1-2", at="T2"), row(4, kind="verify", author="other", at="T3")]
        log = self.release(rows, age_minutes=30)
        self.assertEqual(log, [("age_minutes", "T1"), ("stop_kept", 2, "its row #1 is older than 30 minutes", {"only": ("task",)}),
                               ("age_minutes", "T2"), ("stop_kept", 2, "its row #3 is older than 30 minutes", {"only": ("verify",)})])

    def test_the_worker_that_did_not_pass_is_stopped_before_the_verdict_is_looked_at(self):
        rows = [row(status="BLOCKED", at="T1")]
        log = self.release(rows, task(verdict="verify-failed"), orders=orders(), revision_possible=(False, "off"))
        self.assertEqual([entry[0] for entry in log], ["stop_kept", "orders", "revision_possible", "stop_kept"])

    def test_a_verifier_row_of_an_earlier_revision_still_counts_but_a_worker_row_does_not(self):
        rows = [row(1, at="T1"), row(2, kind="verify", author="verify-1-2", at="T2"), row(3, kind="revise", author="manager")]
        self.assertEqual(self.release(rows, age_minutes=1), [("age_minutes", "T2")])

    def test_without_an_entry_no_verifier_row_counts(self):
        self.assertEqual(self.release([row(kind="verify", author="verify-1-2")], task()), [])
        self.assertEqual(self.release([row(status="STOPPED")], task()), [])


class RoundTest(Case):
    def task(self, **meta):
        return task(round="rebase", round_from=HEAD, **{"pr": 7, "pushed": HEAD, **meta})

    def round(self, p=None, t=None, ctx=None, **given):
        ops = Script(t or self.task(), **({"read_request": p} if p else {}), **given)
        return rules.record_round(ops.task, ctx or context(pr_mode=True), ops), ops.log

    def test_a_closed_request_leaves_the_round_on(self):
        self.assertEqual(self.round(pr("CLOSED")), (False, [("read_request", 7), say(
            "pr-closed", "PR #7 closed without a merge during the rebase round",
            "the round goes on, and its close pushes to the closed request: reopen it on the host, or "
            "run.py round 1 --cancel (the task waits again at aaaaaaa)", attempt=2)]))

    def test_a_closed_request_is_said_before_its_head(self):
        self.assertEqual(self.round(pr("CLOSED", head=OTHER))[1][-1][1], "pr-closed")

    def test_a_moved_head_is_left_to_the_operator(self):
        self.assertEqual(self.round(pr(head=OTHER)), (False, [("read_request", 7), say(
            "pr-changed", "PR #7 head is bbbbbbb, not the pushed aaaaaaa; the round's close will be refused",
            "the operator decides: reset the branch to aaaaaaa and push, or run.py round 1 --cancel (the task waits again at aaaaaaa)",
            attempt=2)]))

    def test_the_kind_is_asked_whether_it_still_applies(self):
        p, t = pr(head=OTHER), self.task(pushed=OTHER)
        log = self.round(p, t, commit_of=HEAD, round_check=(True, None, ""))[1]
        self.assertEqual(log, [("read_request", 7), ("commit_of", HEAD), ("round_check", "rebase", HEAD, p)])
        log = self.round(p, t, commit_of=HEAD, round_check=(None, None, "unknown"))[1]
        self.assertEqual(log[2:], [("round_check", "rebase", HEAD, p),
                                   say("pr-pending", "the rebase round: unknown", "run.py record later", attempt=2)])
        t = self.task(pushed=OTHER)
        log = self.round(p, t, commit_of=HEAD, round_check=(False, None, "clean"))[1]
        self.assertEqual(log[2:], [("round_check", "rebase", HEAD, p), say(
            "round-not-needed", "the rebase round is no longer needed: clean",
            "run.py round 1 --cancel (the verified head aaaaaaa goes back as it is), or let the round finish", attempt=2)])

    def test_without_a_request_no_host_is_asked(self):
        for ctx, t in ((context(), self.task()), (context(pr_mode=True), self.task(pr=None))):
            self.assertEqual(self.round(ctx=ctx, t=t, commit_of=None), (False, [("commit_of", HEAD)]))
        self.assertEqual(self.round(ctx=context(kinds=()), t=self.task())[1], [])

    def test_a_merged_request_is_recorded(self):
        p = pr("MERGED")
        ended, log = self.round(p, landed=None, file_result=filed())
        self.assertTrue(ended)
        self.assertEqual(log[1], ("stop_live", 2, "worktree-task-1"))

    def merged(self, p, t=None, **given):
        ops = Script(t or self.task(round_verdict="test-verified", rounds=1), landed=None, **given)
        rules.round_merged(ops.task, context(), ops, p)
        return ops.log[1:]

    def test_the_verified_head_carries_its_verdict(self):
        p = pr("MERGED", merge_commit="c0de")
        fields = {"verdict": "test-verified", "verdict_ref": HEAD}
        self.assertEqual(self.merged(p, file_result=filed()), [
            ("file_result", "verify", 2, "PASS", f"Verdict: test-verified\nCarried: {HEAD} (the request merged during the rebase "
             f"round at {HEAD})\nHead: {HEAD}\n", {"key": "carried:2:1"}),
            ("landed", p), ("mark_merged", "operator", {"unset": lifecycle.ROUND_FIELDS, "landed": None, "pushed": HEAD, **fields}),
            say("merged", "PR #7 merged during the rebase round at c0de; its head carries the verified change of aaaaaaa: recorded "
                "merged_by=operator with that verdict", attempt=2), ("cleanup",)])

    def test_the_same_change_on_another_head_carries_too(self):
        t = self.task(round_verdict="test-verified", round_onto="o")
        p = pr("MERGED", head=OTHER)
        log = self.merged(p, t, commit_of=OTHER, same_change=(True, ""), file_result=filed())
        self.assertEqual(log, [
            ("commit_of", OTHER), ("commit_of", OTHER), ("same_change", HEAD, OTHER, "o"),
            ("file_result", "verify", 2, "PASS", f"Verdict: test-verified\nCarried: {HEAD} (the request merged during the rebase "
             f"round at {OTHER})\nHead: {HEAD}\n", {"key": "carried:2:0"}),
            ("landed", p), ("mark_merged", "operator", {"unset": lifecycle.ROUND_FIELDS, "landed": None, "pushed": OTHER,
                                                        "verdict": "test-verified", "verdict_ref": HEAD}),
            say("merged", "PR #7 merged during the rebase round at unknown commit; its head carries the verified change of aaaaaaa: "
                "recorded merged_by=operator with that verdict", attempt=2), ("cleanup",)])

    def test_another_head_has_no_verdict(self):
        t = self.task(round_verdict="test-verified", round_onto="o")
        log = self.merged(pr("MERGED", head=OTHER), t, commit_of=OTHER, same_change=(False, "differs"))
        self.assertEqual(log[3:], [("landed", pr("MERGED", head=OTHER)),
                                   ("mark_merged", "operator", {"unset": lifecycle.ROUND_FIELDS, "landed": None, "pushed": OTHER}),
                                   say("merged", "PR #7 merged during the rebase round at unknown commit; its head bbbbbbb is not the "
                                       "verified aaaaaaa: recorded merged_by=operator, with no verdict", attempt=2), ("cleanup",)])

    def test_a_head_that_is_not_here_is_fetched_and_without_a_target_is_not_compared(self):
        log = self.merged(pr("MERGED", head=OTHER), commit_of=None)
        self.assertEqual(log[:4], [("commit_of", OTHER), ("fetch_request_branch",), ("commit_of", OTHER), ("landed", pr("MERGED", head=OTHER))])
        log = self.merged(pr("MERGED", head=OTHER), commit_of=OTHER)
        self.assertEqual(log[2][0], "landed")


class ClosedTest(Case):
    def closed(self, t, ctx=None, **given):
        ops = Script(t, **{"rows": [], **given})
        rules.record_closed(ops.task, ctx or context(), ops)
        return ops.log

    def waiting(self, status="in_progress", **meta):
        return task(status=status, **{"phase": "awaiting_merge", "verdict": "test-verified", "verdict_ref": HEAD, **meta})

    def follow(self, t=None, ctx=None, **given):
        log = self.closed(t or self.waiting(), ctx, **{"verify_kind": "code", "orders": orders(), **given})
        self.assertEqual(log[:2], [("verify_kind",), ("rows",)])
        return log[2:]

    def test_an_abandoned_task_and_a_mismatch_are_left(self):
        ops = Script(task(abandoned="died"))
        rules.record_closed(ops.task, context(), ops)
        self.assertEqual(ops.log, [])
        self.assertEqual([e[0] for e in self.closed(task(phase="merged"))], ["rows", "say"])

    def test_a_merge_recorded_before_tg_done_is_finished(self):
        t = task(phase="merged", merged_at="t", status="in_progress")
        self.assertEqual(self.closed(t), [("rows",), ("finish_merged",), say("merged", "recorded t, but the task was not done; marked it done"),
                                          ("cleanup",)])
        t = task(status="done", phase="merged", gates={"merge": {"label": "x"}})
        self.assertEqual(self.closed(t)[1:], [("finish_merged",), say("merged", "recorded with nothing to merge, but its merge gate was open; cleared it"),
                                              ("cleanup",)])

    def test_a_merged_task_is_swept_only_by_a_sweep(self):
        t = task(status="done", phase="merged", merged_at="t")
        self.assertEqual(self.closed(t), [("rows",)])
        self.assertEqual(self.closed(t, context(sweep=True)), [("rows",), ("cleanup", {"sweep": True})])
        self.assertEqual(self.closed(task(status="done", phase="merged"), context(sweep=True)), [("rows",)])

    def test_a_dry_run_sends_nothing_back(self):
        log = self.closed(self.waiting(pr=None, gates={"merge": {"label": "x"}}), context(pr_mode=True, dry_run=True), verify_kind="code")
        self.assertEqual(log[2:], [say("unpublished", "closed at aaaaaaa, not pushed", "run.py close 1")])

    def test_local_mode_follows_the_branch(self):
        log = self.follow(self.waiting(gates={"merge": {"label": "x"}}), merged_into=True)
        self.assertEqual(log[:3], [("orders",), ("merged_into", HEAD), ("mark_merged", "operator")])

    def test_old_tasks_with_no_meta_or_attempt(self):
        self.assertEqual(self.closed({"id": 1, "status": "done", "title": "t"}), [("rows",)])
        rows = [row(attempt=1, body="Branch: old")]
        self.assertEqual(rules.closed_branch(task(attempt=None), Script(task(), rows=rows)), "old")
        ops = Script(task(attempt=None, phase="awaiting_merge", merge_hold={"hits": [], "decision": 4, "head": HEAD}),
                     fresh_rows=[], file_result=filed(), unclosed_next="n")
        rules.send_back(ops.task, ops, types.SimpleNamespace(note=None, row=1, by="owner"))
        self.assertEqual((ops.log[1][2], ops.log[-1][4]), (1, {"attempt": 1}))

    def test_a_change_sent_back_is_sent_back(self):
        t = self.waiting(merge_hold={"hits": ["h"], "decision": 4, "head": HEAD})
        answer = types.SimpleNamespace(choice="back", note=" no\nway ", row=11, by="owner")
        log = self.follow(t, orders=orders(enabled=True), hold_answer=answer, merged_into=False, fresh_rows=[], file_result=filed(),
                          unclosed_next="next")
        body = (f"Verdict: verify-failed\nRan: nothing; the owner's decision #4\nHead: {HEAD}\nIssues:\n"
                "- blocking: the owner sent this change back: no way\n- blocking: the merge rule it hit: h\n")
        self.assertEqual(log, [
            ("orders",), ("hold_answer",), ("merged_into", HEAD), ("fresh_rows",),
            ("file_result", "verify", 2, "ISSUES", body, {"author": "owner"}),
            ("keep_hold", {"hits": ["h"], "decision": 4, "head": HEAD, "state": "back", "sent_back": 11}),
            ("advance", "send_back", {"unset": ("verdict_ref", "merge_requested"), "verdict": "verify-failed"}), ("clear_gate",),
            ("unclosed_next", "verify-failed", 2), say("held", "sent back by owner: no way; h", "next", attempt=2)])

    def test_a_verdict_row_that_is_there_is_not_filed_again(self):
        t = task(merge_hold={"hits": [], "decision": 4, "head": HEAD})
        answer = types.SimpleNamespace(choice="back", note=None, row=11, by="owner")
        body = f"Verdict: verify-failed\nRan: nothing; the owner's decision #4\nHead: {HEAD}\nIssues:\n- blocking: the owner sent this change back: no reason given\n"
        ops = Script(t, fresh_rows=[row(kind="verify", author="owner", body=body)], unclosed_next="n")
        t["meta"]["phase"] = "awaiting_merge"
        rules.send_back(ops.task, ops, answer)
        self.assertEqual(ops.log[1][0], "keep_hold")
        ops = Script(task(phase="awaiting_merge", merge_hold=t["meta"]["merge_hold"]), fresh_rows=[row(kind="verify", body="other")],
                     file_result=filed(), unclosed_next="n")
        rules.send_back(ops.task, ops, answer)
        self.assertEqual(ops.log[1][0], "file_result")

    def test_an_answer_that_does_not_send_it_back_leaves_it_waiting(self):
        for answer in (None, types.SimpleNamespace(choice="approve")):
            ops = Script(task(), orders=orders(enabled=True), hold_answer=answer)
            self.assertIsNone(rules.sent_back(ops))
        ops = Script(task(), orders=orders())
        self.assertIsNone(rules.sent_back(ops))

    def test_a_change_sent_back_that_landed_is_not_sent_back(self):
        answer = types.SimpleNamespace(choice="back")
        log = self.follow(self.waiting(pr=7, gates={"merge": {"label": "x"}}), context(pr_mode=True), orders=orders(enabled=True),
                          hold_answer=answer, read_request=pr("MERGED"), follow_request=None, request_gate=None)
        self.assertEqual([e[0] for e in log], ["orders", "hold_answer", "read_request", "read_request", "follow_request", "request_gate"])

    def test_what_landed_already(self):
        def landed(ctx, t, **given):
            ops = Script(t, **given)
            return rules.landed_already(t, ctx, ops), ops.log
        self.assertEqual(landed(context(), self.waiting(), merged_into=True), (True, [("merged_into", HEAD)]))
        pr_ctx = context(pr_mode=True)
        self.assertEqual(landed(pr_ctx, self.waiting()), (False, []))
        self.assertEqual(landed(pr_ctx, self.waiting(pr="7"), read_request=pr("CLOSED")), (True, [("read_request", 7)]))
        self.assertEqual(landed(pr_ctx, self.waiting(pr=7), read_request=pr(), landed_in_batch=None),
                         (False, [("read_request", 7), ("landed_in_batch", pr())]))
        self.assertTrue(landed(pr_ctx, self.waiting(pr=7), read_request=pr(), landed_in_batch=pr(number=9))[0])

    def test_an_unpublished_task_gets_the_gate_of_its_branch(self):
        rows = [row(body="Branch: feature")]
        log = self.follow(ctx=context(pr_mode=True), rows=rows)
        self.assertEqual([e[0] for e in log], ["orders", "rows", "branch_gate", "say"])
        self.assertEqual(log[2], ("branch_gate", "feature"))

    def test_a_request_is_followed_and_its_gate_written_while_it_waits(self):
        log = self.follow(self.waiting(pr="7"), context(pr_mode=True), read_request=pr(), follow_request=None)
        self.assertEqual(log, [("orders",), ("read_request", 7), ("follow_request", pr()), ("request_gate", 7, "https://host/7")])

        def merged_by_request(p):
            t["meta"]["merged_at"] = "t"
        t = self.waiting(pr=7)
        ops = Script(t, follow_request=merged_by_request, read_request=pr())
        rules.follow_closed_request(t, ops)
        self.assertEqual([e[0] for e in ops.log], ["read_request", "follow_request"])


class ClosedBranchTest(Case):
    def waiting(self, **meta):
        return task(phase="awaiting_merge", verdict_ref=HEAD, **meta)

    def follow(self, t=None, ctx=None, **given):
        ops = Script(t or self.waiting(gates={"merge": {"label": "x"}}), **given)
        rules.follow_closed_branch(ops.task, ctx or context(), ops)
        return ops.log

    def test_a_commit_in_the_target_is_merged(self):
        t = self.waiting(merge_requested={"head": HEAD, "by": "pr-manager"})
        self.assertEqual(self.follow(t, merged_into=True), [
            ("merged_into", HEAD), ("mark_merged", "pr-manager"), say("merged", f"{HEAD} is in HEAD; recorded merged_by=pr-manager"),
            ("cleanup",)])

    def test_a_branch_that_waits_is_said_with_what_it_blocks(self):
        log = self.follow(self.waiting(), merged_into=False, rows=[], conflicts=(False, None, ""), orders=orders(), waiting_on_this=[4, 5])
        self.assertEqual(log, [
            ("merged_into", HEAD), ("rows",), ("branch_gate", "worktree-task-1"), ("conflicts", HEAD), ("orders",), ("waiting_on_this",),
            say("unmerged", f"branch worktree-task-1 at {HEAD} is ready to merge; blocks #4 #5")])

    def test_a_conflict_offers_a_round(self):
        log = self.follow(merged_into=False, rows=[row(body="Branch: b")], conflicts=(True, None, "both changed f"), target_name="main",
                          decision=lambda text: f"<{text}>")
        self.assertEqual(log, [("merged_into", HEAD), ("rows",), ("conflicts", HEAD), ("target_name",),
                               ("decision", "Resolve merge of b into main"), say(
            "conflict", "branch b at aaaaaaa: both changed f",
            "run.py round 1 rebase (a new attempt on the same request), or <Resolve merge of b into main>")])

    def test_with_the_rules_on_a_hold_ends_the_line(self):
        log = self.follow(merged_into=False, rows=[], conflicts=(False, None, ""), orders=orders(enabled=True), commit_of=None,
                          check_hold={"state": "pending"})
        self.assertEqual(log[-2:], [("commit_of", "worktree-task-1"), ("check_hold", HEAD)])

    def approve(self, ctx=None, given_orders=None, state="approved", **given):
        t = self.waiting(merge_hold={"state": state})
        ops = Script(t, check_hold=None, commit_of=OTHER, orders=given_orders or orders(enabled=True), **given)
        return rules.merge_held_or_approved(t, ctx or context(), ops, "b", HEAD), ops.log

    def test_an_approval_merges_the_branch(self):
        for ctx in (context(), context(dry_run=True, readonly=True)):
            self.assertEqual(self.approve(ctx), (True, [("commit_of", "b"), ("check_hold", OTHER), ("orders",), ("merge_branch", "b")]))

    def test_nothing_merges_without_an_approval_the_merge_line_and_no_stop(self):
        for kwargs in ({"state": "pending"}, {"given_orders": orders(merge=False)}, {"given_orders": orders(stop="STOP")},
                       {"ctx": context(dry_run=True)}):
            with self.subTest(kwargs):
                merged, log = self.approve(**kwargs)
                self.assertFalse(merged)
                self.assertEqual(log[-1], ("orders",))


class SentBackMergedTest(Case):
    HOLD = {"state": "back", "head": HEAD}

    def test_only_a_held_back_task_in_flight_is_asked(self):
        self.assertTrue(rules.held_back_in_flight(task(merge_hold=self.HOLD)))
        for t in (task(), task(merge_hold={"state": "pending"}), task(status="done", merge_hold=self.HOLD),
                  task(merge_hold=self.HOLD, phase="awaiting_merge")):
            self.assertFalse(rules.held_back_in_flight(t))

    def merged(self, ctx, t=None, **given):
        ops = Script(t or task(merge_hold=self.HOLD, pr=7), **given)
        return rules.merged_while_sent_back(ops.task, ctx, ops), ops.log

    def test_a_merged_request_is_recorded(self):
        p = pr("MERGED")
        found, log = self.merged(context(pr_mode=True), read_request=p, landed=("a", "b"))
        self.assertTrue(found)
        self.assertEqual(log, [("read_request", 7), ("landed", p), ("stop_live", 2, "worktree-task-1"),
                               ("mark_merged", "operator", {"landed": ("a", "b")}),
                               say("merged", "PR #7 merged; recorded merged_by=operator"), ("cleanup",)])

    def test_an_open_request_is_not(self):
        self.assertEqual(self.merged(context(pr_mode=True), read_request=pr()), (False, [("read_request", 7)]))

    def test_without_a_request_the_target_is_asked(self):
        for ctx, t in ((context(), task(merge_hold=self.HOLD, pr=7)), (context(pr_mode=True), task(merge_hold=self.HOLD))):
            self.assertEqual(self.merged(ctx, t, merged_into=False), (False, [("merged_into", HEAD)]))
        found, log = self.merged(context(), merged_into=True)
        self.assertEqual(log[1:], [("stop_live", 2, "worktree-task-1"), ("mark_merged", "operator", {"landed": None}),
                                   say("merged", f"{HEAD} is in HEAD; recorded merged_by=operator"), ("cleanup",)])


class AtTheCapTest(Case):
    """From the third attempt on, a retry names the task, the attempt and the override."""
    STEP = 'run.py abandon 1 {0} --why "<one line>" (the cap is 3 attempts), or {1}run.py launch 1 --attempt 4 to override'
    DIED = STEP.format("died", "")
    ANY = STEP.format("<died|tool-error|stuck|failed|scope-wrong|superseded|operator>", "")

    def task(self, **meta):
        return task(attempt=3, **{"phase": "running", **meta})

    def step(self, ops):
        return next(entry for entry in ops.log if entry[0] == "say")[3]

    def test_a_session_in_no_known_state(self):
        ops = Script(self.task())
        rules.record_silent(ops.task, context(), ops, 3, [], rules.Waiting([session(sid="s", status="idle", attempt=3)]))
        self.assertEqual(self.step(ops), "claude logs s; if it has stopped working, "
                         + self.STEP.format("stuck", "run.py stop 1, then run.py record and "))

    def test_a_stuck_worker(self):
        ops = Script(self.task(), last_output=[], file_result=filed())
        rules.record_stuck_worker(ops.task, context(), ops, 3, session(sid="s", waiting="prompt"))
        self.assertEqual(ops.log[-1][3], rules.PROMPT_HINT.format(sid="s", cmd=self.STEP.format("stuck", "")))

    def test_a_death_and_a_death_filed_earlier(self):
        ops = Script(self.task(), file_result=filed())
        rules.file_died(ops.task, ops, 3, "w", None, False)
        self.assertEqual(self.step(ops), self.DIED)
        ops = Script(self.task())
        rules.record_result(ops.task, context(), ops, 3, [], row(status="DIED"), [])
        self.assertEqual(self.step(ops), self.DIED)

    def test_stops_of_every_kind(self):
        stopped = lambda body: row(status="STOPPED", attempt=3, body=body, author="manager")
        ops = Script(self.task())
        rules.record_result(ops.task, context(), ops, 3, [], stopped("Head: x\nReason: recover"), [])
        self.assertEqual(self.step(ops), self.ANY)
        for given in (dict(has_worktree=True, is_git_worktree=False), dict(has_worktree=True, is_git_worktree=True,
                      current_branch="worktree-task-1", changed_files="", head=HEAD)):
            ops = Script(self.task(), file_result=filed(), **given)
            rules.commit_stopped(ops.task, context(), ops, 3, [stopped("Reason: recover")], [])
            self.assertEqual(ops.log[-1][3], self.ANY)
            self.assertEqual(ops.log[-1][4]["attempt"], 3)
        ops = Script(self.task(), file_result=filed(), head_if_any=HEAD)
        rules.keep_wrong_branch(ops.task, ops, 3, stopped("Reason: recover"), "s", "/w", "main", "")
        self.assertEqual(ops.log[-1][3], self.STEP.format("<died|tool-error|stuck|failed|scope-wrong|superseded|operator>",
                                                          "fix the branch (launch says how), then "))

    def test_reports_that_arrived(self):
        ops = Script(self.task(), waiting_decisions=[])
        rules.record_arrived(ops.task, context(), ops, 3, row(status="BLOCKED", author="manager"))
        self.assertEqual(self.step(ops), rules.PROMPT_HINT.format(sid="<sid>", cmd=self.STEP.format("stuck", "")))
        ops = Script(self.task(), waiting_decisions=[], answered_decisions=[8])
        rules.record_arrived(ops.task, context(), ops, 3, row(status="BLOCKED"))
        self.assertEqual(self.step(ops), "decision #8 answered; " + self.ANY)
        ops = Script(self.task(), waiting_decisions=[], verifier_reasons=[], rows=[], premise_state=None)
        rules.record_arrived(ops.task, context(), ops, 3, row(status="ISSUES"))
        self.assertEqual(self.step(ops), self.ANY)


class BoundaryTest(unittest.TestCase):
    OUTSIDE = {"run", "board", "subprocess", "os", "socket", "shutil", "config", "mailbox", "sqlite3"}

    def test_the_rule_module_imports_nothing_that_reaches_outside_takes_no_run_and_is_not_long(self):
        with open(os.path.join(SCRIPTS, "record_rules.py")) as fh:
            text = fh.read()
        for node in ast.walk(ast.parse(text)):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            self.assertFalse({n.split(".")[0] for n in names} & self.OUTSIDE, names)
            if isinstance(node, ast.FunctionDef):
                self.assertNotIn("run", [arg.arg for arg in node.args.args], f"{node.name} takes run")
        self.assertLessEqual(len(text.splitlines()), 900)

    def test_the_shell_has_the_methods_of_the_protocol_with_their_signatures(self):
        import run
        shell = {name: value for name, value in vars(run.RecordShell).items() if callable(value) and not name.startswith("_")}
        self.assertEqual(set(shell), set(OPS))

        def parameters(function):
            return [(p.name, p.kind, p.default) for p in inspect.signature(function).parameters.values()]
        for name in OPS:
            with self.subTest(name):
                self.assertEqual(parameters(shell[name]), parameters(OPS[name]))

    def test_the_script_accepts_exactly_the_methods_of_the_protocol(self):
        ops = Script(task(), **{name: None for name in OPS})
        self.assertTrue(all(callable(getattr(ops, name)) for name in OPS))
        with self.assertRaises(AttributeError):
            ops.fetch
        with self.assertRaises(AssertionError):
            Script(task(), fetch=None)
        with self.assertRaises(TypeError):
            ops.read_request()
        SCRIPTS_MADE.clear()

    def test_only_listed_shell_methods_print_or_decide(self):
        with open(os.path.join(SCRIPTS, "run.py")) as fh:
            tree = ast.parse(fh.read())
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        shell = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "RecordShell")

        def calls(node):
            return [call for call in ast.walk(node) if isinstance(call, ast.Call)]

        def emits(node):
            return any(isinstance(call.func, ast.Attribute) and call.func.attr == "emit" for call in calls(node))

        def named(node):
            return {call.func.id for call in calls(node) if isinstance(call.func, ast.Name)}

        def calls_a_close_rule(node):
            return any(isinstance(c.func, ast.Attribute) and getattr(c.func.value, "id", "") == "crules" for c in calls(node))
        printing = {name for name, node in functions.items() if emits(node) or calls_a_close_rule(node)}
        while more := {name for name, node in functions.items() if name not in printing and named(node) & printing}:
            printing |= more
        methods_of_shell = [node for node in shell.body if isinstance(node, ast.FunctionDef)]
        for method in methods_of_shell:
            if method.name != "say":
                refuses = any(isinstance(node, ast.Raise) for node in ast.walk(method))
                self.assertFalse(emits(method) or refuses, f"RecordShell.{method.name} prints or refuses; a rule does that")
        def calls_a_request_rule(node):
            return any(isinstance(c.func, ast.Attribute) and getattr(c.func.value, "id", "") == "rrules" for c in calls(node))
        self.assertEqual({m.name for m in methods_of_shell if named(m) & printing or calls_a_request_rule(m)}, SHELL_PRINTS)


# The shell methods that call a helper which prints: it is shared with other commands, or belongs to another family.
SHELL_PRINTS = {"restore_sessions", "stop_kept", "stop_live", "verify_kind", "deliver_messages", "frozen_checks", "verifier_reasons",
                "ci_evaluate", "say_verified", "escalation_hint", "unclosed_next", "follow_request", "check_hold", "merge_branch",
                "mark_merged", "finish_merged", "cleanup"}


if __name__ == "__main__":
    unittest.main()
