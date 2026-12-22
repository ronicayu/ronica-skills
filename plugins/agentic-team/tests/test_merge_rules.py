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

ON = "[merge_rules]\nenabled = true\n"
CLOSE = ("--verdict", "test-verified", "--ran", "make test")
MERGE = "MERGE: verified branches into main\n"


class HitsTest(unittest.TestCase):
    RULES = {"hold_paths": mrules.HOLD_PATHS, "test_globs": mrules.TEST_GLOBS, "max_files": 3, "max_lines": 10}

    def hits(self, *entries, lines=0, allowed=(), **over):
        return mrules.hits({**self.RULES, **over}, entries, lines, allowed)

    def change(self, status, old, new=None):
        return status, old, new or old

    def test_a_hold_path_hits_by_its_new_and_by_its_old_path(self):
        for path in ("CODEOWNERS", "docs/CODEOWNERS", ".github/workflows/ci.yml", "api/migrations/0001.sql",
                     ".agentic-team.toml", ".agentic-team/standing-orders.md"):
            with self.subTest(path):
                self.assertEqual(self.hits(self.change("M", path)), [f"hold path {path}"])
        self.assertEqual(self.hits(self.change("R", "tmp/a.sql", "db/migrations/a.sql")), ["hold path db/migrations/a.sql"])
        self.assertEqual(self.hits(self.change("R", "db/migrations/a.sql", "tmp/a.sql")), ["hold path db/migrations/a.sql"])
        self.assertEqual(self.hits(self.change("M", "src/migrations.py")), [])

    def test_the_limits_hit_above_them_and_zero_turns_one_off(self):
        four = [self.change("A", f"f{i}") for i in range(4)]
        self.assertEqual(self.hits(*four[:3], lines=10), [])
        self.assertEqual(self.hits(*four, lines=11), ["more files than max_files", "more lines than max_lines"])
        self.assertEqual(self.hits(*four, lines=11, max_files=0, max_lines=0), [])

    def test_an_existing_test_that_changes_hits_and_an_added_one_does_not(self):
        for status in ("M", "D"):
            self.assertEqual(self.hits(self.change(status, "tests/test_a.py")), ["existing test tests/test_a.py"])
        self.assertEqual(self.hits(self.change("R", "test_a.py", "a.py")), ["existing test test_a.py"])
        self.assertEqual(self.hits(self.change("A", "test_new.py")), [])
        self.assertEqual(self.hits(self.change("M", "ui/x.spec.tsx")), ["existing test ui/x.spec.tsx"])

    def test_tests_may_change_lifts_only_what_it_names(self):
        entries = self.change("M", "test_a.py"), self.change("M", "test_b.py")
        self.assertEqual(self.hits(*entries, allowed=mrules.tests_allowed("test_a.py")), ["existing test test_b.py"])
        self.assertEqual(self.hits(*entries, allowed=mrules.tests_allowed(True)), [])
        self.assertEqual(self.hits(*entries, allowed=mrules.tests_allowed(["test_*.py"])), [])

    def test_rename_records_and_line_counts_of_git(self):
        self.assertEqual(mrules.parse_names("M\0a\0R100\0old\0new\0"), [("M", "a", "a"), ("R", "old", "new")])
        self.assertEqual(mrules.count_lines("2\t1\ta\0-\t-\tbin\0" "3\t0\t\0old\0new\0"), 6)


    def test_the_fallback_patch_text_ignores_a_moved_base_and_keeps_whitespace(self):
        def diff(blob, line, added):
            return f"diff --git a/f b/f\nindex {blob}..{blob} 100644\n--- a/f\n+++ b/f\n@@ -{line} +{line} @@ def f():\n+{added}\n".encode()

        first = mrules.normalised_patch(diff("aaa", 1, "x = 1"))
        self.assertEqual(mrules.normalised_patch(diff("bbb", 9, "x = 1")), first)
        self.assertNotEqual(mrules.normalised_patch(diff("aaa", 1, "    x = 1")), first)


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

    def in_words(self, did, words):
        path = os.path.join(self.root, ".agentic-team", "words.txt")
        with open(path, "w") as fh:
            fh.write(words)
        self.ok("decide", str(did), "--custom-file", path)

    def read_as(self, did, choice):
        self.ok("decide", str(did), "--override", "--choice", choice, "--via", "manager")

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
        with open(os.path.join(self.root, ".agentic-team", "approved-orders.json")) as fh:
            return json.load(fh)["values"]

    def on_main(self, name):
        return subprocess.run(["git", "-C", self.root, "cat-file", "-e", f"main:{name}"], capture_output=True).returncode == 0


