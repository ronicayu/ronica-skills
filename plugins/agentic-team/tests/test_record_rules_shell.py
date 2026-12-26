"""Contract tests of RecordShell (scripts/recording.py): each method that runs git or reads files with logic of its own, on a
small real repository. The shape of what a method returns is the one that RecordOps declares, which the cases of
test_record_rules.py script. No test starts Taskgraph, a session or a code host.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import datetime
import os
import types

import test_request_shell  # first: it puts scripts/ on the path

import lifecycle  # noqa: E402
import recording  # noqa: E402

BRANCH = test_request_shell.BRANCH


class RecordShellTest(test_request_shell.ShellCase):
    def setUp(self):
        super().setUp()
        self.shell = recording.RecordShell(self.run_, self.task)

    def test_the_worktree_is_absent_then_a_folder_then_a_worktree_of_this_repository(self):
        self.assertFalse(self.shell.has_worktree())
        os.makedirs(self.wt)
        self.assertEqual((self.shell.has_worktree(), self.shell.worktree_registered()), (True, False))
        os.rmdir(self.wt)
        self.worktree()
        self.assertEqual((self.shell.has_worktree(), self.shell.worktree_registered()), (True, True))

    def test_the_branch_and_head_of_the_worktree(self):
        self.worktree()
        self.assertEqual((self.shell.current_branch(required=True), self.shell.current_head(), self.shell.worktree_head()),
                         (BRANCH, self.base, self.base))
        self.git("switch", "-q", "--detach", cwd=self.wt)
        self.assertEqual(self.shell.current_branch(required=False), "")

    def test_outside_a_repository_only_the_reads_that_may_fail_are_quiet(self):
        os.makedirs(self.wt)
        with open(os.path.join(self.wt, ".git"), "w") as fh:
            fh.write("gitdir: /nowhere\n")
        self.assertEqual((self.shell.current_branch(required=False), self.shell.worktree_head()), ("", ""))
        for call in (self.shell.current_head, self.shell.changed_files, lambda: self.shell.current_branch(required=True)):
            with self.assertRaises(lifecycle.Refused):
                call()

    def test_the_uncommitted_work_is_listed_and_committed(self):
        self.worktree()
        self.assertEqual(self.shell.changed_files(), "")
        with open(os.path.join(self.wt, "f"), "a") as fh:
            fh.write("four\n")
        with open(os.path.join(self.wt, "new"), "w") as fh:
            fh.write("x\n")
        self.assertEqual(self.shell.changed_files(), " M f\n?? new")
        self.shell.commit_wip("WIP task 1")
        self.assertEqual((self.shell.changed_files(), self.git("log", "-1", "--format=%s", cwd=self.wt)), ("", "WIP task 1"))
        self.assertEqual(self.git("rev-parse", "HEAD~1", cwd=self.wt), self.base)

    def test_a_wrong_branch_names_its_fix(self):
        self.worktree()
        self.git("switch", "-q", "-c", "other", cwd=self.wt)
        self.assertIn("other", self.shell.branch_fix("other"))
        self.assertIn(".claude/worktrees/task-1", self.shell.branch_fix("other"))

    def test_the_request_branch_is_fetched(self):
        self.git("push", "-q", "origin", "main:other")
        self.git("update-ref", "-d", "refs/remotes/origin/other")
        self.task["meta"]["pr_branch"] = "other"
        self.shell.fetch_request_branch()
        self.assertEqual(self.git("rev-parse", "FETCH_HEAD"), self.base)

    def test_a_report_file_is_read_unless_it_is_missing_old_or_not_text(self):
        path = os.path.join(self.root, "report.md")
        self.assertIsNone(self.shell.read_report(path))
        with open(path, "w") as fh:
            fh.write("Task: 1\n")
        os.utime(path, (1000, 1000))
        at = lambda seconds: datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc)
        self.assertEqual(self.shell.read_report(path), "Task: 1\n")
        self.assertEqual(self.shell.read_report(path, at(999)), "Task: 1\n")
        self.assertIsNone(self.shell.read_report(path, at(1000)))
        with open(path, "wb") as fh:
            fh.write(b"\xff\xfe\x00")
        self.assertIsNone(self.shell.read_report(path))

    def test_a_checked_row_is_remembered(self):
        self.assertIsNone(self.shell.checked_row(2))
        self.shell.mark_checked(2, 41)
        self.assertEqual(self.shell.checked_row(2), "41")
        self.assertIsNone(self.shell.checked_row(3))

    def test_the_report_checks_run_in_the_worktree(self):
        self.worktree()
        self.assertEqual(self.shell.check_problems(["test -f f"]), [])
        self.assertIn("test ! -f f", self.shell.check_problems(["test ! -f f"])[0])

    def test_what_the_snapshot_says_about_the_task(self):
        node = lambda kind, status: {"type": kind, "status": status}
        self.task.update(depends_on=[2, 3, 4, 9], blocks=[5, 6, 9])
        snap = types.SimpleNamespace(
            by_id={2: node("decision", "done"), 3: node("decision", "open"), 4: node("task", "done"), 5: node("task", "open"),
                   6: node("task", "done")},
            decisions=[{"id": 3, "title": "Which?"}], rows=lambda tid: [tid], waiting_decisions=lambda task: [3, 8])
        shell = recording.RecordShell(self.run_, self.task, snap)
        self.assertEqual(shell.rows(), [1])
        self.assertEqual(shell.waiting_decisions(), [(3, "Which?"), (8, "")])
        self.assertEqual(shell.answered_decisions(), [2])
        self.assertEqual(shell.waiting_on_this(), [5])
