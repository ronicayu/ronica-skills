"""The merge rules, the owner-approved orders and `run.py pr-merge`, through the run.py command line.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import datetime
import json
import os
import re
import signal
import subprocess
import unittest

import test_run as T

import merge_rules as mrules

ON = '[merge_rules]\nenabled = true\nhold_paths = ["**/migrations/**", "**/CODEOWNERS", "**/.gitattributes"]\n'
CLOSE = ("--verdict", "test-verified", "--ran", "make test")
MERGE = "MERGE: verified branches into main\n"


class HitsTest(unittest.TestCase):
    RULES = {"hold_paths": mrules.HOLD_PATHS, "test_globs": mrules.TEST_GLOBS, "max_files": 3, "max_lines": 10}

    def hits(self, *entries, lines=0, **over):
        return mrules.hits({**self.RULES, **over}, entries, {"a.txt": (lines, 0), "logo.png": (None, None)})

    def edits(self, *entries, deleted=1, patch=""):
        return mrules.test_edits(self.RULES, entries, {old: (1, deleted) for _, old, _ in entries}, lambda paths: patch)

    def change(self, status, old, new=None):
        return status, old, new or old

    def test_a_hold_path_hits_by_its_new_and_by_its_old_path(self):
        for path in ("CODEOWNERS", "docs/CODEOWNERS", ".github/workflows/ci.yml", ".gitlab-ci.yml", "web/.gitattributes",
                     ".mcp.json", ".claude/agentic-team/pr-manager.md",
                     ".agentic-team.toml", ".agentic-team.local.toml", ".agentic-team/standing-orders.md", ".claude/settings.json",
                     ".claude/settings.local.json", ".claude/hooks/x.py", ".githooks/pre-push", ".husky/pre-commit"):
            with self.subTest(path):
                self.assertEqual(self.hits(self.change("M", path)), [f"hold path {path}"])
        self.assertEqual(self.hits(self.change("R", "tmp/a", ".githooks/a")), ["hold path .githooks/a"])
        self.assertEqual(self.hits(self.change("R", ".githooks/a", "tmp/a")), ["hold path .githooks/a"])
        for path in ("db/migrations/0001.sql", ".claude/skills/verify/SKILL.md", ".claude/agentic-team/roles/x.md", "tests/test_a.py", "docs/CODEOWNERS.md"):
            with self.subTest(path):
                self.assertEqual(self.hits(self.change("M", path)), [])

    def test_the_limits_hit_above_them_and_zero_turns_one_off(self):
        four = [self.change("A", f"f{i}") for i in range(4)]
        self.assertEqual(self.hits(*four[:3], lines=10), [])
        self.assertEqual(self.hits(*four, lines=11), ["more files than max_files", "more lines than max_lines"])
        self.assertEqual(self.hits(*four, lines=11, max_files=0, max_lines=0), [])

    def test_an_existing_test_that_loses_lines_or_goes_away_needs_a_verifier(self):
        test = "tests/test_a.py"
        for name, entry, deleted, needs in (
                ("lines removed", self.change("M", test), 1, True), ("lines only added", self.change("M", test), 0, False),
                ("a binary snapshot", self.change("M", test), None, True), ("deleted", self.change("D", test), 0, True),
                ("another file type", self.change("T", test), 0, True), ("a new test", self.change("A", test), 0, False),
                ("a pure rename", self.change("R", test, "tests/test_b.py"), 0, False),
                ("a rename with lines removed", self.change("R", test, "tests/test_b.py"), 1, True),
                ("a rename to a name that is no test", self.change("R", test, "old/a.py"), 0, True),
                ("a source file", self.change("M", "src/a.py"), 1, False)):
            with self.subTest(name):
                self.assertEqual(self.edits(entry, deleted=deleted), [entry[1]] if needs else [])

    def test_the_default_test_globs_cover_every_js_and_ts_extension(self):
        for name in ("test", "spec"):
            for ext in ("ts", "tsx", "mts", "cts", "js", "jsx", "mjs", "cjs"):
                path = f"ui/x.{name}.{ext}"
                with self.subTest(path):
                    self.assertEqual(self.edits(self.change("M", path)), [path])
        self.assertEqual(self.edits(self.change("M", "ui/spec.ts"), self.change("M", "ui/x.test.json")), [])

    def test_an_added_line_that_switches_a_test_off_needs_a_verifier(self):
        for line in ("pytestmark = pytest.mark.skip", '@pytest.mark.skipif(sys.platform == "darwin", reason="x")',
                     "    pytest.param(1, marks=mark.xfail),", "@unittest.skip", "@skipUnless(FAST, 'slow')", "@expectedFailure",
                     'pytest.skip("later", allow_module_level=True)', "self.skipTest('x')", "raise unittest.SkipTest('x')",
                     "np = pytest.importorskip('numpy')", "it.only('a', () => {", "describe.skip(`a`, () => {",
                     "test.skip.each([1])('a', f)", "it.todo('a')", "test.fixme('a', f)", "xit('a', f)", "fdescribe('a', f)",
                     '\tt.Skip("flaky")', "\tt.SkipNow()", "\tt.Skipf(why)", "#[ignore]", '#[ignore = "slow"]',
                     "#[cfg_attr(windows, ignore)]"):
            with self.subTest(line):
                patch = f"diff --git a/tests/t b/tests/t\n--- a/tests/t\n+++ b/tests/t\n@@ -0,0 +1 @@\n+{line}\n"
                self.assertEqual(self.edits(self.change("M", "tests/t"), deleted=0, patch=patch), ["tests/t"])
                self.assertEqual(self.edits(self.change("A", "tests/t"), deleted=0, patch=patch), [])

    def test_other_added_lines_need_none(self):
        for line in ("def test_skips_a_blank_line():", "skipped = rows.skipped()", "# skip the header row", "model.fit(x, y)",
                     "fit(x, y)", "outfit('a')", "exit(1)", "only = 3", "self.assertTrue(x.is_only)", "let ignored = true;",
                     "#[test]", "benchmark.skipped", "t.Skipped()"):
            with self.subTest(line):
                patch = f"--- a/tests/skip.only.t\n+++ b/tests/pytest.mark.skip\n@@ -0,0 +1 @@\n+{line}\n"
                self.assertEqual(self.edits(self.change("M", "tests/t"), deleted=0, patch=patch), [])

    def test_any_new_or_changed_test_configuration_needs_a_verifier(self):
        for path in ("conftest.py", "tests/conftest.py", "pytest.ini", "tox.ini", "web/jest.config.js", "vitest.config.mts",
                     "playwright.config.ts"):
            for status in "AMDR":
                with self.subTest(path, status=status):
                    self.assertEqual(self.edits(self.change(status, path), deleted=0), [path])
        self.assertEqual(self.edits(self.change("R", "src/x.py", "conftest.py"), deleted=0), ["conftest.py"])
        self.assertEqual(self.edits(self.change("M", "pyproject.toml"), self.change("M", "src/pytest_ini.py")), [])

    def test_only_the_exact_line_is_the_level_of_the_pr_manager(self):
        for lines, level in ((["MERGE: pr-manager"], "pr-manager"), (["3. MERGE: pr-manager"], "pr-manager"),
                             (["MERGE: pr-manager may merge"], "any"), (["MERGE: pr-manager", "MERGE: any"], "any"),
                             (["merge nothing"], "none")):
            with self.subTest(lines):
                self.assertEqual(mrules.merge_level(lines), level)

    def test_rename_records_and_line_counts_of_git(self):
        self.assertEqual(mrules.parse_names("M\0a\0R100\0old\0new\0"), [("M", "a", "a"), ("R", "old", "new")])
        self.assertEqual(mrules.parse_counts("2\t1\ta\0-\t-\tbin\0" "3\t0\t\0old\0new\0"),
                         {"a": (2, 1), "bin": (None, None), "old": (3, 0)})


class Base(T.Base):
    advance_main = T.PrTest.advance_main

    def put(self, wt, name, text="x\n"):
        os.makedirs(os.path.dirname(os.path.join(wt, name)) or wt, exist_ok=True)
        return self.wt_commit(wt, name, text)

    def closed_task(self, files=("db/migrations/0001.sql",), task=None, **meta):
        """A task whose worker committed `files` and passed, closed with a passing verdict. Returns (task, events)."""
        task = task or self.running_task(base=json.dumps(self.git("rev-parse", "HEAD")), **meta)
        wt = self.task_wt(task)
        for name in files:
            head = self.put(wt, name)
        self.pass_report(task, wt=wt, head=head)
        self.agents(self.finished(f"task-{task}"))
        return task, self.events("close", str(task), *CLOSE)

    def decision_of(self, task):
        return self.meta(task)["merge_hold"]["decision"]

    def launch_mark(self, task, seconds_old):
        """A `launching` mark of a round that started no session."""
        at = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=seconds_old))
        entry = {"kind": "task", "name": f"task-{task}-gone", "attempt": 1, "worktree": self.wt_path(f"task-{task}")}
        self.tg("edit", str(task), "--meta", "launching=" + json.dumps(
            {"attempt": 1, "at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "event": "round", "entry": entry}))

    def answer(self, did, choice="approve"):
        self.ok("decide", str(did), "--choice", choice)

    def resumable(self, task):
        """Give the task's worker session the full id and the transcript that a resume needs."""
        self.record_sessions(task, {**self.entry(task), "sessionId": "sid-worker"})
        folder = os.path.join(self.home, ".claude", "projects",
                              re.sub(r"[^A-Za-z0-9]", "-", self.wt_path(f"task-{task}")))
        os.makedirs(folder)
        with open(os.path.join(folder, "sid-worker.jsonl"), "w") as fh:
            fh.write(T.transcript(10))

    def approved_values(self):
        """The values of the newest decision about the orders that the owner approved."""
        for did in sorted(self.orders_decisions(), reverse=True):
            answers = [r["body"] for r in self.tg("result", "ls", str(did)) if r["status"] in ("DECIDED", "OVERRIDE")]
            if answers and "Choice: approve" in answers[-1]:
                return self.tg("show", str(did))["meta"]["hold_values"]
        self.fail("no approved values")

    def reread(self, did, choice):
        self.ok("decide", str(did), "--override", "--choice", choice)

    def on_main(self, name):
        return subprocess.run(["git", "-C", self.root, "cat-file", "-e", f"main:{name}"], capture_output=True).returncode == 0


