"""The rules of a decision: its fields, who may answer it, the row that records an answer, the state that follows from the
rows, the deadline default, and what `record` says about an answer.

A rule reaches Taskgraph, the clock, the Manager's inbox and the owner's settings only through its `ops` argument. The
commands pass the object that does the work; a test passes one that answers from a script."""
import datetime
import re
import unicodedata
import urllib.parse
from dataclasses import dataclass
from typing import Any, ContextManager, NamedTuple, Protocol
from zoneinfo import ZoneInfo

from clock import read_time, utc_text
from host import first_line
from lifecycle import APPROVE, Refused, hold_of, holds_for_owner, ids_text, one_line_text

DECISION_KIND = "decision"  # the kind of the result rows that record an answer
DECIDED, DEFAULTED, OVERRIDE, REPLANNED = "DECIDED", "DEFAULTED", "OVERRIDE", "REPLANNED"
WINNING = (DECIDED, DEFAULTED)  # the statuses that can win; the lowest row id of these does
CUSTOM = "custom"  # the choice word of an answer in the owner's own words
VIAS = ("page", "manager", "cli")
ORDERS = "orders"  # `hold_for` of a decision about the values of the orders; a held change has its task id there
ANSWER_FIELD = re.compile(r"^(Choice|Label|Via|At):[ \t]*(.*)$")
BLOCK_FIELD = re.compile(r"^(Note|Custom|Plan):[ \t]*$")
OPTION_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,15}")
OPTIONS_MIN, OPTIONS_MAX = 2, 6
TEXT_MAX = 4000  # characters of a custom answer, a note or a plan
INDENT = "    "  # every line of a Note, Custom or Plan block: a line of the text can never start a field


class Outcome(Refused):
    """A `decide` call that ends early: the exit code and the JSON payload of section 4.3."""

    def __init__(self, code, payload):
        super().__init__(payload["message"], code)
        self.payload = payload


@dataclass(frozen=True)
class AnswerRequest:
    """One `decide` call."""
    choice: str | None = None
    custom: str | None = None
    note: str | None = None
    via: str = "cli"
    by: str | None = None
    default: bool = False
    override: bool = False
    replanned: bool = False


DEADLINE = AnswerRequest(via="default", by="run.py", default=True)  # the call that applies the default of a passed deadline


class Recorded(NamedTuple):
    """The row that a `decide` call filed."""
    row: int
    waits: bool  # the tasks stay blocked until the Manager files a re-plan
    rings: bool  # a doorbell to the Manager follows
    override: bool = False
    replan: bool = False


class DueOps(Protocol):
    def clock(self) -> datetime.datetime: ...
    def due_time(self, value: Any, did: int) -> datetime.datetime | None: ...
    def repairable(self) -> ContextManager[Any]:
        """A block in which a refused write, or one that lost to another writer, ends the block and nothing else: a later
        call finds the row and finishes its state."""
        ...


class FinishOps(Protocol):
    """The writes of an answer's state, for one decision. They do not change the node that the rule holds."""
    def now(self) -> str: ...
    def record_state(self, meta: dict[str, Any], unset: tuple[str, ...] = ()) -> None: ...
    def edit_notes(self, text: str) -> None: ...
    def end_approval(self, text: str, outcome: str, by: str) -> None: ...
    def start_unless_closed(self) -> None: ...
    def mark_done(self) -> None: ...


class AnswerOps(DueOps, FinishOps, Protocol):
    """One `decide` call on one decision."""
    def rows(self) -> list[dict]: ...
    def page_logins(self) -> list[str]: ...
    def own_session(self) -> str: ...
    def manager_session(self) -> str | None: ...
    def read_decision(self) -> dict: ...
    def add_row(self, status: str, by: str, summary: str, fields: dict[str, Any]) -> dict: ...
    def flush(self) -> None: ...
    def ring_manager(self, row: int) -> str: ...
    def say(self, event: str, detail: str, next: str | None = None) -> None: ...


