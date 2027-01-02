"""What a task's stored state means, the texts of the next steps that follow from it, and how a command refuses. Nothing
here reaches outside its arguments."""

import json
import re

from clock import read_time, stamp_of
from host import HostError
from vocabulary import VERIFY_KINDS

ABANDON_HINT = "<{}>"  # the placeholder of an abandon hint, filled with the reason codes below
ABANDON_MODES = ("died", "tool-error", "stuck", "failed", "scope-wrong", "superseded", "operator")  # why a task is dropped; --why adds the words


CHECK_PASS, CHECK_FAIL, CHECK_SKIPPED = "pass", "fail", "could not check"  # the outcomes of [merge] after_rebase

CLOSING = ("artifact-verified", "test-verified")
PASSING = {"code": CLOSING, "schema": ("artifact-verified",), "design-doc": ("artifact-verified",)}
COMMIT_SHA = re.compile(r"[0-9a-f]{7,40}")
MAX_ATTEMPTS = 3
STOP_REASON = re.compile(r"(?m)^Reason:\s*(pause|recover|close|escalated)\s*$")  # the Reason: line of a STOPPED row
HEAD_LINE = re.compile(r"(?m)^Head:\s*([0-9a-f]{7,40})\s*$")
REVISE = "revise"  # the row kind that run.py revise files: the rows of the attempt after it are its revision (#127)

# The `phase` meta: where a task is in its lifecycle. run.py writes it at each change. The in-flight phases follow the
# result rows; the settled ones follow the fields that close, merge and abandon write.
FLIGHT = ("running", "stopped", "reported", "verifying")
SETTLED = ("verdict_failed", "awaiting_merge", "merged", "abandoned")
PHASES = FLIGHT + SETTLED
CLOSED = ("awaiting_merge", "merged")  # a passing close happened; the task waits for its merge, or has it
VERDICTS = ("artifact-verified", "test-verified", "check-only", "verify-blocked", "verify-failed")
VERIFY_WT = re.compile(r"^verify-(\d+)-(\d+)(?:-(\d+))?$")
CHECKPOINT_LINE = re.compile(r"(?m)^Checkpoint:\s*(.*)$")
HEAD_ANY = re.compile(r"(?m)^Head:\s*(.*?)\s*$")
BRANCH_LINE = re.compile(r"(?m)^Branch:\s*(.*?)\s*$")
WORKTREE_LINE = re.compile(r"(?m)^Worktree:\s*(.*?)\s*$")
SESSION_LINE = re.compile(r"(?m)^Session:\s*(.*?)\s*$")
VERDICT_LINE = re.compile(r"(?m)^Verdict:\s*(\S+)\s*$")
STATUS_LINE = re.compile(r"(?m)^Status:\s*(PASS|ISSUES|BLOCKED)\s*$")
MODEL_LINE = re.compile(r"(?m)^Model:\s*(.*?)\s*$")
OWNER = "owner"  # the author of the verify row that holds what the owner sent back
STATUS_VERDICT = {"ISSUES": "verify-failed", "BLOCKED": "verify-blocked"}  # the only verdict each such Status allows
OPEN = (None,) + FLIGHT + ("verdict_failed",)  # an attempt that no passing close settled; None is a task with no phase
ROUND = FLIGHT + ("verdict_failed",)  # the phases of a round (#119): an attempt on a closed task that no passing close settled
ROUND_FIELDS = ("round", "round_from", "round_verdict", "round_onto")  # a round's meta; `rounds` counts them and stays

