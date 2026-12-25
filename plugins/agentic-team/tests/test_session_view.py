"""Tests for the session view: the provider registration, `run.py session --json` (the status of each session, the
transcript tail, the redaction, the Manager's own session left out), the tail reader, and the structured fields that
`add` asks of an operator decision.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)

Each test builds a temporary git repository, a temporary Taskgraph database and a temporary HOME, and runs run.py and the
real tg.py against them. A fake `claude` lists the sessions that a test writes. Nothing here starts a Claude session or
reaches the network.
"""

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import unittest.mock

os.environ.setdefault("AGENTIC_TEAM_TEST_EFFECT_CHECK", "1")  # run.py: a plain `sh` that changes state while writes are queued raises
HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
RUN = os.path.join(PLUGIN, "scripts", "launch.py")
TG = os.path.join(os.path.dirname(PLUGIN), "taskgraph", "skills", "taskgraph", "scripts", "tg.py")
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))

import transcript_tail as tt  # noqa: E402

with open(os.path.join(PLUGIN, ".claude-plugin", "plugin.json")) as fh:
    VERSION = json.load(fh)["version"]
FAKE_CLAUDE = ("#!/bin/sh\necho \"$@\" >> \"$FAKE_CLAUDE_LOG\"\n"
               "if [ \"$1\" = agents ]; then cat \"$FAKE_CLAUDE_AGENTS\" 2>/dev/null || echo '[]'; fi\nexit 0\n")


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
            fh.write(".claude/worktrees/\n.agentic-team/\n.agentic-team.toml\n.env*\n")
        with open(os.path.join(self.bin, "claude"), "w") as fh:
            fh.write(FAKE_CLAUDE)
        os.chmod(os.path.join(self.bin, "claude"), 0o755)
        self.agents_file, self.claude_log = os.path.join(self.dir, "agents.json"), os.path.join(self.dir, "claude.log")
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("TASKGRAPH_TG", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_SESSION_ID",
                                 "TASKGRAPH_PROVIDERS", "TASKGRAPH_CONFIG")}
        self.env.update({"HOME": self.home, "TASKGRAPH_DB": os.path.join(self.dir, "tasks.db"), "FAKE_CLAUDE_AGENTS": self.agents_file,
                         "FAKE_CLAUDE_LOG": self.claude_log, "PATH": self.bin + os.pathsep + os.environ.get("PATH", "")})
        self.providers = os.path.join(self.home, ".taskgraph", "providers")
        self.config()

    def config(self, extra=""):
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write('[taskgraph]\nproject = "demo"\n[sessions]\ntimezone = "UTC"\n' + textwrap.dedent(extra))

    def tg(self, *args, stdin=None):
        out = subprocess.run([sys.executable, TG, "--project", "demo", "--json", *args], capture_output=True, text=True, env=self.env,
                             input=stdin)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def run_cmd(self, *args, input=None, env=None):
        return subprocess.run([sys.executable, RUN, "--root", self.root, "--tg", TG, *args], capture_output=True, text=True,
                              cwd=self.dir, env=env or self.env, input=input)

    def ok(self, *args, **kw):
        out = self.run_cmd(*args, **kw)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out

    def agents(self, *rows):
        with open(self.agents_file, "w") as fh:
            json.dump(list(rows), fh)

    def wt(self, task=1):
        return os.path.join(self.root, ".claude", "worktrees", f"task-{task}")

    def row(self, task=1, attempt=1, **fields):
        return {"id": f"sess-task-{task}-{attempt}", "name": f"task-{task}-{attempt}", "cwd": self.wt(task), "status": "busy",
                "state": "working", **fields}

    def entry(self, task=1, attempt=1, kind="task", **fields):
        if kind == "verify":
            return {"id": f"sess-verify-{task}-{attempt}", "kind": "verify", "attempt": attempt, "name": f"verify-{task}-{attempt}",
                    "worktree": f"verify-{task}-{attempt}", "model": "opus", **fields}
        return {"id": f"sess-task-{task}-{attempt}", "kind": "task", "attempt": attempt, "name": f"task-{task}-{attempt}",
                "worktree": f"task-{task}", "model": "sonnet", **fields}

    def started(self, *entries, attempt=1):
        """A task in progress at `attempt`, with these `sessions` entries (default: its worker)."""
        tid = self.tg("add", "Work", "--meta", "scope=src/", "verify=make test", "estimate=1", f"attempt={attempt}")["id"]
        self.tg("start", str(tid))
        self.tg("edit", str(tid), "--meta", "sessions=" + json.dumps(list(entries) or [self.entry(tid, attempt)]))
        return tid

    def transcript(self, sid, records, worktree=None, age=None):
        folder = os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", worktree or self.wt()))
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, sid + ".jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for record in records:
                fh.write((record if isinstance(record, str) else json.dumps(record, ensure_ascii=False)) + "\n")
        if age is not None:
            old = time.time() - age
            os.utime(path, (old, old))
        return path

    def session(self, tasks, env=None, **request):
        out = self.ok("session", "--json", input=json.dumps({"version": 1, "tasks": tasks, **request}), env=env)
        return json.loads(out.stdout)

    def sessions_of(self, tid, **request):
        return self.session([tid], **request)["tasks"][str(tid)]["sessions"]

    def status_of(self, tid=1, sid=None):
        found = self.sessions_of(tid)
        return next(s for s in found if sid is None or s["id"] == sid)["status"]


def text(content, kind="assistant", **extra):
    return {"type": kind, "timestamp": "2026-12-02T08:10:40Z", "message": {"role": kind, "content": content}, **extra}


