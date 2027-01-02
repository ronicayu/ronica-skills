"""The rules that close a task and merge it: which verdict counts, what close records, the merge in the local checkout,
the hold that the merge rules put on a change, and `pr-merge`.

A rule reaches the repository, the code host, claude sessions and Taskgraph only through its `ops` argument. run.py passes
the object that does the work; a test passes one that answers from a script."""
import re
from dataclasses import dataclass
from typing import Any, NamedTuple, Protocol

import request_rules as rrules
from host import PR, HostError, first_line
from lifecycle import (APPROVE, BRANCH_LINE, CLOSING, FINISHED, FULL_SHA, HEAD_ANY, OWNER, PASSING, ROUND_FIELDS,
                       WORKTREE_LINE, Refused, awaiting, conflict_next, held_hold, hits_text, hold_of, in_round, is_sha,
                       latest_worker, owner_only, recorded_sessions, round_redo, tail_or_none, task_branch, task_phase, task_rows,
                       tokens_text, unlabelled_next, unmerged, verdict_of, verifier_rows, wanted_attempt)

HOLD_LABEL = "agentic-team:hold"
NEUTRAL_HOLD_LABEL = "needs-owner-approval"  # [merge] neutral_requests
HOLD_OPTIONS = [{"key": "approve", "label": "Approve this diff"},
                {"key": "back", "label": "Send it back to the worker (say why in the note)"}]
OVERRIDE_RANK = {"verify-blocked": 0, "check-only": 1, "test-verified": 2, "artifact-verified": 3}
EVIDENCE = re.compile(r"https?://\S+|\b\d{6,}\b")


@dataclass(frozen=True)
class CloseContext:
    pr_mode: bool
    dry_run: bool
    readonly: bool
    remote: str
    method: str
    rounds_cap: int
    hold_label: str = HOLD_LABEL
    neutral: bool = False  # [merge] neutral_requests


class CloseOptions(NamedTuple):
    """The options of `run.py close`."""
    verdict: str | None
    override_verifier: str | None
    ran: str | None
    ref: str | None


class Judged(NamedTuple):
    """What close decided about the verdict and the output it is for."""
    level: str
    manual: bool
    override: tuple[str, dict] | None  # (the verifier's level, its row)
    ref: str
    branch: str
    carried: str | None  # why the verdict of the round's verified head carries over


class Diff(NamedTuple):
    sha: str
    target: str
    hits: list[str]
    patch: str


class Squash(NamedTuple):
    commit: str | None
    why: str  # what kept the change from being applied


class RepoOps(Protocol):
    """What holds and merges ask about the repository and the owner's answers."""
    def orders(self) -> Any: ...
    def commit_of(self, ref: str) -> str | None: ...
    def is_ancestor(self, commit: str, of: str) -> bool: ...
    def read_task(self, tid: int) -> dict: ...
    def request_label(self, number: int) -> str: ...
    def change_of(self, target: str, sha: str) -> tuple[str, str]: ...
    def rule_hits(self, before: str, after: str) -> tuple[list[str], str]: ...
    def hold_answer(self, hold: dict) -> Any: ...


class HoldOps(RepoOps, Protocol):
    """One task's hold."""
    def rules_target(self, target_branch: str | None = None) -> str: ...
    def owner_question(self, key: dict[str, str]) -> int | None: ...
    def ask_owner(self, title: str, notes: str, options: list[dict[str, str]], default: str, key: dict[str, str]) -> int: ...
    def withdraw_question(self, did: int, why: str) -> None: ...
    def first_time_held(self, patch: str) -> bool: ...
    def hold_back_writes(self) -> None: ...
    def set_label(self, number: int, label: str, on: bool) -> None: ...
    def refresh_gate(self) -> None: ...
    def write(self, meta: dict[str, Any] | None = None, unset: tuple[str, ...] | None = None) -> None: ...
    def say(self, event: str, detail: str, next: str | None = None, attempt: int | None = None,
            session: str | None = None) -> None: ...


class MergeBranchOps(HoldOps, Protocol):
    """The merge of a task's branch in the local checkout."""
    def checkout_dirty(self) -> bool: ...
    def checkout_branch(self) -> str: ...
    def checkout_head(self) -> str: ...
    def merge_into_checkout(self, message: str, source: str) -> bool: ...
    def abort_merge(self) -> None: ...
    def branch_gate(self, branch: str) -> None: ...
    def mark_merge(self, head: str, by: str) -> None: ...
    def mark_merged(self, by: str) -> None: ...
    def cleanup(self) -> None: ...
    def decision(self, text: str) -> str: ...


