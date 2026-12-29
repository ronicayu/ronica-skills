"""The rules of a task's message thread: what is unanswered, unacked or held, how a message reaches its worker, and the
`answer` and `steer` commands. Everything outside their arguments goes through `ops` (DeliveryOps)."""

import dataclasses
import re
import typing

import mailrows as mail
from decision_rules import card_notes
from host import first_line
from lifecycle import Refused, in_round, newest_entry, recorded_sessions, revision_of, session_model, stored_choice, task_rows, wanted_attempt
from mailrows import mailbox_table

DOORBELL = "rkit: task {tid} attempt {attempt} has message #{row} ({kind}). Run: {inbox}"
DELIVERED = {"carried": "its attempt has ended; the next brief carries it",
             "socket": "posted to its socket; the worker's ack proves delivery",
             "resume": "the session was resumed with the doorbell",
             "pending": "not delivered yet; run.py record tries again",
             "died": "the session could not be resumed; filed DIED"}
RESUME_POLLS = 20  # reads of `claude agents` after a stop, at most, before a resume
RESUME_WAIT = 0.5  # seconds between two of those reads
GONE_CONVERSATION = re.compile(r"(?i)no (such )?(conversation|session)|(conversation|session)\b[^\n]*not found")


@dataclasses.dataclass(frozen=True)
class DeliveryContext:
    """What the message rules read from the config, and the readers of texts that other commands share."""
    pending_minutes: int
    ask_due_minutes: int
    decision_card: str
    custom: str  # the choice word of an answer in the owner's own words
    strip_comments: typing.Callable[[str], str]
    parse_answer: typing.Callable[[str], dict]
    decided_in_rows: typing.Callable[[list], tuple]


class Resumed(typing.NamedTuple):
    """What `claude --bg --resume` did. `sid` is the session id it printed, or None."""
    ok: bool
    stdout: str
    stderr: str
    sid: str | None


class DeliveryOps(typing.Protocol):
    # asks
    def rows(self) -> list: ...
    def refuse_unless_running(self) -> int: ...
    def sessions_of(self, kind, attempt=None) -> list: ...
    def session(self, row, tie): ...
    def worktree(self) -> str: ...
    def has_worktree(self) -> bool: ...
    def has_transcript(self, session) -> bool: ...
    def agent_row(self, sid) -> dict | None: ...
    def read_address(self, attempt) -> dict | None: ...
    def inbox_command(self, attempt) -> str: ...
    def minutes_since(self, stamp) -> float: ...
    def now(self) -> str: ...
    def clock(self) -> float: ...
    def tier_choice(self) -> str: ...
    def tier_model(self, tier) -> dict | None: ...
    def worker_options(self, name, model, effort, attempt) -> list: ...
    def plugin_field(self) -> dict: ...
    def new_row(self, folder, since, exclude) -> str | None: ...
    def retry_next(self, attempt, mode=None, lead="") -> str: ...
    def read_text(self, path) -> str: ...
    def show(self, node) -> dict: ...
    def decision_rows(self, node) -> list: ...

    # acts with a result
    def add_row(self, kind, attempt, by, status, body) -> dict: ...
    def post(self, path, text, token) -> tuple: ...
    def resume(self, session_id, options, prompt, cwd) -> Resumed: ...

    # acts
    def say(self, event, detail, next=None, attempt=None, session=None) -> None: ...
    def write(self, meta=None, unset=None) -> None: ...
    def restore_sessions(self) -> None: ...
    def check_can_deliver(self) -> None: ...
    def ignore_scratch(self) -> None: ...
    def stop_session(self, sid) -> None: ...
    def wait(self, seconds) -> None: ...
    def clear_address(self, attempt) -> None: ...
    def forget_sessions(self) -> None: ...
    def forget_stopped(self, sid) -> None: ...
    def note_resumed(self, attempt) -> None: ...


# ------------------------------------------------------------------ the thread

def durable_ids(task, attempt):
    """The ids of the answer and steer rows that run.py listed for an attempt, from the `mailbox_ids` meta."""
    found = ((task.get("meta") or {}).get("mailbox_ids") or {}).get(str(attempt))
    return {i for i in found if isinstance(i, int)} if isinstance(found, list) else set()


