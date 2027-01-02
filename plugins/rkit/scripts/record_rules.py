"""The rules of `record` for one task: its phase, the result rows and sessions of a task in flight, a round, and a closed
task that waits for its merge. A rule reaches the repository, the code host, the sessions, Taskgraph and the output only
through `ops` (RecordOps). run.py gives it a shell that does those things."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, NamedTuple, Protocol

from lifecycle import (BRANCH_LINE, DECISION_CARD, FLIGHT, GAP_FIX, HEAD_ANY, MODEL_LINE, OWNER, PHASES, ROUND_FIELDS,
                       SESSION_LINE, STATUS_LINE, WORKTREE_LINE, awaiting, cancel_next, carried_key, conflict_next, derive_phase,
                       hits_text, hold_of, ids_text, in_round, is_instance, is_sha, is_worker_result, latest_worker, limit_line,
                       lost_verifier, merge_gate, merged_by_of, newest_entry, older_head, one_line_text, parse_report,
                       pinned_hint, quiet_background, recorded_sessions, retry_next, revise_start, revision_of, session_model, stop_reason,
                       stopped_next, stored_phase, stuck_hint, tail_or_none, task_branch, task_phase, task_rows, unmerged,
                       verdict_of, verifier_rows, wanted_attempt, work_filed)
from mailrows import STEER, mailbox_table, message_rows


@dataclass(frozen=True)
class RecordContext:
    """What the rules read from the configuration and the command line."""
    label: Callable[[int], str]  # "PR #12" or "MR !12"
    pr_mode: bool
    root: str  # of the repository
    rounds_cap: int
    round_verify: str  # [rounds] verify
    keep_minutes: float  # [verify] keep_sessions_minutes
    readonly: bool  # `prime`: every write is held back
    dry_run: bool
    sweep: bool  # try the folders of tasks that merged earlier again
    round_kinds: tuple  # the round kinds that can stop being needed


class Thread(Protocol):
    """The message rows of one attempt (delivery_rules.Thread)."""
    def blocking(self) -> list: ...
    def unanswered(self) -> list: ...
    def unacked(self) -> list: ...


class RecordOps(Protocol):
    """What the rules ask of the world and do to it, for one task. A method that returns None is an act."""
    # output and the task's own state
    def say(self, event: str, detail: str, next: str | None = None, attempt: int | None = None, session: str | None = None) -> None: ...
    def transition(self, event: str, unset: tuple = (), **meta: Any) -> None: ...
    def keep_hold(self, hold: dict) -> None: ...
    def file_result(self, kind: str, attempt: int, status: str, body: str, author: str = "manager", key: str | None = None) -> dict: ...
    def rows(self) -> list: ...
    def fresh_rows(self) -> list: ...
    def revision_gap(self) -> tuple | None: ...
    def verify_kind(self) -> str: ...
    def orders(self) -> Any: ...
    def waiting_decisions(self) -> list: ...
    def answered_decisions(self) -> list: ...
    def waiting_on_this(self) -> list: ...
    def decision(self, text: str) -> str: ...
    # sessions and messages
    def cache_lost(self) -> bool: ...
    def restore_sessions(self) -> tuple | None: ...
    def sessions(self, kind: str, attempt: int) -> list: ...
    def rowless_session(self, attempt: int) -> Any: ...
    def record_row(self, session: Any, attempt: int) -> None: ...
    def stop_session(self, sid: str, check: bool = True) -> None: ...
    def forget_sessions(self) -> None: ...
    def kept_sessions(self, attempt: int) -> list: ...
    def stop_kept(self, attempt: int, why: str, only: tuple | None = None) -> None: ...
    def stop_live(self, attempt: int, branch: str) -> None: ...
    def resumed_now(self, attempt: int) -> bool: ...
    def has_transcript(self, session: Any) -> bool: ...
    def verifier_over(self, session: Any) -> bool: ...
    def gone_quiet(self, session: Any) -> bool: ...
    def last_output(self, sid: str) -> list: ...
    def age_minutes(self, stamp: str) -> float: ...
    def thread(self, rows: list, attempt: int) -> Thread: ...
    def deliver_messages(self, attempt: int, thread: Thread, deliver_ok: bool) -> bool: ...
    def carry_thread(self, attempt: int) -> None: ...
    def unacked_text(self, row: dict, rows: list) -> str: ...
    # reports, checks and verdicts
    def report_path(self, worktree: str, session: str) -> str: ...
    def read_report(self, path: str, since: Any = None) -> str | None: ...
    def frozen_checks(self, attempt: int) -> list: ...
    def checked_row(self, attempt: int) -> str | None: ...
    def mark_checked(self, attempt: int, row: int) -> None: ...
    def check_problems(self, checks: list) -> list: ...
    def verifier_reasons(self, head: str | None) -> list: ...
    def round_carry(self, head: str | None) -> str | None: ...
    def ci_target(self, rows: list) -> tuple | None: ...
    def ci_runs(self, branch: str, head: str, name: str) -> list: ...
    def ci_evaluate(self, rows: list, attempt: int, name: str, head: str, branch: str, runs: list) -> list | None: ...
    def say_verified(self, attempt: int, row: dict) -> None: ...
    def escalation_hint(self, attempt: int, row: dict) -> None: ...
    def unclosed_next(self, verdict: str, attempt: int) -> str: ...
    def premise_state(self, rows: list) -> tuple | None: ...
    def revision_possible(self, rows: list) -> tuple: ...
    def say_findings(self, attempt: int, rows: list) -> None: ...
    # the task's worktree and the repository
    def has_worktree(self) -> bool: ...
    def worktree_registered(self) -> bool: ...
    def current_branch(self, required: bool) -> str: ...
    def worktree_head(self) -> str: ...
    def current_head(self) -> str: ...
    def changed_files(self) -> str: ...
    def commit_wip(self, message: str) -> None: ...
    def branch_fix(self, on: str) -> str: ...
    def commit_of(self, ref: str) -> str | None: ...
    def fetch_request_branch(self) -> None: ...
    def same_change(self, old: str, new: str, onto: str) -> tuple: ...
    def merged_into(self, commit: str) -> bool: ...
    def target_name(self) -> str: ...
    def conflicts(self, head: str) -> tuple: ...
    def round_needed(self, kind: str, head: str, p: Any) -> tuple: ...
    # the merge
    def read_request(self, number: int) -> Any: ...
    def follow_request(self, p: Any) -> None: ...
    def landed(self, p: Any) -> tuple | None: ...
    def landed_in_batch(self, p: Any) -> Any: ...
    def hold_answer(self) -> Any: ...
    def check_hold(self, head: str) -> dict | None: ...
    def branch_gate(self, branch: str) -> None: ...
    def request_gate(self, number: int, url: str) -> None: ...
    def clear_gate(self) -> None: ...
    def merge_branch(self, branch: str) -> None: ...
    def mark_merged(self, by: str, unset: tuple = (), landed: tuple | None = None, **extra: Any) -> None: ...
    def finish_merged(self) -> None: ...
    def cleanup(self, sweep: bool = False) -> None: ...


class Waiting(NamedTuple):
    """What the sessions and messages of an attempt with no report leave open."""
    sessions: list  # of the worker
    holds: bool = False  # the worker waits for an answer, or has a message it has not acked
    failed: bool = False
    open_steers: tuple = ()


# ------------------------------------------------------------------ one task in progress

def record_task(task, context, ops, unmanaged):
    """record's part for one task in progress: settle the phase, then the request of a round, then follow the rows, then
    stop the kept sessions that no revision will use. A task with a revision gap (run.revision_gap) gets one line and
    nothing else: no salvage, DIED or other row is filed on rows that this machine cannot read as the revision's."""
    if gap := ops.revision_gap():
        ops.say("revision-gap", f"revision {gap[1]}, but this machine has {gap[2]} `revise` row(s); record takes no action on it",
                GAP_FIX, attempt=gap[0])
        return
    if settle_phase(task, ops) and not awaiting(task):  # the backfill can find a closed 0.18.0 task
        if in_round(task) and record_round(task, context, ops):
            return
        record_in_progress(task, context, ops, unmanaged)
        release_kept(task, context, ops)