class LocalHoldTest(Base):
    def setUp(self):
        super().setUp()
        self.write_config(ON)
        self.orders(MERGE)

    def test_rules_switched_off_change_nothing(self):
        self.write_config()
        task, events = self.closed_task()
        self.one(events, "merged")
        self.assertEqual(self.named(events, "held"), [])
        self.assertNotIn("merge_hold", self.meta(task))
        self.assertTrue(self.on_main("db/migrations/0001.sql"))

    def test_a_hit_opens_a_decision_and_does_not_merge_until_it_is_approved(self):
        task, events = self.closed_task()
        did = self.decision_of(task)
        self.assertIn("hold path db/migrations/0001.sql", self.one(events, "held")["detail"])
        self.assertEqual(self.named(events, "merged"), [])
        self.assertFalse(self.on_main("db/migrations/0001.sql"))
        self.assertIn("held for owner: hold path db/migrations/0001.sql", self.meta(task)["gates"]["merge"]["label"])
        decision = self.tg("show", str(did))
        self.assertEqual((decision["type"], decision["meta"]["decider"], decision["meta"]["default"]),
                         ("decision", "operator", "hold"))
        self.one(self.events("record"), "held")
        self.assertEqual(self.decision_of(task), did)  # one question for one diff

        self.answer(did)
        events = self.events("record")
        self.assertIn(f"approved by operator via cli, decision #{did}", self.one(events, "hold-approved")["detail"])
        self.one(events, "merged")
        self.assertTrue(self.on_main("db/migrations/0001.sql"))
        self.assertEqual(self.named(events, "merged-past-hold"), [])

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

    def test_an_answer_in_the_owners_own_words_is_shown_until_it_is_read_as_a_choice(self):
        task, _ = self.closed_task()
        did = self.decision_of(task)
        self.in_words(did, "fine by me, ship it")
        for _ in range(2):
            events = self.events("record")
            held = self.one(events, "held")
            self.assertIn('the owner answered "fine by me, ship it"', held["detail"])
            self.assertIn(f"run.py decide {did} --override --choice approve|back", held["next"])
            self.assertIn("ask the owner", held["next"])
            self.assertEqual([e for e in events if "--replanned" in str(e.get("next"))], [])
        self.assertFalse(self.on_main("db/migrations/0001.sql"))
        self.read_as(did, "approve")
        self.assertEqual(self.status_of(did), "done")
        events = self.events("record")
        self.assertIn("own words", self.one(events, "hold-approved")["detail"])
        self.one(events, "merged")

    def test_words_read_as_back_reach_the_worker(self):
        task, _ = self.sendable()
        self.events("close", str(task), *CLOSE)
        did = self.decision_of(task)
        self.in_words(did, "not like this, call the column user_id")
        self.read_as(did, "back")
        held = self.one(self.events("record"), "held")
        self.assertIn("call the column user_id", held["detail"])
        self.assertEqual(held["next"], f"revise: run.py revise {task}")

    def test_record_settles_a_launch_mark_before_it_sends_a_change_back(self):
        task, _ = self.sendable()
        self.events("close", str(task), *CLOSE)
        self.send_back(task)
        self.launch_mark(task, 0)
        events = self.events("record")
        self.one(events, "launching")
        self.assertEqual(self.named(events, "held"), [])
        self.assertEqual(self.meta(task)["verdict"], "test-verified")
        self.launch_mark(task, 120)
        events = self.events("record")
        self.one(events, "launch-reset")
        self.assertIn("name the column user_id", self.one(events, "held")["detail"])
        self.assertNotIn("launching", self.meta(task))

    def test_a_changed_diff_asks_again(self):
        task, _ = self.closed_task()
        first = self.decision_of(task)
        self.answer(first)
        self.orders(MERGE + "STOP: not now\n", approved=False)
        self.put(self.wt_path(f"task-{task}"), "db/migrations/0001.sql", "y\n")
        events = self.events("record")
        self.one(events, "held")
        self.assertNotEqual(self.decision_of(task), first)
        self.assertFalse(self.on_main("db/migrations/0001.sql"))

    def test_a_change_of_whitespace_alone_asks_again(self):
        task, _ = self.closed_task(files=("db/migrations/0001.py",))
        first = self.decision_of(task)
        self.answer(first)
        self.orders(MERGE + "STOP: not now\n", approved=False)
        self.put(self.wt_path(f"task-{task}"), "db/migrations/0001.py", "    x\n")
        self.one(self.events("record"), "held")
        self.assertNotEqual(self.decision_of(task), first)

    def test_a_file_that_can_hide_lines_from_the_count_is_held(self):
        _, events = self.closed_task(files=("src/.gitattributes",))
        self.assertIn("hold path src/.gitattributes", self.one(events, "held")["detail"])

    def test_an_existing_test_is_held_unless_the_task_may_change_it(self):
        self.commit_file("test_a.py", "assert True\n")
        task, events = self.closed_task(files=("test_a.py",))
        self.assertIn("existing test test_a.py", self.one(events, "held")["detail"])
        other = self.running_task(base=json.dumps(self.git("rev-parse", "HEAD")), tests_may_change="test_a.py")
        _, events = self.closed_task(files=("test_a.py",), task=other)
        self.assertEqual(self.named(events, "held"), [])
        self.one(events, "merged")

    def test_a_merge_by_hand_of_a_held_change_is_reported(self):
        task, _ = self.closed_task()
        did = self.decision_of(task)
        self.git("merge", "-q", "--no-ff", "-m", "by hand", f"worktree-task-{task}")
        events = self.events("record")
        self.assertIn("hold path db/migrations/0001.sql", self.one(events, "merged-past-hold")["detail"])
        self.assertEqual(self.status_of(task), "done")
        self.assertEqual(self.tg("show", str(did))["status"], "done")  # the question is withdrawn

    def test_a_stacked_task_is_judged_on_its_own_diff_and_waits_for_its_parent(self):
        parent, _ = self.closed_task()
        base = self.meta(parent)["verdict_ref"]
        child = self.add_task(start=True, depends=(parent,), attempt=1, base=json.dumps(base))
        self.record_sessions(child, self.entry(child))
        self.worktree(f"task-{child}", base)
        _, events = self.closed_task(files=("child.txt",), task=child)
        self.assertNotIn("merge_hold", self.meta(child))  # the parent's migration is not the child's change
        self.assertIn(f"waits for #{parent}", self.one(events, "held")["detail"])
        self.assertFalse(self.on_main("child.txt"))


