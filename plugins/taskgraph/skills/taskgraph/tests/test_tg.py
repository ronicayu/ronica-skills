import http.client
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path

import pytest

from fake_gh import Fake

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "tg.py"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setenv("TASKGRAPH_TODAY", "2026-10-13")


@pytest.fixture
def db(tmp_path):
    return tmp_path / "t.db"


@pytest.fixture
def raw(db):
    def run(*args, cwd=None, env=None, input=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--db", str(db), *args],
            capture_output=True,
            text=True,
            cwd=cwd,
            env=env,
            input=input,
        )

    return run


@pytest.fixture
def tg(raw):
    def run(*args):
        p = raw("--project", "demo", "--json", *args)
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)

    return run


@pytest.fixture
def fail(raw):
    def run(*args):
        p = raw("--project", "demo", "--json", *args)
        assert p.returncode == 1
        assert p.stderr.startswith("error:")
        return p

    return run


def ids(tasks):
    return [t["id"] for t in tasks]


def test_add_returns_task_with_defaults(tg):
    t = tg("add", "Ship v1")
    assert t["id"] == 1
    assert t["title"] == "Ship v1"
    assert t["project"] == "demo"
    assert t["status"] == "open"
    assert t["derived_status"] == "ready"
    assert t["notes"] == ""
    assert t["meta"] == {}
    assert t["depends_on"] == [] and t["blocks"] == []
    assert t["done_at"] is None
    assert t["created_at"].endswith("Z")


def test_add_with_notes_and_meta(tg):
    t = tg("add", "A", "--notes", "why", "--meta", "estimate=3", "owner=ronica")
    assert t["notes"] == "why"
    assert t["meta"] == {"estimate": 3, "owner": "ronica"}


def test_depends_and_blocks_create_edges(tg):
    goal = tg("add", "goal")["id"]
    pre = tg("add", "pre", "--blocks", str(goal))["id"]
    leaf = tg("add", "leaf", "--depends", str(pre))
    assert leaf["depends_on"] == [pre]
    shown = tg("show", str(goal))
    assert [d["id"] for d in shown["depends_on"]] == [pre]
    assert [b["id"] for b in tg("show", str(pre))["blocks"]] == [goal, leaf["id"]]


def test_cycle_rejected(tg, fail):
    a = tg("add", "A")["id"]
    b = tg("add", "B", "--depends", str(a))["id"]
    c = tg("add", "C", "--depends", str(b))["id"]
    p = fail("dep", "add", str(a), str(c))
    assert "cycle" in p.stderr
    fail("dep", "add", str(a), str(a))
    assert tg("show", str(a))["depends_on"] == []


def test_add_with_cycle_creating_edges_rolls_back(tg, fail):
    a = tg("add", "A")["id"]
    b = tg("add", "B", "--depends", str(a))["id"]
    fail("add", "C", "--depends", str(b), "--blocks", str(a))
    assert ids(tg("ls", "--all-projects")) == [a, b]


def test_unknown_id_and_bad_meta(tg, fail):
    fail("show", "99")
    fail("done", "99")
    fail("dep", "add", "1", "2")
    t = tg("add", "A")["id"]
    fail("edit", str(t), "--meta", "novalue")


def test_ready_blocked_derivation(tg):
    a = tg("add", "A")["id"]
    b = tg("add", "B", "--depends", str(a))["id"]
    by_id = {t["id"]: t for t in tg("ls")}
    assert by_id[a]["derived_status"] == "ready"
    assert by_id[b]["derived_status"] == "blocked"
    assert by_id[b]["blocked_by"] == 1
    assert ids(tg("ready")) == [a]
    assert ids(tg("ls", "--status", "blocked")) == [b]
    assert ids(tg("ls", "--status", "open")) == [a, b]


def test_done_unblocks_and_reopen_reblocks(tg):
    a = tg("add", "A")["id"]
    b = tg("add", "B", "--depends", str(a))["id"]
    done = tg("done", str(a))
    assert done["status"] == "done" and done["done_at"]
    assert ids(tg("ready")) == [b]
    reopened = tg("reopen", str(a))
    assert reopened["status"] == "open" and reopened["done_at"] is None
    assert ids(tg("ready")) == [a]
    assert tg("show", str(b))["derived_status"] == "blocked"


def test_start_and_in_progress_not_ready(tg):
    a = tg("add", "A")["id"]
    assert tg("start", str(a))["derived_status"] == "in_progress"
    assert tg("ready") == []
    assert ids(tg("ls", "--status", "in_progress")) == [a]


def test_start_if_open_starts_an_open_task_and_leaves_a_done_or_started_one(tg):
    a, b, c = (tg("add", t)["id"] for t in "ABC")
    assert tg("start", "--if-open", str(a))["derived_status"] == "in_progress"
    tg("done", str(b))
    left = tg("start", "--if-open", str(b))
    assert (left["status"], left["if_open"]) == ("done", "skipped")
    assert tg("show", str(b))["status"] == "done"
    again = tg("start", "--if-open", str(a))  # started already: nothing changes
    assert (again["status"], again["if_open"]) == ("in_progress", "skipped")
    assert tg("show", str(c))["status"] == "open"
    tg("start", str(b))  # a plain start still sets in_progress on a done task
    assert tg("show", str(b))["status"] == "in_progress"


def test_done_on_blocked_warns(tg, raw):
    a = tg("add", "A")["id"]
    b = tg("add", "B", "--depends", str(a))["id"]
    p = raw("--project", "demo", "--json", "done", str(b))
    assert p.returncode == 0
    assert "warning" in p.stderr and f"#{a}" in p.stderr
    assert json.loads(p.stdout)["status"] == "done"


def test_edit_meta_merge_and_unset(tg):
    t = tg("add", "A", "--meta", "owner=x")["id"]
    e = tg("edit", str(t), "--meta", "estimate=3", "link=http://a.b", 'tags=["a","b"]', "flag=true")
    assert e["meta"] == {"owner": "x", "estimate": 3, "link": "http://a.b", "tags": ["a", "b"], "flag": True}
    assert isinstance(e["meta"]["estimate"], int)
    e = tg("edit", str(t), "--unset-meta", "owner", "flag", "--title", "B", "--notes", "n")
    assert e["meta"] == {"estimate": 3, "link": "http://a.b", "tags": ["a", "b"]}
    assert e["title"] == "B" and e["notes"] == "n"


def test_why_returns_path_to_goal(tg):
    goal = tg("add", "goal")["id"]
    mid = tg("add", "mid", "--blocks", str(goal))["id"]
    leaf = tg("add", "leaf", "--blocks", str(mid))["id"]
    other = tg("add", "other goal")["id"]
    tg("dep", "add", str(other), str(leaf))
    paths = tg("why", str(leaf))
    assert sorted([[n["id"] for n in p] for p in paths]) == [[leaf, mid, goal], [leaf, other]]
    assert paths[0][0]["title"] == "leaf"
    assert sorted([[n["via"] for n in p] for p in paths], key=len) == [[None, "blocks"], [None, "blocks", "blocks"]]
    assert tg("why", str(goal)) == [[{"id": goal, "title": "goal", "via": None}]]


def test_tree_downward(tg):
    goal = tg("add", "goal")["id"]
    a = tg("add", "a", "--blocks", str(goal))["id"]
    tg("add", "b", "--blocks", str(goal))
    tree = tg("tree")
    assert [n["id"] for n in tree] == [goal]
    assert [c["id"] for c in tree[0]["children"]] == [a, a + 1]
    assert tg("tree", str(a))[0]["children"] == []


def test_ls_default_excludes_done(tg):
    a = tg("add", "A")["id"]
    b = tg("add", "B")["id"]
    tg("done", str(a))
    assert ids(tg("ls")) == [b]
    assert ids(tg("ls", "--status", "done")) == [a]


def test_rm_cascades_deps(tg, db):
    a = tg("add", "A")["id"]
    b = tg("add", "B", "--depends", str(a))["id"]
    assert tg("rm", str(a)) == {"deleted": a}
    assert tg("show", str(b))["depends_on"] == []
    assert tg("show", str(b))["derived_status"] == "ready"
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM deps").fetchone()[0] == 0


def test_dep_rm(tg, fail):
    a = tg("add", "A")["id"]
    b = tg("add", "B", "--depends", str(a))["id"]
    tg("dep", "rm", str(b), str(a))
    assert tg("show", str(b))["depends_on"] == []
    fail("dep", "rm", str(b), str(a))


def test_graph_writes_html(tg, tmp_path):
    a = tg("add", "Unique </script> title")["id"]
    tg("add", "B", "--blocks", str(a))
    out = tmp_path / "g.html"
    r = tg("graph", "--no-open", "--out", str(out))
    assert r["path"] == str(out) and r["nodes"] == 2 and r["edges"] == 1
    html = out.read_text()
    assert "Unique <\\/script> title" in html
    assert "__DATA__" not in html
    assert "cytoscape" in html
    assert '"live": false' in html


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_projects_counts(raw, tg):
    a = tg("add", "A")["id"]
    tg("add", "B", "--depends", str(a))
    tg("add", "C")
    tg("done", "3")
    p = raw("--project", "other", "--json", "add", "X")
    assert p.returncode == 0
    rows = {r["project"]: r for r in tg("projects")}
    assert rows["demo"]["total"] == 3
    assert rows["demo"]["done"] == 1
    assert rows["demo"]["ready"] == 1
    assert rows["demo"]["blocked"] == 1
    assert rows["other"]["total"] == 1 and rows["other"]["ready"] == 1


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_all_projects_scope(raw, tg):
    tg("add", "A")
    raw("--project", "other", "--json", "add", "X")
    assert len(tg("ls")) == 1
    assert len(tg("ls", "--all-projects")) == 2
    assert len(tg("ready", "--all-projects")) == 2


@pytest.mark.sqlite_only("names a project that the GitHub config does not list: exit 3 since 1.26.0")
def test_default_project_is_cwd_basename(raw, tmp_path):
    work = tmp_path / "myproj"
    work.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "TASKGRAPH_PROJECT"}
    env["GIT_CEILING_DIRECTORIES"] = str(tmp_path)
    p = raw("--json", "add", "A", cwd=work, env=env)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["project"] == "myproj"


@pytest.mark.sqlite_only("names a project that the GitHub config does not list: exit 3 since 1.26.0")
def test_env_project_and_flag_precedence(raw, tmp_path):
    env = {**os.environ, "TASKGRAPH_PROJECT": "fromenv"}
    assert json.loads(raw("--json", "add", "A", env=env).stdout)["project"] == "fromenv"
    assert json.loads(raw("--project", "flag", "--json", "add", "B", env=env).stdout)["project"] == "flag"


def test_human_output(raw):
    assert raw("--project", "demo", "add", "A").stdout.strip() == "1"
    out = raw("--project", "demo", "ls").stdout
    assert "ready" in out and "A" in out


def test_global_flags_after_subcommand(raw):
    p = raw("add", "A", "--project", "demo", "--json")
    assert json.loads(p.stdout)["project"] == "demo"


