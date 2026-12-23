"""The cost of a task and the change of a model: the pure modules `cost_stats.py` and `model_watch.py`, and `run.py cost`,
`run.py models` and the commands that feed them, through the run.py command line.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import json
import os
import re
import types
import unittest
import unittest.mock

import test_run as T

import cost_stats as cst
import model_watch as mwatch
import run as runner

MERGE = "MERGE: verified branches into main\n"
CLOSE = ("--verdict", "test-verified", "--ran", "make test")
OLD, NEW, OTHER = "claude-sonnet-1", "claude-sonnet-2", "claude-opus-1"


def count(output, uncached=0, cache_read=0, cache_write=0):
    return {"output": output, "input": uncached, "cache_read": cache_read, "cache_write": cache_write}


def cost(out=100, verify=0, partial=False, by_cause=None, **over):
    tokens = {"worker": count(out, 10, 1000, 20), **({"verifier": count(verify)} if verify else {}),
              "by_model": {over.get("worker_model", OLD): count(out + verify, 10, 1000, 20)},
              **({"by_cause": by_cause} if by_cause else {}), **({"partial": True} if partial else {})}
    return {"attempts": 1, "revisions": 0, "asks": 0, "tier": "implementation", "tokens": tokens, **over}


def merged(*costs, forced=0):
    return [{"id": n, "outcome": "merged", "cost": c, "forced": n <= forced} for n, c in enumerate(costs, 1)]


NO_OVERHEAD = {"manager": None, "pr_manager": None}


class CostStatsTest(unittest.TestCase):
    def group(self, tasks, by="tier", name=None):
        groups = cst.compute(tasks, by)["groups"]
        return next(g for g in groups if g["group"] == name) if name else groups[0]

    def test_median_mean_and_the_three_kinds_of_tokens(self):
        tokens = self.group(merged(cost(10), cost(20), cost(60, verify=30)))["tokens"]
        self.assertEqual(tokens["out"], {"median": 20, "p90": None, "mean": 40})
        self.assertEqual((tokens["in"]["median"], tokens["cache_read"]["median"]), (30, 1000))  # input and cache write are one

    def test_a_percentile_needs_ten_measured_tasks(self):
        nine = merged(*(cost(n) for n in range(1, 10)))
        self.assertIsNone(self.group(nine)["tokens"]["out"]["p90"])
        self.assertIsNone(self.group([*nine, *merged(None)])["tokens"]["out"]["p90"])
        self.assertEqual(self.group([*nine, *merged(cost(100))])["tokens"]["out"]["p90"], 9)

    def test_tasks_group_by_each_dimension(self):
        tasks = merged(cost(role="ui", verify_kind="code", worker_model=OLD), cost(role="ui", verify_kind="design-doc", worker_model=NEW),
                       cost(verify_kind="code", worker_model=NEW))
        for by, want in (("tier", {"implementation": 3}), ("role", {"ui": 2, "unknown": 1}), ("verify_kind", {"code": 2, "design-doc": 1}),
                         ("model", {f"implementation / {OLD}": 1, f"implementation / {NEW}": 2})):
            with self.subTest(by):
                self.assertEqual({g["group"]: g["merged"] for g in cst.compute(tasks, by)["groups"]}, want)

    def text(self, tasks, by="model"):
        return cst.render({**cst.compute(tasks, by), "overhead": NO_OVERHEAD}, "2026-12-01")

    def test_by_model_a_group_is_one_tier_and_the_workers_own_output_stands_apart(self):
        tasks = merged(cost(100, verify=70, worker_model=NEW), cost(80, worker_model=OLD), cost(60, worker_model=NEW, tier="judgement"))
        self.assertEqual([g["group"] for g in cst.compute(tasks, "model")["groups"]],
                         [f"implementation / {OLD}", f"implementation / {NEW}", f"judgement / {NEW}"])
        tokens = self.group(tasks, "model", f"implementation / {NEW}")["tokens"]
        self.assertEqual((tokens["worker_out"]["median"], tokens["out"]["median"]), (100, 170))
        self.assertNotIn("worker_out", self.group(tasks)["tokens"])

    def test_the_note_says_only_what_applies(self):
        few, forced, units = "Fewer than 10 measured tasks", "went to a verifier only because", "not one unit"
        ten = [cost(worker_model=NEW)] * 10
        for name, tasks, by, want in (("ten of one model", merged(*ten), "model", ()), ("nine", merged(*ten[:9]), "model", (few,)),
                                      ("forced", merged(*ten, forced=5), "model", (forced,)), ("by tier", merged(*ten, forced=5), "tier", ()),
                                      ("two models", merged(*ten, cost(worker_model=OLD)), "model", (few, units))):
            with self.subTest(name):
                text = self.text(tasks, by)
                self.assertEqual(tuple(n for n in (few, forced, units) if n in text), want)
        self.assertIn("5 tasks went to a verifier", self.text(merged(*ten, forced=5)))
        self.assertIn("read it with First pass and Attempts", self.text(merged(*ten, forced=5)))
        self.assertIn(f"| implementation / {OLD} * | 1 |", self.text(merged(*ten, cost(worker_model=OLD))))

    def test_partial_tasks_show_their_output_as_a_lower_bound(self):
        tasks = merged(cost(1000), cost(300, verify=20, partial=True), cost(80, partial=True))
        self.assertIn("2 of them measured in part, at least 400 output,", self.text(tasks, "tier"))
        self.assertNotIn("measured in part", self.text(tasks[:1], "tier"))

    def test_by_cause_a_task_gives_each_cause_its_own_tokens(self):
        tasks = merged(cost(100), cost(100, verify=50, attempts=2, attempt_causes={"2": "retry-issues"},
                                        by_cause={"first": count(90, 9, 999, 19), "retry-issues": count(60, 1, 1, 1)}))
        self.assertEqual(self.group(tasks, "cause", "first")["tokens"]["out"], {"median": 95, "p90": None, "mean": 95})
        repair = self.group(tasks, "cause", "retry-issues")
        self.assertEqual((repair["merged"], repair["tokens"]["out"]["median"]), (1, 60))

    def test_by_cause_an_attempt_that_counted_nothing_is_in_no_token_figure(self):
        retry = {"retry-issues": count(60)}
        tasks = merged(cost(100), cost(60, attempt_causes={"2": "retry-issues"}, by_cause=retry), cost(60, attempt_causes={"1": "retry-issues"}, by_cause=retry))
        rows = {g["group"]: (g["merged"], g["measured"], g["tokens"]["out"]["median"]) for g in cst.compute(tasks, "cause")["groups"]}
        self.assertEqual(rows, {"first": (2, 1, 100), "retry-issues": (2, 2, 60)})

    def test_a_task_that_was_not_measured_is_counted_and_never_zero(self):
        result = cst.compute(merged(None, {k: v for k, v in cost().items() if k != "tokens"}, cost(5, partial=True), cost(40)), "tier")
        self.assertEqual((result["merged"], result["not_measured"], result["partial"]["tasks"], result["partial"]["out"]), (4, 2, 1, 5))
        self.assertEqual((result["groups"][0]["measured"], result["groups"][0]["tokens"]["out"]["median"]), (1, 40))

    def test_first_pass_asks_and_the_verifier_share(self):
        group = self.group(merged(cost(60, verify=40, asks=3), cost(revisions=1), cost(attempt_causes={"2": "rebase"}),
                                  cost(attempt_causes={"2": "review-fix"})))
        self.assertEqual((group["first_pass"], group["asks"], group["verifier_share"]), (0.5, 0.75, 0.1))

    def test_the_tokens_of_an_abandoned_task_are_wasted_and_in_no_mean(self):
        tasks = [*merged(cost(10)), {"id": 9, "outcome": "abandoned", "cost": cost(500), "forced": False},
                 {"id": 8, "outcome": "dropped", "cost": cost(1), "forced": False}]
        group = self.group(tasks)
        self.assertEqual((group["merged"], group["tokens"]["out"]["mean"], group["wasted"]["tasks"], group["wasted"]["out"]), (1, 10, 2, 501))

    def test_the_overhead_is_shared_over_the_merged_tasks(self):
        self.assertEqual(cst.overhead(count(100, 10, 400, 30), 4), {"out": 100, "in": 40, "cache_read": 400,
                                                               "per_task": {"out": 25, "in": 10, "cache_read": 100}})
        self.assertIsNone(cst.overhead(count(100), 0)["per_task"])

    def test_a_report_of_nothing_says_so(self):
        text = cst.render({**cst.compute([], "tier"), "overhead": NO_OVERHEAD}, "2026-12-01")
        self.assertIn("0 tasks merged", text)
        self.assertIn("Manager: not measured", text)
        self.assertIn("pr-manager: not measured", text)


class ModelWatchTest(unittest.TestCase):
    def session(self, *models, day=1):
        return mwatch.served_by({"model": m, "at": f"2026-12-{day:02d}T00:00:{n:02d}Z"} for n, m in enumerate(models))

    def seen(self, served=OLD):
        state = {}
        mwatch.see_aliases(state, {"implementation": "sonnet"}, "t0")
        self.assertFalse(mwatch.see_served(state, "implementation", "sonnet", self.session(served), "t0"))
        return state

    def see(self, state, *models, day=2, alias="sonnet"):
        return mwatch.see_served(state, "implementation", alias, self.session(*models, day=day), f"t{day}")

    def test_the_model_of_a_session_is_the_one_of_most_answers(self):
        self.assertIsNone(self.session())
        self.assertIsNone(self.session(mwatch.SYNTHETIC))
        for models, want, settled in (((OLD, mwatch.SYNTHETIC), OLD, True), ((OLD, OLD, NEW, OLD), OLD, True),
                                      ((OLD, OLD, NEW), OLD, False), ((OLD, NEW, NEW), NEW, True), ((OLD, NEW), NEW, True)):
            with self.subTest(models):
                found = self.session(*models)
                self.assertEqual((found["model"], found["settled"]), (want, settled))

    def test_a_session_starts_on_its_model_with_the_first_answer_of_that_model(self):
        self.assertEqual(self.session(OLD, NEW, NEW)["started"], "2026-12-01T00:00:01Z")
        state = self.seen()
        self.assertTrue(self.see(state, OLD, NEW, NEW))
        self.assertTrue(self.see(state, OTHER, OTHER, day=3))

    def test_a_first_sight_is_silent_and_a_new_alias_is_a_change(self):
        state = self.seen()
        self.assertEqual(mwatch.open_changes(state), [])
        self.assertEqual(mwatch.see_aliases(state, {"implementation": "opus"}, "t1"), ["implementation"])
        self.assertEqual(mwatch.see_aliases(state, {"implementation": "opus"}, "t2"), [])
        self.assertEqual(mwatch.describe("implementation", state["implementation"]),
                         f"tier implementation: sonnet ({OLD}) -> opus (no session yet)")
        self.assertFalse(self.see(state, OTHER, alias="opus"))  # its first model belongs to the same change
        self.assertEqual(mwatch.checks_left(state, "implementation", "opus", OTHER), 5)
        self.assertEqual(mwatch.describe("implementation", state["implementation"]), f"tier implementation: sonnet ({OLD}) -> opus ({OTHER})")

    def test_an_alias_that_comes_back_is_no_change(self):
        state = self.seen()
        for alias, want in (("opus", ["implementation"]), ("sonnet", []), ("opus", [])):
            self.assertEqual(mwatch.see_aliases(state, {"implementation": alias}, "t1"), want)
        mwatch.acknowledge(state)
        mwatch.see_aliases(state, {"implementation": "sonnet"}, "t2")
        self.assertFalse(self.see(state, OLD))
        self.assertEqual((mwatch.checks_left(state, "implementation", "sonnet", OLD), mwatch.open_changes(state)), (0, []))

    def test_an_alias_that_comes_back_before_its_first_session_tells_of_its_new_model(self):
        state = {}
        for alias in ("sonnet", "opus"):
            mwatch.see_aliases(state, {"implementation": alias}, "t1")
        self.assertFalse(self.see(state, OTHER, alias="opus"))
        mwatch.acknowledge(state)
        self.assertEqual(mwatch.see_aliases(state, {"implementation": "sonnet"}, "t2"), [])
        self.assertTrue(self.see(state, NEW, day=3))
        self.assertEqual(mwatch.open_changes(state), ["implementation"])
        self.assertEqual(mwatch.describe("implementation", state["implementation"]),
                         f"tier implementation: sonnet (no session yet) -> sonnet ({NEW})")

    def test_a_model_that_a_rolling_alias_serves_anew_is_a_change_once(self):
        state = self.seen()
        self.assertTrue(self.see(state, NEW))
        self.assertFalse(self.see(state, NEW, day=3))

    def test_what_is_no_change(self):
        cases = {"a fallback that comes back": dict(models=(OLD, OLD, NEW, OLD)), "a session that ends on a fallback": dict(models=(OLD, OLD, NEW)),
                 "a model named for one task": dict(models=(OTHER,), alias="opus"), "a session from before the present model": dict(models=(NEW,), day=1)}
        for name, case in cases.items():
            with self.subTest(name):
                state = self.seen()
                self.assertFalse(self.see(state, *case.pop("models"), **case))
                self.assertEqual(state["implementation"]["aliases"], {"sonnet": OLD})

    def test_a_task_from_before_the_switch_that_ends_late_is_no_switch_back(self):
        state = self.seen()
        self.assertTrue(self.see(state, NEW, day=5))
        self.assertFalse(self.see(state, OLD, day=4))

    def left(self, state, model):
        return mwatch.checks_left(state, "implementation", "sonnet", model)

    def count(self, state, model, *tids):
        for tid in tids:
            mwatch.count_task(state, "implementation", model, tid)

    def test_five_tasks_count_each_once_for_each_new_model(self):
        state = self.seen()
        self.see(state, NEW)
        self.count(state, NEW, 1, 1, 2, 3, 4)
        self.assertEqual((self.left(state, NEW), self.left(state, OLD)), (1, 0))  # the first model needs none
        self.count(state, NEW, 5)
        self.assertEqual(self.left(state, NEW), 0)
        self.assertTrue(self.see(state, OTHER, day=3))
        self.assertEqual(self.left(state, OTHER), 5)

    def test_a_tier_that_flips_between_two_models_goes_quiet(self):
        state = self.seen()
        self.assertTrue(self.see(state, NEW, day=2))
        self.count(state, NEW, 1, 2)
        for day in range(3, 9):
            self.assertFalse(self.see(state, OLD if day % 2 else NEW, day=day))
            self.assertEqual((self.left(state, OLD), self.left(state, NEW)), (0, 3))
        self.assertEqual(mwatch.checked_tasks(state), {1, 2})

    def test_an_acknowledged_change_keeps_its_count(self):
        state = self.seen()
        self.see(state, NEW)
        mwatch.acknowledge(state)
        self.assertEqual((mwatch.open_changes(state), self.left(state, NEW)), ([], 5))


class Base(T.Base):
    def lines(self, *messages, **shared):
        """A transcript: one assistant record per message {id, out, model, at, ...}, or per id."""
        records = []
        for n, m in enumerate(messages):
            m = {"out": 10, "read": 100, "model": OLD, "at": f"2026-12-20T00:00:{n:02d}.000Z", "advisor": 0, **shared,
                 **(m if isinstance(m, dict) else {"id": m})}
            usage = {"output_tokens": m["out"], "input_tokens": 1, "cache_read_input_tokens": m["read"], "cache_creation_input_tokens": 2}
            if m["advisor"]:
                usage["iterations"] = [{"type": "message", "output_tokens": m["out"]}, {"type": "advisor_message", "model": OTHER, "output_tokens": m["advisor"]}]
            records.append({"type": "assistant", "timestamp": m["at"], "message": {"id": m["id"], "model": m["model"], "usage": usage}})
        return "".join(json.dumps(r) + "\n" for r in records)

    def folder_of(self, cwd):
        return os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", cwd))

    def write_transcript(self, sid, text, cwd=None, worktree="task-1", sub=None):
        """The transcript of a session, or of its subagent `sub`."""
        path = os.path.join(self.folder_of(cwd or self.wt_path(worktree)), f"{sid}/subagents/{sub}.jsonl" if sub else f"{sid}.jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def passed(self, *messages, title="Sweep domains", model=OLD, meta=None, **over):
        """A task whose worker, served by `model`, committed and passed; `messages` are its transcript. Its id."""
        task = self.add_task(title, start=True, attempt=1, **(meta or {}))
        self.record_sessions(task, self.launched(task, sessionId=f"sid-{task}", **over))
        wt = self.task_wt(task)
        self.pass_report(task, wt=wt, head=self.wt_commit(wt, f"out-{task}.txt"))
        self.write_transcript(f"sid-{task}", self.lines(*(messages or (f"m{task}",)), model=model), worktree=f"task-{task}")
        self.agents(self.finished(f"task-{task}"))
        return task

    def verified(self, task, out=4):
        """The verdict of a verifier session of the task, with its transcript."""
        self.record_sessions(task, *self.meta(task)["sessions"], {**self.entry(task, kind="verify"), "sessionId": f"vid-{task}"})
        head = self.git("rev-parse", "HEAD", cwd=self.task_wt(task))
        self.add_result(task, "PASS", f"Status: PASS\nVerdict: test-verified\nHead: {head}\n", kind="verify", by=f"verify-{task}-1")
        self.write_transcript(f"vid-{task}", self.lines({"id": f"v{task}", "out": out}, model=OTHER), worktree=f"verify-{task}-1")
        self.agents(self.finished(f"task-{task}"), self.finished(f"verify-{task}-1"))
        return task

    def in_process(self, task):
        """A Run in this process, so that a test can put a fault in the cost step."""
        with unittest.mock.patch.dict(os.environ, self.env, clear=True):
            run = runner.Run(types.SimpleNamespace(root=self.root, tg=T.TG, run_dir=None, json=True, command="close"))
            return run, run.show(task)

    def costs(self, *args):
        return json.loads(self.ok("cost", *args, "--json").stdout)

    def models_seen(self):
        with open(os.path.join(self.root, ".agentic-team", "models-seen.json")) as fh:
            return json.load(fh)

    def checked(self, model=NEW):
        """The tasks of the implementation tier that a verifier checked for `model`."""
        return self.models_seen()["implementation"]["models"][model]


class CostTest(Base):
    def setUp(self):
        super().setUp()
        self.orders(MERGE)

    def closed(self, task):
        self.events("close", str(task), *CLOSE)
        meta = self.meta(task)
        self.assertIn("merged_at", meta)
        return meta

    def test_a_local_close_and_merge_fills_the_usage_and_the_cost_of_every_session(self):
        task = self.verified(self.passed("m1", "m2"))
        self.ok("close", str(task))
        meta = self.meta(task)
        self.assertEqual([e["usage"]["out"] for e in meta["sessions"]], [20, 4])
        found = meta["cost"]
        self.assertRegex(found.pop("measured_at"), r"^\d{4}-\d\d-\d\dT")
        self.assertEqual(found, {"format": 1, "outcome": "merged", "tier": "implementation", "verify_kind": "code", "worker_model": OLD,
                                 "verifier_model": OTHER, "attempts": 1, "revisions": 0, "asks": 0,
                                 "tokens": {"worker": count(20, 2, 200, 4), "verifier": count(4, 1, 100, 2),
                                            "by_model": {OLD: count(20, 2, 200, 4), OTHER: count(4, 1, 100, 2)}}})

    def test_a_rerun_keeps_the_first_cost(self):
        task = self.passed()
        first = self.closed(task)["cost"]
        self.write_transcript(f"sid-{task}", self.lines({"id": "m1", "out": 999}))
        self.run_cmd("close", str(task), *CLOSE)
        self.ok("record")
        self.assertEqual(self.meta(task)["cost"], first)

    def test_each_message_counts_once_over_copies_streams_subagents_and_forks(self):
        task = self.passed()
        self.record_sessions(task, self.launched(task, sessionId="sid-1"),
                             {**self.launched(task), "id": "sess-copy", "sessionId": "sid-copy", "resumed_from": f"sess-task-{task}-1"})
        self.write_transcript("sid-1", self.lines({"id": "m1", "out": 1}, {"id": "m1", "out": 9}, "m2"))  # m1 is streamed
        self.write_transcript("sid-copy", self.lines({"id": "m1", "out": 9}, "m2", "m3"))  # the copy repeats m1 and m2
        self.write_transcript("sid-1", self.lines({"id": "s1", "out": 100}), sub="agent-a")
        self.write_transcript("sid-1", self.lines("m1", {"id": "s2", "out": 200}), sub="deep/agent-fork")  # a fork repeats m1
        meta = self.closed(task)
        self.assertEqual(meta["cost"]["tokens"]["worker"]["output"], 9 + 10 + 10 + 100 + 200)
        self.assertEqual(set(meta["cost"]["tokens"]), {"worker", "by_model"})
        self.assertEqual([e["usage"]["out"] for e in meta["sessions"]], [19, 10])  # `usage` stays that of the session's own transcript

    def test_the_tokens_of_the_advisor_tool_are_in_the_cost(self):
        task = self.passed({"id": "m1", "advisor": 50}, {"id": "m1", "advisor": 50})
        self.assertEqual(self.closed(task)["cost"]["tokens"],
                         {"worker": count(60, 1, 100, 2), "by_model": {OLD: count(10, 1, 100, 2), OTHER: count(50)}})

    def test_the_model_of_a_task_is_the_one_of_most_of_the_workers_answers(self):
        task = self.passed("m1", "m2", {"id": "m3", "model": NEW}, {"id": "x", "model": mwatch.SYNTHETIC, "out": 0, "read": 0})
        found = self.closed(task)["cost"]
        self.assertEqual(found["worker_model"], OLD)
        self.assertEqual(found["tokens"], {"worker": count(30, 3, 300, 6), "by_model": {OLD: count(20, 2, 200, 4), NEW: count(10, 1, 100, 2)}})

    def test_a_transcript_that_is_gone_counts_with_the_usage_that_a_record_noted(self):
        task = self.passed()
        first = {**self.meta(task)["sessions"][0], "sessionId": "sid-gone", "usage": {"out": 70, "in": 5, "cache_read": 600, "cache_write": 8}}
        self.record_sessions(task, first, self.launched(task, 2, cause="retry-issues", sessionId="sid-second"))
        self.tg("edit", str(task), "--meta", "attempt=2")
        self.write_transcript("sid-second", self.lines({"id": "n1", "out": 7}))
        gone, read = count(70, 5, 600, 8), count(7, 1, 100, 2)
        self.assertEqual(self.measured(task)["tokens"], {"worker": count(77, 6, 700, 10), "by_model": {runner.cst.UNKNOWN: gone, OLD: read},
                                                         "by_cause": {"first": gone, "retry-issues": read}, "partial": True})

    def test_a_task_that_closes_outside_git_is_in_the_report(self):
        task = self.passed()
        self.ok("close", str(task), *CLOSE, "--ref", "artifact:report-v1")
        meta = self.meta(task)
        self.assertEqual((self.status_of(task), "merged_at" in meta, meta["cost"]["outcome"]), ("done", False, "merged"))
        self.assertEqual(meta["cost"]["tokens"]["worker"]["output"], 10)
        self.assertEqual(meta["sessions"][0]["usage"]["out"], 10)
        self.assertEqual((self.costs()["merged"], self.costs()["groups"][0]["measured"]), (1, 1))

    def test_a_close_outside_git_that_stopped_halfway_is_measured_when_it_goes_on(self):
        for command in (("close", "1"), ("record",)):
            with self.subTest(command):
                self.fresh()
                task = self.passed()
                self.tg("edit", str(task), "--meta", "phase=merged", "verdict=test-verified", "verdict_ref=artifact:report-v1")
                self.ok(*command)
                self.assertEqual((self.status_of(task), self.meta(task)["cost"]["tokens"]["worker"]["output"]), ("done", 10))

    def test_what_makes_a_measurement_partial(self):
        def missing(task):
            self.record_sessions(task, *self.meta(task)["sessions"], {**self.entry(task, kind="verify"), "sessionId": "gone"})

        def damaged(task):
            with open(self.write_transcript(f"sid-{task}", self.lines("m1")), "ab") as fh:
                fh.write(b'{"type": "assistant", "message": {"id": "m2", "usa\n\xff\xfe\n')

        def lost_parent(task):
            self.record_sessions(task, {**self.meta(task)["sessions"][0], "resumed_from": "sess-lost"})

        for state in (missing, damaged, lost_parent):
            with self.subTest(state.__name__):
                self.fresh()
                self.orders(MERGE)
                task = self.passed("m1")
                state(task)
                found = self.closed(task)["cost"]
                self.assertEqual((found["tokens"]["partial"], found["tokens"]["worker"]["output"]), (True, 10))

    def measured(self, task):
        run, node = self.in_process(task)
        with unittest.mock.patch.dict(os.environ, self.env, clear=True):
            return runner.measure_cost(run, node, "merged")[0]

    def test_a_session_that_still_runs_makes_the_measurement_partial(self):
        task = self.passed("m1")
        self.agents(self.row(f"task-{task}"))
        self.assertEqual(self.measured(task)["tokens"], {"worker": count(10, 1, 100, 2), "by_model": {OLD: count(10, 1, 100, 2)}, "partial": True})

    def test_a_huge_transcript_is_not_read(self):
        task = self.passed("m1")
        with unittest.mock.patch.object(runner, "TRANSCRIPT_MAX_BYTES", 10):
            found = self.measured(task)
        self.assertEqual(("tokens" in found, found["attempts"]), (False, 1))

    def test_no_transcript_gives_no_figures_and_the_task_still_merges(self):
        task = self.passed()
        os.remove(os.path.join(self.folder_of(self.wt_path(f"task-{task}")), f"sid-{task}.jsonl"))
        found = self.closed(task)["cost"]
        self.assertEqual(("tokens" in found, found["attempts"]), (False, 1))
        self.assertEqual((self.costs()["merged"], self.costs()["not_measured"]), (1, 1))

    def test_a_conflict_in_the_cost_step_reaches_the_command(self):
        def conflict(*_):
            raise runner.brd.Conflict("another writer", 0, {}, {}, [])
        task = self.passed()
        with self.assertRaises(runner.brd.Conflict):
            self.merge_in_process(task, conflict)
        self.assertNotIn("merged_at", self.meta(task))

    def merge_in_process(self, task, measure=runner.measure_sessions):
        """mark_merged with `measure` as the step that reads the transcripts; its events, and "stopped" when it was killed there."""
        run, node = self.in_process(task)
        with unittest.mock.patch.dict(os.environ, self.env, clear=True), unittest.mock.patch.object(runner, "measure_sessions", measure):
            try:
                with run.board.together():
                    runner.mark_merged(run, node, "manager")
                run.board.flush()
            except KeyboardInterrupt:
                return run.events, "stopped"
        return run.events, None

    def test_a_failure_in_the_cost_step_never_stops_a_merge(self):
        task = self.passed()

        def broken(*_):
            raise ZeroDivisionError("x")
        events, _ = self.merge_in_process(task, broken)
        self.assertEqual((self.status_of(task), "cost" in self.meta(task)), ("done", False))
        self.assertIn("were not measured (ZeroDivisionError: x)", self.one(events, "warn")["detail"])

    def test_a_crash_in_the_cost_step_loses_and_repeats_no_merge(self):
        task = self.passed()

        def killed(*_):
            raise KeyboardInterrupt
        self.assertEqual(self.merge_in_process(task, killed)[1], "stopped")
        self.assertNotIn("merged_at", self.meta(task))  # nothing half written: the merge is recorded again, with its cost
        self.assertEqual(self.merge_in_process(task), ([], None))
        first = self.meta(task)
        self.assertEqual((self.status_of(task), first["cost"]["tokens"]["worker"]["output"]), ("done", 10))
        self.merge_in_process(task, killed)  # a rerun reads no transcript
        self.assertEqual({k: self.meta(task)[k] for k in ("merged_at", "cost")}, {k: first[k] for k in ("merged_at", "cost")})

    def test_an_abandoned_and_a_dropped_task_are_wasted_and_a_relaunch_takes_the_cost_back(self):
        for command, outcome in ((("abandon", "1", "operator"), "abandoned"), (("drop", "1"), "dropped")):
            with self.subTest(outcome):
                self.fresh()
                self.orders(MERGE)
                task = self.passed()
                self.ok(*command, "--why", "not needed")
                self.assertEqual((self.meta(task)["cost"]["outcome"], self.meta(task)["cost"]["tokens"]["worker"]["output"]), (outcome, 10))
                self.assertEqual(self.costs()["groups"][0]["wasted"], {"tasks": 1, "out": 10, "in": 3, "cache_read": 100})
        self.fresh()
        task = self.passed()
        self.ok("abandon", str(task), "stuck", "--why", "no progress")
        self.agents()
        self.ok("launch", str(task), "--attempt", "2")
        self.assertNotIn("cost", self.meta(task))

    def test_the_causes_the_revisions_and_the_asks_are_counted(self):
        task = self.passed()
        self.record_sessions(task, *self.meta(task)["sessions"], self.launched(task, 2, cause="retry-issues", sessionId="sid-second"))
        self.tg("edit", str(task), "--meta", "attempt=2")
        self.write_transcript("sid-second", self.lines({"id": "n1", "out": 7}))
        for kind, by in (("ask", f"task-{task}-1"), ("ask", f"task-{task}-2"), ("revise", "manager")):
            self.add_result(task, "OPEN", "Question: x\n", kind=kind, by=by)
        found = self.measured(task)
        self.assertEqual((found["attempt_causes"], found["attempts"], found["asks"], found["revisions"]), ({"2": "retry-issues"}, 2, 2, 1))
        self.assertEqual(found["tokens"]["by_cause"], {"first": count(10, 1, 100, 2), "retry-issues": count(7, 1, 100, 2)})

    def test_a_resumed_attempt_keeps_the_cause_it_started_with(self):
        for attempt, cause in ((2, "rebase"), (1, None)):
            with self.subTest(cause):
                self.fresh()
                task = self.passed()
                first = {**self.launched(task, attempt), "sessionId": f"sid-{task}", **({"cause": cause} if cause else {})}
                resumed = {**self.entry(task, attempt), "id": "sess-copy", "sessionId": "sid-copy", "resumed_from": first["id"], "revision": 1}
                self.record_sessions(task, first, resumed)
                self.tg("edit", str(task), "--meta", f"attempt={attempt}")
                self.write_transcript("sid-copy", self.lines(f"m{task}", {"id": "n1", "out": 7}))
                found = self.measured(task)
                self.assertEqual((found.get("attempt_causes"), found["tokens"].get("by_cause")),
                                 ({"2": "rebase"}, {"rebase": count(17, 2, 200, 4)}) if cause else (None, None))
                self.assertEqual(found["tokens"]["worker"]["output"], 17)

    def test_the_overhead_counts_each_manager_session_of_the_period_once(self):
        for session in ("mgr-one", "mgr-two", "mgr-two"):
            self.ok("record", "--manager", env=dict(self.env, CLAUDE_CODE_SESSION_ID=session))
        now, long_ago = T.datetime.datetime.now(T.datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "2020-01-01T00:00:00.000Z"
        agent = json.dumps({"type": "agent-setting", "agentSetting": "agentic-team:pr-manager"}) + "\n"
        self.write_transcript("mgr-one", self.lines({"id": "a", "out": 5, "at": long_ago}, {"id": "b", "out": 40}, at=now), cwd=self.root)
        self.write_transcript("mgr-two", self.lines({"id": "b", "out": 40}, {"id": "c", "out": 2}, at=now), cwd=self.root)  # a resumed copy
        self.write_transcript("prm", agent + self.lines({"id": "d", "out": 8}, at=now, model=NEW), cwd=self.root)
        self.write_transcript("someone", self.lines({"id": "e", "out": 1000}, at=now), cwd=self.root)
        for n in (1, 2):
            self.closed(self.passed(title=f"Task {n}"))
        extra = self.costs()["overhead"]
        self.assertEqual({part: (e["sessions"], e["models"], e["out"], e["per_task"]["out"]) for part, e in extra.items()},
                         {"manager": (2, [OLD], 42, 21), "pr_manager": (1, [NEW], 8, 4)})
        text = self.ok("cost").stdout
        self.assertIn(f"\nManager (2 sessions, {OLD}): 42 output", text)
        self.assertIn(f"\npr-manager (1 session, {NEW}): 8 output", text)

    def test_a_task_from_before_the_report_is_not_measured(self):
        old = self.add_task("Old", start=True, attempt=1, phase="merged", merged_at=T.datetime.datetime.now(T.datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.tg("done", str(old))
        self.closed(self.passed())
        result = self.costs()
        self.assertEqual((result["merged"], result["not_measured"], result["groups"][0]["merged"]), (2, 1, 1))
        self.assertIn("2 tasks merged; 1 not measured", self.ok("cost", "--by", "model").stdout)
        self.assertEqual(self.costs("--since", "2099-01-01")["merged"], 0)

    def test_a_cost_in_a_format_that_this_version_does_not_know_is_not_measured(self):
        task = self.passed()
        self.closed(task)
        self.assertEqual(self.costs()["not_measured"], 0)
        self.tg("edit", str(task), "--meta", "cost=" + json.dumps({**self.meta(task)["cost"], "format": 2}))
        self.assertEqual((self.costs()["merged"], self.costs()["not_measured"]), (1, 1))

    def test_the_commands_of_every_day_read_no_transcript_of_a_merged_task(self):
        task = self.passed()
        self.closed(task)
        wrapper, log = os.path.join(self.dir, "opens.py"), os.path.join(self.dir, "opens.log")
        with open(wrapper, "w") as fh:
            fh.write(f"import sys\nsys.path.insert(0, {os.path.dirname(T.RUN)!r})\nimport run\nseen = []\n"
                     "sys.addaudithook(lambda event, args: seen.append(str(args[0])) if event == 'open' else None)\n"
                     f"try:\n    run.main()\nfinally:\n    paths = list(seen)\n    open({log!r}, 'w').write('\\n'.join(paths))\n")
        for command in ("record", "status", "cost"):
            with self.subTest(command):
                out = T.subprocess.run([T.sys.executable, wrapper, "--root", self.root, "--tg", T.TG, command], capture_output=True, text=True,
                                       cwd=self.dir, env=self.env)
                self.assertEqual(out.returncode, 0, out.stderr)
                with open(log) as fh:
                    opened = fh.read().splitlines()
                self.assertTrue(opened)
                self.assertEqual([p for p in opened if f"sid-{task}" in p], [])


class ModelChangeTest(Base):
    def setUp(self):
        super().setUp()
        self.orders(MERGE)

    def note_old_model(self):
        """A first task on the old model: it sets the baseline."""
        first = self.passed(title="Baseline")
        events = self.events("record")
        self.assertEqual(self.named(events, "model-changed"), [])
        self.assertIn("rerun VERIFY", self.one(events, "arrived")["next"])
        self.ok("close", str(first), *CLOSE)

    def new_task(self, n=1, model=NEW, **kw):
        return self.passed({"id": f"n{n}", "at": f"2026-12-21T00:00:{n:02d}.000Z"}, title=f"Task {n}", model=model, **kw)

    def test_a_first_run_is_silent(self):
        self.assertEqual(self.named(self.events("record"), "model-changed"), [])
        self.assertEqual(self.models_seen()["implementation"], {"alias": "sonnet", "aliases": {"sonnet": None}, "since": None,
                                                                "models": {}, "change": None})
        self.assertNotIn("Model changed", self.ok("status").stdout)
        self.assertEqual(self.named(self.events("record"), "model-changed"), [])

    def test_a_new_alias_in_the_config_is_told_once_and_shown_until_it_is_acknowledged(self):
        self.ok("record")
        self.write_config('[models]\nimplementation = "opus"\n')
        event = self.one(self.events("record"), "model-changed")
        self.assertEqual(event["detail"], "tier implementation: sonnet (no session yet) -> opus (no session yet)")
        self.assertIn("After a model change", event["next"])
        self.assertEqual(self.named(self.events("record"), "model-changed"), [])
        for args in (("status",), ("status", "--brief")):
            self.assertIn("Model changed: tier implementation: sonnet", self.ok(*args).stdout)
        self.assertIn("model-changed: tier implementation: sonnet", self.ok("prime").stdout)
        self.assertIn("not acknowledged", self.ok("models").stdout)
        self.ok("models", "--ack")
        self.assertNotIn("model-changed", self.ok("prime").stdout)
        self.assertNotIn("Model changed", self.ok("status").stdout)
        self.assertNotIn("not acknowledged", self.ok("models").stdout)

    def test_a_rolling_alias_that_serves_a_new_model_sends_the_task_to_a_verifier(self):
        self.note_old_model()
        task = self.new_task()
        events = self.events("record")
        self.assertEqual(self.one(events, "model-changed")["detail"], f"tier implementation: sonnet ({OLD}) -> sonnet ({NEW})")
        self.assertIn(f"run.py verify {task} (the model of its tier changed: 5 more", self.one(events, "arrived")["next"])
        refused = self.run_cmd("close", str(task), *CLOSE)
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertIn(f"run run.py verify {task}", refused.stderr)
        self.assertNotIn("merged_at", self.meta(task))
        self.ok("close", str(self.verified(task)))
        self.assertEqual(self.checked(), [task])
        self.assertIn(f"{NEW}: 1 of 5 code tasks checked", self.ok("models").stdout)
        self.assertEqual(self.costs("--by", "model")["forced_checks"], 1)

    def test_a_verdict_of_ci_is_one_of_the_five_checks(self):
        self.note_old_model()
        task = self.new_task()
        head = self.git("rev-parse", "HEAD", cwd=self.task_wt(task))
        self.add_result(task, "PASS", f"Status: PASS\nVerdict: test-verified\nHead: {head}\n", kind="verify", by="ci")
        self.ok("close", str(task))
        self.assertEqual(self.checked(), [task])

    def test_a_close_without_a_record_before_it_learns_the_new_model_too(self):
        self.note_old_model()
        task = self.new_task()
        self.assertEqual(self.run_cmd("close", str(task), *CLOSE).returncode, 2)
        self.assertIn("Model changed", self.ok("status").stdout)

    def test_the_sixth_task_closes_on_the_managers_verdict(self):
        self.note_old_model()
        for n in range(1, 6):
            task = self.new_task(n)
            self.assertEqual(self.run_cmd("close", str(task), *CLOSE).returncode, 2, n)
            self.assertNotIn("compare", self.ok("models").stdout)
            checked = self.named(self.events("close", str(self.verified(task))), "model-checked")
            self.assertEqual(len(checked), int(n == 5), n)
        self.assertEqual(checked[0]["detail"], f"tier implementation: 5 of 5 code tasks checked on {NEW}")
        self.assertIn("run.py cost --by model and report to the owner", checked[0]["next"])
        self.assertIn(f"{NEW}: 5 of 5 code tasks checked; once these 5 are merged, compare run.py cost --by model", self.ok("models").stdout)
        self.assertEqual(self.named(self.events("close", str(self.new_task(6)), *CLOSE), "model-checked"), [])
        self.assertEqual(len(self.checked()), 5)

    def test_a_task_that_fails_first_or_closes_twice_counts_once(self):
        self.orders("")
        self.ok("record")
        self.ok("close", str(self.passed(title="Baseline")), *CLOSE)
        task = self.new_task()
        self.ok("record")
        self.add_result(task, "ISSUES", "Status: ISSUES\nVerdict: verify-failed\nIssues:\n- blocking: x\n", kind="verify", by=f"verify-{task}-1")
        self.ok("close", str(task))
        self.assertEqual(self.checked(), [])
        self.verified(task)
        self.ok("close", str(task))
        self.ok("close", str(task))
        self.assertEqual(self.checked(), [task])

    def test_a_task_of_another_tier_or_on_a_model_named_for_it_is_not_held(self):
        self.note_old_model()
        self.assertEqual(self.run_cmd("close", str(self.new_task(1)), *CLOSE).returncode, 2)
        for n, tier in ((2, "mechanical"), (3, "implementation")):
            task = self.new_task(n, model=OTHER)
            entry = self.meta(task)["sessions"][0]
            self.record_sessions(task, {**entry, "tier": tier, "model": "opus"})
            self.ok("close", str(task), *CLOSE)

    def test_a_broken_file_of_models_warns_and_starts_over(self):
        self.note_old_model()
        path = os.path.join(self.root, ".agentic-team", "models-seen.json")
        for text in ("{", "[]", '{"implementation": 3}'):
            with self.subTest(text):
                with open(path, "w") as fh:
                    fh.write(text)
                self.assertIn("Model changed: unknown, models-seen.json cannot be read", self.ok("status").stdout)
                self.assertEqual(self.run_cmd("models").returncode, 2)
                events = self.events("record")
                self.assertIn("models-seen.json is broken", self.one(events, "warn")["detail"])
                self.assertEqual(self.named(events, "model-changed"), [])
                self.assertEqual(self.named(self.events("record"), "warn"), [])
                self.assertEqual(self.models_seen()["implementation"]["alias"], "sonnet")
        os.remove(path)
        self.assertEqual(self.named(self.events("record"), "warn"), [])  # no file is a first run

    def test_a_command_that_starts_over_keeps_the_change_and_repeats_nothing(self):
        self.note_old_model()
        task = self.new_task()
        run, node = self.in_process(task)
        with unittest.mock.patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(runner.checks_due(run, node, count=True), 5)
            self.assertEqual(run.board.effects, 0)  # so a Conflict may start the command over
            run.reset_command()
            run.board.restart()
            runner.checks_due(run, run.show(task), count=True)
        self.assertEqual(self.checked(), [task])
        self.assertIn("Model changed", self.ok("status").stdout)


if __name__ == "__main__":
    unittest.main()
