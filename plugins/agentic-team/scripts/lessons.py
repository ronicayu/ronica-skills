"""The lessons retro: the rule->enforcer table and the read of the recorded mistakes (docs/design/pstack-adoptions.md).

Pure functions over plain data: `run.py lessons` collects the result rows and the tasks from Taskgraph (see `collect_lessons`
in run.py) and passes them to `compute` and `render`; nothing here reads Taskgraph, the clock or a model, so one input gives
one output. `today` and `since` are arguments. The table, `.claude/agentic-team/lessons.md`, is parsed by `parse_table` for
every reader (the brief, `record`, `check-report` callers, `config.py check` and `lessons`).

A case is one recorded mistake with a key (`finding:stale-ref`, `flake:pytest ...`, `operator:answer`). A class is a key with
2 or more cases from 2 or more distinct tasks. The table says which classes have an enforcer, and since when.
"""

import datetime
import os
import re
from typing import Any

from report_summary import sections

LESSONS_FILE = os.path.join(".claude", "agentic-team", "lessons.md")
COLUMNS = ("Class", "Rule", "Level", "Enforcer", "Proof", "Since", "Warn until")
LEVELS = ("structure", "check", "role", "worker", "standing-order", "plugin", "withdrawn")
WARN_LABEL = "lesson-warn"
ENFORCER = re.compile(r"^(report\.checks_by_kind\.([a-z-]+)|report\.checks|verify-line\.([a-z-]+)|verify-skill|plugin|structure):\s*(.+)$", re.S)
VERDICTS = ("artifact-verified", "test-verified", "check-only", "verify-blocked", "verify-failed")
CLOSING = ("artifact-verified", "test-verified")
STATUS_VERDICT = {"ISSUES": "verify-failed", "BLOCKED": "verify-blocked"}
DEVIATION_LABELS = ("adjacent", "scope", "long-term right")
LINE_CUT = 160
CASES_SHOWN = 3
MIN_CASES = 2
MIN_TASKS = 2
MIN_NEW = 2


def parse_time(value: Any) -> datetime.datetime | None:
    try:
        stamp = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=datetime.timezone.utc)


UTC = datetime.timezone.utc


def date_of(value: Any, tz: datetime.tzinfo = UTC) -> datetime.date | None:
    """The calendar day of a stored time in `tz` (the project's `sessions.timezone`)."""
    stamp = parse_time(value)
    return stamp.astimezone(tz).date() if stamp else None


def day_start(day: datetime.date, tz: datetime.tzinfo = UTC) -> datetime.datetime:
    """00:00 of `day` in `tz`: the moment a `Since` or `Warn until` date begins. Every comparison with those dates is `stamp >= day_start`."""
    return datetime.datetime.combine(day, datetime.time(), tzinfo=tz)


# ------------------------------------------------------------------ the table

def split_row(line: str) -> list[str]:
    text = line.strip()
    text = text[1:] if text.startswith("|") else text
    text = text[:-1] if text.endswith("|") and not text.endswith("\\|") else text
    return [cell.replace("\\|", "|").strip() for cell in re.split(r"(?<!\\)\|", text)]


def table_date(text: str, label: str, where: str, warnings: list[str]) -> datetime.date | None:
    if text in ("", "-"):
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        warnings.append(f"{where}: {label} {text!r} is not a date (YYYY-MM-DD) or `-`"
                        + ("; the check counts as blocking" if label == "Warn until" else ""))
        return None


def enforcer_parts(text: str) -> tuple[str | None, str | None, str]:
    """(kind, verify kind, target) of an Enforcer cell: kind is `report.checks`, `report.checks_by_kind`, `verify-line`,
    `verify-skill`, `plugin` or `structure`, the verify kind comes with the two `by kind` forms, and the target is the command, the Check
    name or the refusal id. A cell with another form gives (None, None, the text)."""
    cell = text.strip()
    if len(cell) > 1 and cell.startswith("`") and cell.endswith("`"):
        cell = cell[1:-1].strip()
    match = ENFORCER.match(cell)
    if not match:
        return None, None, cell
    head = match.group(1)
    target = match.group(4).strip()
    if len(target) > 1 and target.startswith("`") and target.endswith("`"):
        target = target[1:-1].strip()
    if head.startswith("report.checks_by_kind"):
        return "report.checks_by_kind", match.group(2), target
    if head.startswith("verify-line"):
        return "verify-line", match.group(3), target
    return head, None, target


