"""The queue of operator notices that events add to and the Manager sends."""

import datetime
import hashlib
import json
import mailbox as mbx
import os

from effects import effect


NOTIFY_QUEUE = "notify-queue.jsonl"  # in the run directory: operator notices that events queued and the Manager has not sent
NOTIFY_SENT = "notify-sent"  # in the run directory: the key of each notice that was sent, one per line, so an event never notifies twice
NOTIFY_DIGEST = "notify-digest"  # in the run directory: when the last daily digest was made and sent (ISO time, UTC)
NOTIFY_DIGEST_PENDING = "notify-digest.pending"  # in the run directory: when the printed digest was made; `--digest --sent` makes it the last
NOTIFY_LOCK = "notify-queue.lock"  # in the run directory: held while the queue is read, appended to or cleared
NOTIFY_OF_EMIT = {"abandoned": "abandon", "push-failed": "push-failed", "pr-closed": "pr-closed"}  # emit event -> notifications.events name
NOTIFY_LEAD = {"abandon": "Task #{task} abandoned {detail}", "push-failed": "Task #{task}: {detail}", "pr-closed": "Task #{task}: {detail}"}
NOTIFY_DO = {"abandon": "decide whether to redo the task or drop it, and tell the Manager",
             "push-failed": "fix the push on the machine, or tell the Manager to retry",
             "pr-closed": "reopen the request on the host, or tell the Manager to redo or drop the task"}


def notice_key(event, task, attempt, line):
    return hashlib.sha1(f"{event}\0{task}\0{attempt}\0{line}".encode()).hexdigest()[:16]


def read_queue(run):
    """The queued notices, oldest first. A line that is not a JSON object is skipped."""
    items = []
    try:
        with open(os.path.join(run.run_dir, NOTIFY_QUEUE), encoding="utf-8") as fh:
            for line in fh:
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict) and "key" in item:
                    items.append(item)
    except OSError:
        pass
    return items


def key_file(run, name):
    """The keys in a file of the run directory, one per line; a missing file has none."""
    try:
        with open(os.path.join(run.run_dir, name), encoding="utf-8") as fh:
            return {line.strip() for line in fh if line.strip()}
    except OSError:
        return set()


def sent_keys(run):
    return key_file(run, NOTIFY_SENT)


def notify_lock(run):
    return mbx.locked(os.path.join(run.run_dir, NOTIFY_LOCK))


def queue_notice(run, event, task, attempt, line, do, default=None, due=None, once=True):
    """Queue one operator notice. Nothing is queued in a dry run, for an event that notifications.events leaves out,
    or for a key already queued. With `once`, a key that an earlier clear recorded as sent is skipped too; the
    key covers the event, task, attempt and line, so a new failure (a new head, a new reason) notifies again.
    Returns True when it queued the notice. run.py sends nothing: the Manager sends the queue (run playbook, step 6)."""
    if run.dry_run or event not in run.config["notifications"]["events"]:
        return False
    key = notice_key(event, task, attempt, line)
    os.makedirs(run.run_dir, exist_ok=True)
    with notify_lock(run):  # the check and the append are one step: two commands never queue the same notice, and a clear never drops one
        if key in {i["key"] for i in read_queue(run)} or (once and key in sent_keys(run)):
            return False
        effect()  # the queue file is an outside effect: the Board's writes go first, and a restart after it is not allowed
        with open(os.path.join(run.run_dir, NOTIFY_QUEUE), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"key": key, "event": event, "task": task, "attempt": attempt, "line": line, "do": do,
                                 "default": default, "due": due, "at": run.now()}, ensure_ascii=False) + "\n")
    return True


def drop_notices(run, event, tasks):
    """Remove the queued notices of `event` about these tasks, unsent: what they ask is no longer true. Returns how many."""
    if run.dry_run:
        return 0
    with notify_lock(run):
        items = read_queue(run)
        keep = [i for i in items if not (i["event"] == event and i.get("task") in tasks)]
        if len(keep) != len(items):
            with open(os.path.join(run.run_dir, NOTIFY_QUEUE), "w", encoding="utf-8") as fh:
                fh.writelines(json.dumps(i, ensure_ascii=False) + "\n" for i in keep)
    return len(items) - len(keep)


def digest_moment(path):
    """The time written in a digest file (an aware datetime), or None when the file is missing or unreadable."""
    try:
        with open(path, encoding="utf-8") as fh:
            moment = datetime.datetime.fromisoformat(fh.read().strip())
    except (OSError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=datetime.timezone.utc)
