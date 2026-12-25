"""What a task's stored state means, the texts of the next steps that follow from it, and how a command refuses. Nothing
here reaches outside its arguments."""

import json
import re

from host import HostError

ABANDON_HINT = "<{}>"  # the placeholder of an abandon hint, filled with the reason codes below
ABANDON_MODES = ("died", "tool-error", "stuck", "failed", "scope-wrong", "superseded", "operator")  # why a task is dropped; --why adds the words


CHECK_PASS, CHECK_FAIL, CHECK_SKIPPED = "pass", "fail", "could not check"  # the outcomes of [merge] after_rebase

CLOSING = ("artifact-verified", "test-verified")
VERIFY_KINDS = ("code", "schema", "design-doc")
PASSING = {"code": CLOSING, "schema": ("artifact-verified",), "design-doc": ("artifact-verified",)}
COMMIT_SHA = re.compile(r"[0-9a-f]{7,40}")
MAX_ATTEMPTS = 3
ROUND_FIELDS = ("round", "round_from", "round_verdict", "round_onto")  # a round's meta; `rounds` counts them and stays
VERDICTS = ("artifact-verified", "test-verified", "check-only", "verify-blocked", "verify-failed")
STATUS_VERDICT = {"ISSUES": "verify-failed", "BLOCKED": "verify-blocked"}  # the only verdict each such Status allows
VERDICT_LINE = re.compile(r"(?m)^Verdict:\s*(\S+)\s*$")
STATUS_LINE = re.compile(r"(?m)^Status:\s*(PASS|ISSUES|BLOCKED)\s*$")
STOP_REASON = re.compile(r"(?m)^Reason:\s*(pause|recover|close|escalated)\s*$")  # the Reason: line of a STOPPED row
HEAD_LINE = re.compile(r"(?m)^Head:\s*([0-9a-f]{7,40})\s*$")
HEAD_ANY = re.compile(r"(?m)^Head:\s*(.*?)\s*$")
REVISE = "revise"  # the row kind that run.py revise files: the rows of the attempt after it are its revision (#127)

# The `phase` meta: where a task is in its lifecycle. run.py writes it at each change. The in-flight phases follow the
# result rows; the settled ones follow the fields that close, merge and abandon write.
FLIGHT = ("running", "stopped", "reported", "verifying")
SETTLED = ("verdict_failed", "awaiting_merge", "merged", "abandoned")
PHASES = FLIGHT + SETTLED
CLOSED = ("awaiting_merge", "merged")  # a passing close happened; the task waits for its merge, or has it


class Refused(HostError):
    """A refusal or tool failure: `code` is the exit code, `message` goes to stderr."""

    def __init__(self, message, code=2):
        super().__init__(message, code)


def wanted_attempt(task):
    value = (task.get("meta") or {}).get("attempt")
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def round_count(task):
    try:
        return int((task.get("meta") or {}).get("rounds") or 0)
    except (TypeError, ValueError):
        return 0


def abandon_placeholder():
    return ABANDON_HINT.format("|".join(ABANDON_MODES))


def merged_by_of(task, head, default="operator"):
    """Who merged `head`: the `by` of the `merge_requested` mark when it names this head, else `default`."""
    mark = (task.get("meta") or {}).get("merge_requested")
    return mark["by"] if isinstance(mark, dict) and mark.get("head") == head and mark.get("by") else default


def redo_text(task):
    """How to make a new attempt of a closed task that waits for its merge: abandon, then launch the next attempt, which
    works on the same branch and pushes to the same request. A task that an older run.py marked done cannot be
    abandoned; its fix is a new task."""
    tid = task["id"]
    if task["status"] == "done":
        return f"#{tid} is done (closed by 0.18.0), so a fix is a new task"
    return f"to redo it, run.py abandon {tid} {abandon_placeholder()} --why \"<one line>\", then run.py launch {tid} --attempt {(wanted_attempt(task) or 1) + 1}"


