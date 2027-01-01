"""The rules for a task's pull or merge request: how run.py publishes it and catches it up with its target, what its state
on the code host means, and when run.py merges it.

A rule reaches the repository, the code host and Taskgraph only through its `ops` argument. run.py passes the object that
does the work; a test passes one that answers from a script."""
import re
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from host import PR, HostError
from lifecycle import (CHECK_FAIL, CHECK_PASS, CHECK_SKIPPED, Refused, awaiting, conflict_next, merged_by_of, redo_text, stored_phase,
                       task_branch, wanted_attempt)

CATCH_UP_POLLS = 20  # reads of the request after the host took a rebase, at most
CATCH_UP_WAIT = 3  # seconds between two of those reads

# What a host says when it refuses a merge. Anything else, as a dropped connection or a 5xx, leaves open whether the
# merge will still happen. A network error names the URL: its port (":443"), its "/graphql" and a request number are no answer.
MERGE_REFUSED = re.compile(r"(?<!/)\bgraphql: (?!something went wrong)|not mergeable|cannot be merged|not allowed|protected|required|"
                           r"permission|forbidden|unauthorized|branch was modified|(?:\bhttp|:) 4(?!08)\d\d\b", re.I)


@dataclass(frozen=True)
class RequestContext:
    label: Callable[[int], str]  # "PR #7" or "MR !7"
    remote: str
    method: str
    catch_up: str
    rounds_cap: int
    after_rebase: str  # [merge] after_rebase, "" when it is not set
    ci_ref_prefix: str  # [verify] ci_ref_prefix
    neutral: bool = False  # [merge] neutral_requests


class MergeOps(Protocol):
    def host_merge(self, number: int, method: str, head: str) -> tuple[bool, str]: ...
    def read_request(self, number: int) -> PR: ...


@dataclass(frozen=True)
class RemoteHead:
    read: bool  # the remote could be asked
    at: str  # the commit of the branch, "" when it has none
    error: str  # why the remote could not be asked


class BranchOps(Protocol):
    """The task's branch and worktree, and what Taskgraph holds about them."""
    def stale_base(self, head: str) -> tuple[str, str, list[str]] | None: ...
    def commit_line(self, sha: str) -> str: ...
    def stop_workers(self, attempt: int, why: str) -> None: ...
    def rebase_blocker(self, branch: str) -> str | None: ...
    def worktree_head(self) -> str: ...
    def count_commits(self, base: str, head: str) -> str: ...
    def rebase(self, onto: str | None = None, base: str | None = None) -> str | None: ...
    def same_change(self, old: str, new: str) -> tuple[bool, str]: ...
    def restore_head(self, head: str) -> bool: ...
    def check_worktree(self) -> tuple[str, str]: ...
    def remember_check(self, sha: str, state: str, why: str) -> None: ...
    def commit_of(self, ref: str) -> str | None: ...
    def write(self, meta: dict[str, Any] | None = None, unset: tuple[str, ...] | None = None) -> None: ...
    def request_branch(self) -> str: ...
    def target(self) -> str: ...
    def fetch_new_head(self, new: str) -> str: ...
    def check_commit(self, sha: str) -> tuple[str, str]: ...
    def decision(self, text: str, listed: bool = True) -> str: ...
    def remote_head(self, branch: str) -> RemoteHead: ...
    def push(self, branch: str, to: str, expect: str, head: str) -> tuple[bool, str]: ...
    def host_rebase(self, number: int) -> tuple[str, str]: ...
    def rebase_status(self, number: int) -> tuple[bool, str, str]: ...
    def wait(self, seconds: int) -> None: ...
    def reset_worktree(self, sha: str) -> None: ...
    def valid_branch_name(self, name: str) -> bool: ...
    def full_sha(self, commit: str) -> str: ...
    def target_holds(self, head: str) -> tuple[bool, str]: ...
    def same_fork(self, head: str, pushed: str) -> bool: ...
    def find_request(self, branch: str) -> PR | None: ...
    def open_request(self, branch: str, target: str, title: str, head: str) -> PR: ...
    def gate(self, number: int, url: str | None = None) -> None: ...
    def say(self, event: str, detail: str, next: str | None = None, attempt: int | None = None,
            session: str | None = None) -> None: ...


