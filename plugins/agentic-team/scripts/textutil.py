"""Text, tables and times, as functions of their arguments."""

import datetime
import os
import re
import unicodedata

import host as codehost
from lifecycle import Refused


first_line = codehost.first_line


def title_slug(title):
    slug = re.sub(r"[^a-z0-9]+", "-", str(title or "").lower()).strip("-")[:40].rstrip("-")
    return slug or "task"


def utc_stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def minutes_since(stamp):
    """Minutes since an ISO time with a Z, or 0 when it cannot be read."""
    try:
        then = datetime.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return 0
    if then.tzinfo is None:  # a time with no zone is read as UTC
        then = then.replace(tzinfo=datetime.timezone.utc)
    return (datetime.datetime.now(datetime.timezone.utc) - then).total_seconds() / 60


def read_text(path):
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read().strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"cannot read {path}: {getattr(exc, 'strerror', None) or exc}")
    if not text:
        raise Refused(f"{path} is empty")
    return text


def read_lines(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return {line.strip() for line in fh if line.strip()}
    except OSError:
        return set()


def unquoted(path):
    """A path from `git status --porcelain` without the double quotes that git puts around a name with a space or
    another special character. Escapes inside stay as they are: such a name matches no pattern, and the folder
    stays."""
    return path[1:-1] if len(path) > 1 and path[0] == path[-1] == '"' else path


def human_bytes(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def hours_from_now(hours):
    return datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=hours)


def due_time(run, value, tid):
    """The due time of an approval as an aware datetime, or None when it cannot be read. A time with no zone is read as UTC."""
    try:
        due = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if due.tzinfo is None:
        due = due.replace(tzinfo=datetime.timezone.utc)
        run.emit("warn", tid, None, None, f"the due time {value} of decision #{tid} has no time zone; read as UTC")
    return due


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


def parse_since(value, run_dir):
    now = datetime.datetime.now(datetime.timezone.utc)
    if value is None:
        marker = os.path.join(run_dir, "last-report")
        if os.path.isfile(marker):
            with open(marker) as fh:
                return datetime.datetime.fromisoformat(fh.read().strip())
        value = "7d"
    match = re.fullmatch(r"(\d+)([dw])", value)
    if match:
        return now - datetime.timedelta(days=int(match.group(1)) * (7 if match.group(2) == "w" else 1))
    try:
        moment = datetime.datetime.fromisoformat(value)
    except ValueError:
        raise Refused(f"--since takes 7d, 2w, or a date such as 2026-10-01, not {value!r}")
    return moment if moment.tzinfo else moment.replace(tzinfo=datetime.timezone.utc)


TEXT_MAX = 4000  # characters of a custom answer, a note or a plan
INDENT = "    "  # every line of a Note, Custom or Plan block: a line of the text can never start a field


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


def read_text_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"cannot read {path}: {getattr(exc, 'strerror', None) or exc}")
