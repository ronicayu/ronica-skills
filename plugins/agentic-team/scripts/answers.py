"""`decide`, and what an answer or a passed deadline does to the tasks that wait for it."""

import contextlib
import datetime
import mailbox as mbx
import os
import sys
import types

import board as brd
from briefs import quote
from decisions import (add_row, answer_fields, answer_payload, answered_state, check_allowed, CUSTOM, DECIDED,
                       decided_in_rows, decision_due, DECISION_KIND, decision_lock, decision_node, decision_options,
                       decision_rows, default_answer, DEFAULTED, delivery_message, finish_answer, finish_replan,
                       needs_replan, Outcome, OVERRIDE, parse_answer, REPLANNED, row_summary, seen_of, STAGE_STATUSES,
                       winner_view)
from effects import effect, PLUGIN_ROOT
from lifecycle import APPROVE, hold_of, ids_text, one_line_text, Refused
from mailfiles import recorded_socket
from sessions import manager_session_id
from standing_orders import ORDERS, owner_answer, values_text
from textutil import clean_text, first_line, INDENT, read_text_file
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


def run_decide(run, did, req):
    """The steps of section 7.2, in order, for one call: the lock, the fresh read, the guards, the rows, the new row, the
    state, the release, the doorbell. Each step is one function or one block, so the order is easy to change."""
    pre = decision_node(run, did)
    rings = req.override or req.via not in ("manager", "default")  # a doorbell follows the answer
    with decision_lock(run, pre):                                          # step 1
        node = decision_node(run, did, fresh=True)                         # step 2
        check_allowed(run, node, req)                                      # step 3
        rows = decision_rows(run, did)                                     # step 4
        winner, overrides, replanned = decided_in_rows(rows)
        if req.replanned:
            return file_replan(run, node, winner, replanned, req)  # it repairs first, then checks T21's guard
        if req.default:
            answer = default_answer(run, node)
            if answer is None or isinstance(answer, str):
                raise Refused(f"#{did} has no default to apply" + (f": {answer}" if answer else ""))
            if (due := decision_due(run, node)) is None or datetime.datetime.now(datetime.timezone.utc) < due:
                raise Refused(f"the deadline of #{did} has not passed" if due else f"#{did} has no deadline")
        if winner is not None:  # a call that finds a row without its state finishes step 6 of it (repair)
            try:
                if finish_winner(run, node, winner, replanned):
                    run.emit("decision-repaired", did, None, None, f'"{node["title"]}": finished the state of answer #{winner["id"]}')
            except (Refused, brd.Conflict):
                pass
        if winner is not None and not req.override:
            raise Outcome(5 if winner["status"] == DEFAULTED else 3, lost_payload(run, node, winner))
        if winner is None and node["status"] == "done":
            raise Outcome(4, answer_payload("closed", f"Closed without an answer (#{did} is done). Nothing was recorded."))
        if winner is None and req.override:
            raise Refused(f"#{did} has no answer to override; answer it")
        fields = answer_fields(run, node, req)
        if req.override:
            row = add_row(run, did, OVERRIDE, "operator", row_summary(fields), fields)                      # step 5, nothing else changes
        else:
            row = add_row(run, did, DECIDED if not req.default else DEFAULTED, "run.py" if req.default else "operator",
                          row_summary(fields), fields)                                                        # step 5
            try:                                                                                             # step 6
                finish_answer(run, node, row["id"], fields, "run.py" if req.default else "operator")
                if req.via == "manager" and (node.get("meta") or {}).get("hold_for") != ORDERS:
                    run.edit_meta(did, decided_seen=row["id"])  # the Manager that files it needs no later `decided` line
                if not rings:  # no doorbell, so nothing outside runs between this write and step 6: they go out together
                    run.edit_meta(did, decided_delivery="none")
                run.board.flush()
            except (Refused, brd.Conflict):
                pass  # the row stands; the next record or decide finishes it (repair)
    waits = needs_replan(node, winner, replanned) if req.override else fields["choice"] == CUSTOM
    word = ring_manager(run, did, row["id"]) if rings else "none"  # step 8
    if rings and not req.override:
        with contextlib.suppress(Refused, brd.Conflict):
            run.edit_meta(did, decided_delivery=word)  # the page's History shows it; the row stands without it
            run.board.flush()
    return 0, answer_payload("recorded", delivery_message(word, waits), needs_replan=waits, delivery=word, row=row["id"])