class OrdersTest(Base):
    def test_the_first_run_accepts_the_present_values_once(self):
        self.orders(MERGE)
        events = self.events("record")
        self.assertIn("accepted the present values once (MERGE: any", self.one(events, "orders-approved")["detail"])
        self.assertEqual(self.approved_values()["merge"], "any")
        self.assertEqual(self.named(self.events("record"), "orders-approved"), [])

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

    def test_the_owner_who_keeps_the_values_keeps_them(self):
        self.write_config(ON)
        self.events("record")
        self.write_config("")
        self.one(self.events("record"), "orders-changed")
        (did,) = [d["id"] for d in self.tg("ls", "--type", "decision")]
        self.answer(did, "keep")
        self.assertIn("did not approve", self.one(self.events("record"), "orders-changed")["detail"])
        self.assertTrue(self.approved_values()["merge_rules"]["enabled"])

    def test_orders_answered_in_words_wait_for_the_reading(self):
        self.write_config(ON)
        self.events("record")
        self.write_config("")
        self.events("record")
        (did,) = [d["id"] for d in self.tg("ls", "--type", "decision")]
        self.in_words(did, "yes, turn it off")
        changed = self.one(self.events("record"), "orders-changed")
        self.assertIn('the owner answered "yes, turn it off"', changed["detail"])
        self.assertIn("--choice approve|keep", changed["next"])
        self.assertTrue(self.approved_values()["merge_rules"]["enabled"])
        self.read_as(did, "approve")
        self.one(self.events("record"), "orders-approved")
        self.assertFalse(self.approved_values()["merge_rules"]["enabled"])

    def test_record_names_the_files_that_changed_and_an_unreadable_store_merges_nothing(self):
        self.orders(MERGE)
        self.events("record")
        self.assertEqual(self.named(self.events("record"), "files-changed"), [])
        with open(os.path.join(self.root, ".agentic-team", "approved-orders.json"), "w") as fh:
            fh.write("{")
        events = self.events("record")
        self.assertIn("approved-orders.json", self.one(events, "files-changed")["detail"])
        self.one(events, "orders-changed")

    def test_a_worker_cannot_edit_the_owners_files_and_keeps_its_report(self):
        task = self.add_task()
        self.ok("launch", str(task))
        (argv,) = self.calls("--bg")
        denied = json.loads(argv[argv.index("--settings") + 1])["permissions"]["deny"]
        for name in (".agentic-team/standing-orders.md", ".agentic-team/approved-orders.json", ".agentic-team.toml",
                     ".agentic-team.local.toml"):
            self.assertIn(f"Edit(/{os.path.join(self.root, name)})", denied)
        self.pass_report(task)
        self.agents(self.finished("task-1"))
        self.ok("verify", str(task))
        verifier = self.calls("--bg")[-1]
        settings = json.loads(verifier[verifier.index("--settings") + 1])
        self.assertEqual(settings, {"permissions": {"deny": denied}})

        worktree = self.wt_path(f"task-{task}")
        for rule in denied:
            self.assertTrue(rule.startswith("Edit(//") and "*" not in rule, rule)
            self.assertFalse(rule[len("Edit(/"):].startswith(worktree), rule)
            self.assertNotIn("/proof/", rule)

    def test_codeowners_lines_for_the_hold_paths(self):
        self.write_config(ON + 'hold_paths = ["**/migrations/**", ".github/workflows/**"]\n')
        out = subprocess.run([T.sys.executable, os.path.join(os.path.dirname(T.RUN), "config.py"), "--root", self.root,
                              "codeowners", "--owner", "@me"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.splitlines()[1:], ["**/migrations/ @me", "/.github/workflows/ @me"])


class PrMergeTest(Base):
    def setUp(self):
        super().setUp()
        self.pr_config(ON)
        self.orders("MERGE: pr-manager merges\n")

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

    def test_the_base_is_the_target_as_it_is_now(self):
        task, wt, head = self.published(files=("a.txt",))
        self.advance_main(name="CODEOWNERS", text="* @someone\n")
        self.fake(head)
        self.ok("pr-merge", "1", "--head", head)
        self.assertEqual(len(self.merge_calls()), 1)

    def test_a_held_member_and_a_moved_head_are_refused(self):
        task, wt, head = self.published()
        self.fake(head)
        self.refused("is held for the owner: hold path db/migrations/0001.sql", "1", "--head", head)
        self.refused("its head moved", "1", "--head", "a" * 40)
        self.refused("--head takes the full head SHA", "1", "--head", head[:7])
        self.assertNotIn("merge_requested", self.meta(task))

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
        self.refused("no approval is for this diff", "1", "--head", changed)
        self.git("reset", "-q", "--hard", rebased, cwd=wt)
        self.push_branch(wt)
        self.fake(rebased)
        events = self.events("pr-merge", "1", "--head", rebased)
        self.assertIn("approved by operator", self.one(events, "hold-approved")["detail"])
        self.one(events, "pr-merged")
        self.assertEqual(self.meta(task)["merge_requested"], {"head": rebased, "by": "pr-manager"})
        (call,) = self.merge_calls()
        self.assertEqual(call[-2:], ["--match-head-commit", rebased])

    def test_no_permission_no_merge(self):
        self.orders("1. No merges.\n")
        task, wt, head = self.published(files=("a.txt",))
        self.fake(head)
        self.refused("nothing allows this merge", "1", "--head", head)
        self.fake(head, extra={"pr view 1 --json reviewDecision": {"stdout": '{"reviewDecision": "APPROVED"}', "exit": 0}})
        self.one(self.events("pr-merge", "1", "--head", head), "pr-merged")

    def test_a_running_pr_manager_keeps_its_permission(self):
        self.orders("1. No merges.\n")
        with open(os.path.join(self.root, ".agentic-team", "pr-queue.md"), "w") as fh:
            fh.write("1. PR #1\n")
        task, wt, head = self.published(files=("a.txt",))
        self.fake(head)
        self.one(self.events("pr-merge", "1", "--head", head), "pr-merged")

    def test_a_stop_order_stops_it(self):
        task, wt, head = self.published(files=("a.txt",))
        self.orders("STOP: pause\nMERGE: pr-manager\n", approved=False)
        self.fake(head)
        self.refused("merge nothing", "1", "--head", head, code=3)

    def test_two_tasks_with_one_request_are_refused_by_name(self):
        task, wt, head = self.published(files=("a.txt",))
        other = self.add_task(start=True, pr=1)
        self.fake(head)
        self.refused(f"#{task} and #{other}", "1", "--head", head)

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

    def test_a_merge_whose_outcome_is_unknown_keeps_the_mark(self):
        task, wt, head = self.published(files=("a.txt",))
        self.fake(head, merge="connection reset by peer")
        out = self.run_cmd("pr-merge", "1", "--head", head)
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("may still merge", out.stdout)
        self.assertEqual(self.meta(task)["merge_requested"], {"head": head, "by": "pr-manager"})

    def test_a_launch_mark_is_settled_before_the_merge(self):
        task, wt, head = self.published(files=("a.txt",))
        self.fake(head)
        self.launch_mark(task, 0)
        self.refused("launch in progress", "1", "--head", head)
        self.assertNotIn("merge_requested", self.meta(task))
        self.launch_mark(task, 120)
        events = self.events("pr-merge", "1", "--head", head)
        self.one(events, "launch-reset")
        self.one(events, "pr-merged")
        self.assertNotIn("launching", self.meta(task))

    def batch(self, *files):
        """One published task per name, and a batch branch that holds their commits. Returns (tasks, heads, batch head)."""
        tasks, heads = [], []
        for number, name in enumerate(files, 1):
            task = self.running_task(base=json.dumps(self.git("rev-parse", "HEAD")))
            wt = self.task_wt(task)
            head = self.put(wt, name)
            self.git("push", "-q", "origin", f"HEAD:task-{task}", cwd=wt)
            self.tg("edit", str(task), "--meta", f"pr={number + 1}", f"pr_branch=task-{task}", f"pushed={head}")
            tasks.append(task)
            heads.append(head)
        self.git("checkout", "-q", "-b", "batch")
        for head in heads:
            self.git("cherry-pick", head)
        top = self.git("rev-parse", "HEAD")
        self.git("push", "-q", "origin", "batch")
        self.git("checkout", "-q", "main")
        return tasks, heads, top

    def fake_batch(self, heads, top):
        views = {f"pr view {number} --json": {"stdout": json.dumps(
            {"number": number, "state": "OPEN", "headRefOid": head, "headRefName": name, "baseRefName": "main",
             "mergeStateStatus": "CLEAN"}), "exit": 0}
            for number, head, name in [(1, top, "batch"), *[(i, h, f"task-{i - 1}") for i, h in enumerate(heads, 2)]]}
        self.fake(top, branch="batch", extra=views)

    def members(self, heads):
        return [arg for number, head in enumerate(heads, 2) for arg in ("--member", f"{number}:{head}")]

    def test_a_batch_merges_its_members_and_marks_each(self):
        tasks, heads, top = self.batch("a.txt", "b.txt")
        self.fake_batch(heads, top)
        self.launch_mark(tasks[1], 120)
        events = self.events("pr-merge", "1", "--head", top, *self.members(heads), "--method", "rebase")
        self.one(events, "launch-reset")
        self.one(events, "pr-merged")
        for task, head in zip(tasks, heads):
            self.assertEqual(self.meta(task)["merge_requested"], {"head": head, "by": "pr-manager"})
        (call,) = self.merge_calls()
        self.assertEqual(call[2:], ["1", "--rebase", "--match-head-commit", top])

    def test_a_batch_with_a_hold_path_that_no_approved_member_changes_is_refused(self):
        tasks, heads, top = self.batch("a.txt")
        self.git("checkout", "-q", "batch")
        os.makedirs(os.path.join(self.root, "db", "migrations"))
        top = self.commit_file("db/migrations/9.sql", "x\n")
        self.git("push", "-q", "origin", "batch")
        self.git("checkout", "-q", "main")
        self.fake_batch(heads, top)
        self.refused("hold paths that no approved member changes: db/migrations/9.sql", "1", "--head", top,
                     *self.members(heads))


if __name__ == "__main__":
    unittest.main()
