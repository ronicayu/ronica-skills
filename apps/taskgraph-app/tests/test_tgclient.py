import os
import sys
import threading
import time

import pytest

from conftest import FAKE_TG
from taskgraph_app.tgclient import Store, TgClient, TgError, find_tg


def store(fake, key="default", github=False, shared=False, **env):
    pairs = {"PATH": os.environ["PATH"], "FAKE_TG_STATE": str(fake.folder), **env}
    return Store(key, tuple(sorted(pairs.items())), str(fake.folder), github=github, shared=shared)


LOG: list = []


def client(**kw):
    kw.setdefault("version_ttl", 0)
    LOG.clear()
    return TgClient(lambda: str(FAKE_TG), sys.executable, log=LOG.append, **kw)


def overlap(calls):
    """The largest number of calls that ran at the same moment."""
    events = sorted([(c["start"], 1) for c in calls] + [(c["end"], -1) for c in calls])
    now = top = 0
    for _, step in events:
        now += step
        top = max(top, now)
    return top


def test_the_argv_has_the_json_flags_before_the_command_and_never_fresh(fake):
    c, s = client(), store(fake)
    c.read(s, "demo", "decisions", ["--since=2026-11-01"])
    version, decisions = fake.calls("version")[0], fake.calls("decisions")[0]
    assert version["argv"] == ["--json", "--project=demo", "version", "--stale-ok"]
    assert decisions["argv"] == ["--json", "--project=demo", "decisions", "--stale-ok", "--since=2026-11-01"]
    assert all("--fresh" not in call["argv"] for call in fake.calls())


def test_a_project_name_that_looks_like_an_option_stays_one_argument(fake):
    client().version(store(fake), "--db=/tmp/x")
    assert fake.calls("version")[0]["argv"][1] == "--project=--db=/tmp/x"


def test_the_process_gets_the_environment_of_its_store_and_nothing_else(fake, monkeypatch):
    monkeypatch.setenv("TASKGRAPH_TODAY", "2020-01-01")
    monkeypatch.setenv("SECRET", "x")
    client().version(store(fake, TASKGRAPH_DB="/db"), "demo")
    env = fake.calls("version")[0]["env"]
    assert set(env) - {"LC_CTYPE", "__CF_USER_TEXT_ENCODING"} == {"PATH", "FAKE_TG_STATE", "TASKGRAPH_DB"}
    assert fake.calls("version")[0]["cwd"] == str(fake.folder)


def test_a_reply_is_kept_while_the_token_stays_and_fetched_again_when_it_moves(fake):
    c, s = client(), store(fake)
    first, hint = c.read(s, "p", "decisions")
    assert hint == {"backend": "sqlite", "stale": False, "error": None, "refreshed_at": None}
    c.read(s, "p", "decisions")
    assert len(fake.calls("decisions")) == 1 and len(fake.calls("version")) == 2
    fake.set(version={"token": "s:2"}, commands={"decisions": {"contract": 1, "project": "p", "token": "s:2", "decisions": [{"id": 1}]}})
    second, _ = c.read(s, "p", "decisions")
    assert second["decisions"] == [{"id": 1}] and len(fake.calls("decisions")) == 2


def test_version_is_trusted_for_its_ttl(fake):
    c, s = client(version_ttl=60), store(fake)
    for _ in range(5):
        c.read(s, "p", "decisions")
    assert len(fake.calls("version")) == 1 and len(fake.calls("decisions")) == 1


