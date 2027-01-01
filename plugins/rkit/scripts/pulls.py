"""A task's pull or merge request: push, catch up, comment, and what its state on the host means."""

import os

import host as codehost
import request_rules as rrules
from attempts import landed_in_batch, verify_kind
from cleanup import cleanup
from effects import poll_pause
from textutil import without_run_paths
from holds import check_hold, landed_of, mark_merged, request_gate, request_merge, sync_label, unclosed_next
from lifecycle import held_hold, PASSING, strip_comments, task_rows, verdict_of, wanted_attempt
from report_rules import COMMENT_FIELDS, COMMENT_LIMIT, report_field
from runtime import request_branch
from sessions import own_sessions, stop_kept
from standing_orders import current_orders
from task_facts import TaskShell
from worktrees import (after_rebase_check, check_cache_put, check_head, commit_of, decision_text, fetch_head, in_target,
                       push_cwd, restore_head, same_change, stale_base)


def request_body(run, task, head):
    """The request description: what it is, which attempt, and how it was or will be verified."""
    tid, meta = task["id"], task.get("meta") or {}
    attempt = wanted_attempt(task) or 1
    mode = str(meta.get("verify_mode") or "")
    neutral = run.config["merge"]["neutral_requests"]
    if mode.startswith("ci:"):
        how = f"Verification: CI ({mode[3:]})"
    else:
        rows = [r for r in task_rows(run.results_for(tid), attempt, "verify") if meta.get("verdict") and verdict_of(r) == meta["verdict"]]
        by = "" if neutral or not rows else f" by {rows[-1]['author']} (result #{rows[-1]['id']})"
        how = f"Verdict: {meta['verdict']}{by}" if rows else "Verdict pending"
    if neutral:
        return (f"{task['title']}\nAttempt {attempt}, head {head}, base {str(meta.get('base') or 'none')[:7]}.\n"
                f"{how}\n")
    return (f"Taskgraph #{tid}: {task['title']}\nAttempt {attempt}, head {head}, base {str(meta.get('base') or 'none')[:7]}.\n"
            f"{how}\nOpened by rkit run.py.\n")


def verdict_marker(tid, neutral=False):
    return f"<!-- verdict id={tid} -->" if neutral else f"<!-- agentic-team verdict task={tid} -->"


def held_lines(task, neutral=False):
    hold = held_hold(task)
    if not hold:
        return []
    decision = "" if neutral else f" (Taskgraph decision {hold.get('decision')})"
    return [f"**Held**: the owner approves this diff before it merges{decision}.",
            "```text", "\n".join(hold["hits"][:20]).replace("```", "'''"), "```", ""]


def verdict_comment(run, task, attempt, level, ref, kind, source):
    """The Markdown body of the verdict comment. The first line is the hidden marker that a later verdict finds
    the comment by. `source` is the verify result the verdict comes from, or None."""
    tid, neutral = task["id"], run.config["merge"]["neutral_requests"]
    if neutral:
        state = "Status: closed." if level in PASSING[kind] else "Status: open."
    elif level in PASSING[kind]:
        state = "The task is closed."
    else:
        state = f"The task stays in progress; next: {unclosed_next(tid, level, attempt, kind, task, run)}."
    by = f"by {source['author']} (verify result #{source['id']})" if source else "with no verify result on file"
    by = "" if neutral else f", {by}"
    evidence = ""
    if source:
        body = strip_comments(source.get("body") or "")
        parts = [f"{name}: {report_field(body, name)}" for name in COMMENT_FIELDS if report_field(body, name)]
        evidence = "\n".join(parts).replace("```", "'''")
        if neutral:
            evidence = without_run_paths(evidence, getattr(run, "root", ""))
        if len(evidence) > COMMENT_LIMIT:
            rest = "" if neutral else f"; the full report is Taskgraph result #{source['id']}"
            evidence = evidence[:COMMENT_LIMIT] + f"\n[... cut at {COMMENT_LIMIT} characters{rest}]"
    what = f"{task['title']}" if neutral else f"for Taskgraph #{tid} ({task['title']})"
    tool = "" if neutral else "Posted by rkit run.py. "
    lines = [verdict_marker(tid, neutral),
             f"**Verdict: {level}**{': ' if neutral else ' '}{what}, attempt {attempt}, verify kind `{kind}`{by}.",
             f"Verified at: `{ref}`. {state}", "", *held_lines(task, neutral), "Evidence:", "```text", evidence or "none on file", "```", "",
             f"{tool}A later verdict{'' if neutral else ' on this task'} replaces this comment."]
    return "\n".join(lines) + "\n"


