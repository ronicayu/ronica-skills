"""Changes to work in flight: `stage` (escalate, downgrade, replace, cancel, expand), `abandon`, `drop`, `cleanup`. The rules, and
the order of their acts, are in adjust_rules.py and ending_rules.py."""

import argparse
import contextlib
import os
import time

import adjust_rules as arules
import board as brd
import ending_rules as erules
import host as codehost
import workflows as wfl
from adding import choice_text, cmd_add, create_stage, matching_rules_for_paths, plan_with_rules
from attempts import pending_verifier, ref_ids
from cleanup import (drop_proof, drop_scratch, drop_verifier_folders, remove_scratch, scratch_folders, scratch_root,
                     task_folders, tree_stats)
from decisions import close_approval, meta_pairs, RISK_RANK, STAGE_STATUSES, workflow_lock
from delivery import carry_thread
from holds import clear_merge_gate, withdraw_hold
from launching import settle_locked
from lifecycle import Refused
from mailfiles import drop_mailbox, ignore_reports, ignore_scratch
from notices import drop_notices, queue_notice
from roles import load_workflows, role_status
from sessions import (idle_and_filed, own_sessions, record_row, restore_lost_sessions, stop_kept, stop_session, task_lock,
                      transition)
from stages import instance_stages, orphan_note, stage_approve, stage_recheck, stage_rechoose, stage_split
from task_facts import drop_ci_refs, SalvageShell
from textutil import human_bytes
from usage import try_cost


class AttemptShell(SalvageShell):
    """What ending_rules asks of git, claude and Taskgraph for one task, and does to them."""

    def rows(self):
        return self.run.results_for(self.tid)

    def sessions(self, kind=None, attempt=None):
        return own_sessions(self.run, self.tid, kind, attempt)

    def idle_and_filed(self, attempt, rows, session):
        return idle_and_filed(self.run, self.tid, attempt, rows, session)

    def pending_verifier(self, rows):
        return pending_verifier(self.task, rows)

    def restore_lost_sessions(self):
        restore_lost_sessions(self.run, self.task)

    def now(self):
        return self.run.now()

    def worktree(self):
        return self._worktree()

    def ignore_reports(self):
        ignore_reports(self.run)

    def ignore_scratch(self):
        ignore_scratch(self.run)

    def stop_kept(self, attempt, why):
        stop_kept(self.run, self.task, attempt, why)

    def stop_session(self, sid, check=True):
        stop_session(self.run, sid, check=check)

    def record_row(self, session, attempt):
        record_row(self.run, self.task, session, attempt)

    def forget_sessions(self):
        self.run._sessions = None

    def add_result(self, attempt, status, body):
        self.run.add_result(self.tid, "task", attempt, "manager", status, body)

    def carry_thread(self, attempt):
        carry_thread(self.run, self.task, attempt)

    def transition(self, event):
        transition(self.run, self.task, event)

    def edit_args(self, args, unset):
        self.run.edit_args(self.tid, args, unset)

    def edit_meta(self, meta):
        self.run.edit_meta(self.tid, **meta)

    def drop_task(self, why):
        self.run.board.drop_task(self.tid, why)
        try:
            self.run.board.flush()
        except brd.Conflict:
            raise
        except codehost.HostError as e:
            refusal = erules.needed_by_others(self.tid, str(e))
            if refusal is None:
                raise
            raise Refused(refusal) from None

    def withdraw_hold(self, why):
        withdraw_hold(self.run, self.task, why)

    def clear_gate(self):
        clear_merge_gate(self.run, self.task)

    def cost(self, outcome):
        return try_cost(self.run, self.task, outcome)

    def drop_mailbox(self):
        drop_mailbox(self.run, self.task, history=False)

    def drop_verifier_folders(self):
        return drop_verifier_folders(self.run, self.task)

    def drop_scratch(self):
        drop_scratch(self.run, self.task, folder_gone=False)

    def drop_proof(self):
        drop_proof(self.run, self.task, folder_gone=False)

    def drop_ci_refs(self):
        drop_ci_refs(self.run, self.task)

    def task_folders(self):
        return task_folders(self.run, self.tid)

    def request_label(self, number):
        return self.run.label(number)

    def orphan_note(self):
        return orphan_note(self.run, self.run.show(self.tid))


