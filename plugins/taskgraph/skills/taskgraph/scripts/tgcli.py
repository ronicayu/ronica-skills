import argparse
import glob
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from contextlib import contextmanager, nullcontext
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, quote, urlencode, urlsplit

from tgstore import open_store as open_tgstore
from tgstore.base import RemoteError, ResultInput, StoreError, check_key, now
from tgstore.changes import DUE_KEYS, PRIORITIES, changeset, event_rows, normal, parse_date, priority_of

FILTERS = ("open", "in_progress", "done", "dropped", "ready", "blocked")
CLOSED = ("done", "dropped")
DROPPED_KEYS = ("dropped_why", "dropped_at")
NODE_FIELDS = (
    "id", "title", "status", "derived_status", "project", "notes", "meta", "depends_on", "blocks", "created_at", "done_at",
    "type", "parent", "children", "rollup", "late_days", "chase_due", "start", "due", "span", "conflicts", "outlook", "threats", "priority",
)
# A slim node keeps only the meta keys that graph_template.html reads outside the detail panel (drawing, grouping, filters, load, search).
SLIM_NODE_META = ("owner", "decider", "party", "contact", "lane", "team", "tags", "estimate", "chase", "likelihood", "impact", "severity", "gates")
TYPES = ("task", "milestone", "decision", "external", "objective", "risk", "issue")
PARENT_TYPES = ("task", "objective")
DATE_KEYS = ("date", "decide_by", "needed_by", "chase", "due", "start", "promised", "review", "raised")
POINTS = ("milestone", "decision", "risk")
DATE_FLAGS = ("--start", "--due", "--promised", "--due-before", "--since", "--from")
PERSON_KEYS = {"decision": "decider", "external": "party"}
INHERITED = ("lane", "team")
SORTS = ("id", "due", "late", "priority")
DATE_FIELDS = ("due", "start", "promised")
SCOPE_FIELDS = ("title", "type", "parent", "depends_on", "priority", "meta.owner", "meta.decider", "meta.party", "meta.lane", "meta.team")
RAG = ("green", "amber", "red")
MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
LEVELS = {"low": 1, "medium": 2, "high": 3}
CHANGE_BUCKETS = {
    "new": "New", "started": "Started", "completed": "Completed", "reopened": "Reopened",
    "slipped": "Slipped", "pulled_in": "Pulled in", "rescoped": "Re-scoped", "gated": "Gated", "dropped": "Dropped", "removed": "Removed",
}
VENDOR = Path(__file__).parent / "vendor"
DEFAULT_GRAPH = Path.home() / ".taskgraph" / "graph.html"
SUMMARY_MAX = 2000
RESULT_COLUMNS = ("id", "task_id", "at", "status", "kind", "attempt", "author", "body", "summary", "key")


CONTRACT = 1  # the version of the JSON contract of version, projects, graph-data and decisions; see references/cli.md


class Fail(Exception):
    pass


class OutsideConfig(Fail):
    # exit 3: TASKGRAPH_CONFIG is set and does not list the project, so no store may be opened for it
    pass


def today():
    env = os.environ.get("TASKGRAPH_TODAY")
    return date.fromisoformat(env) if env else datetime.now(timezone.utc).date()


def default_project():
    env = os.environ.get("TASKGRAPH_PROJECT")
    if env:
        return env
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip()
        if top:
            return Path(top).name
    except (OSError, subprocess.CalledProcessError):
        pass
    return Path.cwd().name


def ancestors(tasks, task_id):
    found = []
    parent = tasks[task_id]["parent"]
    while parent is not None:
        found.append(parent)
        parent = tasks[parent]["parent"]
    return found


def descendants(tasks, task_id):
    found = []
    for child in tasks[task_id]["children"]:
        found.append(child)
        found.extend(descendants(tasks, child))
    return found


def effective_deps(tasks, task, kind=None):
    deps = set(task["depends_on"])
    for a in ancestors(tasks, task["id"]):
        deps.update(tasks[a]["depends_on"])
    return sorted(d for d in deps if (tasks[d]["type"] == "risk") == (kind == "risk"))


def blocking(tasks, ids):
    return [d for d in ids if tasks[d]["type"] != "risk"]


def inherited(tasks, task, key):
    for t in [task, *(tasks[a] for a in ancestors(tasks, task["id"]))]:
        value = t["meta"].get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def due_word(task):
    return "review" if task["type"] == "risk" else "due"


def person(task):
    return task["meta"].get(PERSON_KEYS.get(task["type"], "owner"))


def is_summary(task):
    return bool(task["parts"]) or task["type"] == "objective"


def computed(task):
    return is_summary(task) or task["type"] == "milestone"


def node_status(task, deps, current):
    deps_done = [current[d] == "done" for d in deps]
    if task["type"] == "milestone":
        return "done" if deps_done and all(deps_done) else "blocked"
    if is_summary(task):
        kids = [current[c] for c in task["parts"]]
        live = [k for k in kids if k != "dropped"]
        if kids and not live:
            return "dropped"
        if live and all(k == "done" for k in live) and all(deps_done):
            return "done"
        return "in_progress" if any(k in ("in_progress", "done") for k in live) else "blocked"
    if task["status"] != "open":
        return task["status"]
    return "ready" if all(deps_done) else "blocked"


def scope_of(conn, task_id):
    """The ids that the output of one task reads, found from the parent and dependency edges alone. A task and everything it needs for its derived
    fields (its sub-tasks, its dependencies, and the tasks that depend on it, whose dependency conflicts it shows) is "full": its own sub-tasks and
    dependencies are in the scope. Its ancestors are only context: their rows and their dependencies are in the scope, their other sub-tasks are not."""
    parent = dict(conn.execute("SELECT id, parent_id FROM tasks"))
    if task_id not in parent:
        return []
    children, deps, dependents = {}, {}, {}
    for i, p in parent.items():
        if p is not None:
            children.setdefault(p, []).append(i)
    for t, d in conn.execute("SELECT task_id, depends_on FROM deps"):
        deps.setdefault(t, []).append(d)
        dependents.setdefault(d, []).append(t)
    full, context = set(), set()
    pending = [task_id, *dependents.get(task_id, ())]
    while pending:
        i = pending.pop()
        if i in full:
            continue
        full.add(i)
        pending += children.get(i, ())
        pending += deps.get(i, ())
        up = parent[i]
        while up is not None and up not in full and up not in context:
            context.add(up)
            pending += deps.get(up, ())
            up = parent[up]
    return sorted(full | context)


def load_task(conn, task_id):
    """`load` for the tasks that the output of `task_id` reads; the fields of `task_id` equal those of a full load. The other tasks in the result are
    the ones that field needs and carry no outlook. A graph whose statuses do not settle is loaded whole, as it always was."""
    ids = scope_of(conn, task_id)
    return load(conn, ids, task_id) if ids else {}


def load(conn, only=None, root=None):
    tasks = {}
    rows = conn.execute("SELECT * FROM tasks ORDER BY id") if only is None else conn.execute(
        "SELECT * FROM tasks WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id", (json.dumps(only),))
    for row in rows:
        task = dict(row)
        task["meta"] = json.loads(task["meta"])
        task["type"] = task["meta"].get("type", "task")
        task["priority"] = priority_of(task["meta"])
        task["parent"] = task.pop("parent_id")
        task["children"] = []
        task["conflicts"] = []
        task["depends_on"] = []
        task["blocks"] = []
        task["start"] = None if task["type"] in POINTS else normal(task["meta"].get("start"))
        task["due"] = normal(task["meta"].get(DUE_KEYS[task["type"]]))
        tasks[task["id"]] = task
    for task in tasks.values():
        if task["parent"] is not None:
            tasks[task["parent"]]["children"].append(task["id"])
    edges = conn.execute("SELECT task_id, depends_on FROM deps ORDER BY task_id, depends_on") if only is None else conn.execute(
        "SELECT task_id, depends_on FROM deps WHERE task_id IN (SELECT value FROM json_each(?)) ORDER BY task_id, depends_on", (json.dumps(only),))
    for task_id, dep in edges:
        tasks[task_id]["depends_on"].append(dep)
        tasks[dep]["blocks"].append(task_id)
    for task in tasks.values():
        task["parts"] = [c for c in task["children"] if tasks[c]["type"] != "risk"]
        for key in INHERITED:
            task[key] = inherited(tasks, task, key)
    effective = {i: effective_deps(tasks, t) for i, t in tasks.items()}
    current = {i: "blocked" for i in tasks}
    for _ in range(len(tasks) + 1):
        following = {i: node_status(t, effective[i], current) for i, t in tasks.items()}
        if following == current:
            break
        current = following
    else:
        if only is not None:
            return load(conn)
    day = today()
    for task in tasks.values():
        task["derived_status"] = current[task["id"]]
        task["waits_for"] = effective[task["id"]]
        deps = blocking(tasks, task["depends_on"]) if computed(task) and task["type"] != "milestone" else effective[task["id"]]
        task["blocked_by"] = sum(current[d] != "done" for d in deps)
        task["blocked_by_dropped"] = sorted(d for d in deps if current[d] == "dropped") if current[task["id"]] not in CLOSED else []
        if is_summary(task):
            leaves = [d for d in descendants(tasks, task["id"]) if not is_summary(tasks[d]) and tasks[d]["type"] != "risk" and current[d] != "dropped"]
            task["rollup"] = {"done": sum(current[d] == "done" for d in leaves), "total": len(leaves)}
        else:
            task["rollup"] = None
        unfinished = current[task["id"]] not in CLOSED
        due = parse_date(task["due"])
        task["late_days"] = (day - due).days if due and due < day and unfinished and task["type"] not in ("objective", "risk") else None
        chase = parse_date(task["meta"].get("chase")) if task["type"] == "external" else None
        task["chase_due"] = bool(chase and chase <= day and unfinished)
        task["span"] = span(tasks, task) if is_summary(task) else None
        task["threats"] = [r for r in effective_deps(tasks, task, "risk") if current[r] not in CLOSED]
    finish_derived(tasks, effective, current)
    find_conflicts(tasks, effective, current)
    remote_conflicts(conn, tasks)
    for task in tasks.values():
        task["outlook"] = outlook(tasks, task["id"]) if task["type"] in ("milestone", "objective") and root in (None, task["id"]) else None
    return tasks


def open_store(args):
    return open_tgstore(args, load)


def hops_into(tasks, task):
    found = []
    need = task["start"] or task["due"]
    for d in task["waits_for"]:
        found.append((d, need, "dependency"))
    if is_summary(task):
        found += [(c, task["due"], "child") for c in task["parts"]]
    return [(d, n, k) for d, n, k in found if tasks[d]["derived_status"] not in CLOSED]


def upstream(tasks, root):
    hops, seen, queue = [], {root}, [root]
    while queue:
        task = tasks[queue.pop(0)]
        for d, need, kind in hops_into(tasks, task):
            dep = tasks[d]
            due = dep["due"] or (dep["span"] or {}).get("end")
            hops.append({"from": d, "to": task["id"], "kind": kind, "due": due, "need": need,
                         "slack": days_between(due, need), "status": dep["derived_status"], "late_days": dep["late_days"]})
            if d not in seen:
                seen.add(d)
                queue.append(d)
    return hops


def outlook(tasks, root, hops=None):
    hops = upstream(tasks, root) if hops is None else hops
    above = {h["from"] for h in hops}
    slacks = [h["slack"] for h in hops if h["slack"] is not None]
    late = sorted(i for i in above if tasks[i]["late_days"])
    negative = sum(s < 0 for s in slacks)
    undated = sorted(i for i in above if not tasks[i]["due"] and not is_summary(tasks[i]))
    risks = sorted({r for i in above | {root} for r in tasks[i]["threats"]})
    if negative or late or tasks[root]["late_days"]:
        verdict = "at_risk"
    elif not slacks:
        verdict = "unknown" if hops else "on_track"
    else:
        verdict = "on_track"
    return {"verdict": verdict, "min_slack": min(slacks, default=None), "negative_slack": negative, "late_upstream": late, "undated": undated,
            "open_risks": risks, "driving": driving(tasks, root, hops)}


def driving(tasks, root, hops):
    into, memo, never = {}, {}, float("inf")
    for h in hops:
        into.setdefault(h["to"], []).append(h)

    def worst(node):
        if node not in memo:
            options = []
            for h in into.get(node, []):
                low, chain = worst(h["from"])
                options.append((min(low, never if h["slack"] is None else h["slack"]), h["from"], chain))
            low, _, chain = min(options, key=lambda o: o[:2]) if options else (never, None, [])
            memo[node] = (low, chain + [node])
        return memo[node]

    return worst(root)[1]


def plural(n, one, many=None):
    return f"{n} {one if n == 1 else many or one + 's'}"


def outlook_text(o):
    if o["verdict"] == "on_track":
        return "on track" + (f" — min slack {o['min_slack']:+d}d" if o["min_slack"] is not None else "")
    if o["verdict"] == "unknown":
        return "unknown — nothing upstream has a date"
    parts = []
    if o["late_upstream"]:
        parts.append(f"{len(o['late_upstream'])} late upstream ({', '.join(f'#{i}' for i in o['late_upstream'])})")
    if o["negative_slack"]:
        parts.append(plural(o["negative_slack"], "hop", "hops") + " with negative slack")
    if o["min_slack"] is not None:
        parts.append(f"min slack {o['min_slack']:+d}d")
    if o["open_risks"]:
        parts.append(plural(len(o["open_risks"]), "open risk"))
    return "at risk — " + (", ".join(parts) or "itself late")


def finish_derived(tasks, effective, current):
    memo = {}

    def finished(i):
        if i not in memo:
            task = tasks[i]
            if current[i] != "done":
                memo[i] = None
            elif not computed(task):
                memo[i] = task["done_at"]
            else:
                below = effective[i] if task["type"] == "milestone" else task["parts"] + blocking(tasks, task["depends_on"])
                memo[i] = max(filter(None, map(finished, below)), default=None)
        return memo[i]

    for task in tasks.values():
        if computed(task):
            task["done_at"] = finished(task["id"])


def span(tasks, task):
    below = [tasks[d] for d in descendants(tasks, task["id"]) if tasks[d]["type"] != "risk"]
    starts = [t["start"] or t["due"] for t in below if t["start"] or t["due"]]
    ends = [t["due"] or t["start"] for t in below if t["start"] or t["due"]]
    return {"start": min(starts), "end": max(ends)} if starts else None


def find_conflicts(tasks, effective, current):
    def flag(kind, late, needer, due, need, message):
        found = {"kind": kind, "from": late, "to": needer, "due": due, "need": need, "gap": days_between(due, need), "message": message}
        tasks[late]["conflicts"].append(dict(found, **{"with": needer}))
        if needer is not None:
            tasks[needer]["conflicts"].append(dict(found, **{"with": late}))

    for n in tasks.values():
        need = n["start"] or n["due"]
        for d in effective[n["id"]] if need else []:
            dep = tasks[d]
            if dep["due"] and dep["due"] > need and current[d] not in CLOSED:
                flag("dependency", d, n["id"], dep["due"], need, f"#{d} due {dep['due']} after #{n['id']} needs it {need}")
        parent = tasks[n["parent"]] if n["parent"] is not None else None
        if parent and parent["due"] and n["due"] and n["due"] > parent["due"] and n["type"] != "risk":
            found = {"kind": "parent", "from": n["id"], "to": parent["id"], "due": n["due"], "need": parent["due"], "gap": days_between(n["due"], parent["due"])}
            n["conflicts"].append(dict(found, **{"with": parent["id"], "message": f"#{n['id']} due {n['due']} after parent #{parent['id']} due {parent['due']}"}))
        promised = normal(n["meta"].get("promised")) if n["type"] == "external" else None
        if promised and n["due"] and promised > n["due"]:
            flag("promised", n["id"], None, promised, n["due"], f"#{n['id']} promised {promised} after needed {n['due']}")


def remote_conflicts(conn, tasks):
    # a cache of a remote store keeps the conflicts that its pull found (rule breaks made on the remote, broken meta blocks, claim conflicts)
    try:
        rows = conn.execute("SELECT task_id, message FROM remote_conflicts ORDER BY rowid").fetchall()
    except sqlite3.OperationalError:
        return
    for task_id, message in rows:
        if task_id in tasks:
            tasks[task_id]["conflicts"].append({"kind": "remote", "from": task_id, "to": None, "due": None, "need": None, "gap": 0, "message": message, "with": None})


def get(tasks, task_id):
    if task_id not in tasks:
        raise Fail(f"no such task: {task_id}")
    return tasks[task_id]


def scoped(tasks, args):
    return [t for t in tasks.values() if args.all_projects or t["project"] == args.project]


def parse_meta(pairs):
    meta = {}
    for pair in pairs or []:
        key, sep, raw = pair.partition("=")
        if not sep or not key:
            raise Fail(f"bad meta (expected key=value): {pair}")
        try:
            meta[key] = json.loads(raw)
        except ValueError:
            meta[key] = raw
    return meta


def open_gates(task):
    gates = task["meta"].get("gates")
    return {k: g for k, g in gates.items() if isinstance(g, dict)} if isinstance(gates, dict) else {}


def gate_label(key, gate):
    return gate.get("label") or key


def waiting(task):
    return "waiting: " + "; ".join(gate_label(k, g) for k, g in open_gates(task).items())


def check_priority(value, filtering=False):
    if value not in PRIORITIES and not (filtering and value == "none"):
        raise Fail("priority must be P0, P1, P2, P3 or none" if filtering else "priority must be P0, P1, P2 or P3")
    return value


def rank(task):
    # P0 first, then P1 to P3; a task without a priority comes last
    return PRIORITIES.index(task["priority"]) if task["priority"] else len(PRIORITIES)


def check_meta(meta):
    if "gates" in meta:
        raise Fail("gates is not a plain meta key; use tg gate ID KEY [--label TEXT] [--ref URL] (--clear to remove one)")
    if "priority" in meta:
        raise Fail("priority is not a meta key; use --priority P0|P1|P2|P3 (edit: --no-priority to clear it)")
    if meta.get("type", "task") not in TYPES:
        raise Fail(f"unknown type {meta['type']!r} (expected one of {', '.join(TYPES)})")
    for key in DATE_KEYS:
        if key in meta and parse_date(meta[key]) is None:
            raise Fail(f"{key} must be YYYY-MM-DD: {meta[key]!r}")


def resolve_date(value):
    if value == "today":
        return today().isoformat()
    match = re.fullmatch(r"([+-])(\d+)([dw])", value)
    if match:
        days = int(match[2]) * (7 if match[3] == "w" else 1)
        return (today() + timedelta(days=-days if match[1] == "-" else days)).isoformat()
    if parse_date(value) is None:
        raise Fail(f"date must be YYYY-MM-DD, today, or an offset like +3d / -1w: {value!r}")
    return value


def check_span(meta):
    kind = meta.get("type", "task")
    start, due = meta.get("start"), meta.get(DUE_KEYS[kind])
    if kind not in POINTS and start and due and start > due:
        raise Fail(f"start {start} is after due {due}")


