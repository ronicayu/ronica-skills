"""How a refresh of the GitHub cache keeps its calls to a minimum: the one-item probe, the incremental pull, the waiter."""
import fcntl
import io
import json
import sqlite3
import threading
import time
from contextlib import closing, redirect_stderr, redirect_stdout

import pytest

import tgcli as tg
from tgstore.cached import CachedRemoteStore
from tgstore.base import RemoteError
from tgstore.config import Entry
from tgstore.github.gh import Gh
from tgstore.github.remote import GitHubRemote
from tgstore.remote import SyncState

PROBE = "issues?labels=taskgraph&state=all&sort=updated&direction=desc&per_page=1"
COMMENTS = "issues/comments?sort=updated&direction=desc&per_page=1"


class Env:
    def __init__(self, fake, tmp_path, monkeypatch, **entry):
        self.fake = fake
        self.cache = tmp_path / "cache.db"
        self.entry = Entry("demo", "github", "o/demo", cache=str(self.cache), **entry)
        monkeypatch.setattr(tg, "open_store", lambda args: CachedRemoteStore(GitHubRemote(self.entry), self.entry, tg.load, "demo"))

    def run(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = tg.main(["--project", "demo", "--json", *args])
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args):
        code, out, err = self.run(*args)
        assert code == 0, err
        return json.loads(out) if out.strip() else None

    def age(self, seconds=31):
        with closing(sqlite3.connect(self.cache)) as db, db:
            db.execute("UPDATE sync_state SET value=? WHERE key='last_pull_at'", (json.dumps(time.time() - seconds),))

    def refresh(self):
        self.age()
        self.fake.clear_log()
        return self.ok("ls")

    def paths(self):
        return [c["path"].split("/", 3)[-1] for c in self.fake.calls()]

    def titles(self):
        return {t["id"]: t["title"] for t in self.ok("ls")}


@pytest.fixture
def env(fake, tmp_path, monkeypatch):
    return Env(fake, tmp_path, monkeypatch)


def walked(env):
    return [p for p in env.paths() if p.startswith("issues?labels") and "sort=created" in p]


def pulled_since(env):
    return [p for p in env.paths() if "since=" in p and "issues/comments" not in p]


def test_the_first_pull_walks_every_page(env, fake):
    for i in range(3):
        fake.add_issue(f"t{i}")
    env.ok("ls")
    paths = env.paths()
    assert any("sort=created" in p and "page=1" in p for p in paths) and not pulled_since(env)
    assert env.titles() == {1: "t0", 2: "t1", 3: "t2"}


def test_nothing_changed_costs_the_probe_and_the_comments_probe_and_no_page(env, fake):
    with fake.locked() as s:
        for i in range(250):
            fake.new_issue(s, f"t{i}", labels=["taskgraph"])
    fake.fault(clock_offset=60)  # the newest issue has settled
    env.ok("ls")
    env.refresh()
    assert env.paths() == [PROBE, COMMENTS]
    assert [(c["status"], c["counted"]) for c in fake.calls()] == [(304, False)] * 2


def test_an_edited_issue_is_pulled_alone_and_updates_the_cache(env, fake):
    a, b = fake.add_issue("a")["number"], fake.add_issue("b")["number"]
    env.ok("ls")
    fake.edit_issue(a, title="renamed", body="new notes")
    env.refresh()
    assert not walked(env) and len(pulled_since(env)) == 1
    assert env.titles() == {a: "renamed", b: "b"}
    assert env.ok("show", str(a))["notes"] == "new notes"


def test_an_edit_in_the_second_of_the_newest_update_is_not_missed(env, fake):
    a, b = fake.add_issue("a")["number"], fake.add_issue("b")["number"]
    env.ok("ls")  # b is the newest and has not settled: the probe stays unconditional
    fake.edit_issue(a, title="same second")
    env.refresh()
    assert env.titles() == {a: "same second", b: "b"}


def test_a_new_issue_is_picked_up_and_a_closed_one_changes_status(env, fake):
    a = fake.add_issue("a")["number"]
    env.ok("ls")
    n = fake.add_issue("made by a person")["number"]
    fake.edit_issue(a, state="closed")
    env.refresh()
    assert not walked(env) and len(pulled_since(env)) == 1
    assert {t["id"]: t["status"] for t in env.ok("ls", "--status", "open", "done")} == {a: "done", n: "open"}
    fake.edit_issue(a, state="open")
    env.refresh()
    assert env.titles() == {a: "a", n: "made by a person"}


def test_a_label_change_on_a_labelled_issue_and_a_new_comment_are_seen(env, fake):
    a = fake.add_issue("a")["number"]
    env.ok("ls")
    fake.edit_issue(a, labels=["taskgraph", "tg:in-progress"])
    env.refresh()
    assert env.ok("show", str(a))["status"] == "in_progress"
    fake.add_comment(a, "just talk")
    env.refresh()
    assert not walked(env) and any(p.startswith(f"issues/{a}/comments") for p in env.paths())


def test_an_issue_that_lost_the_label_goes_at_the_next_full_walk(env, fake):
    a, b = fake.add_issue("a")["number"], fake.add_issue("b")["number"]
    fake.edit_issue(b, created_at="2026-01-01T00:00:00Z")  # old enough for a full walk to drop it
    env.ok("ls")
    fake.edit_issue(b, labels=[])
    env.refresh()
    assert set(env.titles()) == {a, b}  # the incremental pull cannot see an issue that left the listing
    env.ok("sync", "--full")
    assert set(env.titles()) == {a}