class Thread:
    """The message rows of one attempt of a task, read with the task's `mailbox` meta. An answer or a steer counts only
    when it is by the Manager or the operator and run.py listed its id: a worker can file any row, and `tg` keeps no
    author check."""

    def __init__(self, rows, task, attempt, durable=False):
        self.attempt, self.table = attempt, mailbox_table(task)
        mine = [r for r in rows if r.get("attempt") == attempt]
        # durable: the thread of an earlier attempt. Its `mailbox` entries are pruned at the next launch, so the ids that run.py
        # listed come from `mailbox_ids`, which nothing prunes. A row that run.py never listed (a worker can file any row
        # `--by manager`; tg keeps no author check) is never read as the Manager's, however old the attempt.
        listed = (mail.listed_ids(task.get("meta")) | durable_ids(task, attempt) if durable
                  else mail.listed_ids(task.get("meta")))
        self.asks = [r for r in mine if r["kind"] == mail.ASK]
        self.answers = [r for r in mine if r["kind"] == mail.ANSWER and r.get("author") in mail.SENDERS and r["id"] in listed]
        self.steers = [r for r in mine if r["kind"] == mail.STEER and r.get("author") in mail.SENDERS and r["id"] in listed]
        self.sent = [r for r in mine if r in self.answers or r in self.steers]  # in the order of `tg result ls`
        self.acks = [r for r in mine if r["kind"] == mail.ACK]
        self.open = mail.open_messages(rows, task.get("meta"), attempt, listed)  # what the worker's inbox prints

    def answer_of(self, ask_id):
        """The newest answer to an ask, or None."""
        found = [r for r in self.answers if mail.ref_of(r["body"]) == ask_id]
        return found[-1] if found else None

    def unanswered(self):
        return [a for a in self.asks if self.answer_of(a["id"]) is None]

    def blocking(self):
        """The asks that make the worker wait: a blocking ask stays open until the worker acks its answer (or the answer
        is settled), not merely until an answer row exists. The worker is then not dead and not stuck."""
        open_ids = {r["id"] for r in self.open}
        return [a for a in self.asks if mail.ask_blocking(a["body"])
                and (self.answer_of(a["id"]) is None or self.answer_of(a["id"])["id"] in open_ids)]

    def unacked(self):
        """The answers and steers that no ack settles yet, oldest first."""
        return list(self.open)

    def holds(self):
        """True while the worker waits for a message, or has one it has not acked."""
        return bool(self.blocking() or self.unacked())


def carry_thread(task, ops: DeliveryOps, attempt):
    """An attempt ended (a report, a stop, DIED): mark its open asks and unacked messages carried (meta only).
    The next brief pastes them (carried_text). Nothing is deleted."""
    table = mailbox_table(task)
    th = Thread(ops.rows(), task, attempt)
    changed = False
    for row in th.blocking() + th.unanswered() + th.unacked():
        entry = table.setdefault(str(row["id"]), {"kind": row["kind"], "attempt": attempt})
        if not entry.get("carried"):
            entry["carried"], changed = True, True
    if changed:
        ops.write({"mailbox": table})


# ------------------------------------------------------------------ the sessions of an attempt

def recorded_entry(task, attempt):
    """The newest `sessions` entry that run.py recorded for a task's attempt, or None."""
    return newest_entry(task, "task", attempt)


def rowless_session(task, ops: DeliveryOps, attempt):
    """A Session built from the recorded entry, for an attempt that `claude agents` no longer lists (the job was removed;
    its transcript stays). It reads as stopped: no process, no status. None when nothing with a full session id was
    recorded."""
    entry = recorded_entry(task, attempt)
    if not entry or not entry.get("sessionId"):
        return None
    tid = task["id"]
    row = {"id": entry["id"], "name": entry.get("name") or "", "cwd": ops.worktree(), "sessionId": entry["sessionId"],
           "state": "stopped"}
    s = ops.session(row, (tid, "task", attempt, entry.get("worktree") or f"task-{tid}"))
    s.rowless = True
    return s


def worker_session(task, ops: DeliveryOps, attempt):
    """The session of the attempt that a message goes to: the newest live one, else the newest row (a parked or
    stopped worker is resumed). With no row at all, the recorded session (see rowless_session), else None."""
    found = ops.sessions_of("task", attempt)
    order = [e.get("id") for e in recorded_sessions(task)]  # the newest recorded entry last: after a revision's resume, the end of the chain
    found.sort(key=lambda s: order.index(s.sid) if s.sid in order else -1)
    live = [s for s in found if s.live]
    return (live or found or [rowless_session(task, ops, attempt)])[-1]


def resume_id(task, s):
    """The full session id that --resume needs: the row's sessionId, else the one run.py recorded at the launch."""
    return s.row.get("sessionId") or next((e.get("sessionId") for e in recorded_sessions(task) if e.get("id") == s.sid), None)


