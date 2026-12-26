"""Removing a task's sessions, worktrees, branches and scratch when they are safe to remove."""

import contextlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time

from briefs import SCRATCH_DIR
from effects import effect, ReadOnlyWrite, wt_kind
from lifecycle import files_text, HEAD_LINE, is_sha, is_worker_result, recorded_sessions, Refused, VERIFY_WT
from mailfiles import drop_mailbox
from runtime import COMPOSE_DIR_LABEL, DOCKER_TIMEOUT, request_branch
from sessions import cwd_in, cwd_users, own_sessions, pid_alive, status_reason
from textutil import first_line, human_bytes
from worktrees import commit_of, git_remove, merge_refs, merged_into, registered_worktrees, same_change, worktree_locks


def task_folders(run, tid):
    """The task and verifier folders of this task that exist under .claude/worktrees."""
    entries = sorted(os.listdir(run.wt_dir)) if os.path.isdir(run.wt_dir) else []
    return [e for e in entries if (wt_kind(e) or (None, None))[1] == tid]


def present_folders(run, tid):
    return [f for f in task_folders(run, tid) if os.path.isdir(os.path.join(run.wt_dir, f))]


def not_merged_reason(run, task, head):
    """None when `head` (a folder's HEAD commit) is merged, else why not. Besides ancestry, in local mode a squash
    or rebase merge leaves the commit out of the target: the task's verified commit (`verdict_ref`) or a commit with
    the same change then counts, because cleanup only runs for a task recorded as merged."""
    meta = task.get("meta") or {}
    if merged_into(run, task, head):
        return None
    if run.pr_mode:
        if head == meta.get("caught_up_from"):
            return None  # the host rebased this commit into the pushed head, with the same change
        pushed = meta.get("pushed")
        if pushed and not commit_of(run, str(pushed)):
            branch = request_branch(run, task)
            return f"pushed head {str(pushed)[:7]} is not in this clone; fetch {run.config['merge']['remote']}/{branch}"
    else:
        verdict = commit_of(run, str(meta["verdict_ref"])) if is_sha(meta.get("verdict_ref")) else None
        refs = merge_refs(run, task)
        if verdict and (head == verdict or (refs and same_change(run, task, verdict, head, ref=refs[0])[0])):
            return None
    return f"commit {head[:7]} is not merged"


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
    """What Docker says about every container, running or stopped: [(name, state, host path, "mount" or
    "compose")], one entry per mount source (Mounts[].Source) and one per Compose working directory (the
    com.docker.compose.project.working_dir label). None when docker is not on PATH: the check is skipped. A
    short text when docker is on PATH but does not answer: every folder then stays."""
    if not shutil.which("docker"):
        return None
    ps = docker_call("ps", "-a", "-q", "--no-trunc")
    if isinstance(ps, str):
        return ps
    if ps.returncode != 0:
        return f"docker ps: {first_line(ps.stderr or ps.stdout) or f'exit {ps.returncode}'}"
    ids = ps.stdout.split()
    if not ids:
        return []
    inspect = docker_call("inspect", *ids)
    if isinstance(inspect, str):
        return inspect
    try:  # a container removed after `docker ps` makes inspect exit 1; the others are still in its list
        data = json.loads(inspect.stdout)
    except ValueError:
        data = None
    if not isinstance(data, list):
        return f"docker inspect: {first_line(inspect.stderr) or 'its output is not a JSON list'}"
    found = []
    for item in data:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or str(item.get("Id") or "")[:12]).lstrip("/")
        state = item.get("State") if isinstance(item.get("State"), dict) else {}
        status = str(state.get("Status") or "unknown")
        for mount in item.get("Mounts") or []:
            source = mount.get("Source") if isinstance(mount, dict) else None
            if isinstance(source, str) and source:
                found.append((name, status, source, "mount"))
        config = item.get("Config") if isinstance(item.get("Config"), dict) else {}
        labels = config.get("Labels") if isinstance(config.get("Labels"), dict) else {}
        workdir = labels.get(COMPOSE_DIR_LABEL)
        if isinstance(workdir, str) and workdir:
            found.append((name, status, workdir, "compose"))
    return found