class ProofTest(Base):
    """The `proof` object of a worker session: the Proof lines of the newest worker report of its attempt."""

    REPORT = ("Task: 1\nStatus: PASS\nSummary: s\nProof:\n"
              "- test: `tests/test_quota.py::test_over_limit_refused`: red at base (AssertionError: 200 != 429), green at head\n"
              "- shot: `/abs/project/.agentic-team/proof/task-1-1/limit-banner.png`: the banner shows Quota reached\n"
              "- url: https://ci.example/runs/9: green, key sk-ant-api03-abcdefghijklmnop\n"
              "Files: a.py\n")

    def report(self, tid, body, status="PASS", by="worker", kind="task", attempt=1):
        self.tg("result", "add", str(tid), "--kind", kind, "--attempt", str(attempt), "--by", by, "--status", status, "--body-file", "-", stdin=body)

    def test_a_worker_session_carries_the_proof_of_its_newest_report(self):
        tid = self.started()
        self.agents(self.row(status="idle", state="done"))
        self.report(tid, self.REPORT)
        (s,) = self.sessions_of(tid)
        self.assertEqual(s["proof"]["status"], "PASS")
        self.assertIsInstance(s["proof"]["row"], int)
        self.assertEqual(s["proof"]["items"], [
            {"kind": "test", "text": "red at base (AssertionError: 200 != 429), green at head",
             "ref": "tests/test_quota.py::test_over_limit_refused"},
            {"kind": "shot", "text": "the banner shows Quota reached", "ref": "/abs/project/.agentic-team/proof/task-1-1/limit-banner.png"},
            {"kind": "url", "text": "green, key [redacted:anthropic-key]", "ref": "https://ci.example/runs/9"}])

    def test_the_newest_report_wins_and_a_text_is_cut_to_max_chars(self):
        tid = self.started()
        self.agents(self.row(status="idle", state="done"))
        self.report(tid, "Status: ISSUES\nProof:\n- cli: `old`: first\n", status="ISSUES")
        self.report(tid, "Status: PASS\nProof:\n- cli: `new`: " + "x" * 200 + "\n")
        (s,) = self.sessions_of(tid, max_chars=50)
        (item,) = s["proof"]["items"]
        self.assertEqual((item["ref"], len(item["text"])), ("new", 50))

    def test_at_most_three_items_and_a_ref_is_never_cut(self):
        tid = self.started()
        self.agents(self.row(status="idle", state="done"))
        long_url = "https://ci.example/" + "a" * 120
        lines = "".join(f"- cli: `c{n}`: ok\n" for n in range(5))
        self.report(tid, f"Status: PASS\nProof:\n- url: {long_url}: green\n" + lines)
        (s,) = self.sessions_of(tid, max_chars=60)
        items = s["proof"]["items"]
        self.assertEqual(len(items), 3)
        self.assertEqual((items[0]["ref"], items[0]["text"]), (None, "green"))
        self.assertEqual(items[1]["ref"], "c0")

    def test_no_proof_without_the_field_or_a_report_and_never_for_a_verifier(self):
        tid = self.started(self.entry(), self.entry(kind="verify"))
        self.agents(self.row(status="idle", state="done"), self.row(status="idle", state="done", id="sess-verify-1-1", name="verify-1-1"))
        self.assertTrue(all("proof" not in s for s in self.sessions_of(tid)))
        self.report(tid, "Status: PASS\nSummary: s\nFiles: a.py\n")
        self.report(tid, "Status: PASS\nVerdict: test-verified\n" + "Proof:\n- cli: `x`: ok\n", by="verifier", kind="verify")
        found = {s["role"]: s for s in self.sessions_of(tid)}
        self.assertNotIn("proof", found["worker"])
        self.assertNotIn("proof", found["verifier"])


class StatusTest(Base):
    """One test for each row of the status table (spec 5.1)."""

    def test_ended_for_a_row_that_finished_and_for_an_entry_that_the_cli_no_longer_lists(self):
        tid = self.started(self.entry(), self.entry(attempt=0, kind="verify"))
        self.agents(self.row(status="idle", state="done"))
        found = {s["id"]: s for s in self.sessions_of(tid)}
        self.assertEqual({k: v["status"] for k, v in found.items()}, {"sess-task-1-1": "ended", "sess-verify-1-0": "ended"})
        self.assertEqual((found["sess-task-1-1"]["role"], found["sess-verify-1-0"]["role"]), ("worker", "verifier"))

    def test_ended_with_the_reason_of_the_blocked_row_that_record_filed(self):
        tid = self.started()
        self.agents(self.row(status="idle", state="done"))
        self.tg("result", "add", str(tid), "--kind", "task", "--attempt", "1", "--by", "manager", "--status", "BLOCKED", "--body-file", "-",
                stdin='Session: sess-task-1-1\nWaiting for: "Bash: rm -rf build"\n')
        (s,) = self.sessions_of(tid)
        self.assertEqual((s["status"], s["waiting_for"]), ("ended", "Bash: rm -rf build"))

    def test_ghost_for_a_live_row_with_no_status_and_no_process(self):
        tid = self.started()
        self.agents(self.row(status=None, state="working"))
        self.assertEqual(self.status_of(tid), "ghost")

    def test_waiting_prompt_carries_the_waiting_for_text(self):
        tid = self.started()
        self.agents(self.row(status="waiting", state="blocked", waitingFor="Bash: pnpm test --filter api"))
        (s,) = self.sessions_of(tid)
        self.assertEqual((s["status"], s["waiting_for"]), ("waiting_prompt", "Bash: pnpm test --filter api"))

    def test_waiting_answer_when_the_attempt_has_an_open_ask_and_links_the_decision(self):
        tid = self.started()
        self.agents(self.row())
        ask = self.tg("result", "add", str(tid), "--kind", "ask", "--attempt", "1", "--by", "worker", "--status", "ASKED", "--body-file", "-",
                      stdin="Question: which API?\n")
        (s,) = self.sessions_of(tid)
        self.assertEqual((s["status"], s["ask"], s["decision"]), ("waiting_answer", ask["id"], None))
        decision = self.tg("add", "Which API?", "--type", "decision", "--meta", "decider=operator", f"ask={ask['id']}", "--blocks", str(tid))["id"]
        (s,) = self.sessions_of(tid)
        self.assertEqual((s["ask"], s["decision"]), (ask["id"], decision))

    def test_stuck_for_a_blocked_row_with_no_prompt_and_a_working_process(self):
        tid = self.started()
        self.agents(self.row(status="busy", state="blocked"))
        self.assertEqual(self.status_of(tid), "stuck")

    def test_busy_for_a_working_row(self):
        tid = self.started()
        self.agents(self.row())
        self.assertEqual(self.status_of(tid), "busy")

    def test_quiet_after_thirty_minutes_without_a_transcript_write_and_idle_before(self):
        tid = self.started()
        self.agents(self.row(status="idle", state="working"))
        path = self.transcript("sess-task-1-1", [text("hello")], age=31 * 60)
        self.assertEqual(self.status_of(tid), "quiet")
        os.utime(path, None)
        self.assertEqual(self.status_of(tid), "idle")

    def test_idle_for_a_live_row_that_is_not_busy_and_shows_no_age(self):
        tid = self.started()
        self.agents(self.row(status="idle", state="working"))
        self.assertEqual(self.status_of(tid), "idle")