class DrainOps(DueOps, Protocol):
    """What `record` does with the decisions of the project."""
    def apply_default(self, did: int) -> tuple[int, dict]: ...
    def repair(self, did: int) -> bool: ...
    def read_decision(self, did: int) -> dict: ...
    def read_task(self, tid: int) -> dict: ...
    def answered_by(self, did: int) -> str: ...
    def orders_text(self, values: dict) -> str: ...
    def open_blocks(self, node: dict) -> list[int]: ...
    def zone_time(self, stamp: Any) -> str | None: ...
    def mark_seen(self, did: int, row: int) -> None: ...
    def mark_warned(self, did: int) -> None: ...
    def say(self, event: str, did: int | None, detail: str, next: str | None = None) -> None: ...


# ------------------------------------------------- the texts of an answer

def answer_payload(state, message, **fields):
    return {"state": state, "needs_replan": False, "delivery": None, "row": None, "winner": None, "message": message, **fields}


def answer_line(payload):
    """The `decide` line for a payload."""
    return (f"{payload['state']}: {payload['message']}"
            + (f" (row #{payload['row']}, delivery {payload['delivery']})" if payload["row"] else ""))


def clean_text(text, what):
    """A custom answer, a note or a plan: one text of at most TEXT_MAX characters. A NUL byte is refused; other control
    characters except newline and tab are removed; line ends become \\n."""
    if "\x00" in text:
        raise Refused(f"{what} holds a NUL byte")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) != "Cc").strip()
    if len(text) > TEXT_MAX:
        raise Refused(f"Too long: {len(text):,} of {TEXT_MAX:,} characters.")
    return text


def block(name, text):
    return f"{name}:\n" + "\n".join(INDENT + line for line in text.split("\n")) + "\n"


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


def delivery_message(word, needs_replan):
    lead = "Recorded"
    if needs_replan:
        lead += " · Tasks stay blocked until the Manager re-plans"
    if word == "socket":
        return lead + " · Delivered to the Manager"
    return lead + " · Manager offline: picked up at the next drain"


# ------------------------------------------------- the question

def is_approval(node):
    return bool((node.get("meta") or {}).get("approval_state"))


def shown_decisions(decisions):
    """The decisions to list as open: an approval that waits for its stage to merge (`pending`) is not one yet."""
    return [d for d in decisions if (d.get("meta") or {}).get("approval_state") != "pending"]


def decision_options(node):
    """The options of a decision: its `options` meta, or the one implicit option of an approval."""
    raw = (node.get("meta") or {}).get("options")
    found = [o for o in raw if isinstance(o, dict) and isinstance(o.get("key"), str) and o["key"]] if isinstance(raw, list) else []
    if not found and is_approval(node):
        found = [{"key": APPROVE, "label": "Approve"}]
    return found


def option_label(node, key):
    return next((o.get("label") for o in decision_options(node) if o["key"] == key), None)


def default_text(node):
    """The default of a decision for a notice: the label of its option when `default` is a key, else the text."""
    value = (node.get("meta") or {}).get("default")
    return option_label(node, value) or value


def decision_link(page_url, project, did):
    """The card's address: `page_url` with `project=<project>` in its query (the page may serve every project)
    and `#/decisions/<id>` as its fragment. A query and a fragment that the URL has are kept or replaced."""
    if not page_url:
        return None
    parts = urllib.parse.urlsplit(page_url)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k != "project"]
    query.append(("project", project))
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query, quote_via=urllib.parse.quote), f"/decisions/{did}"))


def waiting_line(did, title, link):
    """The notice line of a decision that waits for the operator, with the card's link when there is one."""
    return f"Decision #{did} needs you: {title}" + (f" ({link})" if link else "")