def settle_phase(task, ops):
    """True when record may act on the task. A task with no phase gets the derived one (backfill), and an in-flight phase
    follows the result rows. A done task with a flight phase (closed by an older run.py, see stored_phase) is
    re-derived as a backfill. A done task that is merged, or closed with nothing to merge, and has no phase gets none
    written: record has nothing to do for it, and task_phase derives the same phase when it reads it, so the first
    record after an upgrade does not edit every finished task. Where the stored phase and the derived one disagree on
    anything else, record prints phase-mismatch and leaves the task alone: it never picks one. A merged_at on a task
    whose phase still says awaiting_merge is the merge: mark_merged writes both, so only a hand edit splits them."""
    tid, meta = task["id"], task.get("meta") or {}
    kind = ops.verify_kind() if task["status"] == "in_progress" and meta.get("verdict") else None
    stored, derived = stored_phase(task), derive_phase(task, ops.rows(), kind)
    if derived is None or stored == derived:
        return True
    if meta.get("phase") not in PHASES and task["status"] == "done" and derived == "merged":
        return True  # derived when read; a merge gate left open is cleared by record_closed, which writes the phase
    if stored == "verifying" and derived == "reported":
        return True  # a verify that recorded no session, or a CI run not filed yet: the rows cannot show it
    if stored in ("verifying", "stopped") and derived == "verdict_failed":
        return True  # verify --again or stop after a failed verdict: the verdict stays until the next one replaces it
    if stored == "verifying" and derived == "running" and revision_of(task) > 0:
        # a record of 0.23.0 or older, which reads no revise row, settled a revision to verifying from the attempt's verify
        # rows; the revision's own rows move the phase on (its PASS reads reported, which verifying accepts, then verify)
        return True
    if stored is None or (stored in FLIGHT and derived in FLIGHT) or (
            stored == "awaiting_merge" and derived == "merged" and meta.get("merged_at")):
        ops.transition(f"seen_{derived}")
        return True
    fields = ", ".join(f"{k} {meta.get(k) or 'none'}" for k in ("verdict", "verdict_ref", "merged_at", "abandoned"))
    ops.say("phase-mismatch", f"stored phase {stored}, but the fields say {derived} (status {task['status']}, {fields}); record leaves it",
            f"check #{tid}, then tg edit {tid} --meta phase=<the right phase>", attempt=wanted_attempt(task))
    return False


def record_in_progress(task, context, ops, unmanaged):
    """The line of a task in progress, from its sessions and its rows. A task that run.py did not launch is added to
    `unmanaged`; an instance is never launched: its stages are."""
    tid, meta = task["id"], task.get("meta") or {}
    attempt = wanted_attempt(task)
    if meta.get("abandoned") or is_instance(task):
        return
    if attempt is None:
        unmanaged.append(tid)
        return
    if ops.cache_lost():
        why = ops.restore_sessions()
        if why:
            ops.say("sessions-lost", *why, attempt=attempt)
            return
    rows = ops.rows()
    mine = ops.sessions("task", attempt)
    if record_stopped_before_verdict(task, context, ops, attempt, rows, mine):
        return
    waiting = Waiting(mine)
    if message_rows(rows):  # a project that never uses ask, answer or steer skips this
        waiting = follow_thread(task, ops, attempt, rows, mine)
        if waiting is None:
            return
    if ops.resumed_now(attempt):
        waiting = waiting._replace(holds=True)  # this command just resumed the worker: a row that still reads stopped is not a death
    verifiers = ops.sessions("verify", attempt)
    running = [s for s in verifiers if s.live and not ops.verifier_over(s)]
    if running and watch_verifiers(task, context, ops, attempt, rows, running):
        return
    lost = lost_verifier(verifiers, rows, attempt, revision_of(task))
    if lost:
        added = salvage_verifier(task, ops, attempt, lost)
        if added is None:
            report_no_verdict(task, ops, attempt, lost)
            return
        rows = rows + [added]
    ci = ops.ci_target(rows)
    if ci:
        rows = follow_ci(task, ops, attempt, rows, *ci)
        if rows is None:
            return
    if report_verdict(task, ops, attempt, rows):
        return
    results = task_rows(rows, attempt)
    if not results:
        record_silent(task, context, ops, attempt, rows, waiting)
        return
    record_result(task, context, ops, attempt, rows, results[-1], waiting.sessions)


