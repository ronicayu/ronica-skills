"""The rules that end an attempt of one task, outside a merge: whether an escalation may stop it and how it stops, what `abandon` and
`drop` record and clean up, and which scratch folders `cleanup` removes. A rule reaches git, claude, Taskgraph and the files only
through its `ops` argument.

The TLA+ model checked the order of the acts (model/NOTES.md): the WIP is committed before the STOPPED row names its Head, and
the merge gate goes before the `abandoned` write."""
from dataclasses import dataclass
from typing import Any, Protocol

from delivery_rules import Thread
from host import first_line
from launch_rules import refuse_round
from lifecycle import (ABANDON_MODES, CLOSED, CLOSING, MAX_ATTEMPTS, Refused, VERIFY_WT, awaiting, human_bytes, idle_kept,
                       is_worker_result, lost_verifier, merge_gate, meta_arg, next_phase, recorded_sessions, revision_of,
                       stop_reason, stopped_next, stored_phase, task_branch, task_phase, task_rows, unmerged, verdict_of,
                       wanted_attempt)
from mailrows import message_rows


@dataclass(frozen=True)
class EndContext:
    pr_mode: bool
    root: str  # of the repository


class AttemptOps(Protocol):
    """What the rules ask about one task and its attempt, and do to them."""
    def rows(self) -> list[dict]: ...
    def sessions(self, kind: str | None = None, attempt: int | None = None) -> list: ...
    def idle_and_filed(self, attempt: int, rows: list[dict], session: Any) -> bool: ...
    def pending_verifier(self, rows: list[dict]) -> dict | None: ...
    def restore_lost_sessions(self) -> None: ...
    def now(self) -> str: ...
    # its worktree
    def worktree(self) -> str: ...
    def has_worktree(self) -> bool: ...
    def worktree_registered(self) -> bool: ...
    def current_branch(self, required: bool) -> str: ...
    def changed_files(self) -> str: ...
    def commit_wip(self, message: str) -> None: ...
    def current_head(self) -> str: ...
    def ignore_reports(self) -> None: ...
    def ignore_scratch(self) -> None: ...
    # its sessions, rows and meta
    def stop_kept(self, attempt: int | None, why: str) -> None: ...
    def stop_session(self, sid: str, check: bool = True) -> None: ...
    def record_row(self, session: Any, attempt: int | None) -> None: ...
    def forget_sessions(self) -> None: ...
    def add_result(self, attempt: int | None, status: str, body: str) -> None: ...
    def carry_thread(self, attempt: int | None) -> None: ...
    def transition(self, event: str, unset: tuple = (), **meta: Any) -> None: ...
    def edit_args(self, args: list[str], unset: tuple[str, ...]) -> None: ...
    def edit_meta(self, meta: dict[str, Any]) -> None: ...
    def drop_task(self, why: str) -> None: ...
    # what it leaves
    def withdraw_hold(self, why: str) -> None: ...
    def clear_gate(self) -> None: ...
    def cost(self, outcome: str) -> tuple[Any, Any]: ...
    def drop_mailbox(self) -> None: ...
    def drop_verifier_folders(self) -> list[str]: ...
    def drop_scratch(self) -> None: ...
    def drop_proof(self) -> None: ...
    def drop_ci_refs(self) -> None: ...
    def task_folders(self) -> list[str]: ...
    def request_label(self, number: int) -> str: ...
    def orphan_note(self) -> tuple[str, str] | None: ...
    def say(self, event: str, detail: str, next: str | None = None, attempt: int | None = None, session: str | None = None) -> None: ...


class SweepOps(Protocol):
    def forget_sessions(self) -> None: ...
    def scratch_folders(self) -> list[str]: ...
    def known_tasks(self) -> set[int]: ...
    def folder_stats(self, name: str) -> tuple[int, float] | None: ...
    def read_task(self, tid: int) -> dict: ...
    def sessions_of(self, tid: int) -> list: ...
    def clock(self) -> float: ...
    def remove_scratch(self, tid: int, name: str) -> int: ...
    def say(self, event: str, detail: str, task: int | None = None) -> None: ...