def decision_fields(args, given, zone, read_text):
    """The meta of an operator decision from the flags of `add`, checked. A refusal names what is missing. Flags win over
    the same keys of --meta (`given`). `read_text` reads the context file, once the options and the time are valid."""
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
    if not all(isinstance(o, dict) and isinstance(o.get("key"), str) and o["key"] for o in options):
        options = []  # refused below
    if unknown := sorted(set(details) - {o["key"] for o in options}):
        raise Refused(f"--detail names no option: {', '.join(unknown)}")
    keys = [o["key"] for o in options]
    problems = []
    if not OPTIONS_MIN <= len(options) <= OPTIONS_MAX or len(set(keys)) != len(keys):
        problems.append(f"{OPTIONS_MIN} to {OPTIONS_MAX} options with different keys (--option A=\"<label>\" --option B=\"<label>\")")
    recommend = args.recommend or given.get("recommended")
    if recommend not in keys:
        problems.append("--recommend <option key>")
    default = args.default if args.default is not None else given.get("default")
    if default != "hold" and default not in keys:
        problems.append("--default <option key>, or hold")
    long_term = args.long_term if args.long_term is not None else given.get("long_term")
    long_term = long_term.strip() if isinstance(long_term, str) else ""
    if not long_term:
        problems.append('--long-term "<option>, because <reason>"')
    due_at = args.due_at or given.get("due_at")
    due_at = due_at_value(due_at, zone) if due_at else None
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
        fields["decide_by"] = due_day(due_at, zone)
    elif day:
        fields["decide_by"] = str(day)
    if args.context_file:
        fields["context"] = context
    return fields


def card_notes(fields):
    """The card of a decision as text, for its notes: the code host shows the notes of a decision, and hides its meta."""
    if not fields.get("context"):
        return ""
    lines = [f"- {o['key']}: {o['label']}" + (f" ({o['detail']})" if o.get("detail") else "") for o in fields.get("options") or []]
    due = f", on {fields['due_at']}" if fields.get("due_at") else ""
    return (f"{fields['context'].strip()}\n\nOptions:\n\n" + "\n".join(lines)
            + f"\n\nRecommended: {fields['recommended']}. Long term: {fields['long_term']}\n\nWithout an answer: {fields['default']}{due}.")


def due_at_value(text, zone):
    """`--due-at`, or the same key of --meta, as an ISO time with its zone: a time with no zone is read in the project's time zone."""
    try:
        moment = read_time(str(text).strip())
    except ValueError:
        raise Refused(f"--due-at must be an ISO time such as 2026-12-03T18:00, not {text!r}")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=ZoneInfo(zone))
    return moment.isoformat(timespec="seconds")


def due_day(due_at, zone):
    return datetime.datetime.fromisoformat(due_at).astimezone(ZoneInfo(zone)).date().isoformat()


# ------------------------------------------------- the deadline and its default

def decision_due(node, zone, ops: DueOps):
    """When the decision is due, as an aware time: `due_at`, else the end of the `decide_by` day (or Taskgraph's own due date)
    in the project's time zone. None without a deadline."""
    meta = node.get("meta") or {}
    if meta.get("due_at"):
        return ops.due_time(meta["due_at"], node["id"])
    day = meta.get("decide_by") or node.get("due")
    try:
        end = datetime.date.fromisoformat(str(day)) + datetime.timedelta(days=1)
    except ValueError:
        return None
    return datetime.datetime.combine(end, datetime.time(), tzinfo=ZoneInfo(zone))


def default_answer(node):
    """(choice, label) that the deadline default would record, None when there is none to apply, and a string (why) when the
    decision cannot take its default."""
    meta = node.get("meta") or {}
    if is_approval(node):
        if holds_for_owner(meta):
            return "the approval holds until the owner answers"
        return APPROVE, "Approve"
    default = meta.get("default")
    if default in (None, "", "hold"):
        return None
    keys = [o["key"] for o in decision_options(node)]
    if keys and default not in keys:
        return f"its default {default!r} is not an option key"
    return one_line_text(default), option_label(node, default) or one_line_text(default)


