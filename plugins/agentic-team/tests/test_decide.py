"""Tests for `run.py decide` and the decision pick-up of `record`: the answer of an operator decision, its races, the deadline
default, the custom answer and its re-plan, and the lines that `record` prints.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)

Each test builds a temporary git repository, a temporary Taskgraph database and a temporary HOME, and runs run.py and the
real tg.py against them. A fake `claude` lists the sessions that a test writes. Nothing here starts a Claude session or
reaches the network.
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest

os.environ.setdefault("AGENTIC_TEAM_TEST_EFFECT_CHECK", "1")  # run.py: a plain `sh` that changes state while writes are queued raises
HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
RUN = os.path.join(PLUGIN, "scripts", "launch.py")
TG = os.path.join(os.path.dirname(PLUGIN), "taskgraph", "skills", "taskgraph", "scripts", "tg.py")
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))

OPTIONS = [{"key": "A", "label": "Migrate first"}, {"key": "B", "label": "Ship first"}]
FAKE_CLAUDE = "#!/bin/sh\nif [ \"$1\" = agents ]; then cat \"$FAKE_CLAUDE_AGENTS\" 2>/dev/null || echo '[]'; fi\nexit 0\n"


class Doorbell:
    """A fake inbox socket of the Manager: it keeps each line that run.py posts. The path is short (a Unix socket path
    holds about 104 bytes)."""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="at-", dir="/tmp")
        self.path = os.path.join(self.dir, "1.sock")
        self.lines = []
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(self.path)
        self.server.listen(5)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            with conn:
                data = b""
                while chunk := conn.recv(4096):
                    data += chunk
                self.lines += [json.loads(line) for line in data.decode().splitlines() if line]

    def wait_for(self, count, seconds=5):
        end = time.time() + seconds
        while len(self.lines) < count and time.time() < end:
            time.sleep(0.02)
        return [line["message"]["content"] for line in self.lines]

    def refuse(self):
        """Stop listening and leave the socket file: a connect now fails."""
        try:
            self.server.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.server.close()

    def close(self):
        self.refuse()
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.root, self.home, self.bin = (os.path.join(self.dir, n) for n in ("repo", "home", "bin"))
        for path in (self.root, self.home, self.bin):
            os.makedirs(path)
        for args in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@example.com"],
                     ["commit", "-q", "--allow-empty", "-m", "base", "--no-gpg-sign"]):
            subprocess.run(["git", "-C", self.root, *args], check=True, capture_output=True)
        with open(os.path.join(self.root, ".git", "info", "exclude"), "a") as fh:
            fh.write(".claude/worktrees/\n.agentic-team/\n.agentic-team.toml\n")
        with open(os.path.join(self.bin, "claude"), "w") as fh:
            fh.write(FAKE_CLAUDE)
        os.chmod(os.path.join(self.bin, "claude"), 0o755)
        self.agents_file = os.path.join(self.dir, "agents.json")
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("TASKGRAPH_TG", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_SESSION_ID")}
        self.env.update({"HOME": self.home, "TASKGRAPH_DB": os.path.join(self.dir, "tasks.db"), "FAKE_CLAUDE_AGENTS": self.agents_file,
                         "PATH": self.bin + os.pathsep + os.environ.get("PATH", "")})
        self.config()

    def config(self, extra=""):
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write('[taskgraph]\nproject = "demo"\n[sessions]\ntimezone = "UTC"\n' + textwrap.dedent(extra))

    def tg(self, *args, env=None):
        out = subprocess.run([sys.executable, TG, "--project", "demo", "--json", *args], capture_output=True, text=True,
                             env=env or self.env)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def run_cmd(self, *args, tg=TG, env=None, input=None):
        return subprocess.run([sys.executable, RUN, "--root", self.root, "--tg", tg, *args], capture_output=True, text=True,
                              cwd=self.dir, env=env or self.env, input=input)

    def events(self, *args, **kw):
        out = self.run_cmd("--json", *args, **kw)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    @staticmethod
    def named(events, name):
        return [e for e in events if e["event"] == name]

    def file(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    # --- decisions

    def decision(self, title="Migrate before the release?", blocks=1, options=OPTIONS, default="B", due=None, **meta):
        """An operator decision that blocks `blocks` new tasks; returns (decision id, [task ids]). It is made with tg, as an
        older Manager made one; a test of `add` is in test_session_view."""
        tasks = [self.tg("add", f"Waits {n}", "--meta", "scope=src/", "verify=make test", "estimate=1")["id"] for n in range(blocks)]
        fields = {"decider": "operator", "options": options, "recommended": "A", "default": default,
                  "long_term": "A, because the old format costs a branch in every feature.", **meta}
        if due:
            fields["due_at"] = due
        args = ["add", title, "--type", "decision", "--meta", *[f"{k}={json.dumps(v)}" for k, v in fields.items()], "--blocks",
                *map(str, tasks)]
        return self.tg(*args)["id"], tasks

    def decide(self, did, *args, expect=0, **kw):
        out = self.run_cmd("decide", str(did), "--json", *args, **kw)
        self.assertEqual(out.returncode, expect, out.stdout + out.stderr)
        return json.loads(out.stdout)

    def rows(self, did, kind="decision"):
        return [r for r in self.tg("result", "ls", str(did)) if r["kind"] == kind]

    def meta(self, tid):
        return self.tg("show", str(tid))["meta"]

    def status(self, tid):
        return self.tg("show", str(tid))["status"]

    def ready(self):
        return [t["id"] for t in self.tg("ready")]

    def past(self, hours=1):
        import datetime
        return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def manager_session(self, session="mgr-1"):
        os.makedirs(os.path.join(self.root, ".agentic-team"), exist_ok=True)
        with open(os.path.join(self.root, ".agentic-team", "manager-session"), "w") as fh:
            fh.write(session + "\n")
        return dict(self.env, CLAUDE_CODE_SESSION_ID=session)

    def manager_socket(self):
        bell = Doorbell()
        self.addCleanup(bell.close)
        import mailbox as mbx
        mbx.write_addr(os.path.join(self.root, ".agentic-team", "manager.addr"), bell.path)
        return bell

    def tg_that_fails(self, command):
        """A tg.py that runs the real one, except that a `tg apply` batch holding a `command` operation (`done`) fails while the
        file `<shim>.fail` exists: nothing of that batch is written."""
        path = os.path.join(self.dir, "tg-fail.py")
        with open(path, "w") as fh:
            fh.write("import json, os, subprocess, sys\n"
                     "cmd = sys.argv[sys.argv.index('--json') + 1:]\n"
                     "data = sys.stdin.read() if cmd[:1] == ['apply'] else None\n"
                     f"if data and {command!r} in [op['op'] for op in json.loads(data)['ops']] and os.path.exists({path + '.fail'!r}):\n"
                     "    sys.stderr.write('boom\\n')\n"
                     "    sys.exit(1)\n"
                     f"sys.exit(subprocess.run([sys.executable, {TG!r}, *sys.argv[1:]], input=data, text=True).returncode)\n")
        return path, path + ".fail"

    def tg_that_closes_before(self, command):
        """A tg.py that runs a bare `tg done` on the task just before a `tg apply` batch holds a `command` operation on it, once:
        another command that closes the decision between step 4 and step 6 of `decide` (it takes no decision lock)."""
        path = os.path.join(self.dir, "tg-closes.py")
        with open(path, "w") as fh:
            fh.write("import json, os, subprocess, sys\n"
                     "argv = sys.argv[1:]\n"
                     "cmd = argv[argv.index('--json') + 1:]\n"
                     "data = sys.stdin.read() if cmd[:1] == ['apply'] else None\n"
                     f"hit = [op for op in json.loads(data)['ops'] if op['op'] == {command!r}] if data else []\n"
                     f"if hit and not os.path.exists({path + '.done'!r}):\n"
                     f"    open({path + '.done'!r}, 'w').close()\n"
                     f"    subprocess.run([sys.executable, {TG!r}, *argv[:argv.index('--json') + 1], 'done', str(hit[0]['id'])], check=True, capture_output=True)\n"
                     f"sys.exit(subprocess.run([sys.executable, {TG!r}, *argv], input=data, text=True).returncode)\n")
        return path

    def worker_with_ask(self):
        """A task in progress with a live worker and one open ask; returns (task id, ask row id)."""
        task = self.tg("add", "Work", "--meta", "scope=src/", "verify=make test", "estimate=1", "attempt=1")["id"]
        self.tg("start", str(task))
        self.tg("edit", str(task), "--meta", "sessions=" + json.dumps([{"id": "sess-task-1-1", "kind": "task", "attempt": 1,
                                                                        "name": "task-1-1", "worktree": f"task-{task}"}]))
        with open(self.agents_file, "w") as fh:
            json.dump([{"id": "sess-task-1-1", "name": "task-1-1", "cwd": os.path.join(self.root, ".claude", "worktrees", f"task-{task}"),
                        "status": "busy", "state": "working"}], fh)
        ask = subprocess.run([sys.executable, TG, "--project", "demo", "--json", "result", "add", str(task), "--kind", "ask", "--attempt", "1",
                              "--by", "task-1-1", "--status", "OPEN", "--body-file", "-"], input="Question: which?\nDefault: A\n",
                             capture_output=True, text=True, env=self.env, check=True)
        return task, json.loads(ask.stdout)["id"]


class DecideTest(Base):
    def test_an_option_is_recorded_then_the_decision_is_done_and_its_tasks_are_ready(self):
        did, (task,) = self.decision()
        self.tg("edit", str(did), "--notes", "Context for the owner.")
        self.assertNotIn(task, self.ready())
        note = self.file("note.txt", "Migrate by Wednesday.\nThen ship.\n")
        out = self.decide(did, "--choice", "A", "--note-file", note, "--via", "manager")
        self.assertEqual((out["state"], out["needs_replan"], out["delivery"]), ("recorded", False, "none"))
        (row,) = self.rows(did)
        self.assertEqual((row["status"], row["author"], row["summary"]), ("DECIDED", "operator", "A: Migrate first"))
        self.assertEqual(out["row"], row["id"])
        self.assertIn("Choice: A\nLabel: Migrate first\nVia: manager\nAt: ", row["body"])
        self.assertIn("Note:\n    Migrate by Wednesday.\n    Then ship.\n", row["body"])
        meta, node = self.meta(did), self.tg("show", str(did))
        self.assertEqual((meta["decided_choice"], meta["decided_by"], meta["decided_row"]), ("A", "operator", row["id"]))
        self.assertTrue(node["notes"].startswith(f"Decided #{row['id']}: A: Migrate first\nMigrate by Wednesday."), node["notes"])
        self.assertTrue(node["notes"].endswith("\n\n---\nContext for the owner."), node["notes"])
        self.assertEqual(node["status"], "done")
        self.assertIn(task, self.ready())

    def test_the_process_budget_of_one_answer(self):
        """The number of tg processes one `decide` starts; a change that adds per-call reads back fails here."""
        did, _ = self.decision()
        counted, count = os.path.join(self.dir, "tg-counted.py"), os.path.join(self.dir, "tg-count.txt")
        with open(counted, "w") as fh:
            fh.write(f"import os, runpy, sys\nwith open({count!r}, 'a') as fh:\n    fh.write('x\\n')\n"
                     f"sys.path.insert(0, {os.path.dirname(TG)!r})\nsys.argv[0] = {TG!r}\nrunpy.run_path({TG!r}, run_name='__main__')\n")
        out = self.run_cmd("decide", str(did), "--choice", "A", "--via", "manager", tg=counted)
        self.assertEqual(out.returncode, 0, out.stderr)
        with open(count) as fh:
            started = len(fh.read().splitlines())
        print(f"process budget decide: 9 -> 8 -> {started} tg processes", file=sys.stderr)  # 9 before the Board, 8 with reads through it only
        self.assertEqual(started, 4)

    def test_the_answer_text_output_without_json_is_one_decide_line(self):
        did, _ = self.decision()
        out = self.run_cmd("decide", str(did), "--choice", "A")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertRegex(out.stdout, rf"^decide #{did}: recorded: Recorded .* Manager offline.*\(row #\d+, delivery queued\)\n$")

    def test_the_second_answer_is_told_who_won(self):
        did, _ = self.decision()
        first = self.decide(did, "--choice", "A")
        second = self.decide(did, "--choice", "B", expect=3)
        self.assertEqual(second["state"], "already_decided")
        self.assertEqual(second["winner"]["choice"], "A")
        self.assertEqual((second["winner"]["row"], second["winner"]["via"], second["winner"]["label"]), (first["row"], "cli", "Migrate first"))
        self.assertEqual(len(self.rows(did)), 1)

    def test_two_answers_started_together_leave_one_row_and_one_exit_3(self):
        did, _ = self.decision()
        slow = os.path.join(self.dir, "tg-slow.py")
        with open(slow, "w") as fh:  # the first `result add` holds the decision lock for a moment, so the other call must wait
            fh.write("import subprocess, sys, time\n"
                     "cmd = sys.argv[sys.argv.index('--json') + 1:]\n"
                     "if cmd[:2] == ['result', 'add']:\n    time.sleep(0.8)\n"
                     f"sys.exit(subprocess.run([sys.executable, {TG!r}, *sys.argv[1:]]).returncode)\n")
        procs = [subprocess.Popen([sys.executable, RUN, "--root", self.root, "--tg", slow, "decide", str(did), "--choice", key, "--json"],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.dir, env=self.env) for key in "AB"]
        results = [(p.wait(timeout=60), json.loads(p.stdout.read())) for p in procs]
        self.assertEqual(sorted(code for code, _ in results), [0, 3])
        self.assertEqual(len(self.rows(did)), 1)
        winner = next(p for code, p in results if code == 0)
        loser = next(p for code, p in results if code == 3)
        self.assertEqual(loser["winner"]["row"], winner["row"])

    def test_an_answer_to_a_decision_that_was_closed_meanwhile_is_told_so(self):
        did, _ = self.decision()
        self.tg("done", str(did))
        out = self.decide(did, "--choice", "A", expect=4)
        self.assertEqual(out["state"], "closed")
        self.assertEqual(self.rows(did), [])
        self.tg("rm", str(did))
        self.assertEqual(self.decide(did, "--choice", "A", expect=4)["state"], "closed")

    def test_a_refusal_names_why_and_records_nothing(self):
        did, _ = self.decision()
        other, _ = self.decision("Who decides?", decider="manager")
        text = self.file("c.txt", "mine")
        for args, word in ((("--choice", "Z"), "not an option"), (("--choice", "custom"), "not an option"),
                           (("--choice", "A", "--custom-file", text), "excludes"), (("--custom-file", text, "--note-file", text), "excludes"),
                           ((), "exactly one"), (("--choice", "A", "--default"), "exactly one")):
            out = self.decide(did, *args, expect=2)
            self.assertEqual(out["state"], "refused")
            self.assertIn(word, out["message"])
        out = self.decide(other, "--choice", "A", expect=2)
        self.assertIn("not an operator decision", out["message"])
        self.assertEqual(self.rows(did) + self.rows(other), [])
        self.assertEqual(self.status(did), "open")

    def test_the_page_identity_is_checked_against_serve_toml_and_never_stored(self):
        did, _ = self.decision()
        refused = self.decide(did, "--choice", "A", "--via", "page", "--by", "me@example.com", expect=2)
        self.assertEqual((refused["reason"], "identity" in refused["message"]), ("identity", True))
        self.assertIn("identity", self.decide(did, "--choice", "A", "--via", "page", expect=2)["message"])
        os.makedirs(os.path.join(self.home, ".taskgraph"), exist_ok=True)
        with open(os.path.join(self.home, ".taskgraph", "serve.toml"), "w") as fh:
            fh.write('[deciders]\noperator = ["me@example.com"]\n')
        self.assertIn("identity", self.decide(did, "--choice", "A", "--via", "page", "--by", "you@example.com", expect=2)["message"])
        out = self.decide(did, "--choice", "B", "--via", "page", "--by", "me@example.com")
        self.assertEqual(out["state"], "recorded")
        stored = json.dumps([self.rows(did), self.tg("show", str(did))])
        self.assertNotIn("me@example.com", stored)
        self.assertIn("Via: page", self.rows(did)[0]["body"])

    # --- the Manager's doorbell

    def test_the_doorbell_is_one_line_after_the_row_and_the_delivery_says_how(self):
        did, _ = self.decision()
        bell = self.manager_socket()
        out = self.decide(did, "--choice", "A")
        self.assertEqual((out["state"], out["delivery"]), ("recorded", "socket"))
        (line,) = bell.wait_for(1)
        self.assertRegex(line, rf"^agentic-team: decision #{did} has answer #{out['row']}\. Run: .*scripts/run\"? record$")
        self.assertEqual(self.tg("show", str(did))["meta"]["decided_delivery"], "socket")
        time.sleep(0.2)
        self.assertEqual(len(bell.lines), 1)

    def test_with_no_manager_address_the_delivery_is_queued_and_with_a_dead_socket_it_is_failed(self):
        did, _ = self.decision()
        self.assertEqual(self.decide(did, "--choice", "A")["delivery"], "queued")
        other, _ = self.decision("Second?")
        bell = self.manager_socket()
        bell.refuse()
        out = self.decide(other, "--choice", "A")
        self.assertEqual((out["state"], out["delivery"]), ("recorded", "failed"))
        self.assertEqual(len(self.rows(other)), 1)

    def test_a_manager_answer_rings_no_doorbell(self):
        did, _ = self.decision()
        bell = self.manager_socket()
        self.assertEqual(self.decide(did, "--choice", "A", "--via", "manager")["delivery"], "none")
        time.sleep(0.2)
        self.assertEqual(bell.lines, [])
        self.assertEqual(self.named(self.events("record"), "decided"), [])  # the Manager that filed it saw it

    # --- a crash between the row and the state

    def test_a_failed_done_leaves_the_row_and_the_next_record_repairs_it_once(self):
        did, (task,) = self.decision()
        tg, fail = self.tg_that_fails("done")
        open(fail, "w").close()
        out = self.decide(did, "--choice", "A", tg=tg)
        self.assertEqual(out["state"], "recorded")
        self.assertEqual((len(self.rows(did)), self.status(did)), (1, "open"))
        os.remove(fail)
        first = self.events("record")
        repaired = self.named(first, "decision-repaired")
        self.assertEqual([e["task"] for e in repaired], [did])
        self.assertEqual(self.status(did), "done")
        self.assertIn(task, self.ready())
        decided = self.named(first, "decided")
        self.assertEqual([(e["task"], e["detail"]) for e in decided], [(did, 'A "Migrate first" (operator via cli)')])
        second = self.events("record")
        self.assertEqual(self.named(second, "decision-repaired") + self.named(second, "decided"), [])
        self.assertEqual(len(self.rows(did)), 1)

    def test_the_next_decide_finishes_a_recorded_answer_whose_state_failed_and_tells_its_caller_who_won(self):
        did, _ = self.decision()
        tg, fail = self.tg_that_fails("done")
        open(fail, "w").close()
        self.decide(did, "--choice", "A", tg=tg)
        os.remove(fail)
        out = self.decide(did, "--choice", "B", expect=3)
        self.assertEqual(out["winner"]["choice"], "A")
        self.assertEqual(self.status(did), "done")  # the call that found the row without its state finished it
        self.assertEqual(self.named(self.events("record"), "decision-repaired"), [])

    # --- pick-up by record

    def test_record_prints_each_answer_once(self):
        did, _ = self.decision()
        note = self.file("n.txt", "soon")
        self.decide(did, "--choice", "B", "--note-file", note)
        first = self.events("record")
        (line,) = self.named(first, "decided")
        self.assertEqual((line["task"], line["detail"]), (did, 'B "Ship first" (operator via cli)'))
        self.assertEqual(self.named(self.events("record"), "decided"), [])
        self.assertEqual(self.meta(did)["decided_seen"], self.rows(did)[0]["id"])

    def test_a_decision_closed_with_no_answer_row_is_reported_once(self):
        did, _ = self.decision()
        self.tg("done", str(did))
        first = self.named(self.events("record"), "decision-closed-unanswered")
        self.assertEqual([e["task"] for e in first], [did])
        self.assertEqual(self.named(self.events("record"), "decision-closed-unanswered"), [])

    def test_a_legacy_decision_without_options_closed_by_tg_done_is_not_reported(self):
        legacy = self.tg("add", "Old style", "--type", "decision", "--meta", "decider=operator")["id"]
        self.tg("done", str(legacy))
        self.assertEqual(self.named(self.events("record"), "decision-closed-unanswered"), [])

    # --- the deadline default

    def test_a_past_deadline_applies_the_default_for_any_operator_decision_and_a_late_answer_gets_exit_5(self):
        did, (task,) = self.decision(due=self.past())
        events = self.events("record")
        (line,) = self.named(events, "decision-defaulted")
        self.assertIn("applied the default B", line["detail"])
        (row,) = self.rows(did)
        self.assertEqual((row["status"], row["author"]), ("DEFAULTED", "run.py"))
        self.assertEqual((self.status(did), self.meta(did)["decided_by"], self.meta(did)["decided_choice"]), ("done", "run.py", "B"))
        self.assertIn(task, self.ready())
        self.assertEqual(self.named(events, "decided"), [])  # this drain printed it already
        self.assertEqual(self.named(self.events("record"), "decision-defaulted"), [])
        late = self.decide(did, "--choice", "A", expect=5)
        self.assertEqual((late["state"], late["winner"]["choice"], late["winner"]["via"]), ("defaulted", "B", "default"))
        self.assertEqual(len(self.rows(did)), 1)

    def test_the_default_waits_for_its_deadline_and_hold_never_applies(self):
        future = self.decision(due=self.past(-5))[0]
        hold = self.decision("Held?", default="hold", due=self.past())[0]
        undated = self.decision("Undated?")[0]
        self.assertEqual(self.named(self.events("record"), "decision-defaulted"), [])
        for did in (future, hold, undated):
            self.assertEqual((self.rows(did), self.status(did)), ([], "open"))
        refused = self.decide(future, "--default", "--by", "run.py", expect=2)
        self.assertIn("deadline", refused["message"])

    def test_a_decide_by_day_that_passed_counts_as_the_deadline(self):
        did, _ = self.decision(decide_by="2020-01-02")
        self.assertEqual([e["task"] for e in self.named(self.events("record"), "decision-defaulted")], [did])

    def test_a_default_that_is_not_an_option_key_is_warned_and_not_applied(self):
        did, _ = self.decision(default="Z", due=self.past())
        events = self.events("record")
        self.assertEqual(self.named(events, "decision-defaulted"), [])
        self.assertIn("not an option key", self.named(events, "warn")[0]["detail"])

    def test_an_approval_default_goes_through_decide_and_files_a_row(self):
        stage = self.tg("add", "Stage", "--meta", "scope=src/", "verify=make test", "estimate=1")["id"]
        self.tg("start", str(stage))
        self.tg("done", str(stage))
        did = self.tg("add", "Approve spec", "--type", "decision", "--depends", str(stage), "--meta", "decider=manager",
                      f"approval_for={stage}", 'approval_stage="spec"', 'approval_level="manager"', 'approval_state="open"',
                      'on_timeout="approve"', 'default="approve"', f"due_at={json.dumps(self.past())}")["id"]
        events = self.events("record")
        self.assertEqual([e["task"] for e in self.named(events, "approval-due")], [did])
        (row,) = self.rows(did)
        self.assertEqual((row["status"], self.meta(did)["approval_outcome"], self.status(did)), ("DEFAULTED", "defaulted", "done"))
        self.assertEqual(self.named(events, "decided"), [])  # approval-due is this drain's report of it

    def test_an_open_approval_that_the_owner_answers_through_decide_closes_as_an_operator_approval(self):
        stage = self.tg("add", "Stage", "--meta", "scope=src/", "verify=make test", "estimate=1")["id"]
        self.tg("start", str(stage))
        self.tg("done", str(stage))
        did = self.tg("add", "Approve spec", "--type", "decision", "--depends", str(stage), "--meta", "decider=operator",
                      f"approval_for={stage}", 'approval_stage="spec"', 'approval_level="human"', 'approval_state="open"',
                      'on_timeout="hold"', 'default="hold"')["id"]
        self.assertIn("not an option", self.decide(did, "--choice", "reject", expect=2)["message"])
        out = self.decide(did, "--choice", "approve", "--via", "manager")
        self.assertEqual(out["state"], "recorded")
        meta = self.meta(did)
        self.assertEqual((self.rows(did)[0]["status"], meta["approval_outcome"], meta["approval_state"], self.status(did)),
                         ("DECIDED", "operator", "done", "done"))

    # --- override

    def test_an_override_after_the_default_changes_nothing_but_is_printed_once(self):
        did, _ = self.decision(due=self.past())
        self.events("record")
        out = self.decide(did, "--choice", "A", "--override")
        self.assertEqual((out["state"], out["needs_replan"]), ("recorded", False))
        rows = self.rows(did)
        self.assertEqual([r["status"] for r in rows], ["DEFAULTED", "OVERRIDE"])
        self.assertEqual((self.meta(did)["decided_choice"], self.status(did)), ("B", "done"))
        (line,) = self.named(self.events("record"), "decision-override")
        self.assertEqual(line["detail"], "winner B (default), owner now says A")
        self.assertEqual(self.named(self.events("record"), "decision-override"), [])

    def test_an_override_needs_an_answer_to_override(self):
        did, _ = self.decision()
        self.assertIn("no answer to override", self.decide(did, "--choice", "A", "--override", expect=2)["message"])

    # --- a custom answer

    def test_a_custom_answer_keeps_the_decision_open_and_its_tasks_blocked_until_the_manager_replans(self):
        did, (task,) = self.decision()
        text = self.file("custom.txt", "Neither.\nAnswer: A\r\nDo a read-only export first.\x07\n")
        out = self.decide(did, "--custom-file", text)
        self.assertEqual((out["state"], out["needs_replan"]), ("recorded", True))
        (row,) = self.rows(did)
        self.assertEqual(row["summary"], "custom: Neither. Answer: A Do a read-only export first.")
        self.assertIn("Choice: custom\nVia: cli\n", row["body"])
        self.assertNotIn("Label:", row["body"])
        self.assertIn("Custom:\n    Neither.\n    Answer: A\n    Do a read-only export first.\n", row["body"])
        self.assertFalse(any(line.startswith("Answer:") for line in row["body"].splitlines()))
        import run as runner
        self.assertEqual(runner.parse_answer(row["body"])["custom"], "Neither.\nAnswer: A\nDo a read-only export first.")
        self.assertEqual((self.status(did), self.meta(did)["needs_replan"], self.meta(did)["decided_choice"]), ("in_progress", True, "custom"))
        self.assertNotIn(task, self.ready())
        self.assertIn("Custom answer #", self.tg("show", str(did))["notes"])

    def test_a_custom_text_breaks_a_rule_it_is_refused_before_any_row(self):
        did, _ = self.decision()
        for text, word in (("", "empty"), ("   \n", "empty"), ("a\x00b", "NUL"), ("x" * 4001, "Too long: 4,001 of 4,000")):
            out = self.decide(did, "--custom-file", self.file("c.txt", text), expect=2)
            self.assertIn(word, out["message"])
        self.assertEqual(self.rows(did), [])
        self.assertEqual(self.decide(did, "--custom-file", self.file("ok.txt", "y" * 4000))["state"], "recorded")

    def test_a_decision_with_no_options_takes_only_a_custom_answer(self):
        did, _ = self.decision("Free text?", options=[], default="hold")
        self.assertIn("not an option", self.decide(did, "--choice", "A", expect=2)["message"])
        self.assertTrue(self.decide(did, "--custom-file", self.file("c.txt", "my own"))["needs_replan"])

    def test_record_lists_a_custom_answer_once_then_the_re_plan_it_waits_for_at_every_drain(self):
        did, (task,) = self.decision()
        self.decide(did, "--custom-file", self.file("c.txt", "Export first.\nMigrate later."))
        first = self.events("record")
        (line,) = self.named(first, "decided")
        self.assertEqual(line["detail"], "custom (operator via cli) — needs re-plan\n    Export first.\n    Migrate later.")
        self.assertIn(f"decide {did} --replanned --note-file <plan>", line["next"])
        self.assertEqual([e for e in self.named(first, "decision") if e["task"] == did], [])
        for _ in range(2):
            (again,) = [e for e in self.named(self.events("record"), "decision") if e["task"] == did]
            self.assertRegex(again["detail"], rf"^needs re-plan since .*; blocks #{task}$")
        self.assertEqual(self.named(self.events("record"), "decided"), [])

    def test_a_worker_cannot_file_the_re_plan_and_the_managers_session_can(self):
        did, (task,) = self.decision()
        self.decide(did, "--custom-file", self.file("c.txt", "Export first."))
        plan = self.file("plan.md", "Task 7 now exports read-only.\n")
        self.assertIn("Manager's own session", self.decide(did, "--replanned", "--note-file", plan, "--via", "manager", expect=2)["message"])
        worker = dict(self.env, CLAUDE_CODE_SESSION_ID="worker-1")
        self.manager_session("mgr-1")
        self.assertIn("Manager's own session", self.decide(did, "--replanned", "--note-file", plan, expect=2, env=worker)["message"])
        self.assertEqual((self.status(did), self.rows(did, "decision")[-1]["status"]), ("in_progress", "DECIDED"))
        env = self.manager_session("mgr-1")
        self.assertIn("needs --note-file", self.decide(did, "--replanned", expect=2, env=env)["message"])
        out = self.decide(did, "--replanned", "--note-file", plan, "--via", "manager", env=env)
        self.assertEqual((out["state"], out["delivery"]), ("recorded", "none"))
        self.assertEqual([r["status"] for r in self.rows(did)], ["DECIDED", "REPLANNED"])
        self.assertEqual(self.rows(did)[1]["author"], "manager")
        meta, node = self.meta(did), self.tg("show", str(did))
        self.assertNotIn("needs_replan", meta)
        self.assertEqual((node["status"], meta["replanned_row"]), ("done", out["row"]))
        self.assertIn("Re-planned #", node["notes"])
        self.assertIn(task, self.ready())
        self.assertIn("waits for no re-plan", self.decide(did, "--replanned", "--note-file", plan, expect=2, env=env)["message"])

    def test_the_replan_prints_decision_replanned_once_and_record_does_not_repeat_it(self):
        did, _ = self.decision()
        self.decide(did, "--custom-file", self.file("c.txt", "Export first."))
        self.events("record")
        env = self.manager_session("mgr-1")
        out = self.run_cmd("decide", str(did), "--replanned", "--note-file", self.file("p.md", "plan"), "--via", "manager", env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertRegex(out.stdout, rf"(?m)^decision-replanned #{did}: ")
        self.assertEqual(self.named(self.events("record"), "decision-replanned"), [])

    def test_a_replan_whose_state_failed_is_repaired_by_record_and_printed_once(self):
        did, (task,) = self.decision()
        self.decide(did, "--custom-file", self.file("c.txt", "Export first."))
        self.events("record")
        env = self.manager_session("mgr-1")
        tg, fail = self.tg_that_fails("done")
        open(fail, "w").close()
        self.decide(did, "--replanned", "--note-file", self.file("p.md", "plan"), "--via", "manager", env=env, tg=tg)
        os.remove(fail)
        self.assertEqual((self.status(did), [r["status"] for r in self.rows(did)]), ("in_progress", ["DECIDED", "REPLANNED"]))
        events = self.events("record")
        self.assertEqual([e["task"] for e in self.named(events, "decision-repaired")], [did])
        self.assertEqual([e["task"] for e in self.named(events, "decision-replanned")], [did])
        self.assertEqual((self.status(did), task in self.ready()), ("done", True))
        self.assertEqual(self.named(self.events("record"), "decision-replanned"), [])

    def test_no_default_applies_after_a_custom_answer(self):
        did, (task,) = self.decision(due=self.past())
        self.decide(did, "--custom-file", self.file("c.txt", "Neither."))
        self.assertEqual(self.named(self.events("record"), "decision-defaulted"), [])
        self.assertEqual([r["status"] for r in self.rows(did)], ["DECIDED"])
        late = self.decide(did, "--choice", "A", expect=3)
        self.assertEqual(late["winner"]["choice"], "custom")
        self.assertEqual(late["winner"]["custom"], "Neither.")

    def test_a_second_answer_after_a_custom_one_is_an_override_that_the_replan_reads(self):
        did, _ = self.decision()
        self.decide(did, "--custom-file", self.file("c.txt", "Neither."))
        out = self.decide(did, "--choice", "A", "--override")
        self.assertTrue(out["needs_replan"])
        self.assertEqual((self.status(did), [r["status"] for r in self.rows(did)]), ("in_progress", ["DECIDED", "OVERRIDE"]))
        events = self.events("record")
        self.assertEqual(len(self.named(events, "decided")), 1)
        (line,) = self.named(events, "decision-override")
        self.assertEqual(line["detail"], "winner custom (operator via cli), owner now says A")

    def test_a_crash_after_the_custom_row_is_repaired_into_the_re_plan_state(self):
        did, (task,) = self.decision()
        tg, fail = self.tg_that_fails("start")
        open(fail, "w").close()
        self.decide(did, "--custom-file", self.file("c.txt", "Neither."), tg=tg)
        os.remove(fail)
        self.assertEqual(self.status(did), "open")
        self.assertNotIn(task, self.ready())
        events = self.events("record")
        self.assertEqual([e["task"] for e in self.named(events, "decision-repaired")], [did])
        self.assertEqual((self.status(did), self.meta(did)["needs_replan"]), ("in_progress", True))
        self.assertEqual(len(self.named(events, "decided")), 1)

    # --- the answer pasted to a worker

    def test_answer_decision_pastes_the_choice_with_its_label_and_note_not_the_whole_notes(self):
        import run as runner
        did, _ = self.decision()
        self.tg("edit", str(did), "--notes", "Long background that a worker does not need.")
        self.decide(did, "--choice", "A", "--note-file", self.file("n.txt", "By Wednesday."))
        rows = self.tg("result", "ls", str(did))
        run = type("Run", (), {"results_for": lambda self, i: rows})()
        self.assertEqual(runner.decision_answer_text(run, self.tg("show", str(did))), "A: Migrate first\nBy Wednesday.")


class ModelFixesTest(Base):
    """One test for each break that the TLC model of the decision lifecycle found (model/decision/NOTES.md): the path of its
    counterexample, run against run.py."""

    def test_answer_decision_pastes_the_winning_row_when_the_meta_has_not_been_written_yet(self):
        # AnswerIsWinner: the row exists and record printed `decided`, but step 6 never ran (the meta write failed)
        task, ask = self.worker_with_ask()
        did = self.tg("add", "Which endpoint?", "--type", "decision", "--meta", "decider=operator", f"ask={ask}", "options=" + json.dumps(OPTIONS),
                      "recommended=\"A\"", "default=\"B\"", "long_term=\"A, because\"", "--blocks", str(task))["id"]
        self.tg("edit", str(did), "--notes", "Old background notes.")
        tg, fail = self.tg_that_fails("edit")
        open(fail, "w").close()
        self.decide(did, "--choice", "A", "--note-file", self.file("n.txt", "By Wednesday."), tg=tg)
        os.remove(fail)
        self.assertNotIn("decided_choice", self.meta(did))
        self.assertEqual(self.status(did), "open")
        out = self.run_cmd("--json", "answer", str(task), "--ask", str(ask), "--decision", str(did))
        self.assertEqual(out.returncode, 0, out.stderr)
        (answer,) = [r for r in self.tg("result", "ls", str(task)) if r["kind"] == "answer"]
        self.assertIn("Answer: A: Migrate first\nBy Wednesday.\n", answer["body"])
        self.assertNotIn("Old background", answer["body"])

    def test_answer_decision_waits_for_the_replan_of_a_custom_answer_and_then_pastes_both(self):
        task, ask = self.worker_with_ask()
        did = self.tg("add", "Which endpoint?", "--type", "decision", "--meta", "decider=operator", f"ask={ask}", "options=" + json.dumps(OPTIONS),
                      "recommended=\"A\"", "default=\"B\"", "long_term=\"A, because\"", "--blocks", str(task))["id"]
        self.decide(did, "--custom-file", self.file("c.txt", "Neither."))
        out = self.run_cmd("answer", str(task), "--ask", str(ask), "--decision", str(did))
        self.assertEqual(out.returncode, 2)
        self.assertIn("waits for your re-plan", out.stderr)
        self.decide(did, "--replanned", "--note-file", self.file("p.md", "Export first."), env=self.manager_session())
        self.ok_answer(task, ask, did)
        (answer,) = [r for r in self.tg("result", "ls", str(task)) if r["kind"] == "answer"]
        self.assertIn("Answer: Neither.\n\nPlan: Export first.", answer["body"])

    def ok_answer(self, task, ask, did):
        out = self.run_cmd("--json", "answer", str(task), "--ask", str(ask), "--decision", str(did))
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_a_bare_done_between_the_row_and_the_start_of_a_custom_answer_stays_done(self):
        # ClosedStaysClosed: a plain `tg start` would set in_progress on the decision again and block its task
        did, (task,) = self.decision()
        tg = self.tg_that_closes_before("start")
        out = self.decide(did, "--custom-file", self.file("c.txt", "Neither."), tg=tg)
        self.assertEqual(out["state"], "recorded")
        self.assertEqual(self.status(did), "done")
        self.assertIn(task, self.ready())
        self.assertEqual(len(self.rows(did)), 1)
        self.assertEqual(self.named(self.events("record"), "decision-repaired"), [])
        self.assertEqual(self.status(did), "done")

    def test_a_custom_answer_whose_meta_failed_is_repaired_by_another_caller_without_tg_done(self):
        # CustomKeepsBlocked: the page's call dies after the row; the Manager's call finds a winner with the node open
        did, (task,) = self.decision()
        tg, fail = self.tg_that_fails("edit")
        open(fail, "w").close()
        self.decide(did, "--custom-file", self.file("c.txt", "Neither."), tg=tg)
        os.remove(fail)
        self.assertEqual((self.status(did), "needs_replan" in self.meta(did)), ("open", False))
        late = self.decide(did, "--choice", "A", "--via", "manager", expect=3)
        self.assertEqual(late["winner"]["choice"], "custom")
        self.assertEqual((self.status(did), self.meta(did)["needs_replan"]), ("in_progress", True))
        self.assertNotIn(task, self.ready())
        self.assertEqual(self.meta(did)["decided_row"], late["winner"]["row"])

    def test_record_repairs_a_custom_row_by_its_kind_and_never_closes_it(self):
        did, (task,) = self.decision()
        tg, fail = self.tg_that_fails("edit")
        open(fail, "w").close()
        self.decide(did, "--custom-file", self.file("c.txt", "Neither."), tg=tg)
        os.remove(fail)
        for _ in range(2):
            self.events("record")
            self.assertEqual((self.status(did), self.meta(did).get("needs_replan")), ("in_progress", True))
            self.assertNotIn(task, self.ready())

    def test_a_replan_cut_short_before_its_meta_is_finished_by_record_and_by_a_second_call(self):
        # ReplanRepairing (T22, T7c)
        did, (task,) = self.decision()
        self.decide(did, "--custom-file", self.file("c.txt", "Neither."))
        env = self.manager_session("mgr-1")
        tg, fail = self.tg_that_fails("edit")
        open(fail, "w").close()
        self.decide(did, "--replanned", "--note-file", self.file("p.md", "plan"), "--via", "manager", env=env, tg=tg)
        os.remove(fail)
        self.assertEqual([r["status"] for r in self.rows(did)], ["DECIDED", "REPLANNED"])
        self.assertEqual((self.status(did), self.meta(did).get("needs_replan")), ("in_progress", True))
        self.assertNotIn(task, self.ready())
        events = self.events("record")
        self.assertEqual([e["task"] for e in self.named(events, "decision-repaired")], [did])
        self.assertEqual((self.status(did), "needs_replan" in self.meta(did)), ("done", False))
        self.assertIn(task, self.ready())

    def test_a_second_replanned_call_completes_a_cut_short_replan_and_says_it_was_filed_already(self):
        did, (task,) = self.decision()
        self.decide(did, "--custom-file", self.file("c.txt", "Neither."))
        env = self.manager_session("mgr-1")
        tg, fail = self.tg_that_fails("done")
        open(fail, "w").close()
        self.decide(did, "--replanned", "--note-file", self.file("p.md", "plan"), "--via", "manager", env=env, tg=tg)
        os.remove(fail)
        self.assertEqual(self.status(did), "in_progress")
        out = self.decide(did, "--replanned", "--note-file", self.file("p2.md", "plan again"), "--via", "manager", env=env, expect=2)
        self.assertIn("re-planned already", out["message"])
        self.assertEqual((self.status(did), len(self.rows(did))), ("done", 2))
        self.assertIn(task, self.ready())

    def test_replanned_is_refused_after_an_override_of_an_option_winner_and_a_second_time(self):
        # ReplannedOnlyAfterCustom
        did, (task,) = self.decision()
        self.decide(did, "--choice", "A", "--via", "manager")
        self.decide(did, "--choice", "B", "--override")
        env = self.manager_session("mgr-1")
        plan = self.file("p.md", "plan")
        out = self.decide(did, "--replanned", "--note-file", plan, "--via", "manager", env=env, expect=2)
        self.assertIn("no custom answer won", out["message"])
        self.assertIn("editing the tasks", out["message"])
        self.assertEqual([r["status"] for r in self.rows(did)], ["DECIDED", "OVERRIDE"])
        other, _ = self.decision("Second?")
        self.decide(other, "--custom-file", self.file("c.txt", "Neither."))
        self.assertEqual(self.decide(other, "--replanned", "--note-file", plan, "--via", "manager", env=env)["state"], "recorded")
        again = self.decide(other, "--replanned", "--note-file", plan, "--via", "manager", env=env, expect=2)
        self.assertIn("re-planned already", again["message"])
        self.assertEqual([r["status"] for r in self.rows(other)], ["DECIDED", "REPLANNED"])

    def test_replanned_needs_the_custom_answer_to_be_recorded_as_waiting(self):
        did, _ = self.decision()
        self.decide(did, "--custom-file", self.file("c.txt", "Neither."))
        self.tg("edit", str(did), "--unset-meta", "needs_replan")
        self.tg("done", str(did))  # closed by hand
        out = self.decide(did, "--replanned", "--note-file", self.file("p.md", "plan"), "--via", "manager", env=self.manager_session(), expect=2)
        self.assertIn("waits for no re-plan", out["message"])
        self.assertEqual([r["status"] for r in self.rows(did)], ["DECIDED"])


class ReviewFixesTest(Base):
    """The findings of the review of PR 182 that change run.py."""

    def legacy(self, title="Keep the old API?", default="keep it", due="2020-01-02", **meta):
        """A decision as 0.34 wrote it: no options, no due_at, a free-text default, and a date from `--due`."""
        task = self.tg("add", f"Waits for {title}", "--meta", "scope=src/", "verify=make test", "estimate=1")["id"]
        did = self.tg("add", title, "--type", "decision", "--due", due, "--meta", "decider=operator", f"default={json.dumps(default)}",
                      *[f"{k}={json.dumps(v)}" for k, v in meta.items()], "--blocks", str(task))["id"]
        return did, task

    def test_an_old_decision_with_a_free_text_default_is_not_defaulted_and_warned_about_once(self):
        did, task = self.legacy()
        first = self.events("record")
        self.assertEqual(self.named(first, "decision-defaulted"), [])
        (warn,) = [e for e in self.named(first, "warn") if e["task"] == did]
        self.assertIn("free-text default", warn["detail"])
        self.assertIn("tg edit --notes", warn["detail"])
        self.assertEqual((self.rows(did), self.status(did), self.meta(did)["legacy_default_warned"]), ([], "open", True))
        self.assertNotIn(task, self.ready())
        again = self.events("record")
        self.assertEqual([e for e in self.named(again, "warn") if e["task"] == did], [])
        self.assertEqual(self.status(did), "open")

    def test_an_old_decision_before_its_deadline_is_not_warned_and_one_closed_the_old_way_still_closes(self):
        early, _ = self.legacy("Not due yet", due="2999-01-01")
        closed, task = self.legacy("Closed by hand", default="x")
        self.tg("edit", str(closed), "--notes", "Keep it.")
        self.tg("done", str(closed))
        events = self.events("record")
        self.assertEqual([e for e in self.named(events, "warn") if e["task"] in (early, closed)], [])
        self.assertNotIn("legacy_default_warned", self.meta(early))
        self.assertIn(task, self.ready())
        self.assertEqual(self.named(events, "decision-closed-unanswered"), [])

    def test_a_decision_with_options_or_a_due_at_still_takes_its_default(self):
        did, task = self.legacy("With a due_at", default="keep it", due_at=self.past())
        self.assertEqual([e["task"] for e in self.named(self.events("record"), "decision-defaulted")], [did])
        self.assertEqual(self.meta(did)["decided_choice"], "keep it")
        self.assertNotIn("legacy_default_warned", self.meta(did))

    def test_an_approval_takes_no_custom_answer_through_decide(self):
        stage = self.tg("add", "Stage", "--meta", "scope=src/", "verify=make test", "estimate=1")["id"]
        self.tg("start", str(stage))
        self.tg("done", str(stage))
        did = self.tg("add", "Approve spec", "--type", "decision", "--depends", str(stage), "--meta", "decider=operator",
                      f"approval_for={stage}", 'approval_stage="spec"', 'approval_level="human"', 'approval_state="open"',
                      'on_timeout="hold"', 'default="hold"')["id"]
        out = self.decide(did, "--custom-file", self.file("c.txt", "mine"), expect=2)
        self.assertIn("takes no custom answer", out["message"])
        self.assertEqual((self.rows(did), self.status(did)), ([], "open"))
        self.assertEqual(self.decide(did, "--choice", "approve")["state"], "recorded")

    def test_a_lock_timeout_in_the_default_warns_and_the_drain_goes_on(self):
        stuck, _ = self.decision("Held by someone", due=self.past())
        free, (free_task,) = self.decision("Free", due=self.past())
        holder = subprocess.Popen([sys.executable, "-c", "import fcntl,os,sys,time\n"
                                   "p=sys.argv[1]; os.makedirs(os.path.dirname(p), exist_ok=True)\n"
                                   "fh=open(p,'a+'); fcntl.flock(fh, fcntl.LOCK_EX); print('locked', flush=True); time.sleep(8)",
                                   os.path.join(self.root, ".agentic-team", "locks", f"decision-{stuck}.lock")], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "locked")
            events = self.events("record", env=dict(self.env, AGENTIC_TEAM_LOCK_SECONDS="0.5"))
        finally:
            holder.kill()
            holder.wait()
            holder.stdout.close()
        self.assertEqual([e["task"] for e in self.named(events, "decision-defaulted")], [free])
        (warn,) = [e for e in self.named(events, "warn") if e["task"] == stuck]
        self.assertIn("the default could not be applied", warn["detail"])
        self.assertEqual((self.rows(stuck), self.status(stuck)), ([], "open"))
        self.assertIn(free_task, self.ready())

    def test_a_lock_timeout_in_an_approval_default_warns_and_the_drain_goes_on(self):
        stage = self.tg("add", "Stage", "--meta", "scope=src/", "verify=make test", "estimate=1")["id"]
        self.tg("start", str(stage))
        self.tg("done", str(stage))
        did = self.tg("add", "Approve spec", "--type", "decision", "--depends", str(stage), "--meta", "decider=manager",
                      f"approval_for={stage}", 'approval_stage="spec"', 'approval_level="manager"', 'approval_state="open"',
                      'on_timeout="approve"', 'default="approve"', f"due_at={json.dumps(self.past())}")["id"]
        holder = subprocess.Popen([sys.executable, "-c", "import fcntl,os,sys,time\n"
                                   "p=sys.argv[1]; os.makedirs(os.path.dirname(p), exist_ok=True)\n"
                                   "fh=open(p,'a+'); fcntl.flock(fh, fcntl.LOCK_EX); print('locked', flush=True); time.sleep(8)",
                                   os.path.join(self.root, ".agentic-team", "locks", f"decision-{did}.lock")], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "locked")
            events = self.events("record", env=dict(self.env, AGENTIC_TEAM_LOCK_SECONDS="0.5"))
        finally:
            holder.kill()
            holder.wait()
            holder.stdout.close()
        self.assertIn("could not be applied", [e for e in self.named(events, "warn") if e["task"] == did][0]["detail"])
        self.assertEqual(self.named(events, "approval-due"), [])
        self.assertEqual(self.status(did), "open")


class ModelTableTest(unittest.TestCase):
    """The transition table of the spec (7.4), the model's notes and the model's action names agree. No TLC is run here."""

    def read(self, *parts):
        with open(os.path.join(PLUGIN, *parts), encoding="utf-8") as fh:
            return fh.read()

    def test_the_spec_table_has_the_rows_of_the_model_and_the_model_has_the_actions_of_its_notes(self):
        import re
        spec = self.read("docs", "design", "session-view-and-decisions.md")
        rows = re.findall(r"(?m)^\| (T\d+[a-z]?) \|", spec)
        wanted = [f"T{n}" for n in range(1, 22)] + ["T7b", "T7c", "T22"]
        self.assertEqual(sorted(rows), sorted(wanted))
        notes, model = self.read("model", "decision", "NOTES.md"), self.read("model", "decision", "Decision.tla")
        cited = set(re.findall(r"\bT\d+[a-z]?\b", notes))
        self.assertLessEqual(cited, set(wanted))
        self.assertTrue({"T7b", "T7c"} <= cited)
        actions = re.findall(r"(?m)^\| `([A-Za-z]+)(?:\([^`]*\))?`", notes.split("## Actions")[1].split("## Rules")[0])
        self.assertGreaterEqual(len(actions), 15)
        for name in actions:
            self.assertRegex(model, rf"(?m)^{name}(?:\(.*?\))? ==", name)
        for rule in re.findall(r"(?m)^\| `([A-Za-z]+)` \| (?:safety|action|liveness)", notes):
            self.assertRegex(model, rf"(?m)^{rule} ==", rule)
            self.assertIn(f"`{rule}`", spec, rule)  # section 7.6 names every rule of the model


if __name__ == "__main__":
    unittest.main()
