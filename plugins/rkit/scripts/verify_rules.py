"""The rules of `verify` (a verifier session or a CI run) and of `revise`. Everything outside their arguments goes
through `ops` (VerifyOps)."""

import dataclasses
import re
import shlex
import typing

import mailrows as mail
from delivery_rules import DELIVERED
from host import HostError, first_line
from lifecycle import (REVISE, Refused, files_text, head_of, in_round, is_sha, latest_worker, newest_entry, recorded_sessions,
                       revision_marks, revision_of, session_model, stored_choice, task_phase, task_rows, turn_ended, verifier_rows,
                       wanted_attempt)

RUN_LINE = re.compile(r"(?m)^Run:\s*(\S+)")


@dataclasses.dataclass(frozen=True)
class VerifyContext:
    """What the verify rules read from the config and the command line, and the readers that other commands share."""
    pr_mode: bool
    json: bool
    remote: str
    ci_ref_prefix: str
    seat: str
    seat_wait_minutes: int
    keep_sessions_minutes: int
    verifier_by_tier: bool
    skill: str  # where the project verify skill is, relative to the repository
    skill_name: str  # the same path with forward slashes, as git names it
    verify_worktree: "re.Pattern"  # the folder name of a verifier worktree
    no_premise: str
    unlabelled_failure: typing.Callable[[dict], str | None]
    unlabelled_next: typing.Callable[[int, str], str]
    verdict_of: typing.Callable[[dict], str | None]


class VerifyOps(typing.Protocol):
    # asks
    def verify_kind(self, strict=True) -> str: ...
    def verify_role(self): ...
    def rows(self) -> list: ...
    def worker_for(self, attempt, result) -> tuple: ...
    def refuse_unless_running(self) -> int: ...
    def next_phase(self, event) -> str: ...
    def orders(self): ...
    def sessions(self) -> list: ...
    def sessions_of(self, kind, attempt=None) -> list: ...
    def session(self, row, tie): ...
    def verifier_over(self, s) -> bool: ...
    def busy_rows(self, kind, attempt, rows) -> list: ...
    def stopped_ids(self) -> set: ...
    def has_folder(self, folder) -> bool: ...
    def is_task_folder(self, folder) -> bool: ...
    def has_task_worktree(self) -> bool: ...
    def has_transcript_of(self, folder, entry) -> bool: ...
    def works_in(self, s, folder) -> bool: ...
    def worktree_folders(self) -> list: ...
    def verifier_branches(self, attempt) -> list: ...
    def dirty_reason(self, folder) -> str: ...
    def changed_files(self, folder) -> list: ...
    def head_in(self, folder) -> str: ...
    def full_sha_of(self, ref) -> str | None: ...
    def commit_of(self, ref) -> str | None: ...
    def is_ancestor(self, commit, head) -> bool: ...
    def target_ref(self) -> str: ...
    def merge_base(self, head, ref) -> str | None: ...
    def commit_has(self, ref, path) -> bool: ...
    def main_checkout_file(self, path) -> str | None: ...
    def request_branch(self) -> str: ...
    def target(self) -> str: ...
    def remote_head(self, branch): ...
    def branch_at(self, attempt, worker, head) -> tuple: ...
    def runs(self, branch, head, name) -> list: ...
    def tier_choice(self) -> str: ...
    def verifier_model(self, tier) -> dict | None: ...
    def retry_next(self, attempt, mode=None, lead="") -> str: ...
    def revision_possible(self, rows) -> tuple: ...
    def revise_findings(self, rows) -> tuple: ...
    def premise_gate(self, rows, args) -> dict: ...
    def minutes_since(self, stamp) -> float: ...
    def clock(self) -> float: ...
    def plugin_field(self) -> dict: ...
    def new_row(self, folder, since, exclude) -> str | None: ...
    def command_line(self, folder, name, model, effort) -> str: ...
    def resume_options(self, name, model, effort) -> list: ...
    def render_verify(self, attempt, name, ref, worker, role, seat, vbase, base_fail=None) -> str: ...
    def render_revision(self, attempt, revision, name, folder, old, new, worker, findings, role) -> str: ...
    def base_folder(self, folder, name) -> str: ...
    def drift_warning(self, folder, ref) -> str: ...
    def session_entry(self, attempt, name, folder, said, model, since) -> tuple: ...
    def wait_for_exit(self, s) -> bool: ...

    # acts with a result
    def publish(self, branch, head) -> bool: ...
    def push_commit(self, head, name, expect) -> tuple: ...
    def delete_branch(self, name) -> tuple: ...
    def dispatch(self, branch, name) -> tuple: ...
    def add_row(self, kind, attempt, by, status, body) -> dict: ...
    def checkout(self, folder, ref) -> tuple: ...
    def stash(self, label) -> tuple: ...
    def prepare_base(self, path, sha) -> str | None: ...
    def write_brief(self, name, text) -> str: ...
    def start_session(self, folder, name, model, effort, text): ...
    def resume(self, session_id, options, prompt, cwd): ...
    def record_resumed(self, attempt, s, new) -> dict: ...
    def file_message(self, attempt, kind, by, status, body) -> dict: ...
    def deliver(self, row, name) -> str: ...

    # acts
    def say(self, event, detail, next=None, attempt=None, session=None) -> None: ...
    def write(self, meta=None, unset=None) -> None: ...
    def transition(self, event, unset=(), **meta) -> None: ...
    def restore_sessions(self) -> None: ...
    def fill_session_ids(self) -> None: ...
    def refuse_unready(self) -> None: ...
    def role_size_warning(self, role, attempt) -> None: ...
    def escalation_hint(self, attempt, row) -> None: ...
    def check_cap(self, dry_run) -> None: ...
    def ignore_reports(self) -> None: ...
    def ignore_scratch(self) -> None: ...
    def stop_verifiers(self, attempt, why) -> None: ...
    def record_row(self, s, attempt) -> None: ...
    def stop_session(self, sid) -> None: ...
    def forget_sessions(self) -> None: ...
    def forget_stopped(self, sid) -> None: ...
    def note_failed_start(self) -> None: ...
    def add_worktree(self, name, ref) -> None: ...
    def move_branch(self, branch, ref) -> None: ...
    def drop_base(self, path) -> None: ...
    def clear_report(self, folder, name) -> None: ...
    def archive_report(self, name, number) -> None: ...
    def mark_launching(self, entry) -> None: ...
    def started_or_cleaned(self, name, ref, exc, created) -> None: ...
    def error_line(self, text) -> None: ...
    def put(self, text) -> None: ...


