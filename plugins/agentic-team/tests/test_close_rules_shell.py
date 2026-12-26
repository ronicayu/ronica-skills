"""Contract tests of CloseShell and PrMergeShell (scripts/closing.py): each method that runs git, on a small real repository.
The shape of what a method returns is the one that close_rules' Protocols declare, which the cases of test_close_rules.py
script. No test starts Taskgraph, a session or a code host.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import contextlib
import os
import unittest

from test_request_shell import BRANCH, ShellCase  # first: it puts scripts/ on the path

import close_rules as rules  # noqa: E402
import lifecycle  # noqa: E402
import closing  # noqa: E402


class CloseShellCase(ShellCase):
    def setUp(self):
        super().setUp()
        self.close = closing.CloseShell(self.run_, self.task)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.batch = closing.PrMergeShell(self.run_, stack)


class CheckoutTest(CloseShellCase):
    def test_dirty_branch_and_head_of_the_main_checkout(self):
        self.assertIs(self.close.checkout_dirty(), False)
        self.assertEqual((self.close.checkout_branch(), self.close.checkout_head()), ("main", self.base))
        with open(os.path.join(self.root, "new"), "w") as fh:
            fh.write("x")
        self.assertIs(self.close.checkout_dirty(), True)
        self.git("checkout", "-q", "--detach")
        self.assertEqual(self.close.checkout_branch(), "")

    def test_a_merge_is_a_merge_commit_with_the_message(self):
        work = self.on_branch(self.base, "a", "a\n")
        self.assertIs(self.close.merge_into_checkout("Merge it", work), True)
        self.assertEqual(self.git("log", "-1", "--format=%s %P"), f"Merge it {self.base} {work}")

    def test_a_merge_that_conflicts_says_so_and_is_aborted(self):
        work = self.on_branch(self.base, "f", "branch\n")
        main = self.commit("f", "main\n")
        self.assertIs(self.close.merge_into_checkout("Merge it", work), False)
        self.assertIsNone(self.close.abort_merge())
        self.assertEqual((self.close.checkout_head(), self.close.checkout_dirty()), (main, False))


class HistoryTest(CloseShellCase):
    def test_is_ancestor_and_adds_nothing(self):
        later = self.commit("g", "g\n")
        self.assertIs(self.close.is_ancestor(self.base, later), True)
        self.assertIs(self.close.is_ancestor(later, self.base), False)
        self.assertIs(self.close.is_ancestor("0" * 40, later), False)
        self.assertIs(self.close.adds_nothing(later, self.base), True)
        self.assertIs(self.close.adds_nothing(self.base, later), False)
        self.assertIs(self.close.adds_nothing("none", later), False)

    def test_the_ref_of_a_merge_and_what_it_changes(self):
        work = self.on_branch(self.base, "a", "a\n")
        main = self.commit("g", "g\n")
        self.git("push", "-q", "origin", "main")
        self.assertEqual(self.close.rules_target(), "origin/main")
        self.assertEqual(self.close.rules_target("main"), "origin/main")
        before, after = self.close.change_of("origin/main", work)
        self.assertEqual(before, "origin/main")
        self.assertEqual(self.batch.changed_between(main, after), ["a"])
        conflicting = self.on_branch(self.base, "g", "other\n", "conflicting")
        self.assertEqual(self.close.change_of("origin/main", conflicting), (self.base, conflicting))
        with self.assertRaises(lifecycle.Refused):
            self.close.change_of("origin/main", "0" * 40)

    def test_merge_base_and_a_fetched_branch(self):
        work = self.on_branch(self.base, "a", "a\n")
        main = self.commit("g", "g\n")
        self.assertEqual(self.batch.merge_base(main, work), self.base)
        with self.assertRaises(lifecycle.Refused):
            self.batch.merge_base(main, "0" * 40)
        there = self.git("commit-tree", "-p", self.base, "-m", "on the host", f"{self.base}^{{tree}}", cwd=self.origin)
        self.git("update-ref", "refs/heads/task-1", there, cwd=self.origin)
        self.assertIsNone(self.batch.fetch_branch("task-1"))
        self.assertEqual(self.batch.commit_of(there), there)
        self.assertIsNone(self.batch.fetch_branch("none"))


class SquashTest(CloseShellCase):
    def test_a_squash_is_one_commit_on_top_without_a_checkout(self):
        self.worktree()
        self.commit("a", "a\n", self.wt)
        work = self.commit("b", "b\n", self.wt)
        onto = self.commit("g", "g\n")
        made = self.batch.squash(onto, work, "PR #7")
        self.assertIsInstance(made, rules.Squash)
        self.assertEqual(self.git("log", "-1", "--format=%s|%P", made.commit), f"PR #7|{onto}")
        self.assertEqual(self.batch.changed_between(onto, made.commit), ["a", "b"])
        self.assertEqual((self.head(), self.git("status", "--porcelain")), (onto, ""))

    def test_a_squash_that_conflicts_names_the_files(self):
        work = self.on_branch(self.base, "f", "branch\n", BRANCH)
        onto = self.commit("f", "main\n")
        self.assertEqual(self.batch.squash(onto, work, "PR #7"), rules.Squash(None, "f"))
        made = self.batch.squash(onto, "0" * 40, "PR #7")
        self.assertIsNone(made.commit)
        self.assertTrue(made.why)


if __name__ == "__main__":
    unittest.main()