def lost_payload(run, node, winner):
    view = winner_view(winner)
    who = "the default" if winner["status"] == DEFAULTED else {"manager": "the Manager", "page": "you", "cli": "the terminal"}.get(view["via"], "someone")
    what = view["custom"] and "your own answer" or f"{view['choice']}" + (f": {view['label']}" if view["label"] else "")
    word = "Default applied" if winner["status"] == DEFAULTED else f"Already decided by {who}"
    return answer_payload("defaulted" if winner["status"] == DEFAULTED else "already_decided", f"{word} at {view['at']}: {what}", winner=view)


def file_replan(run, node, winner, replanned, req):
    """`--replanned`: the Manager's own session files the plan that follows a custom answer (T21). A row or a state that an
    earlier call left unfinished is finished first (T7b, T7c), so a re-plan that was cut short is completed by this call."""
    did = node["id"]
    session = (os.environ.get("CLAUDE_CODE_SESSION_ID") or "").strip()
    if not session or session != manager_session_id(run):
        raise Refused("only the Manager's own session may file a re-plan: $CLAUDE_CODE_SESSION_ID must be the session in the "
                      "run directory's manager-session file")
    if not req.note:
        raise Refused("--replanned needs --note-file with the plan")
    try:
        if finish_winner(run, node, winner, replanned):
            run.emit("decision-repaired", did, None, None, f'"{node["title"]}": finished the state of the newest answer')
            node = decision_node(run, did, fresh=True)
    except (Refused, brd.Conflict):
        pass
    if replanned is not None:
        raise Refused(f"#{did} waits for no re-plan: it was re-planned already (row #{replanned['id']})")
    if winner is None or parse_answer(winner.get("body"))["choice"] != CUSTOM:
        raise Refused(f"#{did} waits for no re-plan: no custom answer won. After an override of an option or default winner, "
                      "re-plan by editing the tasks; there is nothing to file")
    if node["status"] == "done" or (node.get("meta") or {}).get("needs_replan") is not True:
        raise Refused(f"#{did} waits for no re-plan: it is closed, or its custom answer is not recorded as waiting yet")
    fields = {"choice": "replanned", "via": "manager", "at": run.now(), "plan": req.note}
    row = add_row(run, did, REPLANNED, "manager", "re-planned: " + one_line_text(req.note)[:120], fields)
    try:
        finish_replan(run, node, row["id"], req.note)
        run.edit_meta(did, decided_seen=row["id"])  # the Manager that filed it needs no later line
        run.board.flush()
        run.emit("decision-replanned", did, None, None, f'"{node["title"]}": the plan after the custom answer is filed; its tasks are released')
    except (Refused, brd.Conflict):
        pass  # the row stands; record repairs the state and prints the line
    return 0, answer_payload("recorded", "Recorded · Re-planned", delivery="none", row=row["id"])


def decide_core(run, did, req):
    """(exit code, payload) of one `decide` call; the single path that the page, the Manager and the deadline default use."""
    try:
        return run_decide(run, did, req)
    except Outcome as out:
        return out.code, out.payload
    except Refused as exc:
        if exc.code != 2:
            raise
        return 2, answer_payload("refused", str(exc))


def decide_request(args):
    """The request of a `decide` call from its arguments; the files are read here."""
    if args.custom_file is not None and (args.note_file is not None or args.choice):
        raise Refused("--custom-file is the whole answer: it excludes --note-file and --choice")
    if sum([bool(args.choice), args.custom_file is not None, args.default, args.replanned]) != 1:
        raise Refused("give exactly one of --choice, --custom-file, --default or --replanned")
    if args.override and (args.default or args.replanned):
        raise Refused("--override sends an answer: use --choice or --custom-file with it")
    custom = note = None
    if args.custom_file is not None:
        custom = clean_text(read_text_file(args.custom_file), "the custom answer")
        if not custom:
            raise Refused("the custom answer is empty")
    if args.note_file is not None:
        note = clean_text(read_text_file(args.note_file), "the note") or None
    return types.SimpleNamespace(choice=args.choice, custom=custom, note=note, via="default" if args.default else args.via,
                                 by=args.by, default=args.default, override=args.override, replanned=args.replanned)