def free_port():
    with closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fetch(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
        return r.read().decode()


@pytest.fixture
def serve(db):
    procs = []

    def start(port, *extra, other_db=None, project="demo"):
        p = subprocess.Popen(
            [sys.executable, str(SCRIPT), "--db", str(other_db or db), "--project", project, "serve", "--no-open", "--port", str(port), *extra],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        procs.append(p)
        return p

    yield start
    for p in procs:
        p.terminate()
        p.communicate(timeout=5)


def test_serve_live_updates(serve, tg):
    a = tg("add", "Write the spec")["id"]
    b = tg("add", "Review the spec", "--depends", str(a))["id"]
    port = free_port()
    p = serve(port)
    assert p.stdout.readline().strip() == f"http://127.0.0.1:{port}/?project=demo"
    page = fetch(port, "/")
    assert "Write the spec" in page and '"live": true' in page and "__DATA__" not in page
    v1 = json.loads(fetch(port, "/version"))
    assert v1["app"] == "taskgraph"
    nodes = {n["id"]: n for n in json.loads(fetch(port, "/data.json"))["nodes"]}
    assert nodes[a]["derived_status"] == "ready" and nodes[b]["derived_status"] == "blocked"
    tg("done", str(a))
    v2 = json.loads(fetch(port, "/version"))
    assert v2["version"] != v1["version"]
    data = json.loads(fetch(port, "/data.json"))
    nodes = {n["id"]: n for n in data["nodes"]}
    assert nodes[a]["derived_status"] == "done" and nodes[b]["derived_status"] == "ready"
    assert data["live"] is True and data["version"] == v2["version"]
    for path in ("/nope", "/graph", "/api/live", "/api/decisions", "/assets/x.js"):
        with pytest.raises(urllib.error.HTTPError) as e:
            fetch(port, path)
        assert e.value.code == 404


def test_serve_answers_only_reads_that_name_this_host(serve):
    port = free_port()
    p = serve(port)
    p.stdout.readline()

    def status(method="GET", path="/version", host=f"127.0.0.1:{port}"):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(method, path, headers={"Host": host})
        with closing(conn), conn.getresponse() as r:
            return r.status, dict(r.getheaders())

    assert status()[0] == status(host=f"localhost:{port}")[0] == 200
    for path in ("/", "/version", "/data.json"):
        assert status(path=path, host="evil.example")[0] == 421
    assert status("POST", "/api/decisions/1/answer")[0] == 501
    headers = status(path="/")[1]
    assert "default-src 'none'" in headers["Content-Security-Policy"] and headers["Cache-Control"] == "no-store"


def test_serve_already_running(serve, raw):
    port = free_port()
    p = serve(port)
    p.stdout.readline()
    second = raw("--project", "demo", "serve", "--no-open", "--port", str(port))
    assert second.returncode == 0
    assert f"already running at http://127.0.0.1:{port}/?project=demo" in second.stdout
    as_json = json.loads(raw("--project", "demo", "--json", "serve", "--no-open", "--port", str(port)).stdout)
    assert as_json == {"url": f"http://127.0.0.1:{port}/?project=demo", "already_running": True}


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_serve_other_project_reuses_server(serve, raw):
    port = free_port()
    p = serve(port)
    p.stdout.readline()
    other = raw("--project", "elsewhere", "serve", "--no-open", "--port", str(port))
    assert other.returncode == 0
    assert f"already running at http://127.0.0.1:{port}/?project=elsewhere" in other.stdout


@pytest.mark.sqlite_only("compares the store identity with the --db path; a GitHub store is identified by its cache file")
def test_serve_port_taken_by_other_db(serve, raw, tmp_path):
    port = free_port()
    p = serve(port, other_db=tmp_path / "other.db")
    p.stdout.readline()
    other = raw("--project", "demo", "serve", "--no-open", "--port", str(port))
    assert other.returncode == 1
    assert "pass --port" in other.stderr


def test_serve_ignores_query_string(serve, db):
    port = free_port()
    p = serve(port)
    p.stdout.readline()
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/version?t=1", timeout=5) as r:
        info = json.load(r)
    assert info["app"] == "taskgraph" and info["db"] == str(db) and "scope" not in info


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_serve_serves_all_projects_and_url_picks_view(serve, raw, tg):
    demo = tg("add", "Demo task")["id"]
    other = json.loads(raw("--project", "other", "--json", "add", "Other task").stdout)["id"]
    port = free_port()
    p = serve(port)
    assert p.stdout.readline().strip() == f"http://127.0.0.1:{port}/?project=demo"
    data = json.loads(fetch(port, "/data.json"))
    assert {n["id"] for n in data["nodes"]} == {demo, other}
    assert data["projects"] == ["demo", "other"]
    port = free_port()
    p = serve(port, "--all-projects")
    assert p.stdout.readline().strip() == f"http://127.0.0.1:{port}/"
    port = free_port()
    p = serve(port, project="my proj/x")
    assert p.stdout.readline().strip() == f"http://127.0.0.1:{port}/?project=my%20proj%2Fx"


def test_serve_port_taken_by_other_service(raw):
    with closing(socket.socket()) as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen()
        port = blocker.getsockname()[1]
        p = raw("--project", "demo", "serve", "--no-open", "--port", str(port))
    assert p.returncode == 1
    assert f"port {port} in use" in p.stderr


def add(tg, title, *args):
    return tg("add", title, *args)["id"]


def test_type_add_edit_and_validation(tg, fail):
    assert tg("add", "plain")["type"] == "task"
    m = tg("add", "M", "--type", "milestone", "--meta", "date=2026-12-01")
    assert m["type"] == "milestone" and m["meta"] == {"type": "milestone", "date": "2026-12-01"}
    e = tg("edit", str(m["id"]), "--type", "decision")
    assert e["type"] == "decision" and e["meta"]["type"] == "decision"
    e = tg("edit", str(m["id"]), "--type", "task")
    assert e["type"] == "task" and "type" not in e["meta"]
    e = tg("edit", str(m["id"]), "--meta", "type=external")
    assert e["type"] == "external"
    e = tg("edit", str(m["id"]), "--meta", "type=task")
    assert "type" not in e["meta"]
    fail("add", "X", "--type", "epic")
    fail("add", "X", "--meta", "type=epic")
    fail("edit", str(m["id"]), "--type", "epic")
    fail("edit", str(m["id"]), "--meta", "type=1")
    assert ids(tg("ls", "--all-projects")) == [1, m["id"]]


def test_ls_filters_by_type(tg):
    a = add(tg, "A")
    d = add(tg, "D", "--type", "decision")
    e = add(tg, "E", "--type", "external")
    assert ids(tg("ls", "--type", "decision")) == [d]
    assert ids(tg("ls", "--type", "decision", "external")) == [d, e]
    assert ids(tg("ls", "--type", "task")) == [a]


def test_date_meta_validation(tg, fail):
    for key in ("date", "decide_by", "needed_by", "chase"):
        fail("add", "X", "--meta", f"{key}=tomorrow")
        fail("add", "X", "--meta", f"{key}=2026-13-01")
        fail("add", "X", "--meta", f"{key}=20261013")
        assert tg("add", "X", "--meta", f"{key}=2026-10-13")["meta"][key] == "2026-10-13"
    t = add(tg, "Y")
    fail("edit", str(t), "--meta", "date=nope")
    assert "date" not in tg("show", str(t))["meta"]


def test_parent_add_edit_no_parent(tg, raw, fail):
    p = add(tg, "P")
    c = tg("add", "C", "--parent", str(p))
    assert c["parent"] == p and c["children"] == []
    assert tg("show", str(p))["children"] == [c["id"]]
    other = add(tg, "Q")
    assert tg("edit", str(c["id"]), "--parent", str(other))["parent"] == other
    assert tg("show", str(p))["children"] == []
    assert tg("edit", str(c["id"]), "--no-parent")["parent"] is None
    fail("edit", str(c["id"]), "--parent", str(p), "--no-parent")
    fail("add", "X", "--parent", "99")
    assert ids(tg("ls", "--parent", str(p))) == []
    tg("edit", str(c["id"]), "--parent", str(p))
    kid2 = add(tg, "C2", "--parent", str(p))
    assert ids(tg("ls", "--parent", str(p))) == [c["id"], kid2]
    out = raw("--project", "demo", "tree", "--children").stdout
    assert out.splitlines()[0].endswith("P")
    assert "  [ready] #2 C" in out
    tree = tg("tree", "--children")
    assert [n["id"] for n in tree] == [p, other]
    assert [n["id"] for n in tree[0]["children"]] == [c["id"], kid2]
    assert tg("tree", "--children", str(c["id"]))[0]["children"] == []


def test_parent_cycle_rejected(tg, fail):
    a = add(tg, "A")
    b = add(tg, "B", "--parent", str(a))
    c = add(tg, "C", "--parent", str(b))
    p = fail("edit", str(a), "--parent", str(c))
    assert "cycle" in p.stderr
    fail("edit", str(a), "--parent", str(a))
    assert tg("show", str(a))["parent"] is None


def test_parent_type_rules(tg, fail):
    task = add(tg, "T")
    obj = add(tg, "O", "--type", "objective")
    for kind in ("milestone", "decision", "external"):
        k = add(tg, kind, "--type", kind)
        fail("add", "X", "--parent", str(k))
        fail("edit", str(task), "--parent", str(k))
    fail("edit", str(obj), "--parent", str(task))
    fail("add", "X", "--type", "objective", "--parent", str(task))
    sub = tg("add", "Sub", "--type", "objective", "--parent", str(obj))
    assert sub["parent"] == obj
    assert tg("add", "T2", "--parent", str(obj))["parent"] == obj
    add(tg, "child", "--parent", str(task))
    for kind in ("milestone", "decision", "external"):
        fail("edit", str(task), "--type", kind)
    assert tg("edit", str(task), "--type", "objective")["type"] == "objective"
    fail("edit", str(obj), "--type", "task")


def test_dependency_between_ancestor_and_descendant_rejected(tg, fail):
    a = add(tg, "A")
    b = add(tg, "B", "--parent", str(a))
    c = add(tg, "C", "--parent", str(b))
    sibling = add(tg, "S", "--parent", str(a))
    other = add(tg, "O")
    for x, y in ((a, b), (b, a), (a, c), (c, a)):
        assert "ancestor" in fail("dep", "add", str(x), str(y)).stderr
    fail("add", "N", "--parent", str(a), "--depends", str(a))
    fail("add", "N", "--parent", str(a), "--blocks", str(a))
    tg("dep", "add", str(b), str(sibling))
    tg("dep", "add", str(other), str(a))
    fail("edit", str(other), "--parent", str(a))
    assert tg("show", str(other))["parent"] is None
    fail("edit", str(sibling), "--parent", str(b))


def test_child_inherits_parent_dependencies(tg):
    gate = add(tg, "gate")
    parent = add(tg, "P", "--depends", str(gate))
    child = add(tg, "C", "--parent", str(parent))
    grandchild = add(tg, "G", "--parent", str(child))
    nodes = {t["id"]: t for t in tg("ls")}
    assert nodes[grandchild]["derived_status"] == "blocked" and nodes[grandchild]["blocked_by"] == 1
    assert ids(tg("ready")) == [gate]
    tg("done", str(gate))
    assert ids(tg("ready")) == [grandchild]
    assert tg("show", str(child))["derived_status"] == "blocked"


def test_summary_status_rollup(tg, fail):
    p = add(tg, "P")
    a = add(tg, "A", "--parent", str(p))
    b = add(tg, "B", "--parent", str(p), "--depends", str(a))
    assert tg("show", str(p))["derived_status"] == "blocked"
    tg("start", str(a))
    assert tg("show", str(p))["derived_status"] == "in_progress"
    tg("done", str(a))
    assert tg("show", str(p))["derived_status"] == "in_progress"
    tg("done", str(b))
    shown = tg("show", str(p))
    assert shown["derived_status"] == "done"
    tg("reopen", str(b))
    assert tg("show", str(p))["derived_status"] == "in_progress"
    for cmd in ("start", "done", "reopen"):
        assert f"status of #{p} is derived from its children" in fail(cmd, str(p)).stderr
    assert ids(tg("ls")) == [p, b]


def test_nested_summary_rollup(tg):
    top = add(tg, "top", "--type", "objective")
    mid = add(tg, "mid", "--parent", str(top))
    leaf = add(tg, "leaf", "--parent", str(mid))
    assert tg("show", str(top))["derived_status"] == "blocked"
    tg("start", str(leaf))
    assert tg("show", str(top))["derived_status"] == "in_progress"
    tg("done", str(leaf))
    assert tg("show", str(mid))["derived_status"] == "done"
    assert tg("show", str(top))["derived_status"] == "done"


def test_dependency_on_summary_waits_for_all_children(tg):
    p = add(tg, "P")
    c1 = add(tg, "C1", "--parent", str(p))
    c2 = add(tg, "C2", "--parent", str(p))
    after = add(tg, "after", "--depends", str(p))
    tg("done", str(c1))
    assert tg("show", str(after))["derived_status"] == "blocked"
    assert tg("show", str(after))["blocked_by"] == 1
    tg("done", str(c2))
    assert tg("show", str(after))["derived_status"] == "ready"


def test_milestone_derived_from_dependencies(tg, fail):
    a = add(tg, "A")
    b = add(tg, "B")
    m = add(tg, "M", "--type", "milestone", "--depends", str(a), str(b))
    assert tg("show", str(m))["derived_status"] == "blocked"
    assert tg("show", str(m))["blocked_by"] == 2
    tg("done", str(a))
    assert tg("show", str(m))["blocked_by"] == 1
    assert tg("show", str(m))["derived_status"] == "blocked"
    tg("done", str(b))
    assert tg("show", str(m))["derived_status"] == "done"
    for cmd in ("start", "done", "reopen"):
        assert f"status of #{m} is derived from its dependencies" in fail(cmd, str(m)).stderr
    lone = add(tg, "lone", "--type", "milestone")
    assert tg("show", str(lone))["derived_status"] == "blocked"
    after = add(tg, "after", "--depends", str(m))
    assert tg("show", str(after))["derived_status"] == "ready"


def test_ready_excludes_milestone_objective_and_summary(tg):
    obj = add(tg, "O", "--type", "objective")
    parent = add(tg, "P", "--parent", str(obj))
    leaf = add(tg, "L", "--parent", str(parent))
    add(tg, "M", "--type", "milestone")
    plain = add(tg, "plain")
    decision = add(tg, "D", "--type", "decision")
    assert ids(tg("ready")) == [leaf, plain, decision]
    assert leaf in ids(tg("ls", "--status", "ready"))
    assert obj not in ids(tg("ls", "--status", "ready"))


def test_rollup_counts(tg):
    obj = add(tg, "O", "--type", "objective")
    assert tg("show", str(obj))["rollup"] == {"done": 0, "total": 0}
    p = add(tg, "P", "--parent", str(obj))
    a = add(tg, "A", "--parent", str(p))
    b = add(tg, "B", "--parent", str(p))
    c = add(tg, "C", "--parent", str(obj))
    lone = add(tg, "lone")
    tg("done", str(a))
    tg("done", str(c))
    nodes = {t["id"]: t for t in tg("ls", "--all-projects", "--status", "open", "ready", "blocked", "in_progress", "done")}
    assert nodes[obj]["rollup"] == {"done": 2, "total": 3}
    assert nodes[p]["rollup"] == {"done": 1, "total": 2}
    assert nodes[b]["rollup"] is None and nodes[lone]["rollup"] is None


def test_late_and_chase_per_type(tg):
    m = add(tg, "M", "--type", "milestone", "--meta", "date=2026-10-01")
    mf = add(tg, "Mf", "--type", "milestone", "--meta", "date=2026-10-13")
    d = add(tg, "D", "--type", "decision", "--meta", "decide_by=2026-10-01")
    e = add(tg, "E", "--type", "external", "--meta", "needed_by=2026-10-10", "chase=2026-10-13")
    ef = add(tg, "Ef", "--type", "external", "--meta", "needed_by=2026-11-10", "chase=2026-10-14")
    t = add(tg, "T", "--meta", "date=2026-01-01", "decide_by=2026-01-01")
    nodes = {n["id"]: n for n in tg("ls")}
    assert nodes[m]["late_days"] == 12
    assert nodes[mf]["late_days"] is None
    assert nodes[d]["late_days"] == 12 and nodes[d]["chase_due"] is False
    assert nodes[e]["late_days"] == 3 and nodes[e]["chase_due"] is True
    assert nodes[ef]["late_days"] is None and nodes[ef]["chase_due"] is False
    assert nodes[t]["late_days"] is None and nodes[t]["chase_due"] is False
    tg("done", str(d))
    tg("done", str(e))
    done = {n["id"]: n for n in tg("ls", "--status", "done")}
    assert done[d]["late_days"] is None
    assert done[e]["late_days"] is None and done[e]["chase_due"] is False


def test_milestone_late_clears_when_derived_done(tg):
    a = add(tg, "A")
    m = add(tg, "M", "--type", "milestone", "--meta", "date=2026-10-01", "--depends", str(a))
    assert tg("show", str(m))["late_days"] == 12
    tg("done", str(a))
    assert tg("show", str(m))["late_days"] is None


def test_human_output_type_and_late(raw):
    raw("--project", "demo", "add", "Wave 1 date", "--type", "decision", "--meta", "decide_by=2026-10-01")
    out = raw("--project", "demo", "ls").stdout.rstrip("\n")
    assert out == "   1  ready       [decision] Wave 1 date — due 2026-10-01  (late 12d)"
    shown = raw("--project", "demo", "show", "1").stdout
    assert "type:    decision" in shown and "late:    12d" in shown


def test_show_human_parent_children_rollup(raw, tg):
    p = add(tg, "P")
    c = add(tg, "C", "--parent", str(p))
    shown = raw("--project", "demo", "show", str(p)).stdout
    assert f"children: #{c}" in shown and "rollup:  0/1" in shown
    assert f"parent:  #{p} P" in raw("--project", "demo", "show", str(c)).stdout


def test_rm_with_children_requires_recursive(tg, fail):
    p = add(tg, "P")
    c = add(tg, "C", "--parent", str(p))
    g = add(tg, "G", "--parent", str(c))
    keep = add(tg, "keep", "--depends", str(g))
    assert "--recursive" in fail("rm", str(p)).stderr
    assert ids(tg("ls", "--all-projects")) == [p, c, g, keep]
    assert tg("rm", str(p), "--recursive") == {"deleted": p, "descendants": [c, g]}
    assert ids(tg("ls", "--all-projects")) == [keep]
    assert tg("show", str(keep))["depends_on"] == []
    leaf = add(tg, "leaf")
    assert tg("rm", str(leaf)) == {"deleted": leaf}


@pytest.mark.sqlite_only("builds an old SQLite database file by hand")
def test_migration_from_old_schema(db, raw, tg):
    old = sqlite3.connect(db)
    old.executescript(
        """
        CREATE TABLE tasks (
          id INTEGER PRIMARY KEY,
          project TEXT NOT NULL,
          title TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','done')),
          notes TEXT NOT NULL DEFAULT '',
          meta TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta)),
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          done_at TEXT
        );
        CREATE TABLE deps (
          task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
          depends_on INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
          PRIMARY KEY (task_id, depends_on),
          CHECK (task_id <> depends_on)
        );
        INSERT INTO tasks (id, project, title, notes, meta, created_at, updated_at)
          VALUES (1, 'demo', 'Legacy', 'kept', '{"owner": "x"}', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z');
        """
    )
    old.commit()
    old.close()
    legacy = tg("show", "1")
    assert legacy["title"] == "Legacy" and legacy["notes"] == "kept" and legacy["meta"] == {"owner": "x"}
    assert legacy["parent"] is None and legacy["children"] == [] and legacy["type"] == "task"
    child = tg("add", "New", "--parent", "1")
    assert child["parent"] == 1
    assert tg("show", "1")["children"] == [child["id"]]
    cols = [r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(tasks)")]
    assert cols.count("parent_id") == 1


def test_payload_fields_in_graph_and_serve(serve, tg, raw, tmp_path):
    p = add(tg, "P", "--type", "objective")
    c = add(tg, "C", "--parent", str(p))
    m = add(tg, "M", "--type", "milestone", "--meta", "date=2026-10-01", "--depends", str(c))
    out = tmp_path / "g.html"
    tg("graph", "--no-open", "--out", str(out))
    html = out.read_text()
    assert '"rollup": {"done": 0, "total": 1}' in html and '"late_days": 12' in html
    port = free_port()
    proc = serve(port)
    proc.stdout.readline()
    nodes = {n["id"]: n for n in json.loads(fetch(port, "/data.json"))["nodes"]}
    expected = {"id", "title", "status", "derived_status", "project", "notes", "meta", "depends_on", "blocks", "created_at", "done_at", "type", "parent", "children", "rollup", "late_days", "chase_due", "start", "due", "span", "conflicts", "outlook", "threats", "priority", "baseline", "rag"}
    assert set(nodes[p]) == expected
    assert nodes[p]["type"] == "objective" and nodes[p]["children"] == [c] and nodes[p]["parent"] is None
    assert nodes[c]["parent"] == p and nodes[c]["rollup"] is None
    assert nodes[m]["late_days"] == 12 and nodes[m]["depends_on"] == [c] and nodes[p]["rollup"] == {"done": 0, "total": 1}
    assert nodes[m]["chase_due"] is False


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_payload_scoped_drops_outside_parent_refs(raw, tg, tmp_path, db):
    p = add(tg, "P")
    inside = add(tg, "Inside", "--parent", str(p))
    outside = json.loads(raw("--project", "other", "--json", "add", "Kid").stdout)["id"]
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE tasks SET parent_id=? WHERE id=?", (p, outside))
    out = tmp_path / "g.html"
    tg("graph", "--no-open", "--out", str(out))
    data = json.loads(out.read_text().split("let DATA = ", 1)[1].split(";\n", 1)[0])
    nodes = {n["id"]: n for n in data["nodes"]}
    assert set(nodes) == {p, inside}
    assert nodes[p]["children"] == [inside]
    assert nodes[p]["rollup"] == {"done": 0, "total": 2}
    raw("--project", "other", "--json", "graph", "--no-open", "--out", str(out))
    data = json.loads(out.read_text().split("let DATA = ", 1)[1].split(";\n", 1)[0])
    assert [n["id"] for n in data["nodes"]] == [outside] and data["nodes"][0]["parent"] is None


def test_deadlock_via_dep_add(tg, fail):
    s = add(tg, "S")
    l2 = add(tg, "L2", "--parent", str(s))
    l1 = add(tg, "L1")
    tg("dep", "add", str(l2), str(l1))
    p = fail("dep", "add", str(l1), str(s))
    assert p.stderr.startswith("error: deadlock: ")
    assert f"#{l1} waits for #{s}" in p.stderr
    assert f"#{s} waits for #{l2} (its child)" in p.stderr
    assert f"#{l2} waits for #{l1}" in p.stderr
    assert tg("show", str(l1))["depends_on"] == []


def test_deadlock_via_edit_parent(tg, fail):
    s = add(tg, "S")
    l1 = add(tg, "L1", "--depends", str(s))
    l2 = add(tg, "L2", "--depends", str(l1))
    p = fail("edit", str(l2), "--parent", str(s))
    assert "deadlock" in p.stderr and f"#{s} waits for #{l2} (its child)" in p.stderr
    assert tg("show", str(l2))["parent"] is None


def test_deadlock_via_add_parent(tg, fail):
    s = add(tg, "S")
    l1 = add(tg, "L1", "--depends", str(s))
    assert "deadlock" in fail("add", "X", "--parent", str(s), "--depends", str(l1)).stderr
    assert ids(tg("ls", "--all-projects")) == [s, l1]
    gate = add(tg, "gate", "--depends", str(l1))
    p = fail("add", "Y", "--parent", str(gate), "--blocks", str(s))
    assert "deadlock" in p.stderr
    assert ids(tg("ls", "--all-projects")) == [s, l1, gate]


def test_deadlock_through_inherited_dependency(tg, fail):
    gate = add(tg, "gate")
    parent = add(tg, "P", "--depends", str(gate))
    child = add(tg, "C", "--parent", str(parent))
    p = fail("dep", "add", str(gate), str(child))
    assert "deadlock" in p.stderr and f"(dependency of ancestor #{parent})" in p.stderr


def test_no_deadlock_for_siblings_and_cross_subtree_deps(tg):
    p = add(tg, "P")
    a = add(tg, "A", "--parent", str(p))
    b = add(tg, "B", "--parent", str(p))
    q = add(tg, "Q")
    c = add(tg, "C", "--parent", str(q))
    tg("dep", "add", str(b), str(a))
    tg("dep", "add", str(c), str(a))
    tg("dep", "add", str(q), str(p))


def test_summary_waits_for_own_dependencies(tg):
    gate = add(tg, "gate")
    parent = add(tg, "P", "--depends", str(gate))
    child = add(tg, "C", "--parent", str(parent))
    after = add(tg, "after", "--type", "milestone", "--depends", str(parent))
    tg("done", str(child))
    assert tg("show", str(parent))["derived_status"] == "in_progress"
    assert tg("show", str(after))["derived_status"] == "blocked"
    tg("done", str(gate))
    assert tg("show", str(parent))["derived_status"] == "done"
    assert tg("show", str(after))["derived_status"] == "done"


def test_why_follows_parent_links(tg, raw):
    milestone = add(tg, "launch", "--type", "milestone")
    parent = add(tg, "workstream", "--blocks", str(milestone))
    child = add(tg, "child", "--parent", str(parent))
    paths = tg("why", str(child))
    assert [[(n["id"], n["via"]) for n in p] for p in paths] == [[(child, None), (parent, "parent"), (milestone, "blocks")]]
    out = raw("--project", "demo", "why", str(child)).stdout.splitlines()
    assert "(part of)" not in out[0] and "(part of)" in out[1] and "(part of)" not in out[2]
    assert "#" + str(milestone) in out[2]


def test_ls_repeated_flags_accumulate(tg):
    a = add(tg, "A")
    b = add(tg, "B", "--depends", str(a))
    c = add(tg, "C", "--type", "decision")
    tg("done", str(c))
    assert ids(tg("ls", "--status", "ready", "--status", "done")) == [a, c]
    assert ids(tg("ls", "--status", "blocked", "--status", "ready")) == [a, b]
    assert ids(tg("ls", "--status", "ready", "--status", "done", "--type", "task", "--type", "decision")) == [a, c]


def test_date_command_maps_due_per_type(tg):
    keys = {"task": "due", "objective": "due", "milestone": "date", "decision": "decide_by", "external": "needed_by"}
    for kind, key in keys.items():
        t = add(tg, kind, "--type", kind)
        r = tg("date", str(t), "--due", "2026-12-01")
        assert r["meta"][key] == "2026-12-01" and r["due"] == "2026-12-01"
    t = add(tg, "plain")
    r = tg("date", str(t), "--start", "2026-11-01", "--due", "2026-12-01")
    assert r["meta"] == {"start": "2026-11-01", "due": "2026-12-01"} and r["start"] == "2026-11-01"
    r = tg("date", str(t), "--clear", "start", "due")
    assert r["meta"] == {} and r["start"] is None and r["due"] is None


def test_date_command_relative_and_validation(tg, fail, raw):
    t = add(tg, "T")
    assert tg("date", str(t), "--due", "today")["due"] == "2026-10-13"
    assert tg("date", str(t), "--due", "+3d")["due"] == "2026-10-16"
    assert tg("date", str(t), "--due", "+2w")["due"] == "2026-10-27"
    assert tg("date", str(t), "--due", "-1w")["due"] == "2026-10-06"
    assert tg("date", str(t), "--start", "-2w")["start"] == "2026-09-29"
    assert "YYYY-MM-DD" in fail("date", str(t), "--due", "tomorrow").stderr
    fail("date", str(t), "--due", "2026-13-01")
    fail("date", str(t))
    fail("date", "99", "--due", "today")
    assert "same date" in fail("date", str(t), "--due", "today", "--clear", "due").stderr
    assert tg("show", str(t))["due"] == "2026-10-06"
    human = raw("--project", "demo", "date", str(t), "--due", "+1d").stdout.strip()
    assert human == f"#{t} start 2026-09-29 due 2026-10-14"


def test_date_start_after_due_rejected(tg, fail):
    t = add(tg, "T", "--start", "2026-11-01", "--due", "2026-11-05")
    assert "after due" in fail("date", str(t), "--start", "2026-11-06").stderr
    assert "after due" in fail("date", str(t), "--due", "2026-10-30").stderr
    assert "after due" in fail("add", "X", "--start", "2026-11-06", "--due", "2026-11-05").stderr
    assert tg("show", str(t))["start"] == "2026-11-01"
    tg("date", str(t), "--start", "2026-11-05")
    m = add(tg, "M", "--type", "milestone")
    r = tg("date", str(m), "--start", "2026-12-31", "--due", "2026-12-01")
    assert r["start"] is None and r["due"] == "2026-12-01" and r["meta"]["start"] == "2026-12-31"


def test_promised_only_for_externals(tg, fail):
    e = add(tg, "E", "--type", "external")
    r = tg("date", str(e), "--start", "2026-10-01", "--due", "2026-11-01", "--promised", "2026-10-20")
    assert r["meta"] == {"type": "external", "start": "2026-10-01", "needed_by": "2026-11-01", "promised": "2026-10-20"}
    assert tg("date", str(e), "--clear", "promised")["meta"].get("promised") is None
    t = add(tg, "T")
    assert "external" in fail("date", str(t), "--promised", "2026-10-20").stderr
    fail("date", str(t), "--clear", "promised")


def test_add_with_start_and_due(tg):
    assert tg("add", "T", "--start", "+1d", "--due", "+1w")["meta"] == {"start": "2026-10-14", "due": "2026-10-20"}
    m = tg("add", "M", "--type", "milestone", "--due", "2026-12-01")
    assert m["meta"]["date"] == "2026-12-01" and m["due"] == "2026-12-01"
    d = tg("add", "D", "--type", "decision", "--due", "2026-12-01", "--start", "2026-11-01")
    assert d["meta"]["decide_by"] == "2026-12-01" and d["start"] is None


def test_load_normalizes_start_and_due(tg, db):
    t = add(tg, "T", "--meta", "due=2026-11-01", "start=2026-10-20")
    bad = add(tg, "Bad")
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE tasks SET meta=? WHERE id=?", (json.dumps({"due": "soon", "start": 5}), bad))
    nodes = {n["id"]: n for n in tg("ls")}
    assert (nodes[t]["start"], nodes[t]["due"]) == ("2026-10-20", "2026-11-01")
    assert (nodes[bad]["start"], nodes[bad]["due"]) == (None, None)
    assert nodes[t]["conflicts"] == [] and nodes[t]["span"] is None


def test_tasks_can_be_late_objectives_cannot(tg):
    t = add(tg, "T", "--due", "2026-10-01")
    o = add(tg, "O", "--type", "objective", "--due", "2026-10-01")
    nodes = {n["id"]: n for n in tg("ls")}
    assert nodes[t]["late_days"] == 12 and nodes[o]["late_days"] is None
    tg("done", str(t))
    assert tg("show", str(t))["late_days"] is None


def test_summary_span(tg):
    p = add(tg, "P", "--type", "objective")
    assert tg("show", str(p))["span"] is None
    a = add(tg, "A", "--parent", str(p), "--start", "2026-11-01", "--due", "2026-11-10")
    sub = add(tg, "Sub", "--parent", str(p))
    b = add(tg, "B", "--parent", str(sub), "--due", "2026-12-05")
    c = add(tg, "C", "--parent", str(sub), "--start", "2026-10-20")
    add(tg, "undated", "--parent", str(sub))
    assert tg("show", str(p))["span"] == {"start": "2026-10-20", "end": "2026-12-05"}
    assert tg("show", str(sub))["span"] == {"start": "2026-10-20", "end": "2026-12-05"}
    assert tg("show", str(a))["span"] is None
    tg("date", str(c), "--clear", "start")
    tg("date", str(b), "--clear", "due")
    assert tg("show", str(sub))["span"] is None
    assert tg("show", str(p))["span"] == {"start": "2026-11-01", "end": "2026-11-10"}


def test_dependency_conflict(tg, raw):
    a = add(tg, "A", "--due", "2027-02-01")
    b = add(tg, "B", "--depends", str(a), "--start", "2027-01-15", "--due", "2027-03-01")
    ca, cb = tg("show", str(a))["conflicts"], tg("show", str(b))["conflicts"]
    message = f"#{a} due 2027-02-01 after #{b} needs it 2027-01-15"
    common = {"kind": "dependency", "from": a, "to": b, "due": "2027-02-01", "need": "2027-01-15", "gap": -17, "message": message}
    assert ca == [dict(common, **{"with": b})]
    assert cb == [dict(common, **{"with": a})]
    out = raw("--project", "demo", "ls").stdout
    assert out.count("(conflict)") == 2
    assert message in raw("--project", "demo", "show", str(a)).stdout
    tg("date", str(b), "--start", "2027-02-01")
    assert tg("show", str(a))["conflicts"] == [] and tg("show", str(b))["conflicts"] == []
    tg("date", str(b), "--clear", "start", "--due", "2027-01-31")
    assert tg("show", str(b))["conflicts"][0]["with"] == a
    tg("done", str(a))
    assert tg("show", str(b))["conflicts"] == []


def test_dependency_conflict_uses_milestone_date_and_inherited_deps(tg):
    gate = add(tg, "gate", "--due", "2026-12-20")
    m = add(tg, "M", "--type", "milestone", "--depends", str(gate), "--meta", "date=2026-12-01")
    assert tg("show", str(m))["conflicts"][0]["with"] == gate
    parent = add(tg, "P", "--depends", str(gate))
    child = add(tg, "C", "--parent", str(parent), "--due", "2026-12-10")
    shown = tg("show", str(child))["conflicts"]
    assert [c["kind"] for c in shown] == ["dependency"] and shown[0]["with"] == gate
    assert {c["with"] for c in tg("show", str(gate))["conflicts"]} == {m, child}


def test_parent_due_conflict(tg):
    p = add(tg, "P", "--due", "2026-12-01")
    ok = add(tg, "ok", "--parent", str(p), "--due", "2026-12-01")
    late = add(tg, "late", "--parent", str(p), "--due", "2026-12-02")
    free = add(tg, "free", "--parent", str(p))
    assert tg("show", str(ok))["conflicts"] == [] and tg("show", str(free))["conflicts"] == []
    c = tg("show", str(late))["conflicts"]
    assert [(x["kind"], x["with"]) for x in c] == [("parent", p)]
    assert tg("show", str(p))["conflicts"] == []


def test_promised_conflict(tg):
    e = add(tg, "E", "--type", "external", "--due", "2026-12-01")
    tg("date", str(e), "--promised", "2026-12-01")
    assert tg("show", str(e))["conflicts"] == []
    tg("date", str(e), "--promised", "2026-12-15")
    c = tg("show", str(e))["conflicts"]
    assert [(x["kind"], x["with"]) for x in c] == [("promised", None)]
    assert "2026-12-15" in c[0]["message"]


def agenda_fixture(tg):
    late_small = add(tg, "late small", "--due", "2026-10-10")
    late_big = add(tg, "late big", "--due", "2026-09-01", "--meta", "owner=ana")
    soon = add(tg, "soon", "--due", "2026-10-20")
    far = add(tg, "far", "--due", "2026-12-20")
    nodate = add(tg, "no date", "--type", "decision", "--meta", "decider=bo")
    ext = add(tg, "ext", "--type", "external", "--meta", "party=acme", "chase=2026-10-12", "needed_by=2027-01-01")
    plain = add(tg, "undated task")
    return late_small, late_big, soon, far, nodate, ext, plain


def test_agenda_buckets(tg):
    late_small, late_big, soon, far, nodate, ext, plain = agenda_fixture(tg)
    conflicted = add(tg, "needs gate", "--start", "2026-11-01", "--depends", str(far))
    done = add(tg, "finished", "--due", "2026-10-01")
    tg("done", str(done))
    data = tg("agenda")
    assert set(data) == {"late", "at_risk", "late_start", "conflicts", "due_soon", "chase_due", "review_due", "missing_date", "feeds_nothing"}
    assert ids(data["late"]) == [late_big, late_small]
    assert ids(data["due_soon"]) == [soon]
    assert ids(data["chase_due"]) == [ext]
    assert ids(data["missing_date"]) == [nodate]
    assert [(c["from"]["id"], c["to"]["id"], c["gap"]) for c in data["conflicts"]] == [(far, conflicted, -49)]
    assert set(data["late"][0]) == {"id", "title", "type", "derived_status", "project", "parent", "lane", "start", "due", "late_days", "priority", "blocked_by_dropped", "conflict_count"}
    assert data["late"][0]["late_days"] == 42


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_agenda_within_and_type_and_scope(tg, raw):
    late_small, late_big, soon, far, nodate, ext, plain = agenda_fixture(tg)
    assert ids(tg("agenda", "--within", "100")["due_soon"]) == [soon, far, ext]
    assert ids(tg("agenda", "--within", "0")["due_soon"]) == []
    typed = tg("agenda", "--type", "decision", "external")
    assert ids(typed["missing_date"]) == [nodate] and ids(typed["late"]) == [] and ids(typed["chase_due"]) == [ext]
    other = json.loads(raw("--project", "other", "--json", "add", "elsewhere", "--due", "2026-01-01").stdout)["id"]
    assert other not in ids(tg("agenda")["late"])
    assert other in ids(tg("agenda", "--all-projects")["late"])


def test_agenda_human_output(raw, tg):
    late_small, late_big, soon, far, nodate, ext, plain = agenda_fixture(tg)
    add(tg, "needs gate", "--start", "2026-11-01", "--depends", str(far))
    out = raw("--project", "demo", "agenda").stdout
    headings = [l for l in out.splitlines() if l and not l.startswith(" ")]
    assert headings == ["Late", "Conflicts", "Due in 14 days", "Chase due", "Missing date"]
    assert f"  #{late_big} late big — due 2026-09-01 · ana · late 42d" in out
    assert f"  #{nodate} [decision] no date — no due date · bo" in out
    assert f"  #{ext} [external] ext — due 2027-01-01 · acme · chase 2026-10-12" in out
    assert "Due in 30 days" in raw("--project", "demo", "agenda", "--within", "30").stdout


def test_agenda_empty(raw, tg):
    add(tg, "calm")
    assert raw("--project", "demo", "agenda").stdout.strip() == "nothing needs attention"


def test_ls_search(tg):
    a = add(tg, "Order Venue booking")
    b = add(tg, "Other", "--notes", "ask the VENUE manager")
    add(tg, "Unrelated")
    c = add(tg, "Venue decision", "--type", "decision")
    assert ids(tg("ls", "--search", "venue")) == [a, b, c]
    assert ids(tg("ls", "--search", "venue", "--type", "decision")) == [c]
    assert ids(tg("ls", "--search", "venue", "--status", "done")) == []
    assert ids(tg("ls", "--search", "nothing")) == []


def test_brief_output(tg, raw):
    p = add(tg, "P", "--meta", "lane=ops", "--due", "2026-10-01")
    c = add(tg, "C", "--parent", str(p), "--depends", str(add(tg, "G")))
    keys = {"id", "title", "type", "derived_status", "project", "parent", "lane", "start", "due", "late_days", "priority", "blocked_by_dropped", "conflict_count"}
    for command in (("ls",), ("ready",)):
        rows = tg("--brief", *command)
        assert rows and all(set(r) == keys for r in rows)
    by_id = {r["id"]: r for r in tg("ls", "--brief")}
    assert by_id[p]["lane"] == "ops" and by_id[p]["late_days"] == 12 and by_id[c]["parent"] == p
    shown = tg("show", str(c), "--brief")
    assert set(shown) == keys | {"depends_on", "blocks"} and shown["depends_on"] == [2] and shown["blocks"] == []
    out = raw("--project", "demo", "--brief", "ls").stdout
    assert out.startswith("[") and json.loads(out)
    assert set(tg("--brief", "agenda")["late"][0]) == keys


def test_done_warning_appears_in_json(tg, raw):
    a = add(tg, "A")
    b = add(tg, "B", "--depends", str(a))
    done = tg("done", str(b))
    assert done["warnings"] == [f"#{b} has unfinished dependencies: #{a}"]
    assert "warnings" not in tg("done", str(a))
    assert "warnings" not in tg("show", str(b))


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_cross_project_links_rejected(tg, raw, fail):
    mine = add(tg, "mine")
    theirs = json.loads(raw("--project", "other", "--json", "add", "theirs").stdout)["id"]
    assert "cross projects" in fail("dep", "add", str(mine), str(theirs)).stderr
    fail("dep", "add", str(theirs), str(mine))
    assert "cross projects" in fail("add", "X", "--depends", str(theirs)).stderr
    fail("add", "X", "--blocks", str(theirs))
    assert "cross projects" in fail("add", "X", "--parent", str(theirs)).stderr
    child = add(tg, "child")
    fail("edit", str(child), "--parent", str(theirs))
    assert tg("show", str(child))["parent"] is None
    assert ids(tg("ls", "--all-projects")) == [mine, theirs, child]
    same = json.loads(raw("--project", "other", "--json", "add", "same", "--depends", str(theirs)).stdout)
    assert same["depends_on"] == [theirs]


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_export_shape_and_scope(tg, raw, tmp_path):
    p = add(tg, "P", "--notes", "why", "--meta", "owner=x")
    c = add(tg, "C", "--parent", str(p))
    d = add(tg, "D", "--depends", str(c))
    tg("done", str(c))
    raw("--project", "other", "--json", "add", "elsewhere")
    data = json.loads(raw("--project", "demo", "export").stdout)
    assert data["version"] == 1 and data["exported_at"].endswith("Z")
    assert [t["id"] for t in data["tasks"]] == [p, c, d]
    keys = {"id", "project", "title", "status", "notes", "meta", "parent", "depends_on", "created_at", "updated_at", "done_at"}
    assert all(set(t) == keys for t in data["tasks"])
    by_id = {t["id"]: t for t in data["tasks"]}
    assert by_id[p]["notes"] == "why" and {k: v for k, v in by_id[p]["meta"].items() if k != "settled"} == {"owner": "x"}  # P settled done with C
    assert by_id[c]["parent"] == p and by_id[c]["status"] == "done" and by_id[c]["done_at"]
    assert by_id[d]["depends_on"] == [c]
    assert len(json.loads(raw("--project", "demo", "export", "--all-projects").stdout)["tasks"]) == 4
    out = tmp_path / "sub" / "backup.json"
    r = tg("export", "--out", str(out))
    assert r == {"path": str(out), "tasks": 3}
    assert json.loads(out.read_text())["tasks"] == data["tasks"]


def test_graph_page_is_offline(tg, tmp_path):
    add(tg, "A")
    out = tmp_path / "g.html"
    tg("graph", "--no-open", "--out", str(out))
    html = out.read_text()
    assert "cdn.jsdelivr.net" not in html
    assert "cytoscape" in html and "dagre" in html
    assert html.count("<script>") >= 4 and "__DATA__" not in html


def test_payload_conflicts_span_and_dates(tg, tmp_path):
    p = add(tg, "P", "--type", "objective")
    a = add(tg, "A", "--parent", str(p), "--due", "2026-12-10")
    b = add(tg, "B", "--parent", str(p), "--depends", str(a), "--start", "2026-12-01")
    out = tmp_path / "g.html"
    tg("graph", "--no-open", "--out", str(out))
    data = json.loads(out.read_text().split("let DATA = ", 1)[1].split(";\n", 1)[0])
    nodes = {n["id"]: n for n in data["nodes"]}
    assert nodes[p]["span"] == {"start": "2026-12-01", "end": "2026-12-10"}
    assert nodes[a]["span"] is None and nodes[a]["start"] is None and nodes[a]["due"] == "2026-12-10"
    assert nodes[b]["start"] == "2026-12-01" and nodes[b]["due"] is None
    assert [c["with"] for c in nodes[a]["conflicts"]] == [b] and nodes[p]["conflicts"] == []


def test_ls_human_shows_due_person_and_inherited_lane(tg, raw):
    ws = add(tg, "Infra", "--meta", "lane=Infra")
    add(tg, "Build VPC", "--parent", str(ws), "--due", "2026-11-01", "--meta", "owner=Priya")
    add(tg, "Approve", "--type", "decision", "--meta", "decider=CISO")
    out = raw("--project", "demo", "ls").stdout
    assert "Build VPC — due 2026-11-01 · Priya · Infra" in out
    assert "[decision] Approve — CISO" in out
    assert tg("--brief", "ls")[1]["lane"] == "Infra"


def test_ls_filters_and_sort(tg):
    ws = add(tg, "Infra", "--meta", "lane=Infra", "team=Platform")
    a = add(tg, "a", "--parent", str(ws), "--due", "2026-12-01", "--meta", "owner=Priya", "tags=[\"net\"]")
    b = add(tg, "b", "--due", "2026-10-20", "--meta", "owner=raj", "lane=Data")
    c = add(tg, "c", "--due", "2026-10-01")
    d = add(tg, "d", "--type", "decision", "--meta", "decider=Priya")
    assert ids(tg("ls", "--owner", "priya")) == [a, d]
    assert ids(tg("ls", "--lane", "infra")) == [ws, a]
    assert ids(tg("ls", "--team", "Platform")) == [ws, a]
    assert ids(tg("ls", "--meta", "tags=net")) == [a]
    assert ids(tg("ls", "--meta", "lane=Data", "owner=raj")) == [b]
    assert ids(tg("ls", "--due-before", "2026-10-31")) == [b, c]
    assert ids(tg("ls", "--sort", "due")) == [c, b, a, ws, d]
    assert ids(tg("ls", "--sort", "late"))[0] == c
    assert ids(tg("ready")) == [a, b, c, d]


def test_add_promised(tg, fail):
    e = tg("add", "Pen test", "--type", "external", "--due", "2026-11-01", "--promised", "+2w")
    assert e["meta"]["promised"] == "2026-10-27"
    fail("add", "plain", "--promised", "2026-11-01")


def test_summary_and_milestone_done_at_is_latest_finish(tg, db):
    p = add(tg, "P")
    a = add(tg, "a", "--parent", str(p))
    b = add(tg, "b", "--parent", str(p))
    m = add(tg, "M", "--type", "milestone", "--depends", str(p))
    tg("done", str(a))
    assert tg("show", str(p))["done_at"] is None
    tg("done", str(b))
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE tasks SET done_at='2026-10-01T00:00:00Z' WHERE id=?", (a,))
        conn.execute("UPDATE tasks SET done_at='2026-10-05T00:00:00Z' WHERE id=?", (b,))
    assert tg("show", str(p))["done_at"] == "2026-10-05T00:00:00Z"
    assert tg("show", str(m))["done_at"] == "2026-10-05T00:00:00Z"


@pytest.mark.sqlite_only("sets done_at in the store; on GitHub a refresh reads the close time (test_cached_store covers it)")
def test_done_again_keeps_done_at(tg, db):
    a = add(tg, "A")
    tg("done", str(a))
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE tasks SET done_at='2026-10-01T00:00:00Z' WHERE id=?", (a,))
    again = tg("done", str(a))
    assert again["status"] == "done" and again["done_at"] == "2026-10-01T00:00:00Z"
    tg("reopen", str(a))
    assert tg("done", str(a))["done_at"] != "2026-10-01T00:00:00Z"


def test_tree_roots_skip_isolated_leaves(tg):
    goal = add(tg, "goal")
    add(tg, "a", "--blocks", str(goal))
    loose = add(tg, "loose")
    ms = add(tg, "M", "--type", "milestone")
    assert [n["id"] for n in tg("tree")] == [goal, ms]
    tg("rm", str(goal), "--recursive")
    tg("rm", str(ms))
    assert loose in [n["id"] for n in tg("tree")]


def age_events(db, at="2026-09-01T00:00:00Z"):
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE events SET at=?", (at,))


def events(db):
    with closing(sqlite3.connect(db)) as conn:
        return [(t, f, json.loads(o) if o else None, json.loads(n) if n else None) for t, f, o, n in conn.execute("SELECT task_id, field, old, new FROM events ORDER BY id")]


def test_events_record_every_mutation(tg, fail, db):
    a = add(tg, "A", "--due", "2026-11-01")
    b = add(tg, "B")
    tg("date", str(a), "--due", "2026-11-10")
    tg("edit", str(b), "--title", "B2", "--meta", "owner=ann")
    tg("dep", "add", str(b), str(a))
    tg("start", str(a))
    fail("dep", "add", str(a), str(b))
    tg("dep", "rm", str(b), str(a))
    tg("rm", str(b))
    assert events(db) == [
        (a, "created", None, "A"),
        (b, "created", None, "B"),
        (a, "due", "2026-11-01", "2026-11-10"),
        (b, "meta.owner", None, "ann"),
        (b, "title", "B", "B2"),
        (b, "depends_on", [], [a]),
        (a, "status", "open", "in_progress"),
        (b, "depends_on", [a], []),
        (b, "removed", "B2", None),
    ]


def test_events_capture_recursive_delete(tg, db):
    p = add(tg, "P")
    c = add(tg, "C", "--parent", str(p))
    tg("rm", str(p), "--recursive")
    assert [e[:2] for e in events(db)[-2:]] == [(p, "removed"), (c, "removed")]


def test_changes_buckets(tg, raw, db):
    late = add(tg, "VPC", "--due", "2026-10-10", "--meta", "owner=Priya")
    early = add(tg, "App", "--due", "2026-11-01")
    renamed = add(tg, "Old")
    gone = add(tg, "Gone")
    started = add(tg, "Begin")
    finished = add(tg, "Finish")
    back = add(tg, "Back")
    tg("done", str(back))
    m = add(tg, "M", "--type", "milestone", "--depends", str(finished))
    age_events(db)
    tg("date", str(late), "--due", "2026-10-24")
    tg("date", str(early), "--due", "2026-10-25")
    tg("edit", str(renamed), "--title", "Renamed", "--meta", "owner=Mei")
    tg("dep", "add", str(early), str(late))
    tg("rm", str(gone))
    tg("start", str(started))
    tg("done", str(finished))
    tg("reopen", str(back))
    fresh = add(tg, "Fresh")
    temp = add(tg, "Temp")
    tg("rm", str(temp))
    data = tg("changes")
    assert data["since"] == "2026-10-06"
    assert ids(data["new"]) == [fresh]
    assert ids(data["started"]) == [started]
    assert ids(data["completed"]) == [finished, m]
    assert ids(data["reopened"]) == [back]
    assert [(s["id"], s["field"], s["from"], s["to"], s["days"]) for s in data["slipped"]] == [(late, "due", "2026-10-10", "2026-10-24", 14)]
    assert [(s["id"], s["days"]) for s in data["pulled_in"]] == [(early, -7)]
    assert {r["id"]: [c["field"] for c in r["changes"]] for r in data["rescoped"]} == {early: ["depends_on"], renamed: ["title", "meta.owner"]}
    assert data["removed"] == [{"id": gone, "title": "Gone", "project": "demo"}]
    out = raw("--project", "demo", "changes").stdout
    assert f"#{late} VPC — due 2026-10-10 → 2026-10-24 (+14d)" in out
    assert f'#{renamed} Renamed — title "Old" → "Renamed"; owner - → Mei' in out
    assert f"#{early} App — depends on +#{late}" in out


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_changes_since_and_scope(tg, raw, db):
    a = add(tg, "A", "--due", "2026-11-01")
    other = json.loads(raw("--project", "other", "--json", "add", "X", "--due", "2026-11-01").stdout)["id"]
    age_events(db, "2026-10-01T09:00:00Z")
    tg("date", str(a), "--due", "2026-11-02")
    raw("--project", "other", "date", str(other), "--due", "2026-11-03")
    assert ids(tg("changes")["slipped"]) == [a]
    assert ids(tg("changes", "--all-projects")["slipped"]) == [a, other]
    assert ids(tg("changes", "--since", "30d")["new"]) == [a]
    assert ids(tg("changes", "--since", "2026-10-01")["new"]) == [a]
    assert tg("changes", "--since", "-1w")["since"] == "2026-10-06"
    assert raw("--project", "demo", "changes", "--since", "2027-01-01").stdout.strip() == "no changes since 2027-01-01"


def test_changes_net_out_round_trips(tg, db):
    a = add(tg, "A", "--due", "2026-11-01")
    age_events(db)
    tg("date", str(a), "--due", "2026-11-09")
    tg("date", str(a), "--due", "2026-11-01")
    data = tg("changes")
    assert data["slipped"] == [] and data["pulled_in"] == [] and data["rescoped"] == []


def test_baseline_set_ls_diff_rm(tg, fail, raw):
    fail("baseline", "set")
    m = add(tg, "Pilot", "--type", "milestone", "--due", "2026-12-15")
    ws = add(tg, "Infra", "--meta", "lane=Infra")
    a = add(tg, "VPC", "--parent", str(ws), "--start", "2026-10-01", "--due", "2026-10-10")
    b = add(tg, "Runbook", "--due", "2026-11-01")
    gone = add(tg, "Gone")
    assert tg("baseline", "set", "--label", "SteerCo")["tasks"] == 5
    fail("baseline", "set", "--label", "SteerCo")
    tg("date", str(m), "--due", "2027-01-08")
    tg("date", str(a), "--due", "2026-10-24")
    tg("date", str(b), "--due", "2026-10-25")
    tg("rm", str(gone))
    new = add(tg, "New")
    diff = tg("baseline", "diff")
    assert diff["label"] == "SteerCo"
    assert [(r["id"], r["field"], r["baseline"], r["now"], r["days"]) for r in diff["moved"]] == [
        (m, "due", "2026-12-15", "2027-01-08", 24),
        (a, "due", "2026-10-10", "2026-10-24", 14),
        (b, "due", "2026-11-01", "2026-10-25", -7),
    ]
    assert ids(diff["added"]) == [new]
    assert diff["removed"] == [{"id": gone, "title": "Gone", "type": "task"}]
    assert diff["lanes"] == [{"lane": "Infra", "later": 1, "earlier": 0, "max_days": 14}, {"lane": "Unassigned", "later": 1, "earlier": 1, "max_days": 24}]
    out = raw("--project", "demo", "baseline", "diff").stdout
    assert f"#{m} [milestone] Pilot — due 2026-12-15 → 2027-01-08 (+24d)" in out
    shown = raw("--project", "demo", "show", str(a)).stdout
    assert "baseline: due 2026-10-10 (SteerCo), now +14d" in shown
    assert tg("show", str(a))["baseline"] == {"label": "SteerCo", "start": "2026-10-01", "due": "2026-10-10"}
    tg("baseline", "set", "--label", "later")
    assert [l["label"] for l in tg("baseline", "ls")] == ["SteerCo", "later"]
    assert tg("baseline", "diff")["moved"] == []
    assert tg("baseline", "diff", "--label", "SteerCo")["moved"]
    tg("baseline", "set", "--label", "later", "--replace")
    tg("baseline", "rm", "later")
    fail("baseline", "rm", "later")
    fail("baseline", "diff", "--label", "nope")


@pytest.mark.sqlite_only("names a project that the GitHub config does not list: exit 3 since 1.26.0")
def test_baseline_is_per_project_and_in_graph_payload(tg, raw, tmp_path):
    a = add(tg, "A", "--due", "2026-11-01")
    tg("baseline", "set")
    raw("--project", "other", "add", "B")
    assert json.loads(raw("--project", "other", "--json", "baseline", "ls").stdout) == []
    tg("date", str(a), "--due", "2026-11-05")
    out = tmp_path / "g.html"
    tg("graph", "--no-open", "--out", str(out))
    assert '"baseline": {"label": "2026-10-13", "start": null, "due": "2026-11-01"}' in out.read_text()


def test_ids_are_never_reused(tg):
    a = add(tg, "A")
    b = add(tg, "B")
    tg("rm", str(b))
    assert add(tg, "C") == b + 1
    tg("rm", str(a))
    assert add(tg, "D") == b + 2


def milestone_chain(tg):
    gate = add(tg, "Approve", "--type", "decision", "--due", "2026-10-25")
    ws = add(tg, "Infra")
    vpc = add(tg, "VPC", "--parent", str(ws), "--due", "2026-10-10")
    rep = add(tg, "Replicate", "--start", "2026-10-15", "--due", "2026-11-15", "--depends", str(gate), str(ws))
    cut = add(tg, "Cut over", "--due", "2026-12-12", "--depends", str(rep))
    m = add(tg, "Pilot", "--type", "milestone", "--due", "2026-12-15", "--depends", str(cut))
    return gate, ws, vpc, rep, cut, m


def test_path_slack_driving_and_verdict(tg, raw):
    gate, ws, vpc, rep, cut, m = milestone_chain(tg)
    data = tg("path", str(m))
    slack = {(h["from"], h["to"]): h["slack"] for h in data["hops"]}
    assert slack[(cut, m)] == 3 and slack[(rep, cut)] == 27
    assert slack[(gate, rep)] == -10 and slack[(vpc, ws)] is None
    assert data["driving"] == [gate, rep, cut, m]
    assert data["verdict"] == "at_risk" and data["late_upstream"] == [vpc] and data["min_slack"] == -10
    assert data["negative_slack"] == 1
    out = raw("--project", "demo", "path", str(m)).stdout
    assert f"#{gate} [decision] Approve [ready] — due 2026-10-25 · needed 2026-10-15 · slack -10d" in out
    assert f"(part of) #{vpc} VPC [ready] — due 2026-10-10 · late 3d" in out
    assert f"driving: #{gate} → #{rep} → #{cut} → #{m}" in out
    tg("done", str(gate))
    tg("date", str(vpc), "--due", "2026-10-14")
    data = tg("path", str(m))
    assert data["verdict"] == "on_track" and gate not in {h["from"] for h in data["hops"]}


def test_outlook_on_milestones_show_and_agenda(tg, raw):
    gate, ws, vpc, rep, cut, m = milestone_chain(tg)
    assert tg("show", str(m))["outlook"]["verdict"] == "at_risk"
    assert tg("show", str(cut))["outlook"] is None
    assert "outlook: at risk — 1 late upstream (#" in raw("--project", "demo", "show", str(m)).stdout
    agenda = tg("agenda")
    assert ids(agenda["at_risk"]) == [m] and agenda["at_risk"][0]["outlook"]["min_slack"] == -10
    empty = add(tg, "Lonely", "--type", "milestone", "--due", "2026-12-01")
    assert tg("show", str(empty))["outlook"]["verdict"] == "on_track"
    undated = add(tg, "Undated gate", "--type", "milestone", "--depends", str(add(tg, "x")))
    assert tg("show", str(undated))["outlook"]["verdict"] == "unknown"


def test_agenda_should_have_started(tg, raw):
    late = add(tg, "Late start", "--start", "2026-10-01", "--due", "2026-12-01")
    going = add(tg, "Going", "--start", "2026-10-01", "--due", "2026-12-01")
    tg("start", str(going))
    add(tg, "Future", "--start", "2026-11-01")
    assert ids(tg("agenda")["late_start"]) == [late]
    assert f"#{late} Late start — due 2026-12-01 · start 2026-10-01, still ready" in raw("--project", "demo", "agenda").stdout


def test_risk_type_threatens_without_blocking(tg, raw, fail):
    ws = add(tg, "Infra", "--meta", "lane=Infra")
    work = add(tg, "Build", "--parent", str(ws), "--due", "2026-11-01")
    m = add(tg, "Live", "--type", "milestone", "--due", "2026-11-15", "--depends", str(ws))
    r = tg("add", "Vendor may slip", "--type", "risk", "--parent", str(ws), "--blocks", str(work), "--due", "2026-10-10",
           "--meta", "owner=Priya", "likelihood=high", "impact=high", "mitigation=second vendor")
    assert r["meta"]["review"] == "2026-10-10" and r["start"] is None and r["lane"] == "Infra"
    assert r["late_days"] is None and r["derived_status"] == "ready"
    w = tg("show", str(work))
    assert w["derived_status"] == "ready" and w["threats"] == [r["id"]] and w["conflicts"] == []
    p = tg("show", str(ws))
    assert p["rollup"] == {"done": 0, "total": 1} and p["span"] == {"start": "2026-11-01", "end": "2026-11-01"}
    tg("done", str(work))
    assert tg("show", str(ws))["derived_status"] == "done" and tg("show", str(m))["derived_status"] == "done"
    tg("reopen", str(work))
    o = tg("show", str(m))["outlook"]
    assert o["open_risks"] == [r["id"]] and r["id"] not in {h["from"] for h in tg("path", str(m))["hops"]}
    assert r["id"] not in ids(tg("ready"))
    agenda = tg("agenda")
    assert ids(agenda["review_due"]) == [r["id"]] and r["id"] not in ids(agenda["late"])
    assert f"#{r['id']} [risk] Vendor may slip — review 2026-10-10 · Priya · high/high" in raw("--project", "demo", "agenda").stdout
    assert "threatened by: #" in raw("--project", "demo", "show", str(work)).stdout
    tg("add", "Unreviewed", "--type", "risk")
    assert len(tg("agenda")["missing_date"]) == 1
    fail("add", "child", "--parent", str(r["id"]))


def test_issue_type_blocks_and_can_come_from_a_risk(tg):
    r = add(tg, "Key person leaves", "--type", "risk", "--meta", "review=2026-11-01")
    work = add(tg, "Build", "--depends", str(r))
    assert tg("show", str(work))["derived_status"] == "ready"
    tg("edit", str(r), "--type", "issue", "--meta", "severity=high", "raised=2026-10-12", "due=2026-10-20")
    issue = tg("show", str(r))
    assert issue["type"] == "issue" and issue["due"] == "2026-10-20"
    assert tg("show", str(work))["derived_status"] == "blocked"
    assert ids(tg("ready")) == [r]


def test_agenda_conflicts_once_per_edge_with_both_people(tg, raw):
    infra = add(tg, "Infra", "--meta", "lane=Infra")
    runners = add(tg, "CI runners", "--parent", str(infra), "--due", "2026-10-25", "--meta", "owner=Raj")
    auth = add(tg, "Auth service", "--start", "2026-10-20", "--due", "2026-11-10", "--depends", str(runners), "--meta", "owner=Tom", "lane=App")
    pen = add(tg, "Pen test", "--type", "external", "--due", "2026-12-05", "--promised", "2026-12-10", "--meta", "party=SecureCo")
    data = tg("agenda")["conflicts"]
    assert [(c["kind"], c["from"]["id"], c["to"] and c["to"]["id"], c["gap"]) for c in data] == [
        ("dependency", runners, auth, -5), ("promised", pen, None, -5)]
    assert data[0]["from"]["person"] == "Raj" and data[0]["from"]["lane"] == "Infra" and data[0]["to"]["person"] == "Tom"
    out = raw("--project", "demo", "agenda").stdout
    assert f"#{runners} CI runners (Raj · Infra) → #{auth} Auth service (Tom · App): due 2026-10-25, needed 2026-10-20, gap -5d" in out
    assert f"#{pen} [external] Pen test (SecureCo): promised 2026-12-10, needed 2026-12-05, gap -5d" in out
    assert out.count("CI runners (Raj") == 1


def test_deps_cross_and_open(tg, raw):
    infra = add(tg, "Infra", "--meta", "lane=Infra", "team=Platform")
    a = add(tg, "VPC", "--parent", str(infra), "--due", "2026-10-24", "--meta", "owner=Priya")
    b = add(tg, "IAM", "--parent", str(infra), "--due", "2026-10-20", "--meta", "owner=Priya", "--depends", str(a))
    c = add(tg, "Replicate", "--start", "2026-10-15", "--meta", "owner=Mei", "lane=Data", "--depends", str(a))
    d = add(tg, "Done dep", "--meta", "owner=Mei", "lane=Data")
    e = add(tg, "Uses done", "--meta", "owner=Priya", "lane=Infra", "--depends", str(d))
    add(tg, "Threat", "--type", "risk", "--blocks", str(c))
    tg("done", str(d))
    rows = tg("deps")
    assert [(r["from"]["id"], r["to"]["id"], r["slack"]) for r in rows] == [(a, c, -9), (a, b, -4), (d, e, None)]
    assert [(r["from"]["id"], r["to"]["id"]) for r in tg("deps", "--cross", "lane")] == [(a, c), (d, e)]
    assert [(r["from"]["id"], r["to"]["id"]) for r in tg("deps", "--cross", "lane", "--open")] == [(a, c)]
    assert [(r["from"]["id"], r["to"]["id"]) for r in tg("deps", "--cross", "owner")] == [(a, c), (d, e)]
    assert [(r["from"]["id"], r["to"]["id"]) for r in tg("deps", "--cross", "team")] == [(a, c)]
    out = raw("--project", "demo", "deps", "--cross", "lane", "--open").stdout.strip()
    assert out == f"#{a} VPC [ready] (Priya · Infra) → #{c} Replicate [blocked] (Mei · Data) · slack -9d"


def report_fixture(tg):
    infra = add(tg, "Infra", "--meta", "lane=Infra")
    late = add(tg, "VPC", "--parent", str(infra), "--due", "2026-10-10", "--meta", "owner=Priya")
    iam = add(tg, "IAM", "--parent", str(infra), "--due", "2026-10-30", "--meta", "owner=Priya")
    tg("done", str(iam))
    data = add(tg, "Replicate", "--start", "2026-10-15", "--due", "2026-11-15", "--meta", "owner=Mei", "lane=Data", "--depends", str(late))
    calm = add(tg, "Docs", "--due", "2026-12-01", "--meta", "owner=Bo", "lane=Docs")
    m = add(tg, "Live", "--type", "milestone", "--due", "2026-12-15", "--depends", str(data), "--meta", "lane=Programme")
    gate = add(tg, "Approve | sign", "--type", "decision", "--due", "2026-10-20", "--meta", "decider=CISO", "lane=Security")
    undecided = add(tg, "Vendor", "--type", "decision", "--meta", "decider=CTO", "lane=Security")
    ext = add(tg, "Pen test", "--type", "external", "--due", "2026-12-05", "--promised", "2026-12-10", "--meta", "party=SecureCo", "lane=Security")
    risk = add(tg, "Capacity", "--type", "risk", "--due", "2026-11-01", "--blocks", str(data), "--meta", "owner=Priya", "likelihood=high", "impact=high", "lane=Data", "mitigation=second region")
    low = add(tg, "Minor", "--type", "risk", "--due", "2026-11-01", "--meta", "likelihood=low", "impact=low", "lane=Data")
    issue = add(tg, "Runners flaky", "--type", "issue", "--due", "2026-10-18", "--meta", "owner=Raj", "severity=high", "lane=App")
    return locals()


def test_report_rag_groups_and_asks(tg):
    f = report_fixture(tg)
    r = tg("report")
    assert r["scope"] == "demo" and r["date"] == "2026-10-13" and r["overall"] == "red"
    assert [(m["id"], m["rag"]) for m in r["milestones"]] == [(f["m"], "red")]
    groups = {g["name"]: g for g in r["groups"]}
    assert [g["name"] for g in r["groups"]] == ["App", "Infra", "Programme", "Data", "Security", "Docs"]
    assert groups["Infra"]["rag"] == "red" and groups["Infra"]["rollup"] == {"done": 1, "total": 2} and groups["Infra"]["late"] == 1
    assert f"#{f['late']} VPC late 3d" in groups["Infra"]["reasons"]
    assert groups["App"]["rag"] == "red" and groups["Data"]["rag"] == "amber" and groups["Docs"]["rag"] == "green"
    assert any("high/high risk open" in why for why in groups["Data"]["reasons"])
    assert groups["Security"]["rag"] == "amber" and groups["Programme"]["next"]["id"] == f["m"]
    assert ids(r["decisions"]) == [f["gate"], f["undecided"]]
    assert ids(r["externals"]) == [f["ext"]] and r["externals"][0]["promised"] == "2026-12-10"
    assert ids(r["risks"]) == [f["risk"], f["low"]] and r["risks"][0]["score"] == 9
    assert ids(tg("report", "--risks", "1")["risks"]) == [f["risk"]]
    assert ids(r["issues"]) == [f["issue"]]
    assert [(a["kind"], a["id"]) for a in r["asks"]] == [("resolve", f["issue"]), ("decide", f["gate"]), ("chase", f["ext"]), ("decide", f["undecided"])]
    assert r["changes"]["new"] == 12 and r["changes"]["completed"] == 1


def test_report_by_owner_and_text_and_markdown(tg, raw):
    f = report_fixture(tg)
    owners = {g["name"]: g["rag"] for g in tg("report", "--by", "owner")["groups"]}
    assert owners["Priya"] == "red" and owners["Bo"] == "green" and owners["CISO"] == "green" and owners["SecureCo"] == "amber"
    text = raw("--project", "demo", "report").stdout
    assert text.startswith("Status: demo — 2026-10-13 — overall RED\nSince 2026-10-06: 12 new · 1 completed")
    assert "  GREEN  Docs — 0/1 done · 0 late · 0 conflicts · next #" in text
    assert f"  - Chase #{f['ext']} Pen test (SecureCo): promised 2026-12-10 after needed 2026-12-05" in text
    md = raw("--project", "demo", "report", "--md").stdout
    assert md.startswith("# Status: demo, 2026-10-13\n\n**Overall: Red**")
    assert "## Workstreams" in md and "| RAG | Workstream | Progress | Late | Conflicts | Next | Why |" in md
    assert f"| {f['gate']} | Approve \\| sign | CISO | 2026-10-20 |" in md
    assert "## Asks" in md and f"- Resolve #{f['issue']} Runners flaky (Raj): severity high, due 2026-10-18" in md


def test_report_all_green(tg, raw):
    add(tg, "Docs", "--due", "2026-12-01", "--meta", "lane=Docs")
    r = tg("report")
    assert r["overall"] == "green" and r["asks"] == []
    assert raw("--project", "demo", "report").stdout.rstrip().endswith("Asks\n  none")


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_projects_portfolio_columns(tg, raw):
    late = add(tg, "VPC", "--due", "2026-10-10")
    m = add(tg, "Live", "--type", "milestone", "--due", "2026-12-01", "--depends", str(late))
    add(tg, "Later", "--type", "milestone", "--due", "2027-01-01")
    raw("--project", "calm", "add", "Docs", "--due", "2026-12-01")
    rows = {r["project"]: r for r in tg("projects")}
    demo = rows["demo"]
    assert demo["late"] == 1 and demo["conflicts"] == 0 and demo["at_risk"] == 1 and demo["rag"] == "red"
    assert demo["next_milestone"] == {"id": m, "title": "Live", "due": "2026-12-01"}
    assert rows["calm"]["rag"] == "green" and rows["calm"]["next_milestone"] is None
    out = raw("--project", "demo", "projects").stdout
    assert f"demo                 RED    total   3  done   0  ready   1  blocked   2 · 1 late · 0 conflicts · 1 at risk · next #{m} Live 2026-12-01" in out


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_cross_project_dependency_only_on_milestones(tg, raw, fail):
    gate = json.loads(raw("--project", "platform", "--json", "add", "Dev env live", "--type", "milestone", "--due", "2026-11-01").stdout)["id"]
    work = json.loads(raw("--project", "platform", "--json", "add", "Build env", "--blocks", str(gate), "--due", "2026-10-20").stdout)["id"]
    load_ = add(tg, "Load warehouse", "--start", "2026-10-25", "--depends", str(gate))
    assert tg("show", str(load_))["derived_status"] == "blocked"
    conflicts = tg("show", str(load_))["conflicts"]
    assert [c["from"] for c in conflicts] == [gate]
    assert "milestone" in fail("dep", "add", str(load_), str(work)).stderr
    assert "must stay a milestone" in fail("edit", str(gate), "--type", "task").stderr
    assert tg("show", str(gate))["type"] == "milestone"
    tg("--project", "platform", "done", str(work))
    assert tg("show", str(load_))["derived_status"] == "ready"
    rows = tg("deps", "--cross", "project", "--all-projects")
    assert [(r["from"]["id"], r["to"]["id"]) for r in rows] == [(gate, load_)]


@pytest.fixture
def loaded(tg):
    ws = tg("add", "Workstream", "--meta", "owner=ann", "estimate=999", "lane=dev")["id"]
    a = tg("add", "Build", "--parent", str(ws), "--start", "2026-10-19", "--due", "2026-10-30", "--meta", "owner=ann", "estimate=40")["id"]
    b = tg("add", "Fix", "--due", "2026-10-16", "--meta", "owner=ann", "estimate=12h", "lane=ops")["id"]
    late = tg("add", "Overdue", "--due", "2026-10-09", "--meta", "owner=bo", "estimate=10", "lane=ops")["id"]
    loose = tg("add", "Someday", "--meta", "owner=bo", "estimate=5")["id"]
    done = tg("add", "Finished", "--due", "2026-10-20", "--meta", "owner=ann", "estimate=50")["id"]
    tg("done", str(done))
    none = tg("add", "Unsized", "--due", "2026-10-20", "--meta", "owner=ann")["id"]
    far = tg("add", "Next year", "--start", "2027-01-04", "--due", "2027-01-08", "--meta", "owner=ann", "estimate=15")["id"]
    tg("add", "Ship", "--type", "milestone", "--due", "2026-10-30", "--meta", "estimate=8")
    tg("add", "Vendor", "--type", "external", "--due", "2026-10-30", "--meta", "party=Acme", "estimate=8")
    return {"build": a, "fix": b, "late": late, "loose": loose, "none": none, "far": far}


def test_load_spreads_estimates_over_working_days(tg, loaded):
    d = tg("load", "--weeks", "4")
    assert d["weeks"] == [{"start": "2026-10-12", "capacity": 24.0}, {"start": "2026-10-19", "capacity": 30}, {"start": "2026-10-26", "capacity": 30}, {"start": "2026-11-02", "capacity": 30}]
    rows = {g["name"]: g for g in d["groups"]}
    assert list(rows) == ["ann", "bo"]
    assert rows["ann"]["hours"] == [12.0, 20.0, 20.0, 0.0] and rows["ann"]["later"] == 15.0 and rows["ann"]["unscheduled"] == 0
    assert rows["bo"]["hours"] == [10.0, 0.0, 0.0, 0.0] and rows["bo"]["unscheduled"] == 5.0
    assert d["unestimated"] == [loaded["none"]] and d["over"] == []


def test_load_flags_over_committed_weeks(tg, raw, loaded):
    d = tg("load", "--weeks", "3", "--week-hours", "15", "--by", "lane")
    rows = {g["name"]: g for g in d["groups"]}
    assert list(rows) == ["dev", "ops", "Unassigned"] and rows["Unassigned"]["unscheduled"] == 5.0
    assert rows["dev"]["hours"] == [0.0, 20.0, 20.0] and rows["dev"]["over"] == [1, 2]
    assert rows["ops"]["hours"] == [22.0, 0.0, 0.0] and rows["ops"]["over"] == [0]
    ops = next(o for o in d["over"] if o["group"] == "ops")
    assert ops == {"group": "ops", "week": "2026-10-12", "hours": 22.0, "capacity": 12.0, "items": [
        {"id": loaded["fix"], "title": "Fix", "hours": 12.0, "overdue": False}, {"id": loaded["late"], "title": "Overdue", "hours": 10.0, "overdue": True}]}
    text = raw("--project", "demo", "load", "--weeks", "3", "--week-hours", "15", "--by", "lane").stdout
    assert "Load by lane · 15h a week · weeks starting 12 Oct" in text
    assert "ops w/c 12 Oct: 22h of 12h — #%d Fix 12h, #%d Overdue 10h (late)" % (loaded["fix"], loaded["late"]) in text
    assert "* 12 Oct counts only the working days left this week (12h)." in text
    assert "No estimate: 1 open items (#%d)" % loaded["none"] in text


def test_load_from_a_later_week(tg, loaded):
    d = tg("load", "--from", "+1w", "--weeks", "2")
    assert d["weeks"] == [{"start": "2026-10-19", "capacity": 30}, {"start": "2026-10-26", "capacity": 30}]
    assert {g["name"]: g["hours"] for g in d["groups"]}["ann"] == [20.0, 20.0]


def test_load_empty(raw):
    assert raw("--project", "demo", "load").stdout.strip() == "no open items with an estimate"


def task_state(db):
    with closing(sqlite3.connect(db)) as conn:
        return conn.execute("SELECT * FROM tasks ORDER BY id").fetchall(), conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]


@pytest.mark.sqlite_only("result ids are the numbers of the local results table; on GitHub they are comment ids")
def test_result_add_reads_each_body_source(tg, raw, tmp_path):
    t = add(tg, "A")
    first = tg("result", "add", str(t), "--status", "PASS", "--body", "from flag")
    assert first["body"] == "from flag" and first["task_id"] == t and first["id"] == 1
    note = tmp_path / "report.md"
    note.write_text("# Report\nnaïve café ✓\n", encoding="utf-8")
    tg("result", "add", str(t), "--status", "ISSUES", "--body-file", str(note))
    p = raw("--project", "demo", "--json", "result", "add", str(t), "--status", "BLOCKED", "--body-file", "-", input="from stdin\n")
    assert p.returncode == 0, p.stderr
    tg("result", "add", str(t), "--status", "DIED")
    rows = tg("result", "ls", str(t))
    assert [r["body"] for r in rows] == ["from flag", "# Report\nnaïve café ✓\n", "from stdin\n", ""]
    assert [r["status"] for r in rows] == ["PASS", "ISSUES", "BLOCKED", "DIED"]
    assert json.loads(p.stdout) == rows[2]
    assert set(rows[0]) == {"id", "task_id", "at", "status", "kind", "attempt", "author", "body", "summary", "key"}
    assert rows[0]["kind"] == "task" and rows[0]["attempt"] is None and rows[0]["author"] is None
    assert len(rows[0]["at"]) == 20 and rows[0]["at"].endswith("Z") and rows[0]["at"][10] == "T"


@pytest.mark.sqlite_only("result ids are the numbers of the local results table; on GitHub they are comment ids")
def test_result_add_options_and_output(tg, raw):
    t = add(tg, "A")
    row = tg("result", "add", str(t), "--status", "PASS", "--kind", "verify", "--attempt", "3", "--by", "worker 1", "--body", "ok")
    assert (row["kind"], row["attempt"], row["author"]) == ("verify", 3, "worker 1")
    text = raw("--project", "demo", "result", "add", str(t), "--status", "ISSUES", "--kind", "verify", "--attempt", "4")
    assert text.stdout.strip() == f"result #2 added to #{t} (verify ISSUES, attempt 4)"
    plain = raw("--project", "demo", "result", "add", str(t), "--status", "PASS")
    assert plain.stdout.strip() == f"result #3 added to #{t} (task PASS)"
    brief = json.loads(raw("--project", "demo", "--brief", "result", "add", str(t), "--status", "PASS", "--body", "long").stdout)
    assert "body" not in brief and brief["id"] == 4


def test_result_add_does_not_touch_the_task(tg, db):
    t = add(tg, "A", "--notes", "the spec", "--meta", "owner=x")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE tasks SET updated_at='2026-01-01T00:00:00Z'")
    before = task_state(db)
    changes = tg("changes", "--since", "30d")
    tg("result", "add", str(t), "--status", "PASS", "--body", "report")
    tg("result", "add", str(t), "--status", "ISSUES", "--attempt", "2")
    assert task_state(db) == before
    shown = tg("show", str(t))
    assert shown["notes"] == "the spec" and shown["meta"] == {"owner": "x"} and shown["status"] == "open"
    assert tg("changes", "--since", "30d") == changes


def test_result_add_rejects_bad_input(tg, fail, raw, tmp_path):
    t = add(tg, "A")
    fail("result", "add", "99", "--status", "PASS")
    for bad in ("two words", "PASS!", "", "a.b"):
        fail("result", "add", str(t), "--status", bad)
        fail("result", "add", str(t), "--status", "PASS", "--kind", bad)
    fail("result", "add", str(t), "--status", "PASS", "--body", "x", "--body-file", "-")
    fail("result", "add", str(t), "--status", "PASS", "--body", "", "--body-file", "-")
    fail("result", "add", str(t), "--status", "PASS", "--attempt", "0")
    fail("result", "add", str(t), "--status", "PASS", "--attempt", "-2")
    fail("result", "add", str(t), "--status", "PASS", "--body-file", str(tmp_path / "missing.md"))
    binary = tmp_path / "bad.bin"
    binary.write_bytes(b"\xff\xfe\x00")
    fail("result", "add", str(t), "--status", "PASS", "--body-file", str(binary))
    assert raw("--project", "demo", "result", "add", str(t)).returncode == 2
    assert tg("result", "ls", str(t)) == []
    ok = tg("result", "add", str(t), "--status", "needs-review_2", "--kind", "Verify-1")
    assert ok["status"] == "needs-review_2" and ok["kind"] == "Verify-1"


@pytest.fixture
def logged(tg):
    a, b = add(tg, "A"), add(tg, "B")
    log = [
        tg("result", "add", str(a), "--status", "ISSUES", "--attempt", "1", "--by", "w1", "--body", "a1")["id"],
        tg("result", "add", str(b), "--status", "PASS", "--kind", "verify", "--body", "b1")["id"],
        tg("result", "add", str(a), "--status", "PASS", "--attempt", "2", "--body", "a2")["id"],
        tg("result", "add", str(a), "--status", "PASS", "--kind", "verify", "--attempt", "2", "--body", "a3")["id"],
    ]
    return a, b, log


def test_result_summary_round_trips_with_the_body_on_every_backend(tg, raw, tmp_path):
    t = add(tg, "A")
    body = "Status: PASS\nRan: `make test`\n```\ncode\n```\n</details>\nlast  "
    row = tg("result", "add", str(t), "--status", "PASS", "--summary", "PASS - two lines\nsecond", "--body", body)
    assert row["summary"] == "PASS - two lines\nsecond" and row["body"] == body
    note = tmp_path / "summary.md"
    note.write_text("from file\n\n", encoding="utf-8")
    tg("result", "add", str(t), "--status", "ISSUES", "--summary-file", str(note), "--body", "b2")
    tg("result", "add", str(t), "--status", "DIED", "--body", "plain")
    rows = tg("result", "ls", str(t))
    assert [(r["body"], r["summary"]) for r in rows] == [(body, "PASS - two lines\nsecond"), ("b2", "from file"), ("plain", "")]
    shown = tg("show", str(t))["results"]
    assert [r["summary"] for r in shown] == ["PASS - two lines\nsecond", "from file", ""] and all("body" not in r for r in shown)
    assert [r["summary"] for r in tg("--brief", "result", "ls", str(t))] == ["PASS - two lines\nsecond", "from file", ""]
    text = raw("--project", "demo", "result", "ls", str(t)).stdout
    assert "    summary: PASS - two lines\n             second\n    Status: PASS" in text
    assert "      summary: from file" in raw("--project", "demo", "show", str(t)).stdout


def test_result_summary_options_are_checked(fail, tg, tmp_path):
    t = add(tg, "A")
    fail("result", "add", str(t), "--status", "PASS", "--summary", "x", "--summary-file", "-")
    fail("result", "add", str(t), "--status", "PASS", "--body-file", "-", "--summary-file", "-")
    fail("result", "add", str(t), "--status", "PASS", "--summary-file", str(tmp_path / "missing.md"))
    assert tg("result", "ls", str(t)) == []


def test_a_summary_over_the_limit_is_refused(fail, tg):
    t = add(tg, "A")
    fail("result", "add", str(t), "--status", "PASS", "--summary", "x" * 2001)
    tg("result", "add", str(t), "--status", "PASS", "--summary", "x" * 2000)
    assert len(tg("result", "ls", str(t))[0]["summary"]) == 2000


def test_a_long_body_with_a_summary_reads_back_exact_on_every_backend(tg, raw, tmp_path):
    t = add(tg, "A")
    body = "line\n" * 120_000
    big = tmp_path / "big.txt"
    big.write_text(body, encoding="utf-8")
    tg("result", "add", str(t), "--status", "PASS", "--summary", "long one", "--body-file", str(big))
    [row] = tg("result", "ls", str(t))
    assert row["body"] == body and row["summary"] == "long one"


def test_result_ls_order_and_filters(tg, logged):
    a, b, log = logged
    assert ids(tg("result", "ls", str(a))) == [log[0], log[2], log[3]]
    assert ids(tg("result", "ls", str(b))) == [log[1]]
    assert ids(tg("result", "ls", str(a), "--kind", "verify")) == [log[3]]
    assert ids(tg("result", "ls", str(a), "--attempt", "2")) == [log[2], log[3]]
    assert ids(tg("result", "ls", str(a), "--status", "PASS")) == [log[2], log[3]]
    assert ids(tg("result", "ls", str(a), "--status", "pass")) == []
    assert ids(tg("result", "ls", str(a), "--status", "PASS", "--attempt", "2", "--kind", "task")) == [log[2]]
    assert ids(tg("result", "ls", str(a), "--latest")) == [log[3]]
    assert ids(tg("result", "ls", str(a), "--latest", "--kind", "task")) == [log[2]]
    assert ids(tg("result", "ls", str(a), "--latest", "--status", "ISSUES")) == [log[0]]


def test_local_result_kinds_read_back_in_order_with_the_others(tg, raw):
    # On --backend=github-fake, ack and steer are local result kinds (conftest); the local store keeps every row.
    a = add(tg, "A")
    rows = [
        tg("result", "add", str(a), "--status", "OPEN", "--kind", "revise", "--attempt", "1", "--body", "r"),
        tg("result", "add", str(a), "--status", "SENT", "--kind", "steer", "--attempt", "1", "--by", "manager", "--body", "s"),
        tg("result", "add", str(a), "--status", "SEEN", "--kind", "ack", "--attempt", "1", "--by", "w", "--body", "k"),
        tg("result", "add", str(a), "--status", "PASS", "--attempt", "1", "--by", "w", "--body", "report"),
    ]
    assert len({r["id"] for r in rows}) == 4
    listed = tg("result", "ls", str(a))
    assert [(r["kind"], r["body"]) for r in listed] == [("revise", "r"), ("steer", "s"), ("ack", "k"), ("task", "report")]
    assert ids(listed) == ids(rows)
    assert [r["kind"] for r in tg("--fresh", "result", "ls", str(a))] == ["revise", "steer", "ack", "task"]
    assert ids(tg("result", "ls", str(a), "--kind", "ack")) == [rows[2]["id"]]
    assert ids(tg("result", "ls", str(a), "--latest")) == [rows[3]["id"]]
    assert [r["id"] for r in tg("show", str(a))["results"]] == ids(rows)
    text = raw("--project", "demo", "result", "add", str(a), "--status", "SEEN", "--kind", "ack").stdout.strip()
    assert re.fullmatch(rf"result #\d+ added to #{a} \(ack SEEN\)", text)
    if os.environ.get("FAKE_GH_STATE"):
        state = json.loads(Path(os.environ["FAKE_GH_STATE"]).read_text())
        posted = [c["body"] for c in state["comments"].values() if c["issue"] == a]
        assert len(posted) == 2 and '"kind":"revise"' in posted[0] and '"kind":"task"' in posted[1]


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_result_ls_without_id_covers_the_project(tg, raw, logged):
    a, b, log = logged
    rows = tg("result", "ls")
    assert ids(rows) == log
    assert [(r["task_id"], r["project"], r["title"]) for r in rows] == [(a, "demo", "A"), (b, "demo", "B"), (a, "demo", "A"), (a, "demo", "A")]
    assert ids(tg("result", "ls", "--latest")) == [log[1], log[3]]
    assert ids(tg("result", "ls", "--kind", "verify")) == [log[1], log[3]]
    elsewhere = json.loads(raw("--project", "other", "--json", "add", "Far").stdout)["id"]
    far = json.loads(raw("--project", "other", "--json", "result", "add", str(elsewhere), "--status", "DIED").stdout)["id"]
    assert ids(tg("result", "ls")) == log
    assert ids(json.loads(raw("--project", "other", "--json", "result", "ls").stdout)) == [far]
    both = tg("result", "ls", "--all-projects")
    assert ids(both) == [*log, far] and both[-1]["project"] == "other" and both[-1]["title"] == "Far"
    assert ids(tg("result", "ls", str(elsewhere))) == [far]
    assert ids(tg("result", "ls", "--all-projects", "--latest")) == [log[1], log[3], far]


def test_result_ls_human_and_brief(tg, raw, logged, fail):
    a, b, log = logged
    text = raw("--project", "demo", "result", "ls", str(a), "--attempt", "1").stdout.splitlines()
    assert len(text) == 2
    assert re.match(rf"#{log[0]} #{a} \d{{4}}-\d\d-\d\dT", text[0]) and text[0].endswith(" task ISSUES attempt 1 by w1")
    assert text[1] == "    a1"
    multi = raw("--project", "demo", "result", "add", str(b), "--status", "PASS", "--body", "one\n\ntwo")
    assert multi.returncode == 0
    last = raw("--project", "demo", "result", "ls", str(b), "--latest").stdout.splitlines()
    assert last[1:] == ["    one", "    ", "    two"]
    assert raw("--project", "demo", "result", "ls", str(b), "--kind", "none").stdout.strip() == "(no results)"
    assert raw("--project", "demo", "--json", "result", "ls", str(b), "--kind", "none").stdout.strip() == "[]"
    brief = json.loads(raw("--project", "demo", "--brief", "result", "ls").stdout)
    assert ids(brief)[:4] == log and all("body" not in r for r in brief) and brief[0]["title"] == "A"
    fail("result", "ls", "99")


def test_show_lists_results_without_bodies(tg, raw, logged):
    a, b, log = logged
    shown = tg("show", str(a))
    assert ids(shown["results"]) == [log[0], log[2], log[3]]
    assert all("body" not in r for r in shown["results"]) and shown["results"][0]["author"] == "w1"
    assert tg("show", str(b))["results"][0]["kind"] == "verify"
    text = raw("--project", "demo", "show", str(a)).stdout
    head, _, tail = text.partition("results:\n")
    assert head.rstrip().endswith("blocks:")
    rows = tail.splitlines()
    assert len(rows) == 3 and re.match(rf"  #{log[0]} \d{{4}}-\d\d-\d\dT", rows[0]) and rows[0].endswith("task ISSUES attempt 1 by w1")
    assert rows[2].endswith("verify PASS attempt 2") and "a3" not in text
    quiet = add(tg, "Quiet")
    assert tg("show", str(quiet))["results"] == []
    assert "results:" not in raw("--project", "demo", "show", str(quiet)).stdout


def test_rm_removes_results(tg, db, logged):
    a, b, log = logged
    tg("rm", str(a))
    with closing(sqlite3.connect(db)) as conn:
        assert [r[0] for r in conn.execute("SELECT id FROM results")] == [log[1]]
    assert ids(tg("result", "ls", "--all-projects")) == [log[1]]


def test_rm_recursive_removes_results_below(tg, db):
    parent = add(tg, "P")
    kid = add(tg, "K", "--parent", str(parent))
    keep = add(tg, "Keep")
    for task in (parent, kid, keep):
        tg("result", "add", str(task), "--status", "PASS")
    tg("rm", str(parent), "--recursive")
    with closing(sqlite3.connect(db)) as conn:
        assert [r[0] for r in conn.execute("SELECT task_id FROM results")] == [keep]


@pytest.mark.sqlite_only("uses a second project in the same store, or --all-projects across projects; a GitHub store holds one project")
def test_export_includes_results(tg, raw, logged, tmp_path):
    a, b, log = logged
    raw("--project", "other", "--json", "add", "elsewhere")
    raw("--project", "other", "--json", "result", "add", "3", "--status", "DIED")
    data = json.loads(raw("--project", "demo", "export").stdout)
    assert ids(data["results"]) == log
    assert data["results"][0] == {"id": log[0], "task_id": a, "at": data["results"][0]["at"], "status": "ISSUES", "kind": "task", "attempt": 1, "author": "w1", "body": "a1", "summary": "", "key": None}
    assert len(json.loads(raw("--project", "demo", "export", "--all-projects").stdout)["results"]) == 5
    out = tmp_path / "backup.json"
    tg("export", "--out", str(out))
    assert ids(json.loads(out.read_text())["results"]) == log


@pytest.mark.sqlite_only("builds an old SQLite database file by hand")
def test_results_table_is_added_to_an_old_database(db, raw, tg):
    old = sqlite3.connect(db)
    old.executescript(
        """
        CREATE TABLE tasks (
          id INTEGER PRIMARY KEY,
          project TEXT NOT NULL,
          title TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','done')),
          notes TEXT NOT NULL DEFAULT '',
          meta TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta)),
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          done_at TEXT,
          parent_id INTEGER REFERENCES tasks(id)
        );
        CREATE TABLE deps (
          task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
          depends_on INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
          PRIMARY KEY (task_id, depends_on)
        );
        INSERT INTO tasks (id, project, title, created_at, updated_at) VALUES (1, 'demo', 'Legacy', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z');
        """
    )
    old.commit()
    old.close()
    assert "results" not in {r[0] for r in sqlite3.connect(db).execute("SELECT name FROM sqlite_master")}
    assert tg("result", "ls") == []
    row = tg("result", "add", "1", "--status", "PASS", "--body", "late")
    assert row["id"] == 1
    assert [r["body"] for r in tg("result", "ls", "1")] == ["late"]
    cols = [r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(results)")]
    assert cols == ["id", "task_id", "at", "status", "kind", "attempt", "author", "body", "summary", "key"]


def test_concurrent_writers_all_land(tg, raw, db):
    t = add(tg, "A")
    count = 12

    def write(n):
        return raw("--project", "demo", "--json", "result", "add", str(t), "--status", "PASS", "--attempt", str(n + 1), "--body", f"writer {n}")

    with ThreadPoolExecutor(max_workers=count) as pool:
        done = list(pool.map(write, range(count)))
    assert [p.returncode for p in done] == [0] * count, [p.stderr for p in done]
    rows = tg("result", "ls", str(t))
    assert len(rows) == count and len({r["id"] for r in rows}) == count
    assert sorted(r["attempt"] for r in rows) == list(range(1, count + 1))
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM results").fetchone()[0] == count


# -- priority: P0 to P3, none by default

def text(raw, *args):
    p = raw("--project", "demo", *args)
    assert p.returncode == 0, p.stderr
    return p.stdout.splitlines()


def test_priority_default_is_none_and_json_has_the_key(tg):
    t = tg("add", "plain")
    assert t["priority"] is None and "priority" not in t["meta"]
    assert tg("show", str(t["id"]))["priority"] is None
    assert [x["priority"] for x in tg("ls")] == [None] and [x["priority"] for x in tg("ls", "--brief")] == [None]


def test_priority_add_edit_and_no_priority(tg):
    a = tg("add", "A", "--priority", "P2")
    assert a["priority"] == "P2" and a["meta"] == {"priority": "P2"}
    assert tg("show", str(a["id"]))["priority"] == "P2"
    e = tg("edit", str(a["id"]), "--priority", "P0")
    assert e["priority"] == "P0" and e["meta"] == {"priority": "P0"}
    e = tg("edit", str(a["id"]), "--title", "A2")
    assert e["priority"] == "P0"  # an edit of something else keeps it
    e = tg("edit", str(a["id"]), "--no-priority")
    assert e["priority"] is None and e["meta"] == {}
    e = tg("edit", str(a["id"]), "--priority", "P3")
    assert tg("edit", str(a["id"]), "--unset-meta", "priority")["priority"] is None and e["priority"] == "P3"
    typed = tg("add", "M", "--type", "milestone", "--meta", "date=2026-12-01", "--priority", "P1")
    assert typed["priority"] == "P1" and typed["type"] == "milestone"


@pytest.mark.parametrize("value", ["P4", "p1", "high", "1", "none", ""])
def test_priority_refuses_any_other_value(tg, raw, fail, value):
    a = add(tg, "A")
    for args in (("add", "B", "--priority", value), ("edit", str(a), "--priority", value)):
        p = fail(*args)
        assert p.stderr.strip() == "error: priority must be P0, P1, P2 or P3"
    assert ids(tg("ls")) == [a] and tg("show", str(a))["priority"] is None


def test_priority_meta_is_refused_with_a_pointer(tg, fail):
    a = add(tg, "A")
    for args in (("add", "B", "--meta", "priority=P1"), ("edit", str(a), "--meta", "priority=P1")):
        assert "--priority" in fail(*args).stderr
    assert ids(tg("ls")) == [a]
    assert "--no-priority" in fail("edit", str(a), "--meta", "priority=P1").stderr
    assert "cannot be combined" in fail("edit", str(a), "--priority", "P1", "--no-priority").stderr
    assert tg("show", str(a))["priority"] is None


def test_ls_filters_by_priority(tg, fail):
    p0 = add(tg, "p0", "--priority", "P0")
    p1 = add(tg, "p1", "--priority", "P1")
    none = add(tg, "none")
    p1b = add(tg, "p1b", "--priority", "P1")
    assert ids(tg("ls", "--priority", "P1")) == [p1, p1b]
    assert ids(tg("ls", "--priority", "P0", "P1")) == [p0, p1, p1b]
    assert ids(tg("ls", "--priority", "P0", "--priority", "none")) == [p0, none]
    assert ids(tg("ls", "--priority", "none")) == [none]
    assert ids(tg("ls", "--priority", "P3")) == []
    assert ids(tg("ls", "--priority", "P1", "--brief")) == [p1, p1b]
    assert "priority must be P0, P1, P2, P3 or none" in fail("ls", "--priority", "P9").stderr


def test_ls_sort_priority_is_rank_then_due_then_id(tg):
    a = add(tg, "none, early", "--due", "2026-10-01")
    b = add(tg, "P2", "--priority", "P2", "--due", "2026-11-01")
    c = add(tg, "P0 late", "--priority", "P0", "--due", "2026-12-01")
    d = add(tg, "P0 early", "--priority", "P0", "--due", "2026-11-05")
    e = add(tg, "P0 no due", "--priority", "P0")
    f = add(tg, "P3", "--priority", "P3")
    g = add(tg, "P2 same due", "--priority", "P2", "--due", "2026-11-01")
    h = add(tg, "P1", "--priority", "P1")
    i = add(tg, "none")
    assert ids(tg("ls", "--sort", "priority")) == [d, c, e, h, b, g, f, a, i]
    assert ids(tg("ls")) == [a, b, c, d, e, f, g, h, i]  # the default order does not change
    assert ids(tg("ls", "--sort", "due"))[:2] == [a, b]


def test_ready_order_is_rank_then_id_and_unchanged_without_priorities(tg):
    a, b, c, d = (add(tg, name) for name in "ABCD")
    assert ids(tg("ready")) == [a, b, c, d]
    tg("edit", str(c), "--priority", "P1")
    tg("edit", str(d), "--priority", "P0")
    assert ids(tg("ready")) == [d, c, a, b]
    tg("edit", str(b), "--priority", "P1")
    assert ids(tg("ready")) == [d, b, c, a]
    assert ids(tg("ls", "--status", "ready")) == [a, b, c, d]  # only ready and ls --sort priority rank
    blocked = add(tg, "behind", "--priority", "P0", "--depends", str(a))
    assert blocked not in ids(tg("ready"))


def test_priority_in_text_output(tg, raw):
    a = add(tg, "A")
    assert text(raw, "ls") == ["   1  ready       A"]  # no priority anywhere: no column, the output is what it was
    b = add(tg, "B", "--priority", "P1", "--due", "2026-12-01", "--meta", "owner=ann")
    assert text(raw, "ls") == ["   1  ready          A", "   2  ready       P1 B — due 2026-12-01 · ann"]  # the column lines the titles up
    assert text(raw, "ready") == ["   2  ready       P1 B — due 2026-12-01 · ann", "   1  ready          A"]
    assert text(raw, "ls", "--priority", "none") == ["   1  ready       A"]
    assert "priority: P1" in text(raw, "show", str(b))
    assert not any(l.startswith("priority") for l in text(raw, "show", str(a)))
    assert f"  #{b} B — due 2026-12-01 · P1 · ann" in text(raw, "agenda", "--within", "90")


def test_priority_is_exported_through_meta_and_journaled(tg, raw, db):
    a = add(tg, "A", "--priority", "P1")
    b = add(tg, "B")
    tg("edit", str(b), "--priority", "P2")
    tg("edit", str(b), "--priority", "P0")
    tg("edit", str(b), "--no-priority")
    tasks = {t["id"]: t for t in json.loads(raw("--project", "demo", "export").stdout)["tasks"]}
    assert tasks[a]["meta"] == {"priority": "P1"} and tasks[b]["meta"] == {}
    assert [e for e in events(db) if e[1] == "priority"] == [(b, "priority", None, "P2"), (b, "priority", "P2", "P0"), (b, "priority", "P0", None)]
    assert not any(e[1] == "meta.priority" for e in events(db))


def test_changes_lists_a_priority_change(tg, raw, db):
    a = add(tg, "A")
    b = add(tg, "B", "--priority", "P2")
    age_events(db)
    tg("edit", str(a), "--priority", "P1")
    tg("edit", str(b), "--priority", "P0")
    data = tg("changes", "--since", "2026-10-01")
    changes = {r["id"]: r["changes"] for r in data["rescoped"]}
    assert changes == {a: [{"field": "priority", "from": None, "to": "P1"}], b: [{"field": "priority", "from": "P2", "to": "P0"}]}
    out = "\n".join(text(raw, "changes", "--since", "2026-10-01"))
    assert f"#{a} A — priority - → P1" in out and f"#{b} B — priority P2 → P0" in out
    assert [r["priority"] for r in data["rescoped"]] == ["P1", "P0"]


def test_priority_reaches_the_graph_payload(tg, tmp_path):
    a = add(tg, "A", "--priority", "P0")
    b = add(tg, "B")
    out = tmp_path / "g.html"
    tg("graph", "--no-open", "--out", str(out))
    html = out.read_text()
    assert '"priority": "P0"' in html and '"priority": null' in html


def test_gate_set_update_clear(tg, fail):
    a = add(tg, "A")
    g = tg("gate", str(a), "release", "--label", "Review by legal", "--ref", "https://example.com/review/7")["meta"]["gates"]
    assert set(g) == {"release"} and g["release"]["label"] == "Review by legal" and g["release"]["ref"] == "https://example.com/review/7" and g["release"]["since"]
    since = g["release"]["since"]
    g = tg("gate", str(a), "release", "--label", "Review by finance")["meta"]["gates"]
    assert g["release"] == {"label": "Review by finance", "ref": "https://example.com/review/7", "since": since}
    fail("gate", str(a), "release", "--clear", "--label", "x")
    cleared = tg("gate", str(a), "release", "--clear")
    assert "gates" not in cleared["meta"] and cleared["cleared"] is True
    assert "gates" not in tg("show", str(a))["meta"]


def test_two_gates_on_one_task(tg):
    a = add(tg, "A", "--meta", "owner=x")
    tg("gate", str(a), "release", "--label", "Review by legal")
    tg("gate", str(a), "review", "--label", "legal review")
    meta = tg("show", str(a))["meta"]
    assert set(meta["gates"]) == {"release", "review"} and meta["owner"] == "x"
    assert set(tg("gate", str(a), "release", "--clear")["meta"]["gates"]) == {"review"}


def test_done_with_open_gate_warns_and_completes(tg, raw):
    a = add(tg, "A")
    tg("gate", str(a), "release", "--label", "Review by legal")
    p = raw("--project", "demo", "--json", "done", str(a))
    assert p.returncode == 0 and f"warning: #{a} has open gates: Review by legal" in p.stderr
    done = json.loads(p.stdout)
    assert done["status"] == "done" and done["warnings"] == [f"#{a} has open gates: Review by legal"]


def test_done_refuses_open_gate_in_strict_mode(tg, fail, monkeypatch):
    a = add(tg, "A")
    tg("gate", str(a), "release", "--label", "Review by legal")
    assert "open gates: Review by legal" in fail("done", str(a), "--require-gates").stderr
    monkeypatch.setenv("TASKGRAPH_GATES", "refuse")
    assert "open gates" in fail("done", str(a)).stderr
    assert tg("show", str(a))["status"] == "open"
    monkeypatch.delenv("TASKGRAPH_GATES")
    tg("gate", str(a), "release", "--clear")
    assert tg("done", str(a), "--require-gates")["status"] == "done"


def test_gates_leave_status_and_ready_alone(tg):
    a = add(tg, "A")
    tg("gate", str(a), "release", "--label", "Review by legal")
    assert tg("show", str(a))["derived_status"] == "ready"
    assert [t["id"] for t in tg("ready")] == [a]


def test_ls_gated_and_show_display(tg, raw):
    a = add(tg, "A")
    b = add(tg, "B")
    tg("gate", str(a), "release", "--label", "Review by legal", "--ref", "https://example.com/review/7")
    assert [t["id"] for t in tg("ls", "--gated")] == [a]
    assert [t["id"] for t in tg("ls")] == [a, b]
    rows = text(raw, "ls")
    assert "(waiting: Review by legal)" in rows[0] and "waiting" not in rows[1]
    shown = "\n".join(text(raw, "show", str(a)))
    assert "waiting: Review by legal (https://example.com/review/7)" in shown
    assert text(raw, "ls", "--gated")[0].startswith(f"{a:>4}")


def test_gates_reach_the_graph_payload(tg, tmp_path):
    a = add(tg, "A")
    tg("gate", str(a), "release", "--label", "Review by legal", "--ref", "https://example.com/review/7")
    out = tmp_path / "g.html"
    tg("graph", "--no-open", "--out", str(out))
    html = out.read_text()
    start = html.index('{"nodes"')
    payload, _ = json.JSONDecoder().raw_decode(html[start:])
    node = next(n for n in payload["nodes"] if n["id"] == a)
    assert node["meta"]["gates"]["release"]["label"] == "Review by legal" and node["meta"]["gates"]["release"]["ref"] == "https://example.com/review/7"


def test_gate_clear_is_idempotent(tg, raw, db):
    a = add(tg, "A")
    tg("gate", str(a), "release", "--label", "Review by legal")
    assert tg("gate", str(a), "release", "--clear")["cleared"] is True
    again = tg("gate", str(a), "release", "--clear")
    assert again["cleared"] is False and "gates" not in again["meta"]
    p = raw("--project", "demo", "gate", str(a), "release", "--clear")
    assert p.returncode == 0 and p.stdout.strip() == f"#{a} gate release not set"
    assert sum(1 for _, f, _, _ in events(db) if f == "meta.gates") == 2


def test_gate_set_to_the_same_value_writes_nothing(tg, db):
    a = add(tg, "A")
    first = tg("gate", str(a), "release", "--label", "Review by legal", "--ref", "https://example.com/review/7")
    n = len(events(db))
    again = tg("gate", str(a), "release", "--label", "Review by legal", "--ref", "https://example.com/review/7")
    assert again["updated_at"] == first["updated_at"] and again["meta"] == first["meta"]
    assert tg("gate", str(a), "release", "--label", "Review by legal")["updated_at"] == first["updated_at"]
    assert len(events(db)) == n


def test_gate_no_ref_clears_the_ref(tg, fail):
    a = add(tg, "A")
    tg("gate", str(a), "release", "--label", "Review by legal", "--ref", "https://example.com/review/7")
    g = tg("gate", str(a), "release", "--no-ref")["meta"]["gates"]["release"]
    assert g["ref"] is None and g["label"] == "Review by legal"
    fail("gate", str(a), "release", "--ref", "https://x", "--no-ref")
    fail("gate", str(a), "release", "--clear", "--no-ref")


def test_edit_meta_refuses_gates_but_unset_works(tg, fail):
    a = add(tg, "A")
    assert "tg gate" in fail("edit", str(a), "--meta", "gates={}").stderr
    assert "tg gate" in fail("add", "B", "--meta", "gates={}").stderr
    tg("gate", str(a), "release", "--label", "Review by legal")
    assert "gates" not in tg("edit", str(a), "--unset-meta", "gates")["meta"]


def test_gate_refused_on_summary_and_milestone(tg, fail):
    p = add(tg, "P")
    add(tg, "C", "--parent", str(p))
    m = add(tg, "M", "--type", "milestone", "--meta", "date=2026-12-01")
    assert "summary" in fail("gate", str(p), "release", "--label", "x").stderr
    assert "milestone" in fail("gate", str(m), "release", "--label", "x").stderr
    assert "gates" not in tg("show", str(p))["meta"]


def test_export_keeps_gates(tg, raw):
    a = add(tg, "A")
    tg("gate", str(a), "release", "--label", "Review by legal", "--ref", "https://example.com/review/7")
    exported = json.loads(raw("--project", "demo", "export").stdout)["tasks"][0]["meta"]["gates"]
    assert exported == tg("show", str(a))["meta"]["gates"] and exported["release"]["ref"] == "https://example.com/review/7"


@pytest.mark.sqlite_only("the test holds the SQLite lock itself")
def test_done_strict_sees_a_gate_set_while_it_waits(tg, db):
    # the strict check runs again inside the write lock
    a = add(tg, "A")
    with closing(sqlite3.connect(db, timeout=30)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        p = subprocess.Popen([sys.executable, str(SCRIPT), "--db", str(db), "--project", "demo", "--json", "done", str(a), "--require-gates"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(1.5)  # the child has read the task without a gate and now waits for the lock
        meta = json.dumps({"gates": {"release": {"label": "Review by legal", "ref": None, "since": "2026-10-13T00:00:00Z"}}})
        conn.execute("UPDATE tasks SET meta=? WHERE id=?", (meta, a))
        conn.commit()
        err = p.communicate()[1]
    assert p.returncode == 1 and "open gates: Review by legal" in err
    assert tg("show", str(a))["status"] == "open"


GATE_WORKERS = 4
GATE_TASKS = 8


@pytest.mark.sqlite_only("processes share one SQLite file")
def test_concurrent_gates_and_meta_edits_lose_nothing(tg, raw, db):
    ids_ = [add(tg, f"T{i}") for i in range(GATE_TASKS)]
    script = ("import subprocess, sys\n"
              "me, db, script, *ids = sys.argv[1:]\n"
              "for i in ids:\n"
              "    for args in (['gate', i, 'g' + me, '--label', 'L' + me], ['edit', i, '--meta', 'k' + me + '=1']):\n"
              "        p = subprocess.run([sys.executable, script, '--db', db, '--project', 'demo', *args], capture_output=True, text=True)\n"
              "        assert p.returncode == 0, p.stderr\n")
    procs = [subprocess.Popen([sys.executable, "-c", script, str(w), str(db), str(SCRIPT), *map(str, ids_)]) for w in range(GATE_WORKERS)]
    assert [p.wait() for p in procs] == [0] * GATE_WORKERS
    for t in tg("ls"):
        assert set(t["meta"]["gates"]) == {f"g{w}" for w in range(GATE_WORKERS)}, t
        assert {k for k in t["meta"] if k.startswith("k")} == {f"k{w}" for w in range(GATE_WORKERS)}, t


def test_gate_set_and_clear_show_in_changes(tg, raw, db):
    a = add(tg, "A")
    age_events(db)
    tg("gate", str(a), "release", "--label", "Review by legal")
    data = tg("changes", "--since", "2026-10-01")
    assert [c["field"] for r in data["gated"] for c in r["changes"]] == ["meta.gates"] and data["rescoped"] == []
    assert f"#{a} A — gates +release" in "\n".join(text(raw, "changes", "--since", "2026-10-01"))
    assert "Re-scoped" not in "\n".join(text(raw, "changes", "--since", "2026-10-01"))
    assert tg("report", "--since", "2026-10-01")["changes"]["rescoped"] == 0
    tg("gate", str(a), "release", "--clear")
    gates = [(o, n) for _, f, o, n in events(db) if f == "meta.gates"]
    assert len(gates) == 2 and gates[0][0] is None and gates[1][1] is None


def test_done_twice_keeps_updated_at(tg):
    a = add(tg, "A")
    first = tg("done", str(a))
    again = tg("done", str(a))
    assert again["updated_at"] == first["updated_at"] and again["done_at"] == first["done_at"]


def github_issue(number):
    # the fake GitHub issue behind task `number`; None on the SQLite backend
    path = os.environ.get("FAKE_GH_STATE")
    return Fake(path).state()["issues"][str(number)] if path else None


def milestone(tg, title, *deps):
    return tg("add", title, "--type", "milestone", *(["--depends", *map(str, deps)] if deps else []))["id"]


def test_done_on_last_dependency_settles_milestone(tg, raw):
    a, b = add(tg, "A"), add(tg, "B")
    m = milestone(tg, "M", a, b)
    p = raw("--project", "demo", "done", str(a))
    assert p.stdout.strip() == f"#{a} done" and p.stderr == ""
    assert tg("show", str(m))["status"] != "done"
    p = raw("--project", "demo", "done", str(b))
    assert p.stdout.splitlines() == [f"#{b} done", f"settled #{m} done (milestone: M)"]
    shown = tg("show", str(m))
    assert shown["status"] == "done" and shown["done_at"]
    results = tg("result", "ls", str(m))
    assert [r["kind"] for r in results] == ["settle"]
    assert f"#{a} A" in results[0]["body"] and f"#{b} B" in results[0]["body"]
    issue = github_issue(m)
    if issue:
        assert issue["state"] == "closed"


def test_settle_json_output_stays_one_document(raw):
    raw("--project", "demo", "add", "A")
    raw("--project", "demo", "add", "M", "--type", "milestone", "--depends", "1")
    p = raw("--project", "demo", "--json", "done", "1")
    assert json.loads(p.stdout)["id"] == 1
    assert p.stderr.strip() == "settled #2 done (milestone: M)"


def test_milestone_chain_settles_fully(tg):
    a = add(tg, "A")
    m1 = milestone(tg, "M1", a)
    m2 = milestone(tg, "M2", m1)
    tg("done", str(a))
    for i in (m1, m2):
        assert tg("show", str(i))["status"] == "done"
    assert tg("settle") == []


def test_new_open_dependency_reopens_settled_milestone(tg, raw):
    a = add(tg, "A")
    m = milestone(tg, "M", a)
    tg("done", str(a))
    assert tg("show", str(m))["status"] == "done"
    b = add(tg, "B")
    p = raw("--project", "demo", "dep", "add", str(m), str(b))
    assert f"settled #{m} reopened" in p.stdout
    shown = tg("show", str(m))
    assert shown["status"] == "open" and shown["done_at"] is None and shown["derived_status"] == "blocked"
    issue = github_issue(m)
    if issue:
        assert issue["state"] == "open"


def test_summary_settles_from_children(tg):
    p = add(tg, "P")
    a = add(tg, "A", "--parent", str(p))
    b = add(tg, "B", "--parent", str(p))
    tg("done", str(a))
    assert tg("show", str(p))["status"] != "done"
    tg("done", str(b))
    assert tg("show", str(p))["status"] == "done"
    assert "all children are done" in tg("result", "ls", str(p))[0]["body"]
    tg("reopen", str(b))
    assert tg("show", str(p))["status"] == "open"


def test_settle_command_idempotent_and_refusal_kept(tg, raw, fail):
    assert raw("--project", "demo", "settle").stdout.strip() == "nothing to settle"
    a = add(tg, "A")
    m = milestone(tg, "M", a)
    assert f"status of #{m} is derived from its dependencies" in fail("done", str(m)).stderr
    tg("done", str(a))
    assert tg("settle") == []
    assert len(tg("result", "ls", str(m))) == 1


def test_agenda_feeds_no_milestone(tg, raw):
    orphan = add(tg, "orphan")
    assert ids(tg("agenda")["feeds_nothing"]) == []  # no milestone or objective in the project
    feeder = add(tg, "feeder")
    milestone(tg, "M", feeder)
    child_parent = add(tg, "P")
    add(tg, "child", "--parent", str(child_parent))
    data = tg("agenda")
    assert ids(data["feeds_nothing"]) == [orphan, child_parent]  # a whole epic that feeds nothing counts; its child, which has a parent, does not
    assert "Feeds no milestone\n  #" + str(orphan) in raw("--project", "demo", "agenda").stdout


def test_settle_warns_when_open_tasks_feed_no_milestone(tg, raw):
    a = add(tg, "A")
    orphan = add(tg, "orphan")
    m = milestone(tg, "M", a)
    p = raw("--project", "demo", "done", str(a))
    assert p.stdout.splitlines()[-1] == f"warning: #{m} closed while open tasks feed no milestone: #{orphan}"


def test_task_that_gains_a_child_and_loses_it_stays_done(tg):
    a = add(tg, "A")
    tg("done", str(a))
    child = add(tg, "child", "--parent", str(a))
    assert tg("show", str(a))["status"] == "done"  # derived: open child; settle does not reopen a task it did not close
    tg("rm", str(child))
    shown = tg("show", str(a))
    assert shown["status"] == "done" and shown["derived_status"] == "done"
    assert tg("result", "ls", str(a)) == []


def test_start_on_a_done_dependency_reopens_a_settled_milestone(tg):
    a = add(tg, "A")
    m = milestone(tg, "M", a)
    tg("done", str(a))
    assert tg("show", str(m))["status"] == "done"
    tg("start", str(a))
    assert tg("show", str(m))["status"] == "open"


def test_milestone_under_a_parent_with_done_dependencies_stays_open(tg):
    dep = add(tg, "dep")
    parent = add(tg, "P", "--depends", str(dep))
    tg("done", str(dep))
    m = tg("add", "M", "--type", "milestone", "--parent", str(parent))["id"]
    assert tg("show", str(m))["status"] != "done"
    assert tg("settle") == []


def test_done_reopen_done_leaves_one_settle_comment(tg):
    a = add(tg, "A")
    m = milestone(tg, "M", a)
    tg("done", str(a))
    tg("reopen", str(a))
    assert tg("show", str(m))["status"] == "open"
    tg("done", str(a))
    assert tg("show", str(m))["status"] == "done"
    assert [r["kind"] for r in tg("result", "ls", str(m))] == ["settle"]


@pytest.mark.sqlite_only("writes the stored status of a milestone directly in the local database")
def test_milestone_done_without_marker_is_not_reopened(tg, db):
    a = add(tg, "A")
    m = milestone(tg, "M", a)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE tasks SET status='done' WHERE id=?", (m,))
    assert tg("settle") == []
    assert tg("show", str(m))["status"] == "done"
    tg("add", "B", "--blocks", str(m))
    assert tg("show", str(m))["status"] == "done"


def test_settle_dry_run_writes_nothing(tg, raw):
    a = add(tg, "A")
    m = milestone(tg, "M", a)
    manual = dict(os.environ, TASKGRAPH_SETTLE="manual")  # the write itself must not settle, so settle is due
    assert raw("--project", "demo", "done", str(a), env=manual).returncode == 0
    assert tg("show", str(m))["status"] == "open"
    out = raw("--project", "demo", "settle", "--dry-run")
    assert out.stdout.strip() == f"would settle #{m} done (milestone: M)"
    assert tg("show", str(m))["status"] == "open" and tg("result", "ls", str(m)) == []
    assert raw("--project", "demo", "settle").stdout.strip() == f"settled #{m} done (milestone: M)"


@pytest.mark.sqlite_only("a GitHub store holds one project")
def test_agenda_all_projects_applies_the_rule_per_project(raw):
    def run(project, *args):
        p = raw("--project", project, "--json", *args)
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)
    run("one", "add", "M", "--type", "milestone")
    orphan = run("one", "add", "orphan")["id"]
    run("two", "add", "plain task")
    assert [t["id"] for t in run("one", "agenda", "--all-projects")["feeds_nothing"]] == [orphan]


@pytest.mark.sqlite_only("the database path is the SQLite store's")
def test_a_database_folder_that_cannot_be_made_is_an_error_line_and_exit_1(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    done = subprocess.run([sys.executable, str(SCRIPT), "--db", str(blocker / "sub" / "t.db"), "--project", "demo", "--json", "ls"], capture_output=True, text=True)
    assert done.returncode == 1 and done.stdout == ""
    assert done.stderr.startswith("error: cannot create the folder of the database") and "Traceback" not in done.stderr


@pytest.mark.sqlite_only("tg serve opens the SQLite store")
def test_serve_says_where_the_app_is_when_the_app_holds_the_port(raw):
    import http.server
    import threading

    class App(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"app": "taskgraph-app", "version": null}')

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), App)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        done = raw("--project", "demo", "serve", "--no-open", "--port", str(port))
    finally:
        server.shutdown()
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == f"already served by the Taskgraph app at http://127.0.0.1:{port}/?project=demo"


# -- drop ---------------------------------------------------------------------------------------------------------------

def stored(tg, task_id):
    return tg("show", str(task_id))["status"]


def test_drop_keeps_the_task_with_its_reason(tg, db):
    a = add(tg, "A")
    out = tg("drop", str(a), "--why", "no longer needed")
    assert out["status"] == "dropped" and out["derived_status"] == "dropped" and out["done_at"] is None
    assert out["meta"]["dropped_why"] == "no longer needed" and out["meta"]["dropped_at"]
    assert a not in ids(tg("ls")) and a not in ids(tg("ready"))
    assert ids(tg("ls", "--status", "dropped")) == [a]
    assert [r["kind"] for r in tg("result", "ls", str(a))] == ["drop"]
    assert tg("result", "ls", str(a))[0]["body"] == "no longer needed"


def test_drop_text_output(raw, tg):
    a = add(tg, "A")
    p = raw("--project", "demo", "drop", str(a), "--why", "cut")
    assert p.returncode == 0 and p.stdout.strip() == f"#{a} dropped"
    assert any(f"{a:>4}  dropped" in line for line in raw("--project", "demo", "ls", "--status", "dropped").stdout.splitlines())


def test_drop_of_a_started_task(tg):
    a = add(tg, "A")
    tg("start", str(a))
    assert tg("drop", str(a), "--why", "stopped")["status"] == "dropped"


@pytest.mark.parametrize("why", ["", "   "])
def test_drop_needs_a_reason(tg, fail, why):
    a = add(tg, "A")
    assert "reason" in fail("drop", str(a), "--why", why).stderr
    assert stored(tg, a) == "open"


def test_drop_without_why_is_refused(raw, tg):
    a = add(tg, "A")
    p = raw("--project", "demo", "drop", str(a))
    assert p.returncode == 2 and stored(tg, a) == "open"


def test_drop_refuses_what_is_not_open_or_started(tg, fail):
    a = add(tg, "A")
    tg("done", str(a))
    assert f"#{a} is done" in fail("drop", str(a), "--why", "x").stderr
    assert stored(tg, a) == "done"
    b = add(tg, "B")
    tg("drop", str(b), "--why", "x")
    assert f"#{b} is dropped" in fail("drop", str(b), "--why", "again").stderr
    assert tg("show", str(b))["meta"]["dropped_why"] == "x"


def test_drop_refuses_summaries_and_milestones(tg, fail):
    parent = add(tg, "P")
    add(tg, "C", "--parent", str(parent))
    m = milestone(tg, "M")
    for target in (parent, m):
        assert "derived" in fail("drop", str(target), "--why", "x").stderr
    assert stored(tg, parent) == "open" and stored(tg, m) == "open"


def test_a_dropped_task_cannot_start_or_finish_until_reopened(tg, fail):
    a = add(tg, "A")
    tg("drop", str(a), "--why", "x")
    for command in ("start", "done"):
        assert "reopen" in fail(command, str(a)).stderr
        assert stored(tg, a) == "dropped"
    reopened = tg("reopen", str(a))
    assert reopened["status"] == "open" and "dropped_why" not in reopened["meta"] and "dropped_at" not in reopened["meta"]
    assert tg("start", str(a))["status"] == "in_progress"


def test_reopen_keeps_other_meta(tg):
    a = add(tg, "A", "--meta", "owner=ann")
    tg("drop", str(a), "--why", "x")
    assert tg("reopen", str(a))["meta"] == {"owner": "ann"}
    assert tg("reopen", str(a))["status"] == "open"


def test_reopen_of_a_done_task_still_works(tg):
    a = add(tg, "A")
    tg("done", str(a))
    assert tg("reopen", str(a))["status"] == "open"


def test_a_dropped_task_cannot_become_a_blocker(tg, fail):
    a, b = add(tg, "A"), add(tg, "B")
    tg("drop", str(a), "--why", "x")
    assert f"#{a} is dropped" in fail("dep", "add", str(b), str(a)).stderr
    assert fail("add", "C", "--depends", str(a)).returncode == 1
    assert tg("show", str(b))["depends_on"] == []


def test_drop_names_the_tasks_that_wait_for_it(tg, fail):
    a, b, c = add(tg, "A"), add(tg, "B", "--depends", "1"), add(tg, "C", "--depends", "1")
    message = fail("drop", str(a), "--why", "x").stderr
    assert f"#{a} is needed by #{b}, #{c}" in message and f"tg dep rm {b} {a}" in message
    assert stored(tg, a) == "open" and tg("show", str(a))["meta"] == {}
    tg("done", str(b))
    assert f"#{a} is needed by #{c}" in fail("drop", str(a), "--why", "x").stderr
    tg("drop", str(c), "--why", "x")
    assert tg("drop", str(a), "--why", "x")["status"] == "dropped"


def test_drop_counts_the_dependents_through_a_milestone_and_a_parent(tg, fail):
    a = add(tg, "A")
    m = milestone(tg, "M", a)
    after = add(tg, "After", "--depends", str(m))
    message = fail("drop", str(a), "--why", "x").stderr
    assert f"#{m}" in message and f"#{after}" in message
    parent = add(tg, "Parent", "--depends", str(add(tg, "Base")))
    kid = add(tg, "Kid", "--parent", str(parent))
    base = tg("show", str(parent))["depends_on"][0]
    assert f"#{kid}" in fail("drop", str(base["id"]), "--why", "x").stderr


def test_dropped_parts_leave_the_rollup_of_their_summary(tg):
    s = add(tg, "S")
    a, b, c = (add(tg, name, "--parent", str(s)) for name in "ABC")
    tg("drop", str(a), "--why", "x")
    assert tg("show", str(s))["rollup"] == {"done": 0, "total": 2}
    tg("done", str(b))
    assert tg("show", str(s))["derived_status"] == "in_progress"
    tg("done", str(c))
    shown = tg("show", str(s))
    assert shown["derived_status"] == "done" and shown["rollup"] == {"done": 2, "total": 2}


def test_a_summary_of_dropped_parts_is_dropped_and_blocks_its_dependents(tg):
    s = add(tg, "S")
    a, b = add(tg, "A", "--parent", str(s)), add(tg, "B", "--parent", str(s))
    after = add(tg, "After", "--depends", str(s))
    tg("drop", str(a), "--why", "x")
    assert tg("show", str(s))["derived_status"] != "dropped"
    tg("drop", str(b), "--why", "x")
    shown = tg("show", str(s))
    assert shown["derived_status"] == "dropped" and shown["rollup"] == {"done": 0, "total": 0}
    assert tg("show", str(after))["derived_status"] == "blocked" and after not in ids(tg("ready"))
    assert s not in ids(tg("ls")) and s in ids(tg("ls", "--status", "dropped"))


def test_a_task_behind_a_dropped_one_says_so_and_the_report_lists_it(tg, raw):
    s = add(tg, "S")
    a = add(tg, "A", "--parent", str(s))
    after = add(tg, "After", "--depends", str(s))
    other = add(tg, "Other", "--depends", str(add(tg, "Plain")))
    assert tg("show", str(after))["blocked_by_dropped"] == []
    tg("drop", str(a), "--why", "x")
    assert tg("show", str(after))["blocked_by_dropped"] == [s]
    assert tg("show", str(other))["blocked_by_dropped"] == []
    assert {t["id"]: t["blocked_by_dropped"] for t in tg("ls", "--brief")}[after] == [s]
    listing = raw("--project", "demo", "ls").stdout.splitlines()
    assert any(f"{after:>4}" in l and f"blocked by dropped #{s}" in l for l in listing)
    assert not any(f"{other:>4}" in l and "dropped" in l for l in listing)
    assert f"blocked: by dropped #{s}" in raw("--project", "demo", "show", str(after)).stdout
    report = tg("report")
    assert [t["id"] for t in report["blocked_by_dropped"]] == [after] and report["blocked_by_dropped"][0]["blocked_by_dropped"] == [s]
    text = raw("--project", "demo", "report").stdout
    assert f"Blocked by a dropped task\n  #{after} After — blocked by dropped #{s}" in text
    assert "## Blocked by a dropped task" in raw("--project", "demo", "report", "--md").stdout
    tg("dep", "rm", str(after), str(s))
    assert tg("report")["blocked_by_dropped"] == []


def test_dropped_work_is_not_late_and_threatens_nothing(tg):
    a = add(tg, "A", "--due", "2026-10-01")
    assert tg("show", str(a))["late_days"] == 12
    tg("drop", str(a), "--why", "x")
    assert tg("show", str(a))["late_days"] is None
    assert not any(a == t["id"] for t in tg("agenda")["late"])


def test_projects_and_report_count_dropped_tasks_on_their_own(tg, raw, db):
    a, b = add(tg, "A"), add(tg, "B")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE events SET at='2026-09-01T00:00:00Z'")
    tg("drop", str(a), "--why", "x")
    row = next(r for r in tg("projects") if r["project"] == "demo")
    assert (row["total"], row["done"], row["dropped"]) == (2, 0, 1)
    assert re.search(r"dropped\s+1\b", raw("--project", "demo", "projects").stdout)
    report = tg("report")
    assert report["changes"]["dropped"] == 1
    assert sum(g["dropped"] for g in report["groups"]) == 1 and sum(g["rollup"]["total"] for g in report["groups"]) == 1
    assert "1 dropped" in raw("--project", "demo", "report").stdout


def test_history_records_drop_and_reopen(tg, db):
    a = add(tg, "A")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE events SET at='2026-09-01T00:00:00Z'")
    tg("drop", str(a), "--why", "cut")
    mine = [e for e in events(db) if e[0] == a]
    assert (a, "status", "open", "dropped") in mine and (a, "meta.dropped_why", None, "cut") in mine
    assert any(f == "meta.dropped_at" and o is None and n for _, f, o, n in mine)
    assert [t["id"] for t in tg("changes", "--since", "1d")["dropped"]] == [a]
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE events SET at='2026-09-02T00:00:00Z'")
    tg("reopen", str(a))
    mine = [e for e in events(db) if e[0] == a]
    assert (a, "status", "dropped", "open") in mine and (a, "meta.dropped_why", "cut", None) in mine
    assert [t["id"] for t in tg("changes", "--since", "1d")["reopened"]] == [a]


def drop_batch(raw, *ops):
    p = raw("--project", "demo", "--json", "apply", input=json.dumps({"ops": list(ops)}))
    return p.returncode, (json.loads(p.stdout) if p.stdout.strip() else None), p.stderr


def test_apply_drops_and_reopens_with_guards(tg, raw):
    a, b = add(tg, "A"), add(tg, "B")
    code, out, err = drop_batch(raw, {"op": "drop", "id": a, "why": "cut", "expect": {"status": ["open"]}})
    assert code == 0, err
    assert out["applied"] == [{"op": "drop", "id": a}] and out["changed"][str(a)]["status"] == "dropped"
    assert a not in out["ready"] and b in out["ready"]
    code, out, _ = drop_batch(raw, {"op": "drop", "id": b, "why": "no", "expect": {"status": "dropped"}})
    assert code == 3 and out["actual"] == {"status": "open"} and stored(tg, b) == "open"
    code, out, err = drop_batch(raw, {"op": "reopen", "id": a, "expect": {"status": "dropped"}})
    assert code == 0, err
    assert out["changed"][str(a)]["status"] == "open" and "dropped_why" not in out["changed"][str(a)]["meta"]


def test_apply_refuses_a_drop_that_waits_tasks_need_and_writes_nothing(tg, raw):
    a = add(tg, "A")
    b = add(tg, "B", "--depends", str(a))
    c = add(tg, "C")
    code, out, err = drop_batch(raw, {"op": "drop", "id": c, "why": "x"}, {"op": "drop", "id": a, "why": "x"})
    assert code == 1 and f"#{a} is needed by #{b}" in err
    assert stored(tg, a) == "open" and stored(tg, c) == "open"
    code, out, err = drop_batch(raw, {"op": "drop", "id": a, "why": ""})
    assert code == 1 and "reason" in err
    code, out, err = drop_batch(raw, {"op": "drop", "id": a})
    assert code == 1 and "why" in err


def test_apply_drop_in_one_batch_after_its_dependent(tg, raw):
    a = add(tg, "A")
    b = add(tg, "B", "--depends", str(a))
    code, out, err = drop_batch(raw, {"op": "drop", "id": b, "why": "x"}, {"op": "drop", "id": a, "why": "y"})
    assert code == 0, err
    assert (stored(tg, a), stored(tg, b)) == ("dropped", "dropped")


def test_dropping_closes_the_github_issue_as_not_planned(tg):
    a = add(tg, "A")
    tg("start", str(a))
    tg("drop", str(a), "--why", "cut")
    issue = github_issue(a)
    if issue is None:
        pytest.skip("GitHub backend only")
    assert (issue["state"], issue["state_reason"]) == ("closed", "not_planned")
    assert "tg:in-progress" not in issue["labels"] and "tg:removed" not in issue["labels"]
    assert [c["body"] for c in Fake(os.environ["FAKE_GH_STATE"]).comments(a) if "cut" in c["body"]]
    tg("reopen", str(a))
    assert github_issue(a)["state"] == "open"
    assert tg("--fresh", "show", str(a))["status"] == "open"


def test_an_issue_closed_as_not_planned_reads_as_dropped(tg, fake_state):
    a, b = add(tg, "A"), add(tg, "B")
    fake_state.edit_issue(a, state="closed", state_reason="not_planned")
    fake_state.edit_issue(b, state="closed", state_reason="completed")
    assert tg("--fresh", "show", str(a))["status"] == "dropped"
    assert tg("--fresh", "show", str(b))["status"] == "done"
    assert ids(tg("ls", "--status", "dropped")) == [a]


def test_rm_still_removes_the_task_on_github(tg, fake_state):
    a = add(tg, "A")
    tg("rm", str(a))
    issue = fake_state.issue(a)
    assert (issue["state_reason"], "tg:removed" in issue["labels"]) == ("not_planned", True)
    assert tg("ls", "--all-projects") == []


def test_result_add_with_a_key_returns_the_existing_row(tg):
    t = add(tg, "A")
    first = tg("result", "add", str(t), "--status", "PASS", "--key", "report:a1", "--body", "one")
    again = tg("result", "add", str(t), "--status", "FAIL", "--key", "report:a1", "--body", "two")
    assert first["key"] == "report:a1" and not first["existing"]
    assert again["existing"] is True and again["id"] == first["id"] and again["status"] == "PASS" and again["body"] == "one"
    other = tg("result", "add", str(t), "--status", "PASS", "--key", "report:a2")
    assert other["id"] != first["id"] and not other["existing"]
    rows = tg("result", "ls", str(t))
    assert [(r["id"], r["key"]) for r in rows] == [(first["id"], "report:a1"), (other["id"], "report:a2")]


def test_a_key_is_one_per_task(tg):
    a, b = add(tg, "A"), add(tg, "B")
    one = tg("result", "add", str(a), "--status", "PASS", "--key", "k")
    two = tg("result", "add", str(b), "--status", "PASS", "--key", "k")
    assert one["id"] != two["id"] and not two["existing"]


def test_result_add_without_a_key_still_adds_every_time(tg):
    t = add(tg, "A")
    one = tg("result", "add", str(t), "--status", "PASS", "--body", "same")
    two = tg("result", "add", str(t), "--status", "PASS", "--body", "same")
    assert one["id"] != two["id"] and one["key"] is None and "existing" not in two
    assert len(tg("result", "ls", str(t))) == 2


@pytest.mark.parametrize("key", ["", "has space", "a/b", "x" * 201, "<!--", "naïve"])
def test_result_add_refuses_a_bad_key(tg, fail, key):
    t = add(tg, "A")
    p = fail("result", "add", str(t), "--status", "PASS", "--key", key)
    assert "result key" in p.stderr
    assert tg("result", "ls", str(t)) == []


def test_apply_result_add_takes_a_key(tg, raw):
    t = add(tg, "A")
    ops = json.dumps({"ops": [{"op": "result_add", "id": t, "status": "PASS", "key": "k1"}, {"op": "result_add", "id": t, "status": "PASS", "key": "k1"}]})
    p = raw("--project", "demo", "--json", "apply", input=ops)
    assert p.returncode == 0, p.stderr
    done = json.loads(p.stdout)["applied"]
    assert done[0]["row"] == done[1]["row"] and "existing" not in done[0] and done[1]["existing"] is True
    assert len(tg("result", "ls", str(t))) == 1
    bad = raw("--project", "demo", "--json", "apply", input=json.dumps({"ops": [{"op": "result_add", "id": t, "status": "PASS", "key": "a b"}]}))
    assert bad.returncode == 1 and "result key" in bad.stderr
