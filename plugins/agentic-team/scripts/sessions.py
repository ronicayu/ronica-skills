"""The claude sessions of a task: find, start, stop, restore, and the row and files that each one has."""

import contextlib
import mailbox as mbx
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

import host as codehost
from config import manager_version
from effects import effect, flush_at_release
from lifecycle import (awaiting, files_text, idle_kept, is_worker_result, newest_entry, next_phase, recorded_sessions,
                       Refused, revision_of, task_rows, turn_ended, unmerged, wanted_attempt, work_filed)
from runtime import (find_transcript, INBOX_DIR, ls_shape, MANAGER_SESSION, SANDBOX_HINT, STOPPED_FILE, TASK_NAME,
                     TRUST_HINT, VERIFIER_QUIET_MINUTES)
from textutil import first_line, minutes_since, unquoted
from worktrees import disposable, disposable_patterns, remove_worktree


BACKGROUNDED = re.compile(r"backgrounded\s*\u00b7\s*([0-9A-Za-z-]+)")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")
LOG_LINES, LOG_CHARS = 15, 2000


def plugin_field():
    """The `plugin` key of a `sessions` entry: the agentic-team version of the run.py that started the session, so that a
    retro can group sessions by version. Left out when plugin.json cannot be read."""
    version = manager_version()
    return {"plugin": version} if version else {}


def stop_session(run, sid, check=True):
    """`claude stop <sid>`, and on success note the id in the run directory's stopped-sessions file. `claude stop`
    keeps the row's state and removes its status and pid, so a stopped `working` row looks like a row whose
    process died; Run.sessions reads this file to tell them apart."""
    out = run.claude("stop", sid, check=check)
    if out.returncode == 0:
        effect()
        try:
            with stopped_file_lock(run):  # another task's command may rewrite the file at the same moment
                with open(os.path.join(run.run_dir, STOPPED_FILE), "a", encoding="utf-8") as fh:
                    fh.write(f"{sid}\n")
        except (OSError, mbx.Fail):
            pass  # the 30-minute rule still ends the row
    return out


def stopped_file_lock(run):
    """A short flock of its own around every append to, and rewrite of, the stopped-sessions file. The task locks do not
    cover it: two tasks' commands, each under its own lock, write the one file."""
    return mbx.locked(os.path.join(run.run_dir, "locks", "stopped-sessions.lock"), mbx.lock_seconds(10))


def own_sessions(run, tid, kind=None, attempt=None):
    """The task's session rows. A row with no attempt (an unrecorded one in the shared task folder) is the
    current attempt's, so it matches any attempt."""
    return [s for s in run.sessions() if s.task_id == tid and (kind is None or s.kind == kind)
            and (attempt is None or s.attempt is None or s.attempt == attempt)]


def live_count(run):
    """The live session rows that hold a slot. With revisions on for its task, a kept idle/working row (idle_kept) holds
    none, as a kept idle row with state done holds none."""
    found = {}

    def kept(s):
        if s.task_id not in found:
            task = run.show(s.task_id)
            # with revisions off nothing stops a kept row (kept_rows), so it keeps its slot
            found[s.task_id] = (run.results_for(s.task_id), wanted_attempt(task)) if revision_cap(run, task) > 0 else None
        return found[s.task_id] is not None and idle_kept(s, found[s.task_id][0], found[s.task_id][1])

    return sum(1 for s in run.sessions() if s.kind and s.live and not s.ghost and not (s.status == "idle" and kept(s)))


def restore_lost_sessions(run, task):
    """Rebuild the `sessions` meta of a task in progress that lost it with this machine's Taskgraph cache
    (restore_sessions); one that cannot be rebuilt safely is refused with the reason."""
    if task["status"] != "in_progress" or not run.cache_lost(task):
        return
    why = restore_sessions(run, task)
    if why:
        raise Refused(f"#{task['id']} attempt {wanted_attempt(task)}: {why[0]}; {why[1]}")


