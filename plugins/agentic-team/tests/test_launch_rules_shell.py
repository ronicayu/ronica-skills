"""Contract tests of LaunchShell (scripts/launching.py): each method that runs git or reads the disk with logic of its own, on a
small real repository. The shape of what a method returns is the one that the rules' Protocol declares, which the cases
of test_launch_rules.py script. No test starts Taskgraph, a session or a code host.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import os
import unittest

import test_request_shell  # it puts scripts/ on the path

import lifecycle  # noqa: E402
import launching  # noqa: E402

BRANCH = test_request_shell.BRANCH


class LaunchShellCase(test_request_shell.ShellCase):
    def setUp(self):
        super().setUp()
        self.shell = launching.LaunchShell(self.run_, 1, self.task)


class BaseTest(LaunchShellCase):
    def test_ref_exists_holds_for_a_full_ref(self):
        self.assertIs(self.shell.ref_exists("refs/heads/main"), True)
        self.assertIs(self.shell.ref_exists("refs/remotes/origin/main"), True)
        self.assertIs(self.shell.ref_exists("refs/heads/none"), False)

    def test_target_commit_is_the_fetched_target(self):
        main = self.advance()
        self.git("update-ref", "refs/remotes/origin/main", self.base)
        self.assertEqual(self.shell.target_commit(), main)

    def test_count_commits_is_empty_for_a_missing_end(self):
        self.on_branch(self.base, "a", "a\n")
        self.assertEqual(self.shell.count_commits(self.base, "other"), "1")
        self.assertEqual(self.shell.count_commits(self.base, "none"), "")


class WorktreeTest(LaunchShellCase):
    def test_what_is_at_the_task_worktree(self):
        self.assertEqual((self.shell.worktree_there(), self.shell.worktree_is_folder()), (False, False))
        self.assertIs(self.shell.worktree_registered(), False)
        os.makedirs(os.path.dirname(self.wt))
        os.symlink("nowhere", self.wt)
        self.assertEqual((self.shell.worktree_there(), self.shell.worktree_is_folder()), (True, False))
        os.remove(self.wt)
        os.mkdir(self.wt)
        self.run_._worktrees = None
        self.assertEqual((self.shell.worktree_is_folder(), self.shell.worktree_registered()), (True, False))

    def test_head_branch_changes_and_lock_of_a_worktree(self):
        self.worktree()
        self.assertIs(self.shell.worktree_registered(), True)
        self.assertEqual((self.shell.worktree_head(), self.shell.current_head()), (self.base, self.base))
        self.assertEqual(self.shell.worktree_branch(), BRANCH)
        self.assertEqual(self.shell.worktree_changes(), [])
        with open(os.path.join(self.wt, "new"), "w") as fh:
            fh.write("x")
        self.assertEqual(self.shell.worktree_changes(), ["?? new"])
        self.assertIs(self.shell.worktree_locked(), False)
        self.git("worktree", "lock", self.wt)
        self.run_._worktrees = None
        self.assertIs(self.shell.worktree_locked(), True)

    def test_commit_all_takes_every_file_and_gives_the_new_head(self):
        self.worktree()
        for name in ("new", "f"):
            with open(os.path.join(self.wt, name), "w") as fh:
                fh.write("changed\n")
        head = self.shell.commit_all("WIP x")
        self.assertEqual(head, self.head(self.wt))
        self.assertEqual(self.git("log", "-1", "--format=%s", cwd=self.wt), "WIP x")
        self.assertEqual(self.shell.worktree_changes(), [])

    def test_reattach_after_a_prune_and_why_it_cannot(self):
        self.worktree()
        head = self.commit("a", "a\n", self.wt)
        self.assertEqual(self.shell.reattach_worktree()[0], False)
        self.git("worktree", "remove", self.wt)
        self.assertIsNone(self.shell.prune_worktrees())
        self.assertEqual(self.shell.reattach_worktree(), (True, ""))
        self.assertEqual(self.head(self.wt), head)
        ok, why = self.shell.reattach_worktree()
        self.assertIs(ok, False)
        self.assertIn("already exists", why)

    def test_reset_worktree_keeps_the_files_and_force_removal_drops_a_dirty_one(self):
        self.worktree()
        self.commit("a", "a\n", self.wt)
        self.assertIsNone(self.shell.reset_worktree(self.base))
        self.assertEqual(self.head(self.wt), self.base)
        with open(os.path.join(self.wt, "new"), "w") as fh:
            fh.write("x")
        self.shell.remove_worktree_by_force()
        self.assertFalse(os.path.exists(self.wt))

    def test_in_worktree_follows_links(self):
        self.worktree()
        self.assertIs(self.shell.in_worktree(self.wt, "task-1"), True)
        self.assertIs(self.shell.in_worktree(self.wt, "task-2"), False)
        link = os.path.join(os.path.dirname(self.root), "link")
        os.symlink(self.wt, link)
        self.assertIs(self.shell.in_worktree(link, "task-1"), True)


class RefusalTest(LaunchShellCase):
    def test_off_branch_refusal_names_the_fix(self):
        self.worktree()
        self.assertIn(f"switch {BRANCH}", self.shell.off_branch_refusal("other"))
        self.assertIn("detached HEAD", self.shell.off_branch_refusal(""))

    def test_a_tier_with_no_model_config_is_a_refusal(self):
        with self.assertRaises(lifecycle.Refused):
            self.shell.tier_model("no-such-tier")


if __name__ == "__main__":
    unittest.main()