# The phase changes only through TRANSITIONS: (phase, event) -> phase. None is a task with no phase yet (not launched,
# or from before 0.19.0); a stored value that is not a phase reads as None, as in task_phase. A command sends the event
# that names what it did:
#   launch           launch starts an attempt, or records the start an earlier launch left
#   adopt            adopt files a branch done outside run.py as the attempt's result
#   worker_reported  record files the result from the worker's report (salvage)
#   stopped          stop, or record stopping a stuck session
#   died             record files DIED
#   verify           verify starts a verifier, or a CI verify pushes the branch
#   close_failed     close records a verdict that does not close the task
#   close_waits      close records a passing verdict on a commit: the task waits for its merge
#   close_merged     close records a passing verdict on output outside git: nothing to merge
#   merged           a merge is recorded (mark_merged), or a recorded one is finished (finish_merged); record also
#                    records the merge of a round's request from a round phase (record_round)
#   abandon          abandon drops the task
#   round            round starts a new attempt of a task that waits for its merge, on the same request (#119)
#   round_cancel     round --cancel ends a round: the task waits again at its verified head
#   revise           revise relays a verifier's blocking findings to the attempt's own worker: a revision (#127)
#   escalated        `stage escalate` stops a reported or verifying attempt for a design stage that goes in front of it (W4)
# record sends seen_<phase> when the fields and rows say <phase> (settle_phase): for a task with no phase (the
# backfill), for an in-flight phase the rows moved on, and for awaiting_merge with a merged_at.
# model/phase-edges.json holds the edges of model/Lifecycle.tla; test_run.py checks that this table has the same ones,
# apart from model/phase-edges-exclusions.json.
TRANSITIONS: dict[tuple[str | None, str], str] = {
    **{(p, "launch"): "running" for p in OPEN + ("abandoned",)},
    **{(p, "adopt"): "reported" for p in OPEN},
    ("running", "worker_reported"): "reported",  # settle_phase moved the phase to the rows, which have no task row
    **{(p, "stopped"): "stopped" for p in OPEN},
    ("reported", "escalated"): "stopped",  # a verdict_failed attempt keeps its phase: derive_phase reads the verdict first
    ("verifying", "escalated"): "stopped",
    ("running", "died"): "stopped",  # as worker_reported
    **{(p, "verify"): "verifying" for p in OPEN},
    **{(p, "close_failed"): "verdict_failed" for p in OPEN},
    **{(p, "close_waits"): "awaiting_merge" for p in OPEN},
    ("awaiting_merge", "send_back"): "verdict_failed",  # the owner sent a held change back
    **{(p, "close_merged"): "merged" for p in OPEN},
    **{(p, "merged"): "merged" for p in (None, "awaiting_merge", "merged") + ROUND},
    **{(p, "abandon"): "abandoned" for p in OPEN + ("awaiting_merge", "abandoned")},
    **{(None, f"seen_{p}"): p for p in PHASES},
    # The rows move on without a phase write by a session's own row: the worker's report (also one filed after its stop),
    # a verify row filed with no run.py verify, or the DIED of a resume that failed (file_died, before any task row); and
    # by a hand edit of the attempt meta, which leaves a stopped task with no row of its new attempt. Rows are never
    # removed, and every command that files a Manager row or starts an attempt writes the phase itself.
    ("running", "seen_reported"): "reported",
    ("running", "seen_verifying"): "verifying",
    ("running", "seen_stopped"): "stopped",
    ("stopped", "seen_running"): "running",
    ("stopped", "seen_reported"): "reported",
    ("stopped", "seen_verifying"): "verifying",
    ("reported", "seen_verifying"): "verifying",
    ("awaiting_merge", "seen_merged"): "merged",
    ("awaiting_merge", "round"): "running",
    **{(p, "round_cancel"): "awaiting_merge" for p in ROUND},
    ("verdict_failed", "revise"): "running",  # #127: a revision of the same attempt, by the same sessions
}
DECISION_CARD = ('--option A="<label>" --option B="<label>" --recommend <key> --default <key|hold> '
                 '--long-term "<key>, because <reason>" --due-at <time> --context-file <file>')  # the fields that `add` asks of an operator decision
GAP_FIX = ("the rows of a result kind in `results.local` stay in the machine's Taskgraph cache. Run run.py on the machine "
           "that ran `revise`, and take `revise` out of `results.local` in .taskgraph.toml "
           "(see docs/github-backend.md, When the local cache is lost)")