# ------------------------------------------------- stopped by an escalation

def wip_problem(tid, ops: AttemptOps):
    """Why the WIP of the task worktree cannot be committed, or None. A Head line over a dirty tree would be a lie
    (the model's PausedWipCommitted), so the escalation refuses before it changes anything."""
    folder = f".claude/worktrees/task-{tid}"
    if not ops.has_worktree():
        return f"its worktree {folder} is gone"
    if not ops.worktree_registered():
        return f"{folder} is a plain folder, not a git worktree"
    on = ops.current_branch(required=False)
    if on != task_branch(tid):
        return f"its worktree is on {on or 'a detached HEAD'}, not {task_branch(tid)}"
    return None


def escalation_check(part, ops: AttemptOps):
    """Refuse an escalation in front of this stage task, or say what it needs: None when the task has not started; else
    {"attempt", "row", "was"}, where `row` is True when a worker result is the newest row and the attempt must be stopped."""
    tid, meta = part["id"], part.get("meta") or {}
    sid = meta.get("stage")
    if meta.get("stage_state") == "skipped":
        raise Refused(f"stage {sid} (#{tid}) was skipped; there is nothing to put a stage in front of")
    if meta.get("abandoned"):
        raise Refused(f"stage {sid} (#{tid}) was abandoned; run.py stage <instance> replace {sid} puts a new task in its place first")
    if part["status"] == "done" or meta.get("merged_at") or task_phase(part) in CLOSED:
        raise Refused(f"stage {sid} (#{tid}) is merged or waits for its merge: it ran without the new stage, and a stage is never "
                      "put in front of work that already ran")
    attempt = wanted_attempt(part)
    if attempt is None and part["status"] == "open":
        return None
    ops.restore_lost_sessions()
    refuse_round(part)
    rows = ops.rows()
    judged = [v for v in (verdict_of(r) for r in task_rows(rows, attempt, "verify")) if v]
    if meta.get("verdict") in CLOSING or (judged and judged[-1] in CLOSING):
        raise Refused(f"stage {sid} (#{tid}) has a passing verdict ({meta.get('verdict') or judged[-1]}): the work passed verify, and an "
                      f"escalation would throw it away; run.py close {tid}")
    for s in ops.sessions():
        if s.live and not (idle_kept(s, rows, attempt) or ops.idle_and_filed(attempt, rows, s)):
            raise Refused(f"#{tid} has a busy session {s.describe()}: a stage is not put in front of a session whose turn is not "
                          "over; wait for its report (run.py record)")
    lost = lost_verifier(ops.sessions("verify", attempt), rows, attempt, revision_of(part))
    pending = ops.pending_verifier(rows) or {}
    if lost or pending:
        name = lost.label if lost else pending.get("name") or pending.get("worktree")
        raise Refused(f"#{tid}: verifier {name} has filed no row yet, and stopping it would lose its verdict: wait for it, or "
                      "run.py record (it salvages a verdict from the report file)")
    latest = task_rows(rows, attempt)
    if not latest:
        raise Refused(f"#{tid} attempt {attempt} has no result yet: wait for the worker's report (run.py record)")
    if not is_worker_result(latest[-1]):
        if attempt >= MAX_ATTEMPTS and not (latest[-1]["status"] == "STOPPED" and stop_reason(latest[-1]) in ("pause", "escalated")):
            # no worker report to stop, so no `escalated` row to exempt the next launch: it would pass the cap and the stage would be stuck
            raise Refused(f"#{tid}: attempt {attempt} has already failed and is the last the cap allows ({MAX_ATTEMPTS}); a launch after "
                          f"the escalation would be refused, and `launch --attempt {attempt + 1}` would run without the new stage. The Manager "
                          f"takes the path that works: run.py abandon {tid} superseded --why \"<one line>\", then run.py stage <instance> replace "
                          f"{sid}, then run.py stage <instance> escalate <type> --before {sid} --why \"<one line>\" (it asks no one)")
        return {"attempt": attempt, "row": False, "was": stored_phase(part)}  # stopped or died already: nothing to stop
    phase = stored_phase(part)
    if phase not in ("reported", "verifying", "verdict_failed"):
        raise Refused(f"#{tid} reads as phase {phase or 'none'}, not reported, verifying or verdict_failed: run.py record settles it first")
    if problem := wip_problem(tid, ops):
        raise Refused(f"#{tid}: {problem}, so its WIP cannot be committed; fix that first")
    return {"attempt": attempt, "row": True, "was": phase}