def brief_task(task):
    keys = ("id", "title", "type", "derived_status", "project", "parent", "lane", "start", "due", "late_days", "priority", "blocked_by_dropped")
    return {**{k: task[k] for k in keys}, "conflict_count": len(task["conflicts"])}


def emit(args, data, text=None):
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
    elif text is not None:
        print(text)


def marker(task):
    return f"[{task['type']}] " if task["type"] != "task" else ""


def dropped_blockers(task):
    return "blocked by dropped " + ", ".join(f"#{d}" for d in task["blocked_by_dropped"])


def line(task, with_project=False, with_priority=False):
    prefix = f"{task['project']:<12} " if with_project else ""
    suffix = f"  (blocked by {task['blocked_by']})" if task["derived_status"] == "blocked" and task["blocked_by"] else ""
    if task["blocked_by_dropped"]:
        suffix += f"  ({dropped_blockers(task)})"
    if task["late_days"]:
        suffix += f"  (late {task['late_days']}d)"
    if task["chase_due"]:
        suffix += "  (chase due)"
    if task["conflicts"]:
        suffix += "  (conflict)"
    if open_gates(task):
        suffix += f"  ({waiting(task)})"
    details = [f"{due_word(task)} {task['due']}" if task["due"] else None, person(task), task["lane"]]
    details = " — " + " · ".join(str(d) for d in details if d) if any(details) else ""
    column = f"{task['priority'] or '':<3}" if with_priority else ""
    return f"{prefix}{task['id']:>4}  {task['derived_status']:<11} {column}{marker(task)}{task['title']}{details}{suffix}"


def reaches(conn, start, target):
    sql = """
    WITH RECURSIVE r(id) AS (
      SELECT :start UNION SELECT d.depends_on FROM deps d JOIN r ON d.task_id = r.id
    ) SELECT 1 FROM r WHERE id = :target
    """
    return conn.execute(sql, {"start": start, "target": target}).fetchone() is not None


def wait_edges(tasks):
    edges = {}
    for task in tasks.values():
        found = {d: "" for d in blocking(tasks, task["depends_on"])}
        for a in ancestors(tasks, task["id"]):
            for d in blocking(tasks, tasks[a]["depends_on"]):
                found.setdefault(d, f" (dependency of ancestor #{a})")
        edges[task["id"]] = [(d, found[d]) for d in sorted(found)]
        if is_summary(task):
            edges[task["id"]] += [(c, " (its child)") for c in task["parts"]]
    return edges


def cycle_groups(edges):
    # Groups of tasks that wait for each other (strongly connected, or waiting for themselves); the deadlocks that already exist.
    index, low, stack, on, groups = {}, {}, [], set(), []

    def visit(node):
        index[node] = low[node] = len(index)
        stack.append(node)
        on.add(node)
        for target, _ in edges[node]:
            if target not in index:
                visit(target)
                low[node] = min(low[node], low[target])
            elif target in on:
                low[node] = min(low[node], index[target])
        if low[node] == index[node]:
            group = set()
            while True:
                member = stack.pop()
                on.discard(member)
                group.add(member)
                if member == node:
                    break
            if len(group) > 1 or any(t == node for t, _ in edges[node]):
                groups.append(group)

    for node in edges:
        if node not in index:
            visit(node)
    return groups


def check_deadlock(conn, known=()):
    # known: deadlocks that were there before this write (a remote can hold some that tg would refuse); only a new one fails
    edges = wait_edges(load(conn))
    state = {}

    def visit(node, trail):
        state[node] = "open"
        for target, note in edges[node]:
            step = f"#{node} waits for #{target}{note}"
            if state.get(target) == "open":
                start = next((i for i, (n, _) in enumerate(trail) if n == target), len(trail))
                if any({n for n, _ in trail[start:]} | {node} <= group for group in known):
                    continue
                chain = [text for _, text in trail[start:]] + [step]
                raise Fail("deadlock: " + ", ".join(chain))
            if target not in state:
                visit(target, trail + [(node, step)])
        state[node] = "done"

    for node in edges:
        if node not in state:
            visit(node, [])


def rule_breaks(tasks):
    # (task, dependency) pairs that break the dependency rules of add_dep and place
    found = set()
    for task in tasks.values():
        for dep in task["depends_on"]:
            if tasks[dep]["project"] != task["project"] and tasks[dep]["type"] != "milestone" or dep in ancestors(tasks, task["id"]) or task["id"] in ancestors(tasks, dep):
                found.add((task["id"], dep))
    return found


def known_breaks(before):
    # what the remote already held when this write began: only a break that the write adds is refused
    return (rule_breaks(before), cycle_groups(wait_edges(before))) if before else (set(), [])


def add_dep(conn, task_id, dep_id, before=None):
    tasks = load(conn)
    get(tasks, task_id)
    get(tasks, dep_id)
    if tasks[dep_id]["derived_status"] == "dropped":
        raise Fail(f"#{dep_id} is dropped, so #{task_id} cannot depend on it")
    if tasks[task_id]["project"] != tasks[dep_id]["project"] and tasks[dep_id]["type"] != "milestone":
        raise Fail(f"#{task_id} is in project {tasks[task_id]['project']} and #{dep_id} in {tasks[dep_id]['project']}; dependencies cannot cross projects except on another project's milestone")
    if task_id in ancestors(tasks, dep_id) or dep_id in ancestors(tasks, task_id):
        raise Fail(f"#{task_id} and #{dep_id} are in the same parent chain; a task cannot depend on its ancestor or descendant")
    if reaches(conn, dep_id, task_id):
        raise Fail(f"cycle: #{task_id} depending on #{dep_id} would create a cycle")
    conn.execute("INSERT OR IGNORE INTO deps (task_id, depends_on) VALUES (?, ?)", (task_id, dep_id))
    check_deadlock(conn, known_breaks(before)[1])


def place(conn, task_id, kind, parent_id, before=None):
    tasks = load(conn)
    children = [tasks[c] for c in tasks[task_id]["children"]]
    if children and kind not in PARENT_TYPES:
        raise Fail(f"#{task_id} has children, so its type must be task or objective, not {kind}")
    if kind != "objective" and any(c["type"] == "objective" for c in children):
        raise Fail(f"#{task_id} has objective children, so its type must be objective")
    if parent_id is not None:
        parent = get(tasks, parent_id)
        if parent["project"] != tasks[task_id]["project"]:
            raise Fail(f"#{parent_id} is in project {parent['project']} and #{task_id} in {tasks[task_id]['project']}; parents cannot cross projects")
        if parent["type"] not in PARENT_TYPES:
            raise Fail(f"#{parent_id} is a {parent['type']}; parents must be a task or objective")
        if kind == "objective" and parent["type"] != "objective":
            raise Fail(f"parent of objective #{task_id} must be an objective")
        if parent_id == task_id or task_id in ancestors(tasks, parent_id):
            raise Fail(f"cycle: #{task_id} cannot be its own ancestor")
    conn.execute("UPDATE tasks SET parent_id=? WHERE id=?", (parent_id, task_id))
    known, groups = known_breaks(before)
    tasks = load(conn)
    for task in tasks.values():
        for dep in task["depends_on"]:
            if (task["id"], dep) in known:
                continue
            if tasks[dep]["project"] != task["project"] and tasks[dep]["type"] != "milestone":
                raise Fail(f"#{task['id']} in project {task['project']} depends on #{dep} in {tasks[dep]['project']}, which must stay a milestone")
            if dep in ancestors(tasks, task["id"]) or task["id"] in ancestors(tasks, dep):
                raise Fail(f"#{task['id']} depends on #{dep}, which would be its ancestor or descendant")
    check_deadlock(conn, groups)


def cmd_add(store, conn, args):
    task_id = store.resolve_id(add_task(store, conn, args))
    emit(args, load_task(conn, task_id)[task_id], task_id)


def add_task(store, conn, args):
    meta = parse_meta(args.meta)
    if args.type is not None:
        meta["type"] = args.type
    check_meta(meta)
    if meta.get("type") == "task":
        del meta["type"]
    if args.priority is not None:
        meta["priority"] = check_priority(args.priority)
    if args.start is not None:
        meta["start"] = resolve_date(args.start)
    if args.due is not None:
        meta[DUE_KEYS[meta.get("type", "task")]] = resolve_date(args.due)
    if args.promised is not None:
        if meta.get("type") != "external":
            raise Fail("--promised applies to externals only")
        meta["promised"] = resolve_date(args.promised)
    check_span(meta)
    ts = now()
    with store.write(conn):
        task_id = store.new_id(conn)
        conn.execute(
            "INSERT INTO tasks (id, project, title, notes, meta, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (task_id, args.project, args.title, args.notes, json.dumps(meta), ts, ts),
        )
        if args.parent is not None:
            place(conn, task_id, meta.get("type", "task"), args.parent, store.before)
        for dep in args.depends:
            add_dep(conn, task_id, dep, store.before)
        for blocked in args.blocks:
            add_dep(conn, blocked, task_id, store.before)
    return task_id


def cmd_dep_add(store, conn, args):
    dep_add(store, conn, args)
    emit(args, {"task_id": args.task, "depends_on": args.depends_on}, f"#{args.task} depends on #{args.depends_on}")


def dep_add(store, conn, args):
    with store.write(conn):
        add_dep(conn, args.task, args.depends_on, store.before)


def cmd_dep_rm(store, conn, args):
    dep_rm(store, conn, args)
    emit(args, {"task_id": args.task, "removed": args.depends_on}, f"#{args.task} no longer depends on #{args.depends_on}")


def dep_rm(store, conn, args):
    with store.write(conn):
        cur = conn.execute("DELETE FROM deps WHERE task_id=? AND depends_on=?", (args.task, args.depends_on))
    if cur.rowcount == 0:
        raise Fail(f"no such dependency: #{args.task} -> #{args.depends_on}")


def cmd_ls(store, conn, args):
    everything = load(conn)
    tasks = select_tasks(everything, args)
    wide = any(t["priority"] for t in tasks)  # the priority column is there only when a row has one
    emit(args, [brief_task(t) for t in tasks] if args.brief else tasks, "\n".join(line(t, args.all_projects, wide) for t in tasks))


def select_tasks(everything, args):
    tasks = scoped(everything, args)
    if args.parent is not None:
        get(everything, args.parent)
        tasks = [t for t in tasks if t["parent"] == args.parent]
    if args.type:
        tasks = [t for t in tasks if t["type"] in args.type]
    if args.search:
        needle = args.search.lower()
        tasks = [t for t in tasks if needle in t["title"].lower() or needle in t["notes"].lower()]
    for key, wanted in (("owner", args.owner), ("lane", args.lane), ("team", args.team)):
        if wanted is not None:
            tasks = [t for t in tasks if same(person(t) if key == "owner" else t[key], wanted)]
    for key, wanted in parse_meta(args.meta).items():
        tasks = [t for t in tasks if same(t[key] if key in INHERITED else t["meta"].get(key), wanted)]
    if args.due_before is not None:
        limit = resolve_date(args.due_before)
        tasks = [t for t in tasks if t["due"] and t["due"] <= limit]
    if args.priority:
        for value in args.priority:
            check_priority(value, filtering=True)
        tasks = [t for t in tasks if (t["priority"] or "none") in args.priority]
    if args.gated:
        tasks = [t for t in tasks if open_gates(t)]
    wanted = args.status
    if wanted:
        tasks = [t for t in tasks if t["derived_status"] in wanted or (t["status"] in wanted and not computed(t))]
    else:
        tasks = [t for t in tasks if t["derived_status"] not in CLOSED]
    if args.sort == "due":
        tasks.sort(key=lambda t: (t["due"] or "9999-12-31", t["id"]))
    elif args.sort == "late":
        tasks.sort(key=lambda t: (-(t["late_days"] or 0), t["due"] or "9999-12-31", t["id"]))
    elif args.sort == "priority":
        tasks.sort(key=lambda t: (rank(t), t["due"] or "9999-12-31", t["id"]))
    elif args.sort == "ready":
        tasks.sort(key=lambda t: (rank(t), t["id"]))
    return tasks


def same(actual, wanted):
    if isinstance(actual, list):
        return any(same(a, wanted) for a in actual)
    return actual is not None and str(actual).strip().lower() == str(wanted).strip().lower()


def ready_args(args):
    args.status = ["ready"]
    args.type = [t for t in TYPES if t != "risk"]
    args.parent = args.search = args.owner = args.lane = args.team = args.due_before = args.priority = None
    args.meta = []
    args.gated = False
    args.sort = "ready"
    return args


def cmd_ready(store, conn, args):
    cmd_ls(store, conn, ready_args(args))


def show_data(store, conn, tasks, task, base, found):
    """What `show` prints as JSON, and who holds the task."""

    def ref(i):
        return {k: tasks[i][k] for k in ("id", "title", "status", "derived_status")}

    holder = store.claimant_of(conn, task["id"])
    data = dict(task, depends_on=[ref(i) for i in task["depends_on"]], blocks=[ref(i) for i in task["blocks"]], baseline=base, results=found)
    if holder:
        data["claimant"] = holder
    return data, holder


def cmd_show(store, conn, args):
    tasks = load_task(conn, args.id)
    task = get(tasks, args.id)

    base = latest_baselines(conn, [task["project"]]).get(task["id"])
    found = [without_body({k: r[k] for k in RESULT_COLUMNS}) for r in result_rows(conn, "WHERE r.task_id=?", (task["id"],))]
    data, holder = show_data(store, conn, tasks, task, base, found)
    if args.brief:
        data = dict(brief_task(task), depends_on=task["depends_on"], blocks=task["blocks"])
    out = [
        f"#{task['id']} {task['title']}",
        f"type:    {task['type']}",
        *([f"priority: {task['priority']}"] if task["priority"] else []),
        f"status:  {task['derived_status']}" + (f" (claimed by {holder})" if holder else ""),
        *([f"blocked: {dropped_blockers(task).removeprefix('blocked ')}"] if task["blocked_by_dropped"] else []),
        f"project: {task['project']}",
        f"created: {task['created_at']}",
        f"done:    {task['done_at'] or '-'}",
    ]
    if task["parent"] is not None:
        out.append(f"parent:  #{task['parent']} {tasks[task['parent']]['title']}")
    if task["children"]:
        out.append("children: " + ", ".join(f"#{c}" for c in task["children"]))
    if task["rollup"]:
        out.append(f"rollup:  {task['rollup']['done']}/{task['rollup']['total']}")
    if task["start"]:
        out.append(f"start:   {task['start']}")
    if task["due"]:
        out.append(f"due:     {task['due']}")
    if task["meta"].get("promised") and task["type"] == "external":
        out.append(f"promised: {task['meta']['promised']}")
    if base and (base["due"] or task["due"]) and base["due"] != task["due"]:
        delta = days_between(base["due"], task["due"])
        out.append(f"baseline: due {base['due'] or '-'} ({base['label']})" + (f", now {delta:+d}d" if delta is not None else ""))
    if task["late_days"]:
        out.append(f"late:    {task['late_days']}d")
    if task["outlook"] and task["derived_status"] not in CLOSED:
        out.append(f"outlook: {outlook_text(task['outlook'])} (path {task['id']} for detail)")
    if task["chase_due"]:
        out.append("chase:   due")
    if task["threats"]:
        out.append("threatened by: " + ", ".join(f"#{r} {tasks[r]['title']}" for r in task["threats"]))
    if task["conflicts"]:
        out.append("conflicts:")
        out.extend(f"  {c['message']}" for c in task["conflicts"])
    if open_gates(task):
        out.append("gates:")
        out.extend(f"  waiting: {gate_label(k, g)}" + (f" ({g['ref']})" if g.get("ref") else "") + f" [{k}, since {g.get('since') or '-'}]" for k, g in open_gates(task).items())
    if task["notes"]:
        out.append(f"notes:\n{task['notes']}")
    if task["meta"]:
        out.append("meta:\n" + json.dumps(task["meta"], indent=2, ensure_ascii=False))
    for label, key in (("depends on", "depends_on"), ("blocks", "blocks")):
        out.append(f"{label}:")
        out.extend(f"  #{r['id']} [{r['derived_status']}] {r['title']}" for r in (tasks[i] for i in task[key]))
    if found:
        out.append("results:")
        for r in found:
            out.append(f"  {result_line(r, with_task=False)}")
            if r["summary"]:
                out.append("      summary: " + "\n               ".join(r["summary"].splitlines()))
    emit(args, data, "\n".join(out))


def set_status(store, conn, args, status):
    skipped, warnings = change_status(store, conn, args, status)
    if skipped is not None:
        return left_as_is(args, skipped)
    data = load_task(conn, args.id)[args.id]
    holder = store.claimant_of(conn, args.id) if status == "in_progress" else None
    if holder:
        data = dict(data, claimant=holder)
    if warnings:
        data = dict(data, warnings=warnings)
    emit(args, data, f"#{args.id} {status}" + (f" (claimed by {holder})" if holder else ""))


def change_status(store, conn, args, status):
    """Returns (task, []) when `start --if-open` left a task that is not open as it is, else (None, warnings)."""
    tasks = load_task(conn, args.id)
    task = get(tasks, args.id)
    if_open = getattr(args, "if_open", False)  # `start --if-open`: only an open task changes
    if if_open and task["status"] != "open":
        return task, []
    if is_summary(task):
        raise Fail(f"status of #{task['id']} is derived from its children")
    if task["type"] == "milestone":
        raise Fail(f"status of #{task['id']} is derived from its dependencies")
    if task["status"] == "dropped" and status != "open":
        raise Fail(f"#{task['id']} is dropped; reopen it first (tg reopen {task['id']})")
    unfinished = [d for d in effective_deps(tasks, task) if tasks[d]["derived_status"] != "done"]
    added = [d for d in getattr(store, "new_blockers", {}).get(task["id"], []) if d in tasks and tasks[d]["derived_status"] != "done"]
    if status == "in_progress" and added:
        raise Fail(f"#{task['id']} is blocked by {', '.join(f'#{d}' for d in added)}, added since the last refresh; finish or remove the dependency first")
    warnings = []
    if status == "done" and unfinished:
        warnings.append(f"#{task['id']} has unfinished dependencies: {', '.join(f'#{d}' for d in unfinished)}")
        print(f"warning: {warnings[0]}", file=sys.stderr)
    strict = status == "done" and (args.require_gates or os.environ.get("TASKGRAPH_GATES") == "refuse")
    if status == "done" and open_gates(task):
        text = f"#{task['id']} has open gates: {waiting(task).removeprefix('waiting: ')}"
        if strict:
            raise Fail(text)
        warnings.append(text)
        print(f"warning: {text}", file=sys.stderr)
    ts = now()
    with store.write(conn):
        if strict and open_gates(get(load_task(conn, args.id), args.id)):  # a gate set while this write waited for the lock
            raise Fail(f"#{args.id} has open gates: {waiting(get(load_task(conn, args.id), args.id)).removeprefix('waiting: ')}")
        if if_open and get(load_task(conn, args.id), args.id)["status"] != "open":  # closed while this write waited for the lock
            return get(load_task(conn, args.id), args.id), []
        if status == "in_progress":
            store.claim(conn, args.id)
        else:
            store.restate(conn, args.id)
        # a task that is done already keeps its done_at, so a repeated tg done changes no history
        conn.execute(
            "UPDATE tasks SET done_at=CASE WHEN ?='done' THEN (CASE WHEN status='done' AND done_at IS NOT NULL THEN done_at ELSE ? END) END,"
            " status=?, updated_at=CASE WHEN status=? THEN updated_at ELSE ? END WHERE id=?",
            (status, ts, status, status, ts, args.id),
        )
        if status == "open" and task["status"] == "dropped":
            meta = {k: v for k, v in get(load_task(conn, args.id), args.id)["meta"].items() if k not in DROPPED_KEYS}
            conn.execute("UPDATE tasks SET meta=? WHERE id=?", (json.dumps(meta), args.id))
    return None, warnings