class LocalHoldTest(Base):
    def setUp(self):
        super().setUp()
        self.write_config(ON)
        self.orders(MERGE)

    def test_prime_says_that_record_acts_on_an_approved_hold(self):
        task, events = self.closed_task()
        self.answer(self.decision_of(task))
        before = self.meta(task)
        out = self.ok("prime").stdout
        for text in ("hold-approved", "not recorded yet", "record acts here"):
            self.assertIn(text, out)
        self.assertNotIn("ready to merge", out)
        self.assertEqual(self.meta(task), before)
        self.assertFalse(self.on_main("db/migrations/0001.sql"))

    def sendable(self, **kw):
        """A held task whose worker session can be resumed, its row idle and alive as a kept session is."""
        self.env["FAKE_CLAUDE_STOP_CLEARS_STATUS"] = "1"
        task = self.running_task(base=json.dumps(self.git("rev-parse", "HEAD")), **kw)
        self.resumable(task)
        wt = self.task_wt(task)
        head = self.put(wt, "db/migrations/0001.sql")
        self.pass_report(task, wt=wt, head=head)
        self.agents(self.row(f"task-{task}", status="idle", state="working", pid=4242, sessionId="sid-worker"))  # close stops it
        return task, wt

    def send_back(self, task, why="name the column user_id"):
        note = os.path.join(self.root, ".agentic-team", "note.txt")
        with open(note, "w") as fh:
            fh.write(why)
        self.ok("decide", str(self.decision_of(task)), "--choice", "back", "--note-file", note)

    def test_a_change_that_is_sent_back_is_revised_by_the_same_worker_and_judged_again(self):
        self.write_config(ON + "[verify]\nrevisions_per_attempt = 0\n")  # the owner's finding needs no cap
        task, wt = self.sendable()
        self.events("close", str(task), *CLOSE)
        first = self.decision_of(task)
        self.send_back(task)

        events = self.events("record")
        held = self.one(events, "held")
        self.assertIn("name the column user_id", held["detail"])
        self.assertEqual(held["next"], f"revise: run.py revise {task}")
        self.assertEqual((self.meta(task)["phase"], self.meta(task)["verdict"]), ("verdict_failed", "verify-failed"))
        self.assertNotIn("gates", self.meta(task))
        rows = [r["body"] for r in self.tg("result", "ls", str(task)) if r["status"] == "STOPPED"]
        self.assertIn("Reason: close", rows[-1])
        for _ in range(2):  # the pause that close left is committed first, and never turns into a new attempt
            events = self.events("record")
            self.assertEqual([e for e in events if "run.py launch" in str(e.get("next"))], [])
        self.assertEqual(self.one(events, "unclosed")["next"], f"revise: run.py revise {task}")

        events = self.events("revise", str(task))
        self.one(events, "revised")
        self.assertEqual((self.meta(task)["attempt"], self.meta(task)["revision"]), (1, 1))
        self.assertEqual(self.calls("--bg")[-1][:3], ["--bg", "--resume", "sid-worker"])
        steer = [r for r in self.tg("result", "ls", str(task)) if r["kind"] == "steer"][-1]["body"]
        self.assertIn("name the column user_id", steer)
        self.assertIn("hold path db/migrations/0001.sql", steer)

        head = self.put(wt, "db/migrations/0001.sql", "user_id\n")
        self.pass_report(task, wt=wt, head=head)
        self.agents()
        events = self.events("close", str(task), *CLOSE)
        self.one(events, "held")
        self.assertNotEqual(self.decision_of(task), first)
        self.assertFalse(self.on_main("db/migrations/0001.sql"))
        self.answer(self.decision_of(task))
        self.one(self.events("record"), "merged")
        self.assertTrue(self.on_main("db/migrations/0001.sql"))

    def test_a_sent_back_change_that_is_merged_all_the_same_is_recorded(self):
        task, _ = self.sendable()
        self.events("close", str(task), *CLOSE)
        self.send_back(task)
        self.events("record")
        self.git("merge", "-q", "--no-ff", "-m", "by hand", f"worktree-task-{task}")
        events = self.events("record")
        self.one(events, "merged-past-hold")
        self.assertEqual(self.status_of(task), "done")

    def test_the_owner_picks_one_of_the_choices_and_puts_words_in_the_note(self):
        task, _ = self.closed_task()
        path = os.path.join(self.root, ".agentic-team", "words.txt")
        with open(path, "w") as fh:
            fh.write("fine by me, ship it")
        out = self.run_cmd("decide", str(self.decision_of(task)), "--custom-file", path)
        self.assertEqual(out.returncode, 2, out.stdout)
        self.assertIn("--choice approve or --choice back", out.stderr)
        self.assertIn("--note-file", out.stderr)

    def test_an_approval_after_the_send_back_closes_the_task(self):
        task, wt = self.sendable()
        self.events("close", str(task), *CLOSE)
        self.send_back(task)
        self.events("record")
        self.reread(self.decision_of(task), "approve")
        self.events("record")
        self.assertIn(f"run.py close {task}", self.one(self.events("record"), "unclosed")["next"])
        events = self.events("close", str(task), *CLOSE)
        self.one(events, "hold-approved")
        self.one(events, "merged")

    def test_a_changed_diff_asks_again(self):
        task, _ = self.closed_task()
        first = self.decision_of(task)
        self.answer(first)
        self.put(self.wt_path(f"task-{task}"), "db/migrations/0001.sql", "y\n")
        events = self.events("record")
        self.one(events, "held")
        self.assertNotEqual(self.decision_of(task), first)
        self.assertFalse(self.on_main("db/migrations/0001.sql"))

    def test_a_change_of_whitespace_alone_asks_again(self):
        task, _ = self.closed_task(files=("db/migrations/0001.py",))
        first = self.decision_of(task)
        self.answer(first)
        self.put(self.wt_path(f"task-{task}"), "db/migrations/0001.py", "    x\n")
        self.one(self.events("record"), "held")
        self.assertNotEqual(self.decision_of(task), first)

    def test_a_fix_round_and_an_abandon_withdraw_the_open_question(self):
        for command in ("round", "abandon"):
            with self.subTest(command):
                self.orders(MERGE)
                self.git("checkout", "-q", "main")
                path = f"db/migrations/{command}.sql"
                task, _ = self.closed_task(files=(path,))
                did = self.decision_of(task)
                if command == "round":
                    self.git("checkout", "-q", "main")
                    os.makedirs(os.path.join(self.root, "db", "migrations"), exist_ok=True)
                    self.commit_file(path, "another\n")
                self.ok(command, str(task), *(("rebase",) if command == "round" else ("superseded", "--why", "not needed")))
                self.assertEqual(self.tg("show", str(did))["status"], "done")
                self.assertIn("Withdrawn", self.tg("show", str(did))["notes"])