# ------------------------------------------------------------------ what a verifier judges

def verify_mode(task, pr_mode):
    """"session" or "ci:<name>". Refuses any other value, and ci outside pr mode."""
    value = (task.get("meta") or {}).get("verify_mode")
    if value is None or value == "session":
        return "session"
    text = str(value)
    if not (text.startswith("ci:") and text[3:].strip()):
        raise Refused(f'#{task["id"]} verify_mode must be "session" or "ci:<workflow>" '
                      f'(GitLab: "ci:pipeline" or "ci:<job>"), not {text}')
    if not pr_mode:
        raise Refused('verify_mode=ci needs merge.mode = "pr"; the run must be on a pushed branch')
    return text


def verify_base(task, ops: VerifyOps, head):
    """(sha, how) for the verifier brief: in a round, its target commit when it is an ancestor of head, so the diff holds
    only the task's change; else the task's base meta when it is an ancestor of head, else the merge base of head with
    the target; (None, reason) when none exists."""
    onto = str((task.get("meta") or {}).get("round_onto") or "") if in_round(task) else ""
    if onto and ops.is_ancestor(onto, head):
        return ops.commit_of(onto), "the round's target commit"
    meta_base = str((task.get("meta") or {}).get("base") or "")
    if meta_base and ops.is_ancestor(meta_base, head):
        return ops.commit_of(meta_base), "the task's base meta"
    try:
        target = ops.target_ref()
    except Refused as exc:
        return None, f"the target branch could not be fetched: {exc}"
    found = ops.merge_base(head, target)
    if found:
        return found, f"merge base with {target}"
    return None, f"no base meta is an ancestor of {head[:7]}, and it has no merge base with {target}"


def verify_skill(ctx: VerifyContext, ops: VerifyOps, ref):
    """Where the project verify skill is: ("head", relative path) when the commit under review holds it,
    ("root", absolute path) when only the main checkout holds it, (None, "") when neither does. A checksum
    ref has no commit, so the checkout decides."""
    if is_sha(ref) and ops.commit_has(ref, ctx.skill_name):
        return "head", ctx.skill_name
    path = ops.main_checkout_file(ctx.skill)
    if path:
        return "root", path
    return None, ""


# ------------------------------------------------------------------ CI refs (#140)
# `verify --ci-ref` pushes the worker's head to a scratch branch, <[verify] ci_ref_prefix><id>-<attempt>, never the
# request's branch, so CI runs on a change before close; the verifier only reads the runs. The `ci_refs` meta lists what
# was pushed; a passing close and abandon delete those branches.

def ci_refs(task):
    found = (task.get("meta") or {}).get("ci_refs")
    return [e for e in found if isinstance(e, dict) and e.get("ref")] if isinstance(found, list) else []


def ci_ref_for(task, attempt, head):
    return next((e for e in reversed(ci_refs(task)) if e.get("attempt") == attempt and e.get("head") == head), None)


def wants_ci_ref(args, task, attempt, ref):
    """--ci-ref, or a CI ref already pushed for this attempt: a later verify of the attempt (a revision, --again) moves
    it to the new head, so the verifier never judges the runs of an old commit."""
    return bool(args.ci_ref or (is_sha(ref) and any(e.get("attempt") == attempt for e in ci_refs(task))))


def refuse_ci_ref(ctx: VerifyContext, ops: VerifyOps, ref):
    if not ctx.pr_mode:
        raise Refused('--ci-ref needs merge.mode = "pr": CI runs on a branch pushed to merge.remote')
    if not is_sha(ref):
        raise Refused(f"--ci-ref pushes a commit; the output under review is {ref}")
    kind = ops.verify_kind()
    if kind != "code":
        raise Refused(f"--ci-ref is for a code task: a CI run gives at most test-verified, which does not close a "
                      f"{kind} task")


def push_ci_ref(task, ctx: VerifyContext, ops: VerifyOps, attempt, head, dry_run=False):
    """Push `head` to the attempt's scratch branch and record it in `ci_refs`. A dry run records it only in the task
    dict this command holds, so the brief shows it."""
    tid, meta = task["id"], task.setdefault("meta", {})
    name = f"{ctx.ci_ref_prefix}{tid}-{attempt}"
    if name in (ops.request_branch(), ops.target()):
        raise Refused(f"the CI ref {name} would be the request's branch or its target; change [verify] ci_ref_prefix")
    entry = {"ref": name, "head": head, "attempt": attempt}
    kept = [e for e in ci_refs(task) if e["ref"] != name] + [entry]
    if dry_run:
        meta["ci_refs"] = kept
        return entry
    seen = ops.remote_head(name)
    if not seen.read:
        raise Refused(f"git ls-remote {ctx.remote} failed: {seen.error}", 1)
    old = seen.at
    if old != head:
        ok, why = ops.push_commit(head, name, old)
        if not ok:
            raise Refused(f"push of {head[:7]} to {ctx.remote}/{name} failed: {why}; fix the cause, then run.py verify "
                          f"{tid} --again --ci-ref", 1)
    ops.write({"ci_refs": kept})
    ops.say("ci-ref", f"{head[:7]} on {ctx.remote}/{name}" + (" (already there)" if old == head else "")
            + "; not the request's branch; a passing close or abandon deletes it", attempt=attempt)
    return entry


