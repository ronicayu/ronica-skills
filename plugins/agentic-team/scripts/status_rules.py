"""What `status` shows from the tasks, their rows, the decisions and the workflow picks, and what `notify-queue` says about
the queue and the daily digest, as functions of their arguments."""

import datetime
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from typing import NamedTuple

from lifecycle import (CHECKPOINT_LINE, FINISHED, ids_text, in_round, is_instance, is_worker_result, Refused, task_rows, unmerged,
                       wanted_attempt)
from report_rules import FOLLOW_UP_LABELS, follow_ups


BRIEF_SECTIONS = ("in_flight", "waiting", "verdict_not_closed", "failed", "awaiting_merge", "decisions")  # status --brief: work not yet closed, and open decisions
READY_LIMIT = 10  # rows of the ready list in the text
FLIGHT_HEADERS = ["Task", "Title", "Session", "Model", "Attempt", "Started", "Last result", "Checkpoint"]
DONE_HEADERS = ["Task", "Title", "Started", "Done", "Tokens out / in", "Verdict", "Verified by"]
ADDED_BY_HAND = ("all-done", "blocked")  # the events that `notify-queue --add` takes
DIGEST_OFF = "off; set notifications.digest = \"daily\" to get one"
DIGEST_NEXT = "send it, then run `run.py notify-queue --digest --sent`"


class Started(NamedTuple):
    """A task in progress, with what other commands also ask about it."""
    task: dict
    rows: list
    verifier: dict | None  # the newest verifier session with no result
    unclosed: bool  # a verdict is recorded and the task is not closed
    arrived: bool  # the current attempt has a result and no verdict


class Section(NamedTuple):
    key: str
    title: str
    headers: list
    rows: list


@dataclass(frozen=True)
class StatusFacts:
    """What `status` read. With `brief`, the report, the finished work, the ready list and the instances are not read."""
    project: str
    since: datetime.datetime
    brief: bool
    limit: int  # rows of a table in the text
    report: dict  # `tg report`
    by_id: dict
    done: list
    closed: list
    started: list[Started]
    results: dict  # task id -> rows
    decisions: list
    free: list  # ids of the ready tasks
    waits: list  # (ready task id, the unmerged dependency it waits for)
    unscoped: Collection  # ids of the ready tasks that need refining
    instances: list  # the workflow instances of picked_parents
    model_changes: list
    model_next: str
    request_mark: str  # what stands before a request number on the code host
    record_kinds: Collection  # the rows of a Manager's step, which are no result of the task
    zone_time: Callable
    choice_text: Callable


def moment(stamp):
    return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def cell(value):
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ") or "—"


def table(headers, rows, limit):
    if not rows:
        return "None.\n"
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows[:limit]]
    if len(rows) > limit:
        lines.append(f"\n…and {len(rows) - limit} more.")
    return "\n".join(lines) + "\n"


def last_checkpoint(rows):
    for row in reversed(rows):
        if m := CHECKPOINT_LINE.search(row.get("body") or ""):
            return m.group(1).strip()
    return None


def result_label(row):
    return row["status"] if row["kind"] == "task" else f"{row['kind']} {row['status']}"


def names_a_request(closed):
    """True when a closed task that waits for its merge has a request: only then does the mark of the code host matter."""
    return any(unmerged(t) and (t.get("meta") or {}).get("pr") for t in closed)


def picked_parents(tasks: Iterable[dict]):
    """The ids of the parents of the stage tasks: the instances, whose computed status keeps them out of the snapshot."""
    return sorted({t["parent"] for t in tasks if (t.get("meta") or {}).get("stage") and t.get("parent") is not None})


