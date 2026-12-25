"""The rules for a task's request (scripts/request_rules.py), with scripted answers in place of git, the code host and
Taskgraph: no test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import contextlib
import copy
import inspect
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, SCRIPTS)

import events  # noqa: E402
import host as codehost  # noqa: E402
import lifecycle  # noqa: E402
import request_rules as rules  # noqa: E402

HEAD, OTHER = "a" * 40, "b" * 40
BASE, NEW = "c" * 40, "d" * 40
THIRD = "e" * 40


def methods(protocol):
    """{name: function} of the methods that `protocol` declares."""
    return {name: value for cls in reversed(protocol.__mro__) for name, value in vars(cls).items()
            if callable(value) and not name.startswith("_")}


OPS = methods(rules.RequestOps)
ACTS = {name for name, value in OPS.items() if inspect.signature(value).return_annotation is None}
SCRIPTS_MADE = []  # the scripts of the case that runs now


class Script:
    """The `ops` of a rule test for `task`. `log` holds every call in order, as (name, arguments...) with the keyword
    arguments in a last dict. An ask gives its prepared answer (an exception is raised, a function is called with the
    arguments); an act changes the meta of `task` as run.py does, and needs no answer. An ask with no answer fails, and so
    does an answer that the rule never asked for (Case.tearDown)."""

    def __init__(self, task, **answers):
        assert not set(answers) - set(OPS), f"not a method of RequestOps: {set(answers) - set(OPS)}"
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
        elif name == "write":
            self.written(meta, *args, **kw)
        elif name == "mark_merge":
            meta["merge_requested"] = {"head": args[0], "by": args[1]}
        elif name == "mark_merged":
            self.merged(meta, *args, **kw)

    def written(self, meta, values=None, unset=None):
        meta.update(values or {})
        for key in unset or ():
            meta.pop(key, None)

    def merged(self, meta, by, pushed=None, landed=None):
        meta.pop("merge_requested", None)
        extra = {} if pushed is None else {"pushed": pushed}
        if not meta.get("merged_at"):
            meta.update(merged_at="now", merged_by=by, **extra)
        else:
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

    def refused(self, call):
        """(message, code) of the refusal that `call()` raises."""
        with self.assertRaises(lifecycle.Refused) as caught:
            call()
        return str(caught.exception), caught.exception.code


def orders(level="any", stop=False, enabled=False, pr_manager=False):
    return types.SimpleNamespace(level=level, merge=level == "any", stop=stop, pr_manager=pr_manager, rules={"enabled": enabled})


def pr(state="OPEN", merge_state="CLEAN", head=HEAD, number=7, raw_state=None, merge_commit=None, base="main"):
    return codehost.PR(number, f"https://host/{number}", state, head, "task-1", base, None, merge_commit, merge_state, raw_state or merge_state.lower())


def task(pushed=HEAD, status="in_progress", attempt=2, **meta):
    return {"id": 1, "status": status, "title": "Make it",
            "meta": {**({"attempt": attempt} if attempt else {}), **({"pushed": pushed} if pushed else {}), **meta}}


def context(method="squash", catch_up="host", cap=2, after_rebase="make check"):
    return rules.RequestContext(lambda number: f"PR #{number}", "origin", method, catch_up, cap, after_rebase, "ci/")


def answers(*values):
    """An answer that gives `values` one after the other."""
    left = iter(values)
    return lambda *args, **kw: next(left)


REDO = 'to redo it, run.py abandon 1 <died|tool-error|stuck|failed|scope-wrong|superseded|operator> --why "<one line>", then run.py launch 1 --attempt 3'
ORDERS = ("orders",)


def written(meta=None, unset=None):
    """The log entry of one `write`."""
    return ("write", *([meta] if meta is not None else []), *([{"unset": unset}] if unset is not None else []))


def dropped(key):
    return written(unset=(key,))


def commits(**found):
    """An answer of commit_of: the branch of the task holds `tip`, a recorded head is itself, no head is none."""
    return lambda ref: found.get("tip") if ref.startswith("refs/heads/") else ref or None


TIP_OF = ("commit_of", "refs/heads/worktree-task-1")


def fetched(head):
    """The calls of foreign_rebase for a head that carries the change of the pushed one."""
    return [("fetch_new_head", head), ("same_change", HEAD, head)]


class OnRequestTest(Case):
    def judge(self, p, t=None, ctx=None, **given):
        """The calls of on_request for the task `t` and the request `p`, without the first one (landed_in_batch)."""
        ops = Script(t or task(), **{"landed_in_batch": None, **given})
        rules.on_request(ops.task, p, ctx or context(), ops)
        self.assertEqual(ops.log[0], ("landed_in_batch", p))
        return ops.log[1:]

    def test_an_open_request_with_no_pushed_head_is_not_merged(self):
        self.assertEqual(self.judge(pr(), task(pushed=None)),
                         [("say", "pr-unpinned", "PR #7 is open but no pushed head is recorded for #1; nothing is merged",
                           "run.py close 1 (pushes the branch and records the head)")])

    def test_a_merged_request_is_recorded_without_a_look_at_the_orders_and_cleaned_up(self):
        p = pr(state="MERGED", merge_commit="c0ffee1")
        self.assertEqual(self.judge(p, landed=None),
                         [("landed", p), ("mark_merged", "operator", {"landed": None, "pushed": HEAD}),
                          ("say", "merged", "PR #7 merged at c0ffee1; recorded merged_by=operator"), ("cleanup",)])

    def test_a_merged_request_names_who_asked_for_the_merge_and_what_landed(self):
        p = pr(state="MERGED", head=OTHER)
        self.assertEqual(self.judge(p, task(merge_requested={"head": OTHER, "by": "pr-manager"}), landed=("f00", OTHER)),
                         [("landed", p), ("mark_merged", "pr-manager", {"landed": ("f00", OTHER), "pushed": OTHER}),
                          ("say", "merged", "PR #7 merged at unknown commit; recorded merged_by=pr-manager"), ("cleanup",)])

    def test_a_mark_for_another_head_does_not_name_the_merger(self):
        p = pr(state="MERGED")
        self.assertEqual(self.judge(p, task(merge_requested={"head": OTHER, "by": "manager"}), landed=None)[1],
                         ("mark_merged", "operator", {"landed": None, "pushed": HEAD}))

    def test_a_member_that_landed_in_a_batch_is_merged_without_a_look_at_its_own_state(self):
        batch = pr(state="MERGED", number=9, merge_commit="d00d")
        for state in ("CLOSED", "OPEN"):  # an open one is clean and may merge, yet is not merged again
            with self.subTest(state):
                t = task(merge_requested={"head": HEAD, "by": "pr-manager", "batch": {"number": 9, "head": OTHER}})
                self.assertEqual(self.judge(pr(state=state), t, landed_in_batch=batch),
                                 [("mark_merged", "pr-manager", {"pushed": HEAD}),
                                  ("say", "merged", "PR #7 merged in the batch PR #9 at d00d; recorded merged_by=pr-manager"), ("cleanup",)])

    def test_a_batch_with_no_known_commit_says_so(self):
        log = self.judge(pr(head=OTHER), landed_in_batch=pr(state="MERGED", number=9))
        self.assertEqual(log, [("mark_merged", "operator", {"pushed": OTHER}),
                               ("say", "merged", "PR #7 merged in the batch PR #9 at unknown commit; recorded merged_by=operator"),
                               ("cleanup",)])

    def test_a_closed_request_asks_for_a_decision_or_a_redo(self):
        log = self.judge(pr(state="CLOSED"), decision=lambda text: f"<add {text}>")
        self.assertEqual(log, [("decision", "PR #7 for #1 was closed: redo or drop?"),
                               ("say", "pr-closed", "PR #7 closed without a merge",
                                f"reopen it on the host and run.py record, or <add PR #7 for #1 was closed: redo or drop?>; {REDO}")])

    def test_a_done_task_cannot_be_redone(self):
        said = self.judge(pr(state="CLOSED"), task(status="done"), decision="D")[-1]
        self.assertTrue(said[3].endswith("; #1 is done (closed by 0.18.0), so a fix is a new task"), said)

    def test_a_head_that_the_host_rebased_waits_for_close(self):
        self.assertEqual(self.judge(pr(head=OTHER), task(host_rebase=HEAD)),
                         [("say", "pr-rebased", "PR #7 head is bbbbbbb: the host rebased aaaaaaa; not checked yet",
                           "run.py close 1 (checks that the change is the same and records the new head)")])

    def test_a_rebase_by_someone_else_with_the_same_change_is_taken(self):
        log = self.judge(pr(head=OTHER), fetch_new_head="", same_change=(True, ""), request_branch="task-1",
                         target="main", check_commit=("could not check", "why"))
        self.assertEqual(log, [*fetched(OTHER), ("request_branch",), ("target",), ("check_commit", OTHER),
                               ("say", "pr-rebased", "origin/task-1 head is bbbbbbb: rebased by someone else from aaaaaaa; "
                                "not checked: why", "fix the cause, then run.py record", {"attempt": 2})])

    def test_a_head_that_changed_is_left_to_the_operator(self):
        self.assertEqual(self.judge(pr(head=OTHER), fetch_new_head="gone"), [
            ("fetch_new_head", OTHER),
            ("say", "pr-changed", "PR #7 head is bbbbbbb, not the pushed aaaaaaa; not merged by run.py",
             "the operator decides: reset the branch to aaaaaaa and push, or merge by hand and run.py merged 1 --by operator")])

    def test_each_state_that_cannot_merge_yet_says_its_next_step(self):
        for state, raw, event, detail, step in (
                ("UNKNOWN", "unstable", "pr-pending", "PR #7 state unstable", "run.py record later"),
                ("DRAFT", "draft", "pr-draft", "PR #7 is a draft", "mark it ready on the host"),
                ("BEHIND", "behind", "pr-behind", "PR #7 is behind main", "run.py close 1 (asks the host to rebase it)")):
            with self.subTest(state):
                self.assertEqual(self.judge(pr(merge_state=state, raw_state=raw), orders=orders()), [ORDERS, ("say", event, detail, step)])

    def test_a_behind_request_with_local_catch_up_names_the_rebase(self):
        log = self.judge(pr(merge_state="BEHIND"), ctx=context(catch_up="local"), orders=orders())
        self.assertEqual(log, [ORDERS, ("say", "pr-behind", "PR #7 is behind main", "run.py close 1 (rebases onto origin/main and pushes again)")])

    def test_a_conflict_offers_a_round_below_the_cap_and_the_override_from_it(self):
        asked = ("decision", "Resolve PR #7 conflicts with main")
        below = self.judge(pr(merge_state="DIRTY"), orders=orders(), decision=lambda text: f"<add {text}>")
        self.assertEqual(below, [ORDERS, asked, ("say", "conflict", "PR #7 conflicts with main",
                                                 "run.py round 1 rebase (a new attempt on the same request), or <add Resolve PR #7 conflicts with main>")])
        at = self.judge(pr(merge_state="DIRTY"), task(rounds=2), orders=orders(), decision="D")
        self.assertEqual(at, [ORDERS, asked, ("say", "conflict", "PR #7 conflicts with main",
                                              "D; or run.py round 1 rebase --attempt 3 to override the cap of 2 rounds")])

    def test_a_blocked_request_names_the_blockers(self):
        log = self.judge(pr(merge_state="BLOCKED", raw_state="blocked"), orders=orders(), blockers=lambda number: f"1 fail of {number}")
        self.assertEqual(log, [ORDERS, ("blockers", 7), ("say", "pr-blocked", "PR #7 blocked; 1 fail of 7",
                                                          f"run.py record later; if a required check failed, {REDO}")])

    def test_a_clean_request_is_not_merged_during_a_pause(self):
        self.assertEqual(self.judge(pr(), orders=orders(stop=True)),
                         [ORDERS, ORDERS, ("say", "ready-to-merge", "PR #7 is clean; not merged during a pause")])

    def test_a_clean_request_that_the_orders_do_not_merge_says_who_does(self):
        for given, step in ((orders(level="none"), "merge it on the host, then run.py record"),
                            (orders(level="pr-manager"), "the pr-manager merges it (run.py pr-merge)"),
                            (orders(level="none", pr_manager=True), "the pr-manager merges it (run.py pr-merge)")):
            self.assertEqual(self.judge(pr(), orders=given), [ORDERS, ORDERS, ("say", "ready-to-merge", "PR #7 is clean", step)])

    def test_a_clean_request_is_marked_then_merged_then_recorded(self):
        log = self.judge(pr(), ctx=context(method="rebase"), orders=orders(), host_merge=(True, ""),
                         read_request=pr(state="MERGED", merge_commit="c0ffee1"))
        self.assertEqual(log, [ORDERS, ORDERS, ("mark_merge", HEAD, "manager"), ("host_merge", 7, "rebase", HEAD),
                               ("mark_merged", "manager"), ("read_request", 7),
                               ("say", "merged", "PR #7 merged (rebase) at c0ffee1"), ("cleanup",)])

    def test_a_merge_whose_commit_the_host_does_not_give_says_so(self):
        log = self.judge(pr(), orders=orders(), host_merge=(True, ""), read_request=pr(state="MERGED"))
        self.assertEqual(log[-2], ("say", "merged", "PR #7 merged (squash) at unknown commit"))

    REFUSED = [ORDERS, ORDERS, ("mark_merge", HEAD, "manager"), ("host_merge", 7, "squash", HEAD), ("read_request", 7)]
    FIX = "fix the cause (permission, protection, method) and run.py record"

    def test_a_refused_merge_takes_the_mark_off(self):
        log = self.judge(pr(), orders=orders(), host_merge=(False, "not mergeable"), read_request=pr())
        self.assertEqual(log, [*self.REFUSED, dropped("merge_requested"), ("say", "merge-failed", "PR #7: not mergeable", self.FIX)])

    def test_a_merge_whose_outcome_is_unknown_keeps_the_mark(self):
        log = self.judge(pr(), orders=orders(), host_merge=(False, "connection reset by peer"), read_request=pr())
        self.assertEqual(log, [*self.REFUSED, ("say", "merge-failed", "PR #7: connection reset by peer", self.FIX)])

    def test_a_merge_that_the_pr_manager_asked_for_is_not_marked_and_keeps_its_mark_when_refused(self):
        t = task(merge_requested={"head": HEAD, "by": "pr-manager"})
        log = self.judge(pr(), t, orders=orders(), host_merge=(False, "not mergeable"), read_request=pr())
        self.assertEqual(log, [ORDERS, ORDERS, ("host_merge", 7, "squash", HEAD), ("read_request", 7),
                               ("say", "merge-failed", "PR #7: not mergeable", self.FIX)])
        self.assertEqual(t["meta"]["merge_requested"], {"head": HEAD, "by": "pr-manager"})

    def test_a_hold_stops_a_clean_request_with_no_line_of_its_own(self):
        log = self.judge(pr(base="release"), orders=orders(enabled=True), hold={"hits": ["migrations"]})
        self.assertEqual(log, [ORDERS, ("hold", HEAD, "release"), ORDERS])

    def test_a_hold_is_looked_up_for_every_merge_state_of_an_open_request_at_the_pushed_head(self):
        log = self.judge(pr(merge_state="DRAFT"), orders=orders(enabled=True), hold=None)
        self.assertEqual(log, [ORDERS, ("hold", HEAD, "main"), ("say", "pr-draft", "PR #7 is a draft", "mark it ready on the host")])

    def test_no_hold_is_looked_up_for_a_merged_request_a_changed_head_or_no_pushed_head(self):
        merged, moved = pr(state="MERGED"), pr(head=OTHER)
        self.assertEqual([c[0] for c in self.judge(merged, landed=None)], ["landed", "mark_merged", "say", "cleanup"])
        self.assertEqual([c[0] for c in self.judge(moved, fetch_new_head="gone")], ["fetch_new_head", "say"])
        self.assertEqual([c[0] for c in self.judge(pr(), task(pushed=None))], ["say"])

    def test_no_hold_lets_a_clean_request_merge_with_the_rules_on(self):
        log = self.judge(pr(), orders=orders(enabled=True), hold=None, host_merge=(True, ""), read_request=pr(state="MERGED"))
        self.assertEqual(log[:4], [ORDERS, ("hold", HEAD, "main"), ORDERS, ("mark_merge", HEAD, "manager")])


STACKED = dict(stale_base=(BASE, "origin/main", ["s1"]), commit_line=lambda sha: f"{sha} subject")
IDLE = dict(rebase_blocker=None, worktree_head=HEAD, count_commits="1", rebase=NEW)
CHECKED = dict(same_change=(True, "no reason"), check_worktree=("pass", "a note"))
REFUSE = f"worktree-task-1 carries commits of its stacked base ccccccc that origin/main holds under other SHAs (s1 subject); "
FIX = "git -C .claude/worktrees/task-1 rebase --onto origin/main ccccccc worktree-task-1, then run.py close 1"
BRANCH = "worktree-task-1"
FOUND = [("stale_base", HEAD), ("commit_line", "s1")]
LOOKED = [*FOUND, ("rebase_blocker", BRANCH), ("worktree_head",)]
MOVED = [*LOOKED, ("count_commits", BASE, HEAD), ("rebase", "origin/main", BASE)]
JUDGED = [*MOVED, ("same_change", HEAD, NEW)]
PASSED = [*JUDGED, ("check_worktree",), ("remember_check", NEW, "pass", "a note")]
MOVED_SAID = ("say", "rebased", "1 own commit onto origin/main at ddddddd; the stacked base ccccccc is merged under other "
              "SHAs (s1 subject); same change as aaaaaaa", {"attempt": 2})


class StaleTextTest(Case):
    def text(self, t=None, lines=("s1",), count=1, then=None):
        return rules.stale_text(t or task(), BRANCH, BASE, "origin/main", list(lines), count, then)

    def test_a_refusal_names_the_base_and_the_stale_commits_and_how_to_move_them(self):
        self.assertEqual(self.text(lines=("s1 subject",)), ("s1 subject", REFUSE, FIX))

    def test_commits_past_the_named_ones_are_counted(self):
        self.assertEqual(self.text(lines=("s1", "s2"), count=2)[0], "s1; s2")
        self.assertEqual(self.text(lines=("s1", "s2"), count=7)[0], "s1; s2; and 5 more")

    def test_the_fix_is_a_round_for_an_open_request_that_waits_for_its_merge(self):
        waits, runs = "awaiting_merge", "running"
        for t, then, fix in ((task(pr=7, phase=waits), None, "run.py round 1 rebase"), (task(phase=waits), None, FIX),
                             (task(pr=7, phase=runs), None, FIX),
                             (task(phase=runs), "run.py verify 1", FIX.replace("run.py close 1", "run.py verify 1"))):
            self.assertEqual(self.text(t, then=then)[2], fix)


class RebaseOwnCommitsTest(Case):
    def rebase(self, **given):
        """(result or (message, code) of the refusal, the calls)."""
        ops = Script(task(), **given)
        try:
            return rules.rebase_own_commits(ops.task, ops, BRANCH, HEAD, BASE, "origin/main", REFUSE, FIX), ops.log
        except lifecycle.Refused as exc:
            return (str(exc), exc.code), ops.log

    def test_the_own_commits_move_onto_the_target_and_the_check_is_kept(self):
        self.assertEqual(self.rebase(**IDLE, **CHECKED), ((NEW, "1"), PASSED[len(FOUND):]))

    def test_a_worktree_that_cannot_be_rebased_refuses_with_the_fix(self):
        self.assertEqual(self.rebase(rebase_blocker="worktree dirty"),
                         ((f"{REFUSE}cannot rebase them away: worktree dirty; fix: {FIX}", 2), [("rebase_blocker", BRANCH)]))
        self.assertEqual(self.rebase(rebase_blocker=None, worktree_head=OTHER),
                         ((f"{REFUSE}cannot rebase them away: the worktree is not at aaaaaaa; fix: {FIX}", 2), LOOKED[len(FOUND):]))

    def test_a_conflict_leaves_the_branch_as_it_was(self):
        self.assertEqual(self.rebase(**{**IDLE, "rebase": None}), (
            (f"{REFUSE}rebasing the own commits onto origin/main conflicted; rebase aborted; fix: {FIX}", 2), MOVED[len(FOUND):]))

    def test_a_changed_diff_is_undone(self):
        for restored, text in ((True, "restored aaaaaaa"),
                               (False, "could not restore aaaaaaa; run git -C .claude/worktrees/task-1 reset --hard aaaaaaa")):
            self.assertEqual(self.rebase(**IDLE, same_change=(False, "different diff"), restore_head=restored), (
                (f"{REFUSE}rebasing the own commits onto origin/main changed the diff (different diff); {text}; fix: {FIX}", 2),
                [*JUDGED[len(FOUND):], ("restore_head", HEAD)]))

    def test_an_after_rebase_that_does_not_pass_is_undone(self):
        for state, word in (("fail", "failed"), ("could not check", "could not run")):
            result = self.rebase(**IDLE, same_change=(True, ""), check_worktree=(state, "exit 1"), restore_head=True)
            self.assertEqual(result, ((f"{REFUSE}after_rebase {word} after rebasing the own commits onto origin/main: exit 1; "
                                       f"restored aaaaaaa; fix: {FIX}", 2),
                                      [*JUDGED[len(FOUND):], ("check_worktree",), ("restore_head", HEAD)]))


class RestackTest(Case):
    """The order of the parts."""

    def test_a_branch_with_no_stale_base_is_published_as_it_is(self):
        ops = Script(task(), stale_base=None)
        self.assertEqual((rules.restack(ops.task, ops, BRANCH, HEAD), ops.log), (HEAD, [("stale_base", HEAD)]))

    def test_the_own_commits_move_and_the_verdict_moves_with_them(self):
        stale = [f"s{n}" for n in range(1, 8)]
        ops = Script(task(verdict_ref=HEAD), **{**STACKED, "stale_base": (BASE, "origin/main", stale)},
                     **{**IDLE, "count_commits": "2"}, **CHECKED, commit_of=commits())
        self.assertEqual(rules.restack(ops.task, ops, BRANCH, HEAD), NEW)
        self.assertEqual(ops.log, [
            ("stale_base", HEAD), *[("commit_line", f"s{n}") for n in range(1, 6)], *PASSED[len(FOUND):],
            ("commit_of", HEAD), written({"verdict_ref": NEW}), (
                "say", "rebased", "2 own commits onto origin/main at ddddddd; the stacked base ccccccc is merged under other SHAs "
                "(s1 subject; s2 subject; s3 subject; s4 subject; s5 subject; and 2 more); same change as aaaaaaa", ATTEMPT)])

    def test_a_verdict_of_another_commit_stays(self):
        ops = Script(task(), **STACKED, **IDLE, **CHECKED, commit_of=commits())
        rules.restack(ops.task, ops, BRANCH, HEAD)
        self.assertEqual(ops.log, [*PASSED, ("commit_of", ""), MOVED_SAID])

    def test_a_kept_worker_is_stopped_before_the_worktree_is_looked_at(self):
        for stop, stopped in ((False, []), (True, [("stop_workers", 2, "the stacked base merged; the own commits are rebased")])):
            ops = Script(task(), **STACKED, rebase_blocker="session live")
            said, _ = self.refused(lambda: rules.restack(ops.task, ops, BRANCH, HEAD, "run.py verify 1", stop))
            self.assertEqual(said, f"{REFUSE}cannot rebase them away: session live; fix: " + FIX.replace("close 1", "verify 1"))
            self.assertEqual(ops.log, [*FOUND, *stopped, ("rebase_blocker", BRANCH)])


CI_NEXT = "run.py record later; the host's CI tests the new head"
ROUND = "run.py round 1 rebase (a new attempt on the same request), or D"
ATTEMPT = {"attempt": 2}


class PinHeadTest(Case):
    def test_a_merge_mark_of_another_head_goes_with_the_new_head(self):
        mark = {"head": HEAD, "by": "manager"}
        for t, head, unset in ((task(), NEW, ()), (task(merge_requested=mark), HEAD, ()),
                               (task(merge_requested=mark), NEW, ("merge_requested",))):
            ops = Script(t)
            rules.pin_head(t, ops, head)
            self.assertEqual(ops.log, [written({"pushed": head}, unset)])

    def move(self, t, tip):
        holds = {HEAD: "1" * 40, OTHER: "2" * 40, "": None}  # a recorded head is a name; what it resolves to is compared
        ops = Script(t, commit_of=lambda ref: tip if ref == TIP_OF[1] else holds[ref])
        rules.move_head(t, ops, BRANCH, NEW)
        return ops.log

    def test_the_task_branch_is_kept_only_when_it_holds_the_pushed_and_verified_head(self):
        one, two = "1" * 40, "2" * 40
        for tip, verdict, keep in ((one, HEAD, True), (one, OTHER, False), (two, HEAD, False), (None, HEAD, False), (one, None, False)):
            log = self.move(task(**({"verdict_ref": verdict} if verdict else {})), tip)
            meta = {"pushed": NEW, "verdict_ref": NEW, **({"caught_up_from": tip} if keep else {})}
            compared = [("commit_of", verdict or "")] if tip == one else []
            self.assertEqual(log, [TIP_OF, ("commit_of", HEAD), *compared, written(meta, ())], (tip, verdict))

    def test_a_branch_with_no_recorded_head_is_not_kept(self):
        self.assertEqual(self.move(task(pushed=None), "1" * 40),
                         [TIP_OF, ("commit_of", ""), written({"pushed": NEW, "verdict_ref": NEW}, ())])


MOVE = [TIP_OF, ("commit_of", HEAD), ("commit_of", ""), written({"pushed": NEW, "verdict_ref": NEW}, ())]
MOVABLE = dict(commit_of=commits(tip=HEAD))


class TakeHostHeadTest(Case):
    def take(self, t=None, **given):
        ops = Script(t or task(host_rebase=HEAD), **given)
        rules.take_host_head(ops.task, context(), ops, BRANCH, NEW, pr())
        return ops.log

    def test_the_new_head_of_the_host_is_taken(self):
        log = self.take(fetch_new_head="", same_change=(True, ""), check_commit=("pass", ""), **MOVABLE)
        self.assertEqual(log, [("fetch_new_head", NEW), ("same_change", HEAD, NEW), ("check_commit", NEW), dropped("host_rebase"), *MOVE,
                               ("say", "rebased", "onto main at ddddddd on the host; same change as aaaaaaa", CI_NEXT, ATTEMPT)])

    def test_a_head_that_cannot_be_fetched_or_checked_keeps_the_mark(self):
        for given, asked, why in (
                ({"fetch_new_head": "no route"}, [], "no route"),
                ({"fetch_new_head": "", "same_change": (True, ""), "check_commit": ("could not check", "slow")},
                 [("same_change", HEAD, NEW), ("check_commit", NEW)], "slow")):
            self.assertEqual(self.take(**given), [("fetch_new_head", NEW), *asked, (
                "say", "pr-rebased", f"PR #7 head is ddddddd: the host rebased aaaaaaa; not checked: {why}",
                "fix the cause, then run.py close 1", ATTEMPT)])

    def test_a_changed_diff_is_not_checked_and_asks_for_a_decision(self):
        log = self.take(fetch_new_head="", same_change=(False, "different diff"), decision=lambda text: f"<{text}>")
        self.assertEqual(log, [
            ("fetch_new_head", NEW), ("same_change", HEAD, NEW), dropped("host_rebase"),
            ("decision", "Rebase worktree-task-1 onto main by hand for PR #7"),
            ("say", "changed", "the host rebased PR #7 onto main at ddddddd, and the diff changed (different diff); pushed stays "
             "aaaaaaa, so run.py does not merge it", "<Rebase worktree-task-1 onto main by hand for PR #7>", ATTEMPT)])

    def test_an_after_rebase_failure_offers_a_round(self):
        log = self.take(fetch_new_head="", same_change=(True, ""), check_commit=("fail", "exit 1"), decision="D")
        self.assertEqual(log, [
            ("fetch_new_head", NEW), ("same_change", HEAD, NEW), ("check_commit", NEW), dropped("host_rebase"),
            ("decision", "Rebase worktree-task-1 onto main for PR #7"),
            ("say", "conflict", "the host rebased PR #7 onto main at ddddddd, and after_rebase failed: exit 1; pushed stays "
             "aaaaaaa, so run.py does not merge it", ROUND, ATTEMPT)])


class AcceptForeignTest(Case):
    def accept(self, t, **given):
        ops = Script(t, **{"target": "main", **given})
        return rules.accept_foreign(t, context(), ops, BRANCH, NEW), ops.log

    def test_a_checked_rebase_of_someone_else_moves_the_head(self):
        self.assertEqual(self.accept(task(pr=7), check_commit=("pass", ""), **MOVABLE), ("taken", [
            ("target",), ("check_commit", NEW), *MOVE,
            ("say", "rebased", "PR #7 was rebased by someone else onto main at ddddddd; same change as aaaaaaa, accepted",
             CI_NEXT, ATTEMPT)]))

    def test_a_check_that_cannot_run_names_the_branch_when_there_is_no_request(self):
        self.assertEqual(self.accept(task(), request_branch="task-1", check_commit=("could not check", "slow")), ("", [
            ("request_branch",), ("target",), ("check_commit", NEW),
            ("say", "pr-rebased", "origin/task-1 head is ddddddd: rebased by someone else from aaaaaaa; not checked: slow",
             "fix the cause, then run.py record", ATTEMPT)]))

    def test_a_failed_check_offers_a_round_with_a_decision_on_every_blocker(self):
        result = self.accept(task(pr=7), check_commit=("fail", "exit 1"), decision=lambda text, listed=True: "listed" if listed else "D")
        self.assertEqual(result, ("", [
            ("target",), ("check_commit", NEW), ("decision", "Rebase worktree-task-1 onto main for PR #7", {"listed": False}),
            ("say", "conflict", "PR #7 was rebased by someone else onto main at ddddddd, and after_rebase failed: exit 1; pushed "
             "stays aaaaaaa, so run.py does not merge it", ROUND, ATTEMPT)]))


def remote(at, read=True, error=""):
    return rules.RemoteHead(read, at, error)


HOOK = "fix the cause (a pre-push hook, credentials, or a protected branch), then run.py close 1"
UNSET = "unset the pr, pr_branch and pushed meta of #1 to publish again"
OPERATOR = "the operator decides: reset the remote branch to aaaaaaa, or merge by hand and run.py merged 1 --by operator"
ASKED = [("request_branch",), ("remote_head", "task-1")]


class PushRefusedTest(Case):
    def said(self, seen, why="hook said no", t=None):
        ops = Script(t or task(), request_branch="task-1", remote_head=seen)
        rules.push_refused(ops.task, context(), ops, HEAD, why)
        self.assertEqual(ops.log[:-1], ASKED)
        return ops.log[-1]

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
        self.assertEqual(self.said(remote(""), t=task(attempt=None))[-1], {"attempt": None})


def recorded(head, branch="task-1"):
    return [("request_branch",), written({"pushed": head}, ()),
            ("say", "pushed", f"{head[:7]} is already on origin/{branch}", "run.py record", ATTEMPT)]


class AlreadyPushedTest(Case):
    def test_the_head_that_the_remote_holds_is_recorded(self):
        ops = Script(task(), request_branch="task-1")
        self.assertEqual(rules.already_pushed(ops.task, context(), ops, NEW), "already")
        self.assertEqual(ops.log, recorded(NEW))


def changes(theirs, ours):
    """An answer of same_change: whether their head, and then ours, carries the change of the pushed head."""
    return lambda old, new: (theirs if new in (OTHER, THIRD) else ours, "different diff")


class ForeignRebaseTest(Case):
    def judge(self, **given):
        ops = Script(task(), **given)
        return rules.foreign_rebase(ops.task, ops, OTHER), ops.log

    def test_a_fetched_head_with_the_same_change_is_a_rebase(self):
        self.assertEqual(self.judge(fetch_new_head="", same_change=(True, "")), (True, fetched(OTHER)))
        self.assertEqual(self.judge(fetch_new_head="", same_change=(False, "different diff")), (False, fetched(OTHER)))

    def test_a_head_that_cannot_be_fetched_or_compared_is_no_rebase(self):
        self.assertEqual(self.judge(fetch_new_head="no route"), (False, [("fetch_new_head", OTHER)]))
        self.assertEqual(self.judge(fetch_new_head="", same_change=lifecycle.Refused("git fetch failed")), (False, fetched(OTHER)))


FOREIGN = fetched(OTHER)  # the remote branch moved to OTHER: is that a rebase of the pushed head?
OURS = ("same_change", HEAD, NEW)
NOT_A_REBASE = dict(fetch_new_head="gone")


class PushOverForeignTest(Case):
    def over(self, seen, **given):
        ops = Script(task(), request_branch="task-1", remote_head=seen, **given)
        return rules.push_over_foreign(ops.task, context(), ops, BRANCH, NEW, HEAD, "rejected"), ops.log

    def test_a_remote_that_holds_the_head_needs_no_push(self):
        self.assertEqual(self.over(remote(NEW)), ("already", [*ASKED, *recorded(NEW)]))

    def test_a_foreign_rebase_of_the_same_change_is_taken(self):
        result = self.over(remote(OTHER), fetch_new_head="", same_change=changes(True, True), target="main",
                           check_commit=("could not check", "slow"))
        self.assertEqual(result, ("", [*ASKED, *FOREIGN, OURS, ("request_branch",), ("target",), ("check_commit", OTHER),
                                       ("say", "pr-rebased", "origin/task-1 head is bbbbbbb: rebased by someone else from aaaaaaa; "
                                        "not checked: slow", "fix the cause, then run.py record", ATTEMPT)]))

    def test_a_new_change_is_pushed_over_a_foreign_rebase_of_the_old_one(self):
        result = self.over(remote(OTHER), fetch_new_head="", same_change=changes(True, False), push=(True, ""))
        self.assertEqual(result, ("pushed", [
            *ASKED, *FOREIGN, OURS, ("push", BRANCH, "task-1", OTHER, NEW), written({"pushed": NEW}, ()),
            ("say", "pushed", "ddddddd to origin/task-1, over the rebase of someone else at bbbbbbb", "run.py record", ATTEMPT)]))

    def test_a_second_refusal_is_told_against_their_head(self):
        result = self.over(answers(remote(OTHER), remote(THIRD)), fetch_new_head="", same_change=changes(True, False),
                           push=(False, "stale info"))
        self.assertEqual(result, ("", [
            *ASKED, *FOREIGN, OURS, ("push", BRANCH, "task-1", OTHER, NEW), *ASKED,
            ("say", "push-refused", "origin/task-1 is not at bbbbbbb; someone else pushed; it is at eeeeeee now; git said: stale info",
             "the operator decides: reset the remote branch to bbbbbbb, or merge by hand and run.py merged 1 --by operator", ATTEMPT)]))

    def test_a_move_that_is_no_foreign_rebase_is_refused(self):
        result, log = self.over(remote(OTHER), **NOT_A_REBASE)
        self.assertEqual((result, log[:-1]), ("", [*ASKED, ("fetch_new_head", OTHER), *ASKED]))
        self.assertEqual(log[-1][1:3], ("push-refused", "origin/task-1 is not at aaaaaaa; someone else pushed; it is at bbbbbbb now; "
                                        "git said: rejected"))

    def test_a_remote_at_the_pushed_head_or_without_the_branch_is_not_asked_about_a_rebase(self):
        for seen in (remote(HEAD), remote(""), remote(OTHER, read=False)):
            result, log = self.over(seen)
            self.assertEqual((result, log[:-1], log[-1][0]), ("", [*ASKED, *ASKED], "say"), seen)


BEHIND = pr(merge_state="BEHIND")
REBASE = [("rebase_blocker", BRANCH), ("rebase",)]
SAME = [*REBASE, ("same_change", HEAD, NEW)]
CHECK = [*SAME, ("check_worktree",)]
PUSH = [*CHECK, written({"verdict_ref": NEW}), ("say", "rebased", "onto origin/main at ddddddd; same change as aaaaaaa", ATTEMPT),
        ("push", BRANCH, "task-1", THIRD, NEW)]
NO_REBASE = ("say", "pr-behind", "PR #7 is behind main; cannot rebase: session live",
             "rebase worktree-task-1 by hand, then run.py close 1", ATTEMPT)


class RebaseBranchTest(Case):
    def rebase(self, **given):
        ops = Script(task(THIRD, pr_branch="task-1"), **{"rebase_blocker": None, **given})
        rules.rebase_branch(ops.task, context(), ops, BRANCH, HEAD, BEHIND)
        return ops.log

    def test_a_rebased_branch_is_pushed_and_recorded(self):
        log = self.rebase(rebase=NEW, push=(True, ""), **CHECKED)
        self.assertEqual(log, [*PUSH, written({"pushed": NEW}, ()), ("say", "pushed", "ddddddd to origin/task-1", ATTEMPT)])

    def test_a_refused_push_looks_at_the_remote_branch(self):
        log = self.rebase(rebase=NEW, push=(False, "stale info"), request_branch="task-1", remote_head=remote(""), **CHECKED)
        self.assertEqual(log, [*PUSH, *ASKED, *ASKED, ("say", "push-refused", "origin/task-1 is gone; the host may delete it after a "
                                                         "merge or a close; git said: stale info", UNSET, ATTEMPT)])

    def test_a_worktree_that_cannot_be_rebased_is_left_behind(self):
        self.assertEqual(self.rebase(rebase_blocker="session live"), [("rebase_blocker", BRANCH), NO_REBASE])

    def test_a_conflict_offers_a_round(self):
        self.assertEqual(self.rebase(rebase=None, decision="D"), [
            *REBASE, ("decision", "Rebase worktree-task-1 onto main for PR #7"),
            ("say", "conflict", "rebasing worktree-task-1 onto origin/main conflicted; rebase aborted", ROUND, ATTEMPT)])

    def test_a_changed_diff_is_undone_and_asks_for_a_decision(self):
        text = "Rebase worktree-task-1 onto main by hand for PR #7"
        log = self.rebase(rebase=NEW, same_change=(False, "different diff"), decision=lambda text: f"<{text}>")
        self.assertEqual(log, [*SAME, ("undo_rebase", HEAD), ("decision", text), (
            "say", "changed", "the rebase onto main changed the diff (different diff); restored aaaaaaa", f"<{text}>", ATTEMPT)])

    def test_a_check_that_cannot_run_is_undone(self):
        log = self.rebase(rebase=NEW, same_change=(True, ""), check_worktree=("could not check", "slow"))
        self.assertEqual(log, [*CHECK, ("undo_rebase", HEAD), (
            "say", "pr-behind", "PR #7 is behind main; after_rebase could not run after rebasing worktree-task-1: slow; restored aaaaaaa",
            "fix the cause, then run.py close 1", ATTEMPT)])

    def test_a_failed_check_is_undone_and_offers_a_round(self):
        log = self.rebase(rebase=NEW, same_change=(True, ""), check_worktree=("fail", "exit 1"), decision="D")
        self.assertEqual(log, [*CHECK, ("undo_rebase", HEAD), ("decision", "Rebase worktree-task-1 onto main for PR #7"), (
            "say", "conflict", "after_rebase failed after rebasing worktree-task-1 onto origin/main: exit 1; restored aaaaaaa",
            ROUND, ATTEMPT)])


class HostCatchUpTest(Case):
    MARK = [written({"host_rebase": THIRD}), ("host_rebase", 7)]  # the pushed head, not the local one
    OFF = dropped("host_rebase")
    CONFLICT = ("decision", "Rebase worktree-task-1 onto main for PR #7")

    def catch_up(self, **given):
        ops = Script(task(THIRD), **given)
        rules.host_catch_up(ops.task, context(), ops, BRANCH, HEAD, BEHIND)
        self.assertEqual(ops.log[:2], self.MARK)
        return ops.log[2:]

    def test_a_host_that_cannot_or_may_not_rebase_falls_back_to_the_local_rebase(self):
        for kind in ("unsupported", "denied"):
            self.assertEqual(self.catch_up(host_rebase=(kind, "no"), rebase_blocker="session live"), [
                self.OFF, ("say", "catch-up-local", f"the host cannot rebase PR #7 ({kind}: no); rebasing it here", ATTEMPT),
                ("rebase_blocker", BRANCH), NO_REBASE])

    def test_each_answer_that_starts_no_rebase_says_its_next_step(self):
        for given, log in (
                ({"host_rebase": ("conflict", "files"), "decision": "D"},
                 [self.OFF, self.CONFLICT, ("say", "conflict", "the host could not rebase PR #7 onto main: files", ROUND, ATTEMPT)]),
                ({"host_rebase": ("current", "")},
                 [self.OFF, ("say", "pr-pending", "PR #7: the host says it is up to date with main", "run.py record later", ATTEMPT)]),
                ({"host_rebase": ("failed", "HTTP 500")},
                 [("say", "pr-behind", "PR #7 is behind main; the host did not rebase it: HTTP 500",
                   "run.py close 1 again later; or rebase worktree-task-1 by hand, then run.py close 1", ATTEMPT)])):
            self.assertEqual(self.catch_up(**given), log)

    def test_the_request_is_read_until_the_head_moves(self):
        log = self.catch_up(host_rebase=("ok", ""), fetch_new_head="no route",
                            rebase_status=answers((True, "", NEW), (False, "", THIRD), (False, "", ""), (False, "", NEW)))
        read, wait = ("rebase_status", 7), ("wait", 3)
        self.assertEqual(log, [read, wait, read, wait, read, wait, read, ("fetch_new_head", NEW), (
            "say", "pr-rebased", "PR #7 head is ddddddd: the host rebased eeeeeee; not checked: no route",
            "fix the cause, then run.py close 1", ATTEMPT)])

    def test_a_head_that_moved_counts_before_an_error(self):
        log = self.catch_up(host_rebase=("ok", ""), rebase_status=(False, "merge conflict", NEW), fetch_new_head="no route")
        self.assertEqual([call[:2] for call in log], [("rebase_status", 7), ("fetch_new_head", NEW), ("say", "pr-rebased")])

    def test_an_error_of_the_rebase_on_the_host_is_a_conflict(self):
        log = self.catch_up(host_rebase=("ok", ""), rebase_status=(False, "merge conflict", THIRD), decision="D")
        self.assertEqual(log, [("rebase_status", 7), self.OFF, self.CONFLICT,
                               ("say", "conflict", "the host could not rebase PR #7 onto main: merge conflict", ROUND, ATTEMPT)])

    def test_a_rebase_that_does_not_end_is_left_pending(self):
        log = self.catch_up(host_rebase=("ok", ""), rebase_status=(True, "", ""))
        self.assertEqual(log, [("rebase_status", 7)] + [("wait", 3), ("rebase_status", 7)] * 19 + [
            ("say", "pr-pending", "PR #7: the host has not finished the rebase after 57 seconds",
             "run.py record later; then run.py close 1", ATTEMPT)])


class RebaseCheckedTest(Case):
    ASKED = [("same_fork", NEW, HEAD), ("check_commit", NEW)]

    def checked(self, ctx=None, **given):
        ops = Script(task(), **given)
        return rules.rebase_checked(ops.task, ctx or context(), ops, BRANCH, NEW, HEAD), ops.log

    def test_a_head_needs_no_check_without_a_command_on_the_same_fork_or_when_it_passes(self):
        self.assertEqual(self.checked(context(after_rebase="")), (True, []))
        self.assertEqual(self.checked(same_fork=True), (True, [("same_fork", NEW, HEAD)]))
        self.assertEqual(self.checked(same_fork=False, check_commit=("pass", "")), (True, self.ASKED))

    def test_a_rebase_that_does_not_pass_the_check_is_not_pushed(self):
        self.assertEqual(self.checked(same_fork=False, check_commit=("could not check", "slow")), (False, [*self.ASKED, (
            "say", "pr-rebased", "ddddddd is a rebase of aaaaaaa; not pushed, not checked: slow",
            "fix the cause, then run.py close 1", ATTEMPT)]))
        self.assertEqual(self.checked(same_fork=False, check_commit=("fail", "exit 1"), decision=lambda text: f"<{text}>"), (False, [
            *self.ASKED, ("decision", "Fix worktree-task-1 so that after_rebase passes"),
            ("say", "conflict", "after_rebase failed on ddddddd, a rebase of aaaaaaa: exit 1; nothing is pushed, pushed stays aaaaaaa",
             "run.py round 1 rebase (a new attempt on the same request), or <Fix worktree-task-1 so that after_rebase passes>",
             ATTEMPT)]))


class CheckRequestBranchTest(Case):
    ASKED = [("request_branch",), ("target",), ("valid_branch_name", "task-1")]

    def check(self, name="task-1", target="main", valid=True):
        ops = Script(task(), request_branch=name, target=target, valid_branch_name=valid)
        rules.check_request_branch(ops.task, "ci/", ops)
        return ops.log

    def test_a_name_that_git_takes_and_that_is_free_passes(self):
        self.assertEqual(self.check(), self.ASKED)

    def test_the_branch_that_the_request_was_opened_from_is_not_checked_again(self):
        ops = Script(task(pr_branch="main"))
        rules.check_request_branch(ops.task, "ci/", ops)
        self.assertEqual(ops.log, [])

    def test_each_bad_name_is_refused_with_its_reason(self):
        for given, why in ((dict(valid=False), "task-1 of #1 is not a valid branch name"),
                           (dict(name="main"), "main of #1 is the target branch"),
                           (dict(name="main/x"), "main/x of #1 shares a path with the target branch main"),
                           (dict(name="rel", target="rel/1"), "rel of #1 shares a path with the target branch rel/1"),
                           (dict(name="ci/1"), "ci/1 of #1 starts with [verify] ci_ref_prefix")):
            said = self.refused(lambda: self.check(**given))
            self.assertEqual(said, (f"the request branch {why}; change [merge] branch", 2))


class TargetAlreadyHoldsTest(Case):
    def test_a_change_that_the_target_does_not_hold_may_be_published(self):
        ops = Script(task(pushed=None), target_holds=(False, ""))
        rules.target_already_holds(ops.task, ops, NEW)
        self.assertEqual(ops.log, [("target_holds", NEW)])

    def test_a_change_that_the_target_holds_is_refused_with_the_command_that_records_it(self):
        for phase, then in (("awaiting_merge", "run.py merged 1 --by operator records it"),
                            ("running", "run.py close 1 --verdict <verdict> --ran <what you ran>, then run.py merged 1 --by operator records it")):
            ops = Script(task(pushed=None, phase=phase), target_holds=(True, "squashed"), target="main")
            said = self.refused(lambda: rules.target_already_holds(ops.task, ops, NEW))
            self.assertEqual(said, (f"main already holds the change of ddddddd (squashed): merged by hand, landed another way, or "
                                    f"the diff is empty; {then}", 2))
            self.assertEqual(ops.log, [("target_holds", NEW), ("target",)])


FIRST_PUSH = ("push", BRANCH, "task-1", "", NEW)
NEW_PUSH = ("push", BRANCH, "task-1", HEAD, NEW)
RECORD = written({"pushed": NEW, "pr_branch": "task-1"})
PINNED = [written({"pushed": NEW}, ()), ("say", "pushed", "ddddddd to origin/task-1", "run.py record", ATTEMPT)]
REMOTE = ("remote_head", "task-1")


class PushHeadTest(Case):
    """`head` is NEW; the request branch is task-1."""

    def push(self, pushed=HEAD, ctx=None, **given):
        ops = Script(task(pushed=pushed), **given)
        return rules.push_head(ops.task, ctx or context(after_rebase=""), ops, BRANCH, "task-1", NEW, pushed), ops.log

    def refusal(self, pushed=HEAD, **given):
        ops = Script(task(pushed=pushed), **given)
        said = self.refused(lambda: rules.push_head(ops.task, context(after_rebase=""), ops, BRANCH, "task-1", NEW, pushed))
        return said, ops.log

    def test_a_first_push_records_the_head_and_the_branch(self):
        self.assertEqual(self.push(None, push=(True, "")), (False, [FIRST_PUSH, RECORD]))

    def test_a_first_push_that_fails(self):
        tried = [FIRST_PUSH, REMOTE]
        self.assertEqual(self.refusal(None, push=(False, "hook"), remote_head=remote("")), ((
            "push of worktree-task-1 to origin/task-1 failed: hook; a pre-push hook, credentials or a protected branch can stop a "
            "push; fix the cause, then run.py close 1", 1), tried))
        self.assertEqual(self.refusal(None, push=(False, "hook"), remote_head=remote(OTHER)), ((
            "remote branch origin/task-1 is at bbbbbbb, not ours; delete or rename it on the host, then run.py close 1; or fetch "
            "it and run.py adopt 1 --branch <b> --head <sha>", 2), tried))
        self.assertEqual(self.push(None, push=(False, "hook"), remote_head=remote(NEW)), (False, [
            *tried, ("say", "pushed", "ddddddd is already on origin/task-1", "run.py record", ATTEMPT), RECORD]))

    def test_a_head_that_is_pushed_already_stays(self):
        self.assertEqual(self.push(NEW), (False, []))

    def test_a_new_head_is_pushed_under_the_lease(self):
        self.assertEqual(self.push(push=(True, "")), (True, [NEW_PUSH, *PINNED]))

    def test_a_head_that_fails_after_rebase_is_not_pushed(self):
        result, log = self.push(ctx=context(), same_fork=False, check_commit=("fail", "x"), decision="D")
        self.assertEqual((result, log[:-1]), (None, [("same_fork", NEW, HEAD), ("check_commit", NEW),
                                                     ("decision", "Fix worktree-task-1 so that after_rebase passes")]))
        self.assertEqual(log[-1][:2], ("say", "conflict"))

    def test_a_refused_push_of_a_new_head(self):
        tried = [NEW_PUSH, REMOTE]
        self.assertEqual(self.refusal(push=(False, "stale info"), remote_head=remote("", read=False, error="no route")),
                         (("ls-remote of origin failed: no route; the push was refused: stale info", 1), tried))
        self.assertEqual(self.refusal(push=(False, "stale info"), remote_head=remote("")), ((
            "remote branch origin/task-1 is gone (the host may delete it after a merge or a close); unset the pr, pr_branch and "
            "pushed meta of #1 to publish again", 2), tried))

    def test_a_push_over_a_foreign_branch_says_what_came_of_it(self):
        over = [NEW_PUSH, REMOTE, *ASKED]
        given = dict(push=(False, "no"), request_branch="task-1")
        self.assertEqual(self.push(**given, remote_head=remote(NEW)), (False, [*over, *recorded(NEW)]))
        result, log = self.push(**given, remote_head=remote(OTHER), **NOT_A_REBASE)
        self.assertEqual((result, log[:-1]), (None, [*over, ("fetch_new_head", OTHER), *ASKED]))
        result, log = self.push(push=answers((False, "no"), (True, "")), request_branch="task-1", remote_head=remote(OTHER),
                                fetch_new_head="", same_change=changes(True, False))
        self.assertEqual((result, log[:-2]), (True, [*over, *FOREIGN, OURS, ("push", BRANCH, "task-1", OTHER, NEW)]))


URL = "https://host/7"
TITLE = "Make it (task #1)"
PUBLISHED = [written({"pr": 7, "pr_branch": "task-1"}),
             ("say", "published", f"PR #7 {URL}; head ddddddd on origin/task-1, base main", ATTEMPT), ("gate", 7, URL)]
CREATE = ("open_request", "task-1", "main", TITLE, NEW)


class EnsureRequestTest(Case):
    def ensure(self, **given):
        ops = Script(task(), **given)
        return rules.ensure_request(ops.task, context(), ops, "task-1", "main", NEW), ops.log

    def test_a_request_is_opened_published_and_gated(self):
        self.assertEqual(self.ensure(find_request=None, open_request=pr(head=NEW)),
                         (7, [("find_request", "task-1"), CREATE, *PUBLISHED]))

    def test_an_open_request_of_the_branch_is_used_and_a_closed_one_is_not(self):
        self.assertEqual(self.ensure(find_request=pr(number=3)), (3, [
            ("find_request", "task-1"), written({"pr": 3, "pr_branch": "task-1"}),
            ("say", "published", "PR #3 https://host/3; head ddddddd on origin/task-1, base main", ATTEMPT),
            ("gate", 3, "https://host/3")]))
        self.assertEqual(self.ensure(find_request=pr(state="CLOSED", number=3), open_request=pr()),
                         (7, [("find_request", "task-1"), CREATE, *PUBLISHED]))


class ReadAndCatchUpTest(Case):
    """NEW is the pushed head and the local one; the request is PR #7."""

    def read(self, p, t=None, ctx=None, **given):
        """The calls after the request is read."""
        ops = Script(t or task(pushed=NEW, pr=7), read_request=p, **{"landed_in_batch": None, **given})
        rules.read_and_catch_up(ops.task, ctx or context(), ops, BRANCH, NEW, "7")
        self.assertEqual(ops.log[:2], [("read_request", 7), ("landed_in_batch", p)])
        return ops.log[2:]

    def test_a_clean_request_is_gated_and_then_judged(self):
        p = pr(head=NEW)
        self.assertEqual(self.read(p, orders=orders(stop=True)), [
            ("gate", "7", URL), ("landed_in_batch", p), ORDERS, ORDERS,
            ("say", "ready-to-merge", "PR #7 is clean; not merged during a pause")])

    def test_a_member_of_a_merged_batch_gets_no_gate(self):
        p, batch = pr(head=NEW), pr(state="MERGED", number=9)
        log = self.read(p, landed_in_batch=batch)
        self.assertEqual(log[:2], [("landed_in_batch", p), ("mark_merged", "operator", {"pushed": NEW})])
        self.assertEqual([call[0] for call in log[2:]], ["say", "cleanup"])

    def test_a_merged_request_gets_no_gate(self):
        p = pr(state="MERGED", head=NEW)
        log = self.read(p, landed=None)
        self.assertEqual(log[:2], [("landed_in_batch", p), ("landed", p)])
        self.assertEqual([call[0] for call in log[2:]], ["mark_merged", "say", "cleanup"])

    def test_a_head_that_the_host_rebased_since_the_last_close_is_taken(self):
        log = self.read(pr(head=OTHER), task(pushed=NEW, pr=7, host_rebase=NEW), fetch_new_head="no route")
        self.assertEqual(log[:2], [("gate", "7", URL), ("fetch_new_head", OTHER)])
        self.assertEqual(log[2][:2], ("say", "pr-rebased"))

    def test_a_behind_request_is_caught_up_as_configured(self):
        behind = pr(merge_state="BEHIND", head=NEW)
        self.assertEqual(self.read(behind, host_rebase=("current", ""))[:4], [
            ("gate", "7", URL), written({"host_rebase": NEW}), ("host_rebase", 7), dropped("host_rebase")])
        log = self.read(behind, ctx=context(catch_up="local"), rebase_blocker="session live")
        self.assertEqual(log[:2], [("gate", "7", URL), ("rebase_blocker", BRANCH)])

    def test_a_behind_state_at_another_head_or_on_a_closed_request_is_only_judged(self):
        self.assertEqual(self.read(pr(merge_state="BEHIND", head=OTHER), fetch_new_head="gone")[-1][1], "pr-changed")
        self.assertEqual(self.read(pr(state="CLOSED", merge_state="BEHIND", head=NEW), decision="D")[-1][1], "pr-closed")