class SessionTest(Base):
    def test_the_reply_has_the_shape_of_the_spec_and_reads_the_transcript_tail(self):
        tid = self.started()
        self.agents(self.row(startedAt=1764661212000))
        self.transcript("sess-task-1-1", [
            {"type": "api-request", "x": 1},
            text("The API tests pass. I will run the full suite."),
            text([{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pnpm test --filter api\nsecond line"}}]),
            text([{"type": "tool_result", "tool_use_id": "t1", "content": "Tests 48 passed (48)", "is_error": False}], kind="user"),
            {**text([{"type": "text", "text": "side work"}]), "isSidechain": True},
            text([{"type": "thinking", "thinking": "hmm"}, {"type": "text", "text": "Done."}]),
        ])
        reply = self.session([tid], tail=40, max_chars=600)
        self.assertEqual((reply["version"], sorted(reply["tasks"])), (1, [str(tid)]))
        self.assertRegex(reply["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        (s,) = reply["tasks"][str(tid)]["sessions"]
        self.assertEqual({k: s[k] for k in ("id", "role", "attempt", "name", "status", "waiting_for", "transcript")},
                         {"id": "sess-task-1-1", "role": "worker", "attempt": 1, "name": "task-1-1", "status": "busy", "waiting_for": None,
                          "transcript": "local"})
        self.assertNotIn("profile", s)
        self.assertEqual((s["model"], s["started_at"]), ("sonnet", "2025-12-02T07:40:12Z"))
        self.assertRegex(s["last_write"], r"^\d{4}-.*Z$")
        self.assertEqual([(i["kind"], i["text"]) for i in s["tail"]], [
            ("text", "The API tests pass. I will run the full suite."), ("tool", "pnpm test --filter api"),
            ("result", "Tests 48 passed (48)"), ("text", "Done.")])
        self.assertEqual((s["tail"][1]["tool"], s["tail"][2]["error"], s["tail"][2]["cut"]), ("Bash", False, 0))
        self.assertEqual(s["skipped"], {"sidechain": 1, "thinking": 1})

    def test_the_model_of_the_newest_assistant_record_wins_over_the_entry(self):
        tid = self.started()
        self.agents(self.row())
        self.transcript("sess-task-1-1", [{"type": "assistant", "message": {"model": "claude-sonnet-4-5", "content": [{"type": "text", "text": "x"}]}}])
        self.assertEqual(self.sessions_of(tid)[0]["model"], "claude-sonnet-4-5")

    def test_each_attempt_and_each_verifier_is_listed_and_one_agents_call_serves_all_tasks(self):
        first = self.started(self.entry(1, 1), self.entry(1, 2), self.entry(1, 2, kind="verify"), attempt=2)
        second = self.started(self.entry(2, 1))
        self.agents(self.row(1, 2, status="idle", state="done"), self.row(2, 1))
        reply = self.session([first, second])
        found = reply["tasks"][str(first)]["sessions"]
        self.assertEqual([(s["role"], s["attempt"], s["status"]) for s in found],
                         [("worker", 1, "ended"), ("worker", 2, "ended"), ("verifier", 2, "ended")])
        self.assertEqual(reply["tasks"][str(second)]["sessions"][0]["status"], "busy")
        with open(self.claude_log) as fh:
            self.assertEqual(sum(1 for line in fh if line.startswith("agents")), 1)

    def test_a_session_with_no_local_transcript_shows_its_status_only(self):
        tid = self.started()
        self.agents(self.row())
        (s,) = self.sessions_of(tid)
        self.assertEqual((s["transcript"], s["tail"], s["status"], s["last_write"]), ("none", [], "busy", None))

    def test_a_transcript_that_cannot_be_read_is_unreadable(self):
        tid = self.started()
        self.agents(self.row())
        os.makedirs(os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", self.wt()), "sess-task-1-1.jsonl"))
        self.assertEqual(self.sessions_of(tid)[0]["transcript"], "unreadable")

    def test_the_managers_own_session_is_left_out(self):
        tid = self.started(self.entry(), {**self.entry(attempt=2), "id": "mgr-1"}, {**self.entry(attempt=3), "id": "x", "sessionId": "mgr-1"})
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        with open(os.path.join(self.root, ".agentic-team", "manager-session"), "w") as fh:
            fh.write("mgr-1\n")
        self.agents(self.row(), self.row(attempt=2, id="mgr-1"))
        self.assertEqual([s["id"] for s in self.sessions_of(tid)], ["sess-task-1-1"])

    def test_the_tail_length_and_the_result_cut_follow_the_request(self):
        tid = self.started()
        self.agents(self.row())
        records = [text(f"line {n}") for n in range(30)] + [
            text([{"type": "tool_use", "id": "t9", "name": "Grep", "input": {"pattern": "needle"}}]),
            text([{"type": "tool_result", "tool_use_id": "t9", "content": [{"type": "text", "text": "x" * 500}], "is_error": True}], kind="user")]
        self.transcript("sess-task-1-1", records)
        tail = self.sessions_of(tid, tail=3, max_chars=100)[0]["tail"]
        self.assertEqual([i["kind"] for i in tail], ["text", "tool", "result"])
        self.assertEqual((tail[1]["text"], tail[2]["error"], len(tail[2]["text"]), tail[2]["cut"]), ("needle", True, 100, 400))

    def test_a_request_that_is_not_valid_is_refused_with_exit_2(self):
        for body in ("not json", "[]", json.dumps({"version": 2}), json.dumps({"tasks": ["a"]}), json.dumps({"tasks": [1], "tail": "x"})):
            out = self.run_cmd("session", "--json", input=body)
            self.assertEqual(out.returncode, 2, body)
            self.assertIn("run.py:", out.stderr)

    def test_a_task_that_is_not_there_has_no_sessions_and_an_empty_list_means_the_tasks_in_progress(self):
        tid = self.started()
        self.agents(self.row())
        reply = self.session([999])
        self.assertEqual(reply["tasks"], {"999": {"sessions": []}})
        self.assertEqual(reply["manager"], {"online": False, "last_drain": None, "workers": 0})
        self.assertEqual(self.session([tid])["manager"]["workers"], 1)
        self.assertEqual(list(self.session([])["tasks"]), [str(tid)])

    def test_the_view_writes_nothing_to_taskgraph(self):
        tid = self.started()
        self.agents(self.row())
        before = self.tg("show", str(tid))
        self.sessions_of(tid)
        self.assertEqual(self.tg("show", str(tid)), before)


class RedactionTest(Base):
    def test_a_transcript_tail_and_a_waiting_for_are_redacted_before_they_leave(self):
        with open(os.path.join(self.root, ".env"), "w") as fh:
            fh.write("DB_PASSWORD=hunter2hunter2\nPORT=80\n# comment\n")
        self.config('[view]\nredact = ["customer-[0-9]+"]\n')
        tid = self.started()
        self.agents(self.row(status="waiting", state="blocked", waitingFor="Bash: curl -H 'Authorization: Bearer abcdef123456' x"))
        self.transcript("sess-task-1-1", [
            text("key sk-ant-api03-abcdefghijklmnop and the db is hunter2hunter2 for customer-4471"),
            text([{"type": "tool_use", "id": "r1", "name": "Read", "input": {"file_path": "/app/.env.local"}}]),
            text([{"type": "tool_result", "tool_use_id": "r1", "content": "SECRET=plain"}], kind="user"),
        ])
        (s,) = self.sessions_of(tid)
        self.assertEqual(s["waiting_for"], "Bash: curl -H 'Authorization: [redacted:bearer]' x")
        self.assertEqual(s["tail"][0]["text"], "key [redacted:anthropic-key] and the db is [redacted:env] for [redacted:config]")
        self.assertEqual((s["tail"][1]["text"], s["tail"][2]["text"]), ("/app/.env.local", "[file content hidden]"))

    def test_each_rule_hides_its_positive_and_leaves_its_near_miss(self):
        r = tt.Redactor(env_values=["short", "longenoughvalue"], patterns=["acme-[a-z]+"])
        positives = {
            "sk-ant-api03-abcdefghijkl": "[redacted:anthropic-key]",
            "sk-" + "a" * 32: "[redacted:api-key]",
            "ghp_" + "A" * 36: "[redacted:github-token]", "gho_" + "A" * 36: "[redacted:github-token]", "ghs_" + "A" * 36: "[redacted:github-token]",
            "github_pat_" + "A" * 30: "[redacted:github-token]",
            "xoxb-1234567890-abcdef": "[redacted:slack-token]", "xoxp-1234567890-abcdef": "[redacted:slack-token]",
            "AKIAABCDEFGHIJKLMNOP": "[redacted:aws-key]",
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.SflKxwRJSMeKKF2QT4": "[redacted:jwt]",
            "Authorization: Bearer abcdef123456": "Authorization: [redacted:bearer]",
            "-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----": "[redacted:private-key]",
            "-----BEGIN PRIVATE KEY-----\ncut off with no end": "[redacted:private-key]",
            "has longenoughvalue in it": "has [redacted:env] in it", "an acme-corp deal": "an [redacted:config] deal",
            "api_key = abc123xyz": "api_key = [redacted:value]", 'password: "p4ss w0rd"': "password: [redacted:value]",
            "MY_TOKEN=abcdef": "MY_TOKEN=[redacted:value]", '"client_secret": "zzz"': '"client_secret": [redacted:value]',
        }
        for source, expected in positives.items():
            self.assertEqual(r.text(source), expected, source)
        misses = ["sk-short", "task-1234", "ghp_short", "xoxz-1234567890", "AKIA123", "eyJonly.oneparts", "Bearer", "bearer of bad news",
                  "-----BEGIN CERTIFICATE-----", "short and sweet", "max_tokens=4096", "token: 42", "secret = true", "keyboard=1",
                  "the key to success", "acme", "password reset flow"]
        for source in misses:
            self.assertEqual(r.text(source), source, source)

    def test_the_gaps_that_the_review_found_each_have_a_positive_and_a_near_miss(self):
        r = tt.Redactor()
        positives = {
            "git clone https://bob:hunter22@example.com/r.git": "git clone https://bob:[redacted:userinfo]@example.com/r.git",
            "Authorization: Basic dXNlcjpwYXNz": "Authorization: [redacted:auth]",
            '"Authorization": "token abc123def456"': '"Authorization": "[redacted:auth]"',
            "machine h login bob password s3cret": "machine h login bob password [redacted:value]",
            "password hunter2": "password [redacted:value]",
            "key sk_live_" + "a1B2c3D4e5F6": "key [redacted:stripe-key]", "rk_test_" + "a1B2c3D4e5F6": "[redacted:stripe-key]",
            "AIza" + "A" * 35: "[redacted:google-key]",
            "npm_" + "a" * 36: "[redacted:npm-token]", "glpat-" + "a" * 20: "[redacted:gitlab-token]",
            "xapp-1-A0123456789-abcdef": "[redacted:slack-token]",
            "-----BEGIN PGP PRIVATE KEY BLOCK-----\nlQOY\n-----END PGP PRIVATE KEY BLOCK-----": "[redacted:private-key]",
            "mysql -u root -pS3cretPw shop": "mysql -u root -p[redacted:value] shop",
            'curl -d \'{"password": "abc123secretXYZ': 'curl -d \'{"password": [redacted:value]',
        }
        for source, expected in positives.items():
            self.assertEqual(r.text(source), expected, source)
        for source in ["https://example.com:8080/path", "ssh://git@github.com/r.git", "Authorization: required", "Basic usage of the tool",
                       "the token a user types", "password reset flow", "login bob", "sk_live", "AIza short", "npm_short", "glpat-short",
                       "-----BEGIN CERTIFICATE-----", "mysql -p", "mysql -u root shop", "xapp-1"]:
            self.assertEqual(r.text(source), source, source)

    def test_a_tool_input_is_redacted_before_it_is_cut_to_the_line(self):
        data = {"password": "abc123secretXYZ", "pad": "x" * 200}
        text, cap = tt.tool_line("WebFetch", data)
        shown = tt.Redactor().text(text)[:cap]
        self.assertNotIn("abc123", shown)
        self.assertNotIn("secretXYZ", shown)
        half = json.dumps({"password": "abc123secretXYZ"})[:25]  # cut inside the value: the old order let it through
        self.assertNotIn("abc123", tt.Redactor().text(half))

    def test_the_result_of_a_bash_command_that_names_a_hidden_file_is_hidden(self):
        path = os.path.join(self.dir, "t.jsonl")
        records = [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"b{n}", "name": "Bash", "input": {"command": c}}]}}
                   for n, c in enumerate(["cat .env", "grep x ~/.netrc | head", "cat './id_rsa.pub'", "ls src", "echo $(cat ../.envrc)"])]
        records += [{"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"b{n}", "content": "SECRET stuff"}]}} for n in range(5)]
        with open(path, "w") as fh:
            fh.write("".join(json.dumps(x) + "\n" for x in records))
        items = tt.read_tail(path, 20, 600, tt.Redactor())[0]
        self.assertEqual([i["text"] for i in items if i["kind"] == "result"],
                         ["[file content hidden]"] * 3 + ["SECRET stuff", "[file content hidden]"])

    def test_env_values_come_from_subfolders_and_task_worktrees_but_not_from_dependency_folders(self):
        def env(*parts, value):
            folder = os.path.join(self.root, *parts[:-1])
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, parts[-1]), "w") as fh:
                fh.write(f"K={value}\n")
        env(".env", value="rootvalue-1")
        env("apps", "api", ".env.local", value="subvalue-22")
        env(".claude", "worktrees", "task-3", ".env", value="treevalue-333")
        env(".claude", "worktrees", "task-3", "web", ".env", value="treesub-4444")
        env("node_modules", "pkg", ".env", value="nodemod-55555")
        env("a", "b", "c", "d", "e", ".env", value="toodeep-666666")
        found = tt.env_file_values(self.root)
        self.assertEqual(sorted(found), sorted(["rootvalue-1", "subvalue-22", "treevalue-333", "treesub-4444"]))
        self.assertEqual(tt.Redactor.for_project(self.root).text("a subvalue-22 b"), "a [redacted:env] b")

    def test_a_read_of_an_env_pem_or_key_file_is_hidden_and_other_files_are_not(self):
        for path, hidden in ((".env", True), ("a/.env.production", True), ("k.pem", True), ("id.key", True), (".envrc", True), ("~/.netrc", True),
                             ("id_rsa", True), ("id_rsa.pub", True), ("env.md", False),
                             ("a/keys.txt", False), ("src/.envrc.py", False)):
            self.assertEqual(tt.hidden_path(path), hidden, path)


def jsonl(*records):
    return b"".join((r if isinstance(r, bytes) else json.dumps(r, ensure_ascii=False).encode()) + b"\n" for r in records)


class TailReaderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "t.jsonl")

    def write(self, data):
        with open(self.path, "wb") as fh:
            fh.write(data)

    def read(self, tail=40, max_chars=600, **kw):
        return tt.read_tail(self.path, tail, max_chars, tt.Redactor(), **kw)

    def test_the_first_line_of_the_first_block_is_dropped_when_it_is_partial(self):
        self.write(jsonl(*[text(f"message {n:02d}") for n in range(20)]))
        with unittest.mock.patch.object(tt, "BLOCK", 200):
            items, _, _, _ = self.read(tail=5, budget=2000)
        self.assertEqual([i["text"] for i in items], [f"message {n:02d}" for n in range(15, 20)])
        with unittest.mock.patch.object(tt, "BLOCK", 200):  # the budget ends inside a line: nothing broken comes out
            items, _, _, _ = self.read(tail=100, budget=450)
        texts = [i["text"] for i in items]
        self.assertTrue(all(re.fullmatch(r"message \d\d", t) for t in texts), texts)
        self.assertEqual(texts[-1], "message 19")

    def test_a_block_boundary_inside_a_utf8_character_breaks_nothing(self):
        words = [f"字幕编辑器 {n} 先迁移再发布" for n in range(12)]
        self.write(jsonl(*[text(w) for w in words]))
        for block in (5, 7, 11, 13):
            with unittest.mock.patch.object(tt, "BLOCK", block):
                items, _, _, _ = self.read(tail=12)
            self.assertEqual([i["text"] for i in items], words, block)

    def test_a_record_longer_than_the_budget_is_named_and_the_records_after_it_are_shown(self):
        self.write(jsonl(text("before"), text("x" * 3_000_000), text("after one"), text("after two")))
        items, _, _, _ = self.read(tail=10)
        self.assertEqual([i["text"] for i in items[1:]], ["after one", "after two"])
        self.assertRegex(items[0]["text"], r"^\(a record of at least \d\.\d MB left out\)$")
        self.write(jsonl(text("a"), text("y" * 3_000_000)))
        items, _, _, _ = self.read(tail=10)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["kind"], "system")

    def test_a_50_mb_file_costs_at_most_two_mib_and_a_short_tail_far_less(self):
        line = jsonl(text("filler " * 100))
        with open(self.path, "wb") as fh:
            for _ in range(50 * 1024 * 1024 // len(line)):
                fh.write(line)
            fh.write(jsonl(text("last")))
        reads = []

        class Counting:
            def __init__(self, path, mode):
                self.fh = open(path, mode)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.fh.close()

            def seek(self, pos):
                return self.fh.seek(pos)

            def read(self, size):
                data = self.fh.read(size)
                reads.append(len(data))
                return data

        items, _, _, _ = self.read(tail=3, opener=Counting)
        self.assertEqual(items[-1]["text"], "last")
        self.assertLessEqual(sum(reads), 2 * 64 * 1024)
        reads.clear()
        self.write(jsonl(*[{"type": "api-request"} for _ in range(60_000)]))  # nothing to show: it stops at the budget
        items, _, _, _ = self.read(tail=3, opener=Counting)
        self.assertEqual(items, [])
        self.assertLessEqual(sum(reads), 2 * 1024 * 1024)

    def test_sidechains_thinking_and_unknown_types_are_counted_or_ignored(self):
        self.write(jsonl(
            {"type": "custom-title", "title": "x"}, {"type": "mode", "mode": "auto"}, {"type": "permission-mode"}, {"type": "worktree-state"},
            {"type": "data-flow-records", "x": 1}, {"type": "agent-name", "name": "n"},
            {**text("side"), "isSidechain": True}, {**text("side two"), "isSidechain": True},
            text([{"type": "thinking", "thinking": "a"}, {"type": "redacted_thinking", "data": "b"}, {"type": "text", "text": "kept"}]),
            b"not json at all", b'["a list"]', {"type": "system", "subtype": "compact_boundary", "content": "Conversation compacted"}))
        items, skipped, _, _ = self.read()
        self.assertEqual([(i["kind"], i["text"]) for i in items], [("text", "kept"), ("system", "Conversation compacted")])
        self.assertEqual(skipped, {"sidechain": 2, "thinking": 2})

    def test_the_tool_lines_and_the_user_items(self):
        calls = [("Bash", {"command": "ls -l\npwd"}, "ls -l"), ("Read", {"file_path": "/a/b.py"}, "/a/b.py"),
                 ("Edit", {"file_path": "/a/c.py", "old_string": "x"}, "/a/c.py"), ("Write", {"file_path": "/a/d.py"}, "/a/d.py"),
                 ("Grep", {"pattern": "foo.*bar", "path": "src"}, "foo.*bar"), ("Glob", {"pattern": "**/*.ts"}, "**/*.ts"),
                 ("Agent", {"description": "Explore the repo", "prompt": "long"}, "Explore the repo"),
                 ("WebFetch", {"url": "u" * 200}, json.dumps({"url": "u" * 200})[:120])]
        self.write(jsonl(text("do it", kind="user"), text([{"type": "text", "text": "user block"}], kind="user"),
                         *[text([{"type": "tool_use", "id": f"t{n}", "name": name, "input": data}]) for n, (name, data, _) in enumerate(calls)]))
        items, _, _, _ = self.read()
        self.assertEqual([(i["kind"], i["text"]) for i in items[:2]], [("user", "do it"), ("user", "user block")])
        self.assertEqual([(i["tool"], i["text"]) for i in items[2:]], [(name, line) for name, _, line in calls])

    def test_a_tool_result_is_cut_and_a_read_of_a_secret_file_is_hidden(self):
        self.write(jsonl(
            text([{"type": "tool_use", "id": "a", "name": "Read", "input": {"file_path": "/repo/.env"}}]),
            text([{"type": "tool_use", "id": "b", "name": "Read", "input": {"file_path": "/repo/README.md"}}]),
            text([{"type": "tool_result", "tool_use_id": "a", "content": "TOKEN=abc"}, {"type": "tool_result", "tool_use_id": "b", "content": "z" * 50}],
                 kind="user")))
        items, _, _, _ = self.read(max_chars=20)
        results = [i for i in items if i["kind"] == "result"]
        self.assertEqual([(r["text"], r["cut"]) for r in results], [("[file content hidden]", 0), ("z" * 20, 30)])

    def test_tail_zero_returns_nothing_and_an_empty_file_is_fine(self):
        self.write(jsonl(text("x")))
        self.assertEqual(self.read(tail=0)[0], [])
        self.write(b"")
        self.assertEqual(self.read()[0], [])


class RegistrationTest(Base):
    def provider(self):
        with open(os.path.join(self.providers, "demo.json")) as fh:
            return json.load(fh)

    def test_a_command_writes_the_provider_file_with_the_absolute_paths_of_the_running_script(self):
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        self.ok("notify-queue")
        data = self.provider()
        script = os.path.join(PLUGIN, "scripts", "run")
        self.assertEqual(list(data), ["version", "project", "cwd", "sessions", "decide", "written_by", "written_at"])
        self.assertEqual((data["version"], data["project"], data["cwd"]), (1, "demo", self.root))
        self.assertEqual((data["sessions"], data["decide"]), ([script, "session", "--json"], [script, "decide"]))
        self.assertEqual(data["written_by"], f"agentic-team {VERSION}")
        self.assertRegex(data["written_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertTrue(os.path.isfile(script))
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.providers, "demo.json")).st_mode), 0o600)
        self.assertEqual([n for n in os.listdir(self.providers)], ["demo.json"])

    def test_the_taskgraph_toml_that_tg_finds_is_recorded_so_that_the_app_can_open_the_project(self):
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        toml = os.path.join(self.root, ".taskgraph.toml")
        with open(toml, "w") as fh:
            fh.write('version = 1\n[projects."demo"]\nbackend = "github"\nrepo = "o/r"\n')
        self.ok("notify-queue")
        data = self.provider()
        self.assertEqual(list(data), ["version", "project", "cwd", "sessions", "decide", "taskgraph_config", "written_by", "written_at"])
        self.assertEqual(data["taskgraph_config"], os.path.realpath(toml))

    def test_taskgraph_config_names_the_file_and_an_empty_value_turns_it_off(self):
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        elsewhere = os.path.join(self.dir, "elsewhere.toml")
        with open(elsewhere, "w") as fh:
            fh.write('version = 1\n[projects."demo"]\nbackend = "github"\nrepo = "o/r"\n')
        self.ok("notify-queue", env=dict(self.env, TASKGRAPH_CONFIG=elsewhere))
        self.assertEqual(self.provider()["taskgraph_config"], elsewhere)
        self.ok("notify-queue", env=dict(self.env, TASKGRAPH_CONFIG=""))
        self.assertNotIn("taskgraph_config", self.provider())

    def test_a_taskgraph_toml_that_does_not_list_the_project_is_not_recorded(self):
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        for text in ("version = 1\n", 'version = 1\n[projects."other"]\nbackend = "github"\nrepo = "o/r"\n', "not toml ["):
            with open(os.path.join(self.root, ".taskgraph.toml"), "w") as fh:
                fh.write(text)
            self.ok("notify-queue")
            self.assertNotIn("taskgraph_config", self.provider(), text)

    def test_a_file_gains_and_loses_the_taskgraph_config_when_the_toml_comes_and_goes(self):
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        self.ok("notify-queue")
        self.assertNotIn("taskgraph_config", self.provider())
        toml = os.path.join(self.root, ".taskgraph.toml")
        with open(toml, "w") as fh:
            fh.write('version = 1\n[projects."demo"]\nbackend = "github"\nrepo = "o/r"\n')
        self.ok("notify-queue")
        self.assertIn("taskgraph_config", self.provider())
        os.remove(toml)
        self.ok("notify-queue")
        self.assertNotIn("taskgraph_config", self.provider())

    def test_the_claude_config_dir_of_a_session_is_recorded_and_follows_the_last_session(self):
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        session = dict(self.env, CLAUDE_CODE_SESSION_ID="11111111-2222-3333-4444-555555555555")
        other, third = os.path.join(self.dir, "claude-b"), os.path.join(self.dir, "claude-c")
        self.ok("notify-queue", env=dict(session, CLAUDE_CONFIG_DIR=other))
        data = self.provider()
        self.assertEqual(list(data), ["version", "project", "cwd", "sessions", "decide", "claude_config_dir", "written_by", "written_at"])
        self.assertEqual(data["claude_config_dir"], other)
        path = os.path.join(self.providers, "demo.json")
        os.utime(path, (1, 1))
        self.ok("notify-queue", env=dict(session, CLAUDE_CONFIG_DIR=other))
        self.assertEqual(os.stat(path).st_mtime, 1)
        self.ok("notify-queue", env=dict(session, CLAUDE_CONFIG_DIR=third))
        self.assertEqual(self.provider()["claude_config_dir"], third)
        self.ok("notify-queue", env=session)
        self.assertNotIn("claude_config_dir", self.provider())

    def test_a_call_from_outside_a_session_keeps_the_claude_config_dir_of_the_file(self):
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        session = dict(self.env, CLAUDE_CODE_SESSION_ID="11111111-2222-3333-4444-555555555555")
        other = os.path.join(self.dir, "claude-b")
        self.ok("notify-queue", env=dict(session, CLAUDE_CONFIG_DIR=other))
        path = os.path.join(self.providers, "demo.json")
        os.utime(path, (1, 1))
        for outside in (self.env, dict(self.env, CLAUDE_CONFIG_DIR=os.path.join(self.dir, "claude-c"))):
            self.ok("notify-queue", env=outside)
            self.assertEqual(self.provider()["claude_config_dir"], other)
            self.assertEqual(os.stat(path).st_mtime, 1)
        self.ok("notify-queue", env=session)
        self.ok("notify-queue", env=dict(self.env, CLAUDE_CONFIG_DIR=other))
        self.assertNotIn("claude_config_dir", self.provider())

    def test_the_first_call_records_its_claude_config_dir_also_outside_a_session(self):
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        other = os.path.join(self.dir, "claude-b")
        self.ok("notify-queue", env=dict(self.env, CLAUDE_CONFIG_DIR=other))
        self.assertEqual(self.provider()["claude_config_dir"], other)

    def test_an_unchanged_file_is_left_alone_and_a_stale_path_is_refreshed(self):
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        self.ok("notify-queue")
        path = os.path.join(self.providers, "demo.json")
        first = self.provider()
        os.utime(path, (1, 1))
        self.ok("notify-queue")
        self.assertEqual(os.stat(path).st_mtime, 1)
        first["sessions"] = ["/old/plugin/0.1.0/scripts/run", "session", "--json"]
        first["written_at"] = "2020-01-01T00:00:00Z"
        with open(path, "w") as fh:
            json.dump(first, fh)
        self.ok("notify-queue")
        now = self.provider()
        self.assertEqual(now["sessions"][0], os.path.join(PLUGIN, "scripts", "run"))
        self.assertNotEqual(now["written_at"], "2020-01-01T00:00:00Z")

    def test_no_file_is_written_before_the_run_directory_exists_or_in_a_dry_run(self):
        self.ok("roles")
        self.assertFalse(os.path.exists(self.providers))
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        self.ok("notify-queue", "--dry-run")
        self.assertFalse(os.path.exists(self.providers))
        self.ok("notify-queue")
        self.assertTrue(os.path.isfile(os.path.join(self.providers, "demo.json")))

    def test_taskgraph_providers_names_another_folder(self):
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        elsewhere = os.path.join(self.dir, "elsewhere")
        self.ok("notify-queue", env=dict(self.env, TASKGRAPH_PROVIDERS=elsewhere))
        self.assertTrue(os.path.isfile(os.path.join(elsewhere, "demo.json")))
        self.assertFalse(os.path.exists(self.providers))

    def test_a_folder_that_cannot_be_written_does_not_fail_the_command(self):
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        with open(os.path.join(self.home, ".taskgraph"), "w") as fh:  # a file where the folder should be
            fh.write("x")
        self.ok("notify-queue")