def restore_sessions(run, task):
    """Rebuild the `sessions` meta of a task in progress that lost it with this machine's Taskgraph cache (cache_lost)
    from the `claude agents` rows tied to the task: by folder, or by session name (Run.tie_by_name). `session` gets the
    newest worker row's name of the current attempt. Written when a row is found or when the attempt has a worker
    result (nothing then rests on a session); None after the write. Else nothing is written, so that no command reads
    a worker that may run on another machine as dead: (detail, next) for the refusal or the record event."""
    tid, attempt = task["id"], wanted_attempt(task)
    found = [s for s in run.sessions() if s.task_id == tid and s.kind and s.sid]
    if not found and not task_rows(run.results_for(tid), attempt):
        return (f"no `sessions` meta (it stays in the local Taskgraph cache, and this cache does not have it) and no "
                f"`claude agents` row for the task; its worker may run on another machine",
                f"run run.py there; or, if the worker is gone, tg edit {tid} --meta sessions='[]' and run.py record "
                f"(salvages its report or files DIED)")
    entries = []
    for s in found:
        m = TASK_NAME.match(s.name) if s.kind == "task" else None
        number = s.attempt or (int(m.group(2)) if m else attempt)
        entries.append({"id": s.sid, "kind": s.kind, "attempt": number, "name": s.name or s.wtname, "worktree": s.wtname,
                        **({"sessionId": s.row["sessionId"]} if s.row.get("sessionId") else {})})
    entries.sort(key=lambda e: (e["attempt"], e["kind"] != "task"))
    workers = [e for e in entries if e["kind"] == "task" and e["attempt"] == attempt]
    fields = {"session": workers[-1]["name"]} if workers and not (task.get("meta") or {}).get("session") else {}
    run.set_meta(task, sessions=entries, **fields)
    run._sessions = None
    run.emit("sessions-restored", tid, attempt, None,
             f"the local Taskgraph cache had no `sessions` meta; rebuilt it from {len(entries)} `claude agents` row(s)"
             + (f" ({', '.join(e['id'] for e in entries)})" if entries else "")
             + "; the role, tier and verify kind stored at launch are not in it, so the task's role now counts")
    return None


RECORD_KINDS = ("check", "triage")  # rows that record a Manager's step; they are no work of the task, so status's "last" skips them


def arrived(task, rows):
    """The current attempt has a result that is not a pause marker, and no verdict is recorded."""
    attempt = wanted_attempt(task)
    latest = task_rows(rows, attempt)
    return bool(attempt is not None and latest and latest[-1]["status"] != "STOPPED"
                and not (task.get("meta") or {}).get("verdict"))


class LockBusy(Refused):
    """Another process holds the lock."""


def transition(run, task, event, unset=(), **meta):
    """Write the phase `event` moves the task to, with `meta` and the removal of the `unset` keys in the same edit, to
    Taskgraph and the task dict. Nothing is written when the phase stays and there is nothing else."""
    phase = next_phase(task, event)
    if unset:
        run.write_meta(task, unset=unset, **meta, phase=phase)
    elif meta or (task.get("meta") or {}).get("phase") != phase:
        run.set_meta(task, **meta, phase=phase)


def revision_cap(run, task):
    """The revisions one attempt may have: the task's plan key `revisions`, else [verify] revisions_per_attempt."""
    value = (task.get("meta") or {}).get("revisions")
    try:
        return max(0, int(value)) if value is not None and str(value).strip() != "" else run.config["verify"]["revisions_per_attempt"]
    except (TypeError, ValueError):
        return run.config["verify"]["revisions_per_attempt"]


def stopped_ids(run):
    """The session ids that run.py stopped (the stopped-sessions file)."""
    try:
        with open(os.path.join(run.run_dir, STOPPED_FILE), encoding="utf-8") as fh:
            return {line.strip() for line in fh if line.strip()}
    except OSError:
        return set()


