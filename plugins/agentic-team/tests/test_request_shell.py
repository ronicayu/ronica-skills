"""Contract tests of RequestShell (scripts/pulls.py): each method that runs git, on a small real repository. The shape of what
a method returns is the one that the rules' Protocol declares, which the cases of test_request_rules.py script. No test
starts Taskgraph, a session or a code host.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import os
import shutil
import subprocess
import tempfile
import types
import unittest
import unittest.mock

import test_run  # first: it puts scripts/ on the path

import lifecycle  # noqa: E402
import request_rules as rules  # noqa: E402
import effects  # noqa: E402
import holds  # noqa: E402
import pulls  # noqa: E402
import runtime  # noqa: E402

BRANCH = "worktree-task-1"
CONFIG = '[taskgraph]\nproject = "demo"\n[sessions]\ntimezone = "UTC"\n[merge]\nmode = "pr"\nhost = "github"\nbase = "main"\n'
CHECK = "test ! -e bad"  # an after_rebase command that fails on a tree with the file `bad`


class ShellCase(unittest.TestCase):
    """A repository with main pushed to a bare origin, a Run object on it, and the shell of task 1."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = os.path.realpath(tmp.name)
        self.root, self.origin = os.path.join(folder, "repo"), os.path.join(folder, "origin.git")
        repo, origin = test_run.repository_template()
        shutil.copytree(os.path.join(repo, ".git"), os.path.join(self.root, ".git"))
        shutil.copytree(origin, self.origin)
        with open(os.path.join(self.root, ".git", "config"), "a") as fh:
            fh.write(f'[remote "origin"]\n\turl = {self.origin}\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n')
        with open(os.path.join(self.root, ".git", "info", "exclude"), "a") as fh:
            fh.write(".claude/worktrees/\n.agentic-team/\n.agentic-team.toml\n")
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write(CONFIG)
        identity = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "t"), ("EMAIL", "t@example.com"))}
        for patch in (unittest.mock.patch.dict(os.environ, {"HOME": folder, "GIT_CONFIG_NOSYSTEM": "1", **identity}),
                      unittest.mock.patch.object(effects, "ACTIVE_BOARD", None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.base = self.commit("f", "one\ntwo\nthree\n")
        self.git("push", "-q", "origin", "main")
        self.run_ = runtime.Run(types.SimpleNamespace(root=self.root, json=False, tg=test_run.TG, run_dir=None, command="test"))
        self.task = {"id": 1, "title": "Make it", "status": "in_progress", "meta": {}, "depends_on": []}
        self.shell = pulls.RequestShell(self.run_, self.task)
        self.wt = os.path.join(self.root, ".claude", "worktrees", "task-1")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.root, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name, text, cwd=None, subject=None):
        with open(os.path.join(cwd or self.root, name), "w") as fh:
            fh.write(text)
        self.git("add", name, cwd=cwd)
        self.git("commit", "-q", "-m", subject or f"change {name}", cwd=cwd)
        return self.head(cwd)

    def head(self, cwd=None):
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def worktree(self, start="main"):
        """The task worktree with its branch at `start`."""
        self.git("worktree", "add", "-q", "-b", BRANCH, self.wt, start)

    def advance(self, name="g", text="main moved\n"):
        """A new commit on main, pushed."""
        sha = self.commit(name, text)
        self.git("push", "-q", "origin", "main")
        return sha

    def on_branch(self, start, name, text, branch="other"):
        """A commit on a new branch from `start`, main checked out again."""
        self.git("switch", "-q", "-c", branch, start)
        sha = self.commit(name, text)
        self.git("switch", "-q", "main")
        return sha

    def remote_at(self, branch):
        found = self.git("ls-remote", "origin", f"refs/heads/{branch}").split()
        return found[0] if found else ""


class ReadTest(ShellCase):
    def test_commit_of_and_full_sha_name_a_commit_or_say_there_is_none(self):
        self.assertEqual(self.shell.commit_of("main"), self.base)
        self.assertEqual(self.shell.commit_of("refs/heads/main"), self.base)
        self.assertIsNone(self.shell.commit_of("refs/heads/none"))
        self.assertIsNone(self.shell.commit_of(""))
        self.assertEqual(self.shell.full_sha(self.base[:8]), self.base)
        with self.assertRaises(lifecycle.Refused):
            self.shell.full_sha("none")

    def test_commit_line_count_and_worktree_head(self):
        self.worktree()
        self.commit("a", "a\n", self.wt, "first of two")
        two = self.commit("b", "b\n", self.wt, "second")
        self.assertEqual(self.shell.commit_line(two), f"{self.git('rev-parse', '--short', two)} second")
        self.assertEqual(self.shell.count_commits(self.base, two), "2")
        self.assertEqual(self.shell.worktree_head(), two)

    def test_valid_branch_name_is_what_git_takes(self):
        self.assertIs(self.shell.valid_branch_name("task-1"), True)
        self.assertIs(self.shell.valid_branch_name("task..1"), False)


class RebaseTest(ShellCase):
    def test_rebase_blocker_names_why_the_worktree_cannot_be_rebased(self):
        self.run_._sessions = []
        self.assertEqual(self.shell.rebase_blocker(BRANCH), "worktree missing")
        self.worktree()
        self.assertIsNone(self.shell.rebase_blocker(BRANCH))
        self.assertEqual(self.shell.rebase_blocker("another"), "another is not checked out there")
        with open(os.path.join(self.wt, "new"), "w") as fh:
            fh.write("x")
        self.assertEqual(self.shell.rebase_blocker(BRANCH), "worktree dirty")
        self.run_._sessions = [types.SimpleNamespace(task_id=1, kind="task", attempt=None, live=True)]
        self.assertEqual(self.shell.rebase_blocker(BRANCH), "session live")

    def test_rebase_moves_the_branch_onto_the_fetched_target_and_undo_rebase_puts_it_back(self):
        self.worktree()
        old = self.commit("a", "a\n", self.wt)
        main = self.advance()
        self.git("update-ref", "refs/remotes/origin/main", self.base)  # the shell fetches the target itself
        new = self.shell.rebase()
        self.assertEqual((new, self.head(self.wt)), (self.head(self.wt), new))
        self.assertEqual(self.git("rev-parse", f"{new}^"), main)
        self.assertIsNone(self.shell.undo_rebase(old))
        self.assertEqual(self.head(self.wt), old)

    def test_rebase_with_a_base_moves_only_the_commits_above_it(self):
        self.worktree()
        stacked = self.commit("s", "stacked\n", self.wt)
        self.commit("a", "a\n", self.wt)
        main = self.advance()
        new = self.shell.rebase(main, stacked)
        self.assertEqual(self.git("rev-parse", f"{new}^"), main)
        self.assertEqual(self.git("ls-files", cwd=self.wt).split(), ["a", "f", "g"])

    def test_a_rebase_that_conflicts_is_aborted(self):
        self.worktree()
        old = self.commit("f", "branch\n", self.wt)
        main = self.advance("f", "main\n")
        for args in ((), (main, self.base)):
            with self.subTest(args):
                self.assertIsNone(self.shell.rebase(*args))
                self.assertEqual((self.head(self.wt), self.git("branch", "--show-current", cwd=self.wt)), (old, BRANCH))
                self.assertEqual(self.git("status", "--porcelain", cwd=self.wt), "")

    def test_restore_head_says_whether_the_worktree_is_back(self):
        self.worktree()
        old = self.head(self.wt)
        self.commit("a", "a\n", self.wt)
        with open(os.path.join(self.wt, "f"), "w") as fh:
            fh.write("changed by a check")
        self.assertIs(self.shell.restore_head(old), True)
        self.assertEqual((self.head(self.wt), self.git("status", "--porcelain", cwd=self.wt)), (old, ""))
        self.assertIs(self.shell.restore_head("0" * 40), False)


class RemoteTest(ShellCase):
    def test_push_creates_the_branch_and_moves_it_only_under_its_lease(self):
        self.worktree()
        one = self.commit("a", "a\n", self.wt)
        self.assertEqual(self.shell.push(BRANCH, "task-1", "", one), (True, ""))
        self.assertEqual(self.remote_at("task-1"), one)
        two = self.commit("b", "b\n", self.wt)
        ok, why = self.shell.push(BRANCH, "task-1", self.base, two)
        self.assertEqual((ok, why), (False, "! [rejected] (stale info)"))
        self.assertEqual(self.remote_at("task-1"), one)
        self.assertEqual(self.shell.push(BRANCH, "task-1", one, two), (True, ""))
        self.assertEqual(self.remote_at("task-1"), two)

    def test_remote_head_of_a_branch_of_a_missing_one_and_of_a_remote_that_cannot_be_asked(self):
        self.assertEqual(self.shell.remote_head("main"), rules.RemoteHead(True, self.base, ""))
        self.assertEqual(self.shell.remote_head("task-1"), rules.RemoteHead(True, "", ""))
        self.git("remote", "set-url", "origin", self.origin + "-gone")
        seen = self.shell.remote_head("main")
        self.assertEqual((type(seen), seen.read, seen.at), (rules.RemoteHead, False, ""))
        self.assertIn("does not appear to be a git repository", seen.error)

    def test_fetch_new_head_is_empty_when_the_request_branch_holds_the_commit(self):
        self.assertEqual(self.shell.fetch_new_head("0" * 40), "fatal: couldn't find remote ref refs/heads/task-1")
        self.task["meta"]["pr_branch"] = "task-1"
        self.git("push", "-q", "origin", "main:task-1")
        there = self.git("commit-tree", "-p", self.base, "-m", "made on the host", f"{self.base}^{{tree}}", cwd=self.origin)
        self.git("update-ref", "refs/heads/task-1", there, cwd=self.origin)
        self.assertIsNone(self.shell.commit_of(there))
        self.assertEqual(self.shell.fetch_new_head(there), "")
        self.assertEqual(self.shell.commit_of(there), there)
        self.assertEqual(self.shell.fetch_new_head("0" * 40), "0000000 is not on origin/task-1")


class ChangeTest(ShellCase):
    def test_same_change_of_a_rebase_an_amended_change_and_a_missing_commit(self):
        old = self.on_branch(self.base, "a", "a\n")
        self.advance()
        rebased = self.on_branch("main", "a", "a\n", "rebased")
        amended = self.on_branch("main", "a", "other\n", "amended")
        self.assertEqual(self.shell.same_change(old, rebased), (True, ""))
        self.assertEqual(self.shell.same_change(old, amended), (False, "different diff"))
        self.assertEqual(self.shell.same_change("0" * 40, rebased), (False, f"the verified commit {'0' * 40} is gone"))

    def test_same_fork_holds_for_two_heads_off_the_same_commit_of_the_target(self):
        one, two = self.on_branch(self.base, "a", "a\n"), self.on_branch(self.base, "b", "b\n", "two")
        self.assertIs(self.shell.same_fork(one, two), True)
        self.advance()
        moved = self.on_branch("main", "a", "a\n", "moved")
        self.run_._fetched.clear()
        self.assertIs(self.shell.same_fork(moved, one), False)

    def test_target_holds_a_change_merged_by_hand_or_squashed_and_not_another(self):
        by_hand = self.on_branch(self.base, "a", "a\n")
        self.on_branch(self.base, "b", "one\n", "two")
        self.git("switch", "-q", "two")  # two commits: a squash gives a patch that is neither
        squashed = self.commit("b", "two\n")
        self.git("switch", "-q", "main")
        absent = self.on_branch(self.base, "c", "c\n", "three")
        self.git("merge", "-q", "--no-ff", "-m", "by hand", by_hand)
        self.git("merge", "-q", "--squash", squashed)
        self.git("commit", "-q", "-m", "squash")
        self.git("push", "-q", "origin", "main")
        self.assertEqual(self.shell.target_holds(by_hand), (True, f"{by_hand[:7]} is in origin/main"))
        self.assertEqual(self.shell.target_holds(squashed), (True, f"origin/main holds the change of {squashed[:7]}"))
        self.assertEqual(self.shell.target_holds(absent), (False, f"origin/main does not hold the change of {absent[:7]}"))

    def test_stale_base_is_a_stacked_base_that_the_target_holds_under_another_commit(self):
        stacked = self.on_branch(self.base, "s", "stacked\n", "dependency")
        head = self.on_branch(stacked, "a", "a\n", "own")
        self.assertIsNone(self.shell.stale_base(head))
        self.task["meta"]["base"] = stacked
        self.git("merge", "-q", "--squash", stacked)
        self.git("commit", "-q", "-m", "squash of the dependency")
        self.git("push", "-q", "origin", "main")
        self.assertEqual(self.shell.stale_base(head), (stacked, "origin/main", [stacked]))

    def test_landed_is_the_span_of_a_merged_head_that_run_py_did_not_push(self):
        orders = types.SimpleNamespace(rules={"enabled": True})
        self.enterContext(unittest.mock.patch.object(holds, "current_orders", lambda run: orders))
        head = self.on_branch(self.base, "a", "a\n")
        self.git("merge", "-q", "--squash", head)
        self.git("commit", "-q", "-m", "squash")
        merged = self.head()
        self.git("push", "-q", "origin", "main")
        request = types.SimpleNamespace(head=head, merge_commit=merged, base_branch="main")
        self.assertEqual(self.shell.landed(request), (self.base, head))
        self.task["meta"]["pushed"] = head
        self.assertIsNone(self.shell.landed(request))


class CheckTest(ShellCase):
    def setUp(self):
        super().setUp()
        self.run_.config["merge"]["after_rebase"] = CHECK
        self.worktree()
        self.good = self.commit("a", "a\n", self.wt)
        self.bad = self.commit("bad", "x\n", self.wt)

    def test_check_worktree_runs_after_rebase_in_the_task_worktree(self):
        self.assertEqual(self.shell.check_worktree(), ("fail", f"`{CHECK}` exited 1"))
        self.git("reset", "-q", "--hard", self.good, cwd=self.wt)
        self.assertEqual(self.shell.check_worktree(), ("pass", ""))

    def test_check_commit_runs_after_rebase_on_a_tree_of_its_own_that_it_removes(self):
        self.assertEqual(self.shell.check_commit(self.good), ("pass", ""))
        self.assertEqual(self.shell.check_commit(self.bad), ("fail", f"`{CHECK}` exited 1"))
        self.assertEqual(os.listdir(os.path.dirname(self.wt)), ["task-1"])

    def test_a_remembered_check_answers_for_its_commit_without_a_run(self):
        self.assertIsNone(self.shell.remember_check(self.good, "fail", "kept"))
        self.assertEqual(self.shell.check_commit(self.good), ("fail", "kept"))


if __name__ == "__main__":
    unittest.main()
