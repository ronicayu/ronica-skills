"""`wait`, `prime` and `notify-to`: what the Manager's session waits for and starts with."""

import contextlib
import datetime
import os
import re
import time

import host as codehost
import mailrows
from clock import utc_text
from decision_rules import shown_decisions
from delivery_rules import Thread
from effects import ReadOnlyWrite
from launching import settle_launch
from lifecycle import FINISHED, ids_text, in_round, is_instance, Refused, task_phase, unmerged, wanted_attempt
from mailfiles import manager_socket, notify_address, recorded_socket, socket_accepts
from recording import host_guard, read_record_seen, record_closed, record_or_merged, UNMANAGED_NEXT
from runtime import MANAGER_SESSION, NOTIFY_FILE, NOTIFY_NAME, NOTIFY_REF, RECORD_SEEN, WAIT_PID, WAIT_TIMEOUT_MAX, WAKE_NEXT
from sessions import manager_session_id, Snapshot
from standing_orders import orders_state, pending_orders
from task_facts import ci_target
from textutil import first_line, minutes_since
from usage import MODEL_CHANGED_NEXT, model_changes
from worktrees import merge_base


PRIME_MAX = 20000  # characters in all: the Bash tool of the Manager cuts its output at about 25,000
PRIME_ORDER_MAX = 6000  # characters of each orders file; a longer one is cut, and its path is given
PRIME_QUEUE = "pr-queue.md"  # the pr-manager's queue file in the run directory: `<n>. PR #<pr> ...`, head first, then `## Notes`
PRIME_SECTION_MIN = 60  # characters kept for a state section's cut line
PRIME_SHARES = (0.25, 0.2)  # of the state's room, kept for the open decisions and the open asks
PRIME_DETAIL_MAX = 160  # characters of one event's detail in a task line
PRIME_LINE_MAX = 900  # a task line over this keeps its events and next steps and drops the details


def prime_task(run, snap, task):
    """([event dicts], stop, held) for one task in flight: what `record` would print for it, from record's own code (record_task
    for a task in progress, record_closed for one that waits for its merge) run with every write held back (Run.read_only). A
    step that would act (stop a session, send a message, call the code host) ends the run of the task there: `stop` says so,
    and the events printed before it stay. `held`: record would write something here, so what the events report as done is
    not recorded yet. An error of any kind is this task's `stop`, so that one bad task hides nothing else."""
    mark = len(run.events)
    unmanaged, stop = [], None
    run.board.held, run.held_rows = False, []
    try:
        if (task.get("meta") or {}).get("launching") is not None:
            try:  # record would write the launch first, so prime goes no further with this task
                settle_launch(run, task)
                stop = "record acts here (a launch to record)"
            except Refused as exc:
                run.emit("launching", task["id"], None, None, str(exc), "run.py record again")
        elif task in snap.awaiting:
            host_guard(run, task, record_closed, run, snap, task)
        else:
            host_guard(run, task, record_or_merged, run, snap, task, unmanaged)
    except ReadOnlyWrite as exc:
        stop = f"record acts here ({exc})"
    except Exception as exc:  # whatever breaks in one task must not take the others and the orders with it
        stop = f"could not be read here ({type(exc).__name__}: {first_line(str(exc))[:200]})"
    found = []
    for e in run.events[mark:]:
        if e["task"] != task["id"]:
            continue
        detail, nxt = e["detail"], e["next"]
        for row in run.held_rows:
            detail = detail.replace(f"#{row}", "(not filed yet)")
            nxt = nxt and nxt.replace(f"#{row}", "(not filed yet)").replace(str(row), "<the row id that record prints>")
        found.append({"event": e["event"], "detail": detail, "next": nxt})
    del run.events[mark:]
    if unmanaged:
        found.append({"event": "unmanaged", "detail": ids_text([task["id"]]), "next": UNMANAGED_NEXT})
    return found, stop, run.board.held


PRIME_NOT_RECORDED = "not recorded yet: run `run.py record` before any step below"


def prime_head(task, rows):
    """The first part of a task's line. Read before record's code runs on the task: that code changes the copy it holds."""
    meta, attempt = task.get("meta") or {}, wanted_attempt(task)
    title = task["title"] if len(task["title"]) <= 60 else task["title"][:57] + "..."
    return ", ".join([f'#{task["id"]} "{title}"', f"phase {task_phase(task, rows) or 'none'}" + (" (round)" if in_round(task) else ""),
                      f"attempt {attempt if attempt is not None else 'none'}", f"session {meta.get('session') or 'none'}"])


