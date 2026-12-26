"""`record`: what changed since the last one, and the next step of each task."""

import contextlib
import datetime
import json
import mailbox as mbx
import os

import host as codehost
import record_rules as recrules
import request_rules as rrules
from answers import apply_decision_defaults, pickup_decisions
from attempts import (escalation_hint, frozen_checks, landed_in_batch, premise_state, revision_gap, revision_possible,
                      round_carry, ROUND_KINDS, verify_kind)
from briefs import quote
from cleanup import cleanup, sweep_due
from closing import merge_branch, ready_events, stop_live
from decisions import shown_decisions
from delivery import carry_thread, mailbox_events, rowless_session
from delivery_rules import Thread
from effects import PLUGIN_ROOT
from holds import (branch_gate, check_hold, clear_merge_gate, finish_merged, hold_answer, landed_of, mark_merged,
                   request_gate, unclosed_next, verifier_reasons)
from launching import settle_launch
from lifecycle import awaiting, FINISHED, hold_of, ids_text, Refused, stamp_of, TransitionError, unmerged, wanted_attempt
from mailfiles import report_path
from pulls import request_context, RequestShell
from report_rules import check_problems
from reports import ReportShell
from runtime import find_transcript, RECORD_SEEN, request_branch
from sessions import (attempt_file, kept_rows, last_output, live_count, LockBusy, own_sessions, RECORD_LOCK_SECONDS,
                      record_row, restore_sessions, Snapshot, stop_kept, stop_session, task_lock, transition, verifier_over)
from stages import approve_due, orphan_note
from standing_orders import current_orders, sync_orders
from task_facts import ci_evaluate, ci_target, emit_verified, record_context, SalvageShell, VERIFY_SKILL
from textutil import minutes_since, read_lines
from usage import fill_usage, note_manager_session, watch_aliases
from worktrees import commit_of, conflicts_with_target, decision_text, merged_into, same_change, target_name