def test_ten_identical_requests_run_one_process(fake):
    fake.update(sleep={"version": 0.3, "decisions": 0.3})
    c, s = client(version_ttl=60), store(fake)
    results = []
    threads = [threading.Thread(target=lambda: results.append(c.read(s, "p", "decisions"))) for _ in range(10)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(results) == 10 and len(fake.calls("version")) == 1 and len(fake.calls("decisions")) == 1


def test_no_more_than_four_processes_run_at_once_in_all(fake):
    fake.update(sleep={"version": 0.4})
    c = client(version_ttl=60)
    stores = [store(fake, key=f"s{n}") for n in range(8)]
    threads = [threading.Thread(target=c.version, args=(s, "p")) for s in stores]
    [t.start() for t in threads]
    [t.join() for t in threads]
    calls = fake.calls("version")
    assert len(calls) == 8 and overlap(calls) == 4


def test_a_github_project_runs_one_process_at_a_time_and_a_sqlite_one_may_run_two(fake):
    fake.update(sleep={"decisions": 0.4, "graph-data": 0.4})
    for github, wanted in ((True, 1), (False, 2)):
        c, s = client(version_ttl=60), store(fake, key=f"x{github}", github=github)
        c.version(s, "p")
        before = len(fake.calls())
        threads = [threading.Thread(target=c.read, args=(s, "p", command)) for command in ("decisions", "graph-data")]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert overlap(fake.calls()[before:]) == wanted, github


def test_a_timeout_kills_the_process_group_and_keeps_the_last_reply(fake):
    c, s = client(sqlite_timeout=0.6, updating_after=5), store(fake)
    first, _ = c.read(s, "p", "decisions")
    fake.set(version={"token": "s:2"}, sleep={"decisions": 5}, child=["decisions"])
    again, hint = c.read(s, "p", "decisions")
    assert again == first and hint["stale"] is True and hint["error"] == "tg timed out"
    pid = int((fake.folder / "child.pid").read_text())
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except OSError:
            break
        time.sleep(0.1)
    else:
        os.kill(pid, 9)
        pytest.fail("the child of tg outlived the timeout")


def test_a_failed_version_serves_the_last_token_as_stale(fake):
    c, s = client(), store(fake)
    c.version(s, "p")
    fake.update(exit={"version": 1}, stderr="gh: no login\nmore")
    version = c.version(s, "p")
    assert version.token == "s:1" and version.store["stale"] is True and version.store["error"] == "tg failed (see the log of the app)"
    assert any("gh: no login" in line for line in LOG)  # the real line is in the log


def test_a_failed_version_with_nothing_before_it_raises(fake):
    fake.update(exit={"version": 1}, stderr="boom")
    with pytest.raises(TgError) as caught:
        client().version(store(fake), "p")
    assert (caught.value.kind, caught.value.message) == ("failed", "tg failed (see the log of the app)")
    assert any("boom" in line for line in LOG)


@pytest.mark.parametrize("code,kind", [(2, "old"), (3, "project")])
def test_exit_2_means_too_old_and_exit_3_a_project_error(fake, code, kind):
    fake.update(exit={"version": code}, stderr="error: project p is not in /Users/owner/work/.taskgraph.toml")
    with pytest.raises(TgError) as caught:
        client().version(store(fake), "p")
    assert caught.value.kind == kind
    if kind == "old":
        assert "older than 1.30.0" in caught.value.message and "claude plugin update taskgraph@ronica-skills" in caught.value.message
    else:
        assert caught.value.message == "not in its .taskgraph.toml" and "/Users" not in caught.value.message
        assert any("/Users/owner/work/.taskgraph.toml" in line for line in LOG)  # the log has the real line


@pytest.mark.parametrize("version,refused", [("1.29.9", True), ("1.30.0", False), ("2.0.0", False), ("unknown", False)])
def test_a_taskgraph_without_the_finished_option_is_too_old(fake, version, refused):
    fake.set(version={"version": version})
    if not refused:
        return client().version(store(fake), "p")
    with pytest.raises(TgError) as caught:
        client().version(store(fake), "p")
    assert caught.value.kind == "old" and "claude plugin update taskgraph@ronica-skills" in caught.value.message


def test_a_contract_other_than_1_and_bad_json_are_refused(fake):
    fake.set(version={"contract": 2})
    with pytest.raises(TgError) as caught:
        client().version(store(fake), "p")
    assert caught.value.kind == "contract"
    fake.set(version={"contract": 1}, garbage=["decisions"])
    with pytest.raises(TgError) as caught:
        client().read(store(fake, key="other"), "p", "decisions")
    assert caught.value.kind == "failed" and "valid JSON" in caught.value.message


def test_a_newer_reply_that_runs_long_gives_the_older_one_with_updating(fake):
    c, s = client(updating_after=0.2), store(fake)
    old, _ = c.read(s, "p", "decisions")
    fake.set(version={"token": "s:2"}, sleep={"decisions": 1.0},
             commands={"decisions": {"contract": 1, "project": "p", "token": "s:2", "decisions": [{"id": 9}]}})
    began = time.time()
    shown, hint = c.read(s, "p", "decisions")
    assert shown == old and hint["updating"] is True and time.time() - began < 0.8
    time.sleep(1.2)
    new, hint = c.read(s, "p", "decisions")
    assert new["decisions"] == [{"id": 9}] and "updating" not in hint


def test_drop_forgets_the_replies_of_a_project(fake):
    c, s = client(version_ttl=60), store(fake)
    c.read(s, "p", "decisions")
    c.read(s, "p", "decisions")
    assert len(fake.calls("decisions")) == 1
    c.drop(s, "p")
    c.read(s, "p", "decisions")
    assert len(fake.calls("decisions")) == 2 and len(fake.calls("version")) == 2


def test_a_shared_store_keeps_one_graph_for_every_project(fake):
    c, s = client(version_ttl=60), store(fake, shared=True)
    c.read(s, "a", "graph-data", ["--all-projects"], scope="all")
    c.read(s, "b", "graph-data", ["--all-projects"], scope="all")
    assert len(fake.calls("graph-data")) == 1 and fake.calls("graph-data")[0]["argv"][-1] == "--all-projects"


def test_the_graph_page_is_text_cached_by_token(fake):
    c, s = client(version_ttl=60), store(fake, shared=True)
    assert c.page(s, "p")[0].strip() == "<html>graph</html>"
    c.page(s, "p")
    call = fake.calls("graph")[0]
    assert len(fake.calls("graph")) == 1 and call["argv"] == ["--json", "--project=p", "graph", "--stale-ok", "--live", "--finished=slim", "--out", "-", "--all-projects"]


def test_projects_are_cached(fake):
    fake.set(commands={"projects": [{"project": "p", "backend": "sqlite"}]})
    c, s = client(version_ttl=60), store(fake)
    assert c.projects(s, "p") == [{"project": "p", "backend": "sqlite"}]
    c.projects(s, "p")
    assert len(fake.calls("projects")) == 1


def test_a_tg_that_is_not_installed_is_a_missing_error(fake):
    c = TgClient(lambda: None, sys.executable, log=lambda text: None)
    with pytest.raises(TgError) as caught:
        c.version(store(fake), "p")
    assert caught.value.kind == "missing"


def test_tg_is_found_in_the_documented_order(tmp_path, monkeypatch):
    home, claude = tmp_path / "home", tmp_path / "claude"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    monkeypatch.delenv("TASKGRAPH_TG", raising=False)

    def tg_in(folder):
        path = folder / "skills" / "taskgraph" / "scripts" / "tg.py"
        path.parent.mkdir(parents=True)
        path.write_text("")
        return str(path)

    assert find_tg() is None
    clone = home / ".claude" / "plugins" / "marketplaces" / "ronica-skills" / "plugins" / "taskgraph"
    in_clone = tg_in(clone)
    assert find_tg() == in_clone
    user, project = tmp_path / "user-copy", tmp_path / "project-copy"
    (claude / "plugins").mkdir(parents=True)
    (claude / "plugins" / "installed_plugins.json").write_text(
        '{"plugins": {"taskgraph@ronica-skills": [{"scope": "project", "installPath": "%s"}, {"scope": "user", "installPath": "%s"}]}}' % (project, user))
    assert find_tg() == in_clone  # a registry entry without a tg.py counts for nothing
    tg_in(project)
    assert find_tg() == str(project / "skills/taskgraph/scripts/tg.py")
    registry = tg_in(user)
    assert find_tg() == registry  # user scope first
    env_tg = tmp_path / "env-tg.py"
    env_tg.write_text("")
    monkeypatch.setenv("TASKGRAPH_TG", str(env_tg))
    assert find_tg() == str(env_tg)
    configured = tmp_path / "configured-tg.py"
    configured.write_text("")
    assert find_tg(str(configured)) == str(configured)


def test_a_path_in_the_store_error_of_tg_does_not_reach_the_caller(fake):
    err = "gh: cannot open /Users/owner/.taskgraph/cache/github/o/r.db: database is locked (see ~/x/y and https://api.github.com/repos/o/r)"
    fake.set(version={"store": {"backend": "github", "stale": True, "error": err, "refreshed_at": None}},
             commands={"decisions": {"contract": 1, "project": "p", "token": "s:1", "decisions": [],
                                     "store": {"backend": "github", "stale": True, "error": "x /tmp/a/b.toml y", "refreshed_at": None}}})
    c, s = client(), store(fake)
    assert c.version(s, "p").store["error"] == "gh: cannot open <path>: database is locked (see <path> and https://api.github.com/repos/o/r)"
    fake.update(version={"token": "s:1", "name": "taskgraph", "version": "1.30.0", "contract": 1, "project": "p", "store": {"backend": "github", "stale": False, "error": None, "refreshed_at": None}})
    _, hint = client().read(s, "p", "decisions")
    assert hint["stale"] is True and hint["error"] == "x <path> y"


def test_the_exit_1_line_of_tg_is_logged_and_the_page_gets_one_sentence_per_kind(fake):
    fake.update(exit={"version": 1}, stderr="Traceback (most recent call last):\n  File \"/Users/owner/x.py\", line 1")
    with pytest.raises(TgError) as caught:
        client().version(store(fake), "p")
    assert caught.value.message == "tg failed (see the log of the app)"
    assert LOG == ["tg version failed: Traceback (most recent call last):"]


def test_projects_are_not_asked_again_within_their_ttl_and_never_call_version(fake):
    fake.set(commands={"projects": [{"project": "p", "backend": "sqlite"}]})
    c, s = client(projects_ttl=60), store(fake)
    for _ in range(5):
        c.projects(s, "p")
    assert len(fake.calls("projects")) == 1 and fake.calls("version") == []


def test_a_tg_that_the_user_does_not_own_or_others_can_write_is_not_used(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.delenv("TASKGRAPH_TG", raising=False)
    said = []
    tg = tmp_path / "tg.py"
    tg.write_text("")
    assert find_tg(str(tg), warn=said.append) == str(tg) and said == []
    tg.chmod(0o666)
    assert find_tg(str(tg), warn=said.append) is None and "writable by group or others" in said[0]
    tg.chmod(0o644)
    tg.parent.chmod(0o777)
    try:
        assert find_tg(str(tg), warn=said.append) is None and "folder that group or others can write" in said[1]
    finally:
        tg.parent.chmod(0o700)
    link = tmp_path / "link.py"
    link.symlink_to(tg)
    assert find_tg(str(link), warn=said.append) is None and "a symlink" in said[2]
    other = tmp_path / "other.py"
    other.write_text("")
    assert find_tg(str(tg), env={"TASKGRAPH_TG": str(other)}, warn=said.append) == str(tg)  # the next candidate is the one that passes


def test_a_timeout_does_not_hang_on_a_process_that_will_not_die(fake):
    fake.update(sleep={"version": 30})
    began = time.time()
    with pytest.raises(TgError) as caught:
        client(sqlite_timeout=0.5).version(store(fake), "p")
    assert caught.value.kind == "timeout" and time.time() - began < 8
