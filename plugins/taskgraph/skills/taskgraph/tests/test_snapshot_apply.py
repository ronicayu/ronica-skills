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


# -- tg snapshot --------------------------------------------------------------------------------------------------------

def snapshot(cli, *args):
    return cli("snapshot", *args)


def test_snapshot_fields_token_and_the_lists_of_ls_and_ready(cli, github):
    ids = build_graph(cli, github)
    snap = snapshot(cli)
    assert list(snap) == ["contract", "token", "store", "tasks", "slim", "results", "ready", "full"]
    assert snap["contract"] == 1 and snap["token"] == cli("version")["token"] == cli("graph-data")["token"]
    assert snap["store"]["backend"] == ("github" if github else "sqlite")
    live = [t for t in cli("ls", "--status", "open", "in_progress", "ready", "blocked")]
    assert [t["id"] for t in snap["tasks"]] == sorted(t["id"] for t in live)
    assert all(t["derived_status"] != "done" and t["project"] == "demo" for t in snap["tasks"])
    assert snap["ready"] == [t["id"] for t in cli("ready")]
    shown = {t["id"]: t for t in snap["tasks"]}
    for i in (ids["needs"], ids["started"], ids["ms"]):
        expected = cli("show", str(i))
        assert shown[i] == expected  # the fields `show` gives, results without bodies included
    assert snap["full"] == {}


def test_slim_holds_done_tasks_and_what_live_tasks_wait_for_with_cut_meta(cli, github):
    ids = build_graph(cli, github)
    cli("edit", str(ids["done"]), "--meta", "keep=1", "drop=2")
    snap = snapshot(cli, "--slim-meta", "keep,absent")
    slim = {t["id"]: t for t in snap["slim"]}
    assert ids["done"] in slim and slim[ids["done"]]["meta"] == {"keep": 1}
    assert "results" not in slim[ids["done"]]
    full = cli("show", str(ids["done"]))
    assert {k: v for k, v in slim[ids["done"]].items() if k != "meta"} == {k: v for k, v in full.items() if k not in ("meta", "results")}
    assert all(t["derived_status"] == "done" or t["project"] != "demo" for t in snap["slim"])
    assert snapshot(cli)["slim"][0]["meta"] == {}
    if not github:
        assert {ids["other"]} <= set(slim)  # the other project's milestone that a live task depends on


def test_results_open_holds_live_tasks_decisions_and_full_ids_and_all_holds_the_project(cli, raw, github, tmp_path):
    a = cli("add", "live")["id"]
    d = cli("add", "decided", "--type", "decision")["id"]
    old = cli("add", "old")["id"]
    other = cli("add", "other done")["id"]
    for i, kind, body in ((a, "task", "live body"), (d, "decision", "decision body"), (old, "task", "old body"), (other, "task", "other body")):
        p = raw("--json", "result", "add", str(i), "--status", "PASS", "--kind", kind, "--body", body)
        assert p.returncode == 0, p.stderr
    cli("done", str(d))
    cli("done", str(old))
    cli("done", str(other))
    opened = snapshot(cli)["results"]
    assert set(opened) == {str(a), str(d)} or set(opened) == {a, d}
    rows = {int(k): v for k, v in opened.items()}
    assert rows[a][0]["body"] == "live body" and rows[d][0]["body"] == "decision body"
    assert list(rows[a][0]) == ["id", "task_id", "at", "status", "kind", "attempt", "author", "body", "summary", "key"]
    with_full = {int(k) for k in snapshot(cli, "--full", str(old))["results"]}
    assert with_full == {a, d, old}
    everything = {int(k) for k in snapshot(cli, "--results", "all")["results"]}
    assert everything == {a, d, old, other}
    listed = cli("result", "ls", "--all-projects")
    assert sorted(r["id"] for v in snapshot(cli, "--results", "all")["results"].values() for r in v) == sorted(r["id"] for r in listed)


def test_full_gives_a_task_in_full_whatever_its_status(cli, github):
    a = cli("add", "will be done", "--meta", "k=1")["id"]
    cli("done", str(a))
    snap = snapshot(cli, "--full", str(a))
    assert snap["full"][str(a)] == cli("show", str(a))
    assert snap["full"][str(a)]["meta"] == {"k": 1}
    assert str(a) in {str(k) for k in snap["results"]} or snap["results"] == {}


