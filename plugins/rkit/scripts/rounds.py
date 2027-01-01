"""`round`: start one, or cancel it.

A round (#119) is a new attempt of a task that waits for its merge, on the same branch and request: the phase goes from
awaiting_merge to running, and the attempt then follows the usual flow (record, verify, close). The kind names what the
round is for, and the role (the file named like the kind) whose Method and Review the worker and the verifier get.
ROUND_KINDS says whether a kind applies now and gives its target commit (round_onto); nothing else here knows a kind.
round_from is the verified head and round_verdict its verdict: a cancel, a carry at close, and a merge of that head
during the round restore them.
"""

import os

import launch_rules as lrules
import request_rules as rrules
from attempts import ROUND_KINDS
from cleanup import drop_verifier_folders
from closing import stop_live
from delivery import wait_for_exit
from holds import branch_gate, request_gate
from launching import launch_context, LaunchShell, rerun_of
from lifecycle import carried_key, in_round, next_phase, Refused, ROUND_FIELDS, task_branch, wanted_attempt
from pulls import request_context, RequestShell
from runtime import request_branch, task_worktree
from sessions import own_sessions, restore_lost_sessions
from task_facts import drop_ci_refs
from worktrees import commit_of, detached_or_wrong, git_operation, push_cwd, registered_worktrees
from textutil import commit_text


def cmd_round(run, args):
    if args.kind and rerun_of(run, "round", args.id, args):
        return
    if args.cancel:
        if args.kind:
            raise Refused(f"--cancel ends the round of #{args.id} whatever its kind; drop {args.kind}")
        return cancel_round(run, args)
    if not args.kind:
        raise Refused(f"name the kind: run.py round {args.id} <{'|'.join(sorted(ROUND_KINDS))}>, or --cancel")
    return start_round(run, args)


def start_round(run, args):
    lrules.start_round(args, launch_context(run), LaunchShell(run, args.id, args=args))


def cancel_round(run, args):
    """End the round of a task: its sessions stop, its head is kept in a ref, the branch goes back to round_from, the
    request (pr mode) is at round_from again, and the task waits for its merge with the verdict it had."""
    tid = args.id
    task = run.show(tid)
    meta = task.setdefault("meta", {})
    if task["status"] != "in_progress" or not in_round(task):
        raise Refused(f"#{tid} is not in a round" + (f" (abandoned: {meta['abandoned']})" if meta.get("abandoned") else ""))
    restore_lost_sessions(run, task)
    phase = next_phase(task, "round_cancel")
    attempt, kind, verdict = wanted_attempt(task), meta.get("round"), meta.get("round_verdict")
    start = commit_of(run, str(meta["round_from"]))
    if not start:
        raise Refused(f"the verified commit {meta['round_from']} of #{tid} is not in this clone; fetch it")
    if run.pr_mode and meta.get("pr"):  # a merged request is record's: the merge decides the verdict (round_merged)
        p = run.host().pr(int(meta["pr"]))
        if p.state == "MERGED":
            raise Refused(f"{run.host().label(p.number)} is merged; run.py record records it")
    wt, branch, rel = task_worktree(run, tid), task_branch(tid), f".claude/worktrees/task-{tid}"
    there = os.path.isdir(wt) and os.path.realpath(wt) in registered_worktrees(run)
    if there:
        on = run.git("branch", "--show-current", cwd=wt, check=False).stdout.strip()
        if on != branch and git_operation(run, wt) != "rebase":  # a rebase in progress detaches HEAD
            raise Refused(detached_or_wrong(run, wt, rel, on, branch))
    workers = [s for s in own_sessions(run, tid, "task") if s.live]
    stop_live(run, task, attempt, branch)
    if not all(wait_for_exit(run, s) for s in workers):  # a commit under a running worker could take half its edit
        run.emit("stopping", tid, attempt, None, "the round's worker was stopped and has not exited yet",
                 f"run.py round {tid} --cancel again")
        return
    kept = f"refs/agentic-team/round/{tid}-{attempt}"
    if there:
        op = git_operation(run, wt)
        if op:
            run.git(op, "--abort", cwd=wt, check=False)
            on = run.git("branch", "--show-current", cwd=wt, check=False).stdout.strip()
            if on != branch:
                raise Refused(f"after git {op} --abort, " + detached_or_wrong(run, wt, rel, on, branch)
                              + f"; then run.py round {tid} --cancel again")
        if run.git("status", "--porcelain", cwd=wt).stdout.strip():
            run.git("add", "-A", cwd=wt)
            message = f"WIP task {tid} attempt {attempt}: {kind} round cancelled"
            run.git("commit", "-q", "-m", commit_text(message, run.config["merge"]["neutral_requests"]), cwd=wt)
        head = run.git("rev-parse", "HEAD", cwd=wt).stdout.strip()
        run.git("update-ref", kept, head)
        run.git("reset", "--keep", start, cwd=wt)
    else:
        head = commit_of(run, f"refs/heads/{branch}")
        if head:
            run.git("update-ref", kept, head)
        run.git("update-ref", f"refs/heads/{branch}", start)
    fields = {"verdict": verdict, "verdict_ref": start}
    pushed = str(meta.get("pushed") or "")
    if run.pr_mode and pushed and pushed != start:  # a CI verify of the round pushed its head: the request gets start back
        ok, why = run.host().push(f"refs/heads/{branch}", request_branch(run, task), pushed, push_cwd(run, tid, start))
        if ok:
            run.emit("pushed", tid, attempt, None, f"{start[:7]} back to {run.config['merge']['remote']}/"
                     f"{request_branch(run, task)} (the round had pushed {pushed[:7]})")
        elif run.git("ls-remote", run.config["merge"]["remote"], f"refs/heads/{request_branch(run, task)}",
                     check=False).stdout.split()[:1] == [start]:
            rrules.already_pushed(task, request_context(run), RequestShell(run, task), start)
        else:
            rrules.push_refused(task, request_context(run), RequestShell(run, task), pushed, why)
        fields["pushed"] = start  # a lease that failed leaves the request at another head: record says pr-changed
    run.add_result(tid, "verify", attempt, "manager", "PASS",
                   f"Verdict: {verdict}\nCarried: {start} ({kind} round cancelled; its head is kept in {kept})\nHead: {start}\n",
                   key=carried_key(task, attempt))
    run.write_meta(task, unset=ROUND_FIELDS, **fields, phase=phase)
    if run.pr_mode and meta.get("pr"):
        request_gate(run, task, int(meta["pr"]))
    else:
        branch_gate(run, task, branch)
    drop_verifier_folders(run, task)
    drop_ci_refs(run, task)
    run.emit("round-cancelled", tid, attempt, None,
             f"the {kind} round ended; {branch} is back at {start[:7]} with verdict {verdict}"
             + (f"; the round's head {head[:7]} is kept in {kept}" if head else ""), "run.py record")