def record_stopped_before_verdict(task, context, ops, attempt, rows, mine):
    """True when a STOPPED row is the whole line: it is read before the verifier and verdict rows."""
    paused = task_rows(rows, attempt)
    if paused and paused[-1]["status"] == "STOPPED" and not HEAD_ANY.search(paused[-1]["body"]):
        commit_stopped(task, context, ops, attempt, rows, mine)  # finish the pause first: launch needs its Head line
        return True
    if paused and paused[-1]["status"] == "STOPPED" and stop_reason(paused[-1]) == "escalated":
        # `stage escalate` ended this attempt after its report: a failed verdict is still on the task; the next step is
        # the launch, which waits for the new stage
        ops.say("stopped", f"escalated; head {tail_or_none(HEAD_ANY.search(paused[-1]['body'])) or 'None'}",
                stopped_next(task["id"], attempt, paused[-1], task=task), attempt=attempt)
        return True
    return False


def follow_thread(task, ops, attempt, rows, mine):
    """The messages of the attempt: what it leaves open (Waiting), or None when a delivery ended the attempt."""
    thread = ops.thread(rows, attempt)
    if task_rows(rows, attempt):  # the attempt ended: what is still open goes into the next brief
        table = mailbox_table(task)
        if any(not (table.get(str(r["id"])) or {}).get("carried") for r in thread.blocking() + thread.unanswered() + thread.unacked()):
            ops.carry_thread(attempt)
        return Waiting(mine)
    # A worker that waits on a permission prompt is stuck, not parked: it gets no doorbell and no resume, and the
    # stuck step stops it once.
    prompt = any(s.live and s.waiting for s in mine)
    # A failed session (an account out of credit, say) ends the attempt even while the thread holds: it is never
    # resumed, and the DIED step carries the thread.
    failed = any(s.state == "failed" for s in mine)
    if ops.deliver_messages(attempt, thread, not prompt and not failed):
        ops.transition("died")
        return None
    mine = ops.sessions("task", attempt)  # a delivery may have stopped or resumed the session
    table = mailbox_table(task)
    # With no session row at all, the attempt still holds while its transcript and its worktree exist: `claude rm`
    # removes the row and keeps the conversation, and a resume brings the worker back. Without either it is dead:
    # DIED, carried. (On CLI 2.1.319 `claude rm` refuses a worktree with unpushed commits and keeps the row; with
    # --discard-unpushed the worktree goes too.)
    ghost = None if mine else ops.rowless_session(attempt)
    alive_somewhere = bool(mine) or bool(ghost and ops.has_worktree() and ops.has_transcript(ghost))  # no worktree: nowhere to resume it
    asks = [] if thread.blocking() or not any(s.live and s.turn_over for s in mine) else thread.unanswered()
    if asks and not prompt:  # an ask that does not block, but the turn is over: the worker waits all the same
        ops.say("asking", f"#{asks[0]['id']} does not block, but the worker stopped and waits for the answer", attempt=attempt)
    holds = alive_somewhere and not prompt and not failed and (bool(thread.blocking() or asks) or any(
        (table.get(str(r["id"])) or {}).get("via") in ("pending", "socket") for r in thread.unacked()))
    return Waiting(mine, holds, failed, tuple(r for r in thread.unacked() if r["kind"] == STEER))


def watch_verifiers(task, context, ops, attempt, rows, running):
    """A verifier that still runs, or one stopped with no verdict: report it. True when record waits for one."""
    tid, held = task["id"], False
    for s in running:
        if (s.stuck or s.background) and work_filed(rows, attempt, s):
            # its verdict is filed, so the prompt is for a step after it: stop it, and the verdict stands
            ops.record_row(s, attempt)
            ops.stop_session(s.sid)
            ops.forget_sessions()
            ops.say("stopped-idle", f"verifier {s.describe()} waited on {s.waiting or s.state} with its verdict filed; stopped it",
                    attempt=attempt, session=s.sid)
        elif s.stuck or over_limit(ops, s):
            held = True
            ops.record_row(s, attempt)
            model = session_model(task, s.sid)
            reason, output = file_stuck(context, ops, attempt, "verify", s, "Verifier", model)
            ops.say("stuck", f"stopped verifier {s.sid}; filed verify BLOCKED ({reason})",
                    stuck_hint(s.sid, s.waiting, output, f"run.py verify {tid} --again") + pinned_hint(model), attempt=attempt, session=s.sid)
        else:
            held = True
            event, *line = ("unknown", *quiet_background(s, f"claude stop {s.sid}, then run.py verify {tid} --again")) \
                if s.background and ops.gone_quiet(s) else ("verifying", f"session {s.sid} ({s.name}, {s.status})")
            ops.say(event, *line, attempt=attempt, session=s.sid)
    return held


def salvage_verifier(task, ops, attempt, session):
    """File the report of a verifier that ended without one. Returns the new row, else None. The row is filed by
    the verifier's name: verifier_rows does not count a row by "manager"."""
    report = ops.report_path(session.wtname, session.label)
    found = salvage(ops, task["id"], report, verifier=True, since=revise_start(ops.fresh_rows(), attempt))
    if found is None:
        return None
    ops.record_row(session, attempt)
    added = ops.file_result("verify", attempt, found[0], found[1], author=session.label)
    ops.say("salvaged", f"{found[0]} from {report.rsplit('/', 1)[-1]} (result #{added['id']})", attempt=attempt, session=session.sid)
    if session.live:  # its turn is over; it only holds a slot
        ops.stop_session(session.sid, check=False)
        ops.forget_sessions()
    return added


def report_no_verdict(task, ops, attempt, lost):
    tid = task["id"]
    ops.record_row(lost, attempt)
    ops.say("no-verdict", f"verifier {lost.sid} ({lost.label}, {lost.status}/{lost.state}) filed no result and left no report",
            f"run.py verify {tid} --again; or, with its report in a file, tg result add {tid} --kind verify "
            f"--attempt {attempt} --by {lost.label} --status <STATUS> --body-file <path>", attempt=attempt, session=lost.sid)