def socket_address(ops: DeliveryOps, attempt, s):
    """(path, token, why): where to post a doorbell for session `s`, or why there is no address. The attempt's check-in
    file counts only when its session id equals the row's sessionId and it is not older than the row's start: a wake
    starts a new process with a new socket, and changes the row's start."""
    session_id, started = s.row.get("sessionId"), s.row.get("startedAt")
    if not session_id:
        return None, None, "the agents row has no sessionId"
    addr = ops.read_address(attempt)
    if not addr:
        return None, None, "no check-in file"
    fresh = not isinstance(started, (int, float)) or addr.get("at", 0) >= started / 1000 - 1
    if addr.get("session_id") != session_id or not addr.get("socket") or not fresh:
        return None, None, "the check-in file is stale or for another session"
    return addr["socket"], addr.get("token"), None


def working(s):
    """True while the session's process runs a turn; `waiting` with no waitingFor still works."""
    return bool(s.live and s.row.get("pid") and s.status in ("busy", "waiting") and not s.stuck)


def wait_for_exit(ops: DeliveryOps, s):
    """True once `claude agents` shows the session with no process. Bounded: RESUME_POLLS reads."""
    for number in range(RESUME_POLLS):
        if number:
            ops.wait(RESUME_WAIT)
        row = ops.agent_row(s.sid)
        if row is None or not row.get("pid"):
            return True
    return False


def record_resumed(task, ops: DeliveryOps, kind, attempt, s, new):
    """Record the session id that a revision's resume printed as the next `sessions` entry of the chain (resumed_from the
    old id, the same name), with its full id when `claude agents` lists it. Rows are matched by recorded id only."""
    ops.forget_sessions()
    found = ops.agent_row(new) or {}
    old: dict = next((e for e in recorded_sessions(task) if e.get("id") == s.sid), {})
    entry = {"id": new, "kind": kind, "attempt": attempt, "name": old.get("name") or s.label or s.name, "worktree": s.wtname,
             "model": old.get("model") or session_model(task, s.sid), **ops.plugin_field(),
             **({"sessionId": found["sessionId"]} if found.get("sessionId") else {}),
             "resumed_from": s.sid, "revision": revision_of(task)}
    ops.write({"sessions": recorded_sessions(task) + [entry]})
    ops.forget_sessions()
    return entry


def mark_revision(task, ops: DeliveryOps, sid):
    """A session woken under its own id works in the task's current revision: its `sessions` entry says so, so that a
    report of an earlier revision never ends its turn (turn_ended)."""
    revision = revision_of(task)
    entries = recorded_sessions(task)
    found = [e for e in entries if e.get("id") == sid and (e.get("revision") or 0) != revision]
    if revision and found:
        for e in found:
            e["revision"] = revision
        ops.write({"sessions": entries})
        ops.forget_sessions()


# ------------------------------------------------------------------ delivery

def file_died(task, ops: DeliveryOps, attempt, s, why):
    """A resume that cannot continue the conversation: the worker is gone. File DIED; the open thread is carried."""
    ops.add_row("task", attempt, "manager", "DIED", f"session {s.sid} {s.status}/{s.state}, no result; {why}")
    carry_thread(task, ops, attempt)
    ops.say("died", f"filed DIED ({why})", ops.retry_next(attempt, "died"), attempt=attempt, session=s.sid)


