"""The rules for the `launching` mark: what a start writes before it runs `claude --bg`, what records the start, and what
a mark that was left behind settles to. run.py passes `ops`, the object that does the work; a test passes one that answers
from a script."""
import datetime
import math
from typing import Any, ContextManager, Protocol

from clock import read_time
from lifecycle import Refused, meta_arg, recorded_sessions, task_branch, wanted_attempt
from mailrows import ACK, ASK, mailbox_table

SETTLE_EVENTS = {"launch": "launched", "round": "round-started", "verify": "verifying"}  # the event each one prints
LAUNCHING_FRESH_SECONDS = 60  # a launch mark this young with no session row may still be starting


class SettleOps(Protocol):
    """What recording a session start needs: Taskgraph, the session rows and the task's worktree."""
    def say(self, event: str, detail: str, next: str | None = None, attempt: int | None = None,
            session: str | None = None) -> None: ...
    def results(self) -> list: ...
    def sessions(self) -> list: ...
    def forget_sessions(self) -> None: ...
    def in_worktree(self, cwd: str, name: str) -> bool: ...
    def now(self) -> str: ...
    def clock(self) -> float: ...
    def readonly(self) -> bool: ...
    def worktree_there(self) -> bool: ...
    def commit_of(self, ref: str) -> str | None: ...
    def remove_unused_worktree(self, base: str) -> str | None: ...
    def phase_after(self, event: str) -> str: ...
    def together(self) -> ContextManager[Any]: ...
    def start_task(self) -> None: ...
    def write(self, meta: dict[str, Any] | None = None, unset: tuple[str, ...] | None = None) -> None: ...
    def edit_args(self, args: list[str], unset: list[str]) -> None: ...
    def clear_mark(self) -> None: ...
    def flush(self) -> None: ...


def entry_rows(entry, ops: SettleOps):
    """The ids of the result rows that the session of a `sessions` entry has filed for its attempt. A resumed verifier
    keeps its name, so the mark holds the ids it had before: only a newer one says that the start happened. Ids, not
    times, so that no clock is compared with the store's."""
    kinds = ("verify",) if entry["kind"] == "verify" else ("task", ASK, ACK)
    return [r["id"] for r in ops.results()
            if r.get("attempt") == entry["attempt"] and r["kind"] in kinds and r.get("author") == entry["name"]]


def mark_launching(ops: SettleOps, event, entry, keep=(), unset=(), **extra):
    """Write the `launching` mark and send it before a session is started: what the command that records the session
    (`event`: launch, round or verify) is about to write. A command that dies after the spawn leaves it, and
    settle_launch finishes or clears it."""
    ops.write({"launching": {"attempt": entry["attempt"], "at": ops.now(), "event": event, "entry": entry,
                             "keep": list(keep), "unset": list(unset), "seen": entry_rows(entry, ops), **extra}})
    ops.flush()


def launch_mark(mark):
    """The `launching` meta read back, or None when it does not say enough to finish the launch."""
    if not isinstance(mark, dict):
        return None
    entry = mark.get("entry")
    if not (isinstance(entry, dict) and isinstance(mark.get("attempt"), int) and entry.get("kind") in ("task", "verify")
            and entry.get("worktree") and entry.get("name") and mark.get("event") in SETTLE_EVENTS):
        return None
    try:
        at = read_time(mark.get("at"))
    except ValueError:
        return None
    return {**mark, "since": (at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)).timestamp()}


def launch_sessions(mark, ops: SettleOps):
    """The unrecorded `claude agents` rows that may be the session of a mark: in its folder and started since it. A row
    that reads as a verifier is never a worker's; in the task folder a renamed verifier reads as a worker, so a verifier's
    mark takes either."""
    ops.forget_sessions()
    entry = mark["entry"]
    return [s for s in ops.sessions() if not s.recorded and s.sid and s.cwd and ops.in_worktree(s.cwd, entry["worktree"])
            and isinstance(s.row.get("startedAt"), (int, float)) and s.row["startedAt"] / 1000 >= mark["since"] - 1
            and (entry["kind"] == "verify" or s.kind != "verify")]


def likely_sessions(found, entry):
    """Of several rows that may be the session of a mark: the live ones when any is live, then the one with its name."""
    found = [s for s in found if s.live] or found
    name = entry["name"] + (f"-r{entry['revision']}" if entry.get("resumed_from") else "")
    named = [s for s in found if s.name == name]
    return named if len(named) == 1 else found


def attempt_edit(task, ops: SettleOps, attempt, session, model, entry, event, keep, unset):
    """The one tg edit that records the start of an attempt (launch, round): its session, model, number, start time and
    sessions entry, the phase that `event` moves the task to, the `keep` arguments, and the `unset` keys. The mailbox state
    of earlier attempts goes."""
    phase = ops.phase_after(event)
    table = mailbox_table(task)  # delivery state of earlier attempts goes; this attempt starts with none
    left = {k: v for k, v in table.items() if isinstance(v, dict) and (v.get("attempt") or 0) >= attempt}
    if left != table and left:
        keep = keep + [meta_arg("mailbox", left)]
    ops.edit_args([meta_arg("session", session), meta_arg("model", model), meta_arg("attempt", attempt),
                   meta_arg("started_at", ops.now()), meta_arg("sessions", recorded_sessions(task) + [entry]),
                   meta_arg("phase", phase), *keep], [*unset, *(["mailbox"] if table and not left else [])])