def follow_ci(task, ops, attempt, rows, branch, pushed, name):
    """The rows with the verdict of the CI run on the pushed head, or None while there is none to read."""
    runs = ops.ci_runs(branch, pushed, name)
    if not runs:
        ops.say("ci-waiting", f"no run for {pushed[:7]} on {name} yet", f"run.py record later, or run.py verify {task['id']} --again",
                attempt=attempt)
        return None
    return ops.ci_evaluate(rows, attempt, name, pushed, branch, runs)


def report_verdict(task, ops, attempt, rows):
    """True when a verdict, of a row or of the task, is the line."""
    tid, meta = task["id"], task.get("meta") or {}
    verdicts = verifier_rows(rows, attempt)
    # A Manager verdict (close --verdict, an override) outranks older verifier rows. A Manager row with no verdict,
    # the BLOCKED row of a stuck verifier, does not hide a verdict filed before it.
    newest_manager = max((r["id"] for r in task_rows(rows, attempt, "verify")
                          if r.get("author") == "manager" and verdict_of(r)), default=0)
    with_verdict = [r for r in verdicts if verdict_of(r) and r["id"] > newest_manager]
    if with_verdict and (not meta.get("verdict") or verdict_of(with_verdict[-1]) != meta.get("verdict")):
        ops.say_verified(attempt, with_verdict[-1])
        if verdict_of(with_verdict[-1]) == "verify-failed":
            premise_hint(task, ops, attempt, rows)
        return True
    if verdicts and not any(verdict_of(r) for r in verdicts) and not meta.get("verdict"):
        ops.say("verified", f"no Verdict line (result #{verdicts[-1]['id']} by {verdicts[-1]['author']})",
                f"run run.py close {tid} --verdict L", attempt=attempt)
        return True
    if meta.get("verdict"):
        ops.say("unclosed", f"verdict {meta['verdict']}", ops.unclosed_next(meta["verdict"], attempt), attempt=attempt)
        if verdicts:
            ops.escalation_hint(attempt, verdicts[-1])
        if meta["verdict"] == "verify-failed":
            ops.say_findings(attempt, rows)
            premise_hint(task, ops, attempt, rows)
        return True
    return False


def over_limit(ops, s):
    """True when the turn ended at a usage limit while a background command keeps the row busy: nothing wakes it."""
    return s.background and limit_line(ops.last_output(s.sid)) is not None


def record_silent(task, context, ops, attempt, rows, waiting):
    """An attempt with no result: its worker is waiting, stuck, running, unknown or dead."""
    tid, mine = task["id"], waiting.sessions
    if waiting.holds and not any(s.live and s.status == "busy" and not s.stuck and not s.background for s in mine):
        return  # the messages said asked or asking, or one waits for its delivery: the worker is not dead
    stuck = [s for s in mine if s.stuck or over_limit(ops, s)]
    busy = [s for s in mine if s.live and s.status == "busy" and not s.stuck]
    unknown = [s for s in mine if s.unknown]
    again = retry_next(tid, attempt, "stuck", before=f"run.py stop {tid}, then run.py record and ", task=task)
    if stuck:
        record_stuck_worker(task, context, ops, attempt, stuck[0])
    elif busy and all(s.background and ops.gone_quiet(s) for s in busy):
        ops.say("unknown", *quiet_background(busy[0], again), attempt=attempt, session=busy[0].sid)
    elif busy:
        ops.say("running", f"session {busy[0].sid} ({busy[0].name})", attempt=attempt, session=busy[0].sid)
    elif unknown:
        s = unknown[0]
        ops.say("unknown", f"session {s.sid} status={s.status} state={s.state}; not filed as DIED",
                f"claude logs {s.sid}; if it has stopped working, {again}", attempt=attempt, session=s.sid)
    else:
        record_gone(task, context, ops, attempt, rows, waiting)


def record_stuck_worker(task, context, ops, attempt, s):
    tid = task["id"]
    ops.record_row(s, attempt)
    model = session_model(task, s.sid)
    reason, output = file_stuck(context, ops, attempt, "task", s, "Session", model)
    ops.carry_thread(attempt)
    ops.transition("stopped")
    ops.say("stuck", f"stopped {s.sid}; filed BLOCKED ({reason})",
            stuck_hint(s.sid, s.waiting, output, retry_next(tid, attempt, "stuck", task=task)) + pinned_hint(model), attempt=attempt, session=s.sid)


def record_gone(task, context, ops, attempt, rows, waiting):
    """No session of the attempt runs: file the report it left, else DIED."""
    tid, meta = task["id"], task.get("meta") or {}
    order = [e.get("id") for e in recorded_sessions(task)]
    s = (sorted(waiting.sessions, key=lambda x: order.index(x.sid) if x.sid in order else -1)[-1]
         if waiting.sessions else None)
    report = ops.report_path(f"task-{tid}", str(meta.get("session") or f"task-{tid}-{attempt}"))
    found = salvage(ops, tid, report, since=revise_start(rows, attempt))
    if s is not None:  # filed for this attempt, either way
        ops.record_row(s, attempt)
    if found and waiting.open_steers:  # the same rule as `mailbox.py report`: no report while a steer has no ack
        found, left_out = None, f"a report was found, but {ops.unacked_text(waiting.open_steers[0], rows)}"
    elif found and found[0] == "PASS" and (older := older_head(found[1], ops.worktree_head() if ops.has_worktree() else "")):
        found, left_out = None, f"a PASS report was found, but {older}"
    else:
        left_out = ""
    if found:
        file_salvaged(task, context, ops, attempt, found, report, s)
        return
    where = (f"session {s.sid} {s.status}/{s.state}" if s
             else f"no session recorded for attempt {attempt}") + (f"; {left_out}" if left_out else "")
    file_died(task, ops, attempt, where, s, waiting.failed)


def file_salvaged(task, context, ops, attempt, found, report, s):
    added = ops.file_result("task", attempt, found[0], found[1])
    ops.carry_thread(attempt)
    ops.transition("worker_reported")
    ops.say("salvaged", f"{found[0]} from {report.rsplit('/', 1)[-1]} (result #{added['id']})", attempt=attempt,
            session=s.sid if s else None)
    record_arrived(task, context, ops, attempt, added)