def drop_ci_refs(task, ctx: VerifyContext, ops: VerifyOps):
    """Delete the scratch branches of `ci_refs` on the remote. One that cannot be deleted stays listed, with a warning."""
    refs = ci_refs(task)
    if not refs:
        return
    remote, kept, gone = ctx.remote, [], []
    for entry in refs:
        try:
            ok, why = ops.delete_branch(entry["ref"])
        except HostError as exc:  # Refused too
            ok, why = False, str(exc)
        if not ok:
            seen = ops.remote_head(entry["ref"])
            ok = seen.read and not seen.at  # already gone
        if ok:
            gone.append(entry["ref"])
        else:
            kept.append(entry)
            ops.say("warn", f"CI ref {remote}/{entry['ref']} not deleted: {why}",
                    f"git push {remote} --delete refs/heads/{entry['ref']}", attempt=entry.get("attempt"))
    if kept:
        ops.write({"ci_refs": kept})
    else:
        ops.write(unset=("ci_refs",))
    if gone:
        ops.say("ci-ref-deleted", ", ".join(f"{remote}/{g}" for g in gone), attempt=wanted_attempt(task))


# ------------------------------------------------------------------ CI results

def ci_target(task, ctx: VerifyContext, ops: VerifyOps, rows):
    """(request branch, pushed head, CI name) when `record` reads the CI runs of the task's pushed head: verify_mode
    ci:<name> in pr mode, and a PASS by the current attempt's worker whose Head the pushed head starts with. Else None."""
    meta = task.get("meta") or {}
    mode, pushed, worker = str(meta.get("verify_mode") or ""), meta.get("pushed"), latest_worker(rows, wanted_attempt(task))
    seen = head_of(worker["body"]) if worker else None
    if (mode.startswith("ci:") and ctx.pr_mode and pushed and worker and worker["status"] == "PASS"
            and is_sha(seen) and str(pushed).startswith(str(seen))):
        return ops.request_branch(), pushed, mode[3:]
    return None


def ci_evaluate(task, ctx: VerifyContext, ops: VerifyOps, rows, attempt, name, head, pr_branch, runs):
    """Judge the newest CI run on `head`. None while it is pending (the event is printed). Else the
    result rows, with a `ci` verify row filed for a finished run that has none."""
    newest = runs[0]
    if newest.status == "pending":
        ops.say("ci-pending", f"run {newest.id} {newest.raw} {newest.url}", attempt=attempt)
        return None
    key = f"{newest.id}/{newest.attempt}"
    for row in task_rows(rows, attempt, "verify"):
        if row.get("author") == "ci" and (m := RUN_LINE.search(row.get("body") or "")) and m.group(1) == key:
            return rows
    level, status = {"success": ("test-verified", "PASS"), "failure": ("verify-failed", "ISSUES")}.get(
        newest.status, ("verify-blocked", "BLOCKED"))
    ops.add_row("verify", attempt, "ci", status,
                f"Verdict: {level}\nWorkflow: {name}\nRun: {key} {newest.url}\nHead: {head}\n"
                f"Branch: {ctx.remote}/{pr_branch}\nConclusion: {newest.raw}\n")
    return ops.rows()


def emit_verified(task, ctx: VerifyContext, ops: VerifyOps, attempt, row, kind):
    tid, level = task["id"], ctx.verdict_of(row)
    nxt = f"run run.py close {tid}"
    problem = ctx.unlabelled_failure(row)
    if problem:
        nxt = ctx.unlabelled_next(tid, problem)
    elif row["author"] == "ci" and level == "verify-failed":
        nxt += " (records verify-failed), then " + ops.retry_next(attempt, lead="fix round: ")
    elif row["author"] == "ci" and level == "verify-blocked":
        nxt = f"run.py verify {tid} --again"
    if level == "test-verified" and kind != "code":
        nxt += f" (records test-verified; it does not close a {kind} task)"
    ops.say("verified", f"Verdict {level} by {row['author']} (result #{row['id']})", nxt, attempt=attempt)
    ops.escalation_hint(attempt, row)


def verify_ci(task, ctx: VerifyContext, ops: VerifyOps, args, name):
    """verify_mode ci:<name>: push the branch, open the request, and let the CI run on its head decide."""
    tid = task["id"]
    if args.ref or args.model or args.effort or args.dry_run or args.ci_ref:
        raise Refused("verify_mode=ci runs on the branch head and starts no session; "
                      "drop --ref/--model/--effort/--dry-run/--ci-ref")
    attempt = ops.refuse_unless_running()
    rows, worker = ops.worker_for(attempt, args.result)
    head = head_of(worker["body"])
    if not is_sha(head):
        raise Refused(f"ci verification needs a commit on the branch; result #{worker['id']} has no Head:")
    earlier = [r for r in task_rows(rows, attempt, "verify") if r.get("author") == "ci"]
    if earlier and not args.again:
        raise Refused(f"#{tid} attempt {attempt} already has verify result #{earlier[-1]['id']} "
                      f"(Verdict: {ctx.verdict_of(earlier[-1]) or 'none'}) from CI; run run.py close {tid}, "
                      "or pass --again to run it again")
    branch, head = ops.branch_at(attempt, worker, head)
    if not ops.publish(branch, head):
        return
    ops.transition("verify")
    head, pr_branch = task["meta"]["pushed"], task["meta"]["pr_branch"]  # the full SHA
    runs = ops.runs(pr_branch, head, name)
    if runs and not args.again:
        rows = ci_evaluate(task, ctx, ops, rows, attempt, name, head, pr_branch, runs)
        if rows is not None:
            emit_verified(task, ctx, ops, attempt, [r for r in task_rows(rows, attempt, "verify") if r.get("author") == "ci"][-1],
                          ops.verify_kind(strict=False))
        return
    where = f"{name} on {pr_branch} at {head[:7]}"
    ok, why = ops.dispatch(pr_branch, name)
    if ok:
        ops.say("ci-dispatched", where, "run.py record", attempt=attempt)
    elif why == "no manual trigger":
        ops.say("ci-waiting", f"no run for {head[:7]} yet; {name} has no manual trigger, "
                "the push or the request starts it", "run.py record", attempt=attempt)
    else:
        ops.say("ci-waiting", f"no run for {head[:7]} yet; dispatch failed: {why}",
                f"fix it, then run.py verify {tid} --again", attempt=attempt)