# The merge gate: a Taskgraph gate (tg gate, Taskgraph 1.19.0) on a task that waits for its merge. It says what the task
# waits for: the request (label and URL), or the merge of a branch.
MERGE_GATE = "merge"
PROMPT_HINT = ("The session asked permission for a step it could not do alone; the BLOCKED row shows its last output "
               "(claude logs {sid} if the row has none). Remove the need for it: add a standing order, narrow the "
               "brief or SCOPE, keep the step for the Manager's integration list, or set verify_mode=ci:<workflow> "
               "when the check needs the runner. Then {cmd}.")
NO_PROMPT_HINT = ("The session showed state blocked with no permission prompt recorded, so no tool step was refused; "
                  "its last output in the BLOCKED row shows what it was doing (for example a CLI update check or a login "
                  "that stalled). Fix that on this machine if it repeats; the next attempt continues from its commits. "
                  "Then {cmd}.")
LIMIT_HINT = ("The session reached a usage limit of the account ({limit}). Nothing is wrong with the task: do not change its "
              "brief or SCOPE. When there is quota again, or with another model or account, {cmd}.")
LIMIT_LINE = re.compile(r"(?i)^\W*(You(?:['\u2019]ve (?:hit|reached) your [^.]{0,40}?limit|['\u2019]re out of (?:extra usage|usage credits)).*)")
PINNED_HINT = (" The session ran on the pinned model id {model}; a pinned id can drop auto mode to manual prompts. "
               "Use an alias such as sonnet.")

FINISHED = ("done", "dropped")  # the stored statuses of a task that no longer waits for work
APPROVE = "approve"  # the one implicit option of an approval decision
FULL_SHA = re.compile(r"[0-9a-f]{40}")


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


def revision_marks(rows, attempt):
    """(the rows of `attempt`, the places in them of its `revise` rows). A place is the order of `tg result ls`, not the id: a
    result kind that the Taskgraph GitHub backend keeps local has ids of its own range."""
    mine = [r for r in rows if r.get("attempt") == attempt]
    return mine, [i for i, r in enumerate(mine) if r["kind"] == REVISE and r.get("author") == "manager"]


def current_rows(rows, attempt):
    """The rows of `attempt` after its newest `revise` row (a revision, #127), or all its rows when it has none."""
    mine, marks = revision_marks(rows, attempt)
    return mine[marks[-1] + 1:] if marks else mine


def numbered(lines):
    """[(F<n>, line)] of a verdict's blocking lines: the one numbering that `record` and `close` print, `revise --drop` takes and
    the finding steer carries."""
    return [(f"F{i}", line) for i, line in enumerate(lines, 1)]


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


def holds_for_owner(meta):
    """A human approval that no due time answers."""
    return meta.get("on_timeout") == "hold" and meta.get("approval_level") == "human"


def refuse_merged(task):
    if task_phase(task) == "merged":
        raise Refused(f"#{task['id']} is merged and not yet done; run.py record finishes it")


def awaiting(task):
    """In progress, closed, waiting for the merge: no session runs for it, and only a merge or abandon moves it on."""
    return task["status"] == "in_progress" and task_phase(task) in CLOSED


def tail_or_none(match):
    value = match.group(1).strip() if match else ""
    return None if value in ("", "None") else value


def revision_rows(rows, attempt, revision):
    """The rows of `attempt` filed in its revision `revision` (0: before the first `revise` row), or None when the
    attempt has no such revision."""
    mine, marks = revision_marks(rows, attempt)
    if revision > len(marks):
        return None
    start = marks[revision - 1] + 1 if revision else 0
    end = marks[revision] if revision < len(marks) else len(mine)
    return mine[start:end]


def turn_ended(s, rows, attempt):
    """Session.turn_over, or a live idle row that waits on nothing once the session's work is filed: a resumed `--bg`
    session that ended its turn reads idle/working (#137). The work counts in the session's own revision, and after the
    row's startedAt when it has one: a worker report for a recorded worker, a verify row under its name for a verifier
    (a verifier row tied by folder only: in the current revision). An idle/working row with nothing filed may have said
    it will check back, so its turn is not over."""
    if s.turn_over:
        return True
    if not (s.live and s.status == "idle" and not s.stuck):
        return False
    if s.kind == "task" and not s.recorded:  # tied by folder only: no report is known to be its own
        return False
    attempt = s.attempt or attempt
    mine = revision_rows(rows, attempt, s.revision) if s.recorded else current_rows(rows, attempt)
    started = s.row.get("startedAt")
    mine = [r for r in mine or [] if not isinstance(started, (int, float)) or filed_since(r, started / 1000)]
    if s.kind == "task":
        return any(is_worker_result(r) for r in mine)
    return any(r["kind"] == "verify" and r.get("author") == s.label for r in mine)