def dependents_of(tasks, task_id):
    """The tasks that wait for `task_id` and are not closed: those that depend on it, and those that depend on a milestone that does."""
    found, queue = {}, [task_id]
    while queue:
        node = queue.pop()
        for t in tasks.values():
            if node in t["waits_for"] and t["id"] not in found and t["derived_status"] not in CLOSED:
                found[t["id"]] = t
                if t["type"] == "milestone":
                    queue.append(t["id"])
    return [found[i] for i in sorted(found)]


def drop_task(store, conn, args):
    why = (args.why or "").strip()
    if not why:
        raise Fail("tg drop needs a reason: --why TEXT")
    ts = now()
    with store.write(conn):
        tasks = load(conn)
        task = get(tasks, args.id)
        if is_summary(task) or task["type"] == "milestone":
            raise Fail(f"status of #{task['id']} is derived from its {'children' if is_summary(task) else 'dependencies'}, so it cannot be dropped")
        if task["status"] not in ("open", "in_progress"):
            raise Fail(f"#{task['id']} is {task['status']}; only an open or started task can be dropped" + (f" (tg reopen {task['id']} first)" if task["status"] == "done" else ""))
        waiting = dependents_of(tasks, task["id"])
        if waiting:
            direct = next((t for t in waiting if task["id"] in t["depends_on"]), None)
            fix = f"remove the dependency (tg dep rm {direct['id']} {task['id']})" if direct else "remove the dependency"
            needed = ", ".join(f"#{t['id']}" for t in waiting)
            raise Fail(f"#{task['id']} is needed by {needed}: {fix} or drop them first")
        meta = dict(task["meta"], dropped_why=why, dropped_at=ts)
        conn.execute("UPDATE tasks SET status='dropped', done_at=NULL, meta=?, updated_at=? WHERE id=?", (json.dumps(meta), ts, args.id))
    try:
        store.add_result(conn, args.id, ResultInput("dropped", "drop", None, None, why))
    except (StoreError, sqlite3.Error) as e:
        print(f"warning: could not comment on #{args.id}: {e}", file=sys.stderr)


def cmd_drop(store, conn, args):
    drop_task(store, conn, args)
    emit(args, load_task(conn, args.id)[args.id], f"#{args.id} dropped")


def left_as_is(args, task):
    """`start --if-open` on a task that is not open: nothing is written, and the status stays what it is."""
    emit(args, dict(task, if_open="skipped"), f"#{task['id']} is {task['status']}; --if-open left it as it is")


def feeds_nothing(tasks, scope):
    """Open tasks of one project with no parent that block nothing, when the project has a milestone or objective for
    them to feed. A summary counts: a whole epic that feeds nothing."""
    if not any(t["type"] in ("milestone", "objective") for t in scope):
        return []
    return [t for t in scope if t["type"] == "task" and t["derived_status"] not in CLOSED and t["parent"] is None and not t["blocks"]]


def feeds_nothing_by_project(tasks, scope):
    found = []
    for project in sorted({t["project"] for t in scope}):
        found += feeds_nothing(tasks, [t for t in scope if t["project"] == project])
    return found


SETTLED = "settled"  # meta key: the time settle stored this task as done; only a marked task is reopened by settle
LIST_MAX = 10


def settle_plan(tasks):
    """[(task, "done" | "open" | "unmark")]. A milestone closes only when its own dependencies exist and are all done (it
    must not close because a parent's dependencies are). A task reopens only when settle closed it: a task that a person
    closed, or that was done before it gained children, stays done."""
    todo = []
    for t in tasks.values():
        marked = SETTLED in t["meta"]
        if not computed(t):
            if marked:
                todo.append((t, "unmark"))
        elif t["derived_status"] == "done" and t["status"] != "done":
            if t["type"] != "milestone" or (t["depends_on"] and all(tasks[d]["derived_status"] == "done" for d in t["depends_on"])):
                todo.append((t, "done"))
        elif t["derived_status"] != "done" and t["status"] == "done" and marked:
            todo.append((t, "open"))
    return todo


def settle_reason(tasks, task):
    kids = task["parts"] if is_summary(task) else []
    names = lambda ids: ", ".join(f"#{i} {tasks[i]['title']}" for i in ids)
    parts = ([f"all children are done: {names(kids)}"] if kids else []) + ([f"all dependencies are done: {names(task['waits_for'])}"] if task["waits_for"] else [])
    return "; ".join(parts)


def settle_item(tasks, task, status):
    item = {"id": task["id"], "project": task["project"], "title": task["title"], "type": task["type"], "action": "done" if status == "done" else "reopened"}
    if status == "done":
        item["reason"] = settle_reason(tasks, task)
    return item


def attach_warnings(tasks, items):
    # one warning for each project that closed a milestone, on its first closed milestone
    for project in dict.fromkeys(i["project"] for i in items):
        closed = [i for i in items if i["project"] == project and i["action"] == "done" and i["type"] == "milestone"]
        orphans = feeds_nothing(tasks, [t for t in tasks.values() if t["project"] == project]) if closed else []
        if orphans:
            shown = ", ".join("#" + str(t["id"]) for t in orphans[:LIST_MAX]) + (f" … and {len(orphans) - LIST_MAX} more; see tg agenda" if len(orphans) > LIST_MAX else "")
            closed[0]["warning"] = f"{', '.join('#' + str(i['id']) for i in closed)} closed while open tasks feed no milestone: {shown}"


def settle(store, conn, dry_run=False):
    """Store the derived status of milestones and summaries: done when derived done, open again when settle closed it
    and it is no longer. With dry_run, return what would change and write nothing."""
    tasks = load(conn)
    if not settle_plan(tasks):
        return []
    if dry_run:
        items = [settle_item(tasks, t, s) for t, s in settle_plan(tasks) if s != "unmark"]
        attach_warnings(tasks, items)
        return items
    ts = now()
    with store.write(conn):
        tasks = load(conn)  # read inside the write: a change that another tg made while this one waited is not overwritten
        todo = settle_plan(tasks)
        for task, status in todo:
            meta = {k: v for k, v in task["meta"].items() if k != SETTLED}
            if status == "done":
                meta[SETTLED] = ts
            store.restate(conn, task["id"])
            if status == "unmark":
                conn.execute("UPDATE tasks SET meta=? WHERE id=?", (json.dumps(meta), task["id"]))
            else:
                conn.execute("UPDATE tasks SET status=?, done_at=?, meta=?, updated_at=? WHERE id=?",
                             (status, ts if status == "done" else None, json.dumps(meta), ts, task["id"]))
    items = []
    for task, status in todo:
        if status == "unmark":
            continue
        item = settle_item(tasks, task, status)
        items.append(item)
        last = conn.execute("SELECT kind FROM results WHERE task_id=? ORDER BY id DESC LIMIT 1", (task["id"],)).fetchone()
        if status == "done" and not (last and last["kind"] == "settle"):  # a task that settles again and again gets one comment
            try:
                store.add_result(conn, task["id"], ResultInput("done", "settle", None, None, f"Settled done by taskgraph: {item['reason']}."))
            except (StoreError, sqlite3.Error) as e:
                print(f"warning: could not comment on #{task['id']}: {e}", file=sys.stderr)
    attach_warnings(tasks, items)
    return items


def settle_lines(items, project, dry_run=False):
    lines = []
    verb = "would settle" if dry_run else "settled"
    for i in items:
        where = f"; project {i['project']}" if i["project"] != project else ""
        kind = i["type"] if i["type"] in ("milestone", "objective") else "summary"
        lines.append(f"{verb} #{i['id']} done ({kind}: {i['title']}{where})" if i["action"] == "done" else f"{verb} #{i['id']} reopened" + (f" (project {i['project']})" if where else ""))
        if i.get("warning"):
            lines.append(f"warning: {i['warning']}")
    return lines


def cmd_settle(store, conn, args):
    items = settle(store, conn, args.dry_run)
    emit(args, items, "\n".join(settle_lines(items, args.project, args.dry_run)) or "nothing to settle")


def auto_settle(store, conn, args):
    # after a write command: the line goes to stderr under --json, so stdout stays one JSON document
    try:
        items = settle(store, conn)
    except (Fail, StoreError, sqlite3.Error) as e:
        print(f"warning: settle failed: {e}; run tg settle", file=sys.stderr)
        return
    for text in settle_lines(items, args.project):
        print(text, file=sys.stderr if args.json else sys.stdout)


def cmd_gate(store, conn, args):
    cleared = set_gate(store, conn, args)
    data = load_task(conn, args.id)[args.id]
    if args.clear:
        emit(args, dict(data, cleared=cleared), f"#{args.id} gate {args.key} " + ("cleared" if cleared else "not set"))
    else:
        emit(args, data, f"#{args.id} gate {args.key} set")


def set_gate(store, conn, args):
    if args.clear and (args.label is not None or args.ref is not None or args.no_ref):
        raise Fail("--clear cannot be combined with --label, --ref or --no-ref")
    if args.ref is not None and args.no_ref:
        raise Fail("--ref and --no-ref cannot be combined")
    cleared = False
    with store.write(conn):
        task = get(load_task(conn, args.id), args.id)  # read inside the write: only this one gate key changes
        if computed(task):
            raise Fail(f"#{args.id} is a {'summary' if is_summary(task) else 'milestone'}: its status is derived, so it takes no gate")
        meta = dict(task["meta"])
        gates = meta.get("gates", {})
        if not isinstance(gates, dict):
            raise Fail(f"meta key gates of #{args.id} is not an object")
        gates = dict(gates)
        if args.clear:
            cleared = gates.pop(args.key, None) is not None
            new = gates
        else:
            old = gates.get(args.key) if isinstance(gates.get(args.key), dict) else {}
            new = dict(gates, **{args.key: {
                "label": args.label if args.label is not None else old.get("label") or args.key,
                "ref": None if args.no_ref else args.ref if args.ref is not None else old.get("ref"),
                "since": old.get("since") or now(),
            }})
        if new != task["meta"].get("gates", {}):  # a repeat of the same call writes nothing
            if new:
                meta["gates"] = new
            else:
                meta.pop("gates", None)
            conn.execute("UPDATE tasks SET meta=?, updated_at=? WHERE id=?", (json.dumps(meta), now(), args.id))
    return cleared


def cmd_start(store, conn, args):
    set_status(store, conn, args, "in_progress")


def cmd_done(store, conn, args):
    set_status(store, conn, args, "done")


def cmd_reopen(store, conn, args):
    set_status(store, conn, args, "open")


def cmd_edit(store, conn, args):
    edit_task(store, conn, args)
    emit(args, load_task(conn, args.id)[args.id], f"#{args.id} updated")


def edit_task(store, conn, args):
    if args.parent is not None and args.no_parent:
        raise Fail("--parent and --no-parent cannot be combined")
    changes = parse_meta(args.meta)
    if args.type is not None:
        changes["type"] = args.type
    check_meta(changes)
    if args.priority is not None and args.no_priority:
        raise Fail("--priority and --no-priority cannot be combined")
    if args.priority is not None:
        check_priority(args.priority)
    with store.write(conn):
        task = get(load_task(conn, args.id), args.id)  # read inside the write: a task that another tg changed while this one waited is not overwritten
        meta = {**task["meta"], **changes}
        for key in args.unset_meta:
            meta.pop(key, None)
        if meta.get("type") == "task":
            del meta["type"]
        if args.priority is not None:
            meta["priority"] = args.priority
        if args.no_priority:
            meta.pop("priority", None)
        parent = None if args.no_parent else task["parent"] if args.parent is None else args.parent
        conn.execute(
            "UPDATE tasks SET title=?, notes=?, meta=?, updated_at=? WHERE id=?",
            (args.title if args.title is not None else task["title"], args.notes if args.notes is not None else task["notes"], json.dumps(meta), now(), args.id),
        )
        place(conn, args.id, meta.get("type", "task"), parent, store.before)


def cmd_rm(store, conn, args):
    data, text = remove_task(store, conn, args)
    emit(args, data, text)


def remove_task(store, conn, args):
    tasks = load(conn)
    get(tasks, args.id)
    below = descendants(tasks, args.id)
    if below and not args.recursive:
        raise Fail(f"#{args.id} has {len(tasks[args.id]['children'])} children; pass --recursive to delete the whole subtree")
    doomed = [args.id, *below]
    with store.write(conn):
        conn.execute(f"DELETE FROM tasks WHERE id IN ({','.join('?' * len(doomed))})", doomed)
    data = {"deleted": args.id, **({"descendants": below} if below else {})}
    return data, f"deleted #{args.id}" + (f" and {len(below)} descendants" if below else "")


def subtree(tasks, task_id, kids, seen, via=None):
    task = tasks[task_id]
    node = {"id": task_id, "title": task["title"], "type": task["type"], "derived_status": task["derived_status"], "children": []}
    if via:
        node["via"] = via
    if task_id in seen:
        node["repeat"] = True
        return node
    seen.add(task_id)
    node["children"] = [subtree(tasks, i, kids, seen, v) for i, v in kids(task)]
    return node


def render(node, depth=0):
    mark = " (see above)" if node.get("repeat") else ""
    kind = f"[{node['type']}] " if node["type"] != "task" else ""
    part = "(part of) " if node.get("via") == "parent" else ""
    yield f"{'  ' * depth}{part}[{node['derived_status']}] #{node['id']} {kind}{node['title']}{mark}"
    for child in node["children"]:
        yield from render(child, depth + 1)


def upward(task):
    return [(b, "blocks") for b in task["blocks"]] + ([(task["parent"], "parent")] if task["parent"] is not None else [])


def paths_up(tasks, task_id, via=None):
    here = {"id": task_id, "title": tasks[task_id]["title"], "via": via}
    steps = upward(tasks[task_id])
    if not steps:
        return [[here]]
    return [[here] + path for b, v in steps for path in paths_up(tasks, b, v)]


def cmd_why(store, conn, args):
    tasks = load(conn)
    get(tasks, args.id)
    text = "\n".join(render(subtree(tasks, args.id, upward, set())))
    emit(args, paths_up(tasks, args.id), text)


def cmd_tree(store, conn, args):
    tasks = load(conn)
    key = "children" if args.children else "depends_on"

    def kids(task):
        return [(i, None) for i in task[key]]

    if args.id is not None:
        roots = [get(tasks, args.id)["id"]]
    elif args.children:
        roots = [t["id"] for t in tasks.values() if t["project"] == args.project and (t["parent"] is None or tasks[t["parent"]]["project"] != args.project)]
    else:
        tops = [t for t in tasks.values() if t["project"] == args.project and not any(tasks[b]["project"] == args.project for b in t["blocks"])]
        roots = [t["id"] for t in tops if t["depends_on"] or t["type"] in ("milestone", "objective")] or [t["id"] for t in tops]
    seen = set()
    nodes = [subtree(tasks, r, kids, seen) for r in roots]
    emit(args, nodes, "\n".join(l for n in nodes for l in render(n)))


def cmd_path(store, conn, args):
    tasks = load(conn)
    root = get(tasks, args.id)
    hops = upstream(tasks, root["id"])
    o = outlook(tasks, root["id"], hops)
    chain = o["driving"]
    into = {}
    for h in hops:
        into.setdefault(h["to"], []).append(h)
    head = f"#{root['id']} {marker(root)}{root['title']}" + (f" — due {root['due']}" if root["due"] else "")
    out, seen = [head], {root["id"]}

    def walk(node, depth):
        for h in sorted(into.get(node, []), key=lambda h: (h["slack"] if h["slack"] is not None else float("inf"), h["from"])):
            dep = tasks[h["from"]]
            parts = [f"due {h['due']}" if h["due"] else "no due date"]
            if h["need"]:
                parts.append(f"needed {h['need']}")
            if h["slack"] is not None:
                parts.append(f"slack {h['slack']:+d}d")
            if dep["late_days"]:
                parts.append(f"late {dep['late_days']}d")
            part = "(part of) " if h["kind"] == "child" else ""
            again = " (see above)" if h["from"] in seen else ""
            out.append(f"{'  ' * depth}{part}#{dep['id']} {marker(dep)}{dep['title']} [{dep['derived_status']}] — " + " · ".join(parts) + again)
            if not again:
                seen.add(h["from"])
                walk(h["from"], depth + 1)

    walk(root["id"], 1)
    if len(chain) > 1:
        out.append("driving: " + " → ".join(f"#{i}" for i in chain))
    out.append("verdict: " + outlook_text(o))
    emit(args, {"id": root["id"], "due": root["due"], "hops": hops, "driving": chain, **o}, "\n".join(out))


def cmd_deps(store, conn, args):
    tasks = load(conn)
    rows = []
    for t in scoped(tasks, args):
        need = t["start"] or t["due"]
        for d in blocking(tasks, t["depends_on"]):
            dep = tasks[d]
            if args.open and dep["derived_status"] in CLOSED:
                continue
            if args.cross:
                side = (lambda x: (person(x) if args.cross == "owner" else x[args.cross]) or "Unassigned")
                if str(side(dep)).lower() == str(side(t)).lower():
                    continue
            rows.append((dep, t, days_between(dep["due"], need)))
    rows.sort(key=lambda r: (r[2] if r[2] is not None else float("inf"), r[0]["id"], r[1]["id"]))
    data = [{"from": who(d), "to": who(t), "due": d["due"], "need": t["start"] or t["due"], "slack": slack} for d, t, slack in rows]
    text = [f"{who_text(d, True)} → {who_text(t, True)}" + (f" · slack {slack:+d}d" if slack is not None else "") for d, t, slack in rows]
    emit(args, data, "\n".join(text) or "no dependencies")


def cmd_date(store, conn, args):
    given = {"start": args.start, "due": args.due, "promised": args.promised}
    setting = {n for n, v in given.items() if v is not None}
    if not setting and not args.clear:
        raise Fail("nothing to change (pass --start, --due, --promised or --clear)")
    if setting & set(args.clear):
        raise Fail("cannot set and clear the same date")
    with store.write(conn):
        task = get(load_task(conn, args.id), args.id)  # read inside the write, as cmd_edit does
        meta = dict(task["meta"])
        keys = {"start": "start", "due": DUE_KEYS[task["type"]], "promised": "promised"}
        if "promised" in setting | set(args.clear) and task["type"] != "external":
            raise Fail(f"promised applies to externals, but #{task['id']} is a {task['type']}")
        for name in setting:
            meta[keys[name]] = resolve_date(given[name])
        for name in args.clear:
            meta.pop(keys[name], None)
        check_span(meta)
        conn.execute("UPDATE tasks SET meta=?, updated_at=? WHERE id=?", (json.dumps(meta), now(), args.id))
    data = load_task(conn, args.id)[args.id]
    text = f"#{args.id} start {data['start'] or '-'} due {data['due'] or '-'}"
    if data["type"] == "external":
        text += f" promised {data['meta'].get('promised') or '-'}"
    emit(args, data, text)


