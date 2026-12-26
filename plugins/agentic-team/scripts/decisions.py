"""Decision tasks: their fields, rows and answers, the workflow lock, and opening and closing an approval."""

import contextlib
import datetime
import json
import mailbox as mbx
import os
import re
import sys
import tomllib
import urllib.parse
from zoneinfo import ZoneInfo

import board as brd
import workflows as wfl
from effects import flush_at_release, release_flush
from lifecycle import APPROVE, one_line_text, Refused
from notices import queue_notice
from textutil import block, due_time, hours_from_now, INDENT, read_text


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


LEVEL = {level: rank for rank, level in enumerate(("auto", "manager", "human"))}
RISK_RANK = {level: rank for rank, level in enumerate(("low", "medium", "high"))}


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
    """A stage merged: its approval decision becomes due, once every part of the stage is merged. A `manager` decision gets its due
    time (`manager_due_hours`); a `human` one turns into an operator decision with its due time (`human_due_hours`, or none when it
    holds), and the owner is told once, through the notify queue. A decision that is open already, or done, is left as it is."""
    meta = stage.get("meta") or {}
    if run.dry_run or meta.get("stage_state") == "skipped" or not (meta.get("approval_id") or meta.get("stage_part")):
        return
    parts = stage_parts_of(run, stage)
    did = next((t["meta"]["approval_id"] for t in parts if (t.get("meta") or {}).get("approval_id")), None)
    if not did or any(t["status"] != "done" for t in parts):
        return
    with workflow_lock(run):
        node = run.show(did)  # read again inside the lock: a manual approve may have answered it
        nmeta = node.get("meta") or {}
        if node["status"] == "done" or nmeta.get("approval_state") != "pending":
            return
        policy, level = run.config["workflow_policy"], nmeta.get("approval_level")
        hold = level == "human" and nmeta.get("on_timeout") == "hold"
        fields = {"approval_state": "open", "opened_at": run.now()}
        due = None
        if not hold:
            due = hours_from_now(policy["human_due_hours"] if level == "human" else policy["manager_due_hours"])
            local = due.astimezone(ZoneInfo(run.config["sessions"]["timezone"]))
            fields.update(due_at=due.strftime("%Y-%m-%dT%H:%M:%SZ"), decide_by=local.date().isoformat())
        if level == "human":
            fields["decider"] = "operator"
        run.write_meta(node, **fields)
    waits = [b["id"] if isinstance(b, dict) else b for b in node.get("blocks") or []]
    when = "no deadline: it waits for you" if hold else f"due {fields['due_at']}, default {nmeta.get('default') or 'approve'}"
    run.emit("approval-opened", node["id"], None, None,
             f"{nmeta.get('approval_stage')} of #{node.get('parent')} merged; the {level} approval is open, {when}",
             f"run.py stage {node.get('parent')} approve {nmeta.get('approval_stage')}")
    if level == "human":
        queue_notice(run, "decision", node["id"], None, decision_line(run, node["id"], node["title"]),
                     "answer it with run.py stage " + f"{node.get('parent')} approve {nmeta.get('approval_stage')} --by operator"
                     + ("; " + ", ".join(f"#{b}" for b in waits) + " wait for it" if waits else ""),
                     nmeta.get("default") or "approve", fields.get("due_at"))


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


def shown_decisions(decisions):
    """The decisions to list as open: an approval that waits for its stage to merge (`pending`) is not one yet."""
    return [d for d in decisions if (d.get("meta") or {}).get("approval_state") != "pending"]


DECISION_KIND = "decision"  # the kind of the result rows that record an answer
DECIDED, DEFAULTED, OVERRIDE, REPLANNED = "DECIDED", "DEFAULTED", "OVERRIDE", "REPLANNED"
WINNING = (DECIDED, DEFAULTED)  # the statuses that can win; the lowest row id of these does
CUSTOM = "custom"  # the choice word of an answer in the owner's own words
VIAS = ("page", "manager", "cli")
DECISION_LOCK_SECONDS = 30
ANSWER_FIELD = re.compile(r"^(Choice|Label|Via|At):[ \t]*(.*)$")
BLOCK_FIELD = re.compile(r"^(Note|Custom|Plan):[ \t]*$")
OPTION_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,15}")
OPTIONS_MIN, OPTIONS_MAX = 2, 6


