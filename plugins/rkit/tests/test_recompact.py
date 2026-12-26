"""Tests for scripts/recompact.py, the SessionStart(compact) hook that gives the Manager its role and orders again.

Run: python3.11 plugins/rkit/tests/run_parallel.py (all tests, in parallel)

Each test feeds the hook a fake stdin and a temporary project with a run directory. The text names `run.py prime`;
`prime` has its own tests in test_run.py.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
HOOK = os.path.join(PLUGIN, "scripts", "recompact.py")
WRAPPER = os.path.join(PLUGIN, "scripts", "recompact")
MANAGER = "11111111-aaaa-bbbb-cccc-000000000001"


class RecompactTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self._tmp.name)
        self.run_dir = os.path.join(self.root, ".agentic-team")
        os.makedirs(self.run_dir)
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write('[taskgraph]\nproject = "x"\n')
        self.write("rkit-manager-session", MANAGER + "\n")
        self.write("standing-orders.md", "1. Never push to main.\n")
        self.write("manager-orders.md", "1. Report in Chinese.\n")
        self.sub = os.path.join(self.root, "src", "deep")
        os.makedirs(self.sub)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name, text):
        with open(os.path.join(self.run_dir, name), "w") as fh:
            fh.write(text)

    def hook(self, stdin, cmd=None):
        return subprocess.run(cmd or [sys.executable, HOOK], input=stdin, capture_output=True, text=True, timeout=60)

    def event(self, session=MANAGER, cwd=None):
        return json.dumps({"session_id": session, "cwd": cwd or self.root, "hook_event_name": "SessionStart",
                           "source": "compact"})

    def context(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
        return out["hookSpecificOutput"]["additionalContext"]

    def silent(self, proc):
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))

    def test_manager_session_gets_the_fixed_text_that_names_the_role_and_prime(self):
        text = self.context(self.hook(self.event()))
        self.assertIn(os.path.join(PLUGIN, "agents", "manager.md"), text)
        self.assertIn("in full", text)
        self.assertIn("scripts/run\" prime", text)
        self.assertIn("scripts/run\" record", text)
        self.assertIn("scripts/run\" wait", text)
        order = [text.index(x) for x in ("manager.md", "prime", "record", "wait")]
        self.assertEqual(order, sorted(order))
        self.assertLess(len(text), 1500)

    def test_the_text_holds_no_state_and_no_orders(self):
        self.write("standing-orders.md", "1. Never push to main.\n")
        text = self.context(self.hook(self.event()))
        self.assertNotIn("Never push", text)
        self.assertNotIn("Report in Chinese", text)
        self.assertNotIn("Status", text)
        self.assertEqual(text, self.context(self.hook(self.event())))  # fixed

    def test_the_project_is_found_from_a_subdirectory(self):
        self.assertIn("prime", self.context(self.hook(self.event(cwd=self.sub))))

    def test_another_session_gets_nothing(self):
        self.silent(self.hook(self.event(session="22222222-other")))

    def test_a_manager_of_the_plugin_that_rkit_replaced_gets_nothing(self):
        os.remove(os.path.join(self.run_dir, "rkit-manager-session"))
        self.write("manager-session", MANAGER + "\n")  # agentic-team wrote this file; its own hook speaks to that session
        self.silent(self.hook(self.event()))

    def test_no_manager_session_file_gets_nothing(self):
        os.remove(os.path.join(self.run_dir, "rkit-manager-session"))
        self.silent(self.hook(self.event()))

    def test_an_empty_manager_session_file_gets_nothing(self):
        self.write("rkit-manager-session", "\n")
        self.silent(self.hook(self.event(session="")))

    def test_no_run_directory_gets_nothing(self):
        with tempfile.TemporaryDirectory() as other:
            self.silent(self.hook(self.event(cwd=os.path.realpath(other))))
        os.remove(os.path.join(self.root, ".agentic-team.toml"))
        self.silent(self.hook(self.event(cwd=self.sub)))

    def test_broken_input_gets_nothing(self):
        for stdin in ("", "not json", "[]", "null", json.dumps({"session_id": MANAGER}),
                      json.dumps({"session_id": 5, "cwd": self.root})):
            self.silent(self.hook(stdin))

    def test_the_wrapper_gives_the_same_answer_and_never_fails(self):
        env_py = {"AGENTIC_TEAM_PYTHON": sys.executable}
        run = lambda stdin: subprocess.run([WRAPPER], input=stdin, capture_output=True, text=True, timeout=60,
                                           env={**os.environ, **env_py})
        self.assertIn("prime", self.context(run(self.event())))
        self.silent(run(self.event(session="other")))
        self.silent(run("garbage"))

    def test_the_plugin_declares_the_hook(self):
        with open(os.path.join(PLUGIN, "hooks", "hooks.json")) as fh:
            hooks = json.load(fh)["hooks"]["SessionStart"]
        self.assertEqual([h["matcher"] for h in hooks], ["compact"])
        self.assertEqual(hooks[0]["hooks"][0]["command"], "${CLAUDE_PLUGIN_ROOT}/scripts/recompact")
        self.assertIn("timeout", hooks[0]["hooks"][0])


if __name__ == "__main__":
    unittest.main()
