"""The rules for starting a worker: the gates and the worktree mode of `launch` and `round`, what the start records, and
what a launch mark that was left behind settles to.

A rule reaches the repository, the code host, the sessions, files and Taskgraph only through its `ops` argument. run.py
passes the object that does the work; a test passes one that answers from a script."""
import re
from dataclasses import dataclass
from typing import Any, Protocol

from host import PR, first_line
from launch_marks import SettleOps, attempt_edit, mark_launching, rerun_of
from lifecycle import (HEAD_ANY, HEAD_LINE, MAX_ATTEMPTS, ROUND_FIELDS, Refused, abandon_placeholder, derive_phase,
                       files_text, in_round, is_instance, is_worker_result, meta_arg, recorded_sessions, round_count,
                       stop_reason, stored_choice, stored_phase, task_branch, task_phase, task_rows, unmerged,
                       verdict_of, wanted_attempt)

LAUNCH_CAUSES = ("first", "review-fix", "rebase", "ci-fix", "retry-issues", "retry-stopped", "retry-died", "escalated")
LAUNCH_UNSET = ("verdict", "verdict_ref", "abandoned", "abandoned_why", "revision", "cost", "merge_requested", *ROUND_FIELDS)
KEYWORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")


class Choice:
    """The role, tier and verify kind of a task, and where the tier and the verify kind came from."""

    def __init__(self, role, tier, tier_from, verify_kind, kind_from):
        self.role, self.tier, self.tier_from, self.verify_kind, self.kind_from = role, tier, tier_from, verify_kind, kind_from

    @property
    def stored(self):
        return {"role": self.role.name if self.role else None, "tier": self.tier, "verify_kind": self.verify_kind}

    @property
    def tier_text(self):
        """`tier judgement (role architect)`; a role that did not set the tier is named after it."""
        named = f"; role {self.role.name}" if self.role and self.tier_from != f"role {self.role.name}" else ""
        return f"tier {self.tier} ({self.tier_from}){named}"


@dataclass(frozen=True)
class LaunchContext:
    pr_mode: bool
    json: bool  # the command prints its events as JSON
    remote: str
    merge_base: str  # [merge] base, "" when it is not set
    rounds_cap: int


class LaunchOps(SettleOps, Protocol):
    """What `launch` and `round` need besides."""
    def orders(self) -> Any: ...
    def ignore_session_folders(self) -> None: ...
    def sync_orders(self) -> None: ...
    def read_task(self, fresh: bool = False) -> dict: ...
    def settled(self) -> Any: ...
    def restore_lost_sessions(self) -> None: ...
    def refuse_closed(self) -> None: ...
    def check_verify_mode(self) -> None: ...
    def choose(self, tier: str | None = None, strict: bool = True) -> Choice: ...
    def verify_kind(self, strict: bool = True) -> str: ...
    def load_role(self, name: str, origin: str) -> Any: ...
    def blockers(self) -> list[str]: ...
    def ref_exists(self, ref: str) -> bool: ...
    def target_commit(self) -> str: ...
    def count_commits(self, base: str, head: str) -> str: ...
    def has_worktree(self) -> bool: ...
    def worktree_head(self) -> str: ...
    def current_head(self) -> str: ...
    def worktree_registered(self) -> bool: ...
    def worktree_branch(self) -> str: ...
    def off_branch_refusal(self, on: str) -> str: ...
    def worktree_locked(self) -> bool: ...
    def worktree_changes(self) -> list[str]: ...
    def request_branch(self) -> str: ...
    def check_dependencies_merged(self, holds: str | None) -> None: ...
    def check_ready(self) -> None: ...
    def premise(self, args: Any) -> dict: ...
    def edit_meta(self, meta: dict[str, Any]) -> None: ...
    def plugin_field(self) -> dict: ...
    def idle_and_filed(self, attempt: int, rows: list, session: Any) -> bool: ...
    def stop_session(self, sid: str) -> None: ...
    def record_row(self, session: Any, attempt: int) -> None: ...
    def open_ask(self, rows: list, attempt: int) -> tuple[dict, dict | None] | None: ...
    def commit_stopped(self, attempt: int, rows: list) -> None: ...
    def warn_long_role(self, role: Any, attempt: int) -> None: ...
    def asks_cap(self, tier: str) -> int: ...
    def brief(self, attempt: int, session: str, base: str, retry: bool, cap: int, role: Any, tier: str | None = None,
              view: dict | None = None) -> str: ...
    def check_cap(self, dry: bool) -> None: ...
    def tier_model(self, tier: str) -> dict: ...
    def show_dry_command(self, attempt: int, session: str, model: str, effort: str | None) -> None: ...
    def show_brief(self, text: str) -> None: ...
    def commit_all(self, message: str) -> str: ...
    def restack(self, branch: str, head: str, then: str) -> str: ...
    def prune_worktrees(self) -> None: ...
    def reattach_worktree(self) -> tuple[bool, str]: ...
    def remove_worktree_by_force(self) -> None: ...
    def create_worktree(self, base: str) -> None: ...
    def reset_worktree(self, sha: str) -> None: ...
    def carry_thread(self, attempt: int) -> None: ...
    def stop_kept(self, attempt: int, why: str) -> None: ...
    def drop_verifier_folders(self) -> None: ...
    def open_question(self) -> str | None: ...
    def withdraw_question(self, decision: str, why: str) -> None: ...
    def spawn_worker(self, task: dict, attempt: int, session: str, text: str, model: str, effort: str | None,
                     cap: int) -> tuple[str, str]: ...
    def started_or_cleaned(self, base: str, exc: Exception, created: bool) -> None: ...
    def drift_warning(self, ref: str) -> str: ...
    def session_entry(self, attempt: int, session: str, said: str, model: str) -> tuple[dict | None, str]: ...
    def read_request(self, number: int) -> PR: ...
    def request_label(self, number: int) -> str: ...
    def label_of(self, number: int) -> str: ...
    def landed_in_batch(self, p: PR) -> PR | None: ...
    def round_needed(self, kind: str, head: str, p: PR | None) -> tuple[bool | None, str | None, str]: ...