class CloseOps(MergeBranchOps, Protocol):
    def results(self) -> list[dict]: ...
    def restore_sessions(self) -> None: ...
    def running_attempt(self) -> int: ...
    def worker(self, attempt: int) -> tuple[list[dict], dict]: ...
    def verify_kind(self, strict: bool = True) -> str: ...
    def round_carry(self, head: str | None) -> str | None: ...
    def approved_after_all(self) -> bool: ...
    def verifier_reasons(self, head: str | None) -> list[str]: ...
    def unlabelled_failure(self, row: dict) -> str | None: ...
    def branch_at(self, attempt: int, worker: dict | None, ref: str) -> tuple[str, str]: ...
    def test_edits(self, ref: str) -> list[str]: ...
    def same_change(self, old: str, new: str) -> tuple[bool, str]: ...
    def check_request_branch(self) -> None: ...
    def verifier_busy(self, attempt: int, rows: list[dict]) -> bool: ...
    def stash_leftovers(self, attempt: int) -> None: ...
    def next_phase(self, event: str) -> str: ...
    def add_result(self, attempt: int, status: str, body: str) -> None: ...
    def count_model_check(self) -> None: ...
    def listed_session(self, sid: str) -> Any: ...
    def worker_session(self, attempt: int) -> Any: ...
    def find_tokens(self, sid: str, row: Any) -> str | tuple[int, ...]: ...
    def record_tokens(self, value: str) -> None: ...
    def report_tokens(self, attempt: int, sid: str) -> None: ...
    def unclosed_next(self, level: str, attempt: int, kind: str) -> str: ...
    def revision_possible(self) -> bool: ...
    def say_findings(self, attempt: int) -> None: ...
    def verifier_seat(self, attempt: int) -> str | None: ...
    def post_verdict(self, attempt: int, level: str, ref: str, kind: str) -> None: ...
    def stop_live(self, attempt: int, branch: str) -> None: ...
    def drop_verifier_folders(self, keep: str | None = None) -> None: ...
    def drop_ci_refs(self) -> None: ...
    def adds_nothing(self, base: str, ref: str) -> bool: ...
    def target_ref(self) -> str: ...
    def finish_merged(self) -> None: ...
    def publish(self, branch: str, head: str) -> bool: ...
    def report_ready(self) -> None: ...


class PrMergeOps(rrules.MergeOps, RepoOps, Protocol):
    """`pr-merge`: the tasks are those of the members."""
    def tasks(self) -> list[dict]: ...
    def lock_task(self, tid: int) -> None: ...
    def settle_launch(self, tid: int) -> None: ...
    def base_ref(self, branch: str) -> str: ...
    def merge_base(self, first: str, second: str) -> str: ...
    def fetch_branch(self, branch: str) -> None: ...
    def request_branch(self, task: dict) -> str: ...
    def foreign_rebase(self, task: dict, sha: str) -> bool: ...
    def squash(self, onto: str, sha: str, message: str) -> Squash: ...
    def changed_between(self, before: str, after: str) -> list[str]: ...
    def mark_merge(self, task: dict, head: str, by: str, batch: dict | None = None) -> None: ...
    def unmark_merge(self, task: dict) -> None: ...
    def fail(self) -> None: ...
    def say(self, event: str, detail: str, next: str | None = None, task: int | None = None) -> None: ...


# ------------------------------------------------- the verdict

def choose_verdict(task, ops: CloseOps, options: CloseOptions, rows, attempt, ref):
    """(level, manual, override) from the verifier's verdict V and the --verdict and --override-verifier options."""
    tid, reason = task["id"], options.override_verifier
    found = [r for r in verifier_rows(rows, attempt) if verdict_of(r)]
    if any(r.get("author") == OWNER for r in found) and ops.approved_after_all():
        found = [r for r in found if r.get("author") != OWNER]
    if not found:
        return verdict_without_verifier(task, ops, options, rows, attempt, ref)
    last, level = found[-1], verdict_of(found[-1])
    assert level is not None
    if not options.verdict or options.verdict == level:
        problem = ops.unlabelled_failure(last)
        if problem:
            raise Refused(unlabelled_next(tid, problem))
        return level, False, None
    if not reason:
        raise Refused(f"verifier {last['author']} said {level} (result #{last['id']}); to change it, pass "
                      f'--override-verifier "<reason>" with evidence in --ran, or run run.py verify {tid} --again')
    wanted = options.verdict
    if wanted not in ("verify-failed", "verify-blocked"):
        if level == "verify-failed":
            raise Refused("a verify-failed verdict needs " + (f"a new round ({round_redo(task)})" if in_round(task)
                                                              else f"a fix round (run.py launch {tid})") + ", not an override")
        if OVERRIDE_RANK[wanted] > OVERRIDE_RANK.get(level, -1) and not EVIDENCE.search(options.ran or ""):
            raise Refused(f"an upgrade from {level} to {wanted} needs evidence in --ran: a CI run id or URL, or an artifact link")
    return wanted, True, (level, last)


def verdict_without_verifier(task, ops: CloseOps, options: CloseOptions, rows, attempt, ref):
    """The Manager's --verdict where no verifier gave one."""
    tid = task["id"]
    if options.override_verifier:
        raise Refused(f"#{tid} has no verifier verdict to override; pass --verdict alone")
    if options.verdict in (None, *CLOSING) and (reasons := ops.verifier_reasons(ref)):
        raise Refused(f"#{tid} has no verifier verdict and needs one: {'; '.join(reasons)}; run run.py verify {tid}")
    if not options.verdict:
        wt = tail_or_none(WORKTREE_LINE.search(latest_worker(rows, attempt)["body"])) or "the worker's worktree"
        raise Refused(f"#{tid} has no verifier verdict; rerun VERIFY in {wt} and pass --verdict L, "
                      f"or run run.py verify {tid}")
    return options.verdict, True, None


