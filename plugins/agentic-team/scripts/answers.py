"""`decide`, and what an answer or a passed deadline does to the tasks that wait for it."""

import contextlib
import mailbox as mbx
import os
import sys

import board as brd
import decision_rules as decrules
from briefs import quote
from clock import now_utc
from decisions import add_row, decision_lock, decision_node, decision_rows, DecisionShell, page_logins, STAGE_STATUSES
from effects import effect, PLUGIN_ROOT
from lifecycle import Refused
from mailfiles import recorded_socket
from sessions import manager_session_id
from standing_orders import owner_answer, values_text
from textutil import due_time, read_text_file
from worktrees import open_blocks


def ring_manager(run, did, row_id):
    """Step 8: one doorbell line to the Manager's inbox socket. `queued`: no address is recorded, so the next `record` finds
    the row. `failed`: an address is recorded and the post failed; the row stands and the next `record` finds it."""
    path = recorded_socket(run)
    if not path:
        return "queued"
    effect()
    ok, _ = mbx.post_line(path, mbx.DECISION_DOORBELL.format(id=did, row=row_id, record=quote(os.path.join(PLUGIN_ROOT, "scripts", "run")) + " record"))
    return "socket" if ok else "failed"


class DueShell:
    """The clock, the due times and the tolerance for a failed write that both shells need."""

    def clock(self):
        return now_utc()

    def due_time(self, value, did):
        return due_time(self.run, value, did)

    def repairable(self):
        return contextlib.suppress(Refused, brd.Conflict)


class AnswerShell(DueShell, DecisionShell):
    """What decision_rules asks and does for one `decide` call on one decision."""

    def rows(self):
        return decision_rows(self.run, self.did)

    def page_logins(self):
        return page_logins()

    def own_session(self):
        return (os.environ.get("CLAUDE_CODE_SESSION_ID") or "").strip()

    def manager_session(self):
        return manager_session_id(self.run)

    def read_decision(self):
        return decision_node(self.run, self.did, fresh=True)

    def add_row(self, status, by, summary, fields):
        return add_row(self.run, self.did, status, by, summary, fields)

    def flush(self):
        self.run.board.flush()

    def ring_manager(self, row):
        return ring_manager(self.run, self.did, row)

    def say(self, event, detail, next=None):
        self.run.emit(event, self.did, None, None, detail, next)


class DrainShell(DueShell):
    """What decision_rules asks and does for the decisions of one `record`."""

    def __init__(self, run, snap):
        self.run, self.snap = run, snap

    def apply_default(self, did):
        return decide_core(self.run, did, decrules.DEADLINE)

    def repair(self, did):
        return repair_decision(self.run, did)

    def read_decision(self, did):
        return decision_node(self.run, did)

    def read_task(self, tid):
        return self.run.show(tid)

    def answered_by(self, did):
        return owner_answer(self.run, did).by

    def orders_text(self, values):
        return values_text(values)

    def open_blocks(self, node):
        return open_blocks(node, self.snap)

    def zone_time(self, stamp):
        return self.run.zone_time(stamp)

    def mark_seen(self, did, row):
        self.run.edit_meta(did, decided_seen=row)

    def mark_warned(self, did):
        self.run.edit_meta(did, legacy_default_warned=True)

    def say(self, event, did, detail, next=None):
        self.run.emit(event, did, None, None, detail, next)


def run_decide(run, did, req):
    """The steps of section 7.2 for one call: the lock and the fresh read (1, 2), the rules (3 to 6), the release, the doorbell (8)."""
    pre = decision_node(run, did)
    with decision_lock(run, pre):
        node = decision_node(run, did, fresh=True)
        ops = AnswerShell(run, node)
        recorded = decrules.record_answer(node, ops, req, run.config["sessions"]["timezone"])
    return 0, decrules.report_answer(recorded, ops)


def decide_core(run, did, req):
    """(exit code, payload) of one `decide` call; the single path that the page, the Manager and the deadline default use."""
    try:
        return run_decide(run, did, req)
    except decrules.Outcome as out:
        return out.code, out.payload
    except Refused as exc:
        if exc.code != 2:
            raise
        return 2, decrules.answer_payload("refused", str(exc))


def cmd_decide(run, args):
    """`decide <id>`: record the answer to an operator decision. Exit 0 recorded, 2 refused, 3 already decided, 4 closed,
    5 defaulted first; the JSON of section 4.3 with --json."""
    try:
        code, payload = decide_core(run, args.id, decrules.decide_request(args, read_text_file))
    except Refused as exc:
        if exc.code != 2:
            raise
        code, payload = 2, decrules.answer_payload("refused", str(exc))
    run.exit_code = code
    if run.json:
        run.payload = payload
        return
    run.emit("decide", args.id, None, None, decrules.answer_line(payload))
    if code not in (0, 3, 5):
        print(f"run.py: {payload['message']}", file=sys.stderr)


def apply_decision_defaults(run, snap):
    """Apply the default of each decision whose deadline has passed; the ids of those it answered, which leave the open ones."""
    done = decrules.apply_defaults(list(snap.decisions), DrainShell(run, snap), run.config["sessions"]["timezone"])
    snap.decisions = [d for d in snap.decisions if d["id"] not in done]
    return done


def repair_decision(run, did):
    """T7: the winning row of an open decision has no state yet (step 6 failed after step 5). Take the lock, read again, and
    finish step 6. True when it wrote something."""
    node = decision_node(run, did)
    with decision_lock(run, node):
        node = decision_node(run, did, fresh=True)
        winner, _, replanned = decrules.decided_in_rows(decision_rows(run, did))
        return decrules.finish_winner(node, AnswerShell(run, node), winner, replanned)


def pickup_decisions(run, snap, answered):
    rows = [r for rs in snap.results.values() for r in rs]
    if answered:  # a default written by this drain
        rows = [r for d in run.listing(("decision",), STAGE_STATUSES) for r in run.results_for(d["id"])]
    by_task = decrules.rows_by_decision(rows)
    unanswered = decrules.closed_unanswered(snap.by_id.values(), by_task)
    if by_task or unanswered:
        nodes = {d["id"]: d for d in run.listing(("decision",), ("open", "in_progress", "done"))}
        decrules.pick_up_answers(by_task, nodes, unanswered, DrainShell(run, snap))


def add_premise_flags(p):
    p.add_argument("--premise", metavar="SENTENCE", help="the one sentence that every failed fix took for granted (principle "
                   "attack-the-premise): the worker tests it first. Required while `record` shows an open premise-hint")
    p.add_argument("--no-premise", metavar="WHY", help="instead of --premise: why no shared premise applies; the worker is told nothing")
