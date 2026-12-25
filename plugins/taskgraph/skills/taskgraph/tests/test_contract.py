"""The JSON contract of taskgraph 1.26.0 (version, projects, graph-data, decisions, exit 3, --stale-ok, graph --live --out -).
Every test runs on the backend that --backend names; the ones that need a GitHub cache or a fake GitHub say so."""
import argparse
import io
import json
import webbrowser
import os
import re
import sqlite3
import subprocess
import sys
import time
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

import tgcli as tg
from conftest import CONFIG
from fake_gh import Fake

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "tg.py"
PLUGIN_JSON = Path(__file__).resolve().parents[3] / ".claude-plugin" / "plugin.json"
TOKEN = re.compile(r"[sg]:[0-9a-f]{10}")
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setenv("TASKGRAPH_TODAY", "2026-10-13")


@pytest.fixture
def github(request):
    return request.config.getoption("--backend") == "github-fake"


@pytest.fixture
def need_github(github):
    if not github:
        pytest.skip("needs a GitHub cache")


@pytest.fixture
def db(tmp_path):
    return tmp_path / "t.db"  # the SQLite database, or the cache of project demo


@pytest.fixture
def raw(db):
    def run(*args, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), "--db", str(db), "--project", "demo", *args], capture_output=True, text=True, env=env)

    return run


@pytest.fixture
def tg_(raw):
    def run(*args):
        p = raw("--json", *args)
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)

    return run


@pytest.fixture
def token(tg_):
    return lambda: tg_("version")["token"]


@pytest.fixture
def age(db):
    def run(seconds=31):  # make the GitHub cache older than its cache_ttl
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("UPDATE sync_state SET value=? WHERE key='last_pull_at'", (json.dumps(time.time() - seconds),))

    return run


def in_process(db, *args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = tg.main(["--db", str(db), "--project", "demo", *args])
    return code, out.getvalue(), err.getvalue()


# -- version ------------------------------------------------------------------------------------------------------------

def test_version_shape(tg_, github):
    v = tg_("version")
    assert list(v) == ["name", "version", "contract", "project", "token", "store"]
    assert v["name"] == "taskgraph" and v["project"] == "demo"
    assert v["version"] == json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))["version"]
    assert v["contract"] == 1 and isinstance(v["contract"], int)
    assert TOKEN.fullmatch(v["token"]) and v["token"][0] == ("g" if github else "s")
    assert list(v["store"]) == ["backend", "stale", "error", "refreshed_at"]
    assert v["store"]["backend"] == ("github" if github else "sqlite")
    assert v["store"]["stale"] is False and v["store"]["error"] is None
    if github:
        assert TIME.fullmatch(v["store"]["refreshed_at"])
    else:
        assert v["store"]["refreshed_at"] is None


def test_version_does_not_call_load(tg_, db, monkeypatch):
    tg_("add", "A")
    tg_("add", "B", "--depends", "1")

    def boom(conn):
        raise AssertionError("version called load()")

    monkeypatch.setattr(tg, "load", boom)  # a GitHub cache within cache_ttl does not refresh, and a refresh is the one thing that loads
    code, out, err = in_process(db, "--json", "version")
    assert code == 0, err
    assert TOKEN.fullmatch(json.loads(out)["token"])


# -- the token ----------------------------------------------------------------------------------------------------------

def test_token_is_the_same_in_every_command_and_without_a_change(tg_, token):
    tg_("add", "A")
    first = token()
    assert token() == first
    assert tg_("graph-data")["token"] == first
    assert tg_("decisions")["token"] == first
    assert tg_("--stale-ok", "version")["token"] == first


def test_token_moves_with_every_write(tg_, raw, token, db):
    tg_("add", "A")
    tg_("add", "B")
    tg_("add", "P")
    seen = [token()]

    def step(*args, env=None):
        p = raw("--json", *args, env=env)
        assert p.returncode == 0, (args, p.stderr)
        now = token()
        assert now != seen[-1], f"token did not move after {args}"
        seen.append(now)

    step("add", "C")
    step("dep", "add", "2", "1")
    step("dep", "rm", "2", "1")
    step("start", "1")
    step("done", "1")
    step("reopen", "1")
    step("edit", "2", "--title", "B2")
    step("edit", "2", "--meta", "owner=ronica")
    step("date", "2", "--due", "2026-11-01")
    step("gate", "2", "review", "--label", "sign-off")
    step("result", "add", "2", "--status", "ok", "--kind", "task")
    step("result", "add", "2", "--status", "DECIDED", "--kind", "decision", "--body", "Choice: A\n")
    step("baseline", "set", "--label", "v1")
    step("baseline", "rm", "v1")
    step("rm", "4")