def judge_close(task, ops: CloseOps, options: CloseOptions, rows, attempt, worker):
    """The verdict of this close and the commit it is for. A round's PASS with the same change as round_from, and no
    verifier verdict or --verdict, keeps round_verdict."""
    tid, meta = task["id"], task.get("meta") or {}
    branch_line = tail_or_none(BRANCH_LINE.search(worker["body"]))
    head = tail_or_none(HEAD_ANY.search(worker["body"]))
    carried = (ops.round_carry(head) if not options.verdict and not [r for r in verifier_rows(rows, attempt)
                                                                    if verdict_of(r)] else None)
    ref = options.ref or head
    if not carried:
        level, manual, override = choose_verdict(task, ops, options, rows, attempt, ref)
    if not ref:
        raise Refused(f"no Head: in result #{worker['id']}; pass --ref")
    branch, moved = branch_line or task_branch(tid), None
    if is_sha(ref):
        branch, new = ops.branch_at(attempt, worker, ref)
        if new != ref:
            moved, ref = ref, new
    if carried and ((options.ref and ops.commit_of(options.ref) != ops.commit_of(str(head)))
                    or not ops.round_carry(ref)):
        carried = None  # the carry covers the worker's Head only; another ref needs a verdict
        level, manual, override = choose_verdict(task, ops, options, rows, attempt, ref)
    elif carried:
        level, manual, override = str(meta["round_verdict"]), False, None
    if moved:
        ops.say("rebased", f"same change at {ref[:7]} (verified at {moved[:7]}); verdict_ref moves", attempt=attempt)
    return Judged(level, manual, override, ref, branch, carried)


def refuse_unjudged_tests(task, ops: CloseOps, rows, attempt, ref):
    """Refuse a verifier's verdict for a change it did not judge, when that change edits existing tests."""
    edited = ops.test_edits(ref)
    if not edited:
        return
    row = [r for r in verifier_rows(rows, attempt) if verdict_of(r) and r.get("author") != OWNER][-1]
    judged = tail_or_none(HEAD_ANY.search(row.get("body") or ""))
    if (not is_sha(judged)
            or ops.commit_of(judged) != ops.commit_of(ref) and not ops.same_change(judged, ref)[0]):
        shown = judged[:7] if is_sha(judged) else "no commit"
        raise Refused(f"the verifier judged {shown}, and {ref[:7]} is another change that "
                      f"edits existing tests or test configuration: {hits_text(edited, 10)}; run run.py verify {task['id']} --again --ref {ref[:12]}")


# ------------------------------------------------- what close records

def manual_body(judged: Judged, options: CloseOptions):
    level, ref, override = judged.level, judged.ref, judged.override
    if override:
        return (f"Verdict: {level}\nOverrides: {override[0]} (result #{override[1]['id']} by {override[1]['author']})\n"
                f"Reason: {options.override_verifier}\nRan: {options.ran or 'not stated'}\nHead: {ref}")
    return f"Verdict: {level}\nRan: {options.ran or 'not stated'}\nHead: {ref}"


def record_manual_verdict(ops: CloseOps, options: CloseOptions, judged: Judged, rows, attempt):
    """The verify row of a verdict that the Manager gave."""
    status = {"verify-failed": "ISSUES", "verify-blocked": "BLOCKED"}.get(judged.level, "PASS")
    body = manual_body(judged, options)
    earlier = [r for r in task_rows(rows, attempt, "verify") if r.get("author") == "manager"]
    if not (earlier and earlier[-1]["status"] == status and earlier[-1]["body"] == body):
        ops.add_result(attempt, status, body)
    if judged.override:
        ops.say("override", f"{judged.override[0]} by {judged.override[1]['author']} -> {judged.level}; "
                f"{options.override_verifier}", attempt=attempt)


def record_carried_verdict(task, ops: CloseOps, judged: Judged, rows, attempt):
    """The verify row of a verdict that carries over from the round's verified head."""
    meta = task["meta"]
    body = (f"Verdict: {judged.level}\nCarried: {meta['round_from']} ({meta.get('round')} round: {judged.carried})\n"
            f"Head: {judged.ref}\n")
    earlier = [r for r in task_rows(rows, attempt, "verify") if r.get("author") == "manager"]
    if not (earlier and earlier[-1]["body"] == body):
        ops.add_result(attempt, "PASS", body)


def record_verdict(task, ops: CloseOps, options: CloseOptions, judged: Judged, rows, attempt, passing, phase):
    if judged.manual:
        record_manual_verdict(ops, options, judged, rows, attempt)
    if judged.carried:
        record_carried_verdict(task, ops, judged, rows, attempt)
    if passing and not judged.carried:
        ops.count_model_check()
    ops.write({"verdict": judged.level, "verdict_ref": judged.ref, "phase": phase},
              unset=ROUND_FIELDS if passing and in_round(task) else ())