def kept_reason(run, task, kind, rows, stopped_too=False):
    """Why the attempt's session of `kind` (task or verify) cannot be resumed for a revision, or None when it is kept: its
    entry has a full session id; its row is not live, failed or stopped by run.py (a row that is gone is fine while its
    transcript stays); its transcript and its folder exist; and its newest row of the current revision is younger than
    [verify] keep_sessions_minutes. With `stopped_too` a stopped session of any age will do: its conversation resumes."""
    attempt = wanted_attempt(task)
    entry = newest_entry(task, kind, attempt)
    word = "worker" if kind == "task" else "verifier"
    if not entry:
        return f"no {word} session is recorded for attempt {attempt}"
    if not entry.get("sessionId"):
        return f"the {word} session {entry['id']} has no full session id on file"
    row = next((s for s in run.sessions() if s.sid == entry["id"]), None)
    # a verifier still in its turn after its row is kept: revise waits for it (busy_rows)
    if row is not None and (row.state in (("failed",) if stopped_too else ("failed", "stopped"))
                            or (row.live and (row.stuck if kind == "verify" else not turn_ended(row, rows, attempt)))):
        return f"the {word} session {row.describe()} is {'still running' if row.live else row.state}"
    if not stopped_too and entry["id"] in stopped_ids(run):
        return f"the {word} session {entry['id']} was stopped"
    folder = os.path.join(run.wt_dir, entry.get("worktree") or f"task-{task['id']}")
    if not os.path.isdir(folder):
        return f"the {word}'s folder {os.path.basename(folder)} is gone"
    if not find_transcript(run, folder, entry["id"], {"sessionId": entry["sessionId"], "id": entry["id"]})[0]:
        return f"the {word} session {entry['id']} has no transcript"
    if stopped_too:
        return None
    own = [r for r in task_rows(rows, attempt, kind) if kind == "task" and is_worker_result(r)
           or kind == "verify" and r.get("author") == (entry.get("name") or entry.get("worktree"))]
    if not own:
        return f"the {word} filed no row in this revision"
    if minutes_since(own[-1].get("at")) >= run.config["verify"]["keep_sessions_minutes"]:
        return f"the {word}'s row #{own[-1]['id']} is older than {run.config['verify']['keep_sessions_minutes']} minutes"
    return None


class Snapshot:
    """Taskgraph state that `record` and `status` both read."""

    def __init__(self, run, ready=True, reread=True):
        """`reread` False takes the tasks and the ready list as the Board holds them (the flush answer keeps them current) and
        holds no result rows; the Board reads the project only when it holds nothing."""
        board = run.board
        if reread:
            board.load(results="all")  # a new read: the Board's copy is as old as the last one
        else:
            board.flush()
            if not board.loaded:
                board.load()
        everything = [ls_shape(t) for t in board.everything() if t.get("project") == run.project]
        self.by_id = {t["id"]: t for t in everything}
        started = [t for t in everything if t["status"] == "in_progress" and t["type"] == "task"]
        self.in_progress = [t for t in started if not awaiting(t)]  # a closed task that waits for its merge is not in flight
        self.awaiting = [t for t in started if awaiting(t)]
        self.done = [t for t in everything if t["status"] == "done" and t["type"] == "task"]
        self.closed = sorted(self.awaiting + self.done, key=lambda t: t["id"])
        self.results = {t["id"]: rows for t in everything if reread and (rows := board.rows(t["id"]))}
        self.decisions = [t for t in everything if t["type"] == "decision" and t["status"] in ("open", "in_progress")]
        self.ready = [self.by_id[i] for i in board.ready() if i in self.by_id] if ready else []

    def rows(self, tid):
        return self.results.get(tid, [])

    def waiting_decisions(self, task):
        open_ids = {d["id"] for d in self.decisions}
        return [d for d in task.get("waits_for") or [] if d in open_ids]

    def ready_tasks(self):
        """(ready task ids, [(task id, unmerged dependency id)])"""
        free, waits = [], []
        for task in (t for t in self.ready if t["type"] == "task"):
            behind = [d for d in task.get("depends_on") or []
                      if d in self.by_id and unmerged(self.by_id[d])]
            if behind:
                waits.append((task["id"], behind[0]))
            else:
                free.append(task["id"])
        return free, waits