def workflow_picks(instances, since, choice_text):
    """Rows (instance, workflow, how it was chosen) of the workflow instances picked since `since` whose pick was unsure, whose
    rule changed the work, or that the owner overrode: what the operator reads after the fact."""
    rows = []
    for task in instances:
        record = (task.get("meta") or {}).get("workflow_record")
        if not (is_instance(task) and isinstance(record, dict) and record.get("picked_at")):
            continue
        if moment(record["picked_at"]) < since:
            continue
        pick = record.get("pick") or {}
        changed = [a for a in record.get("rules") or [] if a.get("action") in ("moved", "forced-with")]
        if not (pick.get("unsure") or changed or record.get("overrides")):
            continue
        text = choice_text(pick, record.get("rules") or []).lstrip("; ") + "".join(
            f"; overridden {o['from']} -> {o['to']} by {o['by']}" for o in record.get("overrides") or [])
        rows.append((f"#{task['id']}", f"{record.get('workflow')} {task['title']}", text))
    return rows


def done_since(facts):
    """(the rows of the tasks done in the period, the attempts that each took)"""
    rows, attempts = [], []
    for task in facts.done:
        if not task.get("done_at") or moment(task["done_at"]) < facts.since:
            continue
        meta, attempt = task.get("meta") or {}, wanted_attempt(task)
        if attempt:
            attempts.append(attempt)
        verifiers = task_rows(facts.results.get(task["id"], []), attempt, "verify")
        tokens = " / ".join(str(meta["tokens"]).split("/", 1)) if meta.get("tokens") else None
        rows.append((f"#{task['id']}", task["title"], facts.zone_time(meta.get("started_at")), facts.zone_time(task["done_at"]),
                     tokens, meta.get("verdict"), verifiers[-1]["author"] if verifiers else None))
    return rows, attempts


def awaiting_merge(closed, mark):
    rows = []
    for task in closed:
        if unmerged(task):
            meta = task["meta"]
            rows.append((f"#{task['id']}", task["title"], meta.get("verdict_ref"), f"{mark}{meta['pr']}" if meta.get("pr") else None,
                         meta.get("verdict")))
    return rows


def started_rows(facts):
    """{section key: rows} of the tasks in progress, each in one of in_flight, waiting, verdict_not_closed and failed."""
    found: dict[str, list] = {"in_flight": [], "waiting": [], "verdict_not_closed": [], "failed": []}
    for task, rows, verifier, unclosed, arrived in facts.started:
        meta = task.get("meta") or {}
        tid, title, attempt = f"#{task['id']}", task["title"], meta.get("attempt")
        listed = [r for r in rows if r["kind"] not in facts.record_kinds]
        last = result_label(listed[-1]) if listed else None
        checkpoint = last_checkpoint(rows)
        if meta.get("abandoned"):
            found["failed"].append((tid, title, meta["abandoned"], attempt, last, checkpoint))
        elif verifier:
            name = verifier.get("name")
            found["in_flight"].append((tid, title, name, verifier.get("model"), attempt, facts.zone_time(meta.get("started_at")), last,
                                       f"verifier {name} has filed no result; run.py record checks it"))
        elif unclosed:
            found["verdict_not_closed"].append((tid, title, meta.get("verdict"), attempt, last))
        elif arrived:
            found["waiting"].append((tid, title, last, meta.get("session"), checkpoint))
        else:
            session = meta.get("session") or ("not managed" if attempt is None else None)
            found["in_flight"].append((tid, title, f"{session} ({meta.get('round')} round)" if in_round(task) else session,
                                       meta.get("model"), attempt, facts.zone_time(meta.get("started_at")), last, checkpoint))
    return found


def decision_rows(decisions, by_id):
    """A decision blocks the tasks that are not finished, and those that the snapshot does not hold."""
    return [(f"#{d['id']} {d['title']}", (d.get("meta") or {}).get("decider"), d.get("due"),
             ids_text([b for b in d.get("blocks") or [] if b not in by_id or by_id[b]["status"] not in FINISHED]))
            for d in decisions]


def ready_rows(free, waits, by_id, unscoped):
    rows = [(f"#{i}", (by_id[i]["title"] if i in by_id else "") + (" (needs refine)" if i in unscoped else "")) for i in free]
    return rows + [(f"#{tid}", f"waits: dependency #{d} not merged") for tid, d in waits]