# ------------------------------------------------------------------ a verifier session

def folder_reusable(ops: VerifyOps, folder, ref):
    """True for a verifier folder that `verify --again` may reuse: clean (only disposable ignored files), at `ref`, and
    no live session in it."""
    if not is_sha(ref) or ops.dirty_reason(folder):
        return False
    if ops.head_in(folder) != ops.commit_of(ref):
        return False
    return not any(s.live and (s.wtname == folder or ops.works_in(s, folder)) for s in ops.sessions())


def verifier_seat_choice(task, ctx: VerifyContext, ops: VerifyOps, attempt, worker, ref, rows, replaced=""):
    """("task" or "own", why it fell back to "own" or None). The task worktree serves when [verify] seat is "task", the
    output is a commit, the folder is clean and at the worker's Head, and the worker's turn is over; a worker that is
    still busy is waited for ([verify] seat_wait_minutes after its report: refused, the command is run again), then the
    verifier gets its own folder. A verifier of a revision that replaces one keeps the seat of the one it replaces, after
    the same checks."""
    tid = task["id"]
    entry = newest_entry(task, "verify", attempt)
    inherited = (entry["worktree"] == f"task-{tid}") if replaced and entry and entry.get("worktree") else None
    if inherited is False:
        return "own", None
    if (inherited is None and ctx.seat != "task") or not is_sha(ref):
        return "own", None
    folder, rel = f"task-{tid}", f".claude/worktrees/task-{tid}"
    if not ops.has_task_worktree():
        return "own", f"{rel} is gone; the verifier gets a folder of its own"
    dirty = ops.changed_files(folder)
    if dirty:
        return "own", f"{rel} has uncommitted changes ({files_text([d[3:] for d in dirty], 5)}); the verifier gets a folder of its own"
    head = ops.head_in(folder)
    if head != ops.commit_of(ref):
        return "own", f"{rel} is at {head[:7]}, not the worker's Head {ref[:7]}; the verifier gets a folder of its own"
    busy = ops.busy_rows("task", attempt, rows)
    if busy:
        wait = ctx.seat_wait_minutes
        if ops.minutes_since(worker.get("at")) < wait:
            raise Refused(f"the worker's turn is not over: {busy[0].describe()} still works in {rel}; run run.py verify "
                          f"{tid} again once it is idle (after {wait} minutes the verifier gets a folder of its own)")
        return "own", f"the worker {busy[0].describe()} is still busy {wait} minutes after its report; the verifier gets a folder of its own"
    return "task", None


def entry_session(task, ops: VerifyOps, entry):
    """The Session of a recorded entry: its `claude agents` row, else one built from the entry (no process)."""
    row = next((s for s in ops.sessions() if s.sid == entry["id"]), None)
    if row is not None:
        return row
    data = {"id": entry["id"], "name": entry.get("name") or "", "cwd": entry.get("worktree") or "",
            "sessionId": entry.get("sessionId"), "state": "stopped"}
    return ops.session(data, (task["id"], entry.get("kind"), entry.get("attempt"), entry.get("worktree"),
                              entry.get("name"), entry.get("revision") or 0))


def resume_reason(task, ctx: VerifyContext, ops: VerifyOps, entry, rows):
    """Why the attempt's recorded verifier cannot be resumed for a revision, else None: as kept_reason, with the keep
    time counted from its newest row of the attempt."""
    if not entry.get("sessionId"):
        return f"session {entry['id']} has no full session id on file"
    row = next((s for s in ops.sessions() if s.sid == entry["id"]), None)
    if row is not None and ((row.live and not turn_ended(row, rows, wanted_attempt(task))) or row.state in ("failed", "stopped")):
        return f"session {row.describe()} is {'still running' if row.live else row.state}"
    if entry["id"] in ops.stopped_ids():
        return f"session {entry['id']} was stopped"
    folder = entry.get("worktree")
    if not folder or not ops.has_folder(folder):
        return f"its folder {folder} is gone"
    if not ops.has_transcript_of(folder, entry):
        return f"session {entry['id']} has no transcript"
    own = [r for r in task_rows(rows, wanted_attempt(task), "verify", history=True) if r.get("author") == entry.get("name")]
    keep = ctx.keep_sessions_minutes
    if own and ops.minutes_since(own[-1].get("at")) >= keep:
        return f"its row #{own[-1]['id']} is older than {keep} minutes"
    return None


def resume_seat_wait(task, ctx: VerifyContext, ops: VerifyOps, attempt, rows, worker, entry):
    """None when the kept verifier `entry` may be resumed in its folder now. A verifier in the task worktree waits for
    the worker's turn to end: refused until [verify] seat_wait_minutes after the worker's report, then why it cannot be
    resumed. Its conversation is kept under that folder, so it cannot resume elsewhere; a new verifier gets a folder of
    its own (verifier_seat_choice)."""
    tid = task["id"]
    if entry.get("worktree") != f"task-{tid}":
        return None
    busy = ops.busy_rows("task", attempt, rows)
    if not busy:
        return None
    wait, rel = ctx.seat_wait_minutes, f".claude/worktrees/task-{tid}"
    if ops.minutes_since(worker.get("at")) < wait:
        raise Refused(f"the worker's turn is not over: {busy[0].describe()} still works in {rel}; run run.py verify "
                      f"{tid} again once it is idle (after {wait} minutes a new verifier gets a folder of its own)")
    return f"the worker {busy[0].describe()} is still busy in {rel} {wait} minutes after its report"