def stop_for_escalation(part, check, ops: AttemptOps):
    """The attempt of an in-flight part ends: stop its idle sessions (kept for a revision too), commit the WIP, and file one
    STOPPED row with the Head and `Reason: escalated`, in that order. The phase goes to `stopped`, except after a failed
    verdict, which `derive_phase` reads first."""
    tid, attempt = part["id"], check["attempt"]
    ops.stop_kept(attempt, "the stage is escalated: no revision can follow once an upstream is added")
    ops.forget_sessions()
    for s in ops.sessions():
        if s.live:
            ops.stop_session(s.sid, check=False)
            ops.record_row(s, attempt)
    ops.forget_sessions()
    ops.ignore_reports()
    ops.ignore_scratch()
    changed = ops.changed_files()
    if changed:
        ops.commit_wip(f"WIP task {tid} attempt {attempt}: stopped by escalation")
    head = ops.current_head()
    branch = ops.current_branch(required=True) or "None"
    workers = ops.sessions("task", attempt)
    named = [e["id"] for e in recorded_sessions(part) if e.get("kind") == "task" and e.get("attempt") == attempt and e.get("id")]
    sid = workers[-1].sid if workers else named[-1] if named else "none"
    body = (f"Session: {sid}\nWorktree: {ops.worktree()}\nBranch: {branch}\nHead: {head}\nStopped: {ops.now()}\nReason: escalated\n"
            f"Files: {changed or 'None'}")
    ops.add_result(attempt, "STOPPED", body)
    ops.carry_thread(attempt)
    if check["was"] in ("reported", "verifying"):
        ops.transition("escalated")
    ops.say("stopped", "escalated: " + (f"WIP committed {head} on {branch}" if changed else f"worktree clean at {head} on {branch}"),
            stopped_next(tid, attempt, {"body": body}, task=part), attempt=attempt, session=sid)


# ------------------------------------------------- abandon and drop