class RequestOps(MergeOps, BranchOps, Protocol):
    def orders(self) -> Any: ...
    def landed_in_batch(self, p: PR) -> PR | None: ...
    def landed(self, p: PR) -> tuple[str, str] | None: ...
    def hold(self, pushed: str, target: str) -> dict | None: ...
    def blockers(self, number: int) -> str: ...
    def mark_merge(self, head: str, by: str) -> None: ...
    def mark_merged(self, by: str, pushed: str | None = None, landed: tuple[str, str] | None = None) -> None: ...
    def cleanup(self) -> None: ...


def merge_request(number, method, head, ops: MergeOps):
    """(merged, why, landed) of a merge on the code host. A call that failed on this side may still have merged, so the
    request is read again: merged at `head` is our merge. landed False: the host refused, or the request is closed, so
    our merge will not happen; None: it may still land, or the request cannot be read."""
    try:
        ok, why = ops.host_merge(number, method, head)
    except HostError as exc:
        ok, why = False, str(exc)
    if ok:
        return True, "", True
    try:
        after = ops.read_request(number)
    except HostError:
        return False, why, None
    if after.state == "MERGED" and after.head == head:
        return True, "", True
    return False, why, False if after.state != "OPEN" or MERGE_REFUSED.search(why or "") else None


def _restore(ops: BranchOps, head, rel):
    if ops.restore_head(head):
        return f"restored {head[:7]}"
    return f"could not restore {head[:7]}; run git -C {rel} reset --hard {head[:7]}"


def stale_text(task, branch, base, target, lines, count, then=None):
    """(the stale commits named, the start of a refusal, the fix) for a branch that carries `count` commits of its
    stacked base; `lines` names the first of them."""
    tid = task["id"]
    rel = f".claude/worktrees/task-{tid}"
    named = "; ".join(lines) + (f"; and {count - len(lines)} more" if count > len(lines) else "")
    fix = (f"run.py round {tid} rebase" if stored_phase(task) == "awaiting_merge" and task["meta"].get("pr")
           else f"git -C {rel} rebase --onto {target} {base[:7]} {branch}, then {then or f'run.py close {tid}'}")
    refuse = f"{branch} carries commits of its stacked base {base[:7]} that {target} holds under other SHAs ({named}); "
    return named, refuse, fix


def rebase_own_commits(task, ops: BranchOps, branch, head, base, target, refuse, fix):
    """(new head, number of own commits) after base..head moved onto `target` in the idle task worktree, with the same
    change and a check that passes. Refuses when it cannot be so; the branch is then as it was."""
    rel = f".claude/worktrees/task-{task['id']}"
    why = ops.rebase_blocker(branch)
    if not why and ops.worktree_head() != head:
        why = f"the worktree is not at {head[:7]}"
    if why:
        raise Refused(f"{refuse}cannot rebase them away: {why}; fix: {fix}")
    own = ops.count_commits(base, head)
    new = ops.rebase(target, base)
    if new is None:
        raise Refused(f"{refuse}rebasing the own commits onto {target} conflicted; rebase aborted; fix: {fix}")
    same, reason = ops.same_change(head, new)
    if not same:
        raise Refused(f"{refuse}rebasing the own commits onto {target} changed the diff ({reason}); "
                      f"{_restore(ops, head, rel)}; fix: {fix}")
    state, bad = ops.check_worktree()
    if state != CHECK_PASS:
        raise Refused(f"{refuse}after_rebase {'failed' if state == CHECK_FAIL else 'could not run'} after rebasing the own "
                      f"commits onto {target}: {bad}; {_restore(ops, head, rel)}; fix: {fix}")
    ops.remember_check(new, state, bad)
    return new, own


def restack(task, ops: BranchOps, branch, head, then=None, stop=False):
    """The head to publish: `head`, or, when the task's stacked base merged into the target under other SHAs
    (stale_base), the head after rebasing the task's own commits (base..head) onto the target in the idle task
    worktree. verdict_ref moves with it. Refuses, with the stale commits named, when the worktree cannot be rebased,
    the rebase conflicts, changes the diff, or fails [merge] after_rebase; the branch is then as it was. `then` is the
    command to rerun after a fix by hand (default run.py close). With `stop`, a kept worker session is stopped first."""
    found = ops.stale_base(head)
    if not found:
        return head
    base, target, stale = found
    attempt = wanted_attempt(task) or 1
    lines = [ops.commit_line(c) for c in stale[:5]]
    named, refuse, fix = stale_text(task, branch, base, target, lines, len(stale), then)
    if stop:
        ops.stop_workers(attempt, "the stacked base merged; the own commits are rebased")
    new, own = rebase_own_commits(task, ops, branch, head, base, target, refuse, fix)
    if ops.commit_of(str(task["meta"].get("verdict_ref") or "")) == head:
        ops.write({"verdict_ref": new})
    ops.say("rebased", f"{own} own commit{'s' * (own != '1')} onto {target} at {new[:7]}; the stacked base "
            f"{base[:7]} is merged under other SHAs ({named}); same change as {head[:7]}", attempt=attempt)
    return new


