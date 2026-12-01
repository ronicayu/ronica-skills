#!/usr/bin/env python3
"""A stand-in `tg` for the app's end-to-end tests: the contract of taskgraph 1.26.0 (spec 4) over the internals of the plugin in this checkout.

The app never imports tgstore; this test fixture does. It implements `version`, `projects`, `graph-data`, `decisions` and
`graph --live --out -`, the flags `--json`, `--project`, `--stale-ok`, `--since` and `--all-projects`, and exit 3, on top of the
plugin's own `tg.py`. Where the plugin's `tg.py` already speaks the contract, the tests use it instead (see conftest.real_tg).
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS = Path(os.environ.get("TG_SHIM_SCRIPTS") or Path(__file__).resolve().parents[3] / "plugins" / "taskgraph" / "skills" / "taskgraph" / "scripts")
sys.path.insert(0, str(SCRIPTS))
import tg  # noqa: E402
from tgstore.base import StoreError  # noqa: E402
from tgstore.config import load_config  # noqa: E402

TOKEN_SQL = (
    "SELECT MAX(id) FROM events", "SELECT MAX(id) FROM results", "SELECT COUNT(*), MAX(updated_at) FROM tasks",
    "SELECT COUNT(*), COALESCE(SUM(task_id * 1000003 + depends_on), 0) FROM deps", "SELECT COUNT(*), MAX(at) FROM baselines",
    "SELECT COUNT(*) FROM remote_conflicts", "SELECT COUNT(*) FROM pending_meta",
)


def parse(argv):
    opts = {"project": None, "stale_ok": False, "since": None, "all_projects": False, "live": False, "out": None, "db": None}
    rest, i = [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--json":
            pass
        elif a.startswith("--project="):
            opts["project"] = a.split("=", 1)[1]
        elif a in ("--project", "--db", "--out", "--since"):
            i += 1
            opts[a[2:]] = argv[i]
        elif a.startswith(("--since=", "--out=", "--db=")):
            opts[a[2:].split("=")[0]] = a.split("=", 1)[1]
        elif a == "--stale-ok":
            opts["stale_ok"] = True
        elif a == "--all-projects":
            opts["all_projects"] = True
        elif a == "--live":
            opts["live"] = True
        else:
            rest.append(a)
        i += 1
    return opts, rest


def token_of(conn, github):
    parts = []
    for sql in TOKEN_SQL:
        try:
            parts.append(list(conn.execute(sql).fetchone()))
        except sqlite3.Error:
            parts.append(None)
    parts.append(tg.today().isoformat())
    return ("g:" if github else "s:") + hashlib.sha1(json.dumps(parts).encode()).hexdigest()[:10]


def dependents_of(tasks):
    out = {}
    for t in tasks.values():
        for d in t["waits_for"]:
            out.setdefault(d, []).append(t["id"])
    return out


def blocks_of(tasks, dependents, root):
    seen, order, queue = {root}, [], [root]
    while queue:
        for i in dependents.get(queue.pop(0), []):
            if i not in seen:
                seen.add(i)
                queue.append(i)
                if tasks[i]["status"] != "done":
                    order.append(i)
    return [{"id": i, "title": tasks[i]["title"], "status": tasks[i]["status"]} for i in order]


def decisions(conn, project, since):
    tasks = tg.load(conn)
    rows = {}
    for r in tg.result_rows(conn, "WHERE r.kind = ?", ("decision",)):
        rows.setdefault(r["task_id"], []).append({"id": r["id"], "at": r["at"], "status": r["status"], "author": r["author"], "summary": r["summary"], "body": r["body"]})
    try:
        seen = dict(conn.execute("SELECT task_id, MAX(at) FROM events WHERE field = 'meta.decided_seen' GROUP BY task_id").fetchall())
    except sqlite3.Error:
        seen = {}
    dependents = dependents_of(tasks)
    out = []
    for t in tasks.values():
        if t["project"] != project or t["type"] != "decision":
            continue
        mine = rows.get(t["id"], [])
        if since and t["status"] == "done" and (t["done_at"] or "") < since and all((r["at"] or "") < since for r in mine):
            continue
        out.append({"id": t["id"], "title": t["title"], "status": t["status"], "created_at": t["created_at"], "done_at": t["done_at"], "meta": t["meta"],
                    "blocks": blocks_of(tasks, dependents, t["id"]), "rows": mine, "decided_seen_at": seen.get(t["id"])})
    return out


def main():
    opts, rest = parse(sys.argv[1:])
    command = rest[0] if rest else ""
    if command not in ("version", "projects", "graph-data", "decisions", "graph"):
        print(f"usage: tg: unknown command {command}", file=sys.stderr)
        return 2
    project = opts["project"] or "taskgraph"
    config_path = os.environ.get("TASKGRAPH_CONFIG")
    try:
        if config_path and project not in load_config(config_path).projects:
            print(f"error: project {project} is not in {os.path.basename(config_path)}", file=sys.stderr)
            return 3
        ns = argparse.Namespace(db=opts["db"], project=project, json=True, brief=False, fresh=False, all_projects=opts["all_projects"], out=opts["out"], no_open=True)
        store = tg.open_store(ns)
        github = store.name != "sqlite"
        stale = None
        try:
            conn = store.connect(fresh=False, mode="read")
        except Exception as e:  # noqa: BLE001
            if not (opts["stale_ok"] and github):
                raise
            stale = next((l.strip() for l in str(e).splitlines() if l.strip()), "refresh failed")
            conn = store.connect(fresh=False, mode="none")
        token = token_of(conn, github)
        pulled = None
        if github:
            from tgstore.cached import get_state

            when = get_state(conn, "last_pull_at")
            pulled = datetime.fromtimestamp(when, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if when else None
        hint = {"backend": "github" if github else "sqlite", "stale": stale is not None, "error": stale, "refreshed_at": pulled}
        head = {"contract": 1, "token": token, "store": dict(hint, project=project)}
        if command == "version":
            doc = {"name": "taskgraph", "version": "1.26.0", "contract": 1, "project": project, "token": token, "store": hint}
        elif command == "projects":
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                tg.cmd_projects(store, conn, ns)
            rows = json.loads(buffer.getvalue())
            rows = [dict(r, backend=hint["backend"]) for r in rows if not config_path or r["project"] == project]
            doc = rows or [{"project": project, "total": 0, "done": 0, "in_progress": 0, "rag": "green", "backend": hint["backend"]}]
        elif command == "graph-data":
            doc = dict(tg.graph_payload(conn, ns), live=True, **head)
        elif command == "decisions":
            doc = dict(head, project=project, decisions=decisions(conn, project, opts["since"]))
        else:
            payload = dict(tg.graph_payload(conn, ns), live=True, version=token, **head)
            sys.stdout.write(tg.render_page(payload))
            return 0
        print(json.dumps(doc, ensure_ascii=False))
        return 0
    except (tg.Fail, StoreError, sqlite3.Error) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
