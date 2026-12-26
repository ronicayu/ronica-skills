"""The rules that remove a task's sessions, worktrees, branches and scratch: what may go, why something stays, and in which
order each removal checks, acts and checks again.

A rule reaches git, claude, Docker, processes, files and Taskgraph only through its `ops` argument. run.py passes the object
that does the work; a test passes one that answers from a script."""
import json
import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Any, NamedTuple, Protocol

from briefs import SCRATCH_DIR
from host import first_line
from lifecycle import HEAD_LINE, VERIFY_WT, files_text, human_bytes, is_sha, is_worker_result, recorded_sessions

COMPOSE_DIR_LABEL = "com.docker.compose.project.working_dir"
SWEEP_SECONDS = 1800  # `record` comes back to the kept folders of merged tasks at most this often
SCRATCH_KEEP_SUFFIXES = (".log", ".xml", ".json", ".txt", ".md")  # the files a verify report may cite
SCRATCH_KEEP_FILE = 1 << 20  # a file below this size is kept
SCRATCH_KEEP_TOTAL = 10 << 20  # at most this much of one session's folder is kept


@dataclass(frozen=True)
class CleanupContext:
    pr_mode: bool
    remote: str
    remove_worktrees: bool


class Answer(NamedTuple):
    """What a program said."""
    code: int
    out: str
    err: str


class Container(NamedTuple):
    """One place that a container uses."""
    name: str
    status: str
    where: str  # a path on this machine
    how: str  # "mount" or "compose"


class ScratchFile(NamedTuple):
    path: str  # relative to the scratch folder
    size: int
    regular: bool


class ScratchOps(Protocol):
    """One scratch folder under the run directory, by its name."""
    def scratch_size(self, name: str) -> int: ...
    def drop_scratch_base(self, name: str) -> None: ...
    def archive_scratch(self, name: str) -> int: ...
    def delete_scratch(self, name: str) -> None: ...
    def say(self, event: str, detail: str, next: str | None = None, attempt: int | None = None,
            session: str | None = None) -> None: ...


class CleanupOps(ScratchOps, Protocol):
    # commits and branches
    def commit_of(self, ref: str) -> str | None: ...
    def is_merged(self, commit: str) -> bool: ...
    def merged_target(self) -> str | None: ...
    def same_change(self, old: str, new: str, target: str) -> bool: ...
    def request_branch(self) -> str: ...
    def branches_with(self, commit: str) -> list[str]: ...
    def delete_branch(self, branch: str) -> Answer: ...
    # sessions, locks, processes and containers
    def sessions(self) -> list[Any]: ...
    def own_sessions(self) -> list[Any]: ...
    def forget_sessions(self) -> None: ...
    def forget_reads(self) -> None: ...
    def remove_session(self, sid: str, discard: str | None = None) -> Answer: ...
    def lock_of(self, path: str) -> str | None: ...
    def pid_alive(self, pid: int) -> bool: ...
    def processes(self) -> list[tuple[int, str, str]] | None: ...
    def containers(self) -> list[Container] | str | None: ...
    def is_inside(self, place: str, path: str) -> bool: ...
    def place_in(self, place: str, path: str) -> str: ...
    # worktree folders
    def folder_names(self) -> list[str]: ...
    def folders(self) -> list[str]: ...
    def folder_path(self, folder: str) -> str: ...
    def is_registered(self, path: str) -> bool: ...
    def folder_state(self, path: str) -> tuple[str | None, list[str]]: ...
    def folder_head(self, path: str) -> str: ...
    def folder_exists(self, path: str) -> bool: ...
    def drop_folder_base(self, path: str) -> None: ...
    def remove_worktree(self, path: str) -> str | None: ...
    # the task and its files in the run directory
    def rows(self) -> list[dict]: ...
    def write(self, meta: dict[str, Any] | None = None, unset: tuple[str, ...] | None = None) -> None: ...
    def drop_mailbox(self) -> None: ...
    def has_task_folder(self) -> bool: ...
    def scratch_folders(self) -> list[str]: ...
    def proof_folders(self) -> list[str]: ...
    def remove_proof(self, names: list[str]) -> None: ...


