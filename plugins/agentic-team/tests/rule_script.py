"""The scripted `ops` that every rule test uses, and the test case that checks it.

A Script stands for the shell of one Protocol. It refuses a method that the Protocol does not declare and a call that
does not fit the signature, logs every call in order, gives an ask its prepared answer, and writes into the task what
run.py writes for an act. A phase comes from lifecycle.TRANSITIONS, so an event that the table refuses raises here as it
does in run.py. A Case fails when an answer was never asked for."""
import copy
import inspect
import json
import sys
import unittest

import rule_boundaries

sys.path.insert(0, rule_boundaries.SCRIPTS)

import events  # noqa: E402
import lifecycle  # noqa: E402

SCRIPTS_MADE = []  # the scripts of the case that runs now
PHASE_ASKS = ("next_phase", "phase_after")  # answered from the table; a case gives no answer
# Acts that write nothing into a task dict: they reach git, the host, sessions, files or other tasks' questions, or what
# they write depends on what run.py finds there. An act that is not here needs a `_wrote_<name>` method.
NO_WRITE = frozenset("""abort_merge add_worktree archive_report carry_thread check_can_deliver check_cap
check_dependencies_merged check_ready check_request_branch check_verify_mode cleanup clear_address clear_report
count_model_check create_worktree deliver_messages drop_base drop_verifier_folders error_line escalation_hint fail
fetch_branch fetch_request_branch fill_session_ids first_time_held flush follow_request forget_sessions forget_stopped
hold_back_writes ignore_reports ignore_scratch ignore_session_folders lock_task mark_checked move_branch note_resumed
post_verdict prune_worktrees put merge_branch refresh_gate refuse_closed refuse_unready remove_worktree_by_force
report_ready report_tokens reset_worktree restore_head restore_lost_sessions restore_sessions role_size_warning
say_verified set_label settle_launch show_brief show_dry_command started_or_cleaned stash_leftovers stop_kept stop_live
stop_session stop_verifiers stop_workers sync_orders wait warn_long_role commit_all commit_stopped commit_wip
 remember_check stash add_result withdraw_question
abandon add_dependency end_approval drop_decision_notices drop_events drop_proof drop_scratch drop_task edit_task
finish_task mark_cancelling queue_notice remove_dependency remove_task stop_attempt take_out withdraw_hold
drop_scratch_base delete_scratch forget_reads drop_folder_base remove_proof set_meta open_approval write_notes ask_owner
make_wait edit_notes mark_done mark_seen mark_warned record_state start_unless_closed""".split())


def methods(protocol):
    """{name: function} of the methods that `protocol` declares."""
    return {name: value for cls in reversed(protocol.__mro__) for name, value in vars(cls).items()
            if callable(value) and not name.startswith("_")}


def acts(protocol):
    return {name for name, value in methods(protocol).items() if inspect.signature(value).return_annotation is None}


def without(answers, drop):
    """`answers` without the asks that `drop` names, for the case that stops before them."""
    names = set(drop.split())
    assert names <= set(answers), f"no such default answer: {names - set(answers)}"
    return {k: v for k, v in answers.items() if k not in names}


def snapshot(value):
    """A copy of the containers of an argument, so that a later change does not change the log."""
    if isinstance(value, dict):
        return {k: snapshot(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)) and type(value) in (list, tuple):
        return type(value)(snapshot(v) for v in value)
    return value


class Like:
    """Equal to an object with these attributes: a call's argument that a case cannot build again."""

    def __init__(self, **attributes):
        self.attributes = attributes

    def __eq__(self, other):
        return all(getattr(other, name, None) == value for name, value in self.attributes.items())

    def __repr__(self):
        return f"Like({self.attributes})"