class OrdersTest(Base):
    def test_a_new_merge_line_waits_for_the_owner_and_stop_does_not(self):
        self.events("record")
        self.orders(MERGE, approved=False)
        task, events = self.closed_task(files=("a.txt",))
        self.assertIn('MERGE: "none" -> "any"', self.one(events, "orders-changed")["detail"])
        self.assertEqual(self.named(events, "merged"), [])
        self.assertFalse(self.on_main("a.txt"))
        (did,) = [d["id"] for d in self.tg("ls", "--type", "decision")]

        self.orders("STOP: wait\n" + MERGE, approved=False)
        out = self.run_cmd("launch", str(self.add_task()))
        self.assertEqual(out.returncode, 3, out.stderr)

        self.orders(MERGE, approved=False)
        self.answer(did)
        events = self.events("record")
        self.assertIn("approved by operator via cli", self.one(events, "orders-approved")["detail"])
        self.assertEqual(self.approved_values()["merge"], "any")

    def test_a_limit_set_to_zero_waits_and_a_lower_one_applies_at_once(self):
        self.write_config(ON)
        self.events("record")
        self.write_config(ON + "max_files = 1\n")
        self.assertEqual(self.named(self.events("record"), "orders-changed"), [])
        self.assertEqual(self.approved_values()["merge_rules"]["max_files"], 1)

        self.write_config(ON + "max_files = 0\n")
        self.assertIn("max_files 1 -> 0", self.one(self.events("record"), "orders-changed")["detail"])
        _, events = self.closed_task(files=("a.txt", "b.txt"))
        self.assertIn("more files than max_files", self.one(events, "held")["detail"])

    def test_the_orders_decision_takes_a_choice_only(self):
        self.write_config(ON)
        self.events("record")
        self.write_config("")
        self.events("record")
        (did,) = [d["id"] for d in self.tg("ls", "--type", "decision")]
        path = os.path.join(self.root, ".agentic-team", "words.txt")
        with open(path, "w") as fh:
            fh.write("yes, turn it off")
        out = self.run_cmd("decide", str(did), "--custom-file", path)
        self.assertEqual(out.returncode, 2, out.stdout)
        self.assertIn("--choice approve or --choice keep", out.stderr)

    def test_an_approval_that_the_owner_takes_back_ends(self):
        self.events("record")
        self.orders(MERGE, approved=False)
        self.events("record")
        (did,) = [d["id"] for d in self.tg("ls", "--type", "decision")]
        self.answer(did)
        self.events("record")
        self.assertEqual(self.approved_values()["merge"], "any")
        self.reread(did, "keep")
        self.assertIn("did not approve", self.one(self.events("record"), "orders-changed")["detail"])
        self.assertEqual(self.approved_values()["merge"], "none")

    def test_stored_values_that_cannot_be_read_merge_nothing(self):
        self.orders(MERGE)
        self.events("record")
        (did,) = self.orders_decisions()
        self.tg("edit", str(did), "--meta", 'hold_values={"merge": "all"}')
        _, events = self.closed_task(files=("a.txt",))
        self.one(events, "orders-changed")
        self.assertEqual(self.named(events, "merged"), [])

    def test_a_decision_that_run_py_did_not_open_is_named_while_it_counts(self):
        self.events("record")
        (first,) = self.orders_decisions()
        self.orders(MERGE, approved=False)
        values = {**self.approved_values(), "merge": "any"}
        options = [{"key": "approve", "label": "Yes"}, {"key": "keep", "label": "No"}]
        did = self.tg("add", "Fine", "--type", "decision", "--meta", "hold_for=orders", "hold_values=" + json.dumps(values),
                      "decider=operator", "options=" + json.dumps(options))["id"]
        self.answer(did)
        for _ in range(2):
            warn = self.one(self.events("record"), "warn")
            self.assertIn(f"run.py did not open decision #{did} about the orders, whose values are in force: approved by operator", warn["detail"])
        self.assertIn(f"decide {did} --choice keep --override", warn["next"])
        self.reread(did, "keep")
        events = self.events("record")
        self.assertEqual(self.named(events, "warn"), [])
        self.one(events, "orders-changed")
        self.assertEqual(self.approved_values(), self.tg("show", str(first))["meta"]["hold_values"])

    def test_a_dropped_acceptance_is_seen(self):
        self.events("record")
        (did,) = self.orders_decisions()
        self.tg("reopen", str(did))
        self.tg("drop", str(did), "--why", "x")
        self.assertIn(f"#{did} shows", self.one(self.events("record"), "warn")["detail"])

    def test_record_reads_the_answers_of_all_holds_at_once(self):
        self.write_config(ON)
        self.events("record")
        tasks = [self.closed_task(files=(f"db/migrations/{i}.sql",))[0] for i in range(3)]
        log, wrapper = os.path.join(self.dir, "tg.log"), os.path.join(self.dir, "tgwrap.py")
        with open(wrapper, "w") as fh:
            fh.write(f"import os, sys\nopen({log!r}, 'a').write(' '.join(sys.argv) + '\\n')\n"
                     f"os.execv(sys.executable, [sys.executable, {T.TG!r}, *sys.argv[1:]])\n")
        out = subprocess.run([T.sys.executable, T.RUN, "--root", self.root, "--tg", wrapper, "--json", "record"],
                             cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.named(json.loads(out.stdout), "held")), len(tasks))
        with open(log) as fh:
            calls = fh.read().splitlines()
        self.assertEqual(len([c for c in calls if "--fresh" in c]), 1, calls)
        for task in tasks:
            self.assertEqual([c for c in calls if f"--full {self.decision_of(task)}" in c], [])

    def test_record_does_not_wait_long_for_a_task_that_another_command_holds(self):
        task = self.running_task()
        self.agents(self.row(f"task-{task}"))
        holder = self.hold_lock(f"task-{task}.lock", 60)
        try:
            self.assertEqual(self.one(self.events("record"), "locked")["task"], task)
            self.assertIsNone(holder.poll())  # the lock was held all the time
        finally:
            holder.kill()
            self.release(holder)


