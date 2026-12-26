"""The shells of decision_rules (scripts/decisions.py, scripts/answers.py) where they read a file, the environment or the outcome
of a write themselves. No test here starts a process.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import os
import sys
import tempfile
import types
import unittest
import unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import answers  # noqa: E402
import board  # noqa: E402
import decisions  # noqa: E402
from lifecycle import Refused  # noqa: E402

CONFLICT = board.Conflict("conflict", 0, None, None, [])


class LoginsTest(unittest.TestCase):
    def logins(self, text):
        with tempfile.TemporaryDirectory() as home, unittest.mock.patch.dict(os.environ, {"HOME": home}):
            if text is not None:
                os.makedirs(os.path.join(home, ".taskgraph"))
                with open(os.path.join(home, ".taskgraph", "serve.toml"), "w") as fh:
                    fh.write(text)
            return decisions.page_logins()

    def test_the_logins_come_from_serve_toml_and_a_file_that_cannot_be_read_allows_nobody(self):
        for text, logins in (('[deciders]\noperator = ["me"]\nother = ["you"]\n', ["me"]), (None, []), ("[deciders\n", [])):
            with self.subTest(text):
                self.assertEqual(self.logins(text), logins)


class WriteTest(unittest.TestCase):
    def test_a_refusal_and_a_conflict_are_left_to_a_repair_and_a_bug_is_not(self):
        ops = answers.DrainShell(None, None)
        for failure in (Refused("tg failed", 1), CONFLICT):
            with ops.repairable():
                raise failure
        with self.assertRaises(KeyError), ops.repairable():
            raise KeyError("x")

    def test_a_decision_that_was_closed_before_its_start_stays_closed(self):
        for name, flushed, raises in (("closed meanwhile", [None, CONFLICT], False), ("the meta lost", [CONFLICT], True)):
            with self.subTest(name):
                held = unittest.mock.Mock()
                held.flush.side_effect = flushed
                ops = decisions.DecisionShell(types.SimpleNamespace(board=held), {"id": 7})
                if raises:
                    self.assertRaises(board.Conflict, ops.start_unless_closed)
                    held.start.assert_not_called()
                else:
                    ops.start_unless_closed()
                    self.assertEqual([call[0] for call in held.method_calls], ["flush", "start", "flush"])

    def test_the_session_is_the_one_of_the_environment(self):
        ops = answers.AnswerShell(None, {"id": 7})
        for value, session in ((" mgr-1 ", "mgr-1"), ("", "")):
            with unittest.mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": value}):
                self.assertEqual(ops.own_session(), session)


if __name__ == "__main__":
    unittest.main()