CHECKED_NAME = CheckRequestBranchTest.ASKED
OPENING = [*CHECKED_NAME, ("full_sha", "HEAD"), ("stale_base", NEW), ("request_branch",)]


class PublishTest(Case):
    """The order of the parts. `head` is NEW; the request branch is task-1; the target is main."""

    def publish(self, t, catch_up=False, **given):
        ops = Script(t, **{"full_sha": NEW, "stale_base": None, "request_branch": "task-1", "target": "main", "valid_branch_name": True, **given})
        result = rules.publish(t, context(after_rebase=""), ops, BRANCH, "HEAD", catch_up)
        return result, ops.log

    def test_the_first_publish_looks_at_the_target_pushes_opens_the_request_and_gates_it(self):
        self.assertEqual(self.publish(task(pushed=None), target_holds=(False, ""), push=(True, ""), target="main", find_request=None,
                                      open_request=pr(head=NEW)),
                         (True, [*OPENING, ("target_holds", NEW), FIRST_PUSH, RECORD, ("target",), ("find_request", "task-1"), CREATE,
                                 *PUBLISHED, ("gate", 7)]))

    def test_a_request_of_a_task_that_was_not_pushed_is_not_looked_for_in_the_target(self):
        self.assertEqual(self.publish(task(pushed=None, pr=7), push=(True, ""), target="main"),
                         (True, [*OPENING, FIRST_PUSH, RECORD, ("target",), ("gate", 7)]))

    def test_a_close_reads_the_request_only_when_it_pushed_no_new_head(self):
        self.assertEqual(self.publish(task(pr=7), True, push=(True, ""), target="main"),
                         (True, [*OPENING, NEW_PUSH, *PINNED, ("target",), ("gate", 7)]))
        merged = pr(state="MERGED", head=NEW)
        _, log = self.publish(task(NEW, pr=7), True, target="main", read_request=merged, landed_in_batch=None, landed=None)
        self.assertEqual(log[:len(OPENING) + 3], [*OPENING, ("target",), ("read_request", 7), ("landed_in_batch", merged)])

    def test_a_refused_push_publishes_nothing(self):
        result, log = self.publish(task(), True, push=(False, "no"), remote_head=remote(OTHER), **NOT_A_REBASE)
        self.assertEqual((result, log[-1][:2]), (False, ("say", "push-refused")))

    def test_a_request_opened_after_a_head_of_someone_else_was_taken_names_the_local_head(self):
        _, log = self.publish(task(), push=(False, "no"), remote_head=remote(OTHER), fetch_new_head="", same_change=(True, ""),
                              check_commit=("pass", ""), commit_of=None, find_request=None,
                              open_request=pr())
        self.assertEqual(log[-6:-4], [("find_request", "task-1"), CREATE])

    def test_a_kept_worker_is_stopped_and_verify_is_the_command_to_rerun_only_with_stop(self):
        for stop, then in ((False, "run.py close 1"), (True, "run.py verify 1")):
            ops = Script(task(), request_branch="task-1", target="main", valid_branch_name=True, full_sha=HEAD, **STACKED,
                         rebase_blocker="session live")
            said, _ = self.refused(lambda: rules.publish(ops.task, context(), ops, BRANCH, "HEAD", stop=stop))
            self.assertTrue(said.endswith(f", then {then}"), said)
            self.assertEqual([call[0] for call in ops.log].count("stop_workers"), int(stop))
            self.assertEqual(ops.log[:5], [*CHECKED_NAME, ("full_sha", "HEAD"), ("stale_base", HEAD)])


