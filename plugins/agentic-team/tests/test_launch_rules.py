"""The rules for starting a worker (scripts/launch_rules.py) and for the launch mark (scripts/launch_marks.py), with
scripted answers in place of git, the code host, the sessions and Taskgraph: no test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import copy
import dataclasses
import datetime
import inspect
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

import host as codehost  # noqa: E402
import launch_marks as marks  # noqa: E402
import launch_rules as rules  # noqa: E402
import lifecycle  # noqa: E402

HEAD, OTHER = "a" * 40, "b" * 40
BASE, NEW = "c" * 40, "d" * 40


OPS = rule_script.methods(rules.LaunchOps)


class FullSay(rule_script.Script):
    say_in_full = True


def Script(task, protocol=rules.LaunchOps, **answers):
    return FullSay(task, protocol, **answers)


Case = rule_script.Case


def answers(*values):
    """An answer that gives `values` one after the other."""
    left = iter(values)
    return lambda *args, **kw: next(left)


def task(status="open", derived="ready", type="task", **meta):
    return {"id": 1, "type": type, "status": status, "derived_status": derived, "meta": dict(meta)}


def args(**given):
    values = {"id": 1, "dry_run": False, "keyword": None, "base": None, "tier": None, "attempt": None, "model": None,
              "effort": None, "cause": None, "kind": "rebase"}
    return types.SimpleNamespace(**{**values, **given})


def context(pr_mode=False, json=False, merge_base="", cap=2):
    return rules.LaunchContext(pr_mode, json, "origin", merge_base, cap)


def orders(stop=None):
    return types.SimpleNamespace(stop=stop is not None, stop_line=stop)


def role(name="builder", tier=None):
    return types.SimpleNamespace(name=name, tier=tier)


def choice(tier="implementation", tier_from="default", named=None, kind="code"):
    return rules.Choice(named, tier, tier_from, kind, "config")


CHOICE = choice()


@dataclasses.dataclass
class Sess:
    sid: str = "s1"
    name: str = "task-1-1"
    wtname: str = "task-1"
    cwd: str = "/r/.claude/worktrees/task-1"
    recorded: bool = False
    live: bool = True
    kind: str = "task"
    task_id: int = 1
    attempt: int = 1
    waiting: str = None
    row: dict = dataclasses.field(default_factory=dict)

    def describe(self):
        return f"{self.sid} ({self.name})"


def row(number, status="PASS", kind="task", attempt=1, author="task-1-1", body=""):
    return {"id": number, "kind": kind, "attempt": attempt, "status": status, "author": author, "body": body}


ORDERS = ("orders",)
TOGETHER, END = ("together",), ("end-together",)
KEEP_UNSET = [*rules.LAUNCH_UNSET, "launching"]


def said(event, detail, next=None, attempt=None, session=None):
    return ("say", event, detail, next, attempt, session)


def meta(**values):
    return [lifecycle.meta_arg(k, v) for k, v in values.items()]


# ------------------------------------------------------------------ the launch mark

AT = "2026-01-02T03:04:05Z"
SINCE = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.timezone.utc).timestamp()
ENTRY = {"kind": "task", "attempt": 1, "name": "task-1-1", "worktree": "task-1", "model": "m"}


def mark(event="launch", entry=ENTRY, **more):
    return {"attempt": entry["attempt"], "at": AT, "event": event, "entry": entry, "keep": [], "unset": [], "seen": [], **more}


def started(sid="s1", since=0, **more):
    return Sess(sid=sid, row={"startedAt": (SINCE + since) * 1000}, **more)


class EntryRowsTest(Case):
    ROWS = [row(1, author="task-1-1"), row(2, kind="ask", author="task-1-1"), row(3, kind="ack", author="task-1-1"),
            row(4, kind="verify", author="task-1-1"), row(5, author="other"), row(6, attempt=2), row(7, kind="answer")]

    def test_the_rows_of_a_worker_are_its_reports_asks_and_acks(self):
        ops = Script(task(), results=self.ROWS)
        self.assertEqual(marks.entry_rows(ENTRY, ops), [1, 2, 3])
        self.assertEqual(ops.log, [("results",)])

    def test_the_rows_of_a_verifier_are_its_verdicts(self):
        self.assertEqual(marks.entry_rows({**ENTRY, "kind": "verify"}, Script(task(), results=self.ROWS)), [4])


class MarkLaunchingTest(Case):
    def test_the_mark_is_written_with_the_rows_seen_and_sent(self):
        ops = Script(task(), now=AT, results=[row(1)])
        marks.mark_launching(ops, "launch", ENTRY, ("k",), ("u",), base=BASE)
        written = {"attempt": 1, "at": AT, "event": "launch", "entry": ENTRY, "keep": ["k"], "unset": ["u"], "seen": [1],
                   "base": BASE}
        self.assertEqual(ops.log, [("now",), ("results",), ("write", {"launching": written}), ("flush",)])


class LaunchMarkTest(Case):
    def test_a_mark_that_says_enough_gets_the_time_it_was_written(self):
        for at in (AT, "2026-01-02T03:04:05", "2026-01-02T11:04:05+08:00"):
            with self.subTest(at):
                found = marks.launch_mark({**mark(), "at": at})
                self.assertEqual(found, {**mark(), "at": at, "since": SINCE})

    def test_a_mark_that_does_not_is_none(self):
        bad = [None, "x", mark(entry=ENTRY) | {"entry": None}, mark() | {"attempt": "1"}, mark(event="adopt"),
               mark(entry={**ENTRY, "kind": "x"}), mark(entry={**ENTRY, "worktree": ""}), mark(entry={**ENTRY, "name": ""}),
               mark() | {"at": "soon"}, {k: v for k, v in mark().items() if k != "at"}]
        for raw in bad:
            with self.subTest(raw):
                self.assertIsNone(marks.launch_mark(raw))

    def test_every_event_and_kind_that_settle_knows(self):
        for event in ("launch", "round", "verify"):
            for kind in ("task", "verify"):
                self.assertIsNotNone(marks.launch_mark(mark(event=event, entry={**ENTRY, "kind": kind})))


class LaunchSessionsTest(Case):
    def found(self, sessions, kind="task", here=True):
        given = {**mark(entry={**ENTRY, "kind": kind}), "since": SINCE}
        ops = Script(task(), sessions=sessions, **({"in_worktree": here} if here is not None else {}))
        return marks.launch_sessions(given, ops), ops.log

    def test_an_unrecorded_row_in_the_folder_started_since_the_mark_may_be_the_session(self):
        s = started()
        found, log = self.found([s])
        self.assertEqual(found, [s])
        self.assertEqual(log, [("forget_sessions",), ("sessions",), ("in_worktree", s.cwd, "task-1")])

    def test_a_row_started_up_to_a_second_before_the_mark_counts(self):
        self.assertEqual(len(self.found([started(since=-1)])[0]), 1)
        self.assertEqual(self.found([started(since=-1.5)])[0], [])

    def test_rows_that_cannot_be_it(self):
        for s in (started(recorded=True), started(sid=""), started(cwd="")):
            with self.subTest(s):
                self.assertEqual(self.found([s], here=None)[0], [])
        self.assertEqual(self.found([started()], here=False)[0], [])
        self.assertEqual(self.found([Sess(row={"startedAt": "now"}), Sess(row={})])[0], [])

    def test_a_verifier_row_is_never_a_workers_and_a_verifiers_mark_takes_either(self):
        self.assertEqual(self.found([started(kind="verify")])[0], [])
        both = [started(kind="verify"), started("s2")]
        self.assertEqual(self.found(both, kind="verify")[0], both)


class LikelySessionsTest(Case):
    def test_the_live_rows_then_the_one_with_the_name(self):
        live, dead = started(), started("s2", live=False)
        self.assertEqual(marks.likely_sessions([dead, live], ENTRY), [live])
        self.assertEqual(marks.likely_sessions([dead], ENTRY), [dead])
        named, other = started(name="task-1-1"), started("s2", name="x")
        self.assertEqual(marks.likely_sessions([other, named], ENTRY), [named])
        self.assertEqual(marks.likely_sessions([other, started("s3", name="y")], ENTRY), [other, started("s3", name="y")])
        self.assertEqual(marks.likely_sessions([named, started("s2")], ENTRY), [named, started("s2")])

    def test_a_resumed_session_is_named_after_its_revision(self):
        entry = {**ENTRY, "resumed_from": "s0", "revision": 2}
        plain, revised = started(name="task-1-1"), started("s2", name="task-1-1-r2")
        self.assertEqual(marks.likely_sessions([plain, revised], entry), [revised])


class AttemptEditTest(Case):
    def edit(self, t, keep=("k",), unset=("u",)):
        ops = Script(t, now=AT)
        marks.attempt_edit(t, ops, 2, "task-1-2", "m", {"id": "s1"}, "launch", list(keep), list(unset))
        return ops.log

    def args_of(self, sessions=(), extra=()):
        return [*meta(session="task-1-2", model="m", attempt=2, started_at=AT, sessions=[*sessions, {"id": "s1"}],
                      phase="running"), "k", *extra]

    def test_the_start_is_one_edit(self):
        self.assertEqual(self.edit(task(sessions=[{"id": "s0"}])),
                         [("phase_after", "launch"), ("now",), ("edit_args", self.args_of([{"id": "s0"}]), ["u"])])

    def test_the_mailbox_state_of_earlier_attempts_goes(self):
        table = {"1": {"attempt": 1}, "2": {"attempt": 2}, "3": "junk", "4": {}}
        log = self.edit(task(mailbox=table))
        self.assertEqual(log, [
            ("phase_after", "launch"), ("now",),
            ("edit_args", ['session="task-1-2"', 'model="m"', "attempt=2", 'started_at="2026-01-02T03:04:05Z"', 'sessions=[{"id": "s1"}]', 'phase="running"', "k", 'mailbox={"2": {"attempt": 2}}'], ["u"])])

    def test_a_mailbox_with_nothing_left_is_removed(self):
        log = self.edit(task(mailbox={"1": {"attempt": 1}}))
        self.assertEqual(log, [
            ("phase_after", "launch"), ("now",),
            ("edit_args", ['session="task-1-2"', 'model="m"', "attempt=2", 'started_at="2026-01-02T03:04:05Z"', 'sessions=[{"id": "s1"}]', 'phase="running"', "k"], ["u", "mailbox"])])

    def test_a_mailbox_that_is_current_stays_as_it_is(self):
        log = self.edit(task(mailbox={"2": {"attempt": 2}}))
        self.assertEqual(log, [
            ("phase_after", "launch"), ("now",),
            ("edit_args", ['session="task-1-2"', 'model="m"', "attempt=2", 'started_at="2026-01-02T03:04:05Z"', 'sessions=[{"id": "s1"}]', 'phase="running"', "k"], ["u"])])


class SettleLaunchTest(Case):
    def settle(self, t, **given):
        ops = Script(t, **given)
        return marks.settle_launch(t, ops), ops.log

    def test_a_task_with_no_mark_has_nothing_to_settle(self):
        self.assertEqual(self.settle(task()), (None, []))

    def test_a_mark_that_cannot_be_read_is_cleared(self):
        self.assertEqual(self.settle(task(launching="x")),
                         ("cleared", [("clear_mark",), said("launch-reset", "cleared a launch mark that cannot be read",
                                                            "run.py record")]))

    def test_a_task_with_no_meta_has_no_mark(self):
        ops = Script({"id": 1})
        self.assertIsNone(marks.settle_launch(ops.task, ops))
        self.assertEqual(ops.log, [])

    def test_a_mark_with_no_lists_is_finished_as_one_with_empty_lists(self):
        bare = {k: v for k, v in mark().items() if k not in ("keep", "unset", "seen")}
        logs = []
        for found in (mark(), bare):
            settled, log = self.settle(task(launching=found), sessions=[started()], in_worktree=True, now=AT)
            self.assertEqual(settled["sid"], "s1")
            logs.append(log)
        self.assertEqual(logs[0], logs[1])
        _, log = self.settle(task(launching=bare), sessions=[], results=[], clock=SINCE + 61)
        self.assertEqual([c[0] for c in log], ["forget_sessions", "sessions", "results", "clock", "clear_mark", "say"])

    def test_two_sessions_in_the_folder_keep_the_mark(self):
        two = [started(), started("s2")]
        ops = Script(task(launching=mark()), sessions=two, in_worktree=True)
        self.assertEqual(self.refused(lambda: marks.settle_launch(ops.task, ops))[0],
                         "#1: 2 sessions started in task-1 since the launch of attempt 1 stopped halfway: s1 (task-1-1), "
                         "s2 (task-1-1); only one can be its session: end the others with claude stop <id>, then run the "
                         "command again")

    def unstarted(self, t, clock, **given):
        return self.settle(t, sessions=[], results=[], clock=clock, **given)

    def test_a_young_mark_waits_for_its_session(self):
        for more, text in (({}, "#1: launch in progress or just crashed; retry in a minute"),
                           ({"failed": True}, "#1: the last start failed; its session may still appear, retry in 50 seconds")):
            with self.subTest(more):
                ops = Script(task(launching=mark(**more)), sessions=[], results=[], clock=SINCE + 10)
                self.assertEqual(self.refused(lambda: marks.settle_launch(ops.task, ops))[0], text)

    def test_an_old_mark_with_no_session_is_cleared(self):
        cleared, log = self.unstarted(task(attempt=1, launching=mark()), SINCE + 60)
        self.assertEqual(cleared, "cleared")
        self.assertEqual(log, [("forget_sessions",), ("sessions",), ("results",), ("clock",), ("clear_mark",),
                               said("launch-reset", "an earlier launch left no session",
                                    "unless this command starts it again: run.py launch 1", attempt=1)])

    def test_a_round_names_its_kind(self):
        for entry, kind in ((ENTRY, "<kind>"), ({**ENTRY, "round": "rebase"}, "rebase")):
            with self.subTest(kind):
                _, log = self.unstarted(task(launching=mark("round", entry)), SINCE + 61)
                self.assertEqual(log, [
                    ("forget_sessions",), ("sessions",), ("results",), ("clock",), ("clear_mark",),
                    said("launch-reset", "an earlier round left no session",
                         f"unless this command starts it again: run.py round 1 {kind}", attempt=1)])

    def test_a_first_launch_with_no_session_takes_its_worktree_along(self):
        t = task(launching=mark(base=BASE))
        for there in (True, False):
            with self.subTest(there):
                given = {"readonly": False, "worktree_there": there, **({} if there else {"commit_of": BASE}),
                         "remove_unused_worktree": None}
                _, log = self.unstarted(copy.deepcopy(t), SINCE + 61, **given)
                self.assertEqual(log, [
                    ("forget_sessions",), ("sessions",), ("results",), ("clock",), ("readonly",), ("worktree_there",),
                    *([] if there else [("commit_of", "refs/heads/worktree-task-1")]),
                    ("remove_unused_worktree", BASE), ("clear_mark",),
                    said("launch-reset", "an earlier launch left no session",
                         "unless this command starts it again: run.py launch 1", attempt=1)])

    def test_a_worktree_that_must_stay_is_named(self):
        _, log = self.unstarted(task(launching=mark(base=BASE)), SINCE + 61, readonly=False, worktree_there=True,
                                remove_unused_worktree="a session row uses it")
        self.assertEqual(log, [
            ("forget_sessions",), ("sessions",), ("results",), ("clock",), ("readonly",), ("worktree_there",),
            ("remove_unused_worktree", BASE), ("clear_mark",),
            said("launch-reset", "an earlier launch left no session; kept .claude/worktrees/task-1: a session row uses it", "unless this command starts it again: run.py launch 1", attempt=1)])

    def test_a_worktree_that_is_not_there_or_a_read_only_run_removes_nothing(self):
        _, log = self.unstarted(task(launching=mark(base=BASE)), SINCE + 61, readonly=False, worktree_there=False,
                                commit_of=None)
        self.assertEqual(log, [
            ("forget_sessions",), ("sessions",), ("results",), ("clock",), ("readonly",), ("worktree_there",),
            ("commit_of", "refs/heads/worktree-task-1"), ("clear_mark",),
            said("launch-reset", "an earlier launch left no session", "unless this command starts it again: run.py launch 1", attempt=1)])
        _, log = self.unstarted(task(launching=mark(base=BASE)), SINCE + 61, readonly=True)
        self.assertEqual(log, [
            ("forget_sessions",), ("sessions",), ("results",), ("clock",), ("readonly",), ("clear_mark",),
            said("launch-reset", "an earlier launch left no session", "unless this command starts it again: run.py launch 1", attempt=1)])

    def test_only_a_first_launch_with_a_base_looks_for_the_worktree(self):
        for event, more, attempt in (("round", {"base": BASE}, None), ("launch", {}, None), ("launch", {"base": BASE}, 1)):
            with self.subTest((event, attempt)):
                t = task(launching=mark(event, **more), **({"attempt": attempt} if attempt else {}))
                _, log = self.unstarted(t, SINCE + 61)
                word = "round" if event == "round" else "launch"
                again = "round 1 <kind>" if event == "round" else "launch 1"
                self.assertEqual(log, [
                    ("forget_sessions",), ("sessions",), ("results",), ("clock",), ("clear_mark",),
                    said("launch-reset", f"an earlier {word} left no session",
                         f"unless this command starts it again: run.py {again}", attempt=1)])

    def test_a_row_that_was_seen_before_the_start_does_not_say_it_started(self):
        _, log = self.settle(task(launching=mark(seen=[1])), sessions=[], results=[row(1)], clock=SINCE + 61)
        self.assertEqual(log, [
            ("forget_sessions",), ("sessions",), ("results",), ("clock",), ("clear_mark",),
            said("launch-reset", "an earlier launch left no session", "unless this command starts it again: run.py launch 1", attempt=1)])

    def found(self, t, sessions, **given):
        here = {"in_worktree": True, "now": AT} if sessions else {}
        return self.settle(t, sessions=sessions, **here, **given)

    def test_a_session_that_runs_is_adopted(self):
        s = started()
        s.row["sessionId"] = "full"
        t = task(launching=mark(keep=["k", 3], unset=["u", None]))
        entry = {**ENTRY, "id": "s1", "sessionId": "full"}
        result, log = self.found(t, [s])
        self.assertEqual(result, {**mark(keep=["k", 3], unset=["u", None]), "since": SINCE, "entry": entry, "sid": "s1"})
        self.assertEqual(log, [
            ("forget_sessions",), ("sessions",), ("in_worktree", s.cwd, "task-1"), ("forget_sessions",), TOGETHER,
            ("start_task",), ("phase_after", "launch"), ("now",),
            ("edit_args", [*meta(session="task-1-1", model="m", attempt=1, started_at=AT, sessions=[entry], phase="running"), "k"],
             ["u", "launching"]), END, ("forget_sessions",),
            said("launched", "adopted session s1 that an earlier launch started and did not record; it was not stopped",
                 "run.py record", attempt=1, session="task-1-1")])

    def test_a_task_that_is_already_started_is_not_started_again(self):
        _, log = self.found(task(status="in_progress", phase="awaiting_merge", launching=mark("round")), [started()])
        self.assertEqual(log, [
            ("forget_sessions",), ("sessions",), ("in_worktree", "/r/.claude/worktrees/task-1", "task-1"),
            ("forget_sessions",), TOGETHER, ("phase_after", "round"), ("now",),
            ("edit_args", ['session="task-1-1"', 'model="m"', "attempt=1", 'started_at="2026-01-02T03:04:05Z"', 'sessions=[{"kind": "task", "attempt": 1, "name": "task-1-1", "worktree": "task-1", "model": "m", "id": "s1"}]', 'phase="running"'], ["launching"]),
            END, ("forget_sessions",),
            said("round-started", "adopted session s1 that an earlier round started and did not record; it was not stopped", "run.py record", attempt=1, session="task-1-1")])

    def test_a_session_that_ended_and_filed_its_rows_is_recorded_without_an_id(self):
        entry = {**ENTRY, "kind": "verify"}
        t = task(status="in_progress", launching=mark("verify", entry), sessions=[{"id": "s0"}])
        result, log = self.found(t, [], results=[row(1, kind="verify")])
        self.assertIsNone(result["sid"])
        self.assertEqual(log, [
            ("forget_sessions",), ("sessions",), ("results",), ("forget_sessions",), TOGETHER, ("phase_after", "verify"),
            ("write", {"phase": "verifying", "sessions": [{"id": "s0"}, entry]}, {"unset": ("launching",)}), END,
            ("forget_sessions",),
            said("verifying", "recorded the verify that an earlier run did not: its session has ended and filed its rows",
                 "run.py record", attempt=1, session="task-1-1")])


class RerunTest(Case):
    def ignored(self, entry=None, **given):
        settled = {"event": "launch", "attempt": 2, "entry": {"name": "task-1-2-x", "model": "m", "tier": "t", "round": "rebase",
                                                              **(entry or {})}}
        ops = Script(task())
        self.assertTrue(marks.rerun_of(settled, "launch", types.SimpleNamespace(**given), ops))
        return ops.log

    def test_only_a_rerun_of_the_settled_command_is_done(self):
        for settled in (None, {"event": "round"}):
            ops = Script(task())
            self.assertFalse(marks.rerun_of(settled, "launch", types.SimpleNamespace(), ops))
            self.assertEqual(ops.log, [])

    def test_flags_that_the_start_holds_are_not_named(self):
        self.assertEqual(self.ignored(model="m", tier="t", attempt=2, keyword="x", kind="rebase", again=False, ref=None), [])

    def test_a_command_with_no_round_kind_names_no_round(self):
        self.assertEqual(self.ignored(model="m"), [])

    def test_each_unused_flag_is_named_once(self):
        log = self.ignored(model="n", tier="u", attempt=3, keyword="y", kind="other", again=True, ref="r", result=4)
        self.assertEqual(log, [said("warn", "ignored --model n, --tier u, --attempt 3, --keyword y, the other round, --again, "
                                    "--ref, --result: this run only records session task-1-2-x, which the earlier run started",
                                    attempt=2)])


# ------------------------------------------------------------------ shared by launch and round

class LaunchCauseTest(Case):
    def cause(self, rows, current=1, **meta):
        return rules.launch_cause(task(**meta), rows, current)

    def test_the_cause_of_an_attempt(self):
        judged = lambda author: row(2, "PASS", "verify", author=author, body="Verdict: verify-failed\n")  # noqa: E731
        for rows, current, meta_, want in (
                ([], 0, {}, "first"), ([], 1, {}, None), ([], 1, {"abandoned": "died"}, "retry-died"),
                ([], 1, {"abandoned": "operator"}, None), ([row(1)], 1, {}, None),
                ([row(1), judged("v")], 1, {}, "review-fix"), ([row(1), judged("ci")], 1, {}, "ci-fix"),
                ([row(1), row(2, kind="verify", body="Verdict: test-verified\n")], 1, {}, None),
                ([row(1, "BLOCKED", author="manager")], 1, {}, None),
                ([row(1, "STOPPED", body="Reason: escalated\n")], 1, {}, "escalated"),
                ([row(1, "STOPPED", body="Reason: pause\n")], 1, {}, "retry-stopped"),
                ([row(1, "ISSUES")], 1, {}, "retry-issues"), ([row(1, "BLOCKED")], 1, {}, "retry-issues"),
                ([row(1, "DIED")], 1, {}, "retry-died"), ([row(1, "ABANDONED")], 1, {}, None),
                ([row(1, "DIED", author="manager")], 1, {}, "retry-died"),
                ([row(1, "ISSUES", body="Reason: escalated\n")], 1, {}, "retry-issues")):
            with self.subTest((current, meta_, want, rows)):
                self.assertEqual(self.cause(rows, current, **meta_), want)

    def test_a_task_with_no_meta_has_no_cause_from_it(self):
        self.assertIsNone(rules.launch_cause({"id": 1}, [], 1))


class RefusalsTest(Case):
    def test_past_the_cap_only_a_pause_an_escalation_or_an_override_go_on(self):
        for reason in ("pause", "escalated"):
            rules.refuse_past_cap(1, 4, [row(1, "STOPPED", body=f"Reason: {reason}\n")], None)
        rules.refuse_past_cap(1, 3, [], None)
        rules.refuse_past_cap(1, 4, [], 4)
        for rows in ([], [row(1, "STOPPED", body="Reason: recover\n")], [row(1, "DIED", body="Reason: pause\n")]):
            with self.subTest(rows):
                self.assertEqual(self.refused(lambda: rules.refuse_past_cap(1, 4, rows, None))[0],
                                 "#1: attempt 3 has failed; run run.py abandon 1 <died|tool-error|stuck|failed|scope-wrong|"
                                 "superseded|operator> --why \"<one line>\", or pass --attempt 4 to override")

    def test_a_task_in_a_round_is_not_launched(self):
        rules.refuse_round(task())
        rules.refuse_round(task(round_from=HEAD, abandoned="operator"))
        self.assertEqual(self.refused(lambda: rules.refuse_round(task(round_from=HEAD, round="rebase", attempt=2)))[0],
                         "#1 is in a rebase round (attempt 2); run.py round 1 --cancel ends it")

    def test_a_keyword_has_letters_digits_and_hyphens(self):
        for ok in (None, "", "a-1", "A"):
            rules.refuse_bad_keyword(ok)
        for bad in ("-a", "a b", "a_b"):
            with self.subTest(bad):
                self.assertEqual(self.refused(lambda: rules.refuse_bad_keyword(bad))[0],
                                 f"keyword {bad!r} may hold letters, digits, and hyphens only")

    def test_what_launch_never_starts(self):
        for t, text in ((task(type="decision"), "#1 is a decision, not a task; a decision is answered with tg edit 1 --notes "
                                                "\"<answer>\", then tg done 1"),
                        (task(workflow="w"), "#1 is a workflow instance; it is never launched. Launch its stages: tg ls --parent 1"),
                        (task(derived="done"), "#1 is done"),
                        (task(status="dropped"), "#1 is dropped; tg reopen 1 first")):
            with self.subTest(text):
                self.assertEqual(self.refused(lambda: rules.refuse_launch_of(t))[0], text)
        rules.refuse_launch_of(task(workflow="w", stage="s"))


class ChoiceTest(Case):
    def test_the_stored_choice_and_the_text_of_the_tier(self):
        plain, named = choice(), choice(tier_from="role other", named=role("builder"))
        self.assertEqual(plain.stored, {"role": None, "tier": "implementation", "verify_kind": "code"})
        self.assertEqual(named.stored["role"], "builder")
        self.assertEqual(plain.tier_text, "tier implementation (default)")
        self.assertEqual(named.tier_text, "tier implementation (role other); role builder")
        self.assertEqual(choice(tier_from="role builder", named=role("builder")).tier_text, "tier implementation (role builder)")


class WorkerModelTest(Case):
    def test_the_flags_win_over_the_tier(self):
        ops = Script(task())
        self.assertEqual(rules.worker_model(args(model="m", effort="high"), "t", ops), ("m", "high"))
        self.assertEqual(ops.log, [])

    def test_the_tier_gives_the_model_and_an_effort_flag_still_wins(self):
        for effort, want in ((None, "low"), ("high", "high")):
            ops = Script(task(), tier_model={"model": "m", "effort": "low"})
            self.assertEqual(rules.worker_model(args(effort=effort), "t", ops), ("m", want))
            self.assertEqual(ops.log, [("tier_model", "t")])

    def test_a_tier_with_no_model_is_refused(self):
        ops = Script(task(), tier_model={"model": "", "effort": None})
        self.assertEqual(self.refused(lambda: rules.worker_model(args(), "verifier", ops))[0],
                         "tier 'verifier' has no model; use mechanical, implementation, judgement or a models.overrides key")


class DryRunTest(Case):
    def test_the_brief_is_printed_or_said(self):
        for json, last in ((False, ("show_brief", "TEXT")), (True, said("dry-run", "TEXT", attempt=2, session="s"))):
            with self.subTest(json):
                ops = Script(task())
                rules.dry_run(context(json=json), ops, 2, "s", "m", None, "TEXT")
                self.assertEqual(ops.log, [("show_dry_command", 2, "s", "m", None), last])


class ReattachBranchTest(Case):
    def test_a_locked_registration_is_refused_before_the_prune(self):
        ops = Script(task(), worktree_locked=True)
        self.assertEqual(self.refused(lambda: rules.reattach_branch(ops, "rel"))[0],
                         "rel is a stale worktree registration that is locked; run git worktree unlock rel, then git worktree "
                         "prune, then rerun")

    def test_prune_then_add(self):
        ops = Script(task(), worktree_locked=False, reattach_worktree=(True, ""))
        rules.reattach_branch(ops, "rel")
        self.assertEqual(ops.log, [("worktree_locked",), ("prune_worktrees",), ("reattach_worktree",)])

    def test_a_failed_add_is_exit_one(self):
        ops = Script(task(), worktree_locked=False, reattach_worktree=(False, "boom"))
        self.assertEqual(self.refused(lambda: rules.reattach_branch(ops, "rel")), ("git worktree add failed: boom", 1))


class StartWorkerTest(Case):
    def start(self, **given):
        t = task()
        ops = Script(t, **{"spawn_worker": ("brief", "said\nmore"), "drift_warning": "", "session_entry": ({"id": "s"}, ""),
                           **given})
        return rules.start_worker(t, ops, 1, "task-1-1", "T", "m", "low", BASE, 3, True), ops.log

    def test_the_worker_starts_and_the_entry_of_its_session_comes_back(self):
        result, log = self.start()
        self.assertEqual(result, ("brief", "said\nmore", "", {"id": "s"}, ""))
        self.assertEqual(log, [("spawn_worker", task(), 1, "task-1-1", "T", "m", "low", 3), ("drift_warning", BASE),
                               ("session_entry", 1, "task-1-1", "said\nmore", "m")])

    def test_an_unknown_session_still_keeps_the_attempt(self):
        result, _ = self.start(session_entry=(None, "no id"), plugin_field={"plugin": "1"})
        self.assertEqual(result[3], {"kind": "task", "attempt": 1, "name": "task-1-1", "worktree": "task-1", "model": "m",
                                     "plugin": "1"})

    def test_a_failed_start_is_cleaned_up_and_raises_what_that_raises(self):
        t = task()
        boom = ValueError("boom")
        ops = Script(t, spawn_worker=boom, started_or_cleaned=lindex)
        with self.assertRaises(KeyError):
            rules.start_worker(t, ops, 1, "s", "T", "m", None, BASE, 3, False)
        self.assertEqual(ops.log, [
            ("spawn_worker", {"id": 1, "type": "task", "status": "open", "derived_status": "ready", "meta": {}}, 1, "s", "T", "m", None, 3),
            ("started_or_cleaned", BASE, rule_script.Like(args=("boom",)), False)])

    def test_what_follows_the_brief_in_the_event(self):
        self.assertEqual(rules.started_text("", "", ""), "")
        self.assertEqual(rules.started_text("\nhello\nmore", "note", "drift"), "; claude said: hello; note; drift")


def lindex(*args):
    return KeyError("cleaned")


# ------------------------------------------------------------------ launch

class OpenLaunchTest(Case):
    def test_a_stop_order_refuses_with_exit_three(self):
        ops = Script(task(), orders=orders("STOP now"))
        self.assertEqual(self.refused(lambda: rules.open_launch(args(), ops)), ("standing orders say 'STOP now'; launch nothing", 3))

    def test_the_folders_are_ignored_and_the_orders_stored_before_the_task_is_read(self):
        ops = Script(task(), orders=orders(), settled=None)
        self.assertIs(rules.open_launch(args(), ops), ops.task)
        self.assertEqual(ops.log, [ORDERS, ("ignore_session_folders",), ("sync_orders",), ("read_task", {"fresh": True}),
                                   ("settled",)])

    def test_a_dry_run_ignores_nothing(self):
        ops = Script(task(), orders=orders(), settled=None)
        rules.open_launch(args(dry_run=True), ops)
        self.assertEqual(ops.log, [ORDERS, ("sync_orders",), ("read_task", {"fresh": True}), ("settled",)])

    def test_a_bad_keyword_is_refused_before_the_task_is_read(self):
        ops = Script(task(), orders=orders())
        self.refused(lambda: rules.open_launch(args(keyword="a b"), ops))
        self.assertEqual(ops.log, [ORDERS, ("ignore_session_folders",), ("sync_orders",)])

    def test_a_launch_that_was_just_recorded_is_done(self):
        settled = {"event": "launch", "attempt": 1, "entry": {"name": "task-1-1"}}
        self.assertIsNone(rules.open_launch(args(), Script(task(), orders=orders(), settled=settled)))


class GateLaunchTest(Case):
    def gate(self, t, a=None, **given):
        ops = Script(t, **{"choose": CHOICE, "blockers": [], **given})
        return rules.gate_launch(t, t["meta"], a or args(), context(), ops), ops.log

    def test_a_first_launch(self):
        found, log = self.gate(task())
        self.assertEqual(found, rules.Gate(CHOICE, 0, "running", None, None))
        self.assertEqual(log, [("refuse_closed",), ("restore_lost_sessions",), ("check_verify_mode",), ("choose", None),
                               ("blockers",), ("phase_after", "launch")])

    def test_the_tier_flag_reaches_the_choice_and_the_attempt_is_read(self):
        found, log = self.gate(task(attempt=2), args(tier="judgement"))
        self.assertEqual(found.current, 2)
        self.assertEqual(log, [
            ("refuse_closed",), ("restore_lost_sessions",), ("check_verify_mode",), ("choose", "judgement"), ("blockers",),
            ("phase_after", "launch")])

    def test_blockers_refuse(self):
        t = task()
        ops = Script(t, choose=choice(), blockers=["#2", "#3 (decision)"])
        self.assertEqual(self.refused(lambda: rules.gate_launch(t, t["meta"], args(), context(), ops))[0],
                         "#1 waits for #2 #3 (decision); finish or decide them first")

    def test_an_abandoned_task_needs_the_attempt_named(self):
        t = task(attempt=1, abandoned="died")
        ops = Script(t, choose=choice(), blockers=[])
        self.assertEqual(self.refused(lambda: rules.gate_launch(t, t["meta"], args(), context(), ops))[0],
                         "#1 is abandoned (died); pass --attempt 2 to try again")
        self.assertEqual(self.gate(task(attempt=1, abandoned="died"), args(attempt=2))[0].current, 1)

    def test_a_base_is_resolved_last(self):
        found, log = self.gate(task(), args(base="main"), commit_of=BASE, ref_exists=True)
        self.assertEqual((found.given, found.given_target), (BASE, "main"))
        self.assertEqual(log, [
            ("refuse_closed",), ("restore_lost_sessions",), ("check_verify_mode",), ("choose", None), ("blockers",),
            ("phase_after", "launch"), ("commit_of", "main"), ("ref_exists", "refs/heads/main")])


class ResolveBaseTest(Case):
    def resolve(self, ref, exists):
        ops = Script(task(), commit_of=BASE, ref_exists=lambda full: full == exists)
        found = rules.resolve_base(ref, context(), ops)
        return found, ops.log

    def test_an_unknown_ref_is_refused(self):
        ops = Script(task(), commit_of=None)
        self.assertEqual(self.refused(lambda: rules.resolve_base("x", context(), ops))[0],
                         "--base x is not a commit or branch in this repository; fetch it first")

    def test_a_branch_names_its_target(self):
        def tried(ref, count):
            refs = [f"refs/heads/{ref}", f"refs/remotes/{ref}", f"refs/remotes/origin/{ref}"]
            return [("commit_of", ref), *(("ref_exists", full) for full in refs[:count])]

        self.assertEqual(self.resolve("origin/x", "refs/heads/origin/x"), ((BASE, "origin/x"), tried("origin/x", 1)))
        self.assertEqual(self.resolve("origin/x", "refs/remotes/origin/x"), ((BASE, "x"), tried("origin/x", 2)))
        self.assertEqual(self.resolve("x", "refs/remotes/origin/x"), ((BASE, "x"), tried("x", 3)))
        self.assertEqual(self.resolve("origin/x", None), ((BASE, None), tried("origin/x", 3)))


class CheckWorkerBaseTest(Case):
    def check(self, t, gate, **given):
        ops = Script(t, **{"premise": {}, **given})
        return rules.check_worker_base(t, t["meta"], args(), gate, ops), ops.log

    def test_a_first_attempt_looks_at_no_worktree_and_checks_the_given_base(self):
        found, log = self.check(task(), rules.Gate(choice(), 0, "running", BASE, None))
        self.assertEqual(found, (False, "", {}))
        self.assertEqual(log, [("check_dependencies_merged", BASE), ("check_ready",), ("premise", args())])

    def test_a_retry_checks_the_head_of_its_worktree(self):
        found, log = self.check(task(), rules.Gate(choice(), 1, "running", BASE, None), worktree_there=True,
                                worktree_is_folder=True, worktree_head=HEAD)
        self.assertEqual(found[:2], (True, HEAD))
        self.assertEqual(log, [
            ("worktree_there",), ("worktree_is_folder",), ("worktree_head",), ("check_dependencies_merged", HEAD),
            ("check_ready",),
            ("premise", rule_script.Like(id=1, dry_run=False, keyword=None, base=None, tier=None, attempt=None, model=None, effort=None, cause=None, kind="rebase"))])

    def test_a_path_that_is_no_folder_has_no_head(self):
        ops = Script(task(), worktree_there=True, worktree_is_folder=False)
        self.assertEqual(rules.worktree_at(ops, True), (True, ""))
        ops = Script(task(), worktree_there=False)
        self.assertEqual(rules.worktree_at(ops, True), (False, ""))

    def test_a_premise_joins_the_meta(self):
        t = task(base=BASE)
        self.check(t, rules.Gate(choice(), 0, "running", None, None), premise={"premise": "p"})
        self.assertEqual(t["meta"], {"base": BASE, "premise": "p"})


class RecordUnrecordedStartTest(Case):
    def record(self, t, sessions, dry=False, **given):
        ops = Script(t, sessions=sessions, **given)
        return rules.record_unrecorded_start(t, args(dry_run=dry), "running", ops), ops.log

    def test_no_live_worker_of_an_open_task_is_left_alone(self):
        for t, sessions in ((task(), [Sess(live=False), Sess(kind="verify"), Sess(task_id=2)]), (task("in_progress"), [Sess()])):
            with self.subTest((t["status"], sessions)):
                self.assertEqual(self.record(t, sessions), (False, [("sessions",)]))

    def test_a_live_session_of_an_open_task_is_recorded(self):
        found, log = self.record(task(), [Sess()], plugin_field={"plugin": "1"}, now=AT)
        entry = {"id": "s1", "kind": "task", "attempt": 1, "name": "task-1-1", "worktree": "task-1", "plugin": "1"}
        self.assertTrue(found)
        self.assertEqual(log, [("sessions",), ("plugin_field",), TOGETHER, ("start_task",), ("now",),
                               ("edit_meta", {"session": "task-1-1", "attempt": 1, "started_at": AT, "sessions": [entry],
                                              "phase": "running"}), END,
                               said("repaired", "live session s1 found for an open task; recorded the start", "run.py record",
                                    attempt=1, session="s1")])

    def test_a_session_already_listed_is_not_added_and_the_names_fall_back(self):
        found, log = self.record(task(sessions=[{"id": "s1"}]), [Sess(name="", attempt=None)], now=AT)
        self.assertEqual(log, [
            ("sessions",), TOGETHER, ("start_task",), ("now",),
            ("edit_meta", {"session": "task-1", "attempt": 1, "started_at": AT, "sessions": [{"id": "s1"}], "phase": "running"}),
            END,
            said("repaired", "live session s1 found for an open task; recorded the start", "run.py record", attempt=1, session="s1")])

    def test_a_new_entry_takes_the_folder_name_when_the_session_has_none(self):
        _, log = self.record(task(), [Sess(name="", attempt=3)], plugin_field={}, now=AT)
        self.assertEqual(log, [
            ("sessions",), ("plugin_field",), TOGETHER, ("start_task",), ("now",),
            ("edit_meta", {"session": "task-1", "attempt": 3, "started_at": AT, "sessions": [{"id": "s1", "kind": "task", "attempt": 1, "name": "task-1", "worktree": "task-1"}], "phase": "running"}),
            END,
            said("repaired", "live session s1 found for an open task; recorded the start", "run.py record", attempt=3, session="s1")])

    def test_a_dry_run_only_says_so(self):
        found, log = self.record(task(), [Sess()], dry=True)
        self.assertEqual(log, [
            ("sessions",),
            said("repaired", "live session s1 found for an open task; recorded the start", "run.py record", attempt=1, session="s1")])
        self.assertTrue(found)


class StopIdleSessionsTest(Case):
    ROWS = [row(1)]

    def stop(self, found, current=1, dry=False, **given):
        ops = Script(task(), results=self.ROWS, sessions=found, **given)
        return rules.stop_idle_sessions(ops.task, args(dry_run=dry), current, ops), ops.log

    def test_no_live_session_gives_the_rows(self):
        self.assertEqual(self.stop([Sess(live=False), Sess(task_id=2)]), (self.ROWS, [("sessions",), ("results",)]))

    def test_a_live_session_with_work_to_do_is_refused(self):
        ops = Script(task(), results=self.ROWS, sessions=[Sess()], done_working=False)
        self.assertEqual(self.refused(lambda: rules.stop_idle_sessions(ops.task, args(), 1, ops))[0],
                         "#1 has a live session s1 (task-1-1); run run.py record, or run.py stop 1")

    def test_a_first_attempt_stops_nothing(self):
        ops = Script(task(), results=[], sessions=[Sess()])
        self.refused(lambda: rules.stop_idle_sessions(ops.task, args(), 0, ops))
        self.assertEqual(ops.log, [("sessions",), ("results",)])

    def test_every_session_must_be_done(self):
        ops = Script(task(), results=[], sessions=[Sess(), Sess("s2")], done_working=answers(True, False))
        self.refused(lambda: rules.stop_idle_sessions(ops.task, args(), 1, ops))
        self.assertEqual(ops.log, [
            ("sessions",), ("results",), ("done_working", 1, [], rule_script.Like(sid="s1")),
            ("done_working", 1, [], rule_script.Like(sid="s2"))])

    def test_done_sessions_are_stopped_and_recorded(self):
        waiting, idle = Sess(waiting="a prompt"), Sess("s2")
        others = [Sess(task_id=2), Sess("s3", live=False)]
        _, log = self.stop(answers([waiting, idle], others), done_working=True)
        self.assertEqual(log, [
            ("sessions",), ("results",), ("done_working", 1, self.ROWS, waiting), ("done_working", 1, self.ROWS, idle),
            ("stop_session", "s1"), ("record_row", waiting, 1),
            said("stopped-idle", "session s1 (task-1-1) was waiting on a prompt with its work filed; stopped it", attempt=1,
                 session="s1"),
            ("stop_session", "s2"), ("record_row", idle, 1),
            said("stopped-idle", "session s2 (task-1-1) was idle with its work filed; stopped it", attempt=1, session="s2"),
            ("forget_sessions",), ("sessions",)])

    def test_a_session_that_stays_live_after_the_stop_is_refused(self):
        ops = Script(task(), results=[], sessions=answers([Sess()], [Sess()]), done_working=True)
        self.assertIn("has a live session", self.refused(lambda: rules.stop_idle_sessions(ops.task, args(), 1, ops))[0])

    def test_a_dry_run_stops_nothing(self):
        _, log = self.stop([Sess()], dry=True, done_working=True)
        self.assertEqual(log, [
            ("sessions",), ("results",),
            ("done_working", 1, [{"id": 1, "kind": "task", "attempt": 1, "status": "PASS", "author": "task-1-1", "body": ""}], rule_script.Like(sid="s1")),
            said("stopped-idle", "session s1 (task-1-1) was idle with its work filed; stopped it (dry run: not stopped)", attempt=1, session="s1"),
            ("forget_sessions",)])


class RefuseOpenAskTest(Case):
    def test_no_open_ask_goes_on(self):
        ops = Script(task(), open_ask=None)
        rules.refuse_open_ask(ops.task, [], 1, ops)
        self.assertEqual(ops.log, [("open_ask", [], 1)])

    def test_an_ask_says_how_to_answer_it(self):
        for answer, text in (
                (None, "run run.py answer 1 --ask 5 (--file F, --default or --decision <id>)"),
                ({"id": 6}, "its answer #6 has no ack yet; run run.py record (it delivers again), or run.py answer 1 --ask 5 "
                            "--supersede ...")):
            with self.subTest(answer):
                ops = Script(task(), open_ask=({"id": 5}, answer))
                self.assertEqual(self.refused(lambda: rules.refuse_open_ask(ops.task, [], 1, ops))[0],
                                 f"#1 attempt 1 has an open ask #5: {text}. If the worker is gone, the resume fails and files "
                                 "DIED, and the launch is free again")


class FinishPauseTest(Case):
    STOPPED = [row(1, "STOPPED", body="no head")]
    DONE = [row(1, "STOPPED", body="no head"), row(2, "STOPPED", body=f"Head: {HEAD}")]

    def finish(self, rows, dry=False, there=True, **given):
        ops = Script(task(), **given)
        return rules.finish_pause(ops.task, args(dry_run=dry), 1, rows, there, "old", ops), ops.log

    def test_nothing_to_finish(self):
        for rows in ([], [row(1)], self.DONE, [row(1, "STOPPED", body="Head: None")]):
            with self.subTest(rows):
                found, log = self.finish(rows)
                self.assertEqual((found, log), ((rows, rows, "old"), []))

    def test_a_dry_run_warns(self):
        found, log = self.finish(self.STOPPED, dry=True)
        self.assertEqual(found, (self.STOPPED, self.STOPPED, "old"))
        self.assertEqual(log, [said("warn", "attempt 1 is stopped and has no Head yet; launch commits its WIP and files the "
                                    "Head first (dry run: not done)", attempt=1)])

    def test_the_wip_is_committed_and_the_head_read_again(self):
        found, log = self.finish(self.STOPPED, results=self.DONE, worktree_is_folder=True, worktree_head=NEW)
        self.assertEqual(found, (self.DONE, self.DONE, NEW))
        self.assertEqual(log, [("commit_stopped", 1, self.STOPPED), ("results",), ("worktree_is_folder",), ("worktree_head",)])

    def test_a_task_without_a_worktree_has_no_head_after(self):
        self.assertEqual(self.finish(self.STOPPED, there=False, results=self.DONE)[0][2], "")

    def test_a_wip_that_could_not_be_committed_is_refused(self):
        for rows in (self.STOPPED, []):
            with self.subTest(rows):
                ops = Script(task(), results=rows, worktree_is_folder=False)
                self.assertEqual(self.refused(lambda: rules.finish_pause(ops.task, args(), 1, self.STOPPED, True, "", ops))[0],
                                 "#1 attempt 1 is stopped and its WIP could not be committed; see the stopped line above, fix "
                                 "it, then rerun")


class LastHeadTest(Case):
    def test_the_newest_worker_or_stopped_head_that_is_a_commit(self):
        rows = [row(1, body=f"Head: {BASE}"), row(2, "STOPPED", body=f"Head: {OTHER}", attempt=2),
                row(3, "DIED", body=f"Head: {NEW}"), row(4, kind="verify", body=f"Head: {NEW}"), row(5, body="no head"),
                row(6, body=f"Head: {HEAD}", attempt=2)]
        ops = Script(task(), commit_of=lambda sha: None if sha == HEAD else sha)
        self.assertEqual(rules.last_head(rows, ops), (OTHER, 2))
        self.assertEqual(ops.log, [("commit_of", HEAD), ("commit_of", OTHER)])
        self.assertEqual(rules.last_head(rows, Script(task(), commit_of=lambda sha: sha), 1), (BASE, 1))
        self.assertIsNone(rules.last_head([], Script(task())))
        stray = [row(1, body=f"Head: {BASE}"), row(2, "STOPPED", "verify", body=f"Head: {NEW}"),
                 row(3, body=None)]
        self.assertEqual(rules.last_head(stray, Script(task(), commit_of=lambda sha: sha)), (BASE, 1))


class ChooseModeTest(Case):
    def mode(self, current=1, there=True, wt_head=HEAD, given=None, rows=(), ctx=None, a=None, **given_):
        ops = Script(task(), commit_of=given_.pop("commit_of", lambda ref: ref), **given_)
        return rules.choose_mode(ops.task, a or args(base="main"), ctx or context(), list(rows), current, there, wt_head, given,
                                 ops), ops.log

    def refusal(self, **kw):
        ops = Script(task(), **{k: v for k, v in kw.items() if k in OPS})
        found = {"current": 1, "there": True, "wt_head": HEAD, "given": None, "rows": [], "ctx": context(), **kw}
        return self.refused(lambda: rules.choose_mode(ops.task, args(base="main"), found["ctx"], found["rows"], found["current"],
                                                      found["there"], found["wt_head"], found["given"], ops))[0]

    def test_a_first_attempt_takes_the_given_base_or_the_target(self):
        self.assertEqual(self.mode(current=0, given=BASE), (("first", BASE, []), [("commit_of", BASE)]))
        found, log = self.mode(current=0, target_commit=NEW, commit_of=None)
        self.assertEqual(found, ("first", NEW, []))
        self.assertEqual(log, [("target_commit",), ("commit_of", NEW)])

    def test_the_base_is_made_a_full_sha(self):
        self.assertEqual(self.mode(current=0, given="c0ffee", commit_of=BASE)[0][1], BASE)

    def test_a_worktree_that_stays_is_continued(self):
        found, log = self.mode(worktree_registered=True, worktree_branch="worktree-task-1")
        self.assertEqual(found, ("continue", HEAD, []))
        self.assertEqual(log, [("worktree_registered",), ("worktree_branch",), ("commit_of", HEAD)])

    def test_a_head_that_is_not_the_reported_one_is_noted(self):
        found, _ = self.mode(rows=[row(1, body=f"Head: {BASE}")], worktree_registered=True, worktree_branch="worktree-task-1")
        self.assertEqual(found[2], ["worktree HEAD aaaaaaa is not the last report's Head ccccccc"])
        found, _ = self.mode(rows=[row(1, body=f"Head: {HEAD}")], worktree_registered=True, worktree_branch="worktree-task-1")
        self.assertEqual(found[2], [])

    def test_what_a_worktree_that_stays_refuses(self):
        stays = {"worktree_registered": True, "worktree_branch": "worktree-task-1"}
        self.assertEqual(self.refusal(worktree_registered=False),
                         "folder .claude/worktrees/task-1 is a plain folder, not a git worktree; move or delete it yourself")
        self.assertEqual(self.refusal(worktree_registered=True, worktree_branch="x", off_branch_refusal="off"), "off")
        self.assertEqual(self.refusal(wt_head="", **stays),
                         "cannot read HEAD of .claude/worktrees/task-1; check it with git -C .claude/worktrees/task-1 status")
        self.assertEqual(self.refusal(given=BASE, **stays),
                         "#1 continues in .claude/worktrees/task-1 at aaaaaaa; --base applies to a first attempt. To restart from "
                         "main: git worktree remove -f -f .claude/worktrees/task-1 && git branch -D worktree-task-1, then rerun "
                         "with --base.")

    def test_a_branch_with_no_folder_is_reattached(self):
        found, log = self.mode(there=False, commit_of=lambda ref: HEAD)
        self.assertEqual(found, ("reattach", HEAD, []))
        self.assertEqual(log, [("commit_of", "refs/heads/worktree-task-1"), ("commit_of", HEAD)])

    def test_a_base_on_a_branch_is_refused_and_says_what_it_holds(self):
        for count, holds in (("2", " and holds 2 commits beyond ccccccc"), ("1", " and holds 1 commit beyond ccccccc"),
                             ("0", ""), ("", "")):
            with self.subTest(count):
                self.assertEqual(self.refusal(there=False, given=BASE, commit_of=HEAD, count_commits=count),
                                 f"#1 continues on branch worktree-task-1 at aaaaaaa{holds}; --base applies to a first attempt. "
                                 "To restart from main (the commits on worktree-task-1 are lost unless you keep them): git branch "
                                 "-D worktree-task-1, then rerun with --base.")

    def test_no_branch_takes_the_given_base_or_the_last_head(self):
        no_branch = lambda ref: None if ref.startswith("refs/") else ref  # noqa: E731
        self.assertEqual(self.mode(there=False, given=BASE, commit_of=no_branch)[0], ("base", BASE, []))
        found, _ = self.mode(there=False, rows=[row(1, body=f"Head: {OTHER}", attempt=2)], commit_of=no_branch)
        self.assertEqual(found, ("head", OTHER, ["created at Head bbbbbbb of attempt 2"]))
        found, _ = self.mode(there=False, rows=[row(1, body=f"Head: {OTHER}", attempt=None)], commit_of=no_branch)
        self.assertEqual(found[2], ["created at Head bbbbbbb of attempt 1"])

    def test_nothing_left_of_the_attempt_is_refused(self):
        base = "#1 attempt 1 left no worktree, branch or Head in this repository; pass --base <sha|branch>"
        self.assertEqual(self.refusal(there=False, commit_of=None), base)
        self.assertEqual(self.refusal(there=False, commit_of=None, ctx=context(pr_mode=True), request_branch="task-1"),
                         base + " (in pr mode, --base replaces the pushed branch task-1)")


ATTEMPT = rules.Attempt(2, "task-1-2", choice(), 3)
NAMED = ("task-1-2", NEW, True, 3, None, "implementation")
AGAIN = "run.py launch 1 --attempt 2"


class ContinueWorktreeTest(Case):
    def go(self, ctx=None, latest=(), **given):
        notes = ["n"]
        ops = Script(task(), **given)
        found = rules.continue_worktree(ops.task, ctx or context(), 1, list(latest), ATTEMPT, BASE, "T", notes, ops)
        return found, notes, ops.log

    def test_a_clean_worktree_keeps_the_base_and_the_brief(self):
        self.assertEqual(self.go(worktree_changes=[]), ((BASE, "T"), ["n"], [("worktree_changes",)]))

    def test_a_dirty_one_is_committed_and_the_brief_rendered_again(self):
        found, notes, log = self.go(latest=[row(1, "ISSUES")], worktree_changes=[" M a", "?? b"], commit_all=NEW, brief="T2")
        self.assertEqual(found, (NEW, "T2"))
        self.assertEqual(log, [("worktree_changes",), ("commit_all", "WIP task 1 attempt 1: ISSUES"),
                               ("brief", 2, "task-1-2", NEW, True, 3, None, "implementation")])
        self.assertEqual(notes, ["committed 2 uncommitted files of attempt 1 as ddddddd (a, b); this includes every untracked file "
                                 "that is not ignored, and in pr mode it is pushed with the branch", "n"])

    def test_a_long_list_of_files_is_cut(self):
        _, notes, log = self.go(worktree_changes=[f"?? f{i}" for i in range(6)], commit_all=NEW, brief="T2")
        self.assertIn("(f0, f1, f2, f3, f4, and 1 more)", notes[0])
        self.assertEqual(log, [
            ("worktree_changes",), ("commit_all", "WIP task 1 attempt 1: uncommitted"),
            ("brief", 2, "task-1-2", NEW, True, 3, None, "implementation")])

    def test_in_pr_mode_a_restack_that_moves_the_branch_renders_again(self):
        found, notes, log = self.go(context(pr_mode=True), worktree_changes=[], restack=NEW, brief="T2")
        self.assertEqual(found, (NEW, "T2"))
        self.assertEqual(log, [("worktree_changes",), ("restack", "worktree-task-1", BASE, AGAIN),
                               ("brief", 2, "task-1-2", NEW, True, 3, None, "implementation")])
        self.assertEqual(notes, ["n", "rebased worktree-task-1 onto the target: ccccccc -> ddddddd"])

    def test_a_restack_that_moves_nothing_is_quiet(self):
        found, notes, _ = self.go(context(pr_mode=True), worktree_changes=[], restack=BASE)
        self.assertEqual((found, notes), ((BASE, "T"), ["n"]))


class ReattachForLaunchTest(Case):
    def go(self, ctx, **given):
        notes = []
        ops = Script(task(), worktree_locked=False, reattach_worktree=(True, ""), **given)
        found = rules.reattach_for_launch(ops.task, ctx, ATTEMPT, BASE, "T", notes, ops)
        self.assertEqual(ops.log[:3], [("worktree_locked",), ("prune_worktrees",), ("reattach_worktree",)])
        return found, notes, ops.log[3:]

    def test_local_mode_reattaches(self):
        self.assertEqual(self.go(context()), ((BASE, "T"), ["reattached worktree-task-1 at ccccccc"], []))

    def test_pr_mode_restacks_and_renders_again(self):
        found, notes, log = self.go(context(pr_mode=True), restack=NEW, brief="T2")
        self.assertEqual((found, log), ((NEW, "T2"), [("restack", "worktree-task-1", BASE, AGAIN),
                                                      ("brief", 2, "task-1-2", NEW, True, 3, None, "implementation")]))
        self.assertEqual(notes[1], "rebased worktree-task-1 onto the target: ccccccc -> ddddddd")
        self.assertEqual(self.go(context(pr_mode=True), restack=BASE)[0], (BASE, "T"))

    def test_a_refused_restack_removes_the_worktree(self):
        ops = Script(task(), worktree_locked=False, reattach_worktree=(True, ""), restack=lifecycle.Refused("no"))
        self.refused(lambda: rules.reattach_for_launch(ops.task, context(pr_mode=True), ATTEMPT, BASE, "T", [], ops))
        self.assertEqual(ops.log, [
            ("worktree_locked",), ("prune_worktrees",), ("reattach_worktree",), ("restack", "worktree-task-1", BASE, AGAIN),
            ("remove_worktree_by_force",)])


class CreateForLaunchTest(Case):
    PLANNED = {**ENTRY, "attempt": 2}

    def test_the_mark_goes_out_before_the_worktree(self):
        ops = Script(task(), now=AT, results=[])
        rules.create_for_launch(ops, self.PLANNED, ["k"], BASE)
        self.assertEqual(ops.log, [
            ("now",), ("results",),
            ("write", {"launching": {"attempt": 2, "at": AT, "event": "launch", "entry": {"kind": "task", "attempt": 2, "name": "task-1-1", "worktree": "task-1", "model": "m"}, "keep": ["k"], "unset": ["verdict", "verdict_ref", "abandoned", "abandoned_why", "revision", "cost", "merge_requested", "round", "round_from", "round_verdict", "round_onto"], "seen": [], "base": BASE}}),
            ("flush",), ("create_worktree", BASE)])

    def test_a_refused_worktree_takes_the_mark_off(self):
        ops = Script(task(), now=AT, results=[], create_worktree=lifecycle.Refused("there"))
        self.refused(lambda: rules.create_for_launch(ops, self.PLANNED, [], BASE))
        self.assertEqual(ops.log, [
            ("now",), ("results",),
            ("write", {"launching": {"attempt": 2, "at": AT, "event": "launch", "entry": {"kind": "task", "attempt": 2, "name": "task-1-1", "worktree": "task-1", "model": "m"}, "keep": [], "unset": ["verdict", "verdict_ref", "abandoned", "abandoned_why", "revision", "cost", "merge_requested", "round", "round_from", "round_verdict", "round_onto"], "seen": [], "base": BASE}}),
            ("flush",), ("create_worktree", BASE), ("clear_mark",), ("flush",)])


class PrepareWorktreeTest(Case):
    def test_a_first_attempt_is_created_under_a_mark(self):
        for mode in ("first", "base", "head"):
            ops = Script(task(), now=AT, results=[])
            self.assertEqual(rules.prepare_worktree(ops.task, context(), ATTEMPT, mode, BASE, "T", 0, [], ENTRY, [], [], ops),
                             (BASE, "T"))
            self.assertEqual(ops.log, [
                ("now",), ("results",),
                ("write", {"launching": {"attempt": 1, "at": AT, "event": "launch", "entry": ENTRY, "keep": [], "unset": ["verdict", "verdict_ref", "abandoned", "abandoned_why", "revision", "cost", "merge_requested", "round", "round_from", "round_verdict", "round_onto"], "seen": [], "base": BASE}}),
                ("flush",), ("create_worktree", BASE)])

    def test_the_other_modes_keep_their_branch(self):
        ops = Script(task(), worktree_changes=[])
        rules.prepare_worktree(ops.task, context(), ATTEMPT, "continue", BASE, "T", 1, [], ENTRY, [], [], ops)
        self.assertEqual(ops.log, [("worktree_changes",)])
        ops = Script(task(), worktree_locked=False, reattach_worktree=(True, ""))
        rules.prepare_worktree(ops.task, context(), ATTEMPT, "reattach", BASE, "T", 1, [], ENTRY, [], [], ops)
        self.assertEqual(ops.log, [("worktree_locked",), ("prune_worktrees",), ("reattach_worktree",)])


class LaunchKeepTest(Case):
    def keep(self, meta_=None, premise=None, target=None, created=True, merge_base="main"):
        return rules.launch_keep(context(merge_base=merge_base), meta_ or {}, premise or {}, target, BASE, created)

    def test_what_the_start_keeps(self):
        self.assertEqual(self.keep(), meta(base=BASE))
        self.assertEqual(self.keep(created=False), [])
        self.assertEqual(self.keep({"base": OTHER}), [])
        self.assertEqual(self.keep(premise={"premise": "p"}, target="dev", created=False), meta(target="dev", premise="p"))
        self.assertEqual(self.keep(target="main", created=False), [])


class DraftTest(Case):
    def draft(self, mode, a=None, **given):
        gate = rules.Gate(CHOICE, 1, "running", None, None)
        ops = Script(task(), asks_cap=3, brief="T", tier_model={"model": "m", "effort": "low"}, **given)
        return rules.draft_attempt(a or args(keyword="x"), gate, 2, mode, BASE, ops), ops.log

    def test_the_brief_of_a_retry_says_so_and_the_cap_is_checked_before_the_model(self):
        for mode, retry in (("first", False), ("base", False), ("continue", True), ("reattach", True), ("head", True)):
            with self.subTest(mode):
                (attempt, text, model, effort), log = self.draft(mode)
                self.assertEqual(attempt, rules.Attempt(2, "task-1-2-x", CHOICE, 3))
                self.assertEqual((text, model, effort), ("T", "m", "low"))
                self.assertEqual(log, [("warn_long_role", None, 2), ("asks_cap", "implementation"),
                                       ("brief", 2, "task-1-2-x", BASE, retry, 3, None, "implementation"),
                                       ("check_cap", False), ("tier_model", "implementation")])


class PlanEntryTest(Case):
    def plan(self, a, rows=(), current=1):
        notes = []
        ops = Script(task(), plugin_field={"plugin": "1"})
        return rules.plan_entry(ops.task, a, ATTEMPT, list(rows), current, "m", notes, ops), notes

    def test_the_entry_of_the_attempt_with_its_cause(self):
        (planned, cause), notes = self.plan(args(cause="rebase"))
        self.assertEqual((cause, notes), ("rebase", []))
        self.assertEqual(planned, {"kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": "m",
                                   "plugin": "1", "role": None, "tier": "implementation", "verify_kind": "code",
                                   "cause": "rebase"})

    def test_the_state_of_the_last_attempt_names_it_or_a_note_asks(self):
        self.assertEqual(self.plan(args(), [row(1, "DIED")])[0][1], "retry-died")
        (planned, cause), notes = self.plan(args())
        self.assertNotIn("cause", planned)
        self.assertEqual(notes, ["no cause recorded for this attempt (the state of the attempt before it does not say); run.py "
                                 "launch --cause sets one"])


class StartAttemptTest(Case):
    def go(self, t, mode, current, cause="rebase"):
        marked = {"results": []} if mode in ("continue", "reattach") else {}
        ops = Script(t, now=AT, **marked, spawn_worker=("b", ""), drift_warning="", session_entry=({"id": "s"}, ""),
                     )
        found = rules.start_attempt(t, ATTEMPT, mode, BASE, "T", "m", None, current, ENTRY, cause, ["k"], ops)
        return found, ops.log

    def test_a_created_worktree_has_no_second_mark(self):
        for mode in ("first", "base", "head"):
            found, log = self.go(task(), mode, 0)
            self.assertEqual(found, ("b", "", "", ""))
            self.assertEqual(log, [
                ("spawn_worker", {"id": 1, "type": "task", "status": "open", "derived_status": "ready", "meta": {}}, 2, "task-1-2", "T", "m", None, 3),
                ("drift_warning", BASE), ("session_entry", 2, "task-1-2", "", "m"), TOGETHER, ("start_task",),
                ("phase_after", "launch"), ("now",),
                ("edit_args", ['session="task-1-2"', 'model="m"', "attempt=2", 'started_at="2026-01-02T03:04:05Z"', 'sessions=[{"id": "s", "role": null, "tier": "implementation", "verify_kind": "code", "cause": "rebase"}]', 'phase="running"', "k"], KEEP_UNSET),
                END])

    def test_a_kept_one_ends_the_earlier_attempt_and_marks_the_start(self):
        for mode in ("continue", "reattach"):
            found, log = self.go(task("in_progress"), mode, 1, cause=None)
            self.assertEqual(log, [
                ("carry_thread", 1), ("stop_kept", 1, "attempt 2 starts"), ("drop_verifier_folders",), ("now",), ("results",),
                ("write", {"launching": {"attempt": 1, "at": AT, "event": "launch", "entry": ENTRY, "keep": ["k"], "unset": ["verdict", "verdict_ref", "abandoned", "abandoned_why", "revision", "cost", "merge_requested", "round", "round_from", "round_verdict", "round_onto"], "seen": []}}),
                ("flush",),
                ("spawn_worker", {"id": 1, "type": "task", "status": "in_progress", "derived_status": "ready", "meta": {"launching": {"attempt": 1, "at": AT, "event": "launch", "entry": ENTRY, "keep": ["k"], "unset": ["verdict", "verdict_ref", "abandoned", "abandoned_why", "revision", "cost", "merge_requested", "round", "round_from", "round_verdict", "round_onto"], "seen": []}}}, 2, "task-1-2", "T", "m", None, 3),
                ("drift_warning", BASE), ("session_entry", 2, "task-1-2", "", "m"), TOGETHER, ("phase_after", "launch"),
                ("now",),
                ("edit_args", ['session="task-1-2"', 'model="m"', "attempt=2", 'started_at="2026-01-02T03:04:05Z"', 'sessions=[{"id": "s", "role": null, "tier": "implementation", "verify_kind": "code"}]', 'phase="running"', "k"], KEEP_UNSET),
                END])

    def test_the_cause_and_the_choice_join_the_entry(self):
        _, log = self.go(task(), "first", 0)
        self.assertEqual(log, [
            ("spawn_worker", {"id": 1, "type": "task", "status": "open", "derived_status": "ready", "meta": {}}, 2, "task-1-2", "T", "m", None, 3),
            ("drift_warning", BASE), ("session_entry", 2, "task-1-2", "", "m"), TOGETHER, ("start_task",),
            ("phase_after", "launch"), ("now",),
            ("edit_args", ['session="task-1-2"', 'model="m"', "attempt=2", 'started_at="2026-01-02T03:04:05Z"', 'sessions=[{"id": "s", "role": null, "tier": "implementation", "verify_kind": "code", "cause": "rebase"}]', 'phase="running"', "k"], KEEP_UNSET),
            END])


class LaunchTest(Case):
    """The order in which `launch` calls its parts."""

    def launched(self, t):
        ops = Script(t, orders=orders(), settled=None, choose=choice(), blockers=[], premise={"premise": "p"},
                     sessions=[], results=[], target_commit=BASE, commit_of=BASE, asks_cap=3, brief="T",
                     tier_model={"model": "m", "effort": "low"}, plugin_field={}, now=AT, spawn_worker=("path", "hello"),
                     drift_warning="", session_entry=({"id": "s"}, ""))
        rules.launch(args(), context(), ops)
        return ops

    def test_the_premise_of_the_start_joins_the_meta_of_the_task(self):
        t = task(scope="s")
        self.launched(t)
        self.assertEqual((t["meta"]["premise"], t["meta"]["scope"]), ("p", "s"))

    def test_a_task_with_no_meta_is_launched(self):
        t = {k: v for k, v in task().items() if k != "meta"}
        self.assertEqual(self.launched(t).log[-1][:2], ("say", "launched"))

    def test_a_first_launch_in_local_mode(self):
        t = task()
        ops = Script(t, orders=orders(), settled=None, choose=choice(), blockers=[], premise={},
                     sessions=[], results=[], target_commit=BASE, commit_of=BASE, asks_cap=3, brief="T",
                     tier_model={"model": "m", "effort": "low"}, plugin_field={}, now=AT, spawn_worker=("path", "hello"),
                     drift_warning="", session_entry=({"id": "s"}, ""))
        rules.launch(args(), context(), ops)
        planned = {"kind": "task", "attempt": 1, "name": "task-1-1", "worktree": "task-1", "model": "m", **choice().stored,
                   "cause": "first"}
        keep = meta(base=BASE)
        mark_ = {"attempt": 1, "at": AT, "event": "launch", "entry": planned, "keep": keep, "unset": list(rules.LAUNCH_UNSET),
                 "seen": [], "base": BASE}
        entry = {"id": "s", **choice().stored, "cause": "first"}
        self.assertEqual(ops.log, [
            ORDERS, ("ignore_session_folders",), ("sync_orders",), ("read_task", {"fresh": True}), ("settled",),
            ("refuse_closed",), ("restore_lost_sessions",), ("check_verify_mode",), ("choose", None), ("blockers",),
            ("phase_after", "launch"), ("check_dependencies_merged", None), ("check_ready",), ("premise", args()), ("sessions",),
            ("sessions",), ("results",), ("target_commit",), ("commit_of", BASE), ("warn_long_role", None, 1),
            ("asks_cap", "implementation"), ("brief", 1, "task-1-1", BASE, False, 3, None, "implementation"),
            ("check_cap", False), ("tier_model", "implementation"), ("plugin_field",),
            ("now",), ("results",), ("write", {"launching": mark_}), ("flush",), ("create_worktree", BASE),
            ("spawn_worker", {**task(), "meta": {"launching": mark_}}, 1, "task-1-1", "T", "m", "low", 3), ("drift_warning", BASE),
            ("session_entry", 1, "task-1-1", "hello", "m"), TOGETHER, ("start_task",), ("phase_after", "launch"), ("now",),
            ("edit_args", [*meta(session="task-1-1", model="m", attempt=1, started_at=AT, sessions=[entry], phase="running"),
                           *keep], KEEP_UNSET), END,
            said("launched", "m/low session task-1-1 worktree .claude/worktrees/task-1 base ccccccc brief path; tier "
                 "implementation (default); claude said: hello", attempt=1, session="task-1-1")])

    def test_a_retry_in_its_worktree_carries_the_old_attempt(self):
        t = task("in_progress", attempt=1, base=OTHER)
        ops = Script(t, orders=orders(), settled=None, choose=choice(), blockers=[], premise={},
                     worktree_there=True, worktree_is_folder=True, worktree_head=HEAD, sessions=[], results=[row(1, "ISSUES")],
                     worktree_registered=True, worktree_branch="worktree-task-1", commit_of=HEAD, asks_cap=3, brief="T",
                     tier_model={"model": "m", "effort": None}, plugin_field={}, worktree_changes=[], now=AT,
                     spawn_worker=("path", ""), drift_warning="", session_entry=({"id": "s"}, "note"))
        rules.launch(args(), context(), ops)
        self.assertEqual(ops.log, [
            ORDERS, ("ignore_session_folders",), ("sync_orders",), ("read_task", {"fresh": True}), ("settled",),
            ("refuse_closed",), ("restore_lost_sessions",), ("check_verify_mode",), ("choose", None), ("blockers",),
            ("phase_after", "launch"), ("worktree_there",), ("worktree_is_folder",), ("worktree_head",),
            ("check_dependencies_merged", HEAD), ("check_ready",),
            ("premise", rule_script.Like(id=1, dry_run=False, keyword=None, base=None, tier=None, attempt=None, model=None, effort=None, cause=None, kind="rebase")),
            ("sessions",), ("sessions",), ("results",), ("worktree_registered",), ("worktree_branch",), ("commit_of", HEAD),
            ("warn_long_role", None, 2), ("asks_cap", "implementation"),
            ("brief", 2, "task-1-2", HEAD, True, 3, None, "implementation"), ("check_cap", False),
            ("tier_model", "implementation"), ("plugin_field",), ("worktree_changes",), ("carry_thread", 1),
            ("stop_kept", 1, "attempt 2 starts"), ("drop_verifier_folders",), ("now",), ("results",),
            ("write", {"launching": {"attempt": 2, "at": AT, "event": "launch", "entry": {"kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": "m", "role": None, "tier": "implementation", "verify_kind": "code", "cause": "retry-issues"}, "keep": [], "unset": ["verdict", "verdict_ref", "abandoned", "abandoned_why", "revision", "cost", "merge_requested", "round", "round_from", "round_verdict", "round_onto"], "seen": []}}),
            ("flush",),
            ("spawn_worker", {"id": 1, "type": "task", "status": "in_progress", "derived_status": "ready", "meta": {"attempt": 1, "base": OTHER, "launching": {"attempt": 2, "at": AT, "event": "launch", "entry": {"kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": "m", "role": None, "tier": "implementation", "verify_kind": "code", "cause": "retry-issues"}, "keep": [], "unset": ["verdict", "verdict_ref", "abandoned", "abandoned_why", "revision", "cost", "merge_requested", "round", "round_from", "round_verdict", "round_onto"], "seen": []}}}, 2, "task-1-2", "T", "m", None, 3),
            ("drift_warning", HEAD), ("session_entry", 2, "task-1-2", "", "m"), TOGETHER, ("phase_after", "launch"), ("now",),
            ("edit_args", ['session="task-1-2"', 'model="m"', "attempt=2", 'started_at="2026-01-02T03:04:05Z"', 'sessions=[{"id": "s", "role": null, "tier": "implementation", "verify_kind": "code", "cause": "retry-issues"}]', 'phase="running"'], KEEP_UNSET),
            END,
            said("launched", f"m session task-1-2 worktree .claude/worktrees/task-1 continues at {HEAD[:7]} brief path; tier implementation (default); note", attempt=2, session="task-1-2")])

    def test_a_dry_run_stops_at_the_brief(self):
        ops = Script(task(), orders=orders(), settled=None, choose=choice(), blockers=[], premise={},
                     sessions=[], results=[], target_commit=BASE, commit_of=BASE, asks_cap=3, brief="T",
                     tier_model={"model": "m", "effort": None})
        rules.launch(args(dry_run=True), context(), ops)
        self.assertEqual(ops.log, [
            ORDERS, ("sync_orders",), ("read_task", {"fresh": True}), ("settled",), ("refuse_closed",),
            ("restore_lost_sessions",), ("check_verify_mode",), ("choose", None), ("blockers",), ("phase_after", "launch"),
            ("check_dependencies_merged", None), ("check_ready",),
            ("premise", rule_script.Like(id=1, dry_run=True, keyword=None, base=None, tier=None, attempt=None, model=None, effort=None, cause=None, kind="rebase")),
            ("sessions",), ("sessions",), ("results",), ("target_commit",), ("commit_of", BASE), ("warn_long_role", None, 1),
            ("asks_cap", "implementation"), ("brief", 1, "task-1-1", BASE, False, 3, None, "implementation"),
            ("check_cap", True), ("tier_model", "implementation"), ("show_dry_command", 1, "task-1-1", "m", None),
            ("show_brief", "T")])

    def test_it_ends_after_a_rerun_or_a_start_that_was_not_recorded(self):
        ops = Script(task(), orders=orders(), settled={"event": "launch", "attempt": 1, "entry": {"name": "task-1-1"}})
        rules.launch(args(kind=None), context(), ops)
        self.assertEqual(ops.log, [
            ORDERS, ("ignore_session_folders",), ("sync_orders",), ("read_task", {"fresh": True}), ("settled",)])
        ops = Script(task(), orders=orders(), settled=None, choose=choice(), blockers=[], premise={},
                     sessions=[Sess()], plugin_field={}, now=AT)
        rules.launch(args(), context(), ops)
        self.assertEqual(ops.log, [
            ORDERS, ("ignore_session_folders",), ("sync_orders",), ("read_task", {"fresh": True}), ("settled",),
            ("refuse_closed",), ("restore_lost_sessions",), ("check_verify_mode",), ("choose", None), ("blockers",),
            ("phase_after", "launch"), ("check_dependencies_merged", None), ("check_ready",),
            ("premise", rule_script.Like(id=1, dry_run=False, keyword=None, base=None, tier=None, attempt=None, model=None, effort=None, cause=None, kind="rebase")),
            ("sessions",), ("plugin_field",), TOGETHER, ("start_task",), ("now",),
            ("edit_meta", {"session": "task-1-1", "attempt": 1, "started_at": AT, "sessions": [{"id": "s1", "kind": "task", "attempt": 1, "name": "task-1-1", "worktree": "task-1"}], "phase": "running"}),
            END,
            said("repaired", "live session s1 found for an open task; recorded the start", "run.py record", attempt=1, session="s1")])

    def test_a_retry_with_no_rows_looks_for_an_open_ask(self):
        ops = Script(task("in_progress", attempt=1), orders=orders(), settled=None, choose=choice(), blockers=[],
                     premise={}, worktree_there=False, sessions=[], results=[],
                     open_ask=({"id": 5}, None))
        self.assertIn("open ask #5", self.refused(lambda: rules.launch(args(), context(), ops))[0])

    def test_the_cap_and_the_named_attempt(self):
        for attempt, ok in ((None, False), (9, True)):
            given = dict(orders=orders(), settled=None, choose=choice(), blockers=[], premise={},
                         worktree_there=False, sessions=[], results=[row(1, "DIED", attempt=3)])
            if ok:
                given.update(commit_of=lambda ref: BASE, asks_cap=3, brief="T", tier_model={"model": "m", "effort": None})
            ops = Script(task("in_progress", attempt=3), **given)
            a = args(attempt=attempt, dry_run=True)
            if ok:
                rules.launch(a, context(), ops)
                self.assertEqual(ops.log, [
                    ORDERS, ("sync_orders",), ("read_task", {"fresh": True}), ("settled",), ("refuse_closed",),
                    ("restore_lost_sessions",), ("check_verify_mode",), ("choose", None), ("blockers",),
                    ("phase_after", "launch"), ("worktree_there",), ("check_dependencies_merged", None), ("check_ready",),
                    ("premise", rule_script.Like(id=1, dry_run=True, keyword=None, base=None, tier=None, attempt=9, model=None, effort=None, cause=None, kind="rebase")),
                    ("sessions",), ("sessions",), ("results",), ("commit_of", "refs/heads/worktree-task-1"),
                    ("commit_of", BASE), ("warn_long_role", None, 9), ("asks_cap", "implementation"),
                    ("brief", 9, "task-1-9", BASE, True, 3, None, "implementation"), ("check_cap", True),
                    ("tier_model", "implementation"), ("show_dry_command", 9, "task-1-9", "m", None), ("show_brief", "T")])
            else:
                self.assertIn("attempt 3 has failed", self.refused(lambda: rules.launch(a, context(), ops))[0])


# ------------------------------------------------------------------ round

def waiting(**more):
    return task("in_progress", phase="awaiting_merge", verdict_ref=HEAD, verdict="test-verified", attempt=1, **more)


class RefuseRoundOfTest(Case):
    def refusal(self, t, a=None, ctx=None, **given):
        ops = Script(t, **given)
        return self.refused(lambda: rules.refuse_round_of(t, a or args(), ctx or context(), ops))[0]

    def test_a_task_that_waits_for_its_merge(self):
        ops = Script(waiting(rounds=1))
        self.assertEqual(rules.refuse_round_of(ops.task, args(), context(), ops), (1, 1))
        self.assertEqual(ops.log, [("restore_lost_sessions",)])

    def test_what_is_no_task_to_round(self):
        for t, text in ((task(type="decision"), "#1 is a decision, not a task"), (task("done"), "#1 is done"),
                        (task(abandoned="died", attempt=1),
                         "#1 is abandoned (died); run.py launch 1 --attempt 2 to try again"),
                        (task(round_from=HEAD, round="rebase", attempt=2),
                         "#1 is already in a rebase round (attempt 2); run.py round 1 --cancel ends it")):
            with self.subTest(text):
                self.assertEqual(self.refusal(t), text)

    def test_a_task_closed_by_an_older_run_has_no_phase_stored(self):
        t = task("in_progress", verdict_ref=HEAD, verdict="test-verified", attempt=1)
        self.assertEqual(self.refusal(t, verify_kind="code"),
                         "#1 waits for its merge but has no stored phase (closed by an older run.py); run.py record stores it, "
                         "then rerun")

    def test_a_task_that_does_not_wait(self):
        for t, more, phase in ((task("open"), {}, "none"), (waiting(merged_at="x"), {}, "awaiting_merge"),
                               (task("in_progress", phase="reported", attempt=1), {}, "reported"),
                               (task("in_progress", attempt=1), {"verify_kind": "code"}, "none"),
                               (task("open", phase="awaiting_merge", verdict_ref=HEAD), {}, "awaiting_merge")):
            with self.subTest((t["status"], phase)):
                self.assertEqual(self.refusal(t, **more), f"#1 does not wait for its merge (status {t['status']}, phase {phase}); "
                                                          "a round starts from phase awaiting_merge")

    def test_the_attempt_must_be_new_and_the_cap_holds_without_one(self):
        self.assertEqual(self.refusal(waiting(), args(attempt=1)), "--attempt 1 is not after attempt 1")
        for done, word in ((1, "1 round"), (2, "2 rounds")):
            self.assertEqual(self.refusal(waiting(rounds=done), ctx=context(cap=done)),
                             f"#1 has had {word}, the cap ([rounds] cap = {done}); add the decision of the conflict line, or pass "
                             "--attempt 2 to override")
        ops = Script(waiting(rounds=2))
        self.assertEqual(rules.refuse_round_of(ops.task, args(attempt=2), context(), ops), (1, 2))


def request(state="OPEN", head=HEAD, merge_state="CLEAN"):
    return codehost.PR(7, "url", state, head, "task-1", "main", None, None, merge_state, merge_state.lower())


class RoundRequestTest(Case):
    def ask(self, meta_=None, p=None, **given):
        t = waiting(**{"pr": 7, "pushed": HEAD, **(meta_ or {})})
        ops = Script(t, commit_of=HEAD, read_request=p or request(), request_label="PR #7", **given)
        return rules.round_request(t, context(pr_mode=True), HEAD, ops), ops.log

    def test_local_mode_has_none(self):
        ops = Script(waiting())
        self.assertIsNone(rules.round_request(ops.task, context(), HEAD, ops))
        self.assertEqual(ops.log, [])

    def test_the_open_request_of_the_verified_head(self):
        found, log = self.ask(landed_in_batch=None)
        self.assertEqual(found, request())
        self.assertEqual(log, [("commit_of", HEAD), ("read_request", 7), ("request_label", 7), ("landed_in_batch", request())])

    def test_no_request_and_a_head_that_was_not_pushed(self):
        ops = Script(waiting())
        self.assertEqual(self.refused(lambda: rules.round_request(ops.task, context(pr_mode=True), HEAD, ops))[0],
                         "#1 has no request yet; run.py close 1 publishes it")
        for pushed, shown, given in ((None, "none", {}), (OTHER, "bbbbbbb", {"commit_of": lambda ref: ref})):
            ops = Script(waiting(pr=7, **({"pushed": pushed} if pushed else {})), **given)
            self.assertEqual(self.refused(lambda: rules.round_request(ops.task, context(pr_mode=True), HEAD, ops))[0],
                             f"#1: the pushed head {shown} is not the verified head aaaaaaa; run.py close 1 publishes it")

    def refusal(self, p, **given):
        ops = Script(waiting(pr=7, pushed=HEAD), commit_of=HEAD, read_request=p, request_label="PR #7", **given)
        return self.refused(lambda: rules.round_request(ops.task, context(pr_mode=True), HEAD, ops))[0]

    def test_a_request_that_is_not_open_at_the_pushed_head(self):
        self.assertEqual(self.refusal(request("MERGED")), "PR #7 is merged; run.py record records it")
        self.assertEqual(self.refusal(request(), landed_in_batch=request("MERGED")), "PR #7 is merged; run.py record records it")
        self.assertEqual(self.refusal(request("CLOSED"), landed_in_batch=None),
                         "PR #7 is closed without a merge; reopen it on the host, then run.py record")
        self.assertEqual(self.refusal(request(head=OTHER), landed_in_batch=None),
                         "PR #7 head is bbbbbbb, not the pushed aaaaaaa: someone else pushed; the operator decides (reset the "
                         "branch and push, or merge by hand and run.py merged 1)")


class UnneededRoundTest(Case):
    def judge(self, answer, p=None, ctx=None):
        ops = Script(waiting(), round_needed=answer)
        return rules.refuse_unneeded_round(ops.task, "rebase", ctx or context(), HEAD, p, ops), ops.log

    def test_a_needed_round_gives_its_target(self):
        self.assertEqual(self.judge((True, NEW, "w")), (NEW, [("round_needed", "rebase", HEAD, None)]))

    def test_one_that_is_not_needed_or_cannot_be_told(self):
        for answer, p, ctx, text in (
                ((None, None, "w"), None, None, "#1: cannot tell whether a rebase round is needed: w; fix the cause, then rerun"),
                ((False, NEW, "w"), None, None, "#1: no rebase round is needed: w; run.py record follows the branch"),
                ((False, NEW, "w"), None, context(pr_mode=True),
                 "#1: no rebase round is needed: w; run.py record follows the request"),
                ((False, NEW, "w"), request(), context(pr_mode=True),
                 "#1: no rebase round is needed: w; run.py record follows the request"),
                ((False, NEW, "w"), request(merge_state="BEHIND"), context(pr_mode=True),
                 "#1: no rebase round is needed: w; run.py close 1 catches it up")):
            with self.subTest(text):
                ops = Script(waiting(), round_needed=answer)
                self.assertEqual(self.refused(lambda: rules.refuse_unneeded_round(ops.task, "rebase", ctx or context(), HEAD, p,
                                                                                  ops))[0], text)


class RoundWorktreeTest(Case):
    CLEAN = {"sessions": [], "worktree_there": True, "worktree_registered": True, "worktree_branch": "worktree-task-1",
             "current_head": HEAD, "worktree_changes": []}

    def look(self, meta_=None, **given):
        ops = Script(waiting(**(meta_ or {})), **given)
        return rules.round_worktree(ops.task, HEAD, ops), ops.log

    def refusal(self, meta_=None, **given):
        ops = Script(waiting(**(meta_ or {})), **given)
        return self.refused(lambda: rules.round_worktree(ops.task, HEAD, ops))[0]

    def test_a_clean_worktree_at_the_verified_head(self):
        self.assertEqual(self.look(**self.CLEAN), ((HEAD, False), [
            ("sessions",), ("worktree_there",), ("worktree_registered",), ("worktree_branch",), ("current_head",),
            ("worktree_changes",)]))

    def test_no_folder_takes_the_branch(self):
        ops = Script(waiting(), sessions=[], worktree_there=False, commit_of=HEAD)
        self.assertEqual(rules.round_worktree(ops.task, HEAD, ops), (HEAD, True))
        self.assertEqual(ops.log, [("sessions",), ("worktree_there",), ("commit_of", "refs/heads/worktree-task-1")])

    def test_the_head_that_the_host_rebased_counts(self):
        found, _ = self.look({"caught_up_from": OTHER}, **{**self.CLEAN, "current_head": OTHER}, commit_of=OTHER)
        self.assertEqual(found, (OTHER, False))

    def test_a_live_session_is_refused(self):
        self.assertEqual(self.refusal(sessions=[Sess(live=False), Sess(task_id=2), Sess("s9")]),
                         "#1 has a live session s9 (task-1-1); run.py close 1 stops it")

    def test_what_the_folder_refuses(self):
        self.assertEqual(self.refusal(sessions=[], worktree_there=True, worktree_registered=False),
                         "folder .claude/worktrees/task-1 is a plain folder, not a git worktree; move or delete it yourself")
        self.assertEqual(self.refusal(sessions=[], worktree_there=True, worktree_registered=True, worktree_branch="x",
                                      off_branch_refusal="off"), "off")
        self.assertEqual(self.refusal(**{**self.CLEAN, "worktree_changes": [f"?? f{i}" for i in range(6)]}),
                         ".claude/worktrees/task-1 has uncommitted changes (f0, f1, f2, f3, f4, and 1 more); a round starts at the "
                         "verified head: commit them on another branch or remove them, then rerun")

    def test_a_missing_or_moved_branch(self):
        self.assertEqual(self.refusal(sessions=[], worktree_there=False, commit_of=None),
                         "branch worktree-task-1 is missing, not at the verified head aaaaaaa; run git branch worktree-task-1 "
                         "aaaaaaa, then rerun")
        tail = ("not the verified head aaaaaaa; put worktree-task-1 back at aaaaaaa (git -C .claude/worktrees/task-1 log shows "
                "what is on it), then rerun")
        self.assertEqual(self.refusal(**{**self.CLEAN, "current_head": OTHER}), f".claude/worktrees/task-1 is at bbbbbbb, {tail}")
        self.assertEqual(self.refusal(sessions=[], worktree_there=False, commit_of=OTHER),
                         f"branch worktree-task-1 is at bbbbbbb, {tail}")


class RoundChoiceTest(Case):
    def choose(self, a=None, role_=None, stored=None):
        entry = [{"kind": "task", "attempt": 1, "verify_kind": "code", **({"tier": stored} if stored else {})}]
        ops = Script(waiting(sessions=entry), load_role=role_ or role("rebase"), choose=choice("mechanical", "meta"),
                     verify_kind="schema")
        found = rules.round_choice(ops.task, a or args(), "rebase", 1, ops)
        self.assertEqual(ops.log, [("load_role", "rebase", "round kind rebase"), ("choose", None, {"strict": False}),
                                   ("verify_kind",)])
        self.assertEqual((found.verify_kind, found.kind_from), ("schema", "task"))
        return found.tier, found.tier_from

    def test_the_tier_comes_from_the_flag_the_role_the_last_attempt_or_the_task(self):
        self.assertEqual(self.choose(args(tier="judgement"), role("rebase", "implementation"), "x"), ("judgement", "--tier"))
        self.assertEqual(self.choose(role_=role("rebase", "implementation"), stored="x"), ("implementation", "role rebase"))
        self.assertEqual(self.choose(stored="judgement"), ("judgement", "attempt 1"))
        self.assertEqual(self.choose(), ("mechanical", "meta"))


class RoundRecordTest(Case):
    def record(self, kind):
        t = waiting()
        view = {**t, "meta": {**t["meta"], "attempt": 2}}
        ops = Script(t, plugin_field={}, now=AT, results=[], spawn_worker=("b", "said"), drift_warning="d",
                     session_entry=({"id": "s"}, "n"))
        found = rules.round_record(t, view, ops, ATTEMPT, kind, {"round": kind, "round_from": HEAD}, "m", "low", "T", HEAD)
        return found, ops.log, view

    def test_the_start_is_marked_started_and_recorded(self):
        found, log, view = self.record("rebase")
        self.assertEqual(found, ("b", "said", "d", "n"))
        extra = {**choice().stored, "round": "rebase", "cause": "rebase"}
        unset = ["verdict", "verdict_ref", "host_rebase", "caught_up_from", "revision", "merge_requested"]
        keep = meta(round="rebase", round_from=HEAD)
        planned = {"kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": "m", **extra}
        written = {"attempt": 2, "at": AT, "event": "round", "entry": planned, "keep": keep, "unset": unset, "seen": []}
        self.assertEqual(log, [
            ("plugin_field",), ("now",), ("results",), ("write", {"launching": written}), ("flush",),
            ("spawn_worker", view, 2, "task-1-2", "T", "m", "low", 3), ("drift_warning", HEAD),
            ("session_entry", 2, "task-1-2", "said", "m"), ("phase_after", "round"), ("now",),
            ("edit_args", [*meta(session="task-1-2", model="m", attempt=2, started_at=AT, sessions=[{"id": "s", **extra}],
                                 phase="running"), *keep], [*unset, "launching"])])

    def test_a_kind_that_is_no_cause_records_none(self):
        _, log, _ = self.record("other")
        self.assertEqual(log, [
            ("plugin_field",), ("now",), ("results",),
            ("write", {"launching": {"attempt": 2, "at": AT, "event": "round", "entry": {"kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": "m", "role": None, "tier": "implementation", "verify_kind": "code", "round": "other"}, "keep": ['round="other"', f"round_from=\"{HEAD}\""], "unset": ["verdict", "verdict_ref", "host_rebase", "caught_up_from", "revision", "merge_requested"], "seen": []}}),
            ("flush",),
            ("spawn_worker", {"id": 1, "type": "task", "status": "in_progress", "derived_status": "ready", "meta": {"phase": "awaiting_merge", "verdict_ref": HEAD, "verdict": "test-verified", "attempt": 2}}, 2, "task-1-2", "T", "m", "low", 3),
            ("drift_warning", HEAD), ("session_entry", 2, "task-1-2", "said", "m"), ("phase_after", "round"), ("now",),
            ("edit_args", ['session="task-1-2"', 'model="m"', "attempt=2", 'started_at="2026-01-02T03:04:05Z"', 'sessions=[{"id": "s", "role": null, "tier": "implementation", "verify_kind": "code", "round": "other"}]', 'phase="running"', 'round="other"', f"round_from=\"{HEAD}\""], ["verdict", "verdict_ref", "host_rebase", "caught_up_from", "revision", "merge_requested", "launching"])])


class ClearTheWayTest(Case):
    def clear(self, head=HEAD, reattach=False, current=1, question=None, **given):
        ops = Script(waiting(), open_question=question, **given)
        return rules.clear_the_way(ops.task, "rebase", "worktree-task-1", head, HEAD, reattach, current, 2, ops), ops.log

    def test_the_earlier_attempt_ends(self):
        self.assertEqual(self.clear(), ([], [("carry_thread", 1), ("stop_kept", 1, "round attempt 2 starts"),
                                             ("drop_verifier_folders",), ("open_question",)]))
        self.assertEqual(self.clear(current=0), ([], [("drop_verifier_folders",), ("open_question",)]))

    def test_the_branch_is_brought_to_the_verified_head_and_the_question_withdrawn(self):
        notes, log = self.clear(OTHER, True, question=9, worktree_locked=False, reattach_worktree=(True, ""))
        self.assertEqual(notes, ["reattached worktree-task-1", "moved worktree-task-1 from bbbbbbb to the host's head aaaaaaa "
                                 "(the same change)"])
        self.assertEqual(log, [
            ("worktree_locked",), ("prune_worktrees",), ("reattach_worktree",), ("reset_worktree", HEAD), ("carry_thread", 1),
            ("stop_kept", 1, "round attempt 2 starts"), ("drop_verifier_folders",), ("open_question",),
            ("withdraw_question", 9, "a rebase round changes the diff")])


class StartRoundTest(Case):
    """The order in which `start_round` calls its parts."""

    def given(self, **more):
        return {"orders": orders(), "commit_of": HEAD, "round_needed": (True, NEW, "w"), "sessions": [], "worktree_there": True,
                "worktree_registered": True, "worktree_branch": "worktree-task-1", "current_head": HEAD, "worktree_changes": [],
                "load_role": role("rebase", "judgement"), "choose": choice(), "verify_kind": "code", "asks_cap": 3, "brief": "T",
                "tier_model": {"model": "m", "effort": "low"}, **more}

    def test_a_round_is_started(self):
        t = waiting(pr=7, pushed=HEAD, caught_up_from=OTHER)
        ops = Script(t, **self.given(read_request=request(), request_label="PR #7", landed_in_batch=None, open_question=None,
                                     plugin_field={}, now=AT, results=[], spawn_worker=("path", "hi"), drift_warning="drifted",
                                     session_entry=({"id": "s"}, "noted"), label_of="PR #7", current_head=OTHER,
                                     commit_of=lambda ref: ref))
        before = copy.deepcopy(t)
        rules.start_round(args(), context(pr_mode=True), ops)
        fields = {"round": "rebase", "round_from": HEAD, "round_verdict": "test-verified", "round_onto": NEW, "rounds": 1}
        view = {**before, "meta": {**before["meta"], **fields, "attempt": 2}}
        chosen = role("rebase", "judgement")
        entry = {"kind": "task", "attempt": 2, "name": "task-1-2", "worktree": "task-1", "model": "m", "role": "rebase",
                 "tier": "judgement", "verify_kind": "code", "round": "rebase", "cause": "rebase"}
        keep = meta(**fields)
        unset = ["verdict", "verdict_ref", "host_rebase", "caught_up_from", "revision", "merge_requested"]
        mark_ = {"attempt": 2, "at": AT, "event": "round", "entry": entry, "keep": keep, "unset": unset, "seen": []}
        recorded = {"id": "s", "role": "rebase", "tier": "judgement", "verify_kind": "code", "round": "rebase", "cause": "rebase"}
        self.assertEqual(ops.log, [
            ORDERS, ("read_task",), ("restore_lost_sessions",), ("commit_of", HEAD), ("commit_of", HEAD), ("read_request", 7),
            ("request_label", 7), ("landed_in_batch", request()), ("round_needed", "rebase", HEAD, request()), ("sessions",),
            ("commit_of", OTHER), ("worktree_there",), ("worktree_registered",), ("worktree_branch",), ("current_head",),
            ("worktree_changes",), ("ignore_session_folders",), ("check_verify_mode",),
            ("load_role", "rebase", "round kind rebase"), ("choose", None, {"strict": False}), ("verify_kind",),
            ("warn_long_role", chosen, 2), ("asks_cap", "judgement"),
            ("brief", 2, "task-1-2", HEAD, True, 3, chosen, {"view": view}), ("check_cap", False), ("tier_model", "judgement"),
            ("phase_after", "round"), ("reset_worktree", HEAD), ("carry_thread", 1), ("stop_kept", 1, "round attempt 2 starts"),
            ("drop_verifier_folders",), ("open_question",), ("plugin_field",), ("now",), ("results",),
            ("write", {"launching": mark_}), ("flush",), ("spawn_worker", view, 2, "task-1-2", "T", "m", "low", 3),
            ("drift_warning", HEAD), ("session_entry", 2, "task-1-2", "hi", "m"), ("phase_after", "round"), ("now",),
            ("edit_args", [*meta(session="task-1-2", model="m", attempt=2, started_at=AT, sessions=[recorded], phase="running"),
                           *keep], [*unset, "launching"]),
            ("label_of", 7),
            said("round-started", "rebase round 1 of 2 of PR #7: m/lowsession task-1-2 worktree .claude/worktrees/task-1 at aaaaaaa, "
                 "onto ddddddd; brief path; tier judgement (role rebase); moved worktree-task-1 from bbbbbbb to the host's head "
                 "aaaaaaa (the same change); claude said: hi; noted; drifted", attempt=2, session="task-1-2")])

    def test_a_dry_run_writes_nothing(self):
        ops = Script(waiting(), **self.given(tier_model={"model": "m", "effort": None}))
        rules.start_round(args(dry_run=True, keyword="x"), context(), ops)
        self.assertEqual(ops.log, [
            ORDERS, ("read_task",), ("restore_lost_sessions",), ("commit_of", HEAD), ("round_needed", "rebase", HEAD, None),
            ("sessions",), ("worktree_there",), ("worktree_registered",), ("worktree_branch",), ("current_head",),
            ("worktree_changes",), ("check_verify_mode",), ("load_role", "rebase", "round kind rebase"),
            ("choose", None, {"strict": False}), ("verify_kind",),
            ("warn_long_role", rule_script.Like(name="rebase", tier="judgement"), 2), ("asks_cap", "judgement"),
            ("brief", 2, "task-1-2-x", HEAD, True, 3, rule_script.Like(name="rebase", tier="judgement"), {"view": {"id": 1, "type": "task", "status": "in_progress", "derived_status": "ready", "meta": {"phase": "awaiting_merge", "verdict_ref": HEAD, "verdict": "test-verified", "attempt": 2, "round": "rebase", "round_from": HEAD, "round_verdict": "test-verified", "round_onto": NEW, "rounds": 1}}}),
            ("check_cap", True), ("tier_model", "judgement"), ("phase_after", "round"),
            ("show_dry_command", 2, "task-1-2-x", "m", None), ("show_brief", "T")])

    def test_local_mode_names_no_request(self):
        ops = Script(waiting(), **self.given(open_question=None, plugin_field={}, now=AT, results=[],
                                             spawn_worker=("path", ""), drift_warning="", session_entry=({"id": "s"}, ""),
                                             tier_model={"model": "m", "effort": None}))
        rules.start_round(args(attempt=5), context(), ops)
        self.assertEqual(ops.log, [
            ORDERS, ("read_task",), ("restore_lost_sessions",), ("commit_of", HEAD), ("round_needed", "rebase", HEAD, None),
            ("sessions",), ("worktree_there",), ("worktree_registered",), ("worktree_branch",), ("current_head",),
            ("worktree_changes",), ("ignore_session_folders",), ("check_verify_mode",),
            ("load_role", "rebase", "round kind rebase"), ("choose", None, {"strict": False}), ("verify_kind",),
            ("warn_long_role", rule_script.Like(name="rebase", tier="judgement"), 5), ("asks_cap", "judgement"),
            ("brief", 5, "task-1-5", HEAD, True, 3, rule_script.Like(name="rebase", tier="judgement"), {"view": {"id": 1, "type": "task", "status": "in_progress", "derived_status": "ready", "meta": {"phase": "awaiting_merge", "verdict_ref": HEAD, "verdict": "test-verified", "attempt": 5, "round": "rebase", "round_from": HEAD, "round_verdict": "test-verified", "round_onto": NEW, "rounds": 1}}}),
            ("check_cap", False), ("tier_model", "judgement"), ("phase_after", "round"), ("carry_thread", 1),
            ("stop_kept", 1, "round attempt 5 starts"), ("drop_verifier_folders",), ("open_question",), ("plugin_field",),
            ("now",), ("results",),
            ("write", {"launching": {"attempt": 5, "at": AT, "event": "round", "entry": {"kind": "task", "attempt": 5, "name": "task-1-5", "worktree": "task-1", "model": "m", "role": "rebase", "tier": "judgement", "verify_kind": "code", "round": "rebase", "cause": "rebase"}, "keep": ['round="rebase"', f"round_from=\"{HEAD}\"", 'round_verdict="test-verified"', f"round_onto=\"{NEW}\"", "rounds=1"], "unset": ["verdict", "verdict_ref", "host_rebase", "caught_up_from", "revision", "merge_requested"], "seen": []}}),
            ("flush",),
            ("spawn_worker", {"id": 1, "type": "task", "status": "in_progress", "derived_status": "ready", "meta": {"phase": "awaiting_merge", "verdict_ref": HEAD, "verdict": "test-verified", "attempt": 5, "round": "rebase", "round_from": HEAD, "round_verdict": "test-verified", "round_onto": NEW, "rounds": 1}}, 5, "task-1-5", "T", "m", None, 3),
            ("drift_warning", HEAD), ("session_entry", 5, "task-1-5", "", "m"), ("phase_after", "round"), ("now",),
            ("edit_args", ['session="task-1-5"', 'model="m"', "attempt=5", 'started_at="2026-01-02T03:04:05Z"', 'sessions=[{"id": "s", "role": "rebase", "tier": "judgement", "verify_kind": "code", "round": "rebase", "cause": "rebase"}]', 'phase="running"', 'round="rebase"', f"round_from=\"{HEAD}\"", 'round_verdict="test-verified"', f"round_onto=\"{NEW}\"", "rounds=1"], ["verdict", "verdict_ref", "host_rebase", "caught_up_from", "revision", "merge_requested", "launching"]),
            said("round-started", f"rebase round 1 of 2: msession task-1-5 worktree .claude/worktrees/task-1 at {HEAD[:7]}, onto {NEW[:7]}; brief path; tier judgement (role rebase)", attempt=5, session="task-1-5")])

    def test_the_first_refusals(self):
        ops = Script(waiting(), orders=orders("STOP"))
        self.assertEqual(self.refused(lambda: rules.start_round(args(), context(), ops)),
                         ("standing orders say 'STOP'; start no round", 3))
        ops = Script(waiting(), orders=orders())
        self.refused(lambda: rules.start_round(args(keyword="a b"), context(), ops))
        self.assertEqual(ops.log, [ORDERS])
        ops = Script(waiting(), orders=orders(), commit_of=None)
        self.assertEqual(self.refused(lambda: rules.start_round(args(), context(), ops))[0],
                         f"the verified commit {HEAD} of #1 is not in this clone; fetch it")


# ------------------------------------------------------------------ order and number of calls

class OrderTest(Case):
    """Where two checks or reads could change places or be made twice without a change of any text above."""

    def log_of_refusal(self, rule, **given):
        ops = Script(given.pop("t", task()), **given)
        message = self.refused(lambda: rule(ops))[0]
        return message, ops.log

    def test_a_closed_task_is_refused_before_a_round_and_a_round_before_the_sessions_are_restored(self):
        round_task = task(round_from=HEAD, round="rebase", attempt=2)
        message, log = self.log_of_refusal(lambda ops: rules.gate_launch(ops.task, ops.task["meta"], args(), context(), ops),
                                           t=round_task, refuse_closed=lifecycle.Refused("closed"))
        self.assertEqual((message, log), ("closed", [("refuse_closed",)]))
        message, log = self.log_of_refusal(lambda ops: rules.gate_launch(ops.task, ops.task["meta"], args(), context(), ops),
                                           t=task(round_from=HEAD, round="rebase", attempt=2))
        self.assertEqual(log, [("refuse_closed",)])
        self.assertIn("is in a rebase round", message)

    def test_a_node_that_is_never_launched_reaches_no_gate(self):
        message, log = self.log_of_refusal(lambda ops: rules.gate_launch(ops.task, ops.task["meta"], args(), context(), ops),
                                           t=task(type="decision"))
        self.assertEqual((message.split(",")[0], log), ("#1 is a decision", []))

    def test_a_stop_order_touches_nothing_and_a_bad_keyword_comes_after_the_orders_are_stored(self):
        _, log = self.log_of_refusal(lambda ops: rules.open_launch(args(), ops), orders=orders("STOP"))
        self.assertEqual(log, [ORDERS])
        _, log = self.log_of_refusal(lambda ops: rules.open_launch(args(keyword="a b"), ops), orders=orders())
        self.assertEqual(log, [ORDERS, ("ignore_session_folders",), ("sync_orders",)])

    def test_a_round_checks_the_task_then_restores_then_derives(self):
        _, log = self.log_of_refusal(lambda ops: rules.refuse_round_of(ops.task, args(), context(), ops),
                                     t=task(round_from=HEAD, round="rebase", attempt=2))
        self.assertEqual(log, [])
        _, log = self.log_of_refusal(lambda ops: rules.refuse_round_of(ops.task, args(), context(), ops),
                                     t=task("in_progress", verdict_ref=HEAD, verdict="test-verified", attempt=1),
                                     verify_kind="code")
        self.assertEqual(log, [("restore_lost_sessions",), ("verify_kind", {"strict": False})])

    def test_a_task_with_no_attempt_counts_from_none(self):
        message, _ = self.log_of_refusal(lambda ops: rules.refuse_round_of(ops.task, args(), context(), ops),
                                         t=task(abandoned="died"))
        self.assertEqual(message, "#1 is abandoned (died); run.py launch 1 --attempt 1 to try again")
        ops = Script(task("in_progress", phase="awaiting_merge", verdict_ref=HEAD, verdict="test-verified"))
        self.assertEqual(rules.refuse_round_of(ops.task, args(), context(), ops), (0, 0))

    def test_the_worktree_is_read_once(self):
        ops = Script(task(), worktree_there=True, worktree_is_folder=True, worktree_head=HEAD)
        rules.worktree_at(ops, True)
        self.assertEqual(ops.log, [("worktree_there",), ("worktree_is_folder",), ("worktree_head",)])

    def test_a_dry_run_of_a_pause_that_is_finished_says_nothing(self):
        done = [row(1, "STOPPED", body=f"Head: {HEAD}")]
        ops = Script(task())
        rules.finish_pause(ops.task, args(dry_run=True), 1, done, True, "h", ops)
        self.assertEqual(ops.log, [])

    def test_the_wrong_branch_is_named_before_an_unreadable_head(self):
        message, log = self.log_of_refusal(
            lambda ops: rules.choose_mode(ops.task, args(), context(), [], 1, True, "", None, ops),
            worktree_registered=True, worktree_branch="x", off_branch_refusal="off")
        self.assertEqual((message, log), ("off", [("worktree_registered",), ("worktree_branch",), ("off_branch_refusal", "x")]))

    def test_a_missing_folder_reads_the_branch_then_the_reported_head_then_counts(self):
        rows = [row(1, body=f"Head: {OTHER}")]
        _, log = self.log_of_refusal(
            lambda ops: rules.choose_mode(ops.task, args(base="main"), context(), rows, 1, False, "", BASE, ops),
            commit_of=HEAD, count_commits="1")
        self.assertEqual(log, [("commit_of", "refs/heads/worktree-task-1"), ("commit_of", OTHER),
                               ("count_commits", BASE, "worktree-task-1")])

    def test_the_pushed_branch_is_asked_for_once(self):
        _, log = self.log_of_refusal(
            lambda ops: rules.choose_mode(ops.task, args(), context(pr_mode=True), [], 1, False, "", None, ops),
            commit_of=None, request_branch="task-1")
        self.assertEqual(log, [("commit_of", "refs/heads/worktree-task-1"), ("request_branch",)])

    def test_a_refused_restack_removes_the_worktree_once(self):
        ops = Script(task(), worktree_locked=False, reattach_worktree=(True, ""), restack=lifecycle.Refused("no"))
        self.refused(lambda: rules.reattach_for_launch(ops.task, context(pr_mode=True), ATTEMPT, BASE, "T", [], ops))
        self.assertEqual(ops.log, [
            ("worktree_locked",), ("prune_worktrees",), ("reattach_worktree",), ("restack", "worktree-task-1", BASE, AGAIN),
            ("remove_worktree_by_force",)])

    def test_an_unknown_session_asks_for_the_plugin_once_and_a_failed_start_cleans_once(self):
        ops = Script(task(), spawn_worker=("b", ""), drift_warning="", session_entry=(None, ""), plugin_field={})
        rules.start_worker(ops.task, ops, 1, "s", "T", "m", None, BASE, 3, True)
        self.assertEqual(ops.log, [
            ("spawn_worker", {"id": 1, "type": "task", "status": "open", "derived_status": "ready", "meta": {}}, 1, "s", "T", "m", None, 3),
            ("drift_warning", BASE), ("session_entry", 1, "s", "", "m"), ("plugin_field",)])
        ops = Script(task(), spawn_worker=ValueError("x"), started_or_cleaned=KeyError("y"))
        with self.assertRaises(KeyError):
            rules.start_worker(ops.task, ops, 1, "s", "T", "m", None, BASE, 3, True)
        self.assertEqual(ops.log, [
            ("spawn_worker", {"id": 1, "type": "task", "status": "open", "derived_status": "ready", "meta": {}}, 1, "s", "T", "m", None, 3),
            ("started_or_cleaned", BASE, rule_script.Like(args=("x",)), True)])

    def test_a_dirty_worktree_is_committed_before_the_restack(self):
        ops = Script(task(), worktree_changes=["?? a"], commit_all=NEW, brief="T2", restack=OTHER)
        rules.continue_worktree(ops.task, context(pr_mode=True), 1, [], ATTEMPT, BASE, "T", [], ops)
        self.assertEqual(ops.log, [
            ("worktree_changes",), ("commit_all", "WIP task 1 attempt 1: uncommitted"),
            ("brief", 2, "task-1-2", NEW, True, 3, None, "implementation"), ("restack", "worktree-task-1", NEW, AGAIN),
            ("brief", 2, "task-1-2", OTHER, True, 3, None, "implementation")])

    def test_a_round_reads_the_sessions_first_and_the_caught_up_head_before_the_folder(self):
        meta_ = {"caught_up_from": OTHER}
        _, log = self.log_of_refusal(lambda ops: rules.round_worktree(ops.task, HEAD, ops), t=waiting(**meta_),
                                     sessions=[Sess()])
        self.assertEqual(log, [("sessions",)])
        ops = Script(waiting(**meta_), commit_of=OTHER, **RoundWorktreeTest.CLEAN)
        rules.round_worktree(ops.task, HEAD, ops)
        self.assertEqual(ops.log, [
            ("sessions",), ("commit_of", OTHER), ("worktree_there",), ("worktree_registered",), ("worktree_branch",),
            ("current_head",), ("worktree_changes",)])

    def test_a_round_on_the_wrong_branch_asks_why_once_and_a_missing_folder_reads_the_branch_once(self):
        _, log = self.log_of_refusal(lambda ops: rules.round_worktree(ops.task, HEAD, ops), t=waiting(), sessions=[],
                                     worktree_there=True, worktree_registered=True, worktree_branch="x",
                                     off_branch_refusal="off")
        self.assertEqual(log, [
            ("sessions",), ("worktree_there",), ("worktree_registered",), ("worktree_branch",), ("off_branch_refusal", "x")])
        ops = Script(waiting(), sessions=[], worktree_there=False, commit_of=HEAD)
        rules.round_worktree(ops.task, HEAD, ops)
        self.assertEqual(ops.log, [("sessions",), ("worktree_there",), ("commit_of", "refs/heads/worktree-task-1")])

    def test_the_way_is_cleared_in_order(self):
        ops = Script(waiting(), open_question=9)
        rules.clear_the_way(ops.task, "rebase", "worktree-task-1", OTHER, HEAD, False, 0, 2, ops)
        self.assertEqual(ops.log, [("reset_worktree", HEAD), ("drop_verifier_folders",), ("open_question",),
                                   ("withdraw_question", 9, "a rebase round changes the diff")])

    def test_a_task_that_never_stored_a_choice_takes_the_tier_of_the_task(self):
        ops = Script(waiting(), load_role=role("rebase"), choose=choice("mechanical", "meta"), verify_kind="code")
        self.assertEqual(rules.round_choice(ops.task, args(), "rebase", 1, ops).tier, "mechanical")

    def test_a_mailbox_entry_with_no_attempt_is_an_earlier_one(self):
        ops = Script(task(mailbox={"1": {}}), now=AT)
        marks.attempt_edit(ops.task, ops, 1, "s", "m", {}, "launch", [], [])
        self.assertEqual(ops.log, [
            ("phase_after", "launch"), ("now",),
            ("edit_args", ['session="s"', 'model="m"', "attempt=1", 'started_at="2026-01-02T03:04:05Z"', "sessions=[{}]", 'phase="running"'], ["mailbox"])])


# ------------------------------------------------------------------ boundaries

RULE_MODULES = ("launch_rules.py", "launch_marks.py")
OUTSIDE = {"run", "board", "subprocess", "os", "socket", "shutil", "mailbox", "config", "sqlite3", "urllib", "tempfile", "time"}
# The shell methods that still reach an unchanged helper of run.py that prints, and those whose helper decides what to
# write, ask or answer (some of these print through a call that is not seen here: restack through the request rules,
# round_needed through ROUND_KINDS). Both only get shorter. `say` is the one method that prints events for the rules.
SHELL_PRINTS = {"brief", "check_cap", "choose", "commit_stopped", "drop_verifier_folders", "premise",
                "restore_lost_sessions", "spawn_worker", "stop_kept", "sync_orders", "verify_kind", "warn_long_role"}
SHELL_DECIDES = {"carry_thread", "create_worktree", "done_working", "drift_warning", "landed_in_batch", "load_role",
                 "off_branch_refusal", "open_ask", "open_question", "record_row", "remove_unused_worktree", "restack",
                 "round_needed", "session_entry", "started_or_cleaned", "tier_model", "withdraw_question"}
SHELL_STDOUT = {"show_brief", "show_dry_command"}


class BoundaryTest(unittest.TestCase):
    def test_a_rule_module_imports_nothing_that_reaches_outside_and_takes_no_run(self):
        for name in RULE_MODULES:
            with open(os.path.join(SCRIPTS, name)) as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                         else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
                self.assertFalse({n.split(".")[0] for n in names} & OUTSIDE, f"{name} imports {names}")
                if isinstance(node, ast.FunctionDef):
                    self.assertNotIn("run", [arg.arg for arg in node.args.args], f"{name}: {node.name} takes run")

    def shell(self):
        shell = next(node for node in rule_boundaries.tree("run").body
                     if isinstance(node, ast.ClassDef) and node.name == "LaunchShell")
        return [node for node in shell.body if isinstance(node, ast.FunctionDef)]

    def test_the_shell_has_the_methods_of_the_protocol_with_their_signatures(self):
        import run
        shell = {name: value for name, value in vars(run.LaunchShell).items() if callable(value) and not name.startswith("_")}
        self.assertEqual(set(shell), set(OPS))

        def parameters(function):
            return [(p.name, p.kind, p.default) for p in inspect.signature(function).parameters.values()]
        for name in OPS:
            with self.subTest(name):
                self.assertEqual(parameters(shell[name]), parameters(OPS[name]))

    def test_the_script_accepts_exactly_the_methods_of_the_protocol(self):
        ops = Script(task(), **{name: None for name in OPS if name not in ("say", "next_phase", "phase_after")})
        self.assertTrue(all(callable(getattr(ops, name)) for name in OPS))
        with self.assertRaises(AttributeError):
            ops.fetch
        with self.assertRaises(AssertionError):
            Script(task(), fetch=None)
        with self.assertRaises(TypeError):
            ops.commit_of()

    def test_no_rule_module_is_long(self):
        for name in RULE_MODULES:
            with open(os.path.join(SCRIPTS, name)) as fh:
                self.assertLessEqual(sum(1 for _ in fh), 900, name)

    def test_only_listed_shell_methods_print_or_decide(self):
        methods_of_shell = self.shell()
        for method in methods_of_shell:
            if method.name not in SHELL_PRINTS | SHELL_DECIDES | {"say"}:
                refuses = any(isinstance(node, ast.Raise) and "Refused" in ast.dump(node) for node in ast.walk(method))
                self.assertFalse(rule_boundaries.emits(method) or refuses,
                                 f"LaunchShell.{method.name} prints or refuses; a rule does that")
        printing = rule_boundaries.printing_methods([m for m in methods_of_shell if m.name != "say"])
        self.assertEqual(printing - SHELL_DECIDES, SHELL_PRINTS)
        self.assertLessEqual(SHELL_DECIDES, {method.name for method in methods_of_shell})
        self.assertEqual({method.name for method in methods_of_shell
                          if any(getattr(call.func, "id", "") == "print" for call in rule_boundaries.calls(method))},
                         SHELL_STDOUT)


if __name__ == "__main__":
    unittest.main()
