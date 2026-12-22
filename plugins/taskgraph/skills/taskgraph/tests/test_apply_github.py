"""tg apply and tg snapshot against the cached GitHub store and the fake GitHub: remote calls, the edge refresh, deferred keys, a push that stops halfway."""
import io
import json
import sqlite3
import sys
import time
from contextlib import closing, redirect_stderr, redirect_stdout

import pytest

import tgcli as tg
from tgstore.cached import CachedRemoteStore
from tgstore.config import Entry
from tgstore.github.remote import GitHubRemote


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setenv("TASKGRAPH_TODAY", "2026-10-13")
    monkeypatch.delenv("TASKGRAPH_SETTLE", raising=False)


class Env:
    def __init__(self, fake, tmp_path, monkeypatch):
        self.fake, self.monkeypatch = fake, monkeypatch
        self.cache = tmp_path / "cache.db"
        self.entry = Entry("demo", "github", "o/demo", cache=str(self.cache), local=("sessions",), deferred=("tokens",), local_results=("ack",))
        self.use()

    def use(self):
        self.monkeypatch.setattr(tg, "open_store", lambda args: CachedRemoteStore(GitHubRemote(self.entry), self.entry, tg.load, "demo"))

    def run(self, *args, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        self.monkeypatch.setattr(sys, "stdin", io.StringIO(stdin or ""))
        with redirect_stdout(out), redirect_stderr(err):
            code = tg.main(["--project", "demo", "--json", *args])
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args):
        code, out, err = self.run(*args)
        assert code == 0, err
        return json.loads(out) if out.strip() else None

    def apply(self, *ops):
        code, out, err = self.run("apply", stdin=json.dumps({"ops": list(ops)}))
        return code, (json.loads(out) if out.strip() else None), err

    def sql(self, query, *params):
        with closing(sqlite3.connect(self.cache)) as db:
            return db.execute(query, params).fetchall()

    def age(self, seconds):
        with closing(sqlite3.connect(self.cache)) as db, db:
            db.execute("UPDATE sync_state SET value=? WHERE key='last_pull_at'", (json.dumps(time.time() - seconds),))

    def writes(self):
        return [c for c in self.fake.calls() if c["method"] != "GET" and c["path"] != "graphql"]


@pytest.fixture
def env(fake, tmp_path, monkeypatch):
    return Env(fake, tmp_path, monkeypatch)


def test_edits_and_status_changes_of_a_batch_go_out_in_one_write_per_task(env, fake):
    a, b = (env.ok("add", t)["id"] for t in ("a", "b"))
    fake.clear_log()
    code, data, err = env.apply({"op": "edit", "id": a, "meta": {"k": 1}}, {"op": "edit", "id": a, "title": "a2"}, {"op": "start", "id": a},
                                {"op": "edit", "id": b, "notes": "n"}, {"op": "edit", "id": b, "meta": {"j": 2}})
    assert code == 0, err
    patches = [c for c in env.writes() if c["method"] == "PATCH"]
    assert sorted(c["path"].rsplit("/", 1)[1] for c in patches) == [str(a), str(b)]  # one PATCH for each task, however many operations touched it
    assert env.ok("show", str(a))["meta"] == {"k": 1} and env.ok("show", str(a))["title"] == "a2"
    assert fake.issue(a)["title"] == "a2" and "tg:in-progress" in fake.issue(a)["labels"]


def test_a_result_is_posted_as_a_comment_before_the_write_and_a_failed_guard_leaves_it(env, fake):
    a = env.ok("add", "a")["id"]
    fake.clear_log()
    code, data, err = env.apply({"op": "result_add", "id": a, "status": "PASS", "kind": "decision", "body": "yes"},
                                {"op": "edit", "id": a, "meta": {"k": 1}, "expect": {"meta": {"k": 5}}})
    assert code == 3 and data["index"] == 1 and len(data["posted"]) == 1
    assert [c["method"] for c in env.writes()] == ["POST"] and env.writes()[0]["path"].endswith(f"/issues/{a}/comments")
    assert env.ok("show", str(a))["meta"] == {}
    assert [r["id"] for r in env.ok("--fresh", "result", "ls", str(a))] == data["posted"]  # the comment is on GitHub; the cache learns it with the next refresh