class EditedTestsTest(Base):
    """A change that edits existing tests goes to a verifier, whatever its risk, and never to the owner."""

    def setUp(self):
        super().setUp()
        self.write_config(ON)
        self.orders(MERGE)
        self.commit_file("test_a.py", "assert one\nassert two\n")

    def passed(self, text="assert one\n", task=None, **meta):
        """A task whose worker wrote `text` to the existing test and passed. Returns (task, its head)."""
        task = task or self.running_task(base=json.dumps(self.git("rev-parse", "HEAD")), **meta)
        wt = self.task_wt(task)
        head = self.put(wt, "test_a.py", text)
        self.pass_report(task, wt=wt, head=head)
        self.agents(self.finished(f"task-{task}"))
        return task, head

    def judged(self, task, head, by="verify-1-1"):
        self.add_result(task, "PASS", f"Status: PASS\nVerdict: test-verified\nHead: {head}\n", kind="verify", by=by)

    def refused(self, *args):
        out = self.run_cmd(*args)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        return out.stderr

    def test_a_test_that_only_grows_needs_no_verdict(self):
        task, _ = self.passed("assert one\nassert two\nassert three\n")
        self.assertIn("rerun VERIFY", self.one(self.events("record"), "arrived")["next"])
        self.one(self.events("close", str(task), *CLOSE), "merged")

    def test_a_skip_marker_among_added_lines_names_its_file_only(self):
        self.commit_file("test_[b].py", "assert b\n")  # the brackets are no glob
        self.commit_file("test_c.py", "assert c\n")
        task = self.running_task(base=json.dumps(self.git("rev-parse", "HEAD")))
        self.put(self.task_wt(task), "test_[b].py", "assert b\npytestmark = pytest.mark.skip\n")
        self.put(self.task_wt(task), "test_c.py", "assert c\nassert d\n")
        self.passed("assert one\nassert two\nassert three\n", task=task)
        self.assertEqual(self.one(self.events("record"), "arrived")["next"],
                         f"run.py verify {task} (it edits existing tests or test configuration: test_[b].py)")

    def test_a_verdict_does_not_cover_another_change_to_the_test(self):
        task, head = self.passed()
        self.judged(task, head)
        later = self.put(self.task_wt(task), "test_a.py", "assert True\n")
        said = self.refused("close", str(task), "--ref", later)
        self.assertIn(f"the verifier judged {head[:7]}, and {later[:7]} is another change that edits existing tests or test configuration: test_a.py", said)
        self.pass_report(task, wt=self.task_wt(task), head=later)
        self.assertNotEqual(self.run_cmd("close", str(task)).returncode, 0)
        self.assertNotIn("merged_at", self.meta(task))

    def test_a_verdict_covers_the_same_change_on_another_base(self):
        task, head = self.passed()
        self.judged(task, head)
        self.commit_file("other.txt", "x\n")
        wt = self.task_wt(task)
        self.git("rebase", "-q", "main", cwd=wt)
        self.one(self.events("close", str(task)), "merged")