def cmd_decide(run, args):
    """`decide <id>`: record the answer to an operator decision. Exit 0 recorded, 2 refused, 3 already decided, 4 closed,
    5 defaulted first; the JSON of section 4.3 with --json."""
    try:
        code, payload = decide_core(run, args.id, decide_request(args))
    except Refused as exc:
        if exc.code != 2:
            raise
        code, payload = 2, answer_payload("refused", str(exc))
    run.exit_code = code
    if run.json:
        run.payload = payload
        return
    detail = payload["message"] + (f" (row #{payload['row']}, delivery {payload['delivery']})" if payload["row"] else "")
    run.emit("decide", args.id, None, None, f"{payload['state']}: {detail}")
    if code not in (0, 3, 5):
        print(f"run.py: {payload['message']}", file=sys.stderr)


def apply_decision_defaults(run, snap):
    """The deadline default of each open operator decision that has its card (options or `due_at`; an approval has its own,
    `approve_due`): through the same path as an answer. Returns the ids it answered. A decision from before the card
    fields keeps its free-text default as a note: once its deadline has passed it gets one `warn` line and is left for
    the Manager to answer."""
    done = []
    for d in list(snap.decisions):
        meta = d.get("meta") or {}
        if meta.get("approval_state") or meta.get("decider") != "operator" or d["status"] != "open":
            continue
        answer = default_answer(run, d)
        if answer is None:
            continue
        due = decision_due(run, d)
        past = due is not None and datetime.datetime.now(datetime.timezone.utc) >= due
        if not (decision_options(d) or meta.get("due_at")):
            if past and not meta.get("legacy_default_warned"):
                run.emit("warn", d["id"], None, None,
                         f'decision #{d["id"]} "{d["title"]}" has a free-text default ({one_line_text(meta.get("default"))[:80]!r}) from before the card fields '
                         "and its deadline has passed. run.py does not apply it: answer it in this session (tg edit --notes, then tg done, as before)")
                with contextlib.suppress(Refused, brd.Conflict):
                    run.edit_meta(d["id"], legacy_default_warned=True)
            continue
        if isinstance(answer, str):
            run.emit("warn", d["id"], None, None, f"decision #{d['id']}: {answer}; the default is not applied")
            continue
        if not past:
            continue
        try:
            code, payload = decide_core(run, d["id"], types.SimpleNamespace(
                choice=None, custom=None, note=None, via="default", by="run.py", default=True, override=False, replanned=False))
        except Refused as exc:  # a lock timeout or a failing tg: this decision waits for the next drain, the others go on
            run.emit("warn", d["id"], None, None, f"decision #{d['id']}: the default could not be applied: {first_line(str(exc))}")
            continue
        if code == 0:
            run.edit_meta(d["id"], decided_seen=payload["row"])  # this drain prints it: the pick-up does not print it again
            snap.decisions.remove(d)
            label = answer[1] if answer[1] != answer[0] else ""
            run.emit("decision-defaulted", d["id"], None, None,
                     f'"{d["title"]}": nobody answered by {meta.get("due_at") or meta.get("decide_by") or d.get("due")}; '
                     f'applied the default {answer[0]}' + (f' "{label}"' if label else ""))
            done.append(d["id"])
    return done


def repair_decision(run, did):
    """T7: the winning row of an open decision has no state yet (step 6 failed after step 5). Take the lock, read again, and
    finish step 6. True when it wrote something."""
    node = decision_node(run, did)
    with decision_lock(run, node):
        node = decision_node(run, did, fresh=True)
        winner, _, replanned = decided_in_rows(decision_rows(run, did))
        return finish_winner(run, node, winner, replanned)


def finish_winner(run, node, winner, replanned):
    """T7: write step 6 of the winning row again when it is not written (a failed step 6 left the row). True when it wrote."""
    if winner is None or answered_state(node, winner, replanned):
        return False
    if replanned is not None:
        finish_replan(run, node, replanned["id"], parse_answer(replanned.get("body"))["plan"] or "")
    else:
        finish_answer(run, node, winner["id"], parse_answer(winner.get("body")), "run.py" if winner["status"] == DEFAULTED else "operator")
    run.board.flush()  # inside the caller's try: a failed write is a repair for the next call, not a crash
    return True