class RecordShell(SalvageShell):
    """What record_rules asks of the repository, the code host, the sessions and Taskgraph, for one task."""

    # --- output and the task's own state

    def advance(self, event, unset=(), **meta):
        transition(self.run, self.task, event, unset=unset, **meta)

    def keep_hold(self, hold):
        self.run.write_meta(self.task, merge_hold=hold)

    def rows(self):
        return self.snap.rows(self.tid)

    def fresh_rows(self):
        return self.run.results_for(self.tid)

    def revision_gap(self):
        return revision_gap(self.run, self.task)

    def verify_kind(self):
        return verify_kind(self.run, self.task, strict=False)

    def orders(self):
        return current_orders(self.run)

    def waiting_decisions(self):
        """[(id, title)] of the open decisions that the task waits for."""
        titles = {d["id"]: d["title"] for d in self.snap.decisions}
        return [(d, titles.get(d, "")) for d in self.snap.waiting_decisions(self.task)]

    def answered_decisions(self):
        by_id = self.snap.by_id
        return [d for d in self.task.get("depends_on") or []
                if d in by_id and by_id[d]["type"] == "decision" and by_id[d]["status"] == "done"]

    def waiting_on_this(self):
        by_id = self.snap.by_id
        return [b for b in self.task.get("blocks") or [] if b in by_id and by_id[b]["status"] not in FINISHED]

    def decision(self, text):
        return decision_text(text, self.task, self.snap)

    # --- sessions and messages

    def cache_lost(self):
        return self.run.cache_lost(self.task)

    def restore_sessions(self):
        return restore_sessions(self.run, self.task)

    def sessions(self, kind, attempt):
        return own_sessions(self.run, self.tid, kind, attempt)

    def rowless_session(self, attempt):
        return rowless_session(self.run, self.task, attempt)

    def record_row(self, session, attempt):
        record_row(self.run, self.task, session, attempt)

    def stop_session(self, sid, check=True):
        stop_session(self.run, sid, check=check)

    def forget_sessions(self):
        self.run._sessions = None

    def kept_sessions(self, attempt):
        return kept_rows(self.run, self.task, attempt)

    def stop_kept(self, attempt, why, only=None):
        stop_kept(self.run, self.task, attempt, why, only=only)

    def stop_live(self, attempt, branch):
        stop_live(self.run, self.task, attempt, branch)

    def resumed_now(self, attempt):
        return (self.tid, attempt) in self.run.resumed

    def has_transcript(self, session):
        return bool(find_transcript(self.run, self._worktree(), session.sid, session.row)[0])

    def verifier_over(self, session):
        return verifier_over(self.run, session)

    def last_output(self, sid):
        return last_output(self.run, sid)

    def age_minutes(self, stamp):
        return minutes_since(stamp)

    def thread(self, rows, attempt):
        return Thread(rows, self.task, attempt)

    def deliver_messages(self, attempt, thread, deliver_ok):
        return mailbox_events(self.run, self.task, attempt, thread, deliver_ok=deliver_ok)

    def carry_thread(self, attempt):
        carry_thread(self.run, self.task, attempt)

    def unacked_text(self, row, rows):
        return mbx.unacked_text(row, rows)

    # --- reports, checks and verdicts

    def report_path(self, worktree, session):
        return report_path(self.run, worktree, session)

    def read_report(self, path, since=None):
        """The text of a report file, or None when there is none to read or it was written at or before `since`."""
        try:
            if since is not None and os.path.getmtime(path) <= since.timestamp():
                return None
            with open(path, encoding="utf-8") as fh:
                return fh.read()
        except (OSError, UnicodeDecodeError):
            return None

    def frozen_checks(self, attempt):
        return frozen_checks(self.run, self.task, attempt)

    def checked_row(self, attempt):
        try:
            with open(attempt_file(self.run, self.tid, attempt, "checked"), encoding="utf-8") as fh:
                return fh.read().strip()
        except OSError:
            return None

    def mark_checked(self, attempt, row):
        marker = attempt_file(self.run, self.tid, attempt, "checked")
        with contextlib.suppress(OSError):
            os.makedirs(os.path.dirname(marker), exist_ok=True)
            with open(marker, "w", encoding="utf-8") as fh:
                fh.write(str(row))

    def check_problems(self, checks):
        return check_problems(checks, self.run.config["report"]["check_timeout_seconds"], ReportShell(self._worktree()))

    def verifier_reasons(self, head):
        return verifier_reasons(self.run, self.task, head)

    def round_carry(self, head):
        return round_carry(self.run, self.task, head)

    def ci_target(self, rows):
        return ci_target(self.run, self.task, rows)

    def ci_runs(self, branch, head, name):
        return self.run.host().runs(branch, head, name)

    def ci_evaluate(self, rows, attempt, name, head, branch, runs):
        return ci_evaluate(self.run, self.task, rows, attempt, name, head, branch, runs)

    def say_verified(self, attempt, row):
        emit_verified(self.run, self.tid, attempt, row, verify_kind(self.run, self.task, strict=False), self.task)

    def escalation_hint(self, attempt, row):
        escalation_hint(self.run, self.task, attempt, row)

    def unclosed_next(self, verdict, attempt):
        return unclosed_next(self.tid, verdict, attempt, verify_kind(self.run, self.task, strict=False), self.task, self.run)

    def premise_state(self, rows):
        return premise_state(rows, self.task.get("meta") or {})

    def revision_possible(self, rows):
        return revision_possible(self.run, self.task, rows)

    # --- the task's worktree and the repository

    def commit_of(self, ref):
        return commit_of(self.run, ref)

    def fetch_request_branch(self):
        self.run.git("fetch", self.run.config["merge"]["remote"], f"refs/heads/{request_branch(self.run, self.task)}", check=False)

    def same_change(self, old, new, onto):
        return same_change(self.run, self.task, old, new, ref=onto)

    def merged_into(self, commit):
        return merged_into(self.run, self.task, commit)

    def target_name(self):
        return target_name(self.run, self.task)

    def conflicts(self, head):
        return conflicts_with_target(self.run, self.task, head)

    def round_check(self, kind, start, p):
        return ROUND_KINDS[kind](self.run, self.task, start, p)

    # --- the merge

    def read_request(self, number):
        return self.run.host().pr(number)

    def follow_request(self, p):
        rrules.on_request(self.task, p, request_context(self.run), RequestShell(self.run, self.task, self.snap))

    def landed(self, p):
        return landed_of(self.run, self.task, p)

    def landed_in_batch(self, p):
        return landed_in_batch(self.run, self.task, p)

    def hold_answer(self):
        return hold_answer(self.run, hold_of(self.task))

    def check_hold(self, head):
        return check_hold(self.run, self.task, head)

    def branch_gate(self, branch):
        branch_gate(self.run, self.task, branch)

    def request_gate(self, number, url):
        request_gate(self.run, self.task, number, url)

    def clear_gate(self):
        clear_merge_gate(self.run, self.task)

    def merge_branch(self, branch):
        merge_branch(self.run, self.task, branch)

    def mark_merged(self, by, unset=(), landed=None, **extra):
        mark_merged(self.run, self.task, by, unset=unset, landed=landed, **extra)

    def finish_merged(self):
        finish_merged(self.run, self.task)

    def cleanup(self, sweep=False):
        cleanup(self.run, self.task, sweep=sweep)