class Table:
    """The parsed `lessons.md`: `rows` (one dict each, in file order) and `warnings` (a line each, for a malformed row)."""

    def __init__(self, rows: list[dict[str, Any]], warnings: list[str], broken: list[dict[str, Any]] | None = None):
        self.rows, self.warnings = rows, warnings
        self.broken = broken or []  # the rows that were left out as malformed: {line, class, raw}

    def broken_for(self, command: str) -> dict[str, Any] | None:
        """The malformed row whose text holds `command` (a check whose row cannot be read stays warn-only until the row is fixed)."""
        return next((b for b in self.broken if command in b["raw"] or command in b["raw"].replace("\\|", "|")), None)

    def row_of(self, key: str) -> dict[str, Any] | None:
        found = [r for r in self.rows if r["class"] == key]
        return found[-1] if found else None

    def keys(self) -> list[str]:
        return [r["class"] for r in self.rows]


def parse_table(text: str) -> Table:
    """The rows of the rule->enforcer table in `text`. A row with the wrong number of cells, an empty class or an unknown Level
    is a warning and is left out; a bad date is a warning and reads as `-` (a bad `Warn until` means: blocking)."""
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    broken: list[dict[str, Any]] = []
    header = False
    for number, line in enumerate((text or "").splitlines(), 1):
        if not line.lstrip().startswith("|"):
            continue
        cells = split_row(line)
        if not header:
            header = [c.lower() for c in cells] == [c.lower() for c in COLUMNS]
            if not header and not all(set(c) <= set("-: ") for c in cells):
                warnings.append(f"lessons.md line {number}: the table header must be {' | '.join(COLUMNS)}")
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        where = f"lessons.md line {number}"
        if len(cells) != len(COLUMNS):
            warnings.append(f"{where}: expected {len(COLUMNS)} cells, found {len(cells)}; write a `|` inside a cell as `\\|`. "
                            "A check on this row stays warn-only until the row is fixed")
            broken.append({"line": number, "class": cells[0] or f"lessons.md:{number}", "raw": line})
            continue
        key, rule, level, enforcer, proof, since, until = cells
        if not key:
            warnings.append(f"{where}: the Class cell is empty")
            continue
        if level not in LEVELS:
            warnings.append(f"{where}: Level {level!r} is not one of {', '.join(LEVELS)}. A check on this row stays warn-only until the row is fixed")
            broken.append({"line": number, "class": key, "raw": line})
            continue
        kind, arg, target = enforcer_parts(enforcer)
        row = {"class": key, "rule": rule, "level": level, "enforcer": enforcer, "proof": proof, "line": number,
               "since": table_date(since, "Since", where, warnings), "warn_until": table_date(until, "Warn until", where, warnings),
               "kind": kind, "arg": arg, "target": target}
        if level == "check" and kind is None:
            warnings.append(f"{where}: a check-level Enforcer starts with report.checks:, report.checks_by_kind.<kind>:, "
                            "verify-line.<kind>:, verify-skill: or plugin:")
        if row["warn_until"] and level in ("structure", "role", "worker", "standing-order"):
            warnings.append(f"{where}: `Warn until` applies to a check, not to a {level} row; it is ignored")
        if level == "structure" and (kind != "structure" or not proof.strip("` ")):
            warnings.append(f"{where}: a structure row needs `structure: <path or symbol>` and a Proof command that fails on the old shape")
        rows.append(row)
    if not header and any(line.lstrip().startswith("|") for line in (text or "").splitlines()):
        warnings.append(f"lessons.md: no table header row ({' | '.join(COLUMNS)})")
    return Table(rows, warnings, broken)


def load_table(root: str) -> Table:
    """The table of the project at `root` (its working tree: an uncommitted edit counts at once). Missing file: no rows."""
    try:
        with open(os.path.join(root, LESSONS_FILE), encoding="utf-8") as fh:
            return parse_table(fh.read())
    except (OSError, UnicodeDecodeError):
        return Table([], [])