def test_full_of_a_missing_task_is_refused(raw):
    p = raw("--json", "snapshot", "--full", "99")
    assert p.returncode == 1 and p.stderr == "error: no such task: 99\n"


# -- tg apply -----------------------------------------------------------------------------------------------------------

@pytest.fixture
def apply(raw):
    def run(*ops, env_ok=True):
        p = raw("--json", "apply", input=json.dumps({"ops": list(ops)}))
        return p.returncode, (json.loads(p.stdout) if p.stdout.strip() else None), p.stderr

    return run


@pytest.fixture
def apply_ok(apply):
    def run(*ops):
        code, data, err = apply(*ops)
        assert code == 0, err
        assert data["ok"] is True
        return data

    return run


def core(task):
    gates = {k: {"label": g["label"], "ref": g["ref"]} for k, g in task["meta"].get("gates", {}).items()}
    out = {k: task[k] for k in ("title", "notes", "status", "derived_status", "type", "priority", "parent", "due", "start")}
    return out | {"meta": {k: v for k, v in task["meta"].items() if k != "gates"}, "gates": gates, "done": task["done_at"] is not None,
                  "depends_on": [d["id"] if isinstance(d, dict) else d for d in task["depends_on"]]}


def twins(cli, **fields):
    return [cli("add", f"twin {n}", *sum(([f"--{k}", str(v)] for k, v in fields.items()), []))["id"] for n in (1, 2)]


def twin_core(cli, a, b):
    x, y = core(cli("show", str(a))), core(cli("show", str(b)))
    x["title"] = y["title"] = ""
    return x, y


def test_edit_start_done_and_gate_equal_their_single_commands(cli, apply_ok):
    for single, op in (
        (["edit", "{id}", "--title", "renamed", "--notes", "n2", "--meta", "k=2", "n=[1, 2]", "--unset-meta", "keep", "--priority", "P1"],
         {"op": "edit", "id": "{id}", "title": "renamed", "notes": "n2", "meta": {"k": 2, "n": [1, 2]}, "unset_meta": ["keep"], "priority": "P1"}),
        (["start", "{id}"], {"op": "start", "id": "{id}"}),
        (["done", "{id}"], {"op": "done", "id": "{id}"}),
        (["gate", "{id}", "review", "--label", "needs review", "--ref", "PR-1"], {"op": "gate", "id": "{id}", "key": "review", "label": "needs review", "ref": "PR-1"}),
    ):
        a, b = (cli("add", f"twin {n}", "--meta", "k=1", "keep=1", "--notes", "n1")["id"] for n in (1, 2))
        cli(*[str(x).replace("{id}", str(b)) for x in single])
        apply_ok({k: (a if v == "{id}" else v) for k, v in op.items()})
        x, y = twin_core(cli, a, b)
        assert x == y, single


def test_gate_clear_dep_add_dep_rm_and_rm_equal_their_single_commands(cli, apply_ok):
    a, b = twins(cli)
    d = cli("add", "dep")["id"]
    for i in (a, b):
        cli("gate", str(i), "review", "--label", "r")
    cli("gate", str(b), "review", "--clear")
    data = apply_ok({"op": "gate", "id": a, "key": "review", "clear": True}, {"op": "dep_add", "task": a, "depends_on": d})
    assert data["applied"][0] == {"op": "gate", "id": a, "cleared": True}
    cli("dep", "add", str(b), str(d))
    assert twin_core(cli, a, b)[0] == twin_core(cli, a, b)[1]
    apply_ok({"op": "dep_rm", "task": a, "depends_on": d})
    cli("dep", "rm", str(b), str(d))
    assert twin_core(cli, a, b)[0] == twin_core(cli, a, b)[1]
    parent = cli("add", "parent")["id"]
    kid = cli("add", "kid", "--parent", str(parent))["id"]
    data = apply_ok({"op": "rm", "id": parent, "recursive": True})
    assert data["applied"][0] == {"op": "rm", "id": parent, "deleted": [parent, kid]}
    assert data["changed"] == {}
    assert sorted(t["id"] for t in cli("ls", "--status", "open", "ready", "blocked", "in_progress", "done")) == sorted([a, b, d])


