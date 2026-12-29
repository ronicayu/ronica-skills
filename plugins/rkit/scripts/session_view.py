"""`session`: one session as the Taskgraph app shows it, and the provider file that tells the app about this project."""

import contextlib
import datetime
import json
import os
import re
import sys
import time

import transcript_tail
from clock import utc_stamp, utc_text
from config import manager_version, taskgraph_file, taskgraph_lists
from delivery_rules import Thread
from effects import PLUGIN_ROOT
from lifecycle import is_worker_result, Refused, SESSION_LINE, tail_or_none, task_rows, wanted_attempt
from mailfiles import manager_socket
from report_rules import proof_items, PROOF_KIND_LINE, PROOF_MAX
from runtime import find_transcript
from sessions import manager_session_id, session_entries


PROVIDER_VERSION = 1
PROVIDER_OPTIONAL = ("taskgraph_config", "claude_config_dir")
VIEW_QUIET_MINUTES = 30  # a live session that is not busy and wrote nothing for this long is `quiet` (lifecycle.md)
VIEW_TAIL_MAX, VIEW_CHARS_MAX = 200, 5000
SESSION_REQUEST_BYTES = 64 * 1024


def providers_dir():
    return os.path.abspath(os.path.expanduser(os.environ.get("TASKGRAPH_PROVIDERS") or "~/.taskgraph/providers"))


def provider_path(run):
    return os.path.join(providers_dir(), re.sub(r"[^A-Za-z0-9._-]", "_", run.project) + ".json")


def provider_record(run):
    """The paths that Taskgraph calls for this project: the `run` wrapper of this plugin copy, with absolute paths, and the
    .taskgraph.toml that tg finds from the project root, when there is one."""
    script = os.path.join(PLUGIN_ROOT, "scripts", "run")
    record = {"version": PROVIDER_VERSION, "project": run.project, "cwd": run.root,
              "sessions": [script, "session", "--json"], "decide": [script, "decide"],
              "settings": [os.path.join(PLUGIN_ROOT, "scripts", "config"), "show", "--details"],
              "change_settings": [os.path.join(PLUGIN_ROOT, "scripts", "config"), "set"]}
    config = taskgraph_file(run.root)  # the Taskgraph app reads the projects that this file lists
    if config and taskgraph_lists(config, run.project):  # a file that does not list this project would only send the app to the wrong store
        record["taskgraph_config"] = os.path.abspath(config)
    claude = os.environ.get("CLAUDE_CONFIG_DIR")
    if claude:  # the app starts these commands outside this session: they must read this account's plugins and sessions
        record["claude_config_dir"] = os.path.abspath(os.path.expanduser(claude))
    return record


def register_provider(run):
    """Write ~/.taskgraph/providers/<project>.json when it is missing or names other paths than the running script, so
    that a plugin upgrade never leaves a stale path. Nothing is written in a dry run or before the run directory exists;
    a failed write is silent (the Live view then says there is no provider)."""
    if run.dry_run or not os.path.isdir(run.run_dir):
        return
    want, path = provider_record(run), provider_path(run)
    try:
        with open(path, encoding="utf-8") as fh:
            have = json.load(fh)
    except (OSError, ValueError):
        have = None
    if isinstance(have, dict) and not os.environ.get("CLAUDE_CODE_SESSION_ID"):
        # A terminal or the app is not the Manager's account: only a Claude session sets or removes the key.
        want.pop("claude_config_dir", None)
        if isinstance(have.get("claude_config_dir"), str):
            want["claude_config_dir"] = have["claude_config_dir"]
    if isinstance(have, dict) and all(have.get(k) == v for k, v in want.items()) and all((k in have) == (k in want) for k in PROVIDER_OPTIONAL):
        return
    data = {**want, "written_by": f"rkit {manager_version()}", "written_at": utc_stamp()}
    temp = f"{path}.{os.getpid()}.tmp"
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.write("\n")
        os.replace(temp, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(temp)


def iso_utc(epoch):
    return utc_text(datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc)) if epoch else None


