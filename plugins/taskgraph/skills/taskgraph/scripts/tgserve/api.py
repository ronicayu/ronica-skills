"""The JSON API of `tg serve` (spec 4.4 and 10.4): payload builders, identity checks and the answer flow."""
from __future__ import annotations

import hmac
import json
import os
import queue
import re
import sqlite3
import stat
import sys
import tempfile
import threading
from concurrent.futures import Future
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Any

from tgserve.providers import ProviderError, ProviderRunner, load_registrations, run_handler

MAX_BODY = 16 * 1024
MAX_CUSTOM = 4000
MAX_BLOCKS = 20
HISTORY_DAYS = 30
KEY_RE = re.compile(r"[A-Za-z0-9_-]{1,32}")
FIELD_RE = re.compile(r"^(Choice|Label|Note|Via|At|Custom|Plan):[ \t]?(.*)$")
CJK_RE = re.compile(r"[぀-ヿ㐀-鿿]")
PYTHON_HINT = "Answering needs Python 3.11 or later (tomllib reads ~/.taskgraph/serve.toml); this tg serve runs on Python {version}. Run: run.py decide {id} --choice <key>"
LEGACY_HINT = "This decision has a free-text default from before the card fields. Answer it in the Manager session, or run: run.py decide {id} --choice <key>"
APPROVE = "approve"  # the one implicit option of an approval decision, as run.py has it
GATE_HINT = "answer through page-gate, or run: run.py decide {id} --choice <key>"
EXIT_STATES = {3: ("already_decided", 409), 4: ("closed", 410), 5: ("defaulted", 409)}
LIVE_TYPES = ("task", "issue")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value) -> datetime | None:
    # A time without an offset is local time, as the decision fields are written by the owner's Manager.
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.astimezone()


class StoreThread:
    """Owns the one store connection. A SQLite connection stays on its thread, and data_version only moves on a long-lived one."""

    def __init__(self, store):
        self.store = store
        self.jobs: queue.Queue = queue.Queue()
        self.ready = threading.Event()
        self.failure: Exception | None = None
        threading.Thread(target=self.loop, daemon=True).start()
        self.ready.wait()
        if self.failure:
            raise self.failure

    def loop(self):
        try:
            conn = self.store.connect(mode="read")
        except Exception as e:
            self.failure = e
            self.ready.set()
            return
        self.ready.set()
        while True:
            fn, future = self.jobs.get()
            try:
                future.set_result(fn(conn))
            except Exception as e:
                future.set_exception(e)

    def call(self, fn):
        future: Future = Future()
        self.jobs.put((fn, future))
        return future.result()


def python_version() -> tuple:
    """The running Python, as (major, minor). TASKGRAPH_TEST_PYTHON ("3.10") stands in for it in tests only."""
    fake = os.environ.get("TASKGRAPH_TEST_PYTHON", "")
    if re.fullmatch(r"[0-9]+\.[0-9]+", fake):
        return tuple(int(x) for x in fake.split("."))
    return sys.version_info[:2]


def python_ok() -> bool:
    return python_version() >= (3, 11)


def one_header(headers, name) -> tuple[str | None, bool]:
    """(the value, whether the header was sent more than once). A request with two of an identity header has no identity."""
    values = headers.get_all(name) if hasattr(headers, "get_all") else [headers.get(name)]
    values = [v for v in values or [] if v is not None]
    return (values[0] if len(values) == 1 else None), len(values) > 1


