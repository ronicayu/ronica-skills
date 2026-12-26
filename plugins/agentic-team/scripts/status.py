"""`status` and the daily digest of notices."""

import argparse
import datetime
import os
from zoneinfo import ZoneInfo

from adding import choice_text
from attempts import pending_verifier, readiness, unclosed
from decisions import shown_decisions
from lifecycle import (CHECKPOINT_LINE, FINISHED, ids_text, in_round, is_instance, is_worker_result, Refused, task_rows,
                       unmerged, wanted_attempt)
from notices import (digest_moment, digest_text, notice_next, NOTIFY_DIGEST, NOTIFY_DIGEST_PENDING, notify_lock,
                     NOTIFY_QUEUE, NOTIFY_SENT, queue_notice, read_queue)
from report_rules import FOLLOW_UP_LABELS, follow_ups
from sessions import arrived, RECORD_KINDS, Snapshot
from textutil import parse_since, table
from usage import MODEL_CHANGED_NEXT, model_changes


def cmd_notify_queue(run, args):
    """Show the queued notices, or --clear them (they count as sent), --add an all-done or blocked notice, or print
    the --digest. It sends nothing: the Manager sends the notices through notifications.skill."""
    modes = [bool(args.add), args.clear, args.digest]
    if sum(modes) > 1:
        raise Refused("give one of --add, --clear and --digest")
    if args.do and not args.add:
        raise Refused("--do goes with --add")
    if args.sent and not args.digest:
        raise Refused("--sent goes with --digest")
    if args.add:
        event, line = args.add
        if event not in ("all-done", "blocked"):
            raise Refused("--add takes all-done or blocked; the other events are queued by the command that causes them")
        if args.dry_run or event not in run.config["notifications"]["events"]:
            run.emit("notify-queue", None, None, None, f"{event} is not in notifications.events, or a dry run: not queued")
        # a blocked line notifies once, so a drain that finds the same blocker again stays quiet; a new reason notifies
        elif queue_notice(run, event, None, None, line, args.do or "", once=event == "blocked"):
            run.emit("notify-queue", None, None, None, f"queued {event}")
        else:
            run.emit("notify-queue", None, None, None, f"{event} with this line is already queued")
        return
    if args.digest:
        digest_command(run, args)
        return
    if args.clear:
        os.makedirs(run.run_dir, exist_ok=True)
        with notify_lock(run):  # the notices it prints are exactly the notices it clears: none queued meanwhile is lost
            items = read_queue(run)
            with open(os.path.join(run.run_dir, NOTIFY_SENT), "a", encoding="utf-8") as fh:
                fh.writelines(i["key"] + "\n" for i in items)
            open(os.path.join(run.run_dir, NOTIFY_QUEUE), "w").close()
    else:
        items = read_queue(run)
    for item in items:
        run.emit("notify", item.get("task"), item.get("attempt"), None, f"[{item['event']}] {item['line']}", notice_next(item))
    if not items:
        run.emit("notify-queue", None, None, None, "empty")


def digest_command(run, args):
    """--digest: print the digest of what happened since the last sent digest (the last day on the first run), once a day.
    The digest counts as made only after the Manager sends it and runs `--digest --sent`."""
    done, pending = os.path.join(run.run_dir, NOTIFY_DIGEST), os.path.join(run.run_dir, NOTIFY_DIGEST_PENDING)
    if run.config["notifications"]["digest"] != "daily":
        run.emit("notify-digest", None, None, None, "off; set notifications.digest = \"daily\" to get one")
        return
    if args.sent:
        if not os.path.isfile(pending):
            raise Refused("no digest waits to be marked as sent; run `notify-queue --digest` first")
        os.replace(pending, done)
        run.emit("notify-digest", None, None, None, "marked as sent")
        return
    zone = ZoneInfo(run.config["sessions"]["timezone"])
    now = datetime.datetime.now(datetime.timezone.utc)
    last = digest_moment(done)
    today = now.astimezone(zone).date().isoformat()
    if last and last.astimezone(zone).date().isoformat() == today:
        run.emit("notify-digest", None, None, None, f"already made for {today}")
        return
    cmd_status(run, argparse.Namespace(since=last.isoformat() if last else "1d", limit=10, mark=False, brief=False))
    payload, run.payload, run.text = run.payload, None, None
    if not run.dry_run:
        os.makedirs(run.run_dir, exist_ok=True)
        with open(pending, "w", encoding="utf-8") as fh:
            fh.write(now.isoformat(timespec="seconds") + "\n")
    run.emit("notify-digest", None, None, None, digest_text(today, payload), "send it, then run `run.py notify-queue --digest --sent`")


def last_checkpoint(rows):
    for row in reversed(rows):
        if m := CHECKPOINT_LINE.search(row.get("body") or ""):
            return m.group(1).strip()
    return None