def view_status(s, asked, last_write):
    """The status of one session row for the Live view (spec 5.1): the first rule that matches. `s` is a Session, or None
    for an entry that `claude agents` no longer lists; `asked` says the attempt has an open ask; `last_write` is the
    transcript's modification time (epoch) or None. A ghost row is checked before the live rules: it is live, has no
    status, and would read as idle or quiet otherwise."""
    if s is None or s.finished:
        return "ended"
    if s.ghost:
        return "ghost"
    if s.waiting:
        return "waiting_prompt"
    if asked:
        return "waiting_answer"
    if s.stuck and not s.turn_over:
        return "stuck"
    if s.status == "busy" and not s.background:
        return "busy"
    started = s.row.get("startedAt")
    times = [t for t in (last_write, started / 1000 if isinstance(started, (int, float)) else None) if t]
    if times and time.time() - max(times) >= VIEW_QUIET_MINUTES * 60:
        return "quiet"
    return "busy" if s.background else "idle"


def blocked_reason(rows, attempt, sid):
    """The reason in the BLOCKED row that `record` filed when it stopped the session, or None."""
    for r in reversed(rows):
        if (r["status"] == "BLOCKED" and r.get("author") == "manager" and r.get("attempt") == attempt
                and tail_or_none(SESSION_LINE.search(r.get("body") or "")) == sid):
            found = re.search(r"(?m)^Waiting for:\s*(.*)$", r.get("body") or "")
            text = found.group(1).strip() if found else ""
            with contextlib.suppress(ValueError):
                text = json.loads(text) if text.startswith('"') else text
            return text or None
    return None


PROOF_REF = re.compile(r"`([^`\n]+)`|(https://\S+)")


def view_proof(rows, attempt, redactor, limit):
    """The `proof` object of a worker session (docs of the app: api.md): the Proof lines of the newest worker report of the
    attempt, at most PROOF_MAX of them, each as kind, text and ref (its first backticked token or https URL), redacted; the text is cut to
    `limit`, and a ref longer than `limit` is dropped (null), never cut. None when
    the attempt has no report or no Proof field."""
    reports = [r for r in task_rows(rows, attempt) if is_worker_result(r)]
    if not reports:
        return None
    items = []
    for line in proof_items(reports[-1].get("body") or "")[:PROOF_MAX]:
        kind = PROOF_KIND_LINE.match(line)
        rest = line[kind.end():].strip() if kind else line
        found = PROOF_REF.search(rest)
        ref = (found.group(1) or found.group(2).rstrip(".,;:)")) if found else None
        text = (rest[:found.start()] + rest[found.end():]) if found else rest
        text = text.strip().lstrip(":").strip()
        ref = redactor.text(ref) if ref else None
        items.append({"kind": kind.group(1) if kind else "other", "text": redactor.text(text)[:limit],
                      "ref": ref if ref and len(ref) <= limit else None})
    return {"row": reports[-1]["id"], "status": reports[-1]["status"], "items": items} if items else None


def view_session(run, tid, node, rows, entry, s, open_ask, request, redactor, hidden):
    """The view of one session of a task, or None for the Manager's own session."""
    sid = entry["id"]
    full = entry.get("sessionId") or (s.row.get("sessionId") if s else None)
    if hidden and hidden in (sid, full):
        return None
    attempt = entry.get("attempt") or (s.attempt if s else None)
    worktree = entry.get("worktree") or f"task-{tid}"
    path, why = None, None
    try:
        path, why = find_transcript(run, os.path.join(run.wt_dir, worktree), sid, s.row if s else {"sessionId": full})
    except Refused as exc:
        why = str(exc)
    items, skipped, last_write, model, state = [], {}, None, entry.get("model"), "none"
    if path:
        try:
            items, skipped, last_write, seen = transcript_tail.read_tail(path, request["tail"], request["max_chars"], redactor)
            model, state = seen or model, "local"
        except OSError:
            state = "unreadable"
    asked = bool(open_ask) and entry.get("kind") != "verify" and attempt == wanted_attempt(node)
    status = view_status(s, asked, last_write)
    waiting = (s.waiting if s else None) or (blocked_reason(rows, attempt, sid) if status == "ended" else None)
    started = (s.row.get("startedAt") if s else None)
    out = {"id": sid, "role": "verifier" if entry.get("kind") == "verify" else "worker", "attempt": attempt,
           "name": entry.get("name") or (s.name if s else None) or worktree, "status": status,
           "waiting_for": redactor.text(str(waiting))[:request["max_chars"]] if waiting else None,
           "model": model,
           "started_at": iso_utc(started / 1000) if isinstance(started, (int, float)) else None,
           "last_write": iso_utc(last_write), "transcript": state, "tail": items}
    out["skipped"] = {"sidechain": 0, "thinking": 0, **skipped}
    if status == "waiting_answer":
        out["ask"], out["decision"] = open_ask["id"], open_ask.get("decision")
    if out["role"] == "worker" and (proof := view_proof(rows, attempt, redactor, request["max_chars"])):
        out["proof"] = proof
    return out