def deliver(task, ctx: DeliveryContext, ops: DeliveryOps, row, interrupt=False, name=None):
    """Hand a message row to its worker. Returns the word for the event line: "socket", "resume", "pending" (record
    tries again), "died" or "carried". The entry's `via` in the `mailbox` meta is the whole delivery state:
    - `pending`: post the doorbell to the socket of the attempt's check-in file (`socket`); with no address or a failed
      post, resume a worker that is not busy (`resume`), and leave the row pending for a busy one.
    - `socket`: a post that the worker did not ack in time. It is not posted again: the worker is resumed, once it is not
      busy.
    `interrupt` posts nothing and resumes at once, also a busy worker. A post that succeeds proves nothing: only the
    worker's ack does. `name` is the session name of a revision's resume (#127)."""
    tid, table = task["id"], mailbox_table(task)
    entry = table.setdefault(str(row["id"]), {"kind": row["kind"], "attempt": row["attempt"], "via": "pending", "filed": ops.now()})
    attempt = entry["attempt"]
    text = DOORBELL.format(tid=tid, attempt=attempt, row=row["id"], kind=row["kind"], inbox=ops.inbox_command(attempt))
    if attempt != wanted_attempt(task) or task_rows(ops.rows(), attempt):
        # the message's own attempt has ended: it is carried, and never rung into a later attempt's session
        entry["carried"] = True
        ops.write({"mailbox": table})
        return "carried"
    s = worker_session(task, ops, attempt)
    if s is None:
        ops.say("deliver-fallback", f"#{row['id']}: no session row for attempt {attempt}; record tries again", attempt=attempt)
        return "pending"
    if s.state == "failed":  # a failed session is never resumed: record ends the attempt
        ops.say("deliver-fallback", f"#{row['id']}: session {s.sid} failed; record ends the attempt",
                f"run.py launch {tid}, or run.py abandon {tid}", attempt=attempt, session=s.sid)
        return "pending"
    if s.live and s.waiting:
        # the worker waits on a permission prompt: a post would not reach it, and a stop or resume would lose the prompt. The
        # row stays pending; record stops a stuck worker once and files BLOCKED.
        ops.say("deliver-fallback", f"#{row['id']}: the worker waits on a permission prompt "
                f"({s.waiting}); no doorbell, no stop and no resume until it is answered", f"claude attach {s.sid}",
                attempt=attempt, session=s.sid)
        return "pending"

    alive, busy = bool(s.row.get("pid")), working(s)
    posted, why = entry.get("via") == "socket", None
    if not posted and not interrupt and s.live and alive:
        path, token, why = socket_address(ops, attempt, s)
        if path:
            ok, why = ops.post(path, text, token)
            if ok:
                return settle(ops, table, entry, "socket")
        why = f"the socket post did not work ({why})"
    if busy and not interrupt:
        if why:
            ops.say("deliver-fallback", f"#{row['id']}: {why}; the worker is busy, so record tries again",
                    attempt=attempt, session=s.sid)
        return "pending"
    if posted:
        why = f"no ack {ctx.pending_minutes} minutes after the socket post"
    if why:
        ops.say("deliver-fallback", f"#{row['id']}: {why}; resuming the session", attempt=attempt, session=s.sid)
    word = resume_with(task, ops, entry, row, s, text, name)
    return settle(ops, table, entry, word) if word == "resume" else word


def settle(ops: DeliveryOps, table, entry, via):
    """Record in `table`, the `mailbox` meta, how the message of `entry` was delivered."""
    entry.update(via=via, at=ops.now())
    if via == "resume":  # a woken worker's inbox prints every open row, so one resume delivers them all
        for other in table.values():
            if other.get("attempt") == entry["attempt"] and other.get("via") in ("pending", "socket") and not other.get("seen"):
                other.update(via=via, at=entry["at"])
    ops.write({"mailbox": table})
    return via


def resume_options(task, ops: DeliveryOps, s, name=None):
    """The options that a worker's resume passes: those of its launch, under `name` or its own name."""
    entry = recorded_entry(task, wanted_attempt(task)) or {}
    tier = (stored_choice(task) or {}).get("tier") or ops.tier_choice()  # a --tier at launch survives
    chosen = ops.tier_model(tier)
    model = entry.get("model") or (chosen or {}).get("model") or "sonnet"
    effort = chosen.get("effort") if chosen and chosen.get("model") == model else None
    attempt = entry.get("attempt") or wanted_attempt(task)
    return ops.worker_options(name or entry.get("name") or s.name or f"task-{task['id']}", model, effort, attempt)