def filed_since(row, moment):
    """True when the row was filed at or after `moment` (seconds; the row's time has whole seconds), or has no time."""
    try:
        at = read_time(row.get("at")).timestamp()
    except ValueError:
        return True
    return at + 1 > moment


def idle_kept(s, rows, attempt):
    """A live row whose turn ended only by its filed work (turn_ended, not Session.turn_over), with a process: kept idle
    for a revision like a row with state done and a pid (kept_rows)."""
    return s.live and not s.turn_over and bool(s.row.get("pid")) and turn_ended(s, rows, attempt)


def latest_worker(rows, attempt=None):
    found = [r for r in (rows if attempt is None else current_rows(rows, attempt)) if is_worker_result(r)]
    return found[-1] if found else None


def verifier_rows(rows, attempt, history=False):
    return [r for r in task_rows(rows, attempt, "verify", history) if r.get("author") != "manager"]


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


def unlabelled_next(tid, problem):
    return f"run.py verify {tid} --again (the verifier's report has no blocking: line: {problem})"


def unmerged(task):
    meta = task.get("meta") or {}
    return (task_phase(task) == "awaiting_merge" and is_sha(meta.get("verdict_ref")) and not meta.get("merged_at")
            and not meta.get("abandoned"))


def in_round(task):
    """True for a task in a round (#119): round_from is set, and the task is not abandoned."""
    meta = task.get("meta") or {}
    return bool(meta.get("round_from")) and not meta.get("abandoned")


def cancel_next(task, before=""):
    """The next step after a round that failed: cancel it, and the task waits again at its verified head."""
    return (f"{before}run.py round {task['id']} --cancel (the task waits again at "
            f"{str(task['meta']['round_from'])[:7]})")


def round_redo(task):
    """A round's way to try again, as launch is a task's: cancel the round, then start a new one."""
    return cancel_next(task) + f", then run.py round {task['id']} {task['meta'].get('round')} for a new round"


def hold_of(task):
    hold = (task.get("meta") or {}).get("merge_hold")
    return hold if isinstance(hold, dict) else {}


def held_hold(task):
    """The task's hold while it blocks a merge, else None."""
    hold = hold_of(task)
    return hold if hold.get("state") in ("pending", "back") else None


def hits_text(hits, shown=3):
    return "; ".join(hits[:shown]) + (f"; and {len(hits) - shown} more" if len(hits) > shown else "")


def tokens_text(usage, missing=()):
    text = f"out {usage[0]} in {usage[1]} cache-read {usage[2]} cache-write {usage[3]}"
    return text + (f" (partial: no transcript for {', '.join(missing)})" if missing else "")


def owner_only(did, *choices):
    """The next step of a question that only the owner answers: no command that a Manager could run as it stands."""
    return f"wait for the owner; only when they said {' or '.join(choices)} for #{did}: run.py decide {did} --choice <their word>"


def retry_next(tid, attempt, mode=None, lead="", before="", task=None):
    """The next step that retries task `tid` after `attempt`. Below MAX_ATTEMPTS it is `lead`, `before`, then
    run.py launch. From MAX_ATTEMPTS on, refuse_past_cap refuses that launch, so the step is abandon with `mode`,
    or `before` and the launch with the --attempt override. Every next: hint that retries a task uses it, except
    the hint after a pause (stopped_next): refuse_past_cap lets a pause pass the cap. A round (`task` in_round) is never
    retried by launch: its step is `before`, then round --cancel."""
    if task is not None and in_round(task):
        return cancel_next(task, before)
    if attempt < MAX_ATTEMPTS:
        return f"{lead}{before}run.py launch {tid}"
    return (f"run.py abandon {tid} {mode or abandon_placeholder()} --why \"<one line>\" (the cap is {MAX_ATTEMPTS} attempts), "
            f"or {before}run.py launch {tid} --attempt {attempt + 1} to override")


