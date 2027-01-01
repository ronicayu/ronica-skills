"""TaskShell, what the shells of a task share, and the small shells that several commands need: the task's commits and CI, and the commit of a stopped session's work."""

import os

import record_rules as recrules
import request_rules as rrules
import verify_rules as vrules
from attempts import escalation_hint, NO_PREMISE, ROUND_KINDS, unlabelled_failure
from lifecycle import retry_next, task_branch, unlabelled_next, verdict_of, VERIFY_WT
from runtime import find_transcript, request_branch, task_worktree
from sessions import idle_and_filed, transition
from textutil import commit_text, first_line
from worktrees import commit_of, detached_or_wrong, is_ancestor, registered_worktrees


VERIFY_SKILL = os.path.join(".claude", "skills", "verify", "SKILL.md")


def record_context(run):
    return recrules.RecordContext(lambda number: run.host().label(number), run.pr_mode, run.root, run.config["rounds"]["cap"],
                                  run.config["rounds"]["verify"], run.config["verify"]["keep_sessions_minutes"], run.readonly,
                                  run.dry_run, run.sweep, tuple(ROUND_KINDS))


class TaskShell:
    """What the shells of a task share: its worktree, rows, branch and output."""

    def __init__(self, run, task, snap=None):
        self.run, self.task, self.snap, self.tid = run, task, snap, (task or {}).get("id")

    def _worktree(self):
        return task_worktree(self.run, self.tid)

    def has_worktree(self):
        return os.path.isdir(self._worktree())

    def worktree_registered(self):
        return os.path.realpath(self._worktree()) in registered_worktrees(self.run)

    def worktree_head(self):
        """The commit of the worktree, or "" when git cannot tell."""
        return self.run.git("rev-parse", "HEAD", cwd=self._worktree(), check=False).stdout.strip()

    def current_head(self):
        return self.run.git("rev-parse", "HEAD", cwd=self._worktree()).stdout.strip()

    def reset_worktree(self, sha):
        self.run.git("reset", "--keep", sha, cwd=self._worktree())

    def transition(self, event, unset=(), **meta):
        transition(self.run, self.task, event, unset=unset, **meta)

    def idle_and_filed(self, attempt, rows, session):
        return idle_and_filed(self.run, self.tid, attempt, rows, session)

    def has_transcript(self, session):
        return bool(find_transcript(self.run, self._worktree(), session.sid, session.row)[0])

    def read_request(self, number):
        return self.run.host().pr(number)

    def round_needed(self, kind, head, p):
        return ROUND_KINDS[kind](self.run, self.task, head, p)

    def say(self, event, detail, next=None, attempt=None, session=None):
        self.run.emit(event, self.tid, attempt, session, detail, next)

    def write(self, meta=None, unset=None):
        """Set the `meta` keys and remove the `unset` keys."""
        if unset is None:
            self.run.set_meta(self.task, **meta)
        elif meta is None:
            self.run.unset_meta(self.task, *unset)
        else:
            self.run.write_meta(self.task, unset=unset, **meta)

    def commit_of(self, ref):
        return commit_of(self.run, ref)

    def request_branch(self):
        return request_branch(self.run, self.task)

    def target(self):
        return self.run.target(self.task)

    def remote_head(self, branch):
        seen = self.run.git("ls-remote", self.run.config["merge"]["remote"], f"refs/heads/{branch}", check=False)
        found = seen.stdout.split()
        return rrules.RemoteHead(seen.returncode == 0, found[0] if found else "", first_line(seen.stderr))

    def valid_branch_name(self, name):
        return self.run.git("check-ref-format", "--branch", name, check=False).returncode == 0

    def rows(self):
        return self.run.results_for(self.task["id"])

    def add_row(self, kind, attempt, by, status, body):
        return self.run.add_result(self.task["id"], kind, attempt, by, status, body)

    def retry_next(self, attempt, mode=None, lead=""):
        return retry_next(self.task["id"], attempt, mode, lead=lead, task=self.task)


def refuse_bad_request_branch(run, task):
    rrules.check_request_branch(task, run.config["verify"]["ci_ref_prefix"], TaskShell(run, task))