def close_tokens(task, ops: CloseOps, attempt):
    """The `tokens` line of close: of the session run.py recorded for this attempt, else of the worker's row."""
    entry = next((e for e in reversed(recorded_sessions(task)) if e.get("kind") == "task" and e.get("attempt") == attempt
                  and e.get("id")), None)  # an adopted attempt has an entry with no id
    if entry:  # the session run.py recorded for this attempt, and its row if claude still lists it
        sid, row = entry["id"], ops.listed_session(entry["id"])
    else:  # an unrecorded row in the task folder is the current attempt's
        row = ops.worker_session(attempt)
        sid = row.sid if row else ""
    if not entry and not row:
        ops.say("tokens", "no session recorded; none recorded")
    elif not entry:
        found = ops.find_tokens(sid, row.row)
        if isinstance(found, str):
            ops.say("tokens", f"{found}; none recorded", session=sid or None)
        else:
            ops.record_tokens(f"{found[0]}/{found[1]}")
            ops.say("tokens", "worker " + tokens_text(found), session=sid or None)
    else:
        ops.report_tokens(attempt, sid)


def not_closed(ops: CloseOps, attempt, level, ref, kind):
    """A verdict that does not close the task."""
    ops.say("verdict", f"{level}; not closed", ops.unclosed_next(level, attempt, kind), attempt=attempt)
    if level == "verify-failed":
        ops.say_findings(attempt)
    ops.post_verdict(attempt, level, ref, kind)
    keep = ops.verifier_seat(attempt) if level == "verify-failed" and ops.revision_possible() else None
    ops.drop_verifier_folders(keep=keep)


# ------------------------------------------------- close

def no_change(task, ctx: CloseContext, ops: CloseOps, ref):
    """The base the verified head `ref` adds nothing to, or None. The base is the task's base meta when it is an
    ancestor of ref, else the fetched target in pr mode. A task with no commit beyond its base has nothing to merge
    or publish: a host refuses a request with no commits."""
    if not is_sha(ref):
        return None
    base = str((task.get("meta") or {}).get("base") or "")
    if not (base and ops.is_ancestor(base, ref)):
        if not ctx.pr_mode:
            return None
        base = ops.target_ref()
    return base if ops.adds_nothing(base, ref) else None


def close_no_change(ops: CloseOps, attempt, ref, base):
    """Record a task with no commit beyond `base` as merged, without a merge, a push or a request."""
    ops.mark_merged("no-change")
    ops.say("no-change", f"{ref[:7]} holds no commit beyond {(ops.commit_of(base) or base)[:7]}; "
            "nothing to merge or publish; recorded merged_by=no-change", attempt=attempt)
    ops.cleanup()


def resume_close(task, ctx: CloseContext, ops: CloseOps):
    """A closed task that waits for its merge (phase awaiting_merge, or a 0.18.0 task done and not merged): run the merge
    step again, or the publish step in pr mode."""
    ref = str(task["meta"]["verdict_ref"])
    attempt = wanted_attempt(task) or 1
    worker = latest_worker(ops.results(), attempt)
    local = (tail_or_none(BRANCH_LINE.search(worker["body"])) if worker else None) or task_branch(task["id"])
    held = task["meta"].get("caught_up_from") if ctx.pr_mode else None
    if held and ops.commit_of(f"refs/heads/{local}") == held:
        branch, now = local, ref  # the host rebased the request to verdict_ref; the local branch keeps the old head
    else:
        branch, now = ops.branch_at(attempt, worker, ref)
    if now != ref:
        ops.say("rebased", f"same change at {now[:7]} (verified at {ref[:7]}); verdict_ref moves", attempt=attempt)
        ops.write({"verdict_ref": now})
    ops.stop_live(attempt, branch)
    base = no_change(task, ctx, ops, now)
    if base:
        close_no_change(ops, attempt, now, base)
    elif ctx.pr_mode:
        ops.say("resumed", "closed earlier; continuing at publish", attempt=attempt)
        if ops.publish(branch, now):
            ops.post_verdict(attempt, str(task["meta"]["verdict"]),
                             str(task["meta"].get("verdict_ref") or now), ops.verify_kind(strict=False))
    else:
        ops.say("resumed", f"closed earlier; continuing at the merge of {branch}", attempt=attempt)
        merge_branch(task, ctx, ops, branch)
    ops.report_ready()


def publish_closed(task, ctx: CloseContext, ops: CloseOps, judged: Judged, attempt, kind):
    """pr mode: publish what close verified, ask the merge rules about it, and put the verdict on the request."""
    branch, ref = judged.branch, judged.ref
    if not task["meta"].get("pr"):
        ops.branch_gate(branch)  # until publish opens the request
    published = ops.publish(branch, ref)
    if not task["meta"].get("merged_at"):
        check_hold(task, ctx, ops, str(task["meta"].get("verdict_ref") or ref))
        sync_label(task, ctx, ops)
    if published:
        ops.post_verdict(attempt, judged.level, str(task["meta"].get("verdict_ref") or ref), kind)