class StageShell:
    """What adjust_rules asks of Taskgraph and the workflow files for one workflow instance, and does to them."""

    def __init__(self, run, instance, node):
        self.run, self.instance, self.node = run, instance, node

    def read_task(self, tid):
        return self.run.show(tid)

    def rows(self, tid):
        return self.run.results_for(tid)

    def now(self):
        return self.run.now()

    def catalog(self):
        return load_workflows(self.run)

    def library_stage(self, catalog, kind, sid):
        return wfl.library_stage(catalog.library, kind, sid)

    def unlisted_workflow(self, name):
        return wfl.Workflow(name, "", "project")

    def parse_plan(self, body):
        return wfl.parse_plan(body)

    def adhoc_workflow(self, catalog, listed):
        return wfl.adhoc_workflow(listed, catalog.library, role_status(self.run))

    def build_plan(self, workflow):
        return wfl.build_plan(workflow, [], [])

    def rule_kind(self, workflow, kind):
        return wfl.rule_kind(workflow, kind)

    def plan_with_rules(self, catalog, workflow, rules, with_, skip):
        return plan_with_rules(catalog, workflow, rules, with_, skip)

    def matching_rules(self, paths, area):
        return matching_rules_for_paths(self.run, paths, area)

    def choice_text(self, applied):
        return choice_text({"answers": None}, applied)

    def check_escalation(self, part):
        return erules.escalation_check(part, AttemptShell(self.run, part))

    def stop_attempt(self, part, check):
        erules.stop_for_escalation(part, check, AttemptShell(self.run, part))

    def abandon(self, tid, mode, why):
        cmd_abandon(self.run, argparse.Namespace(id=tid, mode=mode, why=why))

    def mark_cancelling(self):
        self.run.cancelling = {*getattr(self.run, "cancelling", set()), self.instance}

    def children(self):
        return [c["id"] for c in self.run.tg("ls", "--parent", str(self.instance)) or []]

    def create_stage(self, stage, making, created, decisions, entries):
        maker = argparse.Namespace(title=self.node["title"], depends=making.depends, priority=self.node.get("priority"))
        return create_stage(self.run, maker, making.workflow, stage, making.plan, self.instance, created, decisions, entries, making.passed,
                            making.risk, making.rules, making.scope, making.verify, making.why, making.acceptance,
                            self.run.config["workflow_policy"]["design_dir"], wfl.slug(self.node["title"]),
                            f"root stage of workflow instance #{self.instance}", depends=making.upstream, origin=making.origin,
                            extra=making.extra)

    def create_replacement(self, old, depends, independent, meta):
        return cmd_add(self.run, argparse.Namespace(
            title=old["title"], notes=old.get("notes"), depends=depends, blocks=[], independent=independent, parent=self.instance, type=None,
            start=None, due=None, promised=None, priority=old.get("priority"), workflow=None, quiet=True, meta=meta))

    def remove_task(self, tid):
        self.run.tg("rm", str(tid))

    def add_dependency(self, tid, on):
        self.run.tg("dep", "add", str(tid), str(on))

    def remove_dependency(self, tid, on):
        self.run.tg("dep", "rm", str(tid), str(on))

    def edit_task(self, tid, **meta):
        self.run.edit_meta(tid, **meta)

    def finish_task(self, tid):
        self.run.board.done(tid)
        self.run.marked_done.append(tid)

    def take_out(self, tid, replaced_by):
        self.run.board.edit(tid, meta={"replaced_by": replaced_by}, parent=None)

    def close_approval(self, decision, text, state):
        close_approval(self.run, decision, text, state=state)

    def drop_decision_notices(self, decisions):
        drop_notices(self.run, "decision", set(decisions))

    def queue_notice(self, event, line, do):
        queue_notice(self.run, event, self.instance, None, line, do)

    def event_count(self):
        return len(self.run.events)

    def drop_events(self, since):
        del self.run.events[since:]

    def say(self, event, detail, next=None):
        self.run.emit(event, self.instance, None, None, detail, next)