def inbox_path(run, name):
    return os.path.join(run.run_dir, INBOX_DIR, name)


def attempt_file(run, tid, attempt, ext):
    """A file of one attempt in the inbox folder: its context (ctx.json) and its session's socket address (addr)."""
    return inbox_path(run, f"{tid}-{attempt}.{ext}")


def lock_file(run, tid):
    """The lock of one task: every run.py command that changes the task, and the worker's report command, hold it."""
    return os.path.join(run.run_dir, "locks", f"task-{tid}.lock")


@contextlib.contextmanager
def task_lock(run, tid, seconds=None):
    """Hold the task's lock (flock) for the block, so the operator's terminal run.py and the Manager's cannot
    interleave a stop, a close or a launch with a delivery or a DIED row. It is re-entrant within one command."""
    if run.readonly:  # nothing is written, so there is nothing to interleave
        yield
        return
    held = run.locks.get(tid, 0)
    if held:
        run.locks[tid] = held + 1
        try:
            yield
        finally:
            run.locks[tid] -= 1
        return
    try:
        guard = mbx.locked(lock_file(run, tid), seconds)
        guard.__enter__()
    except mbx.Busy as exc:
        raise LockBusy(str(exc), exc.code)
    except mbx.Fail as exc:
        raise Refused(str(exc), exc.code)
    run.locks[tid] = 1
    try:
        run.board.expire([tid])  # what other processes wrote before the lock is read again
        yield
    finally:
        run.locks.pop(tid, None)
        try:
            flush_at_release(run, sys.exc_info()[0] is not None)
        finally:
            guard.__exit__(None, None, None)


def advisor_mode(run):
    return run.config["advisor"]["mode"]


def session_args(run, worktree, name, model, effort, settings=None):
    return ["--bg", "--worktree", worktree, *session_options(run, name, model, effort, settings)]


def session_options(run, name, model, effort, settings=None):
    """The options of a session, which its start and each resume pass. A resume with an option starts a copy of the
    conversation, and so does one without when the CLI cannot read which sessions run (CLI 2.1.357). A copy has none of the
    job's saved options: without these it would lose the check-in hook and the deny rules."""
    cmd = ["--agent", "agentic-team:worker"]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    if advisor_mode(run) == "builtin":
        cmd += ["--advisor", run.config["advisor"]["model"]]
    cmd += ["--permission-mode", run.config["sessions"]["permission_mode"], "--name", name]
    return cmd + (["--settings", settings] if settings else [])


def claude_line(run, worktree, name, model, effort, settings=None):
    """The command of a dry run: what start_session would run."""
    args = session_args(run, worktree, name, model, effort, settings)
    return "claude " + " ".join(shlex.quote(a) if a.startswith("{") else a for a in args) + " <brief>"


def start_session(run, worktree, name, model, effort, text, settings=None):
    """Run `claude --bg`. Returns what it printed."""
    out = run.claude(*session_args(run, worktree, name, model, effort, settings), text, check=False)
    if out.returncode != 0:
        message = out.stderr.strip() or out.stdout.strip()
        if "not trusted" in message:
            message += "\n" + TRUST_HINT
        if any(word in message for word in ("Operation not permitted", "EPERM", "Read-only file system")):
            message += "\n" + SANDBOX_HINT
        raise Refused(message, 1)
    return out.stdout.strip()


def started_or_cleaned(run, tid, name, ref, exc, created=True):
    """Called when the brief or `claude --bg` failed. When this command created the worktree it removes it if that is
    safe, and then no session can be in it: the `launching` mark goes too, so that the command can be run again at once.
    It raises the original error, with a note when the worktree stays. A worktree this command only reused holds earlier
    attempts: nothing is removed."""
    kept = remove_worktree(run, name, ref) if created else None
    note_failed_start(run, tid, clear=created and kept is None)
    if kept is None:
        raise exc
    raise Refused(f"{exc}\nkept .claude/worktrees/{name}: {kept}", getattr(exc, "code", 1)) from exc