def closed_and_merge(task, ctx: CloseContext, ops: CloseOps, judged: Judged, attempt, kind):
    """A passing verdict. The task is done when its change is merged. Until then it stays in progress with phase
    awaiting_merge, so the tasks that depend on it do not get ready."""
    level, ref, branch, carried = judged.level, judged.ref, judged.branch, judged.carried
    ops.stop_live(attempt, branch)
    ops.drop_verifier_folders()
    ops.drop_ci_refs()
    ops.say("closed", f"{level} at {ref}; branch {branch}"
            + (f"; the verdict of the round's verified head carries over: {carried}" if carried else ""), attempt=attempt)
    base = no_change(task, ctx, ops, ref)
    if not is_sha(ref):
        ops.finish_merged()
        ops.cleanup()
    elif base:
        close_no_change(ops, attempt, ref, base)
    elif ctx.pr_mode:
        publish_closed(task, ctx, ops, judged, attempt, kind)
    else:
        merge_branch(task, ctx, ops, branch)


def check_and_record(task, ctx: CloseContext, ops: CloseOps, options: CloseOptions, judged: Judged, rows, attempt, passing):
    """The last refusals of a close, then the first writes: the leftovers of the worktree and the verdict."""
    if passing and is_sha(judged.ref) and not judged.carried and (judged.override or not judged.manual):
        refuse_unjudged_tests(task, ops, rows, attempt, judged.ref)
    if ctx.pr_mode and passing and is_sha(judged.ref):  # a close that will publish: refuse before the stash, the verdict, a stop
        ops.check_request_branch()
    if not ops.verifier_busy(attempt, rows):  # after every refusal: a verifier in the task worktree left changes
        ops.stash_leftovers(attempt)
    phase = ops.next_phase(("close_waits" if is_sha(judged.ref) else "close_merged") if passing else "close_failed")
    record_verdict(task, ops, options, judged, rows, attempt, passing, phase)


def close(task, ctx: CloseContext, ops: CloseOps, options: CloseOptions):
    """`run.py close`: record the verdict, and on a passing one merge or publish."""
    meta = task.get("meta") or {}
    if unmerged(task):
        return resume_close(task, ctx, ops)
    if awaiting(task) and not meta.get("abandoned"):  # merged, or closed outside git, and not done yet
        ops.finish_merged()
        ops.say("closed", "closed earlier; marked it done", attempt=wanted_attempt(task))
        ops.cleanup()
        return
    ops.restore_sessions()
    attempt = ops.running_attempt()
    rows, worker = ops.worker(attempt)
    kind = ops.verify_kind()
    judged = judge_close(task, ops, options, rows, attempt, worker)
    passing = judged.level in PASSING[kind]
    check_and_record(task, ctx, ops, options, judged, rows, attempt, passing)
    close_tokens(task, ops, attempt)
    if not passing:
        not_closed(ops, attempt, judged.level, judged.ref, kind)
        return
    closed_and_merge(task, ctx, ops, judged, attempt, kind)
    ops.report_ready()


# ------------------------------------------------- the local merge

def checkout_target(ctx: CloseContext, ops: MergeBranchOps, orders, tid):
    """(the branch of the main checkout that takes the merge, or "", why the merge waits, the next step or None)."""
    if orders.stop:
        return "", "; not merged during a pause", None
    if not orders.merge:
        return "", "", f"merge it, then run.py merged {tid} --by operator"
    if ops.checkout_dirty():
        return "", "; main checkout is not clean", None
    target, wanted = ops.checkout_branch(), ops.rules_target().removeprefix("refs/heads/")
    if orders.rules["enabled"] and target and wanted not in (target, "HEAD"):  # the rules judged a merge into `wanted`
        return "", f"; main checkout is on {target}, not on {wanted}", None
    return target, "; main checkout is detached", None


def merge_branch(task, ctx: CloseContext, ops: MergeBranchOps, branch):
    """Merge the task's branch into the branch of the main checkout, when the orders and the merge rules let it."""
    tid = task["id"]
    orders = ops.orders()
    source = branch
    if orders.rules["enabled"]:
        source = ops.commit_of(branch) or str(task["meta"].get("verdict_ref"))  # merge the commit that was checked
        if check_hold(task, ctx, ops, source):
            ops.branch_gate(branch)
            return
    target, why, hint = checkout_target(ctx, ops, orders, tid)
    if not target:  # the merge waits
        ops.branch_gate(branch)
        ops.say("ready-to-merge", f"branch {branch}{why}", hint)
        return
    ops.mark_merge(str(task["meta"].get("verdict_ref") or ""), "manager")
    message = f"Merge: {task['title']}" if ctx.neutral else f"Merge {branch} (task #{tid})"
    if ops.merge_into_checkout(message, source):
        ops.mark_merged("manager")
        ops.say("merged", f"{branch} into {target} at {ops.checkout_head()}")
        ops.cleanup()
        return
    ops.abort_merge()
    ops.write(unset=("merge_requested",))
    ops.branch_gate(branch)
    ops.say("conflict", f"merging {branch} into {target} conflicted; merge aborted",
            conflict_next(task, ctx.rounds_cap, ops.decision(f"Resolve merge of {branch} into {target}")))


