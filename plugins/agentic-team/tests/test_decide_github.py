"""The decision flow on the Taskgraph GitHub backend, run against the fake GitHub of the taskgraph tests.

`run.py decide` writes a result row of kind `decision` (an issue comment), runs `tg done` (the issue closes) and rings the Manager.
A Manager that was offline picks the answer up at its next `record`. These tests check that the pick-up still sees the answer
after the issue is closed, also when another machine (another cache) wrote it.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)

Each test builds a temporary git repository and a fake GitHub repository (one JSON file). Two "machines" are two homes with
two separate caches of that one fake repository. run.py and the real tg.py run against them. Nothing reaches the network.
"""

import json
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
RUN = os.path.join(PLUGIN, "scripts", "run.py")
TG_DIR = os.path.join(os.path.dirname(PLUGIN), "taskgraph", "skills", "taskgraph")
TG = os.path.join(TG_DIR, "scripts", "tg.py")
FAKE_GH = os.path.join(TG_DIR, "tests", "fake_gh.py")
# Loaded by path: putting taskgraph's tests folder on sys.path would shadow this suite's own test_config.
_spec = importlib.util.spec_from_file_location("taskgraph_fake_gh", FAKE_GH)
_fake_gh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_fake_gh)
Fake = _fake_gh.Fake

CONFIG = """version = 1

[projects.demo]
backend = "github"
repo = "o/demo"
cache = "{cache}"
cache_ttl = 0

[projects.demo.meta]
local = ["sessions", "session", "cleanup_kept", "host_rebase"]
deferred = ["tokens", "model", "started_at"]

[projects.demo.results]
local = ["ack", "steer"]
"""
FAKE_CLAUDE = "#!/bin/sh\nif [ \"$1\" = agents ]; then echo '[]'; fi\nexit 0\n"
OPTIONS = ["--option", "A=Migrate first", "--option", "B=Ship first", "--recommend", "A", "--default", "B",
           "--long-term", "A, because the old format costs a branch in every feature.", "--due-at", "2099-01-01T00:00", "--notes", "Why we ask."]


class GitHubDecisionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.root = os.path.join(self.dir, "repo")
        bin_dir = os.path.join(self.dir, "bin")
        for path in (self.root, bin_dir):
            os.makedirs(path)
        for args in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@example.com"],
                     ["commit", "-q", "--allow-empty", "-m", "base", "--no-gpg-sign"]):
            subprocess.run(["git", "-C", self.root, *args], check=True, capture_output=True)
        with open(os.path.join(self.root, ".git", "info", "exclude"), "a") as fh:
            fh.write(".claude/worktrees/\n.agentic-team/\n.agentic-team.toml\n")
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write('[taskgraph]\nproject = "demo"\n[sessions]\ntimezone = "UTC"\n')
        with open(os.path.join(bin_dir, "claude"), "w") as fh:
            fh.write(FAKE_CLAUDE)
        os.chmod(os.path.join(bin_dir, "claude"), 0o755)
        self.fake = Fake.create(os.path.join(self.dir, "gh.json"), repo="o/demo")
        self.bin_dir = bin_dir
        self.manager = self.machine("manager")  # the Manager's machine: it never answers
        self.owner = self.machine("owner")  # another machine, with its own cache: it answers
        os.makedirs(os.path.join(self.owner["HOME"], ".taskgraph"))
        with open(os.path.join(self.owner["HOME"], ".taskgraph", "serve.toml"), "w") as fh:
            fh.write('[deciders]\noperator = ["me-login"]\n')

    def machine(self, name):
        home = os.path.join(self.dir, name)
        os.makedirs(home)
        config = os.path.join(home, "taskgraph.toml")
        with open(config, "w") as fh:
            fh.write(CONFIG.format(cache=os.path.join(home, "cache.db")))
        env = {k: v for k, v in os.environ.items()
               if k not in ("TASKGRAPH_TG", "TASKGRAPH_DB", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_SESSION_ID")}
        env.update({"HOME": home, "TASKGRAPH_CONFIG": config, "FAKE_GH_STATE": self.fake.path, "TASKGRAPH_GH_PACE": "0",
                    "TASKGRAPH_GH": f"{sys.executable} -I {FAKE_GH}", "PATH": self.bin_dir + os.pathsep + os.environ.get("PATH", "")})
        return env

    def tg(self, env, *args):
        out = subprocess.run([sys.executable, TG, "--project", "demo", "--json", *args], capture_output=True, text=True, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def run_cmd(self, env, *args, expect=0):
        out = subprocess.run([sys.executable, RUN, "--root", self.root, "--tg", TG, "--json", *args], capture_output=True, text=True,
                             cwd=self.dir, env=env)
        self.assertEqual(out.returncode, expect, out.stdout + out.stderr)
        return json.loads(out.stdout)

    def record(self, env=None):
        return self.run_cmd(env or self.manager, "record")

    @staticmethod
    def named(events, name):
        return [e for e in events if e["event"] == name]

    def file(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def blocked_decision(self):
        """A task and an operator decision that blocks it, both made on the Manager's machine through run.py add."""
        task = self.tg(self.manager, "add", "Waits", "--meta", "scope=src/", "verify=make test", "estimate=1")["id"]
        out = self.run_cmd(self.manager, "add", "Migrate before the release?", "--type", "decision", "--meta", "decider=operator",
                           *OPTIONS, "--blocks", str(task))
        did = next(e["task"] for e in out if e.get("task") != task) if isinstance(out, list) else out["id"]
        return did, task

    def journal(self, env):
        import sqlite3
        with sqlite3.connect(os.path.join(env["HOME"], "cache.db")) as conn:
            return conn.execute("SELECT task_id, at, field FROM events WHERE field = 'meta.decided_seen'").fetchall()

    def issue(self, number):
        return self.fake.state()["issues"][str(number)]

    def comments(self, number):
        return [c for c in self.fake.state()["comments"].values() if c["issue"] == number]

    def ready(self, env):
        return [t["id"] for t in self.tg(env, "ready")]

    def test_an_option_answered_on_another_machine_is_printed_once_by_the_offline_manager(self):
        did, task = self.blocked_decision()
        self.assertEqual(self.record(), self.record())  # the Manager machine reads the open decision into its cache first
        self.assertNotIn(task, self.ready(self.manager))
        out = self.run_cmd(self.owner, "decide", str(did), "--choice", "A", "--via", "page", "--by", "me-login")
        self.assertEqual((out["state"], out["delivery"]), ("recorded", "queued"))
        self.assertEqual(self.issue(did)["state"], "closed")
        self.assertEqual(sum("Choice: A" in c["body"] for c in self.comments(did)), 1)
        self.assertIn(task, self.ready(self.owner))
        self.assertFalse(os.path.exists(os.path.join(self.root, ".agentic-team", "manager.addr")))
        first = self.record()
        (line,) = self.named(first, "decided")
        self.assertEqual((line["task"], line["detail"]), (did, 'A "Migrate first" (operator via page)'))
        self.assertEqual(self.named(self.record(), "decided"), [])
        self.assertIn(task, self.ready(self.manager))
        self.tg(self.owner, "ls")
        # the change journal that tg serve reads for picked_up_at: a cache that pulls the change records it
        self.assertEqual([row[0] for row in self.journal(self.manager)], [did])
        self.assertEqual([row[0] for row in self.journal(self.owner)], [did])
        self.assertEqual(self.tg(self.manager, "show", str(did))["meta"]["decided_seen"], self.tg(self.owner, "result", "ls", str(did))[0]["id"])

    def test_an_option_answered_on_the_same_machine_is_printed_once(self):
        did, task = self.blocked_decision()
        self.run_cmd(self.manager, "decide", str(did), "--choice", "B", "--via", "cli")
        self.assertEqual(self.issue(did)["state"], "closed")
        self.assertIn(task, self.ready(self.manager))
        (line,) = self.named(self.record(), "decided")
        self.assertEqual(line["detail"], 'B "Ship first" (operator via cli)')
        self.assertEqual(self.named(self.record(), "decided"), [])

    def test_a_manager_with_a_new_cache_still_finds_an_answer_on_a_closed_issue(self):
        did, task = self.blocked_decision()
        self.run_cmd(self.owner, "decide", str(did), "--choice", "A", "--via", "page", "--by", "me-login")
        os.remove(os.path.join(self.manager["HOME"], "cache.db"))
        self.assertEqual(len(self.named(self.record(), "decided")), 1)
        self.assertEqual(self.named(self.record(), "decided"), [])

    def test_a_custom_answer_keeps_the_issue_open_and_the_task_blocked_until_the_manager_replans(self):
        did, task = self.blocked_decision()
        self.record()
        out = self.run_cmd(self.owner, "decide", str(did), "--custom-file", self.file("c.txt", "Export first.\nMigrate later."))
        self.assertTrue(out["needs_replan"])
        self.assertEqual(self.issue(did)["state"], "open")
        self.assertEqual(self.tg(self.owner, "show", str(did))["status"], "in_progress")
        self.assertNotIn(task, self.ready(self.owner))
        first = self.record()
        (line,) = self.named(first, "decided")
        self.assertEqual(line["detail"], "custom (operator via cli) — needs re-plan\n    Export first.\n    Migrate later.")
        (again,) = [e for e in self.named(self.record(), "decision") if e["task"] == did]
        self.assertRegex(again["detail"], rf"^needs re-plan since .*; blocks #{task}$")
        self.assertNotIn(task, self.ready(self.manager))
        with open(os.path.join(self.root, ".agentic-team", "manager-session"), "w") as fh:
            fh.write("mgr-1\n")
        manager = dict(self.manager, CLAUDE_CODE_SESSION_ID="mgr-1")
        done = self.run_cmd(manager, "decide", str(did), "--replanned", "--note-file", self.file("p.md", "Task now exports first.\n"),
                            "--via", "manager")
        self.assertEqual(done["state"], "recorded")
        self.assertEqual(self.issue(did)["state"], "closed")
        self.assertIn(task, self.ready(manager))
        self.assertEqual([e["event"] for e in self.record(manager) if e["task"] == did], [])
        self.assertIn(task, self.ready(self.owner))


if __name__ == "__main__":
    unittest.main()