def stopped_next(tid, attempt, row, before="", task=None):
    """The next step after the STOPPED row `row`. A pause does not use an attempt; any other stop does. A round that
    stopped, for a pause too, is cancelled: launch refuses a task in a round."""
    if stop_reason(row) == "pause" and not (task is not None and in_round(task)):
        return f"{before}run.py launch {tid} after the pause"
    if stop_reason(row) == "escalated":  # the launch waits for the stage that the escalation added, and uses no attempt
        return f"{before}run.py launch {tid} once the stage that the escalation added is merged and approved"
    if stop_reason(row) == "close" and task is not None and (task.get("meta") or {}).get("verdict") == "verify-failed":
        return f"{before}run.py record"  # a held change sent back: the verdict is what moves the task on, not the stop
    return retry_next(tid, attempt, before=before, task=task)


def work_filed(rows, attempt, s):
    """True when the attempt's results hold the work of session `s`: a task row that is not STOPPED for a worker,
    a verify row that covers it (verifier_filed) for a verifier. Stopping such a session loses nothing, even
    when it waits on a prompt: the prompt is for a step after its result."""
    if s.kind == "verify":
        return verifier_filed(rows, attempt, s.label, s.sid)
    return any(r["status"] != "STOPPED" for r in task_rows(rows, attempt))


class TransitionError(RuntimeError):
    """A command sent an event that the table has no row for in the task's phase: a bug in run.py."""


def next_phase(task, event):
    """The phase `event` moves the task to. Every phase that run.py writes comes from here."""
    key = (stored_phase(task), event)
    if key not in TRANSITIONS:
        raise TransitionError(f"internal error: #{task['id']} has no transition for event {event} from phase {key[0]}")
    return TRANSITIONS[key]


def newest_entry(task, kind, attempt):
    """The newest `sessions` entry of a kind for an attempt that has an id: after a resume, the end of the chain."""
    found = [e for e in recorded_sessions(task) if e.get("kind") == kind and e.get("attempt") == attempt and e.get("id")]
    return found[-1] if found else None


def ref_ids(rows):
    """The ids of `depends_on` or `blocks` entries, which are dicts or numbers."""
    return [r["id"] if isinstance(r, dict) else r for r in rows or []]


def ids_text(ids):
    return " ".join(f"#{i}" for i in ids) or "none"


def session_model(task, sid):
    """The model recorded for session `sid` in the task's `sessions` meta, or None."""
    found = next((e for e in recorded_sessions(task) if e.get("id") == sid), None)
    return (found or {}).get("model") or None


def strip_comments(text):
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def head_of(body):
    """The `Head:` line of a report, or None when it names no commit."""
    return tail_or_none(HEAD_ANY.search(body))


def files_text(lines, limit=10):
    shown = [line.strip() for line in lines[:limit]]
    return ", ".join(shown) + (f", and {len(lines) - limit} more" if len(lines) > limit else "")


