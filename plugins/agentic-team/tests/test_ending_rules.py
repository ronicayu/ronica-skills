"""The rules that end an attempt outside a merge (scripts/ending_rules.py): the stop for an escalation, `abandon`, `drop` and
`cleanup`, with scripted answers in place of git, claude and Taskgraph: no test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import inspect
import types
import unittest

import rule_boundaries
import rule_script  # puts scripts/ on the path
from rule_script import Case, without

import adjust  # noqa: E402
import ending_rules as rules  # noqa: E402
import lifecycle  # noqa: E402

HEAD = "a" * 40
LOCAL, PR_MODE = rules.EndContext(False, "/repo"), rules.EndContext(True, "/repo")
FORGET, SESSIONS, ROWS = ("forget_sessions",), ("sessions",), ("rows",)


def Script(task, **answers):
    return rule_script.Script(task, rules.AttemptOps, **answers)


def task(status="in_progress", attempt=2, **meta):
    return {"id": 7, "type": "task", "status": status, "title": "Make it",
            "meta": {**({"attempt": attempt} if attempt else {}), **meta}}


def part(status="in_progress", attempt=2, **meta):
    """A stage task."""
    return task(status, attempt, **{"stage": "impl", "phase": "reported", **meta})


def session(sid="s1", kind="task", live=True, label="", over=True, name="task-7-2", folder="task-7", revision=0, pid=None, status="idle"):
    return types.SimpleNamespace(
        sid=sid, kind=kind, live=live, ghost=False, label=label, name=name, wtname=folder, attempt=2, recorded=True, revision=revision,
        turn_over=over, stuck=False, status=status, row={"pid": pid}, worktree=lambda root: f"{root}/{folder}", describe=lambda: f"{sid} (the row)")


def by_kind(*found):
    """An answer of `sessions`."""
    return lambda kind=None, attempt=None: [s for s in found if kind in (None, s.kind)]


def row(status="PASS", body="", kind="task", author="worker", rid=5, attempt=2):
    return {"id": rid, "kind": kind, "attempt": attempt, "status": status, "author": author, "body": body}


STOPPED_ROW = row("STOPPED", "Reason: recover\n", author="manager")


class EscalationCheckTest(Case):
    ANSWERS = {"rows": [row()], "sessions": [], "pending_verifier": None, "has_worktree": True, "is_git_worktree": True,
               "current_branch": "worktree-task-7"}
    READS = [("restore_lost_sessions",), ROWS, SESSIONS, ("sessions", "verify", 2)]

    def check(self, t, drop="", **answers):
        ops = Script(t, **{**without(self.ANSWERS, drop), **answers})
        return rules.escalation_check(t, ops), ops.log

    def refusal(self, t, drop="", **answers):
        ops = Script(t, **{**without(self.ANSWERS, drop), **answers})
        text, code = self.refused(lambda: rules.escalation_check(t, ops))
        self.assertEqual(code, 2)
        return text, ops.log

    def test_a_part_that_ended_or_was_left_out_is_refused_before_anything_is_read(self):
        merged = ("stage impl (#7) is merged or waits for its merge: it ran without the new stage, and a stage is never put in front of "
                  "work that already ran")
        for t, text in ((part(stage_state="skipped"), "stage impl (#7) was skipped; there is nothing to put a stage in front of"),
                        (part(abandoned="died"), "stage impl (#7) was abandoned; run.py stage <instance> replace impl puts a new task in "
                                                 "its place first"),
                        (part("done"), merged), (part(merged_at="now"), merged), (part(phase="awaiting_merge"), merged),
                        (part(phase="merged"), merged)):
            with self.subTest(text, meta=t["meta"]):
                self.assertEqual(self.refusal(t, drop=" ".join(self.ANSWERS)), (text, []))

    def test_a_part_that_has_not_started_needs_nothing(self):
        self.assertEqual(self.check(part("open", None, phase=None), drop=" ".join(self.ANSWERS)), (None, []))

    def test_an_open_part_with_an_attempt_is_looked_at(self):
        self.assertEqual(self.check(part("open"))[0], {"attempt": 2, "row": True, "was": "reported"})

    def test_a_part_in_a_round_is_refused(self):
        self.assertEqual(self.refusal(part(round="rebase", round_from=HEAD), drop=" ".join(self.ANSWERS)),
                         ("#7 is in a rebase round (attempt 2); run.py round 7 --cancel ends it", [("restore_lost_sessions",)]))

    def test_a_passing_verdict_is_not_thrown_away(self):
        said = "stage impl (#7) has a passing verdict ({}): the work passed verify, and an escalation would throw it away; run.py close 7"
        failed, passed = row(kind="verify", body="Verdict: verify-failed\n"), row(kind="verify", body="Verdict: test-verified\n")
        for meta, rows, level in (({"verdict": "artifact-verified"}, [row()], "artifact-verified"), ({}, [row(), failed, passed], "test-verified")):
            with self.subTest(level):
                self.assertEqual(self.refusal(part(**meta), drop="sessions pending_verifier has_worktree is_git_worktree current_branch", rows=rows),
                                 (said.format(level), self.READS[:2]))
        self.assertEqual(self.check(part(phase="verifying"), rows=[row(), passed, failed])[0]["was"], "verifying")

    def test_a_busy_session_is_waited_for(self):
        for s in (session(over=False, status="busy"), session(kind="verify")):
            rows = [row()]
            text, log = self.refusal(part(), drop="pending_verifier has_worktree is_git_worktree current_branch", rows=rows, sessions=[s],
                                     idle_and_filed=False)
            self.assertEqual(text, "#7 has a busy session s1 (the row): a stage is not put in front of a session whose turn is not over; "
                                   "wait for its report (run.py record)")
            self.assertEqual(log, [*self.READS[:3], ("idle_and_filed", 2, rows, s)])

    def test_a_session_that_ended_is_idle_and_filed_or_is_kept_does_not_refuse(self):
        self.assertEqual(self.check(part(), sessions=by_kind(session(live=False)))[1], [*self.READS, ("pending_verifier", [row()]), *self.WORKTREE])
        self.assertTrue(self.check(part(), sessions=by_kind(session()), idle_and_filed=True)[0]["row"])
        self.assertTrue(self.check(part(), sessions=by_kind(session(over=False, pid=42)))[0]["row"])  # kept: idle_and_filed is not asked

    WORKTREE = [("has_worktree",), ("is_git_worktree",), ("current_branch", {"required": False})]

    def test_a_verifier_with_no_row_is_waited_for(self):
        said = ("#7: verifier {} has filed no row yet, and stopping it would lose its verdict: wait for it, or run.py record (it salvages a "
                "verdict from the report file)")
        drop = "has_worktree is_git_worktree current_branch"
        lost = session("v", "verify", live=False, label="verify-7-2")
        self.assertEqual(self.refusal(part(), drop=drop, sessions=by_kind(lost))[0], said.format("verify-7-2"))
        for entry in ({"name": "verify-7-2-3", "worktree": "x"}, {"worktree": "verify-7-2-3"}):
            self.assertEqual(self.refusal(part(), drop=drop, pending_verifier=entry)[0], said.format("verify-7-2-3"))
        self.assertTrue(self.check(part(revision=1), sessions=by_kind(lost))[0]["row"])  # it judged the revision before

    def test_an_attempt_with_no_result_is_waited_for(self):
        self.assertEqual(self.refusal(part(), drop="has_worktree is_git_worktree current_branch", rows=[row(attempt=1)])[0],
                         "#7 attempt 2 has no result yet: wait for the worker's report (run.py record)")

    def test_an_attempt_that_stopped_or_died_has_nothing_to_stop(self):
        drop = "has_worktree is_git_worktree current_branch"
        self.assertEqual(self.check(part(phase="stopped"), drop=drop, rows=[row(), STOPPED_ROW]),
                         ({"attempt": 2, "row": False, "was": "stopped"},
                          [*self.READS, ("pending_verifier", [row(), STOPPED_ROW])]))

    def test_at_the_cap_only_a_stop_that_uses_no_attempt_passes(self):
        drop = "has_worktree is_git_worktree current_branch"
        for reason in ("pause", "escalated"):
            stopped = row("STOPPED", f"Reason: {reason}\n", attempt=3)
            self.assertEqual(self.check(part(attempt=3, phase="stopped"), drop=drop, rows=[stopped])[0], {"attempt": 3, "row": False, "was": "stopped"})
        said = ("#7: attempt 3 has already failed and is the last the cap allows (3); a launch after the escalation would be refused, and "
                "`launch --attempt 4` would run without the new stage. The Manager takes the path that works: run.py abandon 7 superseded "
                "--why \"<one line>\", then run.py stage <instance> replace impl, then run.py stage <instance> escalate <type> --before impl "
                "--why \"<one line>\" (it asks no one)")
        for last in (row("STOPPED", "Reason: recover\n", attempt=3), row("DIED", "Reason: pause\n", attempt=3)):
            self.assertEqual(self.refusal(part(attempt=3, phase="stopped"), drop=drop, rows=[last])[0], said)

    def test_a_phase_that_record_has_not_settled_is_refused(self):
        drop = "has_worktree is_git_worktree current_branch"
        for phase, word in (("running", "running"), (None, "none")):
            self.assertEqual(self.refusal(part(phase=phase), drop=drop)[0],
                             f"#7 reads as phase {word}, not reported, verifying or verdict_failed: run.py record settles it first")

    def test_a_reported_verifying_or_failed_attempt_is_stopped(self):
        for phase in ("reported", "verifying", "verdict_failed"):
            self.assertEqual(self.check(part(phase=phase)), ({"attempt": 2, "row": True, "was": phase},
                                                             [*self.READS, ("pending_verifier", [row()]), *self.WORKTREE]))

    def test_work_that_cannot_be_committed_is_refused(self):
        for drop, answers, problem in (
                ("is_git_worktree current_branch", {"has_worktree": False}, "its worktree .claude/worktrees/task-7 is gone"),
                ("current_branch", {"is_git_worktree": False}, ".claude/worktrees/task-7 is a plain folder, not a git worktree"),
                ("", {"current_branch": "other"}, "its worktree is on other, not worktree-task-7"),
                ("", {"current_branch": ""}, "its worktree is on a detached HEAD, not worktree-task-7")):
            with self.subTest(problem):
                self.assertEqual(self.refusal(part(), drop=drop, **answers)[0], f"#7: {problem}, so its WIP cannot be committed; fix that first")


class StopForEscalationTest(Case):
    def stop(self, t, was, sessions, changed="", branch="worktree-task-7"):
        ops = Script(t, sessions=sessions, changed_files=changed, head=HEAD, current_branch=branch, worktree="/repo/task-7", now="NOW")
        rules.stop_for_escalation(t, {"attempt": 2, "row": True, "was": was}, ops)
        return ops.log

    @staticmethod
    def body(sid, files="None", branch="worktree-task-7"):
        return (f"Session: {sid}\nWorktree: /repo/task-7\nBranch: {branch}\nHead: {HEAD}\nStopped: NOW\nReason: escalated\nFiles: {files}")

    NEXT = "run.py launch 7 once the stage that the escalation added is merged and approved"

    def test_the_sessions_stop_then_the_work_is_committed_then_the_row_is_filed_then_the_phase_moves(self):
        worker, verifier, ended = session(), session("v1", "verify"), session("s0", live=False)
        t = part()
        log = self.stop(t, "reported", by_kind(ended, worker, verifier), changed=" M f\n?? new")
        self.assertEqual(log, [
            ("stop_kept", 2, "the stage is escalated: no revision can follow once an upstream is added"), FORGET, SESSIONS,
            ("stop_session", "s1", {"check": False}), ("record_row", worker, 2), ("stop_session", "v1", {"check": False}), ("record_row", verifier, 2),
            FORGET, ("ignore_reports",), ("ignore_scratch",), ("changed_files",),
            ("commit_wip", "WIP task 7 attempt 2: stopped by escalation"), ("head",), ("current_branch", {"required": True}),
            ("sessions", "task", 2), ("worktree",), ("now",), ("add_result", 2, "STOPPED", self.body("s1", " M f\n?? new")), ("carry_thread", 2),
            ("transition", "escalated"),
            ("say", "stopped", f"escalated: WIP committed {HEAD} on worktree-task-7", self.NEXT, {"attempt": 2, "session": "s1"})])
        self.assertEqual(t["meta"]["phase"], "stopped")

    def test_a_clean_worktree_makes_no_commit(self):
        log = self.stop(part(phase="verifying"), "verifying", [], branch="")
        self.assertNotIn("commit_wip", [call[0] for call in log])
        self.assertEqual(log[-4:], [("add_result", 2, "STOPPED", self.body("none", branch="None")), ("carry_thread", 2), ("transition", "escalated"),
                                    ("say", "stopped", f"escalated: worktree clean at {HEAD} on None", self.NEXT, {"attempt": 2, "session": "none"})])

    def test_a_failed_verdict_keeps_its_phase(self):
        t = part(phase="verdict_failed", verdict="verify-failed")
        self.assertEqual([c[0] for c in self.stop(t, "verdict_failed", [])][-3:], ["add_result", "carry_thread", "say"])
        self.assertEqual(t["meta"]["phase"], "verdict_failed")

    def test_with_no_session_row_the_newest_recorded_worker_of_the_attempt_is_named(self):
        entry = lambda sid, kind="task", attempt=2: {"id": sid, "kind": kind, "attempt": attempt}
        t = part(sessions=[entry("a"), entry("b"), entry("v", "verify"), entry("c", attempt=1), entry(None)])
        self.assertEqual(self.stop(t, "reported", [])[-1][-1], {"attempt": 2, "session": "b"})


class EndAttemptTest(Case):
    ANSWERS = {"sessions": [], "rows": [], "cost": (None, None), "drop_verifier_folders": [], "task_folders": []}
    CLEAN = [("drop_mailbox",), ("drop_verifier_folders",), ("drop_scratch",), ("drop_proof",), ("drop_ci_refs",), SESSIONS, ("task_folders",)]
    KEPT = "worktrees kept: none; list them in the report for the operator to remove"

    def end(self, t, ctx=LOCAL, outcome="abandoned", drop="", **answers):
        ops = Script(t, **{**without(self.ANSWERS, drop), **answers})
        return rules.end_attempt(t, "died", "it hung", ctx, ops, outcome), ops.log

    @staticmethod
    def written(cost=()):
        return ("edit_args", ['abandoned="died"', 'abandoned_why="it hung"', 'phase="abandoned"', *cost], ())

    def test_sessions_stop_before_the_abandoned_write_and_the_clean_up_comes_last(self):
        worker, verifier = session(folder="task-7-old"), session("v1", "verify")
        t = task(phase="running")
        said, log = self.end(t, sessions=by_kind(worker, verifier, session("s0", live=False), session("v0", "verify", live=False)))
        self.assertEqual(log, [
            ("withdraw_hold", "the attempt was abandoned"), ("sessions", "task"), ("stop_session", "s1"),
            ("add_result", 2, "ABANDONED", "Session: s1\nWorktree: /repo/task-7-old\nAbandoned: died\nWhy: it hung"),
            ("sessions", "verify"), ("record_row", verifier, 2), ("stop_session", "v1"), ("stop_kept", 2, "the task is abandoned"), ROWS,
            FORGET, ("cost", "abandoned"), self.written(), *self.CLEAN])
        self.assertEqual(said, (2, "worktrees kept: task-7, task-7-old; list them in the report for the operator to remove"))
        self.assertEqual(t["meta"]["phase"], "abandoned")

    def test_a_task_with_no_attempt_reads_no_rows(self):
        said, log = self.end(task(attempt=None), drop="rows")
        self.assertEqual(said, (None, self.KEPT))
        self.assertNotIn(ROWS, log)

    def test_the_cost_is_measured_once_and_the_sessions_with_their_usage_are_a_write_of_their_own(self):
        _, log = self.end(task(), outcome="dropped", cost=({"tokens": 1}, [{"id": "s1"}]))
        at = log.index(("cost", "dropped"))
        self.assertEqual(log[at + 1:at + 4], [self.written(['cost={"tokens": 1}']), ("edit_meta", {"sessions": [{"id": "s1"}]}), ("drop_mailbox",)])
        _, log = self.end(task(cost={"tokens": 9}), drop="cost")
        self.assertEqual(log[log.index(FORGET) + 1:], [self.written(), *self.CLEAN])

    def test_an_open_thread_is_carried_and_a_parked_asker_gets_the_row_that_ends_its_attempt(self):
        ask = row("OPEN", "Question: which?\n", "ask")
        ended = ("add_result", 2, "ABANDONED", "Worktree: /repo/task-7\nAbandoned: died\nWhy: it hung")
        _, log = self.end(task(), rows=[ask], worktree="/repo/task-7")
        self.assertEqual(log[4:9], [ROWS, ("worktree",), ended, ("carry_thread", 2), FORGET])
        settled = row("OPEN", "Question: which?\nBlocking: no\n", "ask")
        for rows in ([ask, row()], [settled]):
            _, log = self.end(task(), rows=rows)
            self.assertEqual(log[4:7], [ROWS, ("carry_thread", 2), FORGET])

    def test_the_gate_goes_before_the_abandoned_write(self):
        gated = {"gates": {"merge": {"label": "PR #3"}}}
        waiting = {"phase": "awaiting_merge", "verdict_ref": HEAD}
        for meta in (gated, waiting):
            with self.subTest(meta):
                _, log = self.end(task(**meta))
                self.assertEqual(log[4:8], [ROWS, ("clear_gate",), FORGET, ("cost", "abandoned")])
        self.assertNotIn(("clear_gate",), self.end(task())[1])

    def test_a_closed_branch_or_an_open_request_is_named(self):
        waiting = {"phase": "awaiting_merge", "verdict_ref": HEAD}
        request = "; request PR #3 stays open{}, close it on the host by hand"
        branch = "; branch worktree-task-7 at aaaaaaa is not merged and stays"
        for ctx, meta, tail in ((LOCAL, {}, ""), (LOCAL, waiting, branch), (LOCAL, {"pr": 3, **waiting}, branch), (PR_MODE, waiting, branch),
                                (PR_MODE, {"pr": "3"}, request.format("")), (PR_MODE, {"pr": 3, **waiting}, request.format(" and record no longer follows it"))):
            with self.subTest(ctx=ctx, meta=meta):
                label = {"request_label": lambda number: f"PR #{number}"} if "request" in tail else {}
                self.assertEqual(self.end(task(**meta), ctx, **label)[0], (2, self.KEPT + tail))

    def test_a_removed_verifier_folder_is_not_kept(self):
        said, _ = self.end(task(), sessions=by_kind(session("v1", "verify", live=False, folder="verify-7-2")),
                           drop_verifier_folders=["verify-7-2"], task_folders=["task-7", "verify-7-2", "verify-7-1"])
        self.assertEqual(said[1], "worktrees kept: task-7, verify-7-1; list them in the report for the operator to remove")

    def test_a_phase_that_abandon_cannot_leave_stops_before_any_session_does(self):
        ops = Script(task(phase="merged"))
        with self.assertRaises(lifecycle.TransitionError):
            rules.end_attempt(ops.task, "died", "x", LOCAL, ops)
        self.assertEqual(ops.log, [])


class AbandonTest(Case):
    def test_a_reason_is_needed(self):
        for why in (None, "", "  "):
            self.assertEqual(self.refused(lambda: rules.abandon_why(why, "stuck")),
                             ('abandon needs --why "<one line: what happened and why the task is dropped>" besides the reason code stuck; '
                              "the codes are died, tool-error, stuck, failed, scope-wrong, superseded, operator", 2))
        self.assertEqual(rules.abandon_why(" it hung ", "stuck"), "it hung")

    def test_only_a_task_in_progress_that_is_not_merged_is_abandoned(self):
        for t, said in ((task("open"), '#7 is not in progress; run.py drop 7 --why "<one line>" retires a task that will not be done'),
                        (task("done"), "#7 is not in progress"),
                        (task(phase="merged"), "#7 is merged and not yet done; run.py record finishes it")):
            with self.subTest(said):
                ops = Script(t)
                self.assertEqual(self.refused(lambda: rules.abandon(t, "died", "x", LOCAL, ops)), (said, 2))
                self.assertEqual(ops.log, [])

    def test_the_line_and_the_orphan_of_a_stage(self):
        said = ("say", "abandoned", f"(died: it hung): {EndAttemptTest.KEPT}", {"attempt": 2})
        for note, more in ((None, []), (("the detail", "the next step"), [("say", "stage-orphaned", "the detail", "the next step")])):
            ops = Script(task(), **EndAttemptTest.ANSWERS, orphan_note=note)
            rules.abandon(ops.task, "died", "it hung", LOCAL, ops)
            self.assertEqual(ops.log[:2], [("restore_lost_sessions",), ("withdraw_hold", "the attempt was abandoned")])
            self.assertEqual(ops.log[-2 - len(more):], [said, ("orphan_note",), *more])


class DropTest(Case):
    def test_a_reason_is_needed(self):
        for why in (None, " "):
            self.assertEqual(self.refused(lambda: rules.drop_why(why)), ('drop needs --why "<one line: why the task will not be done>"', 2))
        self.assertEqual(rules.drop_why(" no need "), "no need")

    def test_what_cannot_be_dropped(self):
        stage = {**task("open", None, stage="impl"), "parent": 3}
        derived = "#7 is a {}: its status is derived, so it cannot be dropped"
        for t, said in ((task("done"), "#7 is done; tg reopen 7 first if it must be dropped"),
                        (task(phase="merged"), "#7 is merged and not yet done; run.py record finishes it"),
                        (stage, "#7 is stage impl of workflow instance #3; a stage cannot be dropped alone: re-plan the instance (run.py stage 3 "
                                'replace impl, or run.py stage 3 cancel --why "<one line>")'),
                        ({**task("open"), "type": "milestone"}, derived.format("milestone")), ({**task("open"), "parts": [8]}, derived.format("summary"))):
            with self.subTest(said):
                ops = Script(t)
                self.assertEqual(self.refused(lambda: rules.drop(t, "x", LOCAL, ops)), (said, 2))
                self.assertEqual(ops.log, [])

    def test_a_stage_that_left_its_instance_and_a_task_with_a_parent_are_dropped(self):
        for t in ({**task("open", None, stage="impl"), "parent": None}, {**task("open", None), "parent": 3}):
            ops = Script(t)
            rules.drop(t, "no need", LOCAL, ops)
            self.assertEqual(ops.log, [("drop_task", "no need"), ("say", "dropped", "(no need)", {"attempt": None})])

    def test_taskgraph_takes_the_drop_before_a_session_stops(self):
        ops = Script(task(), **EndAttemptTest.ANSWERS)
        rules.drop(ops.task, "no need", LOCAL, ops)
        self.assertEqual(ops.log[:3], [("restore_lost_sessions",), ("drop_task", "no need"), ("withdraw_hold", "the attempt was abandoned")])
        self.assertIn(("cost", "dropped"), ops.log)
        self.assertIn(("edit_args", ['abandoned="operator"', 'abandoned_why="no need"', 'phase="abandoned"'], ()), ops.log)
        self.assertEqual(ops.log[-1], ("say", "dropped", f"(no need): {EndAttemptTest.KEPT}", {"attempt": 2}))

    def test_a_refused_drop_leaves_the_sessions(self):
        ops = Script(task(), drop_task=lifecycle.Refused("no"))
        self.refused(lambda: rules.drop(ops.task, "no need", LOCAL, ops))
        self.assertEqual(ops.log, [("restore_lost_sessions",), ("drop_task", "no need")])

    def test_a_dropped_task_is_refused_unless_its_drop_stopped_halfway(self):
        for t in (task("dropped", abandoned="operator"), task("dropped", None)):
            ops = Script(t, sessions=[session(live=False)])
            self.assertEqual(self.refused(lambda: rules.drop(t, "x", LOCAL, ops)), ("#7 is dropped already; tg reopen 7 brings it back", 2))
        for t, sessions in ((task("dropped"), []), (task("dropped", abandoned="operator"), by_kind(session()))):
            ops = Script(t, **{**EndAttemptTest.ANSWERS, "sessions": sessions})
            rules.drop(t, "no need", LOCAL, ops)
            self.assertEqual(ops.log[:3], [SESSIONS, ("restore_lost_sessions",), ("withdraw_hold", "the attempt was abandoned")])
            self.assertIn(("cost", "dropped"), ops.log)
            kept = EndAttemptTest.KEPT.replace("none", "task-7") if sessions else EndAttemptTest.KEPT
            self.assertEqual(ops.log[-1], ("say", "dropped", f"(no need): {kept}", {"attempt": 2}))

    def test_taskgraph_s_refusal_is_read_from_its_error(self):
        self.assertEqual(rules.needed_by_others(7, "tg apply failed: error: #7 is needed by #8"), "#7 is needed by #8")
        self.assertEqual(rules.needed_by_others(7, "#7 is needed by #8"), "#7 is needed by #8")
        self.assertIsNone(rules.needed_by_others(7, "tg apply failed: error: #70 is needed by #8"))


class CleanupTest(Case):
    NAMES = ["verify-7-2"]

    def state(self, t=None, sessions=(), known=(7,)):
        answers = {**({} if t is None else {"read_task": t}), **({"sessions_of": list(sessions)} if isinstance(t, dict) else {})}
        ops = rule_script.Script({}, rules.CleanupOps, **answers)
        return rules.scratch_state(7, set(known), ops)

    def test_the_state_behind_a_folder(self):
        ghost = types.SimpleNamespace(live=True, ghost=True)
        for want, t, sessions in (("running", task("done"), [session()]), ("done", task("done"), [ghost, session(live=False)]),
                                  ("abandoned", task(abandoned="died"), []), ("done", task(phase="merged"), []), ("dropped", task("dropped"), []),
                                  ("waiting", task(phase="awaiting_merge"), []), ("running", task(), [])):
            with self.subTest(want, t=t):
                self.assertEqual(self.state(t, sessions), (want, None))
        self.assertEqual(self.state(known=(8,)), ("unknown", None))
        self.assertEqual(self.state(lifecycle.Refused("tg show 7 failed\nmore")), ("failed", "tg show 7 failed"))

    def clean(self, t=None, older_than=None, apply=False, names=NAMES, stats=(100, 1000.0), known=(7,), **answers):
        given = {"scratch_folders": names, **({"known_tasks": set(known), "folder_stats": stats} if names else {}), **answers}
        if t is not None:
            given.update(read_task=t, sessions_of=[])
        ops = rule_script.Script({}, rules.CleanupOps, **given)
        rules.cleanup_scratch(True, older_than, apply, lambda n: f"{n} B", ops)
        return ops.log

    TOTAL = "{} B would be removed; rerun with --apply to remove them"
    READS = [FORGET, ("scratch_folders",), ("known_tasks",), ("folder_stats", "verify-7-2")]

    def test_what_it_needs(self):
        ops = rule_script.Script({}, rules.CleanupOps)
        self.assertEqual(self.refused(lambda: rules.cleanup_scratch(False, None, False, str, ops)), ("cleanup needs --scratch: the only thing it cleans", 2))
        self.assertEqual(self.refused(lambda: rules.cleanup_scratch(True, -1, False, str, ops)), ("--older-than takes a number of days, 0 or more", 2))
        self.assertEqual(ops.log, [])

    def test_nothing_there(self):
        self.assertEqual(self.clean(names=[]), [FORGET, ("scratch_folders",), ("say", "scratch", self.TOTAL.format(0))])
        self.assertEqual(self.clean(stats=None), [*self.READS, ("say", "scratch", self.TOTAL.format(0))])

    def test_a_folder_of_a_finished_task_is_listed_or_removed(self):
        for t, state in ((task("done"), "done"), (task(abandoned="died"), "abandoned"), (task("dropped"), "dropped")):
            self.assertEqual(self.clean(t), [*self.READS, ("read_task", 7), ("sessions_of", 7),
                                             ("say", "scratch", f"verify-7-2 (100 B): would remove ({state})", {"task": 7}),
                                             ("say", "scratch", self.TOTAL.format(100))])
        self.assertEqual(self.clean(task("done"), apply=True, remove_scratch=90)[-2:],
                         [("remove_scratch", 7, "verify-7-2"), ("say", "scratch", "90 B removed")])

    def test_the_sizes_add_up(self):
        self.assertEqual(self.clean(task("done"), names=["verify-7-1", "verify-7-2"])[-1], ("say", "scratch", self.TOTAL.format(200)))
        self.assertEqual(self.clean(task("done"), names=["verify-7-1", "verify-7-2"], apply=True, remove_scratch=90)[-1], ("say", "scratch", "180 B removed"))

    def test_a_folder_of_a_running_waiting_or_unreadable_task_is_kept(self):
        for t, why in ((task(), "task running"), (task(phase="awaiting_merge"), "task waiting")):
            self.assertEqual(self.clean(t)[-2:], [("say", "scratch", f"verify-7-2 (100 B): kept, {why}", {"task": 7}), ("say", "scratch", self.TOTAL.format(0))])
        self.assertEqual(self.clean(known=(8,))[-2][2], "verify-7-2 (100 B): kept, task unknown")
        failed = self.clean(read_task=lifecycle.Refused("no store"), older_than=0, clock=10.0 ** 9)
        self.assertEqual(failed[-2:], [("say", "scratch", "verify-7-2 (100 B): kept, tg failed: no store", {"task": 7}), ("say", "scratch", self.TOTAL.format(0))])

    def test_an_old_folder_goes_unless_its_task_runs(self):
        day = 86400
        waiting = task(phase="awaiting_merge")
        self.assertEqual(self.clean(waiting, older_than=1.5, clock=1000.0 + 1.5 * day)[-2][2], "verify-7-2 (100 B): would remove (older than 1.5 days, task waiting)")
        self.assertEqual(self.clean(waiting, older_than=1.5, clock=999.0 + 1.5 * day)[-2][2], "verify-7-2 (100 B): kept, task waiting")
        self.assertEqual(self.clean(task(), older_than=0, clock=1e9)[-2][2], "verify-7-2 (100 B): kept, task running")


class BoundaryTest(unittest.TestCase):
    def test_the_rule_module_imports_nothing_that_reaches_outside_takes_no_run_and_is_not_long(self):
        for node in ast.walk(rule_boundaries.tree("ending_rules")):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            self.assertFalse(set(names) & rule_boundaries.OUTSIDE, names)
            if isinstance(node, ast.FunctionDef):
                self.assertNotIn("run", [arg.arg for arg in node.args.args + node.args.kwonlyargs], f"{node.name} takes run")
        with open(rules.__file__) as fh:
            self.assertLessEqual(sum(1 for _ in fh), 900)

    def test_the_shells_have_the_methods_of_the_protocols_with_their_signatures(self):
        def parameters(function):
            return [(p.name, p.kind, p.default) for p in inspect.signature(function).parameters.values()]
        for shell, protocol in ((adjust.AttemptShell, rules.AttemptOps), (adjust.CleanupShell, rules.CleanupOps)):
            declared, own = rule_script.methods(protocol), {n for n in vars(shell) if not n.startswith("_")}
            self.assertEqual(own - set(declared), set())
            for name in declared:
                with self.subTest(shell=shell.__name__, name=name):
                    self.assertEqual(parameters(getattr(shell, name)), parameters(declared[name]))

    def test_only_listed_shell_methods_print(self):
        for shell, listed in (("AttemptShell", SHELL_PRINTS), ("CleanupShell", {"remove_scratch"})):
            found = [m for m in rule_boundaries.shell_methods(shell, inherited=False) if m.name != "say"]
            self.assertFalse([m.name for m in found if rule_boundaries.emits(m)])
            self.assertEqual(rule_boundaries.printing_methods(found), listed)


# helpers outside this family that decide and print, each behind one method that calls it unchanged
SHELL_PRINTS = {"cost", "drop_ci_refs", "drop_scratch", "drop_verifier_folders", "restore_lost_sessions", "stop_kept", "withdraw_hold"}


if __name__ == "__main__":
    unittest.main()