class AddDecisionTest(Base):
    def setUp(self):
        super().setUp()
        self.waiting = self.tg("add", "Waits", "--meta", "scope=src/", "verify=make test", "estimate=1")["id"]

    FULL = ["--option", "A=Migrate first", "--option", "B=Ship first", "--detail", "A=costs a day", "--recommend", "A", "--default", "B",
            "--long-term", "A, because the old format costs a branch in every feature.", "--due-at", "2026-12-03T18:00"]

    def add(self, *extra, title="Migrate before the release?", described=True):
        return self.run_cmd("--json", "add", title, "--type", "decision", "--meta", "decider=operator", *extra,
                            *(["--notes", "Why we ask."] if described else []), "--blocks", str(self.waiting))

    def test_an_operator_decision_without_its_fields_is_refused_and_the_message_lists_what_is_missing(self):
        out = self.add()
        self.assertEqual(out.returncode, 2)
        for word in ("2 to 6 options", "--recommend", "--default", "--long-term", "--due-at", "--context-file"):
            self.assertIn(word, out.stderr)
        self.assertEqual(self.tg("ls", "--type", "decision"), [])

    def test_an_operator_decision_needs_a_description_from_notes_or_a_context_file(self):
        out = self.add(*self.FULL, described=False)
        self.assertEqual(out.returncode, 2)
        self.assertIn("a description the owner can read on the card", out.stderr)
        self.assertIn("--context-file", out.stderr)
        self.assertIn("--notes", out.stderr)
        blank = self.run_cmd("--json", "add", "Q", "--type", "decision", "--meta", "decider=operator", *self.FULL, "--notes", "  \n", "--blocks", str(self.waiting))
        self.assertEqual(blank.returncode, 2)
        self.assertEqual(self.tg("ls", "--type", "decision"), [])
        ctx = os.path.join(self.dir, "why.md")
        with open(ctx, "w") as fh:
            fh.write("Because.\n")
        by_file = self.add(*self.FULL, "--context-file", ctx, described=False)
        self.assertEqual(by_file.returncode, 0, by_file.stderr)
        self.assertEqual(self.add(*self.FULL, title="By notes").returncode, 0)
        manager = self.run_cmd("--json", "add", "For the Manager", "--type", "decision", "--blocks", str(self.waiting), "--meta", "decider=manager")
        self.assertEqual(manager.returncode, 0, manager.stderr)

    def test_each_field_is_checked(self):
        cases = {
            "one option": ["--option", "A=Only", *self.FULL[4:]],
            "a repeated key": ["--option", "A=One", "--option", "A=Two", *self.FULL[6:]],
            "seven options": [x for k in "ABCDEFG" for x in ("--option", f"{k}=label {k}")] + self.FULL[6:],
            "a recommendation that is no option": [*self.FULL[:6], "--recommend", "Z", *self.FULL[8:]],
            "a default that is no option": [*self.FULL[:8], "--default", "Z", *self.FULL[10:]],
            "no long-term line": self.FULL[:10] + self.FULL[12:],
            "no deadline": self.FULL[:12],
            "the reserved key": ["--option", "custom=Mine", "--option", "B=Two", *self.FULL[6:]],
            "a detail for no option": [*self.FULL, "--detail", "Q=orphan"],
            "a bad time": [*self.FULL[:12], "--due-at", "tomorrow"],
        }
        for name, args in cases.items():
            with self.subTest(name):
                self.assertEqual(self.add(*args).returncode, 2, name)
        self.assertEqual(self.tg("ls", "--type", "decision"), [])

    def test_a_complete_decision_stores_its_fields_and_queues_a_notice_with_the_label_of_its_default(self):
        self.config('[view]\npage_url = "https://host.ts.net/taskgraph/"\n')
        ctx = os.path.join(self.dir, "ctx.md")
        with open(ctx, "w") as fh:
            fh.write("The worker asked.\n- a list\n")
        out = self.add(*self.FULL, "--context-file", ctx)
        self.assertEqual(out.returncode, 0, out.stderr)
        did = next(e for e in json.loads(out.stdout) if e["event"] == "added")["task"]
        node = self.tg("show", str(did))
        meta = node["meta"]
        self.assertEqual(meta["decider"], "operator")
        self.assertEqual(meta["options"], [{"key": "A", "label": "Migrate first", "detail": "costs a day"}, {"key": "B", "label": "Ship first"}])
        self.assertEqual((meta["recommended"], meta["default"], meta["due_at"], meta["decide_by"]), ("A", "B", "2026-12-03T18:00:00+00:00", "2026-12-03"))
        self.assertEqual((meta["context"], node["due"]), ("The worker asked.\n- a list", "2026-12-03"))
        self.assertTrue(meta["long_term"].startswith("A, because"))
        self.assertEqual(meta["asked_by"], {"session": "manager"})
        (note,) = [e for e in json.loads(self.ok("--json", "notify-queue").stdout) if e["event"] == "notify"]
        self.assertIn(f"Decision #{did} needs you: Migrate before the release? (https://host.ts.net/taskgraph/?project=demo#/decisions/{did})", note["detail"])
        self.assertIn("default if no answer: Ship first", note["next"])
        self.assertIn("answer by: 2026-12-03T18:00:00+00:00", note["next"])

    def test_a_due_time_without_a_zone_is_read_in_the_project_zone(self):
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write('[taskgraph]\nproject = "demo"\n[sessions]\ntimezone = "Asia/Singapore"\n')
        out = self.add(*self.FULL)
        did = next(e for e in json.loads(out.stdout) if e["event"] == "added")["task"]
        meta = self.tg("show", str(did))["meta"]
        self.assertEqual((meta["due_at"], meta["decide_by"]), ("2026-12-03T18:00:00+08:00", "2026-12-03"))

    def test_the_card_says_the_manager_asked_and_names_the_worker_ask(self):
        out = self.add(*self.FULL, "--meta", "ask=41")
        self.assertEqual(out.returncode, 0, out.stderr)
        did = next(e for e in json.loads(out.stdout) if e["event"] == "added")["task"]
        self.assertEqual(self.tg("show", str(did))["meta"]["asked_by"], {"session": "manager", "ask": 41})

    def test_hold_needs_no_deadline(self):
        out = self.add(*self.FULL[:6], "--recommend", "A", "--default", "hold", "--long-term", "either, until the owner knows the date")
        self.assertEqual(out.returncode, 0, out.stderr)
        did = next(e for e in json.loads(out.stdout) if e["event"] == "added")["task"]
        meta = self.tg("show", str(did))["meta"]
        self.assertEqual(meta["default"], "hold")
        self.assertNotIn("due_at", meta)

    def test_the_fields_may_also_come_from_meta_and_a_manager_decision_needs_none(self):
        out = self.run_cmd("--json", "add", "Mixed", "--type", "decision", "--blocks", str(self.waiting), "--meta", "decider=operator",
                           'options=[{"key":"A","label":"One"},{"key":"B","label":"Two"}]', "recommended=\"A\"", "default=\"A\"",
                           'long_term="A, because"', 'due_at="2026-12-03T18:00:00+00:00"', 'context="Why we ask."')
        self.assertEqual(out.returncode, 0, out.stderr)
        plain = self.run_cmd("--json", "add", "For the Manager", "--type", "decision", "--blocks", str(self.waiting), "--meta", "decider=manager")
        self.assertEqual(plain.returncode, 0, plain.stderr)