def judged_ref(task, ctx: VerifyContext, ops: VerifyOps, args, attempt, rows, worker):
    """The output that the verifier judges: --ref, else the worker's Head. Refused when the attempt is judged already."""
    tid = task["id"]
    ref = args.ref or head_of(worker["body"])
    if not ref:
        raise Refused(f"result #{worker['id']} has no Head: line; pass --ref")
    earlier = verifier_rows(rows, attempt)
    if earlier and not args.again:
        last = earlier[-1]
        raise Refused(f"#{tid} attempt {attempt} already has verify result #{last['id']} "
                      f"(Verdict: {ctx.verdict_of(last) or 'none'}); run run.py close {tid}, "
                      "or pass --again once a verify-blocked cause is fixed")
    return ref


def settled_verifiers(ops: VerifyOps, attempt, rows):
    """The verifier sessions of the attempt, refused while one of them is still at work."""
    verifiers = ops.sessions_of("verify", attempt)
    running = [s for s in verifiers if s.live and not (ops.verifier_over(s) or turn_ended(s, rows, attempt))]
    if running:
        raise Refused(f"verifier {running[0].describe()} is still running")
    return verifiers


def revision_verifier(task, ctx: VerifyContext, ops: VerifyOps, args, attempt, rows, worker):
    """(the kept verifier entry to resume or None, why a new verifier replaces it or "")."""
    revision = revision_of(task)
    if not (revision > 0 and not args.again):
        return None, ""
    ops.fill_session_ids()
    entry = newest_entry(task, "verify", attempt)
    why = resume_reason(task, ctx, ops, entry, rows) if entry else "no verifier is recorded"
    resume = None
    if why is None and (entry.get("revision") or 0) < revision:
        why = resume_seat_wait(task, ctx, ops, attempt, rows, worker, entry)
        resume = None if why else entry
    return resume, f"the verifier of revision {revision - 1} cannot be resumed ({why}); a new verifier starts" if why else ""


def stop_over_verifiers(ops: VerifyOps, args, attempt, verifiers, replaced):
    if replaced and not args.dry_run:
        ops.stop_verifiers(attempt, "a new verifier replaces it")
    if not args.dry_run:
        for s in [s for s in verifiers if s.live]:  # its turn is over and it filed nothing; it only holds a slot
            ops.record_row(s, attempt)
            ops.stop_session(s.sid)
            ops.forget_sessions()


def verifier_place(task, ctx: VerifyContext, ops: VerifyOps, args, attempt, ref, seat):
    """(session name, folder, number) of a new verifier: the first name of the attempt that no session, folder or branch
    holds. With --again and seat own, a reusable folder of an earlier verifier serves."""
    tid = task["id"]
    names = {s.label for s in ops.sessions_of("verify", attempt)}
    names |= {e.get("name") for e in recorded_sessions(task) if e.get("kind") == "verify" and e.get("attempt") == attempt}
    reuse = None
    for entry in ops.worktree_folders():
        m = ctx.verify_worktree.match(entry)
        if m and int(m.group(1)) == tid and int(m.group(2)) == attempt:
            names.add(entry)
            if seat == "own" and args.again and reuse is None and folder_reusable(ops, entry, ref):
                reuse = entry
    names |= {b[len("worktree-"):] for b in ops.verifier_branches(attempt)}  # a branch left behind counts like a folder
    k = 1
    while f"verify-{tid}-{attempt}" + (f"-{k}" if k > 1 else "") in names:
        k += 1
    name = f"verify-{tid}-{attempt}" + (f"-{k}" if k > 1 else "")
    return name, f"task-{tid}" if seat == "task" else (reuse or name), k


def new_verifier_model(task, ops: VerifyOps, args):
    """(model, effort) of a new verifier session."""
    tier = (stored_choice(task) or {}).get("tier") or ops.tier_choice()
    verifier = ops.verifier_model(tier)  # verifier_by_tier[tier], else verifier
    if args.model:
        return args.model, args.effort
    if verifier:
        return verifier["model"], args.effort or verifier["effort"]
    return "sonnet" if str((task.get("meta") or {}).get("model") or "").startswith("opus") else "opus", args.effort


def show_dry_run(ctx: VerifyContext, ops: VerifyOps, attempt, name, text):
    if ctx.json:
        ops.say("dry-run", text, attempt=attempt, session=name)
    else:
        ops.put(text)


def start_verifier(task, ctx: VerifyContext, ops: VerifyOps, attempt, name, folder, k, model, effort, ref, vbase, brief):
    """Start the verifier session and record it. `brief` holds what the brief is rendered from again when the base of the
    change cannot be checked out. Returns (the base worktree or None, the note of the session id, the drift warning)."""
    tid, revision = task["id"], revision_of(task)
    text, worker, role = brief
    suffix = "-verify" if k == 1 else f"-verify-{k}"
    created = is_sha(ref) and folder == name
    if created:
        ops.add_worktree(name, ref)
    base_path = ops.base_folder(folder, name) if vbase and vbase[0] else None
    try:
        if base_path:
            if fail := ops.prepare_base(base_path, vbase[0]):
                ops.say("base-fallback", f"could not check the base {vbase[0][:7]} out at {base_path}: {fail}; the brief "
                        "tells the verifier to export it with git archive, so a base-side check that calls git cannot run",
                        attempt=attempt, session=name)
                text = ops.render_verify(attempt, name, ref, worker, role, folder, vbase, base_fail=fail)
                base_path = None
        ops.clear_report(folder, name)
        ops.write_brief(f"task-{tid}-{attempt}{suffix}.md", text)
        ops.mark_launching({"kind": "verify", "attempt": attempt, "name": name, "worktree": folder,
                            "model": model, **ops.plugin_field(), **({"revision": revision} if revision else {})})
        called = ops.clock()
        said = ops.start_session(folder, name, model, effort, text)
    except Exception as exc:
        if base_path:
            ops.drop_base(base_path)
        ops.started_or_cleaned(name, ref, exc, created)
    return base_path, said, called


