"""The standing orders in force: what the files ask for, what the owner approved, and the question when they differ.

The owner's approval: the merge rules, the hold they put on a change, and the values of the standing orders that only
the owner loosens. merge_rules.py holds the pure half.
"""

import contextlib
import json
import mailbox as mbx
import os
import types

import merge_rules as mrules
from decisions import (add_row, DECIDED, decision_line, DECISION_LOCK_SECONDS, decision_rows, finish_answer, OVERRIDE,
                       parse_answer, row_summary, WINNING)
from lifecycle import APPROVE, FINISHED, meta_arg, owner_only, Refused
from notices import drop_notices, queue_notice
from runtime import order_lines, Orders, stop_order


PR_QUEUE = "pr-queue.md"
ORDERS = "orders"  # `hold_for` of a decision about the values of the orders; a held change has its task id there
ORDERS_OPTIONS = [{"key": "approve", "label": "Approve the new values"}, {"key": "keep", "label": "Keep the approved values"}]


def values_text(values):
    rules = values["merge_rules"]
    found = f"MERGE: {values['merge']}{', the running pr-manager merges' if values.get('pr_manager') else ''}, [merge_rules] "
    found += "on" if rules["enabled"] else "off"
    if rules["enabled"]:
        found += f" (max_files {rules['max_files']}, max_lines {rules['max_lines']}, {len(rules['hold_paths'])} hold paths)"
    return found


def loosening_text(changes):
    return "; ".join(f"{field} {json.dumps(old)} -> {json.dumps(new)}" for field, old, new in changes)


def owner_answer(run, did):
    """The newest answer to the decision `did`, an override included; None while it has none, or when it is gone."""
    try:
        rows = decision_rows(run, did)
    except Refused as exc:
        if "no such task" in str(exc):
            return None
        raise
    rows = [r for r in rows if r["status"] in (*WINNING, OVERRIDE)]
    if not rows:
        return None
    fields = parse_answer(rows[-1].get("body"))
    return types.SimpleNamespace(choice=fields["choice"], note=fields["note"], row=rows[-1]["id"],
                                 by=f"{rows[-1].get('author')} via {fields['via']}, decision #{did}")


def owner_question(run, **key):
    """The id of the open decision with this meta, or None."""
    return next((d["id"] for d in run.listing(("decision",), ("open", "in_progress"))
                 if all((d.get("meta") or {}).get(k) == v for k, v in key.items())), None)


def add_owner_question(run, title, notes, options, default, **key):
    fields = {"decider": "operator", "options": options, "default": default, **key}
    return run.tg("add", title, "--type", "decision", "--notes", notes, "--meta", *(meta_arg(k, v) for k, v in fields.items()))["id"]


def ask_owner(run, title, notes, options, default, **key):
    """The id of the open decision with the meta `key`, a new one when there is none. It holds until the owner answers:
    there is no deadline."""
    if did := owner_question(run, **key):
        return did
    did = add_owner_question(run, title, notes, options, default, **key)
    queue_notice(run, "decision", did, None, decision_line(run, did, title),
                 "the owner answers: run.py decide " + f"{did} --choice " + "|".join(o["key"] for o in options), default)
    return did


def withdraw_question(run, did, why):
    """Close a decision whose question no longer stands, so that nobody answers it."""
    try:
        node = run.show(did)
    except Refused as exc:
        if "no such task" in str(exc):
            return
        raise
    if node["type"] != "decision" or node["status"] in FINISHED:
        return
    run.board.edit(did, meta={"decided_seen": 0}, notes=f"{(node.get('notes') or '').rstrip()}\n\nWithdrawn: {why}".lstrip())
    run.board.done(did)
    drop_notices(run, "decision", {did})


def read_past_cache(run, what):
    """Read Taskgraph again, once per command for each `what`, past the cache of a GitHub-backed store. True when it read."""
    if run.readonly or what in run.reread:
        return False
    run.reread.add(what)
    run.board.load(fresh=True)
    return True


def orders_state(run):
    """What the files ask for and what holds (read_orders). A cache from before the first acceptance does not count as a
    project without one."""
    state = read_orders(run)
    if state.approved is None and read_past_cache(run, ORDERS):
        state = read_orders(run)
    return state


def current_orders(run):
    """The standing orders as they are in force: STOP and the prose from the file, MERGE: and [merge_rules] no looser
    than the owner approved."""
    values = orders_state(run).effective
    return Orders(order_lines(run)[0] or "None yet.", stop_order(run), values["merge"], values["merge_rules"], values["pr_manager"])