class DecisionLinkTest(Base):
    def link(self, page_url, did=57):
        import run as runner
        import types
        run = types.SimpleNamespace(project="demo", config={"view": {"page_url": page_url}})
        return runner.decision_link(run, did)

    def test_the_link_names_the_project_and_the_card(self):
        self.assertEqual(self.link("https://h.ts.net/taskgraph/"), "https://h.ts.net/taskgraph/?project=demo#/decisions/57")
        self.assertEqual(self.link("https://h.ts.net/taskgraph"), "https://h.ts.net/taskgraph?project=demo#/decisions/57")

    def test_a_query_is_kept_a_project_is_replaced_and_a_fragment_is_dropped(self):
        self.assertEqual(self.link("https://h/t/?a=1&b=2"), "https://h/t/?a=1&b=2&project=demo#/decisions/57")
        self.assertEqual(self.link("https://h/t/?project=other&a=1"), "https://h/t/?a=1&project=demo#/decisions/57")
        self.assertEqual(self.link("https://h/t/#/plan"), "https://h/t/?project=demo#/decisions/57")

    def test_a_project_name_is_quoted_and_no_page_url_means_no_link(self):
        import run as runner
        import types
        run = types.SimpleNamespace(project="a b&c", config={"view": {"page_url": "https://h/t/"}})
        self.assertEqual(runner.decision_link(run, 1), "https://h/t/?project=a%20b%26c#/decisions/1")
        self.assertIsNone(self.link(""))


class ConfigViewTest(Base):
    def check(self, extra):
        self.config(extra)
        return subprocess.run([sys.executable, os.path.join(PLUGIN, "scripts", "config.py"), "--root", self.root, "check"],
                              capture_output=True, text=True, env=self.env)

    def test_the_view_table_takes_a_page_url_and_regular_expressions(self):
        out = self.check('[view]\npage_url = "https://h/taskgraph/"\nredact = ["a+b", "^x"]\n')
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        bad = self.check('[view]\nredact = ["("]\n')
        self.assertEqual(bad.returncode, 2)
        self.assertIn("view.redact", bad.stdout + bad.stderr)
        self.assertEqual(self.check('[view]\npage_url = 3\n').returncode, 2)


if __name__ == "__main__":
    unittest.main()