def note_failed_start(run, tid, clear=False):
    """A start that failed leaves the `launching` mark, noted as failed, because `claude --bg` may still be starting the
    session; `clear` removes it. A write that fails here is dropped: the start's own error is the one to report."""
    with contextlib.suppress(codehost.HostError):
        task = run.show(tid)
        mark = (task.get("meta") or {}).get("launching")
        if not isinstance(mark, dict):
            return
        if clear:
            run.unset_meta(task, "launching")
        else:
            run.write_meta(task, launching={**mark, "failed": True})
        run.board.flush()


def check_cap(run, dry=False):
    """Refuse a new session when the cap is full. A dry run starts nothing, so it only warns and goes on."""
    live, cap = live_count(run), run.config["sessions"]["max_parallel"]
    if live >= cap:
        message = f"cap full: {live}/{cap} sessions live; run run.py record and refill after it"
        if dry:
            run.emit("warn", None, None, None, message + " (dry run: shown anyway)")
            return
        raise Refused(message)


def session_entry(run, tid, kind, attempt, name, worktree, said, model=None, since=None):
    """(entry, note) for the session `claude --bg` just started. The entry is what goes into the task's
    `sessions` meta, or None when no id is known. It never fails the launch: the session runs.

    A row that is not recorded yet and is live in the folder can be the session just started; a finished
    one cannot."""
    run._sessions = None
    try:
        rows = run.sessions()
    except Refused:
        rows = []
    match = BACKGROUNDED.search(said or "")
    printed = match.group(1) if match else None
    fresh = [s for s in rows if not s.recorded and s.live and s.task_id == tid
             and s.kind == kind and s.wtname == worktree]
    if printed and any(s.sid == printed for s in rows):
        sid, note = printed, ""
    elif len(fresh) == 1:
        sid = fresh[0].sid
        note = (f"claude printed {printed}; recorded the row {sid} found in the worktree" if printed else
                f"no session id printed; recorded the row {sid} found in the worktree")
    elif printed:
        sid, note = printed, f"claude agents does not list {printed} yet"
    elif since is not None and (found := new_row(run, os.path.join(run.wt_dir, worktree), since)):
        sid, note = found, f"no session id printed; recorded the new row {found} in the worktree"
    else:
        return None, "no session id printed; the row is matched by its folder"
    full = next((s.row.get("sessionId") for s in rows if s.sid == sid), None)  # the id that --resume needs
    return {"id": sid, "kind": kind, "attempt": attempt, "name": name, "worktree": worktree, "model": model,
            **plugin_field(), **({"sessionId": full} if full else {})}, note


def idle_and_filed(run, tid, attempt, rows, s):
    """True for a live session of the task whose work for the attempt is filed. launch stops such a session itself
    instead of refusing. A verifier counts when it is idle, waits on nothing, and the attempt has a verify row
    (record stops a verifier that waits on a prompt after its verdict). A worker counts when it is idle or waits
    on a prompt (Session.stuck), and work_filed: its report is filed, so the prompt is for a step after it."""
    if s.kind == "verify":
        return s.status == "idle" and not s.waiting and bool(task_rows(rows, attempt, "verify"))
    return (s.status == "idle" or s.stuck) and work_filed(rows, attempt, s)


RECORD_LOCK_SECONDS = 2  # record goes on with the other tasks when a command holds one


def forget_stopped(run, sid):
    """Take a session id out of the stopped-sessions file: it was resumed, so it is not stopped any more."""
    if run.readonly:
        return
    path = os.path.join(run.run_dir, STOPPED_FILE)
    try:
        with stopped_file_lock(run):
            with open(path, encoding="utf-8") as fh:
                kept = [line for line in fh.read().splitlines() if line.strip() and line.strip() != sid]
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("".join(f"{line}\n" for line in kept))
    except (OSError, mbx.Fail):
        pass