# ------------------------------------------------------------------ shared by launch and round

def launch_cause(task, rows, current):
    """Why a new attempt starts, from the state of the attempt `current` before it, for the `cause` key of its `sessions`
    entry: first, review-fix (a verifier's verify-failed verdict on a PASS), ci-fix (the same from a CI run), retry-issues
    (the worker reported ISSUES or BLOCKED), retry-stopped, retry-died. None when the state does not say, as after an
    abandon for another reason or a stuck session: the Manager passes --cause then."""
    if not current:
        return "first"
    meta = task.get("meta") or {}
    if meta.get("abandoned"):
        return "retry-died" if meta["abandoned"] == "died" else None
    latest = task_rows(rows, current)
    if not latest:
        return None
    last = latest[-1]
    if last["status"] == "PASS":
        judged = task_rows(rows, current, "verify", history=True)  # the newest verdict of the attempt decides
        if not judged or verdict_of(judged[-1]) != "verify-failed":
            return None
        return "ci-fix" if judged[-1].get("author") == "ci" else "review-fix"
    if last["status"] == "BLOCKED" and last.get("author") == "manager":
        return None
    if last["status"] == "STOPPED" and stop_reason(last) == "escalated":
        return "escalated"
    return {"ISSUES": "retry-issues", "BLOCKED": "retry-issues", "STOPPED": "retry-stopped", "DIED": "retry-died"}.get(last["status"])


def refuse_past_cap(tid, nxt, latest, override):
    """Refuse a launch past MAX_ATTEMPTS without --attempt. Only a pause the operator ordered, and an escalation (`stage
    escalate`, owner decision 4), do not use an attempt: the newest row is STOPPED with Reason: pause or Reason: escalated. The
    row decides, never the `--cause escalated` flag. A recovery stop counts, as DIED does, and so does a STOPPED row with
    no Reason: line."""
    paused = bool(latest) and latest[-1]["status"] == "STOPPED" and stop_reason(latest[-1]) in ("pause", "escalated")
    if not override and nxt > MAX_ATTEMPTS and not paused:
        raise Refused(f"#{tid}: attempt {MAX_ATTEMPTS} has failed; run run.py abandon {tid} "
                      f"{abandon_placeholder()} --why \"<one line>\", or pass --attempt {nxt} to override")


def refuse_round(task):
    """Refuse a command that would start or adopt an attempt of a task in a round: the round is the attempt."""
    if in_round(task):
        raise Refused(f"#{task['id']} is in a {task['meta'].get('round')} round (attempt {wanted_attempt(task)}); "
                      f"run.py round {task['id']} --cancel ends it")


def refuse_bad_keyword(keyword):
    if keyword and not KEYWORD.fullmatch(keyword):
        raise Refused(f"keyword {keyword!r} may hold letters, digits, and hyphens only")


def session_name(tid, attempt, keyword):
    return f"task-{tid}-{attempt}" + (f"-{keyword}" if keyword else "")


def worker_model(args, tier, ops: LaunchOps):
    """(model, effort) of a worker session: --model and --effort, else the tier's."""
    if args.model:
        return args.model, args.effort
    chosen = ops.tier_model(tier)
    if not chosen["model"]:
        raise Refused("tier 'verifier' has no model; use mechanical, implementation, judgement "
                      "or a models.overrides key")
    return chosen["model"], args.effort or chosen["effort"]


def dry_run(ctx: LaunchContext, ops: LaunchOps, attempt, session, model, effort, text):
    """A worker start that writes nothing: the claude command on stderr, the brief on stdout (a dry-run event in --json)."""
    ops.show_dry_command(attempt, session, model, effort)
    if ctx.json:
        ops.say("dry-run", text, attempt=attempt, session=session)
    else:
        ops.show_brief(text)


def refuse_locked_registration(ops: LaunchOps, rel):
    if ops.worktree_locked():  # prune skips a locked registration
        raise Refused(f"{rel} is a stale worktree registration that is locked; run git worktree unlock {rel}, "
                      "then git worktree prune, then rerun")


def reattach_branch(ops: LaunchOps, rel):
    """A worktree folder for the task branch that has none."""
    refuse_locked_registration(ops, rel)
    ops.prune_worktrees()
    ok, why = ops.reattach_worktree()
    if not ok:
        raise Refused(f"git worktree add failed: {why}", 1)


def start_worker(task, ops: LaunchOps, attempt, session, text, model, effort, base, cap, created):
    """Start the worker of an attempt in the task worktree (launch, round): its brief, its context file, `claude --bg`.
    A failed start removes the worktree when this command `created` it and that is safe, then raises. Returns (brief
    path, what claude said, a drift warning or "", the sessions entry, a note on how the session id was found)."""
    try:
        path, said = ops.spawn_worker(task, attempt, session, text, model, effort, cap)
    except Exception as exc:
        ops.started_or_cleaned(base, exc, created)
    drift = ops.drift_warning(base)
    entry, id_note = ops.session_entry(attempt, session, said, model)
    if entry is None:  # no session id is known; the attempt still keeps its role, tier and verify kind
        entry = {"kind": "task", "attempt": attempt, "name": session, "worktree": f"task-{task['id']}", "model": model,
                 **ops.plugin_field()}
    return path, said, drift, entry, id_note


