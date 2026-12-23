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
            self.err = err.getvalue()
            assert code == 0, self.err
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


def test_a_complete_row_is_returned_whatever_the_new_body_says(env, fake):
    n = fake.add_issue("t")["number"]
    first = env.run("result", "add", str(n), "--status", "PASS", "--key", "k1", "--body", "one")
    again = env.run("result", "add", str(n), "--status", "PASS", "--key", "k1", "--body", "two")
    assert again["existing"] is True and again["id"] == first["id"] and again["body"] == "one"
    assert len(result_comments(fake, n)) == 1


def test_a_keyed_marker_never_looks_like_a_random_id(remote, fake):
    n = fake.add_issue("t")["number"]
    remote.post_result(n, ResultInput(status="PASS", kind="task", attempt=1, author="a", body="keyed", summary="", key="0123456789ab"))
    [comment] = result_comments(fake, n)
    assert '"key":"k:0123456789ab"' in comment["body"].replace(" ", "") and '"key":"0123456789ab"' not in comment["body"].replace(" ", "")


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
    out = env.run("result", "add", str(n), "--status", "PASS", "--key", "other", "--body", "x")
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


def cache_keys(env, n):
    return env.sql("SELECT id, kind, key FROM results WHERE task_id=? ORDER BY id", n)


def test_a_refresh_keeps_a_local_row_whose_key_a_github_row_carries(env, fake):
    n = fake.add_issue("t")["number"]
    env.run("ls")
    fake.add_comment(n, cm.render_result(ResultInput("PASS", "task", None, None, "r", key="K"), "2026-12-01T00:00:00Z", key="K")[0])
    local = env.run("result", "add", str(n), "--status", "SEEN", "--kind", "ack", "--key", "K")
    env.run("sync", "--full")
    assert "result key 'K'" in env.err and "comment" in env.err
    rows = cache_keys(env, n)
    assert [r[1] for r in rows] == ["task", "ack"] and local["id"] in [r[0] for r in rows]
    assert dict((r[1], r[2]) for r in rows) == {"task": None, "ack": "K"}
    assert env.sql("SELECT COUNT(*) FROM local_results") == [(1,)]


def test_a_row_added_without_a_key_reads_back_with_key_null_on_github(env, fake):
    n = fake.add_issue("t")["number"]
    first = env.run("result", "add", str(n), "--status", "PASS", "--body", "x")
    assert first["key"] is None
    env.run("sync", "--full")
    assert [r["key"] for r in env.run("result", "ls", str(n))] == [None]
    assert env.sql("SELECT key FROM results WHERE task_id=?", n) == [(None,)]


def test_a_key_lookup_never_matches_an_unkeyed_row(env, fake):
    n = fake.add_issue("t")["number"]
    env.run("result", "add", str(n), "--status", "PASS", "--body", "x")
    random_id = json.loads(result_comments(fake, n)[0]["body"].split("\n")[0].split(" v1 ", 1)[1][:-4])["key"]
    out = env.run("result", "add", str(n), "--status", "FAIL", "--key", random_id, "--body", "y")
    assert out["existing"] is False and len(result_comments(fake, n)) == 2


def test_a_1_28_marker_reads_as_an_unkeyed_row(remote, fake):
    n = fake.add_issue("t")["number"]
    fake.add_comment(n, '<!-- taskgraph:result v1 {"at":"2026-11-08T09:00:00Z","attempt":null,"by":null,"key":"9f2c1d0e7a4b","kind":"task","part":1,"parts":1,"status":"PASS"} -->\nold')
    [row] = cm.join_parts(remote.read_comments(n))
    assert row["key"] is None and row["body"] == "old"


def test_a_completed_half_post_shows_the_full_body_without_a_sync(env, fake, tmp_path):
    n = fake.add_issue("t")["number"]
    parts = cm.render_result(ResultInput("PASS", "task", 1, "w", BIG, key="half"), "2026-12-01T00:00:00Z", key="half")
    fake.add_comment(n, parts[0])
    fake.add_comment(n, parts[1])
    env.run("sync", "--full")
    assert "[incomplete" in env.sql("SELECT body FROM results WHERE task_id=?", n)[0][0]
    path = tmp_path / "body.txt"
    path.write_text(BIG)
    out = env.run("result", "add", str(n), "--status", "PASS", "--attempt", "1", "--by", "w", "--key", "half", "--body-file", str(path))
    assert out["body"] == BIG and out["existing"] is False
    [row] = env.run("result", "ls", str(n))
    assert row["body"] == BIG and row["key"] == "half"
    assert len(cache_keys(env, n)) == 1


def test_a_writer_that_loses_a_race_returns_the_winner_row(env, fake, monkeypatch):
    n = fake.add_issue("t")["number"]
    orig = GitHubRemote.read_comments
    calls = {"n": 0}

    def stale(self, number):
        calls["n"] += 1
        if calls["n"] == 1:  # the other writer posts between this writer's read and its post
            fake.add_comment(number, cm.render_result(ResultInput("PASS", "task", None, None, "", key="R"), "2026-12-01T00:00:00Z", key="R")[0])
            return []
        return orig(self, number)

    monkeypatch.setattr(GitHubRemote, "read_comments", stale)
    out = env.run("result", "add", str(n), "--status", "PASS", "--key", "R")
    winner = min(c["id"] for c in result_comments(fake, n))
    assert len(result_comments(fake, n)) == 2
    assert out["id"] == winner and out["existing"] is True
    assert [(r[0], r[2]) for r in cache_keys(env, n)] == [(winner, "R")]


def test_completing_a_half_post_with_another_body_is_refused(remote, fake):
    n = fake.add_issue("t")["number"]
    fake.add_comment(n, cm.render_result(ResultInput("PASS", "task", 1, "w", BIG, key="k"), "2026-12-01T00:00:00Z", key="k")[0])
    other = BIG.replace("line", "LINE", 5)
    with pytest.raises(StoreError, match="different body"):
        remote.post_result(n, ResultInput("PASS", "task", 1, "w", other, key="k"))
    assert len(result_comments(fake, n)) == 1
