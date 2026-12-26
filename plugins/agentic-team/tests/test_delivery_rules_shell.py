"""Contract tests of DeliveryShell (scripts/delivery.py): the methods that run claude or keep a file of the run, with `claude`
replaced in the process. No test starts Taskgraph, a session or a code host.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import os
import types
import unittest
import unittest.mock

from test_request_shell import ShellCase

import delivery_rules as rules  # noqa: E402
import delivery  # noqa: E402


class DeliveryShellTest(ShellCase):
    def setUp(self):
        super().setUp()
        self.shell = delivery.DeliveryShell(self.run_, self.task)

    def resume(self, returncode, stdout, stderr=""):
        out = types.SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)
        with unittest.mock.patch.object(self.run_, "claude", return_value=out) as claude:
            found = self.shell.resume("full", ["--name", "n"], "read this", "task-1")
        claude.assert_called_once_with("--bg", "--resume", "full", "--name", "n", "read this", check=False,
                                       cwd=os.path.join(self.run_.wt_dir, "task-1"))
        return found

    def test_a_resume_gives_the_printed_session_id(self):
        self.assertEqual(self.resume(0, "backgrounded · abc-12\n"),
                         rules.Resumed(True, "backgrounded · abc-12\n", "", "abc-12"))
        self.assertEqual(self.resume(1, "", "no\n"), rules.Resumed(False, "", "no\n", None))

    def test_the_agent_row_of_a_session_id(self):
        with unittest.mock.patch.object(self.run_, "agents", return_value=["x", {"id": "a", "pid": 1}]):
            self.assertEqual(self.shell.agent_row("a"), {"id": "a", "pid": 1})
            self.assertIsNone(self.shell.agent_row("b"))


if __name__ == "__main__":
    unittest.main()
