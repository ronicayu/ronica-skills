"""The merge gate and the holds of a change, and what a merge records on its task."""

import board as brd
import close_rules as crules
import merge_rules as mrules
from attempts import revision_possible
from briefing import test_edits
from decisions import open_approval
from lifecycle import (APPROVE, CLOSING, held_hold, hits_text, hold_of, MERGE_GATE, merge_gate, PASSING, Refused, retry_next,
                       task_branch, task_phase)
from runtime import request_branch
from sessions import transition
from standing_orders import ask_owner, current_orders, owner_answer, owner_question, read_past_cache, withdraw_question
from task_facts import drop_ci_refs
from textutil import first_line
from usage import checks_due, try_cost
from worktrees import change_id, commit_of, read_diff, target_name


def unclosed_next(task_id, verdict, attempt, kind="code", task=None, run=None):
    if verdict == "verify-blocked":
        return f"retry the check when its cause is fixed, then run.py close {task_id}"
    if verdict == "verify-failed":
        if run is not None and task is not None and approved_after_all(run, task):
            return f"the owner approved it after all: run.py close {task_id}"
        if run is not None and task is not None and revision_possible(run, task)[0]:
            return f"revise: run.py revise {task_id}"
        return retry_next(task_id, attempt, lead="fix round: ", task=task)
    if verdict == "test-verified" and verdict not in PASSING[kind]:
        return (f"test-verified does not close a {kind} task; run.py verify {task_id} --again for artifact-verified, "
                f'or run.py close {task_id} --verdict artifact-verified --override-verifier "<why>" --ran "<run id or URL>"')
    if verdict == "check-only":  # no command accepts check-only: it closes only through a stronger verdict
        level = "test-verified" if "test-verified" in PASSING.get(kind, CLOSING) else "artifact-verified"
        ci = (" (add --ci-ref when only a CI run can prove the change)"
              if kind == "code" and run is not None and run.pr_mode else "")
        return (f"run.py verify {task_id} --again for a stronger verdict{ci}, or run.py close {task_id} --verdict {level} "
                f'--override-verifier "<why>" --ran "<CI run URL or artifact link>"')
    return f"run run.py close {task_id}"


def verifier_reasons(run, task, head):
    """Why the change at `head` needs a verifier's verdict whatever the risk of the task, one text each."""
    due, edited = checks_due(run, task), test_edits(run, task, head)
    return ([f"the model of its tier changed: {due} more code tasks go to a verifier"] if due else []) + (
        [f"it edits existing tests or test configuration: {hits_text(edited, 10)}"] if edited else [])


def rules_target(run, task, branch=None):
    """The ref that a merge of the task goes into: the fetched remote branch in pr mode, the local target branch in local
    mode, where a task stacked on another task's branch goes where that task goes."""
    if run.pr_mode:
        return run.target_ref(task, branch)
    name = target_name(run, task)
    if name.startswith(task_branch("")):
        name = target_name(run, {})
    return f"refs/heads/{name}" if commit_of(run, f"refs/heads/{name}") else "HEAD"


def change_of(run, target, ref):
    """(before, after) of what a merge of `ref` into `target` changes. When it conflicts, the change since the fork."""
    out = run.git("merge-tree", "--write-tree", target, ref, check=False)
    if out.returncode == 0:
        return target, first_line(out.stdout)
    base = run.git("merge-base", target, ref, check=False).stdout.strip()
    if out.returncode != 1 or not base:
        raise Refused(f"git merge-tree {target} {ref[:12]} failed: {first_line(out.stderr) or 'no common history'}")
    return base, ref


def merge_rule_hits(run, before, after):
    """(the rules hit, the id of the diff) of the change from `before` to `after`."""
    hits = mrules.hits(current_orders(run).rules, *read_diff(run, before, after))
    return hits, change_id(run, before, after, context=3)  # with context, approved lines that move elsewhere are another diff


def hold_answer(run, hold):
    """The owner's newest answer about a hold; None when there is none, or when `send_back` acted on it already."""
    if not hold.get("decision"):
        return None
    read_past_cache(run, "holds")
    answer = owner_answer(run, hold["decision"])
    return None if answer and answer.row == hold.get("sent_back") else answer


def approved_after_all(run, task):
    """True when the owner sent the change back and then approved it."""
    answer = hold_answer(run, hold_of(task)) if hold_of(task).get("sent_back") else None
    return bool(answer) and answer.choice == APPROVE


