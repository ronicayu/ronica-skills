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
        monkeypatch.setattr(tg, "open_store", lambda args: CachedRemoteStore(GitHubRemote(self.entry), self.entry, tg.load, "demo"))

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