def test_a_full_pull_walks_the_pages_again(env, fake):
    fake.add_issue("a")
    env.ok("ls")
    fake.clear_log()
    env.ok("sync", "--full")
    assert PROBE in env.paths() and len(walked(env)) == 1


def test_debug_says_how_the_refresh_went(env, fake, monkeypatch):
    monkeypatch.setenv("TASKGRAPH_DEBUG", "1")
    a = fake.add_issue("a")["number"]
    fake.fault(clock_offset=60)
    assert "walked every page" in env.run("ls")[2]
    env.age()
    assert "stopped at the probe" in env.run("ls")[2]
    fake.edit_issue(a, title="b")
    env.age()
    assert "pulled the issues updated since the last pull; 1 changed" in env.run("ls")[2]


def test_a_waiter_uses_the_refresh_that_finished_while_it_waited(env, fake):
    fake.add_issue("a")
    env.ok("ls")

    def other_refresh_ends(held):
        time.sleep(0.3)
        with closing(sqlite3.connect(env.cache)) as db, db:  # the other tg finished a pull: the pull time moves
            db.execute("UPDATE sync_state SET value=? WHERE key IN ('last_pull_at', 'pull_started_at')", (json.dumps(time.time()),))
        fcntl.flock(held, fcntl.LOCK_UN)

    with open(f"{env.cache}.lock", "a+") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        fake.clear_log()
        thread = threading.Thread(target=other_refresh_ends, args=(held,))
        thread.start()
        env.ok("--fresh", "ls")  # asks for a refresh, waits for the lock, finds the fresh cache
        thread.join()
    assert fake.calls() == []


def test_a_waiter_whose_other_refresh_failed_refreshes_itself(env, fake):
    fake.add_issue("a")
    env.ok("ls")

    def other_refresh_fails(held):
        time.sleep(0.3)  # it ends without a pull: nothing moves in the cache
        fcntl.flock(held, fcntl.LOCK_UN)

    with open(f"{env.cache}.lock", "a+") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        fake.clear_log()
        thread = threading.Thread(target=other_refresh_fails, args=(held,))
        thread.start()
        env.ok("--fresh", "ls")
        thread.join()
    assert PROBE in env.paths()


def state_rows(env):
    with closing(sqlite3.connect(env.cache)) as db:
        return dict(db.execute("SELECT key, value FROM sync_state WHERE key IN ('latest_etag', 'pulled_to', 'pull_started_at', 'last_pull_at')"))


def test_a_refresh_that_fails_in_the_incremental_pull_leaves_the_probe_state_alone(env, fake, monkeypatch):
    a = fake.add_issue("a")["number"]
    fake.fault(clock_offset=60)
    env.ok("ls")
    before = state_rows(env)
    fake.edit_issue(a, title="renamed")
    env.age()
    kept = state_rows(env)

    def broken(self, state, since):
        raise RemoteError("the connection dropped")

    working = GitHubRemote.probe_since
    monkeypatch.setattr(GitHubRemote, "probe_since", broken)
    code, _, err = env.run("ls")
    assert code == 1 and "dropped" in err and state_rows(env) == kept
    monkeypatch.setattr(GitHubRemote, "probe_since", working)
    assert env.titles() == {a: "renamed"} and state_rows(env)["latest_etag"] != before["latest_etag"]


class Hooked(Gh):
    def __init__(self, hook):
        super().__init__()
        self.hook = hook

    def get(self, path, etag=None):
        r = super().get(path, etag)
        if "since=" in path and "page=1" in path:
            self.hook()
        return r


def test_an_update_during_the_incremental_walk_skips_no_issue(fake):
    with fake.locked() as s:
        for i in range(1, 131):
            fake.new_issue(s, f"t{i}", labels=["taskgraph"])
            s["issues"][str(i)]["updated_at"] = f"2026-11-29T10:{i // 60:02d}:{i % 60:02d}Z"
    remote = GitHubRemote(Entry("demo", "github", "o/demo"), Hooked(lambda: fake.edit_issue(100, updated_at="2026-11-29T20:00:00Z")))
    probe = remote.probe_since(SyncState(), 1795000000 - 10**9 + 2 * 10**8)  # long before every update
    numbers = [i["number"] for page in probe.pages.values() for i in page]
    assert sorted(numbers) == list(range(1, 131)) and len(numbers) == len(set(numbers))


def test_a_full_pull_waiter_needs_a_full_pull_that_began_after_it_asked(env, fake):
    fake.add_issue("a")
    env.ok("ls")
    with closing(sqlite3.connect(env.cache)) as db, db:  # a plain refresh began after the ask; no full pull did
        db.execute("INSERT OR REPLACE INTO sync_state (key, value) VALUES ('pull_started_at', ?)", (json.dumps(time.time() + 3600),))
    fake.clear_log()
    env.ok("sync", "--full")
    assert any("sort=created" in p and p.startswith("issues?labels") for p in env.paths())
    fake.clear_log()
    env.ok("--fresh", "ls")
    assert fake.calls() != []  # a plain waiter is another matter: --fresh with no lock held always refreshes


def test_a_fresh_show_reads_the_edges_of_its_task(env, fake):
    a, b = fake.add_issue("a")["number"], fake.add_issue("b")["number"]
    fake.fault(clock_offset=60)
    env.ok("ls")
    fake.add_blocker(b, a)
    assert env.ok("show", str(b))["waits_for"] == []
    assert env.ok("--fresh", "show", str(b))["waits_for"] == [a]