class AttemptTest(Case):
    """Every line of these rules names the attempt of the task, and attempt 1 when the task records none."""

    def lines(self, attempt, rule, args, **given):
        ops = Script(task(attempt=attempt, pr=7), **given)
        with contextlib.suppress(lifecycle.Refused):
            rule(ops.task, *args(ops))
        return [call[-1]["attempt"] for call in ops.log if call[0] == "say"]

    def test_the_attempt_of_each_line(self):
        cases = {
            "restack": (rules.restack, lambda ops: (ops, BRANCH, HEAD), dict(**STACKED, **IDLE, **CHECKED, commit_of=None)),
            "take_host_head": (rules.take_host_head, lambda ops: (context(), ops, BRANCH, NEW, pr()), dict(fetch_new_head="no route")),
            "accept_foreign": (rules.accept_foreign, lambda ops: (context(), ops, BRANCH, NEW),
                               dict(target="main", check_commit=("could not check", "slow"))),
            "already_pushed": (rules.already_pushed, lambda ops: (context(), ops, NEW), dict(request_branch="task-1")),
            "push_over_foreign": (rules.push_over_foreign, lambda ops: (context(), ops, BRANCH, NEW, HEAD, "no"),
                                  dict(request_branch="task-1", remote_head=remote(OTHER), fetch_new_head="",
                                       same_change=changes(True, False), push=(True, ""))),
            "rebase_branch": (rules.rebase_branch, lambda ops: (context(), ops, BRANCH, HEAD, BEHIND), dict(rebase_blocker="session live")),
            "host_catch_up": (rules.host_catch_up, lambda ops: (context(), ops, BRANCH, HEAD, BEHIND), dict(host_rebase=("current", ""))),
            "rebase_checked": (rules.rebase_checked, lambda ops: (context(), ops, BRANCH, NEW, HEAD),
                               dict(same_fork=False, check_commit=("could not check", "slow"))),
            "publish": (rules.publish, lambda ops: (context(after_rebase=""), ops, BRANCH, "HEAD"),
                        dict(full_sha=NEW, stale_base=None, request_branch="task-1", push=(True, ""), target="main", valid_branch_name=True)),
        }
        for name, (rule, args, given) in cases.items():
            for attempt, said in ((3, 3), (None, 1)):
                with self.subTest(name, attempt=attempt):
                    self.assertEqual(self.lines(attempt, rule, args, **given), [said])

    def test_the_attempt_of_a_first_publish(self):
        for attempt, said in ((3, 3), (None, 1)):
            ops = Script(task(pushed=None, attempt=attempt), full_sha=NEW, stale_base=None, request_branch="task-1",
                         target_holds=(False, ""), push=(False, "no"), remote_head=remote(NEW), target="main", valid_branch_name=True, find_request=None,
                         open_request=pr())
            rules.publish(ops.task, context(after_rebase=""), ops, BRANCH, "HEAD")
            self.assertEqual([call[-1]["attempt"] for call in ops.log if call[0] == "say"], [said, said])