def pin_head(task, ops: BranchOps, head, **meta):
    """Record `head` as the pushed head. A `merge_requested` mark of another head goes: that head is not what merges now."""
    stale = "merge_requested" in task["meta"] and not merged_by_of(task, head, None)
    ops.write({"pushed": head, **meta}, unset=("merge_requested",) if stale else ())


def move_head(task, ops: BranchOps, branch, new):
    """verdict_ref and pushed move to `new`, a head that carries the same change. A task branch that still holds the
    verified head, the one pushed, is kept as caught_up_from; a branch that run.py rebased since is not."""
    meta = task["meta"]
    tip = ops.commit_of(f"refs/heads/{branch}")
    held = ops.commit_of(str(meta.get("pushed") or ""))
    keep = {"caught_up_from": tip} if tip and tip == held and tip == ops.commit_of(str(meta.get("verdict_ref") or "")) else {}
    pin_head(task, ops, new, verdict_ref=new, **keep)


def take_host_head(task, ctx: RequestContext, ops: BranchOps, branch, new, p: PR):
    """The host rebased the request from the pushed head to `new`. Fetch the request branch; this does not touch
    the task worktree. Keep `new` when it carries the same change and passes [merge] after_rebase: verdict_ref and
    pushed move to it. Else pushed stays, so record says pr-changed and never merges it."""
    tid, meta = task["id"], task["meta"]
    attempt = wanted_attempt(task) or 1
    label, target, old = ctx.label(p.number), p.base_branch, meta["pushed"]
    why = ops.fetch_new_head(new)
    if why:
        ops.say("pr-rebased", f"{label} head is {new[:7]}: the host rebased {old[:7]}; not checked: {why}",
                f"fix the cause, then run.py close {tid}", attempt=attempt)
        return
    same, reason = ops.same_change(old, new)
    state, bad = ops.check_commit(new) if same else (CHECK_PASS, "")
    if state == CHECK_SKIPPED:  # host_rebase stays: the next close or record tries again
        ops.say("pr-rebased", f"{label} head is {new[:7]}: the host rebased {old[:7]}; not checked: {bad}",
                f"fix the cause, then run.py close {tid}", attempt=attempt)
        return
    ops.write(unset=("host_rebase",))
    if not same:
        ops.say("changed", f"the host rebased {label} onto {target} at {new[:7]}, and the diff changed ({reason}); "
                f"pushed stays {old[:7]}, so run.py does not merge it",
                ops.decision(f"Rebase {branch} onto {target} by hand for {label}"), attempt=attempt)
        return
    if state == CHECK_FAIL:
        ops.say("conflict", f"the host rebased {label} onto {target} at {new[:7]}, and after_rebase failed: {bad}; "
                f"pushed stays {old[:7]}, so run.py does not merge it",
                conflict_next(task, ctx.rounds_cap, ops.decision(f"Rebase {branch} onto {target} for {label}")), attempt=attempt)
        return
    move_head(task, ops, branch, new)
    ops.say("rebased", f"onto {target} at {new[:7]} on the host; same change as {old[:7]}",
            "run.py record later; the host's CI tests the new head", attempt=attempt)


def foreign_rebase(task, ops: BranchOps, new):
    """True when someone other than run.py moved the request branch from the pushed head to `new` (fetched here), and
    `new` carries the same change as the pushed head."""
    try:
        return not ops.fetch_new_head(new) and ops.same_change(task["meta"]["pushed"], new)[0]
    except Refused:  # the target cannot be fetched: the caller says the head changed, as before
        return False