def test_token_moves_with_settle(tg_, raw, token):
    manual = {**os.environ, "TASKGRAPH_SETTLE": "manual"}
    tg_("add", "P")
    raw("--json", "add", "c", "--parent", "1", env=manual)
    raw("--json", "done", "2", env=manual)
    before = token()
    p = raw("--json", "settle", env=manual)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout), "settle had nothing to do"
    assert token() != before


def test_token_moves_with_the_date(tg_, raw, db):
    tg_("add", "A")
    tomorrow = {**os.environ, "TASKGRAPH_TODAY": "2026-10-14"}
    assert tg_("version")["token"] != json.loads(raw("--json", "version", env=tomorrow).stdout)["token"]


def test_token_moves_when_a_remote_edit_arrives(tg_, token, fake_state, age, need_github):
    tg_("add", "A")
    before = token()
    fake_state.edit_issue(1, title="A renamed on GitHub")
    age()
    assert token() != before


def test_token_holds_when_a_refresh_finds_nothing(tg_, token, age, need_github):
    tg_("add", "A")
    age()
    tg_("version")  # the first refresh may bring GitHub's own created_at for the task the write made locally
    before = tg_("version")
    time.sleep(1.1)
    age()
    after = tg_("version")
    assert after["token"] == before["token"]
    assert after["store"]["refreshed_at"] > before["store"]["refreshed_at"]


def test_token_moves_when_fresh_edges_find_a_new_dependency(tg_, token, fake_state, need_github):
    tg_("add", "A")
    tg_("add", "B")
    before = token()
    fake_state.add_blocker(2, 1)  # no updated_at moves on GitHub
    assert token() == before
    tg_("--fresh", "show", "2")
    assert token() != before
    assert tg_("graph-data")["nodes"][1]["depends_on"] == [1]


def test_token_moves_when_a_full_pull_finds_a_new_dependency(tg_, token, fake_state, need_github):
    tg_("add", "A")
    tg_("add", "B")
    before = token()
    fake_state.add_blocker(2, 1)
    tg_("sync", "--full")
    assert token() != before
    assert tg_("graph-data")["nodes"][1]["depends_on"] == [1]


def test_token_covers_changes_the_journal_does_not_record(tg_, token, db, github):
    # a pull that rebuilds rows (a full pull, an edited comment) writes no event for every change; the token reads the rows themselves
    tg_("add", "A")
    tg_("add", "B")
    tg_("add", "D", "--type", "decision")
    tg_("result", "add", "3", "--kind", "decision", "--status", "DECIDED", "--body", "Choice: A\n")
    statements = [
        "INSERT INTO deps (task_id, depends_on) VALUES (2, 1)",
        "UPDATE deps SET depends_on = 2, task_id = 1",
        "UPDATE results SET body = 'Choice: B\n' WHERE kind = 'decision'",
        "UPDATE tasks SET meta = '{\"type\": \"decision\", \"x\": 1}' WHERE id = 3",
        "UPDATE tasks SET notes = 'edited on GitHub' WHERE id = 1",
        "UPDATE tasks SET parent_id = 1 WHERE id = 2",
    ]
    if github:
        statements.append("INSERT INTO remote_conflicts (task_id, source, message) VALUES (1, 'body', 'two Blocked by lines')")
    seen = [token()]
    for sql in statements:
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute(sql)
        seen.append(token())
        assert seen[-1] != seen[-2], sql


# -- graph-data ---------------------------------------------------------------------------------------------------------

def test_graph_data_is_the_page_payload_plus_the_contract(tg_, db):
    tg_("add", "A")
    tg_("add", "B", "--depends", "1")
    data = tg_("graph-data")
    store = tg.open_store(argparse.Namespace(db=str(db), project="demo", all_projects=False))
    conn = store.connect(mode="read")
    expected = tg.graph_payload(conn, argparse.Namespace(project="demo", all_projects=False))
    contract = {k: data.pop(k) for k in ("contract", "token", "store")}
    assert contract["contract"] == 1 and contract["token"] == tg_("version")["token"] and contract["store"] == tg_("version")["store"]
    assert data.pop("live") is True and expected.pop("live") is False
    assert data.pop("generated_at") and expected.pop("generated_at")
    assert data == json.loads(json.dumps(expected))
    assert [n["id"] for n in data["nodes"]] == [1, 2] and data["edges"] == [{"source": 1, "target": 2}]