def started_text(said, id_note, drift):
    return ((f"; claude said: {first_line(said)}" if said else "") + (f"; {id_note}" if id_note else "")
            + (f"; {drift}" if drift else ""))


# ------------------------------------------------------------------ launch

def refuse_launch_of(task):
    """Refuse a node that launch never starts."""
    tid = task["id"]
    if task["type"] != "task":
        raise Refused(f'#{tid} is a {task["type"]}, not a task; a decision is answered with '
                      f'tg edit {tid} --notes "<answer>", then tg done {tid}')
    if is_instance(task):
        raise Refused(f"#{tid} is a workflow instance; it is never launched. Launch its stages: tg ls --parent {tid}")
    if task["derived_status"] == "done":
        raise Refused(f"#{tid} is done")
    if task["status"] == "dropped":
        raise Refused(f"#{tid} is dropped; tg reopen {tid} first")


def refuse_launch_now(task, meta, args, ops: LaunchOps):
    """The gates on the task's state. (the choice of role, tier and verify kind; the current attempt, 0 for none)."""
    tid = task["id"]
    ops.refuse_closed()
    refuse_round(task)
    ops.restore_lost_sessions()
    ops.check_verify_mode()
    picked = ops.choose(args.tier)  # the role, tier and verify kind of this attempt; refused for a bad role
    blockers = ops.blockers()
    if blockers:
        raise Refused(f"#{tid} waits for {' '.join(blockers)}; finish or decide them first")
    current = wanted_attempt(task) or 0
    if meta.get("abandoned") and not args.attempt:
        raise Refused(f"#{tid} is abandoned ({meta['abandoned']}); pass --attempt {current + 1} to try again")
    return picked, current


def resolve_base(ref, ctx: LaunchContext, ops: LaunchOps):
    """(sha, target branch or None) for --base: a commit or a branch of this repository."""
    sha = ops.commit_of(ref)
    if sha is None:
        raise Refused(f"--base {ref} is not a commit or branch in this repository; fetch it first")
    for full, branch in ((f"refs/heads/{ref}", ref), (f"refs/remotes/{ref}", ref.split("/", 1)[-1]),
                         (f"refs/remotes/{ctx.remote}/{ref}", ref)):
        if ops.ref_exists(full):
            return sha, branch
    return sha, None


def worktree_at(ops: LaunchOps, retry):
    """(the task's worktree path exists, its HEAD or "")."""
    there = retry and ops.worktree_there()
    head = ops.worktree_head() if there and ops.has_worktree() else ""
    return there, head


def record_unrecorded_start(task, args, phase, ops: LaunchOps):
    """An earlier launch started the session but died before it recorded the start: record it. True when so."""
    tid = task["id"]
    live = [s for s in ops.sessions() if s.task_id == tid and s.kind == "task" and s.live]
    if not (live and task["status"] == "open"):
        return False
    s = live[0]
    if not args.dry_run:
        sessions = recorded_sessions(task)
        if not any(e.get("id") == s.sid for e in sessions):
            sessions.append({"id": s.sid, "kind": "task", "attempt": 1, "name": s.name or s.wtname,
                             "worktree": f"task-{tid}", **ops.plugin_field()})
        with ops.together():
            ops.start_task()
            ops.edit_meta({"session": s.name or s.wtname, "attempt": s.attempt or 1, "started_at": ops.now(),
                           "sessions": sessions, "phase": phase})
    ops.say("repaired", f"live session {s.sid} found for an open task; recorded the start", "run.py record",
            attempt=s.attempt or 1, session=s.sid)
    return True


def stop_idle_sessions(task, args, current, ops: LaunchOps):
    """Refuse while a session of the task is live. A live one whose work is filed is stopped instead. Returns the rows
    of the task."""
    tid = task["id"]
    live = [s for s in ops.sessions() if s.task_id == tid and s.live]
    rows = ops.results()
    if live and current and all(ops.idle_and_filed(current, rows, s) for s in live):
        for s in live:
            if not args.dry_run:
                ops.stop_session(s.sid)
                ops.record_row(s, current)
            ops.say("stopped-idle",
                    f"session {s.describe()} was {f'waiting on {s.waiting}' if s.waiting else 'idle'} "
                    "with its work filed; stopped it" + (" (dry run: not stopped)" if args.dry_run else ""),
                    attempt=current, session=s.sid)
        ops.forget_sessions()
        live = [] if args.dry_run else [s for s in ops.sessions() if s.task_id == tid and s.live]
    if live:
        raise Refused(f"#{tid} has a live session {live[0].describe()}; run run.py record, or run.py stop {tid}")
    return rows


def refuse_open_ask(task, rows, current, ops: LaunchOps):
    """A parked worker waits for its answer, or for the ack of it: a new attempt would end a live conversation."""
    tid = task["id"]
    found = ops.open_ask(rows, current)
    if not found:
        return
    ask, answer = found
    raise Refused(f"#{tid} attempt {current} has an open ask #{ask['id']}: "
                  + (f"its answer #{answer['id']} has no ack yet; run run.py record (it delivers again), or "
                     f"run.py answer {tid} --ask {ask['id']} --supersede ..." if answer else
                     f"run run.py answer {tid} --ask {ask['id']} (--file F, --default or --decision <id>)")
                  + ". If the worker is gone, the resume fails and files DIED, and the launch is free again")