def accept_foreign(task, ctx: RequestContext, ops: BranchOps, branch, new):
    """Take the rebase of someone else (a merge queue, a person) that foreign_rebase found: when [merge] after_rebase
    passes on `new`, verdict_ref and pushed move to it and the result is "taken"; else pushed stays, a conflict line
    (or, when the check could not run, a pr-rebased line) says why and the result is ""."""
    meta = task["meta"]
    attempt = wanted_attempt(task) or 1
    old, number = meta["pushed"], meta.get("pr")
    label = ctx.label(int(number)) if number else f"{ctx.remote}/{ops.request_branch()}"
    target = ops.target()
    state, bad = ops.check_commit(new)
    if state == CHECK_SKIPPED:
        ops.say("pr-rebased", f"{label} head is {new[:7]}: rebased by someone else from {old[:7]}; not checked: {bad}",
                "fix the cause, then run.py record", attempt=attempt)
        return ""
    if state == CHECK_FAIL:
        ops.say("conflict", f"{label} was rebased by someone else onto {target} at {new[:7]}, and after_rebase failed: {bad}; "
                f"pushed stays {old[:7]}, so run.py does not merge it",
                conflict_next(task, ctx.rounds_cap, ops.decision(f"Rebase {branch} onto {target} for {label}", listed=False)),
                attempt=attempt)
        return ""
    move_head(task, ops, branch, new)
    ops.say("rebased", f"{label} was rebased by someone else onto {target} at {new[:7]}; same change as {old[:7]}, accepted",
            "run.py record later; the host's CI tests the new head", attempt=attempt)
    return "taken"


def push_refused(task, ctx: RequestContext, ops: BranchOps, pushed, why):
    """A push to the request branch failed. `why` is the line the host returned for it. The remote branch still at
    `pushed`, or a remote that cannot be read, means the push did not reach the remote (push-failed: a pre-push
    hook, credentials, a protected branch). A remote branch that moved means someone else pushed (push-refused)."""
    tid = task["id"]
    attempt, remote = wanted_attempt(task), ctx.remote
    branch = ops.request_branch()
    said = f"; git said: {why}" if why else ""
    seen = ops.remote_head(branch)
    at = seen.at if seen.read else ""
    if not seen.read or at == pushed:
        where = (f"{remote}/{branch} is still at {pushed[:7]}" if seen.read
                 else f"ls-remote of {remote} failed too: {seen.error}")
        ops.say("push-failed", f"the push to {remote}/{branch} did not reach the remote; {where}{said}",
                f"fix the cause (a pre-push hook, credentials, or a protected branch), then run.py close {tid}", attempt=attempt)
    elif not at:
        ops.say("push-refused", f"{remote}/{branch} is gone; the host may delete it after a merge or a close{said}",
                f"unset the pr, pr_branch and pushed meta of #{tid} to publish again", attempt=attempt)
    else:
        ops.say("push-refused", f"{remote}/{branch} is not at {pushed[:7]}; someone else pushed; it is at {at[:7]} now{said}",
                f"the operator decides: reset the remote branch to {pushed[:7]}, or merge by hand and run.py merged {tid} --by operator",
                attempt=attempt)


def already_pushed(task, ctx: RequestContext, ops: BranchOps, head):
    """The remote branch already holds `head` (an earlier push got there, or a push was reported as failed after it
    landed): record it as pushed. Returns "already"."""
    remote, pr_branch = ctx.remote, ops.request_branch()
    pin_head(task, ops, head)
    ops.say("pushed", f"{head[:7]} is already on {remote}/{pr_branch}", "run.py record", attempt=wanted_attempt(task) or 1)
    return "already"


def push_over_foreign(task, ctx: RequestContext, ops: BranchOps, branch, head, pushed, why):
    """The push of `head` over `pushed` failed and the remote branch exists. When it moved to a rebase of the same
    change by someone else: if `head` carries that change too, take their head (accept_foreign); else push `head`
    again with the lease at theirs. Returns "already" (the remote branch holds `head`), "taken", "pushed", or ""
    when run.py stopped (push_refused or a failed after_rebase said why)."""
    remote = ctx.remote
    pr_branch = ops.request_branch()
    seen = ops.remote_head(pr_branch)
    at = seen.at if seen.read else ""
    if at == head:
        return already_pushed(task, ctx, ops, head)
    if at and at != pushed and foreign_rebase(task, ops, at):
        if ops.same_change(pushed, head)[0]:
            return accept_foreign(task, ctx, ops, branch, at)
        ok, why = ops.push(branch, pr_branch, at, head)
        if ok:
            pin_head(task, ops, head)
            ops.say("pushed", f"{head[:7]} to {remote}/{pr_branch}, over the rebase of someone else at {at[:7]}", "run.py record",
                    attempt=wanted_attempt(task) or 1)
            return "pushed"
        pushed = at
    push_refused(task, ctx, ops, pushed, why)
    return ""