# ------------------------------------------------- what would be lost

def is_verifier_folder(folder):
    return bool(VERIFY_WT.match(folder))


def not_merged_reason(task, context: CleanupContext, ops: CleanupOps, head):
    """None when `head` (a folder's HEAD commit) is merged, else why not. Besides ancestry, in local mode a squash
    or rebase merge leaves the commit out of the target: the task's verified commit (`verdict_ref`) or a commit with
    the same change then counts, because cleanup only runs for a task recorded as merged."""
    meta = task.get("meta") or {}
    if ops.is_merged(head):
        return None
    if context.pr_mode:
        if head == meta.get("caught_up_from"):
            return None  # the host rebased this commit into the pushed head, with the same change
        pushed = meta.get("pushed")
        if pushed and not ops.commit_of(str(pushed)):
            return f"pushed head {str(pushed)[:7]} is not in this clone; fetch {context.remote}/{ops.request_branch()}"
    else:
        verdict = ops.commit_of(str(meta["verdict_ref"])) if is_sha(meta.get("verdict_ref")) else None
        target = ops.merged_target()
        if verdict and (head == verdict or (target and ops.same_change(verdict, head, target))):
            return None
    return f"commit {head[:7]} is not merged"


def recorded_heads(rows, ops: CleanupOps):
    """The full commits that the Head: lines of the task's worker and STOPPED rows name, of every attempt."""
    found = set()
    for r in rows:
        if r["kind"] == "task" and (is_worker_result(r) or r["status"] == "STOPPED"):
            match = HEAD_LINE.search(r.get("body") or "")
            full = ops.commit_of(match.group(1)) if match else None
            if full:
                found.add(full)
    return found


def held_by_branch(ops: CleanupOps, commit, but=None):
    """A local branch that holds `commit` and that cleanup does not delete, or None: never a worktree-verify-* branch, nor
    the branch `but`."""
    return next((b for b in ops.branches_with(commit) if b != but and not b.startswith("worktree-verify-")), None)


def lossless(task, context: CleanupContext, ops: CleanupOps, folder, commit, heads, merged=True):
    """True when nothing is lost with `commit` in this folder: it is the Head: of a worker or STOPPED row (`heads`) and the
    folder is a verifier's, which commits nothing; or the task is merged (`merged`) and so is the commit."""
    if commit in heads and is_verifier_folder(folder):
        return True
    return merged and not_merged_reason(task, context, ops, commit) is None


# ------------------------------------------------- what still uses a folder

def container_ids(code, out, err):
    """The container ids that `docker ps` printed, or a short text when it failed."""
    if code != 0:
        return f"docker ps: {first_line(err or out) or f'exit {code}'}"
    return out.split()


def container_places(out, err):
    """The places in the output of `docker inspect`: one entry per mount source (Mounts[].Source) and one per Compose
    working directory (the com.docker.compose.project.working_dir label), or a short text when it is not a list. The exit
    code does not count: a container removed after `docker ps` makes it 1, and the others are still in the list."""
    try:
        data = json.loads(out)
    except ValueError:
        data = None
    if not isinstance(data, list):
        return f"docker inspect: {first_line(err) or 'its output is not a JSON list'}"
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
                found.append(Container(name, status, source, "mount"))
        config = item.get("Config") if isinstance(item.get("Config"), dict) else {}
        labels = config.get("Labels") if isinstance(config.get("Labels"), dict) else {}
        workdir = labels.get(COMPOSE_DIR_LABEL)
        if isinstance(workdir, str) and workdir:
            found.append(Container(name, status, workdir, "compose"))
    return found


