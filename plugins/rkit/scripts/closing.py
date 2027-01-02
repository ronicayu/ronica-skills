"""`close`, `pr-merge`, `merged`, `stop` and `depcheck`."""

import contextlib
import os
import re

import close_rules as crules
from attempts import (say_findings, readiness, refuse_unless_running, revision_possible, round_carry, unlabelled_failure, verify_kind,
                      worker_for)
from briefing import test_edits
from cleanup import cleanup, drop_verifier_folders
from delivery import carry_thread, rowless_session
from delivery_rules import Thread
from holds import (approved_after_all, branch_gate, close_context, finish_merged, HoldShell, mark_merged, RepoShell,
                   request_merge, unclosed_next, verifier_reasons)
from launching import settle_locked
from lifecycle import awaiting, MAX_ATTEMPTS, next_phase, Refused, task_rows, wanted_attempt
from pulls import foreign_rebase_of, post_verdict, publish
from runtime import request_branch, stop_order
from sessions import (busy_rows, own_sessions, record_row, restore_lost_sessions, Snapshot, stop_kept, stop_session,
                      task_lock, transition, verifier_seat)
from standing_orders import sync_orders
from task_facts import drop_ci_refs, refuse_bad_request_branch, stash_leftovers
from textutil import first_line, read_text
from usage import checks_due, emit_tokens, find_tokens
from worktrees import branch_at, decision_text, diff_output, same_change


def ready_events(run, snap):
    free, waits = snap.ready_tasks()
    for c, d in waits:
        run.emit("waits", c, None, None, f"dependency #{d} not merged")
    launchable = []
    for tid in free:
        if missing := readiness(run, snap.by_id.get(tid) or run.show(tid)):
            run.emit("needs-refine", tid, None, None, "not scoped, missing " + ", ".join(m.split(":")[0] for m in missing),
                     "; ".join(missing))
        else:
            launchable.append(tid)
    run.emit("ready", None, None, None, " ".join(f"#{i}" for i in launchable) or "none")


def stop_live(run, task, attempt, branch):
    """Stop the task's live worker and verifier sessions, of any attempt. A worker gets a STOPPED row with
    Reason: close; a verifier gets no row, only its session recorded (record_row), so that cleanup can remove it.
    A failure is housekeeping: report it and go on."""
    tid = task["id"]
    for s in own_sessions(run, tid):
        if not s.live or s.kind not in ("task", "verify"):
            continue
        if s.kind == "verify":
            record_row(run, task, s, attempt)
        out = stop_session(run, s.sid, check=False)
        if out.returncode != 0:
            run.emit("kept", tid, attempt, s.sid,
                     f"session {s.sid} still live; claude stop said: {first_line(out.stderr or out.stdout)}")
            continue
        if s.kind == "task":
            run.add_result(tid, "task", attempt, "manager", "STOPPED",
                           f"Session: {s.sid}\nWorktree: {s.worktree(run.root)}\nBranch: {branch}\n"
                           f"Stopped: {run.now()}\nReason: close\nFiles: None")
            carry_thread(run, task, attempt)
        run._sessions = None  # the stopped row no longer counts as live
    stop_kept(run, task, attempt, "the verdict is recorded; no revision follows")