class HoldRateTest(Base):
    def config(self, *args):
        return subprocess.run([T.sys.executable, os.path.join(os.path.dirname(T.RUN), "config.py"), "--root", self.root, *args],
                              capture_output=True, text=True)

    def rate(self, *args):
        out = self.config("hold-rate", *args)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.splitlines()

    def test_it_counts_past_merges_by_rule_and_writes_nothing(self):
        self.commit_file("test_a.py", "assert one\nassert two\n")
        os.makedirs(os.path.join(self.root, "db", "migrations"))
        self.commit_file("db/migrations/1.sql", "x\n")
        self.commit_file("CODEOWNERS", "* @me\n")
        self.commit_file("test_a.py", "assert one\n")
        before = self.git("for-each-ref"), self.git("status", "--porcelain"), sorted(os.listdir(os.path.join(self.root, ".git")))

        lines = self.rate("--last", "4")
        self.assertRegex(lines[0], r"^4 commits of main, \d{4}-\d\d-\d\d to \d{4}-\d\d-\d\d; \[merge_rules\] is off$")
        self.assertEqual(lines[1:], ["would wait for the owner: 1 of 4 (25%)", "  hold path CODEOWNERS: 1",
                                     "  hold path **/CODEOWNERS: 1",
                                     "would need a verifier, because they edit existing tests or test configuration: 1 of 4 (25%)"])
        self.write_config(ON + "max_lines = 1\n")
        lines = self.rate("--last", "4")
        self.assertTrue(lines[0].endswith("[merge_rules] is on"), lines)
        self.assertEqual(lines[1:-1], ["would wait for the owner: 3 of 4 (75%)", "  hold path **/migrations/**: 1",
                                       "  hold path **/CODEOWNERS: 1", "  more than 1 lines: 1"])
        self.write_config()
        self.assertEqual((self.git("for-each-ref"), self.git("status", "--porcelain"),
                          sorted(os.listdir(os.path.join(self.root, ".git")))), before)

    def test_in_pr_mode_it_reads_the_remote_branch_as_the_clone_has_it(self):
        self.commit_file("a.txt", "x\n")
        self.pr_config('base = "main"\n')
        self.commit_file("CODEOWNERS", "* @me\n")  # on the local branch only
        lines = self.rate("--last", "1")
        self.assertIn("1 commits of origin/main", lines[0])
        self.assertEqual(lines[1], "would wait for the owner: 0 of 1 (0%)")
        self.write_config('[merge]\nmode = "pr"\nbase = "gone"\n')
        out = self.config("hold-rate")
        self.assertEqual(out.returncode, 2, out.stdout)
        self.assertIn("this clone has no refs/remotes/origin/gone: git fetch origin", out.stderr)
        self.pr_config()
        self.assertIn("this clone has no refs/remotes/origin/HEAD: git remote set-head origin -a", self.config("hold-rate").stderr)