def check_default(node, zone, ops: DueOps):
    """Refuse a default that the decision does not have, or whose deadline has not passed."""
    did, answer = node["id"], default_answer(node)
    if answer is None or isinstance(answer, str):
        raise Refused(f"#{did} has no default to apply" + (f": {answer}" if answer else ""))
    if (due := decision_due(node, zone, ops)) is None or ops.clock() < due:
        raise Refused(f"the deadline of #{did} has not passed" if due else f"#{did} has no deadline")


# ------------------------------------------------- the approval of a merged stage

def may_open_approval(stage):
    meta = stage.get("meta") or {}
    return meta.get("stage_state") != "skipped" and bool(meta.get("approval_id") or meta.get("stage_part"))


def approval_of_parts(parts):
    """The approval decision of a stage from its tasks, or None while one of them is not merged."""
    did = next((t["meta"]["approval_id"] for t in parts if (t.get("meta") or {}).get("approval_id")), None)
    return did if all(t["status"] == "done" for t in parts) else None


def approval_waits(node):
    return node["status"] != "done" and (node.get("meta") or {}).get("approval_state") == "pending"


def opened_approval(node, policy, zone, now):
    """The meta of an approval that becomes due at `now`: `manager_due_hours` or `human_due_hours` from now, and no due time for
    a human approval that holds. A human one becomes an operator decision."""
    meta = node.get("meta") or {}
    human = meta.get("approval_level") == "human"
    fields = {"approval_state": "open", "opened_at": utc_text(now)}
    if not holds_for_owner(meta):
        due = now + datetime.timedelta(hours=policy["human_due_hours" if human else "manager_due_hours"])
        fields.update(due_at=utc_text(due), decide_by=due.astimezone(ZoneInfo(zone)).date().isoformat())
    if human:
        fields["decider"] = "operator"
    return fields


def opened_line(node, fields):
    """(detail, next step) of the `approval-opened` line."""
    meta = node.get("meta") or {}
    when = f"due {fields['due_at']}, default {meta.get('default') or 'approve'}" if "due_at" in fields else "no deadline: it waits for you"
    return (f"{meta.get('approval_stage')} of #{node.get('parent')} merged; the {meta.get('approval_level')} approval is open, {when}",
            f"run.py stage {node.get('parent')} approve {meta.get('approval_stage')}")


def opened_notice(node):
    """What the owner is asked to do about an open approval."""
    waits = [b["id"] if isinstance(b, dict) else b for b in node.get("blocks") or []]
    return (f"answer it with run.py stage {node.get('parent')} approve {(node.get('meta') or {}).get('approval_stage')} --by operator"
            + ("; " + ", ".join(f"#{b}" for b in waits) + " wait for it" if waits else ""))


# ------------------------------------------------- the state of a question, from its rows and meta

def answer_rows(rows):
    return sorted((r for r in rows if r["kind"] == DECISION_KIND), key=lambda r: r["id"])


def winning_row(rows):
    """The answer that counts: the lowest row id of status DECIDED or DEFAULTED."""
    return next((r for r in rows if r["status"] in WINNING), None)


def winner_view(row):
    f = parse_answer(row.get("body"))
    return {"choice": f["choice"], "label": f["label"], "custom": f["custom"], "via": f["via"], "at": f["at"], "row": row["id"]}


def decided_in_rows(rows):
    """(winner row or None, the rows that are overrides, the replanned row or None)."""
    return (winning_row(rows), [r for r in rows if r["status"] == OVERRIDE], next((r for r in rows if r["status"] == REPLANNED), None))


def needs_replan(winner, replanned):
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
    if needs_replan(winner, replanned):
        return node["status"] == "done" or (node["status"] == "in_progress" and meta.get("needs_replan") is True)
    return node["status"] == "done"


def seen_of(node):
    try:
        return int((node.get("meta") or {}).get("decided_seen") or 0)
    except (TypeError, ValueError):
        return 0