def test_a_batch_with_only_local_and_deferred_keys_makes_no_remote_call(env, fake):
    a = env.ok("add", "a")["id"]
    fake.clear_log()
    code, data, err = env.apply({"op": "edit", "id": a, "meta": {"sessions": ["s1"], "tokens": "1/2"}},
                                {"op": "result_add", "id": a, "status": "SEEN", "kind": "ack"})
    assert code == 0, err
    assert fake.calls() == []
    assert env.sql("SELECT key, op FROM pending_meta WHERE task_id=?", a) == [("tokens", "set")]
    assert env.sql("SELECT key FROM local_meta WHERE task_id=?", a) == [("sessions",)]
    assert data["changed"][str(a)]["meta"] == {"sessions": ["s1"], "tokens": "1/2"}


def test_start_reads_the_edges_of_its_task_first_as_the_single_command_does(env, fake):
    a, b = (fake.add_issue(t)["number"] for t in "ab")
    env.ok("--fresh", "ls")
    fake.fault(clock_offset=60)
    env.ok("--fresh", "ls")
    fake.add_blocker(b, a)  # no updated_at moves, so a plain refresh does not see it
    env.age(31)
    env.ok("ls")  # a read may show it late
    code, data, err = env.apply({"op": "edit", "id": a, "meta": {"x": 1}}, {"op": "start", "id": b})
    assert code == 1 and "blocked by #1" in err and data is None
    assert fake.issue(b)["labels"] == ["taskgraph"] and fake.issue(a)["body"] == fake.issue(a)["body"]
    assert env.ok("show", str(a))["meta"] == {}


def test_a_push_that_stops_halfway_exits_4_and_names_what_reached_github(env, fake):
    a, b = (env.ok("add", t)["id"] for t in ("a", "b"))
    fake.fault(fail_after=3)
    code, data, err = env.apply({"op": "edit", "id": a, "meta": {"x": 1}}, {"op": "add", "title": "C", "depends": [a, b]})
    assert code == 4 and "HTTP 502" in err
    assert data["ok"] is False and data["reached"] == [0] and data["not_reached"] == [1] and data["created"] == {"1": 3}
    assert data["applied"] == ["created #3", "updated #1"] and all("dependency" in step for step in data["not_applied"])
    assert fake.issue(3)["title"] == "C" and "x" in fake.issue(a)["body"]  # what GitHub holds is what the answer says
    assert [t["title"] for t in env.ok("ls")] == ["a", "b"] and env.ok("show", str(a))["meta"] == {}  # the cache keeps nothing of the failed write


def test_snapshot_reads_the_project_in_one_read_and_refreshes_with_fresh(env, fake):
    a = env.ok("add", "a")["id"]
    n = fake.add_issue("from a person")["number"]
    assert [t["id"] for t in env.ok("snapshot")["tasks"]] == [a]
    snap = env.ok("--fresh", "snapshot", "--full", str(n))
    assert [t["id"] for t in snap["tasks"]] == [a, n] and list(snap["full"]) == [str(n)]
    assert snap["token"] == env.ok("version")["token"] and snap["token"].startswith("g:")


def test_a_push_that_stops_halfway_does_not_count_local_and_deferred_rows_as_reached(env, fake):
    a, b = (env.ok("add", t)["id"] for t in ("a", "b"))
    fake.fault(fail_after=3)
    code, data, err = env.apply({"op": "edit", "id": b, "meta": {"sessions": ["s1"]}}, {"op": "edit", "id": a, "meta": {"x": 1}},
                                {"op": "edit", "id": b, "meta": {"tokens": "1/2"}}, {"op": "result_add", "id": b, "status": "SEEN", "kind": "ack"},
                                {"op": "add", "title": "C", "depends": [a, b]})
    assert code == 4
    assert data["reached"] == [1] and data["not_reached"] == [0, 2, 3, 4] and data["posted"] == []
    assert env.ok("show", str(b))["meta"] == {} and env.ok("--fresh", "result", "ls", str(b)) == []  # the cache kept nothing of them