def test_graph_data_all_projects(tg_, raw, github):
    tg_("add", "A")
    data = tg_("graph-data", "--all-projects")
    assert data["projects"] == ["demo"] and data["live"] is True


# -- --finished ---------------------------------------------------------------------------------------------------------

def finished_plan(tg_):
    tg_("add", "Old", "--notes", "Long story", "--meta", "owner=ann", "lane=dev", "repo=x/y", "scope=src/")
    tg_("add", "Never", "--notes", "Not wanted", "--meta", "verify=make")
    tg_("add", "Open", "--notes", "Still here", "--meta", "repo=x/y", "--depends", "1")
    tg_("done", "1")
    tg_("drop", "2", "--why", "no need")


def nodes_of(data):
    return {n["id"]: n for n in data["nodes"]}


def test_finished_full_is_the_default(tg_):
    finished_plan(tg_)
    plain, full = tg_("graph-data"), tg_("graph-data", "--finished", "full")
    plain.pop("generated_at"), full.pop("generated_at")
    assert json.dumps(plain) == json.dumps(full)
    assert not any("slim" in n for n in full["nodes"])


def test_finished_slim_drops_notes_and_unread_meta_of_done_and_dropped_only(tg_):
    finished_plan(tg_)
    full, slim = nodes_of(tg_("graph-data")), nodes_of(tg_("graph-data", "--finished", "slim"))
    assert slim[1] == dict(full[1], slim=True, notes="", meta={"owner": "ann", "lane": "dev"})
    assert slim[2] == dict(full[2], slim=True, notes="", meta={})
    assert slim[3] == full[3]


def test_finished_details_restore_what_slim_left_out(tg_):
    finished_plan(tg_)
    full, slim = tg_("graph-data"), tg_("graph-data", "--finished", "slim")
    details = tg_("graph-data", "--finished", "details")
    assert list(details) == ["details", "contract", "token", "store"]
    assert details["token"] == slim["token"] and details["contract"] == 1
    assert set(details["details"]) == {str(n["id"]) for n in slim["nodes"] if n.get("slim")} == {"1", "2"}
    for node in slim["nodes"]:
        if node.pop("slim", False):
            node.update(details["details"][str(node["id"])])
    assert slim["nodes"] == full["nodes"]


@pytest.mark.sqlite_only("two projects in one database")
def test_finished_details_have_the_scope_of_the_graph(tg_, db):
    finished_plan(tg_)
    other = [sys.executable, str(SCRIPT), "--db", str(db), "--project", "other"]
    subprocess.run([*other, "add", "Elsewhere", "--notes", "n"], check=True, capture_output=True)
    subprocess.run([*other, "done", "4"], check=True, capture_output=True)
    assert set(tg_("graph-data", "--finished", "details")["details"]) == {"1", "2"}
    assert set(tg_("graph-data", "--finished", "details", "--all-projects")["details"]) == {"1", "2", "4"}


def test_graph_page_with_finished_slim_embeds_slim_nodes(raw, tg_):
    finished_plan(tg_)
    page = raw("graph", "--live", "--finished", "slim", "--out", "-").stdout
    assert "Long story" not in page and "Still here" in page
    assert "Long story" in raw("graph", "--live", "--out", "-").stdout
    assert raw("graph", "--finished", "details", "--out", "-").returncode == 2
    saved = raw("graph", "--finished", "slim", "--no-open", "--out", "-")
    assert saved.returncode == 1 and "--finished slim needs --live" in saved.stderr and saved.stdout == ""


def test_slim_keeps_every_meta_key_the_page_names():
    # A plain scan: it cannot see a key read through an alias (`const m = n.meta; m.x`) or by a variable (`n.meta[key]`).
    template = (SCRIPT.parent / "graph_template.html").read_text(encoding="utf-8")
    named = set(re.findall(r"\.meta\.([a-z_]+)", template)) | set(re.findall(r"inheritedMeta\(\w+, '([a-z_]+)'\)", template))
    assert named and named <= set(tg.SLIM_NODE_META), named - set(tg.SLIM_NODE_META)


# -- decisions ----------------------------------------------------------------------------------------------------------

def decision(tg_, title, **meta):
    pairs = [f"{k}={v}" for k, v in {"decider": "operator", **meta}.items()]
    return tg_("add", title, "--type", "decision", "--meta", *pairs)["id"]