def rebase_branch(task, ctx: RequestContext, ops: BranchOps, branch, head, p: PR):
    """The request is behind its target: rebase the task branch in its idle worktree and push it again."""
    tid, meta = task["id"], task["meta"]
    attempt, remote = wanted_attempt(task) or 1, ctx.remote
    label, target = ctx.label(p.number), p.base_branch
    why = ops.rebase_blocker(branch)
    if why:
        ops.say("pr-behind", f"{label} is behind {target}; cannot rebase: {why}",
                f"rebase {branch} by hand, then run.py close {tid}", attempt=attempt)
        return
    new = ops.rebase()
    if new is None:
        ops.say("conflict", f"rebasing {branch} onto {remote}/{target} conflicted; rebase aborted",
                conflict_next(task, ctx.rounds_cap, ops.decision(f"Rebase {branch} onto {target} for {label}")), attempt=attempt)
        return
    same, reason = ops.same_change(head, new)
    if not same:
        ops.reset_worktree(head)
        ops.say("changed", f"the rebase onto {target} changed the diff ({reason}); restored {head[:7]}",
                ops.decision(f"Rebase {branch} onto {target} by hand for {label}"), attempt=attempt)
        return
    state, bad = ops.check_worktree()
    if state == CHECK_SKIPPED:
        ops.reset_worktree(head)
        ops.say("pr-behind", f"{label} is behind {target}; after_rebase could not run after rebasing {branch}: {bad}; "
                f"restored {head[:7]}", f"fix the cause, then run.py close {tid}", attempt=attempt)
        return
    if state == CHECK_FAIL:
        ops.reset_worktree(head)
        ops.say("conflict", f"after_rebase failed after rebasing {branch} onto {remote}/{target}: {bad}; restored {head[:7]}",
                conflict_next(task, ctx.rounds_cap, ops.decision(f"Rebase {branch} onto {target} for {label}")), attempt=attempt)
        return
    ops.write({"verdict_ref": new})
    ops.say("rebased", f"onto {remote}/{target} at {new[:7]}; same change as {head[:7]}", attempt=attempt)
    ok, why = ops.push(branch, meta["pr_branch"], meta["pushed"], new)
    if not ok:
        push_over_foreign(task, ctx, ops, branch, new, meta["pushed"], why)
        return
    pin_head(task, ops, new)
    ops.say("pushed", f"{new[:7]} to {remote}/{meta['pr_branch']}", attempt=attempt)


def host_catch_up(task, ctx: RequestContext, ops: BranchOps, branch, head, p: PR):
    """The request is behind its target and merge.catch_up is "host": ask the host to rebase it, then read the
    request until its head moves. Nothing is pushed from here, and the task worktree is not touched. Only a host
    that cannot rebase (unsupported) or that refuses this user (denied) falls back to rebase_branch."""
    tid, meta = task["id"], task["meta"]
    attempt = wanted_attempt(task) or 1
    label, target, old = ctx.label(p.number), p.base_branch, meta["pushed"]
    ops.write({"host_rebase": old})  # set first: a later close or record finds a rebase that ends late
    kind, why = ops.host_rebase(p.number)
    if kind in ("unsupported", "denied"):
        ops.write(unset=("host_rebase",))
        ops.say("catch-up-local", f"the host cannot rebase {label} ({kind}: {why}); rebasing it here", attempt=attempt)
        rebase_branch(task, ctx, ops, branch, head, p)
        return
    if kind == "conflict":
        ops.write(unset=("host_rebase",))
        ops.say("conflict", f"the host could not rebase {label} onto {target}: {why}",
                conflict_next(task, ctx.rounds_cap, ops.decision(f"Rebase {branch} onto {target} for {label}")), attempt=attempt)
        return
    if kind == "current":
        ops.write(unset=("host_rebase",))
        ops.say("pr-pending", f"{label}: the host says it is up to date with {target}", "run.py record later", attempt=attempt)
        return
    if kind == "failed":
        ops.say("pr-behind", f"{label} is behind {target}; the host did not rebase it: {why}",
                f"run.py close {tid} again later; or rebase {branch} by hand, then run.py close {tid}", attempt=attempt)
        return
    for number in range(CATCH_UP_POLLS):
        if number:
            ops.wait(CATCH_UP_WAIT)
        busy, error, new = ops.rebase_status(p.number)
        if busy:
            continue
        if new and new != old:
            take_host_head(task, ctx, ops, branch, new, p)
            return
        if error:
            ops.write(unset=("host_rebase",))
            ops.say("conflict", f"the host could not rebase {label} onto {target}: {error}",
                    conflict_next(task, ctx.rounds_cap, ops.decision(f"Rebase {branch} onto {target} for {label}")), attempt=attempt)
            return
    ops.say("pr-pending", f"{label}: the host has not finished the rebase after {(CATCH_UP_POLLS - 1) * CATCH_UP_WAIT} seconds",
            f"run.py record later; then run.py close {tid}", attempt=attempt)


