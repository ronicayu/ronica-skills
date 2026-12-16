"""Single-task reads, `tg snapshot` and `tg apply`. Every test runs on the backend that --backend names."""
import argparse
import contextlib
import io
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

import tgcli as tg

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "tg.py"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setenv("TASKGRAPH_TODAY", "2026-10-13")


@pytest.fixture
def db(tmp_path):
    return tmp_path / "t.db"


@pytest.fixture
def github(request):
    return request.config.getoption("--backend") == "github-fake"


@pytest.fixture
def raw(db):
    def run(*args, project="demo", input=None):
        return subprocess.run([sys.executable, str(SCRIPT), "--db", str(db), "--project", project, *args], capture_output=True, text=True, input=input)

    return run


@pytest.fixture
def cli(raw):
    def run(*args, project="demo"):
        p = raw("--json", *args, project=project)
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)

    return run


def in_process(db, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = tg.main(["--db", str(db), "--project", "demo", *args])
    return code, out.getvalue(), err.getvalue()


def build_graph(cli, github):
    """Dependencies, a dependency through a parent (waits_for), done tasks, a milestone and an objective with an outlook, a risk, dates that
    conflict, and, on SQLite, tasks of another project on both sides of an edge."""
    ids = {}
    ids["x"] = cli("add", "X: an early task", "--due", "2026-10-20")["id"]
    ids["obj"] = cli("add", "Objective", "--type", "objective", "--due", "2026-12-01")["id"]
    ids["p"] = cli("add", "Parent with a dependency", "--parent", str(ids["obj"]), "--depends", str(ids["x"]))["id"]
    ids["q"] = cli("add", "Child that waits for X through its parent", "--parent", str(ids["p"]), "--due", "2026-10-15")["id"]
    ids["r"] = cli("add", "Second child", "--parent", str(ids["p"]), "--depends", str(ids["q"]))["id"]
    ids["done"] = cli("add", "Finished")["id"]
    cli("done", str(ids["done"]))
    ids["late"] = cli("add", "Late dependency", "--due", "2026-11-30", "--meta", "lane=core")["id"]
    ids["needs"] = cli("add", "Needs the late one", "--depends", str(ids["late"]), "--start", "2026-11-01", "--due", "2026-11-05")["id"]
    ids["risk"] = cli("add", "A risk", "--type", "risk")["id"]
    ids["threatened"] = cli("add", "Threatened", "--depends", str(ids["risk"]), "--depends", str(ids["done"]))["id"]
    ids["ms"] = cli("add", "Milestone", "--type", "milestone", "--due", "2026-11-10", "--depends", str(ids["needs"]), "--depends", str(ids["r"]))["id"]
    ids["started"] = cli("add", "Started", "--depends", str(ids["done"]))["id"]
    cli("start", str(ids["started"]))
    cli("gate", str(ids["started"]), "review", "--label", "waits for review")
    if not github:
        ids["other"] = cli("add", "Other project milestone", "--type", "milestone", "--due", "2026-10-30", project="other")["id"]
        ids["cross"] = cli("add", "Depends on another project", "--depends", str(ids["other"]))["id"]
        ids["onto_other"] = cli("add", "Other project waits on demo", "--depends", str(ids["ms"]), project="other")["id"]
    return ids


def test_show_reads_only_what_it_needs_and_prints_what_a_full_load_prints(db, cli, github, monkeypatch):
    ids = build_graph(cli, github)
    scoped_seen = []
    real = tg.load_task

    def spy(conn, task_id):
        found = real(conn, task_id)
        scoped_seen.append(len(found))
        return found

    cases = [("--json", "show"), ("--json", "--brief", "show"), ("show",)]
    for i in sorted(ids.values()):
        for flags in cases:
            args = [*flags[:-1], "show", str(i)]
            monkeypatch.setattr(tg, "load_task", spy)
            scoped = in_process(db, *args)
            monkeypatch.setattr(tg, "load_task", lambda conn, task_id: tg.load(conn))
            full = in_process(db, *args)
            assert scoped == full, args
            assert scoped[0] == 0
    total = len(ids)
    assert scoped_seen and min(scoped_seen) < total  # a leaf task does not read the whole graph


def test_a_task_that_does_not_exist_is_refused_as_before(db, cli, github):
    build_graph(cli, github)
    code, out, err = in_process(db, "--json", "show", "9999")
    assert code == 1 and err == "error: no such task: 9999\n" and out == ""


def test_writes_print_the_task_a_full_load_gives(db, cli, github):
    ids = build_graph(cli, github)
    store = tg.open_store(argparse.Namespace(db=str(db), project="demo", all_projects=False))
    for args, who in ((["edit", str(ids["q"]), "--meta", "k=1"], "q"), (["start", str(ids["x"])], "x"), (["done", str(ids["x"])], "x"),
                      (["gate", str(ids["p"]) if False else str(ids["x"]), "g1"], "x"), (["add", "New under the objective", "--parent", str(ids["obj"])], None)):
        code, out, err = in_process(db, "--json", *args)
        assert code == 0, (args, err)
        shown = json.loads(out)
        with closing(store.connect(mode="none")) as conn:
            full = tg.load(conn)[shown["id"]]
        assert {k: shown[k] for k in full} == full, args