# ------------------------------------------------- holds

def covers(hold, hits, patch):
    """A hold, and so an approval, is for one diff and the rules it hit."""
    return hold.get("patch_id") == patch and set(hits) <= set(hold.get("hits") or [])


def waits_for_parent(task, ops: RepoOps, target):
    """The dependency that the task is stacked on and whose change `target` does not hold yet, or None."""
    base = ops.commit_of(str((task.get("meta") or {}).get("base") or ""))
    if not base or ops.is_ancestor(base, target):
        return None
    for dep in task.get("depends_on") or []:
        found = ops.read_task(dep["id"])
        if found["type"] == "task" and not (found.get("meta") or {}).get("abandoned") and (
                found["status"] not in FINISHED or unmerged(found)):
            return dep["id"]
    return None


def diff_under_rules(task, ops: HoldOps, ref, target_branch):
    """The Diff that the merge rules judge, or the hold of a change that waits or cannot be read."""
    tid = task["id"]
    try:
        sha, target = ops.commit_of(ref), ops.rules_target(target_branch)
        if not sha:
            raise Refused(f"{str(ref)[:12]} is not in this clone")
        if parent := waits_for_parent(task, ops, target):
            ops.say("held", f"waits for #{parent}: it is stacked on that change, which has not merged",
                    f"nothing for #{tid}; record goes on when #{parent} is merged")
            return {"hits": [f"waits for #{parent}"], "state": "waits"}
        before, after = ops.change_of(target, sha)
        hits, patch = ops.rule_hits(before, after)
    except (Refused, HostError) as exc:
        ops.say("held", f"the merge rules cannot read the diff, so nothing merges: {first_line(str(exc))}",
                "fix the cause and run.py record")
        return {"hits": ["diff not read"], "state": "unknown"}
    return Diff(sha, target, hits, patch)


def ask_about_hold(task, ops: HoldOps, old, same, diff: Diff, key):
    """The record of a hold that has no answer yet, with its question. A question about another diff is withdrawn."""
    tid = task["id"]
    if old.get("decision") and not same:
        ops.withdraw_question(old["decision"], "the diff changed")
    did = ops.ask_owner(f"Merge #{tid} ({task['title']})? The merge rules hold it",
                        "Rules hit:\n" + "\n".join(f"- {h}" for h in diff.hits)
                        + f"\n\nHead: {diff.sha}\nSee it: git diff {diff.target}...{diff.sha}\nAn approval is for this diff only.",
                        HOLD_OPTIONS, "back", key)
    if did != old.get("decision"):
        return {"hits": diff.hits, "patch_id": diff.patch, "head": diff.sha, "decision": did, "labelled": bool(old.get("labelled"))}
    return dict(old)


def hold_for_owner(task, ctx: CloseContext, ops: HoldOps, old, diff: Diff):
    """The hold of a diff that hits a rule: None when the owner approved it, else the hold."""
    tid, hits, patch = task["id"], diff.hits, diff.patch
    same, key = covers(old, hits, patch), {"hold_for": str(tid), "hold_patch": patch}
    answer = ops.hold_answer(old) if same else None
    if not answer and ctx.dry_run and not ops.owner_question(key):
        ops.say("held", f"the merge rules hold it: {hits_text(hits)}; record asks the owner", "run.py record")
        return {"hits": hits, "state": "pending"}
    hold = dict(old) if answer else ask_about_hold(task, ops, old, same, diff, key)
    hold["state"] = {APPROVE: "approved", "back": "back"}.get(answer.choice if answer else "", "pending")
    if (ctx.readonly or not ctx.dry_run) and hold != old:
        ops.write({"merge_hold": hold}, unset=())
        ops.refresh_gate()
    if hold["state"] == "approved":
        if old.get("state") != "approved":
            assert answer is not None  # the state is approved only from an answer
            ops.say("hold-approved", f"{hits_text(hits)}: approved by {answer.by}")
        return None
    if ops.first_time_held(patch):
        if answer:
            ops.say("held", f"sent back by {answer.by}: {hits_text(hits)}", "run.py record")
        else:
            ops.say("held", f"held for owner: {hits_text(hits)}", owner_only(hold["decision"], APPROVE, "back"))
    return hold


def check_hold(task, ctx: CloseContext, ops: HoldOps, ref, target_branch=None):
    """None when the merge rules let `ref` merge, else the hold. It records the hold, asks the owner, and takes the
    answer; a read-only run only reports. A diff that cannot be read holds."""
    if not ops.orders().rules["enabled"]:
        return None
    old = hold_of(task)
    diff = diff_under_rules(task, ops, ref, target_branch)
    if isinstance(diff, dict):
        return diff
    if not diff.hits:
        withdraw_hold(task, ctx, ops, "the diff no longer hits a merge rule")
        return None
    return hold_for_owner(task, ctx, ops, old, diff)


