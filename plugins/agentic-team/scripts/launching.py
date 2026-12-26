"""`launch` and `adopt`, and what a launch that stopped halfway settles to."""

import os
import re
import sys
import time

import launch_marks as lmarks
import launch_rules as lrules
from attempts import (landed_in_batch, premise_gate, refuse_closed, refuse_unmerged_deps, refuse_unready, ROUND_KINDS,
                      verify_kind, waiting_for)
from briefing import asks_cap, proof_folder, render, worker_settings, write_brief, write_ctx
from cleanup import drop_verifier_folders
from config import ConfigError, resolve_model
from delivery import carry_thread
from delivery_rules import Thread
from lifecycle import held_hold, hold_of, next_phase, recorded_sessions, Refused, task_branch, task_rows, wanted_attempt
from mailfiles import clear_report, ignore_reports, ignore_scratch, report_path
from pulls import restack
from roles import choose, load_role, role_size_warning
from runtime import request_branch, task_worktree
from sessions import (check_cap, claude_line, idle_and_filed, own_sessions, plugin_field, record_row, restore_lost_sessions,
                      session_entry, start_session, started_or_cleaned, stop_kept, stop_session)
from standing_orders import current_orders, sync_orders, withdraw_question
from task_facts import commit_stopped, verify_mode
from worktrees import (add_worktree, commit_of, detached_or_wrong, drift_warning, registered_worktrees, remove_worktree,
                       worktree_locks)


def launch_context(run):
    merge = run.config["merge"]
    return lrules.LaunchContext(run.pr_mode, run.json, merge["remote"], merge["base"], run.config["rounds"]["cap"])


def cmd_launch(run, args):
    lrules.launch(args, launch_context(run), LaunchShell(run, args.id, args=args))


def mark_launching(run, task, event, entry, keep=(), unset=(), **extra):
    lmarks.mark_launching(LaunchShell(run, task["id"], task), event, entry, keep, unset, **extra)


def settle_launch(run, task):
    return lmarks.settle_launch(task, LaunchShell(run, task["id"], task))


def settle_locked(run, tid, fresh=False):
    """settle_launch for one task whose lock is held, and its write sent, so that the command reads the settled task."""
    try:
        task = run.show(tid, fresh=fresh)
    except Refused:
        run.board.load()
        if int(tid) in run.board.full or int(tid) in run.board.slim:
            raise
        return  # there is no such task: the command refuses it in its own order and words
    if fresh:
        run.fresh.add(int(tid))  # the command's own read of it does not ask the store again
    if (task.get("meta") or {}).get("launching") is None:
        return
    run.settled = settle_launch(run, task)
    run.board.expire([tid])
    run._sessions = None


def rerun_of(run, event, tid, args):
    return lmarks.rerun_of(run.settled, event, args, LaunchShell(run, tid))


