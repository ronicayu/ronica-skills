"""`check-report`: the file reads, the git reads and the check commands behind the rules of report_rules."""

import contextlib
import mailbox as mbx
import os
import signal
import subprocess
import sys
import tempfile

import report_rules as reprules
from effects import effect
from host import COMMIT_LOG, message_problems
from worktrees import git_ok


CHECK_TAIL_LINES = 20
CHECK_REAP_SECONDS = 5  # how long cleanup waits for a killed check's shell


def git_ignores(path, cwd):
    """True when git reports `path` (relative to `cwd`) as ignored. Any failure (no repository, no git, a timeout)
    counts as not ignored."""
    try:
        done = subprocess.run(["git", "-c", "core.fsmonitor=false", "check-ignore", "--no-index", "-q", "--", path],
                              cwd=cwd, check=False, capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def descendants(pid):
    """The pids of the processes below `pid`, by `ps` parent links (a child that ran setsid left its process group, so
    only the parent links find it). Empty when ps cannot say."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, timeout=10, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    children = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and all(p.isdigit() for p in parts):
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    found, todo = [], [pid]
    while todo:
        for child in children.get(todo.pop(), []):
            if child not in found:
                found.append(child)
                todo.append(child)
    return found


def kill_check(proc):
    """Kill a check's whole tree: its process group, and every descendant that left the group with setsid."""
    below = descendants(proc.pid)
    with contextlib.suppress(OSError):
        os.killpg(proc.pid, signal.SIGKILL)
    for pid in below:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.SubprocessError, OSError):
        proc.wait(timeout=CHECK_REAP_SECONDS)


def run_check(command, cwd, timeout):
    """Run one check through the shell in `cwd`. (exit code or None for a timeout, the last lines of its output). The output
    goes to a temp file, not a pipe, so a grandchild that keeps it open cannot hold this call: after a timeout, SIGTERM or
    SIGINT the whole tree is killed and the file is read as it is."""
    effect()
    with tempfile.TemporaryFile() as out:
        proc = subprocess.Popen(command, shell=True, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, start_new_session=True)

        def stop(signum, _frame):
            kill_check(proc)
            if signum == signal.SIGINT:
                raise KeyboardInterrupt
            sys.exit(128 + signum)

        saved = {}
        for signum in (signal.SIGTERM, signal.SIGINT):
            with contextlib.suppress(ValueError):  # not the main thread: no handler
                saved[signum] = signal.signal(signum, stop)
        try:
            try:
                proc.wait(timeout=timeout)
                code = proc.returncode
            except subprocess.TimeoutExpired:
                kill_check(proc)
                code = None
            out.seek(0)
            tail = "\n".join(out.read().decode("utf-8", "replace").rstrip().splitlines()[-CHECK_TAIL_LINES:])
        finally:
            for signum, handler in saved.items():
                signal.signal(signum, handler)
    return code, tail


def dirty_files(cwd):
    """The paths that `git status --porcelain` lists in `cwd` (changed or untracked, not ignored); [] when git cannot say."""
    out = git_ok(cwd, "status", "--porcelain")
    return [line[3:] for line in (out or "").splitlines()]


def own_start(base, target, cwd):
    """Where the task's own commits start in `cwd` (see own_changed_files), or None."""
    merge = (git_ok(cwd, "merge-base", "HEAD", target) or "").strip() if target else ""
    known = (git_ok(cwd, "rev-parse", "--verify", "-q", f"{base}^{{commit}}") or "").strip()
    if known and merge and git_ok(cwd, "merge-base", "--is-ancestor", merge, known) is not None:
        start = known  # the base is newer than the merge base
    else:
        start = merge or known
    return start or None


def own_changed_files(base, target, cwd):
    """The files that the task's own commits changed, in `cwd`: `git diff --name-only <start>...HEAD`, a rename counted
    as its new path and a deletion as the deleted path. <start> is the merge base of HEAD with `target` (what a rebase onto
    the target moved forward), or `base`, whichever is newer: a stacked base that is still unmerged is newer than the
    merge base. None when git cannot say (no repository, an unknown base)."""
    start = own_start(base, target, cwd)
    if not start:
        return None
    out = git_ok(cwd, "diff", "--name-only", "-z", "--find-renames", f"{start}...HEAD")
    return None if out is None else [f for f in out.split("\0") if f]


def own_unfit_messages(base, target, cwd):
    """message_problems of the task's own commits; [] when git cannot say (the push looks again)."""
    start = own_start(base, target, cwd)
    out = git_ok(cwd, "log", COMMIT_LOG, f"{start}..HEAD") if start else None
    return message_problems(out or "")


def unacked_steers_of(ctx_path):
    """(the steers of a worker's attempt that it has not acked, the task's rows), read through the context file of its
    brief. When Taskgraph cannot be read, there is nothing to name."""
    try:
        return mbx.unacked_steers(mbx.read_ctx(ctx_path))
    except (mbx.Fail, ValueError, KeyError, TypeError, OSError):
        return [], []


class ReportShell:
    """What report_rules asks about the worktree `cwd` of a report."""

    def __init__(self, cwd):
        self.cwd = cwd

    def changed_files(self, base, target):
        return own_changed_files(base, target, self.cwd)

    def unfit_messages(self, base, target):
        return own_unfit_messages(base, target, self.cwd)

    def in_worktree(self, path):
        root = os.path.join(os.path.realpath(self.cwd), "")
        return os.path.realpath(path).startswith(root) or os.path.realpath(path) == root[:-1]

    def in_folder(self, path, folder):
        return (os.path.realpath(path) + os.sep).startswith(os.path.realpath(folder) + os.sep)

    def exists(self, path):
        return os.path.lexists(os.path.join(self.cwd, path))

    def ignored(self, path):
        return git_ignores(path, self.cwd)

    def uncommitted(self):
        return dirty_files(self.cwd)

    def run_check(self, command, timeout):
        return run_check(command, self.cwd, timeout)

    def unacked_steers(self, mailbox):
        waiting, rows = unacked_steers_of(mailbox)
        return [mbx.unacked_text(row, rows) for row in waiting]


def cmd_check_report(args):
    """Check a report file before a session files it (report_rules.report_problems). Prints `ok`, or prints one problem per
    line to stderr and exits 2. main() calls it before it builds Run: a session runs it in its worktree, which has no
    .agentic-team.local.toml and may not find tg.py, so it needs no config, no Taskgraph and no repository. It
    reads the file and writes nothing."""
    try:
        with open(args.file, encoding="utf-8") as fh:
            body = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
        print(f"run.py: cannot read {args.file}: {reason}", file=sys.stderr)
        sys.exit(2)
    check = reprules.ReportCheck(verifier=args.verifier, acceptance=args.acceptance, proof=args.proof, proof_dir=args.proof_dir,
                              require_ran=tuple(args.require_ran), checks=tuple(args.check), check_timeout=args.check_timeout,
                              base=args.base, target=args.target, mailbox=args.mailbox,
                              neutral=args.neutral)
    problems = reprules.report_problems(body, check, ReportShell(os.curdir))
    if warning := reprules.report_warning(body, args.verifier):
        print(f"run.py: warning: {warning}", file=sys.stderr)
    if problems:
        print("\n".join(f"run.py: {p}" for p in problems), file=sys.stderr)
        sys.exit(2)
    print("ok")
