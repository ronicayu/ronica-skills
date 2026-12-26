"""`verify` and `revise`."""

import contextlib
import os
import sys

import cleanup_rules as cleanrules
import delivery_rules as drules
import verify_rules as vrules
from attempts import premise_gate, refuse_unready, revise_findings, revision_possible, verify_kind, worker_for
from briefing import render, render_revision, verifier_settings, write_brief
from cleanup import drop_base, prepare_base, scratch_root
from config import verifier_model
from delivery import delivery_context, DeliveryShell
from effects import effect
from launching import mark_launching, rerun_of
from lifecycle import next_phase
from mailfiles import clear_report, ignore_reports, report_path
from pulls import publish
from roles import role_size_warning, verify_role
from runtime import find_transcript
from sessions import (busy_rows, check_cap, claude_line, cwd_in, fill_session_ids, note_failed_start, record_row,
                      session_entry, session_options, start_session, started_or_cleaned, status_reason, stop_kept,
                      stopped_ids, transition, verifier_over)
from task_facts import CheckShell, verify_context
from textutil import first_line
from worktrees import add_worktree, branch_at, drift_warning, push_cwd


def cmd_verify(run, args):
    tid = args.id
    task = run.show(tid)
    if rerun_of(run, "verify", tid, args):
        return
    vrules.verify(task, verify_context(run), VerifyShell(run, task), args)


def cmd_revise(run, args):
    task = run.show(args.id)
    vrules.revise(task, verify_context(run), VerifyShell(run, task), args)


