"""Tokens, cost and the models that aliases resolve to (`cost`, `models`)."""

import contextlib
import datetime
import glob
import json
import mailbox as mbx
import os

import board as brd
import cost_stats as cst
import mailrows
import model_watch as mwatch
from attempts import verify_kind
from config import resolve_model, TIERS
from decisions import STAGE_STATUSES
from clock import stamp_of
from lifecycle import (FINISHED, known_kind, newest_entry, recorded_sessions, Refused, REVISE, stored_choice,
                       tokens_text, wanted_attempt)
from runtime import find_transcript, task_worktree, transcript_folder
from sessions import manager_session_id, task_lock
from textutil import first_line, parse_since, read_lines


USAGE_KEYS = ("output_tokens", "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def read_messages(path):
    """({message id: usage}, damaged) of the assistant messages of a transcript, oldest first. A streamed message has several
    records with the same id; a record may carry only part of the usage, so each count is the largest any record of the id
    shows. Beside the usage: `model`, `at` (the time of the first record) and `advisor`, the usage of the advisor tool, which
    that of the message leaves out, by the tool's own model. `damaged` says that a line could not be read."""
    found, damaged = {}, False
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"usage"' not in line and line.rstrip().endswith("}"):  # most of a transcript: not worth parsing
                continue
            try:
                record = json.loads(line)
            except ValueError:
                damaged = damaged or bool(line.strip())
                continue
            if not isinstance(record, dict):
                continue
            message = record.get("message")
            if (record.get("type") == "assistant" and isinstance(message, dict) and message.get("id")
                    and isinstance(message.get("usage"), dict)):
                usage = message["usage"]
                seen = found.setdefault(message["id"], {"model": message.get("model"), "at": record.get("timestamp"),
                                                        "advisor": {}})
                asked = [i for i in usage.get("iterations") or [] if isinstance(i, dict) and i.get("type") == "advisor_message"]
                for key in USAGE_KEYS:
                    seen[key] = max(seen.get(key, 0), usage.get(key) or 0)
                for model in {i.get("model") for i in asked}:
                    best = seen["advisor"].setdefault(model, dict.fromkeys(USAGE_KEYS, 0))
                    for key in USAGE_KEYS:
                        best[key] = max(best[key], sum(i.get(key) or 0 for i in asked if i.get("model") == model))
    return found, damaged


def message_usage(path):
    return read_messages(path)[0]


def transcript_usage(path, skip=frozenset()):
    """(out, in, cache-read, cache-write) summed over the transcript, each message id once, minus the ids in `skip`
    (a resumed session's transcript repeats the messages of the session it resumed)."""
    usage = [u for mid, u in message_usage(path).items() if mid not in skip]
    return tuple(sum(u[key] for u in usage) for key in USAGE_KEYS)


def entry_transcript(run, task, e, listed=None):
    """(path of the transcript of a `sessions` entry, None), or (None, the reason there is none). `listed` is the rows
    of `claude agents` by id: its row knows the full session id when the entry does not."""
    row = (listed or {}).get(e["id"])
    return find_transcript(run, os.path.join(run.wt_dir, e.get("worktree") or f"task-{task['id']}"), e["id"],
                           {"sessionId": e.get("sessionId") or (row.row.get("sessionId") if row else None)})


def earlier_message_ids(run, task, entry, listed=None, partial=False):
    """The message ids in the transcripts of the sessions that `entry` resumed, the chain of `resumed_from`. Their usage
    is in their own entries. None when an entry or a transcript of the chain cannot be found, so that the ids are not
    all known; with `partial`, the ids found."""
    entries, ids, seen, complete = recorded_sessions(task), set(), set(), True
    while entry.get("resumed_from") and entry["resumed_from"] not in seen:
        seen.add(entry["resumed_from"])
        parent = next((e for e in entries if e.get("id") == entry["resumed_from"]), None)
        if parent is None:
            complete = False
            break
        found = entry_transcript(run, task, parent, listed)[0]
        try:
            ids |= set(message_usage(found)) if found else set()
            complete = complete and bool(found)
        except OSError:
            complete = False
        entry = parent
    return ids if complete or partial else None


def group_usage(run, task, entries, listed):
    """(usage, ids with no transcript, reason): the usage of the sessions of `entries` together, each message id once.
    usage is None when no entry has a transcript, and the reason is then that of the last one."""
    seen, found, missing, why = set(), [], [], None
    for e in entries:
        path, why = entry_transcript(run, task, e, listed)
        try:
            usage = message_usage(path) if path else None
        except OSError:
            usage = None
        if usage is None:
            missing.append(e["id"])
            continue
        found += [u for mid, u in usage.items() if mid not in seen]
        seen |= set(usage)
    total = tuple(sum(u[key] for u in found) for key in USAGE_KEYS)
    return (total if len(missing) < len(entries) else None), missing, why


def find_tokens(run, tid, sid, row):
    """(out, in, cache-read, cache-write), or the reason there is none."""
    path, why = find_transcript(run, task_worktree(run, tid), sid, row)
    return transcript_usage(path) if path else why


USAGE_TRIES = 3  # records that wait for the transcripts of a resume chain before an entry's usage is written as partial


def emit_tokens(run, task, attempt, sid):
    """The `tokens` event of close: the usage of the attempt's worker sessions together, each message id once (a revision
    resumes the session before it), and, when it had verifiers, theirs after it. The `tokens` meta keeps the worker's out and in."""
    tid, listed = task["id"], {s.sid: s for s in run.sessions()}
    entries = recorded_sessions(task)
    parts, saved = [], None
    for label, kind in (("worker", "task"), ("verifier", "verify")):
        group = [e for e in entries if e.get("kind") == kind and e.get("attempt") == attempt and e.get("id")]
        if not group:
            continue
        usage, missing, why = group_usage(run, task, group, listed)
        if usage is None:
            if kind == "task":
                run.emit("tokens", tid, None, sid or None, f"{why}; none recorded")
                return
            continue
        parts.append(f"{label} {tokens_text(usage, missing)}")
        if kind == "task":
            saved = usage
    if saved:
        run.edit_meta(tid, tokens=f"{saved[0]}/{saved[1]}")
    run.emit("tokens", tid, None, sid or None, "; ".join(parts))


def fill_usage(run, task):
    """record: write `usage` ({"out", "in", "cache_read", "cache_write"}, summed over its transcript, each message id
    once, minus the messages of the sessions it resumed) into each `sessions` entry that has none, once its session is no
    longer live. An entry with no readable transcript is left as it is; the next record tries again. So does an entry
    whose resume chain has a session with no entry or no transcript, its messages being unknown: `usage_tries` counts
    those records, and at USAGE_TRIES the usage is written with `partial: true` (the messages of the lost sessions are
    in it). The entries are read again before the write, so a newer list is never replaced."""
    if not any(e.get("id") and not e.get("usage") for e in recorded_sessions(task)):
        return
    listed = {s.sid: s for s in run.sessions()}
    entries = recorded_sessions(run.show(task["id"]))
    found_for = {}  # entry id -> the fields to write into it
    for e in entries:
        if not e.get("id") or e.get("usage") or (e["id"] in listed and listed[e["id"]].live):
            continue
        found = entry_transcript(run, task, e, listed)[0]
        if not found:
            continue
        skip = earlier_message_ids(run, task, e, listed=listed)
        partial = skip is None
        if partial:
            tries = e.get("usage_tries", 0) + 1
            found_for[e["id"]] = {"usage_tries": tries}
            if tries < USAGE_TRIES:
                continue
            skip = earlier_message_ids(run, task, e, listed=listed, partial=True)
        try:
            out, uncached, read, write = transcript_usage(found, skip)
        except OSError:
            continue
        found_for[e["id"]] = {**found_for.get(e["id"], {}),
                              "usage": {"out": out, "in": uncached, "cache_read": read, "cache_write": write,
                                        **({"partial": True} if partial else {})}}
    if not found_for:
        return
    try:
        with task_lock(run, task["id"]):  # every writer of `sessions` holds the task lock; the entries are read again under it
            now = recorded_sessions(run.show(task["id"]))
            for e in now:
                if e.get("id") in found_for and not e.get("usage"):
                    e.update(found_for[e["id"]])
            run.set_meta(task, sessions=now)
    except Refused:
        pass  # the lock is busy: the next record tries again


TRANSCRIPT_MAX_BYTES = 256 * 1024 * 1024  # a session file over this is not read at a merge: the measurement is then partial


def subagent_files(path):
    """The transcripts of the subagents that a session started. A fork's file repeats messages of the session."""
    folder = os.path.join(path.removesuffix(".jsonl"), "subagents")
    return sorted(glob.glob(os.path.join(glob.escape(folder), "**", "*.jsonl"), recursive=True))


def own_messages(path, seen, limit=None):
    """([(message, in a subagent)], complete) of a session and its subagents: the messages whose id is not in `seen`, which gets
    them. So a message that a resumed session, a copy or a fork repeats counts once."""
    found, complete = [], True
    for file in (path, *subagent_files(path)):
        try:
            if limit is not None and os.path.getsize(file) > limit:
                complete = False
                continue
            messages, damaged = read_messages(file)
        except OSError:
            complete = False
            continue
        complete = complete and not damaged
        found += [(m, file != path) for mid, m in messages.items() if mid not in seen]
        seen |= set(messages)
    return found, complete


def tokens_by_model(messages):
    """{model: tokens} of the messages, with the advisor tool's under its own model. A record that Claude Code wrote itself counts nowhere."""
    asked = [(model, usage) for m in messages for model, usage in m["advisor"].items()]
    return cst.merge(*({model or cst.UNKNOWN: {name: usage[key] for name, key in zip(cst.TOKENS, USAGE_KEYS)}}
                       for model, usage in [*((m["model"], m) for m in messages), *asked] if model != mwatch.SYNTHETIC))


def measure_sessions(run, task, entries):
    """[(entry, tokens by model, own messages)] of the `sessions` entries that could be counted, and whether that is all of them, in full.
    Every transcript of the task is read here, once, and each message id counts once. Fills the `usage` of the entries."""
    listed, seen, found, complete = {s.sid: s for s in run.sessions()}, set(), {}, True
    for e in entries:
        path = entry_transcript(run, task, e, listed)[0] if e.get("id") else None
        messages, whole = own_messages(path, seen, TRANSCRIPT_MAX_BYTES) if path else ([], False)
        whole = whole and not (e["id"] in listed and listed[e["id"]].live) and e.get("resumed_from") in (None, *found)
        complete = complete and whole
        if messages:
            mine = [m for m, inside in messages if not inside]
            out, uncached, cached, written = (sum(m[key] for m in mine) for key in USAGE_KEYS)
            e["usage"] = {"out": out, "in": uncached, "cache_read": cached, "cache_write": written,
                          **({} if whole else {"partial": True})}
            found[e["id"]] = (e, tokens_by_model([m for m, _ in messages]), mine)
        elif whole:
            found[e["id"]] = (e, {}, [])
        elif e.get("id") and isinstance(e.get("usage"), dict):  # its transcript is gone, but an earlier `record` counted it
            kept = zip(cst.TOKENS, ("out", "in", "cache_read", "cache_write"))
            found[e["id"]] = (e, {cst.UNKNOWN: {name: e["usage"].get(key) or 0 for name, key in kept}}, [])
    return list(found.values()), complete


def attempt_causes(entries):
    """{attempt: cause}: that of its first `sessions` entry that has one. A resume adds an entry with no cause."""
    causes = {}
    for e in entries:
        if e.get("kind") == "task" and e.get("cause"):
            causes.setdefault(e.get("attempt"), e["cause"])
    return {n: causes.get(n) or ("first" if n == 1 else cst.UNKNOWN) for n in dict.fromkeys(e.get("attempt") for e in entries)}


def measure_cost(run, task, outcome):
    """(cost, sessions) of a task that just ended: the `cost` meta, and its `sessions` entries with `usage` filled. Nobody can
    measure it again once Claude Code deletes the transcripts, so its names must say what they hold (docs/reference.md)."""
    node = run.show(task["id"])
    meta, rows, entries = node.get("meta") or {}, run.results_for(task["id"]), recorded_sessions(node)
    causes = attempt_causes(entries)
    counted, complete = measure_sessions(run, node, entries)
    parts, by_cause, by_model, answers = {}, {}, {}, {"worker": [], "verifier": []}
    for e, split, messages in counted:
        part, cause, spent = "verifier" if e.get("kind") == "verify" else "worker", causes[e.get("attempt")], cst.add(*split.values())
        parts, by_cause, by_model = cst.merge(parts, {part: spent}), cst.merge(by_cause, {cause: spent}), cst.merge(by_model, split)
        answers[part] += messages
    later = {str(n): cause for n, cause in causes.items() if cause != "first"}
    models, stored = {part: (mwatch.served_by(found) or {}).get("model") for part, found in answers.items()}, stored_choice(node) or {}
    cost = {"format": cst.FORMAT, "measured_at": run.now(), "outcome": outcome, "tier": stored.get("tier") or meta.get("tier"),
            "role": stored.get("role") or meta.get("role"), "verify_kind": known_kind(node) or run.config["verify"]["kind"],
            "worker_model": models["worker"], "verifier_model": models["verifier"], "attempts": wanted_attempt(node) or 1, "attempt_causes": later or None,
            "revisions": sum(1 for r in rows if r["kind"] == REVISE and r.get("author") == "manager"),
            "asks": sum(1 for r in rows if r["kind"] == mailrows.ASK),
            "tokens": {**parts, "by_model": by_model, **({"by_cause": by_cause} if later else {}),
                       **({} if complete else {"partial": True})} if parts else None}
    return {k: v for k, v in cost.items() if v is not None}, entries


def try_cost(run, task, outcome):
    """measure_cost for a merge or an abandon, which no failure of it stops: (cost or None, sessions or None). A Conflict goes on:
    it is about writes that were queued before. Nothing in a read-only run: `prime` prints no cost and reads no transcript for one."""
    if run.readonly:
        return None, None
    try:
        return measure_cost(run, task, outcome)
    except brd.Conflict:
        raise
    except Exception as exc:  # a merge that is made must be recorded, whatever a transcript or `claude agents` does
        run.emit("warn", task["id"], None, None,
                 f"the tokens of this task were not measured ({type(exc).__name__}: {first_line(str(exc))[:200]})")
        return None, None


MODELS_SEEN = "models-seen.json"  # in the run directory: the model that serves each tier (model_watch.py)
MODEL_CHANGED_NEXT = ("report it to the owner with what you propose to change (docs/operations.md, After a model change); once the owner has "
                      "answered, run.py models --ack")
MODEL_CHECKED_NEXT = "once these 5 are merged, compare run.py cost --by model and report to the owner (docs/operations.md, After a model change)"


def read_models(run):
    """The state of model_watch; {} (a first run) without a file. ValueError when the file is broken."""
    try:
        with open(os.path.join(run.run_dir, MODELS_SEEN), encoding="utf-8") as fh:
            state = json.load(fh)
    except FileNotFoundError:
        return {}
    if not mwatch.valid(state):
        raise ValueError("not the state of run.py")
    return state


def edit_models(run, change):
    """Call `change` on the state of model_watch under its lock, store what it changed, and return its answer. A broken file
    starts over, with a `warn`; one that cannot be read, locked or written is left, with a `warn`, and the answer is None. A
    read-only run changes a copy and tells nothing: `record` does. The write is no `effect`: a command that starts over finds
    what it stored, and only its `model-changed` or `model-checked` line is lost, which `status` or `models` shows all the same."""
    if run.readonly:
        try:
            return change(read_models(run))
        except (OSError, ValueError):
            return change({})
    path = os.path.join(run.run_dir, MODELS_SEEN)
    try:
        with mbx.locked(os.path.join(run.run_dir, "locks", "models-seen.lock"), mbx.lock_seconds(10)):
            try:
                state = read_models(run)
                before = json.dumps(state)
            except ValueError as exc:
                run.emit("warn", None, None, None, f"{MODELS_SEEN} is broken ({first_line(str(exc))}) and starts over: a model change since "
                         "the last `record` is not noticed, and the tasks that a verifier checked are forgotten")
                state, before = {}, None
            answer = change(state)
            if json.dumps(state) != before:
                temp = f"{path}.{os.getpid()}.tmp"
                with open(temp, "w", encoding="utf-8") as fh:
                    json.dump(state, fh, indent=1)
                os.replace(temp, path)
            return answer
    except (OSError, mbx.Fail) as exc:
        run.emit("warn", None, None, None, f"{MODELS_SEEN}: {exc}; a model change is not noticed this time")
        return None


def watch_aliases(run):
    """record: print `model-changed` for each tier whose alias in the config is not the one last seen."""
    tiers = [t for t in TIERS if t != "verifier"] + list(run.config["models"]["overrides"])
    aliases = {t.strip().lower(): model for t in tiers if (model := resolve_model(run.config, t)["model"])}
    for text in edit_models(run, lambda state: [mwatch.describe(t, state[t]) for t in mwatch.see_aliases(state, aliases, run.now())]) or ():
        run.emit("model-changed", None, None, None, text, MODEL_CHANGED_NEXT)


def attempt_model(run, task):
    """(tier, alias, model_watch.served_by) of the newest worker session of the task's attempt, or None when no session or no
    readable transcript says it. Read once for each command."""
    entry, tier = newest_entry(task, "task", wanted_attempt(task)), (stored_choice(task) or {}).get("tier")
    if not entry or not tier:
        return None
    if entry["id"] not in run.served:
        listed, served = {s.sid: s for s in run.sessions()}, None
        path = entry_transcript(run, task, entry, listed)[0]
        try:
            if path and os.path.getsize(path) <= TRANSCRIPT_MAX_BYTES:
                earlier = earlier_message_ids(run, task, entry, listed, partial=True)
                served = mwatch.served_by(m for mid, m in message_usage(path).items() if mid not in earlier)
        except OSError:
            pass
        run.served[entry["id"]] = served
    served = run.served[entry["id"]]
    return (tier.strip().lower(), entry.get("model"), served) if served else None


def checks_due(run, task, count=False):
    """How many more code tasks of the tier must go to a verifier because its model changed, when this task is one of them, else
    0. It learns the model that served the attempt, and prints `model-changed` when that is new. `count`: the task closed
    on a verdict and is one of them; the last one prints `model-checked`."""
    found = attempt_model(run, task)
    if not found:
        return 0
    tier, alias, served = found
    code = verify_kind(run, task, strict=False) == "code"

    def look(state):
        text = mwatch.describe(tier, state[tier]) if mwatch.see_served(state, tier, alias, served, run.now()) else None
        left = mwatch.checks_left(state, tier, alias, served["model"]) if code else 0
        last = bool(count and left) and mwatch.count_task(state, tier, served["model"], task["id"])
        return text, left, last

    text, left, last = edit_models(run, look) or (None, 0, False)
    if text:
        run.emit("model-changed", None, None, None, text, MODEL_CHANGED_NEXT)
    if last:
        n = mwatch.CHECKED_TASKS
        run.emit("model-checked", None, None, None, f"tier {tier}: {n} of {n} code tasks checked on {served['model']}", MODEL_CHECKED_NEXT)
    return left


def model_changes(run):
    """The model changes that nobody has acknowledged, one text each, for `status` and `prime`."""
    try:
        state = read_models(run)
    except (OSError, ValueError) as exc:
        return [f"unknown, {MODELS_SEEN} cannot be read ({first_line(str(exc))})"]
    return [mwatch.describe(t, state[t]) for t in mwatch.open_changes(state)]


def cmd_models(run, args):
    """`models [--ack]`: the models that served each tier, and the checks of each new one. `--ack` takes the change out of
    `status`; the tasks that are left still go to a verifier."""
    if args.ack:
        edit_models(run, mwatch.acknowledge)
    try:
        state = read_models(run)
    except (OSError, ValueError) as exc:
        raise Refused(f"{MODELS_SEEN} cannot be read ({first_line(str(exc))}); a broken file starts over at the next run.py record") from None
    lines = []
    for tier, entry in state.items():
        lines.append(f"{tier}: {mwatch.name_of(entry)}")
        if change := entry["change"]:
            lines.append(f"  changed {run.zone_time(change['at'])}: {change['from']} -> {change['to']}"
                         + ("" if change["acked"] else "; not acknowledged (run.py models --ack)"))
        lines += [f"  {model}: {len(checked)} of {mwatch.CHECKED_TASKS} code tasks checked"
                  + (f"; {MODEL_CHECKED_NEXT}" if len(checked) >= mwatch.CHECKED_TASKS else "")
                  for model, checked in entry["models"].items() if checked is not None]
    run.text = "\n".join(lines or ["No model seen yet; run.py record notes them."]) + "\n"
    run.payload = {"tiers": state}


MANAGER_SESSIONS = "manager-sessions"  # in the run directory: the id of every Manager session that `record` found, one per line
# agent -> its part of the overhead; transcripts from before 0.56.0 carry the plugin's old name
MANAGER_AGENTS = {"rkit:manager": "manager", "rkit:pr-manager": "pr_manager",
                  "agentic-team:manager": "manager", "agentic-team:pr-manager": "pr_manager"}
AGENT_LINES = 20  # the first lines of a transcript, one of which names the session's agent


def note_manager_session(run):
    path, session = os.path.join(run.run_dir, MANAGER_SESSIONS), manager_session_id(run)
    if session and session not in read_lines(path):  # no `effect`: a command that starts over finds the line
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{session}\n")


def session_agent(path):
    """The agent that a session was started with (`claude --agent`), from the first lines of its transcript, or None."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        for _, line in zip(range(AGENT_LINES), fh):
            if '"agent-setting"' in line:
                with contextlib.suppress(ValueError, AttributeError):
                    return json.loads(line).get("agentSetting")
    return None


def manager_tokens(run, since):
    """{"manager" and "pr_manager": (tokens, sessions, models) or None} of this repository from `since` on, by the time of each
    message: one session can run for weeks. A session is of the agent it was started with; one that `record` noted and that
    names no agent is a Manager's, which took the role with the skill."""
    ids = read_lines(os.path.join(run.run_dir, MANAGER_SESSIONS)) | ({manager_session_id(run)} - {""})
    noted = {path for sid in ids if (path := find_transcript(run, run.root, sid, {"sessionId": sid})[0])}
    start, seen, found = since.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"), set(), {}
    for path in sorted(noted | set(glob.glob(os.path.join(glob.escape(transcript_folder(run.root)), "*.jsonl")))):
        part = MANAGER_AGENTS.get(session_agent(path)) or ("manager" if path in noted else None)
        if not part or os.path.getmtime(path) < since.timestamp():
            continue
        spent = [(m, inside) for m, inside in own_messages(path, seen)[0] if m["at"] and m["at"] >= start]
        if spent:
            total, sessions, models = found.get(part, (cst.add(), 0, set()))
            found[part] = (cst.add(total, *tokens_by_model([m for m, _ in spent]).values()), sessions + 1,
                           models | {m["model"] for m, inside in spent if m["model"] and not inside} - {mwatch.SYNTHETIC})
    return {part: found.get(part) for part in MANAGER_AGENTS.values()}


def cmd_cost(run, args):
    """`cost [--since 30d] [--by tier] [--json]`: the tokens of each task merged in the period, from the `cost` meta that the
    merge wrote, and the Manager's and pr-manager's share. Read only; no transcript of a task is read."""
    since, tasks = parse_since(args.since, run.run_dir), []
    try:
        checked = mwatch.checked_tasks(read_models(run))
    except (OSError, ValueError):  # `status` says so
        checked = set()
    for task in run.listing(("task",), STAGE_STATUSES):
        meta = task.get("meta") or {}
        cost = cst.readable(meta.get("cost"))
        ended = bool(meta.get("abandoned")) or task["status"] in FINISHED  # a task that closed outside git has no merged_at
        outcome = "merged" if meta.get("merged_at") else cost["outcome"] if cost and ended else None
        at = stamp_of(meta.get("merged_at") or (cost or {}).get("measured_at"))
        if outcome and at and at >= since:
            forced = task["id"] in checked and meta.get("risk") != "high" and not str(meta.get("verify_mode") or "").startswith("ci:")
            tasks.append({"id": task["id"], "outcome": outcome, "cost": cost, "forced": forced})
    result = cst.compute(tasks, args.by)
    result["overhead"] = {part: found and {"sessions": found[1], "models": sorted(found[2]), **cst.overhead(found[0], result["merged"])}
                          for part, found in manager_tokens(run, since).items()}
    run.payload = {"since": since.isoformat(), **result}
    run.text = cst.render(result, since.date().isoformat())