def _clear_unstarted(task, ops: SettleOps, mark):
    """A mark with no session row and no new result row: wait while it is young, else clear it."""
    tid, entry = task["id"], mark["entry"]
    left = math.ceil(LAUNCHING_FRESH_SECONDS - (ops.clock() - mark["since"]))
    if left > 0:
        raise Refused(f"#{tid}: the last start failed; its session may still appear, retry in {left} seconds"
                      if mark.get("failed") else f"#{tid}: launch in progress or just crashed; retry in a minute")
    kept = None
    first = mark["event"] == "launch" and wanted_attempt(task) is None and mark.get("base")
    if first and not ops.readonly() and (ops.worktree_there() or ops.commit_of(f"refs/heads/{task_branch(tid)}")):
        kept = ops.remove_unused_worktree(mark["base"])
    ops.clear_mark()
    again = f"round {tid} {entry.get('round') or '<kind>'}" if mark["event"] == "round" else f"{mark['event']} {tid}"
    ops.say("launch-reset", f"an earlier {mark['event']} left no session"
            + (f"; kept .claude/worktrees/task-{tid}: {kept}" if kept else ""),
            f"unless this command starts it again: run.py {again}", attempt=mark["attempt"])
    return "cleared"


def _record_started(task, ops: SettleOps, mark, found):
    """Record the session start that the command which wrote the mark did not."""
    entry, attempt = mark["entry"], mark["attempt"]
    sid = found[0].sid if found else None
    full = found[0].row.get("sessionId") if found else None
    entry = {**entry, **({"id": sid} if sid else {}), **({"sessionId": full} if full else {})}
    ops.forget_sessions()
    said = (f"adopted session {sid} that an earlier {mark['event']} started and did not record; it was not stopped" if sid
            else f"recorded the {mark['event']} that an earlier run did not: its session has ended and filed its rows")
    with ops.together():
        if mark["event"] == "verify":
            phase = ops.phase_after("verify")
            ops.write({"phase": phase, "sessions": recorded_sessions(task) + [entry]}, unset=("launching",))
        else:
            if task["status"] == "open":
                ops.start_task()
            attempt_edit(task, ops, attempt, entry["name"], entry.get("model"), entry, mark["event"],
                         [k for k in mark.get("keep") or [] if isinstance(k, str)],
                         [*(k for k in mark.get("unset") or [] if isinstance(k, str)), "launching"])
    ops.forget_sessions()
    ops.say(SETTLE_EVENTS[mark["event"]], said, "run.py record", attempt=attempt, session=entry["name"])
    return {**mark, "entry": entry, "sid": sid}


def settle_launch(task, ops: SettleOps):
    """A `launching` mark seen with the task's lock free: the command that wrote it died, because it held the lock until
    its last write. Every command that changes a task, and `record`, calls this once they hold the lock, so that the task
    is in an ordinary state when they go on. Returns None (no mark), "cleared" (no session started) or the mark (its
    launch is now recorded, with `sid` when a session row was found). Refused: the mark stays, because a session may
    still appear or more than one did."""
    raw = (task.get("meta") or {}).get("launching")
    if raw is None:
        return None
    tid, mark = task["id"], launch_mark(raw)
    if mark is None:
        ops.clear_mark()
        ops.say("launch-reset", "cleared a launch mark that cannot be read", "run.py record")
        return "cleared"
    entry, attempt = mark["entry"], mark["attempt"]
    found = likely_sessions(launch_sessions(mark, ops), entry)
    if len(found) > 1:
        raise Refused(f"#{tid}: {len(found)} sessions started in {entry['worktree']} since the launch of attempt {attempt} "
                      f"stopped halfway: {', '.join(s.describe() for s in found)}; only one can be its session: end the "
                      "others with claude stop <id>, then run the command again")
    if not found and not set(entry_rows(entry, ops)) - set(mark.get("seen") or []):
        return _clear_unstarted(task, ops, mark)
    return _record_started(task, ops, mark, found)


def ignored_flags(settled, args, ops: SettleOps):
    """A command whose launch settle_launch has just recorded starts nothing: say which of its flags that leaves unused."""
    entry, attempt = settled["entry"], settled["attempt"]
    unused = [f"--{name} {value}" for name, value, held in (
        ("model", getattr(args, "model", None), entry.get("model")), ("tier", getattr(args, "tier", None), entry.get("tier")),
        ("attempt", getattr(args, "attempt", None), attempt)) if value is not None and value != held]
    if getattr(args, "keyword", None) and not entry["name"].endswith(f"-{args.keyword}"):
        unused.append(f"--keyword {args.keyword}")
    kind = getattr(args, "kind", None)
    if kind and kind != entry.get("round"):
        unused.append(f"the {kind} round")
    unused += [f"--{name}" for name in ("again", "ref", "result") if getattr(args, name, None)]
    if unused:
        ops.say("warn", f"ignored {', '.join(unused)}: this run only records session {entry['name']}, "
                "which the earlier run started", attempt=attempt)


def rerun_of(settled, event, args, ops: SettleOps):
    """True when this command is the rerun of the one that settle_launch has just recorded: it is done."""
    if not (isinstance(settled, dict) and settled["event"] == event):
        return False
    ignored_flags(settled, args, ops)
    return True