def test_rm_refuses_children_without_recursive_as_the_single_command_does(raw, cli, apply):
    parent = cli("add", "parent")["id"]
    cli("add", "kid", "--parent", str(parent))
    code, data, err = apply({"op": "rm", "id": parent})
    assert code == 1 and "has 1 children; pass --recursive" in err and data is None
    assert len(cli("ls")) == 2


def test_add_equals_the_single_command(cli, apply_ok):
    parent = cli("add", "parent")["id"]
    dep = cli("add", "dep")["id"]
    args = ["--notes", "n", "--meta", "k=1", "--type", "task", "--due", "2026-11-01", "--priority", "P2", "--parent", str(parent), "--depends", str(dep)]
    single = cli("add", "new", *args)
    data = apply_ok({"op": "add", "title": "new", "notes": "n", "meta": {"k": 1}, "type": "task", "due": "2026-11-01", "priority": "P2", "parent": parent, "depends": [dep]})
    created = data["applied"][0]["id"]
    assert created != single["id"] and list(data["changed"]) == [str(created)]
    x, y = core(cli("show", str(created))), core(single)
    x["title"] = y["title"] = ""
    assert {k: x[k] for k in x if k != "derived_status"} == {k: y[k] for k in y if k != "derived_status"}


def test_result_add_equals_the_single_command(cli, raw, apply_ok):
    a, b = twins(cli)
    p = raw("--json", "result", "add", str(b), "--status", "PASS", "--kind", "decision", "--attempt", "2", "--by", "w", "--body", "body", "--summary", "sum")
    assert p.returncode == 0, p.stderr
    data = apply_ok({"op": "result_add", "id": a, "status": "PASS", "kind": "decision", "attempt": 2, "by": "w", "body": "body", "summary": "sum"})
    drop = lambda rows: [{k: v for k, v in r.items() if k not in ("id", "task_id", "at")} for r in rows]
    assert drop(cli("result", "ls", str(a))) == drop(cli("result", "ls", str(b)))
    assert data["applied"][0] == {"op": "result_add", "id": a, "row": cli("result", "ls", str(a))[0]["id"]}


def test_settle_op_equals_the_settle_command(cli, apply_ok, monkeypatch):
    monkeypatch.setenv("TASKGRAPH_SETTLE", "manual")
    parent = cli("add", "parent")["id"]
    kid = cli("add", "kid", "--parent", str(parent))["id"]
    cli("done", str(kid))
    assert cli("show", str(parent))["status"] == "open"
    data = apply_ok({"op": "settle"})
    items = data["applied"][0]["items"]
    assert [i["id"] for i in items] == [parent] and items[0]["action"] == "done"
    assert data["changed"][str(parent)]["status"] == "done"
    assert cli("settle") == []


def test_the_answer_equals_a_fresh_read(cli, apply_ok):
    a = cli("add", "a")["id"]
    b = cli("add", "b", "--depends", str(a))["id"]
    c = cli("add", "c")["id"]
    data = apply_ok({"op": "done", "id": a}, {"op": "edit", "id": c, "meta": {"x": 1}}, {"op": "add", "title": "d", "depends": [b]})
    d = data["applied"][2]["id"]
    assert data["token"] == cli("version")["token"]
    assert sorted(int(i) for i in data["changed"]) == [a, c, d]  # b did not change: its stored fields are as they were
    for i, task in data["changed"].items():
        assert task == cli("show", i)
    assert data["ready"] == [t["id"] for t in cli("ready")] == [b, c]
    assert [e["op"] for e in data["applied"]] == ["done", "edit", "add"]


def test_references_as_ids_meta_values_and_notes(cli, apply_ok, github):
    a = cli("add", "a")["id"]
    ops = [
        {"op": "result_add", "id": a, "status": "PASS", "kind": "decision", "body": "x"},
        {"op": "add", "title": "child", "parent": a},
        {"op": "edit", "id": "@1", "meta": {"row": "@r0", "rows": ["@r0", {"deep": "@r0"}], "plain": "@r0 stays"}},
        {"op": "add", "title": "second", "depends": ["@1"]},
        {"op": "dep_add", "task": "@3", "depends_on": a},
    ]
    if not github:
        ops[1]["notes"] = "see @r0 and @7 and @r9"
    data = apply_ok(*ops)
    row, child, second = data["applied"][0]["row"], data["applied"][1]["id"], data["applied"][3]["id"]
    shown = cli("show", str(child))
    assert shown["parent"] == a
    assert shown["meta"] == {"row": row, "rows": [row, {"deep": row}], "plain": "@r0 stays"}
    if not github:
        assert shown["notes"] == f"see {row} and @7 and @r9"
    assert sorted(d["id"] for d in cli("show", str(second))["depends_on"]) == sorted([child, a])


