"""Keyed results: one row per (task, key) on both stores, rerun and race behaviour on GitHub, and the migration of the key column."""
import io
import json
import sqlite3
from contextlib import closing, redirect_stderr, redirect_stdout

import pytest

import tgcli as tg
from tgstore.base import ResultInput, StoreError
from tgstore.cached import CachedRemoteStore
from tgstore.config import Entry
from tgstore.github import comments as cm
from tgstore.github.remote import GitHubRemote
from tgstore.sqlite import connect

BIG = "line\n" * 120_000  # three comments


@pytest.fixture
def env(fake, tmp_path, monkeypatch):
    entry = Entry("demo", "github", "o/demo", cache=str(tmp_path / "cache.db"), local_results=("ack",))
    monkeypatch.setattr(tg, "open_store", lambda args: CachedRemoteStore(GitHubRemote(entry), entry, tg.load, "demo"))

    class Env:
        def run(self, *args):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = tg.main(["--project", "demo", "--json", *args])
            assert code == 0, err.getvalue()
            return json.loads(out.getvalue())

        def sql(self, query, *params):
            with closing(sqlite3.connect(tmp_path / "cache.db")) as db:
                return db.execute(query, params).fetchall()

    return Env()


@pytest.fixture
def remote(fake):
    return GitHubRemote(Entry("demo", "github", "o/demo"))


def result_comments(fake, n):
    return [c for c in fake.comments(n) if c["body"].startswith("<!-- taskgraph:result")]


def test_the_same_key_twice_on_github_posts_one_comment(env, fake):
    n = fake.add_issue("t")["number"]
    first = env.run("result", "add", str(n), "--status", "PASS", "--key", "k1", "--body", "one")
    again = env.run("result", "add", str(n), "--status", "PASS", "--key", "k1", "--body", "one")
    assert first["existing"] is False and again["existing"] is True and again["id"] == first["id"]
    assert len(result_comments(fake, n)) == 1
    assert [(r["id"], r["key"]) for r in env.run("result", "ls", str(n))] == [(first["id"], "k1")]
    assert env.sql("SELECT key FROM results WHERE task_id=?", n) == [("k1",)]


def test_a_rerun_after_a_lost_reply_posts_nothing(env, fake, remote):
    n = fake.add_issue("t")["number"]
    row = ResultInput("PASS", "task", 1, "w", "body", key="lost")
    fake.add_comment(n, cm.render_result(row, "2026-12-01T00:00:00Z", key="lost")[0])  # the post reached GitHub; the client never saw the answer
    fake.clear_log()
    out = env.run("result", "add", str(n), "--status", "PASS", "--attempt", "1", "--by", "w", "--key", "lost", "--body", "body")
    assert out["existing"] is True and out["body"] == "body"
    assert len(result_comments(fake, n)) == 1
    assert [c for c in fake.calls() if c["method"] != "GET" and c["path"] != "graphql"] == []
    assert env.sql("SELECT COUNT(*) FROM results WHERE task_id=?", n) == [(1,)]


def test_the_key_check_reads_github_not_the_cache(env, fake):
    n = fake.add_issue("t")["number"]
    env.run("ls")  # the cache is filled and fresh
    fake.add_comment(n, cm.render_result(ResultInput("PASS", "task", None, None, "x", key="other"), "2026-12-01T00:00:00Z", key="other")[0])
    out = env.run("result", "add", str(n), "--status", "PASS", "--key", "other")
    assert out["existing"] is True and len(result_comments(fake, n)) == 1


def test_a_two_part_post_that_stopped_halfway_is_completed_by_the_rerun(remote, fake):
    n = fake.add_issue("t")["number"]
    row = ResultInput("PASS", "task", 1, "w", BIG, key="half")
    parts = cm.render_result(row, "2026-12-01T00:00:00Z", key="half")
    assert len(parts) == 3
    fake.add_comment(n, parts[0])
    fake.add_comment(n, parts[1])  # the third never arrived
    out = remote.post_result(n, row)
    assert out["existing"] is False and out["body"] == BIG
    assert len(result_comments(fake, n)) == 3
    [joined] = cm.join_parts(remote.read_comments(n))
    assert joined["body"] == BIG and joined["key"] == "half" and joined["id"] == out["id"]
    assert remote.post_result(n, row)["existing"] is True
    assert len(result_comments(fake, n)) == 3