class Script:
    """The `ops` of a rule test for `task`, with the methods of `protocol`. `log` holds every call as (name,
    arguments...), with the keyword arguments in a last dict. An answer that is an exception is raised; a function is
    called with the arguments. An ask with no answer fails; an act needs none. `say` takes no answer."""

    say_in_full = False  # log a `say` as every parameter of the signature, defaults applied

    def __init__(self, task, protocol, /, **answers):
        self.methods = methods(protocol)
        assert not set(answers) - set(self.methods), f"not a method of {protocol.__name__}: {set(answers) - set(self.methods)}"
        assert not set(answers) & {"say", *PHASE_ASKS}, "say and the phase asks take no answer"
        self.acts = acts(protocol)
        self.task, self.answers, self.log, self.asked = task, answers, [], set()
        SCRIPTS_MADE.append(self)

    def __getattr__(self, name):
        if name not in self.__dict__.get("methods", {}):
            raise AttributeError(name)
        signature = inspect.signature(self.methods[name])

        def call(*args, **kw):
            bound = signature.bind(self, *args, **kw)
            if name == "say" and self.say_in_full:
                bound.apply_defaults()
                self.log.append(snapshot((name, *list(bound.arguments.values())[1:])))
            else:
                self.log.append(snapshot((name, *args, *([kw] if kw else []))))
            act = name in self.acts
            if name in self.answers:
                self.asked.add(name)
                answer = self.answers[name]
                if callable(answer) and not isinstance(answer, BaseException):
                    answer = answer(*args, **kw)
                if isinstance(answer, BaseException):
                    raise answer
            elif name in PHASE_ASKS:
                answer = lifecycle.next_phase(self.task, *args, **kw)
            elif name == "read_task" and "tid" not in signature.parameters:
                answer = self.task
            elif name == "together":
                return self._together()
            elif act:
                answer = None
            else:
                raise AssertionError(f"the rule asked {name}{args}, which this case does not expect")
            self._mirror(name, act, answer, args, kw)
            return answer
        return call

    def _together(self):
        script = self

        class Together:
            def __enter__(self):
                return None

            def __exit__(self, kind, *rest):
                if kind is None:
                    script.log.append(("end-together",))

        return Together()

    def _mirror(self, name, act, answer, args, kw):
        wrote = getattr(type(self), f"_wrote_{name}", None)
        if wrote is None:
            assert not act or name in NO_WRITE, f"rule_script does not know what the act {name} writes"
            return
        if not act:
            kw = {**kw, "answer": answer}
        wrote(self, *args, **kw)

    # ------------------------------------------------------------- what run.py writes into a task dict

    def _meta(self, task=None):
        return (self.task if task is None else task).setdefault("meta", {})

    def _set(self, values, unset=()):
        values = copy.deepcopy(values or {})
        if "phase" in values:
            current = lifecycle.stored_phase(self.task)
            assert values["phase"] == current or any(
                before == current and after == values["phase"] for (before, _), after in lifecycle.TRANSITIONS.items()
            ), f"no transition goes from phase {current} to {values['phase']}"
        self._meta().update(values)
        for key in unset or ():
            self._meta().pop(key, None)

    def _transition(self, event, unset=(), task=None, **meta):
        task = self.task if task is None else task
        self._meta(task).update(copy.deepcopy(meta), phase=lifecycle.next_phase(task, event))
        for key in unset:
            self._meta(task).pop(key, None)

    def _wrote_say(self, event, *args, **kw):
        assert event in events.EVENTS, f"event {event!r} is not in scripts/events.py"

    def _wrote_write(self, meta=None, unset=None):
        self._set(meta, unset)

    def _wrote_edit_meta(self, meta):
        self._set(meta)

    def _wrote_edit_args(self, args, unset):
        self._set({k: json.loads(v) for k, v in (a.split("=", 1) for a in args if "=" in a)}, unset)

    def _wrote_drop_mailbox(self):
        for key in ("mailbox", "mailbox_ids"):
            self._meta().pop(key, None)

    def _wrote_record_tokens(self, value):
        self._meta()["tokens"] = value

    def _wrote_start_task(self):
        self.task["status"] = "in_progress"

    def _wrote_advance(self, event, unset=(), **meta):
        self._transition(event, unset, **meta)

    def _wrote_transition(self, event, unset=(), **meta):
        self._transition(event, unset, **meta)

    def _wrote_keep_hold(self, hold):
        self._meta()["merge_hold"] = copy.deepcopy(hold)

    def _wrote_record_row(self, session, attempt):
        if session.recorded or not session.sid:
            return
        entry = {"id": session.sid, "kind": session.kind, "attempt": session.attempt or attempt,
                 "name": getattr(session, "label", "") or session.name or session.wtname, "worktree": session.wtname}
        revision = lifecycle.revision_of(self.task)
        self._meta()["sessions"] = [*(self._meta().get("sessions") or []),
                                    {**entry, **({"revision": revision} if revision else {})}]
        session.recorded, session.attempt = True, entry["attempt"]

    def _wrote_record_resumed(self, attempt, s, new, answer=None):
        if answer:
            self._meta()["sessions"] = [*(self._meta().get("sessions") or []), copy.deepcopy(answer)]

    def _wrote_file_message(self, attempt, kind, by, status, body, answer=None):
        meta = self._meta()
        meta["mailbox"] = {**(meta.get("mailbox") or {}), str(answer["id"]): {
            "kind": kind, "attempt": attempt, "via": "pending", "filed": "now", "at": "now"}}
        ids = meta.get("mailbox_ids") or {}
        meta["mailbox_ids"] = {**ids, str(attempt): [*ids.get(str(attempt), []), answer["id"]]}

    def _wrote_write_approval(self, decision, **meta):
        self._meta(decision).update(copy.deepcopy(meta))

    def _wrote_close_approval(self, decision, text, outcome, by):
        self._meta(decision).update(approval_state="done", approval_outcome=outcome, approved_by=by)
        decision["status"] = "done"

    def _wrote_mark_launching(self, entry):
        self._meta()["launching"] = {"attempt": entry.get("attempt"), "at": "now", "event": "verify",
                                     "entry": copy.deepcopy(entry), "keep": [], "unset": [], "seen": []}

    def _wrote_note_failed_start(self):
        mark = self._meta().get("launching")
        if isinstance(mark, dict):
            mark["failed"] = True

    def _wrote_clear_mark(self):
        self._meta().pop("launching", None)

    def _wrote_mark_merge(self, *args, **kw):
        bound = inspect.signature(self.methods["mark_merge"]).bind(self, *args, **kw).arguments
        batch = bound.get("batch")
        self._meta(bound.get("task"))["merge_requested"] = {
            "head": bound["head"], "by": bound["by"], **({"batch": copy.deepcopy(batch)} if batch else {})}

    def _wrote_unmark_merge(self, task):
        self._meta(task).pop("merge_requested", None)

    def _wrote_mark_merged(self, by, pushed=None, unset=(), landed=None, **extra):
        if pushed is not None:
            extra["pushed"] = pushed
        meta = self._meta()
        if not meta.get("merged_at"):
            unset = (*unset, "merge_requested")
            fields = {"merged_at": "now", "merged_by": by, **extra}
            if meta.get("abandoned"):
                self._set(fields, unset)
            else:
                self._transition("merged", unset, **fields)
        elif extra:
            self._set(extra)
        self._wrote_finish_merged()
        self._wrote_drop_ci_refs()

    def _wrote_finish_merged(self):
        if not self._meta().get("abandoned"):
            self._transition("merged")
        self._wrote_clear_gate()
        self.task["status"] = "done"

    def _wrote_drop_ci_refs(self):
        self._meta().pop("ci_refs", None)

    def _gate(self, gate):
        if self.task.get("status") != "done":
            self._meta()["gates"] = {**(self._meta().get("gates") or {}), lifecycle.MERGE_GATE: gate}

    def _wrote_branch_gate(self, branch):
        self._gate({"label": f"merge of {branch}"})

    def _wrote_gate(self, number, url=None):
        if lifecycle.task_phase(self.task) == "awaiting_merge":
            held = (lifecycle.merge_gate(self.task) or {}).get("ref")
            self._gate({"label": f"PR #{number}", **({"ref": url or held} if url or held else {})})

    def _wrote_request_gate(self, number, url):
        self._wrote_gate(number, url)

    def _wrote_clear_gate(self):
        gates = self._meta().get("gates")
        if gates:
            gates.pop(lifecycle.MERGE_GATE, None)
            if not gates:
                self._meta().pop("gates")


class Case(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        SCRIPTS_MADE.clear()

    def tearDown(self):
        for ops in SCRIPTS_MADE:
            self.assertEqual(set(ops.answers) - ops.asked, set(), "answers that the rule never asked for")

    def refused(self, call):
        """(message, code) of the refusal that `call()` raises."""
        with self.assertRaises(lifecycle.Refused) as caught:
            call()
        return str(caught.exception), caught.exception.code