def container_reason(ops: CleanupOps, path):
    """Why Docker keeps a worktree folder, else None: a container, running or stopped, mounts the folder or a
    path in it, or Docker Compose started it from there. A mount of a folder above it (the main checkout) does
    not count. Without Docker (None) the check is skipped; a Docker that does not answer (a text) keeps every folder."""
    found = ops.containers()
    if found is None:
        return None
    if isinstance(found, str):
        return f"docker did not answer ({found}); start Docker"
    uses = []
    for name, status, where, how in found:
        if not ops.is_inside(where, path):
            continue
        rel = ops.place_in(where, path)
        place = "the folder" if rel == "." else rel
        uses.append(f"container {name} ({status}) mounts {place}" if how == "mount"
                    else f"container {name} ({status}) was started by docker compose from {place}")
    return f"used by docker: {files_text(uses, limit=3)}" if uses else None


def runs(session):
    return session.live and not session.ghost


def belongs(ops: CleanupOps, session, folder, path):
    return session.wtname == folder or ops.is_inside(session.cwd, path)


def live_in(ops: CleanupOps, folder, path):
    """A live session of the folder, else None."""
    return next((s for s in ops.sessions() if runs(s) and belongs(ops, s, folder, path)), None)


def in_use(ops: CleanupOps, folder, path):
    """(why, session id) when a live session, a lock or a process keeps a worktree folder, else (None, None). It reads all
    three now. Only Claude Code's own lock for a session that has ended does not count; the lock also shows a session of
    another account, which `claude agents` does not list."""
    ops.forget_reads()
    if live := live_in(ops, folder, path):
        return "still running", live.sid
    lock = ops.lock_of(path)
    if lock is not None:
        m = re.match(rf"claude session {re.escape(folder)} \(pid (\d+)\b", lock)
        if not m:
            return f"locked ({lock or 'no reason'})", None
        if ops.pid_alive(int(m.group(1))):
            return f"still running (pid {m.group(1)} holds its lock)", None
    for pid, command, cwd in ops.processes() or []:
        if ops.is_inside(cwd, path):
            return f"process {pid} ({command}) uses it", None
    return None, None


# ------------------------------------------------- one session, one folder, one branch

def no_such_session(answer: Answer):
    """True when `claude rm` failed only because the CLI has no such session: the row is already gone."""
    return answer.code != 0 and bool(re.search(r"No job matching", f"{answer.err}\n{answer.out}"))


def rm_session(task, context: CleanupContext, ops: CleanupOps, s, heads, merged=True):
    """`claude rm` of one session row, which also deletes the worktree of the session that owns it. None when the row is
    gone, else what the CLI said. It refuses commits that no remote holds; they are discarded only when nothing is lost with
    them (lossless), or when a branch other than the folder's own holds them."""
    answer = ops.remove_session(s.sid)
    if answer.code == 0 or no_such_session(answer):
        ops.say("removed", f"session {s.sid} worktree {s.wtname}"
                + (" (the CLI no longer had the session)" if answer.code else ""), session=s.sid)
        return None
    said = f"claude rm said: {first_line((answer.err + chr(10) + answer.out).strip())}"
    m = re.search(r"--discard-unpushed\s+([0-9A-Za-z]+)@(\S+)", f"{answer.err}\n{answer.out}")
    if not m:
        return said
    commit = ops.commit_of(m.group(1))
    if commit and lossless(task, context, ops, s.wtname or "", commit, heads, merged):
        why = "which is merged" if merged else "the Head of a worker result"
    elif commit and (holder := held_by_branch(ops, commit, but=f"worktree-{s.wtname}")):
        why = f"which branch {holder} holds"
    else:
        return f"claude rm would lose commit {m.group(1)[:7]}, which is not merged"
    again = ops.remove_session(s.sid, discard=f"{m.group(1)}@{m.group(2)}")
    if again.code != 0:
        return f"claude rm said: {first_line(again.err or again.out)}"
    ops.say("removed", f"session {s.sid} worktree {s.wtname} (discarded {m.group(1)}, {why})", session=s.sid)
    return None