def result_label(row):
    return row["status"] if row["kind"] == "task" else f"{row['kind']} {row['status']}"


def workflow_picks(run, since, snap):
    """Rows (instance, workflow, how it was chosen) of the workflow instances picked since `since` whose pick was unsure, whose
    rule changed the work, or that the owner overrode: what the operator reads after the fact."""
    rows = []
    parents = sorted({t["parent"] for t in snap.by_id.values() if (t.get("meta") or {}).get("stage") and t.get("parent") is not None})
    for task in (run.show(pid) for pid in parents):  # the instances of the stage tasks that the snapshot holds; a parent has a computed status, so it is not in the snapshot itself
        record = (task.get("meta") or {}).get("workflow_record")
        if not (is_instance(task) and isinstance(record, dict) and record.get("picked_at")):
            continue
        if datetime.datetime.fromisoformat(record["picked_at"].replace("Z", "+00:00")) < since:
            continue
        pick = record.get("pick") or {}
        changed = [a for a in record.get("rules") or [] if a.get("action") in ("moved", "forced-with")]
        if not (pick.get("unsure") or changed or record.get("overrides")):
            continue
        text = choice_text(pick, record.get("rules") or []).lstrip("; ") + "".join(
            f"; overridden {o['from']} -> {o['to']} by {o['by']}" for o in record.get("overrides") or [])
        rows.append((f"#{task['id']}", f"{record.get('workflow')} {task['title']}", text))
    return rows


BRIEF_SECTIONS = ("in_flight", "waiting", "verdict_not_closed", "failed", "awaiting_merge", "decisions")  # status --brief: work not yet closed, and open decisions