def tg_gate(run, task, **fields):
    """Queue `tg gate <id> merge` with these fields (label, ref, clear); the task dict takes the gates the Board holds after it."""
    run.board.gate(task["id"], MERGE_GATE, **fields)
    meta = task.setdefault("meta", {})
    gates = brd.gates_after(meta.get("gates"), MERGE_GATE, **fields)
    if gates:
        meta["gates"] = gates
    else:
        meta.pop("gates", None)


def set_merge_gate(run, task, label, ref=None):
    """Set the merge gate; nothing is written when it already has this label and ref. A task that is done in Taskgraph
    (closed by 0.18.0) gets no gate: it is not waiting there."""
    if task.get("status") == "done":
        return
    gate, label = merge_gate(task), held_label(task, label)
    if gate and gate.get("label") == label and (gate.get("ref") or None) == (ref or None):
        return
    tg_gate(run, task, label=label, ref=ref or None)


HELD_SUFFIX = "; held for owner: "


def held_label(task, label):
    """The merge gate's label, which says so while a merge rule holds the change."""
    hold, label = held_hold(task), label.split(HELD_SUFFIX)[0]
    return f"{label}{HELD_SUFFIX}{hits_text(hold['hits'])}" if hold else label


def refresh_gate(run, task):
    if gate := merge_gate(task):
        set_merge_gate(run, task, gate["label"], gate.get("ref"))


def branch_gate(run, task, branch):
    """The merge gate of a task whose change waits as a branch: local mode, or pr mode before the request opens."""
    set_merge_gate(run, task, f"merge of {branch}")


def request_gate(run, task, number, url=None):
    """The merge gate of a task that waits for its request: `PR #<n>` or `MR !<n>`, and the request URL. Only a closed
    task waits for its merge: a request opened by a CI verify gets no gate. Without `url` the host is asked for it,
    unless the gate already holds this request with a URL."""
    if task_phase(task) != "awaiting_merge" or task.get("status") == "done":
        return
    host = run.host()
    label, gate = host.label(number), merge_gate(task)
    if not url:
        if gate and gate.get("label") == held_label(task, label) and gate.get("ref"):
            return
        url = host.pr(int(number)).url
    set_merge_gate(run, task, label, url)


def clear_merge_gate(run, task):
    """Clear the merge gate. `tg gate --clear` exits 0 when it is not set, so a repeat after a crash is fine."""
    tg_gate(run, task, clear=True)


def request_merge(run, task, head, by, batch=None):
    """Write `merge_requested = {head, by}` before a merge that a host or git call makes: a crash between the merge and the
    merge record then still tells `record` who merged. `batch` is the {number, head} of the combined request that `pr-merge`
    merges for a member; the member's own request never shows that merge."""
    run.write_meta(task, merge_requested={"head": head, "by": by, **({"batch": batch} if batch else {})})
    run.board.flush()


def landed_of(run, task, p):
    """(before, after) of a merged request whose head is not the one run.py checked and pushed, else None."""
    if not current_orders(run).rules["enabled"] or p.head == (task.get("meta") or {}).get("pushed") or not p.merge_commit:
        return None
    if not run.dry_run:
        run.target_ref(task, p.base_branch)
        if not commit_of(run, p.head):
            run.git("fetch", run.config["merge"]["remote"], f"refs/heads/{request_branch(run, task)}", check=False)
    fork = run.git("merge-base", f"{p.merge_commit}^1", p.head, check=False).stdout.strip()
    return (fork, p.head) if fork else None


def mark_merged(run, task, by, unset=(), landed=None, **extra):
    """Record that the task's change is in its target: merged_at, merged_by, cost and phase merged in one write (with the
    `unset` keys removed), then `tg done`. Every merge record goes through here. A merge recorded earlier keeps its
    merged_at, merged_by and cost."""
    meta = task.setdefault("meta", {})
    if not meta.get("merged_at") and by != "no-change":
        report_past_hold(run, task, by, landed)
    unset = (*unset, *(("merge_requested",) if "merge_requested" in meta else ()))
    sessions = None
    if not meta.get("merged_at"):
        cost, sessions = try_cost(run, task, "merged")
        fields = {"merged_at": run.now(), "merged_by": by, **({"cost": cost} if cost else {}), **extra}
        if meta.get("abandoned"):
            run.write_meta(task, unset=unset, **fields)  # an abandoned task keeps its phase
        else:
            transition(run, task, "merged", unset=unset, **fields)
    elif extra:
        run.set_meta(task, **extra)
    finish_merged(run, task)
    if sessions:  # a write of its own: its guard can fail, and the merge record must not
        run.set_meta(task, sessions=sessions)
    drop_ci_refs(run, task)