def new_row(run, folder, since, exclude=()):
    """The id of the one unrecorded `claude agents` row whose working directory is `folder` and that started
    at or after `since` (seconds), else None: how a start or a resume that printed no id is still recorded. The CLI
    renames rows, so the name is never the match."""
    run._sessions = None
    real = os.path.realpath(folder)
    found = [s.sid for s in run.sessions() if not s.recorded and s.sid and s.sid not in exclude
             and s.cwd and os.path.realpath(s.cwd) == real and isinstance(s.row.get("startedAt"), (int, float))
             and s.row["startedAt"] / 1000 >= since - 1]
    return found[0] if len(found) == 1 else None


def fill_session_ids(run, task):
    """Write the full session id of each `sessions` entry that has none, once `claude agents` lists it (a resume's new
    row can appear after the command that recorded it)."""
    if run.readonly:
        return
    rows = {s.sid: s for s in run.sessions()}
    found = {e["id"]: rows[e["id"]].row["sessionId"] for e in recorded_sessions(task)
             if e.get("id") and not e.get("sessionId") and e["id"] in rows and rows[e["id"]].row.get("sessionId")}
    if not found:
        return
    try:
        with task_lock(run, task["id"]):  # every writer of `sessions` holds the task lock; the entries are read again under it
            entries = recorded_sessions(run.show(task["id"]))
            for e in entries:
                if e.get("id") in found and not e.get("sessionId"):
                    e["sessionId"] = found[e["id"]]
            run.set_meta(task, sessions=entries)
    except Refused:
        pass  # the lock is busy: the next call tries again


def verifier_seat(run, task, attempt):
    """The folder the attempt's newest verifier works in (its entry's worktree), or None."""
    entry = newest_entry(task, "verify", attempt)
    return os.path.join(run.wt_dir, entry["worktree"]) if entry and entry.get("worktree") else None


def busy_rows(run, tid, kind, attempt, rows=None):
    """The session rows of a kind for the attempt whose turn is not over: the other side waits for them (taking turns in
    one folder; the CLI locks no worktree). With the task's result `rows`, a turn also ends as turn_ended says."""
    return [s for s in own_sessions(run, tid, kind, attempt)
            if s.live and not (turn_ended(s, rows, attempt) if rows is not None else s.turn_over)]


def record_row(run, task, session, attempt):
    """Record a row that run.py did not start, under the attempt it was filed for. An unrecorded row in the
    shared task folder counts for the current attempt; recording it keeps a later attempt from inheriting it."""
    if session.recorded or not session.sid:
        return
    entry = {"id": session.sid, "kind": session.kind, "attempt": session.attempt or attempt,
             "name": session.label or session.name or session.wtname, "worktree": session.wtname,
             **({"revision": revision_of(task)} if revision_of(task) else {})}
    run.set_meta(task, sessions=recorded_sessions(task) + [entry])
    session.recorded, session.attempt = True, entry["attempt"]


def last_output(run, sid):
    """The tail of `claude logs <sid>` without ANSI codes: the last LOG_LINES non-empty lines, at most LOG_CHARS
    characters cut from the front. A failed call gives one line that says so. It never raises."""
    try:
        out = run.claude("logs", sid, check=False)
    except Refused as exc:
        return [f"claude logs failed: {first_line(str(exc))}"]
    if out.returncode != 0:
        why = first_line(out.stderr.strip() or out.stdout.strip()) or f"exit {out.returncode}"
        return [f"claude logs failed: {why}"]
    lines = [line.rstrip() for line in ANSI.sub("", out.stdout).replace("\r", "").splitlines()]
    text = "\n".join([line for line in lines if line.strip()][-LOG_LINES:])[-LOG_CHARS:]
    return text.splitlines() or ["(no output)"]


def verifier_over(run, session):
    """True when a verifier session will file nothing more by itself. A turn that is over counts at once. A row in
    no final state (Session.unknown: an idle row with state "working" is a session that said it will check back)
    can still wake up, so it counts only after VERIFIER_QUIET_MINUTES with no activity: no write to its transcript
    and no start. A row with neither time counts at once."""
    if session.turn_over:
        return True
    if not session.unknown:
        return False
    path = find_transcript(run, session.worktree(run.root), session.sid, session.row)[0]
    times = [os.path.getmtime(path)] if path else []
    if isinstance(session.row.get("startedAt"), (int, float)):
        times.append(session.row["startedAt"] / 1000)
    return not times or time.time() - max(times) >= VERIFIER_QUIET_MINUTES * 60