def human_bytes(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def revise_start(rows, attempt):
    """When the attempt's newest `revise` row was filed (an aware datetime), or None: a report from before it is of an
    earlier revision."""
    mine, marks = revision_marks(rows, attempt)
    return stamp_of(mine[marks[-1]].get("at")) if marks else None


def verifier_rank(name):
    """The k of a verifier name verify-<id>-<attempt>[-<k>]: a later verifier of an attempt has a higher k."""
    m = VERIFY_WT.match(name or "")
    return int(m.group(3) or 1) if m else 0


def verifier_filed(rows, attempt, name, sid):
    """True when the verify results of the attempt's current revision cover this verifier session. These rows count: one
    it filed (--by its session name), one a person filed under another name, one run.py filed when it stopped the session
    (its Session: line), and a verdict by the Manager. A row of another verifier does not count."""
    for r in task_rows(rows, attempt, "verify"):
        author = r.get("author") or ""
        if author == "manager":
            if verdict_of(r) or tail_or_none(SESSION_LINE.search(r.get("body") or "")) == sid:
                return True
        elif author == name or not VERIFY_WT.match(author):
            return True
    return False


def lost_verifier(verifiers, rows, attempt, revision=0):
    """The newest verifier session of the attempt's current revision when the results do not cover it, else None. A
    verifier of an earlier revision judged that revision; it waits to be resumed."""
    verifiers = [s for s in verifiers if s.revision >= revision]
    if not verifiers:
        return None
    newest = max(verifiers, key=lambda s: (s.revision, verifier_rank(s.label)))
    return None if verifier_filed(rows, attempt, newest.label, newest.sid) else newest


def carried_key(task, attempt):
    """The result key of the carried verdict row of a round: one row per attempt and round, however often the command runs."""
    return f"carried:{attempt}:{round_count(task)}"


def merge_gate(task):
    gates = (task.get("meta") or {}).get("gates")
    gate = gates.get(MERGE_GATE) if isinstance(gates, dict) else None
    return gate if isinstance(gate, dict) else None


def is_instance(task):
    meta = task.get("meta") or {}
    return "workflow" in meta and "stage" not in meta


def one_line_text(text):
    return " ".join(str(text).split())


def parse_report(text, tid, verifier=False):
    """(status, report) for the last complete report in a text, else None. A report starts at a line `Task: <id>`
    and needs a Status line and a Checkpoint line; a verifier's report also needs a Verdict line with a known level.
    That line keeps out the worker report that a verifier's brief quotes."""
    lines = text.splitlines()
    marks = [i for i, line in enumerate(lines) if line.strip() == f"Task: {tid}"]
    if not marks:
        return None
    rest = lines[marks[-1]:]
    ends = [i for i, line in enumerate(rest) if line.startswith("Checkpoint:")]
    report = "\n".join(rest[:ends[0] + 1] if ends else rest).strip() + "\n"
    status = STATUS_LINE.search(report)
    if not status or not CHECKPOINT_LINE.search(report):
        return None
    if verifier and verdict_of({"body": report}) not in VERDICTS:
        return None
    return status.group(1), report


def older_head(report, head):
    """Why a PASS report that its session never filed is not the result of the attempt: the worktree, at `head`, has moved on
    since. None when it has not, or when a commit is not known."""
    named = HEAD_LINE.search(report)
    if not named or not head or head.startswith(named.group(1)):
        return None
    return f"its Head is {named.group(1)[:7]} and the worktree is at {head[:7]}"


def pinned_model(model):
    """True for a full model id such as claude-haiku-4-5-20251001; an alias (sonnet, opus[1m]) or None is not."""
    return str(model).startswith("claude-")


def pinned_hint(model):
    return PINNED_HINT.format(model=model) if pinned_model(model) else ""


def limit_line(lines):
    """The message of Claude Code that a usage limit is reached, from the last output of a session, else None."""
    found = [m.group(1).strip() for line in lines if (m := LIMIT_LINE.match(line))]
    return found[-1] if found else None


def quiet_background(s, again):
    """(detail, next) for a session whose background command runs and that wrote nothing for a long time. It is not stopped: a
    long test run looks the same."""
    return (f"session {s.sid} waits for a background command and wrote nothing for 30 minutes; not stopped",
            f"claude logs {s.sid}; if the command hangs, {again}")


def stuck_hint(sid, prompted, output, cmd):
    """The next step for a stuck session: a usage limit in its last output, a permission prompt, or a blocked state with none.
    The screen of a usage limit can set waitingFor too, so the limit goes first."""
    if limit := limit_line(output):
        return LIMIT_HINT.format(limit=limit, cmd=cmd.replace("run.py launch", "run.py launch --cause retry-stopped", 1)
                                 if cmd.startswith("run.py launch") else cmd)
    return (PROMPT_HINT if prompted else NO_PROMPT_HINT).format(sid=sid, cmd=cmd)