class Outcome(Refused):
    """A `decide` call that ends early: the exit code and the JSON payload of section 4.3."""

    def __init__(self, code, payload):
        super().__init__(payload["message"], code)
        self.payload = payload


def answer_payload(state, message, **fields):
    return {"state": state, "needs_replan": False, "delivery": None, "row": None, "winner": None, "message": message, **fields}


def decision_options(node):
    """The options of a decision: its `options` meta, or the one implicit option of an approval."""
    raw = (node.get("meta") or {}).get("options")
    found = [o for o in raw if isinstance(o, dict) and isinstance(o.get("key"), str) and o["key"]] if isinstance(raw, list) else []
    if not found and is_approval(node):
        found = [{"key": APPROVE, "label": "Approve"}]
    return found


def is_approval(node):
    return bool((node.get("meta") or {}).get("approval_state"))


def answer_body(fields):
    """The body of a decision row: Choice, Label, Via and At at column 0, then the text in a Note or Custom block."""
    lines = [f"Choice: {fields['choice']}"]
    if fields.get("label"):
        lines.append(f"Label: {one_line_text(fields['label'])}")
    lines += [f"Via: {fields['via']}", f"At: {fields['at']}"]
    body = "\n".join(lines) + "\n"
    for name in ("note", "custom", "plan"):
        if fields.get(name):
            body += block(name.capitalize(), fields[name])
    return body


def parse_answer(body):
    """The fields of a decision row: choice, label, via, at, and the note, custom or plan text (None when absent). Only a
    line at column 0 starts a field; the text of a block is indented."""
    found, current = {"note": None, "custom": None, "plan": None}, None
    for line in (body or "").splitlines():
        if current and (line.startswith(INDENT) or not line.strip()):
            found[current].append(line[len(INDENT):] if line.startswith(INDENT) else "")
            continue
        current = None
        if m := BLOCK_FIELD.match(line):
            current = m.group(1).lower()
            found[current] = []
        elif m := ANSWER_FIELD.match(line):
            found.setdefault(m.group(1).lower(), m.group(2).strip())
    for key in ("note", "custom", "plan"):
        found[key] = "\n".join(found[key]).strip() if found[key] is not None else None
    return {"choice": found.get("choice"), "label": found.get("label"), "via": found.get("via"), "at": found.get("at"),
            "note": found["note"], "custom": found["custom"], "plan": found["plan"]}


def decision_rows(run, did):
    return sorted((r for r in run.results_for(did) if r["kind"] == DECISION_KIND), key=lambda r: r["id"])


def winning_row(rows):
    """The answer that counts: the lowest row id of status DECIDED or DEFAULTED."""
    return next((r for r in rows if r["status"] in WINNING), None)


def winner_view(row):
    f = parse_answer(row.get("body"))
    return {"choice": f["choice"], "label": f["label"], "custom": f["custom"], "via": f["via"], "at": f["at"], "row": row["id"]}


def allowed_logins(decider):
    """The logins that ~/.taskgraph/serve.toml lists under [deciders] for a decider."""
    try:
        with open(os.path.expanduser("~/.taskgraph/serve.toml"), "rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError):
        return []
    found = (data.get("deciders") or {}).get(decider)
    return [x for x in found if isinstance(x, str)] if isinstance(found, list) else []


def decision_link(run, did):
    """The card's address: `[view] page_url` with `project=<this project>` in its query (the page may serve every project)
    and `#/decisions/<id>` as its fragment. A query and a fragment that the URL has are kept or replaced."""
    base = run.config["view"]["page_url"]
    if not base:
        return None
    parts = urllib.parse.urlsplit(base)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k != "project"]
    query.append(("project", run.project))
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query, quote_via=urllib.parse.quote), f"/decisions/{did}"))


def decision_line(run, did, title):
    """The notice line of a decision that waits for the operator: with the page link when `[view] page_url` is set."""
    link = decision_link(run, did)
    return f"Decision #{did} needs you: {title}" + (f" ({link})" if link else "")


def option_label(node, key):
    return next((o.get("label") for o in decision_options(node) if o["key"] == key), None)


def default_text(node):
    """The default of a decision for a notice: the label of its option when `default` is a key, else the text."""
    value = (node.get("meta") or {}).get("default")
    return option_label(node, value) or value


