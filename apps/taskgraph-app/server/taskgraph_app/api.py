"""The JSON API of the app (spec 4.4 and 10.4 of the session view spec): cards from `tg --json decisions`, identity checks, the answer flow."""
from __future__ import annotations

import hmac
import json
import os
import re
import stat
import sys
import tempfile
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Any

from taskgraph_app.pictures import PictureError, Pictures, links_in
from taskgraph_app.providers import ProviderError, ProviderRunner, read_serve_toml, run_change, run_handler, run_settings
from taskgraph_app.sources import GITHUB_PREFIXES, Project, Sources
from taskgraph_app.tgclient import TgClient

MAX_BODY = 16 * 1024
MAX_CUSTOM = 4000
MAX_BLOCKS = 20
HISTORY_DAYS = 30
SINCE_DAYS = HISTORY_DAYS + 1  # `tg decisions --since` gets one day more than the history shows
KEY_RE = re.compile(r"[A-Za-z0-9_-]{1,32}")
FIELD_RE = re.compile(r"^(Choice|Label|Note|Via|At|Custom|Plan):[ \t]?(.*)$")
CJK_RE = re.compile(r"[぀-ヿ㐀-鿿]")
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
LEGACY_HINT = "This decision has a free-text default from before the card fields. Answer it in the Manager session, or run: run.py decide {id} --choice <key>"
OPERATOR = "operator"  # the deciders who may change the settings of a project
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


def one_header(headers, name) -> tuple[str | None, bool]:
    """(the value, whether the header was sent more than once). A request with two of an identity header has no identity."""
    values = headers.get_all(name) if hasattr(headers, "get_all") else [headers.get(name)]
    values = [v for v in values or [] if v is not None]
    return (values[0] if len(values) == 1 else None), len(values) > 1


LOCAL_HOST = re.compile(r"(127\.0\.0\.1|localhost):[0-9]{1,5}")
GATE_HEADERS = ("X-Page-Gate-Login", "X-Page-Gate-Proof")


class Gate:
    """The identity that page-gate proves, the identity of a trusted local request, and the owner's settings in ~/.taskgraph (spec 8.1)."""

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

    @staticmethod
    def gated(headers) -> bool:
        """True when the request carries any page-gate header, valid or not: it is then never a local request."""
        return any(headers.get_all(name) for name in GATE_HEADERS)

    def trust(self) -> dict:
        """The local trust of serve.toml: on (the default; `trust_localhost = false` turns it off), why (explicit or default), and the login a local request gets."""
        data = read_serve_toml(self.folder() / "serve.toml")
        serve, deciders = data.get("serve"), data.get("deciders")
        serve = serve if isinstance(serve, dict) else {}
        explicit = serve.get("trust_localhost")
        on, why = (explicit, "explicit") if isinstance(explicit, bool) else (True, "default")
        named = serve.get("local_login")
        operators = deciders.get("operator") if isinstance(deciders, dict) else None
        first = next((x for x in operators if isinstance(x, str) and x.strip()), None) if isinstance(operators, list) else None
        login = named.strip() if isinstance(named, str) and named.strip() else first.strip() if first else None
        return {"on": on, "why": why, "login": login}

    def local_login(self, headers, post=False) -> str | None:
        """The login of a request that comes straight to 127.0.0.1 with trust_localhost on, else None. A POST must also carry the
        page's own Origin, equal to its Host."""
        if self.gated(headers):
            return None
        trust = self.trust()
        host = headers.get("Host") or ""
        if not (trust["on"] and trust["login"]) or not LOCAL_HOST.fullmatch(host):
            return None
        if post and headers.get("Origin") != f"http://{host}":
            return None
        return trust["login"]

    def fault(self, headers) -> tuple[str, str] | None:
        """(code, message) when the identity cannot be trusted, whatever the headers say, else None."""
        if any(one_header(headers, name)[1] for name in GATE_HEADERS):
            return "identity", "Send exactly one X-Page-Gate-Login and one X-Page-Gate-Proof header."
        if self.gated(headers) and self.proof_loose():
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
        data = read_serve_toml(self.folder() / "serve.toml")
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
    """A decision without the card fields (made before agentic-team 0.35.0, or by hand): with no options the page has no
    question to offer, only "Other answer", so the Manager session answers it."""
    return not options and not is_approval(meta)