class PrMergeTest(Base):
    def setUp(self):
        super().setUp()
        self.pr_config(ON)
        self.orders("MERGE: pr-manager\n")

    def fake(self, head, merge_state="CLEAN", **state):
        labels = "api -X {} repos/{{owner}}/{{repo}}/issues/1/labels"
        extra = {labels.format(verb): {"stdout": "[]", "exit": 0} for verb in ("POST", "DELETE")}
        self.fake_host(head=head, merge_state=merge_state, extra={**extra, **state.pop("extra", {})}, **state)

    def published(self, files=("db/migrations/0001.sql",), **meta):
        task = self.running_task(base=json.dumps(self.git("rev-parse", "HEAD")), **meta)
        wt = self.task_wt(task)
        for name in files:
            head = self.put(wt, name)
        self.pass_report(task, wt=wt, head=head)
        self.agents(self.finished(f"task-{task}"))
        self.fake(head, "UNKNOWN")
        self.ok("close", str(task), *CLOSE)
        return task, wt, head

    def refused(self, text, *args, code=2):
        out = self.run_cmd("pr-merge", *args)
        self.assertEqual(out.returncode, code, out.stdout + out.stderr)
        self.assertIn(text, out.stderr)
        self.assertEqual(self.merge_calls(), [])

    def push_branch(self, wt, task=1):
        self.git("push", "-q", "-f", "origin", f"HEAD:task-{task}", cwd=wt)
        return self.git("rev-parse", "HEAD", cwd=wt)

    def test_a_clean_request_with_a_hold_is_not_merged_and_says_held(self):
        self.orders(MERGE)
        task, wt, head = self.published()
        self.fake(head)
        events = self.events("record")
        self.one(events, "held")
        self.assertEqual(self.merge_calls(), [])
        self.assertIn("**Held**", self.comment_bodies()[-1])
        self.assertTrue(self.host_calls("api", "-X", "POST", "repos/{owner}/{repo}/issues/1/labels"))
        self.assertTrue(self.meta(task)["merge_hold"]["labelled"])

        self.answer(self.decision_of(task))
        self.fake(head, then={"state": "MERGED"})
        events = self.events("record")
        self.one(events, "merged")
        self.assertEqual(len(self.merge_calls()), 1)
        self.assertTrue(self.host_calls("api", "-X", "DELETE"))

    def test_a_request_that_is_sent_back_is_revised_on_the_same_request(self):
        self.orders(MERGE)
        task, wt, head = self.published()
        self.resumable(task)
        self.fake(head)
        self.events("record")
        self.ok("decide", str(self.decision_of(task)), "--choice", "back")
        events = self.events("record")
        self.assertIn("no reason given", self.one(events, "held")["detail"])
        self.assertEqual(self.meta(task)["phase"], "verdict_failed")
        self.assertEqual(self.merge_calls(), [])
        self.refused("#1", "1", "--head", head)

        self.events("revise", str(task))
        fixed = self.put(wt, "db/migrations/0001.sql", "fixed\n")
        self.pass_report(task, wt=wt, head=fixed)
        self.agents()
        self.fake(head)
        self.events("close", str(task), *CLOSE)
        self.assertEqual(self.git("ls-remote", "origin", f"refs/heads/task-{task}").split()[0], fixed)
        self.assertEqual((self.meta(task)["pr"], self.meta(task)["pushed"], self.meta(task)["merge_hold"]["state"]),
                         (1, fixed, "pending"))

    def test_an_approval_covers_the_same_diff_on_another_base_and_no_other_diff(self):
        task, wt, head = self.published()
        self.answer(self.decision_of(task))
        self.advance_main()
        self.git("fetch", "-q", "origin", "main")
        self.git("rebase", "-q", "origin/main", cwd=wt)
        rebased = self.push_branch(wt)
        self.assertNotEqual(rebased, head)
        changed = self.put(wt, "db/migrations/0001.sql", "drop table users;\n")
        self.push_branch(wt)
        self.fake(changed)
        self.refused(f"is not the head of PR #1 that #{task} was verified at, nor a rebase of it", "1", "--head", changed)
        self.tg("edit", str(task), "--meta", f"pushed={changed}")  # verified again: the approval is still for the first diff
        self.refused("no approval is for this diff", "1", "--head", changed)
        self.tg("edit", str(task), "--meta", f"pushed={head}")
        self.git("reset", "-q", "--hard", rebased, cwd=wt)
        self.push_branch(wt)
        self.fake(rebased)
        events = self.events("pr-merge", "1", "--head", rebased)
        self.assertIn("approved by operator", self.one(events, "hold-approved")["detail"])
        self.one(events, "pr-merged")
        self.assertEqual(self.meta(task)["merge_requested"], {"head": rebased, "by": "pr-manager"})
        (call,) = self.merge_calls()
        self.assertEqual(call[-2:], ["--match-head-commit", rebased])

    def test_a_merge_on_the_host_at_another_head_is_judged_by_what_landed(self):
        task, wt, head = self.published(files=("a.txt",))
        other = self.put(wt, "db/migrations/2.sql")
        self.push_branch(wt)
        self.git("fetch", "-q", "origin", "main")
        self.git("push", "-q", "origin", f"{other}:refs/heads/main")
        clone = os.path.join(self.dir, "landing")
        subprocess.run(["git", "clone", "-q", self.origin, clone], check=True)
        merge = self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit-tree", f"{other}^{{tree}}", "-p", f"{head}^",
                         "-p", other, "-m", "merge", cwd=clone)
        self.git("push", "-q", "-f", "origin", f"{merge}:refs/heads/main", cwd=clone)
        self.fake(other, state="MERGED", merge_commit=merge)
        events = self.events("record")
        self.assertIn("hold path db/migrations/2.sql", self.one(events, "merged-past-hold")["detail"])
        self.assertEqual(self.status_of(task), "done")

    def test_a_merge_on_the_host_of_a_rebase_of_the_approved_diff_is_not_past_the_hold(self):
        task, wt, head = self.published()
        self.answer(self.decision_of(task))
        self.advance_main()
        self.git("fetch", "-q", "origin", "main")
        self.git("rebase", "-q", "origin/main", cwd=wt)
        rebased = self.push_branch(wt)
        clone = os.path.join(self.dir, "clone")
        self.git("fetch", "-q", "origin", cwd=clone)
        self.git("merge", "-q", "--no-ff", "-m", "merge", rebased, cwd=clone)
        self.git("push", "-q", "origin", "main", cwd=clone)
        self.fake(rebased, state="MERGED", merge_commit=self.git("rev-parse", "HEAD", cwd=clone))
        events = self.events("record")
        self.one(events, "merged")
        self.assertEqual(self.named(events, "merged-past-hold"), [])
        self.assertEqual(self.meta(task)["pushed"], rebased)

    def test_a_stacked_request_waits_unasked_and_is_then_judged_on_its_own_change(self):
        parent, wt, base = self.published()
        child = self.add_task(start=True, depends=(parent,), attempt=1, base=json.dumps(base))
        self.record_sessions(child, self.entry(child))
        cwt = self.worktree(f"task-{child}", base)
        head = self.put(cwt, "child.txt")
        self.git("push", "-q", "origin", f"HEAD:task-{child}", cwd=cwt)
        self.tg("edit", str(child), "--meta", "pr=2", f"pr_branch=task-{child}", f"pushed={head}", "phase=awaiting_merge",
                "verdict=test-verified", f"verdict_ref={head}")
        view = {"pr view 2 --json": {"stdout": json.dumps(
            {"number": 2, "state": "OPEN", "headRefOid": head, "headRefName": f"task-{child}", "baseRefName": "main",
             "mergeStateStatus": "CLEAN"}), "exit": 0}}
        self.fake(base, extra=view)
        self.refused(f"#{child} waits for #{parent}", "2", "--head", head)
        self.assertNotIn("merge_hold", self.meta(child))
        self.assertNotIn("merge_requested", self.meta(child))

        self.answer(self.decision_of(parent))
        self.fake(base, extra=view)
        landed = self.advance_main(name="db-of-parent.txt")  # the parent lands squashed, with another change beside it
        clone = os.path.join(self.dir, "clone")
        os.makedirs(os.path.join(clone, "db", "migrations"))
        landed = self.commit_file("db/migrations/0001.sql", "x\n", cwd=clone)
        self.git("push", "-q", "origin", "HEAD:main", cwd=clone)
        self.tg("edit", str(parent), "--meta", "merged_at=2026-01-01T00:00:00Z", "merged_by=pr-manager", "phase=merged")
        self.tg("done", str(parent))
        self.one(self.events("pr-merge", "2", "--head", head), "pr-merged")

    def test_a_rerun_after_a_lost_reply_succeeds(self):
        task, wt, head = self.published(files=("a.txt",))
        self.fake(head)
        out = self.run_cmd("pr-merge", "1", "--head", head, env=dict(self.env, FAKE_HOST_KILLS_CALLER_AFTER="pr merge"))
        self.assertEqual(out.returncode, -signal.SIGKILL, out.stderr)
        self.assertEqual(self.meta(task)["merge_requested"]["by"], "pr-manager")
        self.fake(head, state="MERGED", merge_commit=head)
        self.assertIn("merged already", self.one(self.events("pr-merge", "1", "--head", head), "pr-merged")["detail"])
        self.assertEqual(len(self.merge_calls()), 1)
        self.one(self.events("record"), "merged")
        self.assertEqual(self.meta(task)["merged_by"], "pr-manager")

    def test_a_merge_the_host_refuses_takes_the_mark_off(self):
        task, wt, head = self.published(files=("a.txt",))
        self.fake(head, merge="not mergeable")
        out = self.run_cmd("pr-merge", "1", "--head", head)
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("not mergeable", out.stdout)
        self.assertNotIn("merge_requested", self.meta(task))

    def member(self, number, name, text="x\n", base="main", **meta):
        """A verified task with the request `number`, whose branch adds `name`. Returns (task, head)."""
        task = self.running_task(base=json.dumps(self.git("rev-parse", base)), **meta)
        wt = self.worktree(f"task-{task}", base)
        head = self.put(wt, name, text)
        self.git("push", "-q", "origin", f"HEAD:task-{task}", cwd=wt)
        self.tg("edit", str(task), "--meta", f"pr={number}", f"pr_branch=task-{task}", f"pushed={head}", "phase=awaiting_merge",
                "verdict=test-verified", f"verdict_ref={head}")
        return task, head

    def combine(self, *heads, base="main"):
        """The batch branch that a pr-manager builds: `git merge --squash` and one commit per member. Returns its head."""
        self.git("checkout", "-q", "-B", "batch", base)
        for head in heads:
            self.git("merge", "-q", "--squash", head)
            self.git("commit", "-q", "-m", f"member {head[:7]}")
        return self.push_batch()

    def push_batch(self):
        top = self.git("rev-parse", "HEAD")
        self.git("push", "-q", "-f", "origin", "batch")
        self.git("checkout", "-q", "main")
        return top

    def batch(self, *files):
        """One verified task per name and the batch of them. Returns (tasks, heads, batch head)."""
        tasks, heads = zip(*(self.member(number, name) for number, name in enumerate(files, 2)))
        return tasks, heads, self.combine(*heads)

    def fake_batch(self, heads, top, members="OPEN", batch="OPEN", base="main", **kw):
        """The requests of a batch: number 1 is the batch, in state `batch` on `base`; the others are its members, in state
        `members`."""
        rows = [(1, top, "batch", batch, base), *[(i, h, f"task-{i - 1}", members, "main") for i, h in enumerate(heads, 2)]]
        views = {f"pr view {number} --json": {"stdout": json.dumps(
            {"number": number, "state": state, "headRefOid": head, "headRefName": name, "baseRefName": into,
             "mergeStateStatus": "CLEAN", "mergeCommit": {"oid": top} if state == "MERGED" else None}), "exit": 0}
            for number, head, name, state, into in rows}
        self.fake(top, branch="batch", extra=views, **kw)

    def members(self, heads):
        return [arg for number, head in enumerate(heads, 2) for arg in ("--member", f"{number}:{head}")]

    def record_landed_batch(self, state):
        """A batch of two that pr-merge merged; its members' own requests are in `state` when record runs."""
        tasks, heads, top = self.batch("a.txt", "b.txt")
        self.merge_batch(heads, top)
        self.squash_batch(heads)
        self.fake_batch(heads, top, members=state, batch="MERGED")
        events = self.events("record")
        self.assertEqual([e["task"] for e in self.named(events, "merged")], list(tasks))
        for name in ("ready-to-merge", "pr-closed", "merge-failed"):
            self.assertEqual(self.named(events, name), [])
        for task in tasks:
            meta = self.meta(task)
            self.assertEqual((meta["merged_by"], meta["phase"], self.tg("show", str(task))["status"]), ("pr-manager", "merged", "done"))
            self.assertNotIn("merge_requested", meta)
        self.assertEqual(len(self.merge_calls()), 1)  # the batch itself

    def test_record_marks_the_open_members_of_a_merged_batch_merged(self):
        self.orders("MERGE: pr-manager\n")
        self.record_landed_batch("OPEN")

    def test_a_batch_that_did_not_merge_as_marked_records_no_member(self):
        self.orders("MERGE: pr-manager\n")
        tasks, heads, top = self.batch("a.txt", "b.txt")
        self.merge_batch(heads, top)
        marks = [self.meta(task)["merge_requested"] for task in tasks]
        for why, at, fake, kept in (("open", top, {}, True), ("closed", top, {"batch": "CLOSED"}, False),
                                    ("a state that run.py does not know", top, {"batch": "FROZEN"}, True),
                                    ("another base", top, {"batch": "MERGED", "base": "release"}, False),
                                    ("another head", "0" * 40, {"batch": "MERGED"}, False)):
            with self.subTest(why):
                for task, mark in zip(tasks, marks):
                    self.tg("edit", str(task), "--meta", "merge_requested=" + json.dumps(mark))
                self.fake_batch(heads, at, **fake)
                before = self.batch_reads()
                events = self.events("record")
                self.assertEqual(self.batch_reads(), before + 1)  # one read for both members
                self.assertEqual(self.named(events, "merged"), [])
                self.assertEqual(len(self.named(events, "ready-to-merge")), 2)
                for task in tasks:
                    self.assertNotIn("merged_at", self.meta(task))
                    self.assertEqual("merge_requested" in self.meta(task), kept)
                self.events("record")
                self.assertEqual(self.batch_reads(), before + (2 if kept else 1))

    def batch_reads(self):
        return len(self.host_calls("pr view 1 "))

    def test_a_batch_that_the_host_refused_records_no_member(self):
        (task,), heads, top = self.batch("a.txt")
        self.fake_batch(heads, top, merge="not mergeable")
        out = self.run_cmd("pr-merge", "1", "--head", top, *self.members(heads), "--method", "rebase")
        self.assertEqual(out.returncode, 1, out.stdout)
        self.fake_batch(heads, top, members="CLOSED")
        self.one(self.events("record"), "pr-closed")
        self.assertNotIn("merged_at", self.meta(task))

    def test_close_and_round_leave_a_member_of_a_merged_batch_to_its_record(self):
        tasks, heads, top = self.batch("a.txt", "b.txt")
        self.merge_batch(heads, top)
        self.squash_batch(heads)
        self.fake_batch(heads, top, batch="MERGED")
        self.assertIn("run.py record records it", self.run_cmd("round", str(tasks[0]), "rebase").stderr)
        self.one(self.events("close", str(tasks[0])), "merged")
        self.assertEqual(self.meta(tasks[0])["merged_by"], "pr-manager")

    def test_a_round_drops_the_mark(self):
        (task,), heads, top = self.batch("a.txt")
        self.merge_batch(heads, top)
        self.put(self.root, "a.txt", "main\n")
        self.git("push", "-q", "origin", "main")
        self.one(self.events("round", str(task), "rebase"), "round-started")
        self.assertNotIn("merge_requested", self.meta(task))

    def squash_batch(self, heads):
        """What the host does with the batch: its members land on the target as new commits."""
        for head in heads:
            self.git("merge", "-q", "--squash", head)
            self.git("commit", "-q", "-m", f"landed {head[:7]}")
        self.git("push", "-q", "origin", "main")

    def merge_batch(self, heads, top):
        self.fake_batch(heads, top)
        self.one(self.events("pr-merge", "1", "--head", top, *self.members(heads), "--method", "rebase"), "pr-merged")
        self.assertEqual(len(self.merge_calls()), 1)

    def refuse_batch(self, text, heads, top):
        self.fake_batch(heads, top)
        self.refused(text, "1", "--head", top, *self.members(heads))

    def test_an_approved_member_merges_and_a_rewrite_of_it_in_the_batch_does_not(self):
        (task, other), heads, top = self.batch("db/migrations/0001.sql", "b.txt")
        self.refuse_batch("is held for the owner: hold path db/migrations/0001.sql", heads, top)
        self.events("record")
        self.answer(self.decision_of(task))
        self.git("checkout", "-q", "batch")
        self.commit_file("db/migrations/0001.sql", "drop table users;\n")
        self.refuse_batch("merged in this order: db/migrations/0001.sql", heads, self.push_batch())
        self.merge_batch(heads, self.combine(*heads))

    def test_members_that_conflict_are_refused_with_the_path(self):
        _, first = self.member(2, "shared.txt", "one\n")
        _, second = self.member(3, "shared.txt", "two\n")
        self.refuse_batch("PR #3 does not merge onto the members before it: shared.txt; build the batch again without it", [first, second], self.combine(first))

    def test_a_member_is_the_head_that_was_verified(self):
        tasks, heads, top = self.batch("a.txt", "b.txt")
        wt = self.wt_path(f"task-{tasks[0]}")
        later = self.put(wt, "later.txt")
        self.push_branch(wt, tasks[0])
        heads = (later, heads[1])
        self.refuse_batch(f"is not the head of PR #2 that #{tasks[0]} was verified at", heads, self.combine(*heads))

if __name__ == "__main__":
    unittest.main()