def record_task(run, snap, task, unmanaged):
    """record's part for one task in progress (record_rules.record_task)."""
    recrules.record_task(task, record_context(run), RecordShell(run, task, snap), unmanaged)


def record_closed(run, snap, task):
    """record's part for a task closed by run.py: done, or in progress while it waits for its merge."""
    recrules.record_closed(task, record_context(run), RecordShell(run, task, snap))


def merged_while_sent_back(run, task):
    return recrules.held_back_in_flight(task) and recrules.merged_while_sent_back(task, record_context(run), RecordShell(run, task))


def host_guard(run, task, fn, *args):
    """Run one task's part of the drain. A code host failure, or an event the transition table has no row for, is that
    task's line, not the drain's end; record still exits 1."""
    try:
        fn(*args)
    except Refused:
        raise
    except codehost.HostError as exc:
        run.host_failed = True
        run.emit("host-error", task["id"], None, None, str(exc), "fix it and run.py record")
    except TransitionError as exc:
        run.host_failed = True
        tid = task["id"]
        run.emit("transition-error", tid, wanted_attempt(task), None, str(exc),
                 f"check #{tid}; if its phase is wrong, tg edit {tid} --meta phase=<the right phase> and run.py record, "
                 "else report the bug in run.py")


def record_or_merged(run, snap, task, unmanaged):
    if not merged_while_sent_back(run, task):
        record_task(run, snap, task, unmanaged)


def record_lock(run, stack, task):
    """Take the task's lock for record. False, with a locked event, when another run.py holds it past the wait: record
    skips the task this time and drains the others."""
    try:
        stack.enter_context(task_lock(run, task["id"], mbx.lock_seconds(RECORD_LOCK_SECONDS)))
        return True
    except Refused:
        run.emit("locked", task["id"], None, None, "held by another run.py; record skips it this time", "run.py record again")
        return False


def settle_milestones(run):
    """`tg settle`: store the derived status of milestones and summaries, one event for each change of this project (a
    change in another project that the settle made is not this project's line). A failure is one `warn` line; it never
    stops record."""
    try:
        run.board.flush()
        settled = run.board.settle()
        run.board.flush()
        items = settled.value["items"]
    except Refused as exc:
        run.emit("warn", None, None, None, f"{exc}; milestones are not settled (Taskgraph 1.23.0 or later has tg settle)")
        return
    for item in items:
        if item.get("project") != run.project:
            continue
        if item["action"] == "done":
            run.emit("milestone-done", item["id"], None, None, f'{item["type"]} "{item["title"]}" is done: {item.get("reason") or "its work is done"}')
        else:
            run.emit("milestone-reopened", item["id"], None, None, f'{item["type"]} "{item["title"]}" has open work again')
        if item.get("warning"):
            run.emit("warn", item["id"], None, None, item["warning"])