def file_died(task, ops, attempt, where, s, failed):
    tid = task["id"]
    ops.file_result("task", attempt, "DIED", f"{where}, no result")
    ops.carry_thread(attempt)
    ops.transition("died")
    way_out = (f"; a failed session may be an account problem: the open thread goes into the next brief, so relaunch "
               f"(run.py launch {tid}) or abandon"
               if failed and not in_round(task) else "")
    ops.say("died", "filed DIED" + (f" ({s.state})" if failed else ""), retry_next(tid, attempt, "died", task=task) + way_out,
            attempt=attempt, session=s.sid if s else None)


def record_result(task, context, ops, attempt, rows, latest, mine):
    """The line of the attempt's newest result."""
    tid = task["id"]
    if latest["status"] == "STOPPED":
        if HEAD_ANY.search(latest["body"]):
            ops.say("stopped", f"head {tail_or_none(HEAD_ANY.search(latest['body'])) or 'None'}",
                    stopped_next(tid, attempt, latest, task=task), attempt=attempt)
        else:
            commit_stopped(task, context, ops, attempt, rows, mine)
    elif latest["status"] == "DIED":
        ops.say("died", "filed earlier", retry_next(tid, attempt, "died", task=task), attempt=attempt)
    else:
        record_arrived(task, context, ops, attempt, latest)


# ------------------------------------------------------------------ reports, stops and stuck sessions


def salvage(ops, tid, report, verifier=False, since=None):
    """(status, report) from the report file of a session that ended without filing it, else None. With `since`, a file
    written before that time does not count: it is of an earlier revision."""
    text = ops.read_report(report, since)
    return None if text is None else parse_report(text, tid, verifier)


def commit_stopped(task, context, ops, attempt, rows, sessions):
    """Phase 2 of a pause: commit the WIP of a stopped worker that has exited. The row it files copies the
    Reason: line of the row that run.py stop filed."""
    tid = task["id"]
    stopped = [r for r in task_rows(rows, attempt) if r["status"] == "STOPPED"]
    why = stop_reason(stopped[-1])
    reason = f"Reason: {why}\n" if why else ""
    if any(s.status in ("busy", "waiting") for s in sessions):
        ops.say("stopping", f"session {sessions[0].sid} has not exited yet", attempt=attempt)
        return
    sid = sessions[0].sid if sessions else (tail_or_none(SESSION_LINE.search(stopped[-1]["body"])) or "none")
    wt = f"{context.root}/.claude/worktrees/task-{tid}"
    nothing = f"Session: {sid}\nWorktree: {wt}\nBranch: None\nHead: None\n{reason}Files: None"
    if not ops.has_worktree():
        ops.file_result("task", attempt, "STOPPED", nothing)
        ops.say("stopped", "worktree missing; nothing to commit", attempt=attempt, session=sid)
        return
    rel = f".claude/worktrees/task-{tid}"
    if not ops.worktree_registered():  # git would find the main checkout from here
        ops.file_result("task", attempt, "STOPPED", nothing)
        ops.say("stopped", f"folder {rel} is a plain folder, not a git worktree; move or delete it yourself; nothing committed",
                stopped_next(tid, attempt, stopped[-1], task=task), attempt=attempt, session=sid)
        return
    on = ops.current_branch(required=False)
    if on != task_branch(tid):  # a commit here would not be on the task branch
        keep_wrong_branch(task, ops, attempt, stopped[-1], sid, wt, on, reason)
        return
    porcelain = ops.changed_files()
    if porcelain:
        ops.commit_wip(f"WIP task {tid} attempt {attempt}: stopped by pause")
    head = ops.current_head()
    branch = ops.current_branch(required=True) or "None"
    ops.file_result("task", attempt, "STOPPED",
                    f"Session: {sid}\nWorktree: {wt}\nBranch: {branch}\nHead: {head}\n{reason}Files: {porcelain or 'None'}")
    ops.say("stopped", f"WIP committed {head} on {branch}" if porcelain else f"worktree clean at {head} on {branch}",
            stopped_next(tid, attempt, stopped[-1], task=task), attempt=attempt, session=sid)


def keep_wrong_branch(task, ops, attempt, stopped, sid, wt, on, reason):
    """A stopped worktree that is not on the task branch: nothing is committed."""
    tid, rel = task["id"], f".claude/worktrees/task-{task['id']}"
    at = ops.worktree_head()
    where = f"on {on}" if on else f"on a detached HEAD at {at[:7]}"
    ops.file_result("task", attempt, "STOPPED", f"Session: {sid}\nWorktree: {wt}\nBranch: {on or 'None'}\nHead: None\n{reason}Files: None")
    fix = f"fix the branch ({ops.branch_fix(on)}), then " if in_round(task) else "fix the branch (launch says how), then "
    ops.say("stopped", f"{rel} is {where}, not {task_branch(tid)}; nothing committed; its uncommitted work stays there",
            stopped_next(tid, attempt, stopped, before=fix, task=task), attempt=attempt, session=sid)


def file_stuck(context, ops, attempt, kind, session, label, model=None):
    """Stop a stuck session and file its BLOCKED row. Returns why it was stuck, for the event, and its last output."""
    reason = session.waiting or f"{session.state}, no prompt"
    waiting_for = json.dumps(session.waiting) if session.waiting else \
        f"no prompt recorded (state {session.state}, status {session.status or 'none'})"
    tail = ops.last_output(session.sid)  # before the stop: the evidence is lost afterwards
    ops.stop_session(session.sid)
    ops.file_result(kind, attempt, "BLOCKED",
                    f"Session: {session.sid}\nWorktree: {session.worktree(context.root)}\n"
                    f"{label} {session.sid} stopped: waiting on {reason}\n"
                    f"Waiting for: {waiting_for}\nModel: {model or 'unknown'}\nLast output:\n"
                    + "\n".join(f"    {line}" for line in tail))
    if limit_line(tail):
        return "usage limit", tail
    if not session.waiting:
        return reason, tail
    return "permission prompt" if "prompt" in str(reason).lower() else f"waiting on {reason}", tail


# ------------------------------------------------------------------ a report that arrived