def kept_rows(run, task, attempt=None):
    """The task's worker and verifier rows that ended their turn but whose process still runs (a pid): sessions kept
    idle for a revision, an idle/working row whose work is filed too (idle_kept). None of them when revisions are off
    for the task, so a project with revisions_per_attempt = 0 sees no such stop."""
    if revision_cap(run, task) <= 0:
        return []
    gone, rows, current = stopped_ids(run), run.results_for(task["id"]), wanted_attempt(task)
    return [s for s in own_sessions(run, task["id"], attempt=attempt) if s.kind in ("task", "verify") and s.sid not in gone
            and (idle_kept(s, rows, current) or not s.live and s.row.get("pid") and s.state != "stopped")]


def stop_kept(run, task, attempt, why, only=None):
    """Stop the kept sessions (kept_rows) of the task, or those of `only` kinds, with one kept-session-stopped line each."""
    for s in kept_rows(run, task):
        if only and s.kind not in only:
            continue
        out = stop_session(run, s.sid, check=False)
        if out.returncode == 0:
            run.emit("kept-session-stopped", task["id"], attempt, s.sid, f"{s.describe()}: {why}")
    run._sessions = None


def cwd_in(cwd, path):
    """True when a session's working directory is the folder or inside it."""
    real = os.path.realpath(cwd) if cwd else ""
    return real == path or real.startswith(path + os.sep)


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def cwd_users():
    """[(pid, command, cwd)] of the processes `lsof` shows with a working directory; None when lsof is missing."""
    if not shutil.which("lsof"):
        return None
    try:
        out = subprocess.run(["lsof", "-a", "-d", "cwd", "-Fpcn"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    except OSError:
        return None
    found, pid, command = [], None, ""
    for line in out.stdout.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            pid, command = int(line[1:]), ""
        elif line.startswith("c"):
            command = line[1:]
        elif line.startswith("n") and pid is not None and pid != os.getpid():
            found.append((pid, command, line[1:]))
    return found


def status_reason(run, path):
    """Read `git status --porcelain --ignored=matching` in a worktree folder. Returns (reason, ignored): why its
    files keep the folder (git failed, a change, an ignored path that may be data), else None; and every
    ignored path. "matching" names each ignored path where its ignore rule matched (src/__pycache__/), not the
    highest folder that holds only ignored files (src/)."""
    status = run.git("-c", "core.quotePath=false", "status", "--porcelain", "--ignored=matching", cwd=path, check=False)
    if status.returncode != 0:
        return f"git status said: {first_line(status.stderr or status.stdout)}", []
    lines = status.stdout.splitlines()
    changed = [line for line in lines if not line.startswith("!!")]
    if changed:
        return f"uncommitted changes ({files_text(changed)})", []
    ignored = [unquoted(line[3:]) for line in lines]
    patterns = disposable_patterns(run.config)
    data = [p for p in ignored if not disposable(p, patterns)]
    if data:
        return f"ignored files that may be data: {files_text(data)}", ignored
    return None, ignored


def manager_session_id(run):
    try:
        with open(os.path.join(run.run_dir, MANAGER_SESSION), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def session_entries(run, tid, node, attempt):
    """[(entry, Session or None)] for every session of a task: the recorded ones, then the listed ones that are not recorded."""
    listed = {s.sid: s for s in own_sessions(run, tid)}
    entries, known = [], set()
    for e in recorded_sessions(node):
        if e.get("id") and e["id"] not in known:
            known.add(e["id"])
            entries.append((e, listed.get(e["id"])))
    for s in listed.values():
        if s.sid not in known:
            entries.append(({"id": s.sid, "kind": s.kind, "attempt": s.attempt or attempt, "name": s.label or s.name,
                             "worktree": s.wtname}, s))
    return entries