def containers(run):
    """docker_read(), asked at most once per run.py command."""
    if run._docker is None:
        run._docker = (docker_read(),)
    return run._docker[0]


def container_reason(run, path):
    """Why Docker keeps a worktree folder, else None: a container, running or stopped, mounts the folder or a
    path in it, or Docker Compose started it from there. A mount of a folder above it (the main checkout) does
    not count."""
    found = containers(run)
    if found is None:
        return None
    if isinstance(found, str):
        return f"docker did not answer ({found}); start Docker"
    uses = []
    for name, status, where, how in found:
        if not cwd_in(where, path):
            continue
        rel = os.path.relpath(os.path.realpath(where), path)
        place = "the folder" if rel == "." else rel
        uses.append(f"container {name} ({status}) mounts {place}" if how == "mount"
                    else f"container {name} ({status}) was started by docker compose from {place}")
    return f"used by docker: {files_text(uses, limit=3)}" if uses else None


SWEEP_SECONDS = 1800  # `record` comes back to the kept folders of merged tasks at most this often
LAST_SWEEP = "last-sweep"  # in the run directory: its modification time is when `record` last did


def sweep_due(run):
    """True when this `record` tries the folders of merged tasks again; it notes the time, so that the records of the next
    SWEEP_SECONDS do not. `run.py merged <id>` tries the folders of one task at once."""
    path = os.path.join(run.run_dir, LAST_SWEEP)
    with contextlib.suppress(OSError):
        if 0 <= time.time() - os.stat(path).st_mtime < SWEEP_SECONDS:
            return False
    if not (run.readonly or run.dry_run):
        effect()
        os.makedirs(run.run_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8"):
            pass
    return True


def recorded_heads(run, rows):
    """The full commits that the Head: lines of the task's worker and STOPPED rows name, of every attempt."""
    found = set()
    for r in rows:
        if r["kind"] == "task" and (is_worker_result(r) or r["status"] == "STOPPED"):
            match = HEAD_LINE.search(r.get("body") or "")
            full = commit_of(run, match.group(1)) if match else None
            if full:
                found.add(full)
    return found


def held_by_branch(run, commit, but=None):
    """A local branch that holds `commit` and that cleanup does not delete, or None: never a worktree-verify-* branch, nor
    the branch `but`."""
    out = run.git("for-each-ref", "--contains", commit, "--format=%(refname:short)", "refs/heads/", check=False)
    return next((b for b in out.stdout.split() if b != but and not b.startswith("worktree-verify-")), None)


def lossless(run, task, folder, commit, heads, merged=True):
    """True when nothing is lost with `commit` in this folder: it is the Head: of a worker or STOPPED row (`heads`) and the
    folder is a verifier's, which commits nothing; or the task is merged (`merged`) and so is the commit."""
    if commit in heads and (wt_kind(folder) or (None,))[0] == "verify":
        return True
    return merged and not_merged_reason(run, task, commit) is None


def in_use(run, folder, path):
    """(why, session id) when a live session, a lock or a process keeps a worktree folder, else (None, None). It reads all
    three now. Only Claude Code's own lock for a session that has ended does not count; the lock also shows a session of
    another account, which `claude agents` does not list."""
    run._sessions = run._worktrees = None
    if live := live_in(run, folder, path):
        return "still running", live.sid
    lock = worktree_locks(run).get(path)
    if lock is not None:
        m = re.match(rf"claude session {re.escape(folder)} \(pid (\d+)\b", lock)
        if not m:
            return f"locked ({lock or 'no reason'})", None
        if pid_alive(int(m.group(1))):
            return f"still running (pid {m.group(1)} holds its lock)", None
    for pid, command, cwd in cwd_users() or []:
        if cwd_in(cwd, path):
            return f"process {pid} ({command}) uses it", None
    return None, None


def live_in(run, folder, path):
    """A live session of the folder, else None."""
    return next((s for s in run.sessions() if s.live and not s.ghost and (s.wtname == folder or cwd_in(s.cwd, path))), None)


def rm_session(run, task, s, heads, merged=True):
    """`claude rm` of one session row, which also deletes the worktree of the session that owns it. None when the row is
    gone, else what the CLI said. It refuses commits that no remote holds; they are discarded only when nothing is lost with
    them (lossless), or when a branch other than the folder's own holds them."""
    tid = task["id"]
    out = run.claude("rm", s.sid, check=False)
    if out.returncode == 0 or no_such_session(out):
        run.emit("removed", tid, None, s.sid, f"session {s.sid} worktree {s.wtname}"
                 + (" (the CLI no longer had the session)" if out.returncode else ""))
        return None
    said = f"claude rm said: {first_line((out.stderr + chr(10) + out.stdout).strip())}"
    m = re.search(r"--discard-unpushed\s+([0-9A-Za-z]+)@(\S+)", f"{out.stderr}\n{out.stdout}")
    if not m:
        return said
    commit = commit_of(run, m.group(1))
    if commit and lossless(run, task, s.wtname or "", commit, heads, merged):
        why = "which is merged" if merged else "the Head of a worker result"
    elif commit and (holder := held_by_branch(run, commit, but=f"worktree-{s.wtname}")):
        why = f"which branch {holder} holds"
    else:
        return f"claude rm would lose commit {m.group(1)[:7]}, which is not merged"
    again = run.claude("rm", s.sid, "--discard-unpushed", f"{m.group(1)}@{m.group(2)}", check=False)
    if again.returncode != 0:
        return f"claude rm said: {first_line(again.stderr or again.stdout)}"
    run.emit("removed", tid, None, s.sid, f"session {s.sid} worktree {s.wtname} (discarded {m.group(1)}, {why})")
    return None


def remove_folder(run, task, folder, rows, heads, merged=True):
    """Remove one worktree folder of a task with the session rows that name it (`rows`, in the order of their `claude rm`).
    Returns (None, None), or (why it stays, session id). First what a removal would lose: a live session, a container's
    mount, a change, an ignored file that may be data, a HEAD or a branch tip that nothing else holds, and before the merge a
    lock or a process. After a merge `claude rm` ends the session's own processes. Then `claude rm` of each row. A folder
    that is still there (no session of this account owns it, or the CLI refused) goes with a plain `git worktree remove`."""
    tid, path = task["id"], os.path.realpath(os.path.join(run.wt_dir, folder))
    if path not in registered_worktrees(run, cached=True):
        return "not a registered git worktree; inspect it and remove it yourself if you do not need it", None
    if live := live_in(run, folder, path):
        return "still running", live.sid
    if why := container_reason(run, path):
        return why, None
    why, ignored = status_reason(run, path)
    if why:
        return why, None
    head = run.git("rev-parse", "HEAD", cwd=path, check=False).stdout.strip()
    if not head:
        return "cannot read its HEAD commit", None
    holder = None
    if not lossless(run, task, folder, head, heads, merged):
        if not merged:
            return f"HEAD {head[:7]} is not the Head: of a worker result of the task", None
        holder = held_by_branch(run, head)
        if not holder:
            return f"{not_merged_reason(run, task, head)}, and no branch holds it", None
    branch = f"worktree-{folder}"  # `claude rm` may delete it with the folder
    tip = commit_of(run, f"refs/heads/{branch}")
    if tip and tip != head and not lossless(run, task, folder, tip, heads, merged) and not held_by_branch(run, tip, but=branch):
        return f"commit {tip[:7]} of branch {branch} is not merged, and no other branch holds it", None
    if not merged:  # the sessions of a judged attempt are stopped, so a lock or a process here belongs to somebody else
        why, sid = in_use(run, folder, path)
        if why:
            return why, sid
    if wt_kind(folder)[0] == "verify":  # run.py's base worktree inside the folder goes first
        drop_base(run, os.path.join(path, SCRATCH_DIR, "base"))
    mine = [s for s in rows if s.sid and (s.wtname == folder or cwd_in(s.cwd, path))]
    refused = [s for s in mine if rm_session(run, task, s, heads, merged)]
    if os.path.isdir(path):
        why, sid = in_use(run, folder, path)
        why = why or git_remove(run, path)
        if why:
            return why, sid
        extra = f" (ignored files removed: {files_count(ignored)})" if ignored else ""
        at = (f"at {head[:7]}, which branch {holder} holds" if holder else f"at {head[:7]}, the Head of a worker result"
              if head in heads and wt_kind(folder)[0] == "verify" else f"merged at {head[:7]}")
        run.emit("removed", tid, None, None, f"worktree {folder} ({at}){extra}")
        drop_branch(run, task, folder, heads, merged)
    run._sessions = run._worktrees = None
    for s in refused:  # the folder it was refused for is gone
        if said := rm_session(run, task, s, heads, merged):
            run.emit("kept", tid, None, s.sid, f"{folder}: {said}")
    return None, None


def files_count(paths):
    return f"{len(paths)}: {', '.join(paths[:5])}{', ...' if len(paths) > 5 else ''}"


def drop_branch(run, task, folder, heads, merged):
    """Delete the branch of a removed folder when nothing is lost with its tip; else one `kept` line."""
    branch = f"worktree-{folder}"
    tip = commit_of(run, f"refs/heads/{branch}")
    if not tip:
        return
    if not lossless(run, task, folder, tip, heads, merged):
        run.emit("kept", task["id"], None, None, f"{branch}: branch stays, commit {tip[:7]} is not merged")
        return
    out = run.git("branch", "-D", branch, check=False)
    if out.returncode != 0:
        run.emit("kept", task["id"], None, None, f"{branch}: branch stays, git said: {first_line(out.stderr or out.stdout)}")


def drop_verifier_folders(run, task, keep=()):
    """Remove the task's verifier folders once their verdict is recorded (close, the next attempt, a round, its cancel,
    abandon), each at the Head: of a worker or STOPPED row, with their sessions and branches (remove_folder, before the merge).
    Any other folder stays with one `kept` line. `keep` names folders a session will still use. Returns the removed folders."""
    tid = task["id"]
    folders = [f for f in present_folders(run, tid) if wt_kind(f)[0] == "verify" and f not in keep]
    if not folders or not run.config["merge"]["remove_worktrees"]:
        return []
    run._sessions = run._worktrees = None
    heads, removed = recorded_heads(run, run.results_for(tid)), []
    for folder in folders:
        why, sid = remove_folder(run, task, folder, own_sessions(run, tid), heads, merged=False)
        if why:
            run.emit("kept", tid, None, sid, f"{folder}: {why}")
        else:
            removed.append(folder)
    return removed


SCRATCH_KEEP_SUFFIXES = (".log", ".xml", ".json", ".txt", ".md")  # the files a verify report may cite
SCRATCH_KEEP_FILE = 1 << 20  # a file below this size is kept
SCRATCH_KEEP_TOTAL = 10 << 20  # at most this much of one session's folder is kept


def scratch_root(run):
    return os.path.join(run.run_dir, "scratch")


def scratch_folders(run, tid=None):
    """The session folders under <run dir>/scratch that run.py made: a real folder named verify-<id>-<n>[-<k>], of the
    task `tid` when given. Never a link, never any other name."""
    root = scratch_root(run)
    names = sorted(os.listdir(root)) if os.path.isdir(root) else []
    return [n for n in names if (m := VERIFY_WT.match(n)) and (tid is None or int(m.group(1)) == tid)
            and os.path.isdir(os.path.join(root, n)) and not os.path.islink(os.path.join(root, n))]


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
    """Move the small report files of a scratch folder to <run dir>/archive/scratch/<name>, shallowest first, within
    SCRATCH_KEEP_FILE each and SCRATCH_KEEP_TOTAL in all (a move, so a full disk does not stop it; a copy when the
    archive is on another device). Returns the number of files kept."""
    src, dest = os.path.join(scratch_root(run), name), os.path.join(run.run_dir, "archive", "scratch", name)
    found = []
    for dirpath, dirs, files in os.walk(src):
        if dirpath == src and "base" in dirs:  # the base checkout is a whole tree, not a report file
            dirs.remove("base")
        for f in files:
            path = os.path.join(dirpath, f)
            st = os.lstat(path)
            if f.lower().endswith(SCRATCH_KEEP_SUFFIXES) and stat.S_ISREG(st.st_mode) and st.st_size < SCRATCH_KEEP_FILE:
                rel = os.path.relpath(path, src)
                found.append((rel.count(os.sep), rel, st.st_size))
    total = kept = 0
    for _, rel, size in sorted(found):
        if total + size > SCRATCH_KEEP_TOTAL:
            continue
        target = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        try:
            os.replace(os.path.join(src, rel), target)
        except OSError:
            shutil.copyfile(os.path.join(src, rel), target)
        total, kept = total + size, kept + 1
    return kept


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


def remove_scratch(run, tid, name, quiet=False):
    """Keep the small files of one scratch folder (archive_scratch), then delete the folder: one `removed` line, or one
    `kept` line with the reason (none when `quiet`). Never raises. Returns the bytes freed."""
    path = os.path.join(scratch_root(run), name)
    try:
        size = tree_stats(path)[0]
        drop_base(run, os.path.join(path, "base"))  # before the archive: a base checkout is a whole tree
        kept = archive_scratch(run, name)
        rmtree_force(path)
    except OSError as exc:
        if not quiet:
            run.emit("kept", tid, None, None, f"scratch {name}: {exc.strerror or exc}")
        return 0
    run.emit("removed", tid, None, None, f"scratch {name} ({human_bytes(size)}; {kept} small files kept in "
             f"archive/scratch/{name})")
    return size


def base_folder(run, folder, session, tid):
    """Where the verifier's base checkout lives: <run dir>/scratch/<session>/base for a verifier in the task worktree,
    else <worktree folder>/.agentic-team-scratch/base."""
    if folder == f"task-{tid}":
        return os.path.join(scratch_root(run), session, "base")
    return os.path.join(run.wt_dir, folder, SCRATCH_DIR, "base")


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


def drop_scratch(run, task, folder_gone=True, quiet=False):
    """Remove the scratch folders of a task's in-task verifiers (the verify seat `task`: <run dir>/scratch/<session>),
    after the task's worktree is removed (`folder_gone`: it no longer exists), or at an abandon, where no session runs.
    Not with merge.remove_worktrees = false, and never while a session of the task runs. `quiet` (a `record` sweep) says
    nothing about a folder that stays."""
    tid = task["id"]
    if not run.config["merge"]["remove_worktrees"]:
        return
    if folder_gone and os.path.isdir(os.path.join(run.wt_dir, f"task-{tid}")):
        return
    names = scratch_folders(run, tid)
    if not names:
        return
    run._sessions = None
    if any(s.live and not s.ghost for s in own_sessions(run, tid)):
        for name in names if not quiet else ():
            run.emit("kept", tid, None, None, f"scratch {name}: a session of the task still runs")
        return
    for name in names:
        remove_scratch(run, tid, name, quiet)


def drop_proof(run, task, folder_gone=True):
    """Remove the proof folders of a task (<run dir>/proof/task-<id>-<attempt>, see proof_folder) with its worktrees, or at an
    abandon (`folder_gone` False): the files of `Proof:` have no use once the task is closed. Not with merge.remove_worktrees =
    false, not while the task's worktree still exists, never while a session of the task runs, and silent: the folder holds no
    run state."""
    tid = task["id"]
    if not run.config["merge"]["remove_worktrees"]:
        return
    if folder_gone and os.path.isdir(os.path.join(run.wt_dir, f"task-{tid}")):
        return
    root = os.path.join(run.run_dir, "proof")
    if not os.path.isdir(root):
        return
    names = [n for n in sorted(os.listdir(root)) if re.fullmatch(rf"task-{tid}-\d+", n)
             and os.path.isdir(os.path.join(root, n)) and not os.path.islink(os.path.join(root, n))]
    if not names:
        return
    run._sessions = None
    if any(s.live and not s.ghost for s in own_sessions(run, tid)):
        return
    effect()
    for name in names:
        with contextlib.suppress(OSError):
            rmtree_force(os.path.join(root, name))


def no_such_session(out):
    """True when `claude rm` failed only because the CLI has no such session: the row is already gone."""
    return out.returncode != 0 and bool(re.search(r"No job matching", f"{out.stderr}\n{out.stdout}"))


def cleanup(run, task, sweep=False):
    """Remove the sessions and worktrees of a merged task, each folder with remove_folder. Never forces.

    Claude Code locks a worktree for the first session that used it, even after it stopped: `claude rm` of a later session
    removes only its row, and `claude rm` of the first one removes the folder. So the sessions go newest first and the
    task's first session goes last.
    `sweep` is `record` coming back to a task that merged earlier: it prints a folder's `kept` line only when the reason
    differs from the last one stored in the task's `cleanup_kept` meta."""
    if run.readonly:
        raise ReadOnlyWrite("the cleanup after a merge")
    tid, meta = task["id"], task.get("meta") or {}
    if meta.get("abandoned"):
        return
    if not run.config["merge"]["remove_worktrees"]:
        if not sweep:  # said once, at the merge
            for folder in task_folders(run, tid):
                run.emit("kept", tid, None, None, f"{folder}: merge.remove_worktrees is false")
        return
    drop_mailbox(run, task)  # the mailbox state goes with the worktree and the sessions; the message rows stay
    rows, folders = own_sessions(run, tid), present_folders(run, tid)
    if rows or folders:
        before = meta.get("cleanup_kept") if isinstance(meta.get("cleanup_kept"), dict) else {}
        after = {}  # folder -> why it was kept this time

        def note(folder, detail, sid=None):
            after[folder] = detail
            if not (sweep and before.get(folder) == detail):
                run.emit("kept", tid, None, sid, f"{folder}: {detail}", f"run.py merged {tid}, once that is settled")

        entries = recorded_sessions(task)
        order = [e["id"] for e in entries if e.get("id")]
        first = next((e["id"] for e in entries if e.get("kind") == "task" and e.get("id")), None)
        rows = sorted(rows, key=lambda s: (s.sid == first, -order.index(s.sid) if s.sid in order else -len(order)))
        heads = recorded_heads(run, run.results_for(tid)) if folders else set()
        for folder in folders:
            why, sid = remove_folder(run, task, folder, rows, heads)
            if why:
                note(folder, why, sid)
        paths = [os.path.realpath(os.path.join(run.wt_dir, f)) for f in folders]
        for s in rows:  # the rows whose folder was gone already
            if s.wtname in folders or any(cwd_in(s.cwd, p) for p in paths):
                continue
            if s.live and not s.ghost:
                note(s.wtname, "still running", s.sid)
            elif said := rm_session(run, task, s, heads):
                note(s.wtname, said, s.sid)
        if after != before:
            run.set_meta(task, cleanup_kept=after)
    drop_scratch(run, task, quiet=sweep)
    drop_proof(run, task)