def record_verifier(task, ops: VerifyOps, phase, attempt, name, folder, model, ref, said, called):
    """Record the started session. Returns the notes that the event adds."""
    revision = revision_of(task)
    drift = ops.drift_warning(folder, ref) if is_sha(ref) else ""
    entry, id_note = ops.session_entry(attempt, name, folder, said, model, called)
    if entry and revision:
        entry["revision"] = revision
    ops.write({"phase": phase, **({"sessions": recorded_sessions(task) + [entry]} if entry else {})}, unset=("launching",))
    return id_note, drift


def verify(task, ctx: VerifyContext, ops: VerifyOps, args):
    ops.restore_sessions()
    mode = verify_mode(task, ctx.pr_mode)
    if mode != "session":
        ops.verify_kind()
        return verify_ci(task, ctx, ops, args, mode[3:])
    attempt = ops.refuse_unless_running()
    phase = ops.next_phase("verify")  # before the verifier starts
    role = ops.verify_role()  # refused when the role of this attempt has no file or a broken one
    ops.refuse_unready()  # render refuses it too, but after the over verifier is stopped
    ops.role_size_warning(role, attempt)
    kind = ops.verify_kind()
    rows, worker = ops.worker_for(attempt, args.result)
    ref = judged_ref(task, ctx, ops, args, attempt, rows, worker)
    if not args.dry_run:  # before the over verifier is stopped
        ops.ignore_reports()
        ops.ignore_scratch()
    verifiers = settled_verifiers(ops, attempt, rows)
    if is_sha(ref):  # the verifier compares HEAD with this text, so give the full SHA
        ref = ops.full_sha_of(ref) or ref
    ci = wants_ci_ref(args, task, attempt, ref)
    if ci:
        refuse_ci_ref(ctx, ops, ref)
    resume, replaced = revision_verifier(task, ctx, ops, args, attempt, rows, worker)
    if resume is not None:
        return verify_resume(task, ctx, ops, args, attempt, rows, worker, ref, resume, role, ci)
    seat, why_own = verifier_seat_choice(task, ctx, ops, attempt, worker, ref, rows, replaced)  # may refuse: before any stop
    stop_over_verifiers(ops, args, attempt, verifiers, replaced)
    name, folder, k = verifier_place(task, ctx, ops, args, attempt, ref, seat)
    model, effort = new_verifier_model(task, ops, args)
    ops.check_cap(args.dry_run)
    where = verify_skill(ctx, ops, ref)[0] or "none"
    if ci:
        push_ci_ref(task, ctx, ops, attempt, ref, args.dry_run)
    vbase = verify_base(task, ops, ref) if is_sha(ref) else None
    text = ops.render_verify(attempt, name, ref, worker, role, folder, vbase)
    if args.dry_run:
        ops.error_line(ops.command_line(folder, name, model, effort))
        return show_dry_run(ctx, ops, attempt, name, text)
    if why_own:
        ops.say("seat-fallback", why_own, attempt=attempt)
    base_path, said, called = start_verifier(task, ctx, ops, attempt, name, folder, k, model, effort, ref, vbase,
                                             (text, worker, role))
    id_note, drift = record_verifier(task, ops, phase, attempt, name, folder, model, ref, said, called)
    ops.say("verifying", f"{model} session {name} ref {ref} kind {kind} skill {where}"
            + (f" seat {folder}" if folder != name else "") + (f"; {replaced}" if replaced else "")
            + (f"; base worktree {base_path}" if base_path else "")
            + (f"; {id_note}" if id_note else "") + (f"; {drift}" if drift else ""), attempt=attempt, session=name)


# ------------------------------------------------------------------ verify in a revision

def place_revision(task, ctx: VerifyContext, ops: VerifyOps, args, folder, ref):
    """Bring the kept verifier's folder to the new head (seat own), or check that the task worktree is at it (seat
    task)."""
    tid, rel = task["id"], f".claude/worktrees/{folder}"
    if folder == f"task-{tid}":  # resume_seat_wait found the worker's turn over
        dirty = ops.changed_files(folder)
        if dirty:  # the worker's own files: never judged, and never stashed as a verifier's leftovers
            raise Refused(f"{rel} has uncommitted changes ({files_text([d[3:] for d in dirty], 5)}); the worker commits "
                          f"them before it reports, so resume it with run.py steer {tid}, or commit them, then run.py "
                          f"verify {tid} again")
        head = ops.head_in(folder)
        if is_sha(ref) and head != ops.commit_of(ref):
            raise Refused(f"{rel} is at {head[:7]}, not the worker's Head {ref[:7]}; the verifier judges the Head the "
                          "worker reported")
        ops.check_cap(args.dry_run)
    elif is_sha(ref) and not args.dry_run:
        why = ops.dirty_reason(folder)
        if why:
            raise Refused(f"the verifier's folder {rel} is not clean ({why}); it cannot move to {ref[:7]}")
        ops.check_cap(args.dry_run)  # before the folder moves
        ok, error = ops.checkout(folder, ref)
        if not ok:
            raise Refused(f"git checkout of {ref[:7]} in {rel} failed: {error}", 1)
        # the branch moves with the folder, so the folder and its branch go once this verdict is recorded
        ops.move_branch(f"worktree-{folder}", ref)
    else:
        ops.check_cap(args.dry_run)


