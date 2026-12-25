"""The rules for a task's pull or merge request: what its state on the code host means, and when run.py merges it.

A rule reaches the repository, the code host and Taskgraph only through its `ops` argument. run.py passes the object that
does the work; a test passes one that answers from a script."""
import re
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from host import PR, HostError
from lifecycle import conflict_next, merged_by_of, redo_text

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


class MergeOps(Protocol):
    def host_merge(self, number: int, method: str, head: str) -> tuple[bool, str]: ...
    def read_request(self, number: int) -> PR: ...


class RequestOps(MergeOps, Protocol):
    def orders(self) -> Any: ...
    def landed_in_batch(self, p: PR) -> PR | None: ...
    def landed(self, p: PR) -> tuple[str, str] | None: ...
    def hold(self, pushed: str, target: str) -> dict | None: ...
    def foreign_rebase(self, new: str) -> bool: ...
    def accept_foreign(self, new: str) -> None: ...
    def blockers(self, number: int) -> str: ...
    def decision(self, text: str) -> str: ...
    def say(self, event: str, detail: str, next: str | None = None) -> None: ...
    def mark_merge(self, head: str, by: str) -> None: ...
    def unset(self, key: str) -> None: ...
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
    elif p.head != pushed and ops.foreign_rebase(p.head):
        ops.accept_foreign(p.head)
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
                    ops.unset("merge_requested")
                ops.say("merge-failed", f"{label}: {why}", "fix the cause (permission, protection, method) and run.py record")
