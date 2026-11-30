"""The page answers a decision for real: `tg serve` from the sibling taskgraph plugin calls this plugin's `run session --json`
and `run decide` through the provider file that run.py writes. No fakes between the two plugins.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)

Each test builds a temporary git repository, Taskgraph database and HOME (with the page-gate proof and serve.toml), starts
`tg serve` on a free port with that HOME, and sends the requests that page-gate would forward. A fake `claude` lists no
sessions. The app is the committed bundle; Node is not used.
"""

import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
RUN = os.path.join(PLUGIN, "scripts", "run.py")
TG = os.path.join(os.path.dirname(PLUGIN), "taskgraph", "skills", "taskgraph", "scripts", "tg.py")
LOGIN, PROOF, ORIGIN = "owner@example.com", "proof-0123456789", "https://gate.example.ts.net"
IDENTITY = {"X-Page-Gate-Login": LOGIN, "X-Page-Gate-Proof": PROOF}
FAKE_CLAUDE = "#!/bin/sh\nif [ \"$1\" = agents ]; then echo '[]'; fi\nexit 0\n"


@unittest.skipUnless(os.path.isfile(TG), "the taskgraph plugin is not next to this plugin")
class ServeIntegrationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.root, self.home, self.bin = (os.path.join(self.dir, n) for n in ("repo", "home", "bin"))
        for path in (self.root, os.path.join(self.root, ".agentic-team"), os.path.join(self.home, ".taskgraph"), self.bin):
            os.makedirs(path)
        for args in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@example.com"],
                     ["commit", "-q", "--allow-empty", "-m", "base", "--no-gpg-sign"]):
            subprocess.run(["git", "-C", self.root, *args], check=True, capture_output=True)
        with open(os.path.join(self.root, ".git", "info", "exclude"), "a") as fh:
            fh.write(".agentic-team/\n.agentic-team.toml\n")
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write('[taskgraph]\nproject = "demo"\n[sessions]\ntimezone = "UTC"\n')
        with open(os.path.join(self.bin, "claude"), "w") as fh:
            fh.write(FAKE_CLAUDE)
        os.chmod(os.path.join(self.bin, "claude"), 0o755)
        with open(os.path.join(self.home, ".taskgraph", "gate-proof"), "w") as fh:
            fh.write(PROOF + "\n")
        os.chmod(os.path.join(self.home, ".taskgraph", "gate-proof"), 0o600)  # tg serve refuses a proof that others can read
        with open(os.path.join(self.home, ".taskgraph", "serve.toml"), "w") as fh:
            fh.write(textwrap.dedent(f"""\
                [serve]
                origin = "{ORIGIN}"

                [deciders]
                operator = ["{LOGIN}"]
                """))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("TASKGRAPH_", "CLAUDE_"))}
        self.env.update({"HOME": self.home, "TASKGRAPH_DB": os.path.join(self.dir, "tasks.db"),
                         "PATH": self.bin + os.pathsep + os.environ.get("PATH", "")})
        self.working = self.tg("add", "Write the docs")["id"]
        self.tg("start", str(self.working))
        self.task = self.tg("add", "Build the editor")["id"]
        self.decision = self.events("add", "Ship or migrate first?", "--type", "decision", "--meta", "decider=operator",
                                    "--option", "A=Migrate first", "--option", "B=Ship first", "--recommend", "A", "--default", "B",
                                    "--long-term", "A, because the old format costs every feature", "--due-at", "2099-01-01T18:00",
                                    "--blocks", str(self.task))[0]["task"]
        self.serve()

    def serve(self):
        proc = subprocess.Popen([sys.executable, TG, "--db", self.env["TASKGRAPH_DB"], "--project", "demo", "serve", "--no-open",
                                 "--port", "0"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env)

        def stop():
            proc.terminate()
            proc.communicate(timeout=10)
        self.addCleanup(stop)
        self.port = int(re.search(r":(\d+)/", proc.stdout.readline())[1])
        self.csrf = re.search(r'name="tg-csrf" content="([^"]+)"', self.request("GET", "/")[1])[1]

    # --- helpers

    def tg(self, *args):
        out = subprocess.run([sys.executable, TG, "--project", "demo", "--json", *args], capture_output=True, text=True, env=self.env)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def events(self, *args, env=None):
        out = subprocess.run([sys.executable, RUN, "--root", self.root, "--json", *args], capture_output=True, text=True,
                             cwd=self.root, env=env or self.env)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return json.loads(out.stdout)

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            res = conn.getresponse()
            return res.status, res.read().decode("utf-8")
        finally:
            conn.close()

    def get(self, path, identity=True):
        status, text = self.request("GET", path, headers=IDENTITY if identity else {})
        self.assertEqual(status, 200, text)
        return json.loads(text)

    def answer(self, body, identity=True):
        head = {"Content-Type": "application/json", "Origin": ORIGIN, "X-Taskgraph-CSRF": self.csrf, **(IDENTITY if identity else {})}
        status, text = self.request("POST", f"/api/decisions/{self.decision}/answer", json.dumps(body).encode(), head)
        return status, json.loads(text)

    def ready(self):
        return [t["id"] for t in self.tg("ready")]

    def decided_lines(self):
        return [e for e in self.events("record") if e["event"] == "decided" and e["task"] == self.decision]

    # --- tests

    def test_the_registration_names_this_plugin_and_live_calls_it(self):
        with open(os.path.join(self.home, ".taskgraph", "providers", "demo.json")) as fh:
            reg = json.load(fh)
        self.assertEqual((reg["sessions"][1:], reg["decide"][1:], reg["cwd"]), (["session", "--json"], ["decide"], self.root))
        live = self.get("/api/live?project=demo")
        self.assertEqual((live["provider"], live["error"]), ("ok", None))
        self.assertEqual([(t["id"], t["sessions"]) for t in live["tasks"]], [(self.working, [])])
        self.assertEqual(live["manager"], {"online": False, "last_drain": None, "workers": 0})
        self.assertEqual(self.get("/api/decisions?project=demo")["manager"], {"online": False, "last_drain": None})

    def test_an_option_answered_on_the_page_releases_the_task_and_is_picked_up_once(self):
        cards = self.get("/api/decisions?project=demo")
        (card,) = cards["open"]
        self.assertEqual((card["id"], card["answerable"], [o["key"] for o in card["options"]], card["blocks_open"]),
                         (self.decision, True, ["A", "B"], 1))
        self.assertEqual((card["asked_by"]["session"], card["urgency"], card["read_only"]), ("manager", "later", None))
        self.assertEqual(self.get("/api/decisions?project=demo", identity=False)["open"][0]["read_only"], "no_identity")
        status, reply = self.answer({"choice": "A", "note": "Before Friday."}, identity=False)
        self.assertEqual((status, reply["code"]), (403, "no_identity"))
        self.assertNotIn(self.task, self.ready())

        status, reply = self.answer({"choice": "A", "note": "Before Friday."})
        self.assertEqual((status, reply["state"], reply["needs_replan"], reply["delivery"]), (200, "recorded", False, "queued"), reply)
        node = self.tg("show", str(self.decision))
        self.assertEqual((node["status"], node["meta"]["decided_choice"], node["meta"]["decided_delivery"]), ("done", "A", "queued"))
        self.assertIn(self.task, self.ready())

        status, again = self.answer({"choice": "B"})
        self.assertEqual((status, again["state"], again["winner"]["choice"], again["winner"]["via"]), (409, "already_decided", "A", "page"))

        (line,) = self.decided_lines()
        self.assertIn('A "Migrate first" (operator via page)', line["detail"])
        self.assertEqual(self.decided_lines(), [])
        (row,) = self.get("/api/decisions?project=demo")["history"]
        self.assertEqual((row["outcome"], row["choice"], row["label"], row["note"], row["via"], row["by_you"], row["delivery"]),
                         ("answered", "A", "Migrate first", "Before Friday.", "page", True, "queued"))
        self.assertIsNotNone(row["picked_up_at"])
        self.assertFalse(self.get("/api/decisions?project=demo", identity=False)["history"][0]["by_you"])

    def test_a_custom_answer_keeps_the_task_blocked_until_the_manager_replans(self):
        status, reply = self.answer({"choice": "custom", "custom": "Neither: export read-only first.\nAnswer: not a field"})
        self.assertEqual((status, reply["state"], reply["needs_replan"]), (200, "recorded", True), reply)
        self.assertEqual(self.tg("show", str(self.decision))["status"], "in_progress")
        self.assertNotIn(self.task, self.ready())
        page = self.get("/api/decisions?project=demo")
        self.assertEqual((page["open"], [n["id"] for n in page["needs_replan"]]), ([], [self.decision]))
        self.assertEqual(page["history"][0]["custom"], "Neither: export read-only first.\nAnswer: not a field")

        (line,) = self.decided_lines()
        self.assertIn("needs re-plan", line["detail"])
        self.assertEqual(self.decided_lines(), [])
        self.assertNotIn(self.task, self.ready())

        with open(os.path.join(self.root, ".agentic-team", "manager-session"), "w") as fh:
            fh.write("mgr-1\n")
        plan = os.path.join(self.dir, "plan.md")
        with open(plan, "w") as fh:
            fh.write("Add an export task; keep the editor.\n")
        self.events("decide", str(self.decision), "--replanned", "--note-file", plan, "--via", "manager",
                    env=dict(self.env, CLAUDE_CODE_SESSION_ID="mgr-1"))
        self.assertEqual(self.tg("show", str(self.decision))["status"], "done")
        self.assertIn(self.task, self.ready())
        page = self.get("/api/decisions?project=demo")
        self.assertEqual(page["needs_replan"], [])
        self.assertEqual((page["history"][0]["outcome"], page["history"][0]["needs_replan"]), ("custom", False))
        self.assertIsNotNone(page["history"][0]["replanned_at"])


if __name__ == "__main__":
    unittest.main()