def decision_fields(run, args):
    """The meta of an operator decision from the flags of `add`, checked. A refusal names what is missing. Flags win over
    the same keys of --meta."""
    given = meta_pairs(args.meta)
    options, details = [], {}
    for item in args.detail or []:
        key, sep, text = item.partition("=")
        if not sep:
            raise Refused(f"--detail takes KEY=TEXT, not {item!r}")
        details[key] = text
    for item in args.option or []:
        key, sep, label = item.partition("=")
        if not sep or not OPTION_KEY.fullmatch(key) or not label.strip() or key == CUSTOM:
            raise Refused(f"--option takes KEY=LABEL with a key of letters, digits, - or _ (up to 16, not {CUSTOM!r}), not {item!r}")
        options.append({"key": key, "label": label.strip(), **({"detail": details[key]} if key in details else {})})
    if options == [] and isinstance(given.get("options"), list):
        options = given["options"]
    if unknown := sorted(set(details) - {o["key"] for o in options}):
        raise Refused(f"--detail names no option: {', '.join(unknown)}")
    keys = [o.get("key") for o in options if isinstance(o, dict)]
    problems = []
    if not OPTIONS_MIN <= len(options) <= OPTIONS_MAX or len(set(keys)) != len(keys):
        problems.append(f"{OPTIONS_MIN} to {OPTIONS_MAX} options with different keys (--option A=\"<label>\" --option B=\"<label>\")")
    recommend = args.recommend or given.get("recommended")
    if recommend not in keys:
        problems.append("--recommend <option key>")
    default = args.default if args.default is not None else given.get("default")
    if default != "hold" and default not in keys:
        problems.append("--default <option key>, or hold")
    long_term = (args.long_term if args.long_term is not None else given.get("long_term") or "").strip()
    if not long_term:
        problems.append('--long-term "<option>, because <reason>"')
    due_at = due_at_value(run, args.due_at) if args.due_at else given.get("due_at")
    day = args.due or given.get("decide_by")  # Taskgraph's own due date also names the deadline: the end of that day
    if not (due_at or day) and default != "hold":
        problems.append("--due-at <time> (a default that is not hold needs a deadline)")
    context = read_text(args.context_file) if args.context_file else given.get("context")
    if not ((context if isinstance(context, str) else "").strip() or (args.notes or "").strip()):
        problems.append("a description the owner can read on the card: --context-file <file> (a Markdown subset) or --notes \"<text>\"")
    if problems:
        raise Refused("an operator decision needs " + "; ".join(problems) + ". Example: run.py add \"<question>\" --type decision "
                      "--meta decider=operator --option A=\"<label>\" --option B=\"<label>\" --recommend A --default B "
                      "--long-term \"A, because <reason>\" --due-at 2026-12-03T18:00 --context-file <file> --blocks <ids>")
    fields = {"options": options, "recommended": recommend, "default": default, "long_term": long_term}
    ask = given.get("ask")
    fields["asked_by"] = {"session": "manager", **({"ask": ask} if isinstance(ask, int) and not isinstance(ask, bool) else {})}
    if due_at:
        fields["due_at"] = due_at
        fields["decide_by"] = due_day(run, due_at)
    elif day:
        fields["decide_by"] = str(day)
    if args.context_file:
        fields["context"] = context
    return fields


def due_at_value(run, text):
    """`--due-at` as an ISO time with its zone: a time with no zone is read in the project's time zone."""
    try:
        moment = datetime.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        raise Refused(f"--due-at must be an ISO time such as 2026-12-03T18:00, not {text!r}")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=ZoneInfo(run.config["sessions"]["timezone"]))
    return moment.isoformat(timespec="seconds")


def due_day(run, due_at):
    moment = datetime.datetime.fromisoformat(due_at)
    return moment.astimezone(ZoneInfo(run.config["sessions"]["timezone"])).date().isoformat()


def decision_node(run, did, fresh=False):
    """The decision node, read now. Exit 4 for a node that is gone; a refusal for a node that is not a decision."""
    try:
        node = run.show(did, fresh=fresh)
    except Refused as exc:
        if exc.code == 1 and "no such task" in str(exc):
            raise Outcome(4, answer_payload("closed", f"Closed without an answer (#{did} is removed). Nothing was recorded."))
        raise
    if node["type"] != "decision":
        raise Refused(f"#{did} is a {node['type']}, not a decision")
    return node