def resume_with(task, ops: DeliveryOps, entry, row, s, text, name=None):
    """Stop the session when its process still runs, then `claude --bg --resume` it in its worktree with the doorbell
    as the prompt: "resume", "pending" or "died". DIED is filed only when the conversation cannot be resumed (its
    transcript is gone, or the CLI says the session or conversation is not found): any other failure, an account out of
    credit for one, leaves the entry's `via` as it is, and record tries again."""
    tid, attempt = task["id"], entry["attempt"]
    session_id = resume_id(task, s)
    wt = ops.worktree()
    if not session_id:
        ops.say("deliver-fallback", f"#{row['id']}: no full session id on file to resume; record tries again",
                attempt=attempt, session=s.sid)
        return "pending"
    try:
        ops.ignore_scratch()  # before the stop: a refusal leaves the process as it is
    except Refused as exc:
        ops.say("deliver-fallback", f"#{row['id']}: {exc}; record tries again", attempt=attempt, session=s.sid)
        return "pending"
    if s.row.get("pid"):
        ops.stop_session(s.sid)
        if not wait_for_exit(ops, s):
            ops.say("deliver-fallback", f"#{row['id']}: the process (pid {s.row.get('pid')}) did not "
                    "exit after claude stop; record tries again", f"run.py stop {tid}", attempt=attempt, session=s.sid)
            return "pending"
    if not ops.has_transcript(s):  # after the stop: DIED is never filed over a live process
        file_died(task, ops, attempt, s, "the conversation cannot be resumed: its transcript is gone")
        return "died"
    if not ops.has_worktree():  # a resume outside the worktree would run the worker in the main checkout
        file_died(task, ops, attempt, s, "the conversation cannot be resumed: its worktree is gone")
        return "died"
    ops.clear_address(attempt)  # its socket is the old process's: the resume's SessionStart writes a new one
    options = resume_options(task, ops, s, name)
    called = ops.clock()
    out = ops.resume(session_id, options, text, wt)
    ops.forget_sessions()
    if not out.ok:
        said = first_line(out.stderr.strip() or out.stdout.strip())
        if GONE_CONVERSATION.search(out.stderr + "\n" + out.stdout):  # only a conversation that cannot be resumed is dead
            file_died(task, ops, attempt, s, f"claude --resume failed: {said}")
            return "died"
        ops.say("deliver-fallback", f"#{row['id']}: claude --resume failed ({said}); record tries again",
                attempt=attempt, session=s.sid)
        return "pending"
    new = out.sid or ops.new_row(wt, called, {s.sid})
    if new and new != s.sid:  # a copy of the conversation, the usual case: the next entry of the chain
        record_resumed(task, ops, "task", attempt, s, new)
        if s.live and not s.row.get("pid"):  # the CLI can start a row with no process again: end it, so one session stays
            ops.stop_session(s.sid)
            ops.forget_sessions()
    else:  # the job was gone, so the conversation goes on under its own id
        if getattr(s, "rowless", False) and ops.agent_row(s.sid) is None:
            ops.say("deliver-fallback", f"#{row['id']}: resumed {s.sid}, but claude agents does not list it yet",
                    attempt=attempt, session=s.sid)
        ops.forget_stopped(s.sid)
        mark_revision(task, ops, s.sid)
    ops.note_resumed(attempt)
    return "resume"


# ------------------------------------------------------------------ record's part

def ask_events(task, ctx: DeliveryContext, ops: DeliveryOps, attempt, th, table):
    """The events of the asks with no answer. True when `table`, the `mailbox` meta, changed and is not yet written."""
    tid = task["id"]
    dirty = False
    for ask in th.unanswered():
        entry = table.get(str(ask["id"]))
        if (entry or {}).get("carried"):
            continue
        question, blocking = mail.ask_question(ask["body"]), mail.ask_blocking(ask["body"])
        if not (entry or {}).get("seen"):
            table[str(ask["id"])] = {"kind": mail.ASK, "attempt": attempt, "seen": True}
            dirty = True
            ops.say("asked", f"#{ask['id']} by {ask.get('author')}: {question}"
                    + ("" if blocking else " (does not block; the worker goes on with its Default)"),
                    f"run.py answer {tid} --ask {ask['id']} --file <answer.md>; or, when only the operator can answer, "
                    f'run.py add "<question>" --type decision --meta decider=operator --meta ask={ask["id"]} {ctx.decision_card} '
                    f"--blocks {tid}, then run.py answer {tid} --ask {ask['id']} --decision <id>", attempt=attempt)
        elif blocking:
            ops.say("asking", f"#{ask['id']} waits for an answer: {question}", attempt=attempt)
        if ops.minutes_since(ask.get("at")) >= ctx.ask_due_minutes:
            ops.say("ask-due", f"#{ask['id']} has had no answer for {ctx.ask_due_minutes} minutes",
                    f"run.py answer {tid} --ask {ask['id']} --default (the worker's Default: "
                    f"{mail.field_line(ask['body'], 'Default')})", attempt=attempt)
    return dirty


def ack_seen(ctx: DeliveryContext, ops: DeliveryOps, attempt, th, row, entry):
    """The event of a message that an ack settled. True when the entry changed."""
    if entry.get("seen"):
        return False
    word = "answer" if row["kind"] == mail.ANSWER else "steer"
    acks = [a for a in th.acks if mail.ref_of(a.get("body")) == row["id"]]
    entry["seen"] = True
    if acks:
        ops.say(f"{word}-seen", f"#{row['id']} acked by {acks[-1].get('author')} (via {entry.get('via')}): "
                f"{mail.ack_action(acks[-1]['body'])}", attempt=attempt)
    return True