def view_task(run, tid, request, redactor, hidden, decisions_by_ask):
    node = run.show(tid)
    rows = run.results_for(tid)
    attempt = wanted_attempt(node)
    asks = Thread(rows, node, attempt).unanswered() if attempt else []
    open_ask = None
    if asks:
        open_ask = {"id": asks[-1]["id"], "decision": decisions_by_ask.get(str(asks[-1]["id"]))}
    entries = session_entries(run, tid, node, attempt)
    sessions = [v for e, s in entries if (v := view_session(run, tid, node, rows, e, s, open_ask, request, redactor, hidden))]
    return {"sessions": sessions}


def session_request():
    raw = sys.stdin.read(SESSION_REQUEST_BYTES + 1)
    if len(raw) > SESSION_REQUEST_BYTES:
        raise Refused("the request on stdin is longer than 64 KiB")
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        raise Refused('the request on stdin is not JSON; it looks like {"version": 1, "tasks": [412], "tail": 40, "max_chars": 600}')
    if not isinstance(data, dict) or data.get("version", PROVIDER_VERSION) != PROVIDER_VERSION:
        raise Refused(f"the request must be a JSON object of version {PROVIDER_VERSION}")
    tasks = data.get("tasks") or []
    if not isinstance(tasks, list) or not all(isinstance(t, int) and not isinstance(t, bool) for t in tasks):
        raise Refused('"tasks" must be a list of task ids')

    def number(key, default, low, high):
        value = data.get(key, default)
        if not isinstance(value, int) or isinstance(value, bool):
            raise Refused(f'"{key}" must be an integer')
        return max(low, min(high, value))

    return {"tasks": tasks, "tail": number("tail", 40, 0, VIEW_TAIL_MAX), "max_chars": number("max_chars", 600, 50, VIEW_CHARS_MAX)}


def cmd_session(run, args):
    """`session --json`: the provider that Taskgraph calls. One JSON request on stdin, one JSON reply on stdout; it writes
    nothing. The Manager's own session is left out (its transcript is the owner's chat)."""
    run.json = True
    request = session_request()
    tasks = request["tasks"] or [t["id"] for t in run.listing(("task",), ("in_progress",))]
    redactor = transcript_tail.Redactor.for_project(run.root, run.config["view"]["redact"])
    by_ask = {}
    for d in run.listing(("decision",), ("open", "in_progress", "done")):
        if (d.get("meta") or {}).get("ask") is not None:
            by_ask[str((d["meta"])["ask"])] = d["id"]
    found = {}
    for tid in tasks:
        try:
            found[str(tid)] = view_task(run, tid, request, redactor, manager_session_id(run), by_ask)
        except Refused as exc:
            if exc.code != 1 or "no such task" not in str(exc):
                raise
            found[str(tid)] = {"sessions": []}
    sessions = [s for t in found.values() for s in t["sessions"]]
    run.payload = {"version": PROVIDER_VERSION, "at": utc_stamp(), "tasks": found,
                   "manager": {"online": manager_socket(run) is not None, "last_drain": None,
                               "workers": sum(s["status"] != "ended" for s in sessions)}}
