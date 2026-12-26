"""Contract tests of AttemptShell and CleanupShell (scripts/adjust.py): the methods with logic of their own. What AttemptShell asks of
the worktree is SalvageShell's, which test_record_rules_shell.py covers. No test starts Taskgraph, a session or a code host.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import os
import tempfile
import types
import unittest

import rule_script  # noqa: F401  (first: it puts scripts/ on the path)

import adjust  # noqa: E402
import board  # noqa: E402
import host  # noqa: E402
import lifecycle  # noqa: E402


class DropTaskTest(unittest.TestCase):
    def drop(self, error=None):
        sent = []

        def flush():
            sent.append("flush")
            if error:
                raise error
        run = types.SimpleNamespace(board=types.SimpleNamespace(drop_task=lambda tid, why: sent.append((tid, why)), flush=flush))
        adjust.AttemptShell(run, {"id": 7}).drop_task("no need")
        return sent

    def test_the_drop_is_sent_at_once(self):
        self.assertEqual(self.drop(), [(7, "no need"), "flush"])

    def test_dependents_are_a_refusal_in_taskgraph_s_words(self):
        with self.assertRaises(lifecycle.Refused) as caught:
            self.drop(host.HostError("tg apply failed: error: #7 is needed by #8"))
        self.assertEqual(str(caught.exception), "#7 is needed by #8")

    def test_another_error_and_a_conflict_go_on_as_they_are(self):
        for error in (host.HostError("no network"), board.Conflict("#7 is needed by #8", 0, None, None, [])):
            with self.assertRaises(type(error)) as caught:
                self.drop(error)
            self.assertIs(caught.exception, error)


class FolderStatsTest(unittest.TestCase):
    def test_the_size_and_newest_time_of_a_scratch_folder_or_none_when_it_is_gone(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "scratch", "verify-7-2")
            os.makedirs(path)
            with open(os.path.join(path, "f"), "w") as fh:
                fh.write("four")
            os.utime(os.path.join(path, "f"), (1000, 1000))
            os.utime(path, (900, 900))
            shell = adjust.CleanupShell(types.SimpleNamespace(run_dir=folder))
            self.assertEqual(shell.scratch_folders(), ["verify-7-2"])
            self.assertEqual(shell.folder_stats("verify-7-2"), (4, 1000))
            self.assertIsNone(shell.folder_stats("verify-8-1"))


if __name__ == "__main__":
    unittest.main()