def cmd_adopt(run, args):
    """Bring a finished branch that was started outside run.py under the Manager. Launches nothing."""
    tid, branch = args.id, args.branch
    task = run.show(tid)
    meta = task.get("meta") or {}
    if task["type"] != "task":
        raise Refused(f'#{tid} is a {task["type"]}, not a task')
    if task["derived_status"] == "done":
        raise Refused(f"#{tid} is done")
    if task["status"] == "dropped":
        raise Refused(f"#{tid} is dropped; tg reopen {tid} first")
    refuse_closed(run, task)
    lrules.refuse_round(task)
    restore_lost_sessions(run, task)
    current = wanted_attempt(task) or 0
    if meta.get("abandoned"):
        raise Refused(f"#{tid} is abandoned ({meta['abandoned']}); run.py launch {tid} --attempt {current + 1} to try again")
    live = [s for s in own_sessions(run, tid) if s.live]
    if live:
        raise Refused(f"#{tid} has a live session {live[0].describe()}; run run.py record first")
    blockers = waiting_for(run, task)
    if blockers:
        raise Refused(f"#{tid} waits for {' '.join(blockers)}; finish or decide them first")
    verify_mode(run, task)
    chosen = choose(run, task)
    lrules.refuse_past_cap(tid, current + 1, task_rows(run.results_for(tid), current), None)
    if not re.fullmatch(r"[0-9a-f]{7,40}", args.head):
        raise Refused(f"--head {args.head} is not a commit SHA (7 to 40 hex characters)")
    tip = run.git("rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False).stdout.strip()
    if not tip:
        raise Refused(f"branch {branch} not found; fetch it: git fetch {run.config['merge']['remote']} {branch}:{branch}")
    if not tip.startswith(args.head):
        raise Refused(f"branch {branch} is at {tip}, not {args.head}; adopt takes the branch tip")
    head, extra, label = tip, {}, ""
    refuse_unmerged_deps(run, task, head, "adopt a branch built on it")
    if args.pr is not None:
        if not run.pr_mode:
            raise Refused('--pr needs merge.mode = "pr"')
        p = run.host().pr(args.pr)
        label = run.host().label(p.number)
        if p.state != "OPEN":
            raise Refused(f"{label} is {p.state}; adopt takes an open request")
        if p.head != head:
            raise Refused(f"{label} head is {p.head}, not {head}")
        extra = {"pr": p.number, "pr_branch": p.head_branch, "pushed": head}
        if p.base_branch != run.config["merge"]["base"]:
            extra["target"] = p.base_branch
    base = args.base
    if base:
        base = run.git("rev-parse", "--verify", "-q", f"{base}^{{commit}}", check=False).stdout.strip()
    else:
        base = run.git("merge-base", head, run.target_ref(task, extra.get("target")), check=False).stdout.strip()
    if not base:
        raise Refused(f"cannot find a base for {head[:7]}; pass --base <sha>")
    nxt, now, phase = current + 1, run.now(), next_phase(task, "adopt")
    # No session ran, so the entry has no id; it holds the attempt's role, tier and verify kind for later commands.
    sessions = recorded_sessions(task) + [{"kind": "task", "attempt": nxt, "name": "adopted", **plugin_field(), **chosen.stored}]
    with run.board.together():
        if task["status"] == "open":
            run.board.start(tid)
        run.write_meta(task, unset=("verdict", "verdict_ref", "abandoned", "abandoned_why", "cost", "merge_requested"), attempt=nxt, session="adopted",
                       started_at=now, base=base, sessions=sessions, phase=phase, **extra)
    run.add_result(tid, "task", nxt, "manager", "PASS",
                   f"Task: {tid}\nStatus: PASS\nBranch: {branch}\nHead: {head}\nWorktree: None\nRan: not stated (adopted)\n"
                   f"Files: None\nIssues: None\nDeviations: adopted by the Manager at {now}; the work was done outside run.py\n"
                   f"Follow-ups: None\nCheckpoint: {now} \u2014 adopted; next: verify\n")
    run.emit("adopted", tid, nxt, None, f"branch {branch} at {head[:7]}" + (f"; {label}" if label else ""),
             f'run.py verify {tid}, or rerun VERIFY on {branch} and run.py close {tid} --verdict L --ran "..."')


class LaunchShell:
    """What launch_rules asks of the repository, the code host, the sessions, files and Taskgraph, for one task."""

    def __init__(self, run, tid, task=None, args=None):
        self.run, self.tid, self.task, self.args = run, tid, task, args

    def say(self, event, detail, next=None, attempt=None, session=None):
        self.run.emit(event, self.tid, attempt, session, detail, next)

    def orders(self):
        return current_orders(self.run)

    def ignore_session_folders(self):
        ignore_reports(self.run)
        ignore_scratch(self.run)

    def sync_orders(self):
        sync_orders(self.run)

    def read_task(self, fresh=False):
        self.task = self.run.show(self.tid, fresh=fresh)
        return self.task

    def settled(self):
        return self.run.settled

    def restore_lost_sessions(self):
        restore_lost_sessions(self.run, self.task)

    def refuse_closed(self):
        refuse_closed(self.run, self.task)

    def check_verify_mode(self):
        verify_mode(self.run, self.task)

    def choose(self, tier=None, strict=True):
        return choose(self.run, self.task, tier, strict=strict)

    def verify_kind(self, strict=True):
        return verify_kind(self.run, self.task, strict=strict)

    def load_role(self, name, origin):
        return load_role(self.run, name, origin)

    def blockers(self):
        return waiting_for(self.run, self.task)

    def commit_of(self, ref):
        return commit_of(self.run, ref)

    def ref_exists(self, ref):
        return self.run.git("rev-parse", "--verify", "-q", ref, check=False).returncode == 0

    def target_commit(self):
        ref = self.run.target_ref(self.task)
        return self.run.git("rev-parse", "--verify", f"{ref}^{{commit}}").stdout.strip()

    def count_commits(self, base, head):
        return self.run.git("rev-list", "--count", f"{base}..{head}", check=False).stdout.strip()

    def _worktree(self):
        return task_worktree(self.run, self.tid)

    def worktree_there(self):
        return os.path.lexists(self._worktree())

    def worktree_is_folder(self):
        return os.path.isdir(self._worktree())

    def worktree_head(self):
        return self.run.git("rev-parse", "HEAD", cwd=self._worktree(), check=False).stdout.strip()

    def current_head(self):
        return self.run.git("rev-parse", "HEAD", cwd=self._worktree()).stdout.strip()

    def worktree_registered(self):
        return os.path.realpath(self._worktree()) in registered_worktrees(self.run)

    def worktree_branch(self):
        return self.run.git("branch", "--show-current", cwd=self._worktree(), check=False).stdout.strip()

    def off_branch_refusal(self, on):
        return detached_or_wrong(self.run, self._worktree(), f".claude/worktrees/task-{self.tid}", on, task_branch(self.tid))

    def worktree_locked(self):
        return os.path.realpath(self._worktree()) in worktree_locks(self.run)

    def worktree_changes(self):
        return self.run.git("status", "--porcelain", cwd=self._worktree()).stdout.splitlines()

    def request_branch(self):
        return request_branch(self.run, self.task)

    def check_dependencies_merged(self, holds):
        refuse_unmerged_deps(self.run, self.task, holds, "pass --base <its branch>")

    def check_ready(self):
        refuse_unready(self.run, self.task)

    def premise(self, args):
        return premise_gate(self.run, self.task, self.run.results_for(self.tid), args)

    def results(self):
        return self.run.results_for(self.tid)

    def sessions(self):
        return self.run.sessions()

    def forget_sessions(self):
        self.run._sessions = None

    def in_worktree(self, cwd, name):
        return os.path.realpath(cwd) == os.path.realpath(os.path.join(self.run.wt_dir, name))

    def now(self):
        return self.run.now()

    def clock(self):
        return time.time()

    def readonly(self):
        return self.run.readonly

    def plugin_field(self):
        return plugin_field()

    def done_working(self, attempt, rows, session):
        return idle_and_filed(self.run, self.tid, attempt, rows, session)

    def stop_session(self, sid):
        stop_session(self.run, sid, check=False)

    def record_row(self, session, attempt):
        record_row(self.run, self.task, session, attempt)

    def open_ask(self, rows, attempt):
        thread = Thread(rows, self.task, attempt)
        waiting = thread.blocking()
        return (waiting[-1], thread.answer_of(waiting[-1]["id"])) if waiting else None

    def commit_stopped(self, attempt, rows):
        commit_stopped(self.run, self.tid, attempt, rows, [], self.task)

    def phase_after(self, event):
        return next_phase(self.task, event)

    def together(self):
        return self.run.board.together()

    def start_task(self):
        self.run.board.start(self.tid)

    def write(self, meta, unset=()):
        self.run.write_meta(self.task, unset=unset, **meta)

    def edit_meta(self, meta):
        self.run.edit_meta(self.tid, **meta)

    def edit_args(self, args, unset):
        self.run.edit_args(self.tid, args, unset)

    def clear_mark(self):
        self.run.unset_meta(self.task, "launching")

    def flush(self):
        self.run.board.flush()

    def warn_long_role(self, role, attempt):
        role_size_warning(self.run, self.task, role, attempt)

    def asks_cap(self, tier):
        return asks_cap(self.run, self.task, tier)

    def brief(self, attempt, session, base, retry, cap, role, tier=None, view=None):
        return render(self.run, view or self.task, "task", attempt, session, base=base, retry=retry, cap=cap, role=role,
                      tier=tier)

    def check_cap(self, dry):
        check_cap(self.run, dry)

    def tier_model(self, tier):
        try:
            return resolve_model(self.run.config, tier)
        except ConfigError as exc:
            raise Refused(str(exc))

    def show_dry_command(self, attempt, session, model, effort):
        settings = worker_settings(self.run, self.tid, attempt)
        print(claude_line(self.run, f"task-{self.tid}", session, model, effort, settings), file=sys.stderr)

    def show_brief(self, text):
        print(text, end="")

    def commit_all(self, message):
        wt = self._worktree()
        self.run.git("add", "-A", cwd=wt)
        self.run.git("commit", "-q", "-m", message, cwd=wt)
        return self.run.git("rev-parse", "HEAD", cwd=wt).stdout.strip()

    def restack(self, branch, head, then):
        return restack(self.run, self.task, branch, head, then=then)

    def prune_worktrees(self):
        self.run.git("worktree", "prune")

    def reattach_worktree(self):
        out = self.run.git("worktree", "add", "-q", self._worktree(), task_branch(self.tid), check=False)
        return out.returncode == 0, out.stderr.strip() or out.stdout.strip()

    def remove_worktree_by_force(self):
        self.run.git("worktree", "remove", "--force", self._worktree(), check=False)

    def create_worktree(self, base):
        add_worktree(self.run, f"task-{self.tid}", base)

    def remove_unused_worktree(self, base):
        return remove_worktree(self.run, f"task-{self.tid}", base)

    def reset_worktree(self, sha):
        self.run.git("reset", "--keep", sha, cwd=self._worktree())

    def carry_thread(self, attempt):
        carry_thread(self.run, self.task, attempt)

    def stop_kept(self, attempt, why):
        stop_kept(self.run, self.task, attempt, why)

    def drop_verifier_folders(self):
        drop_verifier_folders(self.run, self.task)

    def open_question(self):
        return hold_of(self.task)["decision"] if held_hold(self.task) else None

    def withdraw_question(self, decision, why):
        withdraw_question(self.run, decision, why)

    def spawn_worker(self, task, attempt, session, text, model, effort, cap):
        run, worktree = self.run, f"task-{self.tid}"
        clear_report(report_path(run, worktree, session))
        os.makedirs(proof_folder(run, self.tid, attempt), exist_ok=True)
        path = write_brief(run, f"task-{self.tid}-{attempt}.md", text)
        write_ctx(run, task, attempt, session, cap)
        return path, start_session(run, worktree, session, model, effort, text, worker_settings(run, self.tid, attempt))

    def started_or_cleaned(self, base, exc, created):
        started_or_cleaned(self.run, self.tid, f"task-{self.tid}", base, exc, created)

    def drift_warning(self, ref):
        return drift_warning(self.run, f"task-{self.tid}", ref)

    def session_entry(self, attempt, session, said, model):
        return session_entry(self.run, self.tid, "task", attempt, session, f"task-{self.tid}", said, model)

    def read_request(self, number):
        return self.run.host().pr(number)

    def request_label(self, number):
        return self.run.host().label(number)

    def label_of(self, number):
        return self.run.label(number)

    def landed_in_batch(self, p):
        return landed_in_batch(self.run, self.task, p)

    def round_needed(self, kind, head, p):
        return ROUND_KINDS[kind](self.run, self.task, head, p)