@pytest.mark.sqlite_only("a task added in the batch is a task number only after the push on GitHub")
def test_references_to_added_tasks_in_meta_and_notes(cli, apply_ok):
    data = apply_ok({"op": "add", "title": "a"}, {"op": "add", "title": "b", "notes": "after @0, not @1 or @5", "meta": {"after": "@0"}}, {"op": "result_add", "id": "@1", "status": "PASS"})
    a, b = data["applied"][0]["id"], data["applied"][1]["id"]
    shown = cli("show", str(b))
    assert shown["notes"] == f"after {a}, not @1 or @5" and shown["meta"] == {"after": a}
    assert cli("result", "ls", str(b))[0]["id"] == data["applied"][2]["row"]


def test_github_refuses_an_added_task_inside_a_value_before_it_exists(cli, apply, github, raw):
    if not github:
        pytest.skip("GitHub only")
    code, data, err = apply({"op": "add", "title": "a"}, {"op": "edit", "id": "@0", "meta": {"self": "@0"}})
    assert code == 1 and "does not exist on GitHub until the batch is pushed" in err
    assert cli("ls") == []


def test_a_wrong_reference_is_refused_and_nothing_is_written(cli, apply):
    a = cli("add", "a")["id"]
    for bad in ("@0", "@5", "@r0", "x1"):
        code, data, err = apply({"op": "edit", "id": a, "meta": {"k": 1}}, {"op": "start", "id": bad})
        assert code == 1 and err.startswith("error: operation 1"), (bad, err)
        assert cli("show", str(a))["meta"] == {}


def test_a_bad_request_is_refused_before_anything_runs(raw, cli):
    a = cli("add", "a")["id"]
    for text, message in (
        ("not json", "apply reads JSON on stdin"),
        ('{"ops": []}', "at least one operation"),
        ('{"ops": [{"op": "launch"}]}', "operation 0"),
        (json.dumps({"ops": [{"op": "edit", "id": a, "meta": {"k": 1}}, {"op": "start", "id": a, "bogus": 1}]}), "operation 1 (start): unknown field bogus"),
        (json.dumps({"ops": [{"op": "edit"}]}), "operation 0 (edit): missing field id"),
        (json.dumps({"ops": [{"op": "add", "title": "x", "expect": {"status": ["open"]}}]}), "expect needs an operation on one task"),
        (json.dumps({"ops": [{"op": "start", "id": a, "expect": {"owner": 1}}]}), "expect takes status and meta"),
    ):
        p = raw("--json", "apply", input=text)
        assert p.returncode == 1 and message in p.stderr and p.stdout == "", (text, p.stderr)
    assert cli("show", str(a))["status"] == "open"


def test_a_failed_guard_exits_3_and_writes_nothing(cli, apply, raw):
    a = cli("add", "a", "--meta", "sessions=[1]")["id"]
    b = cli("add", "b")["id"]
    ops = [{"op": "edit", "id": b, "meta": {"first": True}}, {"op": "add", "title": "never"},
           {"op": "edit", "id": a, "meta": {"sessions": [1, 2]}, "expect": {"meta": {"sessions": [2]}}}, {"op": "done", "id": b}]
    code, data, err = apply(*ops)
    assert code == 3
    assert data == {"ok": False, "index": 2, "expect": {"meta": {"sessions": [2]}}, "actual": {"meta": {"sessions": [1]}}}
    assert "error:" in err
    assert cli("show", str(b))["meta"] == {} and cli("show", str(b))["status"] == "open"
    assert [t["title"] for t in cli("ls")] == ["a", "b"]
    code, data, err = apply({"op": "start", "id": a, "expect": {"status": ["done", "in_progress"], "meta": {"missing": None, "sessions": [1]}}})
    assert code == 3 and data["actual"] == {"status": "open", "meta": {"missing": None, "sessions": [1]}}
    code, data, err = apply({"op": "start", "id": a, "expect": {"status": "open", "meta": {"missing": None, "sessions": [1]}}})
    assert code == 0 and cli("show", str(a))["status"] == "in_progress"