def post_held(run, task):
    """Post the verdict comment again, with its Held line, once for a new hold on a request."""
    hold, meta = held_hold(task), task.get("meta") or {}
    if not hold or hold.get("posted") or run.dry_run or not meta.get("pr") or not meta.get("verdict"):
        return
    post_verdict(run, task, wanted_attempt(task), str(meta["verdict"]), str(meta.get("verdict_ref") or ""),
                 verify_kind(run, task))
    run.write_meta(task, merge_hold={**hold, "posted": True})


def post_verdict(run, task, attempt, level, ref, kind):
    """pr mode: put the verdict on the request as one comment, found by its marker and edited in place. No
    request yet (a verdict that does not close, before any push): nothing. A host failure is one event
    line; it never stops close."""
    tid, meta = task["id"], task.get("meta") or {}
    number = meta.get("pr")
    if not run.pr_mode or not number:
        return
    rows = [r for r in task_rows(run.results_for(tid), attempt, "verify") if verdict_of(r) == level]
    source = rows[-1] if rows else None
    host = run.host()
    label = host.label(number)
    try:
        where, replaced = host.comment(int(number), verdict_marker(tid, run.config["merge"]["neutral_requests"]), verdict_comment(run, task, attempt, level, ref, kind, source))
    except codehost.HostError as exc:
        run.emit("comment-failed", tid, attempt, None, f"{label}: {exc}",
                 f"fix the cause, then run.py close {tid} (it posts the verdict again while the task is not merged); "
                 f"else tell the operator to post it on {label} by hand")
        return
    run.emit("commented", tid, attempt, None, f"{label} {where}; verdict {level} at {ref[:7]}"
             + ("; replaced the earlier verdict comment" if replaced else ""))


def rebase_blocker(run, tid, branch, wt):
    """Why the task worktree `wt` cannot be rebased now (missing, a live session, uncommitted changes, another branch), or None."""
    if not os.path.isdir(wt):
        return "worktree missing"
    if any(s.live for s in own_sessions(run, tid, "task")):
        return "session live"
    if run.git("status", "--porcelain", cwd=wt, check=False).stdout.strip():
        return "worktree dirty"
    if run.git("branch", "--show-current", cwd=wt, check=False).stdout.strip() != branch:
        return f"{branch} is not checked out there"
    return None


def foreign_rebase_of(run, task, new):
    return rrules.foreign_rebase(task, RequestShell(run, task), new)


