"""The Board: run.py's one reader and batched writer of Taskgraph.

One `tg snapshot` fills the Board; reads come from memory. Writes are queued, applied to the in-memory copy at once
(so a command reads its own writes) and sent in order by `flush()` as one `tg apply`. A write that builds a new value
from the old one (the keys in GUARDED_META) carries a guard on the value it read, so another writer's change is a
Conflict and not a lost update.

Rule for a guarded write: build the new value from the dict that the last `get()` of that task returned. `get()` sets what
the guard expects; a value built from an older dict, after a `get()` that read newer state, carries a guard that matches the
newer state and so does not catch the lost update. The Board cannot check this: it hands out copies.

The Board never starts a process itself: `call(args, input)` runs `tg` with the arguments after `--db --project
--json` and returns (exit code, stdout, stderr).
"""

import contextlib
import copy
import datetime
import json

from host import HostError

# Meta keys whose new value a command builds from the value it read.
GUARDED_META = ("sessions", "mailbox", "mailbox_ids", "ci_refs", "rounds")


CONFLICT_EXIT = 6  # the exit code of a command that stops on a Conflict; 1 to 5 are taken (tool failure, refusal, STOP, decide)


class NotLoaded(LookupError):
    """The snapshot does not hold this task, or not its results."""


class SlimRead(LookupError):
    """Code read a meta key that the slim list lacks, or the results of a slim task."""


class Conflict(HostError):
    """A guard failed at flush: another writer changed the state the write was built from. The Board dropped the
    operation whose guard failed (`dropped` lists them all) and its copy, and sent the rest of the batch; `ops` is the batch
    of the first failure, `index` its operation whose guard failed."""

    def __init__(self, message, index, expect, actual, ops, dropped=()):
        super().__init__(message, CONFLICT_EXIT)
        self.index, self.expect, self.actual, self.ops, self.dropped = index, expect, actual, ops, list(dropped)


class SlimMeta(dict):
    """The meta of a slim task: it holds the keys that the snapshot asked for, and any other key raises."""

    def __init__(self, data, known):
        super().__init__(data)
        self.known = set(known)

    def __bool__(self):
        return True  # `task.get("meta") or {}` must not replace it with a meta that reads as complete

    def _check(self, key):
        if key not in self.known and not dict.__contains__(self, key):
            raise SlimRead(f"meta key {key!r} of a slim task was not loaded")

    def __getitem__(self, key):
        self._check(key)
        return dict.__getitem__(self, key)

    def get(self, key, default=None):
        self._check(key)
        return dict.get(self, key, default)

    def __contains__(self, key):
        self._check(key)
        return dict.__contains__(self, key)

    def pop(self, key, *default):
        self._check(key)
        return dict.pop(self, key, *default)

    def setdefault(self, key, default=None):
        self._check(key)
        return dict.setdefault(self, key, default)

    def __setitem__(self, key, value):
        self.known.add(key)
        dict.__setitem__(self, key, value)

    def update(self, *args, **kw):
        for key in dict(*args, **kw):
            self.known.add(key)
        dict.update(self, *args, **kw)

    def _partial(self, *args, **kw):
        raise SlimRead("a slim meta holds only the keys that were asked for; read the task in full")

    __iter__ = keys = items = values = copy = _partial

    def __deepcopy__(self, memo):
        return SlimMeta(copy.deepcopy(dict(dict.items(self)), memo), self.known)


class SlimTask(dict):
    """A done task, or a task of another project, as the snapshot lists it: no results, meta cut to the asked keys."""

    def __getitem__(self, key):
        if key == "results" and not dict.__contains__(self, key):
            raise SlimRead("the results of a slim task were not loaded")
        return dict.__getitem__(self, key)

    def get(self, key, default=None):
        if key == "results" and not dict.__contains__(self, key):
            raise SlimRead("the results of a slim task were not loaded")
        return dict.get(self, key, default)

    def __deepcopy__(self, memo):
        return SlimTask({k: copy.deepcopy(v, memo) for k, v in self.items()})


UNSET = object()  # "leave this field out" where None means a value


