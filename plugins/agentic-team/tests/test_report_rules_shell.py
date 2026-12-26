"""Contract tests of ReportShell (scripts/reports.py): each method on a small real repository, in the shape that
report_rules.ReportOps declares.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import json
import os
import tempfile
import unittest

from test_request_shell import ShellCase  # first: it puts scripts/ on the path

import reports  # noqa: E402


class ReportShellTest(ShellCase):
    def setUp(self):
        super().setUp()
        self.folder = os.path.dirname(self.root)
        self.shell = reports.ReportShell(self.root)

    def write(self, path, text="x\n"):
        with open(os.path.join(self.root, path), "w") as fh:
            fh.write(text)

    def test_the_files_that_the_own_commits_changed(self):
        self.git("checkout", "-q", "-b", "work")
        stacked = self.commit("one", "1\n")
        self.commit("two", "2\n")
        self.git("checkout", "-q", "main")
        self.commit("g", "g\n")
        self.git("checkout", "-q", "work")
        self.assertEqual(sorted(self.shell.changed_files(self.base, "main")), ["one", "two"])
        self.assertEqual(self.shell.changed_files(stacked, "main"), ["two"])
        self.assertEqual(self.shell.changed_files(stacked, None), ["two"])
        self.git("rebase", "-q", "main")
        self.assertEqual(sorted(self.shell.changed_files(self.base, "main")), ["one", "two"])
        self.assertEqual(sorted(self.shell.changed_files("0" * 40, "main")), ["one", "two"])
        self.assertIsNone(self.shell.changed_files("0" * 40, None))

    def test_where_a_path_lies(self):
        inside, link = os.path.join(self.root, "a"), os.path.join(self.folder, "link")
        os.symlink(self.root, link)
        for path, found in ((inside, True), (self.root, True), (os.path.join(link, "a"), True), (self.root + "x", False),
                            (os.path.join(self.root, "..", "a"), False)):
            with self.subTest(path):
                self.assertIs(self.shell.in_worktree(path), found)
                self.assertIs(self.shell.in_folder(path, self.root), found)
        self.assertIs(self.shell.in_folder(os.path.join(link, "a"), link), True)

    def test_a_path_exists_also_as_a_broken_link(self):
        os.symlink("nowhere", os.path.join(self.root, "broken"))
        self.assertEqual([self.shell.exists(p) for p in ("broken", "f", "none", os.path.join(self.root, "f"))], [True, True, False, True])

    def test_what_git_ignores_and_what_is_uncommitted(self):
        self.commit(".gitignore", "out\n")
        self.write("out")
        self.assertEqual((self.shell.ignored("out"), self.shell.ignored("f"), self.shell.uncommitted()), (True, False, []))
        self.write("new")
        self.assertEqual(self.shell.uncommitted(), ["new"])
        with tempfile.TemporaryDirectory() as empty:
            other = reports.ReportShell(empty)
            self.assertEqual((other.ignored("out"), other.uncommitted(), other.changed_files("HEAD", "main")), (False, [], None))

    def test_a_check_gives_its_exit_code_and_its_last_lines_and_no_code_after_the_time_limit(self):
        self.assertEqual(self.shell.run_check("test -f f && seq 1 30; exit 3", 30), (3, "\n".join(str(n) for n in range(11, 31))))
        self.assertEqual(self.shell.run_check("echo a; echo b >&2", 30), (0, "a\nb"))
        self.assertEqual(self.shell.run_check("echo a; sleep 30", 0.5), (None, "a"))

    def test_an_unreadable_mailbox_names_no_steer(self):
        path = os.path.join(self.folder, "ctx.json")
        self.assertEqual(self.shell.unacked_steers(path), [])
        with open(path, "w") as fh:
            json.dump({"task": 1}, fh)
        self.assertEqual(self.shell.unacked_steers(path), [])


if __name__ == "__main__":
    unittest.main()