def finish_pause(task, args, current, rows, wt_there, wt_head, ops: LaunchOps):
    """(rows, the task rows of the attempt, the worktree HEAD) after a pause that stopped halfway is finished.

    The pause is not finished while no row has the stopped attempt's Head. record finishes it, but not for every
    phase an older run.py left (0.22.3's close filed such rows after a verdict). No session of the task is live
    here, so launch finishes it the same way record does: commit the WIP, file the Head."""
    tid = task["id"]
    latest = task_rows(rows, current)
    if not (latest and latest[-1]["status"] == "STOPPED" and not HEAD_ANY.search(latest[-1]["body"])):
        return rows, latest, wt_head
    if args.dry_run:
        ops.say("warn", f"attempt {current} is stopped and has no Head yet; launch commits its WIP "
                "and files the Head first (dry run: not done)", attempt=current)
        return rows, latest, wt_head
    ops.commit_stopped(current, rows)
    rows = ops.results()
    latest = task_rows(rows, current)
    wt_head = ops.worktree_head() if wt_there and ops.has_worktree() else ""  # the WIP commit moved it
    if not (latest and HEAD_ANY.search(latest[-1]["body"])):
        raise Refused(f"#{tid} attempt {current} is stopped and its WIP could not be committed; see the "
                      "stopped line above, fix it, then rerun")
    return rows, latest, wt_head


def last_head(rows, ops: LaunchOps, attempt=None):
    """(commit, attempt) of the latest worker or STOPPED result whose Head: is a commit in this repository."""
    for r in reversed(rows):
        if r["kind"] != "task" or not (is_worker_result(r) or r["status"] == "STOPPED"):
            continue
        if attempt is not None and r.get("attempt") != attempt:
            continue
        match = HEAD_LINE.search(r.get("body") or "")
        full = ops.commit_of(match.group(1)) if match else None
        if full:
            return full, r.get("attempt")
    return None


def refuse_plain_folder(ops: LaunchOps, rel):
    if not ops.worktree_registered():
        raise Refused(f"folder {rel} is a plain folder, not a git worktree; move or delete it yourself")


def _continue_mode(task, args, ctx: LaunchContext, rows, current, wt_head, given, ops: LaunchOps):
    tid, branch = task["id"], task_branch(task["id"])
    rel = f".claude/worktrees/task-{tid}"
    refuse_plain_folder(ops, rel)
    on = ops.worktree_branch()
    if on != branch:
        raise Refused(ops.off_branch_refusal(on))
    if not wt_head:
        raise Refused(f"cannot read HEAD of {rel}; check it with git -C {rel} status")
    if given:
        raise Refused(f"#{tid} continues in {rel} at {wt_head[:7]}; --base applies to a first attempt. To restart from "
                      f"{args.base}: git worktree remove -f -f {rel} && git branch -D {branch}, then rerun with --base.")
    reported = last_head(rows, ops, current)
    notes = ([f"worktree HEAD {wt_head[:7]} is not the last report's Head {reported[0][:7]}"]
             if reported and reported[0] != wt_head else [])
    return "continue", wt_head, notes


def _missing_folder_mode(task, args, ctx: LaunchContext, rows, current, given, ops: LaunchOps):
    tid, branch = task["id"], task_branch(task["id"])
    tip = ops.commit_of(f"refs/heads/{branch}")
    reported = last_head(rows, ops)
    if tip:
        if given:
            count = ops.count_commits(given, branch)
            holds_n = f" and holds {count} commit{'s' * (count != '1')} beyond {given[:7]}" if count.isdigit() and count != "0" else ""
            raise Refused(f"#{tid} continues on branch {branch} at {tip[:7]}{holds_n}; --base applies to a first attempt. "
                          f"To restart from {args.base} (the commits on {branch} are lost unless you keep them): "
                          f"git branch -D {branch}, then rerun with --base.")
        return "reattach", tip, []
    if given:
        return "base", given, []
    if reported:
        return "head", reported[0], [f"created at Head {reported[0][:7]} of attempt {reported[1] or current}"]
    raise Refused(f"#{tid} attempt {current} left no worktree, branch or Head in this repository; "
                  "pass --base <sha|branch>"
                  + (f" (in pr mode, --base replaces the pushed branch {ops.request_branch()})" if ctx.pr_mode else ""))


def choose_mode(task, args, ctx: LaunchContext, rows, current, wt_there, wt_head, given, ops: LaunchOps):
    """(mode, base, notes) of the worktree. A first attempt creates it at the base: --base, else the fetched target
    branch (pr) or HEAD (local). A retry continues in it, at its HEAD. `mode` says which, and what a failed start may
    undo: first, continue, reattach, base or head. The base is a full SHA, for the brief, the meta and the worktree
    check."""
    if current < 1:
        mode, base, notes = "first", given or ops.target_commit(), []
    elif wt_there:
        mode, base, notes = _continue_mode(task, args, ctx, rows, current, wt_head, given, ops)
    else:
        mode, base, notes = _missing_folder_mode(task, args, ctx, rows, current, given, ops)
    return mode, ops.commit_of(base) or base, notes


