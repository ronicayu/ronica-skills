"""The rules that remove a task's sessions, worktrees, branches and scratch (scripts/cleanup_rules.py), with scripted answers
in place of git, claude, Docker, processes and files: no test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import inspect
import json
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rule_boundaries  # noqa: E402
import rule_script  # noqa: E402
sys.path.insert(0, rule_boundaries.SCRIPTS)

import cleanup_rules as rules  # noqa: E402
from cleanup_rules import Answer, Container, ScratchFile  # noqa: E402

HEAD, OTHER, VERDICT, PUSHED = "a" * 40, "b" * 40, "c" * 40, "d" * 40
LOCAL = rules.CleanupContext(False, "origin", True)
PR = rules.CleanupContext(True, "origin", True)
KEEP_ALL = rules.CleanupContext(False, "origin", False)
OK, FAILED = Answer(0, "", ""), Answer(1, "", "boom\nmore")
WORK, CHECK = "/w/task-1", "/w/verify-1-1"
NEXT = "run.py merged 1, once that is settled"
UNREGISTERED = "not a registered git worktree; inspect it and remove it yourself if you do not need it"


def Script(task, protocol=rules.CleanupOps, **answers):
    return rule_script.Script(task, protocol, **answers)


Case = rule_script.Case


def answers(*values):
    """An answer that gives `values` one after the other."""
    left = iter(values)
    return lambda *args, **kw: next(left)


def task(**meta):
    return {"id": 1, "type": "task", "status": "done", "title": "Make it", "meta": meta}


def session(sid="s1", folder="task-1", cwd="", live=False, ghost=False):
    return types.SimpleNamespace(sid=sid, wtname=folder, cwd=cwd, live=live, ghost=ghost)


def inside(place, path):
    return place == path or place.startswith(path + "/")


def row(head=HEAD, kind="task", status="PASS", author="worker"):
    return {"kind": kind, "status": status, "author": author, "body": f"Head: {head}\n" if head else None}


def unpushed(commit="abc1234"):
    return Answer(1, "", f"unpushed commits; pass --discard-unpushed {commit}@wt-1")


class MergedTest(Case):
    def reason(self, context, meta, **given):
        t = task(**meta)
        ops = Script(t, **given)
        return rules.not_merged_reason(t, context, ops, HEAD), ops.log

    def test_a_commit_in_the_target_is_merged_and_nothing_else_is_asked(self):
        for context in (LOCAL, PR):
            self.assertEqual(self.reason(context, {"verdict_ref": VERDICT, "pushed": PUSHED}, is_merged=True),
                             (None, [("is_merged", HEAD)]))

    def test_a_task_without_meta(self):
        t = {"id": 1}
        self.assertEqual(rules.not_merged_reason(t, PR, Script(t, is_merged=False), HEAD), "commit aaaaaaa is not merged")

    def test_a_head_that_the_host_rebased_is_merged(self):
        self.assertEqual(self.reason(PR, {"caught_up_from": HEAD, "pushed": PUSHED}, is_merged=False), (None, [("is_merged", HEAD)]))

    def test_a_pushed_head_that_is_not_in_this_clone_says_what_to_fetch(self):
        self.assertEqual(self.reason(PR, {"pushed": PUSHED}, is_merged=False, commit_of=None, request_branch="task-1"),
                         ("pushed head ddddddd is not in this clone; fetch origin/task-1",
                          [("is_merged", HEAD), ("commit_of", PUSHED), ("request_branch",)]))

    def test_a_pr_commit_that_is_nowhere_is_not_merged(self):
        self.assertEqual(self.reason(PR, {"pushed": PUSHED, "caught_up_from": OTHER}, is_merged=False, commit_of=PUSHED)[0],
                         "commit aaaaaaa is not merged")
        self.assertEqual(self.reason(PR, {"verdict_ref": HEAD}, is_merged=False)[0], "commit aaaaaaa is not merged")

    def test_in_local_mode_the_verified_commit_counts_as_merged(self):
        self.assertEqual(self.reason(LOCAL, {"verdict_ref": HEAD}, is_merged=False, commit_of=HEAD, merged_target=None),
                         (None, [("is_merged", HEAD), ("commit_of", HEAD), ("merged_target",)]))

    def test_in_local_mode_a_commit_with_the_verified_change_counts_as_merged(self):
        asked = [("is_merged", HEAD), ("commit_of", VERDICT), ("merged_target",), ("same_change", VERDICT, HEAD, "refs/heads/main")]
        for same, reason in ((True, None), (False, "commit aaaaaaa is not merged")):
            self.assertEqual(self.reason(LOCAL, {"verdict_ref": VERDICT}, is_merged=False, commit_of=VERDICT,
                                         merged_target="refs/heads/main", same_change=same), (reason, asked))

    def test_in_local_mode_nothing_to_compare_with_is_not_merged(self):
        no = "commit aaaaaaa is not merged"
        self.assertEqual(self.reason(LOCAL, {"verdict_ref": VERDICT}, is_merged=False, commit_of=VERDICT, merged_target=None)[0], no)
        self.assertEqual(self.reason(LOCAL, {"verdict_ref": VERDICT}, is_merged=False, commit_of=None, merged_target="main")[0], no)
        self.assertEqual(self.reason(LOCAL, {"verdict_ref": "https://x"}, is_merged=False, merged_target="main"),
                         (no, [("is_merged", HEAD), ("merged_target",)]))


class LossTest(Case):
    def test_recorded_heads_are_those_of_worker_and_stopped_rows(self):
        rows = [row("a" * 7), row("b" * 7, status="STOPPED", author="manager"), row("c" * 7, status="DIED"), row("d" * 7, kind="verify"),
                row("d" * 7, kind="verify", status="STOPPED"), row(None), row("e" * 7)]
        ops = Script(task(), commit_of=lambda ref: None if ref == "e" * 7 else ref[0] * 40)
        self.assertEqual(rules.recorded_heads(rows, ops), {HEAD, OTHER})
        self.assertEqual(ops.log, [("commit_of", "a" * 7), ("commit_of", "b" * 7), ("commit_of", "e" * 7)])

    def test_a_branch_holds_a_commit_when_cleanup_does_not_delete_it(self):
        for branches, but, holder in ((["main"], None, "main"), ([], None, None), (["worktree-verify-1-1"], None, None),
                                      (["worktree-task-1"], "worktree-task-1", None), (["worktree-task-1"], None, "worktree-task-1"),
                                      (["worktree-verify-1-1", "worktree-task-1", "side"], "worktree-task-1", "side")):
            with self.subTest(branches=branches, but=but):
                ops = Script(task(), branches_with=branches)
                self.assertEqual(rules.held_by_branch(ops, HEAD, but=but), holder)
                self.assertEqual(ops.log, [("branches_with", HEAD)])

    def lossless(self, folder, heads, merged, **given):
        t = task()
        ops = Script(t, **given)
        return rules.lossless(t, PR, ops, folder, HEAD, heads, merged), ops.log

    def test_a_worker_head_in_a_verifier_folder_is_not_lost(self):
        self.assertEqual(self.lossless("verify-1-1", {HEAD}, False), (True, []))
        self.assertEqual(self.lossless("verify-1-1", {OTHER}, False), (False, []))
        self.assertEqual(self.lossless("task-1", {HEAD}, False), (False, []))

    def test_after_the_merge_only_a_merged_commit_is_not_lost(self):
        self.assertEqual(self.lossless("task-1", {HEAD}, True, is_merged=True), (True, [("is_merged", HEAD)]))
        self.assertEqual(self.lossless("task-1", {HEAD}, True, is_merged=False), (False, [("is_merged", HEAD)]))


class DockerTest(Case):
    def test_the_ids_of_docker_ps(self):
        for given, found in (((0, "c1\nc2\n", ""), ["c1", "c2"]), ((0, "", "warning"), []),
                             ((1, "", "\nno daemon\nmore"), "docker ps: no daemon"), ((1, "said here", ""), "docker ps: said here"),
                             ((3, "", ""), "docker ps: exit 3")):
            with self.subTest(given):
                self.assertEqual(rules.container_ids(*given), found)

    def test_the_places_of_docker_inspect(self):
        data = [{"Name": "/pg", "State": {"Status": "exited"}, "Mounts": [{"Source": "/a"}, {"Source": ""}, "x", {"Source": 3}, {}],
                 "Config": {"Labels": {"com.docker.compose.project.working_dir": "/c"}}},
                "not a container",
                {"Id": "0123456789abcdef", "State": None, "Mounts": [{"Source": "/b"}], "Config": None},
                {"Mounts": None, "Config": {"Labels": None}},
                {"Mounts": [{"Source": "/d"}]},
                {"Name": "x", "Config": {"Labels": {"com.docker.compose.project.working_dir": ""}}},
                {"Name": "y", "Config": {"Labels": {"com.docker.compose.project.working_dir": 3}}}]
        self.assertEqual(rules.container_places(json.dumps(data), "no such object: gone"),
                         [Container("pg", "exited", "/a", "mount"), Container("pg", "exited", "/c", "compose"),
                          Container("0123456789ab", "unknown", "/b", "mount"), Container("", "unknown", "/d", "mount")])

    def test_an_output_that_is_no_list_says_why(self):
        self.assertEqual(rules.container_places("", "EOF\nmore"), "docker inspect: EOF")
        self.assertEqual(rules.container_places("{}", ""), "docker inspect: its output is not a JSON list")

    def reason(self, found):
        ops = Script(task(), containers=found, **({"is_inside": inside} if isinstance(found, list) and found else {}),
                     **({"place_in": lambda place, path: os.path.relpath(place, path)}
                        if any(inside(c.where, WORK) for c in found or [] if isinstance(c, Container)) else {}))
        return rules.container_reason(ops, WORK)

    def test_what_keeps_a_folder(self):
        self.assertIsNone(self.reason(None))
        self.assertIsNone(self.reason([]))
        self.assertEqual(self.reason("docker ps: boom"), "docker did not answer (docker ps: boom); start Docker")
        self.assertIsNone(self.reason([Container("a", "running", "/w", "mount"), Container("b", "running", "/w/task-10", "mount")]))
        self.assertEqual(self.reason([Container("a", "running", WORK, "mount"), Container("b", "exited", WORK + "/infra", "compose")]),
                         "used by docker: container a (running) mounts the folder, "
                         "container b (exited) was started by docker compose from infra")
        self.assertEqual(self.reason([Container(n, "exited", f"{WORK}/{n}", "mount") for n in "abcd"]),
                         "used by docker: container a (exited) mounts a, container b (exited) mounts b, container c (exited) mounts c, "
                         "and 1 more")


class InUseTest(Case):
    def use(self, **given):
        ops = Script(task(), **{"sessions": [], "is_inside": inside, "lock_of": None, "processes": [], **given})
        return rules.in_use(ops, "task-1", WORK), ops.log

    def test_a_free_folder(self):
        ops = Script(task(), sessions=[], lock_of=None, processes=None)
        self.assertEqual(rules.in_use(ops, "task-1", WORK), (None, None))
        self.assertEqual(ops.log, [("forget_reads",), ("sessions",), ("lock_of", WORK), ("processes",)])

    def test_a_live_session_by_its_folder_or_its_directory(self):
        for s in (session(live=True), session(folder=None, cwd=WORK + "/src", live=True)):
            ops = Script(task(), sessions=[s], **({} if s.wtname else {"is_inside": inside}))
            self.assertEqual(rules.in_use(ops, "task-1", WORK), ("still running", "s1"))
            self.assertEqual(ops.log[:2], [("forget_reads",), ("sessions",)])

    def test_an_ended_session_a_ghost_and_one_elsewhere_do_not_count(self):
        found, log = self.use(sessions=[session(), session(live=True, ghost=True), session(folder="task-10", cwd="/w/task-10", live=True)])
        self.assertEqual(found, (None, None))
        self.assertEqual([c for c in log if c[0] == "is_inside"], [("is_inside", "/w/task-10", WORK)])

    def test_a_lock(self):
        for lock, why in (("keep me", "locked (keep me)"), ("", "locked (no reason)"),
                          ("claude session task-2 (pid 7 start x)", "locked (claude session task-2 (pid 7 start x))"),
                          ("claude session task-1 (pid 7x)", "locked (claude session task-1 (pid 7x))")):
            with self.subTest(lock):
                ops = Script(task(), sessions=[], lock_of=lock)
                self.assertEqual(rules.in_use(ops, "task-1", WORK), (why, None))

    def test_the_lock_of_claude_code_counts_while_its_process_runs(self):
        lock = "claude session task-1 (pid 77 start x)"
        ops = Script(task(), sessions=[], lock_of=lock, pid_alive=True)
        self.assertEqual(rules.in_use(ops, "task-1", WORK), ("still running (pid 77 holds its lock)", None))
        self.assertEqual(ops.log[-1], ("pid_alive", 77))
        ops = Script(task(), sessions=[], lock_of=lock, pid_alive=False, processes=[])
        self.assertEqual(rules.in_use(ops, "task-1", WORK), (None, None))

    def test_a_process_in_the_folder(self):
        found, _ = self.use(processes=[(5, "zsh", "/w"), (6, "sleep", WORK)])
        self.assertEqual(found, ("process 6 (sleep) uses it", None))


class SessionTest(Case):
    def rm(self, folder="task-1", merged=True, heads=(), **given):
        t = task()
        ops = Script(t, **given)
        return rules.rm_session(t, PR, ops, session(folder=folder), set(heads), merged), ops.log

    def test_a_removed_row(self):
        self.assertEqual(self.rm(remove_session=OK),
                         (None, [("remove_session", "s1"), ("say", "removed", "session s1 worktree task-1", {"session": "s1"})]))

    def test_a_row_that_the_cli_no_longer_has(self):
        for answer in (Answer(1, "No job matching s1", ""), Answer(1, "", "No job matching s1")):
            self.assertEqual(self.rm(remove_session=answer)[1][1],
                             ("say", "removed", "session s1 worktree task-1 (the CLI no longer had the session)", {"session": "s1"}))

    def test_another_refusal_is_what_the_cli_said(self):
        self.assertEqual(self.rm(remove_session=FAILED), ("claude rm said: boom", [("remove_session", "s1")]))
        self.assertEqual(self.rm(remove_session=Answer(1, "on stdout", ""))[0], "claude rm said: on stdout")

    def test_a_merged_commit_is_discarded(self):
        said, log = self.rm(remove_session=answers(unpushed(), OK), commit_of=HEAD, is_merged=True)
        self.assertIsNone(said)
        self.assertEqual(log, [("remove_session", "s1"), ("commit_of", "abc1234"), ("is_merged", HEAD),
                               ("remove_session", "s1", {"discard": "abc1234@wt-1"}),
                               ("say", "removed", "session s1 worktree task-1 (discarded abc1234, which is merged)", {"session": "s1"})])

    def test_a_worker_head_is_discarded_with_a_verifier_before_the_merge(self):
        said, log = self.rm("verify-1-1", merged=False, heads=[HEAD], remove_session=answers(unpushed(), OK), commit_of=HEAD)
        self.assertIsNone(said)
        self.assertEqual(log[-1], ("say", "removed", "session s1 worktree verify-1-1 (discarded abc1234, the Head of a worker result)",
                                   {"session": "s1"}))

    def test_a_commit_that_another_branch_holds_is_discarded(self):
        said, log = self.rm(remove_session=answers(unpushed(), OK), commit_of=HEAD, is_merged=False,
                            branches_with=["worktree-task-1", "side"])
        self.assertIsNone(said)
        self.assertEqual(log[-1], ("say", "removed", "session s1 worktree task-1 (discarded abc1234, which branch side holds)",
                                   {"session": "s1"}))

    def test_a_commit_that_would_be_lost_stays(self):
        lost = "claude rm would lose commit abc1234, which is not merged"
        self.assertEqual(self.rm(remove_session=unpushed("abc1234567"), commit_of=HEAD, is_merged=False, branches_with=["worktree-task-1"]),
                         (lost, [("remove_session", "s1"), ("commit_of", "abc1234567"), ("is_merged", HEAD), ("branches_with", HEAD)]))
        self.assertEqual(self.rm(remove_session=unpushed(), commit_of=None),
                         (lost, [("remove_session", "s1"), ("commit_of", "abc1234")]))

    def test_a_row_without_a_folder(self):
        self.assertEqual(self.rm(None, heads=[HEAD], remove_session=answers(unpushed(), OK), commit_of=HEAD, is_merged=True)[1][-1],
                         ("say", "removed", "session s1 worktree None (discarded abc1234, which is merged)", {"session": "s1"}))

    def test_a_second_refusal_is_what_the_cli_said(self):
        self.assertEqual(self.rm(remove_session=answers(unpushed(), FAILED), commit_of=HEAD, is_merged=True)[0], "claude rm said: boom")
        self.assertEqual(self.rm(remove_session=answers(unpushed(), Answer(1, "out", "")), commit_of=HEAD, is_merged=True)[0],
                         "claude rm said: out")


CLEAN = {"folder_path": lambda folder: f"/w/{folder}", "is_registered": True, "sessions": [], "containers": None,
         "folder_state": (None, []), "folder_head": HEAD}
FIRST = [("is_registered", WORK), ("sessions",), ("containers",), ("folder_state", WORK), ("folder_head", WORK)]
FREE = [("forget_reads",), ("sessions",), ("lock_of", WORK), ("processes",)]


class FolderTest(Case):
    def remove(self, folder="task-1", rows=(), heads=(), merged=True, drop="", **given):
        t = task()
        ops = Script(t, **{**rule_script.without(CLEAN, drop), **given})
        return rules.remove_folder(t, PR, ops, folder, list(rows), set(heads), merged), ops.log

    def test_a_merged_folder_goes_with_its_branch_and_every_check_comes_before_the_act(self):
        found, log = self.remove(is_merged=True, commit_of=HEAD, folder_exists=True, lock_of=None, processes=[], remove_worktree=None,
                                 delete_branch=OK, folder_state=(None, ["a", "b"]))
        self.assertEqual(found, (None, None))
        self.assertEqual(log, [("folder_path", "task-1"), *FIRST, ("is_merged", HEAD), ("commit_of", "refs/heads/worktree-task-1"),
                               ("folder_exists", WORK), *FREE, ("remove_worktree", WORK),
                               ("say", "removed", "worktree task-1 (merged at aaaaaaa) (ignored files removed: 2: a, b)"),
                               ("commit_of", "refs/heads/worktree-task-1"), ("is_merged", HEAD), ("delete_branch", "worktree-task-1"),
                               ("forget_reads",)])

    def test_the_checks_that_keep_a_folder_stop_there(self):
        self.assertEqual(self.remove(drop="sessions containers folder_state folder_head", is_registered=False)[0], (UNREGISTERED, None))
        self.assertEqual(self.remove(drop="containers folder_state folder_head", sessions=[session(live=True)])[0], ("still running", "s1"))
        self.assertEqual(self.remove(drop="folder_state folder_head", containers="x")[0],
                         ("docker did not answer (x); start Docker", None))
        self.assertEqual(self.remove(drop="folder_head", folder_state=("uncommitted changes (?? a)", []))[0],
                         ("uncommitted changes (?? a)", None))
        self.assertEqual(self.remove(folder_head="")[0], ("cannot read its HEAD commit", None))

    def test_a_head_that_nothing_holds_keeps_the_folder(self):
        found, log = self.remove(is_merged=False, branches_with=[])
        self.assertEqual(found, ("commit aaaaaaa is not merged, and no branch holds it", None))
        self.assertEqual(log, [("folder_path", "task-1"), *FIRST, ("is_merged", HEAD), ("branches_with", HEAD), ("is_merged", HEAD)])

    def test_a_head_that_a_branch_holds_lets_the_folder_go_and_the_branch_stays(self):
        found, log = self.remove(is_merged=False, branches_with=["worktree-task-1"], commit_of=HEAD, folder_exists=True, lock_of=None,
                                 processes=[], remove_worktree=None)
        self.assertEqual(found, (None, None))
        self.assertEqual([c for c in log if c[0] in ("say", "delete_branch")],
                         [("say", "removed", "worktree task-1 (at aaaaaaa, which branch worktree-task-1 holds)"),
                          ("say", "kept", "worktree-task-1: branch stays, commit aaaaaaa is not merged")])

    def test_a_branch_tip_that_nothing_else_holds_keeps_the_folder(self):
        found, log = self.remove(is_merged=lambda commit: commit == HEAD, commit_of=OTHER, branches_with=["worktree-task-1"])
        self.assertEqual(found, ("commit bbbbbbb of branch worktree-task-1 is not merged, and no other branch holds it", None))
        self.assertEqual(log[-3:], [("commit_of", "refs/heads/worktree-task-1"), ("is_merged", OTHER), ("branches_with", OTHER)])

    def test_a_branch_tip_that_is_merged_or_held_elsewhere_does_not(self):
        for given in ({"is_merged": True}, {"is_merged": lambda commit: commit == HEAD, "branches_with": ["side"]}):
            found, log = self.remove(commit_of=OTHER, folder_exists=False, **given)
            self.assertEqual(found, (None, None))
            self.assertEqual(log[-2:], [("folder_exists", WORK), ("forget_reads",)])

    def test_a_folder_whose_branch_is_gone(self):
        found, log = self.remove(is_merged=False, branches_with=["side"], commit_of=None, folder_exists=False)
        self.assertEqual(found, (None, None))
        self.assertEqual(log[-3:], [("commit_of", "refs/heads/worktree-task-1"), ("folder_exists", WORK), ("forget_reads",)])

    def test_the_line_says_why_nothing_is_lost_after_the_merge(self):
        for folder, heads, at in (("task-1", [HEAD], "merged at aaaaaaa"), ("verify-1-1", [OTHER], "merged at aaaaaaa"),
                                  ("verify-1-1", [HEAD], "at aaaaaaa, the Head of a worker result")):
            with self.subTest(folder, heads=heads):
                _, log = self.remove(folder, heads=heads, commit_of=None, folder_exists=True, lock_of=None, processes=[], remove_worktree=None,
                                     **({} if at.startswith("at") else {"is_merged": True}))
                self.assertIn(("say", "removed", f"worktree {folder} ({at})"), log)

    def test_the_rows_of_the_folder_go_first_and_a_refusal_is_tried_again_after_it(self):
        rows = [session("s3"), session("other", "task-10", "/w/task-10"), session("s2", None, WORK + "/src"), session(""), session("s1")]
        found, log = self.remove(rows=rows, is_merged=True, commit_of=None, folder_exists=True, lock_of=None, processes=[],
                                 is_inside=inside, remove_worktree=None,
                                 remove_session=lambda sid, discard=None: FAILED if sid == "s2" else OK)
        self.assertEqual(found, (None, None))
        self.assertEqual([c for c in log if c[0] in ("say", "remove_session", "folder_exists", "remove_worktree", "forget_reads")],
                         [("remove_session", "s3"), ("say", "removed", "session s3 worktree task-1", {"session": "s3"}),
                          ("remove_session", "s2"),
                          ("remove_session", "s1"), ("say", "removed", "session s1 worktree task-1", {"session": "s1"}),
                          ("folder_exists", WORK), ("forget_reads",), ("remove_worktree", WORK),
                          ("say", "removed", "worktree task-1 (merged at aaaaaaa)"), ("forget_reads",),
                          ("remove_session", "s2"), ("say", "kept", "task-1: claude rm said: boom", {"session": "s2"})])

    def test_what_uses_the_folder_after_the_rows_went_keeps_it(self):
        found, log = self.remove(is_merged=True, commit_of=None, folder_exists=True, lock_of="keep me")
        self.assertEqual(found, ("locked (keep me)", None))
        found, log = self.remove(is_merged=True, commit_of=None, folder_exists=True, sessions=answers([], [session("new", live=True)]))
        self.assertEqual(found, ("still running", "new"))

    def test_a_removal_that_git_refuses_keeps_the_folder_and_its_branch(self):
        found, log = self.remove(is_merged=True, commit_of=HEAD, folder_exists=True, lock_of=None, processes=[],
                                 remove_worktree="git worktree remove said: no")
        self.assertEqual(found, ("git worktree remove said: no", None))
        self.assertEqual(log[-1], ("remove_worktree", WORK))

    def test_before_the_merge_the_use_is_checked_before_the_first_act(self):
        first = [("folder_path", "verify-1-1"), *[(c[0], CHECK) if len(c) > 1 else c for c in FIRST]]
        free = [("forget_reads",), ("sessions",), ("lock_of", CHECK), ("processes",)]
        found, log = self.remove("verify-1-1", heads=[HEAD], merged=False, commit_of=HEAD, folder_exists=True, lock_of=None,
                                 processes=[], remove_worktree=None, delete_branch=OK)
        self.assertEqual(found, (None, None))
        self.assertEqual(log, [*first, ("commit_of", "refs/heads/worktree-verify-1-1"), *free, ("drop_folder_base", CHECK),
                               ("folder_exists", CHECK), *free, ("remove_worktree", CHECK),
                               ("say", "removed", "worktree verify-1-1 (at aaaaaaa, the Head of a worker result)"),
                               ("commit_of", "refs/heads/worktree-verify-1-1"), ("delete_branch", "worktree-verify-1-1"), ("forget_reads",)])
        found, log = self.remove("verify-1-1", heads=[HEAD], merged=False, commit_of=HEAD, lock_of="keep me")
        self.assertEqual(found, ("locked (keep me)", None))
        self.assertEqual(log[-1], ("lock_of", CHECK))

    def test_before_the_merge_a_head_that_no_worker_reported_stays(self):
        found, log = self.remove("verify-1-1", heads=[OTHER], merged=False)
        self.assertEqual(found, ("HEAD aaaaaaa is not the Head: of a worker result of the task", None))
        self.assertEqual(log[-1], ("folder_head", CHECK))

    def test_files_count(self):
        self.assertEqual(rules.files_count(list("abcde")), "5: a, b, c, d, e")
        self.assertEqual(rules.files_count(list("abcdef")), "6: a, b, c, d, e, ...")


class BranchTest(Case):
    def drop(self, **given):
        t = task()
        ops = Script(t, **given)
        self.assertIsNone(rules.drop_branch(t, PR, ops, "task-1", set(), True))
        return ops.log[1:]

    def test_a_branch_that_is_gone(self):
        self.assertEqual(self.drop(commit_of=None), [])

    def test_the_tip_is_read_and_judged_again_before_the_delete(self):
        self.assertEqual(self.drop(commit_of=HEAD, is_merged=False),
                         [("is_merged", HEAD), ("say", "kept", "worktree-task-1: branch stays, commit aaaaaaa is not merged")])
        self.assertEqual(self.drop(commit_of=HEAD, is_merged=True, delete_branch=OK),
                         [("is_merged", HEAD), ("delete_branch", "worktree-task-1")])

    def test_what_git_said_when_it_refuses(self):
        for answer, said in ((FAILED, "boom"), (Answer(1, "out", ""), "out")):
            self.assertEqual(self.drop(commit_of=HEAD, is_merged=True, delete_branch=answer)[-1],
                             ("say", "kept", f"worktree-task-1: branch stays, git said: {said}"))


class VerifierFoldersTest(Case):
    def drop(self, context=PR, keep=(), **given):
        t = task()
        ops = Script(t, **given)
        return rules.drop_verifier_folders(t, context, ops, keep), ops.log

    def test_nothing_to_remove(self):
        for context, keep, folders in ((PR, (), ["task-1"]), (PR, ("verify-1-1",), ["task-1", "verify-1-1"]), (KEEP_ALL, (), ["verify-1-1"])):
            self.assertEqual(self.drop(context, keep, folders=folders), ([], [("folders",)]))

    def test_each_folder_goes_or_stays_with_one_line(self):
        removed, log = self.drop(folders=["task-1", "verify-1-1", "verify-1-2", "verify-1-3"], rows=[row()], commit_of=HEAD,
                                 folder_path=lambda folder: f"/w/{folder}", is_registered=lambda path: path != "/w/verify-1-1",
                                 own_sessions=[], containers=None, folder_state=(None, []), folder_head=HEAD, lock_of=None,
                                 sessions=[session("s9", "verify-1-3", live=True)], is_inside=inside, processes=[], folder_exists=False)
        self.assertEqual(removed, ["verify-1-2"])
        self.assertEqual(log[:5], [("folders",), ("forget_reads",), ("rows",), ("commit_of", HEAD), ("own_sessions",)])
        self.assertEqual([c for c in log if c[0] == "say"], [("say", "kept", f"verify-1-1: {UNREGISTERED}", {"session": None}),
                                                            ("say", "kept", "verify-1-3: still running", {"session": "s9"})])
        self.assertEqual(log.count(("own_sessions",)), 3)

    def test_the_merge_rule_does_not_apply(self):
        _, log = self.drop(folders=["verify-1-1"], rows=[], folder_path=CHECK, is_registered=True, own_sessions=[], sessions=[],
                           containers=None, folder_state=(None, []), folder_head=HEAD)
        self.assertEqual(log[-1], ("say", "kept", "verify-1-1: HEAD aaaaaaa is not the Head: of a worker result of the task",
                                   {"session": None}))


class ScratchTest(Case):
    def test_only_names_that_run_py_gives_are_scratch_or_proof(self):
        names = ["base", "task-1", "verify-1", "verify-1-1", "verify-1-2-3", "verify-1-1x", "verify-11-1"]
        self.assertEqual(rules.scratch_names(names), ["verify-1-1", "verify-1-2-3", "verify-11-1"])
        self.assertEqual(rules.scratch_names(names, 1), ["verify-1-1", "verify-1-2-3"])
        self.assertEqual(rules.proof_names(["task-1", "task-1-2", "task-11-1", "task-1-2-x", "xtask-1-1", "task-1-10"], 1),
                         ["task-1-2", "task-1-10"])

    def test_the_base_checkout_of_a_verifier(self):
        self.assertEqual(rules.base_folder("task-1", "verify-1-2", 1, "/w", "/r/scratch"), "/r/scratch/verify-1-2/base")
        self.assertEqual(rules.base_folder("verify-1-2", "verify-1-2", 1, "/w", "/r/scratch"), "/w/verify-1-2/.agentic-team-scratch/base")

    def test_the_files_to_archive(self):
        big, mib = rules.SCRATCH_KEEP_FILE, 1 << 20
        files = [ScratchFile("sub/a.log", 1, True), ScratchFile("z.TXT", 2, True), ScratchFile("a.bin", 1, True),
                 ScratchFile("link.log", 1, False), ScratchFile("big.log", big, True), ScratchFile("b.json", big - 1, True)]
        self.assertEqual(rules.files_to_archive(files), ["b.json", "z.TXT", "sub/a.log"])
        self.assertEqual((big, rules.SCRATCH_KEEP_TOTAL), (mib, 10 * mib))
        half = mib // 2
        many = [ScratchFile(f"{n:02}.log", half, True) for n in range(21)]
        self.assertEqual(rules.files_to_archive([*many, ScratchFile("x/y.md", 0, True)]), [f"{n:02}.log" for n in range(20)] + ["x/y.md"])
        nearly = [ScratchFile("00.log", half + 1, True), *many[1:20], ScratchFile("20.log", half - 1, True)]
        self.assertEqual(rules.files_to_archive(nearly), [f"{n:02}.log" for n in (*range(19), 20)])

    def remove(self, quiet=False, **given):
        ops = Script(task(), rules.ScratchOps, **given)
        return rules.remove_scratch(ops, "verify-1-1", quiet), ops.log

    def test_a_scratch_folder_is_archived_and_then_deleted(self):
        self.assertEqual(self.remove(scratch_size=2048, archive_scratch=3),
                         (2048, [("scratch_size", "verify-1-1"), ("drop_scratch_base", "verify-1-1"), ("archive_scratch", "verify-1-1"),
                                 ("delete_scratch", "verify-1-1"),
                                 ("say", "removed", "scratch verify-1-1 (2.0 KB; 3 small files kept in archive/scratch/verify-1-1)")]))

    def test_a_file_error_keeps_it(self):
        full = OSError(28, "No space left on device")
        self.assertEqual(self.remove(scratch_size=1, archive_scratch=full),
                         (0, [("scratch_size", "verify-1-1"), ("drop_scratch_base", "verify-1-1"), ("archive_scratch", "verify-1-1"),
                              ("say", "kept", "scratch verify-1-1: No space left on device")]))
        self.assertEqual(self.remove(scratch_size=OSError("odd"))[1][-1], ("say", "kept", "scratch verify-1-1: odd"))
        self.assertEqual(self.remove(quiet=True, scratch_size=full), (0, [("scratch_size", "verify-1-1")]))

    def drop(self, rule, context=LOCAL, **given):
        options = {k: given.pop(k) for k in ("folder_gone", "quiet") if k in given}
        ops = Script(task(), **given)
        self.assertIsNone(rule(context, ops, **options))
        return ops.log

    def test_scratch_and_proof_stay_with_the_setting_with_the_worktree_and_with_nothing_there(self):
        for rule, ask in ((rules.drop_scratch, "scratch_folders"), (rules.drop_proof, "proof_folders")):
            with self.subTest(ask):
                self.assertEqual(self.drop(rule, KEEP_ALL), [])
                self.assertEqual(self.drop(rule, has_task_folder=True), [("has_task_folder",)])
                self.assertEqual(self.drop(rule, has_task_folder=False, **{ask: []}), [("has_task_folder",), (ask,)])
                self.assertEqual(self.drop(rule, folder_gone=False, **{ask: []}), [(ask,)])

    def test_a_running_session_keeps_the_scratch(self):
        given = {"has_task_folder": False, "scratch_folders": ["verify-1-1", "verify-1-2"], "own_sessions": [session(live=True)]}
        asked = [("has_task_folder",), ("scratch_folders",), ("forget_sessions",), ("own_sessions",)]
        self.assertEqual(self.drop(rules.drop_scratch, **given),
                         asked + [("say", "kept", f"scratch verify-1-{n}: a session of the task still runs") for n in (1, 2)])
        self.assertEqual(self.drop(rules.drop_scratch, quiet=True, **given), asked)

    def test_the_scratch_of_an_ended_task_goes(self):
        log = self.drop(rules.drop_scratch, has_task_folder=False, scratch_folders=["verify-1-1", "verify-1-2"],
                        own_sessions=[session(), session(live=True, ghost=True)], scratch_size=1, archive_scratch=0)
        self.assertEqual([c for c in log if c[0] == "delete_scratch"], [("delete_scratch", "verify-1-1"), ("delete_scratch", "verify-1-2")])
        log = self.drop(rules.drop_scratch, quiet=True, has_task_folder=False, scratch_folders=["verify-1-1"], own_sessions=[],
                        scratch_size=OSError("odd"))
        self.assertEqual(log[-1], ("scratch_size", "verify-1-1"))

    def test_proof_goes_silently_and_never_while_a_session_runs(self):
        asked = [("has_task_folder",), ("proof_folders",), ("forget_sessions",), ("own_sessions",)]
        given = {"has_task_folder": False, "proof_folders": ["task-1-1"]}
        self.assertEqual(self.drop(rules.drop_proof, own_sessions=[session(live=True)], **given), asked)
        self.assertEqual(self.drop(rules.drop_proof, own_sessions=[session()], **given), asked + [("remove_proof", ["task-1-1"])])


SCRATCH_ASKS = {"has_task_folder": True}
END = [("has_task_folder",), ("has_task_folder",)]


class CleanupTest(Case):
    def clean(self, t=None, context=PR, sweep=False, **given):
        t = t or task()
        ops = Script(t, **given)
        self.assertIsNone(rules.cleanup(t, context, ops, sweep))
        return ops.log

    def test_when_a_sweep_is_due(self):
        for age, due in ((None, True), (0, False), (1799.9, False), (1800, True), (-1, True)):
            self.assertIs(rules.sweep_due(age), due, age)

    def test_newest_first_and_the_first_worker_session_last(self):
        t = task(sessions=[{"id": "v", "kind": "verify"}, {"kind": "task"}, {"id": "w1", "kind": "task"}, {"id": "w2", "kind": "task"},
                           {"id": "v2", "kind": "verify"}])
        rows = [session(sid) for sid in ("w1", "v", "unknown", "v2", "w2")]
        self.assertEqual([s.sid for s in rules.removal_order(t, rows)], ["unknown", "v2", "w2", "v", "w1"])
        self.assertEqual([s.sid for s in rules.removal_order(task(), rows)], ["w1", "v", "unknown", "v2", "w2"])

    def test_an_abandoned_task_is_left_alone(self):
        self.assertEqual(self.clean(task(abandoned="died")), [])

    def test_the_setting_keeps_everything_and_says_so_once(self):
        self.assertEqual(self.clean(context=KEEP_ALL, folder_names=["task-1", "verify-1-1"]),
                         [("folder_names",), ("say", "kept", "task-1: merge.remove_worktrees is false"),
                          ("say", "kept", "verify-1-1: merge.remove_worktrees is false")])
        self.assertEqual(self.clean(context=KEEP_ALL, sweep=True), [])

    def test_a_task_with_nothing_left(self):
        t = task(cleanup_kept={"task-1": "old"}, mailbox={}, mailbox_ids={})
        self.assertEqual(self.clean(t, own_sessions=[], folders=[], **SCRATCH_ASKS),
                         [("drop_mailbox",), ("own_sessions",), ("folders",), *END])
        self.assertEqual(t["meta"], {"cleanup_kept": {"task-1": "old"}})
        self.assertEqual(len(self.clean({"id": 1}, own_sessions=[], folders=[], **SCRATCH_ASKS)), 5)

    def kept(self, t, sweep):
        return self.clean(t, sweep=sweep, own_sessions=[], folders=["task-1"], rows=[row()], commit_of=HEAD, folder_path=WORK,
                          is_registered=False, **SCRATCH_ASKS)

    def test_a_kept_folder_is_noted_and_a_sweep_repeats_the_line_only_for_a_new_reason(self):
        t = task()
        asked = [("drop_mailbox",), ("own_sessions",), ("folders",), ("rows",), ("commit_of", HEAD), ("folder_path", "task-1"),
                 ("is_registered", WORK)]
        line = ("say", "kept", f"task-1: {UNREGISTERED}", NEXT, {"session": None})
        self.assertEqual(self.kept(t, False), asked + [line, ("folder_path", "task-1"),
                                                      ("write", {"cleanup_kept": {"task-1": UNREGISTERED}}), *END])
        self.assertEqual(t["meta"]["cleanup_kept"], {"task-1": UNREGISTERED})
        self.assertEqual(self.kept(t, True), asked + [("folder_path", "task-1"), *END])
        self.assertIn(line, self.kept(t, False))
        self.assertIn(line, self.kept(task(cleanup_kept={"task-1": "old"}), True))
        self.assertIn(line, self.kept(task(cleanup_kept="broken"), True))

    def test_a_folder_that_went_clears_its_note(self):
        t = task(cleanup_kept={"task-1": "old"})
        log = self.clean(t, own_sessions=[session()], folders=["task-1"], rows=[], **{**CLEAN, "folder_path": WORK}, is_merged=True,
                         commit_of=None, remove_session=OK, folder_exists=False, **SCRATCH_ASKS)
        self.assertEqual(log.count(("remove_session", "s1")), 1)
        self.assertEqual(log[-3:], [("write", {"cleanup_kept": {}}), *END])
        self.assertEqual(t["meta"]["cleanup_kept"], {})

    def test_the_rows_whose_folder_is_gone(self):
        rows = [session("in", None, WORK + "/src"), session("run", "verify-1-1", "/r", live=True), session("ghost", "verify-1-2", "/r", live=True, ghost=True),
                session("no", "verify-1-3", "/r")]
        log = self.clean(own_sessions=rows, folders=["task-1"], rows=[], folder_path=WORK, is_registered=False, is_inside=inside,
                         remove_session=lambda sid, discard=None: FAILED if sid == "no" else OK, **SCRATCH_ASKS)
        self.assertEqual([c for c in log if c[0] in ("say", "remove_session", "write")],
                         [("say", "kept", f"task-1: {UNREGISTERED}", NEXT, {"session": None}),
                          ("say", "kept", "verify-1-1: still running", NEXT, {"session": "run"}),
                          ("remove_session", "ghost"), ("say", "removed", "session ghost worktree verify-1-2", {"session": "ghost"}),
                          ("remove_session", "no"), ("say", "kept", "verify-1-3: claude rm said: boom", NEXT, {"session": "no"}),
                          ("write", {"cleanup_kept": {"task-1": UNREGISTERED, "verify-1-1": "still running",
                                                      "verify-1-3": "claude rm said: boom"}})])

    def test_rows_without_a_folder_need_no_result_rows(self):
        log = self.clean(own_sessions=[session()], folders=[], remove_session=OK, **SCRATCH_ASKS)
        self.assertEqual(log, [("drop_mailbox",), ("own_sessions",), ("folders",), ("remove_session", "s1"),
                               ("say", "removed", "session s1 worktree task-1", {"session": "s1"}), *END])

    def test_scratch_and_proof_go_last_and_a_sweep_is_quiet_about_them(self):
        given = {"folders": [], "has_task_folder": False, "scratch_folders": ["verify-1-1"], "proof_folders": ["task-1-1"]}
        ended = answers([], [], [])
        log = self.clean(own_sessions=ended, scratch_size=1, archive_scratch=0, **given)
        self.assertEqual([c[0] for c in log][3:], ["has_task_folder", "scratch_folders", "forget_sessions", "own_sessions", "scratch_size",
                                                   "drop_scratch_base", "archive_scratch", "delete_scratch", "say",
                                                   "has_task_folder", "proof_folders", "forget_sessions", "own_sessions", "remove_proof"])
        started = answers([], [session(live=True)], [session(live=True)])
        self.assertNotIn("say", [c[0] for c in self.clean(sweep=True, own_sessions=started, **given)])


class BoundaryTest(unittest.TestCase):
    def test_the_module_imports_nothing_that_reaches_outside_and_takes_no_run(self):
        for node in ast.walk(rule_boundaries.tree("cleanup_rules")):
            imported = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                        else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            self.assertFalse({n.split(".")[0] for n in imported} & rule_boundaries.OUTSIDE, f"imports {imported}")
            if isinstance(node, ast.FunctionDef):
                self.assertNotIn("run", [a.arg for a in node.args.args + node.args.kwonlyargs], f"{node.name} takes run")

    def test_the_module_is_not_long(self):
        with open(os.path.join(rule_boundaries.SCRIPTS, "cleanup_rules.py")) as fh:
            self.assertLessEqual(sum(1 for _ in fh), 900)

    def test_the_shell_has_the_methods_of_the_protocol_with_their_signatures(self):
        import cleanup

        def parameters(function):
            return [(p.name, p.kind, p.default) for p in inspect.signature(function).parameters.values()]
        declared = rule_script.methods(rules.CleanupOps)
        self.assertEqual({n for n in vars(cleanup.CleanupShell) if not n.startswith("_")} - set(declared), set())
        for name, function in declared.items():
            with self.subTest(name):
                self.assertEqual(parameters(getattr(cleanup.CleanupShell, name)), parameters(function))

    def test_no_shell_method_prints_or_refuses(self):
        found = rule_boundaries.shell_methods("CleanupShell", inherited=False)
        for method in found:
            self.assertFalse(rule_boundaries.emits(method) or any(isinstance(n, ast.Raise) for n in ast.walk(method)), method.name)
        self.assertEqual(rule_boundaries.printing_methods(found), set())


if __name__ == "__main__":
    unittest.main()