def sync_label(task, ctx: CloseContext, ops: HoldOps):
    """pr mode: the request carries the hold label while the task's hold blocks it. A host failure is one warning."""
    hold, number = hold_of(task), (task.get("meta") or {}).get("pr")
    if not ctx.pr_mode or ctx.dry_run or not number or not hold:
        return
    want = bool(held_hold(task))
    if want == bool(hold.get("labelled")):
        return
    try:
        ops.set_label(int(number), ctx.hold_label, want)
    except HostError as exc:
        ops.say("warn", f"{ops.request_label(number)}: the label {ctx.hold_label} was not {'added' if want else 'removed'}: {exc}")
        return
    ops.write({"merge_hold": {**hold, "labelled": want}}, unset=())


def withdraw_hold(task, ctx: CloseContext, ops: HoldOps, why):
    """The task's change is another one now, or gone: close the question, take the label off and drop the hold."""
    hold = hold_of(task)
    if hold and ctx.readonly:
        ops.hold_back_writes()
    if not hold or ctx.dry_run:
        return
    if hold.get("decision"):
        ops.withdraw_question(hold["decision"], why)
    if hold.get("labelled"):
        ops.write({"merge_hold": {**hold, "state": "withdrawn"}}, unset=())
        sync_label(task, ctx, ops)
    ops.write(unset=("merge_hold",))
    ops.refresh_gate()


def report_past_hold(task, ctx: CloseContext, ops: HoldOps, by, landed=None):
    """merged-past-hold: the change merged although a rule held it. `landed` is (before, after) of a merge whose head is
    not the one run.py checked."""
    if not ops.orders().rules["enabled"]:
        return
    hold = hold_of(task)
    answer = ops.hold_answer(hold)
    approved = bool(answer) and answer.choice == APPROVE
    hits = [] if approved else list(hold.get("hits") or [])
    if landed:
        found, patch = ops.rule_hits(*landed)
        hits = [] if approved and covers(hold, found, patch) else found
    if not hits:
        return
    ops.say("merged-past-hold", f"merged by {by} without an approval of that diff: {hits_text(hits)}", "tell the operator")
    if hold and not ctx.dry_run:
        ops.withdraw_question(hold["decision"], f"merged by {by}")
        ops.write({"merge_hold": {**hold, "state": "past"}}, unset=())
        sync_label(task, ctx, ops)


# ------------------------------------------------- pr-merge: the one way the pr-manager merges. It checks the permission
# and the merge rules, marks each member, merges.

def batch_members(given):
    found = []
    for item in given or []:
        number, sep, sha = item.partition(":")
        if not sep or not number.isdigit() or not FULL_SHA.fullmatch(sha.lower()):
            raise Refused(f"--member takes <request number>:<the full head SHA>, not {item!r}")
        found.append((int(number), sha.lower()))
    if len({n for n, _ in found}) != len(found):
        raise Refused("--member names one request twice")
    return found


def task_of_request(ops: PrMergeOps, number):
    label = ops.request_label(number)
    found = [t for t in ops.tasks()
             if str((t.get("meta") or {}).get("pr")) == str(number) and not (t.get("meta") or {}).get("abandoned")]
    if not found:
        raise Refused(f"no task in flight has {label}; record a combined request's members with --member")
    if len(found) > 1:
        raise Refused(f"{label} is the request of {' and '.join('#%d' % t['id'] for t in found)}: one request per task")
    return ops.read_task(found[0]["id"])


def lock_members(ops: PrMergeOps, members):
    """Lock the tasks of the member requests in ascending id and settle their launch marks, as `stage` does."""
    for tid in sorted({task_of_request(ops, number)["id"] for number, _ in members}):
        ops.lock_task(tid)
        ops.settle_launch(tid)


def refuse_held(task, ops: PrMergeOps, before, after):
    """Refuse a change that a merge rule holds and that the owner did not approve."""
    hits, patch = ops.rule_hits(before, after)
    if not hits:
        return
    hold = hold_of(task)
    answer = ops.hold_answer(hold) if covers(hold, hits, patch) else None
    if not answer or answer.choice != APPROVE:
        raise Refused(f"#{task['id']} is held for the owner: {hits_text(hits)}; no approval is for this diff. "
                      "run.py record shows the question")
    ops.say("hold-approved", f"{hits_text(hits)}: approved by {answer.by}", task=task["id"])


def squash_onto(ops: PrMergeOps, at, sha, name):
    """The commit that `git merge --squash <sha>` and a commit on top of `at` give, made without a checkout."""
    made = ops.squash(at, sha, name)
    if made.commit is None:
        raise Refused(f"{name} does not merge onto the members before it: {made.why}; build the batch again without it")
    return made.commit


