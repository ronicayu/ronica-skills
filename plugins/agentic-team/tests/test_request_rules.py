"""The rules for a task's request (scripts/request_rules.py), with scripted answers in place of git, the code host and
Taskgraph: no test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import contextlib
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, SCRIPTS)

import host as codehost  # noqa: E402
import lifecycle  # noqa: E402
import request_rules as rules  # noqa: E402

HEAD, OTHER = "a" * 40, "b" * 40
BASE, NEW = "c" * 40, "d" * 40
ACTS = ("say", "mark_merge", "unset", "mark_merged", "cleanup", "set_meta", "stop_workers", "remember_check",
        "write_meta", "wait", "undo_rebase",
        "check_request_branch", "gate")
CHANGES = ("rebase_own", "restore_head", "push", "host_rebase", "rebase_on_target", "open_request")  # acts with a result: recorded like an act, answered like an ask


def methods(protocol):
    return {name for cls in protocol.__mro__ for name, value in vars(cls).items() if callable(value) and not name.startswith("_")}


class Script:
    """The `ops` of a rule test. An ask gives its prepared answer (an exception is raised, a function is called); an act is
    recorded in `acts` as (name, arguments...), and a write changes the meta of `task`. A method the rule should not reach
    has no answer, and asking it fails."""

    def __init__(self, task=None, **answers):
        self.task = task
        unknown = set(answers) - methods(rules.RequestOps)
        assert not unknown, f"not a method of RequestOps: {unknown}"
        self.answers, self.asked, self.acts = answers, [], []

    def __getattr__(self, name):
        if name not in methods(rules.RequestOps):
            raise AttributeError(name)

        def call(*args, **kw):
            if name in ACTS or name in CHANGES:
                self.acts.append((name, *args, *([kw] if kw else [])))
            if name in ACTS:
                if isinstance(self.answers.get(name), BaseException):
                    self.asked.append(name)
                    raise self.answers[name]
                if self.task:
                    self.write(name, args, kw)
                return None
            if name not in self.answers:
                raise AssertionError(f"the rule asked {name}{args}, which this case does not expect")
            self.asked.append(name)
            answer = self.answers[name]
            if isinstance(answer, BaseException):
                raise answer
            return answer(*args, **kw) if callable(answer) else answer
        return call

    def write(self, name, args, kw):
        if name in ("set_meta", "write_meta"):
            self.task["meta"].update(kw)
        for key in args[0] if name == "write_meta" else args if name == "unset" else ():
            self.task["meta"].pop(key, None)

    def unused(self):
        return set(self.answers) - set(self.asked)


def orders(level="any", stop=False, enabled=False, pr_manager=False):
    return types.SimpleNamespace(level=level, merge=level == "any", stop=stop, pr_manager=pr_manager, rules={"enabled": enabled})


def pr(state="OPEN", merge_state="CLEAN", head=HEAD, number=7, raw_state=None, merge_commit=None, base="main"):
    return codehost.PR(number, f"https://host/{number}", state, head, "task-1", base, None, merge_commit, merge_state, raw_state or merge_state.lower())


def task(pushed=HEAD, status="in_progress", **meta):
    return {"id": 1, "status": status, "meta": {"attempt": 1, **({"pushed": pushed} if pushed else {}), **meta}}


def context(method="squash", catch_up="host", cap=2, after_rebase="make check"):
    return rules.RequestContext(lambda number: f"PR #{number}", "origin", method, catch_up, cap, after_rebase)


REDO = 'to redo it, run.py abandon 1 <died|tool-error|stuck|failed|scope-wrong|superseded|operator> --why "<one line>", then run.py launch 1 --attempt 2'


class OnRequestTest(unittest.TestCase):
    def acts(self, t, p, ctx=None, **answers):
        """The acts of on_request for the task `t` and the request `p`; every prepared answer must be asked for."""
        given = set(answers)
        ops = Script(**{"landed_in_batch": None, "orders": orders(), **answers})
        rules.on_request(t, p, ctx or context(), ops)
        self.assertEqual(ops.unused() & given, set())
        return ops.acts

    def one(self, *args, **kw):
        acts = self.acts(*args, **kw)
        self.assertEqual(len(acts), 1, acts)
        return acts[0]

    def test_an_open_request_with_no_pushed_head_is_not_merged(self):
        self.assertEqual(self.one(task(pushed=None), pr()),
                         ("say", "pr-unpinned", "PR #7 is open but no pushed head is recorded for #1; nothing is merged",
                          "run.py close 1 (pushes the branch and records the head)"))

    def test_a_merged_request_is_recorded_for_the_operator_and_cleaned_up(self):
        acts = self.acts(task(), pr(state="MERGED", merge_commit="c0ffee1"), landed=None)
        self.assertEqual(acts, [("mark_merged", "operator", {"landed": None, "pushed": HEAD}),
                                ("say", "merged", "PR #7 merged at c0ffee1; recorded merged_by=operator"), ("cleanup",)])

    def test_a_merged_request_names_who_asked_for_the_merge_and_what_landed(self):
        t = task(merge_requested={"head": OTHER, "by": "pr-manager"})
        acts = self.acts(t, pr(state="MERGED", head=OTHER), landed=("f00", OTHER))
        self.assertEqual(acts[0], ("mark_merged", "pr-manager", {"landed": ("f00", OTHER), "pushed": OTHER}))
        self.assertEqual(acts[1], ("say", "merged", "PR #7 merged at unknown commit; recorded merged_by=pr-manager"))

    def test_a_merged_request_is_recorded_without_a_look_at_the_orders(self):
        ops = Script(landed_in_batch=None, landed=None)
        rules.on_request(task(), pr(state="MERGED"), context(), ops)
        self.assertEqual([act[0] for act in ops.acts], ["mark_merged", "say", "cleanup"])

    def test_a_mark_for_another_head_does_not_name_the_merger(self):
        t = task(merge_requested={"head": OTHER, "by": "manager"})
        self.assertEqual(self.acts(t, pr(state="MERGED"), landed=None)[0], ("mark_merged", "operator", {"landed": None, "pushed": HEAD}))

    def test_a_member_that_landed_in_a_batch_is_merged_without_a_look_at_its_own_state(self):
        batch = pr(state="MERGED", number=9, merge_commit="d00d")
        t = task(merge_requested={"head": HEAD, "by": "pr-manager", "batch": {"number": 9, "head": OTHER}})
        for state in ("CLOSED", "OPEN"):  # an open one is clean and may merge, yet is not merged again
            with self.subTest(state):
                self.assertEqual(self.acts(t, pr(state=state), landed_in_batch=batch),
                                 [("mark_merged", "pr-manager", {"pushed": HEAD}),
                                  ("say", "merged", "PR #7 merged in the batch PR #9 at d00d; recorded merged_by=pr-manager"), ("cleanup",)])

    def test_a_batch_with_no_known_commit_says_so(self):
        acts = self.acts(task(), pr(), landed_in_batch=pr(state="MERGED", number=9))
        self.assertEqual(acts[1][2], "PR #7 merged in the batch PR #9 at unknown commit; recorded merged_by=operator")

    def test_a_closed_request_asks_for_a_decision_or_a_redo(self):
        said = self.one(task(), pr(state="CLOSED"), decision=lambda text: f"<add {text}>")
        self.assertEqual(said, ("say", "pr-closed", "PR #7 closed without a merge",
                                f"reopen it on the host and run.py record, or <add PR #7 for #1 was closed: redo or drop?>; {REDO}"))

    def test_a_done_task_cannot_be_redone(self):
        said = self.one(task(status="done"), pr(state="CLOSED"), decision="D")
        self.assertTrue(said[3].endswith("; #1 is done (closed by 0.18.0), so a fix is a new task"), said)

    def test_a_head_that_the_host_rebased_waits_for_close(self):
        said = self.one(task(host_rebase=HEAD), pr(head=OTHER))
        self.assertEqual(said, ("say", "pr-rebased", "PR #7 head is bbbbbbb: the host rebased aaaaaaa; not checked yet",
                                "run.py close 1 (checks that the change is the same and records the new head)"))

    def test_a_rebase_by_someone_else_with_the_same_change_is_taken(self):
        acts = self.acts(task(), pr(head=OTHER), foreign_rebase=True, task_branch="worktree-task-1", request_branch="task-1",
                         target="main", check_commit=("could not check", "why"))
        self.assertEqual(acts, [("say", "pr-rebased", "origin/task-1 head is bbbbbbb: rebased by someone else from aaaaaaa; "
                                 "not checked: why", "fix the cause, then run.py record", {"attempt": 1})])

    def test_a_head_that_changed_is_left_to_the_operator(self):
        said = self.one(task(), pr(head=OTHER), foreign_rebase=False)
        self.assertEqual(said, ("say", "pr-changed", "PR #7 head is bbbbbbb, not the pushed aaaaaaa; not merged by run.py",
                                "the operator decides: reset the branch to aaaaaaa and push, or merge by hand and run.py merged 1 --by operator"))

    def test_each_state_that_cannot_merge_yet_says_its_next_step(self):
        for state, raw, event, detail, step in (
                ("UNKNOWN", "unstable", "pr-pending", "PR #7 state unstable", "run.py record later"),
                ("DRAFT", "draft", "pr-draft", "PR #7 is a draft", "mark it ready on the host"),
                ("BEHIND", "behind", "pr-behind", "PR #7 is behind main", "run.py close 1 (asks the host to rebase it)")):
            with self.subTest(state):
                self.assertEqual(self.one(task(), pr(merge_state=state, raw_state=raw)), ("say", event, detail, step))

    def test_a_behind_request_with_local_catch_up_names_the_rebase(self):
        said = self.one(task(), pr(merge_state="BEHIND"), context(catch_up="local"))
        self.assertEqual(said[3], "run.py close 1 (rebases onto origin/main and pushes again)")

    def test_a_conflict_offers_a_round_below_the_cap_and_the_override_from_it(self):
        below = self.one(task(), pr(merge_state="DIRTY"), decision=lambda text: f"<add {text}>")
        self.assertEqual(below, ("say", "conflict", "PR #7 conflicts with main",
                                 "run.py round 1 rebase (a new attempt on the same request), or <add Resolve PR #7 conflicts with main>"))
        at = self.one(task(rounds=2), pr(merge_state="DIRTY"), decision="D")
        self.assertEqual(at[3], "D; or run.py round 1 rebase --attempt 2 to override the cap of 2 rounds")

    def test_a_blocked_request_names_the_blockers(self):
        said = self.one(task(), pr(merge_state="BLOCKED", raw_state="blocked"), blockers=lambda number: f"1 fail of {number}")
        self.assertEqual(said, ("say", "pr-blocked", "PR #7 blocked; 1 fail of 7", f"run.py record later; if a required check failed, {REDO}"))

    def test_a_clean_request_is_not_merged_during_a_pause(self):
        self.assertEqual(self.one(task(), pr(), orders=orders(stop=True)), ("say", "ready-to-merge", "PR #7 is clean; not merged during a pause"))

    def test_a_clean_request_that_the_orders_do_not_merge_says_who_does(self):
        for given, step in ((orders(level="none"), "merge it on the host, then run.py record"),
                            (orders(level="pr-manager"), "the pr-manager merges it (run.py pr-merge)"),
                            (orders(level="none", pr_manager=True), "the pr-manager merges it (run.py pr-merge)")):
            self.assertEqual(self.one(task(), pr(), orders=given), ("say", "ready-to-merge", "PR #7 is clean", step))

    def test_a_clean_request_is_marked_then_merged_then_recorded(self):
        acts = self.acts(task(), pr(), orders=orders(), host_merge=lambda number, method, head: (True, ""),
                         read_request=pr(state="MERGED", merge_commit="c0ffee1"))
        self.assertEqual(acts, [("mark_merge", HEAD, "manager"), ("mark_merged", "manager"),
                                ("say", "merged", "PR #7 merged (squash) at c0ffee1"), ("cleanup",)])

    def test_a_merge_whose_commit_the_host_does_not_give_says_so(self):
        acts = self.acts(task(), pr(), orders=orders(), host_merge=(True, ""), read_request=pr(state="MERGED"))
        self.assertEqual(acts[2], ("say", "merged", "PR #7 merged (squash) at unknown commit"))

    def test_the_merge_names_the_pushed_head_and_the_configured_method(self):
        calls = []
        self.acts(task(), pr(), context(method="rebase"), orders=orders(), read_request=pr(state="MERGED"),
                  host_merge=lambda *args: calls.append(args) or (True, ""))
        self.assertEqual(calls, [(7, "rebase", HEAD)])

    def test_a_refused_merge_takes_the_mark_off(self):
        acts = self.acts(task(), pr(), orders=orders(), host_merge=(False, "not mergeable"), read_request=pr())
        self.assertEqual(acts, [("mark_merge", HEAD, "manager"), ("unset", "merge_requested"),
                                ("say", "merge-failed", "PR #7: not mergeable", "fix the cause (permission, protection, method) and run.py record")])

    def test_a_merge_whose_outcome_is_unknown_keeps_the_mark(self):
        acts = self.acts(task(), pr(), orders=orders(), host_merge=(False, "connection reset by peer"), read_request=pr())
        self.assertEqual([act[0] for act in acts], ["mark_merge", "say"])
        self.assertEqual(acts[1][1:3], ("merge-failed", "PR #7: connection reset by peer"))

    def test_a_merge_that_the_pr_manager_asked_for_keeps_its_mark_when_refused(self):
        t = task(merge_requested={"head": HEAD, "by": "pr-manager"})
        acts = self.acts(t, pr(), orders=orders(), host_merge=(False, "not mergeable"), read_request=pr())
        self.assertEqual([act[0] for act in acts], ["say"])

    def test_a_hold_is_looked_up_only_for_an_open_request_at_the_pushed_head_with_the_rules_on(self):
        holds = []

        def hold(pushed, target):
            holds.append((pushed, target))
            return {"hits": ["migrations"]}
        self.assertEqual(self.acts(task(), pr(), orders=orders(enabled=True), hold=hold), [])  # held: no merge, no line of its own
        self.assertEqual(holds, [(HEAD, "main")])
        self.acts(task(), pr(merge_state="DRAFT"), orders=orders(enabled=True), hold=None)  # asked for every merge state
        for t, p in ((task(), pr(state="MERGED")), (task(), pr(head=OTHER)), (task(pushed=None), pr())):
            self.assertNotIn("hold", self.asked(t, p))
        self.assertEqual([act[0] for act in self.acts(task(), pr(), orders=orders(enabled=False), host_merge=(True, ""), read_request=pr(state="MERGED"))],
                         ["mark_merge", "mark_merged", "say", "cleanup"])  # rules off: no hold is asked

    def asked(self, t, p):
        ops = Script(landed_in_batch=None, landed=None, foreign_rebase=False, orders=orders(enabled=True), hold=None)
        rules.on_request(t, p, context(), ops)
        return ops.asked

    def test_no_hold_lets_a_clean_request_merge_with_the_rules_on(self):
        acts = self.acts(task(), pr(), orders=orders(enabled=True), hold=None, host_merge=(True, ""), read_request=pr(state="MERGED"))
        self.assertEqual(acts[0], ("mark_merge", HEAD, "manager"))


class Case(unittest.TestCase):
    def check(self, rule, t, *args, **answers):
        """(result, acts) of `rule` for the task `t`; every answer must be asked for."""
        ops = Script(t, **answers)
        result = rule(t, *args[:1], ops, *args[1:]) if args and isinstance(args[0], rules.RequestContext) else rule(t, ops, *args)
        self.assertEqual(ops.unused(), set())
        return result, ops.acts

    def refusal(self, rule, t, *args, **answers):
        """(message, code, acts) of a rule that refuses."""
        ops = Script(t, **answers)
        with self.assertRaises(lifecycle.Refused) as caught:
            rule(t, *args[:1], ops, *args[1:]) if args and isinstance(args[0], rules.RequestContext) else rule(t, ops, *args)
        self.assertEqual(ops.unused(), set())
        return str(caught.exception), caught.exception.code, ops.acts


STACKED = dict(stale_base=(BASE, "origin/main", ["s1"]), commit_line=lambda sha: f"{sha} subject", stored_phase="running")
IDLE = dict(rebase_blocker=None, worktree_head=HEAD, count_commits="1", rebase_own=NEW)
REFUSE = f"worktree-task-1 carries commits of its stacked base ccccccc that origin/main holds under other SHAs (s1 subject); "
FIX = "git -C .claude/worktrees/task-1 rebase --onto origin/main ccccccc worktree-task-1, then run.py close 1"
BRANCH = "worktree-task-1"


class RestackTest(Case):
    def test_a_branch_with_no_stale_base_is_published_as_it_is(self):
        self.assertEqual(self.check(rules.restack, task(), BRANCH, HEAD, stale_base=None), (HEAD, []))

    def test_the_own_commits_move_onto_the_target_and_the_verdict_moves_with_them(self):
        t = task(verdict_ref=HEAD)
        result, acts = self.check(rules.restack, t, BRANCH, HEAD, **STACKED, **IDLE, same_change=(True, ""),
                                  check_worktree=("pass", ""), resolve=lambda ref: ref)
        self.assertEqual(result, NEW)
        self.assertEqual(acts, [
            ("rebase_own", BASE, "origin/main"), ("remember_check", NEW, "pass", ""), ("set_meta", {"verdict_ref": NEW}),
            ("say", "rebased", "1 own commit onto origin/main at ddddddd; the stacked base ccccccc is merged under other "
             "SHAs (s1 subject); same change as aaaaaaa", {"attempt": 1})])

    def test_a_verdict_of_another_commit_stays_and_the_line_counts_the_commits(self):
        stale = [f"s{n}" for n in range(1, 8)]
        _, acts = self.check(rules.restack, task(), BRANCH, HEAD, **{**STACKED, "stale_base": (BASE, "origin/main", stale)},
                             **{**IDLE, "count_commits": "2"}, same_change=(True, ""), check_worktree=("pass", ""),
                             resolve={"": None}.__getitem__)
        self.assertEqual([act[0] for act in acts], ["rebase_own", "remember_check", "say"])
        self.assertIn("2 own commits onto", acts[-1][2])
        self.assertIn("(s1 subject; s2 subject; s3 subject; s4 subject; s5 subject; and 2 more)", acts[-1][2])

    def test_five_stale_commits_are_all_named(self):
        stale = [f"s{n}" for n in range(1, 6)]
        said, _, _ = self.refusal(rules.restack, task(), BRANCH, HEAD, **{**STACKED, "stale_base": (BASE, "origin/main", stale)},
                                  rebase_blocker="session live")
        self.assertIn("s5 subject); cannot", said)

    def test_a_kept_worker_is_stopped_before_the_worktree_is_looked_at(self):
        _, _, acts = self.refusal(rules.restack, task(), BRANCH, HEAD, None, True, **STACKED, rebase_blocker="session live")
        self.assertEqual(acts, [("stop_workers", 1, "the stacked base merged; the own commits are rebased")])

    def test_a_worktree_that_cannot_be_rebased_refuses_with_the_fix(self):
        said, code, acts = self.refusal(rules.restack, task(), BRANCH, HEAD, **STACKED, rebase_blocker="worktree dirty")
        self.assertEqual((said, code, acts), (f"{REFUSE}cannot rebase them away: worktree dirty; fix: {FIX}", 2, []))
        said, _, _ = self.refusal(rules.restack, task(), BRANCH, HEAD, **STACKED, rebase_blocker=None, worktree_head=OTHER)
        self.assertEqual(said, f"{REFUSE}cannot rebase them away: the worktree is not at aaaaaaa; fix: {FIX}")

    def test_the_fix_is_a_round_for_an_open_request_that_waits_for_its_merge(self):
        for t, phase, end in ((task(pr=7), "awaiting_merge", "fix: run.py round 1 rebase"),
                              (task(), "awaiting_merge", f"fix: {FIX}"), (task(pr=7), "running", f"fix: {FIX}")):
            said, _, _ = self.refusal(rules.restack, t, BRANCH, HEAD, **{**STACKED, "stored_phase": phase}, rebase_blocker="session live")
            self.assertTrue(said.endswith(end), said)
        said, _, _ = self.refusal(rules.restack, task(), BRANCH, HEAD, "run.py verify 1", **STACKED, rebase_blocker="session live")
        self.assertTrue(said.endswith(", then run.py verify 1"), said)

    def test_a_conflict_leaves_the_branch_as_it_was(self):
        said, _, acts = self.refusal(rules.restack, task(), BRANCH, HEAD, **STACKED, **{**IDLE, "rebase_own": None})
        self.assertEqual(said, f"{REFUSE}rebasing the own commits onto origin/main conflicted; rebase aborted; fix: {FIX}")
        self.assertEqual(acts, [("rebase_own", BASE, "origin/main")])

    def test_a_changed_diff_is_undone(self):
        for restored, text in ((True, "restored aaaaaaa"),
                               (False, "could not restore aaaaaaa; run git -C .claude/worktrees/task-1 reset --hard aaaaaaa")):
            said, _, acts = self.refusal(rules.restack, task(), BRANCH, HEAD, **STACKED, **IDLE, same_change=(False, "different diff"),
                                         restore_head=restored)
            self.assertEqual(said, f"{REFUSE}rebasing the own commits onto origin/main changed the diff (different diff); {text}; fix: {FIX}")
            self.assertEqual(acts, [("rebase_own", BASE, "origin/main"), ("restore_head", HEAD)])

    def test_an_after_rebase_that_does_not_pass_is_undone(self):
        for state, word in (("fail", "failed"), ("could not check", "could not run")):
            said, _, acts = self.refusal(rules.restack, task(), BRANCH, HEAD, **STACKED, **IDLE, same_change=(True, ""),
                                         check_worktree=(state, "exit 1"), restore_head=True)
            self.assertEqual(said, f"{REFUSE}after_rebase {word} after rebasing the own commits onto origin/main: exit 1; "
                                   f"restored aaaaaaa; fix: {FIX}")
            self.assertEqual(acts, [("rebase_own", BASE, "origin/main"), ("restore_head", HEAD)])


CI_NEXT = "run.py record later; the host's CI tests the new head"
ROUND = "run.py round 1 rebase (a new attempt on the same request), or D"


class PinHeadTest(Case):
    def test_a_merge_mark_of_another_head_goes_with_the_new_head(self):
        mark = {"head": HEAD, "by": "manager"}
        for t, head, unset in ((task(), NEW, ()), (task(merge_requested=mark), HEAD, ()),
                               (task(merge_requested=mark), NEW, ("merge_requested",))):
            self.assertEqual(self.check(rules.pin_head, t, head)[1], [("write_meta", unset, {"pushed": head})])

    def test_the_task_branch_is_kept_only_when_it_holds_the_pushed_and_verified_head(self):
        commits = {HEAD: HEAD, OTHER: OTHER, "": None}
        for tip, verdict, keep in ((HEAD, HEAD, True), (HEAD, OTHER, False), (OTHER, HEAD, False), (None, HEAD, False), (HEAD, None, False)):
            _, acts = self.check(rules.move_head, task(**({"verdict_ref": verdict} if verdict else {})), BRANCH, NEW,
                                 branch_tip=tip, resolve=commits.__getitem__)
            meta = {"pushed": NEW, "verdict_ref": NEW, **({"caught_up_from": tip} if keep else {})}
            self.assertEqual(acts, [("write_meta", (), meta)], (tip, verdict))

    def test_a_branch_with_no_recorded_head_is_not_kept(self):
        _, acts = self.check(rules.move_head, task(pushed=None), BRANCH, NEW, branch_tip=HEAD, resolve={"": None}.__getitem__)
        self.assertEqual(acts, [("write_meta", (), {"pushed": NEW, "verdict_ref": NEW})])


class TakeHostHeadTest(Case):
    def take(self, t=None, **answers):
        return self.check(rules.take_host_head, t or task(host_rebase=HEAD), context(), BRANCH, NEW, pr(), **answers)[1]

    def test_the_new_head_of_the_host_is_taken(self):
        acts = self.take(fetch_new_head="", same_change=(True, ""), check_commit=("pass", ""), branch_tip=HEAD, resolve={HEAD: HEAD}.get)
        self.assertEqual(acts, [("unset", "host_rebase"), ("write_meta", (), {"pushed": NEW, "verdict_ref": NEW}),
                                ("say", "rebased", "onto main at ddddddd on the host; same change as aaaaaaa", CI_NEXT, {"attempt": 1})])

    def test_a_head_that_cannot_be_fetched_or_checked_keeps_the_mark(self):
        for answers, why in (({"fetch_new_head": "no route"}, "no route"),
                             ({"fetch_new_head": "", "same_change": (True, ""), "check_commit": ("could not check", "slow")}, "slow")):
            self.assertEqual(self.take(**answers), [
                ("say", "pr-rebased", f"PR #7 head is ddddddd: the host rebased aaaaaaa; not checked: {why}",
                 "fix the cause, then run.py close 1", {"attempt": 1})])

    def test_a_changed_diff_is_not_checked_and_asks_for_a_decision(self):
        acts = self.take(fetch_new_head="", same_change=(False, "different diff"), decision=lambda text: f"<{text}>")
        self.assertEqual(acts, [("unset", "host_rebase"), (
            "say", "changed", "the host rebased PR #7 onto main at ddddddd, and the diff changed (different diff); pushed stays "
            "aaaaaaa, so run.py does not merge it", "<Rebase worktree-task-1 onto main by hand for PR #7>", {"attempt": 1})])

    def test_an_after_rebase_failure_offers_a_round(self):
        acts = self.take(fetch_new_head="", same_change=(True, ""), check_commit=("fail", "exit 1"), decision=lambda text: "D")
        self.assertEqual(acts, [("unset", "host_rebase"), (
            "say", "conflict", "the host rebased PR #7 onto main at ddddddd, and after_rebase failed: exit 1; pushed stays "
            "aaaaaaa, so run.py does not merge it", ROUND, {"attempt": 1})])


class AcceptForeignTest(Case):
    def accept(self, t, **answers):
        return self.check(rules.accept_foreign, t, context(), BRANCH, NEW, **{"target": "main", **answers})

    def test_a_checked_rebase_of_someone_else_moves_the_head(self):
        result, acts = self.accept(task(pr=7), check_commit=("pass", ""), branch_tip=None, resolve=None)
        self.assertEqual(result, "taken")
        self.assertEqual(acts, [("write_meta", (), {"pushed": NEW, "verdict_ref": NEW}), (
            "say", "rebased", "PR #7 was rebased by someone else onto main at ddddddd; same change as aaaaaaa, accepted",
            CI_NEXT, {"attempt": 1})])

    def test_a_check_that_cannot_run_names_the_branch_when_there_is_no_request(self):
        result, acts = self.accept(task(), request_branch="task-1", check_commit=("could not check", "slow"))
        self.assertEqual((result, acts), ("", [(
            "say", "pr-rebased", "origin/task-1 head is ddddddd: rebased by someone else from aaaaaaa; not checked: slow",
            "fix the cause, then run.py record", {"attempt": 1})]))

    def test_a_failed_check_offers_a_round_with_a_decision_on_every_blocker(self):
        result, acts = self.accept(task(pr=7), check_commit=("fail", "exit 1"),
                                   decision=lambda text, listed: "listed" if listed else "D")
        self.assertEqual((result, acts), ("", [(
            "say", "conflict", "PR #7 was rebased by someone else onto main at ddddddd, and after_rebase failed: exit 1; pushed "
            "stays aaaaaaa, so run.py does not merge it", ROUND, {"attempt": 1})]))


def remote(at, read=True, error=""):
    return rules.RemoteHead(read, at, error)


HOOK = "fix the cause (a pre-push hook, credentials, or a protected branch), then run.py close 1"
UNSET = "unset the pr, pr_branch and pushed meta of #1 to publish again"
OPERATOR = "the operator decides: reset the remote branch to aaaaaaa, or merge by hand and run.py merged 1 --by operator"
ATTEMPT = {"attempt": 1}


class PushRefusedTest(Case):
    def said(self, seen, why="hook said no", t=None):
        acts = self.check(rules.push_refused, t or task(), context(), HEAD, why, request_branch="task-1", remote_head=seen)[1]
        self.assertEqual(len(acts), 1, acts)
        return acts[0]

    def test_a_push_that_did_not_reach_the_remote_names_where_it_is(self):
        head = "the push to origin/task-1 did not reach the remote; "
        self.assertEqual(self.said(remote(HEAD)), ("say", "push-failed", f"{head}origin/task-1 is still at aaaaaaa; git said: hook said no",
                                                   HOOK, ATTEMPT))
        self.assertEqual(self.said(remote(OTHER, read=False, error="no route"), why=""),
                         ("say", "push-failed", f"{head}ls-remote of origin failed too: no route", HOOK, ATTEMPT))

    def test_a_remote_branch_that_is_gone_or_moved_is_refused(self):
        self.assertEqual(self.said(remote("")), ("say", "push-refused", "origin/task-1 is gone; the host may delete it after a merge "
                                                 "or a close; git said: hook said no", UNSET, ATTEMPT))
        self.assertEqual(self.said(remote(OTHER), why=""), ("say", "push-refused", "origin/task-1 is not at aaaaaaa; someone else "
                                                            "pushed; it is at bbbbbbb now", OPERATOR, ATTEMPT))

    def test_a_task_with_no_attempt_has_none_in_the_line(self):
        t = {"id": 1, "status": "in_progress", "meta": {}}
        self.assertEqual(self.said(remote(""), t=t)[-1], {"attempt": None})


class AlreadyPushedTest(Case):
    def test_the_head_that_the_remote_holds_is_recorded(self):
        result, acts = self.check(rules.already_pushed, task(), context(), NEW, request_branch="task-1")
        self.assertEqual((result, acts), ("already", [
            ("write_meta", (), {"pushed": NEW}), ("say", "pushed", "ddddddd is already on origin/task-1", "run.py record", ATTEMPT)]))


class PushOverForeignTest(Case):
    def over(self, seen, **answers):
        return self.check(rules.push_over_foreign, task(), context(), BRANCH, NEW, HEAD, "rejected",
                          request_branch="task-1", remote_head=seen, **answers)

    def test_a_remote_that_holds_the_head_needs_no_push(self):
        result, acts = self.over(remote(NEW))
        self.assertEqual((result, [act[0] for act in acts]), ("already", ["write_meta", "say"]))

    def test_a_foreign_rebase_of_the_same_change_is_taken(self):
        result, acts = self.over(remote(OTHER), foreign_rebase=True, same_change=(True, ""), target="main",
                                 check_commit=("could not check", "slow"))
        self.assertEqual(result, "")
        self.assertIn("head is bbbbbbb: rebased by someone else", acts[0][2])

    def test_a_new_change_is_pushed_over_a_foreign_rebase_of_the_old_one(self):
        result, acts = self.over(remote(OTHER), foreign_rebase=True, same_change=(False, "different diff"), push=(True, ""))
        self.assertEqual((result, acts), ("pushed", [
            ("push", BRANCH, "task-1", OTHER, NEW), ("write_meta", (), {"pushed": NEW}),
            ("say", "pushed", "ddddddd to origin/task-1, over the rebase of someone else at bbbbbbb", "run.py record", ATTEMPT)]))

    def test_a_second_refusal_is_told_against_their_head(self):
        seen = iter([remote(OTHER), remote(OTHER)])
        result, acts = self.over(lambda branch: next(seen), foreign_rebase=True, same_change=(False, "different diff"),
                                 push=(False, "stale info"))
        self.assertEqual((result, [act[0] for act in acts]), ("", ["push", "say"]))
        self.assertIn("is still at bbbbbbb; git said: stale info", acts[1][2])

    def test_a_move_that_is_no_foreign_rebase_is_refused(self):
        result, acts = self.over(remote(OTHER), foreign_rebase=False)
        self.assertEqual((result, acts[0][1]), ("", "push-refused"))
        self.assertIn("git said: rejected", acts[0][2])

    def test_a_remote_at_the_pushed_head_or_without_the_branch_is_not_asked_about_a_rebase(self):
        for seen in (remote(HEAD), remote(""), remote(OTHER, read=False)):
            result, acts = self.over(seen)
            self.assertEqual((result, len(acts)), ("", 1), seen)


BEHIND = pr(merge_state="BEHIND")


class RebaseBranchTest(Case):
    def rebase(self, **answers):
        return self.check(rules.rebase_branch, task(pr_branch="task-1"), context(), BRANCH, HEAD, BEHIND,
                          **{"rebase_blocker": None, **answers})[1]

    def test_a_rebased_branch_is_pushed_and_recorded(self):
        acts = self.rebase(rebase_on_target=NEW, same_change=(True, ""), check_worktree=("pass", ""), push=(True, ""))
        self.assertEqual(acts, [
            ("rebase_on_target",), ("set_meta", {"verdict_ref": NEW}),
            ("say", "rebased", "onto origin/main at ddddddd; same change as aaaaaaa", ATTEMPT),
            ("push", BRANCH, "task-1", HEAD, NEW), ("write_meta", (), {"pushed": NEW}),
            ("say", "pushed", "ddddddd to origin/task-1", ATTEMPT)])

    def test_a_refused_push_looks_at_the_remote_branch(self):
        acts = self.rebase(rebase_on_target=NEW, same_change=(True, ""), check_worktree=("pass", ""), push=(False, "stale info"),
                           request_branch="task-1", remote_head=remote(""))
        self.assertEqual([act[0] for act in acts], ["rebase_on_target", "set_meta", "say", "push", "say"])
        self.assertEqual(acts[-1][1], "push-refused")
        self.assertIn("git said: stale info", acts[-1][2])

    def test_a_worktree_that_cannot_be_rebased_is_left_behind(self):
        self.assertEqual(self.rebase(rebase_blocker="session live"), [
            ("say", "pr-behind", "PR #7 is behind main; cannot rebase: session live",
             "rebase worktree-task-1 by hand, then run.py close 1", ATTEMPT)])

    def test_a_conflict_offers_a_round(self):
        self.assertEqual(self.rebase(rebase_on_target=None, decision="D"), [
            ("rebase_on_target",),
            ("say", "conflict", "rebasing worktree-task-1 onto origin/main conflicted; rebase aborted", ROUND, ATTEMPT)])

    def test_a_changed_diff_or_a_check_that_does_not_pass_is_undone(self):
        for answers, event, detail, step in (
                ({"same_change": (False, "different diff"), "decision": lambda text: f"<{text}>"}, "changed",
                 "the rebase onto main changed the diff (different diff); restored aaaaaaa",
                 "<Rebase worktree-task-1 onto main by hand for PR #7>"),
                ({"same_change": (True, ""), "check_worktree": ("could not check", "slow")}, "pr-behind",
                 "PR #7 is behind main; after_rebase could not run after rebasing worktree-task-1: slow; restored aaaaaaa",
                 "fix the cause, then run.py close 1"),
                ({"same_change": (True, ""), "check_worktree": ("fail", "exit 1"), "decision": "D"}, "conflict",
                 "after_rebase failed after rebasing worktree-task-1 onto origin/main: exit 1; restored aaaaaaa", ROUND)):
            self.assertEqual(self.rebase(rebase_on_target=NEW, **answers), [
                ("rebase_on_target",), ("undo_rebase", HEAD), ("say", event, detail, step, ATTEMPT)])


class HostCatchUpTest(Case):
    MARK = [("set_meta", {"host_rebase": HEAD}), ("host_rebase", 7)]
    OFF = ("unset", "host_rebase")

    def catch_up(self, **answers):
        acts = self.check(rules.host_catch_up, task(), context(), BRANCH, HEAD, BEHIND, **answers)[1]
        self.assertEqual(acts[:2], self.MARK)
        return acts[2:]

    def test_a_host_that_cannot_or_may_not_rebase_falls_back_to_the_local_rebase(self):
        for kind in ("unsupported", "denied"):
            self.assertEqual(self.catch_up(host_rebase=(kind, "no"), rebase_blocker="session live")[:2], [
                self.OFF, ("say", "catch-up-local", f"the host cannot rebase PR #7 ({kind}: no); rebasing it here", ATTEMPT)])

    def test_each_answer_that_starts_no_rebase_says_its_next_step(self):
        for answers, acts in (
                ({"host_rebase": ("conflict", "files"), "decision": "D"},
                 [self.OFF, ("say", "conflict", "the host could not rebase PR #7 onto main: files", ROUND, ATTEMPT)]),
                ({"host_rebase": ("current", "")},
                 [self.OFF, ("say", "pr-pending", "PR #7: the host says it is up to date with main", "run.py record later", ATTEMPT)]),
                ({"host_rebase": ("failed", "HTTP 500")},
                 [("say", "pr-behind", "PR #7 is behind main; the host did not rebase it: HTTP 500",
                   "run.py close 1 again later; or rebase worktree-task-1 by hand, then run.py close 1", ATTEMPT)])):
            self.assertEqual(self.catch_up(**answers), acts)

    def test_the_request_is_read_until_the_head_moves(self):
        reads = iter([(True, "", NEW), (False, "", HEAD), (False, "", ""), (False, "", NEW)])
        acts = self.catch_up(host_rebase=("ok", ""), rebase_status=lambda number: next(reads), fetch_new_head="no route")
        self.assertEqual(acts[:-1], [("wait", 3)] * 3)
        self.assertEqual(acts[-1][1:3], ("pr-rebased", "PR #7 head is ddddddd: the host rebased aaaaaaa; not checked: no route"))

    def test_an_error_of_the_rebase_on_the_host_is_a_conflict(self):
        acts = self.catch_up(host_rebase=("ok", ""), rebase_status=(False, "merge conflict", HEAD), decision="D")
        self.assertEqual(acts, [self.OFF, ("say", "conflict", "the host could not rebase PR #7 onto main: merge conflict", ROUND, ATTEMPT)])

    def test_a_rebase_that_does_not_end_is_left_pending(self):
        acts = self.catch_up(host_rebase=("ok", ""), rebase_status=(True, "", ""))
        self.assertEqual(acts, [("wait", 3)] * 19 + [
            ("say", "pr-pending", "PR #7: the host has not finished the rebase after 57 seconds",
             "run.py record later; then run.py close 1", ATTEMPT)])


class RebaseCheckedTest(Case):
    def checked(self, ctx=None, **answers):
        return self.check(rules.rebase_checked, task(), ctx or context(), BRANCH, NEW, HEAD, **answers)

    def test_a_head_needs_no_check_without_a_command_on_the_same_fork_or_when_it_passes(self):
        self.assertEqual(self.checked(context(after_rebase="")), (True, []))
        self.assertEqual(self.checked(same_fork=True), (True, []))
        self.assertEqual(self.checked(same_fork=False, check_commit=("pass", "")), (True, []))

    def test_a_rebase_that_does_not_pass_the_check_is_not_pushed(self):
        self.assertEqual(self.checked(same_fork=False, check_commit=("could not check", "slow")), (False, [
            ("say", "pr-rebased", "ddddddd is a rebase of aaaaaaa; not pushed, not checked: slow",
             "fix the cause, then run.py close 1", ATTEMPT)]))
        self.assertEqual(self.checked(same_fork=False, check_commit=("fail", "exit 1"), decision=lambda text: f"<{text}>"), (False, [
            ("say", "conflict", "after_rebase failed on ddddddd, a rebase of aaaaaaa: exit 1; nothing is pushed, pushed stays aaaaaaa",
             "run.py round 1 rebase (a new attempt on the same request), or <Fix worktree-task-1 so that after_rebase passes>",
             ATTEMPT)]))


URL = "https://host/7"
TITLE = "Make it (task #1)"


class PublishTest(Case):
    """`head` is NEW; the request branch is task-1; the target is main."""

    def answers(self, **answers):
        return {"full_sha": NEW, "stale_base": None, "request_branch": "task-1", "target": "main", **answers}

    def publish(self, t, catch_up=False, ctx=None, **answers):
        return self.check(rules.publish, {**t, "title": "Make it"}, ctx or context(after_rebase=""), BRANCH, "HEAD", catch_up,
                          **self.answers(**answers))

    def refused(self, t, **answers):
        return self.refusal(rules.publish, {**t, "title": "Make it"}, context(after_rebase=""), BRANCH, "HEAD",
                            **{key: value for key, value in self.answers(**answers).items() if key != "target" or "awaiting" in answers})

    def test_the_first_publish_pushes_opens_the_request_and_gates_it(self):
        t = task(pushed=None)
        result, acts = self.publish(t, target_holds=(False, ""), push=(True, ""), find_request=None, open_request=pr(head=NEW))
        self.assertTrue(result)
        self.assertEqual(acts, [
            ("check_request_branch",), ("push", BRANCH, "task-1", "", NEW), ("set_meta", {"pushed": NEW, "pr_branch": "task-1"}),
            ("open_request", "task-1", "main", TITLE, NEW), ("set_meta", {"pr": 7, "pr_branch": "task-1"}),
            ("say", "published", f"PR #7 {URL}; head ddddddd on origin/task-1, base main", ATTEMPT),
            ("gate", 7, URL), ("gate", 7)])

    def test_an_open_request_of_the_branch_is_used_and_a_closed_one_is_not(self):
        for found, opened in ((pr(number=3), 0), (pr(state="CLOSED", number=3), 1)):
            answers = {"open_request": pr()} if opened else {}
            _, acts = self.publish(task(pushed=None), target_holds=(False, ""), push=(True, ""), find_request=found, **answers)
            self.assertEqual(sum(act[0] == "open_request" for act in acts), opened)

    def test_a_change_that_the_target_holds_is_not_published(self):
        for awaits, then in ((True, "run.py merged 1 --by operator records it"),
                             (False, "run.py close 1 --verdict <verdict> --ran <what you ran>, then run.py merged 1 --by operator records it")):
            said, code, acts = self.refused(task(pushed=None), target_holds=(True, "squashed"), awaiting=awaits)
            self.assertEqual(said, "main already holds the change of ddddddd (squashed): merged by hand, landed another way, or the "
                             f"diff is empty; {then}")
            self.assertEqual((code, acts), (2, [("check_request_branch",)]))

    def test_a_first_push_that_fails(self):
        push = {"target_holds": (False, ""), "push": (False, "hook")}
        said, code, _ = self.refused(task(pushed=None), **push, remote_head=remote(""))
        self.assertEqual((said, code), ("push of worktree-task-1 to origin/task-1 failed: hook; a pre-push hook, credentials or a "
                                        "protected branch can stop a push; fix the cause, then run.py close 1", 1))
        said, code, _ = self.refused(task(pushed=None), **push, remote_head=remote(OTHER))
        self.assertEqual((said, code), ("remote branch origin/task-1 is at bbbbbbb, not ours; delete or rename it on the host, then "
                                        "run.py close 1; or fetch it and run.py adopt 1 --branch <b> --head <sha>", 2))
        _, acts = self.publish(task(pushed=None, pr=None), **push, remote_head=remote(NEW), find_request=pr())
        self.assertEqual(acts[2], ("say", "pushed", "ddddddd is already on origin/task-1", "run.py record", ATTEMPT))
        self.assertEqual(acts[3], ("set_meta", {"pushed": NEW, "pr_branch": "task-1"}))

    def test_a_new_head_is_pushed_under_the_lease_and_the_request_is_not_read(self):
        _, acts = self.publish(task(pr=7), True, push=(True, ""))
        self.assertEqual(acts, [
            ("check_request_branch",), ("push", BRANCH, "task-1", HEAD, NEW), ("write_meta", (), {"pushed": NEW}),
            ("say", "pushed", "ddddddd to origin/task-1", "run.py record", ATTEMPT), ("gate", 7)])

    def test_a_request_of_a_task_that_was_not_pushed_is_not_looked_for_in_the_target(self):
        _, acts = self.publish(task(pushed=None, pr=7), push=(True, ""))
        self.assertEqual([act[0] for act in acts], ["check_request_branch", "push", "set_meta", "gate"])

    def test_a_head_that_fails_after_rebase_is_not_pushed(self):
        ops = Script(full_sha=NEW, stale_base=None, request_branch="task-1", same_fork=False, check_commit=("fail", "x"), decision="D")
        self.assertFalse(rules.publish(task(), context(), ops, BRANCH, "HEAD"))
        self.assertEqual([act[0] for act in ops.acts], ["check_request_branch", "say"])

    def test_a_refused_push_of_a_new_head(self):
        said, code, _ = self.refused(task(), push=(False, "stale info"), remote_head=remote("", read=False, error="no route"))
        self.assertEqual((said, code), ("ls-remote of origin failed: no route; the push was refused: stale info", 1))
        said, code, _ = self.refused(task(), push=(False, "stale info"), remote_head=remote(""))
        self.assertEqual((said, code), ("remote branch origin/task-1 is gone (the host may delete it after a merge or a close); "
                                        "unset the pr, pr_branch and pushed meta of #1 to publish again", 2))

    def test_a_push_over_a_foreign_branch_that_stops_publishes_nothing(self):
        ops = Script(full_sha=NEW, stale_base=None, request_branch="task-1", push=(False, "no"), remote_head=remote(OTHER),
                     foreign_rebase=False)
        self.assertFalse(rules.publish(task(), context(after_rebase=""), ops, BRANCH, "HEAD"))
        self.assertEqual([act[1] for act in ops.acts if act[0] == "say"], ["push-refused"])

    def test_a_remote_that_already_holds_the_new_head_still_reads_the_request(self):
        result, acts = self.publish(task(pr=7), True, push=(False, "no"), remote_head=remote(NEW), read_request=pr(state="MERGED", head=NEW),
                                    landed_in_batch=None, landed=None)
        self.assertEqual([act[0] for act in acts], ["check_request_branch", "push", "write_meta", "say", "mark_merged", "say", "cleanup"])

    def test_a_push_over_a_foreign_rebase_does_not_read_the_request(self):
        pushes = iter([(False, "no"), (True, "")])
        _, acts = self.publish(task(pr=7), True, push=lambda *args: next(pushes), remote_head=remote(OTHER), foreign_rebase=True,
                               same_change=(False, "different diff"))
        self.assertEqual([act[0] for act in acts], ["check_request_branch", "push", "push", "write_meta", "say", "gate"])

    def test_the_restack_runs_first_and_a_kept_worker_is_stopped_only_with_stop(self):
        for stop, then, stops in ((False, "run.py close 1", []), (True, "run.py verify 1", ["stop_workers"])):
            ops = Script(full_sha=HEAD, request_branch="task-1", **STACKED, rebase_blocker="session live")
            with self.assertRaises(lifecycle.Refused) as caught:
                rules.publish(task(), context(), ops, BRANCH, "HEAD", stop=stop)
            self.assertTrue(str(caught.exception).endswith(f", then {then}"), caught.exception)
            self.assertEqual([act[0] for act in ops.acts], ["check_request_branch", *stops])

    def read(self, p, t=None, ctx=None, **answers):
        """The acts after the request is read on a close that pushed nothing; NEW is the pushed head."""
        t = t or task(pushed=NEW, pr=7)
        _, acts = self.publish(t, True, ctx, read_request=p, **{"landed_in_batch": None, **answers})
        self.assertEqual(acts[0], ("check_request_branch",))
        return acts[1:]

    def test_a_clean_request_is_gated_and_then_judged(self):
        acts = self.read(pr(head=NEW), orders=orders(stop=True))
        self.assertEqual(acts, [("gate", 7, URL), ("say", "ready-to-merge", "PR #7 is clean; not merged during a pause")])

    def test_a_member_of_a_merged_batch_gets_no_gate(self):
        acts = self.read(pr(head=NEW), landed_in_batch=pr(state="MERGED", number=9))
        self.assertEqual([act[0] for act in acts], ["mark_merged", "say", "cleanup"])

    def test_a_merged_request_gets_no_gate(self):
        acts = self.read(pr(state="MERGED", head=NEW), landed=None)
        self.assertEqual([act[0] for act in acts], ["mark_merged", "say", "cleanup"])

    def test_a_head_that_the_host_rebased_since_the_last_close_is_taken(self):
        t = task(pushed=NEW, pr=7, host_rebase=NEW)
        acts = self.read(pr(head=OTHER), t, fetch_new_head="no route")
        self.assertEqual([act[:2] for act in acts], [("gate", 7), ("say", "pr-rebased")])

    def test_a_behind_request_is_caught_up_as_configured(self):
        behind = pr(merge_state="BEHIND", head=NEW)
        self.assertEqual(self.read(behind, host_rebase=("current", ""))[1:3],
                         [("set_meta", {"host_rebase": NEW}), ("host_rebase", 7)])
        acts = self.read(behind, ctx=context(catch_up="local", after_rebase=""), rebase_blocker="session live")
        self.assertEqual([act[:2] for act in acts], [("gate", 7), ("say", "pr-behind")])

    def test_a_behind_state_at_another_head_or_on_a_closed_request_is_only_judged(self):
        self.assertEqual(self.read(pr(merge_state="BEHIND", head=OTHER), foreign_rebase=False)[1][1], "pr-changed")
        self.assertEqual(self.read(pr(state="CLOSED", merge_state="BEHIND", head=NEW), decision="D")[1][1], "pr-closed")


class AttemptTest(unittest.TestCase):
    """Every line of these rules names the attempt of the task, and attempt 1 when the task records none."""

    def lines(self, attempt, rule, args, **answers):
        meta = {"pushed": HEAD, "pr": 7, **({"attempt": attempt} if attempt else {})}
        t = {"id": 1, "status": "in_progress", "title": "Make it", "meta": meta}
        ops = Script(t, **answers)
        with contextlib.suppress(lifecycle.Refused):
            rule(t, *args(ops))
        return [act[-1]["attempt"] for act in ops.acts if act[0] == "say"]

    def test_the_attempt_of_each_line(self):
        plain = dict(fetch_new_head="no route")
        behind = dict(rebase_blocker="session live")
        cases = {
            "restack": (rules.restack, lambda ops: (ops, BRANCH, HEAD), dict(**STACKED, **IDLE, same_change=(True, ""),
                                                                             check_worktree=("pass", ""), resolve=None)),
            "take_host_head": (rules.take_host_head, lambda ops: (context(), ops, BRANCH, NEW, pr()), plain),
            "accept_foreign": (rules.accept_foreign, lambda ops: (context(), ops, BRANCH, NEW),
                               dict(target="main", check_commit=("could not check", "slow"))),
            "already_pushed": (rules.already_pushed, lambda ops: (context(), ops, NEW), dict(request_branch="task-1")),
            "push_over_foreign": (rules.push_over_foreign, lambda ops: (context(), ops, BRANCH, NEW, HEAD, "no"),
                                  dict(request_branch="task-1", remote_head=remote(OTHER), foreign_rebase=True,
                                       same_change=(False, "x"), push=(True, ""))),
            "rebase_branch": (rules.rebase_branch, lambda ops: (context(), ops, BRANCH, HEAD, BEHIND), behind),
            "host_catch_up": (rules.host_catch_up, lambda ops: (context(), ops, BRANCH, HEAD, BEHIND), dict(host_rebase=("current", ""))),
            "rebase_checked": (rules.rebase_checked, lambda ops: (context(), ops, BRANCH, NEW, HEAD),
                               dict(same_fork=False, check_commit=("could not check", "slow"))),
            "publish": (rules.publish, lambda ops: (context(after_rebase=""), ops, BRANCH, "HEAD"),
                        dict(full_sha=NEW, stale_base=None, request_branch="task-1", push=(True, ""), target="main")),
        }
        for name, (rule, args, answers) in cases.items():
            for attempt, said in ((3, 3), (None, 1)):
                with self.subTest(name, attempt=attempt):
                    self.assertEqual(self.lines(attempt, rule, args, **answers), [said])

    def test_the_attempt_of_a_first_publish(self):
        for attempt, said in ((3, 3), (None, 1)):
            meta = {"attempt": attempt} if attempt else {}
            t = {"id": 1, "status": "in_progress", "title": "Make it", "meta": meta}
            ops = Script(t, full_sha=NEW, stale_base=None, request_branch="task-1", target_holds=(False, ""), push=(False, "no"),
                         remote_head=remote(NEW), target="main", find_request=None, open_request=pr())
            rules.publish(t, context(after_rebase=""), ops, BRANCH, "HEAD")
            self.assertEqual([act[-1]["attempt"] for act in ops.acts if act[0] == "say"], [said, said])


class MergeRequestTest(unittest.TestCase):
    def merge(self, **answers):
        ops = Script(**answers)
        return rules.merge_request(7, "squash", HEAD, ops)

    def test_a_merge_that_the_host_accepts(self):
        self.assertEqual(self.merge(host_merge=(True, "")), (True, "", True))

    def test_a_failed_call_that_merged_after_all_is_our_merge(self):
        for failure in ((False, "HTTP 502"), codehost.HostError("timed out")):
            self.assertEqual(self.merge(host_merge=failure, read_request=pr(state="MERGED")), (True, "", True))

    def test_a_request_merged_at_another_head_is_not_our_merge(self):
        self.assertEqual(self.merge(host_merge=(False, "HTTP 502"), read_request=pr(state="MERGED", head=OTHER)), (False, "HTTP 502", False))

    def test_a_refusal_or_a_closed_request_will_not_land(self):
        for why in ("not mergeable", "not allowed"):
            self.assertEqual(self.merge(host_merge=(False, why), read_request=pr()), (False, why, False))
        self.assertEqual(self.merge(host_merge=(False, "HTTP 502"), read_request=pr(state="CLOSED")), (False, "HTTP 502", False))

    def test_an_unclear_failure_on_an_open_request_may_still_land(self):
        self.assertEqual(self.merge(host_merge=(False, "HTTP 502"), read_request=pr()), (False, "HTTP 502", None))
        self.assertEqual(self.merge(host_merge=codehost.HostError("reset"), read_request=pr()), (False, "reset", None))
        self.assertEqual(self.merge(host_merge=(False, ""), read_request=pr()), (False, "", None))

    def test_a_request_that_cannot_be_read_again_may_still_land(self):
        self.assertEqual(self.merge(host_merge=(False, "HTTP 502"), read_request=codehost.HostError("down")), (False, "HTTP 502", None))


RULE_MODULES = ("request_rules.py", "lifecycle.py")
OUTSIDE = {"run", "board", "subprocess", "os", "socket", "shutil", "mailbox", "config", "sqlite3", "urllib", "tempfile"}
RUN_PY_LINES = 14746  # goes down as rules leave run.py, never up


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

    def test_the_shell_and_the_script_have_the_methods_of_the_protocol(self):
        import run
        wanted = methods(rules.RequestOps)
        self.assertEqual(wanted, {name for name, value in vars(run.RequestShell).items() if callable(value) and not name.startswith("_")})
        self.assertLessEqual(set(ACTS), wanted)

    def test_run_py_does_not_grow(self):
        with open(os.path.join(SCRIPTS, "run.py")) as fh:
            self.assertLessEqual(sum(1 for _ in fh), RUN_PY_LINES)


if __name__ == "__main__":
    unittest.main()