def retry_delivery(task, ctx: DeliveryContext, ops: DeliveryOps, attempt, row, entry):
    """Deliver a waiting message again, and say when it stays undelivered too long. True when the delivery ended the
    attempt: its DIED row is filed."""
    tid = task["id"]
    if deliver(task, ctx, ops, row) == "died":
        return True
    entry = mailbox_table(task).get(str(row["id"])) or entry
    since = entry.get("filed" if entry.get("via") == "pending" else "at")
    if entry.get("via") in ("pending", "socket") and not entry.get("carried") and ops.minutes_since(since) >= ctx.pending_minutes:
        state = "is not delivered after" if entry["via"] == "pending" else "was posted and has no ack after"
        s = worker_session(task, ops, attempt)
        ops.say("steer-pending", f"#{row['id']} ({row['kind']}) {state} {ctx.pending_minutes} minutes",
                f"run.py steer {tid} --file <same text> --interrupt, to stop and resume the worker" if s and working(s)
                else f"run.py stop {tid} and look at the session; the message stays in the thread", attempt=attempt)
    return False


def mailbox_events(task, ctx: DeliveryContext, ops: DeliveryOps, attempt, th, deliver_ok=True):
    """The part of `record` for a live attempt's thread: the asks, the due ones, the acks, and the retries of
    deliveries. A retry may stop or resume a session, so the caller reads the session rows again. True when a retry ended
    the attempt: its DIED row is filed."""
    tid, table = task["id"], mailbox_table(task)
    dirty = ask_events(task, ctx, ops, attempt, th, table)
    for row in th.sent:
        entry = table.get(str(row["id"]))
        if entry is None or entry.get("carried"):
            continue
        if row["id"] not in {r["id"] for r in th.open}:  # acked, or settled by a newer answer that was acked
            dirty = ack_seen(ctx, ops, attempt, th, row, entry) or dirty
            continue
        late = ops.minutes_since(entry.get("at")) >= ctx.pending_minutes
        if entry.get("via") == "resume" and late:
            ops.say("steer-pending", f"#{row['id']} ({row['kind']}) has no ack {ctx.pending_minutes} "
                    "minutes after the resume; it is not delivered again",
                    f"run.py stop {tid} and look at the session; the message stays in the thread", attempt=attempt)
        elif deliver_ok and (entry.get("via") == "pending" or (entry.get("via") == "socket" and late)):
            if dirty:
                ops.write({"mailbox": table})
                dirty = False
            ops.check_can_deliver()  # a delivery changes the worker's session: only `record` makes it
            if retry_delivery(task, ctx, ops, attempt, row, entry):
                return True
            table = mailbox_table(task)
    if dirty:
        ops.write({"mailbox": table})
    return False


# ------------------------------------------------------------------ answer and steer

def unlisted_message(rows, task, attempt, kind, by, body):
    """The row that an earlier run of the same command filed and crashed before it listed: a row of `kind` by `by` in the
    attempt, with this body, that the `mailbox` meta does not list. Only an exact body counts, so a row that a worker filed
    `--by manager` is adopted only when it says what the Manager is about to say."""
    listed = mail.listed_ids(task.get("meta"))
    ask = mail.ref_of(body)
    newest = max((r["id"] for r in rows if r["kind"] == kind and r["id"] in listed and mail.ref_of(r.get("body")) == ask), default=0)
    found = [r for r in rows if r["kind"] == kind and r.get("attempt") == attempt and r.get("author") == by
             and r["id"] not in listed and r["id"] > newest and (r.get("body") or "").strip() == body.strip()]
    return found[-1] if found else None


def file_message(task, ops: DeliveryOps, attempt, kind, by, status, body, rows=None):
    """File an answer or a steer row and list it in the task's `mailbox` meta: the worker acts only on listed ids. With the
    task's `rows`, an answer that an earlier run filed and did not list is listed and delivered instead of filed again."""
    row = unlisted_message(rows, task, attempt, kind, by, body) if rows is not None and kind == mail.ANSWER else None
    row = row or ops.add_row(kind, attempt, by, status, body)
    table = mailbox_table(task)
    table[str(row["id"])] = {"kind": kind, "attempt": attempt, "via": "pending", "filed": ops.now(), "at": ops.now()}
    ids = {k: list(v) for k, v in ((task.get("meta") or {}).get("mailbox_ids") or {}).items()}
    ids.setdefault(str(attempt), []).append(row["id"])  # kept after the prune: later briefs read the thread from these
    ops.write({"mailbox": table, "mailbox_ids": ids})
    return row


