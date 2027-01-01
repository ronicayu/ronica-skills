"""The files of the run directory and the worktrees that sessions read and write: reports, inbox, the Manager's address."""

import mailbox as mbx
import os
import re

import mailrows
from briefs import SCRATCH_DIR
from effects import effect
from lifecycle import Refused
from mailrows import mailbox_table, message_rows
from runtime import (MANAGER_ADDR, MANAGER_SESSION, NOTIFY_FILE, NOTIFY_NAME, NOTIFY_REF, REPORT_EXCLUDE,
                     SCRATCH_EXCLUDE)
from sessions import inbox_path
from worktrees import add_exclude
import names


def report_path(run, worktree, session):
    """The session's report file: one per session name, so an attempt never reads the report of an earlier one."""
    return os.path.join(run.wt_dir, worktree, names.state_folder(os.path.join(run.wt_dir, worktree)), f"report-{session}.md")


def ignore_reports(run):
    """Ignore the report folder in every worktree, so `git status` does not show a report file and `git add -A`
    does not add it."""
    try:
        add_exclude(run, REPORT_EXCLUDE)
    except OSError as exc:
        raise Refused(f"cannot write {exc.filename}: {exc.strerror}")


def ignore_scratch(run):
    """Ignore the scratch folder in every worktree, before a session starts in one. A session leaves the folder
    in place, so a worktree that does not ignore it shows it as uncommitted and keeps the worktree."""
    try:
        add_exclude(run, SCRATCH_EXCLUDE)
        if names.legacy(run.root):  # such a project's own verify skill may still name the old folder
            add_exclude(run, f"/{names.OLD_SCRATCH}/")
    except OSError as exc:
        raise Refused(f"cannot write {exc.filename}: {exc.strerror}; {SCRATCH_DIR}/ would show as uncommitted in "
                      f"the worktrees. Make the file writable (or add the line {SCRATCH_EXCLUDE} to it yourself), "
                      "then run the command again.")


def clear_report(path):
    """Delete a report file left by an earlier session of the same name. Called right before a session starts."""
    if os.path.lexists(path):
        os.remove(path)


def notify_address(run):
    """The session name in the run directory's notify-to file, or None when it is not set or not valid."""
    try:
        with open(os.path.join(run.run_dir, NOTIFY_FILE), encoding="utf-8") as fh:
            name = fh.read().strip()
    except (OSError, UnicodeDecodeError):
        return None
    return name if NOTIFY_NAME.fullmatch(name) and not NOTIFY_REF.search(name) else None


def recorded_socket(run):
    """The socket path in the run directory's manager.addr, or None. The path is shown in a brief, so it must be one
    absolute line with no backtick."""
    addr = mbx.read_addr(os.path.join(run.run_dir, MANAGER_ADDR))
    path = addr.get("socket") if addr else None
    return path if isinstance(path, str) and path.startswith("/") and not re.search(r"[\x00-\x1f\x7f`]", path) else None


def socket_accepts(path):
    """True when something listens on the socket: connect, then close, and send nothing."""
    import socket
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(2)
        sock.connect(path)
    except OSError:
        return False
    finally:
        sock.close()
    return True


def manager_socket(run):
    """The Manager's inbox socket from manager.addr, when it exists and accepts a connection, else None: a brief names
    `uds:<path>` only for a live socket, and falls back to the session name when the file is stale (the Manager's session
    ended, or the file was written by a session that is gone)."""
    path = recorded_socket(run)
    return path if path and socket_accepts(path) else None


def refresh_manager_addr(run):
    """Note the Manager's inbox socket, from $CLAUDE_CODE_MESSAGING_SOCKET, which only the Manager's own Bash has. A
    call from another terminal has none and leaves the file as it is, so a new Manager session never leaves the
    workers with an old address."""
    path = os.environ.get("CLAUDE_CODE_MESSAGING_SOCKET")
    if path and path.startswith("/") and path != recorded_socket(run):
        try:
            mbx.write_addr(os.path.join(run.run_dir, MANAGER_ADDR), path)
        except OSError:
            pass  # the notify step then falls back to the session name


def refresh_manager_session(run, replace):
    """Note the Manager's session id, from $CLAUDE_CODE_SESSION_ID, which only a Claude Code session's own Bash has. The
    compaction hook speaks only to the session this file names. A call without the variable leaves the file as it is. Only
    `record --manager`, `prime` and `notify-to` replace an id (`replace`); a plain `record` writes the file only when there is
    none, so that an operator's `record` in another session never takes the Manager's place. Returns the id that this call
    replaced, or None. So `prime` and `record --manager` belong in the Manager session only."""
    session = (os.environ.get("CLAUDE_CODE_SESSION_ID") or "").strip()
    if not session or "\n" in session:
        return None
    path = os.path.join(run.run_dir, MANAGER_SESSION)
    old = None
    try:
        with open(path, encoding="utf-8") as fh:
            current = fh.read().strip()
        if current == session or (current and not replace):  # an empty file counts as none
            return None
        old = current or None
    except OSError:
        pass
    try:
        os.makedirs(run.run_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(session + "\n")
    except OSError:
        return None  # the compaction hook then stays silent
    return old


def cmd_inbox(run, args):
    """Show the thread of a task: asks, answers, steers and acks, with the delivery state of each message."""
    tid = args.id
    task = run.show(tid)
    rows = message_rows(run.results_for(tid))
    table = mailbox_table(task)
    if not rows:
        run.emit("inbox", tid, None, None, "no messages")
        return
    for r in rows:
        entry = table.get(str(r["id"])) or {}
        body = r.get("body") or ""
        text = {mailrows.ASK: mailrows.ask_question(body), mailrows.ANSWER: f"re #{mailrows.ref_of(body)}: {mailrows.field_line(body, 'Answer')}",
                mailrows.STEER: f"{mailrows.field_line(body, 'Kind')}: {mailrows.field_line(body, 'Steer')}",
                mailrows.ACK: f"re #{mailrows.ref_of(body)}: {mailrows.ack_action(body)}"}[r["kind"]]
        state = ""
        if r["kind"] in (mailrows.ANSWER, mailrows.STEER):
            acked = r["id"] in mailrows.acked_ids(rows, r.get("attempt"))
            state = f" [{'acked' if acked else entry.get('via', 'not listed by run.py')}"
            state += (", carried" if entry.get("carried") else "") + "]"
        elif r["kind"] == mailrows.ASK:
            state = "" if not entry.get("carried") else " [carried]"
        run.emit("message", tid, r.get("attempt"), None,
                 f"#{r['id']} {r['kind']} {r['status']} by {r.get('author')}{state}: {text}")


def drop_mailbox(run, task, history=True):
    """The run state of a task's mailbox goes with its worktree and sessions (a merge, an abandon): the `mailbox` meta,
    and the inbox files of its attempts. The message rows stay in Taskgraph, as history. `mailbox_ids` (which ids run.py
    listed, per attempt) goes with a merge but not with an abandon: a later `launch --attempt` still has to tell the
    Manager's rows from forged ones."""
    tid = task["id"]
    gone = [k for k in ("mailbox", "mailbox_ids" if history else None) if k and k in (task.get("meta") or {})]
    if gone:
        run.unset_meta(task, *gone)
    folder = inbox_path(run, "")
    names = [n for n in (os.listdir(folder) if os.path.isdir(folder) else [])
             if re.fullmatch(rf"{tid}-\d+\.(addr|ctx\.json)", n)]
    if names:
        effect()
    for name in names:
        try:
            os.remove(os.path.join(folder, name))
        except OSError:
            pass