def end_attempt(task, mode, why, ctx: EndContext, ops: AttemptOps, outcome="abandoned"):
    """Stop the live sessions of an in-progress task, record the attempt as abandoned with `mode` and `why` and the `cost` of the
    task (`outcome`: abandoned or dropped; an earlier one stays), and clean up what
    the task left (mailbox, verifier folders, scratch, proof, ci refs, merge gate). Returns the words that the abandon and drop
    lines share: (attempt, what the line says about the kept worktrees and the open request)."""
    phase = next_phase(task, "abandon")  # before any session stops
    meta, attempt, closed = task.get("meta") or {}, wanted_attempt(task), unmerged(task)
    ops.withdraw_hold("the attempt was abandoned")
    for s in ops.sessions("task"):
        if s.live:
            ops.stop_session(s.sid)
            ops.add_result(attempt, "ABANDONED", f"Session: {s.sid}\nWorktree: {s.worktree(ctx.root)}\nAbandoned: {mode}\nWhy: {why}")
    for s in ops.sessions("verify"):  # a verifier gets no row, only its session recorded
        if s.live:
            ops.record_row(s, attempt)
            ops.stop_session(s.sid)
    ops.stop_kept(attempt, "the task is abandoned")
    rows = ops.rows() if attempt is not None else []
    if message_rows(rows):
        if not task_rows(rows, attempt) and Thread(rows, task, attempt).holds():
            # a parked asker (or a session whose row is gone) holds an open thread and has no live process: abandon ends
            # the attempt as stop does, so that `launch --attempt` is not refused for an ask nobody can answer
            ops.add_result(attempt, "ABANDONED", f"Worktree: {ops.worktree()}\nAbandoned: {mode}\nWhy: {why}")
        ops.carry_thread(attempt)
    if closed or merge_gate(task):  # first: a crash before the abandoned write leaves a waiting task, and record gates it again
        ops.clear_gate()
    ops.forget_sessions()
    cost, sessions = (None, None) if meta.get("cost") else ops.cost(outcome)
    ops.edit_args([meta_arg("abandoned", mode), meta_arg("abandoned_why", why), meta_arg("phase", phase),
                   *([meta_arg("cost", cost)] if cost else [])], ())
    if sessions:
        ops.edit_meta({"sessions": sessions})
    ops.drop_mailbox()
    removed = set(ops.drop_verifier_folders())
    ops.drop_scratch()
    ops.drop_proof()
    ops.drop_ci_refs()
    names = ({s.wtname for s in ops.sessions()} | set(ops.task_folders())) - removed
    request = ""
    if ctx.pr_mode and meta.get("pr"):
        request = (f"; request {ops.request_label(int(meta['pr']))} stays open" + (" and record no longer follows it" if closed else "")
                   + ", close it on the host by hand")
    elif closed:  # it was closed and waited for its merge
        request = f"; branch {task_branch(task['id'])} at {str(meta['verdict_ref'])[:7]} is not merged and stays"
    return attempt, (f"worktrees kept: {', '.join(sorted(names)) or 'none'}; "
                     "list them in the report for the operator to remove" + request)


def abandon_why(why, mode):
    why = (why or "").strip()
    if not why:
        raise Refused(f"abandon needs --why \"<one line: what happened and why the task is dropped>\" besides the reason code "
                      f"{mode}; the codes are {', '.join(ABANDON_MODES)}")
    return why


def refuse_merged(task):
    if task_phase(task) == "merged":
        raise Refused(f"#{task['id']} is merged and not yet done; run.py record finishes it")


def abandon(task, mode, why, ctx: EndContext, ops: AttemptOps):
    tid = task["id"]
    if task["status"] != "in_progress":
        raise Refused(f"#{tid} is not in progress" + (f"; run.py drop {tid} --why \"<one line>\" retires a task that will not be done"
                                                      if task["status"] == "open" else ""))
    refuse_merged(task)
    ops.restore_lost_sessions()
    attempt, kept = end_attempt(task, mode, why, ctx, ops)
    ops.say("abandoned", f"({mode}: {why}): {kept}", attempt=attempt)
    if note := ops.orphan_note():
        ops.say("stage-orphaned", *note)


def drop_why(why):
    why = (why or "").strip()
    if not why:
        raise Refused("drop needs --why \"<one line: why the task will not be done>\"")
    return why


def needed_by_others(tid, error):
    """Taskgraph's own refusal to drop a task that others depend on, as run.py says it; None for any other error."""
    if f"#{tid} is needed by" not in error:
        return None
    return error.split("tg apply failed:", 1)[-1].strip().removeprefix("error:").strip()


def refuse_drop(task):
    tid, meta, parent = task["id"], task.get("meta") or {}, task.get("parent")
    if task["status"] == "done":
        raise Refused(f"#{tid} is done; tg reopen {tid} first if it must be dropped")
    refuse_merged(task)
    if meta.get("stage") and parent is not None:
        raise Refused(f"#{tid} is stage {meta['stage']} of workflow instance #{parent}; a stage cannot be dropped alone: "
                      f"re-plan the instance (run.py stage {parent} replace {meta['stage']}, or "
                      f"run.py stage {parent} cancel --why \"<one line>\")")
    if task["type"] == "milestone" or task.get("parts"):
        raise Refused(f"#{tid} is a {'milestone' if task['type'] == 'milestone' else 'summary'}: its status is derived, so it cannot be dropped")


