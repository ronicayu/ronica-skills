"""Contract tests of VerifyShell (scripts/verifying.py): each method that runs git, on a small real repository. No test starts
Taskgraph, a session or a code host.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import os
import unittest

from test_request_shell import BRANCH, ShellCase

import verifying  # noqa: E402


class VerifyShellTest(ShellCase):
    def setUp(self):
        super().setUp()
        self.shell = verifying.VerifyShell(self.run_, self.task)
        self.folder = "task-1"

    def test_the_head_and_the_changed_files_of_a_folder(self):
        self.worktree()
        self.assertEqual(self.shell.head_in(self.folder), self.base)
        self.assertEqual(self.shell.changed_files(self.folder), [])
        with open(os.path.join(self.wt, "f"), "a") as fh:
            fh.write("more\n")
        with open(os.path.join(self.wt, "new"), "w") as fh:
            fh.write("x\n")
        self.assertEqual(self.shell.changed_files(self.folder), [" M f", "?? new"])

    def test_the_full_id_of_a_ref(self):
        self.assertEqual(self.shell.full_sha_of(self.base[:10]), self.base)
        self.assertIsNone(self.shell.full_sha_of("0" * 10))

    def test_ancestors_and_the_merge_base(self):
        side = self.on_branch(self.base, "g", "side\n")
        main = self.commit("h", "main\n")
        self.assertTrue(self.shell.is_ancestor(self.base, side))
        self.assertFalse(self.shell.is_ancestor(main, side))
        self.assertEqual(self.shell.merge_base(side, "main"), self.base)
        self.assertIsNone(self.shell.merge_base(side, "no-such-ref"))

    def test_the_files_that_a_commit_and_the_checkout_hold(self):
        self.assertTrue(self.shell.commit_has(self.base, "f"))
        self.assertFalse(self.shell.commit_has(self.base, "missing"))
        self.assertEqual(self.shell.main_checkout_file("f"), os.path.join(self.root, "f"))
        self.assertIsNone(self.shell.main_checkout_file("missing"))

    def test_the_branches_and_folders_of_the_verifiers(self):
        self.assertEqual(self.shell.worktree_folders(), [])
        for name in ("worktree-verify-1-2", "worktree-verify-1-2-2", "worktree-verify-1-20", "worktree-verify-11-2"):
            self.git("branch", name)
        self.assertEqual(self.shell.verifier_branches(2), ["worktree-verify-1-2", "worktree-verify-1-2-2"])
        self.worktree()
        self.assertEqual(self.shell.worktree_folders(), ["task-1"])
        self.assertTrue(self.shell.has_folder("task-1"))
        self.assertFalse(self.shell.has_folder("other"))
        self.assertTrue(self.shell.is_task_folder("task-1"))
        self.assertFalse(self.shell.is_task_folder("other"))

    def test_a_checkout_moves_the_folder_and_the_branch_follows(self):
        self.worktree()
        other = self.on_branch(self.base, "g", "side\n")
        self.assertEqual(self.shell.checkout(self.folder, other), (True, ""))
        self.assertEqual(self.shell.head_in(self.folder), other)
        self.shell.move_branch(BRANCH, other)
        self.assertEqual(self.git("rev-parse", BRANCH), other)
        ok, why = self.shell.checkout(self.folder, "0" * 40)
        self.assertFalse(ok)
        self.assertTrue(why)

    def test_a_stash_takes_the_changes_of_the_task_worktree_under_its_name(self):
        self.worktree()
        with open(os.path.join(self.wt, "new"), "w") as fh:
            fh.write("x\n")
        self.assertTrue(self.shell.stash("leftovers")[0])
        self.assertEqual(self.shell.changed_files(self.folder), [])
        self.assertIn("leftovers", self.git("stash", "list"))


if __name__ == "__main__":
    unittest.main()