def warn_only(row: dict[str, Any], today: datetime.date) -> bool:
    """True while a check-level row only warns: `today` (in `sessions.timezone`) is before `Warn until`. From that date's
    00:00 it blocks; `-`, an empty or malformed cell, and any other Level block or do not apply."""
    return row["level"] == "check" and row["warn_until"] is not None and today < row["warn_until"]


def unregistered(table: Table, checks: dict[str, Any]) -> list[str]:
    """One line for each active `report.checks` or `report.checks_by_kind.<kind>` row whose command is not in the project's [report]
    config (`checks`: {"checks": [...], "checks_by_kind": {kind: [...]}}): the check does not run, so the row proves nothing."""
    found = []
    for row in table.rows:
        if row["level"] != "check" or row["kind"] not in ("report.checks", "report.checks_by_kind"):
            continue
        if row["kind"] == "report.checks":
            where, pool = "[report] checks", checks.get("checks") or []
        else:
            where, pool = f"[report.checks_by_kind] {row['arg']}", (checks.get("checks_by_kind") or {}).get(row["arg"], [])
        if row["target"] not in pool:
            found.append(f"lessons.md line {row['line']}: the row for {row['class']!r} names `{row['target']}`, which is not in {where}; "
                         "the check does not run")
    return found


def warn_until_text(report_date: datetime.date, warn_days: int) -> str:
    """The `Warn until` cell that a retro task writes: the report date + `[lessons] warn_days`, or `-` (blocking at once) for 0."""
    return "-" if warn_days <= 0 else (report_date + datetime.timedelta(days=warn_days)).isoformat()


def warn_rows(table: Table, today: datetime.date, *kinds: str) -> list[dict[str, Any]]:
    return [r for r in table.rows if warn_only(r, today) and (not kinds or r["kind"] in kinds)]


def hit_class(line: str, keys: list[str]) -> str | None:
    """The class key of a `lesson-warn: <class>: ...` line: the longest table key that follows the label, else its first two
    colon parts (`finding:stale-ref`)."""
    text = re.sub(r"^[-*]\s+", "", line.strip())
    if not text.startswith(WARN_LABEL + ":"):
        return None
    rest = text[len(WARN_LABEL) + 1:].strip()
    for key in sorted(keys, key=len, reverse=True):
        if rest.startswith(key + ":") or rest == key:
            return key
    match = re.match(r"([^:\s][^:]*:[^:]*)", rest)
    return match.group(1).strip() if match else None


# ------------------------------------------------------------------ reading a report

ITEM_START = re.compile(r"^(?:[-*]|\d+[.)])\s+")
LABELLED = re.compile(r"^[A-Za-z][\w -]{0,24}(?:\[[\w-]+\])?:(?:\s|$)")


def lines_of(body: str, name: str) -> list[str]:
    """The items of a report field. A bullet or a numbered marker starts an item, and so does a line that starts with a label
    (`blocking[test]:`, `found:`); any other line continues the item before it, so a wrapped item counts once."""
    out: list[str] = []
    for label, text in sections(body or ""):
        if label != name:
            continue
        items: list[str] = []
        for raw in text.splitlines():
            line = raw.strip()
            if not line:
                continue
            marked = bool(ITEM_START.match(line))
            line = ITEM_START.sub("", line)
            if items and not marked and not LABELLED.match(line):
                items[-1] += " " + line
            else:
                items.append(line)
        out += [i for i in items if i.rstrip(".").lower() != "none"]
    return out


def field_line(body: str, name: str) -> str:
    match = re.search(r"(?m)^" + re.escape(name) + r":[ \t]*(.*?)\s*$", body or "")
    return match.group(1) if match else ""


def verdict_of(row: dict[str, Any]) -> str | None:
    body = row.get("body") or ""
    verdict = field_line(body, "Verdict").split(" ")[0]
    if not verdict:
        return None
    status = re.search(r"(?m)^Status:\s*(PASS|ISSUES|BLOCKED)\s*$", body)
    if status and status.group(1) in STATUS_VERDICT and verdict in VERDICTS:
        return STATUS_VERDICT[status.group(1)]
    return verdict


