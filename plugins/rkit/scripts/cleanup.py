"""Removing a task's sessions, worktrees, branches and scratch when they are safe to remove."""

import contextlib
import os
import shutil
import stat
import subprocess
import sys
import time

import cleanup_rules as cleanrules
from briefs import SCRATCH_DIR
from effects import effect, ReadOnlyWrite, wt_kind
from lifecycle import Refused
from mailfiles import drop_mailbox
from runtime import DOCKER_TIMEOUT
from sessions import cwd_in, cwd_users, own_sessions, pid_alive, status_reason
from task_facts import TaskShell
from textutil import first_line
from worktrees import git_remove, merge_refs, merged_into, registered_worktrees, same_change, worktree_locks
import names


def task_folders(run, tid):
    """The task and verifier folders of this task that exist under .claude/worktrees."""
    entries = sorted(os.listdir(run.wt_dir)) if os.path.isdir(run.wt_dir) else []
    return [e for e in entries if (wt_kind(e) or (None, None))[1] == tid]


def present_folders(run, tid):
    return [f for f in task_folders(run, tid) if os.path.isdir(os.path.join(run.wt_dir, f))]


DOCKER_FRESH = 10  # seconds


def docker_call(*args):
    """One docker command with a timeout: the finished process, or a short text that says why it did not run."""
    try:
        return subprocess.run(["docker", *args], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=DOCKER_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"docker {args[0]} timed out after {DOCKER_TIMEOUT} s"
    except OSError as exc:
        return f"cannot run docker: {exc.strerror}"


def docker_read():
    """What Docker says about every container, running or stopped: [cleanup_rules.Container]. None when docker is not on
    PATH: the check is skipped. A short text when docker is on PATH but does not answer: every folder then stays."""
    if not shutil.which("docker"):
        return None
    ps = docker_call("ps", "-a", "-q", "--no-trunc")
    if isinstance(ps, str):
        return ps
    ids = cleanrules.container_ids(ps.returncode, ps.stdout, ps.stderr)
    if isinstance(ids, str) or not ids:
        return ids
    inspect = docker_call("inspect", *ids)
    return inspect if isinstance(inspect, str) else cleanrules.container_places(inspect.stdout, inspect.stderr)


def containers(run):
    """docker_read(), at most DOCKER_FRESH seconds old: a container may start while a long cleanup runs."""
    if run._docker is None or time.monotonic() - run._docker[1] > DOCKER_FRESH:
        asked = time.monotonic()
        run._docker = (docker_read(), asked)
    return run._docker[0]


LAST_SWEEP = "last-sweep"  # in the run directory: its modification time is when `record` last did


def sweep_due(run):
    """True when this `record` tries the folders of merged tasks again; it notes the time, so that the records of the next
    SWEEP_SECONDS do not. `run.py merged <id>` tries the folders of one task at once."""
    path, age = os.path.join(run.run_dir, LAST_SWEEP), None
    with contextlib.suppress(OSError):
        age = time.time() - os.stat(path).st_mtime
    if not cleanrules.sweep_due(age):
        return False
    if not (run.readonly or run.dry_run):
        effect()
        os.makedirs(run.run_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8"):
            pass
    return True


def scratch_root(run):
    return os.path.join(run.run_dir, "scratch")


def real_folders(root):
    """The names of the folders in `root`, never a link."""
    names = sorted(os.listdir(root)) if os.path.isdir(root) else []
    return [n for n in names if os.path.isdir(os.path.join(root, n)) and not os.path.islink(os.path.join(root, n))]


def scratch_folders(run, tid=None):
    """The session folders under <run dir>/scratch that run.py made, of the task `tid` when given."""
    return cleanrules.scratch_names(real_folders(scratch_root(run)), tid)


def tree_stats(path):
    """(bytes, newest modification time) of a folder tree, links not followed. Raises OSError when the folder is gone."""
    newest = os.lstat(path).st_mtime
    total = 0
    for dirpath, dirs, files in os.walk(path):
        for f in dirs + files:
            with contextlib.suppress(OSError):
                st = os.lstat(os.path.join(dirpath, f))
                newest = max(newest, st.st_mtime)
                total += st.st_size if f in files else 0
    return total, newest


def archive_scratch(run, name):
    """Move the small report files of a scratch folder (files_to_archive) to <run dir>/archive/scratch/<name> (a move, so a
    full disk does not stop it; a copy when the archive is on another device). Returns the number of files kept."""
    src, dest = os.path.join(scratch_root(run), name), os.path.join(run.run_dir, "archive", "scratch", name)
    found = []
    for dirpath, dirs, files in os.walk(src):
        if dirpath == src and "base" in dirs:  # the base checkout is a whole tree, not a report file
            dirs.remove("base")
        for f in files:
            path = os.path.join(dirpath, f)
            st = os.lstat(path)
            found.append(cleanrules.ScratchFile(os.path.relpath(path, src), st.st_size, stat.S_ISREG(st.st_mode)))
    kept = cleanrules.files_to_archive(found)
    for rel in kept:
        target = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        try:
            os.replace(os.path.join(src, rel), target)
        except OSError:
            shutil.copyfile(os.path.join(src, rel), target)
    return len(kept)


def writable_again(func, path, _exc):
    """rmtree's error handler: make the folder that holds `path` (and `path`, unless it is a link, which chmod would
    follow) writable, then try again."""
    os.chmod(os.path.dirname(path), 0o700)
    if not os.path.islink(path):
        os.chmod(path, 0o700)
    func(path)


def rmtree_force(path):
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=writable_again)
    else:
        shutil.rmtree(path, onerror=writable_again)


def drop_base(run, path):
    """Remove the base worktree at `path` and any registration of it, then a plain folder left there (an old export, or
    a worktree that git would not remove). Never raises."""
    run.git("worktree", "remove", "--force", path, check=False)
    run.git("worktree", "prune", check=False)
    with contextlib.suppress(OSError):
        if os.path.islink(path):
            os.remove(path)
        elif os.path.lexists(path):
            rmtree_force(path)


def prepare_base(run, path, sha):
    """Check the base commit out at `path` as a detached git worktree of the main checkout, so git commands work there.
    The same end state on a rerun: a worktree or folder from an earlier attempt goes first. None when it is ready, else why
    not (one line). Never raises."""
    try:
        drop_base(run, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        out = run.git("worktree", "add", "-q", "--detach", path, sha, check=False)
        if out.returncode != 0:
            return first_line(out.stderr or out.stdout) or "git worktree add failed"
        head = run.git("rev-parse", "HEAD", cwd=path, check=False).stdout.strip()
        if head != sha:
            return f"the checkout is at {head[:7] or 'no commit'}, not {sha[:7]}"
    except (OSError, Refused) as exc:
        return getattr(exc, "strerror", None) or first_line(str(exc))
    return None


class CleanupShell(TaskShell):
    """What cleanup_rules asks of git, claude, Docker, the processes and the files, for one task."""

    def _scratch(self, name):
        return os.path.join(scratch_root(self.run), name)

    def _proof_root(self):
        return os.path.join(self.run.run_dir, "proof")

    def is_merged(self, commit):
        return merged_into(self.run, self.task, commit)

    def merged_target(self):
        return next(iter(merge_refs(self.run, self.task)), None)

    def same_change(self, old, new, target):
        return same_change(self.run, self.task, old, new, ref=target)[0]

    def branches_with(self, commit):
        return self.run.git("for-each-ref", "--contains", commit, "--format=%(refname:short)", "refs/heads/",
                            check=False).stdout.split()

    def delete_branch(self, branch):
        out = self.run.git("branch", "-D", branch, check=False)
        return cleanrules.Answer(out.returncode, out.stdout, out.stderr)

    def sessions(self):
        return self.run.sessions()

    def own_sessions(self):
        return own_sessions(self.run, self.task["id"])

    def forget_sessions(self):
        self.run._sessions = None

    def forget_reads(self):
        self.run._sessions = self.run._worktrees = None

    def remove_session(self, sid, discard=None):
        out = self.run.claude("rm", sid, *(("--discard-unpushed", discard) if discard else ()), check=False)
        return cleanrules.Answer(out.returncode, out.stdout, out.stderr)

    def lock_of(self, path):
        return worktree_locks(self.run).get(path)

    def pid_alive(self, pid):
        return pid_alive(pid)

    def processes(self):
        return cwd_users()

    def containers(self):
        return containers(self.run)

    def is_inside(self, place, path):
        return cwd_in(place, path)

    def place_in(self, place, path):
        return os.path.relpath(os.path.realpath(place), path)

    def folder_names(self):
        return task_folders(self.run, self.task["id"])

    def folders(self):
        return present_folders(self.run, self.task["id"])

    def folder_path(self, folder):
        return os.path.realpath(os.path.join(self.run.wt_dir, folder))

    def is_registered(self, path):
        return path in registered_worktrees(self.run, cached=True)

    def folder_state(self, path):
        return status_reason(self.run, path)

    def folder_head(self, path):
        return self.run.git("rev-parse", "HEAD", cwd=path, check=False).stdout.strip()

    def folder_exists(self, path):
        return os.path.isdir(path)

    def drop_folder_base(self, path):
        for scratch in (SCRATCH_DIR, names.OLD_SCRATCH):  # a verifier that started before 0.61.0 used the old one
            drop_base(self.run, os.path.join(path, scratch, "base"))

    def remove_worktree(self, path):
        return git_remove(self.run, path)

    def drop_mailbox(self):
        drop_mailbox(self.run, self.task)

    def has_task_folder(self):
        return os.path.isdir(os.path.join(self.run.wt_dir, f"task-{self.task['id']}"))

    def scratch_folders(self):
        return scratch_folders(self.run, self.task["id"])

    def scratch_size(self, name):
        return tree_stats(self._scratch(name))[0]

    def drop_scratch_base(self, name):
        drop_base(self.run, os.path.join(self._scratch(name), "base"))

    def archive_scratch(self, name):
        return archive_scratch(self.run, name)

    def delete_scratch(self, name):
        rmtree_force(self._scratch(name))

    def proof_folders(self):
        return cleanrules.proof_names(real_folders(self._proof_root()), self.task["id"])

    def remove_proof(self, names):
        effect()
        for name in names:
            with contextlib.suppress(OSError):
                rmtree_force(os.path.join(self._proof_root(), name))


def cleanup_context(run):
    return cleanrules.CleanupContext(run.pr_mode, run.config["merge"]["remote"], run.config["merge"]["remove_worktrees"])


def drop_verifier_folders(run, task, keep=()):
    return cleanrules.drop_verifier_folders(task, cleanup_context(run), CleanupShell(run, task), keep)


def remove_scratch(run, tid, name):
    return cleanrules.remove_scratch(CleanupShell(run, {"id": tid}), name)


def drop_scratch(run, task, folder_gone=True):
    cleanrules.drop_scratch(cleanup_context(run), CleanupShell(run, task), folder_gone)


def drop_proof(run, task, folder_gone=True):
    cleanrules.drop_proof(cleanup_context(run), CleanupShell(run, task), folder_gone)


def cleanup(run, task, sweep=False):
    if run.readonly:
        raise ReadOnlyWrite("the cleanup after a merge")
    cleanrules.cleanup(task, cleanup_context(run), CleanupShell(run, task), sweep)