def pickup_decisions(run, snap, answered):
    """The lines for answers that no drain printed yet (meta `decided_seen`), the repair of an answer whose state was not
    written, the standing `needs re-plan` line, and the decisions closed with no answer."""
    rows = [r for rs in snap.results.values() for r in rs if r["kind"] == DECISION_KIND]
    if answered:  # a default written by this drain
        rows = [r for d in run.listing(("decision",), STAGE_STATUSES) for r in run.results_for(d["id"]) if r["kind"] == DECISION_KIND]
    by_task = {}
    for r in rows:
        by_task.setdefault(r["task_id"], []).append(r)
    structured_done = [t for t in snap.by_id.values() if t["type"] == "decision" and t["status"] == "done"
                       and (t.get("meta") or {}).get("options") and "decided_seen" not in (t.get("meta") or {})
                       and not (t.get("meta") or {}).get("approval_state") and t["id"] not in by_task]
    if not by_task and not structured_done:
        return
    nodes = {d["id"]: d for d in run.listing(("decision",), ("open", "in_progress", "done"))}
    for did in sorted(by_task):
        node = nodes.get(did)
        if node is None:
            continue
        winner, overrides, replanned = decided_in_rows(sorted(by_task[did], key=lambda r: r["id"]))
        if winner is None:
            continue
        if not answered_state(node, winner, replanned):
            with contextlib.suppress(Refused, brd.Conflict):
                if repair_decision(run, did):
                    node = decision_node(run, did)
                    run.emit("decision-repaired", did, None, None, f'"{node["title"]}": finished the state of answer #{winner["id"]}')
        seen, printed = seen_of(node), []
        view = winner_view(winner)
        replan_now = needs_replan(node, winner, replanned)
        hold = (node.get("meta") or {}).get("hold_for")
        if winner["id"] > seen:
            how = "default" if winner["status"] == DEFAULTED else f"operator via {view['via']}"
            if view["choice"] == CUSTOM:
                text = "".join(f"\n{INDENT}{line}" for line in (view["custom"] or "").splitlines())
                run.emit("decided", did, None, None, f"custom ({how}) — needs re-plan{text}",
                         f"re-plan, then run decide {did} --replanned --note-file <plan>")
            elif hold == ORDERS and view["choice"] == APPROVE:
                run.emit("orders-approved", None, None, None,
                         f"{values_text(node['meta']['hold_values'])}; approved by {owner_answer(run, did).by}")
            else:
                run.emit("decided", did, None, None, f'{view["choice"]}' + (f' "{view["label"]}"' if view["label"] and view["label"] != view["choice"] else "")
                         + f" ({how})")
            printed.append(winner["id"])
        for r in overrides:
            if r["id"] > seen:
                o = winner_view(r)
                says = f"custom: {one_line_text(o['custom'] or '')[:120]}" if o["choice"] == CUSTOM else o["choice"]
                was = "default" if winner["status"] == DEFAULTED else f"operator via {view['via']}"
                run.emit("decision-override", did, None, None, f"winner {view['choice']} ({was}), owner now says {says}",
                         ("the merge rules follow the new answer" if hold == ORDERS or hold_of(run.show(int(hold))).get("decision") == did
                          else "nothing: a later question took its place") if hold else
                         f"re-plan what the new answer changes; the first answer {view['choice']} still stands for the rules")
                printed.append(r["id"])
        if replanned is not None and replanned["id"] > seen:
            run.emit("decision-replanned", did, None, None, f'"{node["title"]}": the plan after the custom answer is filed')
            printed.append(replanned["id"])
        if printed:
            run.edit_meta(did, decided_seen=max(printed))
        elif replan_now and node["status"] != "done":
            run.emit("decision", did, None, None,
                     f'needs re-plan since {run.zone_time((node.get("meta") or {}).get("decided_at")) or "an unknown time"}; '
                     f'blocks {ids_text(open_blocks(node, snap))}',
                     f"re-plan, then run decide {did} --replanned --note-file <plan>")
    for node in structured_done:
        run.edit_meta(node["id"], decided_seen=0)
        run.emit("decision-closed-unanswered", node["id"], None, None, f'"{node["title"]}" was closed with no answer row')


def add_premise_flags(p):
    p.add_argument("--premise", metavar="SENTENCE", help="the one sentence that every failed fix took for granted (principle "
                   "attack-the-premise): the worker tests it first. Required while `record` shows an open premise-hint")
    p.add_argument("--no-premise", metavar="WHY", help="instead of --premise: why no shared premise applies; the worker is told nothing")