def follow_ups(body: str) -> list[tuple[str, str]]:
    """(label, text) for each Follow-ups line: the text starts at the label; `leftover ...` lines and `None` are left out."""
    found = []
    for line in lines_of(body, "Follow-ups"):
        if line.startswith("leftover "):
            continue
        match = re.match(r"^([a-z]+(?:-[a-z]+)*):(?:\s|$)", line)
        found.append((match.group(1) if match else "unlabelled", line))
    return found


def cut(text: str, size: int = LINE_CUT) -> str:
    text = " ".join(text.split())
    return text if len(text) <= size else text[:size - 1].rstrip() + "…"


def flake_key(line: str) -> str:
    check = line.split(":", 1)[1].strip().split(": ")[0]
    return "flake:" + re.sub(r"\d+", "#", check.lower())[:60].strip()


def found_key(line: str) -> str | None:
    """`found:<directory>`: the first two segments of the path's directory (`apps/api`), or the file for a path at the root.
    None when the first word is no path (it has no `/` and no extension)."""
    words = line.split(":", 1)[1].split()
    target = re.sub(r":\d+(?:-\d+)?:?$", "", words[0].strip("`,;:")) if words else ""
    parts = [p for p in target.split("/") if p]
    if not parts or not ("/" in target or re.search(r"\.\w+$", target)):
        return None
    return "found:" + ("/".join(parts[:-1][:2]) if len(parts) > 1 else target)


def deviation_key(line: str) -> str | None:
    if re.match(r"(?i)^(finding\s+[FP]\d+|steer\b)", line):
        return None
    label = line.split(":", 1)[0].strip().lower() if ":" in line else ""
    return f"deviation:{label}" if label in DEVIATION_LABELS else None  # free prose is no class: it names no lesson


def task_role(task: dict[str, Any] | None) -> str:
    meta = (task or {}).get("meta") or {}
    if meta.get("role"):
        return str(meta["role"])
    entries = meta.get("sessions")
    for entry in reversed(entries if isinstance(entries, list) else []):
        if isinstance(entry, dict) and entry.get("role"):
            return str(entry["role"])
    return "none"


def row_cases(row: dict[str, Any], roles: dict[int, str]) -> list[tuple[str, str]]:
    """(key, line) for each case that one result row records."""
    kind, status, author, body = row.get("kind"), row.get("status"), row.get("author"), row.get("body") or ""
    found: list[tuple[str, str]] = []
    if kind == "verify" and author not in ("manager", "ci"):
        if verdict_of(row) == "verify-failed":
            for line in lines_of(body, "Issues"):
                match = re.match(r"blocking(?:\[([a-z-]+)\])?:", line)
                if match:
                    found.append((f"finding:{match.group(1) or 'uncategorised'}", line))
    elif kind == "verify" and author == "manager" and field_line(body, "Overrides"):
        found.append((f"override:verdict-{field_line(body, 'Overrides').split(' ')[0]}", field_line(body, "Reason") or field_line(body, "Overrides")))
    if kind in ("task", "verify") and author not in ("manager", "ci"):
        ups = follow_ups(body)
        if kind == "task" and status == "ISSUES" and not any(label == "split" and line.lower().startswith("split: timebox") for label, line in ups):
            first = (lines_of(body, "Issues") or [field_line(body, "Summary") or "ISSUES"])[0]
            found.append((f"issues:{roles.get(row.get('task_id') or 0, 'none')}", first))
        for label, line in ups:
            if label == "flake":
                found.append((flake_key(line), line))
            elif label == "found" and (key := found_key(line)):
                found.append((key, line))
        if kind == "task":
            for line in lines_of(body, "Deviations"):
                if key := deviation_key(line):
                    found.append((key, line))
    if kind == "triage" and status == "DISMISSED":
        match = re.match(r"^([a-z]+(?:-[a-z]+)*):", field_line(body, "Line"))
        found.append((f"dismissed:{match.group(1) if match else 'unlabelled'}", field_line(body, "Why") or field_line(body, "Line")))
    if kind == "steer" and author == "operator" and field_line(body, "Kind") != "finding":
        found.append((f"operator:steer-{field_line(body, 'Kind') or 'info'}", field_line(body, "Steer") or body.strip()))
    if kind == "answer" and author == "operator":
        found.append(("operator:answer", field_line(body, "Answer") or field_line(body, "Re")))
    if kind == "decision":
        if status == "OVERRIDE":
            found.append(("override:decision", field_line(body, "Choice") or "OVERRIDE"))
        elif field_line(body, "Choice") == "custom":
            found.append(("override:custom", field_line(body, "Label") or "custom"))
    if kind == "task" and status == "ABANDONED":
        found.append((f"abandoned:{field_line(body, 'Abandoned') or 'unknown'}", field_line(body, "Why") or "abandoned"))
    return found