class CloseShell(HoldShell):
    """What close_rules asks of the repository, claude, the code host and Taskgraph, for one task."""

    def checkout_dirty(self):
        return bool(self.run.git("status", "--porcelain", check=False).stdout.strip())

    def checkout_branch(self):
        return self.run.git("branch", "--show-current").stdout.strip()

    def checkout_head(self):
        return self.run.git("rev-parse", "HEAD").stdout.strip()

    def merge_into_checkout(self, message, source):
        return self.run.git("merge", "--no-ff", "-m", message, source, check=False).returncode == 0

    def abort_merge(self):
        self.run.git("merge", "--abort", check=False)

    def branch_gate(self, branch):
        branch_gate(self.run, self.task, branch)

    def mark_merge(self, head, by):
        request_merge(self.run, self.task, head, by)

    def mark_merged(self, by):
        mark_merged(self.run, self.task, by)

    def cleanup(self):
        cleanup(self.run, self.task)

    def decision(self, text):
        return decision_text(text, self.task)

    def results(self):
        return self.run.results_for(self.task["id"])

    def restore_sessions(self):
        restore_lost_sessions(self.run, self.task)

    def running_attempt(self):
        return refuse_unless_running(self.run, self.task)

    def worker(self, attempt):
        return worker_for(self.run, self.task["id"], attempt, task=self.task)

    def verify_kind(self, strict=True):
        return verify_kind(self.run, self.task, strict=strict)

    def round_carry(self, head):
        return round_carry(self.run, self.task, head)

    def approved_after_all(self):
        return approved_after_all(self.run, self.task)

    def verifier_reasons(self, head):
        return verifier_reasons(self.run, self.task, head)

    def unlabelled_failure(self, row):
        return unlabelled_failure(row)

    def branch_at(self, attempt, worker, ref):
        return branch_at(self.run, self.task["id"], attempt, worker, ref, self.task)

    def test_edits(self, ref):
        return test_edits(self.run, self.task, ref)

    def same_change(self, old, new):
        return same_change(self.run, self.task, old, new)

    def check_request_branch(self):
        refuse_bad_request_branch(self.run, self.task)

    def verifier_busy(self, attempt, rows):
        return bool(busy_rows(self.run, self.task["id"], "verify", attempt, rows))

    def stash_leftovers(self, attempt):
        stash_leftovers(self.run, self.task, attempt)

    def next_phase(self, event):
        return next_phase(self.task, event)

    def add_result(self, attempt, status, body):
        self.run.add_result(self.task["id"], "verify", attempt, "manager", status, body)

    def count_model_check(self):
        checks_due(self.run, self.task, count=True)

    def listed_session(self, sid):
        return next((s for s in self.run.sessions() if s.sid == sid), None)

    def worker_session(self, attempt):
        own = own_sessions(self.run, self.task["id"], "task", attempt)
        return own[-1] if own else None

    def find_tokens(self, sid, row):
        return find_tokens(self.run, self.task["id"], sid, row)

    def record_tokens(self, value):
        self.run.edit_meta(self.task["id"], tokens=value)

    def report_tokens(self, attempt, sid):
        emit_tokens(self.run, self.task, attempt, sid)

    def unclosed_next(self, level, attempt, kind):
        return unclosed_next(self.task["id"], level, attempt, kind, self.task, self.run)

    def revision_possible(self):
        return revision_possible(self.run, self.task)[0]

    def say_findings(self, attempt):
        say_findings(self.run, self.task, attempt)

    def verifier_seat(self, attempt):
        return verifier_seat(self.run, self.task, attempt)

    def post_verdict(self, attempt, level, ref, kind):
        post_verdict(self.run, self.task, attempt, level, ref, kind)

    def stop_live(self, attempt, branch):
        stop_live(self.run, self.task, attempt, branch)

    def drop_verifier_folders(self, keep=None):
        drop_verifier_folders(self.run, self.task, keep=(os.path.basename(keep),) if keep else ())

    def drop_ci_refs(self):
        drop_ci_refs(self.run, self.task)

    def adds_nothing(self, base, ref):
        count = self.run.git("rev-list", "--count", f"{base}..{ref}", check=False)
        return count.returncode == 0 and count.stdout.strip() == "0"

    def target_ref(self):
        return self.run.target_ref(self.task)

    def finish_merged(self):
        finish_merged(self.run, self.task)

    def publish(self, branch, head):
        return publish(self.run, self.task, branch, head, catch_up=True)

    def report_ready(self):
        ready_events(self.run, Snapshot(self.run, reread=False))


class PrMergeShell(RepoShell):
    """What close_rules.pr_merge asks. The locks of the members' tasks are held on `stack`."""

    def __init__(self, run, stack):
        super().__init__(run)
        self.stack = stack

    def host_merge(self, number, method, head):
        return self.run.host().merge(number, method, head)

    def read_request(self, number):
        return self.run.host().pr(number)

    def tasks(self):
        return self.run.listing(("task",))

    def lock_task(self, tid):
        self.stack.enter_context(task_lock(self.run, tid))

    def settle_launch(self, tid):
        settle_locked(self.run, tid, fresh=True)

    def base_ref(self, branch):
        return self.run.target_ref({}, branch)

    def merge_base(self, first, second):
        return self.run.git("merge-base", first, second).stdout.strip()

    def fetch_branch(self, branch):
        self.run.git("fetch", self.run.config["merge"]["remote"], f"refs/heads/{branch}", check=False)

    def request_branch(self, task):
        return request_branch(self.run, task)

    def foreign_rebase(self, task, sha):
        return foreign_rebase_of(self.run, task, sha)

    def squash(self, onto, sha, message):
        """The commit that `git merge --squash <sha>` and a commit on top of `onto` give, made without a checkout."""
        out = self.run.git("merge-tree", "--write-tree", "--name-only", "--no-messages", onto, sha, check=False)
        tree, *paths = out.stdout.splitlines() or [""]
        if out.returncode:
            return crules.Squash(None, ", ".join(paths[:5]) or first_line(out.stderr))
        made = self.run.git("-c", "user.name=rkit", "-c", "user.email=rkit@localhost",
                            "commit-tree", tree, "-p", onto, "-m", message)
        return crules.Squash(made.stdout.strip(), "")

    def changed_between(self, before, after):
        return diff_output(self.run, before, after, "--name-only").split("\0")[:-1]

    def mark_merge(self, task, head, by, batch=None):
        request_merge(self.run, task, head, by, batch)

    def unmark_merge(self, task):
        self.run.unset_meta(task, "merge_requested")

    def fail(self):
        self.run.exit_code = 1

    def say(self, event, detail, next=None, task=None):
        self.run.emit(event, task, None, None, detail, next)