def who(task):
    return {"id": task["id"], "title": task["title"], "type": task["type"], "derived_status": task["derived_status"],
            "person": person(task), "lane": task["lane"], "team": task["team"]}


def who_text(task, status=False):
    tags = " · ".join(str(x) for x in (person(task), task["lane"]) if x)
    return f"#{task['id']} {marker(task)}{task['title']}" + (f" [{task['derived_status']}]" if status else "") + (f" ({tags})" if tags else "")


def conflict_items(tasks, items):
    shown, found = {t["id"] for t in items}, {}
    for t in items:
        for c in t["conflicts"]:
            key = (c["kind"], c["from"], c["to"]) if c["kind"] != "remote" else (c["kind"], c["message"])
            if key not in found and (c["from"] in shown or c["to"] in shown):
                found[key] = c
    rows = sorted(found.values(), key=lambda c: (c["gap"], c["from"], c["to"] or 0))
    data = [{"kind": c["kind"], "from": who(tasks[c["from"]]), "to": who(tasks[c["to"]]) if c["to"] else None,
             "due": c["due"], "need": c["need"], "gap": c["gap"], "message": c["message"]} for c in rows]
    words = {"dependency": ("due", "needed"), "parent": ("due", "parent due"), "promised": ("promised", "needed")}
    text = []
    for c in rows:
        if c["kind"] == "remote":
            text.append(c["message"])
            continue
        left = who_text(tasks[c["from"]]) + (f" → {who_text(tasks[c['to']])}" if c["to"] else "")
        due_word, need_word = words[c["kind"]]
        text.append(f"{left}: {due_word} {c['due']}, {need_word} {c['need']}, gap {c['gap']:+d}d")
    return data, text


def agenda_line(task, note):
    person = task["meta"].get({"decision": "decider", "external": "party"}.get(task["type"], "owner"))
    parts = [f"{due_word(task)} {task['due']}" if task["due"] else f"no {due_word(task)} date"]
    parts += [x for x in (task["priority"], person, note) if x]
    return f"#{task['id']} {marker(task)}{task['title']} — " + " · ".join(parts)


def cmd_agenda(store, conn, args):
    day = today()
    limit = (day + timedelta(days=args.within)).isoformat()
    tasks = load(conn)
    items = [t for t in scoped(tasks, args) if t["derived_status"] not in CLOSED and (not args.type or t["type"] in args.type)]
    by_due = lambda t: (t["due"] or "9999-12-31", t["id"])
    buckets = {
        "late": sorted((t for t in items if t["late_days"]), key=lambda t: (-t["late_days"], t["id"])),
        "at_risk": sorted((t for t in items if t["outlook"] and t["outlook"]["verdict"] == "at_risk"), key=by_due),
        "late_start": sorted((t for t in items if t["status"] == "open" and not computed(t) and t["start"] and t["start"] < day.isoformat()), key=lambda t: (t["start"], t["id"])),
        "conflicts": sorted((t for t in items if t["conflicts"]), key=by_due),
        "due_soon": sorted((t for t in items if t["due"] and day.isoformat() <= t["due"] <= limit), key=by_due),
        "chase_due": sorted((t for t in items if t["chase_due"]), key=lambda t: (t["meta"]["chase"], t["id"])),
        "review_due": sorted((t for t in items if t["type"] == "risk" and t["due"] and t["due"] <= day.isoformat()), key=by_due),
        "missing_date": [t for t in items if t["type"] in ("decision", "external", "risk", "issue") and not t["due"]],
        "feeds_nothing": [t for t in feeds_nothing_by_project(tasks, scoped(tasks, args)) if not args.type or t["type"] in args.type],
    }
    notes = {
        "late": lambda t: f"late {t['late_days']}d",
        "at_risk": lambda t: outlook_text(t["outlook"]).removeprefix("at risk — "),
        "late_start": lambda t: f"start {t['start']}, still {t['derived_status']}",
        "due_soon": lambda t: None,
        "chase_due": lambda t: f"chase {t['meta']['chase']}",
        "review_due": lambda t: "/".join(str(t["meta"][k]) for k in ("likelihood", "impact") if t["meta"].get(k)) or None,
        "missing_date": lambda t: None,
        "feeds_nothing": lambda t: None,
    }
    headings = {"late": "Late", "at_risk": "At risk", "late_start": "Should have started", "conflicts": "Conflicts", "due_soon": f"Due in {args.within} days", "chase_due": "Chase due", "review_due": "Risk review due", "missing_date": "Missing date", "feeds_nothing": "Feeds no milestone"}
    conflict_data, conflict_text = conflict_items(tasks, buckets["conflicts"])
    out = []
    for name, found in buckets.items():
        lines = conflict_text if name == "conflicts" else [agenda_line(t, notes[name](t)) for t in found]
        if lines:
            out += [headings[name], *(f"  {l}" for l in lines), ""]
    data = {name: [dict(brief_task(t), outlook=t["outlook"]) if name == "at_risk" else brief_task(t) for t in found] for name, found in buckets.items()}
    data["conflicts"] = conflict_data
    emit(args, data, "\n".join(out).rstrip() or "nothing needs attention")


def resolve_since(value):
    return resolve_date("-" + value if re.fullmatch(r"\d+[dw]", value) else value)


def net_changes(rows):
    first, last = {}, {}
    for r in rows:
        first.setdefault(r["field"], json.loads(r["old"]) if r["old"] is not None else None)
        last[r["field"]] = json.loads(r["new"]) if r["new"] is not None else None
    return {f: (first[f], last[f]) for f in first if first[f] != last[f]}


def describe(field, old, new):
    name = field.removeprefix("meta.").replace("_", " ")
    if field == "depends_on":
        gone, came = sorted(set(old or []) - set(new or [])), sorted(set(new or []) - set(old or []))
        return "depends on " + " ".join([*(f"+#{i}" for i in came), *(f"-#{i}" for i in gone)])
    if field == "meta.gates":
        old, new = old or {}, new or {}
        gone, came = sorted(old.keys() - new.keys()), sorted(new.keys() - old.keys())
        moved = sorted(k for k in old.keys() & new.keys() if old[k] != new[k])
        return "gates " + " ".join([*(f"+{k}" for k in came), *(f"~{k}" for k in moved), *(f"-{k}" for k in gone)])
    if field == "parent":
        return f"parent {f'#{old}' if old else '-'} → {f'#{new}' if new else '-'}"
    if field == "title":
        return f"title {json.dumps(old, ensure_ascii=False)} → {json.dumps(new, ensure_ascii=False)}"
    return f"{name} {old if old is not None else '-'} → {new if new is not None else '-'}"


def cmd_changes(store, conn, args):
    since = resolve_since(args.since)
    found, text = collect_changes(conn, load(conn), args, since)
    out = [f"Changes since {since}"]
    for name, heading in CHANGE_BUCKETS.items():
        if text[name]:
            out += ["", heading, *(f"  {t}" for t in text[name])]
    emit(args, {"since": since, **found}, "\n".join(out) if len(out) > 1 else f"no changes since {since}")


def collect_changes(conn, tasks, args, since):
    rows = [r for r in conn.execute("SELECT * FROM events WHERE at >= ? ORDER BY id", (since + "T00:00:00Z",)) if args.all_projects or r["project"] == args.project]
    by_task = {}
    for r in rows:
        by_task.setdefault(r["task_id"], []).append(r)
    found = {name: [] for name in CHANGE_BUCKETS}
    text = {name: [] for name in CHANGE_BUCKETS}
    for task_id, events in by_task.items():
        fields = {e["field"] for e in events}
        if "removed" in fields:
            if "created" not in fields:
                title = json.loads(next(e["old"] for e in events if e["field"] == "removed"))
                found["removed"].append({"id": task_id, "title": title, "project": events[0]["project"]})
                text["removed"].append(f"#{task_id} {title}")
            continue
        task = tasks.get(task_id)
        if task is None:
            continue
        if "created" in fields:
            found["new"].append(brief_task(task))
            text["new"].append(agenda_line(task, None))
            continue
        net = net_changes(e for e in events if e["field"] not in ("created", "removed"))
        old_status, new_status = net.get("status", (None, None))
        if new_status == "in_progress" and old_status == "open":
            found["started"].append(brief_task(task))
            text["started"].append(agenda_line(task, None))
        if new_status == "dropped" and old_status != "dropped":
            found["dropped"].append(brief_task(task))
            text["dropped"].append(agenda_line(task, None))
        if old_status in CLOSED and new_status not in CLOSED:
            found["reopened"].append(brief_task(task))
            text["reopened"].append(agenda_line(task, None))
        scope = []
        for field in DATE_FIELDS:
            if field not in net:
                continue
            old, new = net[field]
            if old and new:
                days = (date.fromisoformat(new) - date.fromisoformat(old)).days
                bucket = "slipped" if days > 0 else "pulled_in"
                found[bucket].append(dict(brief_task(task), field=field, **{"from": old, "to": new, "days": days}))
                text[bucket].append(f"#{task_id} {marker(task)}{task['title']} — {field} {old} → {new} ({days:+d}d)")
            else:
                scope.append({"field": field, "from": old, "to": new})
        scope += [{"field": f, "from": net[f][0], "to": net[f][1]} for f in SCOPE_FIELDS if f in net]
        if "meta.gates" in net:
            found["gated"].append(dict(brief_task(task), changes=[{"field": "meta.gates", "from": net["meta.gates"][0], "to": net["meta.gates"][1]}]))
            text["gated"].append(f"#{task_id} {marker(task)}{task['title']} — " + describe("meta.gates", *net["meta.gates"]))
        if scope:
            found["rescoped"].append(dict(brief_task(task), changes=scope))
            text["rescoped"].append(f"#{task_id} {marker(task)}{task['title']} — " + "; ".join(describe(c["field"], c["from"], c["to"]) for c in scope))
    for task in scoped(tasks, args):
        if task["derived_status"] == "done" and task["done_at"] and task["done_at"] >= since + "T00:00:00Z":
            found["completed"].append(dict(brief_task(task), done_at=task["done_at"]))
            text["completed"].append(f"#{task['id']} {marker(task)}{task['title']} — done {task['done_at'][:10]}")
    return found, text


def baseline_labels(conn, project):
    sql = "SELECT label, MIN(at) AS at, COUNT(*) AS tasks FROM baselines WHERE project=? GROUP BY label ORDER BY at, label"
    return [dict(r) for r in conn.execute(sql, (project,))]


def baseline_rows(conn, project, label=None):
    labels = baseline_labels(conn, project)
    if label is None:
        if not labels:
            return None, {}
        label = labels[-1]["label"]
    elif label not in {l["label"] for l in labels}:
        raise Fail(f"no baseline {label!r} in project {project}")
    rows = conn.execute("SELECT * FROM baselines WHERE project=? AND label=?", (project, label))
    return label, {r["task_id"]: dict(r) for r in rows}


def latest_baselines(conn, projects):
    found = {}
    for project in projects:
        label, rows = baseline_rows(conn, project)
        found.update({i: {"label": label, "start": r["start"], "due": r["due"]} for i, r in rows.items()})
    return found


def days_between(old, new):
    return (date.fromisoformat(new) - date.fromisoformat(old)).days if old and new else None


def cmd_baseline_set(store, conn, args):
    label = args.label or today().isoformat()
    tasks = [t for t in load(conn).values() if t["project"] == args.project]
    if not tasks:
        raise Fail(f"project {args.project} has no tasks to baseline")
    with conn:
        if any(l["label"] == label for l in baseline_labels(conn, args.project)):
            if not args.replace:
                raise Fail(f"baseline {label!r} exists; pass --replace or choose another --label")
            conn.execute("DELETE FROM baselines WHERE project=? AND label=?", (args.project, label))
        ts = now()
        conn.executemany(
            "INSERT INTO baselines (project, label, at, task_id, title, type, start, due) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(args.project, label, ts, t["id"], t["title"], t["type"], t["start"], t["due"]) for t in tasks],
        )
    emit(args, {"label": label, "at": ts, "tasks": len(tasks)}, f"baseline {label!r}: {len(tasks)} tasks")


def cmd_baseline_ls(store, conn, args):
    labels = baseline_labels(conn, args.project)
    emit(args, labels, "\n".join(f"{l['label']:<24} {l['at'][:10]}  {l['tasks']} tasks" for l in labels) or "no baselines")


def cmd_baseline_rm(store, conn, args):
    with conn:
        cur = conn.execute("DELETE FROM baselines WHERE project=? AND label=?", (args.project, args.label))
    if cur.rowcount == 0:
        raise Fail(f"no baseline {args.label!r} in project {args.project}")
    emit(args, {"removed": args.label}, f"removed baseline {args.label!r}")


def cmd_baseline_diff(store, conn, args):
    label, base = baseline_rows(conn, args.project, args.label)
    if label is None:
        raise Fail(f"project {args.project} has no baseline; run baseline set first")
    at = next(l["at"] for l in baseline_labels(conn, args.project) if l["label"] == label)
    tasks = {i: t for i, t in load(conn).items() if t["project"] == args.project}
    moved, lanes = [], {}
    for i, t in tasks.items():
        if i not in base:
            continue
        for field in ("due", "start"):
            old, new = base[i][field], t[field]
            if old == new:
                continue
            days = days_between(old, new)
            moved.append(dict(brief_task(t), field=field, baseline=old, now=new, days=days))
            if field == "due" and days:
                lane = lanes.setdefault(t["lane"] or "Unassigned", {"lane": t["lane"] or "Unassigned", "later": 0, "earlier": 0, "max_days": 0})
                lane["later" if days > 0 else "earlier"] += 1
                lane["max_days"] = max(lane["max_days"], days)
    moved.sort(key=lambda m: (m["type"] != "milestone", m["field"] != "due", -(m["days"] or 0), m["id"]))
    added = [brief_task(t) for i, t in tasks.items() if i not in base]
    removed = [{"id": i, "title": r["title"], "type": r["type"]} for i, r in sorted(base.items()) if i not in tasks]
    lane_rows = sorted(lanes.values(), key=lambda l: (l["lane"] == "Unassigned", l["lane"].lower()))

    def shift(m):
        delta = f" ({m['days']:+d}d)" if m["days"] is not None else ""
        return f"#{m['id']} {'[milestone] ' if m['type'] == 'milestone' else ''}{m['title']} — {m['field']} {m['baseline'] or '-'} → {m['now'] or '-'}{delta}"

    out = [f"Baseline {label!r} (set {at[:10]}) vs now"]
    if moved:
        out += ["", "Moved", *(f"  {shift(m)}" for m in moved)]
    if added:
        out += ["", "Added since baseline", *(f"  #{t['id']} {t['title']}" for t in added)]
    if removed:
        out += ["", "Removed since baseline", *(f"  #{t['id']} {t['title']}" for t in removed)]
    if lane_rows:
        out += ["", "By lane", *(f"  {l['lane']}: {l['later']} later (max {l['max_days']:+d}d), {l['earlier']} earlier" for l in lane_rows)]
    if len(out) == 1:
        out.append("no changes")
    emit(args, {"label": label, "at": at, "moved": moved, "added": added, "removed": removed, "lanes": lane_rows}, "\n".join(out))



def without_body(row):
    return {k: v for k, v in row.items() if k != "body"}


def result_word(name, value):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise Fail(f"{name} must be one word of letters, digits, _ or -: {value!r}")
    return value


def read_text_option(args, name):
    text, path = getattr(args, name), getattr(args, name + "_file")
    if text is not None and path is not None:
        raise Fail(f"--{name} and --{name}-file cannot be combined")
    if path is None:
        return text or ""
    try:
        if path == "-":
            return sys.stdin.buffer.read().decode("utf-8")
        return Path(path).expanduser().read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Fail(f"cannot read {name} from {path}: {e}")


def result_line(row, with_task=True):
    parts = [f"#{row['id']}", f"#{row['task_id']}" if with_task else None, row["at"], row["kind"], row["status"]]
    if row["attempt"] is not None:
        parts.append(f"attempt {row['attempt']}")
    if row["author"]:
        parts.append(f"by {row['author']}")
    return " ".join(p for p in parts if p)


def result_rows(conn, where="", params=()):
    sql = f"SELECT r.*, t.project, t.title FROM results r JOIN tasks t ON t.id = r.task_id {where} ORDER BY r.id"
    rows = [dict(r) for r in conn.execute(sql, params)]
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_results'").fetchone():
        # a GitHub cache: a local row sorts after the remote row it was added after
        after = dict(conn.execute("SELECT id, after FROM local_results").fetchall())
        rows.sort(key=lambda r: (after[r["id"]], 1, r["id"]) if r["id"] in after else (r["id"], 0, 0))
    return rows


def cmd_result_add(store, conn, args):
    row = add_result_row(store, conn, args)
    suffix = f", attempt {row['attempt']}" if row["attempt"] is not None else ""
    text = f"result #{row['id']} already on #{args.id} (key {args.key})" if row.get("existing") else f"result #{row['id']} added to #{args.id} ({args.kind} {args.status}{suffix})"
    emit(args, without_body(row) if args.brief else row, text)


def add_result_row(store, conn, args):
    status = result_word("--status", args.status)
    kind = result_word("--kind", args.kind)
    if args.attempt is not None and args.attempt < 1:
        raise Fail(f"--attempt must be a positive integer: {args.attempt}")
    if args.body_file == "-" and args.summary_file == "-":
        raise Fail("--body-file and --summary-file cannot both read stdin")
    body = read_text_option(args, "body")
    summary = read_text_option(args, "summary").strip()
    if len(summary) > SUMMARY_MAX:
        raise Fail(f"--summary has {len(summary):,} characters; the limit is {SUMMARY_MAX:,}. A summary is a few lines.")
    try:
        key = check_key(args.key)
    except StoreError as e:
        raise Fail(str(e))
    return store.add_result(conn, args.id, ResultInput(status, kind, args.attempt, args.by, body, summary, key))


def cmd_result_ls(store, conn, args):
    where, params = [], []
    if args.id is not None:
        if conn.execute("SELECT 1 FROM tasks WHERE id=?", (args.id,)).fetchone() is None:
            raise Fail(f"no such task: {args.id}")
        where.append("r.task_id=?")
        params.append(args.id)
    elif not args.all_projects:
        where.append("t.project=?")
        params.append(args.project)
    for column, wanted in (("kind", args.kind), ("attempt", args.attempt), ("status", args.status)):
        if wanted is not None:
            where.append(f"r.{column}=?")
            params.append(wanted)
    rows = result_rows(conn, ("WHERE " + " AND ".join(where)) if where else "", params)
    if args.latest:
        newest = {r["task_id"]: r["id"] for r in rows}
        rows = [r for r in rows if newest[r["task_id"]] == r["id"]]
    if args.id is not None:
        rows = [{k: r[k] for k in RESULT_COLUMNS} for r in rows]
    if args.brief:
        rows = [without_body(r) for r in rows]
    out = []
    for r in rows:
        out.append(result_line(r))
        if r.get("summary"):
            out.append("    summary: " + "\n             ".join(r["summary"].splitlines()))
        out.extend(f"    {l}" for l in r.get("body", "").splitlines())
    emit(args, rows, "\n".join(out) or "(no results)")