def test_guards_see_the_effect_of_earlier_operations_in_the_batch(cli, apply_ok, apply):
    a = cli("add", "a")["id"]
    apply_ok({"op": "start", "id": a, "expect": {"status": ["open"]}}, {"op": "edit", "id": a, "meta": {"k": 1}, "expect": {"status": ["in_progress"]}},
             {"op": "done", "id": a, "expect": {"status": ["in_progress"], "meta": {"k": 1}}})
    code, data, _ = apply({"op": "start", "id": a, "expect": {"status": ["open"]}})
    assert code == 3 and data["actual"] == {"status": "done"}


def test_a_refusal_in_a_later_operation_writes_nothing(cli, apply):
    a = cli("add", "a")["id"]
    code, data, err = apply({"op": "edit", "id": a, "meta": {"k": 1}}, {"op": "edit", "id": 9999, "meta": {"k": 1}})
    assert code == 1 and "no such task: 9999" in err and data is None
    assert cli("show", str(a))["meta"] == {}
    code, data, err = apply({"op": "add", "title": "x"}, {"op": "dep_add", "task": a, "depends_on": a})
    assert code == 1
    assert [t["title"] for t in cli("ls")] == ["a"]


def journal_of(db, task_id):
    with closing(sqlite3.connect(db)) as conn:
        return [tuple(r) for r in conn.execute("SELECT field, old, new FROM events WHERE task_id=? ORDER BY id", (task_id,))]


def test_the_journal_records_a_batch_like_the_single_commands(db, cli, apply_ok):
    a, b = (cli("add", "same")["id"] for _ in (1, 2))
    dep = cli("add", "dep")["id"]
    steps = [("edit", {"meta": {"k": 1}}, ["--meta", "k=1"]), ("edit", {"meta": {"k": 2}}, ["--meta", "k=2"]), ("start", {}, []),
             ("edit", {"title": "renamed"}, ["--title", "renamed"]), ("done", {}, [])]
    for kind, _, flags in steps:
        cli(kind, str(b), *flags)
    cli("dep", "add", str(b), str(dep))
    apply_ok(*({"op": kind, "id": a, **fields} for kind, fields, _ in steps), {"op": "dep_add", "task": a, "depends_on": dep})
    batch, single = journal_of(db, a)[1:], journal_of(db, b)[1:]  # after the "created" event, which names the task
    assert batch == single
    assert [e for e in batch if e[0] == "meta.k"] == [("meta.k", "null", "1"), ("meta.k", "1", "2")]
    assert [e for e in batch if e[0] == "status"] == [("status", '"open"', '"in_progress"'), ("status", '"in_progress"', '"done"')]


def events_of(db, ids):
    def local(field, value):  # ids of the other tasks as positions, so that two graphs compare
        if field not in ("depends_on", "parent"):
            return value
        found = json.loads(value)
        return json.dumps([ids.index(i) for i in found] if isinstance(found, list) else None if found is None else ids.index(found))

    with closing(sqlite3.connect(db)) as conn:
        return [(ids.index(r[0]), r[1], local(r[1], r[2]), local(r[1], r[3])) for r in conn.execute(
            "SELECT task_id, field, old, new FROM events WHERE task_id IN (%s) AND field NOT IN ('created') ORDER BY id" % ",".join(map(str, ids)))]