def prime_line(head, events, stop, held):
    """The line of one task. Each event's detail is cut at PRIME_DETAIL_MAX, and a line that is still over PRIME_LINE_MAX
    drops the details; a `next:` command is never cut (only the worker's Default text that trails one)."""
    def text(details):
        out = head + (f" | {PRIME_NOT_RECORDED}" if held else "")  # before the events: their next steps assume it is recorded
        for e in events:
            detail = e["detail"] if len(e["detail"]) <= PRIME_DETAIL_MAX else e["detail"][:PRIME_DETAIL_MAX - 3] + "..."
            nxt = e["next"] and re.sub(r"(?s)(\(the worker's Default: .{%d}).+\)$" % PRIME_DETAIL_MAX, r"\1...)", e["next"])
            out += f" | {e['event']}" + (f": {detail}" if details else "") + (f" | next: {nxt}" if nxt else "")
        if not events and not stop:
            out += " | record prints nothing for it: its session holds it"
        if stop:
            out += f" | {stop} | next: run.py record"
        return out

    line = text(True)
    return line if len(line) <= PRIME_LINE_MAX else text(False)


def prime_state(run, snap):
    """The state sections of `prime` as (title, lines), and the task payload."""
    starting = [t for t in snap.by_id.values() if t["status"] == "open" and (t.get("meta") or {}).get("launching") is not None]
    flight = sorted([t for t in snap.in_progress + snap.awaiting + starting
                     if not is_instance(t) and not (t.get("meta") or {}).get("abandoned")], key=lambda t: t["id"])
    tasks, asks, rows = [], [], []
    for task in flight:
        tid = task["id"]
        try:
            head, attempt = prime_head(task, snap.rows(tid)), wanted_attempt(task)
            events, stop, held = prime_task(run, snap, task)
            line = prime_line(head, events, stop, held)
            if attempt is not None:
                for ask in Thread(snap.rows(tid), task, attempt).unanswered():
                    asks.append(f"#{tid} ask #{ask['id']}: {first_line(mailrows.ask_question(ask.get('body') or ''))[:200]}")
        except Exception as exc:  # as in prime_task: a task whose meta or rows cannot be read is one line, not the end
            events, held = [], False
            stop = f"could not be read here ({type(exc).__name__}: {first_line(str(exc))[:200]})"
            line = f"#{tid} | {stop} | next: run.py record"
        tasks.append(line)
        note = "; ".join(n for n in (stop, PRIME_NOT_RECORDED if held else None) if n) or None
        rows.append({"task": tid, "events": events, "note": note})
    decisions = []
    for d in sorted(shown_decisions(snap.decisions), key=lambda t: t["id"]):
        blocks = [b for b in d.get("blocks") or [] if b not in snap.by_id or snap.by_id[b]["status"] not in FINISHED]
        decisions.append(f'#{d["id"]} "{d["title"][:100]}" decider {(d.get("meta") or {}).get("decider") or "none"} '
                         f"by {d.get('due') or 'no date'} blocks {ids_text(blocks)}")
    return [("Tasks in flight", tasks), ("Open decisions", decisions), ("Open asks", asks)], rows


def prime_queue(run):
    """The pull-request queue of the pr-manager in two facts: its head line and its length. None outside pr mode."""
    if not run.pr_mode:
        return None
    try:
        with open(os.path.join(run.run_dir, PRIME_QUEUE), encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError):
        return "no queue file (the pr-manager has not run, or keeps no queue)"
    body = re.split(r"(?m)^#{1,6} +Notes\b", text, maxsplit=1)[0]
    items = [m.group(1).strip() for m in re.finditer(r"(?m)^\s*\d+\. +(.+)$", body)]
    return f"length {len(items)}; head: {items[0][:200]}" if items else "length 0 (empty)"


def prime_orders(run, name):
    path = os.path.join(run.run_dir, name)
    title = f"## {os.path.basename(run.run_dir)}/{name}"
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read().strip()
    except (OSError, UnicodeDecodeError):
        return f"{title}\n(none)"
    if len(text) > PRIME_ORDER_MAX:
        text = text[:PRIME_ORDER_MAX].rstrip() + f"\n(cut at {PRIME_ORDER_MAX} characters; read {path} in full)"
    return f"{title}\n{text}"