def evidence_of(meta) -> list[dict]:
    raw = as_value(meta.get("evidence"))
    return [{"label": str(e.get("label") or e["ref"]), "ref": e["ref"]} for e in (raw if isinstance(raw, list) else []) if isinstance(e, dict) and isinstance(e.get("ref"), str)]


def pictures_of(item) -> dict:
    """The picture links of a decision, in the order of its text, then of its evidence."""
    return links_in([description_of(item), *(e["ref"] for e in evidence_of(item.get("meta") or {}))])


def due_of(item) -> datetime | None:
    meta = item.get("meta") or {}
    given = parse_time(meta.get("due_at"))
    if given:
        return given
    # the decide_by date: the end of that day, local time
    raw = as_value(meta.get("decide_by"))
    found = DAY_RE.match(raw) if isinstance(raw, str) else None
    if not found:
        return None
    return datetime.combine(date.fromisoformat(found[0]), dtime(23, 59, 59)).astimezone()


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


DECIDED_HEAD = re.compile(r"Decided #\d+:.*?(?:\n\n---\n|\Z)", re.DOTALL)
CUSTOM_TAIL = re.compile(r"(?:^|\n\n---\n)Custom answer #\d+:.*\Z", re.DOTALL)


def description_of(item) -> str | None:
    """The text under the title of a card: meta.context, else the notes without the blocks that `run.py decide` adds."""
    context = (item.get("meta") or {}).get("context")
    if isinstance(context, str) and context.strip():
        return context.strip()
    notes = item.get("notes") if isinstance(item.get("notes"), str) else ""
    text = CUSTOM_TAIL.sub("", DECIDED_HEAD.sub("", notes, count=1) if notes.startswith("Decided #") else notes).strip()
    return text or None


def lang_of(item) -> str:
    given = (item.get("meta") or {}).get("lang")
    return given if isinstance(given, str) and given else "zh-CN" if CJK_RE.search(item["title"]) else "en"


def sort_key(card):
    due = parse_time(card["due_at"])
    return (due is None, due.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0) if due else datetime.min.replace(tzinfo=timezone.utc), -card["blocks_open"], due or datetime.min.replace(tzinfo=timezone.utc), card["id"])


CLOSED = ("done", "dropped")


def problem(status: int, code: str, message: str) -> dict:
    return {"http_status": status, "error": code, "message": message}


def blocks_of(item) -> list[dict]:
    return [{"id": b["id"], "title": b["title"]} for b in item.get("blocks") or [] if isinstance(b, dict) and b.get("status") not in CLOSED]