class Gate:
    """The identity that page-gate proves, and the owner's settings in ~/.taskgraph (spec 8.1)."""

    def __init__(self, home=None):
        self.home = Path(home) if home else None

    def folder(self) -> Path:
        return (self.home or Path.home()) / ".taskgraph"

    def proof_loose(self) -> bool:
        """True when ~/.taskgraph/gate-proof can be read by a group or by others: the secret is no proof then."""
        try:
            return bool(stat.S_IMODE((self.folder() / "gate-proof").stat().st_mode) & 0o077)
        except OSError:
            return False

    def fault(self, headers) -> tuple[str, str] | None:
        """(code, message) when the identity cannot be trusted, whatever the headers say, else None."""
        if any(one_header(headers, name)[1] for name in ("X-Page-Gate-Login", "X-Page-Gate-Proof")):
            return "identity", "Send exactly one X-Page-Gate-Login and one X-Page-Gate-Proof header."
        if self.proof_loose():
            return "proof_mode", "~/.taskgraph/gate-proof can be read by other users. Run: chmod 600 ~/.taskgraph/gate-proof"
        return None

    def secret(self) -> str | None:
        if self.proof_loose():
            return None
        try:
            return (self.folder() / "gate-proof").read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    def settings(self) -> tuple[str | None, dict]:
        try:
            import tomllib  # only here: tg runs on Python 3.9 and 3.10 too, and answers stay off there

            data = tomllib.loads((self.folder() / "serve.toml").read_text(encoding="utf-8"))
        except (ImportError, OSError, ValueError):
            return None, {}
        serve, deciders = data.get("serve"), data.get("deciders")
        origin = serve.get("origin") if isinstance(serve, dict) else None
        table = {k: [x for x in v if isinstance(x, str)] for k, v in deciders.items() if isinstance(v, list)} if isinstance(deciders, dict) else {}
        return origin if isinstance(origin, str) and origin else None, table

    def login(self, headers) -> str | None:
        secret, login, proof = self.secret(), one_header(headers, "X-Page-Gate-Login")[0], one_header(headers, "X-Page-Gate-Proof")[0]
        if not (secret and login and proof) or not hmac.compare_digest(proof.encode(), secret.encode()):
            return None
        return login.strip() or None

    def allowed(self, login, decider) -> bool:
        return bool(login and decider and login in self.settings()[1].get(decider, []))


def as_value(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def is_approval(meta) -> bool:
    return bool(meta.get("approval_state"))


def options_of(meta) -> list[dict]:
    found, seen = [], set()
    raw = as_value(meta.get("options"))
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("key"), str) or not KEY_RE.fullmatch(item["key"]) or item["key"] in seen:
            continue
        seen.add(item["key"])
        found.append({"key": item["key"], "label": str(item.get("label") or item["key"]), "detail": str(item.get("detail") or "")})
    if not found and is_approval(meta):  # run.py decision_options adds the same one
        found = [{"key": APPROVE, "label": "Approve", "detail": ""}]
    return found


def is_legacy(meta, options) -> bool:
    """A decision made before the card fields: no options and no due_at, with a free-text default that only the Manager can read."""
    default = as_value(meta.get("default"))
    return not options and not meta.get("due_at") and isinstance(default, str) and default.strip() not in ("", "hold") and not is_approval(meta)


def evidence_of(meta) -> list[dict]:
    raw = as_value(meta.get("evidence"))
    return [{"label": str(e.get("label") or e["ref"]), "ref": e["ref"]} for e in (raw if isinstance(raw, list) else []) if isinstance(e, dict) and isinstance(e.get("ref"), str)]


def due_of(task) -> datetime | None:
    given = parse_time(task["meta"].get("due_at"))
    if given:
        return given
    day = task.get("due")  # the decide_by date: the end of that day, local time
    if not day:
        return None
    return datetime.combine(date.fromisoformat(day), dtime(23, 59, 59)).astimezone()


def urgency_of(due: datetime | None, now: datetime) -> str:
    if due is None:
        return "none"
    return "overdue" if due <= now else "soon" if due - now <= timedelta(hours=24) else "later"


def parse_body(body: str) -> dict:
    """Read the fields of a decision row. A field starts at column 0; the lines under it, which the writer indents, belong to it."""
    fields: dict[str, list[str]] = {}
    current = None
    for line in (body or "").splitlines():
        m = FIELD_RE.match(line)
        if m:
            current = m[1]
            fields[current] = [m[2]]
        elif current is not None:
            fields[current].append(line)
    out = {}
    for key, lines in fields.items():
        text = "\n".join(lines[:1] + [l[4:] if l.startswith("    ") else l[2:] if l.startswith("  ") else l for l in lines[1:]])
        out[key.lower()] = text.strip("\n")
    return out