def row(tg_, task, summary, status="DECIDED", body="Choice: B\n"):
    return tg_("result", "add", str(task), "--kind", "decision", "--status", status, "--by", "operator", "--summary", summary, "--body", body)


def test_decisions_shape_rows_and_blocks(tg_):
    d = decision(tg_, "Which way", default="B")
    a = tg_("add", "A waits", "--depends", str(d))["id"]
    b = tg_("add", "B waits on A", "--depends", str(a))["id"]
    p = tg_("add", "Parent", "--depends", str(d))["id"]
    c = tg_("add", "Child", "--parent", str(p))["id"]
    done = tg_("add", "Finished", "--depends", str(d))["id"]
    tg_("done", str(done))
    other = tg_("add", "Not a decision")["id"]
    first = row(tg_, d, "A: first")
    second = row(tg_, d, "B: second", status="OVERRIDE")
    out = tg_("decisions")
    assert list(out) == ["contract", "project", "token", "store", "decisions"]
    assert out["contract"] == 1 and out["project"] == "demo" and out["token"] == tg_("version")["token"]
    (item,) = out["decisions"]
    assert list(item) == ["id", "title", "status", "created_at", "done_at", "notes", "meta", "blocks", "rows", "decided_seen_at"]
    assert item["id"] == d and item["title"] == "Which way" and item["status"] == "open" and item["done_at"] is None
    assert item["meta"]["decider"] == "operator" and item["meta"]["default"] == "B"
    assert [x["id"] for x in item["blocks"]] == [a, p, c, b] and item["blocks"][0] == {"id": a, "title": "A waits", "status": "open"}
    assert other not in [x["id"] for x in item["blocks"]] and done not in [x["id"] for x in item["blocks"]]
    assert [r["id"] for r in item["rows"]] == [first["id"], second["id"]]
    assert item["rows"][0] == {"id": first["id"], "at": first["at"], "status": "DECIDED", "author": "operator", "summary": "A: first", "body": "Choice: B\n"}
    assert item["decided_seen_at"] is None


def test_decisions_carry_the_notes_and_the_token_moves_when_they_change(tg_, token):
    d = tg_("add", "Which way", "--type", "decision", "--notes", "Why we ask.\n\n- one\n- two")["id"]
    empty = tg_("add", "No notes", "--type", "decision")["id"]
    before = token()
    by_id = {x["id"]: x for x in tg_("decisions")["decisions"]}
    assert by_id[d]["notes"] == "Why we ask.\n\n- one\n- two" and by_id[empty]["notes"] == ""
    tg_("edit", str(d), "--notes", "Changed text")
    assert token() != before
    assert {x["id"]: x for x in tg_("decisions")["decisions"]}[d]["notes"] == "Changed text"


def test_decisions_decided_seen_at_comes_from_the_journal(tg_, db):
    d = decision(tg_, "Seen")
    tg_("edit", str(d), "--meta", "decided_seen=7")
    (item,) = tg_("decisions")["decisions"]
    assert TIME.fullmatch(item["decided_seen_at"])


def test_decisions_since(tg_, db):
    old, mixed, still_open = decision(tg_, "old"), decision(tg_, "old with a new row"), decision(tg_, "open")
    for d in (old, mixed):
        row(tg_, d, "B: x")
        tg_("done", str(d))
    row(tg_, mixed, "B: later", status="OVERRIDE")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE tasks SET done_at='2026-01-02T00:00:00Z' WHERE id IN (?, ?)", (old, mixed))
        conn.execute("UPDATE results SET at='2026-01-02T00:00:00Z' WHERE task_id=?", (old,))
        conn.execute("UPDATE results SET at='2026-01-02T00:00:00Z' WHERE task_id=? AND status='DECIDED'", (mixed,))
    ids = lambda *a: [d["id"] for d in tg_("decisions", *a)["decisions"]]
    assert ids() == [old, mixed, still_open]
    assert ids("--since", "2026-06-01") == [mixed, still_open]
    assert ids("--since", "2026-01-01") == [old, mixed, still_open]


# -- projects and exit 3 ------------------------------------------------------------------------------------------------

def test_projects_rows_carry_the_backend(tg_, github):
    tg_("add", "A")
    (row_,) = tg_("projects")
    assert row_["project"] == "demo" and row_["total"] == 1 and row_["backend"] == ("github" if github else "sqlite")


@pytest.mark.sqlite_only("one project of the local database next to another")
def test_projects_lists_every_project_of_the_database(raw):
    for project in ("a", "b"):
        assert raw("--project", project, "add", "x").returncode == 0
    rows = json.loads(raw("--json", "projects").stdout)
    assert [(r["project"], r["backend"]) for r in rows] == [("a", "sqlite"), ("b", "sqlite")]