class MergeRequestTest(Case):
    MERGE = ("host_merge", 7, "squash", HEAD)
    BOTH = [MERGE, ("read_request", 7)]

    def merge(self, **given):
        ops = Script(task(), **given)
        return rules.merge_request(7, "squash", HEAD, ops), ops.log

    def test_a_merge_that_the_host_accepts(self):
        self.assertEqual(self.merge(host_merge=(True, "")), ((True, "", True), [self.MERGE]))

    def test_a_failed_call_that_merged_after_all_is_our_merge(self):
        for failure in ((False, "HTTP 502"), codehost.HostError("timed out")):
            self.assertEqual(self.merge(host_merge=failure, read_request=pr(state="MERGED")), ((True, "", True), self.BOTH))

    def test_a_request_merged_at_another_head_is_not_our_merge(self):
        self.assertEqual(self.merge(host_merge=(False, "HTTP 502"), read_request=pr(state="MERGED", head=OTHER)),
                         ((False, "HTTP 502", False), self.BOTH))

    def test_a_refusal_or_a_closed_request_will_not_land(self):
        for why in ("not mergeable", "not allowed"):
            self.assertEqual(self.merge(host_merge=(False, why), read_request=pr()), ((False, why, False), self.BOTH))
        self.assertEqual(self.merge(host_merge=(False, "HTTP 502"), read_request=pr(state="CLOSED"))[0], (False, "HTTP 502", False))

    def test_an_unclear_failure_on_an_open_request_may_still_land(self):
        self.assertEqual(self.merge(host_merge=(False, "HTTP 502"), read_request=pr())[0], (False, "HTTP 502", None))
        self.assertEqual(self.merge(host_merge=codehost.HostError("reset"), read_request=pr())[0], (False, "reset", None))
        self.assertEqual(self.merge(host_merge=(False, ""), read_request=pr())[0], (False, "", None))

    def test_a_request_that_cannot_be_read_again_may_still_land(self):
        self.assertEqual(self.merge(host_merge=(False, "HTTP 502"), read_request=codehost.HostError("down")),
                         ((False, "HTTP 502", None), self.BOTH))