def level(value):
    if isinstance(value, (int, float)):
        return value
    return LEVELS.get(str(value).strip().lower(), 0) if value is not None else 0


def risk_score(task):
    return level(task["meta"].get("likelihood")) * level(task["meta"].get("impact"))


def worst(rags):
    return max(rags, key=RAG.index, default="green")


def group_name(task, by):
    value = person(task) if by == "owner" else task["project"] if by == "project" else task[by]
    return str(value) if value else "Unassigned"


def group_status(tasks, items, day, limit):
    red, amber = [], []
    for t in items:
        if t["derived_status"] in CLOSED:
            continue
        ref = f"#{t['id']} {t['title']}"
        if t["late_days"]:
            red.append(f"{ref} late {t['late_days']}d")
        if t["outlook"] and t["outlook"]["verdict"] == "at_risk":
            red.append(f"{ref} at risk")
        if t["type"] == "issue" and level(t["meta"].get("severity")) >= 3:
            red.append(f"{ref} high-severity issue open")
        if t["conflicts"]:
            amber.append(f"{ref} date conflict")
        if t["due"] and day <= t["due"] <= limit and t["derived_status"] == "blocked":
            amber.append(f"{ref} due {t['due']} and still blocked")
        if t["status"] == "open" and not computed(t) and t["start"] and t["start"] < day:
            amber.append(f"{ref} should have started {t['start']}")
        if t["chase_due"]:
            amber.append(f"{ref} chase due")
        if t["type"] == "risk" and (risk_score(t) >= 9 or (t["due"] and t["due"] <= day)):
            amber.append(f"{ref} " + ("high/high risk open" if risk_score(t) >= 9 else "risk review due"))
        if t["type"] == "issue" and level(t["meta"].get("severity")) < 3:
            amber.append(f"{ref} issue open")
    return ("red" if red else "amber" if amber else "green"), red + amber


def node_rag(tasks, task, day, limit):
    if not is_summary(task):
        return group_status(tasks, [task], day, limit)[0]
    below = [tasks[d] for d in descendants(tasks, task["id"]) if not is_summary(tasks[d])]
    return group_status(tasks, below + ([task] if task["outlook"] else []), day, limit)[0]


def asks_for(tasks, day, limit):
    asks = []
    for t in tasks:
        if t["derived_status"] in CLOSED:
            continue
        who_ = person(t)
        tag = f" ({who_})" if who_ else ""
        if t["type"] == "decision" and (not t["due"] or t["late_days"] or t["due"] <= limit):
            when = f"by {t['due']}" + (f", {t['late_days']}d late" if t["late_days"] else "") if t["due"] else "no decide-by date"
            asks.append({"kind": "decide", "id": t["id"], "text": f"Decide #{t['id']} {t['title']}{tag}: {when}"})
        if t["type"] == "external":
            promised = normal(t["meta"].get("promised"))
            why = [f"late {t['late_days']}d" if t["late_days"] else None, "chase due" if t["chase_due"] else None,
                   f"promised {promised} after needed {t['due']}" if promised and t["due"] and promised > t["due"] else None]
            if any(why):
                asks.append({"kind": "chase", "id": t["id"], "text": f"Chase #{t['id']} {t['title']}{tag}: " + ", ".join(w for w in why if w)})
        if t["type"] == "issue":
            sev = t["meta"].get("severity")
            asks.append({"kind": "resolve", "id": t["id"], "text": f"Resolve #{t['id']} {t['title']}{tag}" + (f": severity {sev}" if sev else "") + (f", due {t['due']}" if t["due"] else "")})
    return asks


def cmd_report(store, conn, args):
    day = today().isoformat()
    limit = (today() + timedelta(days=args.within)).isoformat()
    since = resolve_since(args.since)
    tasks = load(conn)
    scope = scoped(tasks, args)
    base = latest_baselines(conn, {t["project"] for t in scope})
    found, _ = collect_changes(conn, tasks, args, since)
    counts = {name: len(found[name]) for name in CHANGE_BUCKETS}
    slips = [c["days"] for c in found["slipped"] if c["field"] == "due"]

    milestones = []
    for t in sorted((t for t in scope if t["type"] == "milestone" and t["derived_status"] not in CLOSED), key=lambda t: (t["due"] or "9999-12-31", t["id"])):
        o = t["outlook"]
        rag = "red" if o["verdict"] == "at_risk" else "amber" if o["verdict"] == "unknown" or not t["due"] else "green"
        b = base.get(t["id"])
        drift = days_between(b["due"], t["due"]) if b else None
        milestones.append(dict(brief_task(t), rag=rag, outlook=o, baseline_days=drift))

    groups = {}
    for t in scope:
        if not is_summary(t):
            groups.setdefault(group_name(t, args.by), []).append(t)
    rows = []
    for name, items in groups.items():
        rag, reasons = group_status(tasks, items, day, limit)
        leaves = [t for t in items if t["type"] not in ("milestone", "risk")]
        upcoming = sorted((t for t in items if t["derived_status"] not in CLOSED and t["due"] and t["type"] != "risk"),
                          key=lambda t: (t["type"] != "milestone", t["due"], t["id"]))
        nxt = upcoming[0] if upcoming else None
        rows.append({
            "name": name, "rag": rag, "reasons": reasons,
            "rollup": {"done": sum(t["derived_status"] == "done" for t in leaves), "total": sum(t["derived_status"] != "dropped" for t in leaves)},
            "dropped": sum(t["derived_status"] == "dropped" for t in leaves),
            "late": sum(bool(t["late_days"]) for t in items if t["derived_status"] not in CLOSED),
            "conflicts": sum(bool(t["conflicts"]) for t in items if t["derived_status"] not in CLOSED),
            "next": {"id": nxt["id"], "title": nxt["title"], "type": nxt["type"], "due": nxt["due"]} if nxt else None,
        })
    rows.sort(key=lambda r: (-RAG.index(r["rag"]), r["name"] == "Unassigned", r["name"].lower()))

    open_ = [t for t in scope if t["derived_status"] not in CLOSED]
    by_due = lambda t: (t["due"] or "9999-12-31", t["id"])
    decisions = [dict(brief_task(t), decider=t["meta"].get("decider")) for t in sorted((t for t in open_ if t["type"] == "decision"), key=by_due)]
    externals = [dict(brief_task(t), party=t["meta"].get("party"), promised=normal(t["meta"].get("promised")), chase=t["meta"].get("chase"), chase_due=t["chase_due"])
                 for t in sorted((t for t in open_ if t["type"] == "external"), key=by_due)]
    risks = [dict(brief_task(t), owner=t["meta"].get("owner"), likelihood=t["meta"].get("likelihood"), impact=t["meta"].get("impact"),
                  mitigation=t["meta"].get("mitigation"), score=risk_score(t))
             for t in sorted((t for t in open_ if t["type"] == "risk"), key=lambda t: (-risk_score(t), t["due"] or "9999-12-31", t["id"]))][:args.risks]
    issues = [dict(brief_task(t), owner=t["meta"].get("owner"), severity=t["meta"].get("severity"))
              for t in sorted((t for t in open_ if t["type"] == "issue"), key=lambda t: (-level(t["meta"].get("severity")), *by_due(t)))]
    stuck = [brief_task(t) for t in sorted((t for t in open_ if t["blocked_by_dropped"]), key=by_due)]
    asks = asks_for(sorted(open_, key=by_due), day, limit)
    overall = worst([m["rag"] for m in milestones] + [r["rag"] for r in rows])
    title = "all projects" if args.all_projects else args.project
    data = {"scope": title, "date": day, "overall": overall, "since": since, "changes": counts, "max_slip": max(slips, default=None),
            "milestones": milestones, "by": args.by, "groups": rows, "decisions": decisions, "externals": externals,
            "risks": risks, "issues": issues, "blocked_by_dropped": stuck, "asks": asks}
    emit(args, data, report_md(data) if args.md else report_text(data))


def change_line(data):
    c = data["changes"]
    slip = f" (max +{data['max_slip']}d)" if data["max_slip"] else ""
    return (f"Since {data['since']}: {c['new']} new · {c['completed']} completed · {c['slipped']} slipped{slip} · "
            f"{c['pulled_in']} pulled in · {c['rescoped']} re-scoped · {c['dropped']} dropped · {c['removed']} removed")


def milestone_note(m):
    drift = f" · baseline {m['baseline_days']:+d}d" if m["baseline_days"] else ""
    return outlook_text(m["outlook"]) + drift


def next_text(n):
    return f"next #{n['id']} {n['title']} {n['due']}" if n else "nothing dated ahead"


def report_text(d):
    out = [f"Status: {d['scope']} — {d['date']} — overall {d['overall'].upper()}", change_line(d)]
    if d["milestones"]:
        out += ["", "Milestones", *(f"  {m['rag'].upper():<6} #{m['id']} {m['title']} — {m['due'] or 'no date'} — {milestone_note(m)}" for m in d["milestones"])]
    out += ["", {"lane": "Workstreams", "team": "Teams", "owner": "Owners", "project": "Projects"}[d["by"]]]
    for r in d["groups"]:
        progress = f"{r['rollup']['done']}/{r['rollup']['total']} done · " if r["rollup"]["total"] else ""
        out.append(f"  {r['rag'].upper():<6} {r['name']} — {progress}{r['late']} late · {plural(r['conflicts'], 'conflict')} · {next_text(r['next'])}")
        out += [f"           {why}" for why in r["reasons"]]
    sections = [
        ("Decisions pending", d["decisions"], lambda t: f"#{t['id']} {t['title']} — {t['decider'] or 'no decider'} — " + (f"by {t['due']}" if t["due"] else "no date")),
        ("Externals", d["externals"], lambda t: f"#{t['id']} {t['title']} — {t['party'] or 'no party'} — " + " · ".join(x for x in (
            t["due"] and f"needed {t['due']}", t["promised"] and f"promised {t['promised']}", t["chase"] and f"chase {t['chase']}") if x)),
        ("Top risks", d["risks"], lambda t: f"#{t['id']} {t['title']} — {t['likelihood'] or '?'}/{t['impact'] or '?'} — {t['owner'] or 'no owner'} — "
            + (f"review {t['due']}" if t["due"] else "no review date") + (f" — {t['mitigation']}" if t["mitigation"] else "")),
        ("Open issues", d["issues"], lambda t: f"#{t['id']} {t['title']} — {t['severity'] or '?'} — {t['owner'] or 'no owner'}" + (f" — due {t['due']}" if t["due"] else "")),
        ("Blocked by a dropped task", d["blocked_by_dropped"], lambda t: f"#{t['id']} {t['title']} — {dropped_blockers(t)}; remove the dependency or drop the task"),
    ]
    for heading, items, fmt in sections:
        if items:
            out += ["", heading, *(f"  {fmt(t)}" for t in items)]
    out += ["", "Asks", *(f"  - {a['text']}" for a in d["asks"])] if d["asks"] else ["", "Asks", "  none"]
    return "\n".join(out)


def cell(value):
    return str(value if value not in (None, "") else "-").replace("|", "\\|").replace("\n", " ")


def table(head, rows):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(cell(c) for c in r) + " |" for r in rows)]


def report_md(d):
    rag = lambda r: r.capitalize()
    out = [f"# Status: {d['scope']}, {d['date']}", "", f"**Overall: {rag(d['overall'])}**", "", change_line(d)]
    if d["milestones"]:
        out += ["", "## Milestones", "", *table(["RAG", "Milestone", "Date", "Outlook"],
                [(rag(m["rag"]), f"#{m['id']} {m['title']}", m["due"], milestone_note(m)) for m in d["milestones"]])]
    heading = {"lane": "Workstreams", "team": "Teams", "owner": "Owners", "project": "Projects"}[d["by"]]
    out += ["", f"## {heading}", "", *table(["RAG", heading[:-1], "Progress", "Late", "Conflicts", "Next", "Why"],
            [(rag(r["rag"]), r["name"], f"{r['rollup']['done']}/{r['rollup']['total']}" if r["rollup"]["total"] else None, r["late"], r["conflicts"],
              f"#{r['next']['id']} {r['next']['title']} {r['next']['due']}" if r["next"] else None, "; ".join(r["reasons"])) for r in d["groups"]])]
    if d["decisions"]:
        out += ["", "## Decisions pending", "", *table(["#", "Decision", "Decider", "By"], [(t["id"], t["title"], t["decider"], t["due"]) for t in d["decisions"]])]
    if d["externals"]:
        out += ["", "## Externals", "", *table(["#", "External", "Party", "Needed", "Promised", "Chase"],
                [(t["id"], t["title"], t["party"], t["due"], t["promised"], t["chase"]) for t in d["externals"]])]
    if d["risks"]:
        out += ["", "## Top risks", "", *table(["#", "Risk", "Likelihood", "Impact", "Owner", "Review", "Mitigation"],
                [(t["id"], t["title"], t["likelihood"], t["impact"], t["owner"], t["due"], t["mitigation"]) for t in d["risks"]])]
    if d["issues"]:
        out += ["", "## Open issues", "", *table(["#", "Issue", "Severity", "Owner", "Due"], [(t["id"], t["title"], t["severity"], t["owner"], t["due"]) for t in d["issues"]])]
    if d["blocked_by_dropped"]:
        out += ["", "## Blocked by a dropped task", "", *table(["#", "Task", "Dropped blockers"], [(t["id"], t["title"], ", ".join(f"#{b}" for b in t["blocked_by_dropped"])) for t in d["blocked_by_dropped"]])]
    out += ["", "## Asks", "", *(f"- {a['text']}" for a in d["asks"])] if d["asks"] else ["", "## Asks", "", "None."]
    return "\n".join(out)


# Capacity: who is over-committed, week by week. Each open item's estimate (hours) is spread
# evenly over the working days (Mon-Fri) still ahead in its window: from its start, or the
# Monday of its due week when it has no start, to its due date, never before today. Work that
# is already late lands on today. Summaries, milestones, risks and externals carry no load of
# ours; an item with an estimate but no dates is unscheduled. The page's Load view uses the
# same rules.
LOAD_SKIP = ("milestone", "risk", "external")


def estimate_hours(task):
    raw = task["meta"].get("estimate")
    try:
        hours = float(str(raw).strip().removesuffix("h")) if raw is not None and raw != "" else None
    except ValueError:
        return None
    return hours if hours and hours > 0 else None


def working_days(first, last):
    days, d = [], first
    while d <= last:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


def load_spread(task, day):
    """Hours per date for one item, and whether it is already late; None when unscheduled."""
    hours = estimate_hours(task)
    due, start = parse_date(task["due"]), parse_date(task["start"])
    if not due and not start:
        return None, False
    due = due or start + timedelta(days=4 - start.weekday() if start.weekday() < 5 else 0)
    start = start or due - timedelta(days=due.weekday())
    if due < day:
        return {day: hours}, True
    days = working_days(max(start, day), due) or [max(start, day)]
    return {d: hours / len(days) for d in days}, False


def load_items(tasks):
    return [t for t in tasks if t["derived_status"] not in CLOSED and not is_summary(t) and t["type"] not in LOAD_SKIP]


def cmd_load(store, conn, args):
    day = today()
    tasks = load(conn)
    first = parse_date(resolve_date(args.start)) if args.start else day
    first -= timedelta(days=first.weekday())
    weeks = [first + timedelta(weeks=i) for i in range(args.weeks)]
    end = weeks[-1] + timedelta(days=7)
    this_week = day - timedelta(days=day.weekday())
    left = len(working_days(day, this_week + timedelta(days=4)))
    capacity = [round(args.week_hours * (left / 5 if w == this_week else 1 if w > this_week else 0), 1) for w in weeks]
    groups, cells, unestimated = {}, {}, []
    for t in load_items(scoped(tasks, args)):
        if estimate_hours(t) is None:
            unestimated.append(t["id"])
            continue
        name = group_name(t, args.by)
        g = groups.setdefault(name, {"name": name, "hours": [0.0] * len(weeks), "later": 0.0, "unscheduled": 0.0})
        spread, overdue = load_spread(t, day)
        if spread is None:
            g["unscheduled"] += estimate_hours(t)
            continue
        for d, h in spread.items():
            if d >= end:
                g["later"] += h
            elif d >= first:
                i = (d - first).days // 7
                g["hours"][i] += h
                cell = cells.setdefault((name, i), {}).setdefault(t["id"], {"id": t["id"], "title": t["title"], "hours": 0.0, "overdue": overdue})
                cell["hours"] += h
    rows = sorted(groups.values(), key=lambda g: (g["name"] == "Unassigned", g["name"].lower()))
    over = []
    for g in rows:
        g["over"] = [i for i, h in enumerate(g["hours"]) if round(h, 1) > capacity[i]]
        for i in g["over"]:
            items = sorted(cells[(g["name"], i)].values(), key=lambda c: (-c["hours"], c["id"]))
            over.append({"group": g["name"], "week": weeks[i].isoformat(), "hours": round(g["hours"][i], 1), "capacity": capacity[i],
                         "items": [dict(c, hours=round(c["hours"], 1)) for c in items]})
        g["hours"] = [round(h, 1) for h in g["hours"]]
        g["later"], g["unscheduled"] = round(g["later"], 1), round(g["unscheduled"], 1)
    data = {"by": args.by, "week_hours": args.week_hours, "today": day.isoformat(),
            "weeks": [{"start": w.isoformat(), "capacity": c} for w, c in zip(weeks, capacity)],
            "groups": rows, "over": over, "unestimated": sorted(unestimated)}
    emit(args, data, load_text(data))


def load_text(d):
    if not d["groups"]:
        return "no open items with an estimate" + (f" ({len(d['unestimated'])} open items have none)" if d["unestimated"] else "")
    md = lambda iso: f"{int(iso[8:])} {MONTH_NAMES[int(iso[5:7]) - 1]}"
    width = max(len(g["name"]) for g in d["groups"]) + 2
    partial = [w["capacity"] < d["week_hours"] for w in d["weeks"]]
    head = [md(w["start"]) + ("*" if p else "") for w, p in zip(d["weeks"], partial)] + ["later", "unsched"]
    out = [f"Load by {d['by']} · {d['week_hours']:g}h a week · weeks starting {md(d['weeks'][0]['start'])}",
           " " * width + "".join(f"{h:>8}" for h in head)]
    for g in d["groups"]:
        cells = [f"{h:g}" + ("!" if i in g["over"] else "") for i, h in enumerate(g["hours"])]
        out.append(f"{g['name']:<{width}}" + "".join(f"{c if c != '0' else '·':>8}" for c in [*cells, f"{g['later']:g}", f"{g['unscheduled']:g}"]))
    if any(partial):
        w = d["weeks"][partial.index(True)]
        out.append(f"* {md(w['start'])} counts only the working days left this week ({w['capacity']:g}h).")
    out.append("! over capacity")
    if d["over"]:
        out += ["", "Over-committed"]
        for o in d["over"]:
            top = ", ".join(f"#{c['id']} {c['title']} {c['hours']:g}h" + (" (late)" if c["overdue"] else "") for c in o["items"][:3])
            more = f", +{len(o['items']) - 3} more" if len(o["items"]) > 3 else ""
            out.append(f"  {o['group']} w/c {md(o['week'])}: {o['hours']:g}h of {o['capacity']:g}h — {top}{more}")
    if d["unestimated"]:
        ids = ", ".join(f"#{i}" for i in d["unestimated"][:12]) + (" …" if len(d["unestimated"]) > 12 else "")
        out += ["", f"No estimate: {len(d['unestimated'])} open items ({ids})"]
    return "\n".join(out)


CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "microsoft-edge", "microsoft-edge-stable")
CHROME_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "~/Library/Caches/ms-playwright/chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
    "~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome",
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
)


def find_chrome():
    import shutil
    override = os.environ.get("CHROME")
    if override:
        return override if os.access(override, os.X_OK) else None
    for name in CHROME_NAMES:
        found = shutil.which(name)
        if found:
            return found
    for pattern in CHROME_PATHS:
        expanded = str(Path(pattern).expanduser())
        for path in sorted(glob.glob(expanded), reverse=True):
            if os.access(path, os.X_OK):
                return path
    return None


def svg_from_playwright(url, width, height):
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError:
        return None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": width, "height": height})
                page.goto(url)
                page.wait_for_selector("#tg-svg-out, #tg-svg-err", state="attached", timeout=60000)
                ok = page.query_selector("#tg-svg-out")
                return ("svg" if ok else "error", (ok or page.query_selector("#tg-svg-err")).text_content())
            finally:
                browser.close()
    except PlaywrightError:
        return None


def svg_from_chrome(url, width, height):
    import html
    import tempfile
    chrome = find_chrome()
    if not chrome:
        return None
    with tempfile.TemporaryDirectory() as profile:
        run = subprocess.run(
            [chrome, "--headless", "--disable-gpu", "--no-sandbox", "--hide-scrollbars", f"--user-data-dir={profile}", f"--window-size={width},{height}",
             "--virtual-time-budget=15000", "--dump-dom", url],
            capture_output=True, text=True, timeout=120,
        )
    found = re.search(r'<pre id="(tg-svg-out|tg-svg-err)">(.*?)</pre>', run.stdout, re.S)
    if not found:
        raise Fail(f"{chrome} did not produce the SVG: {run.stderr.strip()[-300:] or 'the page did not finish'}")
    return ("svg" if found[1] == "tg-svg-out" else "error", html.unescape(found[2]))


def export_svg(conn, args):
    import tempfile
    if args.view == "load":
        raise Fail("the Load view has no SVG export; use --view graph, lanes or timeline")
    query = urlsplit(args.state).query if args.state and "?" in args.state else (args.state or "").lstrip("?#")
    pairs = [(k, v) for k, v in parse_qsl(query) if k not in ("view", "goal", "task")]
    if args.view:
        pairs.append(("view", args.view))
    if args.goal is not None:
        pairs.append(("goal", str(args.goal)))
    elif parse_qs(query).get("goal"):
        pairs.append(("goal", parse_qs(query)["goal"][0]))
    if not args.view and parse_qs(query).get("view"):
        pairs.append(("view", parse_qs(query)["view"][0]))
    if dict(pairs).get("view") == "load":
        raise Fail("the Load view has no SVG export; use --view graph, lanes or timeline")
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "graph.html"
        page.write_text(render_page(graph_payload(conn, args)), encoding="utf-8")
        url = page.as_uri() + ("?" + urlencode(pairs) if pairs else "") + "#export=svg"
        engines = {"playwright": svg_from_playwright, "chrome": svg_from_chrome}
        order = [os.environ["TG_SVG_ENGINE"]] if os.environ.get("TG_SVG_ENGINE") in engines else list(engines)
        done = next((r for r in (engines[name](url, args.width, 900) for name in order) if r), None)
    if done is None:
        raise Fail("no headless browser found: install Playwright (pip install playwright && playwright install chromium) "
                   "or Chrome, Chromium or Edge (set CHROME to its path if it is not on PATH)")
    kind, text = done
    if kind == "error":
        raise Fail(text)
    out = Path(args.svg).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    emit(args, {"path": str(out), "bytes": len(text)}, str(out))


def cmd_export(store, conn, args):
    if args.svg:
        return export_svg(conn, args)
    keys = ("id", "project", "title", "status", "notes", "meta", "parent", "depends_on", "created_at", "updated_at", "done_at")
    tasks = [{k: t[k] for k in keys} for t in scoped(load(conn), args)]
    ids = {t["id"] for t in tasks}
    found = result_rows(conn, f"WHERE r.task_id IN ({','.join('?' * len(ids))})", sorted(ids)) if ids else []
    results = [{k: r[k] for k in RESULT_COLUMNS} for r in found]
    text = json.dumps({"version": 1, "exported_at": now(), "tasks": tasks, "results": results}, ensure_ascii=False, indent=2)
    if args.out is None:
        print(text)
        return
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    emit(args, {"path": str(out), "tasks": len(tasks)}, str(out))


def graph_payload(conn, args):
    everything = load(conn)
    tasks = scoped(everything, args)
    ids = {t["id"] for t in tasks}
    base = latest_baselines(conn, {t["project"] for t in tasks})
    day, limit = today().isoformat(), (today() + timedelta(days=14)).isoformat()
    nodes = []
    for t in tasks:
        node = {k: t[k] for k in NODE_FIELDS}
        node["baseline"] = base.get(t["id"])
        node["rag"] = node_rag(everything, t, day, limit)
        node["depends_on"] = [i for i in t["depends_on"] if i in ids]
        node["blocks"] = [i for i in t["blocks"] if i in ids]
        node["parent"] = t["parent"] if t["parent"] in ids else None
        node["children"] = [i for i in t["children"] if i in ids]
        node["threats"] = [i for i in t["threats"] if i in ids]
        if getattr(args, "finished", "full") == "slim" and t["status"] in CLOSED:
            node.update(slim=True, notes="", meta={k: v for k, v in t["meta"].items() if k in SLIM_NODE_META})
        nodes.append(node)
    edges = [{"source": d, "target": n["id"]} for n in nodes for d in n["depends_on"]]
    return {"nodes": nodes, "edges": edges, "projects": sorted({t["project"] for t in tasks}), "generated_at": now(), "today": today().isoformat(), "live": False}


def render_page(payload):
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    head, tail = (Path(__file__).parent / "graph_template.html").read_text(encoding="utf-8").split("__DATA__", 1)
    return inline_vendor(head) + data + inline_vendor(tail)


def inline_vendor(html):
    def swap(match):
        path = VENDOR / match[1]
        if not path.is_file():
            return match[0]
        return "<script>" + path.read_text(encoding="utf-8").replace("</script", "<\\/script") + "</script>"

    return re.sub(r'<script src="https://cdn\.jsdelivr\.net/npm/[^"]*/([^/"]+)"></script>', swap, html)


def cmd_graph(store, conn, args):
    import webbrowser
    if args.finished == "slim" and not args.live:
        raise Fail("--finished slim needs --live: a saved page has no server to load the notes from")
    token = contract_fields(store, conn)["token"] if args.live else None  # before the read: a write in between only costs one more fetch
    payload = graph_payload(conn, args)
    if args.live:
        payload.update(live=True, token=token, version=token)  # the page compares `version` of ./version and ./data.json
    page = render_page(payload)
    if args.out == "-":
        sys.stdout.write(page)
        return
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    if not args.no_open:
        webbrowser.open(out.resolve().as_uri())
    emit(args, {"path": str(out), "nodes": len(payload["nodes"]), "edges": len(payload["edges"])}, str(out))


WEB = Path(__file__).parent / "web"
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'")
GRAPH_CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
             "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'")  # the page is one file with inline script and style
CSRF_META = re.compile(r'<meta name="tg-csrf" content="[^"]*"\s*/?>')
ASSET_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".json": "application/json"}
ASSET_NAME = re.compile(r"[A-Za-z0-9._-]+")
ANSWER_PATH = re.compile(r"/api/decisions/(\d+)/answer")
LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def make_handler(store, db, args):
    import secrets
    from http.server import BaseHTTPRequestHandler
    from tgserve.api import Api

    identity = {"app": "taskgraph", "db": store.path()}
    everything = argparse.Namespace(**{**vars(args), "all_projects": True})
    api = Api(db, load, result_rows, args.project, store.path(), secrets.token_urlsafe(32))

    class Handler(BaseHTTPRequestHandler):
        timeout = 15  # seconds a connection may sit idle: a client that stalls does not hold a thread for ever

        def send(self, body, content_type, status=200, extra=()):
            raw = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            if not any(name.lower() == "cache-control" for name, _ in extra):  # one Cache-Control: an extra one replaces this
                self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for name, value in extra:
                self.send_header(name, value)
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the browser left before the reply

        def send_json(self, payload, status=200):
            self.send(json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8", status)

        def allowed(self):
            if self.client_address[0] not in LOOPBACK:
                self.send_error(403)
            elif self.headers.get("Host") not in (f"127.0.0.1:{self.server.server_address[1]}", f"localhost:{self.server.server_address[1]}"):
                self.send_error(421)
            else:
                return True
            return False

        def graph_payload(self):
            return db.call(lambda conn: dict(graph_payload(conn, everything), live=True, version=store.version(conn)))

        def project_of(self, query):
            return (query.get("project") or [args.project])[0]

        def do_GET(self):
            if not self.allowed():
                return
            url = urlsplit(self.path)
            path, query = url.path, parse_qs(url.query)
            if path == "/":
                self.index()
            elif path.startswith("/assets/"):
                self.asset(path[len("/assets/"):])
            elif path == "/graph":
                self.send(render_page(self.graph_payload()), "text/html; charset=utf-8", extra=[("Content-Security-Policy", GRAPH_CSP), ("Referrer-Policy", "no-referrer")])
            elif path == "/version":
                self.send_json(dict(identity, version=db.call(store.version)))
            elif path == "/data.json":
                self.send_json(self.graph_payload())
            elif path == "/api/decisions":
                self.send_json(api.decisions(self.project_of(query), self.headers))
            elif path == "/api/live":
                task = (query.get("task") or [""])[0]
                if task and not re.fullmatch(r"[0-9]+", task):  # str.isdigit() accepts "²" and int() then fails
                    self.send_json({"error": "task must be a number"}, 400)
                else:
                    self.send_json(api.live(self.project_of(query), int(task) if task else None))
            else:
                self.send_error(404)

        def do_POST(self):
            if not self.allowed():
                return
            m = ANSWER_PATH.fullmatch(urlsplit(self.path).path)
            if not m:
                self.send_error(404)
            elif "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                self.send_json({"http_status": 411, "state": "refused", "message": "Chunked bodies are not accepted."}, 411)
            else:
                status, payload = api.answer(int(m[1]), self.headers, self.rfile.read)
                self.send_json(payload, status)

        def index(self):
            try:
                page = (WEB / "index.html").read_text(encoding="utf-8")
            except OSError as e:
                print(f"tg serve: the UI bundle cannot be read: {e}", file=sys.stderr)
                return self.send("The UI bundle is missing. Reinstall the taskgraph plugin.", "text/plain; charset=utf-8", 503)
            self.send(CSRF_META.sub(f'<meta name="tg-csrf" content="{api.csrf}">', page, count=1), "text/html; charset=utf-8", extra=[("Content-Security-Policy", CSP), ("Referrer-Policy", "no-referrer")])

        def asset(self, name):
            file = WEB / "assets" / name
            if not ASSET_NAME.fullmatch(name) or name.startswith(".") or ".." in name or not file.is_file():
                return self.send_error(404)
            self.send(file.read_bytes(), ASSET_TYPES.get(file.suffix, "application/octet-stream"), extra=[("Cache-Control", "public, max-age=31536000, immutable")])

        def log_message(self, *a):
            pass

    return Handler


def probe(url):
    import urllib.request
    try:
        with urllib.request.urlopen(url + "version", timeout=1) as r:
            return json.load(r)
    except (OSError, ValueError):
        return {}


def cmd_serve(store, conn, args):
    import webbrowser
    from http.server import ThreadingHTTPServer
    from tgserve.api import StoreThread, python_ok, python_version

    if not python_ok():
        print("warning: tg serve runs on Python %d.%d: the Live and Plan views work, but answering decisions needs Python 3.11 or later, "
              "so every card is read-only" % python_version(), file=sys.stderr)
    base = f"http://127.0.0.1:{args.port}/"
    ThreadingHTTPServer.daemon_threads = True
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(store, StoreThread(store), args))
    except OSError:
        other = probe(base)
        url = base if args.all_projects else f"{base}?project={quote(args.project, safe='')}"
        if other.get("app") == "taskgraph-app":  # the Taskgraph app holds the port: that is where Live and Decisions are
            if not args.no_open:
                webbrowser.open(url)
            emit(args, {"url": url, "already_running": True, "app": "taskgraph-app"}, f"already served by the Taskgraph app at {url}")
            return
        if other.get("app") != "taskgraph":
            raise Fail(f"port {args.port} in use")
        if other.get("db") != store.path():
            raise Fail(f"port {args.port} is serving taskgraph for {other.get('db')}; pass --port to serve {store.path()}")
        if not args.no_open:
            webbrowser.open(url)
        emit(args, {"url": url, "already_running": True}, f"already running at {url}")
        return
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    url = base if args.all_projects else f"{base}?project={quote(args.project, safe='')}"
    emit(args, {"url": url}, url)
    sys.stdout.flush()
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def cmd_sync(store, conn, args):
    done = store.sync(full=args.full)
    text = f"synced: {done['changed']} changed, {done['flushed']} deferred sent" + (" (full)" if done["full"] else "")
    emit(args, done, text)


def cmd_projects(store, conn, args):
    tasks = load(conn)
    day = today().isoformat()
    limit = (today() + timedelta(days=14)).isoformat()
    stats = {}
    for t in tasks.values():
        s = stats.setdefault(t["project"], {"project": t["project"], "total": 0, "done": 0, "dropped": 0, "in_progress": 0, "ready": 0, "blocked": 0})
        s["total"] += 1
        if t["derived_status"] in s:
            s[t["derived_status"]] += 1
    for name, s in stats.items():
        mine = [t for t in tasks.values() if t["project"] == name]
        open_ = [t for t in mine if t["derived_status"] not in CLOSED]
        ahead = sorted((t for t in open_ if t["type"] == "milestone"), key=lambda t: (t["due"] or "9999-12-31", t["id"]))
        s["late"] = sum(bool(t["late_days"]) for t in open_)
        s["conflicts"] = sum(bool(t["conflicts"]) for t in open_)
        s["at_risk"] = sum(t["outlook"]["verdict"] == "at_risk" for t in ahead)
        s["next_milestone"] = {"id": ahead[0]["id"], "title": ahead[0]["title"], "due": ahead[0]["due"]} if ahead else None
        s["rag"] = group_status(tasks, [t for t in mine if not is_summary(t)], day, limit)[0]
    rows = sorted(stats.values(), key=lambda s: s["project"])

    def text(s):
        n = s["next_milestone"]
        dropped = f"  dropped {s['dropped']:>3}" if s["dropped"] else ""
        nxt = f" · next #{n['id']} {n['title']} {n['due'] or 'no date'}" if n else ""
        return (f"{s['project']:<20} {s['rag'].upper():<6} total {s['total']:>3}  done {s['done']:>3}{dropped}  ready {s['ready']:>3}  blocked {s['blocked']:>3}"
                f" · {s['late']} late · {plural(s['conflicts'], 'conflict')} · {s['at_risk']} at risk{nxt}")

    for s in rows:
        s["backend"] = store.name
    emit(args, rows, "\n".join(map(text, rows)))


