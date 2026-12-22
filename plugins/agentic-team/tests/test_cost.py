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


def cost(out=100, verify=0, **over):
    return {"task": [out, 10, 1000, 20], "verify": [verify, 0, 0, 0], "attempts": 1, "revisions": 0, "asks": 0, "tier": "implementation", **over}


def merged(*costs):
    return [{"id": n, "outcome": "merged", "cost": c} for n, c in enumerate(costs, 1)]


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
        tasks = merged(cost(role="ui", kind="code", model=OLD), cost(role="ui", kind="design-doc", model=NEW), cost(kind="code", model=NEW))
        for by, want in (("tier", {"implementation": 3}), ("role", {"ui": 2, "unknown": 1}), ("verify_kind", {"code": 2, "design-doc": 1}),
                         ("model", {OLD: 1, NEW: 2})):
            with self.subTest(by):
                self.assertEqual({g["group"]: g["merged"] for g in cst.compute(tasks, by)["groups"]}, want)

    def test_by_cause_a_task_gives_each_cause_its_own_tokens(self):
        tasks = merged(cost(100), cost(100, verify=50, attempts=2, causes={"retry-issues": [60, 1, 1, 1]}))
        self.assertEqual(self.group(tasks, "cause", "first")["tokens"]["out"], {"median": 95, "p90": None, "mean": 95})
        repair = self.group(tasks, "cause", "retry-issues")
        self.assertEqual((repair["merged"], repair["tokens"]["out"]["median"]), (1, 60))

    def test_a_task_that_was_not_measured_is_counted_and_never_zero(self):
        result = cst.compute(merged(None, {k: v for k, v in cost().items() if k not in ("task", "verify")}, cost(5, partial=True), cost(40)), "tier")
        self.assertEqual((result["merged"], result["not_measured"], result["partial"]), (4, 2, 1))
        self.assertEqual((result["groups"][0]["measured"], result["groups"][0]["tokens"]["out"]["median"]), (1, 40))

    def test_first_pass_asks_and_the_verifier_share(self):
        group = self.group(merged(cost(60, verify=40, asks=3), cost(revisions=1), cost(causes={"rebase": [1, 0, 0, 0]}),
                                  cost(causes={"review-fix": [1, 0, 0, 0]})))
        self.assertEqual((group["first_pass"], group["asks"], group["verifier_share"]), (0.5, 0.75, 0.1))

    def test_the_tokens_of_an_abandoned_task_are_wasted_and_in_no_mean(self):
        tasks = [*merged(cost(10)), {"id": 9, "outcome": "abandoned", "cost": cost(500)}, {"id": 8, "outcome": "dropped", "cost": cost(1)}]
        group = self.group(tasks)
        self.assertEqual((group["merged"], group["tokens"]["out"]["mean"], group["wasted"]["tasks"], group["wasted"]["out"]), (1, 10, 2, 501))

    def test_the_overhead_is_shared_over_the_merged_tasks(self):
        self.assertEqual(cst.overhead([100, 10, 400, 30], 4), {"out": 100, "in": 40, "cache_read": 400,
                                                               "per_task": {"out": 25, "in": 10, "cache_read": 100}})
        self.assertIsNone(cst.overhead([100, 0, 0, 0], 0)["per_task"])

    def test_a_report_of_nothing_says_so(self):
        text = cst.render({**cst.compute([], "tier"), "overhead": None}, "2026-12-01")
        self.assertIn("0 tasks merged", text)
        self.assertIn("Manager and pr-manager: not measured", text)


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

    def test_a_first_sight_is_silent_and_a_new_alias_is_a_change(self):
        state = self.seen()
        self.assertEqual(mwatch.open_changes(state), [])
        self.assertEqual(mwatch.see_aliases(state, {"implementation": "opus"}, "t1"), ["implementation"])
        self.assertEqual(mwatch.see_aliases(state, {"implementation": "opus"}, "t2"), [])
        self.assertEqual(mwatch.describe("implementation", state["implementation"]),
                         f"tier implementation: sonnet ({OLD}) -> opus (no session yet)")
        self.assertFalse(self.see(state, OTHER, alias="opus"))  # its first model belongs to the same change
        self.assertEqual(mwatch.checks_left(state, "implementation", "opus", OTHER), 5)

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
                self.assertEqual(state["implementation"]["served"], OLD)

    def test_a_task_from_before_the_switch_that_ends_late_is_no_switch_back(self):
        state = self.seen()
        self.assertTrue(self.see(state, NEW, day=5))
        self.assertFalse(self.see(state, OLD, day=4))

    def test_five_tasks_count_each_once_and_a_new_change_starts_again(self):
        state = self.seen()
        self.see(state, NEW)
        for tid in (1, 1, 2, 3, 4):
            mwatch.count_task(state, "implementation", tid)
        self.assertEqual(mwatch.checks_left(state, "implementation", "sonnet", NEW), 1)
        self.assertEqual(mwatch.checks_left(state, "implementation", "sonnet", OLD), 0)  # the old model still served this one
        mwatch.count_task(state, "implementation", 5)
        self.assertEqual(mwatch.checks_left(state, "implementation", "sonnet", NEW), 0)
        self.see(state, OTHER, day=3)
        self.assertEqual(mwatch.checks_left(state, "implementation", "sonnet", OTHER), 5)

    def test_an_acknowledged_change_keeps_its_count(self):
        state = self.seen()
        self.see(state, NEW)
        self.assertEqual((mwatch.acknowledge(state), mwatch.acknowledge(state)), (["implementation"], []))
        self.assertEqual((mwatch.open_changes(state), mwatch.checks_left(state, "implementation", "sonnet", NEW)), ([], 5))