def test_the_journal_equals_the_single_commands_where_an_operation_changes_derived_state_of_other_tasks(db, cli, apply_ok, monkeypatch):
    """Derived status, ready and the like are not journaled; the tracked fields of a task come from its own row and edges."""
    monkeypatch.setenv("TASKGRAPH_SETTLE", "manual")  # the single commands settle after each command, a batch once
    def graph(tag):
        parent = cli("add", f"parent {tag}", "--type", "task")["id"]
        kids = [cli("add", f"kid {tag}", "--parent", str(parent), "--meta", "lane=core")["id"] for _ in (1, 2)]
        after = cli("add", f"after {tag}", "--depends", str(kids[0]))["id"]
        ms = cli("add", f"ms {tag}", "--type", "milestone", "--due", "2026-11-01", "--depends", str(after))["id"]
        return [parent, *kids, after, ms]

    one, two = graph("x"), graph("x")
    ops = lambda ids: [("start", ids[1], {}), ("done", ids[1], {}), ("edit", ids[0], {"meta": {"lane": "ops"}}), ("dep_add", ids[2], {"depends_on": ids[1]}),
                       ("dep_rm", ids[2], {"depends_on": ids[1]}), ("edit", ids[2], {"parent": None}), ("rm", ids[3], {})]
    for kind, i, fields in ops(one):
        single = {"edit": lambda: cli("edit", str(i), *(["--no-parent"] if "parent" in fields else ["--meta", "lane=ops"])),
                  "start": lambda: cli("start", str(i)), "done": lambda: cli("done", str(i)), "rm": lambda: cli("rm", str(i)),
                  "dep_add": lambda: cli("dep", "add", str(i), str(fields["depends_on"])), "dep_rm": lambda: cli("dep", "rm", str(i), str(fields["depends_on"]))}[kind]
        single()
    apply_ok(*({"op": kind, ("task" if kind.startswith("dep") else "id"): i, **fields} for kind, i, fields in ops(two)))
    assert events_of(db, two) == events_of(db, one) and len(events_of(db, one)) > 6


def test_a_batch_that_adds_a_task_journals_it_under_its_number(db, cli, apply_ok):
    data = apply_ok({"op": "add", "title": "new"}, {"op": "edit", "id": "@0", "meta": {"k": 1}})
    created = data["applied"][0]["id"]
    assert [e[0] for e in journal_of(db, created)] == ["created", "meta.k"]


def test_start_and_done_return_the_warnings_of_the_single_commands(raw, cli, apply_ok):
    dep, task, gated = (cli("add", t)["id"] for t in ("dep", "task", "gated"))
    cli("dep", "add", str(task), str(dep))
    cli("gate", str(gated), "review", "--label", "needs review")
    single = json.loads(raw("--json", "done", str(task)).stdout)["warnings"]
    cli("reopen", str(task))
    data = apply_ok({"op": "done", "id": task}, {"op": "done", "id": gated})
    assert data["applied"][0]["warnings"] == single == [f"#{task} has unfinished dependencies: #{dep}"]
    assert data["applied"][1]["warnings"] == [f"#{gated} has open gates: needs review"]
    assert "warnings" not in apply_ok({"op": "start", "id": dep})["applied"][0]


def test_result_only_batches_and_result_rows_come_in_order(cli, apply_ok):
    a = cli("add", "a")["id"]
    data = apply_ok({"op": "result_add", "id": a, "status": "PASS"}, {"op": "result_add", "id": a, "status": "FAIL", "attempt": 2})
    first, second = (e["row"] for e in data["applied"])
    assert first < second and [r["id"] for r in cli("result", "ls", str(a))] == [first, second]
    assert data["changed"] == {} and data["token"] == cli("version")["token"]


def test_auto_settle_runs_once_after_the_batch_and_obeys_the_environment(cli, raw, apply_ok, monkeypatch):
    parent = cli("add", "parent")["id"]
    kids = [cli("add", f"kid {n}", "--parent", str(parent))["id"] for n in (1, 2)]
    ops = [{"op": "done", "id": k} for k in kids]
    p = raw("--json", "apply", input=json.dumps({"ops": ops}))
    assert p.returncode == 0, p.stderr
    assert p.stderr.count(f"settled #{parent} done") == 1
    data = json.loads(p.stdout)
    assert data["changed"][str(parent)]["status"] == "done"
    assert cli("show", str(parent))["status"] == "done"
    other = cli("add", "other parent")["id"]
    kid = cli("add", "kid", "--parent", str(other))["id"]
    monkeypatch.setenv("TASKGRAPH_SETTLE", "manual")
    p = raw("--json", "apply", input=json.dumps({"ops": [{"op": "done", "id": kid}]}))
    assert p.returncode == 0 and "settled" not in p.stderr
    assert cli("show", str(other))["status"] == "open"