def remove_folder(task, context: CleanupContext, ops: CleanupOps, folder, rows, heads, merged=True):
    """Remove one worktree folder of a task with the session rows that name it (`rows`, in the order of their `claude rm`).
    Returns (None, None), or (why it stays, session id). First what a removal would lose: a live session, a container's
    mount, a change, an ignored file that may be data, a HEAD or a branch tip that nothing else holds, and before the merge a
    lock or a process. After a merge `claude rm` ends the session's own processes. Then `claude rm` of each row. A folder
    that is still there (no session of this account owns it, or the CLI refused) goes with a plain `git worktree remove`."""
    path = ops.folder_path(folder)
    if not ops.is_registered(path):
        return "not a registered git worktree; inspect it and remove it yourself if you do not need it", None
    if live := live_in(ops, folder, path):
        return "still running", live.sid
    if why := container_reason(ops, path):
        return why, None
    why, ignored = ops.folder_state(path)
    if why:
        return why, None
    head = ops.folder_head(path)
    if not head:
        return "cannot read its HEAD commit", None
    holder = None
    if not lossless(task, context, ops, folder, head, heads, merged):
        if not merged:
            return f"HEAD {head[:7]} is not the Head: of a worker result of the task", None
        holder = held_by_branch(ops, head)
        if not holder:
            return f"{not_merged_reason(task, context, ops, head)}, and no branch holds it", None
    branch = f"worktree-{folder}"  # `claude rm` may delete it with the folder
    tip = ops.commit_of(f"refs/heads/{branch}")
    if (tip and tip != head and not lossless(task, context, ops, folder, tip, heads, merged)
            and not held_by_branch(ops, tip, but=branch)):
        return f"commit {tip[:7]} of branch {branch} is not merged, and no other branch holds it", None
    if not merged:  # the sessions of a judged attempt are stopped, so a lock or a process here belongs to somebody else
        why, sid = in_use(ops, folder, path)
        if why:
            return why, sid
    if is_verifier_folder(folder):  # run.py's base worktree inside the folder goes first
        ops.drop_folder_base(path)
    mine = [s for s in rows if s.sid and belongs(ops, s, folder, path)]
    refused = [s for s in mine if rm_session(task, context, ops, s, heads, merged)]
    if ops.folder_exists(path):
        why, sid = in_use(ops, folder, path)
        why = why or ops.remove_worktree(path)
        if why:
            return why, sid
        extra = f" (ignored files removed: {files_count(ignored)})" if ignored else ""
        at = (f"at {head[:7]}, which branch {holder} holds" if holder else f"at {head[:7]}, the Head of a worker result"
              if head in heads and is_verifier_folder(folder) else f"merged at {head[:7]}")
        ops.say("removed", f"worktree {folder} ({at}){extra}")
        drop_branch(task, context, ops, folder, heads, merged)
    ops.forget_reads()
    for s in refused:  # the folder it was refused for is gone
        if said := rm_session(task, context, ops, s, heads, merged):
            ops.say("kept", f"{folder}: {said}", session=s.sid)
    return None, None


def files_count(paths):
    return f"{len(paths)}: {', '.join(paths[:5])}{', ...' if len(paths) > 5 else ''}"


def drop_branch(task, context: CleanupContext, ops: CleanupOps, folder, heads, merged):
    """Delete the branch of a removed folder when nothing is lost with its tip; else one `kept` line."""
    branch = f"worktree-{folder}"
    tip = ops.commit_of(f"refs/heads/{branch}")
    if not tip:
        return
    if not lossless(task, context, ops, folder, tip, heads, merged):
        ops.say("kept", f"{branch}: branch stays, commit {tip[:7]} is not merged")
        return
    answer = ops.delete_branch(branch)
    if answer.code != 0:
        ops.say("kept", f"{branch}: branch stays, git said: {first_line(answer.err or answer.out)}")