def prime_block(title, lines, room):
    """One section in about `room` characters: the lines that fit, in order (one that does not is skipped, not the end), and a
    count of the others."""
    head = f"## {title} ({len(lines)})\n"
    shown, size = [], len(head)
    for line in lines:
        if size + len(line) + 1 <= room - PRIME_SECTION_MIN:
            shown.append(line)
            size += len(line) + 1
    if len(shown) < len(lines):
        shown.append(f"({len(lines) - len(shown)} more; run.py status shows them)")
    return head + "\n".join(shown or ["None."])


def prime_fit(sections, room):
    """Text of the sections (title, lines) in `room` characters. The first section (tasks) leaves each later one its share of
    PRIME_SHARES, or what that one needs when it is less; what a section does not use goes to the next. Every section keeps its
    heading."""
    room -= 2 * len(sections)
    need = [len(f"## {t} ({len(ls)})\n") + sum(len(x) + 1 for x in ls) + PRIME_SECTION_MIN for t, ls in sections]
    reserve = [0] + [min(need[i], int(room * PRIME_SHARES[i - 1])) for i in range(1, len(sections))]
    blocks, left = [], room
    for i, (title, lines) in enumerate(sections):
        block = prime_block(title, lines, left - sum(reserve[i + 1:]))
        blocks.append(block)
        left -= len(block)
    return "\n\n".join(blocks)


def cmd_prime(run, args):
    """The restart read of a new Manager session: what it needs to carry on, state first, in under PRIME_MAX characters.

    Run it in the Manager session only: main() writes that session's id to `rkit-manager-session` (the same call as `record
    --manager`; it is the only file or Taskgraph row `prime` writes) and tells which id it replaced. The per-task lines are
    `record`'s own: record_task and record_closed run with every write held back (Run.read_only), so they take no lock, fill no
    session id and file nothing. They read Taskgraph, local files, git (no fetch or ls-remote) and `claude agents`; they call
    no code host (a step that needs one, or that would act, shows as `record acts here`)."""
    session = ""
    try:
        with open(os.path.join(run.run_dir, MANAGER_SESSION), encoding="utf-8") as fh:
            session = fh.read().strip()
    except OSError:
        pass
    try:
        seen = datetime.datetime.fromtimestamp(os.stat(os.path.join(run.run_dir, RECORD_SEEN)).st_mtime, datetime.timezone.utc)
        stamp = utc_text(seen)
        last = f"{run.zone_time(stamp)} ({int(minutes_since(stamp))} minutes ago)"
    except OSError:
        last = "never (no `record` has run here)"
    mine = [session or "none recorded ($CLAUDE_CODE_SESSION_ID is not set in this shell; the compaction hook stays silent)"]
    if getattr(args, "replaced", None):
        mine.append(f"replaced Manager session {args.replaced}; run `record --manager` in the Manager session to take it back")
    orders = prime_orders(run, "standing-orders.md") + "\n\n" + prime_orders(run, "manager-orders.md")
    tail = [("Pull-request queue", None, queue)] if (queue := prime_queue(run)) is not None else []
    tail.append(("Last record", None, last))
    tail_text = "".join(f"\n\n## {title}\n{text}" for title, _, text in tail)
    rows, error = [], None
    try:
        sections, rows = prime_state(run, Snapshot(run, ready=False))
        if (waiting := orders_state(run)).pending:
            mine.append(f"orders-changed: {pending_orders(waiting)[0]}")
        mine += [f"model-changed: {text} | next: {MODEL_CHANGED_NEXT}" for text in model_changes(run)]
    except (Refused, codehost.HostError, OSError, ValueError, KeyError) as exc:
        error, sections = first_line(str(exc)) or type(exc).__name__, []
    head = f"# Prime: {run.project}\n\n## Manager session of {run.project}\n" + "\n".join(mine)
    fixed = len(head) + len(tail_text) + len(orders) + 4
    if error:
        state = f"## State\nstate unavailable: {error}"
    else:
        state = prime_fit(sections, PRIME_MAX - fixed - 200)
    out = f"{head}\n\n{state}{tail_text}\n\n{orders}"
    run.text = out + "\n"
    run.payload = {"project": run.project, "session": session or None, "replaced": getattr(args, "replaced", None),
                   "state_error": error, "tasks": rows, "text": out}