def record_arrived(task, context, ops, attempt, result):
    tid, status = task["id"], result["status"]
    held = ops.waiting_decisions()
    if held:
        ops.say("gated", f'{status}; waits for decision #{held[0][0]} "{held[0][1]}"', attempt=attempt)
        return
    if status == "BLOCKED" and result.get("author") == "manager":
        body = result.get("body") or ""
        found = tail_or_none(SESSION_LINE.search(body))
        model = tail_or_none(MODEL_LINE.search(body))
        model = None if model == "unknown" else model or (session_model(task, found) if found else None)
        ops.say("stuck", "filed earlier",
                stuck_hint(found or "<sid>", "Waiting for: no prompt recorded" not in body, body.splitlines(),
                           retry_next(tid, attempt, "stuck", task=task)) + pinned_hint(model), attempt=attempt)
        return
    answered = ops.answered_decisions() if status == "BLOCKED" else []
    if answered:
        ops.say("arrived", f"BLOCKED by {result.get('author') or 'unknown'} (result #{result['id']})",
                f"decision #{answered[0]} answered; " + retry_next(tid, attempt, task=task), attempt=attempt)
        return
    skipped = False
    if status == "PASS" and result.get("kind") == "task":
        failed_checks, skipped = recheck_pass(task, context, ops, attempt, result)
        if failed_checks:  # the report checks of a PASS that its worker did not run: the PASS becomes an ISSUES row
            result = failed_checks
            status = result["status"]
    detail = f"{status} by {result.get('author') or 'unknown'} (result #{result['id']})"
    if status == "PASS":
        adopted = WORKTREE_LINE.search(result.get("body") or "")
        detail += "; adopted" if adopted and adopted.group(1).strip() == "None" else ""
        detail += "; report checks not run" if skipped else ""
    ops.say("arrived", detail, arrived_next(task, context, ops, attempt, result), attempt=attempt)
    if is_worker_result(result):
        ops.escalation_hint(attempt, result)
    if status == "ISSUES":
        premise_hint(task, ops, attempt, ops.rows())


def recheck_pass(task, context, ops, attempt, result):
    """record: a worker PASS is checked against the project's [report] checks, so that a worker that left out the
    check-report flags (or never ran it) does not get through. The checks run in the task worktree at the Head of the
    report, under the clean-tree rule of check_problems. A failure files an ISSUES row by the Manager (the row that salvage
    files for a report it recovers: it carries the worker's report with its Status replaced). Each PASS row is checked
    once: its id is kept in the attempt's `checked` file of the inbox folder. Returns (the ISSUES row or None, True when
    a read-only command left due checks out)."""
    checks = [] if in_round(task) else ops.frozen_checks(attempt)
    if ops.checked_row(attempt) == str(result["id"]) or not checks:
        return None, False
    if context.readonly:  # the checks run commands in the worktree: only `record` runs them
        return None, True
    body = result.get("body") or ""
    head = tail_or_none(HEAD_ANY.search(body))
    if any(s.live and s.status == "busy" for s in ops.sessions("task", attempt)):
        return None, False  # the worker still works in the worktree: the checks wait for the next record
    reason = None
    if not ops.has_worktree():
        reason = "the task worktree is gone"
    elif not is_sha(head) or ops.worktree_head() != ops.commit_of(head):
        reason = f"the task worktree is not at the reported Head {str(head)[:7]}"
    if reason:
        ops.say("checks-skipped", f"result #{result['id']}: {reason}, so the report checks did not run", attempt=attempt)
        return None, False
    return run_checks_on(ops, attempt, result, checks, head), False


def run_checks_on(ops, attempt, result, checks, head):
    """Run the report checks of a PASS. Returns the ISSUES row that a failure files, else None."""
    problems = ops.check_problems(checks)
    if not problems:
        ops.mark_checked(attempt, result["id"])
        return None
    text = problems[0].replace("\n", "\n  ")
    filed = STATUS_LINE.sub("Status: ISSUES\nAsked: none: filed by run.py record, not by the worker\n"
                            f"Issues: blocking: record ran the [report] checks at {str(head)[:7]} and refused the PASS: {text}",
                            result.get("body") or "", count=1)
    added = ops.file_result("task", attempt, "ISSUES", filed)
    ops.carry_thread(attempt)
    ops.say("checks-failed", f"result #{result['id']} said PASS, but the report checks fail at {str(head)[:7]}; "
            f"filed ISSUES (result #{added['id']})", attempt=attempt)
    return added


def arrived_next(task, context, ops, attempt, result):
    """The next step after a worker result that arrived (record's `arrived` line, and `prime`): by its status, the verify or close
    step of a PASS, the fix round of ISSUES, the answer or retry of BLOCKED."""
    tid, status, meta = task["id"], result["status"], task.get("meta") or {}
    head = tail_or_none(HEAD_ANY.search(result.get("body") or ""))
    reasons = ops.verifier_reasons(head if status == "PASS" else None)  # before any return: it is how a new model is noticed
    if status == "PASS":
        carried = ops.round_carry(head)
        always = in_round(task) and context.round_verify == "always"  # a round's change goes to a verifier
        return (f"run.py close {tid} (the verdict of {str(meta.get('round_from'))[:7]} carries over: {carried})" if carried
                else f"run.py verify {tid} ({'; '.join(reasons)})" if reasons
                else f"run.py verify {tid}" if always or str(meta.get("verify_mode") or "").startswith("ci:")
                or meta.get("risk") == "high" or ops.verify_kind() != "code"
                or revision_of(task) > 0  # #127: a verifier session judged this attempt; it judges the revision too
                else f"rerun VERIFY in <Worktree:>, then run.py close {tid} --verdict L --ran \"...\"")
    if status == "ISSUES":
        return retry_next(tid, attempt, lead="fix round: ", task=task)
    return (retry_next(tid, attempt, before="answer it and ", task=task) + ', or run.py add "<question>" --type decision '
            f"--meta decider=operator {DECISION_CARD} --blocks {tid}")