def revision_options(task, ctx: VerifyContext, ops: VerifyOps, args, entry, name):
    """(the model the resumed verifier keeps, the options of its resume)."""
    tid, revision = task["id"], revision_of(task)
    kept = entry.get("model") or session_model(task, entry.get("id")) or "unknown"
    if args.model or ctx.verifier_by_tier:
        ops.error_line(f"note: the resumed verifier keeps model {kept}; --model and [models.verifier_by_tier] choose the "
                       f"model of a new verifier only (run.py verify {tid} --again starts one)")
    chosen = ops.verifier_model((stored_choice(task) or {}).get("tier") or ops.tier_choice())
    return ops.resume_options(f"{name}-r{revision}", None if kept == "unknown" else kept,
                              chosen["effort"] if chosen and chosen["model"] == kept else None)


def resume_verifier(task, ops: VerifyOps, phase, attempt, name, folder, entry, options, brief_path):
    """`claude --bg --resume` the kept verifier with the pointer to its brief, and record the session it goes on under.
    Returns (the old session id, the new entry or None)."""
    tid, revision = task["id"], revision_of(task)
    s = entry_session(task, ops, entry)
    if s.row.get("pid"):
        ops.stop_session(s.sid)
        if not ops.wait_for_exit(s):
            raise Refused(f"the verifier {s.describe()} did not exit after claude stop; run run.py verify {tid} again", 1)
    pointer = f"rkit: task {tid} attempt {attempt} revision {revision}: read {brief_path} and follow it."
    ops.mark_launching({"kind": "verify", "attempt": attempt, "name": name, "worktree": folder,
                        "model": entry.get("model") or session_model(task, entry["id"]), **ops.plugin_field(),
                        "resumed_from": s.sid, "revision": revision})
    called = ops.clock()
    out = ops.resume(entry["sessionId"], options, pointer, folder)
    if not out.ok:
        ops.note_failed_start()
        raise Refused(f"claude --resume of the verifier failed: {first_line(out.stderr.strip() or out.stdout.strip())}; "
                      f"in a minute, run.py verify {tid} --again starts a new verifier", 1)
    new = out.sid or ops.new_row(folder, called, {s.sid})
    ops.forget_stopped(s.sid)
    added = ops.record_resumed(attempt, s, new) if new and new != s.sid else None
    ops.write({"phase": phase}, unset=("launching",))
    return s.sid, added


def verify_resume(task, ctx: VerifyContext, ops: VerifyOps, args, attempt, rows, worker, ref, entry, role, ci=False):
    """verify in a revision (#127): resume the attempt's kept verifier on the new head, with a short revision brief. With
    seat own its folder moves to the new head first; with seat task the folder is already there, once the worker's turn
    is over. The resume makes a new session id, recorded as the next entry of the chain."""
    tid, revision = task["id"], revision_of(task)
    phase = ops.next_phase("verify")
    name, folder = entry.get("name") or entry["worktree"], entry["worktree"]
    mine, marks = revision_marks(rows, attempt)
    old = mail.field_line(mine[marks[-1]]["body"], "Head") if marks else ""
    judged = [r for r in task_rows(rows, attempt, "verify", history=True) if r.get("author") == name and ctx.verdict_of(r)]
    place_revision(task, ctx, ops, args, folder, ref)
    if ci:
        push_ci_ref(task, ctx, ops, attempt, ref, args.dry_run)
    text = ops.render_revision(attempt, revision, name, folder, old, ref, worker, judged[-1] if judged else None, role)
    options = revision_options(task, ctx, ops, args, entry, name)
    brief = f"task-{tid}-{attempt}-verify-r{revision}.md"
    if args.dry_run:
        ops.error_line(f"claude --bg --resume {entry.get('sessionId')} "
                       + " ".join(shlex.quote(a) if a.startswith("{") else a for a in options) + f" <pointer to {brief}>")
        return show_dry_run(ctx, ops, attempt, name, text)
    ops.clear_report(folder, name)
    brief_path = ops.write_brief(brief, text)
    sid, added = resume_verifier(task, ops, phase, attempt, name, folder, entry, options, brief_path)
    ops.say("verifying", f"resumed verifier {sid}" + (f" as {added['id']}" if added else "") + f" for revision {revision}, ref {ref}"
            + (f" (from {old[:7]})" if is_sha(old) else "") + f" seat {folder}; brief {brief_path}", attempt=attempt, session=name)


# ------------------------------------------------------------------ revise

def stash_leftovers(task, ops: VerifyOps, attempt):
    """A verifier that ran in the task worktree changed tracked files or left untracked ones that are not ignored: put
    them aside in one named stash, so the worker resumes in a clean tree and close and cleanup see one. A stash deletes no
    file. Prints verifier-leftovers with the stash's name."""
    tid = task["id"]
    entry = newest_entry(task, "verify", attempt)
    if not (entry and entry.get("worktree") and ops.is_task_folder(entry["worktree"])):
        return
    changed = ops.changed_files(f"task-{tid}")
    if not changed:
        return
    label = f"rkit: verifier leftovers #{tid} attempt {attempt} revision {revision_of(task)}"
    ok, error = ops.stash(label)
    if not ok:
        raise Refused(f"the verifier left changes in .claude/worktrees/task-{tid} ({files_text([c[3:] for c in changed], 5)}), "
                      f"and git stash failed: {error}; put them aside by hand", 1)
    ops.say("verifier-leftovers", f"stashed {len(changed)} changed file{'s' * (len(changed) != 1)} of the verifier in task-{tid} as "
            f"\"{label}\" ({files_text([c[3:] for c in changed], 5)}); the verify method calls such a change a verifier error",
            f"git -C .claude/worktrees/task-{tid} stash list shows it", attempt=attempt)