def wait_host(run, snap, watched):
    """The code host part of what `wait` compares: the request of each closed task that is not merged, and the
    newest CI run of each watched task that `record` reads runs for. A host failure is the value "error"."""
    found = {}
    for task in snap.closed + [t for t in snap.in_progress if in_round(t)]:  # a round pushes to its request again
        meta = task.get("meta") or {}
        if not (unmerged(task) or in_round(task)) or not meta.get("pr"):
            continue
        try:
            host = run.host()
            p = host.pr(int(meta["pr"]))
            blockers = host.blockers(p.number) if p.state == "OPEN" and p.merge_state == "BLOCKED" else None
            found[("request", task["id"])] = (host.label(p.number), p.state, p.merge_state, p.head, blockers,
                                              p.base_branch == merge_base(run))
        except Refused:
            raise
        except codehost.HostError:
            found[("request", task["id"])] = "error"
    for tid, task in watched.items():
        ci = ci_target(run, task, snap.rows(tid))
        if not ci:
            continue
        try:
            runs = run.host().runs(*ci)
            found[("ci", tid)] = (runs[0].id, runs[0].attempt, runs[0].status) if runs else None
        except Refused:
            raise
        except codehost.HostError:
            found[("ci", tid)] = "error"
    return found


def wait_state(run, host=None, fresh=True):
    """(state, host part, things in flight) for `wait`. It reads only what `record` reads, and writes nothing.

    The state maps a key to a value: ("results", task) to the task's (result id, kind, status) rows;
    ("session", task, sid) to the row's (status, state, waitingFor, turn_over, stuck, finished); ("decision", id) to the status
    of an open decision; in pr mode, ("request", task) and ("ci", task) from wait_host. The watched tasks are the
    tasks in progress with an attempt, not abandoned and not waiting on a lost cache. `host` is the host part of an earlier read, to
    reuse; None reads the host now (pr mode only). `fresh` False keeps the session rows of the last read instead of
    running `claude agents` again: `wait` reads Taskgraph often and the sessions seldom. Things in flight: live
    sessions of watched tasks, plus each host key."""
    if fresh:
        run._sessions = None  # read `claude agents` again
    snap = Snapshot(run)
    watched = {t["id"]: t for t in snap.in_progress if wanted_attempt(t) is not None
               and not (t.get("meta") or {}).get("abandoned") and not run.cache_lost(t)}
    state, flight = {}, 0
    for tid in watched:
        state[("results", tid)] = tuple((r["id"], r["kind"], r["status"]) for r in snap.rows(tid))
    for s in run.sessions():
        if s.kind and s.task_id in watched:
            state[("session", s.task_id, s.sid)] = (s.status, s.state, s.waiting, s.turn_over, s.stuck, s.finished)
            flight += s.live
    for d in snap.decisions:
        state[("decision", d["id"])] = d["status"]
    if run.pr_mode and host is None:
        host = wait_host(run, snap, watched)
    host = host or {}
    state.update(host)
    return state, host, flight + len(host)


def wait_value(kind, value):
    """One value of wait_state as text."""
    if value is None:
        return "not open" if kind == "decision" else "none"
    if value == "error":
        return "host error"
    if kind == "session":
        status, state, waiting = value[:3]
        return f"{status}/{state}" + (f", waiting for {waiting}" if waiting else "")
    if kind == "request":
        label, state, merge_state, head, blockers = value[:5]
        return f"{label} {state}/{merge_state} at {str(head)[:7]}" + (f"; {blockers}" if blockers else "")
    if kind == "ci":
        return f"run {value[0]} attempt {value[1]} {value[2]}"
    return str(value)


QUIET_RESULTS = ("ack", "answer", "steer", "triage", "note")  # result kinds that need no Manager action


def wake_result(row):
    """Whether a result row (id, kind, status) is one the Manager must read: any but a quiet kind or a check OK."""
    return not (row[1] in QUIET_RESULTS or (row[1] == "check" and row[2] == "OK"))