def collect(rows: list[dict[str, Any]], tasks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(cases, warn hits) of the rows, oldest row first. A case is {key, task, attempt, row, at, source, revised, line}; a hit
    is {task, attempt, row, at, line}, one for each `lesson-warn:` follow-up line."""
    roles = {t["id"]: task_role(t) for t in tasks}
    revised = {int(m.group(1)) for r in rows if r.get("kind") == "revise"
               for m in [re.search(r"(?m)^From:\s*verify #(\d+)", r.get("body") or "")] if m}
    cases: list[dict[str, Any]] = []
    hits: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda r: r["id"]):
        for key, line in row_cases(row, roles):
            cases.append({"key": key, "task": row["task_id"], "attempt": row.get("attempt"), "row": row["id"], "at": row.get("at"),
                          "source": "decision" if row.get("kind") == "decision" else row.get("kind"), "line": cut(line or ""),
                          "revised": row["id"] in revised and row.get("kind") == "verify"})
        if row.get("kind") in ("task", "verify") and row.get("author") not in ("manager", "ci"):
            for label, line in follow_ups(row.get("body") or ""):
                if label == WARN_LABEL:
                    hits.append({"task": row["task_id"], "attempt": row.get("attempt"), "row": row["id"], "at": row.get("at"), "line": cut(line)})
    for task in sorted(tasks, key=lambda t: t["id"]):
        record = (task.get("meta") or {}).get("workflow_record")
        for item in (record.get("overrides") or []) if isinstance(record, dict) else []:
            if isinstance(item, dict):
                cases.append({"key": f"override:workflow-{item.get('from')}-{item.get('to')}", "task": task["id"], "attempt": None,
                              "row": None, "at": item.get("at"), "source": "workflow", "revised": False,
                              "line": cut(f"{item.get('from')} -> {item.get('to')} by {item.get('by') or 'operator'}")})
    return cases, hits


# ------------------------------------------------------------------ the read

def outcome_of(rows_by_task: dict[int, list[dict[str, Any]]], task: dict[str, Any] | None, hit: dict[str, Any]) -> str:
    """How the attempt of a warn hit ended: `passed review` (it was closed test-verified or artifact-verified), `failed review`
    (verify-failed, or abandoned), or `open`. Nothing blocks during the warn period, so `passed review` does not say the warning was
    wrong: the Manager judges each hit."""
    rows = rows_by_task.get(hit["task"], [])
    attempt = hit["attempt"]
    if any(r.get("kind") == "task" and r.get("status") == "ABANDONED" and r.get("attempt") == attempt for r in rows):
        return "failed review"
    judged = [v for r in rows if r.get("kind") == "verify" and r.get("attempt") == attempt and (v := verdict_of(r)) and r["id"] >= hit["row"]]
    if judged:
        return "passed review" if judged[-1] in CLOSING else "failed review" if judged[-1] == "verify-failed" else "open"
    meta = (task or {}).get("meta") or {}
    if str(meta.get("attempt")) == str(attempt):
        if meta.get("verdict") in CLOSING:
            return "passed review"
        if meta.get("verdict") == "verify-failed":
            return "failed review"
    return "open"


def newest_card(tasks: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    cards = [t for t in tasks if t.get("type") == "decision" and (t.get("meta") or {}).get("lesson_class") == key]
    return max(cards, key=lambda t: t["id"]) if cards else None


def card_view(card: dict[str, Any] | None) -> dict[str, Any] | None:
    if not card:
        return None
    meta = card.get("meta") or {}
    return {"id": card["id"], "choice": meta.get("decided_choice"), "status": card.get("status"), "decided_at": meta.get("decided_at")}


def after(cases: list[dict[str, Any]], moment: datetime.date | datetime.datetime | None, tz: datetime.tzinfo = UTC) -> list[dict[str, Any]]:
    """The cases recorded from `moment` on. A date is its 00:00 in `tz` and counts itself (`stamp >= 00:00`): a case recorded on
    the `Since` day is already after the enforcer landed. A time (a card's `decided_at`) counts what is later than it."""
    if moment is None:
        return list(cases)
    out = []
    for c in cases:
        stamp = parse_time(c["at"])
        if stamp is None:
            continue
        keep = stamp > moment if isinstance(moment, datetime.datetime) else stamp >= day_start(moment, tz)
        if keep:
            out.append(c)
    return out


def enforced_from(row: dict[str, Any]) -> datetime.date | None:
    """The day an enforcer started to count: its `Since`; for a check that had a warn period, the day it armed (a case recorded
    while it only warned is no recurrence)."""
    since, until = row["since"], row["warn_until"] if row["level"] == "check" else None
    return max(since, until) if since and until else since


def class_status(key: str, cases: list[dict[str, Any]], row: dict[str, Any] | None, card: dict[str, Any] | None,
                 today: datetime.date, tz: datetime.tzinfo = UTC) -> str:
    if row is not None and row["level"] == "withdrawn":
        return "new" if len(after(cases, row["since"], tz)) >= MIN_NEW else "withdrawn"
    if row is not None:
        if warn_only(row, today):
            return "warn-period"
        start = enforced_from(row)
        return "recurred" if start is not None and after(cases, start, tz) else "enforced"
    if card is not None and (card.get("meta") or {}).get("decided_choice") == "C":
        moment = parse_time((card.get("meta") or {}).get("decided_at"))
        if len(after(cases, moment, tz)) < MIN_NEW:
            return "declined"
    return "new"


def compute(data: dict[str, Any], table: Table, today: datetime.date, since: datetime.datetime | None = None,
            checks: dict[str, Any] | None = None, tz: datetime.tzinfo = UTC) -> dict[str, Any]:
    """The classes of the recorded mistakes. `data` is {"rows": [result rows of the project], "tasks": [every task of the
    project, any type]}; see the module doc for the rules."""
    tasks = data["tasks"]
    rows = [r for r in data["rows"] if since is None or ((s := parse_time(r.get("at"))) is not None and s >= since)]
    cases, hits = collect(rows, tasks)
    if since is not None:
        cases = [c for c in cases if (s := parse_time(c["at"])) is not None and s >= since]
    by_task = {t["id"]: t for t in tasks}
    rows_by_task: dict[int, list[dict[str, Any]]] = {}
    for r in data["rows"]:
        rows_by_task.setdefault(r["task_id"], []).append(r)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for case in cases:
        grouped.setdefault(case["key"], []).append(case)
    warnings = list(table.warnings) + (unregistered(table, checks) if checks is not None else [])
    classes, singles = [], 0
    keys = sorted(set(grouped) | {r["class"] for r in table.rows if warn_only(r, today)})
    for key in keys:
        group = grouped.get(key, [])
        distinct = {c["task"] for c in group}
        row = table.row_of(key)
        is_class = len(group) >= MIN_CASES and len(distinct) >= MIN_TASKS
        in_warn = row is not None and warn_only(row, today)
        if not is_class and not in_warn:
            singles += len(group)
            continue
        card = newest_card(tasks, key)
        roles: dict[str, int] = {}
        for c in group:
            role = task_role(by_task.get(c["task"]))
            if role != "none":
                roles[role] = roles.get(role, 0) + 1
        entry: dict[str, Any] = {
            "key": key, "signal": key.split(":", 1)[0], "status": class_status(key, group, row, card, today, tz),
            "last": max((str(d) for d in (date_of(c["at"], tz) for c in group) if d), default=None),
            "cases": [{k: v for k, v in c.items() if k != "key"} for c in group], "tasks": len(distinct),
            "roles": dict(sorted(roles.items(), key=lambda kv: (-kv[1], kv[0]))),
            "enforcer": ({"level": row["level"], "enforcer": row["enforcer"], "since": row["since"].isoformat() if row["since"] else None,
                          "warn_until": row["warn_until"].isoformat() if row["warn_until"] else None} if row else None),
            "decision": card_view(card),
        }
        if row is not None and row["level"] not in ("withdrawn",) and row["since"] is not None:
            entry["after"] = len(after(group, enforced_from(row), tz))
        if in_warn and row is not None:
            mine = [h for h in hits if hit_class(h["line"], table.keys()) == key]
            marked = [{**h, "outcome": outcome_of(rows_by_task, by_task.get(h["task"]), h)} for h in mine]
            entry["warn"] = {"until": row["warn_until"].isoformat(), "hits": marked,
                             "passed": sum(1 for h in marked if h["outcome"] == "passed review"),
                             "failed": sum(1 for h in marked if h["outcome"] == "failed review"),
                             "open": sum(1 for h in marked if h["outcome"] == "open")}
        classes.append(entry)
    classes.sort(key=lambda c: (-c["tasks"], -len(c["cases"]), c["key"]))
    seen = set(grouped) | {hit_class(h["line"], table.keys()) for h in hits}
    for row in table.rows:
        if since is None and row["level"] not in ("withdrawn", "plugin") and row["class"] not in seen:
            warnings.append(f"lessons.md line {row['line']}: the row for {row['class']!r} matches no recorded case")
    return {"since": since.astimezone(tz).date().isoformat() if since else None, "rows": len(rows),
            "tasks": len({r["task_id"] for r in rows}), "classes": classes, "singles": singles, "warnings": warnings}


# ------------------------------------------------------------------ output

def since_text(entry: dict[str, Any]) -> str:
    row = entry["enforcer"]
    return f"{row['level']} since {row['since'] or 'unknown'}" if row else ""


def render(result: dict[str, Any]) -> str:
    """The text of `run.py lessons`."""
    classes = result["classes"]
    window = f" since {result['since']}" if result["since"] else ""
    out = [f"lessons: {result['rows']} rows of {result['tasks']} tasks{window}; {len(classes)} classes, {result['singles']} single cases"]
    quiet = []
    for entry in classes:
        status, row = entry["status"], entry["enforcer"]
        if status in ("enforced", "declined", "withdrawn"):
            why = since_text(entry) if row else (f"card #{entry['decision']['id']}" if entry["decision"] else "no row")
            quiet.append(f"{status}: {entry['key']} ({why})")
            continue
        roles = ", ".join(f"{role} {n}" for role, n in entry["roles"].items())
        shown = status
        if status == "recurred":
            shown = f"recurred ({row['level']} since {enforced_from(row)}; {entry.get('after', 0)} after)"
        elif status == "warn-period":
            warn = entry["warn"]
            shown = (f"warn-period (until {warn['until']}; {len(warn['hits'])} hits: {warn['passed']} passed review, "
                     f"{warn['failed']} failed review, {warn['open']} open)")
        card = entry["decision"]
        out.append(f"class {entry['key']}  {shown}  {len(entry['cases'])} cases, {entry['tasks']} tasks"
                   + (f"  roles: {roles}" if roles else "") + (f"  last {entry['last']}" if entry["last"] else "")
                   + (f"  card #{card['id']} {card['choice'] or card['status']}" if card else ""))
        shown_cases = entry["cases"][-CASES_SHOWN:]
        for case in shown_cases:
            where = f"a{case['attempt']} " if case["attempt"] else ""
            ref = f"{case['source']} #{case['row']}" if case["row"] else case["source"]
            out.append(f"  #{case['task']} {where}{ref}{' (revised)' if case['revised'] else ''}: {case['line']}")
        if len(entry["cases"]) > len(shown_cases):
            out.append(f"  ...and {len(entry['cases']) - len(shown_cases)} earlier (run.py lessons --json lists them)")
        for hit in entry.get("warn", {}).get("hits", []):
            out.append(f"  warn #{hit['task']} a{hit['attempt']} row #{hit['row']} ({hit['outcome']}): {hit['line']}")
    out += quiet
    out += [f"warn: {w}" for w in result["warnings"]]
    return "\n".join(out) + "\n"