def asked_row(task, args, rows, th, attempt):
    """The ask that `answer` answers, refused when it takes no answer."""
    tid = task["id"]
    if args.ask is not None:
        ask = next((r for r in rows if r["id"] == args.ask and r["kind"] == mail.ASK), None)
        if ask is None:
            raise Refused(f"#{tid} has no ask #{args.ask}; run.py inbox {tid} lists them")
    else:
        found = th.unanswered()
        if not found:
            raise Refused(f"#{tid} attempt {attempt} has no open ask; run.py inbox {tid} shows its thread")
        ask = found[-1]
    if ask.get("attempt") != attempt:
        raise Refused(f"ask #{ask['id']} is of attempt {ask.get('attempt')}; #{tid} is on attempt {attempt}, so that "
                      "worker is gone. Its thread is pasted into the next brief; put the answer in the task notes "
                      f"(tg edit {tid} --notes ...) if it still matters")
    if task_rows(rows, attempt):  # a report, a stop or a DIED row is filed: the attempt has ended
        raise Refused(f"#{tid} attempt {attempt} has ended; write the text in the task notes (tg edit {tid} --notes ...) "
                      "so the next brief carries it")
    earlier = th.answer_of(ask["id"])
    if earlier and not args.supersede:
        raise Refused(f"ask #{ask['id']} is already answered by #{earlier['id']}; --supersede files a new answer")
    return ask


def decision_answer_text(ctx: DeliveryContext, ops: DeliveryOps, node):
    """The answer that `answer --decision` pastes, from the decision's rows: the chosen option with its label and note; for
    a custom answer, the owner's text and then the Manager's plan. "" when the decision has no answer row (it was answered
    in its notes, as before)."""
    winner, _, replanned = ctx.decided_in_rows(ops.decision_rows(node["id"]))
    if winner is None:
        return ""
    f = ctx.parse_answer(winner.get("body"))
    if f["choice"] == ctx.custom:
        plan = ctx.parse_answer(replanned.get("body"))["plan"] if replanned else None
        return f["custom"] + (f"\n\nPlan: {plan}" if plan else "")
    return f"{f['choice']}" + (f": {f['label']}" if f["label"] else "") + (f"\n{f['note']}" if f["note"] else "")


def decision_source(ctx: DeliveryContext, ops: DeliveryOps, did, ask):
    """(text, source) of `answer --decision`."""
    node = ops.show(did)
    if node["type"] != "decision":
        raise Refused(f"#{did} is not a decision")
    # The winning row is the answer: meta and status lag it until step 6 of `decide` has run (or been repaired).
    winner, _, replanned = ctx.decided_in_rows(ops.decision_rows(node["id"]))
    if winner is not None and ctx.parse_answer(winner.get("body"))["choice"] == ctx.custom and replanned is None:
        raise Refused(f"decision #{did} was answered in the owner's own words and waits for your re-plan: "
                      f"run.py decide {did} --replanned --note-file <plan>, then answer the worker")
    if winner is None and node["status"] != "done":
        raise Refused(f"#{did} is not a decision that is done; answer it first (run.py decide {did} --choice <key>)")
    if str((node.get("meta") or {}).get("ask")) != str(ask["id"]):
        raise Refused(f"decision #{did} was not made for ask #{ask['id']}: it needs --meta ask={ask['id']}")
    notes = ctx.strip_comments(node.get("notes") or "").strip()
    text = decision_answer_text(ctx, ops, node) or notes.removeprefix(card_notes(node.get("meta") or {})).strip()
    if not text:
        raise Refused(f"decision #{did} has no notes; the answer goes in them")
    return text, f"decision #{did}"


BRANCH = r"\b(?:branch|main|master|develop|origin|upstream|target|pull request|PR|MR)\b"
OWN_COMMIT = "a worker adds a commit on top and rewrites none"
NOT_THE_WORKER = (  # what agents/worker.md forbids: the words that ask for it, and who does it instead
    ("merge", re.compile(rf"(?i)\bgit (?:merge|pull|cherry-pick)\b|\bmerge\b[^.;\n]{{0,40}}?{BRANCH}"), "run.py round {tid} rebase, after its report"),
    ("rebase", re.compile(r"(?i)\brebase\b"), "run.py round {tid} rebase, after its report"),
    ("push", re.compile(rf"(?i)\b(?:git|force)[- ]push\b|\bpush\b[^.;\n]{{0,30}}?(?:{BRANCH}|\bcommits?\b|\bremote\b)"),
     "run.py, which pushes the branch itself"),
    ("amend", re.compile(r"(?i)--amend\b|\bamend\b[^.;\n]{0,30}?\bcommits?\b"), OWN_COMMIT),
    ("squash", re.compile(r"(?i)\bsquash\b[^.;\n]{0,30}?\b(?:commits?|branch|history)\b"), OWN_COMMIT),
    ("reset", re.compile(r"(?i)\bgit reset\b|\breset --(?:hard|soft|mixed)\b"), OWN_COMMIT),
)
MENTIONED = re.compile(  # the words before a step in its clause that make it no request: denied, a time, a noun, somebody else's work
    r"(?i)\b(?:not|never|without|instead of|no need to|I|Manager|pr-manager)\b|n['\u2019]t\b"
    r"|\b(?:after|until|once|before|while|since)\s+(?:\w+\s+){0,3}$|\b(?:a|the|this|that|last|next)\s+$")