def rebase_checked(task, ctx: RequestContext, ops: BranchOps, branch, head, pushed):
    """False, with a line that says why, when `head` is a rebase of the pushed head onto a newer target (a rebase
    round's result, a rebase by hand) and [merge] after_rebase fails on it, or cannot run. Nothing is pushed then."""
    if not ctx.after_rebase:
        return True
    if ops.same_fork(head, pushed):
        return True
    tid, attempt = task["id"], wanted_attempt(task) or 1
    state, bad = ops.check_commit(head)
    if state == CHECK_PASS:
        return True
    if state == CHECK_SKIPPED:
        ops.say("pr-rebased", f"{head[:7]} is a rebase of {pushed[:7]}; not pushed, not checked: {bad}",
                f"fix the cause, then run.py close {tid}", attempt=attempt)
    else:
        ops.say("conflict", f"after_rebase failed on {head[:7]}, a rebase of {pushed[:7]}: {bad}; "
                f"nothing is pushed, pushed stays {pushed[:7]}",
                conflict_next(task, ctx.rounds_cap, ops.decision(f"Fix {branch} so that after_rebase passes")), attempt=attempt)
    return False


def check_request_branch(task, ci_ref_prefix, ops: BranchOps):
    """Before the first publish: the branch that [merge] branch gives must be a branch git takes, and must not be the
    target, a path above or below it, or a CI scratch ref."""
    if (task.get("meta") or {}).get("pr_branch"):
        return
    name, target = ops.request_branch(), ops.target()
    why = ("is not a valid branch name" if not ops.valid_branch_name(name) else
           "is the target branch" if name == target else
           f"shares a path with the target branch {target}" if name.startswith(target + "/") or target.startswith(name + "/") else
           "starts with [verify] ci_ref_prefix" if name.startswith(ci_ref_prefix) else None)
    if why:
        raise Refused(f"the request branch {name} of #{task['id']} {why}; change [merge] branch")


def target_already_holds(task, ops: RequestOps, head):
    """Refuse the first publish of a head whose change the target holds already."""
    merged, how = ops.target_holds(head)
    if not merged:
        return
    tid = task["id"]
    then = (f"run.py merged {tid} --by operator records it" if awaiting(task) else
            f"run.py close {tid} --verdict <verdict> --ran <what you ran>, then run.py merged {tid} --by operator "
            f"records it")
    raise Refused(f"{ops.target()} already holds the change of {head[:7]} ({how}): merged by hand, landed "
                  f"another way, or the diff is empty; {then}")