def test_a_project_outside_the_config_exits_3(raw, db, tmp_path):
    config = tmp_path / "other.toml"
    config.write_text(CONFIG.format(cache=tmp_path / "other-cache.db"), encoding="utf-8")
    env = {**os.environ, "TASKGRAPH_CONFIG": str(config)}
    for args in (("version",), ("projects",), ("graph-data",), ("decisions",), ("add", "x"), ("ls",)):
        p = subprocess.run([sys.executable, str(SCRIPT), "--db", str(db), "--project", "elsewhere", "--json", *args], capture_output=True, text=True, env=env)
        assert p.returncode == 3, (args, p.stdout, p.stderr)
        assert p.stderr.startswith("error: project elsewhere is not in ") and p.stdout == ""
    assert not db.exists(), "a store was opened for a project outside the config"


def test_a_project_in_the_config_is_not_refused(tg_, need_github):
    assert tg_("projects") == []  # TASKGRAPH_CONFIG lists demo; its cache has no task yet
    assert tg_("version")["store"]["backend"] == "github"


# -- --stale-ok ---------------------------------------------------------------------------------------------------------

def test_stale_ok_serves_the_cache_when_the_refresh_fails(tg_, raw, fake_state, age, need_github):
    tg_("add", "A")
    age()
    fake_state.fault(rate_limited=True)
    p = raw("--json", "version")
    assert p.returncode == 1 and p.stderr.startswith("error:")
    p = raw("--json", "--stale-ok", "version")
    assert p.returncode == 0, p.stderr
    store = json.loads(p.stdout)["store"]
    assert store["stale"] is True and store["backend"] == "github" and "rate limit" in store["error"] and "\n" not in store["error"]
    for command in ("graph-data", "decisions", "projects"):
        p = raw("--json", "--stale-ok", command)
        assert p.returncode == 0, (command, p.stderr)
    assert [n["title"] for n in json.loads(raw("--json", "--stale-ok", "graph-data").stdout)["nodes"]] == ["A"]
    fake_state.fault(rate_limited=False)
    after = tg_("--stale-ok", "version")
    assert after["store"]["stale"] is False and after["store"]["error"] is None


def test_stale_ok_with_an_empty_cache_still_fails(raw, fake_state, need_github):
    fake_state.fault(rate_limited=True)
    p = raw("--json", "--stale-ok", "version")
    assert p.returncode == 1 and p.stderr.startswith("error:")


def test_stale_ok_does_nothing_on_sqlite(tg_, github):
    if github:
        pytest.skip("SQLite only")
    tg_("add", "A")
    assert tg_("--stale-ok", "version")["store"]["stale"] is False


def test_stale_ok_does_not_hide_a_failed_write(raw, fake_state, age, need_github):
    assert raw("--json", "add", "A").returncode == 0
    age()
    fake_state.fault(rate_limited=True)
    assert raw("--json", "--stale-ok", "add", "B").returncode == 1


# -- graph --live --out - -----------------------------------------------------------------------------------------------

def page_data(page):
    return json.loads(re.search(r"^let DATA = (.*);$", page, re.M).group(1).replace("<\\/", "</"))


def test_graph_live_out_dash_writes_the_page_to_stdout(tg_, db, monkeypatch, capsys):
    tg_("add", "A")
    token = tg_("version")["token"]

    def no_browser(url):
        raise AssertionError("a browser was opened")

    monkeypatch.setattr(webbrowser, "open", no_browser)
    code = tg.main(["--db", str(db), "--project", "demo", "graph", "--live", "--out", "-"])
    out = capsys.readouterr()
    assert code == 0 and out.err == ""
    assert out.out.lstrip().startswith("<!DOCTYPE html>") or out.out.lstrip().startswith("<!doctype html>")
    data = page_data(out.out)
    assert data["live"] is True and data["token"] == token and data["version"] == token
    assert [n["title"] for n in data["nodes"]] == ["A"]


def test_graph_without_live_stays_a_snapshot(tg_, db, monkeypatch, capsys):
    tg_("add", "A")
    monkeypatch.setattr(webbrowser, "open", lambda url: None)
    assert tg.main(["--db", str(db), "--project", "demo", "graph", "--out", "-"]) == 0
    data = page_data(capsys.readouterr().out)
    assert data["live"] is False and "token" not in data