def follow_up_counts(results, since):
    """(label, lines) for the Follow-ups lines of the worker reports filed since `since`, in the order of the labels."""
    counts: dict[str, int] = {}
    for rows in results.values():
        for row in rows:
            if row.get("at") and is_worker_result(row) and moment(row["at"]) >= since:
                for label, _ in follow_ups(row.get("body")):
                    counts[label] = counts.get(label, 0) + 1
    return [(label, counts[label]) for label in (*FOLLOW_UP_LABELS, "unlabelled") if counts.get(label)]


def payload_of(sections):
    return {s.key: [dict(zip(s.headers, row)) for row in s.rows] for s in sections}


def section_text(sections, limit):
    lines = []
    for s in sections:
        lines += [f"## {s.title} ({len(s.rows)})\n", table(s.headers, s.rows, READY_LIMIT if s.key == "ready" else limit)]
    return lines


def open_sections(facts):
    """The work not yet closed and the open decisions, by section key."""
    started = started_rows(facts)
    return {s.key: s for s in (
        Section("in_flight", "In flight", FLIGHT_HEADERS, started["in_flight"]),
        Section("waiting", "Waiting for verification or triage", ["Task", "Title", "Result", "Session", "Checkpoint"], started["waiting"]),
        Section("verdict_not_closed", "Verdict recorded, not closed", ["Task", "Title", "Verdict", "Attempt", "Last result"],
                started["verdict_not_closed"]),
        Section("failed", "Failed or abandoned", ["Task", "Title", "Abandoned", "Attempt", "Last result", "Checkpoint"], started["failed"]),
        Section("awaiting_merge", "Closed, awaiting merge", ["Task", "Title", "Commit", "Request", "Verdict"],
                awaiting_merge(facts.closed, facts.request_mark)),
        Section("decisions", "Open decisions", ["Decision", "Decider", "By", "Blocks"], decision_rows(facts.decisions, facts.by_id)))}


def model_change_lines(facts):
    return [f"Model changed: {text}. Next: {facts.model_next}.\n" for text in facts.model_changes]


def brief_view(facts):
    """(text, payload) of `status --brief`."""
    sections = list(open_sections(facts).values())
    text = [f"# Status: {facts.project}\n", *model_change_lines(facts), *section_text(sections, facts.limit)]
    return "\n".join(text) + "\n", {"project": facts.project, **({"model_changes": facts.model_changes} if facts.model_changes else {}),
                                    **payload_of(sections)}


def full_view(facts):
    """(text, payload) of `status`. The workflow picks are shown only when there are some, so a project without workflows sees
    no section for them."""
    done, attempts = done_since(facts)
    sections = [Section("done", "Done since last report", DONE_HEADERS, done), *open_sections(facts).values(),
                Section("ready", "Ready", ["Task", "Title"], ready_rows(facts.free, facts.waits, facts.by_id, facts.unscoped)),
                Section("follow_ups", "Follow-ups by label", ["Label", "Lines"], follow_up_counts(facts.results, facts.since))]
    if picks := workflow_picks(facts.instances, facts.since, facts.choice_text):
        sections.append(Section("workflow_picks", "Workflow picks and rule changes", ["Instance", "Workflow", "Choice"], picks))
    changes = facts.report.get("changes") or {}
    change_text = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in changes.items() if v) or "no changes"
    overall = str(facts.report.get("overall", "unknown")).upper()
    mean = round(sum(attempts) / len(attempts), 2) if attempts else None
    text = [f"# Status: {facts.project}\n", f"Overall: {overall}. Since {facts.since:%Y-%m-%d %H:%M} UTC: {change_text}.\n",
            *model_change_lines(facts), *section_text(sections, facts.limit),
            "Follow-ups by label counts the lines of the worker reports filed in the period. "
            + (f"Attempts per task done in the period: mean {mean:.2f} over {len(attempts)} task{'' if len(attempts) == 1 else 's'}."
               if attempts else "Attempts per task done in the period: no task done.")]
    text += [f"Taskgraph {key}: {len(facts.report[key])}. See `tg report`." for key in ("risks", "issues", "asks") if facts.report.get(key)]
    text.append("Token counts cover each session's own transcript only, not its sub-agents; run.py cost counts them too.")
    return "\n".join(text) + "\n", {
        "project": facts.project, "overall": overall, "since": facts.since.isoformat(), "changes": changes,
        **({"model_changes": facts.model_changes} if facts.model_changes else {}), **payload_of(sections),
        "attempts": {"tasks": len(attempts), "mean": mean}}