def drop_verifier_folders(task, context: CleanupContext, ops: CleanupOps, keep: Collection[str] = ()):
    """Remove the task's verifier folders once their verdict is recorded (close, the next attempt, a round, its cancel,
    abandon), each at the Head: of a worker or STOPPED row, with their sessions and branches (remove_folder, before the merge).
    Any other folder stays with one `kept` line. `keep` names folders a session will still use. Returns the removed folders."""
    folders = [f for f in ops.folders() if is_verifier_folder(f) and f not in keep]
    if not folders or not context.remove_worktrees:
        return []
    ops.forget_reads()
    heads, removed = recorded_heads(ops.rows(), ops), []
    for folder in folders:
        why, sid = remove_folder(task, context, ops, folder, ops.own_sessions(), heads, merged=False)
        if why:
            ops.say("kept", f"{folder}: {why}", session=sid)
        else:
            removed.append(folder)
    return removed


# ------------------------------------------------- scratch and proof in the run directory

def scratch_names(names: Iterable[str], tid: int | None = None):
    """Those of `names` that run.py gives a scratch folder: verify-<id>-<n>[-<k>], of the task `tid` when given."""
    return [n for n in names if (m := VERIFY_WT.match(n)) and (tid is None or int(m.group(1)) == tid)]


def proof_names(names: Iterable[str], tid: int):
    """Those of `names` that are proof folders of the task: task-<id>-<attempt>."""
    return [n for n in names if re.fullmatch(rf"task-{tid}-\d+", n)]


def base_folder(folder, session, tid, wt_dir, scratch_root):
    """Where the verifier's base checkout lives: <run dir>/scratch/<session>/base for a verifier in the task worktree,
    else <worktree folder>/.agentic-team-scratch/base."""
    if folder == f"task-{tid}":
        return f"{scratch_root}/{session}/base"
    return f"{wt_dir}/{folder}/{SCRATCH_DIR}/base"


def files_to_archive(files: Iterable[ScratchFile]):
    """The paths of the small report files to keep, shallowest first, within SCRATCH_KEEP_FILE each and SCRATCH_KEEP_TOTAL
    in all."""
    found = sorted((f.path.count("/"), f.path, f.size) for f in files
                   if f.path.lower().endswith(SCRATCH_KEEP_SUFFIXES) and f.regular and f.size < SCRATCH_KEEP_FILE)
    total, kept = 0, []
    for _, path, size in found:
        if total + size > SCRATCH_KEEP_TOTAL:
            continue
        total += size
        kept.append(path)
    return kept


def remove_scratch(ops: ScratchOps, name, quiet=False):
    """Keep the small files of one scratch folder, then delete the folder: one `removed` line, or one `kept` line with the
    reason (none when `quiet`). A file error never leaves it. Returns the bytes freed."""
    try:
        size = ops.scratch_size(name)
        ops.drop_scratch_base(name)  # before the archive: a base checkout is a whole tree
        kept = ops.archive_scratch(name)
        ops.delete_scratch(name)
    except OSError as exc:
        if not quiet:
            ops.say("kept", f"scratch {name}: {exc.strerror or exc}")
        return 0
    ops.say("removed", f"scratch {name} ({human_bytes(size)}; {kept} small files kept in archive/scratch/{name})")
    return size


def drop_scratch(context: CleanupContext, ops: CleanupOps, folder_gone=True, quiet=False):
    """Remove the scratch folders of a task's in-task verifiers (the verify seat `task`: <run dir>/scratch/<session>),
    after the task's worktree is removed (`folder_gone`: it no longer exists), or at an abandon, where no session runs.
    Not with merge.remove_worktrees = false, and never while a session of the task runs. `quiet` (a `record` sweep) says
    nothing about a folder that stays."""
    if not context.remove_worktrees:
        return
    if folder_gone and ops.has_task_folder():
        return
    names = ops.scratch_folders()
    if not names:
        return
    ops.forget_sessions()
    if any(runs(s) for s in ops.own_sessions()):
        for name in names if not quiet else ():
            ops.say("kept", f"scratch {name}: a session of the task still runs")
        return
    for name in names:
        remove_scratch(ops, name, quiet)


