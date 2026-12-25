"""The rules that close a task and merge it (scripts/close_rules.py), with scripted answers in place of git, claude, the code
host and Taskgraph: no test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import copy
import inspect
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, SCRIPTS)

import close_rules as rules  # noqa: E402
import events  # noqa: E402
import host as codehost  # noqa: E402
import lifecycle  # noqa: E402

HEAD, OTHER = "a" * 40, "b" * 40
BASE, NEW = "c" * 40, "d" * 40
PATCH = "p" * 40


def methods(protocol):
    """{name: function} of the methods that `protocol` declares."""
    return {name: value for cls in reversed(protocol.__mro__) for name, value in vars(cls).items()
            if callable(value) and not name.startswith("_")}


SCRIPTS_MADE = []  # the scripts of the case that runs now


class Script:
    """The `ops` of a rule test for `task`, with the methods of `protocol`. `log` holds every call in order, as (name,
    arguments...) with the keyword arguments in a last dict. An ask gives its prepared answer (an exception is raised, a
    function is called with the arguments); an act changes the meta of the task as run.py does, and needs no answer. An
    ask with no answer fails, and so does an answer that the rule never asked for (Case.tearDown)."""

    def __init__(self, task, protocol=rules.CloseOps, **answers):
        self.methods = methods(protocol)
        assert not set(answers) - set(self.methods), f"not a method of {protocol.__name__}: {set(answers) - set(self.methods)}"
        self.task, self.answers, self.log, self.asked = task, answers, [], set()
        SCRIPTS_MADE.append(self)

    def __getattr__(self, name):
        if name not in self.__dict__.get("methods", {}):
            raise AttributeError(name)
        declared = self.methods[name]
        act = inspect.signature(declared).return_annotation is None

        def call(*args, **kw):
            inspect.signature(declared).bind(self, *args, **kw)
            self.log.append(copy.deepcopy((name, *args, *([kw] if kw else []))))
            if name not in self.answers:
                if not act:
                    raise AssertionError(f"the rule asked {name}{args}, which this case does not expect")
                self.mirror(name, *args, **kw)
                return None
            self.asked.add(name)
            answer = self.answers[name]
            if isinstance(answer, BaseException):
                raise answer
            answer = answer(*args, **kw) if callable(answer) else answer
            if act:
                self.mirror(name, *args, **kw)
            return answer
        return call

    def mirror(self, name, *args, **kw):
        """What run.py writes into a task dict for the act `name`."""
        if name == "say":
            assert args[0] in events.EVENTS, f"event {args[0]!r} is not in scripts/events.py"
        elif name == "write":
            self.written(*args, **kw)
        elif name == "mark_merge":
            self.marked(*args)
        elif name == "unmark_merge":
            args[0]["meta"].pop("merge_requested", None)
        elif name in ("mark_merged", "finish_merged"):
            self.merged(*args)

    def written(self, meta=None, unset=None):
        held = self.task.setdefault("meta", {})
        held.update(meta or {})
        for key in unset or ():
            held.pop(key, None)

    def marked(self, *args):
        task, head, by, batch = (*args, None)[:4] if isinstance(args[0], dict) else (self.task, *args, None)
        task.setdefault("meta", {})["merge_requested"] = {"head": head, "by": by, **({"batch": batch} if batch else {})}

    def merged(self, by=None):
        meta = self.task.setdefault("meta", {})
        meta.pop("merge_requested", None)
        if by:
            meta.setdefault("merged_at", "now")
            meta.setdefault("merged_by", by)
        meta["phase"] = "merged"
        self.task["status"] = "done"


class Case(unittest.TestCase):
    def setUp(self):
        SCRIPTS_MADE.clear()

    def tearDown(self):
        for ops in SCRIPTS_MADE:
            self.assertEqual(set(ops.answers) - ops.asked, set(), "answers that the rule never asked for")

    def refused(self, call):
        """(message, code) of the refusal that `call()` raises."""
        with self.assertRaises(lifecycle.Refused) as caught:
            call()
        return str(caught.exception), caught.exception.code


def answers(*values):
    """An answer that gives `values` one after the other."""
    left = iter(values)
    return lambda *args, **kw: next(left)


def orders(level="any", stop=None, enabled=False, pr_manager=False):
    return types.SimpleNamespace(level=level, merge=level == "any", stop=stop is not None, stop_line=stop, pr_manager=pr_manager,
                                 rules={"enabled": enabled})


def context(pr_mode=False, dry_run=False, readonly=False, rounds_cap=2):
    return rules.CloseContext(pr_mode, dry_run, readonly, "origin", "squash", rounds_cap)


PR_MODE = context(pr_mode=True)


def task(status="in_progress", attempt=2, tid=1, depends_on=(), **meta):
    return {"id": tid, "type": "task", "status": status, "title": "Make it", "depends_on": [{"id": d} for d in depends_on],
            "meta": {**({"attempt": attempt} if attempt else {}), **meta}}


def waiting(**meta):
    """A closed task that waits for its merge."""
    return task(**{"phase": "awaiting_merge", "verdict_ref": HEAD, "verdict": "test-verified", **meta})


def worker_row(head=HEAD, branch="worktree-task-1", worktree="/w/task-1", rid=5):
    lines = [f"Head: {head}" if head else "", f"Branch: {branch}" if branch else "", f"Worktree: {worktree}" if worktree else ""]
    return {"id": rid, "kind": "task", "attempt": 2, "status": "PASS", "author": "worker", "body": "\n".join(lines) + "\n"}


def verify_row(level="test-verified", author="verifier-1", head=HEAD, rid=9, status="PASS", body=None):
    return {"id": rid, "kind": "verify", "attempt": 2, "status": status, "author": author,
            "body": body if body is not None else f"Verdict: {level}\n" + (f"Head: {head}\n" if head else "")}


def options(verdict=None, override=None, ran=None, ref=None):
    return rules.CloseOptions(verdict, override, ran, ref)


def decision_row(choice, by="owner via run.py, decision #4"):
    return types.SimpleNamespace(choice=choice, by=by)


def session(sid="s1", row="the row"):
    return types.SimpleNamespace(sid=sid, row=row)


def names(log):
    return [call[0] for call in log]


ORDERS = ("orders",)


class ChooseVerdictTest(Case):
    def choose(self, given, rows, t=None, **answered):
        ops = Script(t or task(), **answered)
        return rules.choose_verdict(ops.task, ops, given, rows, 2, HEAD), ops.log

    def refusal(self, given, rows, t=None, **answered):
        ops = Script(t or task(), **answered)
        said = self.refused(lambda: rules.choose_verdict(ops.task, ops, given, rows, 2, HEAD))
        return said, ops.log

    def test_the_newest_verifier_verdict_counts(self):
        rows = [worker_row(), verify_row("verify-failed", rid=8), verify_row("test-verified", rid=9),
                verify_row("check-only", author="manager", rid=10)]
        for given in (options(), options(verdict="test-verified")):
            with self.subTest(given.verdict):
                self.assertEqual(self.choose(given, rows, unlabelled_failure=None),
                                 (("test-verified", False, None), [("unlabelled_failure", rows[2])]))

    def test_a_failure_with_no_blocking_line_is_not_taken(self):
        rows = [verify_row("verify-failed")]
        self.assertEqual(self.refusal(options(), rows, unlabelled_failure="the problem"),
                         (("run.py verify 1 --again (the verifier's report has no blocking: line: the problem)", 2),
                          [("unlabelled_failure", rows[0])]))

    def test_another_verdict_needs_a_reason(self):
        self.assertEqual(self.refusal(options(verdict="artifact-verified"), [verify_row()]),
                         (('verifier verifier-1 said test-verified (result #9); to change it, pass --override-verifier "<reason>" '
                           "with evidence in --ran, or run run.py verify 1 --again", 2), []))

    def test_a_reason_overrides_down_to_a_failure_without_evidence(self):
        rows = [verify_row()]
        for wanted in ("verify-failed", "verify-blocked"):
            with self.subTest(wanted):
                self.assertEqual(self.choose(options(verdict=wanted, override="why"), rows),
                                 ((wanted, True, ("test-verified", rows[0])), []))

    def test_a_downgrade_of_a_passing_verdict_needs_no_evidence(self):
        rows = [verify_row("artifact-verified")]
        self.assertEqual(self.choose(options(verdict="test-verified", override="why"), rows)[0],
                         ("test-verified", True, ("artifact-verified", rows[0])))

    def test_an_upgrade_needs_evidence(self):
        rows = [verify_row()]
        for ran in (None, "ran it", "run 12345"):
            with self.subTest(ran):
                self.assertEqual(self.refusal(options("artifact-verified", "why", ran), rows)[0],
                                 ("an upgrade from test-verified to artifact-verified needs evidence in --ran: a CI run id or URL, "
                                  "or an artifact link", 2))
        for ran in ("https://ci/1", "CI run 123456"):
            with self.subTest(ran):
                self.assertEqual(self.choose(options("artifact-verified", "why", ran), rows)[0],
                                 ("artifact-verified", True, ("test-verified", rows[0])))

    def test_a_verdict_with_no_rank_counts_as_the_lowest(self):
        said = self.refusal(options("check-only", "why"), [verify_row("odd")])[0]
        self.assertIn("an upgrade from odd to check-only needs evidence", said[0])

    def test_a_failed_verdict_is_not_overridden_to_a_pass(self):
        for t, step in ((task(), "a fix round (run.py launch 1)"),
                        (task(round_from=HEAD, round="rebase"),
                         "a new round (run.py round 1 --cancel (the task waits again at aaaaaaa), then run.py round 1 rebase "
                         "for a new round)")):
            with self.subTest(step):
                said = self.refusal(options("test-verified", "why", "https://ci/1"), [verify_row("verify-failed")], t)[0]
                self.assertEqual(said, (f"a verify-failed verdict needs {step}, not an override", 2))

    def test_what_the_owner_sent_back_is_dropped_once_the_owner_approves_it(self):
        rows = [verify_row("test-verified", rid=8), verify_row("verify-failed", author="owner", rid=9)]
        self.assertEqual(self.choose(options(), rows, approved_after_all=True, unlabelled_failure=None),
                         (("test-verified", False, None), [("approved_after_all",), ("unlabelled_failure", rows[0])]))
        self.assertEqual(self.choose(options(), rows, approved_after_all=False, unlabelled_failure=None),
                         (("verify-failed", False, None), [("approved_after_all",), ("unlabelled_failure", rows[1])]))

    def test_with_only_the_owners_row_approved_the_task_has_no_verdict(self):
        rows = [verify_row("verify-failed", author="owner")]
        self.assertEqual(self.choose(options("test-verified"), rows, approved_after_all=True, verifier_reasons=[]),
                         (("test-verified", True, None), [("approved_after_all",), ("verifier_reasons", HEAD)]))

    def test_a_row_with_no_verdict_line_does_not_count(self):
        rows = [verify_row(body="nothing here\n")]
        self.assertEqual(self.choose(options("check-only"), rows)[0], ("check-only", True, None))

    def test_there_is_nothing_to_override_without_a_verifier(self):
        self.assertEqual(self.refusal(options("test-verified", "why"), [worker_row()]),
                         (("#1 has no verifier verdict to override; pass --verdict alone", 2), []))

    def test_a_change_that_needs_a_verifier_takes_no_passing_verdict_of_the_manager(self):
        for given in (None, "test-verified", "artifact-verified"):
            with self.subTest(given):
                self.assertEqual(self.refusal(options(given), [worker_row()], verifier_reasons=["one", "two"]),
                                 (("#1 has no verifier verdict and needs one: one; two; run run.py verify 1", 2),
                                  [("verifier_reasons", HEAD)]))

    def test_the_manager_gives_the_verdict_when_nothing_asks_for_a_verifier(self):
        self.assertEqual(self.choose(options("test-verified"), [worker_row()], verifier_reasons=[]),
                         (("test-verified", True, None), [("verifier_reasons", HEAD)]))
        self.assertEqual(self.choose(options("verify-failed"), [worker_row()]), (("verify-failed", True, None), []))

    def test_without_any_verdict_the_refusal_names_the_workers_worktree(self):
        for row, where in ((worker_row(), "/w/task-1"), (worker_row(worktree="None"), "the worker's worktree")):
            with self.subTest(where):
                self.assertEqual(self.refusal(options(), [row], verifier_reasons=[])[0],
                                 (f"#1 has no verifier verdict; rerun VERIFY in {where} and pass --verdict L, "
                                  "or run run.py verify 1", 2))


class JudgeCloseTest(Case):
    def judge(self, given=None, rows=None, t=None, worker=None, **answered):
        ops = Script(t or task(), **answered)
        worker = worker or worker_row()
        return rules.judge_close(ops.task, ops, given or options(), rows if rows is not None else [worker], 2, worker), ops.log

    def test_the_verifiers_verdict_for_the_workers_head(self):
        rows = [worker_row(), verify_row()]
        judged, log = self.judge(rows=rows, unlabelled_failure=None, branch_at=("worktree-task-1", HEAD))
        self.assertEqual(judged, rules.Judged("test-verified", False, None, HEAD, "worktree-task-1", None))
        self.assertEqual(log, [("unlabelled_failure", rows[1]), ("branch_at", 2, rows[0], HEAD)])

    def test_the_managers_verdict_outside_a_round(self):
        judged, log = self.judge(options("verify-failed"), branch_at=("worktree-task-1", HEAD))
        self.assertEqual(judged, rules.Judged("verify-failed", True, None, HEAD, "worktree-task-1", None))
        self.assertEqual(names(log), ["branch_at"])

    def test_with_no_verdict_from_anyone_a_round_is_asked_first(self):
        ops = Script(task(), round_carry=None, verifier_reasons=[])
        self.refused(lambda: rules.judge_close(ops.task, ops, options(), [worker_row()], 2, worker_row()))
        self.assertEqual(ops.log, [("round_carry", HEAD), ("verifier_reasons", HEAD)])

    def test_the_verdict_comes_before_the_missing_head(self):
        ops = Script(task())
        row = worker_row(head="")
        said = self.refused(lambda: rules.judge_close(ops.task, ops, options("verify-failed"), [row], 2, row))
        self.assertEqual(said, ("no Head: in result #5; pass --ref", 2))
        self.assertEqual(ops.log, [])

    def test_output_outside_git_has_no_branch_to_check(self):
        for row, branch in ((worker_row(head="sha256 12", branch="out"), "out"), (worker_row(head="sha256 12", branch=""), "worktree-task-1")):
            with self.subTest(branch):
                judged, log = self.judge(options("verify-failed"), worker=row)
                self.assertEqual((judged.ref, judged.branch, log), ("sha256 12", branch, []))

    def test_the_ref_option_replaces_the_head(self):
        judged, log = self.judge(options("verify-failed", ref=OTHER), branch_at=("b", OTHER))
        self.assertEqual((judged.ref, judged.branch), (OTHER, "b"))
        self.assertEqual(log, [("branch_at", 2, worker_row(), OTHER)])

    def test_a_branch_that_moved_with_the_same_change_moves_the_ref(self):
        judged, log = self.judge(options("verify-failed"), branch_at=("worktree-task-1", NEW))
        self.assertEqual(judged.ref, NEW)
        self.assertEqual(log[-1], ("say", "rebased", "same change at ddddddd (verified at aaaaaaa); verdict_ref moves", {"attempt": 2}))

    def in_round(self, given=None, carry=("why", "why"), **answered):
        t = task(round_from=OTHER, round_verdict="artifact-verified")
        return self.judge(given, t=t, round_carry=answers(*carry), **answered)

    def test_a_round_with_the_same_change_keeps_the_rounds_verdict(self):
        judged, log = self.in_round(branch_at=("worktree-task-1", NEW), carry=("first", "why"))
        self.assertEqual(judged, rules.Judged("artifact-verified", False, None, NEW, "worktree-task-1", "first"))
        self.assertEqual(log, [("round_carry", HEAD), ("branch_at", 2, worker_row(), HEAD), ("round_carry", NEW),
                               ("say", "rebased", "same change at ddddddd (verified at aaaaaaa); verdict_ref moves", {"attempt": 2})])

    def test_a_ref_option_that_is_the_head_keeps_the_carry(self):
        judged, log = self.in_round(options(ref="aaaaaaa"), branch_at=("b", "aaaaaaa"), commit_of=HEAD)
        self.assertEqual(judged.carried, "why")
        self.assertEqual(log, [("round_carry", HEAD), ("branch_at", 2, worker_row(), "aaaaaaa"), ("commit_of", "aaaaaaa"),
                               ("commit_of", HEAD), ("round_carry", "aaaaaaa")])

    def test_a_ref_option_that_is_another_commit_needs_a_verdict(self):
        t = task(round_from=OTHER, round_verdict="artifact-verified")
        ops = Script(t, round_carry="why", branch_at=("b", NEW), commit_of=lambda ref: ref, verifier_reasons=[])
        row = worker_row()
        self.refused(lambda: rules.judge_close(t, ops, options(ref=NEW), [row], 2, row))
        self.assertEqual(ops.log, [("round_carry", HEAD), ("branch_at", 2, row, NEW), ("commit_of", NEW), ("commit_of", HEAD),
                                   ("verifier_reasons", NEW)])

    def test_a_branch_whose_new_head_the_round_does_not_carry_needs_a_verdict(self):
        t = task(round_from=OTHER, round_verdict="artifact-verified")
        ops = Script(t, round_carry=answers("why", None), branch_at=("b", NEW), verifier_reasons=[])
        row = worker_row()
        self.refused(lambda: rules.judge_close(t, ops, options(), [row], 2, row))
        self.assertEqual(ops.log, [("round_carry", HEAD), ("branch_at", 2, row, HEAD), ("round_carry", NEW), ("verifier_reasons", NEW)])


class UnjudgedTestsTest(Case):
    def refuse(self, rows, **answered):
        ops = Script(task(), **answered)
        rules.refuse_unjudged_tests(ops.task, ops, rows, 2, HEAD)
        return ops.log

    def said(self, rows, **answered):
        ops = Script(task(), **answered)
        said = self.refused(lambda: rules.refuse_unjudged_tests(ops.task, ops, rows, 2, HEAD))
        return said, ops.log

    def test_a_change_that_edits_no_test_is_not_looked_at(self):
        self.assertEqual(self.refuse([], test_edits=[]), [("test_edits", HEAD)])

    def test_the_judged_commit_itself_passes(self):
        rows = [verify_row(head="aaaaaaa"), verify_row(head=OTHER, author="owner"), verify_row(body="no verdict", head=OTHER)]
        self.assertEqual(self.refuse(rows, test_edits=["t.py"], commit_of=HEAD),
                         [("test_edits", HEAD), ("commit_of", "aaaaaaa"), ("commit_of", HEAD)])

    def test_the_same_change_under_another_commit_passes(self):
        self.assertEqual(self.refuse([verify_row(head=OTHER)], test_edits=["t.py"], commit_of=lambda ref: ref, same_change=(True, "")),
                         [("test_edits", HEAD), ("commit_of", OTHER), ("commit_of", HEAD), ("same_change", OTHER, HEAD)])

    REFUSAL = ("and aaaaaaa is another change that edits existing tests or test configuration: a; b; "
               "run run.py verify 1 --again --ref aaaaaaaaaaaa")

    def test_another_change_than_the_judged_one_is_refused(self):
        said, log = self.said([verify_row(head=OTHER)], test_edits=["a", "b"], commit_of=lambda ref: ref, same_change=(False, "diff"))
        self.assertEqual(said, (f"the verifier judged bbbbbbb, {self.REFUSAL}", 2))
        self.assertEqual(log[-1], ("same_change", OTHER, HEAD))

    def test_a_report_with_no_judged_commit_is_refused(self):
        for head in ("", "the branch"):
            with self.subTest(head):
                self.assertEqual(self.said([verify_row(head=head)], test_edits=["a", "b"]),
                                 ((f"the verifier judged no commit, {self.REFUSAL}", 2), [("test_edits", HEAD)]))

    def test_the_newest_verdict_is_the_judged_one(self):
        rows = [verify_row(head=OTHER, rid=1), verify_row(head=HEAD, rid=2)]
        self.assertEqual(self.refuse(rows, test_edits=["t"], commit_of=lambda ref: ref)[1], ("commit_of", HEAD))


class RecordVerdictTest(Case):
    MANAGER = rules.Judged("test-verified", True, None, HEAD, "b", None)

    def manual(self, judged=None, given=None, rows=()):
        ops = Script(task())
        rules.record_manual_verdict(ops, given or options("test-verified"), judged or self.MANAGER, list(rows), 2)
        return ops.log

    def test_the_managers_verdict_becomes_a_row(self):
        for level, status in (("test-verified", "PASS"), ("verify-failed", "ISSUES"), ("verify-blocked", "BLOCKED")):
            with self.subTest(level):
                self.assertEqual(self.manual(self.MANAGER._replace(level=level)),
                                 [("add_result", 2, status, f"Verdict: {level}\nRan: not stated\nHead: {HEAD}")])

    def test_an_override_names_what_it_overrides_and_says_so(self):
        judged = self.MANAGER._replace(override=("check-only", verify_row("check-only")))
        for ran, shown in (("CI 1", "CI 1"), (None, "not stated")):
            with self.subTest(shown):
                self.assertEqual(self.manual(judged, options("test-verified", "why", ran)), [
                    ("add_result", 2, "PASS", "Verdict: test-verified\nOverrides: check-only (result #9 by verifier-1)\n"
                     f"Reason: why\nRan: {shown}\nHead: {HEAD}"),
                    ("say", "override", "check-only by verifier-1 -> test-verified; why", {"attempt": 2})])

    def test_the_same_row_is_not_added_twice(self):
        body = f"Verdict: test-verified\nRan: not stated\nHead: {HEAD}"
        same = verify_row(author="manager", body=body)
        self.assertEqual(self.manual(rows=[same]), [])
        for other in ({**same, "status": "ISSUES"}, {**same, "body": body + "\n"}, {**same, "author": "verifier-1"}):
            with self.subTest(other):
                self.assertEqual(names(self.manual(rows=[other])), ["add_result"])
        self.assertEqual(names(self.manual(rows=[same, {**same, "status": "ISSUES"}])), ["add_result"])

    def test_a_carried_verdict_becomes_a_row_once(self):
        t = task(round_from=OTHER, round="rebase")
        judged = rules.Judged("test-verified", False, None, HEAD, "b", "the same change")
        body = f"Verdict: test-verified\nCarried: {OTHER} (rebase round: the same change)\nHead: {HEAD}\n"
        ops = Script(t)
        rules.record_carried_verdict(t, ops, judged, [verify_row(author="manager", body="other")], 2)
        self.assertEqual(ops.log, [("add_result", 2, "PASS", body)])
        ops = Script(t)
        rules.record_carried_verdict(t, ops, judged, [verify_row(author="manager", body=body)], 2)
        self.assertEqual(ops.log, [])
        ops = Script(t)
        rules.record_carried_verdict(t, ops, judged, [verify_row(author="verifier-1", body=body)], 2)
        self.assertEqual(names(ops.log), ["add_result"])

    def record(self, judged, passing, t=None):
        ops = Script(t or task(round_from=OTHER, round="rebase"))
        rules.record_verdict(ops.task, ops, options(judged.level), judged, [], 2, passing, "the phase")
        return ops.log

    def written(self, level, unset):
        return ("write", {"verdict": level, "verdict_ref": HEAD, "phase": "the phase"}, {"unset": unset})

    def test_a_pass_counts_for_the_model_check_and_ends_the_round(self):
        judged = rules.Judged("test-verified", False, None, HEAD, "b", None)
        self.assertEqual(self.record(judged, True), [("count_model_check",), self.written("test-verified", lifecycle.ROUND_FIELDS)])
        self.assertEqual(self.record(judged, True, task()), [("count_model_check",), self.written("test-verified", ())])

    def test_a_failure_keeps_the_round_and_counts_nothing(self):
        judged = self.MANAGER._replace(level="verify-failed")
        self.assertEqual(names(self.record(judged, False)), ["add_result", "write"])
        self.assertEqual(self.record(judged, False)[-1], self.written("verify-failed", ()))

    def test_a_carried_pass_does_not_count_for_the_model_check(self):
        judged = rules.Judged("test-verified", False, None, HEAD, "b", "why")
        self.assertEqual(names(self.record(judged, True)), ["add_result", "write"])


class CloseTokensTest(Case):
    def tokens(self, sessions=(), **answered):
        ops = Script(task(sessions=list(sessions)), **answered)
        rules.close_tokens(ops.task, ops, 2)
        return ops.log

    def test_the_recorded_session_of_the_attempt_is_reported(self):
        entries = [{"kind": "task", "attempt": 2, "id": "old"}, {"kind": "task", "attempt": 2, "id": "new"},
                   {"kind": "task", "attempt": 2}, {"kind": "verify", "attempt": 2, "id": "v"}, {"kind": "task", "attempt": 1, "id": "x"}]
        for row in (session("new"), None):
            with self.subTest(row):
                self.assertEqual(self.tokens(entries, listed_session=row), [("listed_session", "new"), ("report_tokens", 2, "new")])

    def test_no_session_at_all(self):
        self.assertEqual(self.tokens(worker_session=None),
                         [("worker_session", 2), ("say", "tokens", "no session recorded; none recorded")])

    def test_an_unrecorded_row_in_the_task_folder_is_counted(self):
        self.assertEqual(self.tokens([{"kind": "task", "attempt": 2}], worker_session=session(), find_tokens=(1, 2, 3, 4)),
                         [("worker_session", 2), ("find_tokens", "s1", "the row"), ("record_tokens", "1/2"),
                          ("say", "tokens", "worker out 1 in 2 cache-read 3 cache-write 4", {"session": "s1"})])

    def test_a_row_with_no_transcript_says_why(self):
        for sid, shown in (("s1", "s1"), ("", None)):
            with self.subTest(sid):
                self.assertEqual(self.tokens(worker_session=session(sid), find_tokens="no transcript")[-2:],
                                 [("find_tokens", sid, "the row"), ("say", "tokens", "no transcript; none recorded", {"session": shown})])
                self.assertEqual(self.tokens(worker_session=session(sid), find_tokens=(1, 2, 3, 4))[-1][3], {"session": shown})


class NotClosedTest(Case):
    def judge(self, level, **answered):
        ops = Script(task(), unclosed_next="the step", **answered)
        rules.not_closed(ops, 2, level, HEAD, "code")
        return ops.log

    def begin(self, level):
        return [("unclosed_next", level, 2, "code"), ("say", "verdict", f"{level}; not closed", "the step", {"attempt": 2}),
                ("post_verdict", 2, level, HEAD, "code")]

    def test_a_failed_verdict_that_can_be_revised_keeps_the_verifiers_seat(self):
        self.assertEqual(self.judge("verify-failed", revision_possible=True, verifier_seat="/w/verify-1-2"),
                         [*self.begin("verify-failed"), ("revision_possible",), ("verifier_seat", 2),
                          ("drop_verifier_folders", {"keep": "/w/verify-1-2"})])

    def test_no_seat_is_kept_without_a_revision(self):
        self.assertEqual(self.judge("verify-failed", revision_possible=False),
                         [*self.begin("verify-failed"), ("revision_possible",), ("drop_verifier_folders", {"keep": None})])
        self.assertEqual(self.judge("verify-blocked"), [*self.begin("verify-blocked"), ("drop_verifier_folders", {"keep": None})])


class CheckAndRecordTest(Case):
    def check(self, judged, passing, ctx=None, busy=False, **answered):
        ops = Script(task(round_from=OTHER), verifier_busy=busy, next_phase=lambda event: f"after {event}", **answered)
        rules.check_and_record(ops.task, ctx or context(), ops, options(judged.level), judged, [], 2, passing)
        return ops.log

    def judged(self, ref=HEAD, manual=False, override=None, carried=None, level="test-verified"):
        return rules.Judged(level, manual, override, ref, "b", carried)

    def test_a_verifiers_pass_is_looked_at_for_edited_tests_then_the_leftovers_are_stashed(self):
        log = self.check(self.judged(), True, test_edits=[])
        self.assertEqual(log, [("test_edits", HEAD), ("verifier_busy", 2, []), ("stash_leftovers", 2), ("next_phase", "close_waits"),
                               ("count_model_check",),
                               ("write", {"verdict": "test-verified", "verdict_ref": HEAD, "phase": "after close_waits"},
                                {"unset": lifecycle.ROUND_FIELDS})])

    def test_an_override_is_looked_at_and_the_managers_own_verdict_is_not(self):
        override = self.judged(manual=True, override=("check-only", verify_row()))
        self.assertEqual(names(self.check(override, True, test_edits=[]))[0], "test_edits")
        self.assertEqual(names(self.check(self.judged(manual=True), True))[0], "verifier_busy")

    def test_no_edited_tests_are_looked_for_on_a_failure_a_carry_or_outside_git(self):
        self.assertEqual(names(self.check(self.judged(level="verify-failed"), False))[0], "verifier_busy")
        self.assertEqual(names(self.check(self.judged(carried="why"), True))[0], "verifier_busy")
        self.assertEqual(names(self.check(self.judged(ref="sha256 1"), True))[0], "verifier_busy")

    def test_pr_mode_checks_the_request_branch_of_a_close_that_will_publish(self):
        log = self.check(self.judged(), True, PR_MODE, test_edits=[])
        self.assertEqual(names(log)[:3], ["test_edits", "check_request_branch", "verifier_busy"])
        for judged, passing in ((self.judged(level="verify-failed"), False), (self.judged(ref="sha256 1", carried="w"), True)):
            with self.subTest(judged.ref):
                self.assertNotIn("check_request_branch", names(self.check(judged, passing, PR_MODE)))

    def test_the_phase_event_follows_the_verdict_and_the_output(self):
        for judged, passing, event in ((self.judged(ref="sha256 1", carried="w"), True, "close_merged"),
                                       (self.judged(level="verify-failed"), False, "close_failed")):
            with self.subTest(event):
                self.assertIn(("next_phase", event), self.check(judged, passing))

    def test_a_busy_verifier_keeps_the_worktree_as_it_is(self):
        log = self.check(self.judged(level="verify-failed"), False, busy=True)
        self.assertEqual(names(log), ["verifier_busy", "next_phase", "write"])


class NoChangeTest(Case):
    def base(self, t, ref=HEAD, ctx=None, **answered):
        ops = Script(t, **answered)
        return rules.no_change(ops.task, ctx or context(), ops, ref), ops.log

    def test_output_outside_git_is_not_asked_about(self):
        self.assertEqual(self.base(task(base=BASE), ref="sha256 1"), (None, []))

    def test_the_tasks_base_when_it_is_an_ancestor(self):
        for empty, found in ((True, BASE), (False, None)):
            with self.subTest(empty):
                self.assertEqual(self.base(task(base=BASE), is_ancestor=True, adds_nothing=empty),
                                 (found, [("is_ancestor", BASE, HEAD), ("adds_nothing", BASE, HEAD)]))

    def test_local_mode_has_no_other_base(self):
        self.assertEqual(self.base(task(base=BASE), is_ancestor=False), (None, [("is_ancestor", BASE, HEAD)]))
        self.assertEqual(self.base(task()), (None, []))

    def test_pr_mode_falls_back_to_the_fetched_target(self):
        self.assertEqual(self.base(task(), ctx=PR_MODE, target_ref="origin/main", adds_nothing=True),
                         ("origin/main", [("target_ref",), ("adds_nothing", "origin/main", HEAD)]))
        self.assertEqual(self.base(task(base=BASE), ctx=PR_MODE, is_ancestor=False, target_ref="origin/main", adds_nothing=False)[0],
                         None)

    def test_a_task_with_no_commit_is_recorded_as_merged(self):
        for found, shown in ((BASE, "ccccccc"), (None, "origin/")):
            with self.subTest(shown):
                ops = Script(task(), commit_of=found)
                rules.close_no_change(ops, 2, HEAD, "origin/main")
                self.assertEqual(ops.log, [
                    ("mark_merged", "no-change"), ("commit_of", "origin/main"),
                    ("say", "no-change", f"aaaaaaa holds no commit beyond {shown}; nothing to merge or publish; "
                     "recorded merged_by=no-change", {"attempt": 2}), ("cleanup",)])


class ResumeCloseTest(Case):
    def resume(self, t, ctx=None, **answered):
        ops = Script(t, **{"results": [worker_row()], **answered})
        rules.resume_close(ops.task, ctx or context(), ops)
        return ops.log

    BRANCH_AT = ("branch_at", 2, worker_row(), HEAD)

    def test_local_mode_continues_at_the_merge(self):
        log = self.resume(waiting(), branch_at=("worktree-task-1", HEAD), orders=orders(level="none"))
        self.assertEqual(log, [("results",), self.BRANCH_AT, ("stop_live", 2, "worktree-task-1"),
                               ("say", "resumed", "closed earlier; continuing at the merge of worktree-task-1", {"attempt": 2}),
                               ORDERS, ("branch_gate", "worktree-task-1"),
                               ("say", "ready-to-merge", "branch worktree-task-1", "merge it, then run.py merged 1 --by operator"),
                               ("report_ready",)])

    def test_a_head_that_moved_is_recorded_first(self):
        log = self.resume(waiting(base=NEW), branch_at=("b", NEW), is_ancestor=True, adds_nothing=True, commit_of=NEW)
        self.assertEqual(log[2:4], [("say", "rebased", "same change at ddddddd (verified at aaaaaaa); verdict_ref moves", {"attempt": 2}),
                                    ("write", {"verdict_ref": NEW})])
        self.assertEqual(names(log[4:]), ["stop_live", "is_ancestor", "adds_nothing", "mark_merged", "commit_of", "say", "cleanup",
                                          "report_ready"])

    def test_a_head_with_no_commit_is_recorded_without_a_merge(self):
        log = self.resume(waiting(base=BASE), PR_MODE, branch_at=("b", HEAD), is_ancestor=True, adds_nothing=True, commit_of=BASE)
        self.assertNotIn("publish", names(log))
        self.assertEqual(names(log)[-2:], ["cleanup", "report_ready"])

    def test_pr_mode_continues_at_publish_and_posts_the_verdict(self):
        moved = lambda branch, head: True  # noqa: E731
        log = self.resume(waiting(), PR_MODE, branch_at=("b", HEAD), target_ref="origin/main", adds_nothing=False,
                          publish=moved, verify_kind="code")
        self.assertEqual(log[-5:], [("say", "resumed", "closed earlier; continuing at publish", {"attempt": 2}), ("publish", "b", HEAD),
                                    ("verify_kind", {"strict": False}), ("post_verdict", 2, "test-verified", HEAD, "code"),
                                    ("report_ready",)])

    def test_the_verdict_names_the_head_that_publish_left(self):
        t = waiting()

        def publish(branch, head):
            t["meta"]["verdict_ref"] = NEW
            return True
        log = self.resume(t, PR_MODE, branch_at=("b", HEAD), target_ref="t", adds_nothing=False, publish=publish, verify_kind="code")
        self.assertEqual(log[-2], ("post_verdict", 2, "test-verified", NEW, "code"))

    def test_a_refused_push_posts_nothing(self):
        log = self.resume(waiting(), PR_MODE, branch_at=("b", HEAD), target_ref="t", adds_nothing=False, publish=False)
        self.assertEqual(names(log)[-3:], ["say", "publish", "report_ready"])

    def test_a_branch_that_the_host_rebased_from_is_not_checked(self):
        log = self.resume(waiting(caught_up_from=OTHER), PR_MODE, commit_of=OTHER, target_ref="t", adds_nothing=False, publish=False)
        self.assertEqual(log[:3], [("results",), ("commit_of", "refs/heads/worktree-task-1"), ("stop_live", 2, "worktree-task-1")])
        self.assertIn(("publish", "worktree-task-1", HEAD), log)

    def test_a_branch_that_moved_on_from_there_is_checked(self):
        log = self.resume(waiting(caught_up_from=OTHER), PR_MODE, commit_of=NEW, branch_at=("b", HEAD), target_ref="t",
                          adds_nothing=False, publish=False)
        self.assertEqual(log[1:3], [("commit_of", "refs/heads/worktree-task-1"), self.BRANCH_AT])

    def test_local_mode_does_not_look_at_the_host_rebase(self):
        log = self.resume(waiting(caught_up_from=OTHER), branch_at=("b", HEAD), orders=orders(level="none"))
        self.assertEqual(names(log)[:2], ["results", "branch_at"])

    def test_with_no_worker_row_the_task_branch_is_used(self):
        log = self.resume(waiting(caught_up_from=OTHER, attempt=0), PR_MODE, results=[], commit_of=OTHER, target_ref="t",
                          adds_nothing=False, publish=False)
        self.assertEqual(log[1], ("commit_of", "refs/heads/worktree-task-1"))
        self.assertEqual(log[2], ("stop_live", 1, "worktree-task-1"))

    def test_the_branch_of_the_worker_report_is_the_local_one(self):
        log = self.resume(waiting(), results=[worker_row(branch="my-branch")], branch_at=("b", HEAD), orders=orders(level="none"))
        self.assertEqual(names(log)[1], "branch_at")
        held = self.resume(waiting(caught_up_from=OTHER), PR_MODE, results=[worker_row(branch="my-branch")], commit_of=OTHER,
                           target_ref="t", adds_nothing=False, publish=False)
        self.assertEqual(held[1:3], [("commit_of", "refs/heads/my-branch"), ("stop_live", 2, "my-branch")])


    def test_the_moved_head_is_what_publishes_and_the_branch_at_it_is_what_stops(self):
        t = waiting()

        def publish(branch, head):
            del t["meta"]["verdict_ref"]
            return True
        log = self.resume(t, PR_MODE, branch_at=("b", NEW), target_ref="t", adds_nothing=False, publish=publish, verify_kind="code")
        self.assertEqual(log, [
            ("results",), self.BRANCH_AT, ("say", "rebased", "same change at ddddddd (verified at aaaaaaa); verdict_ref moves", {"attempt": 2}),
            ("write", {"verdict_ref": NEW}), ("stop_live", 2, "b"), ("target_ref",), ("adds_nothing", "t", NEW),
            ("say", "resumed", "closed earlier; continuing at publish", {"attempt": 2}), ("publish", "b", NEW),
            ("verify_kind", {"strict": False}), ("post_verdict", 2, "test-verified", NEW, "code"), ("report_ready",)])

    def test_the_merge_of_a_resumed_close_is_of_the_branch_it_checked(self):
        log = self.resume(waiting(), branch_at=("b", HEAD), orders=orders(level="none"))
        self.assertEqual(log[2:4], [("stop_live", 2, "b"), ("say", "resumed", "closed earlier; continuing at the merge of b", {"attempt": 2})])

class PublishClosedTest(Case):
    JUDGED = rules.Judged("test-verified", False, None, HEAD, "b", None)

    def publish(self, t, **answered):
        ops = Script(t, **answered)
        rules.publish_closed(ops.task, PR_MODE, ops, self.JUDGED, 2, "code")
        return ops.log

    def test_a_first_publish_has_its_gate_before_the_request_opens(self):
        log = self.publish(waiting(), publish=True, orders=orders())
        self.assertEqual(log, [("branch_gate", "b"), ("publish", "b", HEAD), ORDERS, ("post_verdict", 2, "test-verified", HEAD, "code")])

    def test_a_task_with_a_request_keeps_its_gate_and_the_rules_judge_the_head_publish_left(self):
        t = waiting(pr=7)

        def publish(branch, head):
            t["meta"]["verdict_ref"] = NEW
            return True
        log = self.publish(t, publish=publish, orders=orders())
        self.assertEqual(log, [("publish", "b", HEAD), ORDERS, ("post_verdict", 2, "test-verified", NEW, "code")])
        self.assertEqual(names(self.publish(waiting(pr=7, verdict_ref=None), publish=False, orders=orders(enabled=True),
                                            commit_of=None, rules_target="t"))[:3], ["publish", "orders", "commit_of"])

    def test_the_verdict_names_the_verified_head_when_none_is_recorded(self):
        log = self.publish(waiting(pr=7, verdict_ref=None, merged_at="now"), publish=True)
        self.assertEqual(log[-1], ("post_verdict", 2, "test-verified", HEAD, "code"))

    def test_a_merged_request_asks_the_rules_nothing(self):
        self.assertEqual(self.publish(waiting(pr=7, merged_at="now"), publish=True),
                         [("publish", "b", HEAD), ("post_verdict", 2, "test-verified", HEAD, "code")])

    def test_a_refused_push_posts_no_verdict_and_still_labels_the_hold(self):
        t = waiting(pr=7, merge_hold={"state": "pending"})
        log = self.publish(t, publish=False, orders=orders())
        self.assertEqual(log, [("publish", "b", HEAD), ORDERS, ("set_label", 7, rules.HOLD_LABEL, True),
                               ("write", {"merge_hold": {"state": "pending", "labelled": True}}, {"unset": ()})])


    def test_the_rules_judge_the_recorded_head_and_the_verified_one_without_it(self):
        for recorded, judged in ((NEW, NEW), (None, HEAD)):
            with self.subTest(recorded):
                log = self.publish(waiting(pr=7, verdict_ref=recorded), publish=False, orders=orders(enabled=True),
                                   commit_of=None, rules_target="t")
                self.assertEqual(log[2], ("commit_of", judged))

class ClosedAndMergeTest(Case):
    def merge(self, ctx=None, ref=HEAD, carried=None, t=None, **answered):
        ops = Script(t or waiting(), **answered)
        judged = rules.Judged("test-verified", False, None, ref, "b", carried)
        rules.closed_and_merge(ops.task, ctx or context(), ops, judged, 2, "code")
        return ops.log

    def begin(self, ref=HEAD, more=""):
        return [("stop_live", 2, "b"), ("drop_verifier_folders",), ("drop_ci_refs",),
                ("say", "closed", f"test-verified at {ref}; branch b{more}", {"attempt": 2})]

    def test_output_outside_git_has_nothing_to_merge(self):
        self.assertEqual(self.merge(ref="sha256 1"), [*self.begin("sha256 1"), ("finish_merged",), ("cleanup",)])

    def test_a_carried_verdict_says_so(self):
        log = self.merge(ref="sha256 1", carried="why")
        self.assertEqual(log[:4], self.begin("sha256 1", "; the verdict of the round's verified head carries over: why"))

    def test_a_branch_with_no_commit_is_recorded_as_no_change(self):
        log = self.merge(t=waiting(base=BASE), is_ancestor=True, adds_nothing=True, commit_of=BASE)
        self.assertEqual(names(log[4:]), ["is_ancestor", "adds_nothing", "mark_merged", "commit_of", "say", "cleanup"])

    def test_pr_mode_publishes(self):
        log = self.merge(PR_MODE, t=waiting(pr=7, merged_at="x"), target_ref="t", adds_nothing=False, publish=True)
        self.assertEqual(log[4:], [("target_ref",), ("adds_nothing", "t", HEAD), ("publish", "b", HEAD),
                                   ("post_verdict", 2, "test-verified", HEAD, "code")])

    def test_local_mode_merges(self):
        log = self.merge(orders=orders(level="none"))
        self.assertEqual(log[4:], [ORDERS, ("branch_gate", "b"), ("say", "ready-to-merge", "branch b",
                                                                  "merge it, then run.py merged 1 --by operator")])


class CloseTest(Case):
    def close(self, t, given=None, ctx=None, **answered):
        ops = Script(t, **answered)
        rules.close(ops.task, ctx or context(), ops, given or options())
        return ops.log

    def test_a_task_that_waits_for_its_merge_resumes(self):
        log = self.close(waiting(), results=[worker_row()], branch_at=("b", HEAD), orders=orders(level="none"))
        self.assertEqual(names(log)[:3], ["results", "branch_at", "stop_live"])

    def test_a_task_that_closed_and_is_not_done_is_marked_done(self):
        for t in (waiting(phase="merged"), waiting(verdict_ref="sha256 1")):
            with self.subTest(t["meta"]["phase"]):
                self.assertEqual(self.close(t), [("finish_merged",), ("say", "closed", "closed earlier; marked it done", {"attempt": 2}),
                                                 ("cleanup",)])

    def test_an_abandoned_task_is_not_marked_done_by_close(self):
        ops = Script(waiting(phase="merged", abandoned="died"), running_attempt=lifecycle.Refused("#1 is abandoned (died)"))
        self.refused(lambda: rules.close(ops.task, context(), ops, options()))
        self.assertEqual(names(ops.log), ["restore_sessions", "running_attempt"])

    def test_a_failing_verdict_is_recorded_and_the_task_stays(self):
        row = worker_row()
        log = self.close(task(), options("verify-blocked"), running_attempt=2, worker=([row], row), verify_kind="code",
                         branch_at=("worktree-task-1", HEAD), verifier_busy=True, next_phase="stopped",
                         worker_session=None, unclosed_next="step")
        self.assertEqual(log, [
            ("restore_sessions",), ("running_attempt",), ("worker", 2), ("verify_kind",), ("branch_at", 2, row, HEAD),
            ("verifier_busy", 2, [row]), ("next_phase", "close_failed"),
            ("add_result", 2, "BLOCKED", f"Verdict: verify-blocked\nRan: not stated\nHead: {HEAD}"),
            ("write", {"verdict": "verify-blocked", "verdict_ref": HEAD, "phase": "stopped"}, {"unset": ()}),
            ("worker_session", 2), ("say", "tokens", "no session recorded; none recorded"),
            ("unclosed_next", "verify-blocked", 2, "code"), ("say", "verdict", "verify-blocked; not closed", "step", {"attempt": 2}),
            ("post_verdict", 2, "verify-blocked", HEAD, "code"), ("drop_verifier_folders", {"keep": None})])

    def test_a_passing_verdict_closes_and_reports_what_is_ready(self):
        row = worker_row(head="sha256 1")
        log = self.close(task(), running_attempt=2, worker=([row, verify_row()], row), verify_kind="code", unlabelled_failure=None,
                         verifier_busy=True, next_phase="merged", worker_session=None)
        self.assertEqual(names(log), ["restore_sessions", "running_attempt", "worker", "verify_kind", "unlabelled_failure",
                                      "verifier_busy", "next_phase", "count_model_check", "write", "worker_session", "say",
                                      "stop_live", "drop_verifier_folders", "drop_ci_refs", "say", "finish_merged", "cleanup",
                                      "report_ready"])

    def test_the_kind_of_the_task_says_which_verdicts_pass(self):
        row = worker_row()
        log = self.close(task(), options("test-verified"), running_attempt=2, worker=([row], row), verify_kind="schema",
                         verifier_reasons=[], branch_at=("b", HEAD), verifier_busy=True, next_phase="stopped",
                         worker_session=None, unclosed_next="step")
        self.assertIn(("say", "verdict", "test-verified; not closed", "step", {"attempt": 2}), log)
        self.assertNotIn("report_ready", names(log))


class MergeBranchTest(Case):
    BRANCH = "worktree-task-1"
    CONFLICT = "Resolve merge of worktree-task-1 into main"

    def merge(self, t=None, ctx=None, **answered):
        ops = Script(t or waiting(), **answered)
        rules.merge_branch(ops.task, ctx or context(), ops, self.BRANCH)
        return ops.log

    def waits(self, why, hint=None):
        return [("branch_gate", self.BRANCH), ("say", "ready-to-merge", f"branch {self.BRANCH}{why}", hint)]

    CLEAN = dict(checkout_dirty=False, checkout_branch="main", rules_target="refs/heads/main")

    def test_a_merge_is_marked_made_and_recorded(self):
        t = waiting()
        log = self.merge(t, orders=orders(), **self.CLEAN, merge_into_checkout=True, checkout_head="f00")
        self.assertEqual(log, [ORDERS, ("checkout_dirty",), ("checkout_branch",), ("rules_target",), ("mark_merge", HEAD, "manager"),
                               ("merge_into_checkout", "Merge worktree-task-1 (task #1)", self.BRANCH), ("mark_merged", "manager"),
                               ("checkout_head",), ("say", "merged", "worktree-task-1 into main at f00"), ("cleanup",)])

    def test_a_conflict_is_aborted_and_the_mark_taken_off(self):
        t = waiting(verdict_ref=None)
        log = self.merge(t, orders=orders(), **self.CLEAN, merge_into_checkout=False, decision="D")
        self.assertEqual(log[4:], [
            ("mark_merge", "", "manager"), ("merge_into_checkout", "Merge worktree-task-1 (task #1)", self.BRANCH), ("abort_merge",),
            ("write", {"unset": ("merge_requested",)}), ("branch_gate", self.BRANCH), ("decision", self.CONFLICT),
            ("say", "conflict", "merging worktree-task-1 into main conflicted; merge aborted",
             "run.py round 1 rebase (a new attempt on the same request), or D")])
        self.assertNotIn("merge_requested", t["meta"])

    def test_the_merge_waits_during_a_pause_and_for_the_orders(self):
        self.assertEqual(self.merge(orders=orders(stop="STOP")), [ORDERS, *self.waits("; not merged during a pause")])
        self.assertEqual(self.merge(orders=orders(level="none")),
                         [ORDERS, *self.waits("", "merge it, then run.py merged 1 --by operator")])

    def test_the_merge_waits_for_a_clean_checkout_with_a_branch(self):
        self.assertEqual(self.merge(orders=orders(), checkout_dirty=True),
                         [ORDERS, ("checkout_dirty",), *self.waits("; main checkout is not clean")])
        self.assertEqual(self.merge(orders=orders(), **{**self.CLEAN, "checkout_branch": ""})[-2:],
                         self.waits("; main checkout is detached"))

    def target(self, wanted, found="other", enabled=True):
        ops = Script(waiting(), checkout_dirty=False, checkout_branch=found, rules_target=wanted)
        return rules.checkout_target(context(), ops, orders(enabled=enabled), 1)

    def test_the_rules_want_the_branch_that_they_judged(self):
        self.assertEqual(self.target("refs/heads/main"), ("", "; main checkout is on other, not on main", None))
        for wanted, found, enabled in (("refs/heads/main", "main", True), ("HEAD", "other", True), ("refs/heads/main", "other", False)):
            with self.subTest((wanted, found, enabled)):
                self.assertEqual(self.target(wanted, found, enabled)[0], found)
        self.assertEqual(self.target("refs/heads/main", ""), ("", "; main checkout is detached", None))

    def test_the_rules_judge_the_commit_that_merges(self):
        t = waiting()
        log = self.merge(t, orders=orders(enabled=True, stop="STOP"), commit_of=answers(NEW, None), rules_target="t")
        self.assertEqual(log[:3], [ORDERS, ("commit_of", self.BRANCH), ORDERS])
        self.assertIn(("commit_of", NEW), log)

    def test_a_held_change_keeps_a_gate_and_no_line_of_its_own(self):
        log = self.merge(orders=orders(enabled=True), commit_of=None, rules_target="t")
        self.assertEqual(names(log), ["orders", "commit_of", "orders", "commit_of", "rules_target", "say", "branch_gate"])
        self.assertEqual(log[3], ("commit_of", HEAD))

    def test_a_change_that_the_rules_let_through_merges_that_commit(self):
        log = self.merge(orders=orders(enabled=True), commit_of=lambda ref: NEW if ref == self.BRANCH else ref or None,
                         change_of=("t", "tree"), rule_hits=([], PATCH), checkout_dirty=False, checkout_branch="main",
                         rules_target="refs/heads/main", merge_into_checkout=True, checkout_head="f00")
        self.assertIn(("merge_into_checkout", "Merge worktree-task-1 (task #1)", NEW), log)


class CoversTest(unittest.TestCase):
    def test_a_hold_covers_its_diff_and_no_more_rules(self):
        hold = {"patch_id": PATCH, "hits": ["a", "b"]}
        self.assertTrue(rules.covers(hold, ["a"], PATCH))
        self.assertFalse(rules.covers(hold, ["a", "c"], PATCH))
        self.assertFalse(rules.covers(hold, ["a"], "other"))
        self.assertFalse(rules.covers({"patch_id": PATCH}, ["a"], PATCH))


class WaitsForParentTest(Case):
    def parent(self, t, **answered):
        ops = Script(t, **answered)
        return rules.waits_for_parent(ops.task, ops, "target"), ops.log

    def test_no_base_or_a_base_in_the_target_waits_for_nothing(self):
        self.assertEqual(self.parent(task(depends_on=[2]), commit_of=None), (None, [("commit_of", "")]))
        self.assertEqual(self.parent(task(base=BASE, depends_on=[2]), commit_of=BASE, is_ancestor=True),
                         (None, [("commit_of", BASE), ("is_ancestor", BASE, "target")]))

    def dep(self, **found):
        t = task(base=BASE, depends_on=[2, 3])
        other = {"id": 3, "type": "decision", "status": "open", "meta": {}}
        deps = {2: {"id": 2, "type": "task", "status": "done", "meta": {}, **found}, 3: other}
        return self.parent(t, commit_of=BASE, is_ancestor=False, read_task=lambda tid: deps[tid])

    def test_the_first_dependency_that_has_not_merged(self):
        self.assertEqual(self.dep(status="in_progress")[0], 2)
        self.assertEqual(self.dep(status="done", meta={"phase": "awaiting_merge", "verdict_ref": HEAD})[0], 2)
        self.assertEqual(self.dep(status="done")[0], None)
        self.assertEqual(self.dep(status="dropped")[0], None)
        self.assertEqual(self.dep(status="open", meta={"abandoned": "died"})[0], None)
        self.assertEqual(self.dep(status="open", type="milestone")[0], None)
        self.assertEqual(self.dep(status="done")[1][-1], ("read_task", 3))
        self.assertEqual(names(self.dep(status="done")[1]), ["commit_of", "is_ancestor", "read_task", "read_task"])

    def test_a_task_with_no_dependency_waits_for_nothing(self):
        self.assertIsNone(self.parent({"id": 1, "meta": {"base": BASE}}, commit_of=BASE, is_ancestor=False)[0])


class DiffUnderRulesTest(Case):
    def diff(self, t=None, **answered):
        ops = Script(t or waiting(), **{"commit_of": lambda ref: ref or None, "rules_target": "T", **answered})
        return rules.diff_under_rules(ops.task, ops, HEAD, "release"), ops.log

    def test_the_diff_that_the_rules_judge(self):
        found, log = self.diff(change_of=("before", "after"), rule_hits=(["h"], PATCH))
        self.assertEqual(found, rules.Diff(HEAD, "T", ["h"], PATCH))
        self.assertEqual(log, [("commit_of", HEAD), ("rules_target", "release"), ("commit_of", ""), ("change_of", "T", HEAD),
                               ("rule_hits", "before", "after")])

    def test_the_rules_judge_the_commit_that_the_ref_names(self):
        log = self.diff(commit_of=lambda ref: NEW if ref else None, change_of=("b", "a"), rule_hits=([], PATCH))[1]
        self.assertIn(("change_of", "T", NEW), log)

    def test_a_change_that_waits_for_its_parent(self):
        t = waiting(base=BASE)
        t["depends_on"] = [{"id": 2}]
        found, log = self.diff(t, is_ancestor=False, read_task={"id": 2, "type": "task", "status": "open", "meta": {}})
        self.assertEqual(found, {"hits": ["waits for #2"], "state": "waits"})
        self.assertEqual(names(log), ["commit_of", "rules_target", "commit_of", "is_ancestor", "read_task", "say"])
        self.assertEqual(log[-1], ("say", "held", "waits for #2: it is stacked on that change, which has not merged",
                                   "nothing for #1; record goes on when #2 is merged"))

    def unread(self, why):
        return ("say", "held", f"the merge rules cannot read the diff, so nothing merges: {why}", "fix the cause and run.py record")

    def test_a_diff_that_cannot_be_read_holds(self):
        for answered, why in (({"commit_of": None}, "aaaaaaaaaaaa is not in this clone"),
                              ({"change_of": lifecycle.Refused("git failed\nmore")}, "git failed"),
                              ({"change_of": ("b", "a"), "rule_hits": codehost.HostError("no diff")}, "no diff")):
            with self.subTest(why):
                found, log = self.diff(**answered)
                self.assertEqual(found, {"hits": ["diff not read"], "state": "unknown"})
                self.assertEqual(log[-1], self.unread(why))


DIFF = rules.Diff(HEAD, "T", ["h1", "h2"], PATCH)
KEY = {"hold_for": "1", "hold_patch": PATCH}
NOTES = ("Rules hit:\n- h1\n- h2\n\nHead: " + HEAD + "\nSee it: git diff T..." + HEAD + "\nAn approval is for this diff only.")
ASK = ("ask_owner", "Merge #1 (Make it)? The merge rules hold it", NOTES, rules.HOLD_OPTIONS, "back", KEY)
OWNER_ONLY = "wait for the owner; only when they said approve or back for #4: run.py decide 4 --choice <their word>"
NEW_HOLD = {"hits": ["h1", "h2"], "patch_id": PATCH, "head": HEAD, "decision": 4, "labelled": False, "state": "pending"}


def held(**changes):
    return {**NEW_HOLD, **changes}


def saved(hold):
    return ("write", {"merge_hold": hold}, {"unset": ()})


class HoldForOwnerTest(Case):
    def hold(self, old=None, ctx=None, **answered):
        ops = Script(waiting(**({"merge_hold": old} if old else {})), **answered)
        return rules.hold_for_owner(ops.task, ctx or context(), ops, old or {}, DIFF), ops.log

    def test_a_new_hold_asks_the_owner_and_is_recorded(self):
        found, log = self.hold(ask_owner=4, first_time_held=True)
        self.assertEqual(found, NEW_HOLD)
        self.assertEqual(log, [ASK, saved(NEW_HOLD), ("refresh_gate",), ("first_time_held", PATCH),
                               ("say", "held", "held for owner: h1; h2", OWNER_ONLY)])

    def test_the_line_about_a_hold_comes_once(self):
        self.assertEqual(names(self.hold(ask_owner=4, first_time_held=False)[1])[-1], "first_time_held")

    def test_a_question_about_another_diff_is_withdrawn(self):
        old = held(patch_id="other", decision=3, labelled=True)
        found, log = self.hold(old, ask_owner=4, first_time_held=False)
        self.assertEqual(found, held(labelled=True))
        self.assertEqual(log[:2], [("withdraw_question", 3, "the diff changed"), ASK])

    def test_the_same_question_leaves_the_hold_as_it_is(self):
        old = held()
        found, log = self.hold(old, hold_answer=None, ask_owner=4, first_time_held=False)
        self.assertEqual((found, log), (old, [("hold_answer", old), ASK, ("first_time_held", PATCH)]))

    def test_an_approval_lets_the_change_merge_and_says_so_once(self):
        old = held()
        found, log = self.hold(old, hold_answer=decision_row("approve"))
        self.assertIsNone(found)
        self.assertEqual(log, [("hold_answer", old), saved(held(state="approved")), ("refresh_gate",),
                               ("say", "hold-approved", "h1; h2: approved by owner via run.py, decision #4")])
        approved = held(state="approved")
        self.assertEqual(self.hold(approved, hold_answer=decision_row("approve")), (None, [("hold_answer", approved)]))

    def test_a_change_that_is_sent_back_stays_held(self):
        found, log = self.hold(held(), hold_answer=decision_row("back"), first_time_held=True)
        self.assertEqual(found, held(state="back"))
        self.assertEqual(names(log), ["hold_answer", "write", "refresh_gate", "first_time_held", "say"])
        self.assertEqual(log[-1], ("say", "held", "sent back by owner via run.py, decision #4: h1; h2", "run.py record"))

    def test_another_answer_keeps_the_hold_pending(self):
        found, _ = self.hold(held(), hold_answer=decision_row("custom"), first_time_held=False)
        self.assertEqual(found, held())

    def test_a_dry_run_reports_a_hold_with_no_question_and_writes_nothing(self):
        found, log = self.hold(ctx=context(dry_run=True), owner_question=None)
        self.assertEqual(found, {"hits": ["h1", "h2"], "state": "pending"})
        self.assertEqual(log, [("owner_question", KEY), ("say", "held", "the merge rules hold it: h1; h2; record asks the owner",
                                                         "run.py record")])

    def test_a_dry_run_reads_a_question_that_is_there_and_a_readonly_run_writes_it(self):
        dry = self.hold(ctx=context(dry_run=True), owner_question=4, ask_owner=4, first_time_held=False)[1]
        self.assertEqual(names(dry), ["owner_question", "ask_owner", "first_time_held"])
        readonly = self.hold(ctx=context(dry_run=True, readonly=True), owner_question=4, ask_owner=4, first_time_held=False)[1]
        self.assertEqual(names(readonly), ["owner_question", "ask_owner", "write", "refresh_gate", "first_time_held"])
        answered = self.hold(held(), context(dry_run=True), hold_answer=decision_row("approve"))[1]
        self.assertEqual(names(answered), ["hold_answer", "say"])


class CheckHoldTest(Case):
    def check(self, t, ctx=None, **answered):
        ops = Script(t, **answered)
        return rules.check_hold(t, ctx or context(), ops, HEAD), ops.log

    def test_with_the_rules_off_nothing_holds(self):
        self.assertEqual(self.check(waiting(), orders=orders()), (None, [ORDERS]))

    READ = dict(orders=orders(enabled=True), commit_of=lambda ref: ref or None, rules_target="T", change_of=("T", "tree"))

    def test_a_diff_that_waits_or_cannot_be_read_is_the_hold(self):
        found, log = self.check(waiting(), orders=orders(enabled=True), commit_of=None, rules_target="T")
        self.assertEqual(found, {"hits": ["diff not read"], "state": "unknown"})

    def test_a_diff_with_no_hit_drops_the_old_hold(self):
        found, log = self.check(waiting(merge_hold={"decision": 3}), **self.READ, rule_hits=([], PATCH))
        self.assertIsNone(found)
        self.assertEqual(log[-3:], [("withdraw_question", 3, "the diff no longer hits a merge rule"),
                                    ("write", {"unset": ("merge_hold",)}), ("refresh_gate",)])

    def test_a_diff_with_hits_is_held_for_the_owner(self):
        found, _ = self.check(waiting(), **self.READ, rule_hits=(["h1", "h2"], PATCH), ask_owner=4, first_time_held=False)
        self.assertEqual(found, NEW_HOLD)


class SyncLabelTest(Case):
    def sync(self, t, ctx=PR_MODE, **answered):
        ops = Script(t, **answered)
        rules.sync_label(t, ctx, ops)
        return ops.log

    def test_nothing_to_label(self):
        hold = {"state": "pending"}
        for t, ctx in ((waiting(pr=7, merge_hold=hold), context()), (waiting(pr=7, merge_hold=hold), context(pr_mode=True, dry_run=True)),
                       (waiting(merge_hold=hold), PR_MODE), (waiting(pr=7), PR_MODE),
                       (waiting(pr=7, merge_hold={"state": "pending", "labelled": True}), PR_MODE),
                       (waiting(pr=7, merge_hold={"state": "approved"}), PR_MODE)):
            with self.subTest((t["meta"], ctx)):
                self.assertEqual(self.sync(t, ctx), [])

    def test_the_label_follows_the_hold(self):
        for hold, on in (({"state": "back"}, True), ({"state": "approved", "labelled": True}, False)):
            with self.subTest(on):
                self.assertEqual(self.sync(waiting(pr="7", merge_hold=hold)),
                                 [("set_label", 7, "agentic-team:hold", on), saved({**hold, "labelled": on})])

    def test_a_host_that_refuses_the_label_is_one_warning(self):
        for hold, word in (({"state": "pending"}, "added"), ({"state": "approved", "labelled": True}, "removed")):
            with self.subTest(word):
                log = self.sync(waiting(pr=7, merge_hold=hold), set_label=codehost.HostError("nope"), request_label="PR #7")
                self.assertEqual(log[1:], [("request_label", 7),
                                           ("say", "warn", f"PR #7: the label agentic-team:hold was not {word}: nope")])


class WithdrawHoldTest(Case):
    def withdraw(self, hold=None, ctx=None, **answered):
        t = waiting(**({"merge_hold": hold} if hold else {}))
        ops = Script(t, **answered)
        rules.withdraw_hold(t, ctx or context(), ops, "why")
        return ops.log

    def test_no_hold_and_a_dry_run_do_nothing(self):
        self.assertEqual(self.withdraw(), [])
        self.assertEqual(self.withdraw(ctx=context(dry_run=True, readonly=True)), [])
        self.assertEqual(self.withdraw({"decision": 3}, context(dry_run=True)), [])
        self.assertEqual(self.withdraw({"decision": 3}, context(dry_run=True, readonly=True)), [("hold_back_writes",)])

    DROPPED = [("write", {"unset": ("merge_hold",)}), ("refresh_gate",)]

    def test_the_question_is_closed_and_the_hold_dropped(self):
        self.assertEqual(self.withdraw({"decision": 3}), [("withdraw_question", 3, "why"), *self.DROPPED])
        self.assertEqual(self.withdraw({"state": "pending"}), self.DROPPED)

    def test_a_labelled_hold_loses_its_label_first(self):
        t = waiting(pr=7, merge_hold={"state": "pending", "labelled": True})
        ops = Script(t)
        rules.withdraw_hold(t, PR_MODE, ops, "why")
        self.assertEqual(ops.log, [saved({"state": "withdrawn", "labelled": True}), ("set_label", 7, "agentic-team:hold", False),
                                   saved({"state": "withdrawn", "labelled": False}), *self.DROPPED])

    def test_the_question_is_closed_before_the_label_goes(self):
        log = self.withdraw({"decision": 3, "labelled": True})
        self.assertEqual(names(log), ["withdraw_question", "write", "write", "refresh_gate"])


class ReportPastHoldTest(Case):
    def report(self, hold=None, landed=None, ctx=None, **answered):
        t = waiting(pr=7, **({"merge_hold": hold} if hold else {}))
        ops = Script(t, orders=orders(enabled=True), **answered)
        rules.report_past_hold(t, ctx or context(), ops, "operator", landed)
        return ops.log[1:]

    HOLD = {"state": "pending", "hits": ["h"], "patch_id": PATCH, "decision": 3}

    def past(self, hits="h"):
        return ("say", "merged-past-hold", f"merged by operator without an approval of that diff: {hits}", "tell the operator")

    def test_with_the_rules_off_nothing_is_said(self):
        ops = Script(waiting(), orders=orders())
        rules.report_past_hold(ops.task, context(), ops, "operator")
        self.assertEqual(ops.log, [ORDERS])

    def test_a_merge_past_a_hold_is_reported_and_recorded(self):
        log = self.report(self.HOLD, hold_answer=None)
        self.assertEqual(log, [("hold_answer", self.HOLD), self.past(), ("withdraw_question", 3, "merged by operator"),
                               saved({**self.HOLD, "state": "past"})])

    def test_an_approved_merge_and_a_task_with_no_hold_say_nothing(self):
        self.assertEqual(self.report(self.HOLD, hold_answer=decision_row("approve")), [("hold_answer", self.HOLD)])
        self.assertEqual(self.report(hold_answer=None), [("hold_answer", {})])

    def test_a_head_that_was_not_checked_is_judged_again(self):
        for answer, found, patch, said in (("approve", ["h"], PATCH, None), ("approve", ["h"], "other", "h"),
                                           ("approve", ["h", "x"], PATCH, "h; x"), ("back", ["h"], PATCH, "h"),
                                           ("back", [], PATCH, None)):
            with self.subTest((answer, found, patch)):
                log = self.report(self.HOLD, ("b", "a"), context(dry_run=True), hold_answer=decision_row(answer),
                                  rule_hits=(found, patch))
                self.assertEqual(log, [("hold_answer", self.HOLD), ("rule_hits", "b", "a"), *([self.past(said)] if said else [])])

    def test_a_hit_on_a_task_with_no_hold_is_only_said(self):
        self.assertEqual(self.report(landed=("b", "a"), hold_answer=None, rule_hits=(["x"], PATCH))[-1], self.past("x"))


    def test_the_label_goes_after_the_hold_is_recorded_as_passed(self):
        hold = {**self.HOLD, "labelled": True}
        t = waiting(pr=7, merge_hold=hold)
        ops = Script(t, orders=orders(enabled=True), hold_answer=None)
        rules.report_past_hold(t, PR_MODE, ops, "operator")
        past = {**hold, "state": "past"}
        self.assertEqual(ops.log[3:], [("withdraw_question", 3, "merged by operator"), saved(past),
                                       ("set_label", 7, "agentic-team:hold", False), saved({**past, "labelled": False})])

class BatchMembersTest(Case):
    def test_members_are_number_and_full_head(self):
        self.assertEqual(rules.batch_members(None), [])
        self.assertEqual(rules.batch_members([f"7:{HEAD.upper()}", f"8:{OTHER}"]), [(7, HEAD), (8, OTHER)])
        for item in ("7", "x:" + HEAD, "7:abc"):
            with self.subTest(item):
                self.assertEqual(self.refused(lambda: rules.batch_members([item])),
                                 (f"--member takes <request number>:<the full head SHA>, not {item!r}", 2))
        self.assertEqual(self.refused(lambda: rules.batch_members([f"7:{HEAD}", f"7:{OTHER}"])),
                         ("--member names one request twice", 2))


def pr(state="OPEN", head=HEAD, number=7, base="main", head_branch="batch"):
    return codehost.PR(number, f"https://host/{number}", state, head, head_branch, base, None, None, "CLEAN", "clean")


def label(number):
    return f"PR #{number}"


def member(tid=1, number=7, pushed=HEAD, **meta):
    return waiting(pr=number, pushed=pushed, **meta) | {"id": tid}


def merge_script(tasks=(), **answered):
    by_id = {t["id"]: t for t in tasks}
    given = {"request_label": label, **answered}
    if tasks:
        given.setdefault("tasks", list(tasks))
        given.setdefault("read_task", lambda tid: by_id[tid])
    return Script(tasks[0] if tasks else task(), rules.PrMergeOps, **given)


class TaskOfRequestTest(Case):
    def test_the_one_task_in_flight_of_the_request(self):
        t = member()
        ops = merge_script([t, member(2, 8), member(3, 7, abandoned="died")])
        self.assertIs(rules.task_of_request(ops, 7), t)
        self.assertEqual(ops.log, [("request_label", 7), ("tasks",), ("read_task", 1)])

    def test_none_and_two(self):
        ops = Script(task(), rules.PrMergeOps, request_label=label, tasks=[{"id": 1}])
        self.assertEqual(self.refused(lambda: rules.task_of_request(ops, 7)),
                         ("no task in flight has PR #7; record a combined request's members with --member", 2))
        ops = Script(task(), rules.PrMergeOps, request_label=label, tasks=[member(1), member(2)])
        self.assertEqual(self.refused(lambda: rules.task_of_request(ops, 7)),
                         ("PR #7 is the request of #1 and #2: one request per task", 2))

    def test_members_are_locked_and_settled_by_ascending_id_once(self):
        ops = merge_script([member(5, 7), member(2, 8)])
        rules.lock_members(ops, [(7, HEAD), (8, OTHER), (7, NEW)])
        self.assertEqual([c for c in ops.log if c[0] in ("lock_task", "settle_launch")],
                         [("lock_task", 2), ("settle_launch", 2), ("lock_task", 5), ("settle_launch", 5)])


class RefuseHeldTest(Case):
    def refuse(self, hold=None, **answered):
        t = member(**({"merge_hold": hold} if hold else {}))
        ops = merge_script([], **answered)
        del ops.answers["request_label"]
        rules.refuse_held(t, ops, "b", "a")
        return ops.log

    def test_no_hit_holds_nothing(self):
        self.assertEqual(self.refuse(rule_hits=([], PATCH)), [("rule_hits", "b", "a")])

    def test_an_approval_of_this_diff_lets_it_merge(self):
        hold = {"hits": ["h"], "patch_id": PATCH}
        log = self.refuse(hold, rule_hits=(["h"], PATCH), hold_answer=decision_row("approve"))
        self.assertEqual(log[1:], [("hold_answer", hold),
                                   ("say", "hold-approved", "h: approved by owner via run.py, decision #4", {"task": 1})])

    def test_anything_else_is_refused(self):
        said = ("#1 is held for the owner: h; no approval is for this diff. run.py record shows the question", 2)
        for hold, answered in (({"hits": ["h"], "patch_id": "other"}, {}),
                               ({"hits": ["h"], "patch_id": PATCH}, {"hold_answer": None}),
                               ({"hits": ["h"], "patch_id": PATCH}, {"hold_answer": decision_row("back")})):
            with self.subTest(answered):
                self.assertEqual(self.refused(lambda: self.refuse(hold, rule_hits=(["h"], PATCH), **answered)), said)


class SquashTest(Case):
    def test_the_commit_of_the_squash(self):
        ops = Script(task(), rules.PrMergeOps, squash=rules.Squash(NEW, ""))
        self.assertEqual(rules.squash_onto(ops, BASE, HEAD, "PR #7"), NEW)
        self.assertEqual(ops.log, [("squash", BASE, HEAD, "PR #7")])

    def test_a_conflict_names_the_files(self):
        ops = Script(task(), rules.PrMergeOps, squash=rules.Squash(None, "a, b"))
        self.assertEqual(self.refused(lambda: rules.squash_onto(ops, BASE, HEAD, "PR #7")),
                         ("PR #7 does not merge onto the members before it: a, b; build the batch again without it", 2))


class UnreadyMemberTest(Case):
    def check(self, t, sha=HEAD, batch=False, **answered):
        ops = merge_script([], **answered)
        rules.refuse_unready_member(t, PR_MODE, ops, pr(number=20), 7, sha, batch)
        return ops.log[1:]

    def said(self, *args, **answered):
        return self.refused(lambda: self.check(*args, **answered))[0]

    def test_a_task_that_does_not_wait_for_its_merge(self):
        self.assertEqual(self.said(task()), "#1 does not wait for its merge (phase none, verdict none); PR #7 is not ready")
        self.assertEqual(self.said(waiting(merged_at="x")),
                         "#1 does not wait for its merge (phase awaiting_merge, verdict test-verified); PR #7 is not ready")

    def test_the_verified_head_is_ready(self):
        self.assertEqual(self.check(member(), commit_of=HEAD), [("commit_of", HEAD)])

    def test_a_member_of_a_batch_goes_where_the_batch_goes(self):
        self.assertEqual(self.check(member(), batch=True, read_request=pr(), commit_of=HEAD),
                         [("read_request", 7), ("commit_of", HEAD)])
        ops = merge_script([], read_request=pr(base="release"))
        said = self.refused(lambda: rules.refuse_unready_member(member(), PR_MODE, ops, pr(number=20), 7, HEAD, True))[0]
        self.assertEqual(said, "PR #7 of #1 goes into release, and the batch PR #20 into main; build the batch again without it")
        self.assertEqual(names(ops.log), ["request_label", "read_request", "request_label"])

    def test_a_task_that_does_not_wait_is_refused_before_its_request_is_read(self):
        ops = merge_script([])
        self.refused(lambda: rules.refuse_unready_member(task(), PR_MODE, ops, pr(number=20), 7, HEAD, True))
        self.assertEqual(names(ops.log), ["request_label"])

    def test_a_head_that_is_not_here_is_fetched(self):
        log = self.check(member(), commit_of=answers(None, HEAD), request_branch="task-1")
        self.assertEqual(log[1:], [("request_branch", member()), ("fetch_branch", "task-1"), ("commit_of", HEAD)])
        ops = merge_script([], commit_of=None, request_branch="task-1")
        said = self.refused(lambda: rules.refuse_unready_member(member(), PR_MODE, ops, pr(number=20), 7, HEAD, False))[0]
        self.assertEqual(said, "aaaaaaa of #1 is not on origin/task-1")
        self.assertEqual(names(ops.log), ["request_label", "commit_of", "request_branch", "fetch_branch", "commit_of", "request_branch"])

    def test_a_rebase_of_the_verified_head_is_ready(self):
        log = self.check(member(), OTHER, commit_of=OTHER, foreign_rebase=True)
        self.assertEqual(log, [("commit_of", OTHER), ("foreign_rebase", member(), OTHER)])

    def test_another_head_is_not(self):
        said = "bbbbbbb is not the head of PR #7 that #1 was verified at, nor a rebase of it"
        self.assertEqual(self.said(member(), OTHER, commit_of=OTHER, foreign_rebase=False), said)
        self.assertEqual(self.said(member(pushed=None), OTHER, commit_of=OTHER), said)


class HeldMemberTest(Case):
    def check(self, batch=True, earlier=(), stacked=True, **answered):
        t = member(base=BASE) | {"depends_on": [{"id": 2}]}
        ops = merge_script([], commit_of=BASE if stacked else None, change_of=("b", "a"), rule_hits=([], PATCH), **answered)
        del ops.answers["request_label"]
        rules.refuse_held_member(t, ops, HEAD, batch, "target", "at", [{"id": d} for d in earlier])
        return ops.log

    PARENT = dict(is_ancestor=False, read_task={"id": 2, "type": "task", "status": "open", "meta": {}})

    def test_a_change_on_its_own_is_judged_against_the_target(self):
        self.assertEqual(self.check(stacked=False)[-2], ("change_of", "target", HEAD))

    def test_a_change_after_its_parent_is_judged_against_the_batch_before_it(self):
        self.assertEqual(names(self.check(earlier=[2], **self.PARENT)), ["commit_of", "is_ancestor", "read_task", "change_of", "rule_hits"])
        self.assertEqual(self.check(earlier=[2], **self.PARENT)[-2:], [("change_of", "at", HEAD), ("rule_hits", "b", "a")])

    def test_a_parent_that_is_not_before_it_is_refused(self):
        for batch, more in ((True, "; name its request before this one"), (False, "")):
            with self.subTest(batch):
                ops = merge_script([], commit_of=BASE, **self.PARENT)
                del ops.answers["request_label"]
                t = member(base=BASE) | {"depends_on": [{"id": 2}]}
                said = self.refused(lambda: rules.refuse_held_member(t, ops, HEAD, batch, "target", "at", []))
                self.assertEqual(said[0], f"#1 waits for #2: it is stacked on that change, which has not merged{more}")


class CheckMembersTest(Case):
    def check(self, tasks, members, batch, p=None, enabled=False, **answered):
        ops = merge_script(tasks, orders=orders(enabled=enabled), base_ref="origin/main", **answered)
        return rules.check_members(PR_MODE, ops, p or pr(), members, batch), ops.log

    def test_one_request_is_its_own_member(self):
        t = member()
        found, log = self.check([t], [(7, HEAD)], False, commit_of=HEAD)
        self.assertEqual(found, [t])
        self.assertEqual(log, [ORDERS, ("base_ref", "main"), ("request_label", 7), ("tasks",), ("read_task", 1), ("request_label", 7),
                               ("request_label", 7), ("commit_of", HEAD)])

    def test_the_rules_judge_each_member(self):
        log = self.check([member()], [(7, HEAD)], False, enabled=True, commit_of=lambda ref: ref or None,
                         change_of=("b", "a"), rule_hits=([], PATCH))[1]
        self.assertEqual(log[-2:], [("change_of", "origin/main", HEAD), ("rule_hits", "b", "a")])

    def batch(self, other=(), **answered):
        tasks = [member(1, 7), member(2, 8, pushed=OTHER)]
        given = dict(merge_base="m0", squash=answers(rules.Squash("s1", ""), rules.Squash("s2", "")), changed_between=list(other),
                     read_request=pr(), commit_of=lambda ref: ref)
        return self.check(tasks, [(7, HEAD), (8, OTHER)], True, pr(head=NEW, number=20), **{**given, **answered})

    def test_a_batch_is_built_up_in_the_order_given(self):
        found, log = self.batch()
        self.assertEqual([t["id"] for t in found], [1, 2])
        self.assertEqual([c for c in log if c[0] in ("merge_base", "squash", "changed_between")],
                         [("merge_base", "origin/main", NEW), ("squash", "m0", HEAD, "PR #7"), ("squash", "s1", OTHER, "PR #8"),
                          ("changed_between", "s2", NEW)])
        self.assertEqual(log[2], ("commit_of", NEW))

    def test_a_batch_head_that_is_not_here_is_fetched(self):
        log = self.batch(commit_of=lambda ref: None if ref == NEW else ref)[1]
        self.assertEqual(log[2:5], [("commit_of", NEW), ("fetch_branch", "batch"), ("merge_base", "origin/main", NEW)])

    def test_a_batch_that_holds_more_than_its_members_is_refused(self):
        for other, shown in ((["a", "b"], "a, b"), (list("abcdefg"), "a, b, c, d, e and 2 more")):
            with self.subTest(shown):
                said = self.refused(lambda: self.batch(other))[0]
                self.assertEqual([c[0] for c in SCRIPTS_MADE[-1].log][-2:], ["changed_between", "request_label"])
                self.assertEqual(names(SCRIPTS_MADE[-1].log).count("request_label"), 7)
                self.assertEqual(said, f"PR #20 is not what its members give when they are merged in this order: {shown}; "
                                 "build the batch again from the pinned heads, in the order of --member, with nothing added")


class MergeMembersTest(Case):
    def merge(self, batch=False, **answered):
        t = member()
        ops = merge_script([t], orders=orders(), base_ref="origin/main", commit_of=lambda ref: ref, **answered)
        if batch:
            ops.answers.update(merge_base="m0", squash=rules.Squash("s1", ""), changed_between=[], read_request=pr(state="OPEN"))
        rules.merge_members(PR_MODE, ops, pr(number=20 if batch else 7), [(7, HEAD)], batch, 20 if batch else 7, NEW, "rebase", "PR #7")
        return ops.log, t

    def tail(self, log):
        return log[log.index(next(c for c in log if c[0] == "mark_merge")):]

    def test_members_are_marked_before_the_merge(self):
        log, t = self.merge(host_merge=(True, ""))
        calls = self.tail(log)
        self.assertEqual(names(calls), ["mark_merge", "host_merge", "say"])
        self.assertEqual(calls[0][2:], (HEAD, "pr-manager", None))
        self.assertEqual(calls[1:], [("host_merge", 7, "rebase", NEW),
                                     ("say", "pr-merged", "PR #7 merged (rebase) at head ddddddd; tasks #1", "run.py record")])
        self.assertEqual(t["meta"]["merge_requested"], {"head": HEAD, "by": "pr-manager"})
        self.assertEqual(log[:2], [("request_label", 7), ("tasks",)])

    def test_a_batch_is_named_in_the_mark(self):
        log, t = self.merge(batch=True, host_merge=(True, ""))
        self.assertEqual(self.tail(log)[0][4], {"number": 20, "head": NEW})

    def test_a_refused_merge_takes_the_marks_off(self):
        log, t = self.merge(host_merge=(False, "not mergeable"), read_request=pr())
        calls = self.tail(log)
        self.assertEqual(names(calls), ["mark_merge", "host_merge", "read_request", "unmark_merge", "say", "fail"])
        self.assertEqual(calls[-2], ("say", "merge-failed", "PR #7: not mergeable",
                                     "fix the cause (permission, protection, method, a moved head) and run it again"))
        self.assertNotIn("merge_requested", t["meta"])

    def test_a_merge_that_may_still_happen_keeps_the_marks(self):
        log, t = self.merge(host_merge=(False, "timeout"), read_request=pr())
        self.assertEqual(names(self.tail(log)), ["mark_merge", "host_merge", "read_request", "say", "fail"])
        self.assertEqual(self.tail(log)[-2][2], "PR #7: timeout; it may still merge, or the host cannot say")
        self.assertIn("merge_requested", t["meta"])


class PrMergeTest(Case):
    def run_merge(self, p=None, head=HEAD, ctx=PR_MODE, given=None, method=None, member_=None, **answered):
        ops = Script(task(), rules.PrMergeOps, **{"orders": given or orders(), "request_label": label,
                                                  **({"read_request": p} if p else {}), **answered})
        rules.pr_merge(ctx, ops, 7, head, method, member_)
        return ops.log

    def said(self, *args, **kw):
        return self.refused(lambda: self.run_merge(*args, **kw))

    def test_local_mode_has_no_requests(self):
        ops = Script(task(), rules.PrMergeOps)
        self.assertEqual(self.refused(lambda: rules.pr_merge(context(), ops, 7, HEAD)), ('pr-merge needs [merge] mode = "pr"', 2))
        self.assertEqual(ops.log, [])

    def test_nothing_merges_during_a_pause(self):
        ops = Script(task(), rules.PrMergeOps, orders=orders(stop="STOP now"))
        self.assertEqual(self.refused(lambda: rules.pr_merge(PR_MODE, ops, 7, HEAD)),
                         ("standing orders say 'STOP now'; merge nothing", 3))
        self.assertEqual(ops.log, [ORDERS, ORDERS])

    def test_the_head_is_a_full_sha(self):
        self.assertEqual(self.said(head="abc"), ("--head takes the full head SHA", 2))
        ops = Script(task(), rules.PrMergeOps, orders=orders(), request_label=label)
        self.refused(lambda: rules.pr_merge(PR_MODE, ops, 7, HEAD, None, ["x"]))
        self.assertNotIn("read_request", names(ops.log))

    def test_a_request_merged_at_that_head_is_done(self):
        self.assertEqual(self.run_merge(pr(state="MERGED"), HEAD.upper()), [
            ORDERS, ORDERS, ("request_label", 7), ("read_request", 7),
            ("say", "pr-merged", "PR #7 is merged already at aaaaaaa; nothing to do", "run.py record")])

    def test_a_request_that_is_not_open_at_the_head(self):
        for p, said in ((pr(state="CLOSED"), "PR #7 is closed, not open"), (pr(state="MERGED", head=OTHER), "PR #7 is merged, not open"),
                        (pr(head=OTHER), "PR #7 is at bbbbbbb, not aaaaaaa: its head moved")):
            with self.subTest(said):
                self.assertEqual(self.said(p)[0], said)

    def test_the_orders_must_allow_the_merge(self):
        self.assertEqual(self.said(pr(), given=orders(level="none"))[0],
                         "nothing allows this merge: the standing orders have no approved `MERGE:` line (for a pr-manager, "
                         "`MERGE: pr-manager`)")

    def test_the_request_is_merged_with_the_configured_or_the_given_method(self):
        for given, method, used in ((orders(), None, "squash"), (orders(level="none", pr_manager=True), "rebase", "rebase"),
                                    (orders(level="pr-manager"), None, "squash")):
            with self.subTest(used):
                t = member()
                log = self.run_merge(pr(), given=given, method=method, tasks=[t], read_task=t, base_ref="origin/main",
                                     commit_of=HEAD, host_merge=(True, ""))
                self.assertEqual(log[-2], ("host_merge", 7, used, HEAD))

    def test_members_make_a_batch(self):
        t = member(number=8)
        ops = Script(t, rules.PrMergeOps, orders=orders(), request_label=label, read_request=answers(pr(), pr()), tasks=[t],
                     read_task=t, base_ref="m", commit_of=lambda ref: ref, merge_base="m0", squash=rules.Squash("s1", ""),
                     changed_between=[], host_merge=(True, ""))
        rules.pr_merge(PR_MODE, ops, 7, HEAD, None, [f"8:{HEAD}"])
        self.assertIn("merge_base", names(ops.log))


OUTSIDE = {"run", "board", "subprocess", "os", "socket", "shutil", "mailbox", "config", "sqlite3", "urllib", "tempfile"}
SHELLS = {"CloseShell": rules.CloseOps, "PrMergeShell": rules.PrMergeOps}
# The shell methods that still reach a helper of run.py that prints, and those whose helper decides or refuses without printing.
# Both only get shorter. `say` is the one method that prints for the rules.
SHELL_PRINTS = {"cleanup", "count_model_check", "drop_ci_refs", "drop_verifier_folders", "finish_merged", "mark_merged",
                "post_verdict", "publish", "report_ready", "report_tokens", "restore_sessions", "settle_launch", "stash_leftovers",
                "stop_live", "verifier_reasons", "verify_kind"}
SHELL_DECIDES = {"approved_after_all", "branch_at", "branch_gate", "change_of", "check_request_branch", "rules_target",
                 "running_attempt", "unclosed_next", "worker", "next_phase"}


class BoundaryTest(unittest.TestCase):
    def test_the_module_imports_nothing_that_reaches_outside_and_takes_no_run(self):
        with open(os.path.join(SCRIPTS, "close_rules.py")) as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            imported = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                        else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            self.assertFalse({n.split(".")[0] for n in imported} & OUTSIDE, f"imports {imported}")
            if isinstance(node, ast.FunctionDef):
                self.assertNotIn("run", [arg.arg for arg in node.args.args], f"{node.name} takes run")

    def test_the_module_is_not_long(self):
        with open(os.path.join(SCRIPTS, "close_rules.py")) as fh:
            self.assertLessEqual(sum(1 for _ in fh), 900)

    def test_each_shell_has_the_methods_of_its_protocol_with_their_signatures(self):
        import run

        def parameters(function):
            return [(p.name, p.kind, p.default) for p in inspect.signature(function).parameters.values()]
        for name, protocol in SHELLS.items():
            declared = methods(protocol)
            shell = {n: v for cls in reversed(getattr(run, name).__mro__) for n, v in vars(cls).items()
                     if callable(v) and not n.startswith("_")}
            self.assertEqual(set(shell), set(declared), name)
            for method in declared:
                with self.subTest(f"{name}.{method}"):
                    self.assertEqual(parameters(shell[method]), parameters(declared[method]))

    def test_the_script_accepts_exactly_the_methods_of_the_protocol(self):
        for protocol in SHELLS.values():
            ops = Script(task(), protocol)
            self.assertTrue(all(callable(getattr(ops, name)) for name in methods(protocol)))
            with self.assertRaises(AttributeError):
                ops.fetch
            with self.assertRaises(AssertionError):
                Script(task(), protocol, fetch=None)
            with self.assertRaises(TypeError):
                ops.read_task()

    def test_only_listed_shell_methods_print_or_decide(self):
        with open(os.path.join(SCRIPTS, "run.py")) as fh:
            tree = ast.parse(fh.read())
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
        shell_methods = [node for name in ("RepoShell", *SHELLS) for node in classes[name].body
                         if isinstance(node, ast.FunctionDef) and not node.name.startswith("_")]

        def calls(node):
            return [call for call in ast.walk(node) if isinstance(call, ast.Call)]

        def emits(node):
            return any(isinstance(call.func, ast.Attribute) and call.func.attr == "emit" for call in calls(node))

        def says(node):
            """A call of a rule that prints."""
            return any(isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name)
                       and call.func.value.id in ("crules", "rrules", "lmarks", "lrules") and call.func.attr not in ("Squash", "foreign_rebase")
                       for call in calls(node))

        def named(node):
            return {call.func.id for call in calls(node) if isinstance(call.func, ast.Name)}
        printing = {name for name, node in functions.items() if emits(node) or says(node)}
        while more := {name for name, node in functions.items() if name not in printing and named(node) & printing}:
            printing |= more
        for method in shell_methods:
            if method.name not in SHELL_PRINTS | SHELL_DECIDES | {"say"}:
                refuses = any(isinstance(node, ast.Raise) and "Refused" in ast.dump(node) for node in ast.walk(method))
                self.assertFalse(emits(method) or refuses, f"{method.name} prints or refuses; a rule does that")
        self.assertEqual({method.name for method in shell_methods if named(method) & printing} - SHELL_DECIDES, SHELL_PRINTS)
        self.assertLessEqual(SHELL_DECIDES, {method.name for method in shell_methods})


if __name__ == "__main__":
    unittest.main()