def row_info(row, options) -> dict:
    fields = parse_body(row["body"])
    choice = fields.get("choice") or (row["summary"].split(":", 1)[0].strip() if row["summary"] else None)
    custom = (fields.get("custom") or None) if choice == "custom" else None
    label = next((o["label"] for o in options if o["key"] == choice), None) or fields.get("label") or None
    via = "default" if row["status"] == "DEFAULTED" else fields.get("via") or None
    return {"choice": choice, "label": label, "custom": custom, "note": fields.get("note") or None, "via": via,
            "at": fields.get("at") or row["at"], "row": row["id"], "by": row["author"], "status": row["status"]}


def winner_row(rows):
    return next((r for r in rows if r["status"] in ("DECIDED", "DEFAULTED")), None)


def dependents_of(tasks) -> dict:
    out: dict = {}
    for t in tasks.values():
        for d in t["waits_for"]:
            out.setdefault(d, []).append(t["id"])
    return out


def blocked_by(tasks, dependents, root) -> list[dict]:
    seen, order, queue_ = {root}, [], [root]
    while queue_:
        for i in dependents.get(queue_.pop(0), []):
            if i not in seen:
                seen.add(i)
                queue_.append(i)
                if tasks[i]["status"] not in ("done", "dropped"):
                    order.append(i)
    return [{"id": i, "title": tasks[i]["title"]} for i in order]


def lang_of(task) -> str:
    given = task["meta"].get("lang")
    return given if isinstance(given, str) and given else "zh-CN" if CJK_RE.search(task["title"]) else "en"


def sort_key(card):
    due = parse_time(card["due_at"])
    return (due is None, due.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0) if due else datetime.min.replace(tzinfo=timezone.utc), -card["blocks_open"], due or datetime.min.replace(tzinfo=timezone.utc), card["id"])