def test_a_push_that_stops_halfway_does_not_count_a_local_result_as_posted(env, fake):
    a, b = (env.ok("add", t)["id"] for t in ("a", "b"))
    fake.fault(fail_after=3)
    code, data, err = env.apply({"op": "result_add", "id": b, "status": "SEEN", "kind": "ack"}, {"op": "edit", "id": a, "meta": {"x": 1}},
                                {"op": "add", "title": "C", "depends": [a, b]})
    assert code == 4 and data["posted"] == [] and 0 not in data["reached"]


def test_a_failed_guard_does_not_list_a_rolled_back_local_result_as_posted(env, fake):
    a = env.ok("add", "a")["id"]
    code, data, err = env.apply({"op": "result_add", "id": a, "status": "SEEN", "kind": "ack"},
                                {"op": "edit", "id": a, "meta": {"k": 1}, "expect": {"meta": {"k": 5}}})
    assert code == 3 and "posted" not in data
    assert env.ok("--fresh", "result", "ls", str(a)) == []


def test_a_refusal_after_a_posted_result_still_answers_with_the_posted_row(env, fake):
    a = env.ok("add", "a")["id"]
    code, data, err = env.apply({"op": "result_add", "id": a, "status": "PASS", "kind": "decision", "body": "yes"}, {"op": "edit", "id": 9999, "meta": {"k": 1}})
    row = env.ok("--fresh", "result", "ls", str(a))[0]["id"]
    assert code == 1 and err == "error: no such task: 9999\n"
    assert data == {"ok": False, "error": "no such task: 9999", "index": 1, "posted": [row]}


def test_a_refusal_before_anything_reached_github_has_no_answer(env, fake):
    a = env.ok("add", "a")["id"]
    code, data, err = env.apply({"op": "edit", "id": a, "meta": {"k": 1}}, {"op": "edit", "id": 9999, "meta": {"k": 1}})
    assert code == 1 and data is None and "no such task: 9999" in err


def claims_on(fake, number):
    return [c for c in fake.comments(number) if "taskgraph:claim" in c["body"]]


@pytest.mark.parametrize("failure", ("guard", "refusal"))
def test_a_claim_won_in_a_batch_that_fails_is_given_back(env, fake, monkeypatch, failure):
    a, b = (env.ok("add", t)["id"] for t in ("a", "b"))
    bad = {"op": "edit", "id": b, "meta": {"k": 1}, "expect": {"meta": {"k": 5}}} if failure == "guard" else {"op": "edit", "id": 9999, "meta": {"k": 1}}
    code, data, err = env.apply({"op": "start", "id": a}, bad)
    assert code == (3 if failure == "guard" else 1)
    assert claims_on(fake, a) == [] and "claims" not in (data or {})
    monkeypatch.setenv("TASKGRAPH_CLAIMANT", "someone-else")
    assert env.run("start", str(a))[0] == 0


def test_a_settle_comment_posted_before_a_failure_is_listed(env, fake, monkeypatch):
    monkeypatch.setenv("TASKGRAPH_SETTLE", "manual")
    parent = env.ok("add", "parent")["id"]
    kid = env.ok("add", "kid", "--parent", str(parent))["id"]
    env.ok("done", str(kid))
    code, data, err = env.apply({"op": "settle"}, {"op": "edit", "id": 9999, "meta": {"k": 1}})
    assert code == 1 and data["index"] == 1 and len(data["posted"]) == 1
    assert [r["id"] for r in env.ok("--fresh", "result", "ls", str(parent))] == data["posted"]