def status_view(facts):
    return brief_view(facts) if facts.brief else full_view(facts)


# ------------------------------------------------------------------ notify-queue


def check_queue_options(add, do, clear, digest, sent):
    """Refuse options of `notify-queue` that do not go together, and an event that no person queues."""
    if sum([bool(add), clear, digest]) > 1:
        raise Refused("give one of --add, --clear and --digest")
    if do and not add:
        raise Refused("--do goes with --add")
    if sent and not digest:
        raise Refused("--sent goes with --digest")
    if add and add[0] not in ADDED_BY_HAND:
        raise Refused("--add takes all-done or blocked; the other events are queued by the command that causes them")


def notifies_once(event):
    """A blocked line notifies once, so a drain that finds the same blocker again stays quiet; a new reason notifies."""
    return event == "blocked"


def added_text(event, wanted, queued):
    """What `--add` says: `wanted` is false for an event that is off or in a dry run, `queued` when the notice went in."""
    if not wanted:
        return f"{event} is not in notifications.events, or a dry run: not queued"
    return f"queued {event}" if queued else f"{event} with this line is already queued"


def notice_next(item):
    """What the operator can do, as the `next` of a printed notice; a decision adds its default and its deadline."""
    if item["event"] != "decision":
        return item.get("do") or None
    return (f"{item['do']}; default if no answer: {item.get('default') or 'none set'}; "
            f"answer by: {item.get('due') or 'no deadline'}")


def queue_lines(items):
    """(event, task, attempt, session, detail, next) for each line that shows the queue."""
    return [("notify", item.get("task"), item.get("attempt"), None, f"[{item['event']}] {item['line']}", notice_next(item))
            for item in items] or [("notify-queue", None, None, None, "empty", None)]


def digest_today(last, now, zone):
    """(today in the project's time zone, the start of the period of the digest), the start None when the digest of today was
    already sent. The first digest covers one day."""
    today = now.astimezone(zone).date()
    if last and last.astimezone(zone).date() == today:
        return today.isoformat(), None
    return today.isoformat(), last.isoformat() if last else "1d"


def digest_text(day, payload, cap=10):
    """The daily digest from the payload of a status report (sections done, in_flight, decisions): what merged, what is
    in flight, and the decisions that wait. At most `cap` rows of each; the rest is a count."""
    def part(title, rows, label):
        shown = "; ".join(f"{r[label]} {r.get('Title', '')}".strip() for r in rows[:cap])
        more = f"; and {len(rows) - cap} more" if len(rows) > cap else ""
        return f"{title}: {len(rows)}" + (f" ({shown}{more})" if rows else "")
    decisions = [{**d, "Title": f"by {d['By']}" if d.get("By") else "no deadline"} for d in payload["decisions"]]
    lines = [f"Daily digest {day}",
             part("Merged or done in the last day", payload["done"], "Task"),
             part("In flight", payload["in_flight"], "Task"),
             part("Decisions waiting", decisions, "Decision")]
    if payload.get("workflow_picks"):
        lines.append(part("Workflow picks and rule changes", [{**p, "Title": f"{p['Workflow']}: {p['Choice']}"} for p in payload["workflow_picks"]], "Instance"))
    return "\n".join(lines)
