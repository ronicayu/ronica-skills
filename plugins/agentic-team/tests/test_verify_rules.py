"""The rules of verify and revise (scripts/verify_rules.py), with scripted answers in place of git, the code host, claude
and Taskgraph: no test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import copy
import inspect
import os
import re
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rule_boundaries  # noqa: E402
import rule_script  # noqa: E402
sys.path.insert(0, SCRIPTS)

import delivery_rules  # noqa: E402
import host as codehost  # noqa: E402
import lifecycle  # noqa: E402
import request_rules  # noqa: E402
import verify_rules as rules  # noqa: E402
import task_facts  # noqa: E402
import verifying  # noqa: E402

HEAD, OTHER, FULL = "a" * 40, "b" * 40, "c" * 40


OPS = rule_script.methods(rules.VerifyOps)


def Script(task, protocol=rules.VerifyOps, **answers):
    return rule_script.Script(task, protocol, **answers)


class Case(rule_script.Case):
    def stubbed(self, **functions):
        """Replace rules of the module for this case, to test a rule that calls them by itself."""
        for name, function in functions.items():
            self.addCleanup(setattr, rules, name, getattr(rules, name))
            setattr(rules, name, function)


def answers(*values):
    """An answer that gives `values` one after the other."""
    left = iter(values)
    return lambda *args, **kw: next(left)


def context(**more):
    base = dict(pr_mode=True, json=False, remote="origin", ci_ref_prefix="ci/", seat="task", seat_wait_minutes=5,
                keep_sessions_minutes=60, verifier_by_tier=False, skill=os.path.join(".claude", "SKILL.md"),
                skill_name=".claude/SKILL.md", verify_worktree=re.compile(r"^verify-(\d+)-(\d+)(?:-(\d+))?$"), no_premise="none:",
                unlabelled_failure=lambda row: row.get("unlabelled"), unlabelled_next=lambda tid, problem: f"again {tid}: {problem}",
                verdict_of=lambda row: row.get("verdict"))
    return rules.VerifyContext(**{**base, **more})


def task(attempt=2, **meta):
    return {"id": 1, "status": "in_progress", "title": "Make it", "meta": {"attempt": attempt, **meta}}


def args(**more):
    return types.SimpleNamespace(**{"ref": None, "model": None, "effort": None, "dry_run": False, "ci_ref": False, "again": False,
                                    "result": None, **more})


def session(sid="v1", live=False, state="done", row=None, label="verify-1-2", wtname="verify-1-2", cwd="/w", turn_over=True,
            status="idle", **more):
    return types.SimpleNamespace(sid=sid, live=live, state=state, row=row or {}, label=label, wtname=wtname, cwd=cwd,
                                 turn_over=turn_over, status=status, stuck=False, kind="verify", recorded=True, attempt=2,
                                 revision=0, describe=lambda: f"{sid} (s)", **more)


def vrow(rid=8, verdict="verify-failed", author="verify-1-2", **more):
    return {"id": rid, "kind": "verify", "attempt": 2, "author": author, "verdict": verdict, "status": "ISSUES", "body": "", **more}


def worker(head=HEAD, rid=4, **more):
    return {"id": rid, "kind": "task", "attempt": 2, "status": "PASS", "body": f"Head: {head}\n" if head else "", **more}


def entry(name="verify-1-2", worktree="verify-1-2", sid="v1", kind="verify", **more):
    return {"id": sid, "kind": kind, "attempt": 2, "name": name, "worktree": worktree, "sessionId": "full", **more}


def said(event, detail, next=..., attempt=2, session=None):
    kw = {"attempt": attempt, **({"session": session} if session else {})}
    return ("say", event, detail, *([] if next is ... else [next]), *([kw] if attempt is not None else []))


REMOTE = request_rules.RemoteHead(True, "", "")


class ModeTest(Case):
    def test_session_unless_a_ci_workflow_is_named_in_pr_mode(self):
        self.assertEqual(rules.verify_mode(task(), False), "session")
        self.assertEqual(rules.verify_mode(task(verify_mode="session"), False), "session")
        self.assertEqual(rules.verify_mode(task(verify_mode="ci:test"), True), "ci:test")

    def test_refusals(self):
        for value in ("ci:", "ci:  ", "other", 3):
            self.assertEqual(self.refused(lambda: rules.verify_mode(task(verify_mode=value), True))[0],
                             f'#1 verify_mode must be "session" or "ci:<workflow>" (GitLab: "ci:pipeline" or "ci:<job>"), not {value}')
        self.assertEqual(self.refused(lambda: rules.verify_mode(task(verify_mode="ci:t"), False))[0],
                         'verify_mode=ci needs merge.mode = "pr"; the run must be on a pushed branch')


class BaseTest(Case):
    def base(self, t, **given):
        ops = Script(t, **given)
        return rules.verify_base(t, ops, HEAD), ops.log

    def test_the_target_commit_of_a_round(self):
        t = task(round_from=1, round_onto="o1", base="b1")
        self.assertEqual(self.base(t, is_ancestor=True, commit_of="O"),
                         (("O", "the round's target commit"), [("is_ancestor", "o1", HEAD), ("commit_of", "o1")]))

    def test_the_base_of_the_task_when_the_round_target_is_no_ancestor(self):
        for t, before in ((task(round_from=1, round_onto="o1", base="b1"), [("is_ancestor", "o1", HEAD)]),
                          (task(round_onto="o1", base="b1"), []), (task(round_from=1, base="b1"), [])):
            out, log = self.base(t, is_ancestor=answers(*([False] if before else []), True), commit_of="B")
            self.assertEqual(out, ("B", "the task's base meta"))
            self.assertEqual(log, before + [("is_ancestor", "b1", HEAD), ("commit_of", "b1")])

    def test_the_merge_base_with_the_target(self):
        out, log = self.base(task(base="b1"), is_ancestor=False, target_ref="origin/main", merge_base="M")
        self.assertEqual(out, ("M", "merge base with origin/main"))
        self.assertEqual(log[1:], [("target_ref",), ("merge_base", HEAD, "origin/main")])
        self.assertEqual(self.base(task(), target_ref="t", merge_base=None)[0],
                         (None, f"no base meta is an ancestor of {HEAD[:7]}, and it has no merge base with t"))

    def test_a_target_that_cannot_be_fetched(self):
        self.assertEqual(self.base(task(), target_ref=lifecycle.Refused("down"))[0],
                         (None, "the target branch could not be fetched: down"))


class SkillTest(Case):
    def skill(self, ref, **given):
        ops = Script(task(), **given)
        return rules.verify_skill(context(), ops, ref), ops.log

    def test_the_commit_then_the_checkout_then_none(self):
        self.assertEqual(self.skill(HEAD, commit_has=True),
                         (("head", ".claude/SKILL.md"), [("commit_has", HEAD, ".claude/SKILL.md")]))
        root = ("main_checkout_file", os.path.join(".claude", "SKILL.md"))
        self.assertEqual(self.skill(HEAD, commit_has=False, main_checkout_file="/r/S")[0], ("root", "/r/S"))
        self.assertEqual(self.skill("sum", main_checkout_file=None), ((None, ""), [root]))


class CiRefTest(Case):
    def test_the_refs_and_the_one_of_a_head(self):
        a, b = {"ref": "r1", "head": HEAD, "attempt": 2}, {"ref": "r2", "head": HEAD, "attempt": 2}
        t = task(ci_refs=[a, "x", {"ref": ""}, b])
        self.assertEqual(rules.ci_refs(t), [a, b])
        self.assertEqual(rules.ci_refs(task(ci_refs="x")), [])
        self.assertEqual(rules.ci_ref_for(t, 2, HEAD), b)
        self.assertIsNone(rules.ci_ref_for(t, 1, HEAD))
        self.assertIsNone(rules.ci_ref_for(t, 2, OTHER))

    def test_a_ci_ref_is_wanted_by_the_flag_or_an_earlier_one_of_the_attempt(self):
        t = task(ci_refs=[{"ref": "r", "attempt": 2}])
        self.assertTrue(rules.wants_ci_ref(args(ci_ref=True), task(), 2, "sum"))
        self.assertTrue(rules.wants_ci_ref(args(), t, 2, HEAD))
        self.assertFalse(rules.wants_ci_ref(args(), t, 1, HEAD))
        self.assertFalse(rules.wants_ci_ref(args(), t, 2, "sum"))

    def test_what_a_ci_ref_needs(self):
        def refusal(ctx, ref, **given):
            return self.refused(lambda: rules.refuse_ci_ref(ctx, Script(task(), **given), ref))[0]
        self.assertEqual(refusal(context(pr_mode=False), HEAD), '--ci-ref needs merge.mode = "pr": CI runs on a branch pushed to merge.remote')
        self.assertEqual(refusal(context(), "sum"), "--ci-ref pushes a commit; the output under review is sum")
        self.assertEqual(refusal(context(), HEAD, verify_kind="schema"),
                         "--ci-ref is for a code task: a CI run gives at most test-verified, which does not close a schema task")
        rules.refuse_ci_ref(context(), Script(task(), verify_kind="code"), HEAD)

    ENTRY = {"ref": "ci/1-2", "head": HEAD, "attempt": 2}

    def push(self, t=None, dry_run=False, **given):
        t = t or task()
        ops = Script(t, **{"request_branch": "req", "target": "main", **given})
        return rules.push_ci_ref(t, context(), ops, 2, HEAD, dry_run), t, ops.log

    NAMES = [("request_branch",), ("target",)]

    def test_a_push_records_the_ref(self):
        old = {"ref": "ci/1-2", "head": OTHER, "attempt": 2}
        kept = {"ref": "ci/1-1", "head": OTHER, "attempt": 1}
        out, t, log = self.push(task(ci_refs=[kept, old]), remote_head=request_rules.RemoteHead(True, OTHER, ""),
                                push_commit=(True, ""))
        self.assertEqual(out, self.ENTRY)
        self.assertEqual(log, self.NAMES + [("remote_head", "ci/1-2"), ("push_commit", HEAD, "ci/1-2", OTHER),
                                            ("write", {"ci_refs": [kept, self.ENTRY]}), said(
            "ci-ref", f"{HEAD[:7]} on origin/ci/1-2; not the request's branch; a passing close or abandon deletes it")])

    def test_a_ref_that_holds_the_head_is_not_pushed_again(self):
        out, t, log = self.push(remote_head=request_rules.RemoteHead(True, HEAD, ""))
        self.assertEqual(log[-1], said("ci-ref", f"{HEAD[:7]} on origin/ci/1-2 (already there); not the request's branch; a "
                                                 "passing close or abandon deletes it"))

    def test_a_dry_run_records_the_ref_in_the_task_only(self):
        out, t, log = self.push(task(), dry_run=True)
        self.assertEqual((out, t["meta"]["ci_refs"], log), (self.ENTRY, [self.ENTRY], self.NAMES))

    def test_refusals(self):
        for name in ("request_branch", "target"):
            self.assertEqual(self.refused(lambda: self.push(**{name: "ci/1-2"}))[0],
                             "the CI ref ci/1-2 would be the request's branch or its target; change [verify] ci_ref_prefix")
        self.assertEqual(self.refused(lambda: self.push(remote_head=request_rules.RemoteHead(False, "", "no net"))),
                         ("git ls-remote origin failed: no net", 1))
        self.assertEqual(self.refused(lambda: self.push(remote_head=REMOTE, push_commit=(False, "rejected"))),
                         (f"push of {HEAD[:7]} to origin/ci/1-2 failed: rejected; fix the cause, then run.py verify 1 --again "
                          "--ci-ref", 1))

    def drop(self, t, **given):
        ops = Script(t, **given)
        rules.drop_ci_refs(t, context(), ops)
        return ops.log

    def test_no_ref_is_nothing_to_delete(self):
        self.assertEqual(self.drop(task()), [])

    def test_deleted_refs_leave_the_meta(self):
        t = task(ci_refs=[{"ref": "a", "attempt": 1}, {"ref": "b", "attempt": 2}])
        self.assertEqual(self.drop(t, delete_branch=(True, "")), [
            ("delete_branch", "a"), ("delete_branch", "b"), ("write", {"unset": ("ci_refs",)}),
            said("ci-ref-deleted", "origin/a, origin/b")])

    def test_a_ref_that_cannot_be_deleted_stays_with_a_warning(self):
        kept = {"ref": "a", "attempt": 1}
        warn = said("warn", "CI ref origin/a not deleted: boom", "git push origin --delete refs/heads/a", attempt=1)
        for seen in (request_rules.RemoteHead(False, "", ""), request_rules.RemoteHead(True, HEAD, "")):
            for failure in ((False, "boom"), codehost.HostError("boom")):
                t = task(ci_refs=[kept])
                self.assertEqual(self.drop(t, delete_branch=failure, remote_head=seen),
                                 [("delete_branch", "a"), ("remote_head", "a"), warn, ("write", {"ci_refs": [kept]})])

    def test_a_ref_that_is_gone_counts_as_deleted(self):
        t = task(ci_refs=[{"ref": "a"}])
        self.assertEqual(self.drop(t, delete_branch=(False, "404"), remote_head=REMOTE)[2:],
                         [("write", {"unset": ("ci_refs",)}), said("ci-ref-deleted", "origin/a")])


def ci_run(status="success", rid=5, attempt=1):
    return types.SimpleNamespace(status=status, id=rid, attempt=attempt, raw=status.upper(), url="u")


class CiResultTest(Case):
    def target(self, t, rows, ctx=None, **given):
        ops = Script(t, **given)
        return rules.ci_target(t, ctx or context(), ops, rows)

    def test_the_branch_head_and_name_of_a_ci_task_with_a_pass(self):
        t = task(verify_mode="ci:t", pushed=HEAD)
        self.assertEqual(self.target(t, [worker(HEAD[:10])], request_branch="b"), ("b", HEAD, "t"))

    def test_none_when_any_of_it_is_missing(self):
        good = dict(verify_mode="ci:t", pushed=HEAD)
        for meta, rows, ctx in (({**good, "verify_mode": "session"}, [worker()], None), (good, [worker()], context(pr_mode=False)),
                                ({"verify_mode": "ci:t"}, [worker()], None), (good, [], None), (good, [worker(status="ISSUES")], None),
                                (good, [worker("sum")], None), (good, [worker(OTHER)], None), (good, [worker(None)], None)):
            self.assertIsNone(self.target(task(**meta), rows, ctx), (meta, rows))

    def evaluate(self, runs, known=(), **given):
        ops = Script(task(), **given)
        return rules.ci_evaluate(task(), context(), ops, list(known), 2, "t", HEAD, "br", runs), ops.log

    def test_a_pending_run_files_nothing(self):
        self.assertEqual(self.evaluate([ci_run("pending")]), (None, [said("ci-pending", "run 5 PENDING u")]))

    def test_a_run_with_a_row_is_not_filed_again(self):
        row = vrow(author="ci", body="Run: 5/1 u\n")
        self.assertEqual(self.evaluate([ci_run()], [row]), ([row], []))

    def test_each_result_of_a_run(self):
        for status, level, state in (("success", "test-verified", "PASS"), ("failure", "verify-failed", "ISSUES"),
                                     ("cancelled", "verify-blocked", "BLOCKED")):
            others = [vrow(author="x", body="Run: 5/1 u\n"), vrow(author="ci", body="Run: 4/1 u\n"), vrow(author="ci", body=None)]
            out, log = self.evaluate([ci_run(status)], others, add_row={}, rows=["new"])
            body = f"Verdict: {level}\nWorkflow: t\nRun: 5/1 u\nHead: {HEAD}\nBranch: origin/br\nConclusion: {status.upper()}\n"
            self.assertEqual((out, log), (["new"], [("add_row", "verify", 2, "ci", state, body), ("rows",)]))

    def emitted(self, row, kind="code", **given):
        ops = Script(task(), **given)
        rules.emit_verified(task(), context(), ops, 2, row, kind)
        return ops.log

    def test_the_next_step_of_a_verdict(self):
        def line(row, kind="code", **given):
            log = self.emitted(row, kind, **given)
            self.assertEqual(log[-1], ("escalation_hint", 2, row))
            return log[-2][3]
        ci = lambda level: vrow(9, level, "ci")
        self.assertEqual(line(ci("test-verified")), "run run.py close 1")
        self.assertEqual(line(ci("verify-failed"), retry_next="R"), "run run.py close 1 (records verify-failed), then R")
        self.assertEqual(line(ci("verify-blocked")), "run.py verify 1 --again")
        self.assertEqual(line(vrow(9, "verify-failed", "v")), "run run.py close 1")
        self.assertEqual(line(vrow(9, "verify-blocked", "v")), "run run.py close 1")
        self.assertEqual(line({**ci("verify-failed"), "unlabelled": "no line"}), "again 1: no line")
        self.assertEqual(line(ci("test-verified"), "schema"),
                         "run run.py close 1 (records test-verified; it does not close a schema task)")
        self.assertEqual(self.emitted(ci("test-verified"))[0][2], "Verdict test-verified by ci (result #9)")


class VerifyCiTest(Case):
    def verify(self, a=None, t=None, rows=None, row=None, drop="", **given):
        t = t or task()
        row = row or worker()
        base = {"refuse_unless_running": 2, "worker_for": (rows or [row], row), "branch_at": ("br", HEAD),
                "publish": self.published(t), "runs": [], "dispatch": (True, "")}
        ops = Script(t, **rule_script.without({**base, **given}, drop))
        rules.verify_ci(t, context(), ops, a or args(), "t")
        return ops.log

    def published(self, t):
        def publish(branch, head):
            t["meta"].update(pushed=FULL, pr_branch="pr")
            return True
        return publish

    def test_the_branch_is_published_and_the_run_dispatched(self):
        row = worker()
        self.assertEqual(self.verify(row=row), [
            ("refuse_unless_running",), ("worker_for", 2, None), ("branch_at", 2, row, HEAD), ("publish", "br", HEAD),
            ("transition", "verify"), ("runs", "pr", FULL, "t"), ("dispatch", "pr", "t"),
            said("ci-dispatched", f"t on pr at {FULL[:7]}", "run.py record")])

    def test_a_dispatch_that_does_not_work(self):
        self.assertEqual(self.verify(dispatch=(False, "no manual trigger"))[-1], said(
            "ci-waiting", f"no run for {FULL[:7]} yet; t has no manual trigger, the push or the request starts it", "run.py record"))
        self.assertEqual(self.verify(dispatch=(False, "403"))[-1], said(
            "ci-waiting", f"no run for {FULL[:7]} yet; dispatch failed: 403", "fix it, then run.py verify 1 --again"))

    def test_a_publish_that_stops_ends_the_command(self):
        self.assertEqual(self.verify(publish=False, drop="dispatch runs")[-1][0], "publish")

    def test_a_run_that_exists_is_judged(self):
        ci = vrow(9, "test-verified", "ci", body="Run: 5/1\n")
        for rows_after, calls in (([ci], ["verify_kind", "say", "escalation_hint"]), (None, [])):
            self.stubbed(ci_evaluate=lambda *a: rows_after)
            log = self.verify(runs=[ci_run()], **({"verify_kind": "code"} if rows_after else {}), drop="dispatch")
            self.assertEqual([c[0] for c in log][6:], calls)

    def test_again_dispatches_over_an_existing_run(self):
        self.assertEqual(self.verify(args(again=True), runs=[ci_run()])[-1][1], "ci-dispatched")

    def test_refusals(self):
        for name, value in (("ref", "x"), ("model", "m"), ("effort", "low"), ("dry_run", True), ("ci_ref", True)):
            self.assertEqual(self.refused(lambda: self.verify(args(**{name: value}), drop="branch_at dispatch publish refuse_unless_running runs worker_for"))[0],
                             "verify_mode=ci runs on the branch head and starts no session; drop --ref/--model/--effort/--dry-run/--ci-ref")
        self.assertEqual(self.refused(lambda: self.verify(row=worker("sum"), drop="branch_at dispatch publish runs"))[0],
                         "ci verification needs a commit on the branch; result #4 has no Head:")
        rows = [worker(), vrow(9, "verify-failed", "ci")]
        self.assertEqual(self.refused(lambda: self.verify(rows=rows, drop="branch_at dispatch publish runs"))[0],
                         "#1 attempt 2 already has verify result #9 (Verdict: verify-failed) from CI; run run.py close 1, or pass "
                         "--again to run it again")
        rows = [worker(), vrow(9, None, "ci")]
        self.assertIn("(Verdict: none) from CI", self.refused(lambda: self.verify(rows=rows, drop="branch_at dispatch publish runs"))[0])
        self.assertEqual(self.verify(args(again=True), rows=rows)[-1][1], "ci-dispatched")
        self.assertEqual(self.verify(rows=[worker(), vrow(9, author="verify-1-2")])[-1][1], "ci-dispatched")


class ReusableTest(Case):
    def reusable(self, ref=HEAD, **given):
        ops = Script(task(), **{"dirty_reason": "", "head_in": HEAD, "commit_of": HEAD, "sessions": [], **given})
        return rules.folder_reusable(ops, "f", ref), [c[0] for c in ops.log]

    def test_clean_at_the_ref_with_nobody_in_it(self):
        self.assertEqual(self.reusable(), (True, ["dirty_reason", "head_in", "commit_of", "sessions"]))

    def test_not_reusable(self):
        ops = Script(task())
        self.assertFalse(rules.folder_reusable(ops, "f", "sum"))
        self.assertEqual(ops.log, [])
        dirty = Script(task(), dirty_reason="dirty")
        self.assertFalse(rules.folder_reusable(dirty, "f", HEAD))
        behind = Script(task(), dirty_reason="", head_in=OTHER, commit_of=HEAD)
        self.assertFalse(rules.folder_reusable(behind, "f", HEAD))
        for s, works, want in ((session(live=True, wtname="f"), False, False), (session(live=True), True, False),
                               (session(live=True), False, True), (session(wtname="f"), False, True)):
            asked = {} if s.wtname == "f" else {"works_in": works}
            ops = Script(task(), dirty_reason="", head_in=HEAD, commit_of=HEAD, sessions=[s], **asked)
            self.assertEqual(rules.folder_reusable(ops, "f", HEAD), want)


class SeatTest(Case):
    def seat(self, t=None, ref=HEAD, ctx=None, replaced="", row=None, drop="", **given):
        t = t or task()
        base = {"has_task_worktree": True, "changed_files": [], "head_in": HEAD, "commit_of": HEAD, "busy_rows": [],
                "minutes_since": 0}
        ops = Script(t, **rule_script.without({**base, **given}, drop))
        out = rules.verifier_seat_choice(t, ctx or context(), ops, 2, row or worker(at="T"), ref, ["rows"], replaced)
        return out, ops.log

    def test_the_task_worktree_serves(self):
        out, log = self.seat(drop="minutes_since")
        self.assertEqual((out, log), (("task", None), [("has_task_worktree",), ("changed_files", "task-1"), ("head_in", "task-1"),
                                                       ("commit_of", HEAD), ("busy_rows", "task", 2, ["rows"])]))

    def test_own_when_the_config_says_so_or_no_commit(self):
        self.assertEqual(self.seat(ctx=context(seat="own"), drop="busy_rows changed_files commit_of has_task_worktree head_in minutes_since"), (("own", None), []))
        self.assertEqual(self.seat(ref="sum", drop="busy_rows changed_files commit_of has_task_worktree head_in minutes_since"), (("own", None), []))

    def test_a_replacing_verifier_keeps_the_seat_of_the_replaced_one(self):
        own, seated = task(sessions=[entry()]), task(sessions=[entry(worktree="task-1")])
        self.assertEqual(self.seat(own, replaced="why", drop="busy_rows changed_files commit_of has_task_worktree head_in minutes_since"), (("own", None), []))
        self.assertEqual(self.seat(seated, ctx=context(seat="own"), replaced="why", drop="minutes_since")[0], ("task", None))
        self.assertEqual(self.seat(seated, ref="sum", replaced="why", drop="busy_rows changed_files commit_of has_task_worktree head_in minutes_since"), (("own", None), []))
        self.assertEqual(self.seat(own, drop="minutes_since")[0], ("task", None))
        self.assertEqual(self.seat(task(sessions=[entry(worktree=None)]), replaced="why", drop="minutes_since")[0], ("task", None))

    def test_a_task_worktree_that_cannot_serve(self):
        rel, own = ".claude/worktrees/task-1", "the verifier gets a folder of its own"
        self.assertEqual(self.seat(has_task_worktree=False, drop="busy_rows changed_files commit_of head_in minutes_since")[0], ("own", f"{rel} is gone; {own.replace('gets a', 'gets a')}"))
        self.assertEqual(self.seat(changed_files=[" M a", "?? b"], drop="busy_rows commit_of head_in minutes_since")[0], ("own", f"{rel} has uncommitted changes (a, b); {own}"))
        self.assertEqual(self.seat(head_in=OTHER, drop="busy_rows minutes_since")[0], ("own", f"{rel} is at {OTHER[:7]}, not the worker's Head {HEAD[:7]}; {own}"))

    def test_a_busy_worker_is_waited_for_then_left(self):
        busy = [session("w")]
        message, _ = self.refused(lambda: self.seat(busy_rows=busy, minutes_since=4))
        self.assertEqual(message, "the worker's turn is not over: w (s) still works in .claude/worktrees/task-1; run run.py verify "
                         "1 again once it is idle (after 5 minutes the verifier gets a folder of its own)")
        out, log = self.seat(busy_rows=busy, minutes_since=5)
        self.assertEqual(out, ("own", "the worker w (s) is still busy 5 minutes after its report; the verifier gets a folder of its own"))
        self.assertEqual(log[-1], ("minutes_since", "T"))


class ResumeChoiceTest(Case):
    def test_the_row_of_a_recorded_entry_or_one_built_from_it(self):
        row = session("v1")
        ops = Script(task(), sessions=[session("x"), row])
        self.assertIs(rules.entry_session(task(), ops, entry()), row)
        ops = Script(task(), sessions=[], session="built")
        self.assertEqual(rules.entry_session(task(), ops, entry(name=None, worktree=None, revision=1)), "built")
        data = {"id": "v1", "name": "", "cwd": "", "sessionId": "full", "state": "stopped"}
        self.assertEqual(ops.log[1], ("session", data, (1, "verify", 2, None, None, 1)))
        ops = Script(task(), sessions=[], session="b")
        rules.entry_session(task(), ops, entry())
        self.assertEqual(ops.log[1][2], (1, "verify", 2, "verify-1-2", "verify-1-2", 0))

    def reason(self, e=None, rows=(), drop="", **given):
        base = {"sessions": [], "stopped_ids": set(), "has_folder": True, "has_transcript_of": True, "minutes_since": 0}
        ops = Script(task(), **rule_script.without({**base, **given}, drop))
        return rules.resume_reason(task(), context(), ops, e or entry(), list(rows))

    def test_a_kept_verifier_can_be_resumed(self):
        self.assertIsNone(self.reason(drop="minutes_since"))
        self.assertIsNone(self.reason(sessions=[session(live=True, state="working")], drop="minutes_since"))
        self.assertIsNone(self.reason(rows=[vrow(at="T")], minutes_since=59))

    def test_why_it_cannot(self):
        self.assertEqual(self.reason(entry(sessionId=None), drop="has_folder has_transcript_of minutes_since sessions stopped_ids"), "session v1 has no full session id on file")
        busy = session(live=True, turn_over=False, status="busy")
        self.assertEqual(self.reason(sessions=[busy], drop="has_folder has_transcript_of minutes_since stopped_ids"), "session v1 (s) is still running")
        for state in ("failed", "stopped"):
            self.assertEqual(self.reason(sessions=[session(state=state)], drop="has_folder has_transcript_of minutes_since stopped_ids"),
                             f"session v1 (s) is {state}")
        self.assertEqual(self.reason(stopped_ids={"v1"}, drop="has_folder has_transcript_of minutes_since"), "session v1 was stopped")
        self.assertEqual(self.reason(entry(worktree=None), drop="has_folder has_transcript_of minutes_since"), "its folder None is gone")
        self.assertEqual(self.reason(has_folder=False, drop="has_transcript_of minutes_since"), "its folder verify-1-2 is gone")
        self.assertEqual(self.reason(has_transcript_of=False, drop="minutes_since"), "session v1 has no transcript")
        rows = [vrow(3, at="T"), vrow(7, at="T"), vrow(9, author="other", at="T")]
        self.assertEqual(self.reason(rows=rows, minutes_since=60), "its row #7 is older than 60 minutes")

    def seat_wait(self, e, **given):
        ops = Script(task(), **given)
        return rules.resume_seat_wait(task(), context(), ops, 2, ["r"], worker(at="T"), e)

    def test_a_verifier_in_the_task_worktree_waits_for_the_worker(self):
        self.assertIsNone(self.seat_wait(entry()))
        seated = entry(worktree="task-1")
        self.assertIsNone(self.seat_wait(seated, busy_rows=[]))
        busy = [session("w")]
        self.assertEqual(self.refused(lambda: self.seat_wait(seated, busy_rows=busy, minutes_since=4))[0],
                         "the worker's turn is not over: w (s) still works in .claude/worktrees/task-1; run run.py verify 1 again "
                         "once it is idle (after 5 minutes a new verifier gets a folder of its own)")
        self.assertEqual(self.seat_wait(seated, busy_rows=busy, minutes_since=5),
                         "the worker w (s) is still busy in .claude/worktrees/task-1 5 minutes after its report")

    def revision(self, t, why=None, wait=None, **a):
        self.stubbed(resume_reason=lambda *x: why, resume_seat_wait=lambda *x: wait)
        ops = Script(t)
        return rules.revision_verifier(t, context(), ops, args(**a), 2, [], worker()), ops.log

    def test_no_revision_or_again_resumes_nothing(self):
        self.assertEqual(self.revision(task()), ((None, ""), []))
        self.assertEqual(self.revision(task(revision=1), again=True), ((None, ""), []))

    def test_the_kept_verifier_of_an_earlier_revision_is_resumed(self):
        kept = entry()
        t = task(revision=1, sessions=[kept])
        self.assertEqual(self.revision(t), ((kept, ""), [("fill_session_ids",)]))
        self.assertEqual(self.revision(task(revision=1, sessions=[entry(revision=1)]))[0], (None, ""))

    def test_why_a_new_verifier_replaces_it(self):
        def why(t, **more):
            return self.revision(t, **more)[0]
        text = "the verifier of revision 1 cannot be resumed ({}); a new verifier starts"
        self.assertEqual(why(task(revision=2)), (None, text.format("no verifier is recorded")))
        t = task(revision=2, sessions=[entry()])
        self.assertEqual(why(t, why="gone"), (None, text.format("gone")))
        self.assertEqual(why(t, wait="busy"), (None, text.format("busy")))


class NewVerifierTest(Case):
    def test_the_ref_is_the_flag_or_the_head_of_the_report(self):
        def ref(a, row, rows=()):
            return rules.judged_ref(task(), context(), Script(task()), a, 2, list(rows), row)
        self.assertEqual(ref(args(), worker()), HEAD)
        self.assertEqual(ref(args(ref="sum"), worker()), "sum")
        self.assertEqual(self.refused(lambda: ref(args(), worker(None)))[0], "result #4 has no Head: line; pass --ref")
        judged = [vrow(3), vrow(8, "verify-blocked")]
        self.assertEqual(self.refused(lambda: ref(args(), worker(), judged))[0],
                         "#1 attempt 2 already has verify result #8 (Verdict: verify-blocked); run run.py close 1, or pass --again "
                         "once a verify-blocked cause is fixed")
        self.assertIn("(Verdict: none)", self.refused(lambda: ref(args(), worker(), [vrow(8, None)]))[0])
        self.assertEqual(ref(args(again=True), worker(), judged), HEAD)
        self.assertEqual(ref(args(), worker(), [vrow(8, author="manager")]), HEAD)

    def settled(self, s, **given):
        ops = Script(task(), sessions_of=[s], **given)
        return rules.settled_verifiers(ops, 2, [])

    def test_a_verifier_at_work_is_refused(self):
        busy = session(live=True, turn_over=False, status="busy")
        self.assertEqual(self.refused(lambda: self.settled(busy, verifier_over=False))[0], "verifier v1 (s) is still running")
        for s, over in ((busy, True), (session(live=True), False)):
            self.assertEqual(self.settled(s, verifier_over=over), [s])
        done = session()
        self.assertEqual(self.settled(done), [done])

    def stop(self, verifiers, replaced="", **a):
        ops = Script(task())
        rules.stop_over_verifiers(ops, args(**a), 2, verifiers, replaced)
        return ops.log

    def test_over_verifiers_are_recorded_and_stopped(self):
        live, gone = session("v1", live=True), session("v0")
        stopped = [("record_row", live, 2), ("stop_session", "v1"), ("forget_sessions",)]
        self.assertEqual(self.stop([gone, live]), stopped)
        self.assertEqual(self.stop([live], replaced="why"),
                         [("stop_verifiers", 2, "a new verifier replaces it")] + stopped)
        self.assertEqual(self.stop([live], replaced="why", dry_run=True), [])

    def place(self, seat="own", t=None, sessions=(), folders=(), branches=(), again=False, reusable=()):
        t = t or task()
        self.stubbed(folder_reusable=lambda ops, folder, ref: folder in reusable)
        ops = Script(t, sessions_of=[session(label=n) for n in sessions], worktree_folders=list(folders),
                     verifier_branches=list(branches))
        return rules.verifier_place(t, context(), ops, args(again=again), 2, HEAD, seat)

    def test_the_first_free_name(self):
        self.assertEqual(self.place(), ("verify-1-2", "verify-1-2", 1))
        self.assertEqual(self.place(sessions=["verify-1-2"]), ("verify-1-2-2", "verify-1-2-2", 2))
        t = task(sessions=[entry("verify-1-2"), entry("verify-1-2-2", kind="task"), {**entry("verify-1-2-2"), "attempt": 1}])
        self.assertEqual(self.place(t=t)[0], "verify-1-2-2")
        self.assertEqual(self.place(folders=["verify-1-2", "verify-1-2-2"])[0], "verify-1-2-3")
        self.assertEqual(self.place(folders=["verify-9-2", "verify-1-9", "other"])[0], "verify-1-2")
        self.assertEqual(self.place(branches=["worktree-verify-1-2"])[0], "verify-1-2-2")

    def test_the_folder_is_the_seat_or_a_reused_one(self):
        self.assertEqual(self.place(seat="task"), ("verify-1-2", "task-1", 1))
        folders = ["verify-1-2", "verify-1-2-2"]
        self.assertEqual(self.place(folders=folders, again=True, reusable=folders), ("verify-1-2-3", "verify-1-2", 3))
        self.assertEqual(self.place(folders=folders, reusable=folders)[1], "verify-1-2-3")
        self.assertEqual(self.place(seat="task", folders=folders, again=True, reusable=folders)[1], "task-1")

    def model(self, meta=None, verifier=None, drop="", **a):
        t = task(**(meta or {}))
        ops = Script(t, **rule_script.without({"tier_choice": "std", "verifier_model": verifier}, drop))
        return rules.new_verifier_model(t, ops, args(**a)), ops.log

    def test_the_model_of_a_new_verifier(self):
        configured = {"model": "haiku", "effort": "low"}
        self.assertEqual(self.model(verifier=configured)[0], ("haiku", "low"))
        self.assertEqual(self.model(verifier=configured, effort="max")[0], ("haiku", "max"))
        self.assertEqual(self.model(verifier=configured, model="m")[0], ("m", None))
        self.assertEqual(self.model({"model": "opus-4"}, effort="e")[0], ("sonnet", "e"))
        self.assertEqual(self.model({"model": "sonnet"})[0], ("opus", None))
        self.assertEqual(self.model()[1], [("tier_choice",), ("verifier_model", "std")])
        stored = {"sessions": [entry(kind="task", tier="deep", verify_kind="code")]}
        self.assertEqual(self.model(stored, drop="tier_choice")[1], [("verifier_model", "deep")])

    def test_the_dry_run_text(self):
        for ctx, want in ((context(), ("put", "T")), (context(json=True), said("dry-run", "T", session="n"))):
            ops = Script(task())
            rules.show_dry_run(ctx, ops, 2, "n", "T")
            self.assertEqual(ops.log, [want])


class StartTest(Case):
    def start(self, t=None, folder="verify-1-2", k=1, ref=HEAD, vbase=("B" * 40, "how"), drop="", **given):
        t = t or task()
        base = {"base_folder": "/base", "prepare_base": None, "write_brief": "p", "plugin_field": {"plugin": "v"},
                "clock": 5.0, "start_session": "said"}
        ops = Script(t, **rule_script.without({**base, **given}, drop))
        out = rules.start_verifier(t, context(), ops, 2, "verify-1-2", folder, k, "opus", "high", ref, vbase, ("text", "w", "role"))
        return out, ops.log

    MARK = {"kind": "verify", "attempt": 2, "name": "verify-1-2", "worktree": "verify-1-2", "model": "opus", "plugin": "v"}

    def test_the_worktree_base_brief_mark_and_session(self):
        out, log = self.start()
        self.assertEqual(out, ("/base", "said", 5.0))
        self.assertEqual(log, [("add_worktree", "verify-1-2", HEAD), ("base_folder", "verify-1-2", "verify-1-2"),
                               ("prepare_base", "/base", "B" * 40), ("clear_report", "verify-1-2", "verify-1-2"),
                               ("write_brief", "task-1-2-verify.md", "text"), ("plugin_field",), ("mark_launching", self.MARK),
                               ("clock",), ("start_session", "verify-1-2", "verify-1-2", "opus", "high", "text")])

    def test_a_folder_that_serves_already_gets_no_worktree_and_a_revision_is_marked(self):
        out, log = self.start(task(revision=1), folder="task-1", k=2, vbase=(None, "why"), drop="base_folder prepare_base")
        self.assertEqual((out[0], log[0]), (None, ("clear_report", "task-1", "verify-1-2")))
        self.assertEqual(log[1], ("write_brief", "task-1-2-verify-2.md", "text"))
        self.assertEqual(log[3], ("mark_launching", {**self.MARK, "worktree": "task-1", "revision": 1}))
        self.assertEqual(self.start(ref="sum", vbase=None, drop="base_folder prepare_base")[1][0][0], "clear_report")

    def test_a_base_that_cannot_be_checked_out_renders_the_brief_again(self):
        out, log = self.start(prepare_base="boom", render_verify="again")
        self.assertEqual(out[0], None)
        self.assertEqual(log[3:5], [
            said("base-fallback", f"could not check the base {'B' * 7} out at /base: boom; the brief tells the verifier to export "
                                  "it with git archive, so a base-side check that calls git cannot run", session="verify-1-2"),
            ("render_verify", 2, "verify-1-2", HEAD, "w", "role", "verify-1-2", ("B" * 40, "how"), {"base_fail": "boom"})])
        self.assertIn(("write_brief", "task-1-2-verify.md", "again"), log)

    def test_a_failed_start_cleans_up(self):
        boom = RuntimeError("no start")
        for vbase, created, folder in ((("B" * 40, "h"), True, "verify-1-2"), (None, False, "task-1")):
            with self.assertRaises(RuntimeError):
                self.start(folder=folder, vbase=vbase, start_session=boom, started_or_cleaned=boom)
            log = rule_script.SCRIPTS_MADE[-1].log
            drop = [("drop_base", "/base")] if vbase else []
            after = log[log.index(next(c for c in log if c[0] == "start_session")) + 1:]
            self.assertEqual(repr(after), repr(drop + [("started_or_cleaned", "verify-1-2", HEAD, boom, created)]))
        rule_script.SCRIPTS_MADE.clear()

    def record(self, t, ref=HEAD, found=({"id": "n"}, "note"), drop="", **given):
        ops = Script(t, **rule_script.without({"drift_warning": "drift", "session_entry": copy.deepcopy(found), **given}, drop))
        return rules.record_verifier(t, ops, "verifying", 2, "name", "f", "opus", ref, "said", 5.0), ops.log

    def test_the_session_is_recorded(self):
        old = entry("x", kind="task")
        out, log = self.record(task(sessions=[old]))
        self.assertEqual(out, ("note", "drift"))
        self.assertEqual(log, [("drift_warning", "f", HEAD), ("session_entry", 2, "name", "f", "said", "opus", 5.0),
                               ("write", {"phase": "verifying", "sessions": [old, {"id": "n"}]}, {"unset": ("launching",)})])

    def test_no_entry_writes_the_phase_only_and_a_revision_is_stamped(self):
        out, log = self.record(task(), ref="sum", found=(None, ""), drop="drift_warning")
        self.assertEqual((out, log[-1]), (("", ""), ("write", {"phase": "verifying"}, {"unset": ("launching",)})))
        self.assertEqual(self.record(task(revision=2))[1][-1][1]["sessions"], [{"id": "n", "revision": 2}])


class VerifyTest(Case):
    def setUp(self):
        super().setUp()
        self.calls = []

        def stub(name, out):
            def call(*a, **k):
                self.calls.append(name)
                return self.outs.get(name, out)
            return call
        self.outs = {}
        self.stubbed(**{name: stub(name, out) for name, out in (
            ("judged_ref", HEAD), ("settled_verifiers", ["v"]), ("revision_verifier", (None, "")),
            ("verifier_seat_choice", ("own", None)), ("stop_over_verifiers", None), ("verifier_place", ("name", "name", 1)),
            ("new_verifier_model", ("opus", None)), ("verify_skill", ("head", "p")), ("push_ci_ref", None),
            ("verify_base", ("B", "h")), ("show_dry_run", None), ("start_verifier", (None, "said", 1.0)),
            ("record_verifier", ("", "")), ("verify_resume", "resumed"), ("verify_ci", "ci"), ("refuse_ci_ref", None))})

    def verify(self, a=None, t=None, drop="", **given):
        t = t or task()
        base = {"refuse_unless_running": 2, "verify_role": "role", "verify_kind": "code",
                "worker_for": (["r"], worker()), "full_sha_of": FULL, "render_verify": "text", "command_line": "cmd"}
        ops = Script(t, **rule_script.without({**base, **given}, drop))
        out = rules.verify(t, context(), ops, a or args())
        return out, ops.log

    FIRST = [("restore_sessions",), ("refuse_unless_running",), ("next_phase", "verify"), ("verify_role",), ("refuse_unready",),
             ("role_size_warning", "role", 2), ("verify_kind",), ("worker_for", 2, None)]

    def test_a_new_verifier_starts_and_is_said(self):
        out, log = self.verify(drop="command_line")
        self.assertEqual(log, self.FIRST + [
            ("ignore_reports",), ("ignore_scratch",), ("full_sha_of", HEAD), ("check_cap", False),
            ("render_verify", 2, "name", FULL, worker(), "role", "name", ("B", "h")),
            said("verifying", f"opus session name ref {FULL} kind code skill head", session="name")])
        self.assertEqual(self.calls, ["judged_ref", "settled_verifiers", "revision_verifier", "verifier_seat_choice",
                                      "stop_over_verifiers", "verifier_place", "new_verifier_model", "verify_skill", "verify_base",
                                      "start_verifier", "record_verifier"])

    def test_every_note_of_the_event(self):
        self.outs = {"revision_verifier": (None, "replaced"), "verifier_place": ("name", "task-1", 1), "verify_skill": (None, ""),
                     "start_verifier": ("/base", "s", 1.0), "record_verifier": ("note", "drift"),
                     "verifier_seat_choice": ("own", "why own")}
        log = self.verify(drop="command_line")[1]
        self.assertEqual(log[-2], said("seat-fallback", "why own"))
        self.assertEqual(log[-1][2], f"opus session name ref {FULL} kind code skill none seat task-1; replaced; base worktree /base; "
                                     "note; drift")

    def test_a_ref_that_is_no_commit_stays_and_has_no_base(self):
        self.outs = {"judged_ref": "sum"}
        log = self.verify(drop="command_line full_sha_of")[1]
        self.assertNotIn("verify_base", self.calls)
        self.assertIn(("render_verify", 2, "name", "sum", worker(), "role", "name", None), log)
        self.outs = {}
        self.assertIn(f"ref {HEAD} ", self.verify(full_sha_of=None, drop="command_line")[1][-1][2])

    def test_a_dry_run_writes_nothing(self):
        out, log = self.verify(args(dry_run=True))
        self.assertEqual(log[-3:], [("render_verify", 2, "name", FULL, worker(), "role", "name", ("B", "h")),
                                    ("command_line", "name", "name", "opus", None), ("error_line", "cmd")])
        self.assertNotIn(("ignore_reports",), log)
        self.assertEqual(self.calls[-1], "show_dry_run")

    def test_a_ci_ref(self):
        self.verify(args(ci_ref=True), drop="command_line")
        self.assertEqual([c for c in self.calls if "ci" in c], ["refuse_ci_ref", "push_ci_ref"])

    def test_a_revision_resumes_the_kept_verifier(self):
        self.outs = {"revision_verifier": ("kept", "")}
        self.assertEqual(self.verify(drop="command_line render_verify")[0], "resumed")
        self.assertEqual(self.calls[-1], "verify_resume")

    def test_a_ci_task_goes_to_ci(self):
        out, log = self.verify(t=task(verify_mode="ci:t"),
                               drop="command_line full_sha_of refuse_unless_running render_verify verify_role worker_for")
        self.assertEqual((out, log, self.calls), ("ci", [("restore_sessions",), ("verify_kind",)], ["verify_ci"]))


class ResumeTest(Case):
    def place(self, folder="verify-1-2", ref=HEAD, a=None, **given):
        ops = Script(task(), **given)
        rules.place_revision(task(), context(), ops, a or args(), folder, ref)
        return ops.log

    def test_the_folder_of_the_verifier_moves_to_the_new_head(self):
        self.assertEqual(self.place(dirty_reason="", checkout=(True, "")), [
            ("dirty_reason", "verify-1-2"), ("check_cap", False), ("checkout", "verify-1-2", HEAD),
            ("move_branch", "worktree-verify-1-2", HEAD)])
        self.assertEqual(self.place(ref="sum"), [("check_cap", False)])
        self.assertEqual(self.place(a=args(dry_run=True)), [("check_cap", True)])
        self.assertEqual(self.refused(lambda: self.place(dirty_reason="x"))[0],
                         f"the verifier's folder .claude/worktrees/verify-1-2 is not clean (x); it cannot move to {HEAD[:7]}")
        self.assertEqual(self.refused(lambda: self.place(dirty_reason="", checkout=(False, "bad"))),
                         (f"git checkout of {HEAD[:7]} in .claude/worktrees/verify-1-2 failed: bad", 1))

    def test_the_task_worktree_must_be_at_the_new_head(self):
        self.assertEqual(self.place("task-1", changed_files=[], head_in=HEAD, commit_of=HEAD),
                         [("changed_files", "task-1"), ("head_in", "task-1"), ("commit_of", HEAD), ("check_cap", False)])
        self.assertEqual(self.place("task-1", "sum", changed_files=[], head_in=HEAD)[-1], ("check_cap", False))
        self.assertEqual(self.refused(lambda: self.place("task-1", changed_files=[" M a"]))[0],
                         ".claude/worktrees/task-1 has uncommitted changes (a); the worker commits them before it reports, so "
                         "resume it with run.py steer 1, or commit them, then run.py verify 1 again")
        self.assertEqual(self.refused(lambda: self.place("task-1", changed_files=[], head_in=OTHER, commit_of=HEAD))[0],
                         f".claude/worktrees/task-1 is at {OTHER[:7]}, not the worker's Head {HEAD[:7]}; the verifier judges the "
                         "Head the worker reported")

    def options(self, e, verifier=None, a=None, ctx=None, t=None, drop="", **given):
        t = t or task(revision=1)
        ops = Script(t, **rule_script.without({"tier_choice": "std", "verifier_model": verifier, "resume_options": ["o"], **given}, drop))
        self.assertEqual(rules.revision_options(t, ctx or context(), ops, a or args(), e, "n"), ["o"])
        return ops.log

    def test_the_resumed_verifier_keeps_its_model(self):
        chosen = {"model": "opus", "effort": "high"}
        self.assertEqual(self.options(entry(model="opus"), chosen)[-1], ("resume_options", "n-r1", "opus", "high"))
        self.assertEqual(self.options(entry(model="haiku"), chosen)[-1], ("resume_options", "n-r1", "haiku", None))
        self.assertEqual(self.options(entry(), chosen)[-1], ("resume_options", "n-r1", None, None))
        t = task(revision=1, sessions=[entry(model="opus")])
        self.assertEqual(self.options(entry(), None, t=t)[-1], ("resume_options", "n-r1", "opus", None))

    def test_a_model_that_will_not_apply_is_noted(self):
        note = ("error_line", "note: the resumed verifier keeps model unknown; --model and [models.verifier_by_tier] choose the model "
                "of a new verifier only (run.py verify 1 --again starts one)")
        for more in (dict(a=args(model="m")), dict(ctx=context(verifier_by_tier=True))):
            self.assertEqual(self.options(entry(), **more)[0], note)
        self.assertNotEqual(self.options(entry())[0][0], "error_line")
        stored = task(revision=1, sessions=[entry(kind="task", tier="deep", verify_kind="code")])
        self.assertIn(("verifier_model", "deep"), self.options(entry(), t=stored, drop="tier_choice"))

    def resume(self, s=None, out=None, drop="", **given):
        t = task(revision=1)
        s = s or session(row={"pid": 3})
        self.stubbed(entry_session=lambda *a: s)
        base = {"wait_for_exit": True, "plugin_field": {}, "clock": 9.0, "new_row": "n2", "record_resumed": {"id": "a"},
                "resume": out or delivery_rules.Resumed(True, "", "", "n1")}
        ops = Script(t, **rule_script.without({**base, **given}, drop))
        found = rules.resume_verifier(t, ops, "verifying", 2, "n", "f", entry(model="opus"), ["o"], "/b")
        return found, ops.log

    def test_the_verifier_is_stopped_marked_resumed_and_recorded(self):
        s = session(row={"pid": 3})
        out, log = self.resume(s, drop="new_row")
        self.assertEqual(out, ("v1", {"id": "a"}))
        pointer = "agentic-team: task 1 attempt 2 revision 1: read /b and follow it."
        self.assertEqual(log, [
            ("stop_session", "v1"), ("wait_for_exit", s), ("plugin_field",),
            ("mark_launching", {"kind": "verify", "attempt": 2, "name": "n", "worktree": "f", "model": "opus",
                                "resumed_from": "v1", "revision": 1}),
            ("clock",), ("resume", "full", ["o"], pointer, "f"), ("forget_stopped", "v1"), ("record_resumed", 2, s, "n1"),
            ("write", {"phase": "verifying"}, {"unset": ("launching",)})])

    def test_no_printed_id_looks_up_the_new_row_and_the_same_id_adds_nothing(self):
        out, log = self.resume(session(), delivery_rules.Resumed(True, "", "", None), drop="wait_for_exit")
        self.assertIn(("new_row", "f", 9.0, {"v1"}), log)
        self.assertEqual(log[0][0], "plugin_field")
        for new, found, unasked in (("v1", "v1", "new_row record_resumed wait_for_exit"), (None, None, "record_resumed wait_for_exit")):
            out, log = self.resume(session(), delivery_rules.Resumed(True, "", "", new), drop=unasked,
                                   **({} if "new_row" in unasked else {"new_row": found}))
            self.assertEqual(out, ("v1", None))
            self.assertNotIn("record_resumed", [c[0] for c in log])

    def test_the_recorded_model_of_the_session_stands_in_the_mark(self):
        t = task(revision=1, sessions=[entry(model="haiku")])
        self.stubbed(entry_session=lambda *a: session())
        ops = Script(t, plugin_field={}, clock=1.0, resume=delivery_rules.Resumed(True, "", "", "v1"))
        rules.resume_verifier(t, ops, "verifying", 2, "n", "f", entry(), ["o"], "/b")
        self.assertEqual(ops.log[1][1]["model"], "haiku")

    def test_a_resume_that_fails(self):
        self.assertEqual(self.refused(lambda: self.resume(wait_for_exit=False, drop="clock new_row plugin_field record_resumed resume")),
                         ("the verifier v1 (s) did not exit after claude stop; run run.py verify 1 again", 1))
        for out in (delivery_rules.Resumed(False, "", "\nbad\n", None), delivery_rules.Resumed(False, "bad", "", None)):
            self.assertEqual(self.refused(lambda: self.resume(out=out, drop="new_row record_resumed")),
                             ("claude --resume of the verifier failed: bad; in a minute, run.py verify 1 --again starts a new "
                              "verifier", 1))
            self.assertEqual(rule_script.SCRIPTS_MADE[-1].log[-1], ("note_failed_start",))


class VerifyResumeTest(Case):
    MARK = {"id": 9, "kind": "revise", "attempt": 2, "author": "manager", "body": f"Head: {OTHER}\n"}

    def setUp(self):
        super().setUp()
        self.calls = []
        self.stubbed(place_revision=lambda *a: self.calls.append("place"), push_ci_ref=lambda *a: self.calls.append("ci"),
                     revision_options=lambda *a: ["--settings", "{a b}"], resume_verifier=lambda *a: ("v1", self.added),
                     show_dry_run=lambda *a: self.calls.append("dry"))
        self.added = None

    def resume(self, rows=(), a=None, e=None, ci=False):
        t = task(revision=1)
        ops = Script(t, render_revision="text", **({} if (a and a.dry_run) else {"write_brief": "/b"}))
        rules.verify_resume(t, context(), ops, a or args(), 2, list(rows), worker(), HEAD, e or entry(), "role", ci)
        return ops.log

    def test_the_verifier_is_resumed_with_a_short_brief(self):
        judged = vrow(7)
        log = self.resume([judged, vrow(8, None), vrow(10, author="x"), self.MARK])
        self.assertEqual(log[:2], [("next_phase", "verify"), ("render_revision", 2, 1, "verify-1-2", "verify-1-2", OTHER, HEAD,
                                                             worker(), judged, "role")])
        self.assertEqual(log[2:], [("clear_report", "verify-1-2", "verify-1-2"), ("write_brief", "task-1-2-verify-r1.md", "text"),
                                   said("verifying", f"resumed verifier v1 for revision 1, ref {HEAD} (from {OTHER[:7]}) seat "
                                                     "verify-1-2; brief /b", session="verify-1-2")])
        self.assertEqual(self.calls, ["place"])

    def test_no_mark_no_findings_an_added_entry_and_a_ci_ref(self):
        self.added = {"id": "a"}
        log = self.resume([{**self.MARK, "author": "x"}], e=entry(name=None), ci=True)
        self.assertEqual(log[1][5:9], ("", HEAD, worker(), None))
        self.assertEqual(log[-1][2], f"resumed verifier v1 as a for revision 1, ref {HEAD} seat verify-1-2; brief /b")
        self.assertEqual(self.calls, ["place", "ci"])

    def test_a_dry_run_shows_the_command(self):
        log = self.resume(a=args(dry_run=True))
        self.assertEqual(log[-1], ("error_line", "claude --bg --resume full --settings '{a b}' <pointer to task-1-2-verify-r1.md>"))
        self.assertEqual(self.calls, ["place", "dry"])


class StashTest(Case):
    def stash(self, t, **given):
        ops = Script(t, **given)
        rules.stash_leftovers(t, ops, 2)
        return ops.log

    def test_a_verifier_elsewhere_or_a_clean_tree_leaves_nothing(self):
        self.assertEqual(self.stash(task()), [])
        self.assertEqual(self.stash(task(sessions=[entry(worktree=None)])), [])
        self.assertEqual(self.stash(task(sessions=[entry()]), is_task_folder=False), [("is_task_folder", "verify-1-2")])
        self.assertEqual(self.stash(task(sessions=[entry()]), is_task_folder=True, changed_files=[]),
                         [("is_task_folder", "verify-1-2"), ("changed_files", "task-1")])

    def test_its_changes_are_stashed_and_said(self):
        label = "agentic-team: verifier leftovers #1 attempt 2 revision 0"
        for files, word in (([" M a"], "1 changed file"), ([" M a", "?? b"], "2 changed files")):
            log = self.stash(task(sessions=[entry()]), is_task_folder=True, changed_files=files, stash=(True, ""))
            names = ", ".join(f[3:] for f in files)
            self.assertEqual(log[2:], [("stash", label), said(
                "verifier-leftovers", f"stashed {word} of the verifier in task-1 as \"{label}\" ({names}); the verify method calls "
                "such a change a verifier error", "git -C .claude/worktrees/task-1 stash list shows it")])

    def test_a_stash_that_fails(self):
        self.assertEqual(self.refused(lambda: self.stash(task(sessions=[entry()]), is_task_folder=True, changed_files=[" M a"],
                                                         stash=(False, "no"))),
                         ("the verifier left changes in .claude/worktrees/task-1 (a), and git stash failed: no; put them aside by "
                          "hand", 1))


class ReviseTest(Case):
    def test_the_finding_steer(self):
        self.assertEqual(rules.finding_steer({"id": 7}, ["blocking: a"], 1),
                         "Steer: 1 blocking finding of verify #7; fix each, and ack this steer once with one line per finding\n"
                         "Kind: finding\nRevision: 1 (verify #7)\nF1: blocking: a\n")
        self.assertEqual(rules.finding_steer({"id": 7}, ["a", "b"], 2, "p"),
                         "Steer: 2 blocking findings and the premise P0, to test first of verify #7; fix each, and ack this steer "
                         "once with one line per finding\nKind: finding\nRevision: 2 (verify #7)\nP0: premise: p\nF1: a\nF2: b\n")

    def revisable(self, t=None, phase="verdict_failed", a=None, drop="", **given):
        t = t or task(phase=phase)
        base = {"orders": types.SimpleNamespace(stop=False, stop_line=""), "refuse_unless_running": 2, "rows": [worker()],
                "revision_possible": (True, ""), "verify_role": None, "premise_gate": {}, "busy_rows": [], "retry_next": "R"}
        ops = Script(t, **rule_script.without({**base, **given}, drop))
        return rules.revisable(t, ops, a or args()), ops.log

    def test_a_task_that_takes_a_revision(self):
        out, log = self.revisable(drop="retry_next")
        self.assertEqual(out, (2, [worker()], {}))
        self.assertEqual([c[0] for c in log], ["restore_sessions", "orders", "refuse_unless_running", "rows", "revision_possible",
                                               "verify_role", "refuse_unready", "premise_gate", "busy_rows", "check_cap"])
        self.assertEqual(log[-1], ("check_cap", False))
        self.assertEqual(self.revisable(a=args(dry_run=True), drop="retry_next")[1][-1], ("check_cap", True))
        self.assertEqual(self.revisable(a=types.SimpleNamespace(), drop="retry_next")[1][-1], ("check_cap", False))

    def test_refusals(self):
        self.assertEqual(self.refused(lambda: self.revisable(orders=types.SimpleNamespace(stop=True, stop_line="STOP"),
                                                             drop="busy_rows premise_gate refuse_unless_running retry_next revision_possible rows verify_role")),
                         ("standing orders say 'STOP'; revise nothing", 3))
        self.assertEqual(self.refused(lambda: self.revisable(phase="reported", drop="busy_rows premise_gate retry_next revision_possible verify_role"))[0],
                         "#1 is in phase reported, not verdict_failed; a revision follows a verifier's verify-failed verdict that "
                         "run.py close 1 recorded")
        self.assertIn("#1 is in phase running, not verdict_failed", self.refused(lambda: self.revisable(task(), rows=[], drop="busy_rows premise_gate retry_next revision_possible verify_role"))[0])
        self.assertEqual(self.refused(lambda: self.revisable(revision_possible=(False, "why"), drop="busy_rows premise_gate verify_role"))[0],
                         "#1 attempt 2 cannot have a revision: why; the old path: R")
        self.assertEqual(self.refused(lambda: self.revisable(busy_rows=[session()], drop="retry_next"))[0],
                         "the verifier session v1 (s) is still working in the attempt; run run.py record, and revise once its turn "
                         "is over")

    def revise(self, premise=None, word="socket", worker_name="w-1", meta=None, sessions=None):
        t = task(revision=1, phase="verdict_failed", session=(meta or {}).get("session"),
                 sessions=[entry(worker_name, kind="task", sid="s"), entry("v-1", sid="v")] if sessions is None else sessions)
        premise_meta = {"premise": premise} if premise else {}
        self.stubbed(revisable=lambda *a: (2, [worker()], premise_meta), stash_leftovers=lambda *a: None)
        ops = Script(t, revise_findings=(vrow(7), ["blocking: a"]), add_row={"id": 20}, file_message={"id": 21}, deliver=word)
        rules.revise(t, context(), ops, args())
        return ops.log

    def test_a_revision_files_the_findings_and_wakes_the_worker(self):
        log = self.revise()
        mark = f"Revision: 2\nFrom: verify #7\nHead: {HEAD}\nVerifier: v-1\nWorker: w-1\n"
        steer = rules.finding_steer(vrow(7), ["blocking: a"], 2)
        self.assertEqual(log, [
            ("revise_findings", [worker()]), ("archive_report", "w-1", 1), ("add_row", "revise", 2, "manager", "OPEN", mark),
            ("transition", "revise", {"unset": ("verdict", "verdict_ref"), "revision": 2}),
            ("file_message", 2, "steer", "manager", "SENT", steer), ("deliver", {"id": 21}, "w-1-r2"),
            said("revised", "revision 2 (row #20): 1 finding (F1-F1 in steer #21) sent to w-1; posted to its socket; the worker's "
                            "ack proves delivery", "run.py record")])

    def test_the_premise_goes_to_the_worker_unless_it_declines_one(self):
        self.assertIn("P0: premise: p\n", self.revise(premise="p")[4][5])
        self.assertNotIn("P0", self.revise(premise="none: no")[4][5])
        self.assertIn(("transition", "revise", {"unset": ("verdict", "verdict_ref"), "revision": 2, "premise": "p"}),
                      self.revise(premise="p"))

    def test_a_dead_worker_and_missing_names(self):
        log = self.revise(word="died", sessions=[], meta={"session": "named"})
        self.assertEqual(log[1], ("archive_report", "named", 1))
        self.assertIn("Verifier: None\nWorker: None\n", log[2][5])
        self.assertEqual(log[5], ("deliver", {"id": 21}, "task-1-2-r2"))
        self.assertIsNone(log[-1][3])
        self.assertEqual(self.revise(sessions=[{"id": "s", "kind": "task", "attempt": 2}])[2][5].splitlines()[-1], "Worker: s")


class WholeLogTest(Case):
    """Every call of the long paths, in order, with names, folders and numbers that all differ."""

    def test_the_next_step_of_a_failed_ci_run(self):
        row = vrow(9, "verify-failed", "ci")
        ops = Script(task(), retry_next="R")
        rules.emit_verified(task(), context(), ops, 2, row, "code")
        self.assertEqual(ops.log, [("retry_next", 2, {"lead": "fix round: "}), said(
            "verified", "Verdict verify-failed by ci (result #9)", "run run.py close 1 (records verify-failed), then R"),
            ("escalation_hint", 2, row)])

    def test_the_ci_target_reads_the_branch(self):
        t = task(verify_mode="ci:t", pushed=HEAD)
        ops = Script(t, request_branch="b")
        rules.ci_target(t, context(), ops, [worker(HEAD[:9])])
        self.assertEqual(ops.log, [("request_branch",)])

    def ci(self, **given):
        t = task()
        row = worker()

        def publish(branch, head):
            t["meta"].update(pushed=FULL, pr_branch="pr")
            return True
        ops = Script(t, refuse_unless_running=2, worker_for=([row], row), branch_at=("br", HEAD), publish=publish, runs=[], **given)
        rules.verify_ci(t, context(), ops, args(result=4), "t")
        first = [("refuse_unless_running",), ("worker_for", 2, 4), ("branch_at", 2, row, HEAD), ("publish", "br", HEAD),
                 ("transition", "verify"), ("runs", "pr", FULL, "t"), ("dispatch", "pr", "t")]
        self.assertEqual(ops.log[:-1], first)
        return ops.log[-1]

    def test_the_whole_ci_dispatch(self):
        self.assertEqual(self.ci(dispatch=(True, ""))[1], "ci-dispatched")
        self.assertEqual(self.ci(dispatch=(False, "no manual trigger"))[1], "ci-waiting")
        self.assertEqual(self.ci(dispatch=(False, "x"))[1], "ci-waiting")

    def test_the_seat_with_a_busy_worker(self):
        busy = [session("w")]
        ops = Script(task(), has_task_worktree=True, changed_files=[], head_in=HEAD, commit_of=HEAD, busy_rows=busy, minutes_since=9)
        rules.verifier_seat_choice(task(), context(), ops, 2, worker(at="T"), HEAD, ["rows"])
        self.assertEqual(ops.log, [("has_task_worktree",), ("changed_files", "task-1"), ("head_in", "task-1"), ("commit_of", HEAD),
                                   ("busy_rows", "task", 2, ["rows"]), ("minutes_since", "T")])

    def test_a_reusable_folder(self):
        s = session()
        s.live, s.wtname = True, "elsewhere"
        ops = Script(task(), dirty_reason="", head_in=HEAD, commit_of=HEAD, sessions=[s], works_in=False)
        self.assertTrue(rules.folder_reusable(ops, "f-folder", HEAD[:12]))
        self.assertEqual(ops.log, [("dirty_reason", "f-folder"), ("head_in", "f-folder"), ("commit_of", HEAD[:12]), ("sessions",),
                                   ("works_in", s, "f-folder")])

    def test_the_recorded_session_built_for_an_entry(self):
        ops = Script(task(), sessions=[], session="built")
        e = entry("n-name", "f-folder")
        rules.entry_session(task(), ops, e)
        self.assertEqual(ops.log, [("sessions",), ("session", {"id": "v1", "name": "n-name", "cwd": "f-folder", "sessionId": "full",
                                                              "state": "stopped"}, (1, "verify", 2, "f-folder", "n-name", 0))])

    def test_every_look_at_a_kept_verifier(self):
        e = entry("n-name", "f-folder")
        rows = [vrow(3, author="n-name", at="T")]
        ops = Script(task(), sessions=[], stopped_ids=set(), has_folder=True, has_transcript_of=True, minutes_since=0)
        self.assertIsNone(rules.resume_reason(task(), context(), ops, e, rows))
        self.assertEqual(ops.log, [("sessions",), ("stopped_ids",), ("has_folder", "f-folder"), ("has_transcript_of", "f-folder", e),
                                   ("minutes_since", "T")])

    def test_the_wait_for_the_worker_before_a_resume(self):
        ops = Script(task(), busy_rows=[session("w")], minutes_since=9)
        rules.resume_seat_wait(task(), context(), ops, 2, ["rows"], worker(at="T"), entry(worktree="task-1"))
        self.assertEqual(ops.log, [("busy_rows", "task", 2, ["rows"]), ("minutes_since", "T")])

    def test_the_fill_of_ids_comes_before_the_choice(self):
        seen = []
        ops = Script(task(revision=1, sessions=[entry()]))
        self.stubbed(resume_reason=lambda *x: seen.append(list(ops.log)) or "why")
        rules.revision_verifier(ops.task, context(), ops, args(), 2, [], worker())
        self.assertEqual(seen, [[("fill_session_ids",)]])

    def test_the_verifiers_of_an_attempt(self):
        s = session(live=True)
        s.turn_over = False
        ops = Script(task(), sessions_of=[s], verifier_over=True)
        rules.settled_verifiers(ops, 2, [])
        self.assertEqual(ops.log, [("sessions_of", "verify", 2), ("verifier_over", s)])

    def test_the_place_of_a_new_verifier(self):
        ops = Script(task(), sessions_of=[], worktree_folders=[], verifier_branches=[])
        rules.verifier_place(task(), context(), ops, args(), 2, HEAD, "own")
        self.assertEqual(ops.log, [("sessions_of", "verify", 2), ("worktree_folders",), ("verifier_branches", 2)])

    def start(self, folder, **given):
        base = {"base_folder": "/base", "write_brief": "p", "plugin_field": {}, "clock": 5.0, "start_session": "said"}
        ops = Script(task(revision=3), **{**base, **given})
        rules.start_verifier(ops.task, context(), ops, 2, "n-name", folder, 1, "opus", "high", HEAD, ("B" * 40, "h"),
                             ("text", "w", "role"))
        return ops.log

    MARK = {"kind": "verify", "attempt": 2, "name": "n-name", "worktree": "f-folder", "model": "opus", "revision": 3}

    def test_a_start_in_a_folder_that_is_not_the_name(self):
        self.assertEqual(self.start("f-folder", prepare_base="boom", render_verify="again"), [
            ("base_folder", "f-folder", "n-name"), ("prepare_base", "/base", "B" * 40),
            said("base-fallback", f"could not check the base {'B' * 7} out at /base: boom; the brief tells the verifier to export "
                                  "it with git archive, so a base-side check that calls git cannot run", session="n-name"),
            ("render_verify", 2, "n-name", HEAD, "w", "role", "f-folder", ("B" * 40, "h"), {"base_fail": "boom"}),
            ("clear_report", "f-folder", "n-name"), ("write_brief", "task-1-2-verify.md", "again"), ("plugin_field",),
            ("mark_launching", self.MARK), ("clock",), ("start_session", "f-folder", "n-name", "opus", "high", "again")])

    def test_the_whole_verify(self):
        self.stubbed(judged_ref=lambda *a: HEAD, settled_verifiers=lambda *a: [], revision_verifier=lambda *a: (None, ""),
                     verifier_seat_choice=lambda *a: ("own", "why own"), stop_over_verifiers=lambda *a: None,
                     verifier_place=lambda *a: ("n-name", "f-folder", 1), new_verifier_model=lambda *a: ("opus", "high"),
                     verify_skill=lambda *a: ("head", "p"), verify_base=lambda *a: ("B", "h"),
                     start_verifier=lambda *a: (None, "said", 1.0), record_verifier=lambda *a: ("", ""))
        row = worker()
        base = dict(refuse_unless_running=2, verify_role="role", verify_kind="code",
                    worker_for=(["r"], row), full_sha_of=FULL, render_verify="text", command_line="cmd")
        first = VerifyTest.FIRST[:-1] + [("worker_for", 2, 6)]
        ops = Script(task(), **{k: v for k, v in base.items() if k != "command_line"})
        rules.verify(ops.task, context(), ops, args(result=6))
        render = ("render_verify", 2, "n-name", FULL, row, "role", "f-folder", ("B", "h"))
        self.assertEqual(ops.log, first + [
            ("ignore_reports",), ("ignore_scratch",), ("full_sha_of", HEAD), ("check_cap", False), render,
            said("seat-fallback", "why own"),
            said("verifying", f"opus session n-name ref {FULL} kind code skill head seat f-folder", session="n-name")])
        ops = Script(task(), **base)
        rules.verify(ops.task, context(json=True), ops, args(result=6, dry_run=True))
        self.assertEqual(ops.log, first + [
            ("full_sha_of", HEAD), ("check_cap", True), render, ("command_line", "f-folder", "n-name", "opus", "high"),
            ("error_line", "cmd"), said("dry-run", "text", session="n-name")])

    def test_the_record_of_a_session(self):
        ops = Script(task(), drift_warning="", session_entry=(None, "note"))
        rules.record_verifier(ops.task, ops, "verifying", 2, "n-name", "f-folder", "opus", HEAD, "said", 5.0)
        self.assertEqual(ops.log, [("drift_warning", "f-folder", HEAD), ("session_entry", 2, "n-name", "f-folder", "said", "opus", 5.0),
                                   ("write", {"phase": "verifying"}, {"unset": ("launching",)})])

    def test_the_options_of_a_resume(self):
        t = task(revision=3)
        ops = Script(t, tier_choice="std", verifier_model=None, resume_options=[])
        rules.revision_options(t, context(), ops, args(model="m"), entry(model="haiku"), "n-name")
        self.assertEqual([c[0] for c in ops.log], ["error_line", "tier_choice", "verifier_model", "resume_options"])
        self.assertIn("(run.py verify 1 --again", ops.log[0][1])
        self.assertEqual(ops.log[1:], [("tier_choice",), ("verifier_model", "std"), ("resume_options", "n-name-r3", "haiku", None)])

    def test_the_whole_resume_of_a_verifier(self):
        s = session(row={"pid": 3})
        self.stubbed(entry_session=lambda *a: s)
        t = task(revision=3)
        ops = Script(t, wait_for_exit=True, plugin_field={}, clock=9.0, new_row=None,
                     resume=delivery_rules.Resumed(True, "", "", None))
        rules.resume_verifier(t, ops, "verifying", 2, "n-name", "f-folder", entry(model="opus"), ["o"], "/b")
        pointer = "agentic-team: task 1 attempt 2 revision 3: read /b and follow it."
        self.assertEqual(ops.log, [
            ("stop_session", "v1"), ("wait_for_exit", s), ("plugin_field",),
            ("mark_launching", {"kind": "verify", "attempt": 2, "name": "n-name", "worktree": "f-folder", "model": "opus",
                                "resumed_from": "v1", "revision": 3}),
            ("clock",), ("resume", "full", ["o"], pointer, "f-folder"), ("new_row", "f-folder", 9.0, {"v1"}),
            ("forget_stopped", "v1"), ("write", {"phase": "verifying"}, {"unset": ("launching",)})])

    def test_the_whole_resume_in_a_revision(self):
        def stubbed(name, out=None):
            return lambda *a: ops.log.append((name,)) or out
        self.stubbed(place_revision=stubbed("place"), push_ci_ref=stubbed("push"), revision_options=stubbed("options", ["o"]),
                     resume_verifier=stubbed("resume", ("v1", {"id": "a"})))
        t = task(revision=3)
        ops = Script(t, render_revision="text", write_brief="/b")
        row, judged = worker(), vrow(7, author="n-name")
        rules.verify_resume(t, context(), ops, args(), 2, [judged, VerifyResumeTest.MARK], row, HEAD, entry("n-name", "f-folder"),
                            "role", True)
        self.assertEqual(ops.log, [
            ("next_phase", "verify"), ("place",), ("push",),
            ("render_revision", 2, 3, "n-name", "f-folder", OTHER, HEAD, row, judged, "role"), ("options",),
            ("clear_report", "f-folder", "n-name"), ("write_brief", "task-1-2-verify-r3.md", "text"), ("resume",),
            said("verifying", f"resumed verifier v1 as a for revision 3, ref {HEAD} (from {OTHER[:7]}) seat f-folder; brief /b",
                 session="n-name")])

    def test_the_folder_that_moves_checks_the_cap_first(self):
        ops = Script(task(), dirty_reason="", checkout=(True, ""))
        rules.place_revision(ops.task, context(), ops, args(), "f-folder", HEAD)
        self.assertEqual(ops.log, [("dirty_reason", "f-folder"), ("check_cap", False), ("checkout", "f-folder", HEAD),
                                   ("move_branch", "worktree-f-folder", HEAD)])

    def test_the_whole_revision(self):
        t = task(revision=3, phase="verdict_failed",
                 sessions=[entry("w-1", kind="task", sid="s"), entry("v-1", sid="v")])
        self.stubbed(stash_leftovers=lambda task_, ops_, attempt: ops.log.append(("stash", attempt)))
        row = vrow(7)
        ops = Script(t, orders=types.SimpleNamespace(stop=False, stop_line=""), refuse_unless_running=2, rows=[worker()],
                     revision_possible=(True, ""), verify_role=None, premise_gate={"premise": "p"}, busy_rows=[],
                     revise_findings=(row, ["a", "b"]), add_row={"id": 20}, file_message={"id": 21}, deliver="socket")
        a = args()
        rules.revise(t, context(), ops, a)
        rows = [worker()]
        mark = f"Revision: 4\nFrom: verify #7\nHead: {HEAD}\nVerifier: v-1\nWorker: w-1\n"
        self.assertEqual(ops.log, [
            ("restore_sessions",), ("orders",), ("refuse_unless_running",), ("rows",), ("revision_possible", rows),
            ("verify_role",), ("refuse_unready",), ("premise_gate", rows, a), ("busy_rows", "verify", 2, rows), ("check_cap", False),
            ("revise_findings", rows), ("stash", 2), ("archive_report", "w-1", 3), ("add_row", "revise", 2, "manager", "OPEN", mark),
            ("transition", "revise", {"unset": ("verdict", "verdict_ref"), "revision": 4, "premise": "p"}),
            ("file_message", 2, "steer", "manager", "SENT", rules.finding_steer(row, ["a", "b"], 4, "p")),
            ("deliver", {"id": 21}, "w-1-r4"),
            said("revised", "revision 4 (row #20): 2 findings (F1-F2 in steer #21) sent to w-1; posted to its socket; the worker's "
                            "ack proves delivery", "run.py record")])

    def test_a_refused_revision_says_the_old_path(self):
        ops = Script(task(phase="verdict_failed"), orders=types.SimpleNamespace(stop=False, stop_line=""), refuse_unless_running=2,
                     rows=[], revision_possible=(False, "why"), retry_next="R")
        self.refused(lambda: rules.revisable(ops.task, ops, args()))
        self.assertEqual(ops.log[-1], ("retry_next", 2, {"lead": "fix round: "}))

    def test_the_warnings_of_ci_refs_and_the_names_of_the_ref(self):
        t = task(ci_refs=[{"ref": "a", "attempt": 1}])
        ops = Script(t, delete_branch=(False, "boom"), remote_head=request_rules.RemoteHead(False, "", ""))
        rules.drop_ci_refs(t, context(), ops)
        self.assertEqual([c[0] for c in ops.log], ["delete_branch", "remote_head", "say", "write"])


class OrderTest(Case):
    """What a refusal or a side path must not have done, and calls that must happen once."""

    def names(self, ops):
        return [c[0] for c in ops.log]

    def test_a_ci_refusal_touches_nothing_later(self):
        ops = Script(task())
        self.refused(lambda: rules.verify_ci(ops.task, context(), ops, args(ref="x"), "t"))
        self.assertEqual(ops.log, [])
        ops = Script(task(), refuse_unless_running=2, worker_for=([worker(), vrow(9, author="ci")], worker()))
        self.refused(lambda: rules.verify_ci(ops.task, context(), ops, args(), "t"))
        self.assertEqual(self.names(ops), ["refuse_unless_running", "worker_for"])

    def test_the_judged_run_reads_the_kind_without_refusing(self):
        rows = [vrow(9, "test-verified", "ci")]
        self.stubbed(ci_evaluate=lambda *a: rows)
        t = task(pushed=FULL, pr_branch="pr")
        ops = Script(t, refuse_unless_running=2, worker_for=([worker()], worker()), branch_at=("br", HEAD), publish=True,
                     runs=["r"], verify_kind="code")
        rules.verify_ci(t, context(), ops, args(), "t")
        self.assertIn(("verify_kind", {"strict": False}), ops.log)

    def test_the_kind_of_a_ci_ref_is_read_once(self):
        ops = Script(task(), verify_kind="code")
        rules.refuse_ci_ref(context(), ops, HEAD)
        self.assertEqual(ops.log, [("verify_kind",)])

    def test_the_head_of_the_task_worktree_is_compared_with_the_commit_of_the_ref(self):
        ref = HEAD[:12]
        ops = Script(task(), has_task_worktree=True, changed_files=[], head_in=OTHER, commit_of=HEAD)
        rules.verifier_seat_choice(task(), context(), ops, 2, worker(), ref, [])
        self.assertEqual(ops.log[-1], ("commit_of", ref))
        ops = Script(task(), changed_files=[], head_in=OTHER, commit_of=HEAD)
        self.refused(lambda: rules.place_revision(ops.task, context(), ops, args(), "task-1", ref))
        self.assertEqual(ops.log[-1], ("commit_of", ref))

    def test_the_newest_row_of_a_kept_verifier_gives_its_age(self):
        rows = [vrow(3, at="old"), vrow(7, at="new")]
        ops = Script(task(), sessions=[], stopped_ids=set(), has_folder=True, has_transcript_of=True, minutes_since=0)
        rules.resume_reason(task(), context(), ops, entry(), rows)
        self.assertEqual(ops.log[-1], ("minutes_since", "new"))

    def test_an_early_reason_reads_nothing_later(self):
        ops = Script(task())
        rules.resume_reason(task(), context(), ops, entry(sessionId=None), [])
        self.assertEqual(ops.log, [])
        ops = Script(task(), sessions=[session(state="failed")])
        rules.resume_reason(task(), context(), ops, entry(), [])
        self.assertEqual(self.names(ops), ["sessions"])

    def test_the_entry_is_read_after_the_ids_are_filled(self):
        t = task(revision=1)
        seen = []
        self.stubbed(resume_reason=lambda task_, ctx, ops_, e, rows: seen.append(e["id"]) or "why")
        ops = Script(t, fill_session_ids=lambda: t["meta"].update(sessions=[entry()]))
        rules.revision_verifier(t, context(), ops, args(), 2, [], worker())
        self.assertEqual(seen, ["v1"])

    def test_the_last_judgement_goes_into_the_brief(self):
        self.stubbed(place_revision=lambda *a: None, revision_options=lambda *a: [], show_dry_run=lambda *a: None)
        t = task(revision=1)
        ops = Script(t, render_revision="text")
        rules.verify_resume(t, context(), ops, args(dry_run=True), 2, [vrow(3), vrow(7)], worker(), HEAD, entry(), "role")
        self.assertEqual(ops.log[1][8]["id"], 7)
        self.assertEqual(self.names(ops), ["next_phase", "render_revision", "error_line"])

    def test_a_resumed_entry_with_no_name_uses_its_folder(self):
        self.stubbed(place_revision=lambda *a: None, revision_options=lambda *a: [], show_dry_run=lambda *a: None)
        t = task(revision=1)
        ops = Script(t, render_revision="text")
        rules.verify_resume(t, context(), ops, args(dry_run=True), 2, [], worker(), HEAD, entry(name=None, worktree="f"), "r")
        self.assertEqual(ops.log[1][3:5], ("f", "f"))

    def test_a_task_without_meta(self):
        bare = {"id": 1}
        self.assertEqual(rules.verify_mode(bare, True), "session")
        self.assertEqual(rules.ci_refs(bare), [])
        self.assertIsNone(rules.ci_target(bare, context(), Script(bare), []))
        ops = Script(bare, target_ref="t", merge_base="M")
        self.assertEqual(rules.verify_base(bare, ops, HEAD)[0], "M")
        ops = Script({"id": 1}, tier_choice="std", verifier_model=None)
        self.assertEqual(rules.new_verifier_model(ops.task, ops, args()), ("opus", None))

    def checked(self, ref="x" * 40, **given):
        """The calls of `verify` with every rule after the ignores logged as a call of its own."""
        def logged(name, out):
            return lambda *a: log.append((name,)) or out
        log = []
        names = {"judged_ref": HEAD, "settled_verifiers": [], "revision_verifier": (None, "why"),
                 "verifier_seat_choice": ("own", "own why"), "stop_over_verifiers": None, "verifier_place": ("n", "n", 1),
                 "new_verifier_model": ("opus", None), "verify_skill": ("head", "p"), "verify_base": None,
                 "start_verifier": (None, "s", 1.0), "record_verifier": ("", "")}
        self.stubbed(**{name: logged(name, out) for name, out in names.items()})
        ops = Script(task(), refuse_unless_running=2, verify_role="r", verify_kind="code",
                     worker_for=([], worker()), full_sha_of=FULL, render_verify="text", **given)
        ops.log = log
        rules.verify(ops.task, context(), ops, args())
        return [c[0] for c in log]

    def test_the_order_of_the_rules_of_verify(self):
        self.assertEqual(self.checked()[8:], [
            "judged_ref", "ignore_reports", "ignore_scratch", "settled_verifiers", "full_sha_of", "revision_verifier",
            "verifier_seat_choice", "stop_over_verifiers", "verifier_place", "new_verifier_model", "check_cap", "verify_skill",
            "verify_base", "render_verify", "say", "start_verifier", "record_verifier", "say"])

    def test_a_refused_mode_comes_after_the_session_rows_are_restored(self):
        ops = Script(task(verify_mode="bad"))
        self.refused(lambda: rules.verify(ops.task, context(), ops, args()))
        self.assertEqual(ops.log, [("restore_sessions",)])

    def test_a_folder_that_cannot_move_checks_no_cap(self):
        ops = Script(task(), dirty_reason="x")
        self.refused(lambda: rules.place_revision(ops.task, context(), ops, args(), "f", HEAD))
        self.assertEqual(self.names(ops), ["dirty_reason"])
        ops = Script(task(), changed_files=[" M a"])
        self.refused(lambda: rules.place_revision(ops.task, context(), ops, args(), "task-1", HEAD))
        self.assertEqual(self.names(ops), ["changed_files"])
        ops = Script(task(), dirty_reason="", checkout=(False, "bad"))
        self.refused(lambda: rules.place_revision(ops.task, context(), ops, args(), "f", HEAD))
        self.assertEqual(self.names(ops), ["dirty_reason", "check_cap", "checkout"])

    def test_a_failed_resume_looks_up_no_row_and_is_noted_once(self):
        self.stubbed(entry_session=lambda *a: session())
        ops = Script(task(revision=1), plugin_field={}, clock=1.0, resume=delivery_rules.Resumed(False, "", "bad", None))
        self.refused(lambda: rules.resume_verifier(ops.task, ops, "v", 2, "n", "f", entry(), [], "/b"))
        self.assertEqual(self.names(ops), ["plugin_field", "mark_launching", "clock", "resume", "note_failed_start"])

    def test_a_stash_that_fails_is_not_said(self):
        ops = Script(task(sessions=[entry()]), is_task_folder=True, changed_files=[" M a"], stash=(False, "no"))
        self.refused(lambda: rules.stash_leftovers(ops.task, ops, 2))
        self.assertEqual(self.names(ops), ["is_task_folder", "changed_files", "stash"])

    def refusal(self, **given):
        t = given.pop("t", None) or task(phase="verdict_failed")
        ops = Script(t, **{"orders": types.SimpleNamespace(stop=False, stop_line=""), **given})
        message = self.refused(lambda: rules.revisable(t, ops, args()))[0]
        return message, self.names(ops)[2:]

    def test_each_refusal_of_revise_stops_there(self):
        self.assertEqual(self.refusal(orders=types.SimpleNamespace(stop=True, stop_line="S"))[1], [])
        self.assertEqual(self.refusal(t=task(phase="reported"), refuse_unless_running=2, rows=[])[1],
                         ["refuse_unless_running", "rows"])
        self.assertEqual(self.refusal(refuse_unless_running=2, rows=[], revision_possible=(False, "w"), retry_next="R")[1],
                         ["refuse_unless_running", "rows", "revision_possible", "retry_next"])
        self.assertEqual(self.refusal(refuse_unless_running=2, rows=[], revision_possible=(True, ""), verify_role=None,
                                      premise_gate={}, busy_rows=[session()])[1][-1], "busy_rows")

    def test_a_revision_with_no_report_and_names_that_fall_back(self):
        self.stubbed(revisable=lambda *a: (2, [], {}), stash_leftovers=lambda *a: None)
        for worker_row in (None, {**worker(), "body": None}, worker("")):
            rows = [worker_row] if worker_row else []
            self.stubbed(revisable=lambda *a, rows=rows: (2, rows, {}))
            t = task(revision=4, phase="verdict_failed", sessions=[{"id": "s", "kind": "task", "attempt": 2}])
            ops = Script(t, revise_findings=(vrow(7), ["a"]), add_row={"id": 20}, file_message={"id": 21}, deliver="socket")
            rules.revise(t, context(), ops, args())
            self.assertIn("Head: None\n", ops.log[2][5])
            self.assertEqual(ops.log[5], ("deliver", {"id": 21}, "task-1-2-r5"))
            self.assertIn("sent to s;", ops.log[-1][2])


    def test_a_dirty_task_worktree_is_not_asked_for_its_head(self):
        ops = Script(task(), has_task_worktree=True, changed_files=[" M a"])
        rules.verifier_seat_choice(task(), context(), ops, 2, worker(), HEAD, [])
        self.assertEqual(self.names(ops), ["has_task_worktree", "changed_files"])

    def test_a_task_with_no_phase_is_said_to_have_none(self):
        t = {"id": 1, "status": "pending", "meta": {}}
        self.assertIn("in phase none,", self.refusal(t=t, refuse_unless_running=2, rows=[])[0])

    def test_a_revision_of_a_task_without_meta_names_the_worker_report(self):
        self.stubbed(revisable=lambda *a: (2, [], {}), stash_leftovers=lambda *a: None)
        ops = Script({"id": 1, "meta": {"phase": "verdict_failed"}}, revise_findings=(vrow(7), ["a"]), add_row={"id": 20}, file_message={"id": 21}, deliver="socket")
        rules.revise(ops.task, context(), ops, args())
        self.assertEqual(ops.log[1], ("archive_report", "None", 0))


class EdgeTest(Case):
    def test_a_head_too_short_to_be_a_commit_is_not_the_pushed_one(self):
        t = task(verify_mode="ci:t", pushed=HEAD)
        self.assertIsNone(rules.ci_target(t, context(), Script(t), [worker("aaaa")]))

    def test_only_a_test_verified_level_gets_the_note_of_the_kind(self):
        row = vrow(9, "verify-failed", "v")
        ops = Script(task())
        rules.emit_verified(task(), context(), ops, 2, row, "schema")
        self.assertEqual(ops.log[0], said("verified", "Verdict verify-failed by v (result #9)", "run run.py close 1"))

    def test_a_replacing_verifier_with_none_recorded_takes_the_configured_seat(self):
        t = task()
        ops = Script(t)
        self.assertEqual(rules.verifier_seat_choice(t, context(seat="own"), ops, 2, worker(), HEAD, [], "why"), ("own", None))
        self.assertEqual(ops.log, [])

    def place(self, seat, folders):
        ops = Script(task(), sessions_of=[], worktree_folders=folders, verifier_branches=[])
        return rules.verifier_place(ops.task, context(), ops, args(again=True), 2, HEAD, seat), ops

    def test_only_a_folder_of_this_task_and_attempt_is_looked_at_for_reuse(self):
        found, ops = self.place("own", ["verify-9-2", "verify-1-9"])
        self.assertEqual(found, ("verify-1-2", "verify-1-2", 1))
        self.assertEqual([c[0] for c in ops.log], ["sessions_of", "worktree_folders", "verifier_branches"])

    def test_the_task_seat_looks_at_no_folder_for_reuse(self):
        found, ops = self.place("task", ["verify-1-2"])
        self.assertEqual(found, ("verify-1-2-2", "task-1", 2))
        self.assertEqual([c[0] for c in ops.log], ["sessions_of", "worktree_folders", "verifier_branches"])

    def test_a_folder_that_cannot_serve_is_not_reused(self):
        self.stubbed(folder_reusable=lambda ops, folder, ref: False)
        self.assertEqual(self.place("own", ["verify-1-2"])[0], ("verify-1-2-2", "verify-1-2-2", 2))

    def test_a_revision_whose_session_cannot_be_recorded_writes_the_phase_only(self):
        ops = Script(task(revision=2), session_entry=(None, "note"), drift_warning="")
        self.assertEqual(rules.record_verifier(ops.task, ops, "verifying", 2, "n", "f", "opus", HEAD, "said", 5.0), ("note", ""))
        self.assertEqual(ops.log[-1], ("write", {"phase": "verifying"}, {"unset": ("launching",)}))

    def test_the_old_head_comes_from_the_revise_row_of_this_attempt(self):
        self.stubbed(place_revision=lambda *a: None, revision_options=lambda *a: [], resume_verifier=lambda *a: ("v1", None))
        head = f"Head: {HEAD}\n"
        rows = [VerifyResumeTest.MARK, {"id": 10, "kind": "revise", "attempt": 1, "author": "manager", "body": head},
                {"id": 11, "kind": "note", "attempt": 2, "author": "manager", "body": head}]
        ops = Script(task(revision=1), render_revision="text", write_brief="/b")
        rules.verify_resume(ops.task, context(), ops, args(), 2, rows, worker(), FULL, entry(), "role")
        self.assertEqual(next(c for c in ops.log if c[0] == "render_revision")[5], OTHER)

    def test_a_verifier_with_no_name_is_named_by_its_id(self):
        self.stubbed(revisable=lambda *a: (2, [worker()], {}), stash_leftovers=lambda *a: None)
        t = task(phase="verdict_failed", sessions=[{"id": "v9", "kind": "verify", "attempt": 2}])
        ops = Script(t, revise_findings=(vrow(7), ["a"]), add_row={"id": 20}, file_message={"id": 21}, deliver="socket")
        rules.revise(t, context(), ops, args())
        self.assertIn("Verifier: v9\n", ops.log[2][5])


class BoundaryTest(unittest.TestCase):
    """What keeps the rule module apart from the shell."""

    def tree(self, name):
        with open(os.path.join(SCRIPTS, name)) as fh:
            return ast.parse(fh.read())

    def test_the_rules_reach_nothing_outside_their_arguments(self):
        banned = {"run", "board", "subprocess", "os", "socket", "shutil", "config", "mailbox", "sqlite3"}
        for node in ast.walk(self.tree("verify_rules.py")):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                found = [node.module] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
                self.assertEqual(banned & set(found), set())
            elif isinstance(node, ast.FunctionDef):
                self.assertNotIn("run", [a.arg for a in node.args.args + node.args.kwonlyargs], node.name)

    def test_no_rule_module_is_long(self):
        with open(os.path.join(SCRIPTS, "verify_rules.py")) as fh:
            self.assertLessEqual(sum(1 for _ in fh), 900)

    def test_the_shell_has_the_methods_of_the_protocol_with_their_signatures(self):
        own = {n for shell in (verifying.VerifyShell, task_facts.CheckShell) for n in vars(shell) if not n.startswith("_")}
        self.assertEqual(own - set(OPS), set())

        def parameters(function):
            return [(p.name, p.kind, p.default) for p in inspect.signature(function).parameters.values()]
        for name in OPS:
            with self.subTest(name):
                self.assertEqual(parameters(getattr(verifying.VerifyShell, name)), parameters(OPS[name]))

    def test_only_listed_shell_methods_print_or_decide(self):
        found = [m for name in ("CheckShell", "VerifyShell") for m in rule_boundaries.shell_methods(name, inherited=False)]
        for method in found:
            self.assertFalse(rule_boundaries.emits(method), f"VerifyShell.{method.name} prints; a rule does that")
        self.assertEqual(rule_boundaries.printing_methods(found), SHELL_PRINTS)


# helpers and rules outside this family that decide and print, each behind one method that calls it unchanged
SHELL_PRINTS = {"check_cap", "deliver", "escalation_hint", "premise_gate", "publish", "render_verify", "role_size_warning",
                "stop_verifiers", "verify_kind", "verify_role"}


if __name__ == "__main__":
    unittest.main()