@pytest.mark.parametrize("fail_after", (1, 2, 3, 4, 5, 6))
def test_a_claim_stays_only_when_the_start_reached_github(env, fake, fail_after):
    a, b = (env.ok("add", t)["id"] for t in ("a", "b"))
    fake.fault(fail_after=fail_after)
    code, data, err = env.apply({"op": "edit", "id": a, "meta": {"x": 1}}, {"op": "start", "id": b}, {"op": "add", "title": "C", "depends": [a, b]})
    if code == 0:
        pytest.skip("the push finished before the fault")
    assert code == 4
    held = [c["id"] for c in claims_on(fake, b)]
    assert (1 in data["reached"]) == bool(held)
    assert data["claims"] == [{"task": b, "comment": c} for c in held]


def test_a_batch_of_results_with_a_guard_reads_the_task_from_github_first(env, fake, tmp_path):
    a = env.ok("add", "a", "--meta", "k=1")["id"]
    (tmp_path / "other").mkdir()
    other = Env(fake, tmp_path / "other", env.monkeypatch)
    other.ok("--fresh", "ls")
    other.ok("edit", str(a), "--meta", "k=2")
    env.use()
    code, data, err = env.apply({"op": "result_add", "id": a, "status": "PASS", "kind": "decision", "expect": {"meta": {"k": 1}}})
    assert code == 3 and data["actual"] == {"meta": {"k": 2}}


def test_a_batch_of_quiet_edits_does_not_settle(env, fake, monkeypatch):
    monkeypatch.setenv("TASKGRAPH_SETTLE", "manual")
    parent = env.ok("add", "parent")["id"]
    kid = env.ok("add", "kid", "--parent", str(parent))["id"]
    env.ok("done", str(kid))
    monkeypatch.delenv("TASKGRAPH_SETTLE")
    code, data, err = env.apply({"op": "edit", "id": kid, "meta": {"sessions": ["s1"]}})
    assert code == 0 and "settled" not in err
    assert env.ok("show", str(parent))["status"] == "open"


@pytest.mark.parametrize("fail_after", (1, 2, 3, 4, 5, 6))
def test_a_mixed_edit_is_reached_as_a_whole_or_not_at_all(env, fake, fail_after):
    a, b = (env.ok("add", t)["id"] for t in ("a", "b"))
    fake.fault(fail_after=fail_after)
    edit = {"op": "edit", "id": a, "meta": {"x": 1, "sessions": ["s1"], "tokens": "1/2"}}
    code, data, err = env.apply(edit, {"op": "add", "title": "C", "depends": [a, b]})
    if code == 0:
        pytest.skip("the push finished before the fault")
    assert code == 4
    shown = env.ok("show", str(a))["meta"]
    if 0 in data["reached"]:
        assert shown["sessions"] == ["s1"] and shown["tokens"] == "1/2"  # no redo is needed
        assert env.sql("SELECT key FROM local_meta WHERE task_id=?", a) == [("sessions",)]
        assert env.sql("SELECT key FROM pending_meta WHERE task_id=?", a) == [("tokens",)]
    else:
        assert "sessions" not in shown and "tokens" not in shown
        fake.fault(fail_after=None)
        code, data, err = env.apply(dict(edit, expect={"meta": {"sessions": None, "tokens": None}}))
        assert code == 0, err


def test_a_mixed_edit_that_reached_github_keeps_its_local_keys_after_exit_4(env, fake):
    a, b = (env.ok("add", t)["id"] for t in ("a", "b"))
    fake.fault(fail_after=3)
    code, data, err = env.apply({"op": "edit", "id": a, "meta": {"x": 1, "sessions": ["s1"]}}, {"op": "add", "title": "C", "depends": [a, b]})
    assert code == 4 and data["reached"] == [0] and data["not_reached"] == [1]
    assert env.ok("show", str(a))["meta"] == {"sessions": ["s1"]}  # x is on GitHub; the cache learns it with its next refresh


def test_a_result_only_batch_with_a_local_result_rolls_back_when_a_guard_fails(env, fake):
    a = env.ok("add", "a")["id"]
    code, data, err = env.apply({"op": "result_add", "id": a, "status": "SEEN", "kind": "ack"},
                                {"op": "result_add", "id": a, "status": "PASS", "expect": {"status": ["done"]}})
    assert code == 3 and "posted" not in data
    assert env.ok("result", "ls", str(a)) == []


