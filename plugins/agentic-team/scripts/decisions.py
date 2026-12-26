"""Decision tasks: reading and writing one, its locks, and opening and closing an approval. decision_rules.py holds the rules."""

import contextlib
import json
import mailbox as mbx
import os
import sys
import tomllib

import board as brd
import decision_rules as decrules
import workflows as wfl
from clock import now_utc
from effects import flush_at_release, release_flush
from lifecycle import Refused
from notices import queue_notice


def meta_pairs(pairs):
    """The `key=value` pairs of `--meta`, read as tg reads them: a JSON value, else the text."""
    meta = {}
    for pair in pairs:
        key, _, raw = pair.partition("=")
        try:
            meta[key] = json.loads(raw)
        except ValueError:
            meta[key] = raw
    return meta


@contextlib.contextmanager
def workflow_lock(run):
    """Hold the workflow lock (flock) for the block. It is re-entrant within one command: `stage recheck` may open an approval,
    which takes the lock too."""
    if getattr(run, "workflow_held", False):
        yield
        return
    held = mbx.locked(os.path.join(run.run_dir, "locks", "workflow.lock"))
    try:
        held.__enter__()
    except mbx.Fail as exc:
        raise Refused(str(exc), exc.code)
    run.board.invalidate()  # the stage commands read the children and decisions of a whole workflow again
    run.workflow_held = True
    try:
        yield
    finally:
        run.workflow_held = False
        try:
            flush_at_release(run, sys.exc_info()[0] is not None)
        finally:
            held.__exit__(None, None, None)


def answers_of(run, catalog, text):
    """([answer 1, answer 2], resolution) of `--pick "<a>,<b>"`: each answer is a workflow name or `unsure`."""
    names = sorted(n for n, w in catalog.workflows.items() if not w.errors)
    parts = (text or "").split(",")
    if len(parts) != 2:
        raise Refused('--pick takes two answers, the Manager\'s and the subagent\'s, as "<name|unsure>,<name|unsure>"')
    try:
        answers = [wfl.parse_answer(part, names) for part in parts]
    except ValueError as exc:
        raise Refused(f"--pick: {exc}")
    return answers, wfl.resolve_pick(catalog.workflows, *answers, run.config["workflow_policy"]["when_unsure"])


STAGE_STATUSES = ("open", "in_progress", "done", "dropped", "ready", "blocked")


def stage_parts_of(run, stage):
    """Every task of the stage of `stage` under its instance: the stage task, and the parts that `stage split` made."""
    sid, parent = (stage.get("meta") or {}).get("stage"), stage.get("parent")
    if not sid or parent is None:
        return [stage]
    return [t for t in run.listing(statuses=STAGE_STATUSES, parent=parent)
            if (t.get("meta") or {}).get("stage") == sid and t["type"] == "task"]


def open_approval(run, stage, node=None):
    """A stage merged: its approval decision becomes due, once every part of the stage is merged. The owner is told once about a
    `human` one, through the notify queue. A decision that is open already, or done, is left as it is."""
    if run.dry_run or not decrules.may_open_approval(stage):
        return
    did = decrules.approval_of_parts(stage_parts_of(run, stage))
    if not did:
        return
    with workflow_lock(run):
        node = run.show(did)  # read again inside the lock: a manual approve may have answered it
        if not decrules.approval_waits(node):
            return
        fields = decrules.opened_approval(node, run.config["workflow_policy"], run.config["sessions"]["timezone"],
                                        now_utc())
        run.write_meta(node, **fields)
    run.emit("approval-opened", node["id"], None, None, *decrules.opened_line(node, fields))
    if node["meta"].get("approval_level") == "human":
        queue_notice(run, "decision", node["id"], None, decision_line(run, node["id"], node["title"]), decrules.opened_notice(node),
                     node["meta"].get("default") or "approve", fields.get("due_at"))


def close_approval(run, node, text, state="done", outcome=None, by=None):
    """Answer an approval decision: its notes hold the answer (a downstream brief pastes them), then `tg done`. `state` is
    the `approval_state` it keeps: `done`, or `skipped` and `cancelled` for a decision that ends with its stage."""
    fields = {"approval_state": state}
    if outcome:
        fields.update(approval_outcome=outcome, approved_by=by, answered_at=run.now())
    run.write_meta(node, **fields)
    run.board.edit(node["id"], notes=text)
    run.board.done(node["id"])
    node["status"] = "done"
    run.marked_done.append(node["id"])


DECISION_LOCK_SECONDS = 30


def decision_rows(run, did):
    return decrules.answer_rows(run.results_for(did))


def page_logins():
    """The logins that ~/.taskgraph/serve.toml lets answer an operator decision."""
    try:
        with open(os.path.expanduser("~/.taskgraph/serve.toml"), "rb") as fh:
            settings = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError):
        return []
    return decrules.allowed_logins(settings, "operator")


def decision_line(run, did, title):
    """The notice line of a decision that waits for the operator: with the page link when `[view] page_url` is set."""
    return decrules.waiting_line(did, title, decrules.decision_link(run.config["view"]["page_url"], run.project, did))


def decision_node(run, did, fresh=False):
    """The decision node, read now. Exit 4 for a node that is gone; a refusal for a node that is not a decision."""
    try:
        node = run.show(did, fresh=fresh)
    except Refused as exc:
        if exc.code == 1 and "no such task" in str(exc):
            raise decrules.Outcome(4, decrules.answer_payload("closed", f"Closed without an answer (#{did} is removed). Nothing was recorded."))
        raise
    if node["type"] != "decision":
        raise Refused(f"#{did} is a {node['type']}, not a decision")
    return node


@contextlib.contextmanager
def decision_lock(run, node):
    """Step 1: the lock of the decision; an approval takes the workflow lock first (the order is workflow, then decision)."""
    with contextlib.ExitStack() as stack:
        if decrules.is_approval(node):
            stack.enter_context(workflow_lock(run))
        try:
            stack.enter_context(mbx.locked(os.path.join(run.run_dir, "locks", f"decision-{node['id']}.lock"),
                                           mbx.lock_seconds(DECISION_LOCK_SECONDS)))
        except mbx.Fail as exc:
            raise Refused(str(exc), 1)
        stack.push(release_flush(run))
        run.board.expire([node["id"]])
        yield


def add_row(run, did, status, by, summary, fields):
    """Step 5: the row that records the answer. Its id is the record: the lowest decision row wins."""
    return run.add_result(did, decrules.DECISION_KIND, None, by, status, decrules.answer_body(fields), summary)


class DecisionShell:
    """What decision_rules writes when a decision is answered, for one decision."""

    def __init__(self, run, node):
        self.run, self.node, self.did = run, node, node["id"]

    def now(self):
        return self.run.now()

    def record_state(self, meta, unset=()):
        self.run.board.edit(self.did, meta=meta, unset=unset)

    def edit_notes(self, text):
        self.run.board.edit(self.did, notes=text)

    def end_approval(self, text, outcome, by):
        close_approval(self.run, self.node, text, outcome=outcome, by=by)

    def start_unless_closed(self):
        self.run.board.flush()  # the meta and the notes stand even when the node was closed meanwhile
        self.run.board.start(self.did)
        try:
            self.run.board.flush()
        except brd.Conflict:
            pass  # a bare `tg done` took it: it stays done, as `tg start --if-open` left it

    def mark_done(self):
        self.run.board.done(self.did)
        self.run.marked_done.append(self.did)