def lost_payload(winner):
    view = winner_view(winner)
    who = "the default" if winner["status"] == DEFAULTED else {"manager": "the Manager", "page": "you", "cli": "the terminal"}.get(view["via"], "someone")
    what = view["custom"] and "your own answer" or f"{view['choice']}" + (f": {view['label']}" if view["label"] else "")
    word = "Default applied" if winner["status"] == DEFAULTED else f"Already decided by {who}"
    return answer_payload("defaulted" if winner["status"] == DEFAULTED else "already_decided", f"{word} at {view['at']}: {what}", winner=view)


# ------------------------------------------------- `decide`: the request, and who may answer

def decide_request(args, read_file):
    """The request of a `decide` call from its arguments; `read_file` reads the files once the flags fit together."""
    if args.custom_file is not None and (args.note_file is not None or args.choice):
        raise Refused("--custom-file is the whole answer: it excludes --note-file and --choice")
    if sum([bool(args.choice), args.custom_file is not None, args.default, args.replanned]) != 1:
        raise Refused("give exactly one of --choice, --custom-file, --default or --replanned")
    if args.override and (args.default or args.replanned):
        raise Refused("--override sends an answer: use --choice or --custom-file with it")
    custom = note = None
    if args.custom_file is not None:
        custom = clean_text(read_file(args.custom_file), "the custom answer")
        if not custom:
            raise Refused("the custom answer is empty")
    if args.note_file is not None:
        note = clean_text(read_file(args.note_file), "the note") or None
    return AnswerRequest(args.choice, custom, note, "default" if args.default else args.via, args.by, args.default, args.override,
                         args.replanned)


def allowed_logins(settings, decider):
    """The logins that the settings of `taskgraph serve` list under [deciders] for a decider."""
    found = (settings.get("deciders") or {}).get(decider)
    return [x for x in found if isinstance(x, str)] if isinstance(found, list) else []


def check_allowed(node, ops: AnswerOps, req):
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
    if req.via == "page" and (not req.by or req.by not in ops.page_logins()):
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


def answer_fields(node, req, now):
    """The fields of the row that this call records."""
    if req.default:
        choice, label = default_answer(node)
        due = (node.get("meta") or {}).get("due_at") or (node.get("meta") or {}).get("decide_by") or node.get("due")
        return {"choice": choice, "label": label, "via": "default", "at": now, "note": f"Nobody answered by {due}."}
    if req.custom is not None:
        return {"choice": CUSTOM, "via": req.via, "at": now, "custom": req.custom}
    return {"choice": req.choice, "label": option_label(node, req.choice), "via": req.via, "at": now, "note": req.note or None}


# ------------------------------------------------- `decide`: the row and its state

def record_answer(node, ops: AnswerOps, req, zone):
    """Steps 3 to 6 of section 7.2 for one call, under the lock of the decision and on a fresh `node`: the guards, the rows,
    the new row, the state."""
    did = node["id"]
    check_allowed(node, ops, req)
    winner, _, replanned = decided_in_rows(ops.rows())
    if node["status"] == "dropped":
        raise Outcome(4, answer_payload("closed", f"The decision was dropped (#{did}). Nothing was recorded."))
    if req.replanned:
        return Recorded(file_replan(node, ops, winner, replanned, req), waits=False, rings=False, replan=True)
    if req.default:
        check_default(node, zone, ops)
    if winner is not None:  # a call that finds a row without its state finishes step 6 of it (repair)
        with ops.repairable():
            if finish_winner(node, ops, winner, replanned):
                ops.say("decision-repaired", f'"{node["title"]}": finished the state of answer #{winner["id"]}')
    if winner is not None and not req.override:
        raise Outcome(5 if winner["status"] == DEFAULTED else 3, lost_payload(winner))
    if winner is None and node["status"] == "done":
        raise Outcome(4, answer_payload("closed", f"Closed without an answer (#{did} is done). Nothing was recorded."))
    if winner is None and req.override:
        raise Refused(f"#{did} has no answer to override; answer it")
    fields = answer_fields(node, req, ops.now())
    if req.override:
        row = ops.add_row(OVERRIDE, "operator", row_summary(fields), fields)
        return Recorded(row["id"], needs_replan(winner, replanned), rings=True, override=True)
    by = "run.py" if req.default else "operator"
    rings = req.via not in ("manager", "default")
    row = ops.add_row(DEFAULTED if req.default else DECIDED, by, row_summary(fields), fields)
    with ops.repairable():
        finish_answer(node, ops, row["id"], fields, by)
        if req.via == "manager" and (node.get("meta") or {}).get("hold_for") != ORDERS:
            ops.record_state({"decided_seen": row["id"]})  # the Manager that files it needs no later `decided` line
        if not rings:  # no doorbell, so nothing outside runs between this write and step 6: they go out together
            ops.record_state({"decided_delivery": "none"})
        ops.flush()
    return Recorded(row["id"], fields["choice"] == CUSTOM, rings)