class RequestShell(TaskShell):
    """What request_rules asks of the repository, the code host and Taskgraph, for one task."""

    def host_merge(self, number, method, head):
        return self.run.host().merge(number, method, head)

    def orders(self):
        return current_orders(self.run)

    def landed_in_batch(self, p):
        return landed_in_batch(self.run, self.task, p)

    def landed(self, p):
        return landed_of(self.run, self.task, p)

    def hold(self, pushed, target):
        run, task = self.run, self.task
        if not commit_of(run, pushed) and not run.dry_run:
            run.git("fetch", run.config["merge"]["remote"], f"refs/heads/{request_branch(run, task)}", check=False)
        held = check_hold(run, task, pushed, target)
        sync_label(run, task)
        post_held(run, task)
        return held

    def blockers(self, number):
        return self.run.host().blockers(number)

    def decision(self, text, listed=True):
        """The command that records a decision; with `listed`, the listing of this command drops the finished blockers."""
        return decision_text(text, self.task, self.snap if listed else None)

    def mark_merge(self, head, by):
        request_merge(self.run, self.task, head, by)

    def mark_merged(self, by, pushed=None, landed=None):
        mark_merged(self.run, self.task, by, landed=landed, **({"pushed": pushed} if pushed is not None else {}))

    def cleanup(self):
        cleanup(self.run, self.task)

    def stale_base(self, head):
        return stale_base(self.run, self.task, head, warn=True)

    def commit_line(self, sha):
        return self.run.git("log", "-1", "--format=%h %s", sha).stdout.strip()

    def stop_workers(self, attempt, why):
        stop_kept(self.run, self.task, attempt, why, only=("task",))

    def rebase_blocker(self, branch):
        return rebase_blocker(self.run, self.task["id"], branch, self._worktree())

    def count_commits(self, base, head):
        return self.run.git("rev-list", "--count", f"{base}..{head}", cwd=self._worktree()).stdout.strip()

    def rebase(self, onto=None, base=None):
        """The worktree's head after its branch, or only the commits above `base`, moved onto `onto` (by default the target);
        None on a conflict, rebase aborted."""
        wt = self._worktree()
        args = ("--onto", onto, base) if base else (onto or self.run.target_ref(self.task),)
        if self.run.git("rebase", *args, cwd=wt, check=False).returncode != 0:
            self.run.git("rebase", "--abort", cwd=wt, check=False)
            return None
        return self.run.git("rev-parse", "HEAD", cwd=wt).stdout.strip()

    def same_change(self, old, new):
        return same_change(self.run, self.task, old, new)

    def restore_head(self, head):
        return restore_head(self.run, self._worktree(), head)

    def check_worktree(self):
        return after_rebase_check(self.run, self._worktree())

    def remember_check(self, sha, state, why):
        check_cache_put(self.run, "\0".join([self.run.config["merge"]["after_rebase"], sha, ""]), state, why)

    def fetch_new_head(self, new):
        return fetch_head(self.run, self.task, new)

    def check_commit(self, sha):
        return check_head(self.run, self.task, sha)

    def full_sha(self, commit):
        return self.run.git("rev-parse", "--verify", f"{commit}^{{commit}}").stdout.strip()

    def target_holds(self, head):
        return in_target(self.run, self.task, head, by_tree=True)

    def same_fork(self, head, pushed):
        ref = self.run.target_ref(self.task)
        return (self.run.git("merge-base", head, ref, check=False).stdout.strip()
                == self.run.git("merge-base", pushed, ref, check=False).stdout.strip())

    def find_request(self, branch):
        return self.run.host().find_pr(branch)

    def open_request(self, branch, target, title, head):
        return self.run.host().create_pr(branch, target, title, request_body(self.run, self.task, head),
                                         draft=self.run.config["merge"]["draft"])

    def gate(self, number, url=None):
        request_gate(self.run, self.task, number, url)

    def host_rebase(self, number):
        return self.run.host().update_branch(number)

    def rebase_status(self, number):
        return self.run.host().rebase_status(number)

    def wait(self, seconds):
        poll_pause(seconds, [self.task["id"]])

    def push(self, branch, to, expect, head):
        """(pushed, why not): `head`, the tip of local `branch`, goes to the remote branch `to` with a lease at `expect`."""
        return self.run.host().push(f"refs/heads/{branch}", to, expect, push_cwd(self.run, self.task["id"], head))


def request_context(run):
    merge = run.config["merge"]
    return rrules.RequestContext(run.host().label, merge["remote"], merge["method"], merge["catch_up"], run.config["rounds"]["cap"],
                                 merge["after_rebase"], run.config["verify"]["ci_ref_prefix"],
                                 merge["neutral_requests"])


def restack(run, task, branch, head, then=None, stop=False):
    return rrules.restack(task, RequestShell(run, task), branch, head, then=then, stop=stop)


def publish(run, task, branch, head, catch_up=False, stop=False):
    return rrules.publish(task, request_context(run), RequestShell(run, task), branch, head, catch_up=catch_up, stop=stop)