def drop_findings(lines, drops):
    """([(F<n>, line)] to send, [(F<n>, line, reason)] that the Manager drops). F<n> is the n-th blocking line of the verdict.
    A revision needs one finding at least: a Manager never passes a failed change alone."""
    numbered = {f"F{i}": line for i, line in enumerate(lines, 1)}
    why = {}
    for finding, reason in drops:
        reason = " ".join(reason.split())
        if finding not in numbered or finding in why or not reason:
            raise Refused(f"--drop {finding}: give each dropped finding once, with a reason; the verdict has {', '.join(numbered)} "
                          "(F<n> is its n-th blocking: line)")
        why[finding] = reason
    if lines and len(why) == len(numbered):
        raise Refused("--drop names every finding, so nothing is left to fix, and a Manager does not pass a failed change: keep "
                      "one, or ask the owner with run.py decide")
    return ([(f, line) for f, line in numbered.items() if f not in why],
            [(f, numbered[f], reason) for f, reason in why.items()])


def finding_steer(row, lines, number, premise=None, ids=None):
    """The body of a revision's one `finding` steer: a summary line, then each blocking line of the verifier's row as
    `F<n>: <line>`, after a `P0: premise: <sentence>` line when the Manager wrote a premise (the worker tests it before the fixes).
    The worker's one ack names each F<n> and P0 (mailbox.finding_ack_body)."""
    count = f"{len(lines)} blocking finding{'s' * (len(lines) != 1)}" + (" and the premise P0, to test first" if premise else "")
    return (f"Steer: {count} of verify #{row['id']}; fix each, and ack this steer once with one line per finding\n"
            f"Kind: finding\nRevision: {number} (verify #{row['id']})\n"
            + (f"P0: premise: {premise}\n" if premise else "")
            + "".join(f"{f}: {line}\n" for f, line in zip(ids or [f"F{i}" for i in range(1, len(lines) + 1)], lines)))


def revisable(task, ops: VerifyOps, args):
    """(attempt, result rows, premise meta) of a task that `revise` accepts, else the refusal."""
    tid = task["id"]
    ops.restore_sessions()
    orders = ops.orders()
    if orders.stop:
        raise Refused(f"standing orders say {orders.stop_line!r}; revise nothing", 3)
    attempt = ops.refuse_unless_running()
    rows = ops.rows()
    if task_phase(task, rows) != "verdict_failed":
        raise Refused(f"#{tid} is in phase {task_phase(task, rows) or 'none'}, not verdict_failed; a revision follows a "
                      f"verifier's verify-failed verdict that run.py close {tid} recorded")
    ok, why = ops.revision_possible(rows)
    if not ok:
        raise Refused(f"#{tid} attempt {attempt} cannot have a revision: {why}; the old path: "
                      + ops.retry_next(attempt, lead="fix round: "))
    ops.verify_role()  # refused when the attempt's role file is missing or broken, as launch would be
    ops.refuse_unready()  # render_revision never checks: the worker would resume on a brief that lacks it
    premise_meta = ops.premise_gate(rows, args)
    busy = ops.busy_rows("verify", attempt, rows)
    if busy:
        raise Refused(f"the verifier session {busy[0].describe()} is still working in the attempt; run run.py record, and "
                      "revise once its turn is over")
    ops.check_cap(getattr(args, "dry_run", False))
    return attempt, rows, premise_meta


def revise(task, ctx: VerifyContext, ops: VerifyOps, args):
    """A revision (#127): file a `revise` row, move the phase verdict_failed -> running with the revision meta and no
    verdict, file one `finding` steer that lists the blocking lines of the verifier's row as F1..Fn (#133: one row, not
    one per line), and wake the attempt's own worker."""
    tid = task["id"]
    attempt, rows, premise_meta = revisable(task, ops, args)
    row, lines = ops.revise_findings(rows)
    kept, dropped = drop_findings(lines, getattr(args, "drop", None) or [])
    number = revision_of(task) + 1
    worker = newest_entry(task, "task", attempt) or {}
    verifier = newest_entry(task, "verify", attempt) or {}
    stash_leftovers(task, ops, attempt)
    # the revision's report must be new: record never salvages the old one as it
    ops.archive_report(str((task.get("meta") or {}).get("session") or worker.get("name")), number - 1)
    head = head_of((latest_worker(rows, attempt) or {}).get("body") or "") or "None"
    mark = ops.add_row(REVISE, attempt, "manager", "OPEN",
                       f"Revision: {number}\nFrom: verify #{row['id']}\nHead: {head}\n"
                       f"Verifier: {verifier.get('name') or verifier.get('id')}\nWorker: {worker.get('name') or worker.get('id')}\n"
                       + "".join(f"Dropped: {f}: {line} (the Manager: {reason})\n" for f, line, reason in dropped))
    ops.transition("revise", unset=("verdict", "verdict_ref"), revision=number, **premise_meta)
    premise = premise_meta.get("premise")
    filed = ops.file_message(attempt, mail.STEER, "manager", "SENT",
                             finding_steer(row, [line for _, line in kept], number,
                                           None if not premise or premise.startswith(ctx.no_premise) else premise,
                                           ids=[f for f, _ in kept]))
    word = ops.deliver(filed, f"{worker.get('name') or f'task-{tid}-{attempt}'}-r{number}")
    ops.say("revised", f"revision {number} (row #{mark['id']}): {len(kept)} finding{'s' * (len(kept) != 1)} "
            f"({', '.join(f for f, _ in kept) if dropped else f'F1-F{len(kept)}'} in steer #{filed['id']}"
            + "".join(f"; {f} dropped: {reason}" for f, _, reason in dropped)
            + f") sent to {worker.get('name') or worker.get('id')}; "
            f"{DELIVERED[word]}", None if word == "died" else "run.py record", attempt=attempt)