def refuse_forbidden_step(task, text, anyway):
    """Refuse a text of the Manager that asks a worker for a step that agents/worker.md forbids: the worker would stop and ask. The
    words decide, so `--anyway` sends a text that only mentions the step. A rebase round has the merge and the rebase as its work."""
    if anyway:
        return
    own = ("merge", "rebase") if in_round(task) and (task.get("meta") or {}).get("round") == "rebase" else ()
    for step, words, instead in NOT_THE_WORKER:
        for hit in words.finditer(text) if step not in own else ():
            before = re.split(r"[.;:\n]", text[:hit.start()])[-1]
            if not MENTIONED.search(before):
                raise Refused(f"the text asks the worker to {step} (\"{hit.group(0)}\"), which its rules forbid, so it would stop and ask. "
                              f"Instead: {instead.format(tid=task['id'])}. Pass --anyway when the text only mentions the step")


def answer(task, ctx: DeliveryContext, ops: DeliveryOps, args):
    ops.restore_sessions()
    attempt = ops.refuse_unless_running()
    rows = ops.rows()
    th = Thread(rows, task, attempt)
    ask = asked_row(task, args, rows, th, attempt)
    if args.default:
        text, source = mail.field_text(ask["body"], "Default"), "default"
    elif args.decision is not None:
        text, source = decision_source(ctx, ops, args.decision, ask)
    else:
        text, source = ops.read_text(args.file), args.by
        refuse_forbidden_step(task, text, args.anyway)
    row = file_message(task, ops, attempt, mail.ANSWER, args.by, "ANSWERED",
                       f"Re: #{ask['id']}\nAnswer: {text}\nSource: {source}\n", rows=rows)
    word = deliver(task, ctx, ops, row)
    ops.say("answered", f"#{row['id']} answers ask #{ask['id']} ({source}); {DELIVERED[word]}",
            None if word == "died" else "run.py record shows answer-seen when the worker acks", attempt=attempt)


def refuse_finding_steer(tid, kind):
    if kind == "finding":
        raise Refused(f"a finding steer comes only from run.py revise {tid}, which relays a verifier's blocking lines")


def steer(task, ctx: DeliveryContext, ops: DeliveryOps, args):
    tid = task["id"]
    ops.restore_sessions()
    attempt = ops.refuse_unless_running()
    rows = ops.rows()
    s = worker_session(task, ops, attempt)
    th = Thread(rows, task, attempt)
    verifiers = [v for v in ops.sessions_of("verify") if v.live]
    if verifiers and not (s and s.live):
        raise Refused(f"#{tid} has a verifier session {verifiers[0].describe()}; a verifier is read only and takes no "
                      f"steer. Stop it with run.py record, or start another with run.py verify {tid} --again")
    gone = (f"#{tid} has no live worker in attempt {attempt}; write it in the task notes for the next brief "
            f"(tg edit {tid} --notes ...)")
    if task_rows(rows, attempt):  # a report is filed: the attempt is over, whatever the process shows
        raise Refused(gone)
    if s is None or (not s.live and not th.holds()):  # a waiting or parked worker (an open ask) still takes a steer
        raise Refused(gone)
    text = ops.read_text(args.file)
    refuse_forbidden_step(task, text, args.anyway)
    row = file_message(task, ops, attempt, mail.STEER, args.by, "SENT", f"Steer: {text}\nKind: {args.kind}\n")
    word = deliver(task, ctx, ops, row, interrupt=args.interrupt)
    ops.say("steered", f"#{row['id']} {args.kind} by {args.by}; {DELIVERED[word]}",
            None if word == "died" else "run.py record shows steer-seen when the worker acks", attempt=attempt)
