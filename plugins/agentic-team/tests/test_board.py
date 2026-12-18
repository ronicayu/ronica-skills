"""Tests for scripts/board.py against the real tg.py and a temporary SQLite database.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py test_board
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
TG = os.path.join(os.path.dirname(PLUGIN), "taskgraph", "skills", "taskgraph", "scripts", "tg.py")
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))

import board as boards  # noqa: E402
from host import HostError  # noqa: E402


class BoardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = os.path.join(tmp.name, "tasks.db")
        self.env = {**{k: v for k, v in os.environ.items() if k != "TASKGRAPH_CONFIG"}, "TASKGRAPH_SETTLE": "manual",
                    "HOME": tmp.name}

    def call(self, args, input=None):
        out = subprocess.run([sys.executable, TG, "--db", self.db, "--project", "demo", "--json", *args], input=input,
                             capture_output=True, text=True, env=self.env)
        return out.returncode, out.stdout, out.stderr

    def tg(self, *args, input=None):
        code, out, err = self.call(list(args), input)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def board(self, **kw):
        return boards.Board(self.call, "demo", **kw)

    def add(self, title="Work", start=False, **meta):
        tid = self.tg("add", title, "--meta", *[f"{k}={json.dumps(v)}" for k, v in meta.items()] or ["x=1"])["id"]
        if start:
            self.tg("start", str(tid))
        return tid

    def finish(self, tid):
        self.tg("start", str(tid))
        self.tg("done", str(tid))

    def meta(self, tid):
        return self.tg("show", str(tid))["meta"]

    def test_a_write_is_read_back_before_the_flush_and_reaches_tg_at_the_flush(self):
        tid = self.add(start=True, sessions=[])
        board = self.board()
        board.load(full=[tid])
        board.edit(tid, meta={"phase": "launched"})
        board.result_add(tid, "task", 1, "w", "PASS", "body text", "sum")
        self.assertEqual(board.get(tid)["meta"]["phase"], "launched")
        self.assertEqual([r["body"] for r in board.rows(tid)], ["body text"])
        self.assertNotIn("phase", self.meta(tid))
        self.assertEqual(self.tg("result", "ls", str(tid)), [])
        board.flush()
        self.assertEqual(self.meta(tid)["phase"], "launched")
        self.assertEqual([(r["kind"], r["status"], r["summary"]) for r in self.tg("result", "ls", str(tid))],
                         [("task", "PASS", "sum")])
        self.assertFalse(board.dirty)

    def test_the_answer_replaces_the_changed_task_and_the_row_id_is_given(self):
        tid = self.add(start=True, sessions=[])
        board = self.board()
        board.load(full=[tid])
        row = board.result_add(tid, "task", 1, "w", "PASS", "b")
        board.edit(tid, meta={"phase": "x"})
        board.flush()
        self.assertEqual(row.value["op"], "result_add")
        self.assertEqual(row.value["row"], self.tg("result", "ls", str(tid))[0]["id"])
        self.assertEqual(board.get(tid)["updated_at"], self.tg("show", str(tid))["updated_at"])
        self.assertEqual([r["id"] for r in board.rows(tid)], [row.value["row"]])

    def test_a_guarded_key_conflicts_when_another_writer_changed_it_after_the_snapshot(self):
        tid = self.add(start=True, sessions=[{"id": "a1"}])
        board = self.board()
        board.load(full=[tid])
        board.edit(tid, meta={"sessions": [{"id": "a1"}, {"id": "a2"}], "phase": "p"})
        self.tg("edit", str(tid), "--meta", 'sessions=[{"id": "a1"}, {"id": "other"}]')
        with self.assertRaises(boards.Conflict) as caught:
            board.flush()
        self.assertEqual(self.meta(tid)["sessions"], [{"id": "a1"}, {"id": "other"}])
        self.assertNotIn("phase", self.meta(tid))
        self.assertEqual(caught.exception.index, 0)
        self.assertEqual(caught.exception.expect, {"meta": {"sessions": [{"id": "a1"}]}})
        self.assertEqual(caught.exception.actual["meta"]["sessions"], [{"id": "a1"}, {"id": "other"}])
        self.assertEqual(caught.exception.ops[0]["meta"]["sessions"], [{"id": "a1"}, {"id": "a2"}])
        self.assertFalse(board.dirty)
        self.assertFalse(board.loaded)

    def test_a_conflict_drops_only_the_operation_whose_guard_failed(self):
        tid, other = self.add(start=True, sessions=[{"id": "a1"}]), self.add("Other", start=True, sessions=[])
        board = self.board()
        board.load(full=[tid, other])
        board.edit(tid, meta={"sessions": [{"id": "a1"}, {"id": "a2"}]})
        board.edit(other, meta={"phase": "plain"})
        board.edit(tid, meta={"attempt": 2})
        self.tg("edit", str(tid), "--meta", 'sessions=[{"id": "a1"}, {"id": "x"}]')
        with self.assertRaises(boards.Conflict) as caught:
            board.flush()
        self.assertEqual(self.meta(tid)["sessions"], [{"id": "a1"}, {"id": "x"}])
        self.assertEqual(self.meta(other)["phase"], "plain")
        self.assertEqual(self.meta(tid)["attempt"], 2)
        self.assertEqual([op["id"] for op in caught.exception.dropped], [tid])
        self.assertIn(f"edit #{tid}", str(caught.exception))
        self.assertFalse(board.dirty)

    def test_a_conflict_keeps_the_start_queued_beside_the_guarded_edit(self):
        tid = self.add(start=False, sessions=[])
        board = self.board()
        board.load(full=[tid])
        board.get(tid)
        board.start(tid)
        board.edit(tid, meta={"sessions": [{"id": "mine"}]})
        self.tg("edit", str(tid), "--meta", 'sessions=[{"id": "other"}]')
        with self.assertRaises(boards.Conflict):
            board.flush()
        self.assertEqual(self.tg("show", str(tid))["status"], "in_progress")
        self.assertEqual(self.meta(tid)["sessions"], [{"id": "other"}])

    def test_operations_queued_together_stand_or_fall_together(self):
        tid, other = self.add(start=False, sessions=[]), self.add("Other", start=True, sessions=[])
        board = self.board()
        board.load(full=[tid, other])
        board.get(tid)
        with board.together():
            board.start(tid)
            board.edit(tid, meta={"attempt": 2, "sessions": [{"id": "mine"}]})
        board.edit(other, meta={"phase": "plain"})
        self.tg("edit", str(tid), "--meta", 'sessions=[{"id": "other"}]')
        with self.assertRaises(boards.Conflict) as caught:
            board.flush()
        self.assertEqual(self.tg("show", str(tid))["status"], "open")
        self.assertNotIn("attempt", self.meta(tid))
        self.assertEqual(self.meta(other)["phase"], "plain")
        self.assertEqual([op["op"] for op in caught.exception.dropped], ["edit", "start"])

    def test_every_failing_guard_of_a_batch_is_dropped_and_named(self):
        a, b = self.add("A", start=True, sessions=[]), self.add("B", start=True, sessions=[])
        board = self.board()
        board.load(full=[a, b])
        board.edit(a, meta={"sessions": ["mine"]})
        board.edit(b, meta={"sessions": ["mine"]})
        board.edit(b, meta={"phase": "p"})
        for t in (a, b):
            self.tg("edit", str(t), "--meta", 'sessions=["other"]')
        with self.assertRaises(boards.Conflict) as caught:
            board.flush()
        self.assertEqual([op["id"] for op in caught.exception.dropped], [a, b])
        self.assertEqual(self.meta(b)["phase"], "p")
        self.assertEqual(self.meta(a)["sessions"], ["other"])

    def test_a_guarded_key_that_nobody_else_changed_is_written(self):
        tid = self.add(start=True, sessions=[{"id": "a1"}])
        board = self.board()
        board.load(full=[tid])
        board.edit(tid, meta={"sessions": [{"id": "a1"}, {"id": "a2"}]})
        board.edit(tid, meta={"sessions": [{"id": "a3"}]})
        board.flush()
        self.assertEqual(self.meta(tid)["sessions"], [{"id": "a3"}])

    def test_a_plain_key_carries_no_guard(self):
        tid = self.add(start=True, phase="a")
        board = self.board()
        board.load(full=[tid])
        board.edit(tid, meta={"phase": "b"})
        self.tg("edit", str(tid), "--meta", 'phase="c"')
        board.flush()
        self.assertEqual(self.meta(tid)["phase"], "b")

    def test_an_absent_guarded_key_expects_absence(self):
        tid = self.add(start=True, phase="a")
        board = self.board()
        board.load(full=[tid])
        board.edit(tid, meta={"mailbox": {"1": "x"}})
        self.tg("edit", str(tid), "--meta", 'mailbox={"2": "y"}')
        with self.assertRaises(boards.Conflict) as caught:
            board.flush()
        self.assertEqual(caught.exception.expect, {"meta": {"mailbox": None}})
        self.assertEqual(self.meta(tid)["mailbox"], {"2": "y"})

    def test_unsetting_a_guarded_key_is_guarded_too(self):
        tid = self.add(start=True, ci_refs=[1])
        board = self.board()
        board.load(full=[tid])
        board.edit(tid, unset=["ci_refs"])
        self.tg("edit", str(tid), "--meta", "ci_refs=[1, 2]")
        with self.assertRaises(boards.Conflict):
            board.flush()
        self.assertEqual(self.meta(tid)["ci_refs"], [1, 2])

    def test_a_queued_value_changed_in_place_by_the_caller_is_sent_as_it_was_queued(self):
        tid = self.add(start=True, sessions=[])
        board = self.board()
        board.load(full=[tid])
        entries = [{"id": "a"}]
        board.edit(tid, meta={"sessions": entries})
        entries.append({"id": "b"})
        board.flush()
        self.assertEqual(self.meta(tid)["sessions"], [{"id": "a"}])

    def test_the_guard_expects_what_the_caller_last_saw_after_a_silent_reload(self):
        tid = self.add(start=True, sessions=["a"])
        board = self.board()
        board.load(full=[tid])
        seen = board.get(tid)["meta"]["sessions"]
        self.tg("edit", str(tid), "--meta", 'sessions=["a", "b"]')
        board.result_add(tid, "task", 1, "x", "PASS", "b")
        board.flush()
        board.edit(tid, meta={"sessions": seen + ["c"]})
        with self.assertRaises(boards.Conflict) as caught:
            board.flush()
        self.assertEqual(caught.exception.expect, {"meta": {"sessions": ["a"]}})
        self.assertEqual(self.meta(tid)["sessions"], ["a", "b"])

    def test_a_second_edit_expects_the_value_the_first_one_wrote(self):
        tid = self.add(start=True, sessions=["a"])
        board = self.board()
        board.load(full=[tid])
        board.get(tid)
        board.edit(tid, meta={"sessions": ["a", "b"]})
        board.edit(tid, meta={"sessions": ["a", "b", "c"]})
        board.flush()
        self.assertEqual(self.meta(tid)["sessions"], ["a", "b", "c"])

    def test_a_conflict_carries_exit_code_6(self):
        self.assertEqual(boards.Conflict("m", 0, {}, {}, []).code, 6)

    def test_a_whole_board_read_does_not_replace_what_the_caller_saw(self):
        tid = self.add(start=True, sessions=["a"])
        board = self.board()
        board.load()
        seen = board.get(tid)["meta"]["sessions"]
        self.tg("edit", str(tid), "--meta", 'sessions=["a", "b"]')
        board.result_add(tid, "task", 1, "x", "PASS", "b")
        board.flush()
        board.everything()
        board.tasks()
        board.edit(tid, meta={"sessions": seen + ["c"]})
        with self.assertRaises(boards.Conflict):
            board.flush()
        self.assertEqual(self.meta(tid)["sessions"], ["a", "b"])

    def test_a_whole_board_read_is_the_basis_of_a_task_the_caller_never_read(self):
        tid = self.add(start=True, sessions=["a"])
        board = self.board()
        board.load()
        board.everything()
        self.tg("edit", str(tid), "--meta", 'sessions=["a", "b"]')
        board.expire([tid])
        board.edit(tid, meta={"sessions": ["a", "c"]})
        with self.assertRaises(boards.Conflict):
            board.flush()

    def test_forgetting_a_task_lets_the_next_edit_expect_what_the_board_reads_then(self):
        tid = self.add(start=True, sessions=["a"])
        board = self.board()
        board.load()
        board.get(tid)
        self.tg("edit", str(tid), "--meta", 'sessions=["a", "own"]')
        board.drop()
        board.forget([tid])
        board.reload([tid])
        board.edit(tid, meta={"sessions": ["a", "own", "c"]})
        board.flush()
        self.assertEqual(self.meta(tid)["sessions"], ["a", "own", "c"])

    def test_spreading_or_listing_a_slim_meta_raises(self):
        done = self.add(verdict="v", other="o")
        self.finish(done)
        board = self.board(slim_meta=["verdict"])
        board.load()
        meta = board.get(done)["meta"]
        for read in (lambda: {**meta}, lambda: dict(meta), lambda: list(meta), lambda: list(meta.items()), lambda: meta.copy()):
            with self.assertRaises(boards.SlimRead):
                read()
        self.assertEqual(meta["verdict"], "v")

    def test_a_guarded_edit_needs_the_task_in_the_board(self):
        tid = self.add(start=True, sessions=[])
        board = self.board()
        with self.assertRaises(boards.NotLoaded):
            board.edit(tid, meta={"sessions": []})

    def test_a_board_that_holds_nothing_queues_a_write_without_a_read(self):
        tid = self.add(start=True, sessions=[])
        calls = []
        board = boards.Board(lambda args, input=None: calls.append(args[0]) or self.call(args, input), "demo")
        board.edit(tid, meta={"phase": "a"})
        board.result_add(tid, "task", 1, "w", "PASS", "b")
        self.assertEqual(calls, [])
        board.flush()
        self.assertEqual(calls, ["apply"])
        self.assertFalse(board.loaded)
        self.assertEqual(self.meta(tid)["phase"], "a")

    def test_start_expects_the_task_to_be_open(self):
        tid = self.add()
        board = self.board()
        board.load(full=[tid])
        board.start(tid)
        self.tg("start", str(tid))
        with self.assertRaises(boards.Conflict) as caught:
            board.flush()
        self.assertEqual(caught.exception.expect, {"status": ["open"]})

    def test_drop_marks_the_copy_and_the_task_and_expects_it_not_to_be_finished(self):
        tid = self.add(start=True)
        board = self.board()
        board.load(full=[tid])
        board.drop_task(tid, "cut")
        self.assertEqual(board.get(tid)["status"], "dropped")
        board.flush()
        shown = self.tg("show", str(tid))
        self.assertEqual((shown["status"], shown["meta"]["dropped_why"]), ("dropped", "cut"))
        other = self.add()
        board = self.board()
        board.load(full=[other])
        board.drop_task(other, "cut")
        self.tg("done", str(other))
        with self.assertRaises(boards.Conflict) as caught:
            board.flush()
        self.assertEqual(caught.exception.expect, {"status": ["open", "in_progress"]})
        self.assertEqual(self.tg("show", str(other))["status"], "done")

    def test_a_slim_task_raises_on_a_missing_meta_key_and_on_results(self):
        done = self.add(verdict="v", sessions=[], other="o")
        self.finish(done)
        board = self.board(slim_meta=["verdict"])
        board.load()
        slim = board.get(done)
        self.assertEqual(slim["status"], "done")
        self.assertEqual(slim["meta"]["verdict"], "v")
        self.assertEqual(slim["meta"].get("sessions"), [])
        for read in (lambda: slim["meta"]["other"], lambda: slim["meta"].get("other"), lambda: "other" in slim["meta"],
                     lambda: slim["results"], lambda: slim.get("results"), lambda: board.rows(done)):
            with self.assertRaises(boards.SlimRead):
                read()
        self.assertTrue((slim.get("meta") or {}) is slim["meta"])

    def test_a_slim_task_is_read_in_full_after_a_reload(self):
        done = self.add(verdict="v", other="o")
        self.finish(done)
        board = self.board()
        board.load()
        self.assertFalse(board.has_full(done))
        board.reload([done])
        self.assertEqual(board.get(done)["meta"]["other"], "o")
        self.assertEqual(board.rows(done), [])

    def test_a_task_that_is_not_in_the_snapshot_is_not_loaded(self):
        board = self.board()
        board.load()
        with self.assertRaises(boards.NotLoaded):
            board.get(99)

    def test_open_results_hold_open_tasks_and_decisions_and_all_holds_every_task(self):
        work = self.add(start=True)
        self.tg("result", "add", str(work), "--kind", "task", "--attempt", "1", "--by", "w", "--status", "PASS",
                "--body-file", "-", input="b")
        finished = self.add("Done one")
        self.tg("result", "add", str(finished), "--kind", "task", "--attempt", "1", "--by", "w", "--status", "PASS",
                "--body-file", "-", input="old")
        self.finish(finished)
        board = self.board()
        board.load(results="open")
        self.assertEqual([r["body"] for r in board.rows(work)], ["b"])
        with self.assertRaises(boards.SlimRead):
            board.rows(finished)
        board.load(results="all")
        self.assertEqual([r["body"] for r in board.rows(finished)], ["old"])

    def test_reload_sees_another_writers_change_and_keeps_the_rest(self):
        one, two = self.add(start=True, phase="a"), self.add(start=True, phase="a")
        board = self.board()
        board.load(full=[one])
        self.tg("edit", str(one), "--meta", 'phase="b"')
        self.tg("edit", str(two), "--meta", 'phase="b"')
        self.tg("result", "add", str(one), "--kind", "ask", "--attempt", "1", "--by", "w", "--status", "OPEN",
                "--body-file", "-", input="q?")
        self.assertEqual(board.get(one)["meta"]["phase"], "a")
        board.reload([one])
        self.assertEqual(board.get(one)["meta"]["phase"], "b")
        self.assertEqual([r["kind"] for r in board.rows(one)], ["ask"])
        self.assertEqual(board.get(two)["meta"]["phase"], "a")

    def test_reload_sends_the_queue_first(self):
        tid = self.add(start=True, phase="a")
        board = self.board()
        board.load(full=[tid])
        board.edit(tid, meta={"phase": "queued"})
        board.reload([tid])
        self.assertEqual(self.meta(tid)["phase"], "queued")
        self.assertEqual(board.get(tid)["meta"]["phase"], "queued")

    def test_a_flushed_result_row_takes_its_real_id_from_the_answer_without_a_read(self):
        tid = self.add(start=True, sessions=[])
        calls = []
        board = boards.Board(lambda args, input=None: calls.append(args[0]) or self.call(args, input), "demo")
        board.load(full=[tid])
        pending = board.result_add(tid, "task", 1, "w", "PASS", "b")
        board.flush()
        (row,) = board.rows(tid)
        self.assertEqual(row["id"], pending.value["row"])
        self.assertEqual([r["id"] for r in board.get(tid)["results"]], [row["id"]])
        self.assertEqual(calls, ["snapshot", "apply"])

    def test_a_result_row_of_a_task_whose_rows_were_not_loaded_makes_it_read_again(self):
        tid = self.add(sessions=[])
        self.finish(tid)
        board = self.board()
        board.load()
        board.result_add(tid, "task", 1, "w", "PASS", "b")
        board.flush()
        self.assertIn(tid, board.stale)
        (row,) = board.rows(tid)
        self.assertIsInstance(row["id"], int)

    def test_the_queue_is_sent_in_the_order_it_was_made(self):
        tid = self.add(start=True, sessions=[])
        board = self.board()
        board.load(full=[tid])
        board.result_add(tid, "task", 1, "w", "WIP", "first")
        board.edit(tid, meta={"phase": "one"})
        board.result_add(tid, "ask", 1, "w", "OPEN", "second")
        board.edit(tid, meta={"phase": "two"})
        board.result_add(tid, "task", 1, "w", "PASS", "third")
        board.flush()
        self.assertEqual([r["body"] for r in self.tg("result", "ls", str(tid))], ["first", "second", "third"])
        self.assertEqual(self.meta(tid)["phase"], "two")

    def test_a_gate_is_read_back_before_the_flush_and_stored_at_the_flush(self):
        tid = self.add(start=True)
        board = self.board(slim_meta=["gates"])
        board.load(full=[tid])
        board.gate(tid, "merge", label="merge of b", ref="http://x/1")
        self.assertEqual(board.get(tid)["meta"]["gates"]["merge"]["label"], "merge of b")
        self.assertNotIn("gates", self.meta(tid))
        board.flush()
        stored = self.meta(tid)["gates"]["merge"]
        self.assertEqual((stored["label"], stored["ref"]), ("merge of b", "http://x/1"))
        self.assertEqual(board.get(tid)["meta"]["gates"], self.meta(tid)["gates"])
        board.gate(tid, "merge", label="merge of b", ref=None)
        board.flush()
        self.assertIsNone(self.meta(tid)["gates"]["merge"]["ref"])
        board.gate(tid, "merge", clear=True)
        self.assertNotIn("gates", board.get(tid)["meta"])
        board.flush()
        self.assertNotIn("gates", self.meta(tid))

    def test_settle_gives_its_items_with_the_flush_and_the_changed_task_replaces_the_copy(self):
        milestone = self.tg("add", "Goal", "--type", "milestone")["id"]
        work = self.add(start=True)
        self.tg("dep", "add", str(milestone), str(work))
        self.tg("done", str(work))
        board = self.board()
        board.load(full=[milestone])
        settled = board.settle()
        board.flush()
        self.assertEqual([(i["id"], i["action"]) for i in settled.value["items"]], [(milestone, "done")])
        self.assertEqual(board.get(milestone)["status"], "done")

    def test_a_restart_forgets_the_copy_the_queue_the_basis_and_the_effects(self):
        tid = self.add(start=True, sessions=[{"id": "a1"}])
        board = self.board()
        board.load(full=[tid])
        board.get(tid)
        board.edit(tid, meta={"sessions": [{"id": "a2"}]})
        board.effects = 2
        board.restart()
        self.assertEqual((board.queue, board.basis, board.effects, board.loaded), ([], {}, 0, False))
        self.assertEqual(self.meta(tid)["sessions"], [{"id": "a1"}])

    def test_an_empty_queue_starts_no_process(self):
        calls = []
        board = boards.Board(lambda args, input=None: calls.append(args) or (0, "", ""), "demo")
        board.flush()
        self.assertEqual(calls, [])

    def test_exit_4_refuses_naming_what_did_not_reach_and_reads_afresh_next(self):
        calls = []

        def call(args, input=None):
            calls.append(args)
            if args[0] == "apply":
                return 4, json.dumps({"ok": False, "reached": [0], "not_reached": [1]}), "boom"
            return 0, json.dumps({"contract": 1, "token": "t", "store": {}, "tasks": [{"id": 5, "project": "demo", "status": "open",
                                                                                       "meta": {}}],
                                  "slim": [], "results": {}, "ready": [], "full": {}}), ""
        board = boards.Board(call, "demo", refused=HostError)
        board.load()
        board.edit(5, meta={"phase": "x"})
        board.start(5)
        with self.assertRaises(HostError) as caught:
            board.flush()
        message = str(caught.exception)
        self.assertIn("start #5", message.split("Reached GitHub")[0])
        self.assertIn("edit #5", message.split("Reached GitHub")[1])
        self.assertIn("Run the command again", message)
        self.assertFalse(board.dirty)
        board.load()
        self.assertIn("--fresh", calls[-1])

    def test_another_refusal_of_apply_drops_the_copy_and_the_queue(self):
        board = boards.Board(lambda args, input=None: (1, "", "error: no such task: 9") if args[0] == "apply" else
                             (0, json.dumps({"contract": 1, "token": "t", "store": {}, "tasks": [{"id": 9, "project": "demo",
                                                                                                  "status": "open", "meta": {}}],
                                             "slim": [], "results": {}, "ready": [], "full": {}}), ""), "demo")
        board.load()
        board.edit(9, meta={"a": 1})
        with self.assertRaises(HostError) as caught:
            board.flush()
        self.assertIn("no such task: 9", str(caught.exception))
        self.assertFalse(board.dirty)
        self.assertFalse(board.loaded)


if __name__ == "__main__":
    unittest.main()