@dataclass(frozen=True)
class Attempt:
    """The attempt that a launch or a round is about to start."""
    number: int
    session: str
    picked: Choice
    cap: int  # the asks the worker may file


@dataclass(frozen=True)
class Gate:
    """What the gates of a launch found, before anything on the task's machine is looked at."""
    picked: Choice  # the role, tier and verify kind of this attempt
    current: int  # the attempt before this one, 0 for none
    phase: str  # the phase a launch moves the task to
    given: str | None  # the commit of --base
    given_target: str | None  # the branch --base names


def restack_note(ops: LaunchOps, branch, base, then, notes):
    """The base after the task's own commits moved onto the target; the note says so."""
    moved = ops.restack(branch, base, then)
    if moved != base:
        notes.append(f"rebased {branch} onto the target: {base[:7]} -> {moved[:7]}")
    return moved


def continued_brief(ops: LaunchOps, attempt: Attempt, base):
    return ops.brief(attempt.number, attempt.session, base, True, attempt.cap, attempt.picked.role, attempt.picked.tier)


def restacked(task, ctx: LaunchContext, attempt: Attempt, base, notes, ops: LaunchOps):
    """The base after the task's commits moved onto the target, in pr mode."""
    if not ctx.pr_mode:
        return base
    return restack_note(ops, task_branch(task["id"]), base, f"run.py launch {task['id']} --attempt {attempt.number}", notes)


def text_at(ops: LaunchOps, attempt: Attempt, base, moved, text):
    """(moved, brief text): the brief names the base, so it is rendered again when the base moved."""
    return moved, text if moved == base else continued_brief(ops, attempt, moved)


def continue_worktree(task, ctx: LaunchContext, current, latest, attempt: Attempt, base, text, notes, ops: LaunchOps):
    """(base, brief text) for a worktree that stays. A dirty one never reaches a worker silently: commit what the last
    attempt left."""
    tid, branch = task["id"], task_branch(task["id"])
    porcelain = ops.worktree_changes()
    if porcelain:
        status = latest[-1]["status"] if latest else "uncommitted"
        base = ops.commit_all(f"WIP task {tid} attempt {current}: {status}")
        names = [line[3:] for line in porcelain]
        shown = ", ".join(names[:5]) + (f", and {len(names) - 5} more" if len(names) > 5 else "")
        notes.insert(0, f"committed {len(porcelain)} uncommitted files of attempt {current} as {base[:7]} ({shown}); "
                        "this includes every untracked file that is not ignored, and in pr mode it is pushed with the branch")
        text = continued_brief(ops, attempt, base)
    return text_at(ops, attempt, base, restacked(task, ctx, attempt, base, notes, ops), text)


def reattach_for_launch(task, ctx: LaunchContext, attempt: Attempt, base, text, notes, ops: LaunchOps):
    """(base, brief text) after the branch has its worktree again. A restack that is refused removes that worktree."""
    tid, branch = task["id"], task_branch(task["id"])
    reattach_branch(ops, f".claude/worktrees/task-{tid}")
    notes.append(f"reattached {branch} at {base[:7]}")
    try:
        moved = restacked(task, ctx, attempt, base, notes, ops)
    except Refused:
        ops.remove_worktree_by_force()
        raise
    return text_at(ops, attempt, base, moved, text)


def create_for_launch(ops: LaunchOps, planned, keep, base):
    """A new worktree at `base`, under a mark, so that a crash from here on is settled."""
    mark_launching(ops, "launch", planned, keep, LAUNCH_UNSET, base=base)
    try:
        ops.create_worktree(base)
    except Refused:
        ops.clear_mark()  # nothing was created, and what is there is not this launch's to remove
        ops.flush()
        raise


def end_earlier_attempt(current, number, ops: LaunchOps):
    """The earlier attempt is over: its open asks and unacked messages are carried."""
    ops.carry_thread(current)
    ops.stop_kept(current, f"attempt {number} starts")
    ops.drop_verifier_folders()


def launch_keep(ctx: LaunchContext, meta, premise, given_target, base, created):
    """The meta that the start records besides the session. pr, pr_branch, pushed and target are never unset: one request
    per task across attempts. `base` is the commit the task branch forked from: the first launch writes it, a retry
    keeps it. A round that an abandon ended is over: its meta goes, and `rounds` stays."""
    keep = [meta_arg("target", given_target)] if given_target and given_target != ctx.merge_base else []
    keep += [meta_arg(k, v) for k, v in premise.items()]
    if not meta.get("base") and created:
        keep.append(meta_arg("base", base))
    return keep


def open_launch(args, ops: LaunchOps):
    """The task, after the checks that come before it is read; None when an earlier run has already done the launch."""
    orders = ops.orders()
    if orders.stop:
        raise Refused(f"standing orders say {orders.stop_line!r}; launch nothing", 3)
    if not args.dry_run:  # a refusal here changes nothing: no session is stopped and no commit is made
        ops.ignore_session_folders()
    ops.sync_orders()
    refuse_bad_keyword(args.keyword)
    task = ops.read_task(fresh=True)  # a dependency added elsewhere refuses the launch before a session starts
    if rerun_of(ops.settled(), "launch", args, ops):
        return None
    return task


def gate_launch(task, meta, args, ctx: LaunchContext, ops: LaunchOps):
    """The gates on the task's state and on --base."""
    refuse_launch_of(task)
    picked, current = refuse_launch_now(task, meta, args, ops)
    phase = ops.phase_after("launch")  # before anything starts
    given, given_target = resolve_base(args.base, ctx, ops) if args.base else (None, None)
    return Gate(picked, current, phase, given, given_target)