def read_orders(run):
    """`approved`: the values of the newest decision that the owner approved, None before the first; `asked`: the newest
    decision after it; `effective`: the values in force; `pending`: what waits for the owner; `foreign`: the text about a
    decision that is in force or open and that run.py did not open, None without one."""
    level = mrules.merge_level(order_lines(run)[1])
    current = {"merge": level, "merge_rules": mrules.rules_values(run.config["merge_rules"]), "pr_manager": False}
    approved = asked = foreign = None
    for node in sorted(run.listing(("decision",), ("open", "in_progress", "done")), key=lambda d: -d["id"]):
        if (node.get("meta") or {}).get("hold_for") != ORDERS:
            continue
        answer = owner_answer(run, node["id"])
        holds = bool(answer) and answer.choice == APPROVE
        if node["meta"].get("opened_by") != "run.py" and (holds or not answer and node["status"] not in FINISHED):
            foreign = foreign or (f"run.py did not open decision #{node['id']} about the orders"
                                  + (f", whose values are in force: approved by {answer.by}" if holds else ""),
                                  f"tell the owner; when they refuse it: run.py decide {node['id']} --choice keep{' --override' if holds else ''}")
        if holds:
            values = node["meta"].get("hold_values")
            approved = values if mrules.valid(values) else mrules.strictest()
            break
        asked = asked or {"id": node["id"], "values": node["meta"].get("hold_values"), "answer": answer,
                          "open": node["status"] not in FINISHED}
    if approved is None:  # what a running project already does stays allowed
        effective = {**current, "pr_manager": level != "pr-manager" and os.path.isfile(os.path.join(run.run_dir, PR_QUEUE))}
    else:
        effective = mrules.apply(approved, current)
    wanted = {**current, "pr_manager": level != "pr-manager" and effective["pr_manager"]}
    return types.SimpleNamespace(approved=approved, asked=asked, effective=effective, wanted=wanted, foreign=foreign,
                                 pending=mrules.loosened(effective, wanted))


def question_stands(state):
    """True when the newest question asks for the values of the files and nobody withdrew it."""
    return bool(state.pending and state.asked and state.asked["values"] == state.wanted and (state.asked["open"] or state.asked["answer"]))


def store_orders(run, values, why):
    """File values that need no owner as an approved decision."""
    did = add_owner_question(run, "Values of the standing orders and merge rules in force", values_text(values), ORDERS_OPTIONS, "keep",
                             hold_for=ORDERS, hold_values=values, opened_by="run.py")
    fields = {"choice": APPROVE, "label": why, "via": "run.py", "at": run.now()}
    row = add_row(run, did, DECIDED, "run.py", row_summary(fields), fields)
    finish_answer(run, run.show(did), row["id"], fields, "run.py")
    run.edit_meta(did, decided_seen=row["id"])


def sync_orders(run):
    """Bring the approved values up to date with the files: the first values and a tightening are stored at once, a
    loosening waits for an owner decision. True when it wrote."""
    if run.dry_run:
        return False
    state = orders_state(run)
    stale = state.asked and state.asked["open"] and not question_stands(state)
    write = bool(state.effective != state.approved or stale or state.pending and not question_stands(state))
    if write:
        with orders_lock(run):
            run.board.load(fresh=True)  # another command or machine may have settled it
            state = orders_state(run)
            if state.asked and state.asked["open"] and not question_stands(state):
                withdraw_question(run, state.asked["id"], "the files changed again")
            if state.approved is None:
                if earlier := next((t["id"] for t in run.board.everything() if t.get("project") == run.project
                                    and (t["meta"].get("merge_hold") or t["meta"].get("hold_for"))), None):
                    run.emit("warn", None, None, None, f"no approved decision about the orders is left, but #{earlier} shows that run.py "
                             "worked under approved orders before: somebody removed, dropped or refused it",
                             "tell the owner to check the values accepted now")
                store_orders(run, state.effective, "accepted on the first run")
                if state.effective["merge"] != "none" or state.effective["merge_rules"]["enabled"] or state.effective["pr_manager"]:
                    run.emit("orders-approved", None, None, None, "first run with approved orders: accepted the present values "
                             f"once ({values_text(state.effective)}); a later loosening waits for the owner")
            elif state.effective != state.approved:
                store_orders(run, state.effective, "stricter than before")
            if state.pending and not question_stands(state):
                ask_owner(run, "Loosen the standing orders or merge rules?",
                          f"The files ask for this: {loosening_text(state.pending)}.\nUntil you approve, run.py keeps the "
                          "approved values.", ORDERS_OPTIONS, "keep", hold_for=ORDERS, hold_values=state.wanted, opened_by="run.py")
            run.board.flush()
            state = orders_state(run)
    if state.foreign:
        run.emit("warn", None, None, None, *state.foreign)
    if state.pending:
        run.emit("orders-changed", None, None, None, *pending_orders(state))
    return write


def pending_orders(state):
    """(what waits for the owner, the next step) of a loosening that is not in force."""
    what, asked = loosening_text(state.pending), state.asked
    if not question_stands(state):
        return f"{what}: not in force; record asks the owner", "run.py record"
    if asked["answer"]:
        return (f"{what}: the owner did not approve it ({asked['answer'].by}); the approved values stay",
                "set the files back to the approved values")
    return (f"{what}: not in force; decision #{asked['id']} asks the owner",
            owner_only(asked["id"], APPROVE, "keep"))


@contextlib.contextmanager
def orders_lock(run):
    try:
        with mbx.locked(os.path.join(run.run_dir, "locks", "orders.lock"), mbx.lock_seconds(DECISION_LOCK_SECONDS)):
            yield
    except mbx.Fail as exc:
        raise Refused(str(exc), 1)