class Api:
    def __init__(self, sources: Sources, client: TgClient, csrf: str, runner=None, gate=None, pictures=None):
        self.sources, self.client, self.csrf = sources, client, csrf
        self.runner = runner or ProviderRunner()
        self.gate = gate or Gate()
        self.pictures = pictures or Pictures()

    def snapshot(self, project: Project) -> tuple[list[dict], dict]:
        """The decisions of the project and the store hint: tg --json decisions, cached by the change token."""
        since = (utc_now().date() - timedelta(days=SINCE_DAYS)).isoformat()
        reply, hint = self.client.read(self.sources.store(project), project.name, "decisions", [f"--since={since}"])
        return [d for d in reply.get("decisions", []) if isinstance(d, dict)], hint

    def identity(self, headers, post=False) -> str | None:
        """The page-gate login of a request, or the trusted local login of a request without gate headers."""
        return self.gate.login(headers) if self.gate.gated(headers) else self.gate.local_login(headers, post)

    def access(self, login, handler: bool, decider, legacy: bool = False) -> str | None:
        if legacy:
            return "legacy"
        if not handler:
            return "no_handler"
        if not login:
            return "no_identity"
        return None if self.gate.allowed(login, decider) else "not_allowed"

    def projects(self) -> list[dict]:
        return [p.row() for p in self.sources.projects()]

    def decisions(self, project: Project, headers) -> dict:
        items, hint = self.snapshot(project)
        now = utc_now()
        reg = self.sources.registration(project.name)
        handler = bool(reg and reg.decide)
        login = self.identity(headers)
        opened, replan, history = [], [], []
        for t in items:
            meta = t.get("meta") or {}
            rows = t.get("rows") or []
            options = options_of(meta)
            won = winner_row(rows)
            blocks = blocks_of(t)
            done = t.get("status") in CLOSED
            if won:
                info = row_info(won, options)
                extra = [r for r in rows if r["status"] in ("OVERRIDE", "REPLANNED")]
                replanned = next((r for r in extra if r["status"] == "REPLANNED"), None)
                override = next((row_info(r, options) for r in extra if r["status"] == "OVERRIDE"), None)
                if info["via"] == "run.py" and not override:  # a record that run.py filed for itself: nobody answered it
                    continue
                waiting = bool(meta.get("needs_replan")) and not done and not replanned
                at = parse_time(info["at"])
                if waiting:
                    replan.append({"id": t["id"], "title": t["title"], "custom": info["custom"], "answered_at": info["at"], "blocks_open": len(blocks)})
                if at and now - at.astimezone(timezone.utc) > timedelta(days=HISTORY_DAYS) and not waiting:
                    continue
                outcome = "overridden" if override else "defaulted" if info["status"] == "DEFAULTED" else "custom" if info["choice"] == "custom" else "answered"
                seen_row = meta.get("decided_seen")
                history.append({
                    "id": t["id"], "title": t["title"], "lang": lang_of(t), "outcome": outcome, "choice": info["choice"], "label": info["label"],
                    "custom": info["custom"], "note": info["note"], "description": description_of(t), "by_you": bool(login) and info["by"] == "operator", "via": info["via"],
                    "at": info["at"], "delivery": meta.get("decided_delivery"),
                    "picked_up_at": t.get("decided_seen_at") if isinstance(seen_row, int) and seen_row >= won["id"] else None,
                    "replanned_at": replanned["at"] if replanned else None, "needs_replan": waiting,
                    "override": {k: override[k] for k in ("choice", "label", "custom", "at")} if override else None,
                    "pictures": list(pictures_of(t)), "blocks": blocks if waiting else [],
                })
            elif not done and meta.get("approval_state") != "pending":
                due = due_of(t)
                reason = self.access(login, handler, meta.get("decider"), is_legacy(meta, options))
                asked = as_value(meta.get("asked_by"))
                if isinstance(asked, dict) and "at" not in asked:
                    asked = dict(asked, at=t.get("created_at"))
                opened.append({
                    "id": t["id"], "title": t["title"], "lang": lang_of(t), "state": "open", "options": options,
                    "recommended": meta.get("recommended"), "default": meta.get("default"), "long_term": meta.get("long_term"),
                    "due_at": due.isoformat() if due else None, "urgency": urgency_of(due, now),
                    "blocks": blocks[:MAX_BLOCKS], "blocks_open": len(blocks), "asked_by": asked if isinstance(asked, dict) else None,
                    "context": meta.get("context") if isinstance(meta.get("context"), str) else None, "description": description_of(t),
                    "pictures": list(pictures_of(t)), "evidence": evidence_of(meta), "decider": meta.get("decider"), "approval": is_approval(meta),
                    "answerable": reason is None, "read_only": reason,
                })
        opened.sort(key=sort_key)
        history.sort(key=lambda h: h["at"] or "", reverse=True)
        ok = any(c["answerable"] for c in opened) if opened else bool(handler and login and self.gate.allowed(login, "operator"))
        top = (None if ok else "legacy" if opened and all(c["read_only"] == "legacy" for c in opened)
               else "no_handler" if not handler else "no_identity" if not login else "not_allowed")
        return {"project": project.name, "at": iso(now), "answerable": ok, "read_only": top, "local_login": login if login and not self.gate.gated(headers) else None, "manager": self.runner.manager_of(project.name),
                "store": hint, "projects": self.projects(), "open": opened, "needs_replan": replan, "history": history}

    def picture(self, project: Project, decision_id: int, link: str) -> tuple[bytes, str]:
        """(the picture, its type). Raises PictureError for a link that does not stand in this decision, so no other file can be read."""
        items, _ = self.snapshot(project)
        place = next((pictures_of(t).get(link) for t in items if t["id"] == decision_id), None)
        if place is None:
            raise PictureError("this decision has no such picture")
        return self.pictures.read(place, {k: v for k, v in os.environ.items() if k in ("PATH", "HOME") or k.startswith(GITHUB_PREFIXES)})

    def graph(self, project: Project, finished: str = "slim") -> tuple[dict, dict]:
        """graph-data of the store, cached by the token: every project of the default store, or the one project of a config."""
        store = self.sources.store(project)
        scope = "all" if store.shared else project.name
        extra = [f"--finished={finished}", *(["--all-projects"] if store.shared else [])]
        # Details are merged into data the page has already: those of an older token would show old notes as current.
        return self.client.read(store, project.name, "graph-data", extra, scope=f"{scope}:{finished}", latest=finished == "details")

    def live(self, project: Project, task_id: int | None) -> dict:
        data, hint = self.graph(project)
        nodes = [n for n in data.get("nodes", []) if isinstance(n, dict) and n.get("project") == project.name]
        mine = [n for n in nodes if (n["id"] == task_id if task_id is not None else n.get("status") == "in_progress" and n.get("type") in LIVE_TYPES)]
        out: dict[str, Any] = {"project": project.name, "at": iso(utc_now()), "provider": "ok", "error": None, "store": hint,
                               "tasks": [{"id": t["id"], "title": t["title"], "attempt": None, "sessions": []} for t in mine]}
        reg = self.sources.registration(project.name)
        if reg is None:
            return dict(out, provider="none", error=f"no session provider for {project.name}")
        try:
            reply = self.runner.fetch(reg, [t["id"] for t in mine], self.sources.env(project))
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

    def settings(self, project: Project, headers) -> dict:
        out: dict[str, Any] = {"project": project.name, "provider": "ok", "error": None, "file": None, "local_file": None, "editable": False, "problems": [], "sections": []}
        reg = self.sources.registration(project.name)
        if reg is None or not reg.settings:
            return dict(out, provider="none")
        try:
            reply = run_settings(reg, self.sources.env(project))
        except ProviderError as e:
            return dict(out, provider="failed", error=str(e))
        editable = reg.change_settings is not None and self.gate.allowed(self.identity(headers), OPERATOR)
        return dict(out, file=reply.get("file"), local_file=reply.get("local_file"), editable=editable, problems=reply.get("problems") or [], sections=reply["sections"])

    def change_setting(self, project: Project, headers, read) -> tuple[int, dict]:
        def reply(status, state, message, code=None):
            return status, {"http_status": status, "state": state, "message": message, **({"code": code} if code else {})}

        login, body, refusal = self.sender(headers, read, "Open the page through page-gate, or edit the file.")
        if refusal:
            return reply(refusal[0], "refused", refusal[2], refusal[1])
        if project.error:
            return reply(409, "refused", "This project cannot be read, so nothing was changed.", "project_error")
        if not self.gate.allowed(login, OPERATOR):
            return reply(403, "refused", "Your login may not change the settings.", "not_allowed")
        reg = self.sources.registration(project.name)
        if reg is None or not reg.change_settings:
            return reply(403, "refused", f"The settings of {project.name} cannot be changed here.", "no_handler")
        request = {"version": 1, **{k: body[k] for k in ("section", "key", "was", "value", "reset") if k in body}}
        name = f"setting {project.name} {str(request.get('section'))[:40]!r} {str(request.get('key'))[:40]!r}"
        try:
            code, done = run_change(reg, request, self.sources.env(project))
        except ProviderError as e:
            print(f"taskgraph-app: {name} was not saved: {e}", file=sys.stderr)
            return reply(502, "failed", "The setting may not be saved. Look at the value, then try again.")
        if code == 0:
            print(f"taskgraph-app: {name} was {'restored' if body.get('reset') is True else 'changed'}", file=sys.stderr)
            return reply(200, "saved", "Saved")
        return reply(409 if code == 3 else 400, "changed" if code == 3 else "refused", str(done.get("message") or "The setting was refused."))

    def sender(self, headers, read, hint: str) -> tuple[str | None, dict, tuple[int, str, str] | None]:
        """Who sends this POST, and its JSON body: (login, body, None), or (None, {}, refusal). `hint` is for a sender without identity."""
        fault = self.gate.fault(headers)
        if fault:
            return None, {}, (403, fault[0], fault[1])
        gated = self.gate.gated(headers)
        if gated or not self.gate.trust()["on"]:
            login = self.gate.login(headers)
            if login is None:
                return None, {}, (403, "no_identity", hint)
            origin, _ = self.gate.settings()
            if not origin or headers.get("Origin") != origin:
                return None, {}, (403, "origin", "The request does not come from the configured page origin.")
        else:
            if self.gate.local_login(headers) is None:
                return None, {}, (403, "no_identity", hint)
            login = self.gate.local_login(headers, post=True)
            if login is None:
                return None, {}, (403, "origin", "The request does not come from the page of this address.")
        if not hmac.compare_digest((headers.get("X-Taskgraph-CSRF") or "").encode(), self.csrf.encode()):
            return None, {}, (403, "csrf", "The page token is stale. Reload the page and send again.")
        if (headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return None, {}, (415, "content_type", "The body must be application/json.")
        try:
            length = int(headers.get("Content-Length") or "")
        except ValueError:
            return None, {}, (411, "length", "Content-Length is required.")
        if length < 0 or length > MAX_BODY:
            read(min(max(length, 0), 64 * MAX_BODY))  # drain it: a close with unread data would reset the connection under the reply
            return None, {}, (413, "too_large", f"The body is larger than {MAX_BODY // 1024} KiB.")
        try:
            body = json.loads(read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            body = None
        if not isinstance(body, dict):
            return None, {}, (400, "bad_input", "The body must be a JSON object.")
        return login, body, None

    def answer(self, project: Project, decision_id: int, headers, read) -> tuple[int, dict]:
        def refuse(status, code, message):
            return status, {"http_status": status, "state": "refused", "code": code, "needs_replan": False, "delivery": None, "row": None, "winner": None, "message": message}

        login, body, refusal = self.sender(headers, read, GATE_HINT.format(id=decision_id))
        if refusal:
            return refuse(*refusal)
        if project.error:
            return refuse(409, "project_error", "This project cannot be read, so nothing was recorded.")

        items, _ = self.snapshot(project)
        task = next((d for d in items if d.get("id") == decision_id), None)
        if task is None or (task.get("status") == "dropped" and not winner_row(task.get("rows") or [])):
            if task is None and self.is_other_task(project, decision_id):
                return refuse(400, "bad_input", f"#{decision_id} is not a decision.")
            return 410, {"http_status": 410, "state": "closed", "needs_replan": False, "delivery": None, "row": None, "winner": None, "message": f"Decision #{decision_id} is gone. Nothing was recorded."}
        meta = task.get("meta") or {}
        if not self.gate.allowed(login, meta.get("decider")):
            return refuse(403, "not_allowed", "Your login may not answer this decision.")
        reg = self.sources.registration(project.name)
        if reg is None or not reg.decide:
            return refuse(403, "no_handler", f"No decision handler is registered for {project.name}. Run: run.py decide {decision_id} --choice <key>")

        options = options_of(meta)
        if is_legacy(meta, options):
            return refuse(403, "legacy", LEGACY_HINT.format(id=decision_id))
        choice, note, custom = body.get("choice"), body.get("note"), body.get("custom")
        override = body.get("override") is True
        if not isinstance(choice, str):
            return refuse(400, "bad_input", "choice is required.")
        if choice == "custom" and is_approval(meta):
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
            before = {r["id"] for r in task.get("rows") or []}
            asked = (choice, str(custom).strip() if choice == "custom" else None, override)
            try:
                code, parsed, err = run_handler(reg, argv, self.sources.env(project))
            except ProviderError as e:
                return self.after_failure(project, decision_id, options, before, asked, f"Not recorded. Try again. ({e})", detail=str(e))
        finally:
            for path in temps:
                try:
                    os.unlink(path)
                except OSError:
                    pass
            self.client.drop(self.sources.store(project), project.name)  # the card shows the new row at the next read
        if code == 0 and parsed is None:
            return self.after_failure(project, decision_id, options, before, asked, "The handler gave no JSON reply. Reload to see whether the answer was recorded.")
        parsed = parsed or {}
        if code == 0:
            if parsed.get("state") not in (None, "recorded"):
                return self.after_failure(project, decision_id, options, before, asked, "Not recorded. Try again.")
            return 200, {"http_status": 200, "state": "recorded", "needs_replan": bool(parsed.get("needs_replan")), "delivery": parsed.get("delivery"),
                         "row": parsed.get("row"), "winner": None, "override": override, "message": "Recorded"}
        if code in EXIT_STATES:
            state, status = EXIT_STATES[code]
            winner = None
            if state != "closed":
                winner = self.winner_of(project, decision_id, options) or self.handler_winner(parsed.get("winner"), options)
            return status, {"http_status": status, "state": state, "needs_replan": False, "delivery": None, "row": None, "winner": winner,
                            "message": "Closed without an answer." if state == "closed" else "Already decided."}
        if code == 2:
            status = 403 if parsed.get("reason") == "identity" else 400
            if err:
                print(f"taskgraph-app: decision #{decision_id}: the handler refused: {err}", file=sys.stderr)
            return refuse(status, "refused", parsed.get("message") or "The handler refused the answer.")
        return self.after_failure(project, decision_id, options, before, asked, "Not recorded. Try again.", detail=err)

    def is_other_task(self, project: Project, task_id: int) -> bool:
        try:
            data, _ = self.graph(project)
        except Exception:  # noqa: BLE001 - the answer is then "gone", as for any unknown number
            return False
        return any(n.get("id") == task_id and n.get("project") == project.name for n in data.get("nodes", []))

    def fresh_rows(self, project: Project, decision_id: int) -> list[dict]:
        """The rows of the decision, read again: the handler may have written one that the cache has not seen."""
        self.client.drop(self.sources.store(project), project.name)
        items, _ = self.snapshot(project)
        return next((d.get("rows") or [] for d in items if d.get("id") == decision_id), [])

    def after_failure(self, project, decision_id, options, before, asked, message, detail=""):
        """The handler failed (exit 1, another code or a timeout). It may have died after step 5, so read the decision again
        and show what is true: the owner's own row (recorded), another answer that won (the winner), or, with no row,
        "Not recorded"."""
        choice, custom, override = asked
        if detail:  # local paths and system texts go to the log, not to the page
            print(f"taskgraph-app: decision #{decision_id}: the handler failed: {detail}", file=sys.stderr)
        try:
            rows = self.fresh_rows(project, decision_id)
        except Exception:  # noqa: BLE001 - the store cannot be read: say so, and do not claim either state
            return 502, self.failure(message)
        mine = [r for r in rows if r["id"] not in before
                and row_info(r, options)["via"] == "page" and row_info(r, options)["choice"] == choice
                and (choice != "custom" or (row_info(r, options)["custom"] or "").strip() == custom)
                and (r["status"] == "OVERRIDE") == override]
        if mine:
            row = mine[0]
            waits = choice == "custom" and not override
            return 200, {"http_status": 200, "state": "recorded", "needs_replan": waits, "delivery": None, "row": row["id"],
                         "winner": None, "override": override,
                         "message": "Recorded. The handler stopped part-way: the Manager picks it up at the next drain."}
        won = winner_row(rows)
        if won is not None and not override:
            state, status = ("defaulted", 409) if won["status"] == "DEFAULTED" else ("already_decided", 409)
            return status, {"http_status": status, "state": state, "needs_replan": False, "delivery": None, "row": None,
                            "winner": self.winner_info(won, options), "message": "Already decided."}
        return 502, self.failure(message)

    @staticmethod
    def failure(message):
        return {"http_status": 502, "state": "failed", "needs_replan": False, "delivery": None, "row": None, "winner": None, "message": message}

    @staticmethod
    def winner_info(won, options):
        info = row_info(won, options)
        return {k: info[k] for k in ("choice", "label", "custom", "via", "at", "row")}

    def winner_of(self, project, decision_id, options):
        won = winner_row(self.fresh_rows(project, decision_id))
        return None if won is None else self.winner_info(won, options)

    @staticmethod
    def handler_winner(given, options):
        if not isinstance(given, dict):
            return None
        label = next((o["label"] for o in options if o["key"] == given.get("choice")), None)
        return {"choice": given.get("choice"), "label": label, "custom": given.get("custom"), "via": given.get("via"), "at": given.get("at"), "row": given.get("row")}