class VerifyShell(CheckShell, DeliveryShell):
    """What verify_rules asks of the repository, the code host, the sessions and Taskgraph, for one task."""

    def verify_kind(self, strict=True):
        return verify_kind(self.run, self.task, strict=strict)

    def verify_role(self):
        return verify_role(self.run, self.task)

    def worker_for(self, attempt, result):
        return worker_for(self.run, self.task["id"], attempt, result, self.task)

    def next_phase(self, event):
        return next_phase(self.task, event)

    def sessions(self):
        return self.run.sessions()

    def verifier_over(self, s):
        return verifier_over(self.run, s)

    def busy_rows(self, kind, attempt, rows):
        return busy_rows(self.run, self.task["id"], kind, attempt, rows)

    def stopped_ids(self):
        return stopped_ids(self.run)

    def has_folder(self, folder):
        return os.path.isdir(self._folder(folder))

    def has_task_worktree(self):
        return os.path.isdir(self._worktree())

    def has_transcript_of(self, folder, entry):
        row = {"sessionId": entry["sessionId"], "id": entry["id"]}
        return bool(find_transcript(self.run, self._folder(folder), entry["id"], row)[0])

    def works_in(self, s, folder):
        return cwd_in(s.cwd, os.path.realpath(self._folder(folder)))

    def worktree_folders(self):
        return sorted(os.listdir(self.run.wt_dir)) if os.path.isdir(self.run.wt_dir) else []

    def verifier_branches(self, attempt):
        stem = f"worktree-verify-{self.task['id']}-{attempt}"
        return self.run.git("branch", "--list", "--format=%(refname:short)", stem, f"{stem}-*", check=False).stdout.split()

    def dirty_reason(self, folder):
        return status_reason(self.run, self._folder(folder))[0]

    def head_in(self, folder):
        return self._git_in(folder, "rev-parse", "HEAD").stdout.strip()

    def full_sha_of(self, ref):
        out = self.run.git("rev-parse", "--verify", "-q", f"{ref}^{{commit}}", check=False)
        return out.stdout.strip() if out.returncode == 0 else None

    def branch_at(self, attempt, worker, head):
        return branch_at(self.run, self.task["id"], attempt, worker, head)

    def runs(self, branch, head, name):
        return self.run.host().runs(branch, head, name)

    def verifier_model(self, tier):
        return verifier_model(self.run.config, tier)

    def revision_possible(self, rows):
        return revision_possible(self.run, self.task, rows)

    def revise_findings(self, rows):
        return revise_findings(self.task, rows)

    def premise_gate(self, rows, args):
        return premise_gate(self.run, self.task, rows, args)

    def command_line(self, folder, name, model, effort):
        return claude_line(self.run, folder, name, model, effort, verifier_settings(self.run))

    def resume_options(self, name, model, effort):
        return session_options(self.run, name, model, effort, verifier_settings(self.run))

    def render_verify(self, attempt, name, ref, worker, role, seat, vbase, base_fail=None):
        return render(self.run, self.task, "verify", attempt, name, ref=ref, worker=worker, role=role, seat=seat,
                      vbase=vbase, base_fail=base_fail)

    def render_revision(self, attempt, revision, name, folder, old, new, worker, findings, role):
        return render_revision(self.run, self.task, attempt, revision, name, folder, old, new, worker, findings, role)

    def base_folder(self, folder, name):
        return cleanrules.base_folder(folder, name, self.task["id"], self.run.wt_dir, scratch_root(self.run))

    def drift_warning(self, folder, ref):
        return drift_warning(self.run, folder, ref, branch=False)

    def session_entry(self, attempt, name, folder, said, model, since):
        return session_entry(self.run, self.task["id"], "verify", attempt, name, folder, said, model, since=since)

    def wait_for_exit(self, s):
        return drules.wait_for_exit(self, s)

    def publish(self, branch, head):
        return publish(self.run, self.task, branch, head, stop=True)

    def push_commit(self, head, name, expect):
        return self.run.host().push(head, name, expect, push_cwd(self.run, self.task["id"], head))

    def dispatch(self, branch, name):
        return self.run.host().dispatch(branch, name)

    def checkout(self, folder, ref):
        out = self._git_in(folder, "checkout", "-q", "--detach", ref)
        return out.returncode == 0, first_line(out.stderr or out.stdout)

    def prepare_base(self, path, sha):
        return prepare_base(self.run, path, sha)

    def write_brief(self, name, text):
        return write_brief(self.run, name, text)

    def start_session(self, folder, name, model, effort, text):
        return start_session(self.run, folder, name, model, effort, text, verifier_settings(self.run))

    def record_resumed(self, attempt, s, new):
        return drules.record_resumed(self.task, self, "verify", attempt, s, new)

    def file_message(self, attempt, kind, by, status, body):
        return drules.file_message(self.task, self, attempt, kind, by, status, body)

    def deliver(self, row, name):
        return drules.deliver(self.task, delivery_context(self.run), self, row, name=name)

    def transition(self, event, unset=(), **meta):
        transition(self.run, self.task, event, unset=unset, **meta)

    def fill_session_ids(self):
        fill_session_ids(self.run, self.task)

    def refuse_unready(self):
        refuse_unready(self.run, self.task)

    def role_size_warning(self, role, attempt):
        role_size_warning(self.run, self.task, role, attempt)

    def check_cap(self, dry_run):
        check_cap(self.run, dry_run)

    def ignore_reports(self):
        ignore_reports(self.run)

    def stop_verifiers(self, attempt, why):
        stop_kept(self.run, self.task, attempt, why, only=("verify",))

    def record_row(self, s, attempt):
        record_row(self.run, self.task, s, attempt)

    def note_failed_start(self):
        note_failed_start(self.run, self.task["id"])

    def add_worktree(self, name, ref):
        add_worktree(self.run, name, ref)

    def move_branch(self, branch, ref):
        self.run.git("branch", "-f", branch, ref, check=False)

    def drop_base(self, path):
        drop_base(self.run, path)
        with contextlib.suppress(OSError):
            os.rmdir(os.path.dirname(path))  # the scratch folder, when nothing else is in it

    def clear_report(self, folder, name):
        clear_report(report_path(self.run, folder, name))

    def archive_report(self, name, number):
        old = report_path(self.run, f"task-{self.task['id']}", name)
        effect()
        if os.path.lexists(old):
            os.replace(old, old[:-len(".md")] + f".r{number}.md")

    def mark_launching(self, entry):
        mark_launching(self.run, self.task, "verify", entry)

    def started_or_cleaned(self, name, ref, exc, created):
        started_or_cleaned(self.run, self.task["id"], name, ref, exc, created)

    def error_line(self, text):
        print(text, file=sys.stderr)

    def put(self, text):
        print(text, end="")