def pr_manager_live(run):
    """True when this repository's pr-manager is running: `.agentic-team/pr-manager.addr` (one line, `uds:<path>`)
    names a socket that accepts a connection, and `claude agents` has a row whose pid is the socket's file name
    (`<pid>.sock`) and whose cwd is this repository root, and that row is not finished and does not wait on a prompt
    (`waitingFor`). A name never counts. A row with state `blocked` and no `waitingFor` is live: a background session
    that finished its turn, as a pr-manager does between /loop rounds (Session.turn_over reads it the same way)."""
    try:
        with open(os.path.join(run.run_dir, "pr-manager.addr"), encoding="utf-8") as fh:
            line = fh.readline().strip()
    except (OSError, UnicodeDecodeError):
        return False
    path = line[4:].strip() if line.startswith("uds:") else ""
    if not (path.startswith("/") and socket_accepts(path)):
        return False
    pid = os.path.basename(path).partition(".")[0]
    if not pid.isdigit():
        return False
    root = os.path.realpath(run.root)
    return any(s.live and not s.waiting and not s.ghost and str(s.row.get("pid")) == pid and s.cwd
               and os.path.realpath(s.cwd) == root for s in run.sessions())


def wait_needs_manager(key, old, new, pr_manager=False, after_rebase=False):
    """Whether the change of one wait_state value wakes the Manager. Every change does, with two exclusions.
    `pr_manager` says that a pr-manager is live (pr_manager_live), `after_rebase` that [merge] after_rebase is set.
    - results: no row that is new is of a kind that needs the Manager: a new ack, answer, steer, triage, note or
      check OK is silent; so is a removed row.
    - request, with a live pr-manager and a request on the merge base (the sixth value; a value without it counts as
      on the base): only MERGED or CLOSED, or with after_rebase a changed head. Without one, or for a request on
      another base (the pr-manager does not queue it), any change.
    - everything else (session, CI, decision, "error" turning into a value): any change."""
    kind = key[0]
    if kind == "results":
        return any(wake_result(r) for r in new or () if r not in (old or ()))
    if kind == "request" and pr_manager and not (isinstance(new, tuple) and len(new) > 5 and not new[5]):
        if not isinstance(new, tuple):
            return False
        if new[1] in ("MERGED", "CLOSED"):
            return not (isinstance(old, tuple) and old[1] == new[1])
        return after_rebase and isinstance(old, tuple) and old[3] != new[3]
    return new != old


def wait_changes(before, after, pr_manager=False, after_rebase=False):
    """(task or decision id, session id, detail) for each key whose value differs and wakes the Manager, by id, then
    kind."""
    found = []
    for key in sorted(set(before) | set(after), key=lambda k: (k[1], k[0], str(k[2:]))):
        old, new = before.get(key), after.get(key)
        if old == new or not wait_needs_manager(key, old, new, pr_manager, after_rebase):
            continue
        kind, number = key[0], key[1]
        if kind == "results":
            found += [(number, None, f"new result #{i}: {k} {status}") for i, k, status in new
                      if (i, k, status) not in (old or ()) and wake_result((i, k, status))]
            continue
        if kind == "session":
            what, sid = f"session {key[2]}", key[2]
        else:
            what, sid = {"decision": f"decision #{number}", "request": "request", "ci": "CI run"}[kind], None
        found.append((number, sid, f"{what} is {wait_value(kind, new)}; was {wait_value(kind, old)}"))
    return found


def seen_baseline(run, state):
    """`state` with each ("results", task) value cut to the rows that the last `record` saw (record-seen.json), so a row
    filed after that `record` counts as new. A task the file does not list, or a missing file, keeps the current rows."""
    seen = read_record_seen(run)
    out = dict(state)
    for key, rows in state.items():
        if key[0] == "results" and key[1] in seen:
            out[key] = tuple(r for r in rows if r[0] in seen[key[1]])
    return out


def in_manager_session(run):
    """True when this process runs in the Manager's session: $CLAUDE_CODE_SESSION_ID is the id in `rkit-manager-session`,
    or, when that file is missing, $CLAUDE_CODE_MESSAGING_SOCKET is the socket in `manager.addr`."""
    session = (os.environ.get("CLAUDE_CODE_SESSION_ID") or "").strip()
    known = manager_session_id(run)
    if known:
        return bool(session) and session == known
    sock = os.environ.get("CLAUDE_CODE_MESSAGING_SOCKET")
    return bool(sock) and sock == recorded_socket(run)