def cmd_status(run, args):
    since = parse_since(args.since, run.run_dir)
    snap = Snapshot(run, ready=not args.brief)
    if not snap.by_id:
        raise Refused(f"project '{run.project}' has no tasks (check the name with `tg projects`)")
    summary = {} if args.brief else run.tg("report", "--since", since.date().isoformat()) or {}  # brief: no report
    done, in_flight, waiting, failed, closing, unmerged_rows, attempts = [], [], [], [], [], [], []
    gitlab = (run.pr_mode and any(unmerged(t) and (t.get("meta") or {}).get("pr") for t in snap.closed)
              and run.host_class()[0].prefix == "!")
    for task in [] if args.brief else snap.done:  # brief: done work is not computed
        meta = task.get("meta") or {}
        tid = f"#{task['id']}"
        stamp = None
        if task.get("done_at"):
            stamp = datetime.datetime.fromisoformat(task["done_at"].replace("Z", "+00:00"))
        if stamp and stamp >= since:
            attempt = wanted_attempt(task)
            if attempt:
                attempts.append(attempt)
            verifiers = task_rows(snap.rows(task["id"]), attempt, "verify")
            tokens = " / ".join(str(meta["tokens"]).split("/", 1)) if meta.get("tokens") else None
            done.append((tid, task["title"], run.zone_time(meta.get("started_at")), run.zone_time(task.get("done_at")), tokens,
                         meta.get("verdict"), verifiers[-1]["author"] if verifiers else None))
    for task in snap.closed:
        meta = task.get("meta") or {}
        if unmerged(task):
            mark = "!" if gitlab else "#"
            request = f"{mark}{meta['pr']}" if meta.get("pr") else None
            unmerged_rows.append((f"#{task['id']}", task["title"], meta.get("verdict_ref"), request, meta.get("verdict")))
    for task in snap.in_progress:
        meta = task.get("meta") or {}
        tid = f"#{task['id']}"
        rows = snap.rows(task["id"])
        listed = [r for r in rows if r["kind"] not in RECORD_KINDS]
        last = result_label(listed[-1]) if listed else None
        checkpoint = last_checkpoint(rows)
        attempt = meta.get("attempt")
        verifier = pending_verifier(task, rows)
        if meta.get("abandoned"):
            failed.append((tid, task["title"], meta.get("abandoned"), attempt, last, checkpoint))
        elif verifier:
            in_flight.append((tid, task["title"], verifier.get("name"), verifier.get("model"), attempt,
                              run.zone_time(meta.get("started_at")), last, f"verifier {verifier.get('name')} has filed no result; "
                              "run.py record checks it"))
        elif unclosed(task):
            closing.append((tid, task["title"], meta.get("verdict"), attempt, last))
        elif arrived(task, rows):
            waiting.append((tid, task["title"], last, meta.get("session"), checkpoint))
        else:
            session = meta.get("session") or ("not managed" if attempt is None else None)
            in_flight.append((tid, task["title"], f"{session} ({meta.get('round')} round)" if in_round(task) else session,
                              meta.get("model"), attempt,
                              run.zone_time(meta.get("started_at")), last, checkpoint))
    changes = summary.get("changes") or {}
    change_text = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in changes.items() if v) or "no changes"
    decisions = [(f"#{d['id']} {d['title']}", (d.get("meta") or {}).get("decider"), d.get("due"),
                  ids_text([b for b in d.get("blocks") or [] if b not in snap.by_id or snap.by_id[b]["status"] not in FINISHED]))
                 for d in shown_decisions(snap.decisions)]
    free, waits = snap.ready_tasks()
    ready = [(f"#{i}", snap.by_id[i]["title"] + (" (needs refine)" if readiness(run, snap.by_id[i]) else ""))
             if i in snap.by_id else (f"#{i}", "") for i in free]
    ready += [(f"#{c}", f"waits: dependency #{d} not merged") for c, d in waits]
    counts = {}
    for rows in [] if args.brief else snap.results.values():
        for row in rows:
            at = row.get("at")
            if not (at and is_worker_result(row)):
                continue
            if datetime.datetime.fromisoformat(at.replace("Z", "+00:00")) >= since:
                for label, _ in follow_ups(row.get("body")):
                    counts[label] = counts.get(label, 0) + 1
    follow = [(label, counts[label]) for label in (*FOLLOW_UP_LABELS, "unlabelled") if counts.get(label)]
    mean = round(sum(attempts) / len(attempts), 2) if attempts else None
    limit = args.limit
    flight_headers = ["Task", "Title", "Session", "Model", "Attempt", "Started", "Last result", "Checkpoint"]
    done_headers = ["Task", "Title", "Started", "Done", "Tokens out / in", "Verdict", "Verified by"]
    picks = [] if args.brief else workflow_picks(run, since, snap)
    sections = [
        ("done", "Done since last report", done_headers, done),
        ("in_flight", "In flight", flight_headers, in_flight),
        ("waiting", "Waiting for verification or triage", ["Task", "Title", "Result", "Session", "Checkpoint"], waiting),
        ("verdict_not_closed", "Verdict recorded, not closed", ["Task", "Title", "Verdict", "Attempt", "Last result"], closing),
        ("failed", "Failed or abandoned", ["Task", "Title", "Abandoned", "Attempt", "Last result", "Checkpoint"], failed),
        ("awaiting_merge", "Closed, awaiting merge", ["Task", "Title", "Commit", "Request", "Verdict"], unmerged_rows),
        ("decisions", "Open decisions", ["Decision", "Decider", "By", "Blocks"], decisions),
        ("ready", "Ready", ["Task", "Title"], ready),
        ("follow_ups", "Follow-ups by label", ["Label", "Lines"], follow),
    ]
    if picks:  # shown only when a workflow was picked or changed in the period, so a project without workflows sees no change
        sections.append(("workflow_picks", "Workflow picks and rule changes", ["Instance", "Workflow", "Choice"], picks))
    overall = str(summary.get("overall", "unknown")).upper()
    out = [f"# Status: {run.project}\n"]
    if not args.brief:
        out.append(f"Overall: {overall}. Since {since:%Y-%m-%d %H:%M} UTC: {change_text}.\n")
    changed = model_changes(run)
    out += [f"Model changed: {text}. Next: {MODEL_CHANGED_NEXT}.\n" for text in changed]
    shown = [s for s in sections if s[0] in BRIEF_SECTIONS] if args.brief else sections
    for key, title, headers, rows in shown:
        out.append(f"## {title} ({len(rows)})\n")
        out.append(table(headers, rows, 10 if key == "ready" else limit))
    if args.brief:
        run.text = "\n".join(out) + "\n"
        run.payload = {"project": run.project, **({"model_changes": changed} if changed else {}),
                       **{key: [dict(zip(headers, row)) for row in rows] for key, _, headers, rows in shown}}
        return
    out.append("Follow-ups by label counts the lines of the worker reports filed in the period. "
               + (f"Attempts per task done in the period: mean {mean:.2f} over {len(attempts)} "
                  f"task{'' if len(attempts) == 1 else 's'}." if attempts else
                  "Attempts per task done in the period: no task done."))
    for key in ("risks", "issues", "asks"):
        items = summary.get(key) or []
        if items:
            out.append(f"Taskgraph {key}: {len(items)}. See `tg report`.")
    out.append("Token counts cover each session's own transcript only, not its sub-agents; run.py cost counts them too.")
    run.text = "\n".join(out) + "\n"
    run.payload = {"project": run.project, "overall": overall, "since": since.isoformat(), "changes": changes,
                   **({"model_changes": changed} if changed else {}),
                   **{key: [dict(zip(headers, row)) for row in rows] for key, _, headers, rows in sections},
                   "attempts": {"tasks": len(attempts), "mean": mean}}
    if args.mark:
        os.makedirs(run.run_dir, exist_ok=True)
        with open(os.path.join(run.run_dir, "last-report"), "w") as fh:
            fh.write(datetime.datetime.now(datetime.timezone.utc).isoformat())