def push_head(task, ctx: RequestContext, ops: BranchOps, branch, pr_branch, head, pushed):
    """Get `head` onto <remote>/<pr_branch> and record it; `pushed` is the head recorded before, if any. None when
    nothing may be published (the line or the refusal says why), else True when a new head went over an older one."""
    tid, attempt, remote = task["id"], wanted_attempt(task) or 1, ctx.remote
    if not pushed:
        ok, why = ops.push(branch, pr_branch, "", head)
        if not ok:
            seen = ops.remote_head(pr_branch)
            if not seen.at:
                raise Refused(f"push of {branch} to {remote}/{pr_branch} failed: {why}; a pre-push hook, credentials "
                              f"or a protected branch can stop a push; fix the cause, then run.py close {tid}", 1)
            if seen.at != head:
                raise Refused(f"remote branch {remote}/{pr_branch} is at {seen.at[:7]}, not ours; delete or rename it on the "
                              f"host, then run.py close {tid}; or fetch it and run.py adopt {tid} --branch <b> --head <sha>")
            ops.say("pushed", f"{head[:7]} is already on {remote}/{pr_branch}", "run.py record", attempt=attempt)
        ops.write({"pushed": head, "pr_branch": pr_branch})
        return False
    if pushed == head:
        return False
    if not rebase_checked(task, ctx, ops, branch, head, pushed):
        return None
    ok, why = ops.push(branch, pr_branch, pushed, head)
    if ok:
        pin_head(task, ops, head)
        ops.say("pushed", f"{head[:7]} to {remote}/{pr_branch}", "run.py record", attempt=attempt)
        return True
    seen = ops.remote_head(pr_branch)
    if not seen.read:
        raise Refused(f"ls-remote of {remote} failed: {seen.error}; the push was refused: {why}", 1)
    if not seen.at:
        raise Refused(f"remote branch {remote}/{pr_branch} is gone (the host may delete it after a merge or a close); "
                      f"unset the pr, pr_branch and pushed meta of #{tid} to publish again")
    result = push_over_foreign(task, ctx, ops, branch, head, pushed, why)
    if not result:
        return None
    return result == "pushed"  # "already": the host may show the head, but this close still reads the request


def ensure_request(task, ctx: RequestContext, ops: BranchOps, pr_branch, target, head):
    """The number of a new request for `pr_branch`: the open one the host has, else one opened now. It gets its gate."""
    found = ops.find_request(pr_branch)
    title = task["title"] if ctx.neutral else f"{task['title']} (task #{task['id']})"
    request = found if found and found.state == "OPEN" else ops.open_request(pr_branch, target, title, head)
    number = request.number
    ops.write({"pr": number, "pr_branch": pr_branch})
    ops.say("published", f"{ctx.label(number)} {request.url}; head {head[:7]} on {ctx.remote}/{pr_branch}, base {target}",
            attempt=wanted_attempt(task) or 1)
    ops.gate(number, request.url)
    return number


def read_and_catch_up(task, ctx: RequestContext, ops: RequestOps, branch, head, number):
    """Read the request and take the step its state asks for: the host's rebase that ended late, the catch-up with the
    target, else what on_request says."""
    meta = task["meta"]
    p = ops.read_request(int(number))
    if ops.landed_in_batch(p):
        on_request(task, p, ctx, ops)
        return
    if p.state != "MERGED":
        ops.gate(number, p.url)
    if p.state == "OPEN" and p.head != meta["pushed"] and meta.get("host_rebase") == meta["pushed"]:
        take_host_head(task, ctx, ops, branch, p.head, p)  # a host rebase that finished after the last close
    elif p.state == "OPEN" and p.merge_state == "BEHIND" and p.head == meta["pushed"]:
        if ctx.catch_up == "host":
            host_catch_up(task, ctx, ops, branch, head, p)
        else:
            rebase_branch(task, ctx, ops, branch, head, p)
    else:
        on_request(task, p, ctx, ops)


def publish(task, ctx: RequestContext, ops: RequestOps, branch, head, catch_up=False, stop=False):
    """Push `head`, the tip of local `branch`, to <remote>/<pr_branch> and make sure a request exists.
    With catch_up (from close) it then reads the request: rebase when behind, merge when clean. With `stop` (verify_ci,
    which does not stop the sessions as close does) a kept worker is stopped when a stale base needs the rebase.
    Returns False when the push was refused."""
    tid, meta = task["id"], task.setdefault("meta", {})
    check_request_branch(task, ctx.ci_ref_prefix, ops)
    head = ops.full_sha(head)
    head = restack(task, ops, branch, head, then=f"run.py verify {tid}" if stop else None, stop=stop)
    pr_branch, pushed = ops.request_branch(), meta.get("pushed")
    if not pushed and not meta.get("pr"):
        target_already_holds(task, ops, head)
    pushed_now = push_head(task, ctx, ops, branch, pr_branch, head, pushed)
    if pushed_now is None:
        return False
    target = ops.target()
    number = meta.get("pr") or ensure_request(task, ctx, ops, pr_branch, target, head)
    if catch_up and not pushed_now:  # right after a push the host may still show the old head
        read_and_catch_up(task, ctx, ops, branch, head, number)
    else:
        ops.gate(number)
    return True