def refuse_unready_member(task, ctx: CloseContext, ops: PrMergeOps, p: PR, number, sha, batch):
    """Refuse a member that does not wait for its merge, goes elsewhere than the batch, or is not at its verified head."""
    tid, label = task["id"], ops.request_label(number)
    if not unmerged(task):
        raise Refused(f"#{tid} does not wait for its merge (phase {task_phase(task) or 'none'}, verdict "
                      f"{(task.get('meta') or {}).get('verdict') or 'none'}); {label} is not ready")
    if batch and (base := ops.read_request(number).base_branch) != p.base_branch:
        raise Refused(f"{label} of #{tid} goes into {base}, and the batch {ops.request_label(p.number)} into {p.base_branch}; "
                      "build the batch again without it")
    if not ops.commit_of(sha):
        ops.fetch_branch(ops.request_branch(task))
        if not ops.commit_of(sha):
            raise Refused(f"{sha[:7]} of #{tid} is not on {ctx.remote}/{ops.request_branch(task)}")
    pushed = task["meta"].get("pushed")
    if sha != pushed and not (pushed and ops.foreign_rebase(task, sha)):
        raise Refused(f"{sha[:7]} is not the head of {label} that #{tid} was verified at, nor a rebase of it")


def refuse_held_member(task, ops: PrMergeOps, sha, batch, target, at, earlier):
    """With the merge rules on: the member's parent is merged or named before it, and its own change is not held."""
    tid = task["id"]
    parent = waits_for_parent(task, ops, target)
    if parent and parent not in [t["id"] for t in earlier]:
        raise Refused(f"#{tid} waits for #{parent}: it is stacked on that change, which has not merged"
                      + ("; name its request before this one" if batch else ""))
    refuse_held(task, ops, *ops.change_of(at if parent else target, sha))


def check_members(ctx: CloseContext, ops: PrMergeOps, p: PR, members, batch):
    """The tasks of the members, after the merge rules passed each member's own change. A batch must hold what merging its
    members in the given order gives, and nothing else."""
    tasks: list[dict] = []
    rules, target = ops.orders().rules, ops.base_ref(p.base_branch)
    if batch and not ops.commit_of(p.head):
        ops.fetch_branch(p.head_branch)
    at = ops.merge_base(target, p.head) if batch else target
    for number, sha in members:
        task = task_of_request(ops, number)
        label = ops.request_label(number)
        refuse_unready_member(task, ctx, ops, p, number, sha, batch)
        if rules["enabled"]:
            refuse_held_member(task, ops, sha, batch, target, at, tasks)
        if batch:
            at = squash_onto(ops, at, sha, label)
        tasks.append(task)
    if batch and (other := ops.changed_between(at, p.head)):
        raise Refused(f"{ops.request_label(p.number)} is not what its members give when they are merged in this order: "
                      f"{', '.join(other[:5])}" + (f" and {len(other) - 5} more" if len(other) > 5 else "")
                      + "; build the batch again from the pinned heads, in the order of --member, with nothing added")
    return tasks


def merge_members(ctx: CloseContext, ops: PrMergeOps, p: PR, members, batch, number, head, method, label):
    """Mark every member, merge the request on the host, and say what came of it."""
    lock_members(ops, members)
    tasks = check_members(ctx, ops, p, members, batch)
    for task, (_, sha) in zip(tasks, members):
        ops.mark_merge(task, sha, "pr-manager", {"number": number, "head": head} if batch else None)
    ok, why, landed = rrules.merge_request(number, method, head, ops)
    named = " ".join(f"#{t['id']}" for t in tasks)
    if ok:
        ops.say("pr-merged", f"{label} merged ({method}) at head {head[:7]}; tasks {named}", "run.py record")
        return
    if landed is False:
        for task in tasks:
            ops.unmark_merge(task)
    ops.say("merge-failed", f"{label}: {why}" + ("" if landed is False else "; it may still merge, or "
            "the host cannot say"), "fix the cause (permission, protection, method, a moved head) and run it again")
    ops.fail()


def pr_merge(ctx: CloseContext, ops: PrMergeOps, number, head, method=None, member=None):
    """`run.py pr-merge`."""
    if not ctx.pr_mode:
        raise Refused("pr-merge needs [merge] mode = \"pr\"")
    if ops.orders().stop:
        raise Refused(f"standing orders say {ops.orders().stop_line!r}; merge nothing", 3)
    orders, label = ops.orders(), ops.request_label(number)
    head = head.lower()
    if not FULL_SHA.fullmatch(head):
        raise Refused("--head takes the full head SHA")
    members = batch_members(member)
    p = ops.read_request(number)
    if p.state == "MERGED" and p.head == head:
        ops.say("pr-merged", f"{label} is merged already at {head[:7]}; nothing to do", "run.py record")
        return
    if p.state != "OPEN":
        raise Refused(f"{label} is {p.state.lower()}, not open")
    if p.head != head:
        raise Refused(f"{label} is at {p.head[:7]}, not {head[:7]}: its head moved")
    if not (orders.level != "none" or orders.pr_manager):
        raise Refused("nothing allows this merge: the standing orders have no approved `MERGE:` line (for a pr-manager, "
                      "`MERGE: pr-manager`)")
    batch = bool(members)
    members = members or [(number, head)]
    merge_members(ctx, ops, p, members, batch, number, head, method or ctx.method, label)