def premise_next(task, ops, attempt, rows, step):
    """The command that a premise-hint names, with the flag added: `revise` when a revision is possible, else the fix-round
    `launch` (`step` "closed": the verify-failed verdict is recorded; "retry": a worker ISSUES report; "open": not closed yet)."""
    tid = task["id"]
    flag = ' --premise "<one sentence>"'
    if step == "closed" and ops.revision_possible(rows)[0]:
        return f"run.py revise {tid}{flag}"
    if step == "open":
        return f"run.py close {tid}, then run.py revise {tid}{flag} (run.py launch {tid}{flag} when no revision is possible)"
    return retry_next(tid, attempt, lead="fix round: ", task=task).replace(f"run.py launch {tid}", f"run.py launch {tid}{flag}", 1)


def premise_hint(task, ops, attempt, rows):
    """record: the hint after a task's verified, unclosed or arrived line while a premise-hint is open (run.premise_state)."""
    state = ops.premise_state(rows)
    if state is None:
        return
    step = ("retry" if state[2] == "task" else "closed" if (task.get("meta") or {}).get("verdict") == "verify-failed" else "open")  # as the normal hint of the newest failure
    ops.say("premise-hint", state[1], premise_next(task, ops, attempt, rows, step), attempt=attempt)


def release_kept(task, context, ops):
    """record: stop a kept worker or verifier once keep_sessions_minutes passed since its newest row of the revision, a
    worker at once when its newest report is ISSUES or BLOCKED, and both once the verdict failed and no revision is
    possible."""
    attempt, meta = wanted_attempt(task), task.get("meta") or {}
    if not ops.kept_sessions(attempt):
        return
    rows = ops.fresh_rows()
    newest = latest_worker(rows, attempt)
    if newest and newest["status"] != "PASS":  # a revision follows a verifier's verdict on a PASS, never this report
        ops.stop_kept(attempt, f"no revision follows a worker {newest['status']}", only=("task",))
    if meta.get("verdict") == "verify-failed" and not ops.orders().stop:  # a STOP order pauses; it releases nothing
        ok, why = ops.revision_possible(rows)
        if not ok:
            ops.stop_kept(attempt, f"no revision ({why})")
            return
    keep = context.keep_minutes
    for kind in ("task", "verify"):
        entry = newest_entry(task, kind, attempt)
        # the verifier's newest row may be of an earlier revision: it waits for its resume, and its keep time runs
        own = [r for r in task_rows(rows, attempt, kind, history=kind == "verify")
               if (is_worker_result(r) if kind == "task" else r.get("author") == ((entry or {}).get("name") or ""))]
        if own and ops.age_minutes(own[-1].get("at")) >= keep:
            ops.stop_kept(attempt, f"its row #{own[-1]['id']} is older than {keep} minutes", only=(kind,))


# ------------------------------------------------------------------ rounds

def record_round(task, context, ops):
    """record's part for a task in a round, before its rows: the request the round will push to (pr mode), and whether
    the round's kind still applies. True when the request merged and the merge is recorded."""
    tid, meta = task["id"], task["meta"]
    attempt, kind, start = wanted_attempt(task), meta.get("round"), str(meta["round_from"])
    p = None
    if context.pr_mode and meta.get("pr"):
        p = ops.read_request(int(meta["pr"]))
        label = context.label(p.number)
        if p.state == "MERGED":
            round_merged(task, context, ops, p)
            return True
        if p.state == "CLOSED":
            ops.say("pr-closed", f"{label} closed without a merge during the {kind} round",
                    f"the round goes on, and its close pushes to the closed request: reopen it on the host, or "
                    f"{cancel_next(task)}", attempt=attempt)
            return False
        if p.head != meta.get("pushed"):
            ops.say("pr-changed", f"{label} head is {p.head[:7]}, not the pushed {str(meta.get('pushed'))[:7]}; "
                    "the round's close will be refused",
                    f"the operator decides: reset the branch to {str(meta.get('pushed'))[:7]} and push, or "
                    f"{cancel_next(task)}", attempt=attempt)
            return False
    if str(kind) in context.round_kinds and ops.commit_of(start):
        needed, _, why = ops.round_needed(str(kind), start, p)
        if needed is None:
            ops.say("pr-pending", f"the {kind} round: {why}", "run.py record later", attempt=attempt)
        elif not needed:
            ops.say("round-not-needed", f"the {kind} round is no longer needed: {why}",
                    f"run.py round {tid} --cancel (the verified head {start[:7]} goes back as it is), or let the round finish",
                    attempt=attempt)
    return False


def round_merged(task, context, ops, p):
    """The request of a round merged. The verdict of round_from carries only when the merged head is round_from (the
    head pushed when the round started) or carries the same change; any other head is the operator's merge of a head no
    verdict covers, as the request rules record one. The round's sessions stop, and the task is merged and done."""
    tid, meta = task["id"], task["meta"]
    attempt, kind, start = wanted_attempt(task), meta.get("round"), str(meta["round_from"])
    label = context.label(p.number)
    ops.stop_live(attempt, task_branch(tid))
    if p.head != start and not ops.commit_of(p.head):
        ops.fetch_request_branch()
    carry = p.head == start or bool(ops.commit_of(p.head) and meta.get("round_onto")
                                    and ops.same_change(start, p.head, str(meta["round_onto"]))[0])
    fields = {}
    if carry:
        ops.file_result("verify", attempt, "PASS",
                        f"Verdict: {meta.get('round_verdict')}\nCarried: {start} (the request merged during the {kind} round "
                        f"at {p.head})\nHead: {start}\n", key=carried_key(task, attempt))
        fields = {"verdict": meta.get("round_verdict"), "verdict_ref": start}
    ops.mark_merged("operator", unset=ROUND_FIELDS, landed=ops.landed(p), pushed=p.head, **fields)
    ops.say("merged", f"{label} merged during the {kind} round at {p.merge_commit or 'unknown commit'}; "
            + (f"its head carries the verified change of {start[:7]}: recorded merged_by=operator with that verdict" if carry
               else f"its head {p.head[:7]} is not the verified {start[:7]}: recorded merged_by=operator, with no verdict"),
            attempt=attempt)
    ops.cleanup()


# ------------------------------------------------------------------ a closed task that waits for its merge