RULE_MODULES = ("request_rules.py", "lifecycle.py")
OUTSIDE = {"run", "board", "subprocess", "os", "socket", "shutil", "mailbox", "config", "sqlite3", "urllib", "tempfile"}
RUN_PY_LINES = 14580  # goes down as rules leave run.py, never up

# The shell methods that still reach an unchanged helper of run.py that prints, and those whose helper decides what to
# write or ask without printing. Both only get shorter. `say` is the one method that prints for the rules.
SHELL_PRINTS = {"cleanup", "hold", "mark_merged", "stale_base", "stop_workers"}
SHELL_DECIDES = {"gate", "landed", "landed_in_batch"}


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
        with open(os.path.join(SCRIPTS, "run.py")) as fh:
            tree = ast.parse(fh.read())
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        shell = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "RequestShell")
        return functions, [node for node in shell.body if isinstance(node, ast.FunctionDef)]

    def test_the_shell_has_the_methods_of_the_protocol_with_their_signatures(self):
        import run
        shell = {name: value for name, value in vars(run.RequestShell).items() if callable(value) and not name.startswith("_")}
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

    def test_no_rule_module_is_long(self):
        for name in RULE_MODULES:
            with open(os.path.join(SCRIPTS, name)) as fh:
                self.assertLessEqual(sum(1 for _ in fh), 900, name)

    def test_only_listed_shell_methods_print_or_decide(self):
        functions, methods_of_shell = self.shell()

        def calls(node):
            return [call for call in ast.walk(node) if isinstance(call, ast.Call)]

        def emits(node):
            return any(isinstance(call.func, ast.Attribute) and call.func.attr == "emit" for call in calls(node))

        def named(node):
            return {call.func.id for call in calls(node) if isinstance(call.func, ast.Name)}
        printing = {name for name, node in functions.items() if emits(node)}
        while more := {name for name, node in functions.items() if name not in printing and named(node) & printing}:
            printing |= more
        for method in methods_of_shell:
            if method.name not in SHELL_PRINTS | SHELL_DECIDES | {"say"}:
                refuses = any(isinstance(node, ast.Raise) and "Refused" in ast.dump(node) for node in ast.walk(method))
                self.assertFalse(emits(method) or refuses, f"RequestShell.{method.name} prints or refuses; a rule does that")
        self.assertEqual({method.name for method in methods_of_shell if named(method) & printing}, SHELL_PRINTS)
        self.assertLessEqual(SHELL_DECIDES, {method.name for method in methods_of_shell})

    def test_run_py_does_not_grow(self):
        with open(os.path.join(SCRIPTS, "run.py")) as fh:
            self.assertLessEqual(sum(1 for _ in fh), RUN_PY_LINES)


if __name__ == "__main__":
    unittest.main()