def test_a_partial_row_of_another_size_is_refused(remote, fake):
    n = fake.add_issue("t")["number"]
    fake.add_comment(n, cm.render_result(ResultInput("PASS", "task", 1, "w", BIG, key="k"), "2026-12-01T00:00:00Z", key="k")[0])
    with pytest.raises(StoreError, match="already on"):
        remote.post_result(n, ResultInput("PASS", "task", 1, "w", "short", key="k"))


def test_two_comments_with_one_key_read_as_one_row(remote, fake):
    n = fake.add_issue("t")["number"]
    row = ResultInput("PASS", "task", 1, "w", BIG, key="race")
    first, second = (cm.render_result(row, "2026-12-01T00:00:00Z", key="race") for _ in range(2))
    for text in (first[0], second[0], first[1], second[1], second[2], first[2]):  # two writers interleaved
        fake.add_comment(n, text)
    [joined] = cm.join_parts(remote.read_comments(n))
    assert joined["body"] == BIG and joined["key"] == "race"
    assert joined["id"] == min(c["id"] for c in result_comments(fake, n))


def test_a_key_in_a_local_kind_is_checked_in_the_cache(env, fake):
    n = fake.add_issue("t")["number"]
    first = env.run("result", "add", str(n), "--status", "SEEN", "--kind", "ack", "--key", "ack:1")
    again = env.run("result", "add", str(n), "--status", "SEEN", "--kind", "ack", "--key", "ack:1")
    assert again["existing"] is True and again["id"] == first["id"]
    assert fake.comments(n) == []
    assert env.sql("SELECT COUNT(*) FROM results WHERE task_id=?", n) == [(1,)]


def test_the_cache_refresh_keeps_the_key(env, fake):
    n = fake.add_issue("t")["number"]
    env.run("result", "add", str(n), "--status", "PASS", "--key", "kept")
    env.run("sync", "--full")
    assert env.sql("SELECT key FROM results WHERE task_id=?", n) == [("kept",)]


OLD_RESULTS = """
CREATE TABLE tasks (id INTEGER PRIMARY KEY, project TEXT NOT NULL, title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','done','dropped')),
  notes TEXT NOT NULL DEFAULT '', meta TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta)),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, done_at TEXT, parent_id INTEGER REFERENCES tasks(id));
CREATE TABLE results (id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, at TEXT NOT NULL,
  status TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'task', attempt INTEGER, author TEXT, body TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '');
INSERT INTO tasks VALUES (1, 'demo', 'old', 'open', '', '{}', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', NULL, NULL);
INSERT INTO results (task_id, at, status, body) VALUES (1, '2026-01-02T00:00:00Z', 'PASS', 'old row'), (1, '2026-01-02T00:00:00Z', 'PASS', 'old row');
"""


def test_a_1_28_database_gets_the_key_column_and_old_rows_have_no_key(tmp_path):
    path = tmp_path / "old.db"
    with closing(sqlite3.connect(path)) as old, old:
        old.executescript(OLD_RESULTS)
    with closing(connect(path)) as conn:
        columns = {r["name"]: r for r in conn.execute("PRAGMA table_info(results)")}
        assert "key" in columns and columns["key"]["notnull"] == 0
        assert [r["key"] for r in conn.execute("SELECT key FROM results")] == [None, None]
        index = conn.execute("SELECT sql FROM sqlite_master WHERE name='idx_results_key'").fetchone()[0]
        assert "UNIQUE" in index and "WHERE key IS NOT NULL" in index
        assert conn.execute("SELECT COUNT(*) FROM results").fetchone()[0] == 2  # duplicates without a key stay
    with closing(connect(path)):  # opening it again changes nothing
        pass