def check_worker_base(task, meta, args, gate: Gate, ops: LaunchOps):
    """(worktree there, its HEAD, the premise meta) once the commit that the worker builds on passes its gates."""
    wt_there, wt_head = worktree_at(ops, gate.current >= 1)
    ops.check_dependencies_merged(wt_head or gate.given)
    ops.check_ready()  # before anything stops or commits: a refused launch changes nothing
    premise = ops.premise(args)  # before anything stops or starts
    if premise:
        task["meta"] = {**meta, **premise}
    return wt_there, wt_head, premise


def draft_attempt(args, gate: Gate, nxt, mode, base, ops: LaunchOps):
    """(attempt, brief text, model, effort), refused when the cap is full."""
    session = session_name(args.id, nxt, args.keyword)
    picked = gate.picked
    ops.warn_long_role(picked.role, nxt)
    attempt = Attempt(nxt, session, picked, ops.asks_cap(picked.tier))
    text = ops.brief(nxt, session, base, mode in ("continue", "reattach", "head"), attempt.cap, picked.role, picked.tier)
    ops.check_cap(getattr(args, "dry_run", False))
    model, effort = worker_model(args, picked.tier, ops)
    return attempt, text, model, effort


def plan_entry(task, args, attempt: Attempt, rows, current, model, notes, ops: LaunchOps):
    """(the `sessions` entry that the start will record, the cause of the attempt or None)."""
    cause = args.cause or launch_cause(task, rows, current)
    if cause is None:
        notes.append("no cause recorded for this attempt (the state of the attempt before it does not say); run.py launch --cause sets one")
    planned = {"kind": "task", "attempt": attempt.number, "name": attempt.session, "worktree": f"task-{task['id']}",
               "model": model, **ops.plugin_field(), **attempt.picked.stored, **({"cause": cause} if cause else {})}
    return planned, cause


def prepare_worktree(task, ctx: LaunchContext, attempt: Attempt, mode, base, text, current, latest, planned, keep, notes,
                     ops: LaunchOps):
    """(base, brief text) once the worktree of the attempt is ready. A commit or a restack moves the base, and the brief
    is rendered again."""
    if mode == "continue":
        return continue_worktree(task, ctx, current, latest, attempt, base, text, notes, ops)
    if mode == "reattach":
        return reattach_for_launch(task, ctx, attempt, base, text, notes, ops)
    create_for_launch(ops, planned, keep, base)
    return base, text


def start_attempt(task, attempt: Attempt, mode, base, text, model, effort, current, planned, cause, keep, ops: LaunchOps):
    """Start the worker in its ready worktree and record the start. Returns (brief path, what claude said, a drift
    warning, a note on the session id)."""
    created = mode in ("first", "base", "head")
    if current:
        end_earlier_attempt(current, attempt.number, ops)
    if not created:
        mark_launching(ops, "launch", planned, keep, LAUNCH_UNSET)
    path, said, drift, entry, id_note = start_worker(task, ops, attempt.number, attempt.session, text, model, effort, base,
                                                     attempt.cap, created)
    with ops.together():  # the start and the attempt's meta stand or fall together
        if task["status"] == "open":
            ops.start_task()
        attempt_edit(task, ops, attempt.number, attempt.session, model,
                     {**entry, **attempt.picked.stored, **({"cause": cause} if cause else {})}, "launch", keep,
                     [*LAUNCH_UNSET, "launching"])
    return path, said, drift, id_note


def launch(args, ctx: LaunchContext, ops: LaunchOps):
    """Start the next attempt of a task in its worktree."""
    task = open_launch(args, ops)
    if task is None:
        return
    tid, meta = args.id, task.get("meta") or {}
    gate = gate_launch(task, meta, args, ctx, ops)
    current = gate.current
    wt_there, wt_head, premise = check_worker_base(task, meta, args, gate, ops)
    if record_unrecorded_start(task, args, gate.phase, ops):
        return
    rows = stop_idle_sessions(task, args, current, ops)
    if current and not task_rows(rows, current):
        refuse_open_ask(task, rows, current, ops)
    nxt = args.attempt or current + 1
    rows, latest, wt_head = finish_pause(task, args, current, rows, wt_there, wt_head, ops)
    refuse_past_cap(tid, nxt, latest, args.attempt)
    mode, base, notes = choose_mode(task, args, ctx, rows, current, wt_there, wt_head, gate.given, ops)
    attempt, text, model, effort = draft_attempt(args, gate, nxt, mode, base, ops)
    if args.dry_run:
        dry_run(ctx, ops, nxt, attempt.session, model, effort, text)
        return
    keep = launch_keep(ctx, meta, premise, gate.given_target, base, mode in ("first", "base", "head"))
    planned, cause = plan_entry(task, args, attempt, rows, current, model, notes, ops)
    base, text = prepare_worktree(task, ctx, attempt, mode, base, text, current, latest, planned, keep, notes, ops)
    path, said, drift, id_note = start_attempt(task, attempt, mode, base, text, model, effort, current, planned, cause, keep,
                                               ops)
    where = f"base {base[:7]}" if mode in ("first", "base") else f"continues at {base[:7]}"
    ops.say("launched", f"{model}{'/' + effort if effort else ''} session {attempt.session} worktree "
            f".claude/worktrees/task-{tid} {where} brief {path}; {attempt.picked.tier_text}"
            + "".join(f"; {n}" for n in notes) + started_text(said, id_note, drift), attempt=nxt, session=attempt.session)


