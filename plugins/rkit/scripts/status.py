"""`status` and the daily digest of notices."""

import argparse
import os
from zoneinfo import ZoneInfo

import status_rules as statrules
from add_rules import choice_text
from attempts import pending_verifier, readiness, unclosed
from clock import now_utc
from decision_rules import shown_decisions
from lifecycle import Refused
from notices import (digest_moment, NOTIFY_DIGEST, NOTIFY_DIGEST_PENDING, notify_lock, NOTIFY_QUEUE, NOTIFY_SENT, queue_notice,
                     read_queue)
from sessions import arrived, RECORD_KINDS, Snapshot
from textutil import parse_since
from usage import MODEL_CHANGED_NEXT, model_changes


def cmd_notify_queue(run, args):
    """Show the queued notices, or --clear them (they count as sent), --add an all-done or blocked notice, or print
    the --digest. It sends nothing: the Manager sends the notices through notifications.skill."""
    statrules.check_queue_options(args.add, args.do, args.clear, args.digest, args.sent)
    if args.add:
        event, line = args.add
        wanted = not args.dry_run and event in run.config["notifications"]["events"]
        queued = wanted and queue_notice(run, event, None, None, line, args.do or "", once=statrules.notifies_once(event))
        run.emit("notify-queue", None, None, None, statrules.added_text(event, wanted, queued))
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
    for line in statrules.queue_lines(items):
        run.emit(*line)


def digest_command(run, args):
    """--digest: print the digest of what happened since the last sent digest (the last day on the first run), once a day.
    The digest counts as made only after the Manager sends it and runs `--digest --sent`."""
    done, pending = os.path.join(run.run_dir, NOTIFY_DIGEST), os.path.join(run.run_dir, NOTIFY_DIGEST_PENDING)
    if run.config["notifications"]["digest"] != "daily":
        run.emit("notify-digest", None, None, None, statrules.DIGEST_OFF)
        return
    if args.sent:
        if not os.path.isfile(pending):
            raise Refused("no digest waits to be marked as sent; run `notify-queue --digest` first")
        os.replace(pending, done)
        run.emit("notify-digest", None, None, None, "marked as sent")
        return
    now = now_utc()
    today, since = statrules.digest_today(digest_moment(done), now, ZoneInfo(run.config["sessions"]["timezone"]))
    if since is None:
        run.emit("notify-digest", None, None, None, f"already made for {today}")
        return
    cmd_status(run, argparse.Namespace(since=since, limit=10, mark=False, brief=False))
    payload, run.payload, run.text = run.payload, None, None
    if not run.dry_run:
        os.makedirs(run.run_dir, exist_ok=True)
        with open(pending, "w", encoding="utf-8") as fh:
            fh.write(now.isoformat(timespec="seconds") + "\n")
    run.emit("notify-digest", None, None, None, statrules.digest_text(today, payload), statrules.DIGEST_NEXT)


def status_facts(run, args):
    """Read what `status` shows. The code host is named only when a request is shown, for that starts git."""
    since = parse_since(args.since, run.run_dir)
    snap = Snapshot(run, ready=not args.brief)
    if not snap.by_id:
        raise Refused(f"project '{run.project}' has no tasks (check the name with `tg projects`)")
    report = {} if args.brief else run.tg("report", "--since", since.date().isoformat()) or {}
    request_mark = run.host_class()[0].prefix if run.pr_mode and statrules.names_a_request(snap.closed) else "#"
    started = [statrules.Started(task, rows, pending_verifier(task, rows), unclosed(task), arrived(task, rows))
               for task in snap.in_progress for rows in [snap.rows(task["id"])]]
    free, waits = snap.ready_tasks()
    unscoped = {i for i in free if i in snap.by_id and readiness(run, snap.by_id[i])}
    instances = [] if args.brief else [run.show(pid) for pid in statrules.picked_parents(snap.by_id.values())]
    return statrules.StatusFacts(
        project=run.project, since=since, brief=args.brief, limit=args.limit, report=report, by_id=snap.by_id, done=snap.done,
        closed=snap.closed, started=started, results=snap.results, decisions=shown_decisions(snap.decisions), free=free, waits=waits,
        unscoped=unscoped, instances=instances, model_changes=model_changes(run), model_next=MODEL_CHANGED_NEXT,
        request_mark=request_mark, record_kinds=RECORD_KINDS, zone_time=run.zone_time, choice_text=choice_text)


def cmd_status(run, args):
    if args.mark and args.brief:
        raise Refused("--mark saves the start of the next full report; run status --mark without --brief")
    run.text, run.payload = statrules.status_view(status_facts(run, args))
    if args.mark:
        os.makedirs(run.run_dir, exist_ok=True)
        with open(os.path.join(run.run_dir, "last-report"), "w") as fh:
            fh.write(now_utc().isoformat())