def finish_merged(run, task):
    """phase merged (with the `cost` of a task that closed outside git, which has no merge record), clear the merge gate, then
    `tg done`. A command that stops between them leaves phase merged on a task in progress or with its gate, and record calls
    this again. The task may be done already: a code host can close its issue, and `tg done` then keeps done_at and removes the
    tg:in-progress label the close left on the GitHub backend."""
    meta, cost, sessions = task.get("meta") or {}, None, None
    if not (meta.get("merged_at") or meta.get("cost") or meta.get("abandoned") or task["status"] == "done"):
        cost, sessions = try_cost(run, task, "merged")
    with run.board.together():
        if not meta.get("abandoned"):
            transition(run, task, "merged", **({"cost": cost} if cost else {}))
        if merge_gate(task):
            clear_merge_gate(run, task)
        run.board.done(task["id"])
    if task["status"] != "done":
        task["status"] = "done"
        run.marked_done.append(task["id"])
    if sessions:
        run.set_meta(task, sessions=sessions)
    open_approval(run, task)


class RepoShell:
    """What the holds and merges of close_rules ask about the repository and the owner's answers."""

    def __init__(self, run):
        self.run = run

    def orders(self):
        return current_orders(self.run)

    def commit_of(self, ref):
        return commit_of(self.run, ref)

    def is_ancestor(self, commit, of):
        return self.run.git("merge-base", "--is-ancestor", commit, of, check=False).returncode == 0

    def read_task(self, tid):
        return self.run.show(tid)

    def request_label(self, number):
        return self.run.host().label(number)

    def change_of(self, target, sha):
        return change_of(self.run, target, sha)

    def rule_hits(self, before, after):
        return merge_rule_hits(self.run, before, after)

    def hold_answer(self, hold):
        return hold_answer(self.run, hold)


class HoldShell(RepoShell):
    """What the hold rules of close_rules ask, for one task."""

    def __init__(self, run, task):
        super().__init__(run)
        self.task = task

    def rules_target(self, target_branch=None):
        return rules_target(self.run, self.task, target_branch)

    def owner_question(self, key):
        return owner_question(self.run, **key)

    def ask_owner(self, title, notes, options, default, key):
        return ask_owner(self.run, title, notes, options, default, **key)

    def withdraw_question(self, did, why):
        withdraw_question(self.run, did, why)

    def first_time_held(self, patch):
        """True once for each diff of the task in this command."""
        told = (self.task["id"], patch)
        first = told not in self.run.held_told
        self.run.held_told.add(told)
        return first

    def hold_back_writes(self):
        self.run.board.held = True

    def set_label(self, number, label, on):
        host = self.run.host()
        (host.add_label if on else host.remove_label)(number, label)

    def refresh_gate(self):
        refresh_gate(self.run, self.task)

    def write(self, meta=None, unset=None):
        """Set the `meta` keys and remove the `unset` keys."""
        if unset is None:
            self.run.set_meta(self.task, **meta)
        elif meta is None:
            self.run.unset_meta(self.task, *unset)
        else:
            self.run.write_meta(self.task, unset=unset, **meta)

    def say(self, event, detail, next=None, attempt=None, session=None):
        self.run.emit(event, self.task["id"], attempt, session, detail, next)


def check_hold(run, task, ref, target_branch=None):
    return crules.check_hold(task, close_context(run), HoldShell(run, task), ref, target_branch)


def sync_label(run, task):
    crules.sync_label(task, close_context(run), HoldShell(run, task))


def withdraw_hold(run, task, why):
    crules.withdraw_hold(task, close_context(run), HoldShell(run, task), why)


def report_past_hold(run, task, by, landed=None):
    crules.report_past_hold(task, close_context(run), HoldShell(run, task), by, landed)


def close_context(run):
    merge = run.config["merge"]
    return crules.CloseContext(run.pr_mode, run.dry_run, run.readonly, merge["remote"], merge["method"], run.config["rounds"]["cap"])