@contextlib.contextmanager
def decision_lock(run, node):
    """Step 1: the lock of the decision; an approval takes the workflow lock first (the order is workflow, then decision)."""
    with contextlib.ExitStack() as stack:
        if is_approval(node):
            stack.enter_context(workflow_lock(run))
        try:
            stack.enter_context(mbx.locked(os.path.join(run.run_dir, "locks", f"decision-{node['id']}.lock"),
                                           mbx.lock_seconds(DECISION_LOCK_SECONDS)))
        except mbx.Fail as exc:
            raise Refused(str(exc), 1)
        stack.push(release_flush(run))
        run.board.expire([node["id"]])
        yield


def decision_due(run, node):
    """When the decision is due, as an aware time: `due_at`, else the end of the `decide_by` day (or Taskgraph's own due date)
    in the project's time zone. None without a deadline."""
    meta = node.get("meta") or {}
    if meta.get("due_at"):
        return due_time(run, meta["due_at"], node["id"])
    day = meta.get("decide_by") or node.get("due")
    try:
        end = datetime.date.fromisoformat(str(day)) + datetime.timedelta(days=1)
    except ValueError:
        return None
    return datetime.datetime.combine(end, datetime.time(), tzinfo=ZoneInfo(run.config["sessions"]["timezone"]))


def default_answer(run, node):
    """(choice, label) that the deadline default would record, None when there is none to apply, and a string (why) when the
    decision cannot take its default."""
    meta = node.get("meta") or {}
    if is_approval(node):
        if meta.get("on_timeout") == "hold" and meta.get("approval_level") == "human":
            return "the approval holds until the owner answers"
        return APPROVE, "Approve"
    default = meta.get("default")
    if default in (None, "", "hold"):
        return None
    keys = [o["key"] for o in decision_options(node)]
    if keys and default not in keys:
        return f"its default {default!r} is not an option key"
    return one_line_text(default), option_label(node, default) or one_line_text(default)


def check_allowed(run, node, req):
    """Step 3: refuse a call that may not answer this decision."""
    meta = node.get("meta") or {}
    if is_approval(node) and meta.get("approval_state") == "pending":
        raise Refused(f"the approval #{node['id']} is not open yet: its stage has not merged")
    if req.default:
        if meta.get("decider") != "operator" and not is_approval(node):
            raise Refused(f"#{node['id']} is not an operator decision, so it has no deadline default")
        return
    if meta.get("decider") != "operator":
        hint = (f"; answer an approval with run.py stage {node.get('parent')} approve {meta.get('approval_stage')}"
                if is_approval(node) else "")
        raise Refused(f"#{node['id']} is not an operator decision (its decider is {meta.get('decider') or 'none'}){hint}")
    if req.via == "page" and (not req.by or req.by not in allowed_logins("operator")):
        raise Outcome(2, answer_payload("refused", "the identity is not allowed to answer this decision", reason="identity"))
    if req.replanned:
        return
    if req.custom is not None:
        if meta.get("hold_for"):
            keys = " or ".join(f"--choice {o['key']}" for o in decision_options(node))
            raise Refused(f"#{node['id']} takes no custom answer: pick {keys}, and put the words in --note-file")
        if is_approval(node):
            raise Refused(f"the approval #{node['id']} takes no custom answer: approve it (--choice {APPROVE}), or answer in the Manager session")
        if not req.custom:
            raise Refused("the custom answer is empty")
    elif req.choice not in [o["key"] for o in decision_options(node)]:
        keys = ", ".join(o["key"] for o in decision_options(node)) or "none: use --custom-file"
        raise Refused(f"{req.choice!r} is not an option of #{node['id']} (options: {keys})")


def answer_fields(run, node, req, replan_row=None):
    """The fields of the row that this call records."""
    now = run.now()
    if req.default:
        choice, label = default_answer(run, node)
        due = (node.get("meta") or {}).get("due_at") or (node.get("meta") or {}).get("decide_by") or node.get("due")
        return {"choice": choice, "label": label, "via": "default", "at": now, "note": f"Nobody answered by {due}."}
    if req.custom is not None:
        return {"choice": CUSTOM, "via": req.via, "at": now, "custom": req.custom}
    return {"choice": req.choice, "label": option_label(node, req.choice), "via": req.via, "at": now, "note": req.note or None}


def add_row(run, did, status, by, summary, fields):
    """Step 5: the row that records the answer. Its id is the record: the lowest decision row wins."""
    return run.add_result(did, DECISION_KIND, None, by, status, answer_body(fields), summary)


