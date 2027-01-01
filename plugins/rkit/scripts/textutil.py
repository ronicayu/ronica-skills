"""Text, tables and times, as functions of their arguments."""

import datetime
import os
import re

import host as codehost
from clock import now_utc, read_time, stamp_of
from lifecycle import Refused


first_line = codehost.first_line


def title_slug(title):
    slug = re.sub(r"[^a-z0-9]+", "-", str(title or "").lower()).strip("-")[:40].rstrip("-")
    return slug or "task"


def commit_text(message, neutral):
    """A commit message of run.py as it goes out: with [merge] neutral_requests, a WIP commit names no task."""
    return re.sub(r"^WIP task \d+ ", "WIP ", message) if neutral else message


def without_run_paths(text, root=""):
    """`text` with the folders of rkit taken out of its paths: a path in a worktree stays relative to the repository,
    a path in the run folder or the scratch folder is its file name."""
    if root:
        text = text.replace(root.rstrip("/") + "/", "")
    text = re.sub(r"(?:[^\s`\"'(]*/)?\.claude/worktrees/[^/\s`\"')]+/?", "", text)
    return re.sub(r"(?:[^\s`\"'(]*/)?\.(?:agentic-team|rkit)(?:-scratch)?/(?:[^\s`\"')]*/)?", "", text)


def minutes_since(stamp):
    """Minutes since an ISO time, or 0 when it cannot be read."""
    then = stamp_of(stamp)
    return (now_utc() - then).total_seconds() / 60 if then else 0


def read_text(path):
    text = read_text_file(path).strip()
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




def due_time(run, value, tid):
    """The due time of an approval as an aware datetime, or None when it cannot be read. A time with no zone is read as UTC."""
    due = stamp_of(value)
    if due and read_time(value).tzinfo is None:
        run.emit("warn", tid, None, None, f"the due time {value} of decision #{tid} has no time zone; read as UTC")
    return due


def parse_since(value, run_dir):
    now = now_utc()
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


def read_text_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"cannot read {path}: {getattr(exc, 'strerror', None) or exc}")