# ------------------------------------------------------------------ round

def refuse_round_of(task, args, ctx: LaunchContext, ops: LaunchOps):
    """The gates of a round on the task's state. (the current attempt, the rounds it had)."""
    tid, meta = task["id"], task["meta"]
    if task["type"] != "task":
        raise Refused(f'#{tid} is a {task["type"]}, not a task')
    if task["status"] == "done":
        raise Refused(f"#{tid} is done")
    if meta.get("abandoned"):
        raise Refused(f"#{tid} is abandoned ({meta['abandoned']}); run.py launch {tid} --attempt "
                      f"{(wanted_attempt(task) or 0) + 1} to try again")
    if in_round(task):
        raise Refused(f"#{tid} is already in a {meta.get('round')} round (attempt {wanted_attempt(task)}); "
                      f"run.py round {tid} --cancel ends it")
    ops.restore_lost_sessions()
    if (task["status"] == "in_progress" and stored_phase(task) is None
            and derive_phase(task, kind=ops.verify_kind(strict=False)) == "awaiting_merge"):
        raise Refused(f"#{tid} waits for its merge but has no stored phase (closed by an older run.py); run.py record "
                      "stores it, then rerun")
    if task["status"] != "in_progress" or stored_phase(task) != "awaiting_merge" or not unmerged(task):
        raise Refused(f"#{tid} does not wait for its merge (status {task['status']}, phase {task_phase(task) or 'none'}); "
                      "a round starts from phase awaiting_merge")
    current = wanted_attempt(task) or 0
    if args.attempt is not None and args.attempt <= current:
        raise Refused(f"--attempt {args.attempt} is not after attempt {current}")
    done, cap = round_count(task), ctx.rounds_cap
    if done >= cap and args.attempt is None:
        raise Refused(f"#{tid} has had {done} round{'s' * (done != 1)}, the cap ([rounds] cap = {cap}); add the decision "
                      f"of the conflict line, or pass --attempt {current + 1} to override")
    return current, done


def round_request(task, ctx: LaunchContext, start, ops: LaunchOps):
    """The open request that the round will push to (pr mode), else None."""
    tid, meta = task["id"], task["meta"]
    if not ctx.pr_mode:
        return None
    if not meta.get("pr"):
        raise Refused(f"#{tid} has no request yet; run.py close {tid} publishes it")
    if not meta.get("pushed") or ops.commit_of(str(meta["pushed"])) != start:
        raise Refused(f"#{tid}: the pushed head {str(meta.get('pushed') or 'none')[:7]} is not the verified head "
                      f"{start[:7]}; run.py close {tid} publishes it")
    p = ops.read_request(int(meta["pr"]))
    label = ops.request_label(p.number)
    if p.state == "MERGED" or ops.landed_in_batch(p):
        raise Refused(f"{label} is merged; run.py record records it")
    if p.state == "CLOSED":
        raise Refused(f"{label} is closed without a merge; reopen it on the host, then run.py record")
    if p.head != str(meta["pushed"]):
        raise Refused(f"{label} head is {p.head[:7]}, not the pushed {str(meta['pushed'])[:7]}: someone else pushed; "
                      f"the operator decides (reset the branch and push, or merge by hand and run.py merged {tid})")
    return p


def refuse_unneeded_round(task, kind, ctx: LaunchContext, start, p, ops: LaunchOps):
    """The target commit of a round of `kind`; refused when the kind does not apply now."""
    tid = task["id"]
    needed, onto, why = ops.round_needed(kind, start, p)
    if needed is None:
        raise Refused(f"#{tid}: cannot tell whether a {kind} round is needed: {why}; fix the cause, then rerun")
    if not needed:
        then = (f"run.py close {tid} catches it up" if p is not None and p.merge_state == "BEHIND"
                else "run.py record follows " + ("the request" if ctx.pr_mode else "the branch"))
        raise Refused(f"#{tid}: no {kind} round is needed: {why}; {then}")
    return onto


def round_worktree(task, start, ops: LaunchOps):
    """(HEAD of the task branch, True when its worktree must be made again) for a round, which starts at the verified
    head. The branch may stay at the head that the host rebased: it is the same change."""
    tid, meta, branch = task["id"], task["meta"], task_branch(task["id"])
    rel = f".claude/worktrees/task-{tid}"
    live = [s for s in ops.sessions() if s.task_id == tid and s.live]
    if live:
        raise Refused(f"#{tid} has a live session {live[0].describe()}; run.py close {tid} stops it")
    held = ops.commit_of(str(meta["caught_up_from"])) if meta.get("caught_up_from") else None
    if ops.worktree_there():
        refuse_plain_folder(ops, rel)
        on = ops.worktree_branch()
        if on != branch:
            raise Refused(ops.off_branch_refusal(on))
        head: str | None = ops.current_head()
        reattach = False
        dirty = ops.worktree_changes()
        if dirty:
            raise Refused(f"{rel} has uncommitted changes ({files_text([line[3:] for line in dirty], 5)}); a round starts "
                          "at the verified head: commit them on another branch or remove them, then rerun")
    else:
        head, reattach = ops.commit_of(f"refs/heads/{branch}"), True
    if not head:
        raise Refused(f"branch {branch} is missing, not at the verified head {start[:7]}; run git branch {branch} "
                      f"{start[:7]}, then rerun")
    if head not in (start, held):
        raise Refused(f"{rel if not reattach else 'branch ' + branch} is at {head[:7]}, not the verified "
                      f"head {start[:7]}; put {branch} back at {start[:7]} (git -C {rel} log shows what is on it), then rerun")
    return head, reattach


