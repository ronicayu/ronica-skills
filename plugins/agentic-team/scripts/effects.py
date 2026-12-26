"""Programs that run.py starts, and the point where the Board's writes are sent before an outside effect."""

import os
import re
import subprocess
import sys
import time

import host as codehost
from lifecycle import Refused, VERIFY_WT


PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANCELLED = "cancelled"  # the reason `stage cancel` abandons with; a command line does not take it, so no hint offers it
TASK_WT = re.compile(r"^task-(\d+)$")


def written_ids(cmd):
    """The task ids that a tg write names: the first plain argument of edit, start, done, gate and rm, both ids of dep add and
    dep rm. Another number on the line (`--attempt 2`, a result row) is not a task."""
    if cmd[0] == "dep":
        words = [w for w in cmd[2:] if not str(w).startswith("-")]
        ids = words[:2]
    elif cmd[0] in ("edit", "start", "done", "gate", "rm"):
        words = [w for w in cmd[1:] if not str(w).startswith("-")]
        ids = words[:1]
    else:
        ids = []
    return [int(w) for w in ids if re.fullmatch(r"[0-9]+", str(w))]


def poll_pause(seconds, ids=()):
    """Sleep between two polls. AGENTIC_TEAM_TEST_POLL_SCALE (a number, set by tests only) scales the pause; default 1. The
    Board sends its writes first, and the tasks in `ids` (the ones the poll waits on) are read again when next needed."""
    try:
        scale = float(os.environ["AGENTIC_TEAM_TEST_POLL_SCALE"])
    except (KeyError, ValueError):
        scale = 1.0
    if ACTIVE_BOARD is not None:
        ACTIVE_BOARD.expire(ids)
    time.sleep(seconds * max(scale, 0.0))


GIT_READS = frozenset({"rev-parse", "merge-base", "status", "ls-remote", "rev-list", "cat-file", "diff", "cherry", "log", "for-each-ref",
                       "check-ref-format", "merge-tree", "commit-tree", "show", "ls-files", "ls-tree", "show-ref", "check-ignore", "fetch"})
GIT_OPTION_ARGS = ("-C", "-c")  # git options that take a value
CLAUDE_READS = frozenset({"agents", "logs", "plugin", "--version", "-v"})
TG_READS = frozenset({"show", "ls", "ready", "report", "version", "graph-data", "changes", "agenda", "export", ("result", "ls")})
ACTIVE_BOARD = None  # the Board of this command; `sh` checks it under tests (AGENTIC_TEAM_TEST_EFFECT_CHECK)
GIT_REMOTE = ("fetch", "ls-remote")  # reads for `changes_state`, but they ask the remote


def use_board(board):
    """Make `board` the Board of this command."""
    global ACTIVE_BOARD
    ACTIVE_BOARD = board


def git_args(args):
    """The argv after `git`, without the global options in front of the subcommand."""
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] in GIT_OPTION_ARGS else args[1:]
    return args


def git_subcommand(cmd):
    args = git_args(list(cmd[1:])) if os.path.basename(str(cmd[0])) == "git" else []
    return args[0] if args else None


def changes_state(cmd):
    """True when the argv is a git or claude command that changes something outside Taskgraph: a push, a merge, a worktree or
    branch change, `claude --bg`, `claude stop`. A command that is neither git nor claude is not one."""
    program, args = os.path.basename(str(cmd[0])), list(cmd[1:])
    if program == "claude":
        return bool(args) and args[0] not in CLAUDE_READS
    if program != "git":
        return False
    args = git_args(args)
    if not args:
        return False
    sub, rest = args[0], args[1:]
    if sub in GIT_READS:
        return False
    if sub == "branch":
        return not any(a in ("--show-current", "--list", "--contains", "--merged", "--no-merged") for a in rest)
    if sub == "worktree":
        return not rest or rest[0] != "list"
    if sub == "remote":
        return not rest or rest[0] not in ("get-url", "-v", "show")
    return True


def flush_at_release(run, failing):
    """Send the queued writes before a lock is released, so a process that takes the lock next reads them. When the block
    already failed, a failed flush is reported and the first failure goes on."""
    try:
        run.board.flush()
    except codehost.HostError as exc:
        if not failing:
            raise
        print(f"run.py: {exc}", file=sys.stderr)


def release_flush(run):
    """An ExitStack callback that flushes the Board before the locks entered earlier are released."""
    def leave(exc_type, exc, tb):
        flush_at_release(run, exc_type is not None)
        return False
    return leave


def sh(cmd, cwd=None, input=None, env=None):
    if ACTIVE_BOARD is not None and ACTIVE_BOARD.dirty and os.environ.get("AGENTIC_TEAM_TEST_EFFECT_CHECK") and changes_state(cmd):
        raise AssertionError(f"{' '.join(map(str, cmd[:3]))} changes state while the Board holds unsent writes; use effect()")
    try:  # no git call may wait on a credential prompt
        return subprocess.run(cmd, cwd=cwd, input=input, capture_output=True, text=True,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})})
    except FileNotFoundError as exc:
        raise Refused(f"cannot run {cmd[0]}: {exc.strerror}", 1)


def outside(cmd, **kw):
    """`sh` for a git or claude command: one that changes state sends the Board's writes first. A read-only command asks no
    remote either."""
    if ACTIVE_BOARD is not None and ACTIVE_BOARD.readonly and git_subcommand(cmd) in GIT_REMOTE:
        raise ReadOnlyWrite(f"git {git_subcommand(cmd)}")
    return effect(sh, cmd, **kw) if changes_state(cmd) else sh(cmd, **kw)


class ReadOnlyWrite(RuntimeError):
    """A read-only command (`prime`) reached a step that changes state outside Taskgraph's copy: a process that writes, a
    code host call, a file. The command takes it as "record acts here" and goes on."""


def effect(fn=None, *args, **kw):
    """Send the Board's queued writes, then run an outside effect (a call, or nothing: the caller does it next). A read-only
    command (Board.readonly) refuses every outside effect, so a step of `record` that acts stops there."""
    if ACTIVE_BOARD is not None and ACTIVE_BOARD.readonly:
        raise ReadOnlyWrite("a step that stops a session, changes state or calls the code host")
    if ACTIVE_BOARD is not None:
        ACTIVE_BOARD.flush()
        ACTIVE_BOARD.effects += 1
    return fn(*args, **kw) if fn else None


def host_sh(cmd, cwd=None, input=None, env=None):
    """The process callback for host.py: it adds the host's environment and lets a missing program raise."""
    effect()
    return subprocess.run(cmd, cwd=cwd, input=input, capture_output=True, text=True, stdin=subprocess.DEVNULL if input is None else None,
                          env={**os.environ, **(env or {})})


def wt_kind(name):
    """("task", id) or ("verify", id) for a worktree folder name, else None."""
    if m := TASK_WT.match(name):
        return "task", int(m.group(1))
    if m := VERIFY_WT.match(name):
        return "verify", int(m.group(1))
    return None