class Pending:
    """The answer of one queued operation; `value` is set by the flush that sends it."""

    def __init__(self):
        self.value = None
        self.local = None  # the row of a queued result_add as the copy holds it, until the flush gives its id
        self.group = None  # the operations queued in one `together()` block stand or fall with each other


def gates_after(gates, key, label=None, ref=UNSET, clear=False):
    """The `gates` meta after `tg gate` set or cleared `key` (the gate's `since` is the time of this call when it is new)."""
    gates = dict(gates) if isinstance(gates, dict) else {}
    if clear:
        gates.pop(key, None)
    else:
        old = gates.get(key) if isinstance(gates.get(key), dict) else {}
        gates[key] = {"label": label if label is not None else old.get("label") or key,
                      "ref": old.get("ref") if ref is UNSET else ref, "since": old.get("since") or _now()}
    return gates


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Board:
    def __init__(self, call, project, refused=HostError, slim_meta=()):
        self.call, self.project, self.refused = call, project, refused
        self.slim_meta = tuple(dict.fromkeys([*GUARDED_META, *slim_meta]))
        self.queue = []  # [(operation, Pending)]
        self.group = None
        self.basis = {}  # id -> the guarded meta values as the caller last saw them; it outlives the copy
        self.readonly = False  # flush sends nothing: a read-only command keeps its edits in memory and drops them
        self.held = False  # a write was queued while readonly: the caller reads and resets it
        self.effects = 0  # outside effects and flushes that wrote, since the command started; a restart is allowed while it is 0
        self.drop()

    def drop(self):
        """Forget the copy (not the queue)."""
        self.loaded = False
        self.full = {}  # id -> task as `show` gives it
        self.slim = {}  # id -> SlimTask
        self.results = {}  # id -> rows, for the tasks in `known_results`
        self.known_results = set()
        self.stale = set()  # ids whose copy a flushed result row made out of date
        self.ready_ids = []
        self.token = None
        self.fresh_next = False

    @property
    def dirty(self):
        return bool(self.queue)

    def restart(self):
        """Start over after a Conflict: nothing queued, nothing seen, nothing held; the next read takes a new snapshot."""
        self.queue = []
        self.group = None
        self.basis = {}
        self.effects = 0
        self.drop()

    def invalidate(self):
        """Flush what is queued, then forget the copy: the next read takes a new snapshot."""
        self.flush()
        self.drop()

    def _snapshot(self, results, full, fresh):
        args = ["snapshot", "--results", results]
        if self.slim_meta:
            args += ["--slim-meta", ",".join(self.slim_meta)]
        if full:
            args += ["--full", *map(str, full)]
        if fresh or self.fresh_next:
            args.append("--fresh")
        code, out, err = self.call(args)
        if code != 0:
            raise self.refused(f"tg snapshot failed: {err.strip()}", 1)
        self.fresh_next = False
        return json.loads(out)

    def _fill_slim(self, item):
        meta = item.get("meta") or {}
        slim = SlimTask({**item, "meta": SlimMeta(meta, self.slim_meta)})
        return slim

    def load(self, results="open", full=(), fresh=False):
        """Read the project in one process and replace the copy."""
        self.flush()
        data = self._snapshot(results, full, fresh)
        self.drop()
        self.loaded, self.token = True, data["token"]
        for task in data["tasks"]:
            self.full[task["id"]] = task
        for task in data["full"].values():
            self.full[task["id"]] = task
        for item in data["slim"]:
            if item["id"] not in self.full:
                self.slim[item["id"]] = self._fill_slim(item)
        self.results = {int(k): rows for k, rows in data["results"].items()}
        if results == "all":
            self.known_results = {i for i, t in {**self.full, **self.slim}.items() if t.get("project") == self.project}
        else:
            self.known_results = set(self.full) | {i for i, t in self.slim.items() if t.get("type") == "decision"}
        self.known_results |= {int(i) for i in data["full"]}
        self.ready_ids = data["ready"]

    def reload(self, ids, fresh=False):
        """Read these tasks again, in full and with their results, after a lock or another writer."""
        ids = [int(i) for i in ids]
        if not self.loaded:
            self.load(full=ids, fresh=fresh)
            return
        self.flush()
        data = self._snapshot("open", ids, fresh)
        self.token = data["token"]
        for i in ids:
            task = data["full"][str(i)]
            self.full[i] = task
            self.slim.pop(i, None)
            self.results[i] = data["results"].get(str(i), [])
            self.known_results.add(i)
            self.stale.discard(i)
        self.ready_ids = data["ready"]

    def expire(self, ids):
        """These tasks may have changed outside: send the queue, then read them again at their next read."""
        self.flush()
        if self.loaded:
            self.stale.update(int(i) for i in ids)

    # --- reads

    def _fresh(self, tid):
        if tid in self.stale:
            self.reload([tid])

    def _see(self, task, own=True):
        """Note the guarded values of a task that goes to a caller: a write built from them expects exactly these. Only the
        caller's own read of the task (`own`) replaces what it saw; a whole-board read notes a task that has nothing noted."""
        if own or task["id"] not in self.basis:
            meta = task["meta"]
            self.basis[task["id"]] = {k: copy.deepcopy(meta.get(k)) for k in GUARDED_META}
        return task

    def forget(self, ids):
        """These tasks were written outside the Board: what the caller saw of them no longer stands for the state."""
        for i in ids:
            self.basis.pop(int(i), None)

    def get(self, tid):
        """A copy of the task: full, or slim (which raises on what it lacks). NotLoaded when the snapshot lacks it."""
        tid = int(tid)
        self._fresh(tid)
        if tid in self.full:
            return self._see(copy.deepcopy(self.full[tid]))
        if tid in self.slim:
            return self._see(copy.deepcopy(self.slim[tid]))
        raise NotLoaded(f"task {tid} is not in the snapshot")

    def has_full(self, tid):
        tid = int(tid)
        return tid in self.full and tid not in self.stale

    def rows(self, tid):
        tid = int(tid)
        self._fresh(tid)
        if tid in self.slim and tid not in self.known_results:
            raise SlimRead(f"the results of slim task {tid} were not loaded")
        if tid not in self.known_results:
            raise NotLoaded(f"the results of task {tid} are not in the snapshot")
        return copy.deepcopy(self.results.get(tid, []))

    def _all_fresh(self):
        if self.stale:
            self.reload(sorted(self.stale))

    def tasks(self):
        """Every task that is neither done nor dropped, as full copies, by id."""
        self._all_fresh()
        return [self._see(copy.deepcopy(t), own=False) for _, t in sorted(self.full.items()) if t["status"] not in ("done", "dropped")]

    def everything(self):
        """Every task the Board holds, full where it has the full task, by id."""
        self._all_fresh()
        return [self._see(copy.deepcopy(t), own=False) for _, t in sorted({**self.slim, **self.full}.items())]

    def slims(self):
        return [self._see(copy.deepcopy(t), own=False) for _, t in sorted(self.slim.items())]

    def ready(self):
        return list(self.ready_ids)

    # --- writes

    def _held(self, tid):
        tid = int(tid)
        self._fresh(tid)
        held = self.full.get(tid) or self.slim.get(tid)
        if held is None:
            raise NotLoaded(f"task {tid} is not in the snapshot")
        return held

    def _copy(self, tid):
        """The copy of a task that a status or gate change is applied to, or None when the Board holds no copy. It does not
        read again after a result row (only the rows are out of date)."""
        return self.full.get(int(tid)) or self.slim.get(int(tid))

    def edit(self, tid, meta=None, unset=(), notes=None, title=None, parent=UNSET):
        """Queue an edit of meta keys (set `meta`, remove `unset`). A key in GUARDED_META expects the value this Board holds
        for it, so the Board must hold the task then (NotLoaded otherwise). The edit is applied to the copy when the Board holds
        the task; an edit of other keys needs no read."""
        tid = int(tid)
        meta, unset = copy.deepcopy(dict(meta or {})), list(unset)
        op = {"op": "edit", "id": tid}
        if meta:
            op["meta"] = meta
        if unset:
            op["unset_meta"] = unset
        if notes is not None:
            op["notes"] = notes
        if title is not None:
            op["title"] = title
        if parent is not UNSET:
            op["parent"] = parent
        keys = [k for k in dict.fromkeys([*meta, *unset]) if k in GUARDED_META]
        if keys:
            if tid not in self.basis:
                self._see(copy.deepcopy(self._held(tid)))
            op["expect"] = {"meta": {k: copy.deepcopy(self.basis[tid][k]) for k in keys}}
            for k in keys:
                self.basis[tid][k] = copy.deepcopy(meta[k]) if k in meta else None
        held = None if tid in self.stale else self.full.get(tid) or self.slim.get(tid)
        if held is not None:
            held["meta"].update(copy.deepcopy(meta))
            for key in unset:
                held["meta"].pop(key, None)
            if notes is not None:
                held["notes"] = notes
            if title is not None:
                held["title"] = title
            if parent is not UNSET:
                held["parent"] = parent
        return self._queue(op)

    def start(self, tid):
        held = self._copy(tid)
        if held is not None:
            held["status"] = "in_progress"
        return self._queue({"op": "start", "id": int(tid), "expect": {"status": ["open"]}})

    def done(self, tid):
        held = self._copy(tid)
        if held is not None:
            held["status"] = "done"
        return self._queue({"op": "done", "id": int(tid)})

    def drop_task(self, tid, why):
        """Queue `tg drop` for an open or started task. The write expects that status, so a task that finished meanwhile is a Conflict."""
        held = self._copy(tid)
        if held is not None:
            held["status"] = "dropped"
            held["meta"].update(dropped_why=why)
        return self._queue({"op": "drop", "id": int(tid), "why": why, "expect": {"status": ["open", "in_progress"]}})

    def gate(self, tid, key, label=None, ref=UNSET, clear=False):
        """Queue a gate set (`ref` None: no ref; left out: keep the old one) or its clear. The copy takes the gate as `tg gate`
        stores it, apart from `since` when the gate is new; the flush replaces it with the stored one."""
        held = self._copy(tid)
        op = {"op": "gate", "id": int(tid), "key": key}
        if clear:
            op["clear"] = True
        else:
            if label is not None:
                op["label"] = label
            if ref is not UNSET:
                op["ref"] = ref
        if held is not None:
            gates = gates_after(held["meta"].get("gates"), key, label, ref, clear)
            if gates:
                held["meta"]["gates"] = gates
            else:
                held["meta"].pop("gates", None)
        return self._queue(op)

    def settle(self):
        """Queue `tg settle`. Its items come with the flush, in the returned Pending's `value["items"]`."""
        return self._queue({"op": "settle"})

    def result_add(self, tid, kind, attempt, by, status, body, summary="", key=None):
        """Queue a result row. The row id comes with the flush, in the returned Pending's `value` (the row). With a `key`,
        Taskgraph adds nothing when the task has a row with that key, and the answer says `existing`."""
        op = {"op": "result_add", "id": int(tid), "kind": kind, "attempt": attempt, "by": by, "status": status, "body": body}
        if summary:
            op["summary"] = summary
        if key:
            op["key"] = key
        pending = self._queue(op)
        if self.loaded and int(tid) in self.known_results:
            pending.local = {"id": None, "task_id": int(tid), "at": _now(), "status": status, "kind": kind, "attempt": attempt,
                             "author": by, "body": body, "summary": summary}
            self.results.setdefault(int(tid), []).append(pending.local)
        return pending

    @contextlib.contextmanager
    def together(self):
        """Operations queued in this block stand or fall together: when the guard of one fails at the flush, the others of the
        block are dropped with it (a status change that belongs to a guarded edit must not land without it)."""
        outer = self.group
        self.group = outer if outer is not None else object()
        try:
            yield
        finally:
            self.group = outer

    def _queue(self, op):
        pending = Pending()
        pending.group = self.group
        self.held = self.held or self.readonly
        self.queue.append((op, pending))
        return pending

    def flush(self):
        """Send the queue as one `tg apply`, in order, and replace the changed tasks with the answer. An operation whose guard
        failed is dropped alone and the rest is sent again (a plain write or a status change queued beside it must land); the
        Conflict then names every dropped operation."""
        if self.readonly:
            self.queue = []
            return
        if not self.queue:
            return
        queue, self.queue = self.queue, []
        dropped = []
        for _ in range(1 + sum(1 for op, _ in queue if "expect" in op)):
            ops = [op for op, _ in queue]
            code, out, err = self.call(["apply"], json.dumps({"ops": ops}))
            if code == 3:
                found = json.loads(out)
                index = found.get("index", 0)
                dropped.append((ops[index] if 0 <= index < len(ops) else {}, found, ops))
                if 0 <= index < len(queue):
                    group = queue[index][1].group
                    gone = [i for i, (_, p) in enumerate(queue) if i != index and group is not None and p.group is group]
                    dropped.extend((ops[i], found, ops) for i in gone)
                    queue[:] = [item for i, item in enumerate(queue) if i != index and i not in gone]
                if not queue:
                    break
                continue
            break
        else:
            code = 3
        if code == 0 and queue:
            self.effects += 1  # a write reached Taskgraph: a command that restarts would write it again
            answer = json.loads(out)
            if dropped:
                self.drop()
            self._applied(queue, answer)
        if dropped:
            self.drop()
            names = "; ".join(f"operation {self._name([op], 0)} expected {json.dumps(f.get('expect'))}, found {json.dumps(f.get('actual'))}"
                              for op, f, _ in dropped)
            first = dropped[0][1]
            kept = "the other writes of the batch were applied" if queue and code == 0 else "nothing was written"
            raise Conflict(f"conflict: another writer changed what a write was built from: {names}; {kept}; "
                           "run the command again", first.get("index", 0), first.get("expect"), first.get("actual"),
                           dropped[0][2], dropped=[op for op, _, _ in dropped])
        if code == 0:
            return
        self.drop()
        if code == 4:
            self.fresh_next = True
            try:
                found = json.loads(out)
            except ValueError:
                found = {}
            missed = [self._name(ops, i) for i in found.get("not_reached", [])]
            reached = [self._name(ops, i) for i in found.get("reached", [])]
            raise self.refused("tg apply stopped halfway on GitHub. Did not reach GitHub: "
                               f"{', '.join(missed) or 'unknown'}. Reached GitHub: {', '.join(reached) or 'nothing'}. "
                               "Run the command again; it reads GitHub afresh and finishes the rest.", 1)
        raise self.refused(f"tg apply failed: {err.strip()}", 1)

    @staticmethod
    def _name(ops, index):
        op = ops[index] if 0 <= index < len(ops) else {}
        return f"{op.get('op', '?')} #{op.get('id', op.get('task', '?'))}"

    def _applied(self, queue, answer):
        if self.loaded:
            self._take(queue, answer)
        else:
            for (_, pending), item in zip(queue, answer.get("applied", [])):
                pending.value = item

    def _take(self, queue, answer):
        self.token = answer.get("token", self.token)
        for task in (answer.get("changed") or {}).values():
            tid = task["id"]
            self.full[tid] = task
            self.slim.pop(tid, None)
        self.ready_ids = answer.get("ready", self.ready_ids)
        for (op, pending), item in zip(queue, answer.get("applied", [])):
            pending.value = item
            if op["op"] != "result_add":
                continue
            if pending.local is None:
                self.stale.add(op["id"])
                continue
            if item.get("existing"):  # a keyed row that was there: the copy added a second one
                rows = self.results.get(op["id"], [])
                if pending.local in rows:
                    rows.remove(pending.local)
                self.stale.add(op["id"])
                continue
            pending.local["id"] = item["row"]
            held = self.full.get(op["id"])
            if held is not None and item["row"] not in [r["id"] for r in held.get("results") or []]:
                held.setdefault("results", []).append({k: v for k, v in pending.local.items() if k != "body"})