def round_choice(task, args, kind, current, ops: LaunchOps):
    """The role of the round kind, and the tier: --tier, the role's, the last attempt's, else the task's."""
    role = ops.load_role(kind, f"round kind {kind}")
    stored, picked = stored_choice(task) or {}, ops.choose(None, strict=False)
    if args.tier:
        tier, tier_from = args.tier, "--tier"
    elif role.tier:
        tier, tier_from = role.tier, f"role {kind}"
    elif stored.get("tier"):
        tier, tier_from = str(stored["tier"]), f"attempt {current}"
    else:
        tier, tier_from = picked.tier, picked.tier_from
    return Choice(role, tier, tier_from, ops.verify_kind(), "task")


def round_record(task, view, ops: LaunchOps, attempt: Attempt, kind, fields, model, effort, text, start):
    """Mark the start, start the worker and record the start. Returns (brief path, what claude said, drift, id note)."""
    nxt, session = attempt.number, attempt.session
    extra = {**attempt.picked.stored, "round": kind, **({"cause": kind} if kind in LAUNCH_CAUSES else {})}
    keep = [meta_arg(k, v) for k, v in fields.items()]
    unset = ["verdict", "verdict_ref", "host_rebase", "caught_up_from", "revision", "merge_requested"]
    mark_launching(ops, "round", {"kind": "task", "attempt": nxt, "name": session, "worktree": f"task-{task['id']}",
                                  "model": model, **ops.plugin_field(), **extra}, keep, unset)
    path, said, drift, entry, id_note = start_worker(view, ops, nxt, session, text, model, effort, start, attempt.cap, False)
    attempt_edit(task, ops, nxt, session, model, {**entry, **extra}, "round", keep, [*unset, "launching"])
    return path, said, drift, id_note


def clear_the_way(task, kind, branch, head, start, reattach, current, attempt, ops: LaunchOps):
    """The worktree at the verified head, and the earlier attempt and its question over. Returns the notes."""
    notes = []
    if reattach:
        reattach_branch(ops, f".claude/worktrees/task-{task['id']}")
        notes.append(f"reattached {branch}")
    if head != start:
        ops.reset_worktree(start)
        notes.append(f"moved {branch} from {head[:7]} to the host's head {start[:7]} (the same change)")
    if current:
        ops.carry_thread(current)
        ops.stop_kept(current, f"round attempt {attempt} starts")
    ops.drop_verifier_folders()
    question = ops.open_question()
    if question:  # the round changes what the question is about; close asks about the new diff
        ops.withdraw_question(question, f"a {kind} round changes the diff")
    return notes


def start_round(args, ctx: LaunchContext, ops: LaunchOps):
    """Start a round of kind args.kind on a task that waits for its merge. Every check comes before the first write."""
    tid, kind = args.id, args.kind
    orders = ops.orders()
    if orders.stop:
        raise Refused(f"standing orders say {orders.stop_line!r}; start no round", 3)
    refuse_bad_keyword(args.keyword)
    task = ops.read_task()
    meta = task.setdefault("meta", {})
    current, done = refuse_round_of(task, args, ctx, ops)
    start = ops.commit_of(str(meta["verdict_ref"]))
    if not start:
        raise Refused(f"the verified commit {meta['verdict_ref']} of #{tid} is not in this clone; fetch it")
    p = round_request(task, ctx, start, ops)
    onto = refuse_unneeded_round(task, kind, ctx, start, p, ops)
    head, reattach = round_worktree(task, start, ops)
    if not args.dry_run:
        ops.ignore_session_folders()
    ops.check_verify_mode()
    choice = round_choice(task, args, kind, current, ops)
    nxt = args.attempt or current + 1
    session = session_name(tid, nxt, args.keyword)
    ops.warn_long_role(choice.role, nxt)
    asks = ops.asks_cap(choice.tier)
    fields = {"round": kind, "round_from": start, "round_verdict": meta["verdict"], "round_onto": onto, "rounds": done + 1}
    view = {**task, "meta": {**meta, **fields, "attempt": nxt}}
    text = ops.brief(nxt, session, start, True, asks, choice.role, view=view)
    ops.check_cap(getattr(args, "dry_run", False))
    model, effort = worker_model(args, choice.tier, ops)
    ops.phase_after("round")  # an event the table refuses stops the command before anything starts
    if args.dry_run:
        dry_run(ctx, ops, nxt, session, model, effort, text)
        return
    branch = task_branch(tid)
    notes = clear_the_way(task, kind, branch, head, start, reattach, current, nxt, ops)
    path, said, drift, id_note = round_record(task, view, ops, Attempt(nxt, session, choice, asks), kind, fields, model, effort,
                                              text, start)
    request = f" of {ops.label_of(int(meta['pr']))}" if ctx.pr_mode else ""
    ops.say("round-started",
            f"{kind} round {done + 1} of {ctx.rounds_cap}{request}: {model}{'/' + effort if effort else ''}"
            f"session {session} worktree .claude/worktrees/task-{tid} at "
            f"{start[:7]}, onto {onto[:7]}; brief {path}; {choice.tier_text}" + "".join(f"; {n}" for n in notes)
            + started_text(said, id_note, drift), attempt=nxt, session=session)