def plugin_version():
    try:
        return json.loads((Path(__file__).resolve().parents[3] / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return "unknown"


def contract_fields(store, conn):
    # The token is read first, before the data it stands for: a write in between makes it older than the data, never newer.
    raw = store.digest(conn) + today().isoformat()  # late_days changes at midnight with no write
    return {"contract": CONTRACT, "token": f"{store.name[0]}:{hashlib.sha256(raw.encode()).hexdigest()[:10]}", "store": store.status(conn)}


def cmd_version(store, conn, args):
    fields = contract_fields(store, conn)
    data = {"name": "taskgraph", "version": plugin_version(), "contract": CONTRACT, "project": args.project, "token": fields["token"], "store": fields["store"]}
    emit(args, data, f"taskgraph {data['version']} (contract {CONTRACT}), {args.project}, token {data['token']}")


def cmd_graph_data(store, conn, args):
    fields = contract_fields(store, conn)
    if args.finished == "details":
        details = {str(t["id"]): {"notes": t["notes"], "meta": t["meta"]} for t in scoped(load(conn), args) if t["status"] in CLOSED}
        emit(args, {"details": details, **fields}, f"details of {len(details)} finished tasks, token {fields['token']}")
        return
    payload = dict(graph_payload(conn, args), live=True, **fields)
    emit(args, payload, f"{len(payload['nodes'])} nodes, {len(payload['edges'])} edges, token {payload['token']}")


def decision_blocks(tasks, root):
    # the unfinished tasks that wait on `root` through effective dependencies, directly or through dependents, breadth first
    dependents = {}
    for t in tasks.values():
        for d in t["waits_for"]:
            dependents.setdefault(d, []).append(t["id"])
    seen, found, queue = {root}, [], [root]
    while queue:
        for i in dependents.get(queue.pop(0), []):
            if i not in seen:
                seen.add(i)
                queue.append(i)
                if tasks[i]["status"] not in CLOSED:
                    found.append({"id": i, "title": tasks[i]["title"], "status": tasks[i]["status"]})
    return found


def cmd_decisions(store, conn, args):
    fields = contract_fields(store, conn)
    since = resolve_since(args.since) if args.since else None
    tasks = load(conn)
    rows = {}
    for r in result_rows(conn, "WHERE r.kind = ?", ("decision",)):
        rows.setdefault(r["task_id"], []).append({k: r[k] for k in ("id", "at", "status", "author", "summary", "body")})
    seen = dict(conn.execute("SELECT task_id, MAX(at) FROM events WHERE field = 'meta.decided_seen' GROUP BY task_id").fetchall())
    out = []
    for t in tasks.values():
        if t["project"] != args.project or t["type"] != "decision":
            continue
        mine = rows.get(t["id"], [])
        newest = max([(t["done_at"] or "")[:10]] + [r["at"][:10] for r in mine])
        if since and t["status"] == "done" and newest < since:
            continue
        out.append({
            "id": t["id"], "title": t["title"], "status": t["status"], "created_at": t["created_at"], "done_at": t["done_at"], "notes": t["notes"], "meta": t["meta"],
            "blocks": decision_blocks(tasks, t["id"]), "rows": mine, "decided_seen_at": seen.get(t["id"]),
        })
    emit(args, {"contract": CONTRACT, "project": args.project, **fields, "decisions": out}, f"{len(out)} decisions, token {fields['token']}")


class Exit(Exception):
    # a command that has said why on its own and ends with this exit code
    def __init__(self, code):
        super().__init__(f"exit {code}")
        self.code = code


def snapshot_data(store, conn, args):
    """Everything a caller reads to plan its work, from one read transaction. The token is read before the data it stands for."""
    began = not conn.in_transaction
    if began:
        conn.execute("BEGIN")
    try:
        fields = contract_fields(store, conn)
        everything = load(conn)
        for i in args.full_ids:
            get(everything, i)
        mine = [t for t in everything.values() if t["project"] == args.project]
        live = [t for t in mine if t["derived_status"] not in CLOSED]
        done = [t for t in mine if t["derived_status"] in CLOSED]
        outside = {d for t in live for d in (*t["depends_on"], *t["waits_for"]) if everything[d]["project"] != args.project}
        full_ids = list(dict.fromkeys(args.full_ids))
        wanted = [t["id"] for t in live] + [t["id"] for t in mine if t["type"] == "decision"] + full_ids
        if args.results == "all":
            rows = result_rows(conn, "WHERE t.project=? OR r.task_id IN (SELECT value FROM json_each(?))", (args.project, json.dumps(full_ids)))
        else:
            rows = result_rows(conn, "WHERE r.task_id IN (SELECT value FROM json_each(?))", (json.dumps(wanted),))
        results = {}
        for r in rows:
            results.setdefault(r["task_id"], []).append({k: r[k] for k in RESULT_COLUMNS})
        bases = latest_baselines(conn, sorted({t["project"] for t in everything.values()}))
        keep = {k for k in args.slim_meta.split(",") if k}

        def view(task):
            found = [without_body(r) for r in results.get(task["id"], [])]
            return show_data(store, conn, everything, task, bases.get(task["id"]), found)[0]

        def slim(task):
            data = show_data(store, conn, everything, task, bases.get(task["id"]), [])[0]
            return {k: v for k, v in dict(data, meta={k: v for k, v in task["meta"].items() if k in keep}).items() if k not in ("results", "claimant")}

        slim_tasks = sorted(done + [everything[i] for i in outside], key=lambda t: t["id"])
        ready = [t["id"] for t in select_tasks(everything, ready_args(argparse.Namespace(project=args.project, all_projects=False)))]
        return {
            **fields,
            "tasks": [view(t) for t in live],
            "slim": [slim(t) for t in slim_tasks],
            "results": {i: results[i] for i in sorted(results)},
            "ready": ready,
            "full": {i: view(everything[i]) for i in sorted(full_ids)},
        }
    finally:
        if began:
            conn.rollback()


def cmd_snapshot(store, conn, args):
    data = snapshot_data(store, conn, args)
    emit(args, data, f"{len(data['tasks'])} tasks, {len(data['slim'])} slim, {len(data['ready'])} ready, token {data['token']}")


class JoinedStore:
    """The store as one operation of a batch sees it: the batch holds one write, so an operation's own write opens no second transaction."""

    def __init__(self, store, posted):
        self.store, self.posted = store, posted

    def __getattr__(self, name):
        return getattr(self.store, name)

    def add_result(self, conn, task_id, row):
        out = self.store.add_result(conn, task_id, row)
        if self.store.name == "github" and row.kind not in self.store.entry.local_results and not out.get("existing"):
            self.posted.append(out["id"])  # a comment on GitHub, which a rollback of the cache does not take back
        return out

    @contextmanager
    def write(self, conn, *, journal=True):
        yield


class GuardFailed(Exception):
    def __init__(self, index, expect, actual):
        super().__init__(f"operation {index}: the task is not as expected: {json.dumps(actual)}")
        self.index, self.expect, self.actual = index, expect, actual


REF = re.compile(r"@(r?)(\d+)")
ID_FIELDS = ("id", "task", "depends_on", "parent")
ID_LISTS = ("depends", "blocks")
OP_FIELDS = {
    "add": {"title", "notes", "meta", "type", "parent", "depends", "blocks", "start", "due", "promised", "priority"},
    "edit": {"id", "title", "notes", "meta", "unset_meta", "type", "parent", "priority"},
    "result_add": {"id", "status", "kind", "attempt", "by", "body", "summary", "key"},
    "start": {"id"},
    "done": {"id", "require_gates"},
    "drop": {"id", "why"},
    "reopen": {"id"},
    "dep_add": {"task", "depends_on"},
    "dep_rm": {"task", "depends_on"},
    "rm": {"id", "recursive"},
    "gate": {"id", "key", "label", "ref", "clear"},
    "settle": set(),
}
REQUIRED = {"add": {"title"}, "edit": {"id"}, "result_add": {"id", "status"}, "start": {"id"}, "done": {"id"}, "drop": {"id", "why"}, "reopen": {"id"}, "dep_add": {"task", "depends_on"},
            "dep_rm": {"task", "depends_on"}, "rm": {"id"}, "gate": {"id", "key"}}
OP_COMMANDS = {"add": ["add", "x"], "edit": ["edit", "0"], "result_add": ["result", "add", "0", "--status", "x"], "start": ["start", "0"], "done": ["done", "0"],
               "drop": ["drop", "0", "--why", "x"], "reopen": ["reopen", "0"],
               "dep_add": ["dep", "add", "0", "0"], "dep_rm": ["dep", "rm", "0", "0"], "rm": ["rm", "0"], "gate": ["gate", "0", "x"], "settle": ["settle"]}
BATCH_SETTLES = ("add", "dep_add", "dep_rm", "start", "done", "drop", "reopen", "edit", "rm")
EXPECT_KEYS = {"status", "meta"}


def read_ops(args):
    try:
        batch = json.loads(sys.stdin.read())
    except ValueError as e:
        raise Fail(f"apply reads JSON on stdin: {e}")
    if not isinstance(batch, dict) or not isinstance(batch.get("ops"), list) or not batch["ops"]:
        raise Fail('apply reads {"ops": [ … ]} on stdin with at least one operation')
    ops = []
    for i, spec in enumerate(batch["ops"]):
        if not isinstance(spec, dict) or spec.get("op") not in OP_FIELDS:
            raise Fail(f"operation {i}: \"op\" must be one of {', '.join(OP_FIELDS)}")
        kind = spec["op"]
        unknown = set(spec) - OP_FIELDS[kind] - {"op", "expect"}
        if unknown:
            raise Fail(f"operation {i} ({kind}): unknown field {', '.join(sorted(unknown))}")
        missing = REQUIRED.get(kind, set()) - set(spec)
        if missing:
            raise Fail(f"operation {i} ({kind}): missing field {', '.join(sorted(missing))}")
        expect = spec.get("expect", {})
        if not isinstance(expect, dict) or set(expect) - EXPECT_KEYS or not isinstance(expect.get("meta", {}), dict):
            raise Fail(f"operation {i}: expect takes status and meta (an object)")
        if expect and not any(f in spec for f in ("id", "task")):
            raise Fail(f"operation {i} ({kind}): expect needs an operation on one task")
        ops.append(spec)
    return ops


def op_namespace(args, kind, spec):
    """The arguments the single command of this operation would have parsed."""
    base = argparse.Namespace(db=args.db, project=args.project, json=True, brief=False, fresh=False, stale_ok=False)
    ns = build_parser().parse_args(OP_COMMANDS[kind], base)
    ns.json = True
    for key in ("id", "task", "depends_on", "parent", "title", "notes", "type", "priority", "start", "due", "promised", "status", "kind", "attempt", "body", "summary",
                "key", "label", "ref", "why"):
        if key in spec:
            setattr(ns, key, spec[key])
    if "by" in spec:
        ns.by = spec["by"]
    for key in ("depends", "blocks", "unset_meta"):
        if key in spec:
            setattr(ns, key, list(spec[key]))
    if "meta" in spec:
        ns.meta = [f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in spec["meta"].items()]
    for key in ("require_gates", "recursive", "clear"):
        if key in spec:
            setattr(ns, key, bool(spec[key]))
    if kind == "edit":
        ns.no_parent = "parent" in spec and spec["parent"] is None
        ns.no_priority = "priority" in spec and spec["priority"] is None
    if kind == "gate":
        ns.no_ref = "ref" in spec and spec["ref"] is None
    return ns


def named_in(spec):
    found = []
    for key in ID_FIELDS:
        if isinstance(spec.get(key), int) and not isinstance(spec.get(key), bool):
            found.append(spec[key])
    for key in ID_LISTS:
        found += [v for v in spec.get(key, []) if isinstance(v, int) and not isinstance(v, bool)]
    return found


def refresh_edges_of(ops):
    # the tasks whose edges the single commands start, done and dep add read from the remote before they write
    found = []
    for spec in ops:
        if spec["op"] in ("start", "done", "dep_add"):
            found += named_in(spec)
    return found


def apply_mode(store, ops, args):
    """The store mode the single commands of these operations would use together."""
    if all(s["op"] == "result_add" for s in ops):
        return "write" if any("expect" in s for s in ops) else "none"  # a guard compares with GitHub, not with an old cache
    quiet = getattr(store, "quiet", None)
    if quiet and all(s["op"] == "result_add" or s["op"] == "edit" and quiet(op_namespace(args, "edit", s)) for s in ops):
        return "read"
    return "write"


def journal_view(conn):
    """The tasks as the journal reads them. Every tracked field is stored in the task's own row or its edges, none comes from a parent, a child or a
    dependency, so the rows alone give the events a full load gives, without the derived fields."""
    tasks = {}
    for row in conn.execute("SELECT id, project, title, status, notes, meta, parent_id FROM tasks"):
        meta = json.loads(row["meta"])
        kind = meta.get("type", "task")
        tasks[row["id"]] = {"id": row["id"], "project": row["project"], "title": row["title"], "status": row["status"], "notes": row["notes"], "meta": meta,
                            "type": kind, "parent": row["parent_id"], "start": None if kind in POINTS else normal(meta.get("start")),
                            "due": normal(meta.get(DUE_KEYS[kind])), "depends_on": []}
    for task_id, dep in conn.execute("SELECT task_id, depends_on FROM deps ORDER BY task_id, depends_on"):
        tasks[task_id]["depends_on"].append(dep)
    return tasks


class Batch:
    """The state of one tg apply: which operation created which task or result row, and what each operation touched."""

    def __init__(self, store, conn, args, ops):
        self.store, self.conn, self.args, self.ops = store, conn, args, ops
        self.tasks, self.rows, self.applied, self.touched, self.posted = {}, {}, [], {}, []
        self.edges = {}  # operation index -> the (task, depends_on) pairs it adds or removes
        self.found = set()  # indexes of result_add operations that returned a row which was there before the batch (existing: true)
        self.sent = set()  # indexes of result_add operations whose comment is on GitHub
        self.claims = {}  # operation index -> (task, ClaimOutcome) of a claim comment this batch posted
        self.current = None
        self.last = None  # the tasks after the previous operation, for the journal
        self.embedded = False  # a reference is being read inside a value or a note

    def lookup(self, m, index, strict):
        kind, n = ("row" if m.group(1) else "task"), int(m.group(2))
        table = self.rows if kind == "row" else self.tasks
        if n >= index or n not in table:
            if strict:
                what = "a result_add" if kind == "row" else "an add"
                raise Fail(f"operation {index}: {m.group(0)} must name {what} operation before it")
            return None
        if kind == "task" and self.store.name == "github" and self.embedded:
            raise Fail(f"operation {index}: {m.group(0)} is a task that does not exist on GitHub until the batch is pushed; use it as an id, not inside a value or a note")
        return table[n]

    def number(self, value, index, field):
        if isinstance(value, str):
            m = REF.fullmatch(value)
            if not m or m.group(1):
                raise Fail(f"operation {index}: {field} must be a task id or a reference like @0, not {value!r}")
            return self.lookup(m, index, strict=True)
        if isinstance(value, bool) or not isinstance(value, int):
            raise Fail(f"operation {index}: {field} must be a task id or a reference like @0")
        return value

    def value(self, value, index):
        # a meta value: a string that is exactly one reference becomes the number; everything else is kept
        if isinstance(value, str):
            m = REF.fullmatch(value)
            if m:
                self.embedded = True
                try:
                    return self.lookup(m, index, strict=True)
                finally:
                    self.embedded = False
            return value
        if isinstance(value, list):
            return [self.value(v, index) for v in value]
        if isinstance(value, dict):
            return {k: self.value(v, index) for k, v in value.items()}
        return value

    def text(self, value, index):
        def sub(m):
            self.embedded = True
            try:
                found = self.lookup(m, index, strict=False)
            finally:
                self.embedded = False
            return m.group(0) if found is None else str(found)

        return REF.sub(sub, value) if isinstance(value, str) else value

    def resolve(self, spec, index):
        out = dict(spec)
        for key in ID_FIELDS:
            if key in out and out[key] is not None:
                out[key] = self.number(out[key], index, key)
        for key in ID_LISTS:
            if key in out:
                out[key] = [self.number(v, index, key) for v in out[key]]
        if "meta" in out:
            if not isinstance(out["meta"], dict):
                raise Fail(f"operation {index}: meta must be an object")
            out["meta"] = self.value(out["meta"], index)
        if "notes" in out:
            out["notes"] = self.text(out["notes"], index)
        if "expect" in out:
            out["expect"] = dict(out["expect"], **({"meta": self.value(out["expect"]["meta"], index)} if "meta" in out["expect"] else {}))
        return out

    def guard(self, index, spec):
        expect = spec.get("expect")
        if not expect:
            return
        task_id = spec.get("id", spec.get("task"))
        row = self.conn.execute("SELECT status, meta FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise Fail(f"no such task: {task_id}")
        meta = json.loads(row["meta"])
        actual, ok = {}, True
        if "status" in expect:
            allowed = expect["status"] if isinstance(expect["status"], list) else [expect["status"]]
            actual["status"] = row["status"]
            ok = row["status"] in allowed
        if "meta" in expect:
            actual["meta"] = {k: meta.get(k) for k in expect["meta"]}
            ok = ok and all(json.dumps(meta.get(k), sort_keys=True) == json.dumps(v, sort_keys=True) for k, v in expect["meta"].items())
        if not ok:
            raise GuardFailed(index, expect, actual)

    def journal(self):
        """One journal diff for each operation, as the single commands write them, not one for the net change of the batch."""
        now_state = journal_view(self.conn)
        rows = event_rows(changeset(self.last, now_state), now())
        self.conn.executemany("INSERT INTO events (task_id, project, at, field, old, new) VALUES (?, ?, ?, ?, ?, ?)", rows)
        self.last = now_state

    def lost_in_rollback(self, spec, index=None):
        """On GitHub, an operation whose effect is in the cache only (a local result, a local or deferred key) is gone when the failed write rolls back.
        A result_add that returned a row which was there before this batch lost nothing."""
        if self.store.name != "github" or index in self.found:
            return False
        if spec["op"] == "result_add":
            return spec.get("kind", "task") in self.store.entry.local_results
        if spec["op"] == "edit":
            return self.store.quiet(op_namespace(self.args, "edit", spec))  # an edit with a part for GitHub keeps that part; see restore_local
        return False

    def restore_local(self, indexes, created):
        """After a rollback, write the local and deferred keys of the edits and adds whose part for GitHub arrived, in a transaction of their own, so
        that each of these operations is reached as a whole. `created` maps the index of an add to its number. Returns the indexes that could not be written."""
        failed = set()
        for i in indexes:
            spec = self.ops[i]
            if spec["op"] == "add" and self.store.name == "github" and i in created:
                try:
                    local = {k: v for k, v in self.resolve(spec, i).get("meta", {}).items() if self.store.kind_of(k) == "local"}
                    self.store.keep_local_keys(self.conn, created[i], local)
                except (Fail, StoreError, sqlite3.Error):
                    failed.add(i)
                continue
            if spec["op"] != "edit" or self.store.name != "github":
                continue
            keys = {k for k in (*spec.get("meta", {}), *spec.get("unset_meta", [])) if self.store.kind_of(k) != "through"}
            if not keys:
                continue
            try:
                spec = self.resolve(spec, i)
                if self.conn.execute("SELECT 1 FROM tasks WHERE id=?", (spec["id"],)).fetchone() is None:
                    raise StoreError("the task is not in the cache")  # created by this batch: the cache learns it with its next refresh
                part = {"op": "edit", "id": spec["id"], "meta": {k: v for k, v in spec.get("meta", {}).items() if k in keys},
                        "unset_meta": [k for k in spec.get("unset_meta", []) if k in keys]}
                edit_task(self.store, self.conn, op_namespace(self.args, "edit", part))
            except (Fail, StoreError, sqlite3.Error):
                failed.add(i)
        return failed

    def settles(self, spec):
        return spec["op"] in BATCH_SETTLES and not (spec["op"] == "edit" and getattr(self.store, "quiet", lambda ns: False)(op_namespace(self.args, "edit", spec)))

    def release(self, keep=()):
        """Give back the claim comments of this batch, except those of operations that reached GitHub."""
        for index, (task, outcome) in list(self.claims.items()):
            if index not in keep:
                self.store.remote.abandon(outcome.comment_id, outcome.voided)
                del self.claims[index]

    def left_on_github(self):
        out = {"posted": list(self.posted)} if self.posted else {}
        return out | ({"claims": [{"task": task, "comment": o.comment_id} for task, o in self.claims.values()]} if self.claims else {})

    def run(self, index, spec):
        self.current = index
        kind = spec["op"]
        spec = self.resolve(spec, index)
        self.guard(index, spec)
        remote_only = self.store.name == "github" and getattr(self.store, "caps", None) and self.store.caps.claim
        for key in ("id", "task"):
            if remote_only and kind in ("start", "result_add") and isinstance(spec.get(key), int) and spec[key] < 0:
                raise Fail(f"operation {index}: #{spec[key]} was added in this batch and does not exist on GitHub until the batch is pushed; {kind} it in a later call")
        ns = op_namespace(self.args, kind, spec)
        store = JoinedStore(self.store, self.posted)
        entry = {"op": kind}
        touched = {spec[k] for k in ("id", "task") if isinstance(spec.get(k), int)}
        if kind == "add":
            entry["id"] = self.tasks[index] = add_task(store, self.conn, ns)
            touched = {entry["id"]}
            self.edges[index] = {(entry["id"], d) for d in ns.depends} | {(b, entry["id"]) for b in ns.blocks}
        elif kind == "edit":
            edit_task(store, self.conn, ns)
            entry["id"] = ns.id
        elif kind == "result_add":
            posted = len(self.posted)
            row = add_result_row(store, self.conn, ns)
            if row.get("existing") and row["id"] not in self.rows.values():
                self.found.add(index)
                self.sent.add(index)
            self.rows[index] = row["id"]
            if len(self.posted) > posted:
                self.sent.add(index)
            entry.update(id=ns.id, row=row["id"])
            if row.get("existing"):
                entry["existing"] = True
        elif kind == "drop":
            drop_task(store, self.conn, ns)
            entry["id"] = ns.id
        elif kind in ("start", "done", "reopen"):
            _, warnings = change_status(store, self.conn, ns, {"start": "in_progress", "done": "done", "reopen": "open"}[kind])
            entry["id"] = ns.id
            if warnings:
                entry["warnings"] = warnings
            won = getattr(self.store, "claimed", {}).get(ns.id)
            if won and won.won and won.comment_id:
                self.claims[index] = (ns.id, won)
        elif kind == "dep_add":
            dep_add(store, self.conn, ns)
            self.edges[index] = {(ns.task, ns.depends_on)}
            entry.update(task=ns.task, depends_on=ns.depends_on)
        elif kind == "dep_rm":
            dep_rm(store, self.conn, ns)
            self.edges[index] = {(ns.task, ns.depends_on)}
            entry.update(task=ns.task, depends_on=ns.depends_on)
        elif kind == "rm":
            data, _ = remove_task(store, self.conn, ns)
            entry.update(id=ns.id, deleted=[ns.id, *data.get("descendants", [])])
            touched = set(entry["deleted"])
        elif kind == "gate":
            cleared = set_gate(store, self.conn, ns)
            entry["id"] = ns.id
            if ns.clear:
                entry["cleared"] = cleared
        elif kind == "settle":
            items = settle(store, self.conn)
            entry["items"] = items
            touched = {i["id"] for i in items}
        self.applied.append(entry)
        self.touched[index] = touched
        if kind != "result_add":
            self.journal()


def batch_failure(batch, error):
    """A push that stopped halfway. An operation did not reach GitHub when a step of the push that did not run is about its task, or creates it,
    or when its effect was in the cache only, which the failed write rolled back."""
    done = len(batch.applied)
    message = str(error).splitlines()[0]
    if not error.applied and not error.not_applied:  # it failed before or outside the push: only the posted results are on GitHub
        reached = sorted(batch.sent)
        batch.release()
        return {"ok": False, "error": message, "reached": reached, "not_reached": [i for i in range(len(batch.ops)) if i not in reached],
                "created": {}, "applied": [], "not_applied": [], "posted": batch.posted, "claims": []}
    steps = error.not_applied
    nodes = {int(m.group(1)) for step in steps for m in [re.match(r"(?:update|remove|detach|put) #(-?\d+)", step)] if m}
    pairs = {(int(m.group(1)), int(m.group(2))) for step in steps for m in [re.search(r"dependency #(-?\d+) -> #(-?\d+)", step)] if m}
    under = {int(m.group(1)) for step in steps for m in [re.fullmatch(r"put the new task under #(-?\d+)", step)] if m}
    missed = set()
    for i in range(done):
        op, spec = batch.ops[i]["op"], batch.ops[i]
        if i in batch.found:
            continue
        if op == "add":
            if any(step == f"create {spec['title']!r}" for step in steps):
                missed.add(i)
            elif isinstance(spec.get("parent"), int) and spec["parent"] in under:
                missed.add(i)
        if op in ("dep_add", "dep_rm", "add") and batch.edges.get(i, set()) & pairs:
            missed.add(i)
        if op == "rm" and any(a in batch.touched[i] or b in batch.touched[i] for a, b in pairs):
            missed.add(i)
        if op not in ("dep_add", "dep_rm", "add") and batch.touched.get(i, set()) & nodes or batch.lost_in_rollback(spec, i):
            missed.add(i)
    for i in range(done):  # an operation on a task of this batch is as far as the add that creates it
        if i not in batch.found and batch.ops[i]["op"] != "add" and any(batch.tasks.get(j) in batch.touched.get(i, set()) for j in missed if j in batch.tasks):
            missed.add(i)
    made = [int(m.group(1)) for step in error.applied for m in [re.fullmatch(r"created #(\d+)", step)] if m]
    adds = sorted((batch.tasks[i], i) for i in batch.tasks)  # the plan creates tasks by provisional id
    created = {i: number for (_, i), number in zip(adds, made)}
    missed |= batch.restore_local([i for i in range(done) if i not in missed], created)
    reached = [i for i in range(done) if i not in missed]
    batch.release(keep=reached)
    return {"ok": False, "error": message, "reached": reached, "not_reached": sorted(missed) + list(range(done, len(batch.ops))),
            "created": {str(i): number for i, number in created.items()}, "applied": list(error.applied), "not_applied": list(error.not_applied),
            "posted": batch.posted, "claims": batch.left_on_github().get("claims", [])}


def cmd_apply(store, conn, args):
    ops = args.ops
    batch = Batch(store, conn, args, ops)
    needs_write = any(s["op"] != "result_add" or batch.lost_in_rollback(s) for s in ops)  # a local result must roll back with the batch
    try:
        with store.write(conn, journal=False) if needs_write or store.name == "sqlite" else nullcontext():
            before = load(conn)
            batch.last = journal_view(conn)
            for index, spec in enumerate(ops):
                batch.run(index, spec)
            batch.current = None
    except GuardFailed as e:
        batch.release()
        emit(args, {"ok": False, "index": e.index, "expect": e.expect, "actual": e.actual, **batch.left_on_github()}, f"error: {e}")
        print(f"error: {e}", file=sys.stderr)
        raise Exit(3)
    except RemoteError as e:
        emit(args, batch_failure(batch, e), f"error: {e}")
        print(f"error: {e}", file=sys.stderr)
        raise Exit(4)
    except (Fail, StoreError, sqlite3.Error) as e:
        batch.release()
        if batch.left_on_github():
            emit(args, {"ok": False, "error": str(e), "index": batch.current, **batch.left_on_github()})
        raise
    if os.environ.get("TASKGRAPH_SETTLE") != "manual" and any(batch.settles(s) for s in ops):
        auto_settle(store, conn, args)
    after = load(conn)
    for entry in batch.applied:
        if entry["op"] == "add":
            entry["id"] = store.resolve_id(entry["id"])
    stored = ("title", "notes", "meta", "status", "parent", "depends_on", "done_at", "project")
    moved = sorted(i for i, t in after.items() if i not in before or any(t[k] != before[i][k] for k in stored))
    bases = latest_baselines(conn, sorted({after[i]["project"] for i in moved}))
    rows = result_rows(conn, "WHERE r.task_id IN (SELECT value FROM json_each(?))", (json.dumps(moved),))
    found = {}
    for r in rows:
        found.setdefault(r["task_id"], []).append(without_body({k: r[k] for k in RESULT_COLUMNS}))
    changed = {i: show_data(store, conn, after, after[i], bases.get(i), found.get(i, []))[0] for i in moved}
    ready = [t["id"] for t in select_tasks(after, ready_args(argparse.Namespace(project=args.project, all_projects=False)))]
    token = contract_fields(store, conn)["token"]
    emit(args, {"ok": True, "token": token, "applied": batch.applied, "changed": changed, "ready": ready}, f"applied {len(batch.applied)} operations, token {token}")


WRITES = ("add", "dep add", "dep rm", "start", "done", "drop", "reopen", "edit", "rm", "date", "gate", "settle", "apply")
AUTO_SETTLE = ("add", "dep add", "dep rm", "start", "done", "drop", "reopen", "edit", "rm")
COMMANDS = {
    "add": cmd_add,
    "settle": cmd_settle,
    "dep add": cmd_dep_add,
    "dep rm": cmd_dep_rm,
    "baseline set": cmd_baseline_set,
    "baseline ls": cmd_baseline_ls,
    "baseline diff": cmd_baseline_diff,
    "baseline rm": cmd_baseline_rm,
    "result add": cmd_result_add,
    "result ls": cmd_result_ls,
    "ls": cmd_ls,
    "ready": cmd_ready,
    "show": cmd_show,
    "start": cmd_start,
    "done": cmd_done,
    "reopen": cmd_reopen,
    "drop": cmd_drop,
    "edit": cmd_edit,
    "gate": cmd_gate,
    "rm": cmd_rm,
    "why": cmd_why,
    "date": cmd_date,
    "path": cmd_path,
    "deps": cmd_deps,
    "report": cmd_report,
    "load": cmd_load,
    "agenda": cmd_agenda,
    "changes": cmd_changes,
    "export": cmd_export,
    "tree": cmd_tree,
    "graph": cmd_graph,
    "serve": cmd_serve,
    "projects": cmd_projects,
    "version": cmd_version,
    "graph-data": cmd_graph_data,
    "decisions": cmd_decisions,
    "sync": cmd_sync,
    "snapshot": cmd_snapshot,
    "apply": cmd_apply,
}


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default=argparse.SUPPRESS)
    common.add_argument("--project", default=argparse.SUPPRESS)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--brief", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--fresh", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--stale-ok", action="store_true", default=argparse.SUPPRESS, help="read commands: when the GitHub refresh fails, serve the cache and say so in store.stale")

    parser = argparse.ArgumentParser(prog="tg", parents=[common])
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name, container=sub, **kw):
        return container.add_parser(name, parents=[common], **kw)

    p = command("add")
    p.add_argument("title")
    p.add_argument("--depends", type=int, nargs="+", action="extend", default=[])
    p.add_argument("--blocks", type=int, nargs="+", action="extend", default=[])
    p.add_argument("--notes", default="")
    p.add_argument("--meta", nargs="+", action="extend", default=[])
    p.add_argument("--type")
    p.add_argument("--parent", type=int)
    p.add_argument("--start")
    p.add_argument("--due")
    p.add_argument("--promised")
    p.add_argument("--priority")

    dep = command("dep")
    dep_sub = dep.add_subparsers(dest="dep_command", required=True)
    for name in ("add", "rm"):
        p = command(name, dep_sub)
        p.add_argument("task", type=int)
        p.add_argument("depends_on", type=int)

    base = command("baseline")
    base_sub = base.add_subparsers(dest="baseline_command", required=True)
    p = command("set", base_sub)
    p.add_argument("--label")
    p.add_argument("--replace", action="store_true")
    command("ls", base_sub)
    p = command("diff", base_sub)
    p.add_argument("--label")
    p = command("rm", base_sub)
    p.add_argument("label")

    res = command("result")
    res_sub = res.add_subparsers(dest="result_command", required=True)
    p = command("add", res_sub)
    p.add_argument("id", type=int)
    p.add_argument("--status", required=True)
    p.add_argument("--kind", default="task")
    p.add_argument("--attempt", type=int)
    p.add_argument("--by")
    p.add_argument("--body")
    p.add_argument("--body-file")
    p.add_argument("--summary")
    p.add_argument("--summary-file")
    p.add_argument("--key")
    p = command("ls", res_sub)
    p.add_argument("id", type=int, nargs="?")
    p.add_argument("--kind")
    p.add_argument("--attempt", type=int)
    p.add_argument("--status")
    p.add_argument("--latest", action="store_true")
    p.add_argument("--all-projects", action="store_true")

    p = command("ls")
    p.add_argument("--status", choices=FILTERS, nargs="+", action="extend")
    p.add_argument("--parent", type=int)
    p.add_argument("--type", choices=TYPES, nargs="+", action="extend")
    p.add_argument("--search")
    p.add_argument("--owner")
    p.add_argument("--lane")
    p.add_argument("--team")
    p.add_argument("--meta", nargs="+", action="extend", default=[])
    p.add_argument("--due-before")
    p.add_argument("--priority", nargs="+", action="extend")
    p.add_argument("--gated", action="store_true", help="only tasks with open gates")
    p.add_argument("--sort", choices=SORTS, default="id")
    p.add_argument("--all-projects", action="store_true")

    p = command("ready")
    p.add_argument("--all-projects", action="store_true")

    for name in ("show", "start", "done", "reopen", "rm", "why", "path"):
        p = command(name)
        p.add_argument("id", type=int)
        if name == "rm":
            p.add_argument("--recursive", action="store_true")
        if name == "start":
            p.add_argument("--if-open", action="store_true", help="start the task only when its status is open (checked inside the write); a done or started task is left as it is")
        if name == "done":
            p.add_argument("--require-gates", action="store_true", help="refuse while the task has open gates (or set TASKGRAPH_GATES=refuse)")

    p = command("drop")
    p.add_argument("id", type=int)
    p.add_argument("--why", required=True, help="why the task will not be done; kept as meta dropped_why")

    p = command("gate")
    p.add_argument("id", type=int)
    p.add_argument("key")
    p.add_argument("--label")
    p.add_argument("--ref")
    p.add_argument("--no-ref", action="store_true", help="clear the gate's ref")
    p.add_argument("--clear", action="store_true")

    p = command("edit")
    p.add_argument("id", type=int)
    p.add_argument("--title")
    p.add_argument("--notes")
    p.add_argument("--meta", nargs="+", action="extend", default=[])
    p.add_argument("--unset-meta", nargs="+", action="extend", default=[])
    p.add_argument("--type")
    p.add_argument("--parent", type=int)
    p.add_argument("--no-parent", action="store_true")
    p.add_argument("--priority")
    p.add_argument("--no-priority", action="store_true")

    p = command("date")
    p.add_argument("id", type=int)
    p.add_argument("--start")
    p.add_argument("--due")
    p.add_argument("--promised")
    p.add_argument("--clear", choices=("start", "due", "promised"), nargs="+", action="extend", default=[])

    p = command("settle")
    p.add_argument("--dry-run", action="store_true", help="print what would change and write nothing")

    p = command("agenda")
    p.add_argument("--within", type=int, default=14)
    p.add_argument("--type", choices=TYPES, nargs="+", action="extend")
    p.add_argument("--all-projects", action="store_true")

    p = command("deps")
    p.add_argument("--cross", choices=("lane", "team", "owner", "project"))
    p.add_argument("--open", action="store_true")
    p.add_argument("--all-projects", action="store_true")

    p = command("report")
    p.add_argument("--by", choices=("lane", "team", "owner", "project"), default="lane")
    p.add_argument("--within", type=int, default=14)
    p.add_argument("--since", default="7d")
    p.add_argument("--risks", type=int, default=5)
    p.add_argument("--md", action="store_true")
    p.add_argument("--all-projects", action="store_true")

    p = command("load")
    p.add_argument("--by", choices=("owner", "team", "lane"), default="owner")
    p.add_argument("--weeks", type=int, default=8)
    p.add_argument("--from", dest="start")
    p.add_argument("--week-hours", type=float, default=30)
    p.add_argument("--all-projects", action="store_true")

    p = command("changes")
    p.add_argument("--since", default="7d")
    p.add_argument("--all-projects", action="store_true")

    p = command("export")
    p.add_argument("--out")
    p.add_argument("--svg", help="write the Graph, Swimlane or Timeline view as an SVG file instead of the JSON export")
    p.add_argument("--view", choices=("graph", "lanes", "timeline", "load"), help="view for --svg (default graph)")
    p.add_argument("--goal", type=int, help="show only what this milestone or objective needs (--svg)")
    p.add_argument("--width", type=int, default=1400, help="browser width in pixels for --svg; 640 or less lays the page out for a phone")
    p.add_argument("--state", help="a link from More, Copy link to view, or its query string (--svg)")
    p.add_argument("--all-projects", action="store_true")

    p = command("tree")
    p.add_argument("id", type=int, nargs="?")
    p.add_argument("--children", action="store_true")

    p = command("graph")
    p.add_argument("--out", default=str(DEFAULT_GRAPH))
    p.add_argument("--all-projects", action="store_true")
    p.add_argument("--no-open", action="store_true")
    p.add_argument("--live", action="store_true", help="a page that polls ./version and ./data.json (served by the Taskgraph app or tg serve)")
    p.add_argument("--finished", choices=("full", "slim"), default="full", help="slim (with --live): done and dropped tasks without notes and most meta; the server must answer ./details.json")

    p = command("serve")
    p.add_argument("--port", type=int, default=7777)
    p.add_argument("--all-projects", action="store_true")
    p.add_argument("--no-open", action="store_true")

    command("projects")
    command("version")

    p = command("graph-data")
    p.add_argument("--all-projects", action="store_true")
    p.add_argument("--finished", choices=("full", "slim", "details"), default="full", help="done and dropped tasks in full, slim, or only their notes and meta")

    p = command("decisions")
    p.add_argument("--since", help="leave out a done decision whose done time and newest row are both before DATE (YYYY-MM-DD, today, or an offset like 30d)")

    p = command("sync")
    p.add_argument("--full", action="store_true")

    p = command("snapshot")
    p.add_argument("--results", choices=("open", "all"), default="open")
    p.add_argument("--slim-meta", default="", help="comma-separated meta keys that slim tasks keep")
    p.add_argument("--full", dest="full_ids", type=int, nargs="+", action="extend", default=[], help="tasks to give in full, whatever their status")

    command("apply")
    return parser


def join_offsets(argv):
    out = []
    for arg in argv:
        if out and out[-1] in DATE_FLAGS and re.fullmatch(r"-\d+[dw]", arg):
            out[-1] += "=" + arg
        else:
            out.append(arg)
    return out


def named_ids(args):
    # the task ids a command names, for a store that may need to look one up
    found = []
    for name in ("id", "task", "depends_on", "parent", "depends", "blocks", "full_ids"):
        value = getattr(args, name, None)
        found += value if isinstance(value, list) else [value] if isinstance(value, int) else []
    for spec in getattr(args, "ops", ()):
        found += named_in(spec)
    return found


def check_in_config(project):
    # With TASKGRAPH_CONFIG set, a project the file does not list must not fall back to the default database.
    if not os.environ.get("TASKGRAPH_CONFIG"):
        return
    from tgstore.config import find_config, load_config

    path = find_config()
    if project not in load_config(path).projects:
        raise OutsideConfig(f"project {project} is not in {path}")


def main(argv=None):
    argv = join_offsets(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(argv, argparse.Namespace(db=None, project=None, json=False, brief=False, fresh=False, stale_ok=False))
    args.json = args.json or args.brief
    args.project = args.project or default_project()
    key = f"{args.command} {getattr(args, args.command + '_command')}" if args.command in ("dep", "baseline", "result") else args.command
    try:
        check_in_config(args.project)
        if key == "apply":
            args.ops = read_ops(args)
        store = open_store(args)
        mode = "write" if key in WRITES else "none" if key in ("result add", "sync") else "read"
        if key == "edit" and getattr(store, "quiet", lambda a: False)(args):
            mode = "read"  # only local-only and deferred keys: nothing goes to the remote, so there is nothing to refresh for
        if key == "apply":
            mode = apply_mode(store, args.ops, args)
        conn = store.connect(fresh=args.fresh, mode=mode, stale_ok=args.stale_ok and mode == "read")
        if hasattr(store, "ensure"):
            store.ensure(conn, named_ids(args))
        if hasattr(store, "fresh_edges") and (key in ("start", "done", "dep add") or args.fresh or key == "apply" and refresh_edges_of(args.ops)):
            store.fresh_edges(conn, named_ids(args) if key != "apply" or args.fresh else refresh_edges_of(args.ops))  # an edge alone moves no updated_at on the remote, so a refresh may not have seen it
        COMMANDS[key](store, conn, args)
        if key in AUTO_SETTLE and mode == "write" and os.environ.get("TASKGRAPH_SETTLE") != "manual":
            auto_settle(store, conn, args)
    except Exit as e:
        return e.code
    except OutsideConfig as e:
        print(f"error: {e}", file=sys.stderr)
        return 3
    except (Fail, StoreError, sqlite3.Error) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0