class CheckShell(TaskShell):
    """What the rules about a task's commits and CI ask, for the commands that need no verifier: brief, record, close, round."""

    def _folder(self, folder):
        return os.path.join(self.run.wt_dir, folder)

    def _git_in(self, folder, *args):
        return self.run.git(*args, cwd=self._folder(folder), check=False)

    def is_task_folder(self, folder):
        wt = self._worktree()
        return os.path.realpath(self._folder(folder)) == os.path.realpath(wt) and os.path.isdir(wt)

    def changed_files(self, folder):
        return self._git_in(folder, "status", "--porcelain").stdout.splitlines()

    def stash(self, label):
        out = self.run.git("stash", "push", "--include-untracked", "-m", label, cwd=self._worktree(), check=False)
        return out.returncode == 0, first_line(out.stderr or out.stdout)

    def is_ancestor(self, commit, head):
        return is_ancestor(self.run, commit, head)

    def merge_base(self, head, ref):
        out = self.run.git("merge-base", head, ref, check=False)
        return out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else None

    def target_ref(self):
        return self.run.target_ref(self.task)

    def commit_has(self, ref, path):
        return self.run.git("cat-file", "-e", f"{ref}:{path}", check=False).returncode == 0

    def main_checkout_file(self, path):
        found = os.path.join(self.run.root, path)
        return found if os.path.isfile(found) else None

    def delete_branch(self, name):
        return self.run.host().delete_branch(name)

    def escalation_hint(self, attempt, row):
        escalation_hint(self.run, self.task, attempt, row)


def verify_base(run, task, head):
    return vrules.verify_base(task, CheckShell(run, task), head)


def verify_skill(run, ref):
    return vrules.verify_skill(verify_context(run), CheckShell(run, None), ref)


def stash_leftovers(run, task, attempt):
    vrules.stash_leftovers(task, CheckShell(run, task), attempt)


def drop_ci_refs(run, task):
    vrules.drop_ci_refs(task, verify_context(run), CheckShell(run, task))


def ci_target(run, task, rows):
    return vrules.ci_target(task, verify_context(run), CheckShell(run, task), rows)


def ci_evaluate(run, task, rows, attempt, name, head, pr_branch, runs):
    return vrules.ci_evaluate(task, verify_context(run), CheckShell(run, task), rows, attempt, name, head, pr_branch, runs)


def emit_verified(run, tid, attempt, row, kind, task):
    vrules.emit_verified(task, verify_context(run), CheckShell(run, task), attempt, row, kind)


class SalvageShell(TaskShell):
    """What record_rules.commit_stopped asks of a task's worktree."""

    def file_result(self, kind, attempt, status, body, author="manager", key=None):
        return self.run.add_result(self.tid, kind, attempt, author, status, body, key=key)

    def current_branch(self, required):
        return self.run.git("branch", "--show-current", cwd=self._worktree(), check=required).stdout.strip()

    def changed_files(self):
        return self.run.git("status", "--porcelain", cwd=self._worktree()).stdout.rstrip("\n")

    def commit_wip(self, message):
        self.run.git("add", "-A", cwd=self._worktree())
        neutral = self.run.config["merge"]["neutral_requests"]
        self.run.git("commit", "-q", "-m", commit_text(message, neutral), cwd=self._worktree())

    def branch_fix(self, on):
        rel = f".claude/worktrees/task-{self.tid}"
        return detached_or_wrong(self.run, self._worktree(), rel, on, task_branch(self.tid))


def commit_stopped(run, tid, attempt, rows, sessions, task):
    recrules.commit_stopped(task, record_context(run), SalvageShell(run, task), attempt, rows, sessions)


def verify_mode(run, task):
    return vrules.verify_mode(task, run.pr_mode)


def verify_context(run):
    verify, merge = run.config["verify"], run.config["merge"]
    return vrules.VerifyContext(
        pr_mode=run.pr_mode, json=run.json, remote=merge["remote"], ci_ref_prefix=verify["ci_ref_prefix"], seat=verify["seat"],
        seat_wait_minutes=verify["seat_wait_minutes"], keep_sessions_minutes=verify["keep_sessions_minutes"],
        verifier_by_tier=bool(run.config["models"]["verifier_by_tier"]), skill=VERIFY_SKILL,
        skill_name=VERIFY_SKILL.replace(os.sep, "/"), verify_worktree=VERIFY_WT, no_premise=NO_PREMISE,
        unlabelled_failure=unlabelled_failure, unlabelled_next=unlabelled_next, verdict_of=verdict_of)