def on_request(task, p: PR, ctx: RequestContext, ops: RequestOps):
    """Say what the request's state means for a closed task, and merge it when it is clean and allowed."""
    tid, meta = task["id"], task["meta"]
    label, target, pushed = ctx.label(p.number), p.base_branch, meta.get("pushed")
    held = None
    if batch := ops.landed_in_batch(p):
        by = merged_by_of(task, p.head)
        ops.mark_merged(by, pushed=p.head)
        ops.say("merged", f"{label} merged in the batch {ctx.label(batch.number)} at "
                f"{batch.merge_commit or 'unknown commit'}; recorded merged_by={by}")
        ops.cleanup()
        return
    if p.state == "OPEN" and pushed and p.head == pushed and ops.orders().rules["enabled"]:
        held = ops.hold(str(pushed), target)
    if p.state == "OPEN" and not pushed:
        ops.say("pr-unpinned", f"{label} is open but no pushed head is recorded for #{tid}; nothing is merged",
                f"run.py close {tid} (pushes the branch and records the head)")
    elif p.state == "MERGED":
        by = merged_by_of(task, p.head)
        ops.mark_merged(by, landed=ops.landed(p), pushed=p.head)
        ops.say("merged", f"{label} merged at {p.merge_commit or 'unknown commit'}; recorded merged_by={by}")
        ops.cleanup()
    elif p.state == "CLOSED":
        ops.say("pr-closed", f"{label} closed without a merge",
                "reopen it on the host and run.py record, or " + ops.decision(f"{label} for #{tid} was closed: redo or drop?")
                + f"; {redo_text(task)}")
    elif p.head != pushed and meta.get("host_rebase") == pushed:
        ops.say("pr-rebased", f"{label} head is {p.head[:7]}: the host rebased {pushed[:7]}; not checked yet",
                f"run.py close {tid} (checks that the change is the same and records the new head)")
    elif p.head != pushed and foreign_rebase(task, ops, p.head):
        accept_foreign(task, ctx, ops, task_branch(tid), p.head)
    elif p.head != pushed:
        ops.say("pr-changed", f"{label} head is {p.head[:7]}, not the pushed {pushed[:7]}; not merged by run.py",
                f"the operator decides: reset the branch to {pushed[:7]} and push, or merge by hand and run.py merged {tid} --by operator")
    elif p.merge_state == "UNKNOWN":
        ops.say("pr-pending", f"{label} state {p.raw_state}", "run.py record later")
    elif p.merge_state == "DRAFT":
        ops.say("pr-draft", f"{label} is a draft", "mark it ready on the host")
    elif p.merge_state == "DIRTY":
        ops.say("conflict", f"{label} conflicts with {target}",
                conflict_next(task, ctx.rounds_cap, ops.decision(f"Resolve {label} conflicts with {target}")))
    elif p.merge_state == "BEHIND":
        how = ("asks the host to rebase it" if ctx.catch_up == "host"
               else f"rebases onto {ctx.remote}/{target} and pushes again")
        ops.say("pr-behind", f"{label} is behind {target}", f"run.py close {tid} ({how})")
    elif p.merge_state == "BLOCKED":
        ops.say("pr-blocked", f"{label} {p.raw_state}; {ops.blockers(p.number)}",
                f"run.py record later; if a required check failed, {redo_text(task)}")
    else:  # CLEAN
        orders = ops.orders()
        if held:
            return
        if orders.stop:
            ops.say("ready-to-merge", f"{label} is clean; not merged during a pause")
        elif not orders.merge:
            ops.say("ready-to-merge", f"{label} is clean",
                    "the pr-manager merges it (run.py pr-merge)" if orders.level == "pr-manager" or orders.pr_manager
                    else "merge it on the host, then run.py record")
        else:
            theirs = merged_by_of(task, str(pushed)) == "pr-manager"  # pr-merge asked for it and could not tell what came of it
            if not theirs:
                ops.mark_merge(str(pushed), "manager")
            ok, why, landed = merge_request(p.number, ctx.method, str(pushed), ops)
            if ok:
                ops.mark_merged("manager")
                done = ops.read_request(p.number)
                ops.say("merged", f"{label} merged ({ctx.method}) at {done.merge_commit or 'unknown commit'}")
                ops.cleanup()
            else:
                if landed is False and not theirs:  # else the mark stays for the record that sees the merge
                    ops.write(unset=("merge_requested",))
                ops.say("merge-failed", f"{label}: {why}", "fix the cause (permission, protection, method) and run.py record")