def test_a_result_only_batch_with_a_local_result_rolls_back_when_an_operation_is_refused(env, fake):
    a = env.ok("add", "a")["id"]
    code, data, err = env.apply({"op": "result_add", "id": a, "status": "SEEN", "kind": "ack"}, {"op": "result_add", "id": 9999, "status": "PASS"})
    assert code == 1 and "no such task: 9999" in err and data is None
    assert env.ok("result", "ls", str(a)) == []


def test_a_result_only_batch_keeps_a_posted_comment_when_a_local_result_rolls_back(env, fake):
    a = env.ok("add", "a")["id"]
    code, data, err = env.apply({"op": "result_add", "id": a, "status": "PASS", "kind": "decision"}, {"op": "result_add", "id": a, "status": "SEEN", "kind": "ack"},
                                {"op": "result_add", "id": 9999, "status": "PASS"})
    assert code == 1 and len(data["posted"]) == 1 and data["index"] == 2
    assert [r["kind"] for r in env.ok("--fresh", "result", "ls", str(a))] == ["decision"]


def test_an_add_that_reached_github_keeps_its_local_keys_after_exit_4(env, fake):
    a, b = (env.ok("add", t)["id"] for t in ("a", "b"))
    fake.fault(fail_after=3)
    code, data, err = env.apply({"op": "add", "title": "C", "meta": {"sessions": ["s1"], "tokens": "1/2", "x": 1}}, {"op": "edit", "id": a, "meta": {"x": 1}},
                                {"op": "dep_add", "task": a, "depends_on": b})
    assert code == 4 and data["reached"] == [0, 1] and data["not_reached"] == [2] and data["created"] == {"0": 3}
    fake.fault(fail_after=None)
    assert env.ok("--fresh", "show", "3")["meta"] == {"sessions": ["s1"], "tokens": "1/2", "x": 1}


def test_a_dependency_step_does_not_mark_an_earlier_edit_of_its_task_as_not_reached(env, fake):
    a, b = (env.ok("add", t)["id"] for t in ("a", "b"))
    fake.fault(fail_after=3)
    code, data, err = env.apply({"op": "add", "title": "C"}, {"op": "edit", "id": a, "meta": {"x": 1}}, {"op": "dep_add", "task": a, "depends_on": b})
    assert code == 4 and "updated #1" in data["applied"] and data["not_applied"] == [f"dependency #1 -> #2"]
    assert data["reached"] == [0, 1] and data["not_reached"] == [2]


def test_a_keyed_local_result_that_was_already_there_is_reached_after_a_push_that_stops_halfway(env, fake):
    a, b = (env.ok("add", t)["id"] for t in ("a", "b"))
    env.ok("result", "add", str(b), "--status", "SEEN", "--kind", "ack", "--key", "ack:1")
    fake.fault(fail_after=3)
    code, data, err = env.apply({"op": "result_add", "id": b, "status": "SEEN", "kind": "ack", "key": "ack:1"}, {"op": "edit", "id": a, "meta": {"x": 1}},
                                {"op": "add", "title": "C", "depends": [a, b]})
    assert code == 4 and 0 in data["reached"] and 0 not in data["not_reached"]
    assert len(env.ok("--fresh", "result", "ls", str(b))) == 1  # the row stays: it was not made by the failed batch


def test_a_keyed_result_that_was_already_on_github_is_reached_when_the_batch_fails_before_the_push(env, fake):
    b = env.ok("add", "b")["id"]
    env.ok("result", "add", str(b), "--status", "PASS", "--key", "k1", "--body", "x")
    fake.fault(fail_after=2)
    code, data, err = env.apply(*({"op": "result_add", "id": b, "status": "PASS", "key": k, "body": "x"} for k in ("k1", "k2", "k3")))
    assert code == 4 and data["reached"] == [0, 1] and data["not_reached"] == [2]