class Base(T.Base):
    def lines(self, *messages, **shared):
        """A transcript: one assistant record per message {id, out, model, at, ...}, or per id."""
        records = []
        for n, m in enumerate(messages):
            m = {"out": 10, "read": 100, "model": OLD, "at": f"2026-12-20T00:00:{n:02d}.000Z", "advisor": 0, **shared,
                 **(m if isinstance(m, dict) else {"id": m})}
            usage = {"output_tokens": m["out"], "input_tokens": 1, "cache_read_input_tokens": m["read"], "cache_creation_input_tokens": 2}
            if m["advisor"]:
                usage["iterations"] = [{"type": "message", "output_tokens": m["out"]}, {"type": "advisor_message", "output_tokens": m["advisor"]}]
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

    def costs(self, *args):
        return json.loads(self.ok("cost", *args, "--json").stdout)

    def models_seen(self):
        with open(os.path.join(self.root, ".agentic-team", "models-seen.json")) as fh:
            return json.load(fh)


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
        self.assertEqual([(e["usage"]["out"], e["served"]) for e in meta["sessions"]], [(20, OLD), (4, OTHER)])
        found = meta["cost"]
        self.assertEqual((found["task"], found["verify"]), ([20, 2, 200, 4], [4, 1, 100, 2]))
        self.assertEqual({k: found.get(k) for k in ("outcome", "by", "tier", "kind", "model", "models", "attempts", "sessions", "revisions", "asks", "partial")},
                         {"outcome": "merged", "by": "manager", "tier": "implementation", "kind": "code", "model": OLD, "models": [OTHER, OLD],
                          "attempts": 1, "sessions": 2, "revisions": 0, "asks": 0, "partial": None})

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
        self.assertEqual(meta["cost"]["task"][0], 9 + 10 + 10 + 100 + 200)
        self.assertNotIn("partial", meta["cost"])
        self.assertEqual([e["usage"]["out"] for e in meta["sessions"]], [19, 10])  # `usage` stays that of the session's own transcript

    def test_the_tokens_of_the_advisor_tool_are_in_the_cost(self):
        task = self.passed({"id": "m1", "advisor": 50}, {"id": "m1", "advisor": 50})
        self.assertEqual(self.closed(task)["cost"]["task"][0], 60)

    def test_a_synthetic_record_names_no_model(self):
        task = self.passed("m1", {"id": "x", "model": mwatch.SYNTHETIC, "out": 0, "read": 0})
        meta = self.closed(task)
        self.assertEqual((meta["cost"]["models"], meta["sessions"][0]["served"]), ([OLD], OLD))

    def test_a_session_served_by_two_models_records_both(self):
        task = self.passed("m1", "m2", {"id": "m3", "model": NEW})
        meta = self.closed(task)
        self.assertEqual((meta["cost"]["model"], meta["cost"]["models"]), (OLD, [OLD, NEW]))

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
                self.assertEqual((found["partial"], found["task"][0]), (True, 10))

    def in_process(self, task):
        """A Run in this process, so that a test can put a fault in the cost step."""
        with unittest.mock.patch.dict(os.environ, self.env, clear=True):
            run = runner.Run(types.SimpleNamespace(root=self.root, tg=T.TG, run_dir=None, json=True, command="close"))
            return run, run.show(task)

    def measured(self, task):
        run, node = self.in_process(task)
        with unittest.mock.patch.dict(os.environ, self.env, clear=True):
            return runner.measure_cost(run, node, "merged")[0]

    def test_a_session_that_still_runs_makes_the_measurement_partial(self):
        task = self.passed("m1")
        self.agents(self.row(f"task-{task}"))
        self.assertEqual((self.measured(task)["partial"], self.measured(task)["task"][0]), (True, 10))

    def test_a_huge_transcript_is_not_read(self):
        task = self.passed("m1")
        with unittest.mock.patch.object(runner, "TRANSCRIPT_MAX_BYTES", 10):
            found = self.measured(task)
        self.assertEqual((found["partial"], "task" in found), (True, False))

    def test_no_transcript_gives_no_figures_and_the_task_still_merges(self):
        task = self.passed()
        os.remove(os.path.join(self.folder_of(self.wt_path(f"task-{task}")), f"sid-{task}.jsonl"))
        found = self.closed(task)["cost"]
        self.assertEqual((found["partial"], "task" in found, found["attempts"]), (True, False, 1))
        self.assertEqual((self.costs()["merged"], self.costs()["not_measured"]), (1, 1))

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
        self.assertEqual((self.status_of(task), first["cost"]["task"][0]), ("done", 10))
        self.merge_in_process(task, killed)  # a rerun reads no transcript
        self.assertEqual({k: self.meta(task)[k] for k in ("merged_at", "cost")}, {k: first[k] for k in ("merged_at", "cost")})

    def test_an_abandoned_and_a_dropped_task_are_wasted_and_a_relaunch_takes_the_cost_back(self):
        for command, outcome in ((("abandon", "1", "operator"), "abandoned"), (("drop", "1"), "dropped")):
            with self.subTest(outcome):
                self.fresh()
                self.orders(MERGE)
                task = self.passed()
                self.ok(*command, "--why", "not needed")
                self.assertEqual((self.meta(task)["cost"]["outcome"], self.meta(task)["cost"]["task"][0]), (outcome, 10))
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
        self.assertEqual((found["causes"], found["attempts"], found["asks"], found["revisions"]), ({"retry-issues": [7, 1, 100, 2]}, 2, 2, 1))

    def test_the_overhead_counts_each_manager_session_of_the_period_once(self):
        for session in ("mgr-one", "mgr-two", "mgr-two"):
            self.ok("record", "--manager", env=dict(self.env, CLAUDE_CODE_SESSION_ID=session))
        now, long_ago = T.datetime.datetime.now(T.datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "2020-01-01T00:00:00.000Z"
        agent = json.dumps({"type": "agent-setting", "agentSetting": "agentic-team:pr-manager"}) + "\n"
        self.write_transcript("mgr-one", self.lines({"id": "a", "out": 5, "at": long_ago}, {"id": "b", "out": 40}, at=now), cwd=self.root)
        self.write_transcript("mgr-two", self.lines({"id": "b", "out": 40}, {"id": "c", "out": 2}, at=now), cwd=self.root)  # a resumed copy
        self.write_transcript("prm", agent + self.lines({"id": "d", "out": 8}, at=now), cwd=self.root)
        self.write_transcript("someone", self.lines({"id": "e", "out": 1000}, at=now), cwd=self.root)
        for n in (1, 2):
            self.closed(self.passed(title=f"Task {n}"))
        extra = self.costs()["overhead"]
        self.assertEqual((extra["sessions"], extra["out"], extra["per_task"]["out"]), (3, 50, 25))

    def test_a_task_from_before_the_report_is_not_measured(self):
        old = self.add_task("Old", start=True, attempt=1, phase="merged", merged_at=T.datetime.datetime.now(T.datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.tg("done", str(old))
        self.closed(self.passed())
        result = self.costs()
        self.assertEqual((result["merged"], result["not_measured"], result["groups"][0]["merged"]), (2, 1, 1))
        self.assertIn("2 tasks merged; 1 not measured", self.ok("cost", "--by", "model").stdout)
        self.assertEqual(self.costs("--since", "2099-01-01")["merged"], 0)

    def test_the_commands_of_every_day_read_no_transcript_of_a_merged_task(self):
        task = self.passed()
        self.closed(task)
        path = self.write_transcript(f"sid-{task}", self.lines("m1"), worktree=f"task-{task}")
        os.chmod(path, 0)
        long_ago = 1_000_000_000
        os.utime(path, (long_ago, long_ago))
        for command in ("record", "status", "cost"):
            self.ok(command)
        self.assertEqual(self.costs()["groups"][0]["tokens"]["out"]["median"], 10)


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
        self.assertEqual(self.models_seen()["implementation"], {"alias": "sonnet", "served": None, "since": None, "change": None})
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
        self.assertIn("0 of 5 code tasks checked", self.ok("models").stdout)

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
        self.assertEqual(self.models_seen()["implementation"]["change"]["tasks"], [task])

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
            self.ok("close", str(self.verified(task)))
        self.ok("close", str(self.new_task(6)), *CLOSE)
        self.assertEqual(len(self.models_seen()["implementation"]["change"]["tasks"]), 5)

    def test_a_task_that_fails_first_or_closes_twice_counts_once(self):
        self.orders("")
        self.ok("record")
        self.ok("close", str(self.passed(title="Baseline")), *CLOSE)
        task = self.new_task()
        self.ok("record")
        self.add_result(task, "ISSUES", "Status: ISSUES\nVerdict: verify-failed\nIssues:\n- blocking: x\n", kind="verify", by=f"verify-{task}-1")
        self.ok("close", str(task))
        self.assertEqual(self.models_seen()["implementation"]["change"]["tasks"], [])
        self.verified(task)
        self.ok("close", str(task))
        self.ok("close", str(task))
        self.assertEqual(self.models_seen()["implementation"]["change"]["tasks"], [task])

    def test_a_task_of_another_tier_or_on_a_model_named_for_it_is_not_held(self):
        self.note_old_model()
        self.assertEqual(self.run_cmd("close", str(self.new_task(1)), *CLOSE).returncode, 2)
        for n, tier in ((2, "mechanical"), (3, "implementation")):
            task = self.new_task(n, model=OTHER)
            entry = self.meta(task)["sessions"][0]
            self.record_sessions(task, {**entry, "tier": tier, "model": "opus"})
            self.ok("close", str(task), *CLOSE)

    def test_a_missing_or_broken_file_of_models_starts_again_in_silence(self):
        self.note_old_model()
        path = os.path.join(self.root, ".agentic-team", "models-seen.json")
        for text in ("{", "[]", '{"implementation": 3}'):
            with self.subTest(text):
                with open(path, "w") as fh:
                    fh.write(text)
                self.assertEqual(self.named(self.events("record"), "model-changed"), [])
                self.assertEqual(self.models_seen()["implementation"]["alias"], "sonnet")


if __name__ == "__main__":
    unittest.main()