@contextlib.contextmanager
def wait_marker(run):
    """While the block runs, this process holds an flock on `wait.pid` in the run directory (its pid is written in it
    for people), so that a worker that files a row knows a `wait` will report it and rings nobody. Only a wait of the
    Manager's session takes it; an operator's wait in a terminal does not. A second wait does not block: if another
    holds the lock it goes on without the marker. The kernel drops the lock when the process dies, and the file stays."""
    import fcntl
    fd = None
    if in_manager_session(run):
        try:
            os.makedirs(run.run_dir, exist_ok=True)
            fd = os.open(os.path.join(run.run_dir, WAIT_PID), os.O_RDWR | os.O_CREAT, 0o644)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            os.ftruncate(fd, 0)
            os.write(fd, f"{os.getpid()}\n".encode())
        except OSError:  # locked by another wait, or no write access: a worker then rings the Manager
            if fd is not None:
                os.close(fd)
            fd = None
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)  # drops the lock


def cmd_wait(run, args):
    """Poll until a value of wait_state differs from the baseline in a way that wakes the Manager (wait_needs_manager),
    or until the time limit. The baseline is the start, except that result rows are the ones the last `record` saw
    (seen_baseline), so a row filed since is reported at the first poll. A change that does not wake is read again each
    poll and stays silent. Prints one line per change, or one `timeout` or `nothing-in-flight` line. While it runs it
    holds a lock on `wait.pid` when it runs in the Manager's session; it writes no Taskgraph row or meta and no git."""
    if not 0 < args.timeout <= WAIT_TIMEOUT_MAX:
        raise Refused(f"--timeout must be more than 0 and at most {WAIT_TIMEOUT_MAX} seconds (110 minutes); "
                      "Bash stops a background command after 2 hours")
    tg_interval = args.tg_interval if args.tg_interval is not None else run.config["messaging"]["tg_poll_seconds"]
    if args.interval <= 0 or args.host_interval <= 0 or tg_interval <= 0:
        raise Refused("--interval, --tg-interval and --host-interval must be more than 0 seconds")
    tick = min(args.interval, tg_interval)  # Taskgraph is read every tick, `claude agents` every --interval
    start = time.monotonic()
    after, host, flight = wait_state(run)
    if not flight:
        run.emit("nothing-in-flight", None, None, None, "no live session, open request or CI run to watch",
                 "run.py record")
        return
    before = seen_baseline(run, after)
    host_read = agents_read = start
    after_rebase = bool(run.config["merge"]["after_rebase"])
    with wait_marker(run):
        while True:
            changes = wait_changes(before, after, run.pr_mode and pr_manager_live(run), after_rebase)
            for number, sid, detail in changes:
                run.emit("changed", number, None, sid, detail, WAKE_NEXT)
            if changes:
                return
            if time.monotonic() >= start + args.timeout:
                run.emit("timeout", None, None, None, f"no change in {args.timeout:g} seconds", WAKE_NEXT)
                return
            time.sleep(max(0.0, min(tick, start + args.timeout - time.monotonic())))
            now = time.monotonic()
            if run.pr_mode and now - host_read >= args.host_interval:
                host, host_read = None, now
            sessions_due = now - agents_read >= args.interval - 0.01
            agents_read = now if sessions_due else agents_read
            after, host, _ = wait_state(run, host, fresh=sessions_due)


def cmd_notify_to(run, args):
    """Set, clear, or show a session name in the run directory. No brief uses it since 0.51.0."""
    path = os.path.join(run.run_dir, NOTIFY_FILE)
    if args.clear and args.name is not None:
        raise Refused("give a session name or --clear, not both")
    if args.clear:
        if os.path.lexists(path):
            os.remove(path)
        run.emit("notify-to", None, None, None, "cleared")
        return
    if args.name is None:
        name = notify_address(run)
        run.emit("notify-to", None, None, None, name or "none set",
                 None if name else 'run.py notify-to "<this session\'s name from ListAgents>"')
        return
    name = args.name.strip()
    if not NOTIFY_NAME.fullmatch(name) or NOTIFY_REF.search(name):
        raise Refused(f"session name {args.name!r}: give the bare name from the first line of ListAgents, without "
                      "its [ref]; one line of 1 to 200 characters, with no backtick")
    os.makedirs(run.run_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(name + "\n")
    sock = manager_socket(run)
    run.emit("notify-to", None, None, None, name
             + (f", at uds:{sock}" if sock else ""))