def merge_branch(run, task, branch):
    crules.merge_branch(task, close_context(run), CloseShell(run, task), branch)


def cmd_close(run, args):
    sync_orders(run)
    task = run.show(args.id)
    options = crules.CloseOptions(args.verdict, args.override_verifier, args.ran, args.ref)
    crules.close(task, close_context(run), CloseShell(run, task), options)


def cmd_pr_merge(run, args):
    with contextlib.ExitStack() as stack:
        crules.pr_merge(close_context(run), PrMergeShell(run, stack), args.number, args.head, args.method, args.member)


def cmd_merged(run, args):
    tid = args.id
    task = run.show(tid)
    meta = task.get("meta") or {}
    if not meta.get("verdict_ref") or not (task["status"] == "done" or awaiting(task)):
        raise Refused(f"#{tid} is not a closed task")
    earlier, was_done, mark = meta.get("merged_at"), task["status"] == "done", meta.get("merge_requested")
    by = "pr-manager" if isinstance(mark, dict) and mark.get("by") == "pr-manager" else args.by
    mark_merged(run, task, by)
    if earlier:
        run.emit("merged", tid, None, None, f"already recorded ({earlier}, {meta.get('merged_by')})"
                 + ("" if was_done else "; marked it done"))
    else:
        run.emit("merged", tid, None, None, f"recorded merged_by={by}")
    cleanup(run, task)
    ready_events(run, Snapshot(run, reread=False))


def cmd_stop(run, args):
    tid = args.id
    task = run.show(tid)
    if awaiting(task):
        raise Refused(f"#{tid} is closed; run.py close {tid} stops its sessions again")
    restore_lost_sessions(run, task)
    attempt = wanted_attempt(task)
    found = own_sessions(run, tid, "task", attempt) if attempt is not None else []
    if attempt is not None and not found and rowless_session(run, task, attempt):
        found = [rowless_session(run, task, attempt)]  # the job is gone; its recorded session stands for it
    live = [s for s in found if s.live]
    if not live:
        # A parked asker whose process is gone, and a failed session, are not live but still hold an open thread: stop
        # accepts them (there is nothing to kill), so that the attempt can end and the thread be carried.
        rows = run.results_for(tid)
        if found and not task_rows(rows, attempt) and Thread(rows, task, attempt).holds():
            live = [found[-1]]
        else:
            raise Refused(f"#{tid} attempt {attempt or 0} has no live session")
    s = live[0]
    # A STOP order makes this a pause, which does not use an attempt. Without one it recovers a session that went
    # quiet or broke, and the attempt counts toward the cap, as DIED does.
    reason = "pause" if stop_order(run) else "recover"
    if s.live:
        stop_session(run, s.sid)
    wt = s.worktree(run.root)
    files = run.git("status", "--porcelain", cwd=wt, check=False).stdout.rstrip("\n") if os.path.isdir(wt) else ""
    branch = (run.git("branch", "--show-current", cwd=wt, check=False).stdout.strip() if os.path.isdir(wt) else "") or "None"
    run.add_result(tid, "task", attempt, "manager", "STOPPED",
                   f"Session: {s.sid}\nWorktree: {wt}\nBranch: {branch}\nStopped: {run.now()}\nReason: {reason}\n"
                   f"Files: {files or 'None'}")
    carry_thread(run, task, attempt)
    transition(run, task, "stopped")
    counts = ("a pause: the attempt does not count" if reason == "pause"
              else f"no STOP order: attempt {attempt} counts toward the cap of {MAX_ATTEMPTS}")
    run.emit("stopped", tid, attempt, s.sid, f"session {s.sid} ({counts}); run.py record commits its WIP once it has exited")


DEPCHECK_VERDICTS = ("ok", "missing", "not-checked")
TRIAGE_TARGETS = ("task", "issue", "dismissed")
TRIAGE_ROW = re.compile(r"(\d+)#(\d+)")


def cmd_depcheck(run, args):
    """Record the verdict of the dependency check before a launch as a `check` row of the attempt that the check is for.
    The Manager runs it after the `rkit:dependency-check` subagent answers; a retro counts these rows against the
    launches."""
    task = run.show(args.id)
    if task["type"] != "task":
        raise Refused(f'#{args.id} is a {task["type"]}, not a task')
    text = read_text(args.body_file)
    attempt = (wanted_attempt(task) or 0) + 1
    row = run.add_result(args.id, "check", attempt, "manager", args.verdict.upper(),
                         f"Check: dependency\nVerdict: {args.verdict}\n\n{text}\n")
    run.emit("depchecked", args.id, attempt, None, f"{args.verdict} (result #{row['id']})",
             f"run.py launch {args.id}" if args.verdict != "missing" else None)