def drop(task, why, ctx: EndContext, ops: AttemptOps):
    """Taskgraph's own check of the dependents comes first: a refusal leaves every session running."""
    tid = task["id"]
    if task["status"] == "dropped":
        meta = task.get("meta") or {}
        if not any(s.live for s in ops.sessions()) and (meta.get("abandoned") or not meta.get("attempt")):
            raise Refused(f"#{tid} is dropped already; tg reopen {tid} brings it back")
        ops.restore_lost_sessions()  # a drop that stopped before its sessions did: finish it
        attempt, kept = end_attempt(task, "operator", why, ctx, ops, "dropped")
        ops.say("dropped", f"({why}): {kept}", attempt=attempt)
        return
    refuse_drop(task)
    started = task["status"] == "in_progress"
    if started:
        ops.restore_lost_sessions()
    ops.drop_task(why)
    detail, attempt = f"({why})", None
    if started:
        attempt, kept = end_attempt(task, "operator", why, ctx, ops, "dropped")
        detail += f": {kept}"
    ops.say("dropped", detail, attempt=attempt)


# ------------------------------------------------- cleanup

ENDED = ("done", "abandoned", "dropped")  # the scratch states whose folder goes


def scratch_state(tid, known, ops: SweepOps):
    """(state, why) of the task behind a scratch folder. `known` is the set of task ids of Taskgraph. The state is
    `running` (a session runs, or the task is in progress and not closed), `done`, `dropped`, `abandoned`, `waiting` (closed, waits
    for its merge), `unknown` (Taskgraph has no such task) or `failed` (the `tg show` of the task failed; `why` says how)."""
    if tid not in known:
        return "unknown", None
    try:
        task = ops.read_task(tid)
    except Refused as exc:
        return "failed", first_line(str(exc))
    if any(s.live and not s.ghost for s in ops.sessions_of(tid)):
        return "running", None
    if (task.get("meta") or {}).get("abandoned"):
        return "abandoned", None
    if task["status"] == "done" or task_phase(task) == "merged":
        return "done", None
    if task["status"] == "dropped":
        return "dropped", None
    return ("waiting" if awaiting(task) else "running"), None


def cleanup_scratch(scratch, older_than, apply, ops: SweepOps):
    """List, or with --apply remove, the scratch folders of in-task verifiers under <run dir>/scratch whose task is done
    or abandoned, or that nothing changed in for --older-than days (the newest file or folder time in the tree) when no
    session of their task runs and the task is not in progress. Keeps the small files like remove_scratch. Never touches a task
    that runs; ignores merge.remove_worktrees, because the operator asked."""
    if not scratch:
        raise Refused("cleanup needs --scratch: the only thing it cleans")
    if older_than is not None and older_than < 0:
        raise Refused("--older-than takes a number of days, 0 or more")
    ops.forget_sessions()
    names = ops.scratch_folders()
    known = ops.known_tasks() if names else set()
    found = removed = 0
    for name in names:
        folder = VERIFY_WT.match(name)
        assert folder is not None
        tid = int(folder.group(1))
        stats = ops.folder_stats(name)
        if stats is None:  # gone since the listing
            continue
        size, newest = stats
        state, why = scratch_state(tid, known, ops)
        old = older_than is not None and ops.clock() - newest >= older_than * 86400
        label = f"{name} ({human_bytes(size)})"
        if state == "failed":
            ops.say("scratch", f"{label}: kept, tg failed: {why}", task=tid)
        elif state == "running":
            ops.say("scratch", f"{label}: kept, task running", task=tid)
        elif state in ENDED or old:
            found += size
            if apply:
                removed += ops.remove_scratch(tid, name)
            else:
                because = state if state in ENDED else f"older than {older_than:g} days, task {state}"
                ops.say("scratch", f"{label}: would remove ({because})", task=tid)
        else:
            ops.say("scratch", f"{label}: kept, task {state}", task=tid)
    ops.say("scratch", f"{human_bytes(removed)} removed" if apply else
            f"{human_bytes(found)} would be removed; rerun with --apply to remove them")