def report_answer(recorded, ops: AnswerOps):
    """Step 8, after the lock is released: the doorbell, and the payload that tells the caller."""
    if recorded.replan:
        return answer_payload("recorded", "Recorded · Re-planned", delivery="none", row=recorded.row)
    word = ops.ring_manager(recorded.row) if recorded.rings else "none"
    if recorded.rings and not recorded.override:
        with ops.repairable():
            ops.record_state({"decided_delivery": word})  # the page's History shows it; the row stands without it
            ops.flush()
    return answer_payload("recorded", delivery_message(word, recorded.waits), needs_replan=recorded.waits, delivery=word, row=recorded.row)


def file_replan(node, ops: AnswerOps, winner, replanned, req):
    """`--replanned`: the Manager's own session files the plan that follows a custom answer (T21); the id of its row. A row or a
    state that an earlier call left unfinished is finished first (T7b, T7c), so a re-plan that was cut short is completed by
    this call."""
    did = node["id"]
    session = ops.own_session()
    if not session or session != ops.manager_session():
        raise Refused("only the Manager's own session may file a re-plan: $CLAUDE_CODE_SESSION_ID must be the session in the "
                      "run directory's rkit-manager-session file")
    if not req.note:
        raise Refused("--replanned needs --note-file with the plan")
    with ops.repairable():
        if finish_winner(node, ops, winner, replanned):
            ops.say("decision-repaired", f'"{node["title"]}": finished the state of the newest answer')
            node = ops.read_decision()
    if replanned is not None:
        raise Refused(f"#{did} waits for no re-plan: it was re-planned already (row #{replanned['id']})")
    if winner is None or parse_answer(winner.get("body"))["choice"] != CUSTOM:
        raise Refused(f"#{did} waits for no re-plan: no custom answer won. After an override of an option or default winner, "
                      "re-plan by editing the tasks; there is nothing to file")
    if node["status"] == "done" or (node.get("meta") or {}).get("needs_replan") is not True:
        raise Refused(f"#{did} waits for no re-plan: it is closed, or its custom answer is not recorded as waiting yet")
    fields = {"choice": "replanned", "via": "manager", "at": ops.now(), "plan": req.note}
    row = ops.add_row(REPLANNED, "manager", "re-planned: " + one_line_text(req.note)[:120], fields)
    with ops.repairable():
        finish_replan(node, ops, row["id"], req.note)
        ops.record_state({"decided_seen": row["id"]})  # the Manager that filed it needs no later line
        ops.flush()
        ops.say("decision-replanned", f'"{node["title"]}": the plan after the custom answer is filed; its tasks are released')
    return row["id"]