def drop_proof(context: CleanupContext, ops: CleanupOps, folder_gone=True):
    """Remove the proof folders of a task (<run dir>/proof/task-<id>-<attempt>, see proof_folder) with its worktrees, or at an
    abandon (`folder_gone` False): the files of `Proof:` have no use once the task is closed. Not with merge.remove_worktrees =
    false, not while the task's worktree still exists, never while a session of the task runs, and silent: the folder holds no
    run state."""
    if not context.remove_worktrees:
        return
    if folder_gone and ops.has_task_folder():
        return
    names = ops.proof_folders()
    if not names:
        return
    ops.forget_sessions()
    if any(runs(s) for s in ops.own_sessions()):
        return
    ops.remove_proof(names)


# ------------------------------------------------- the cleanup of a merged task

def sweep_due(age):
    """True when `record` tries the folders of merged tasks again, `age` seconds after it last did (None: never)."""
    return age is None or not 0 <= age < SWEEP_SECONDS


def removal_order(task, rows):
    """The task's session rows newest first, with its first worker session last. Claude Code locks a worktree for the first
    session that used it, even after it stopped: `claude rm` of a later session removes only its row, and `claude rm` of the
    first one removes the folder."""
    entries = recorded_sessions(task)
    order = [e["id"] for e in entries if e.get("id")]
    first = next((e["id"] for e in entries if e.get("kind") == "task" and e.get("id")), None)
    return sorted(rows, key=lambda s: (s.sid == first, -order.index(s.sid) if s.sid in order else -len(order)))


def cleanup(task, context: CleanupContext, ops: CleanupOps, sweep=False):
    """Remove the sessions and worktrees of a merged task, each folder with remove_folder. Never forces.

    `sweep` is `record` coming back to a task that merged earlier: it prints a folder's `kept` line only when the reason
    differs from the last one stored in the task's `cleanup_kept` meta."""
    tid, meta = task["id"], task.get("meta") or {}
    if meta.get("abandoned"):
        return
    if not context.remove_worktrees:
        if not sweep:  # said once, at the merge
            for folder in ops.folder_names():
                ops.say("kept", f"{folder}: merge.remove_worktrees is false")
        return
    ops.drop_mailbox()  # the mailbox state goes with the worktree and the sessions; the message rows stay
    rows, folders = ops.own_sessions(), ops.folders()
    if rows or folders:
        before = meta.get("cleanup_kept") if isinstance(meta.get("cleanup_kept"), dict) else {}
        after = {}  # folder -> why it was kept this time

        def note(folder, detail, sid=None):
            after[folder] = detail
            if not (sweep and before.get(folder) == detail):
                ops.say("kept", f"{folder}: {detail}", f"run.py merged {tid}, once that is settled", session=sid)

        rows = removal_order(task, rows)
        heads = recorded_heads(ops.rows(), ops) if folders else set()
        for folder in folders:
            why, sid = remove_folder(task, context, ops, folder, rows, heads)
            if why:
                note(folder, why, sid)
        paths = [ops.folder_path(f) for f in folders]
        for s in rows:  # the rows whose folder was gone already
            if s.wtname in folders or any(ops.is_inside(s.cwd, p) for p in paths):
                continue
            if runs(s):
                note(s.wtname, "still running", s.sid)
            elif said := rm_session(task, context, ops, s, heads):
                note(s.wtname, said, s.sid)
        if after != before:
            ops.write({"cleanup_kept": after})
    drop_scratch(context, ops, quiet=sweep)
    drop_proof(context, ops)