def record_closed(task, context, ops):
    """A task closed by run.py: done, or in progress while it waits for its merge."""
    meta = task.get("meta") or {}
    if meta.get("abandoned") or not settle_phase(task, ops):
        return
    if task_phase(task) == "merged" and (task["status"] != "done" or merge_gate(task)):
        # a command stopped between the merge record and `tg done`; the snapshot has the gates Taskgraph holds
        why = "the task was not done; marked it done" if task["status"] != "done" else "its merge gate was open; cleared it"
        ops.finish_merged()
        ops.say("merged", f"recorded {meta.get('merged_at') or 'with nothing to merge'}, but {why}")
        ops.cleanup()
    elif unmerged(task) and not context.dry_run and (answer := sent_back(ops)) and not landed_already(task, context, ops):
        send_back(task, ops, answer)
    elif unmerged(task) and context.pr_mode:
        follow_closed_request(task, ops)
    elif unmerged(task):
        follow_closed_branch(task, context, ops)
    elif meta.get("merged_at") and context.sweep:
        ops.cleanup(sweep=True)


def follow_closed_request(task, ops):
    """pr mode: a closed task follows its request on the code host."""
    tid, meta = task["id"], task["meta"]
    if not meta.get("pr"):
        if not merge_gate(task):  # closed before 0.19.0 had the gate, or a close that stopped before it
            ops.branch_gate(closed_branch(task, ops))
        ops.say("unpublished", f"closed at {str(meta['verdict_ref'])[:7]}, not pushed", f"run.py close {tid}")
        return
    p = ops.read_request(int(meta["pr"]))
    ops.follow_request(p)
    if unmerged(task):  # the request of a gate set earlier, or none yet: write it once
        ops.request_gate(p.number, p.url)


def follow_closed_branch(task, context, ops):
    """Local mode: a closed task waits for the merge of its branch."""
    sha = str(task["meta"]["verdict_ref"])
    if ops.merged_into(sha):
        by = merged_by_of(task, sha)
        ops.mark_merged(by)
        ops.say("merged", f"{sha} is in HEAD; recorded merged_by={by}")
        ops.cleanup()
        return
    branch = closed_branch(task, ops)
    if not merge_gate(task):
        ops.branch_gate(branch)
    clash, _, why = ops.conflicts(sha)
    if clash:
        ops.say("conflict", f"branch {branch} at {sha[:7]}: {why}",
                conflict_next(task, context.rounds_cap, ops.decision(f"Resolve merge of {branch} into {ops.target_name()}")))
        return
    if ops.orders().rules["enabled"] and merge_held_or_approved(task, context, ops, branch, sha):
        return
    ops.say("unmerged", f"branch {branch} at {sha} is ready to merge; blocks {ids_text(ops.waiting_on_this())}")


def merge_held_or_approved(task, context, ops, branch, sha):
    """With the merge rules on: True when a rule holds the change, or the owner's approval merged it now."""
    if ops.check_hold(ops.commit_of(branch) or sha):
        return True
    orders = ops.orders()
    if hold_of(task).get("state") == "approved" and orders.merge and not orders.stop and (context.readonly or not context.dry_run):
        ops.merge_branch(branch)  # the approval is what the merge waited for
        return True
    return False


def closed_branch(task, ops):
    """The branch of a closed task: the Branch: line of its worker's result, else the task branch."""
    worker = latest_worker(ops.rows(), wanted_attempt(task) or 1)
    return (tail_or_none(BRANCH_LINE.search(worker["body"])) if worker else None) or task_branch(task["id"])


def landed_already(task, context, ops):
    """True when the change that waits for its merge is in its target already, or its request is not open any more."""
    meta = task["meta"]
    if context.pr_mode:
        p = ops.read_request(int(meta["pr"])) if meta.get("pr") else None
        return p is not None and (p.state != "OPEN" or ops.landed_in_batch(p) is not None)
    return ops.merged_into(str(meta["verdict_ref"]))


def sent_back(ops):
    """The owner's answer when it sends the held change of this task back, else None."""
    answer = ops.hold_answer() if ops.orders().rules["enabled"] else None
    return answer if answer and answer.choice == "back" else None


def send_back(task, ops, answer):
    """Turn the owner's "send back" into a failed verdict of the same attempt, which `revise` takes to the worker. The hold
    keeps the row it acted on: the next `close` asks again, also about the same diff."""
    attempt, hold = wanted_attempt(task) or 1, hold_of(task)
    why = one_line_text(answer.note or "") or "no reason given"
    body = (f"Verdict: verify-failed\nRan: nothing; the owner's decision #{hold['decision']}\nHead: {hold['head']}\n"
            f"Issues:\n- blocking: the owner sent this change back: {why}\n"
            + "".join(f"- blocking: the merge rule it hit: {h}\n" for h in hold["hits"]))
    earlier = task_rows(ops.fresh_rows(), attempt, "verify")
    if not (earlier and earlier[-1].get("body") == body):
        ops.file_result("verify", attempt, "ISSUES", body, author=OWNER)
    ops.keep_hold({**hold, "state": "back", "sent_back": answer.row})
    ops.transition("send_back", unset=("verdict_ref", "merge_requested"), verdict="verify-failed")
    ops.clear_gate()
    ops.say("held", f"sent back by {answer.by}: {why}; {hits_text(hold['hits'])}", ops.unclosed_next("verify-failed", attempt),
            attempt=attempt)


# ------------------------------------------------------------------ a sent-back change that merged

def held_back_in_flight(task):
    """True for a task whose change the owner sent back and whose attempt works on it."""
    return hold_of(task).get("state") == "back" and task["status"] == "in_progress" and not awaiting(task)


def merged_while_sent_back(task, context, ops):
    """record, for a task that is held_back_in_flight: True when its change merged all the same and the merge is recorded."""
    meta, hold = task.get("meta") or {}, hold_of(task)
    if context.pr_mode and meta.get("pr"):
        p = ops.read_request(int(meta["pr"]))
        if p.state != "MERGED":
            return False
        head, landed, where = p.head, ops.landed(p), f"{context.label(p.number)} merged"
    else:
        head, landed = str(hold.get("head")), None
        if not ops.merged_into(head):
            return False
        where = f"{head} is in HEAD"
    ops.stop_live(wanted_attempt(task), task_branch(task["id"]))
    by = merged_by_of(task, head)
    ops.mark_merged(by, landed=landed)
    ops.say("merged", f"{where}; recorded merged_by={by}")
    ops.cleanup()
    return True