def finish_answer(node, ops: FinishOps, row_id, fields, by):
    """Step 6: the meta, the notes, then `tg done` (a custom answer: `tg start`, and the decision stays open). It can run
    again on the same row: a repair does. An approval closes with the text of its approval as its notes."""
    custom = fields["choice"] == CUSTOM
    ops.record_state({"decided_choice": fields["choice"], "decided_by": by, "decided_at": fields["at"], "decided_row": row_id,
                      **({"needs_replan": True} if custom else {})})
    if is_approval(node) and not custom:
        defaulted = fields["via"] == "default"
        text = (f"Approved by default at {ops.now()}: nobody answered by {(node.get('meta') or {}).get('due_at')}."
                if defaulted else f"Approved by operator via {fields['via']} at {fields['at']}.")
        ops.end_approval(text, "defaulted" if defaulted else "operator", by)
        return
    notes = answer_notes(node, row_id, fields)
    if notes is not None:
        ops.edit_notes(notes)
    if custom:
        if node["status"] == "open":
            ops.start_unless_closed()
        return
    if node["status"] != "done":
        ops.mark_done()


def finish_replan(node, ops: FinishOps, row_id, plan):
    """The write of `--replanned`: the plan in the notes, `needs_replan` removed, then `tg done`."""
    mark = f"Re-planned #{row_id}:"
    ops.record_state({"replanned_row": row_id, "replanned_at": ops.now()}, unset=("needs_replan",))
    old = node.get("notes") or ""
    if mark not in old:
        ops.edit_notes(old.rstrip() + f"\n\n---\n{mark}\n{plan}")
    if node["status"] != "done":
        ops.mark_done()


def finish_winner(node, ops: AnswerOps, winner, replanned):
    """T7: write step 6 of the winning row again when it is not written (a failed step 6 left the row). True when it wrote."""
    if winner is None or answered_state(node, winner, replanned):
        return False
    if replanned is not None:
        finish_replan(node, ops, replanned["id"], parse_answer(replanned.get("body"))["plan"] or "")
    else:
        finish_answer(node, ops, winner["id"], parse_answer(winner.get("body")), "run.py" if winner["status"] == DEFAULTED else "operator")
    ops.flush()  # inside the caller's repairable block: a failed write is a repair for the next call, not a crash
    return True


# ------------------------------------------------- `record`: passed deadlines and new answers

def apply_defaults(decisions, ops: DrainOps, zone):
    """The deadline default of each open operator decision that has its card (options or `due_at`; an approval has its own,
    `approve_due`): through the same path as an answer. Returns the ids it answered. A decision from before the card
    fields keeps its free-text default as a note: once its deadline has passed it gets one `warn` line and is left for
    the Manager to answer."""
    done = []
    for d in decisions:
        did, meta = d["id"], d.get("meta") or {}
        if meta.get("approval_state") or meta.get("decider") != "operator" or d["status"] != "open":
            continue
        answer = default_answer(d)
        if answer is None:
            continue
        due = decision_due(d, zone, ops)
        past = due is not None and ops.clock() >= due
        if not (decision_options(d) or meta.get("due_at")):
            if past and not meta.get("legacy_default_warned"):
                ops.say("warn", did,
                        f'decision #{did} "{d["title"]}" has a free-text default ({one_line_text(meta.get("default"))[:80]!r}) from before the card fields '
                        "and its deadline has passed. run.py does not apply it: answer it in this session (tg edit --notes, then tg done, as before)")
                with ops.repairable():
                    ops.mark_warned(did)
            continue
        if isinstance(answer, str):
            ops.say("warn", did, f"decision #{did}: {answer}; the default is not applied")
            continue
        if not past:
            continue
        try:
            code, payload = ops.apply_default(did)
        except Refused as exc:  # a lock timeout or a failing tg: this decision waits for the next drain, the others go on
            ops.say("warn", did, f"decision #{did}: the default could not be applied: {first_line(str(exc))}")
            continue
        if code == 0:
            ops.mark_seen(did, payload["row"])  # this drain prints it: the pick-up does not print it again
            label = answer[1] if answer[1] != answer[0] else ""
            ops.say("decision-defaulted", did,
                    f'"{d["title"]}": nobody answered by {meta.get("due_at") or meta.get("decide_by") or d.get("due")}; '
                    f'applied the default {answer[0]}' + (f' "{label}"' if label else ""))
            done.append(did)
    return done


def rows_by_decision(rows):
    by_task = {}
    for r in answer_rows(rows):
        by_task.setdefault(r["task_id"], []).append(r)
    return by_task