def round_next(task, cap):
    """The rebase round that start_round lets through for a conflict: from `cap` rounds on, a round needs the --attempt
    override."""
    tid = task["id"]
    if round_count(task) < cap:
        return f"run.py round {tid} rebase"
    return f"run.py round {tid} rebase --attempt {(wanted_attempt(task) or 1) + 1} to override the cap of {cap} rounds"


def conflict_next(task, cap, decision):
    """The next step of a conflict line: a rebase round on the same request below `cap` rounds, else the decision with
    the override."""
    rounds = round_next(task, cap)
    if round_count(task) < cap:
        return f"{rounds} (a new attempt on the same request), or {decision}"
    return f"{decision}; or {rounds}"


def task_branch(tid):
    return f"worktree-task-{tid}"


def is_sha(ref):
    return bool(COMMIT_SHA.fullmatch(str(ref or "")))


def recorded_sessions(task):
    found = (task.get("meta") or {}).get("sessions")
    return [e for e in found if isinstance(e, dict)] if isinstance(found, list) else []


def revision_of(task):
    """The `revision` meta: how many revisions the current attempt has had."""
    try:
        return int((task.get("meta") or {}).get("revision") or 0)
    except (TypeError, ValueError):
        return 0


def stored_choice(task):
    """The `sessions` entry of the current attempt that launch or adopt stored a role, tier and verify kind in, or None
    for an attempt from before 0.17.0. It needs no session id: an adopted attempt has none."""
    attempt = wanted_attempt(task)
    found = [e for e in recorded_sessions(task)
             if e.get("kind") == "task" and e.get("attempt") == attempt and "verify_kind" in e]
    return found[-1] if found else None


def is_worker_result(r):
    """A report from a worker: not DIED, STOPPED, or ABANDONED, not the Manager's BLOCKED note.

    A report the Manager salvaged from the logs keeps the worker's status and counts."""
    return (r["kind"] == "task" and r["status"] not in ("DIED", "STOPPED", "ABANDONED")
            and not (r["status"] == "BLOCKED" and r.get("author") == "manager"))


def current_rows(rows, attempt):
    """The rows of `attempt` after its newest `revise` row (a revision, #127), or all its rows when it has none. "After"
    is the order of `tg result ls`, not the id: a result kind that the Taskgraph GitHub backend keeps local has ids of
    its own range."""
    mine = [r for r in rows if r.get("attempt") == attempt]
    marks = [i for i, r in enumerate(mine) if r["kind"] == REVISE and r.get("author") == "manager"]
    return mine[marks[-1] + 1:] if marks else mine


def task_rows(rows, attempt=None, kind="task", history=False):
    """The rows of one kind; of one attempt's current revision (current_rows), or with `history` of the whole attempt."""
    if attempt is not None and not history:
        rows = current_rows(rows, attempt)
    return [r for r in rows if r["kind"] == kind and (attempt is None or r.get("attempt") == attempt)]


def stored_phase(task):
    """The stored phase, or None for a task with no phase (not launched, or from before 0.19.0) or a value that is not
    a phase. A flight phase on a task that Taskgraph has as done also reads as None: an older run.py (a Manager session
    still on 0.18.0) closed the task after a newer record wrote the phase, and done outranks it. The fields say where
    such a task is, as for a task with no phase (the backfill), so record and `merged` follow it instead of stopping."""
    meta, status = task.get("meta") or {}, task.get("status")
    stored = meta.get("phase")
    return None if stored not in PHASES or (stored in FLIGHT and status == "done") else stored


def known_kind(task):
    """The verify kind from the task alone (verify_kind meta, else the kind stored at launch), or None; no role file and
    no config is read, so derive_phase needs no Run."""
    value = (task.get("meta") or {}).get("verify_kind")
    if value in VERIFY_KINDS:
        return value
    stored = stored_choice(task)
    return stored["verify_kind"] if stored and stored.get("verify_kind") in VERIFY_KINDS else None


