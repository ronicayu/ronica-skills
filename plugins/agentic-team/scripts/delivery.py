"""Messages between the Manager and a session: answer, steer, delivery and resumption."""

import mailbox as mbx
import os
import time

import delivery_rules as drules
from attempts import refuse_unless_running
from briefing import mailbox_command, worker_settings, write_hooks_config
from config import ConfigError, resolve_model
from decisions import CUSTOM, decided_in_rows, decision_rows, parse_answer
from effects import effect, poll_pause, ReadOnlyWrite
from lifecycle import DECISION_CARD, strip_comments
from mailfiles import ignore_scratch
from pulls import RequestShell
from roles import choose
from runtime import find_transcript, Session
from sessions import (attempt_file, BACKGROUNDED, forget_stopped, new_row, own_sessions, plugin_field, restore_lost_sessions,
                      session_options, stop_session)
from textutil import minutes_since, read_text, utc_stamp


def cmd_answer(run, args):
    task = run.show(args.id)
    drules.answer(task, delivery_context(run), DeliveryShell(run, task), args)


def cmd_steer(run, args):
    drules.refuse_finding_steer(args.id, args.kind)
    task = run.show(args.id)
    drules.steer(task, delivery_context(run), DeliveryShell(run, task), args)


def carry_thread(run, task, attempt):
    drules.carry_thread(task, DeliveryShell(run, task), attempt)


def mailbox_events(run, task, attempt, th, deliver_ok=True):
    return drules.mailbox_events(task, delivery_context(run), DeliveryShell(run, task), attempt, th, deliver_ok)


def rowless_session(run, task, attempt):
    return drules.rowless_session(task, DeliveryShell(run, task), attempt)


def wait_for_exit(run, s):
    return drules.wait_for_exit(DeliveryShell(run, {"id": s.task_id}), s)


def decision_answer_text(run, node):
    ctx = drules.DeliveryContext(pending_minutes=0, ask_due_minutes=0, **decision_readers())  # reads the rows only
    return drules.decision_answer_text(ctx, DeliveryShell(run, node), node)


def deliver(run, task, row, interrupt=False, name=None):
    return drules.deliver(task, delivery_context(run), DeliveryShell(run, task), row, interrupt=interrupt, name=name)


def delivery_context(run):
    messaging = run.config["messaging"]
    return drules.DeliveryContext(pending_minutes=messaging["pending_minutes"], ask_due_minutes=messaging["ask_due_minutes"],
                                  **decision_readers())


def decision_readers():
    return {"decision_card": DECISION_CARD, "custom": CUSTOM, "strip_comments": strip_comments, "parse_answer": parse_answer,
            "decided_in_rows": decided_in_rows}


class DeliveryShell(RequestShell):
    """What delivery_rules asks of the sessions, the files of the run and Taskgraph, for one task."""

    def refuse_unless_running(self):
        return refuse_unless_running(self.run, self.task)

    def sessions_of(self, kind, attempt=None):
        return own_sessions(self.run, self.task["id"], kind, attempt)

    def session(self, row, tie):
        return Session({**row, "cwd": os.path.join(self.run.wt_dir, row["cwd"])}, self.run.wt_dir, {row["id"]: tie})

    def worktree(self):
        return self._worktree()

    def has_worktree(self):
        return os.path.isdir(self._worktree())

    def has_transcript(self, s):
        return bool(find_transcript(self.run, self._worktree(), s.sid, s.row)[0])

    def agent_row(self, sid):
        return next((r for r in self.run.agents() if isinstance(r, dict) and r.get("id") == sid), None)

    def read_address(self, attempt):
        return mbx.read_addr(attempt_file(self.run, self.task["id"], attempt, "addr"))

    def inbox_command(self, attempt):
        return mailbox_command(self.run, self.task["id"], attempt, "inbox")

    def minutes_since(self, stamp):
        return minutes_since(stamp)

    def now(self):
        return utc_stamp()

    def clock(self):
        return time.time()

    def tier_choice(self):
        return choose(self.run, self.task, strict=False).tier

    def tier_model(self, tier):
        try:
            return resolve_model(self.run.config, tier)
        except ConfigError:
            return None

    def worker_options(self, name, model, effort, attempt):
        write_hooks_config(self.run, self.task["id"], attempt)
        return session_options(self.run, name, model, effort, worker_settings(self.run, self.task["id"], attempt))

    def plugin_field(self):
        return plugin_field()

    def new_row(self, folder, since, exclude):
        return new_row(self.run, os.path.join(self.run.wt_dir, folder), since, exclude)

    def read_text(self, path):
        return read_text(path)

    def show(self, node):
        return self.run.show(node)

    def decision_rows(self, node):
        return decision_rows(self.run, node)

    def post(self, path, text, token):
        effect()
        return mbx.post_line(path, text, token)

    def resume(self, session_id, options, prompt, cwd):
        out = self.run.claude("--bg", "--resume", session_id, *options, prompt, check=False,
                              cwd=os.path.join(self.run.wt_dir, cwd))
        match = BACKGROUNDED.search(out.stdout)
        return drules.Resumed(out.returncode == 0, out.stdout, out.stderr, match.group(1) if match else None)

    def restore_sessions(self):
        restore_lost_sessions(self.run, self.task)

    def check_can_deliver(self):
        if self.run.readonly:
            raise ReadOnlyWrite("a message waits for delivery")

    def ignore_scratch(self):
        ignore_scratch(self.run)

    def stop_session(self, sid):
        stop_session(self.run, sid, check=False)

    def wait(self, seconds):
        poll_pause(seconds, [self.task["id"]])

    def clear_address(self, attempt):
        effect()
        path = attempt_file(self.run, self.task["id"], attempt, "addr")
        if os.path.lexists(path):
            os.remove(path)

    def forget_sessions(self):
        self.run._sessions = None

    def forget_stopped(self, sid):
        forget_stopped(self.run, sid)

    def note_resumed(self, attempt):
        self.run.resumed.add((self.task["id"], attempt))