class CleanupShell:
    """What the rules of `cleanup` ask of the scratch folders and Taskgraph."""

    def __init__(self, run):
        self.run = run

    def forget_sessions(self):
        self.run._sessions = None

    def scratch_folders(self):
        return scratch_folders(self.run)

    def known_tasks(self):
        return {t["id"] for t in self.run.listing(statuses=STAGE_STATUSES)}  # every status

    def folder_stats(self, name):
        try:
            return tree_stats(os.path.join(scratch_root(self.run), name))
        except OSError:
            return None

    def read_task(self, tid):
        return self.run.show(tid)

    def sessions_of(self, tid):
        return own_sessions(self.run, tid)

    def clock(self):
        return time.time()

    def remove_scratch(self, tid, name):
        return remove_scratch(self.run, tid, name)

    def say(self, event, detail, task=None):
        self.run.emit(event, task, None, None, detail)


def adjust_context(run):
    policy = run.config["workflow_policy"]
    return arules.AdjustContext(policy["max_adjustments"], policy["max_replacements"], tuple(run.config.get("workflow_rule") or []), RISK_RANK,
                                ref_ids)


def end_context(run):
    return erules.EndContext(run.pr_mode, run.root)


ACTIONS = {"approve": stage_approve, "split": stage_split, "recheck": stage_recheck, "rechoose": stage_rechoose}
ADJUSTMENTS = {"escalate": arules.escalate, "downgrade": arules.downgrade, "replace": arules.replace, "cancel": arules.cancel,
               "expand": arules.expand}


def adjust_stage(run, args):
    node, record, found = instance_stages(run, args)
    asked = arules.StageOptions(args.stage, args.before, args.why, args.rule, args.from_row, args.workflow, args.with_, args.skip,
                                meta_pairs(args.meta))
    ADJUSTMENTS[args.action](arules.Instance(args.id, node, record, found), asked, adjust_context(run), StageShell(run, args.id, node))


def cmd_stage(run, args):
    """`stage <instance> approve|split <stage>`: answer a stage's approval, or split a splittable stage into parts.
    `recheck` matches the hard rules again; `rechoose <workflow>` replaces the stages that have not started. The mid-flight
    changes (W4): `escalate <type> --before <stage>`, `downgrade <stage>`, `replace <stage>`, `cancel` and `expand`.

    Lock order is the one `record` takes: the task locks, then the workflow lock. Every action takes the locks of the
    instance's stage tasks first (they are re-entrant within the command) and settles their launch marks: an open task
    with a mark can have a live worker, and no action may read it as not started."""
    arules.refuse_without_stage(args.action, args.stage)
    with contextlib.ExitStack() as stack:
        locked = sorted(c["id"] for c in run.listing(parent=args.id))
        for child in locked:
            stack.enter_context(task_lock(run, child))
            settle_locked(run, child)
        stack.enter_context(workflow_lock(run))
        arules.refuse_changed_tasks(args.id, locked, sorted(c["id"] for c in run.listing(parent=args.id)))
        ACTIONS.get(args.action, adjust_stage)(run, args)


def cmd_abandon(run, args):
    why = erules.abandon_why(args.why, args.mode)
    task = run.show(args.id)
    erules.abandon(task, args.mode, why, end_context(run), AttemptShell(run, task))


def cmd_drop(run, args):
    why = erules.drop_why(args.why)
    task = run.show(args.id)
    erules.drop(task, why, end_context(run), AttemptShell(run, task))


def cmd_cleanup(run, args):
    erules.cleanup_scratch(args.scratch, args.older_than, args.apply, human_bytes, CleanupShell(run))