def derive_phase(task, rows=None, kind=None):
    """The phase that the older fields say: abandoned, merged_at, status, verdict, verdict_ref, and for a task in flight
    the result rows of its attempt (None without `rows`). None for a task run.py does not manage. A 0.18.0 task closed
    with a commit and not merged (done, verdict_ref, no merged_at) reads as awaiting_merge. A verdict on a task in
    progress needs the verify kind: `kind`, else known_kind; None when neither knows it."""
    meta = task.get("meta") or {}
    if meta.get("abandoned"):
        return "abandoned"
    if meta.get("merged_at"):
        return "merged"
    if task["status"] == "done":
        return ("awaiting_merge" if is_sha(meta.get("verdict_ref")) else "merged") if meta.get("verdict_ref") else None
    if task["status"] != "in_progress" or wanted_attempt(task) is None:
        return None
    if meta.get("verdict"):
        if not meta.get("verdict_ref"):
            return "verdict_failed"
        kind = kind or known_kind(task)
        if kind is None:
            return None
        if meta["verdict"] not in PASSING[kind]:
            return "verdict_failed"  # a verdict that did not close the task
        return "awaiting_merge" if is_sha(meta.get("verdict_ref")) else "merged"  # output outside git has nothing to merge
    if rows is None:
        return None
    attempt = wanted_attempt(task)
    latest = task_rows(rows, attempt)
    if not latest:
        return "running"
    if not is_worker_result(latest[-1]):
        return "stopped"
    verifying = task_rows(rows, attempt, "verify") or any(
        e.get("kind") == "verify" and e.get("attempt") == attempt and (e.get("revision") or 0) >= revision_of(task)
        for e in recorded_sessions(task))
    return "verifying" if verifying else "reported"


def task_phase(task, rows=None):
    """The stored phase (stored_phase), else the derived one."""
    return stored_phase(task) or derive_phase(task, rows)


def awaiting(task):
    """In progress, closed, waiting for the merge: no session runs for it, and only a merge or abandon moves it on."""
    return task["status"] == "in_progress" and task_phase(task) in CLOSED


def meta_arg(key, value):
    """A `--meta key=value` argument. The value is JSON, so tg stores a string as a string."""
    return f"{key}={json.dumps(value, ensure_ascii=False)}"


def stop_reason(row):
    """The Reason: line of a STOPPED row: "pause" (run.py stop under a STOP order), "recover" (run.py stop
    without one), "close" (close stopped the session), "escalated" (`stage escalate` stopped the attempt after its report), or
    None (no Reason: line)."""
    match = STOP_REASON.search(row.get("body") or "")
    return match.group(1) if match else None


def verdict_of(row):
    """The Verdict line of a result. A report whose Status is ISSUES or BLOCKED reads as verify-failed or verify-blocked
    whatever its Verdict line says: a verifier that reports blocking issues has not verified the work (#120)."""
    body = row.get("body") or ""
    match = VERDICT_LINE.search(body)
    if not match:
        return None
    status = STATUS_LINE.search(body)
    if status and status.group(1) in STATUS_VERDICT and match.group(1) in VERDICTS:
        return STATUS_VERDICT[status.group(1)]
    return match.group(1)


def in_round(task):
    """True for a task in a round (#119): round_from is set, and the task is not abandoned."""
    meta = task.get("meta") or {}
    return bool(meta.get("round_from")) and not meta.get("abandoned")


def unmerged(task):
    meta = task.get("meta") or {}
    return (task_phase(task) == "awaiting_merge" and is_sha(meta.get("verdict_ref")) and not meta.get("merged_at")
            and not meta.get("abandoned"))


def mailbox_table(task):
    found = (task.get("meta") or {}).get("mailbox")
    return found if isinstance(found, dict) else {}


def files_text(lines, limit=10):
    shown = [line.strip() for line in lines[:limit]]
    return ", ".join(shown) + (f", and {len(lines) - limit} more" if len(lines) > limit else "")


def is_instance(task):
    meta = task.get("meta") or {}
    return "workflow" in meta and "stage" not in meta
