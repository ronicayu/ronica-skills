"""Tests for scripts/mailbox.py, the worker's side of the mailbox. Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)

Each test builds a temporary Taskgraph database with the real tg.py and a context file as run.py writes it. Nothing
here reaches a real session or socket.
"""

import json
import os
import resource
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGINS = os.path.dirname(os.path.dirname(HERE))
MAILBOX = os.path.join(os.path.dirname(HERE), "scripts", "mailbox.py")
TG = os.path.join(PLUGINS, "taskgraph", "skills", "taskgraph", "scripts", "tg.py")
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))

import mailbox  # noqa: E402


class MailboxTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.realpath(self._tmp.name)
        self.inbox = os.path.join(self.dir, "inbox")
        self.db = os.path.join(self.dir, "tasks.db")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_CODE_", "TASKGRAPH_"))}
        self.env["HOME"] = self.dir
        self.task = self.tg("add", "Sweep", "--notes", "Why: x", "--meta", 'scope="src/"')["id"]
        self.tg("start", str(self.task))
        self.ctx_path = os.path.join(self.dir, "ctx.json")
        self.write_ctx()

    def tearDown(self):
        self._tmp.cleanup()

    # --- helpers

    def tg(self, *args, stdin=None):
        out = subprocess.run([sys.executable, TG, "--db", self.db, "--project", "demo", "--json", *args], input=stdin,
                             capture_output=True, text=True, env=self.env)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def write_ctx(self, **change):
        ctx = {"python": sys.executable, "tg": TG, "db": self.db, "project": "demo", "task": self.task, "attempt": 1,
               "by": "task-1-1", "asks_cap": 3, "scope": "src/", "inbox_dir": self.inbox,
               "lock": os.path.join(self.dir, "locks", "task-1.lock")}
        ctx.update(change)
        with open(self.ctx_path, "w") as fh:
            json.dump(ctx, fh)

    def mb(self, *args, stdin=None, env=None):
        return subprocess.run([sys.executable, MAILBOX, "--ctx", self.ctx_path, *args], input=stdin, capture_output=True,
                              text=True, env=env or self.env)

    def question(self, name="q.md", text="Question: Which endpoint?\nOptions: v1, v2\nDefault: v2\nBlocking: yes\nWhy: both exist\n"):
        path = os.path.join(self.dir, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def rows(self, kind=None):
        return [r for r in self.tg("result", "ls", str(self.task)) if kind is None or r["kind"] == kind]

    def message(self, kind, body, attempt=1, by="manager", status="SENT", listed=True):
        """A row as run.py files it, with its id in the `mailbox` meta unless `listed` is false."""
        row = self.tg("result", "add", str(self.task), "--kind", kind, "--attempt", str(attempt), "--by", by,
                      "--status", status, "--body-file", "-", stdin=body)
        if listed:
            table = self.tg("show", str(self.task))["meta"].get("mailbox") or {}
            table[str(row["id"])] = {"kind": kind, "attempt": attempt, "via": "pending"}
            self.tg("edit", str(self.task), "--meta", "mailbox=" + json.dumps(table))
        return row["id"]

    # --- retries

    def report_with(self, status, body="Task: 1\nStatus: {status}\nHead: abc\n"):
        path = os.path.join(self.dir, "report.md")
        with open(path, "w") as fh:
            fh.write(body.format(status=status))
        return self.mb("report", "--status", status, "--body-file", path)

    def test_a_report_with_another_status_is_a_new_row(self):
        for status in ("ISSUES", "PASS"):
            self.assertEqual(self.report_with(status, "Task: 1\nHead: abc\n").returncode, 0)
        self.assertEqual([r["status"] for r in self.rows("task")], ["ISSUES", "PASS"])

    def test_an_ask_that_differs_below_the_question_line_is_a_new_ask(self):
        for blocking in ("no", "yes"):
            self.mb("ask", "--file", self.question(text=f"Question: which?\nDefault: d\nBlocking: {blocking}\n"))
        self.assertEqual(len(self.rows("ask")), 2)

    def test_a_retried_ask_stays_the_same_ask_after_another_is_answered(self):
        self.write_ctx(asks_cap=2)
        for n in (1, 2):
            self.mb("ask", "--file", self.question(text=f"Question: q{n}\nDefault: d\n"))
        self.message("answer", f"Re: #{self.rows('ask')[0]['id']}\nAnswer: v\n", status="ANSWERED")
        out = self.mb("ask", "--file", self.question(text="Question: q2\nDefault: d\n"))
        self.assertEqual((out.returncode, len(self.rows("ask"))), (0, 2), out.stderr)
        self.assertIn("already filed", out.stdout)

    # --- T1: ask

    def test_t1_ask_files_an_open_row_for_this_task_attempt_and_author(self):
        out = self.mb("ask", "--file", self.question())
        self.assertEqual(out.returncode, 0, out.stderr)
        (row,) = self.rows("ask")
        self.assertEqual((row["task_id"], row["attempt"], row["author"], row["status"]),
                         (self.task, 1, "task-1-1", "OPEN"))
        self.assertIn("Question: Which endpoint?", row["body"])
        self.assertIn(f"ask #{row['id']} filed (1 of 3 asks this attempt)", out.stdout)
        self.assertIn(f"End your turn now with one line: Waiting for answer to ask #{row['id']}", out.stdout)

    def test_t1_a_non_blocking_ask_goes_on_with_its_default(self):
        out = self.mb("ask", "--file", self.question(text="Question: q\nDefault: d\nBlocking: no\n"))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("go on with your Default", out.stdout)
        self.assertNotIn("End your turn", out.stdout)

    def test_t1_a_missing_default_or_question_or_a_bad_blocking_value_is_refused(self):
        for text, why in (("Question: q\nBlocking: yes\n", "no `Default:` line"),
                          ("Default: d\n", "no `Question:` line"),
                          ("Question: q\nDefault:   \n", "no `Default:` line"),
                          ("Question: q\nDefault: d\nBlocking: maybe\n", "`Blocking:` must be yes or no")):
            with self.subTest(text):
                out = self.mb("ask", "--file", self.question(text=text))
                self.assertEqual(out.returncode, 2)
                self.assertIn(why, out.stderr)
        self.assertEqual(self.rows("ask"), [])
        self.assertEqual(self.mb("ask", "--file", os.path.join(self.dir, "missing.md")).returncode, 2)

    def test_t1_the_cap_counts_the_asks_of_this_attempt_only(self):
        self.write_ctx(asks_cap=2)
        for n in range(2):
            self.assertEqual(self.mb("ask", "--file", self.question(text=f"Question: q{n}\nDefault: d\n")).returncode, 0)
        out = self.mb("ask", "--file", self.question(text="Question: q2\nDefault: d\n"))
        self.assertEqual(out.returncode, 2)
        self.assertIn("you have filed 2 of 2 asks this attempt", out.stderr)
        self.assertEqual(len(self.rows("ask")), 2)
        self.write_ctx(asks_cap=2, attempt=2, by="task-1-2")  # the next attempt starts again
        self.assertEqual(self.mb("ask", "--file", self.question()).returncode, 0)

    def test_t1_a_cap_of_zero_refuses_every_ask(self):
        self.write_ctx(asks_cap=0)
        out = self.mb("ask", "--file", self.question())
        self.assertEqual(out.returncode, 2)
        self.assertIn("allows no asks", out.stderr)
        self.assertEqual(self.rows("ask"), [])

    def test_a_retried_report_and_ask_still_ring_the_manager(self):
        """The first run may have died between the row and the doorbell."""
        run_dir, lines = self.manager_socket()
        self.write_ctx(run_dir=run_dir)
        for _ in range(2):
            self.mb("report", "--status", "PASS", "--body-file", self.write_file("r.md", "Status: PASS\n"))
        self.assertEqual(len(self.settle(lines, 2)), 2)
        for _ in range(2):
            self.mb("ask", "--file", self.question())
        self.assertEqual(len(self.settle(lines, 4)), 4)

    def test_t2_ask_posts_to_no_socket_itself(self):
        """With no run_dir in the context (a context of an older version) the script never connects to a socket, even
        with an address file and the notify-to switch in its folder."""
        with open(os.path.join(self.dir, "manager.addr"), "w") as fh:
            json.dump({"socket": os.path.join(self.dir, "none.sock")}, fh)
        with open(os.path.join(self.dir, "notify-to"), "w") as fh:
            fh.write("manager-7\n")
        out = self.mb("ask", "--file", self.question())
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("doorbell", out.stdout)
        self.assertEqual(len(self.rows("ask")), 1)

    # --- the doorbell to the Manager after a filing, when no wait runs

    def manager_socket(self):
        """A fake Manager inbox in a short path: (run directory with manager.addr, the lines it received)."""
        run_dir = tempfile.mkdtemp(prefix="at-", dir="/tmp")
        self.addCleanup(shutil.rmtree, run_dir, True)
        path = os.path.join(run_dir, "m.sock")
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(path)
        server.listen(5)
        self.addCleanup(server.close)
        lines = []

        def serve():
            while True:
                try:
                    conn, _ = server.accept()
                except OSError:
                    return
                with conn:
                    data = b""
                    while chunk := conn.recv(4096):
                        data += chunk
                    lines.extend(json.loads(x)["message"]["content"] for x in data.decode().splitlines() if x)

        threading.Thread(target=serve, daemon=True).start()
        mailbox.write_addr(os.path.join(run_dir, "manager.addr"), path)
        return run_dir, lines

    def settle(self, lines, count, seconds=3):
        end = time.time() + seconds
        while len(lines) < count and time.time() < end:
            time.sleep(0.02)
        time.sleep(0.2)  # a second line that should not come
        return list(lines)

    def dead_pid(self):
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        return proc.pid

    def test_doorbell_report_ask_and_verdict_post_one_line_when_no_wait_runs(self):
        run_dir, lines = self.manager_socket()
        self.write_ctx(run_dir=run_dir)
        self.assertEqual(self.mb("report", "--status", "PASS", "--body-file", self.write_file("r.md", "Status: PASS\n")).returncode, 0)
        self.assertEqual(self.settle(lines, 1), [f"agentic-team: task {self.task} attempt 1 task filed PASS; run record"])
        self.assertEqual(self.mb("ask", "--file", self.question()).returncode, 0)
        self.assertEqual(self.settle(lines, 2)[1:], [f"agentic-team: task {self.task} attempt 1 ask filed OPEN; run record"])
        out = self.file_verify(TG, "--run-dir", run_dir)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.settle(lines, 3)[2:], [f"agentic-team: task {self.task} attempt 1 verify filed PASS; run record"])

    def lock_holder(self, run_dir):
        """A child process that holds the lock on wait.pid until it is killed."""
        code = ("import fcntl, os, sys\nfd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT)\n"
                "fcntl.flock(fd, fcntl.LOCK_EX)\nprint('locked', flush=True)\nimport time\ntime.sleep(60)\n")
        child = subprocess.Popen([sys.executable, "-c", code, os.path.join(run_dir, "wait.pid")], stdout=subprocess.PIPE, text=True)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.assertEqual(child.stdout.readline().strip(), "locked")
        return child

    def test_doorbell_posts_nothing_while_a_wait_holds_the_lock(self):
        run_dir, lines = self.manager_socket()
        self.write_ctx(run_dir=run_dir)
        self.lock_holder(run_dir)
        self.assertTrue(mailbox.wait_running(run_dir))
        self.mb("report", "--status", "PASS", "--body-file", self.write_file("r.md", "Status: PASS\n"))
        self.mb("ask", "--file", self.question())
        self.assertEqual(self.file_verify(TG, "--run-dir", run_dir).returncode, 0)
        self.assertEqual(self.settle(lines, 1), [])
        self.assertEqual(len(self.rows("task")) + len(self.rows("ask")) + len(self.rows("verify")), 3)

    def test_wait_running_is_false_for_an_unlocked_file_even_with_a_live_pid_in_it(self):
        run_dir, lines = self.manager_socket()
        self.write_ctx(run_dir=run_dir)
        self.assertFalse(mailbox.wait_running(run_dir))  # no file
        with open(os.path.join(run_dir, "wait.pid"), "w") as fh:
            fh.write(f"{os.getpid()}\n")  # alive, but nobody holds the lock
        self.assertFalse(mailbox.wait_running(run_dir))
        self.assertFalse(mailbox.wait_running(run_dir))  # the test lock was released
        self.mb("report", "--status", "ISSUES", "--body-file", self.write_file("r.md", "Status: ISSUES\n"))
        self.assertEqual(self.settle(lines, 1), [f"agentic-team: task {self.task} attempt 1 task filed ISSUES; run record"])

    def test_wait_running_is_false_after_the_lock_holder_is_killed(self):
        run_dir, _ = self.manager_socket()
        child = self.lock_holder(run_dir)
        self.assertTrue(mailbox.wait_running(run_dir))
        child.send_signal(signal.SIGKILL)
        child.wait()
        self.assertFalse(mailbox.wait_running(run_dir))  # the file stays, the lock is gone

    def test_doorbell_failed_post_is_silent(self):
        run_dir = tempfile.mkdtemp(prefix="at-", dir="/tmp")
        self.addCleanup(shutil.rmtree, run_dir, True)
        mailbox.write_addr(os.path.join(run_dir, "manager.addr"), os.path.join(run_dir, "gone.sock"))
        self.write_ctx(run_dir=run_dir)
        out = self.mb("report", "--status", "PASS", "--body-file", self.write_file("r.md", "Status: PASS\n"))
        self.assertEqual((out.returncode, out.stderr), (0, ""))
        self.assertEqual(len(self.rows("task")), 1)

    # --- T8d: checkin

    def test_t8d_checkin_writes_the_session_id_and_the_socket_from_the_environment(self):
        env = dict(self.env, CLAUDE_CODE_MESSAGING_SOCKET="/tmp/cc-socks/none.sock", CLAUDE_CODE_MESSAGING_TOKEN="tok")
        before = time.time()
        out = self.mb("checkin", stdin=json.dumps({"session_id": "uuid-1", "source": "startup"}), env=env)
        self.assertEqual((out.returncode, out.stdout), (0, ""), out.stderr)
        path = os.path.join(self.inbox, f"{self.task}-1.addr")
        with open(path) as fh:
            addr = json.load(fh)
        self.assertEqual({k: addr[k] for k in ("socket", "session_id", "token")},
                         {"socket": "/tmp/cc-socks/none.sock", "session_id": "uuid-1", "token": "tok"})
        self.assertGreaterEqual(addr["at"], before)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        # a resume checks in again with a new process, a new socket and the same session id
        env["CLAUDE_CODE_MESSAGING_SOCKET"] = "/tmp/cc-socks/two.sock"
        self.mb("checkin", stdin=json.dumps({"session_id": "uuid-1", "source": "resume"}), env=env)
        with open(path) as fh:
            self.assertEqual(json.load(fh)["socket"], "/tmp/cc-socks/two.sock")

    def test_t8d_checkin_without_a_socket_or_a_session_id_writes_nothing_and_still_exits_0(self):
        out = self.mb("checkin", stdin=json.dumps({"session_id": "uuid-1"}))
        self.assertEqual(out.returncode, 0)
        self.assertIn("nothing written", out.stderr)
        env = dict(self.env, CLAUDE_CODE_MESSAGING_SOCKET="/tmp/cc-socks/none.sock")
        for stdin in ("", "not json", "{}"):
            self.assertEqual(self.mb("checkin", stdin=stdin, env=env).returncode, 0)
        self.assertFalse(os.path.exists(self.inbox))

    # --- T11: the hook

    def hook(self, flag):
        return subprocess.run([sys.executable, "-S", MAILBOX, "hook", "--flag", flag], capture_output=True, text=True,
                              env=self.env)

    def test_t11_hook_prints_additional_context_only_while_the_flag_exists(self):
        flag = os.path.join(self.inbox, f"task-{self.task}.flag")
        out = self.hook(flag)
        self.assertEqual((out.returncode, out.stdout, out.stderr), (0, "", ""))
        os.makedirs(self.inbox)
        pointer = "agentic-team: task 1 attempt 1 has message #9 (steer). Run: inbox"
        with open(flag, "w") as fh:
            fh.write(pointer + "\n")
        out = self.hook(flag)
        self.assertEqual(out.returncode, 0)
        self.assertEqual(json.loads(out.stdout), {"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                                                          "additionalContext": pointer}})
        os.remove(flag)
        self.assertEqual(self.hook(flag).stdout, "")
        self.assertEqual(subprocess.run([sys.executable, "-S", MAILBOX, "hook"], capture_output=True, text=True).returncode, 0)

    def test_t11_hook_runs_in_under_50_ms(self):
        flag = os.path.join(self.dir, "flag")
        with open(flag, "w") as fh:
            fh.write("pointer\n")
        best = min(self.timed(flag) for _ in range(5))
        self.assertLess(best, 0.05, f"{best * 1000:.0f} ms")

    def timed(self, flag):
        """The CPU seconds of one hook call: elapsed time would measure the load of the machine too."""
        start = resource.getrusage(resource.RUSAGE_CHILDREN)
        subprocess.run([sys.executable, "-S", MAILBOX, "hook", "--flag", flag], capture_output=True, env=self.env)
        end = resource.getrusage(resource.RUSAGE_CHILDREN)
        return end.ru_utime + end.ru_stime - start.ru_utime - start.ru_stime

    # --- inbox and ack

    def test_inbox_prints_the_open_messages_of_this_attempt_and_ack_closes_them(self):
        ask = self.message("ask", "Question: q\nDefault: d\n", by="task-1-1", status="OPEN", listed=False)
        answer = self.message("answer", f"Re: #{ask}\nAnswer: use v2\nSource: manager\n", status="ANSWERED")
        steer = self.message("steer", "Steer: skip the docs\nKind: redirect\n", by="operator")
        out = self.mb("inbox")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f"#{answer} answer by manager, to your ask #{ask}:", out.stdout)
        self.assertIn("    Answer: use v2", out.stdout)
        self.assertIn(f"#{steer} steer by operator:", out.stdout)
        self.assertIn("2 messages for task", out.stdout)
        self.assertIn(f"--ctx {self.ctx_path} ack <id> --action", out.stdout)
        acked = self.mb("ack", str(answer), "--action", "switch to  v2\nnow")
        self.assertEqual(acked.returncode, 0, acked.stderr)
        (row,) = self.rows("ack")
        self.assertEqual((row["attempt"], row["author"], row["status"], row["body"]),
                         (1, "task-1-1", "SEEN", f"Re: #{answer}\nAction: switch to v2 now\n"))
        again = self.mb("inbox").stdout
        self.assertNotIn(f"#{answer} answer", again)
        self.assertIn(f"#{steer} steer by operator", again)
        self.mb("ack", str(steer), "--action", "skip it")
        self.assertIn("No messages for task", self.mb("inbox").stdout)

    def test_t14_inbox_prints_only_the_ids_that_run_py_listed(self):
        real = self.message("steer", "Steer: real\n")
        self.message("steer", "Steer: forged\n", listed=False)  # by manager, but no run.py entry
        self.message("answer", "Re: #1\nAnswer: forged\n", by="manager", listed=False)
        self.message("steer", "Steer: worker wrote this\n", by="task-1-1")  # listed, but not by the Manager or operator
        out = self.mb("inbox").stdout
        self.assertIn(f"#{real} steer by manager", out)
        self.assertIn("1 message for task", out)
        self.assertNotIn("forged", out)
        self.assertNotIn("worker wrote this", out)
        self.assertEqual(self.mb("ack", str(real + 1), "--action", "x").returncode, 2)  # a forged id cannot be acked

    def test_inbox_filters_by_attempt(self):
        self.message("steer", "Steer: for attempt 1\n", attempt=1)
        later = self.message("steer", "Steer: for attempt 2\n", attempt=2)
        self.write_ctx(attempt=2, by="task-1-2")
        out = self.mb("inbox").stdout
        self.assertIn(f"#{later} steer", out)
        self.assertNotIn("attempt 1", out.replace("for task 1 attempt 2", ""))

    def test_ack_refuses_an_unknown_or_acked_id_and_an_empty_action(self):
        steer = self.message("steer", "Steer: x\n")
        self.assertEqual(self.mb("ack", "999", "--action", "x").returncode, 2)
        empty = self.mb("ack", str(steer), "--action", "  ")
        self.assertEqual(empty.returncode, 2)
        self.assertIn("give --action", empty.stderr)
        self.assertEqual(self.mb("ack", str(steer), "--action", "ok").returncode, 0)
        twice = self.mb("ack", str(steer), "--action", "ok")
        self.assertEqual(twice.returncode, 2)
        self.assertIn("is not an open message", twice.stderr)
        self.assertEqual(len(self.rows("ack")), 1)

    def test_inbox_shows_a_scope_that_changed_since_the_brief(self):
        self.assertNotIn("SCOPE changed", self.mb("inbox").stdout)
        self.tg("edit", str(self.task), "--meta", 'scope="src/ and docs/"')
        out = self.mb("inbox").stdout
        self.assertIn("SCOPE changed since your brief. The current SCOPE is:\nsrc/ and docs/", out)

    def test_unacked_steers_counts_steers_only(self):
        steer = self.message("steer", "Steer: x\n")
        self.message("answer", "Re: #1\nAnswer: y\n", status="ANSWERED")
        ctx = mailbox.read_ctx(self.ctx_path)
        self.assertEqual([r["id"] for r in mailbox.unacked_steers(ctx)[0]], [steer])
        self.mb("ack", str(steer), "--action", "ok")
        self.assertEqual(mailbox.unacked_steers(ctx)[0], [])

    FINDINGS = ("Steer: 2 blocking findings of verify #7; fix each, and ack this steer once with one line per finding\n"
                "Kind: finding\nRevision: 1 (verify #7)\nF1: blocking: src/a.py:1: one\nF2: blocking: src/b.py:2: two\n")

    def test_a_finding_steer_takes_one_ack_that_names_every_finding(self):
        steer = self.message("steer", self.FINDINGS)
        out = self.mb("inbox").stdout
        self.assertIn("    F2: blocking: src/b.py:2: two", out)
        self.assertIn(f'ack {steer} --action "F1: <what you will change>" --action "F2: <what you will change>"', out)
        for actions, why in (((), "missing F1, F2"), (("F1: fix a",), "missing F2"), (("fix both",), "not 'fix both'"),
                             (("F1: a", "F3: c"), "F3 is not a finding of steer"), (("F1: a", "F1: b"), "F1 is named twice")):
            if not actions:
                continue
            refused = self.mb("ack", str(steer), *sum((["--action", a] for a in actions), []))
            self.assertEqual(refused.returncode, 2, actions)
            self.assertIn(why, refused.stderr)
        self.assertEqual(self.rows("ack"), [])
        refused = self.report()
        self.assertEqual(refused.returncode, 2)
        self.assertIn(f"steer #{steer} has no ack that names each of its findings (missing: F1, F2", refused.stderr)
        self.message("ack", f"Re: #{steer}\nAction: one line per finding: F1\nF1: fix a\n", by="task-1-1", status="SEEN",
                     listed=False)  # filed with tg, past the ack command: it does not name F2
        self.assertIn("(missing: F2;", self.report().stderr)
        self.assertIn(f"#{steer} steer by manager", self.mb("inbox").stdout)
        acked = self.mb("ack", str(steer), "--action", "F2: test  the empty file", "--action", "F1: keep the last line")
        self.assertEqual(acked.returncode, 0, acked.stderr)
        self.assertEqual(self.rows("ack")[-1]["body"], f"Re: #{steer}\nAction: one line per finding: F1, F2\n"
                                                       "F1: keep the last line\nF2: test the empty file\n")
        self.assertIn("No messages for task", self.mb("inbox").stdout)
        self.assertEqual(self.report().returncode, 0)

    def test_a_finding_steer_without_f_lines_takes_a_one_line_ack(self):
        steer = self.message("steer", "Steer: blocking: src/a.py:1: one\nKind: finding\nRevision: 1 (verify #7)\n")
        self.assertNotIn("holds findings", self.mb("inbox").stdout)
        self.assertEqual(self.mb("ack", str(steer), "--action", "fix a").returncode, 0)
        self.assertEqual(self.report().returncode, 0)

    def test_finding_helpers(self):
        self.assertEqual(mailbox.finding_ids(self.FINDINGS), ["F1", "F2"])
        self.assertEqual(mailbox.finding_ids("F1:\nF2:  \nF10: x\nF0: y\n F3: z\n"), ["F10"])
        steer = {"id": 5, "kind": "steer", "body": self.FINDINGS}
        self.assertEqual(mailbox.missing_findings(steer, {"body": "Re: #5\nF2: b\n"}), ["F1"])
        self.assertEqual(mailbox.missing_findings({"id": 6, "kind": "steer", "body": "Steer: x\nF1: a\n"}, None), [])
        rows = [steer, {"id": 8, "kind": "ack", "attempt": 1, "body": "Re: #5\nF1: a\n"}]
        self.assertEqual(mailbox.acked_ids(rows, 1), set())
        self.assertEqual(mailbox.ack_action("Re: #5\nAction: one line per finding: F1, F2\nF1: a\nF2: b\n"),
                         "one line per finding: F1, F2; F1: a; F2: b")
        self.assertEqual(mailbox.ack_action("Re: #5\nAction: skip it\n"), "skip it")
        self.assertEqual(mailbox.acked_ids(rows + [{"id": 9, "kind": "ack", "attempt": 1, "body": "Re: #5\nF1: a\nF2: b\n"}], 1), {5})

    def test_the_commands_need_a_readable_context_and_a_reachable_tg(self):
        none = subprocess.run([sys.executable, MAILBOX, "inbox"], capture_output=True, text=True, env=self.env)
        self.assertEqual(none.returncode, 2)
        self.assertIn("needs --ctx", none.stderr)
        os.remove(self.ctx_path)
        self.assertEqual(self.mb("inbox").returncode, 1)
        self.write_ctx(tg=os.path.join(self.dir, "no-tg.py"))
        out = self.mb("inbox")
        self.assertEqual(out.returncode, 1)
        self.assertIn("tg show 1 failed", out.stderr)

    def test_field_helpers(self):
        body = "Question: Which?\nOptions: a, b\nDefault: a\nBlocking: no\nWhy: x\n"
        self.assertEqual(mailbox.ask_question(body), "Which?")
        self.assertFalse(mailbox.ask_blocking(body))
        self.assertTrue(mailbox.ask_blocking("Question: q\nDefault: d\n"))
        self.assertEqual(mailbox.ref_of("Re: #41\nAnswer: x"), 41)
        self.assertIsNone(mailbox.ref_of("Answer: x"))
        self.assertEqual(mailbox.field_text("Answer: line one\nline two\nSource: manager\n", "Answer"), "line one\nline two")

    # --- fixes 4, 6, 7, 9, 10 of the model check

    def test_fix04_the_hook_prints_the_pointer_only_for_its_own_task_and_attempt(self):
        flag = os.path.join(self.dir, "task-1-1.flag")
        with open(flag, "w") as fh:
            fh.write("agentic-team: task 1 attempt 1 has message #9 (steer). Run: inbox\n")
        run = lambda prefix: subprocess.run([sys.executable, "-S", MAILBOX, "hook", "--flag", flag, "--match", prefix],
                                            capture_output=True, text=True, env=self.env)
        self.assertIn("message #9", run("agentic-team: task 1 attempt 1 ").stdout)
        self.assertEqual(run("agentic-team: task 1 attempt 2 ").stdout, "")  # a flag that is not for this attempt
        self.assertEqual(run("agentic-team: task 2 attempt 1 ").stdout, "")

    def test_fix06_a_newer_answer_that_is_acked_settles_the_older_one(self):
        ask = self.message("ask", "Question: q\nDefault: d\n", by="task-1-1", status="OPEN", listed=False)
        first = self.message("answer", f"Re: #{ask}\nAnswer: a\n", status="ANSWERED")
        second = self.message("answer", f"Re: #{ask}\nAnswer: b\n", status="ANSWERED")
        out = self.mb("inbox").stdout
        self.assertIn(f"#{first} answer", out)
        self.assertIn(f"#{second} answer", out)
        self.assertEqual(self.mb("ack", str(second), "--action", "use b").returncode, 0)
        self.assertIn("No messages for task", self.mb("inbox").stdout)  # the older answer is settled, not open
        ctx = mailbox.read_ctx(self.ctx_path)
        self.assertEqual(mailbox.unacked_steers(ctx)[0], [])
        other = self.message("answer", "Re: #999\nAnswer: c\n", status="ANSWERED")  # another ask: stays open
        self.assertIn(f"#{other} answer", self.mb("inbox").stdout)

    def test_fix07_a_row_filed_between_an_inbox_and_an_ack_prints_again(self):
        first = self.message("steer", "Steer: one\n")
        self.assertIn(f"#{first} steer", self.mb("inbox").stdout)
        second = self.message("steer", "Steer: two\n")  # filed after that inbox, before the ack
        self.assertEqual(self.mb("ack", str(first), "--action", "ok").returncode, 0)
        out = self.mb("inbox").stdout
        self.assertIn(f"#{second} steer by manager", out)  # not hidden because an ack with a higher id exists
        self.assertNotIn(f"#{first} steer", out)

    def report(self, status="PASS", env=None):
        path = os.path.join(self.dir, "report.md")
        with open(path, "w") as fh:
            fh.write("Task: 1\nStatus: PASS\nCheckpoint: x\n")
        return self.mb("report", "--status", status, "--body-file", path, env=env)

    def test_fix09_the_report_is_refused_while_a_steer_has_no_ack_and_filed_after_it(self):
        steer = self.message("steer", "Steer: one\n")
        out = self.report()
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"steer #{steer} has no ack: run the inbox command", out.stderr)
        self.assertEqual(self.mb("ack", str(steer), "--action", "a", "--action", "b").returncode, 2)  # one line only
        self.assertEqual([r for r in self.rows() if r["kind"] == "task"], [])
        self.mb("ack", str(steer), "--action", "ok")
        out = self.report("ISSUES")
        self.assertEqual(out.returncode, 0, out.stderr)
        (row,) = [r for r in self.rows() if r["kind"] == "task"]
        self.assertEqual((row["status"], row["author"], row["attempt"], row["body"]), ("ISSUES", "task-1-1", 1, "Task: 1\nStatus: PASS\nCheckpoint: x\n"))
        self.assertIn(f"result #{row['id']} filed for task {self.task} attempt 1: ISSUES", out.stdout)
        self.assertEqual(self.report("two words").returncode, 2)  # one word, as tg needs
        self.assertEqual(len([r for r in self.rows() if r["kind"] == "task"]), 1)

    def write_file(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def test_summary_the_worker_report_is_filed_with_its_own_summary_text_or_the_built_one(self):
        base = "Task: 1\nStatus: PASS\n%sHead: c9c6c29" + "0" * 33 + "\nRan: make test\nFiles: a.py, b.py\nCheckpoint: x\n"
        written = base % "Summary: Export keeps the header row now.\nBefore: it dropped it.\n"
        built = base % ""
        self.assertEqual(self.mb("report", "--status", "PASS", "--body-file", self.write_file("a.md", written)).returncode, 0)
        self.assertEqual(self.mb("report", "--status", "PASS", "--body-file", self.write_file("b.md", built)).returncode, 0)
        first, second = [r for r in self.rows() if r["kind"] == "task"]
        self.assertEqual((first["body"], first["summary"]), (written, "Export keeps the header row now.\nBefore: it dropped it."))
        self.assertEqual((second["body"], second["summary"]), (built, "✅ PASS · head c9c6c29 · 2 files changed · 1 command ran"))

    def test_summary_an_unreadable_report_file_is_left_to_tg_to_refuse(self):
        out = self.mb("report", "--status", "PASS", "--body-file", os.path.join(self.dir, "missing.md"))
        self.assertEqual(out.returncode, 1)
        self.assertIn("cannot read body", out.stderr)

    def test_summary_a_long_ask_is_filed_with_a_one_line_summary_and_a_short_one_without(self):
        self.mb("ask", "--file", self.question())
        self.mb("ask", "--file", self.question(text="Question: " + "which endpoint " * 30 + "?\nDefault: v2\nBlocking: no\n"))
        short, long = self.rows("ask")
        self.assertEqual(short["summary"], "")
        self.assertTrue(long["summary"].startswith("❓ which endpoint") and long["summary"].endswith("…"))

    def test_summary_file_verify_files_the_verifier_report_with_a_summary(self):
        text = "Task: 1\nStatus: PASS\nVerdict: test-verified\nHead: abc1234\nCheckpoint: x\n"
        path = self.write_file("verify.md", text)
        out = subprocess.run([sys.executable, MAILBOX, "file-verify", "--tg", TG, "--db", self.db,
                              "--project", "demo", "--task", str(self.task), "--attempt", "1", "--by", "verify-1-1",
                              "--status", "PASS", "--body-file", path], capture_output=True, text=True, env=self.env)
        self.assertEqual(out.returncode, 0, out.stderr)
        (row,) = self.rows("verify")
        self.assertEqual((row["author"], row["attempt"], row["body"], row["summary"]), ("verify-1-1", 1, text, "✅ test-verified · head abc1234"))
        self.assertIn(f"result #{row['id']} filed for task {self.task} attempt 1: PASS", out.stdout)

    def file_verify(self, tg, *extra):
        path = self.write_file("verify.md", "Status: PASS\nVerdict: test-verified\nHead: abc1234\n")
        return subprocess.run([sys.executable, MAILBOX, "file-verify", "--tg", tg, "--db", self.db,
                               "--project", "demo", "--task", str(self.task), "--attempt", "1", "--by", "verify-1-1",
                               "--status", "PASS", "--body-file", path, *extra], capture_output=True, text=True, env=self.env)

    def test_summary_file_verify_refuses_a_tg_that_is_not_a_file(self):
        out = self.file_verify(os.path.join(self.dir, "no-tg.py"))
        self.assertEqual(out.returncode, 2)
        self.assertIn("--tg must be", out.stderr)
        self.assertEqual(self.rows("verify"), [])

    def test_summary_file_verify_takes_a_tg_with_any_file_name(self):
        shutil.copytree(os.path.dirname(TG), os.path.join(self.dir, "scripts"), ignore=shutil.ignore_patterns("__pycache__"))
        renamed = os.path.join(self.dir, "scripts", "taskgraph-cli")
        os.rename(os.path.join(self.dir, "scripts", "tg.py"), renamed)
        out = self.file_verify(renamed)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.rows("verify")), 1)

    def test_summary_file_verify_ignores_the_python_and_lang_flags_of_older_briefs(self):
        out = self.file_verify(TG, "--python", "/usr/bin/python3", "--lang", "en")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.rows("verify")), 1)
        self.assertNotIn("--python", subprocess.run([sys.executable, MAILBOX, "file-verify", "--help"], capture_output=True, text=True).stdout)

    def test_fix09_an_answer_does_not_hold_the_report_only_a_steer_does(self):
        self.message("answer", "Re: #1\nAnswer: x\n", status="ANSWERED")
        self.assertEqual(self.report().returncode, 0)

    def test_fix10_the_report_waits_for_the_task_lock_and_the_lock_gives_up(self):
        lock = os.path.join(self.dir, "locks", "task-1.lock")
        holder = subprocess.Popen([sys.executable, "-c", "import fcntl,os,sys,time\n"
                                   "os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)\n"
                                   "fh = open(sys.argv[1], 'a+'); fcntl.flock(fh, fcntl.LOCK_EX)\n"
                                   "print('locked', flush=True); time.sleep(2)", lock], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "locked")
            with self.assertRaises(mailbox.Fail) as caught:
                with mailbox.locked(lock, seconds=0.3):
                    pass
            self.assertIn("holds", str(caught.exception))
            start = time.monotonic()
            out = self.report()  # waits until the holder lets go
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertGreater(time.monotonic() - start, 1.0)
        finally:
            holder.wait()
            holder.stdout.close()

    def test_r4_6_the_report_lock_wait_is_under_the_bash_limit_and_a_bad_lock_path_is_a_clear_error(self):
        saved = os.environ.pop("AGENTIC_TEAM_LOCK_SECONDS", None)
        try:
            self.assertEqual(mailbox.lock_seconds(90), 90)
            os.environ["AGENTIC_TEAM_LOCK_SECONDS"] = "1.5"
            self.assertEqual(mailbox.lock_seconds(90), 1.5)
        finally:
            os.environ.pop("AGENTIC_TEAM_LOCK_SECONDS", None)
            if saved is not None:
                os.environ["AGENTIC_TEAM_LOCK_SECONDS"] = saved
        with open(os.path.join(self.dir, "afile"), "w") as fh:
            fh.write("x")
        self.write_ctx(lock=os.path.join(self.dir, "afile", "locks", "task-1.lock"))  # a folder cannot be made under a file
        out = self.report()
        self.assertEqual(out.returncode, 1)
        self.assertIn("cannot open the lock file", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertEqual([r for r in self.rows() if r["kind"] == "task"], [])


    # --- C2: safe retries (result keys)

    def test_r5_a_report_run_twice_gives_one_row(self):
        first = self.report()
        self.assertEqual(first.returncode, 0, first.stderr)
        again = self.report()
        self.assertEqual(again.returncode, 0, again.stderr)
        (row,) = [r for r in self.rows() if r["kind"] == "task"]
        self.assertRegex(row["key"], r"^task:%d:a1:r0:PASS:none:[0-9a-f]{12}$" % self.task)
        self.assertIn(f"result #{row['id']} is already filed", again.stdout)

    def test_r5_a_verdict_run_twice_gives_one_row_keyed_by_head_and_revision(self):
        self.tg("edit", str(self.task), "--meta", "revision=2")
        self.assertEqual(self.file_verify(TG).returncode, 0)
        self.assertEqual(self.file_verify(TG).returncode, 0)
        (row,) = self.rows("verify")
        self.assertRegex(row["key"], r"^verify:%d:a1:r2:PASS:abc1234:[0-9a-f]{12}$" % self.task)

    def test_a_second_verifier_with_the_same_verdict_files_its_own_row(self):
        """`verify --again`: without its own row the Manager would wait for it forever."""
        self.assertEqual(self.file_verify(TG).returncode, 0)
        self.assertEqual(self.file_verify(TG, "--by", "verify-1-1-2").returncode, 0)
        self.assertEqual([r["author"] for r in self.rows("verify")], ["verify-1-1", "verify-1-1-2"])

    def test_r6_an_edited_report_body_files_a_new_row(self):
        path = os.path.join(self.dir, "report.md")
        for text in ("Task: 1\nStatus: PASS\nHead: abc1234\n", "Task: 1\nStatus: PASS\nHead: abc1234\nDeviations: none\n"):
            with open(path, "w") as fh:
                fh.write(text)
            self.assertEqual(self.mb("report", "--status", "PASS", "--body-file", path).returncode, 0)
        rows = [r for r in self.rows() if r["kind"] == "task"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({r["key"] for r in rows}), 2)

    def test_m2_an_ask_run_twice_is_one_row_and_does_not_use_up_the_cap(self):
        self.write_ctx(asks_cap=1)
        self.assertEqual(self.mb("ask", "--file", self.question()).returncode, 0)
        again = self.mb("ask", "--file", self.question())
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("already filed", again.stdout)
        (ask,) = self.rows("ask")
        self.assertRegex(ask["key"], r"^ask:%d:a1:n0:[0-9a-f]{12}$" % self.task)
        other = self.mb("ask", "--file", self.question(text="Question: another?\nDefault: d\n"))
        self.assertEqual(other.returncode, 2)  # a different question still meets the cap

    def test_m2_the_same_question_after_an_answer_is_a_new_ask(self):
        self.write_ctx(asks_cap=3)
        self.assertEqual(self.mb("ask", "--file", self.question()).returncode, 0)
        (ask,) = self.rows("ask")
        self.message("answer", f"Re: #{ask['id']}\nAnswer: v2\n", status="ANSWERED")
        self.assertEqual(self.mb("ask", "--file", self.question()).returncode, 0)
        keys = [r["key"] for r in self.rows("ask")]
        self.assertEqual(len(keys), 2)
        self.assertRegex(keys[1], r"^ask:%d:a1:n1:" % self.task)


if __name__ == "__main__":
    unittest.main()