def row_summary(fields):
    if fields["choice"] == CUSTOM:
        return "custom: " + one_line_text(fields["custom"])[:120]
    return f"{fields['choice']}" + (f": {one_line_text(fields['label'])}" if fields.get("label") else "")


def answer_notes(node, row_id, fields):
    """The notes after the answer, or None when they have it already (a repair runs this step again)."""
    old = node.get("notes") or ""
    if fields["choice"] == CUSTOM:
        mark = f"Custom answer #{row_id}:"
        return None if mark in old else (old.rstrip() + "\n\n---\n" if old.strip() else "") + f"{mark}\n{fields['custom']}"
    mark = f"Decided #{row_id}:"
    if old.startswith(mark):
        return None
    head = f"{mark} {fields['choice']}" + (f": {one_line_text(fields['label'])}" if fields.get("label") else "")
    return head + (f"\n{fields['note']}" if fields.get("note") else "") + ("\n\n---\n" + old if old.strip() else "")


def finish_answer(run, node, row_id, fields, by):
    """Step 6: the meta, the notes, then `tg done` (a custom answer: `tg start`, and the decision stays open). It can run
    again on the same row: a repair does. An approval closes through close_approval."""
    did, custom = node["id"], fields["choice"] == CUSTOM
    meta = {"decided_choice": fields["choice"], "decided_by": by, "decided_at": fields["at"], "decided_row": row_id}
    if custom:
        meta["needs_replan"] = True
    run.edit_meta(did, **meta)
    notes = answer_notes(node, row_id, fields)
    if is_approval(node) and not custom:
        text = (f"Approved by default at {run.now()}: nobody answered by {(node.get('meta') or {}).get('due_at')}."
                if fields["via"] == "default" else f"Approved by operator via {fields['via']} at {fields['at']}.")
        close_approval(run, node, text, outcome="defaulted" if fields["via"] == "default" else "operator", by=by)
        return
    if notes is not None:
        run.board.edit(did, notes=notes)
    if custom:
        if node["status"] == "open":
            run.board.flush()  # the meta and the notes stand even when the node was closed meanwhile
            run.board.start(did)
            try:
                run.board.flush()
            except brd.Conflict:
                pass  # a bare `tg done` took it: it stays done, as `tg start --if-open` left it
        return
    if node["status"] != "done":
        run.board.done(did)
        run.marked_done.append(did)


def finish_replan(run, node, row_id, plan):
    """The write of `--replanned`: the plan in the notes, `needs_replan` removed, then `tg done`."""
    did, mark = node["id"], f"Re-planned #{row_id}:"
    run.board.edit(did, meta={"replanned_row": row_id, "replanned_at": run.now()}, unset=["needs_replan"])
    old = node.get("notes") or ""
    if mark not in old:
        run.board.edit(did, notes=old.rstrip() + f"\n\n---\n{mark}\n{plan}")
    if node["status"] != "done":
        run.board.done(did)
        run.marked_done.append(did)


def delivery_message(word, needs_replan):
    lead = "Recorded"
    if needs_replan:
        lead += " · Tasks stay blocked until the Manager re-plans"
    if word == "socket":
        return lead + " · Delivered to the Manager"
    return lead + " · Manager offline: picked up at the next drain"


def decided_in_rows(rows):
    """(winner row or None, the rows that are overrides, the replanned row or None)."""
    return (winning_row(rows), [r for r in rows if r["status"] == OVERRIDE], next((r for r in rows if r["status"] == REPLANNED), None))


def needs_replan(node, winner, replanned):
    """True for a custom winner that no REPLANNED row follows."""
    return bool(winner and replanned is None and parse_answer(winner.get("body"))["choice"] == CUSTOM)


def answered_state(node, winner, replanned):
    """True when step 6 of the newest row is written (the repair table of 7.2): an option or default winner has meta
    `decided_row` and is done; a custom winner has it too and is in progress with `needs_replan`; a REPLANNED row is
    followed by a done node with no `needs_replan`. A node that was closed outside counts as done."""
    meta = node.get("meta") or {}
    if replanned is not None:
        return node["status"] == "done" and not meta.get("needs_replan")
    if meta.get("decided_row") != winner["id"]:
        return False
    if needs_replan(node, winner, replanned):
        return node["status"] == "done" or (node["status"] == "in_progress" and meta.get("needs_replan") is True)
    return node["status"] == "done"


def seen_of(node):
    try:
        return int((node.get("meta") or {}).get("decided_seen") or 0)
    except (TypeError, ValueError):
        return 0