class Api:
    def __init__(self, db: StoreThread, load, result_rows, default_project: str, db_path: str, csrf: str, runner=None, gate=None):
        self.db, self.load, self.result_rows = db, load, result_rows
        self.default_project, self.db_path, self.csrf = default_project, db_path, csrf
        self.runner = runner or ProviderRunner()
        self.gate = gate or Gate()

    def snapshot(self):
        def read(conn):
            tasks = self.load(conn)
            rows: dict[int, list] = {}
            for r in self.result_rows(conn, "WHERE r.kind = ?", ("decision",)):
                rows.setdefault(r["task_id"], []).append(r)
            try:
                seen = dict(conn.execute("SELECT task_id, MAX(at) FROM events WHERE field = 'meta.decided_seen' GROUP BY task_id").fetchall())
            except sqlite3.Error:
                seen = {}
            return tasks, rows, seen

        return self.db.call(read)

    def access(self, login, handler: bool, decider, legacy: bool = False) -> str | None:
        if not python_ok():
            return "python"
        if legacy:
            return "legacy"
        if not handler:
            return "no_handler"
        if not login:
            return "no_identity"
        return None if self.gate.allowed(login, decider) else "not_allowed"

    def decisions(self, project: str, headers) -> dict:
        tasks, rows, seen = self.snapshot()
        now = utc_now()
        regs = load_registrations()
        reg = regs.get(project)
        handler = bool(reg and reg.decide)
        login = self.gate.login(headers)
        dependents = dependents_of(tasks)
        mine = [t for t in tasks.values() if t["project"] == project and t["type"] == "decision"]
        opened, replan, history = [], [], []
        for t in mine:
            options = options_of(t["meta"])
            won = winner_row(rows.get(t["id"], []))
            blocks = blocked_by(tasks, dependents, t["id"])
            if won:
                info = row_info(won, options)
                extra = [r for r in rows[t["id"]] if r["status"] in ("OVERRIDE", "REPLANNED")]
                replanned = next((r for r in extra if r["status"] == "REPLANNED"), None)
                override = next((row_info(r, options) for r in extra if r["status"] == "OVERRIDE"), None)
                waiting = bool(t["meta"].get("needs_replan")) and t["status"] not in ("done", "dropped") and not replanned
                at = parse_time(info["at"])
                if waiting:
                    replan.append({"id": t["id"], "title": t["title"], "custom": info["custom"], "answered_at": info["at"], "blocks_open": len(blocks)})
                if at and now - at.astimezone(timezone.utc) > timedelta(days=HISTORY_DAYS) and not waiting:
                    continue
                outcome = "overridden" if override else "defaulted" if info["status"] == "DEFAULTED" else "custom" if info["choice"] == "custom" else "answered"
                seen_row = t["meta"].get("decided_seen")
                history.append({
                    "id": t["id"], "title": t["title"], "lang": lang_of(t), "outcome": outcome, "choice": info["choice"], "label": info["label"],
                    "custom": info["custom"], "note": info["note"], "by_you": bool(login) and info["by"] == "operator", "via": info["via"],
                    "at": info["at"], "delivery": t["meta"].get("decided_delivery"),
                    "picked_up_at": seen.get(t["id"]) if isinstance(seen_row, int) and seen_row >= won["id"] else None,
                    "replanned_at": replanned["at"] if replanned else None, "needs_replan": waiting,
                    "override": {k: override[k] for k in ("choice", "label", "custom", "at")} if override else None,
                    "blocks": blocks if waiting else [],
                })
            elif t["status"] not in ("done", "dropped") and t["meta"].get("approval_state") != "pending":
                due = due_of(t)
                reason = self.access(login, handler, t["meta"].get("decider"), is_legacy(t["meta"], options))
                asked = as_value(t["meta"].get("asked_by"))
                if isinstance(asked, dict) and "at" not in asked:
                    asked = dict(asked, at=t["created_at"])
                opened.append({
                    "id": t["id"], "title": t["title"], "lang": lang_of(t), "state": "open", "options": options,
                    "recommended": t["meta"].get("recommended"), "default": t["meta"].get("default"), "long_term": t["meta"].get("long_term"),
                    "due_at": due.isoformat() if due else None, "urgency": urgency_of(due, now),
                    "blocks": blocks[:MAX_BLOCKS], "blocks_open": len(blocks), "asked_by": asked if isinstance(asked, dict) else None,
                    "context": t["meta"].get("context") if isinstance(t["meta"].get("context"), str) else None,
                    "evidence": evidence_of(t["meta"]), "decider": t["meta"].get("decider"), "approval": is_approval(t["meta"]),
                    "answerable": reason is None, "read_only": reason,
                })
        opened.sort(key=sort_key)
        history.sort(key=lambda h: h["at"] or "", reverse=True)
        ok = any(c["answerable"] for c in opened) if opened else bool(python_ok() and handler and login and self.gate.allowed(login, "operator"))
        top = (None if ok else "python" if not python_ok() else "legacy" if opened and all(c["read_only"] == "legacy" for c in opened)
               else "no_handler" if not handler else "no_identity" if not login else "not_allowed")
        return {"project": project, "at": iso(now), "answerable": ok, "read_only": top, "manager": self.runner.manager_of(project),
                "open": opened, "needs_replan": replan, "history": history}

    def live(self, project: str, task_id: int | None) -> dict:
        tasks, _, _ = self.snapshot()
        mine = [t for t in tasks.values() if t["project"] == project and (t["id"] == task_id if task_id is not None else t["status"] == "in_progress" and t["type"] in LIVE_TYPES)]
        out: dict[str, Any] = {"project": project, "at": iso(utc_now()), "provider": "ok", "error": None, "tasks": [{"id": t["id"], "title": t["title"], "attempt": None, "sessions": []} for t in mine]}
        reg = load_registrations().get(project)
        if reg is None:
            return dict(out, provider="none", error=f"no session provider for {project}")
        try:
            reply = self.runner.fetch(reg, [t["id"] for t in mine], self.db_path)
        except ProviderError as e:
            return dict(out, provider="failed", error=str(e))
        found = reply.get("tasks", {})
        for entry in out["tasks"]:
            sessions = found.get(str(entry["id"]), {}).get("sessions", []) if isinstance(found.get(str(entry["id"])), dict) else []
            entry["sessions"] = [s for s in sessions if isinstance(s, dict)]
            attempts = [s["attempt"] for s in entry["sessions"] if isinstance(s.get("attempt"), int)]
            entry["attempt"] = max(attempts) if attempts else None
        if isinstance(reply.get("at"), str):
            out["at"] = reply["at"]
        if isinstance(reply.get("manager"), dict):
            out["manager"] = reply["manager"]
        return out

    def answer(self, decision_id: int, headers, read) -> tuple[int, dict]:
        def refuse(status, code, message):
            return status, {"http_status": status, "state": "refused", "code": code, "needs_replan": False, "delivery": None, "row": None, "winner": None, "message": message}

        if not python_ok():
            return refuse(403, "python", PYTHON_HINT.format(version=".".join(map(str, python_version())), id=decision_id))
        fault = self.gate.fault(headers)
        if fault:
            return refuse(403, fault[0], fault[1])
        login = self.gate.login(headers)
        if login is None:
            return refuse(403, "no_identity", GATE_HINT.format(id=decision_id))
        origin, _ = self.gate.settings()
        if not origin or headers.get("Origin") != origin:
            return refuse(403, "origin", "The request does not come from the configured page origin.")
        if not hmac.compare_digest((headers.get("X-Taskgraph-CSRF") or "").encode(), self.csrf.encode()):
            return refuse(403, "csrf", "The page token is stale. Reload the page and send again.")
        if (headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return refuse(415, "content_type", "The body must be application/json.")
        try:
            length = int(headers.get("Content-Length") or "")
        except ValueError:
            return refuse(411, "length", "Content-Length is required.")
        if length < 0 or length > MAX_BODY:
            read(min(max(length, 0), 64 * MAX_BODY))  # drain it: a close with unread data would reset the connection under the reply
            return refuse(413, "too_large", f"The body is larger than {MAX_BODY // 1024} KiB.")
        try:
            body = json.loads(read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            body = None
        if not isinstance(body, dict):
            return refuse(400, "bad_input", "The body must be a JSON object.")

        tasks, rows, _ = self.snapshot()
        task = tasks.get(decision_id)
        if task is None:
            return 410, {"http_status": 410, "state": "closed", "needs_replan": False, "delivery": None, "row": None, "winner": None, "message": f"Decision #{decision_id} is gone. Nothing was recorded."}
        if task["type"] != "decision":
            return refuse(400, "bad_input", f"#{decision_id} is not a decision.")
        if not self.gate.allowed(login, task["meta"].get("decider")):
            return refuse(403, "not_allowed", "Your login may not answer this decision.")
        reg = load_registrations().get(task["project"])
        if reg is None or not reg.decide:
            return refuse(403, "no_handler", f"No decision handler is registered for {task['project']}. Run: run.py decide {decision_id} --choice <key>")

        options = options_of(task["meta"])
        if is_legacy(task["meta"], options):
            return refuse(403, "legacy", LEGACY_HINT.format(id=decision_id))
        choice, note, custom = body.get("choice"), body.get("note"), body.get("custom")
        override = body.get("override") is True
        if not isinstance(choice, str):
            return refuse(400, "bad_input", "choice is required.")
        if choice == "custom" and is_approval(task["meta"]):
            return refuse(400, "bad_input", "An approval takes no custom answer: approve it, or answer in the Manager session.")
        if choice == "custom":
            if not isinstance(custom, str) or not 1 <= len(custom.strip()) <= MAX_CUSTOM:
                return refuse(400, "bad_input", f"Your answer must have 1 to {MAX_CUSTOM:,} characters.")
            if note not in (None, ""):
                return refuse(400, "bad_input", "A custom answer takes no note.")
        else:
            if not KEY_RE.fullmatch(choice) or choice not in {o["key"] for o in options}:
                return refuse(400, "bad_input", "Unknown choice.")
            if note is not None and (not isinstance(note, str) or len(note) > MAX_CUSTOM):
                return refuse(400, "bad_input", "The note is too long.")

        argv = [str(decision_id)]
        temps: list[str] = []
        try:
            def spill(text):
                fd, path = tempfile.mkstemp(prefix="tg-answer-")  # 0600
                temps.append(path)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(text)
                return path

            if choice == "custom":
                argv += [f"--custom-file={spill(str(custom).strip())}"]
            else:
                argv += [f"--choice={choice}"]
                if isinstance(note, str) and note.strip():
                    argv += [f"--note-file={spill(note.strip())}"]
            argv += [f"--by={login}", "--via=page", "--json"] + (["--override"] if override else [])
            before = {r["id"] for r in rows.get(decision_id, [])}
            asked = (choice, str(custom).strip() if choice == "custom" else None, override)
            try:
                code, parsed, err = run_handler(reg, argv, self.db_path)
            except ProviderError as e:
                return self.after_failure(decision_id, options, before, asked, f"Not recorded. Try again. ({e})", detail=str(e))
        finally:
            for path in temps:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        if code == 0 and parsed is None:
            return self.after_failure(decision_id, options, before, asked, "The handler gave no JSON reply. Reload to see whether the answer was recorded.")
        parsed = parsed or {}
        if code == 0:
            if parsed.get("state") not in (None, "recorded"):
                return self.after_failure(decision_id, options, before, asked, "Not recorded. Try again.")
            return 200, {"http_status": 200, "state": "recorded", "needs_replan": bool(parsed.get("needs_replan")), "delivery": parsed.get("delivery"),
                         "row": parsed.get("row"), "winner": None, "override": override, "message": "Recorded"}
        if code in EXIT_STATES:
            state, status = EXIT_STATES[code]
            winner = None
            if state != "closed":
                winner = self.winner_of(decision_id, options) or self.handler_winner(parsed.get("winner"), options)
            return status, {"http_status": status, "state": state, "needs_replan": False, "delivery": None, "row": None, "winner": winner,
                            "message": "Closed without an answer." if state == "closed" else "Already decided."}
        if code == 2:
            status = 403 if parsed.get("reason") == "identity" else 400
            if err:
                print(f"tg serve: decision #{decision_id}: the handler refused: {err}", file=sys.stderr)
            return refuse(status, "refused", parsed.get("message") or "The handler refused the answer.")
        return self.after_failure(decision_id, options, before, asked, "Not recorded. Try again.", detail=err)

    def after_failure(self, decision_id, options, before, asked, message, detail=""):
        """The handler failed (exit 1, another code or a timeout). It may have died after step 5, so read the decision again
        and show what is true: the owner's own row (recorded), another answer that won (the winner), or, with no row,
        "Not recorded"."""
        choice, custom, override = asked
        if detail:  # local paths and system texts go to the log, not to the page
            print(f"tg serve: decision #{decision_id}: the handler failed: {detail}", file=sys.stderr)
        try:
            _, rows, _ = self.snapshot()
        except Exception:  # the store cannot be read: say so, and do not claim either state
            return 502, self.failure(message)
        mine = [r for r in rows.get(decision_id, []) if r["id"] not in before
                and row_info(r, options)["via"] == "page" and row_info(r, options)["choice"] == choice
                and (choice != "custom" or (row_info(r, options)["custom"] or "").strip() == custom)
                and (r["status"] == "OVERRIDE") == override]
        if mine:
            row = mine[0]
            waits = choice == "custom" and not override
            return 200, {"http_status": 200, "state": "recorded", "needs_replan": waits, "delivery": None, "row": row["id"],
                         "winner": None, "override": override,
                         "message": "Recorded. The handler stopped part-way: the Manager picks it up at the next drain."}
        won = winner_row(rows.get(decision_id, []))
        if won is not None and not override:
            state, status = ("defaulted", 409) if won["status"] == "DEFAULTED" else ("already_decided", 409)
            return status, {"http_status": status, "state": state, "needs_replan": False, "delivery": None, "row": None,
                            "winner": self.winner_of(decision_id, options), "message": "Already decided."}
        return 502, self.failure(message)

    @staticmethod
    def failure(message):
        return {"http_status": 502, "state": "failed", "needs_replan": False, "delivery": None, "row": None, "winner": None, "message": message}

    def winner_of(self, decision_id, options):
        _, rows, _ = self.snapshot()
        won = winner_row(rows.get(decision_id, []))
        if won is None:
            return None
        info = row_info(won, options)
        return {k: info[k] for k in ("choice", "label", "custom", "via", "at", "row")}

    @staticmethod
    def handler_winner(given, options):
        if not isinstance(given, dict):
            return None
        label = next((o["label"] for o in options if o["key"] == given.get("choice")), None)
        return {"choice": given.get("choice"), "label": label, "custom": given.get("custom"), "via": given.get("via"), "at": given.get("at"), "row": given.get("row")}
