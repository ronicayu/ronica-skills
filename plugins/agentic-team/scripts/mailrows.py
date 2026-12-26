"""The message rows of the mailbox, read from their text and from the task's meta. Nothing here reaches outside its
arguments."""

import re

ASK, ANSWER, STEER, ACK = "ask", "answer", "steer", "ack"
SENDERS = ("manager", "operator")  # the authors whose answer and steer rows a worker acts on
LABELS = ("Question", "Options", "Default", "Blocking", "Why", "Re", "Answer", "Source", "Steer", "Kind", "Action")


def field_line(body, name):
    """The rest of the `<name>:` line of a message body, stripped; "" when the line is missing."""
    match = re.search(rf"(?m)^{re.escape(name)}:[ \t]*(.*)$", body or "")
    return match.group(1).strip() if match else ""


def field_text(body, name):
    """The text of a `<name>:` field: the rest of its line and the lines up to the next message label."""
    match = re.search(rf"(?m)^{re.escape(name)}:[ \t]*(.*)$", body or "")
    if not match:
        return ""
    rest = body[match.end():]
    following = re.search(r"(?m)^(%s):" % "|".join(LABELS), rest)
    return (match.group(1) + (rest[:following.start()] if following else rest)).strip()


def ref_of(body):
    """The message id of the `Re: #<id>` line of an answer or an ack, else None."""
    match = re.match(r"#?(\d+)", field_line(body, "Re"))
    return int(match.group(1)) if match else None


def ask_blocking(body):
    """True unless the ask says `Blocking: no`."""
    return field_line(body, "Blocking").lower() != "no"


def ask_question(body):
    return field_line(body, "Question") or "(no question)"


def listed_ids(meta):
    """The ids of the answer and steer rows that run.py filed: the keys of the task's `mailbox` meta."""
    table = (meta or {}).get("mailbox")
    found = set()
    for key, entry in (table.items() if isinstance(table, dict) else ()):
        if key.isdigit() and isinstance(entry, dict) and entry.get("kind") in (ANSWER, STEER):
            found.add(int(key))
    return found


def finding_ids(body):
    """The finding ids (`F1`, `F2`, ..., and `P0`, the premise to test first) of a body's `F<n>: <text>` lines, in order: the findings of a `finding` steer,
    or the findings that an ack answers. A line with no text after the colon names nothing."""
    return [m.group(1) for m in re.finditer(r"(?m)^(P0|F[1-9][0-9]*):[ \t]*\S", body or "")]


def is_finding_steer(row):
    return row.get("kind") == STEER and field_line(row.get("body"), "Kind") == "finding"


def missing_findings(steer, ack):
    """The finding ids of a `finding` steer that an ack does not name; [] for any other message."""
    named = set(finding_ids(ack.get("body"))) if ack else set()
    return [f for f in finding_ids(steer.get("body")) if f not in named] if is_finding_steer(steer) else []


def acked_ids(rows, attempt):
    """The ids that an ack row of the attempt names. An ack of a `finding` steer counts only when it names every
    finding of the steer, one `F<n>: <action>` line each."""
    steers = {r["id"]: r for r in rows if is_finding_steer(r)}
    found = set()
    for r in rows:
        ref = ref_of(r.get("body")) if r.get("kind") == ACK and r.get("attempt") == attempt else None
        if ref is not None and not (ref in steers and missing_findings(steers[ref], r)):
            found.add(ref)
    return found


def ack_action(body):
    """The `Action:` line of an ack, followed by its `P0: <action>` and `F<n>: <action>` lines (the ack of a `finding` steer), on one line."""
    lines = [field_line(body, "Action")] + [m.group(0).strip() for m in re.finditer(r"(?m)^(?:P0|F[1-9][0-9]*):[ \t]*\S.*$", body or "")]
    return "; ".join(line for line in lines if line)


def settled_ids(rows, attempt):
    """The answers that a newer answer to the same ask settles: when the newest answer to an ask is acked, each
    older answer to it needs no ack (a supersede)."""
    newest = {}
    for r in rows:
        if r.get("kind") == ANSWER and r.get("attempt") == attempt and ref_of(r.get("body")) is not None:
            newest[ref_of(r["body"])] = max(newest.get(ref_of(r["body"]), 0), r["id"])
    acked = acked_ids(rows, attempt)
    return {r["id"] for r in rows if r.get("kind") == ANSWER and r.get("attempt") == attempt
            and ref_of(r.get("body")) in newest and r["id"] < newest[ref_of(r["body"])] and newest[ref_of(r["body"])] in acked}


def open_messages(rows, meta, attempt, listed=None):
    """Every answer and steer row of the attempt that a worker still has to read and ack: by the Manager or the
    operator, listed in the `mailbox` meta, with no ack, and not settled by a newer answer. Not "the rows after the
    last ack": a row filed between an inbox and an ack prints again. `listed` replaces the meta's list (run.py reads the
    thread of an earlier attempt from the rows alone, once its meta entries are gone)."""
    listed = listed_ids(meta) if listed is None else listed
    done = acked_ids(rows, attempt) | settled_ids(rows, attempt)
    return [r for r in rows if r.get("kind") in (ANSWER, STEER) and r.get("attempt") == attempt
            and r.get("author") in SENDERS and r["id"] in listed and r["id"] not in done]


def message_rows(rows):
    return [r for r in rows if r["kind"] in (ASK, ANSWER, STEER, ACK)]


def mailbox_table(task):
    found = (task.get("meta") or {}).get("mailbox")
    return found if isinstance(found, dict) else {}