def write_record_seen(run, seen):
    """Note, for each task `record` read, the ids of the result rows it saw: `wait` takes them as its baseline, so a row
    filed after this read is reported at once. One temp file and a rename, so `wait` never reads half a file."""
    path = os.path.join(run.run_dir, RECORD_SEEN)
    temp = f"{path}.{os.getpid()}.tmp"
    try:
        os.makedirs(run.run_dir, exist_ok=True)
        with open(temp, "w", encoding="utf-8") as fh:
            json.dump({str(tid): ids for tid, ids in seen.items()}, fh)
        os.replace(temp, path)
    except OSError:
        pass  # `wait` then takes the rows it finds at its start


def read_record_seen(run):
    """{task id: set of result row ids} from the last `record`, or {} when the file is missing or not valid."""
    try:
        with open(os.path.join(run.run_dir, RECORD_SEEN), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    found = {}
    for key, ids in (data.items() if isinstance(data, dict) else ()):
        if key.isdigit() and isinstance(ids, list):
            found[int(key)] = {i for i in ids if isinstance(i, int)}
    return found


UNMANAGED_NEXT = "run.py adopt <id> --branch <b> --head <sha> [--pr <n>] for work to bring under run.py; the others can stay"


def settle_marked(run, snap):
    """record's first step: settle_launch for every task with a `launching` mark, open ones included. Returns (True when
    a task changed, the ids of the tasks record leaves alone: a launch is running, or its mark stays)."""
    changed, held = False, set()
    for task in sorted(snap.by_id.values(), key=lambda t: t["id"]):
        if task["status"] == "done" or (task.get("meta") or {}).get("launching") is None:  # a close settles first
            continue
        tid = task["id"]
        try:
            with task_lock(run, tid, mbx.lock_seconds(RECORD_LOCK_SECONDS)):
                node = run.show(tid)
                if (node.get("meta") or {}).get("launching") is not None:
                    settled = []
                    host_guard(run, node, lambda: settled.append(settle_launch(run, node)))
                    if not settled:  # it failed, and the task may still be marked
                        held.add(tid)
                    changed = True
                    run.board.expire([tid])
        except LockBusy:
            held.add(tid)
            run.emit("launching", tid, None, None, "another command holds this task; record leaves it alone",
                     "run.py record again")
        except Refused as exc:
            held.add(tid)
            run.emit("launching", tid, None, None, str(exc), "run.py record again")
    run._sessions = None
    return changed, held


def cmd_record(run, args):
    snap = Snapshot(run)
    note_manager_session(run)
    watch_aliases(run)
    stored = sync_orders(run)
    changed, held = settle_marked(run, snap)
    if stored or changed:
        snap = Snapshot(run)
    snap.in_progress = [t for t in snap.in_progress if t["id"] not in held]
    snap.closed = [t for t in snap.closed if t["id"] not in held]
    snap.ready = [t for t in snap.ready if t["id"] not in held]
    unmanaged = []
    seen = {}  # task id -> ids of the result rows this record read, for `wait`
    for task in sorted(snap.in_progress, key=lambda t: t["id"]):
        with contextlib.ExitStack() as stack:
            if not record_lock(run, stack, task):
                continue
            # What this command read before the lock may be old: an operator's stop, close, resume, steer or ack can have
            # come since. Read this task's node and rows again, and the session rows, so that no DIED, stuck or salvage
            # decision rests on a row from before the lock; a task that is no longer in progress is skipped.
            node = run.show(task["id"])
            if node["status"] != "in_progress" or awaiting(node):
                continue
            task["meta"] = node.get("meta") or {}
            snap.results[task["id"]] = run.results_for(task["id"])
            run._sessions = None
            host_guard(run, task, record_or_merged, run, snap, task, unmanaged)
            seen[task["id"]] = [r["id"] for r in run.results_for(task["id"])]  # after the rows record filed itself
    write_record_seen(run, seen)
    run.sweep = sweep_due(run)
    if unmanaged:
        run.emit("unmanaged", None, None, None, ids_text(unmanaged), UNMANAGED_NEXT)
    for task in snap.closed:
        if task["status"] == "done" and not unmerged(task):  # merged, or nothing to merge: at most the backfill and the sweep
            host_guard(run, task, record_closed, run, snap, task)
            continue
        with contextlib.ExitStack() as stack:
            if not record_lock(run, stack, task):
                continue
            # As above: a merged, close or abandon may have come since the snapshot. A task it merged or dropped is
            # skipped, so no merge is recorded twice.
            node = run.show(task["id"])
            if not (unmerged(node) or awaiting(node)):
                continue
            task["status"], task["meta"] = node["status"], node.get("meta") or {}
            host_guard(run, task, record_closed, run, snap, task)
    for task in sorted(snap.in_progress + snap.closed, key=lambda t: t["id"]):
        if task["status"] != "done":
            fill_usage(run, task)
    settle_milestones(run)
    approve_due(run, snap)
    answered = apply_decision_defaults(run, snap)
    pickup_decisions(run, snap, answered)
    for task in snap.in_progress:
        if note := orphan_note(run, task):
            run.emit("stage-orphaned", task["id"], None, None, *note)
    if run.marked_done:  # a merge recorded here makes its dependents ready
        snap.ready = [snap.by_id[i] for i in run.ready_ids() if i in snap.by_id]
    for d in sorted(shown_decisions(snap.decisions), key=lambda t: t["id"]):
        if (d.get("meta") or {}).get("needs_replan"):  # pickup_decisions lists it, with its own line
            continue
        blocks = [b for b in d.get("blocks") or [] if b not in snap.by_id or snap.by_id[b]["status"] not in FINISHED]
        run.emit("decision", d["id"], None, None,
                 f'"{d["title"]}" decider {(d.get("meta") or {}).get("decider") or "none"} '
                 f"by {d.get('due') or 'no date'} blocks {ids_text(blocks)}")
    run._sessions = None  # cleanup kept the list it read earlier; count live sessions as they are now
    run.emit("slots", None, None, None, f"{live_count(run)}/{run.config['sessions']['max_parallel']} live")
    ready_events(run, snap)
    due_events(run, snap)


LAST_MAINTENANCE = "last-maintenance-verify-skill"  # in the run directory: when the verify-skill interval starts (ISO time, UTC); the first `record` with a skill writes it


def due_events(run, snap):
    """record: `maintenance-due verify-skill` when the project has a verify skill and no task with meta `maintenance=verify-skill`
    is open or was done within `[maintenance] verify_skill_days` (`0` is off). The first drain that finds no clock writes it (the
    interval starts then), so an upgraded project is not told "never" at every drain."""
    now = datetime.datetime.now(datetime.timezone.utc)
    maintenance = run.config["maintenance"]
    if maintenance["verify_skill_days"] and os.path.isfile(os.path.join(run.root, VERIFY_SKILL)):
        mine = [t for t in snap.by_id.values() if (t.get("meta") or {}).get("maintenance") == "verify-skill"
                and not (t.get("meta") or {}).get("abandoned")]
        if any(t["status"] not in FINISHED for t in mine):
            return
        path = os.path.join(run.run_dir, LAST_MAINTENANCE)
        times = [m for t in mine if (m := stamp_of(t.get("done_at")))] + [m for m in [stamp_of(next(iter(read_lines(path)), ""))] if m]
        last = max(times, default=None)
        if last is None:
            os.makedirs(run.run_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(run.now() + "\n")
        elif now - last >= datetime.timedelta(days=maintenance["verify_skill_days"]):
            note = os.path.join(PLUGIN_ROOT, "templates", "maintenance-verify-skill.md")
            run.emit("maintenance-due", None, None, None, f"verify-skill (last {last.date().isoformat()})",
                     f'run.py add "Maintain the project verify skill" --independent "monthly maintenance" --notes-file {quote(note)} '
                     '--meta maintenance=verify-skill role=software-engineer risk=low estimate=2 scope=".claude/skills/verify/" '
                     'verify="the report says clean, changed or blocked, and git diff --stat touches only .claude/skills/verify/"')