def closed_unanswered(tasks, by_task):
    """The decisions with a card that were closed with no answer row and that no drain has reported."""
    return [t for t in tasks if t["type"] == "decision" and t["status"] == "done"
            and (t.get("meta") or {}).get("options") and "decided_seen" not in (t.get("meta") or {})
            and not (t.get("meta") or {}).get("approval_state") and t["id"] not in by_task]


def pick_up_answers(by_task, nodes, unanswered, ops: DrainOps):
    """The lines for answers that no drain printed yet (meta `decided_seen`), the repair of an answer whose state was not
    written, the standing `needs re-plan` line, and the decisions closed with no answer."""
    for did in sorted(by_task):
        winner, overrides, replanned = decided_in_rows(by_task[did])
        if did in nodes and winner is not None:
            pick_up_answer(nodes[did], winner, overrides, replanned, ops)
    for node in unanswered:
        ops.mark_seen(node["id"], 0)
        ops.say("decision-closed-unanswered", node["id"], f'"{node["title"]}" was closed with no answer row')


def pick_up_answer(node, winner, overrides, replanned, ops: DrainOps):
    did = node["id"]
    if not answered_state(node, winner, replanned):
        with ops.repairable():
            if ops.repair(did):
                node = ops.read_decision(did)
                ops.say("decision-repaired", did, f'"{node["title"]}": finished the state of answer #{winner["id"]}')
    seen, printed = seen_of(node), []
    view = winner_view(winner)
    how = "default" if winner["status"] == DEFAULTED else f"operator via {view['via']}"
    replan = f"re-plan, then run decide {did} --replanned --note-file <plan>"
    if winner["id"] > seen:
        say_decided(node, view, how, replan, ops)
        printed.append(winner["id"])
    for r in overrides:
        if r["id"] > seen:
            answer = winner_view(r)
            says = f"custom: {one_line_text(answer['custom'] or '')[:120]}" if answer["choice"] == CUSTOM else answer["choice"]
            ops.say("decision-override", did, f"winner {view['choice']} ({how}), owner now says {says}", override_next(node, view, ops))
            printed.append(r["id"])
    if replanned is not None and replanned["id"] > seen:
        ops.say("decision-replanned", did, f'"{node["title"]}": the plan after the custom answer is filed')
        printed.append(replanned["id"])
    if printed:
        ops.mark_seen(did, max(printed))
    elif needs_replan(winner, replanned) and node["status"] != "done":
        ops.say("decision", did, f'needs re-plan since {ops.zone_time((node.get("meta") or {}).get("decided_at")) or "an unknown time"}; '
                                 f'blocks {ids_text(ops.open_blocks(node))}', replan)


def say_decided(node, view, how, replan, ops: DrainOps):
    did = node["id"]
    if view["choice"] == CUSTOM:
        text = "".join(f"\n{INDENT}{line}" for line in (view["custom"] or "").splitlines())
        ops.say("decided", did, f"custom ({how}) — needs re-plan{text}", replan)
    elif (node.get("meta") or {}).get("hold_for") == ORDERS and view["choice"] == APPROVE:
        ops.say("orders-approved", None, f"{ops.orders_text(node['meta']['hold_values'])}; approved by {ops.answered_by(did)}")
    else:
        label = f' "{view["label"]}"' if view["label"] and view["label"] != view["choice"] else ""
        ops.say("decided", did, f'{view["choice"]}{label} ({how})')


def override_next(node, view, ops: DrainOps):
    """What the Manager does after the owner overrode the first answer. The answer to a held change counts while the hold still
    names this decision."""
    hold = (node.get("meta") or {}).get("hold_for")
    if not hold:
        return f"re-plan what the new answer changes; the first answer {view['choice']} still stands for the rules"
    if hold == ORDERS or hold_of(ops.read_task(int(hold))).get("decision") == node["id"]:
        return "the merge rules follow the new answer"
    return "nothing: a later question took its place"
