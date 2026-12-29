"""The rules of a decision (scripts/decision_rules.py), with scripted answers in place of Taskgraph, the clock and the
Manager's inbox: no test here starts a process.
Run: "$PY" plugins/rkit/tests/run_parallel.py (all tests, in parallel)"""

import ast
import contextlib
import datetime
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rule_boundaries  # noqa: E402
import rule_script  # noqa: E402

import answers  # noqa: E402
import decision_rules as rules  # noqa: E402
import decisions  # noqa: E402
from lifecycle import Refused  # noqa: E402

OPTIONS = [{"key": "A", "label": "Migrate first"}, {"key": "B", "label": "Ship first"}]
NOON = datetime.datetime(2026, 12, 3, 12, 0, tzinfo=datetime.timezone.utc)
PAST, LATER = "2026-12-03T11:00:00Z", "2026-12-03T13:00:00Z"
AT = "2026-12-01T09:00:00Z"
CLOCK, NOW = ("clock",), ("now",)
OPERATOR = "an operator decision needs "
EXAMPLE = ('. Example: run.py add "<question>" --type decision --meta decider=operator --option A="<label>" --option B="<label>" '
           '--recommend A --default B --long-term "A, because <reason>" --due-at 2026-12-03T18:00 --context-file <file> --blocks <ids>')


def read_time(value, did):
    return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


class Script(rule_script.Script):
    """A refusal inside a `repairable` block ends the block, as the shell has it."""

    def repairable(self):
        return contextlib.suppress(Refused)


def node(did=7, status="open", notes="", **meta):
    return {"id": did, "type": "decision", "status": status, "title": "Migrate?", "notes": notes, "parent": 3,
            "meta": {"decider": "operator", "options": OPTIONS, "default": "B", **meta}}


def approval(state="open", level="human", status="open", **meta):
    return {"id": 7, "type": "decision", "status": status, "title": "Approve spec", "notes": "Approval of stage spec.", "parent": 3,
            "meta": {"decider": "operator", "approval_state": state, "approval_level": level, "approval_stage": "spec", **meta}}


def fields(choice="A", via="cli", at=AT, **more):
    return {"choice": choice, "via": via, "at": at, **more}


def row(rid, status="DECIDED", task=7, kind="decision", **answer):
    answer = answer or {"choice": "A", "label": "Migrate first"}
    return {"id": rid, "task_id": task, "kind": kind, "status": status, "body": rules.answer_body(fields(**answer))}


CUSTOM_ROW = row(20, choice="custom", custom="Export first.")
REPLANNED_ROW = row(21, "REPLANNED", choice="replanned", via="manager", plan="The plan.")


def state(rid, choice="A", by="operator", **more):
    return ("record_state", {"decided_choice": choice, "decided_by": by, "decided_at": AT, "decided_row": rid, **more})


# ------------------------------------------------------------------ texts

class TextTest(rule_script.Case):
    def test_a_payload_has_every_key(self):
        self.assertEqual(rules.answer_payload("refused", "no", reason="identity"),
                         {"state": "refused", "needs_replan": False, "delivery": None, "row": None, "winner": None, "message": "no",
                          "reason": "identity"})

    def test_the_line_of_a_payload_names_the_row_and_the_delivery_when_there_is_a_row(self):
        self.assertEqual(rules.answer_line(rules.answer_payload("recorded", "Recorded", row=4, delivery="socket")),
                         "recorded: Recorded (row #4, delivery socket)")
        self.assertEqual(rules.answer_line(rules.answer_payload("refused", "no")), "refused: no")

    def test_an_outcome_carries_its_code_and_payload(self):
        payload = rules.answer_payload("closed", "gone")
        out = rules.Outcome(4, payload)
        self.assertEqual((str(out), out.code, out.payload), ("gone", 4, payload))

    def test_a_text_loses_its_control_characters_and_a_long_or_nul_one_is_refused(self):
        self.assertEqual(rules.clean_text("  a\r\nb\rc\td\x07\x1b \n", "the note"), "a\nb\nc\td")
        self.assertEqual(rules.clean_text(" " + "x" * 4000 + " ", "the note"), "x" * 4000)
        self.assertEqual(self.refused(lambda: rules.clean_text("a\0b", "the note")), ("the note holds a NUL byte", 2))
        self.assertEqual(self.refused(lambda: rules.clean_text("x" * 4001, "the note")), ("Too long: 4,001 of 4,000 characters.", 2))

    def test_the_body_of_a_row_reads_back_as_its_fields(self):
        empty = {"label": None, "note": None, "custom": None, "plan": None}
        for given, body in (
                (fields(label="Migrate\n first", note="soon\n\nChoice: B"),
                 f"Choice: A\nLabel: Migrate first\nVia: cli\nAt: {AT}\nNote:\n    soon\n    \n    Choice: B\n"),
                (fields("custom", custom="Neither.\nNote:"), f"Choice: custom\nVia: cli\nAt: {AT}\nCustom:\n    Neither.\n    Note:\n"),
                (fields("replanned", plan="The plan."), f"Choice: replanned\nVia: cli\nAt: {AT}\nPlan:\n    The plan.\n"),
                (fields(label="", note=None), f"Choice: A\nVia: cli\nAt: {AT}\n")):
            with self.subTest(body):
                self.assertEqual(rules.answer_body(given), body)
                want = {**empty, **{k: v or None for k, v in given.items()}}
                if want["label"]:
                    want["label"] = "Migrate first"
                self.assertEqual(rules.parse_answer(body), want)

    def test_a_row_that_run_py_did_not_write_is_read_as_far_as_it_goes(self):
        nothing = dict.fromkeys(("choice", "label", "via", "at", "note", "custom", "plan"))
        self.assertEqual(rules.parse_answer(None), nothing)
        self.assertEqual(rules.parse_answer("Choice: A\nChoice: B\nNote:\n    one\n\n    two\nprose\n    not a note\n"),
                         {**nothing, "choice": "A", "note": "one\n\ntwo"})
        self.assertEqual(rules.parse_answer("Note: on the same line\n  Choice: A\nCustom:\n")["custom"], "")

    def test_the_summary_of_a_row(self):
        for given, text in ((fields(), "A"), (fields(label="Ship\nit"), "A: Ship it"),
                            (fields("custom", custom="x\n" + "y" * 200), "custom: x " + "y" * 118)):
            with self.subTest(text):
                self.assertEqual(rules.row_summary(given), text)

    def test_the_notes_take_the_answer_once(self):
        choice, custom = fields(label="Migrate first", note="soon"), fields("custom", custom="Neither.")
        for old, given, notes in (
                ("", choice, "Decided #5: A: Migrate first\nsoon"), ("Why.", fields(), "Decided #5: A\n\n---\nWhy."),
                (" \n", choice, "Decided #5: A: Migrate first\nsoon"), ("Decided #5: A\n\n---\nWhy.", choice, None),
                ("Why. Decided #5: A", fields(), "Decided #5: A\n\n---\nWhy. Decided #5: A"),
                ("", custom, "Custom answer #5:\nNeither."), ("Why.\n", custom, "Why.\n\n---\nCustom answer #5:\nNeither."),
                ("Why.\n\n---\nCustom answer #5:\nNeither.", custom, None)):
            with self.subTest(old=old, choice=given["choice"]):
                self.assertEqual(rules.answer_notes({"notes": old}, 5, given), notes)
        self.assertEqual(rules.answer_notes({}, 5, fields()), "Decided #5: A")

    def test_the_message_says_how_the_answer_reaches_the_manager(self):
        offline = " · Manager offline: picked up at the next drain"
        blocked = "Recorded · Tasks stay blocked until the Manager re-plans"
        for word, waits, text in (("socket", False, "Recorded · Delivered to the Manager"), ("queued", False, "Recorded" + offline),
                                  ("failed", True, blocked + offline), ("socket", True, blocked + " · Delivered to the Manager")):
            with self.subTest(word, waits=waits):
                self.assertEqual(rules.delivery_message(word, waits), text)


# ------------------------------------------------------------------ the question

class QuestionTest(rule_script.Case):
    def test_the_options_are_the_valid_ones_of_the_meta_or_the_one_of_an_approval(self):
        approve = [{"key": "approve", "label": "Approve"}]
        for name, given, options in (
                ("options", node(), OPTIONS), ("none", {"id": 1}, []), ("not a list", node(options="A"), []),
                ("malformed entries", node(options=["A", {"label": "x"}, {"key": ""}, {"key": 3}, OPTIONS[0]]), OPTIONS[:1]),
                ("an approval", approval(), approve), ("an approval with options", approval(options=OPTIONS), OPTIONS)):
            with self.subTest(name):
                self.assertEqual(rules.decision_options(given), options)

    def test_the_default_of_a_notice_is_the_label_of_its_option_or_its_text(self):
        for default, text in (("B", "Ship first"), ("hold", "hold"), (None, None)):
            with self.subTest(default):
                self.assertEqual(rules.default_text(node(default=default)), text)

    def test_an_approval_whose_stage_has_not_merged_is_not_shown(self):
        shown = [node(), approval(), {"id": 9}]
        self.assertEqual(rules.shown_decisions([*shown, approval("pending")]), shown)

    def test_the_line_of_a_waiting_decision_has_the_link_of_its_card(self):
        self.assertEqual(rules.waiting_line(7, "Migrate?", rules.decision_link("https://h/t/?project=x&a=#/plan", "a b", 7)),
                         "Decision #7 needs you: Migrate? (https://h/t/?a=&project=a%20b#/decisions/7)")
        self.assertEqual(rules.waiting_line(7, "Migrate?", rules.decision_link("", "demo", 7)), "Decision #7 needs you: Migrate?")


class FieldsTest(rule_script.Case):
    FULL = dict(option=["A=Migrate first", "B= Ship first "], detail=["A=costs a day"], recommend="A", default="B",
                long_term=" A, because it lasts. ", due_at="2026-12-03T18:00", due=None, context_file=None, notes="Why we ask.")

    def read(self, given=None, zone="Asia/Singapore", files=None, **args):
        return rules.decision_fields(types.SimpleNamespace(**{**self.FULL, **args}), given or {}, zone, (files or {}).__getitem__)

    def missing(self, text, given=None, **args):
        self.assertEqual(self.refused(lambda: self.read(given, **args)), (OPERATOR + text + EXAMPLE, 2))

    WANT = {"options": [{"key": "A", "label": "Migrate first", "detail": "costs a day"}, {"key": "B", "label": "Ship first"}],
            "recommended": "A", "default": "B", "long_term": "A, because it lasts.", "asked_by": {"session": "manager"},
            "due_at": "2026-12-03T18:00:00+08:00", "decide_by": "2026-12-03"}

    def test_the_flags_give_every_field(self):
        self.assertEqual(self.read(), self.WANT)

    def test_the_same_fields_come_from_meta_and_a_flag_wins(self):
        given = {"options": OPTIONS, "recommended": "B", "default": "A", "long_term": "B, because.", "due_at": "2026-12-03T20:00:00+00:00",
                 "context": "Why.", "ask": 41}
        none = dict(option=None, detail=None, recommend=None, default=None, long_term=None, due_at=None, notes=None)
        self.assertEqual(self.read(given, **none),
                         {"options": OPTIONS, "recommended": "B", "default": "A", "long_term": "B, because.",
                          "asked_by": {"session": "manager", "ask": 41}, "due_at": "2026-12-03T20:00:00+00:00", "decide_by": "2026-12-04"})
        self.assertEqual(self.read({**given, "ask": True}), self.WANT)

    def test_a_day_is_a_deadline_and_hold_needs_none(self):
        rest = {k: v for k, v in self.WANT.items() if k not in ("due_at", "decide_by")}
        self.assertEqual(self.read(due_at=None, due="2026-12-05"), {**rest, "decide_by": "2026-12-05"})
        self.assertEqual(self.read({"decide_by": "2026-12-06"}, due_at=None), {**rest, "decide_by": "2026-12-06"})
        self.assertEqual(self.read(due_at=None, default="hold"), {**rest, "default": "hold"})

    def test_the_context_file_is_the_description(self):
        self.assertEqual(self.read(files={"c.md": "The worker asked."}, context_file="c.md", notes=None), {**self.WANT, "context": "The worker asked."})

    def test_the_card_as_notes(self):
        fields = self.read(files={"c.md": "The worker asked.\n"}, context_file="c.md", notes=None)
        self.assertEqual(rules.card_notes(fields), "The worker asked.\n\nOptions:\n\n- A: Migrate first (costs a day)\n- B: Ship first\n\n"
                         "Recommended: A. Long term: A, because it lasts.\n\nWithout an answer: B, on 2026-12-03T18:00:00+08:00.")
        self.assertIn("Without an answer: hold.", rules.card_notes({**fields, "default": "hold", "due_at": None}))
        self.assertEqual(rules.card_notes(self.read()), "")

    def test_everything_that_is_missing_is_named_in_one_refusal(self):
        two = '2 to 6 options with different keys (--option A="<label>" --option B="<label>")'
        recommend, default = "--recommend <option key>", "--default <option key>, or hold"
        long_term = '--long-term "<option>, because <reason>"'
        due = "--due-at <time> (a default that is not hold needs a deadline)"
        why = 'a description the owner can read on the card: --context-file <file> (a Markdown subset) or --notes "<text>"'
        self.missing("; ".join((two, recommend, default, long_term, due, why)), option=None, detail=None, recommend=None, default=None,
                     long_term=None, due_at=None, notes=None)
        self.missing(two, option=["A=Only"], default="hold")
        self.missing(two, option=["A=One", "A=Two", "B=x"])
        self.missing(two, option=[f"{k}=x" for k in "ABCDEFG"])
        self.missing(recommend, recommend="Z")
        self.missing(default, default="Z")
        self.missing(default, default="", given={"default": "A"})
        self.missing(long_term, long_term=" ", given={"long_term": "x"})
        self.missing(long_term, long_term=None, given={"long_term": 3})
        for options in ([1, 2], [{"label": "One"}, {"label": "Two"}], [{"key": 1}, {"key": 2}]):
            self.missing("; ".join((two, recommend, default)), option=None, detail=None, given={"options": options})
        self.missing(due, due_at=None)
        self.missing(why, notes=" \n", given={"context": 3})
        self.assertEqual(len(self.read(option=[f"{k}=x" for k in "ABCDEF"])["options"]), 6)

    def test_a_flag_that_cannot_be_read_is_refused_before_the_context_file_is_read(self):
        option = "--option takes KEY=LABEL with a key of letters, digits, - or _ (up to 16, not 'custom'), not "
        for args, text in (({"detail": ["A"]}, "--detail takes KEY=TEXT, not 'A'"), ({"detail": ["Z=x", "Q=x"]}, "--detail names no option: Q, Z"),
                           ({"option": ["A"]}, option + "'A'"), ({"option": ["A= "]}, option + "'A= '"), ({"option": ["a b=x"]}, option + "'a b=x'"),
                           ({"option": ["custom=x"]}, option + "'custom=x'"), ({"option": ["A" * 17 + "=x"]}, option + f"'{'A' * 17}=x'"),
                           ({"due_at": "tomorrow"}, "--due-at must be an ISO time such as 2026-12-03T18:00, not 'tomorrow'")):
            with self.subTest(text):
                self.assertEqual(self.refused(lambda: self.read(context_file="unread", **args)), (text, 2))

    def test_a_due_time_from_meta_is_read_like_the_flag(self):
        self.assertEqual(self.read({"due_at": "2026-12-03T18:00"}, due_at=None), self.WANT)
        self.assertEqual(self.refused(lambda: self.read({"due_at": "tomorrow"}, due_at=None)),
                         ("--due-at must be an ISO time such as 2026-12-03T18:00, not 'tomorrow'", 2))

    def test_a_due_time_with_a_zone_keeps_it(self):
        self.assertEqual(rules.due_at_value(" 2026-12-03T18:00:09.5Z ", "Asia/Singapore"), "2026-12-03T18:00:09+00:00")


# ------------------------------------------------------------------ the deadline

class DeadlineTest(rule_script.Case):
    def due(self, given, **answers_given):
        ops = Script(given, rules.DrainOps, **answers_given)
        return rules.decision_due(given, "Asia/Singapore", ops), ops.log

    def test_a_due_time_is_read_and_a_day_ends_in_the_zone_of_the_project(self):
        midnight = datetime.datetime(2026, 12, 3, 16, tzinfo=datetime.timezone.utc)
        self.assertEqual(self.due(node(due_at=PAST, decide_by="2026-12-09"), due_time=NOON), (NOON, [("due_time", PAST, 7)]))
        self.assertEqual(self.due(node(decide_by="2026-12-03")), (midnight, []))
        self.assertEqual(self.due({**node(), "due": "2026-12-03"}), (midnight, []))
        self.assertEqual(self.due({**node(decide_by="2026-12-03"), "due": "2026-12-09"}), (midnight, []))
        self.assertEqual(self.due(node()), (None, []))
        self.assertEqual(self.due(node(decide_by="soon")), (None, []))

    def test_the_default_that_a_deadline_applies(self):
        for name, given, answer in (
                ("an option", node(), ("B", "Ship first")), ("hold", node(default="hold"), None), ("empty", node(default=""), None),
                ("none", node(default=None), None), ("no option", node(default="Z"), "its default 'Z' is not an option key"),
                ("free text", node(options=None, default="keep\n it"), ("keep it", "keep it")),
                ("an option with no label", node(options=[{"key": "B"}]), ("B", "B")),
                ("an approval", approval(), ("approve", "Approve")),
                ("a held approval", approval(on_timeout="hold"), "the approval holds until the owner answers"),
                ("a manager approval never holds", approval(level="manager", on_timeout="hold"), ("approve", "Approve"))):
            with self.subTest(name):
                self.assertEqual(rules.default_answer(given), answer)

    def test_a_default_is_refused_when_there_is_none_or_its_deadline_has_not_passed(self):
        def check(given, **answers_given):
            return rules.check_default(given, "UTC", Script(given, rules.DrainOps, **answers_given))
        for given, text in ((node(default="hold"), "#7 has no default to apply"),
                            (node(default="Z"), "#7 has no default to apply: its default 'Z' is not an option key"),
                            (node(), "#7 has no deadline")):
            with self.subTest(text):
                self.assertEqual(self.refused(lambda: check(given)), (text, 2))
        self.assertEqual(self.refused(lambda: check(node(due_at=LATER), due_time=read_time, clock=NOON)), ("the deadline of #7 has not passed", 2))
        self.assertIsNone(check(node(due_at="2026-12-03T12:00:00Z"), due_time=read_time, clock=NOON))


class ApprovalTest(rule_script.Case):
    POLICY = {"human_due_hours": 10, "manager_due_hours": 1}

    def test_a_stage_may_open_an_approval_when_it_has_one_or_is_a_part(self):
        for meta, may in (({"approval_id": 7}, True), ({"stage_part": 2}, True), ({}, False), ({"approval_id": 7, "stage_state": "skipped"}, False)):
            with self.subTest(meta):
                self.assertIs(rules.may_open_approval({"meta": meta}), may)

    def test_the_approval_of_a_stage_opens_once_every_part_is_merged(self):
        done, held = {"status": "done", "meta": {}}, {"status": "done", "meta": {"approval_id": 7}}
        for name, parts, did in (("all done", [done, held], 7), ("one open", [held, {"status": "open"}], None), ("no approval", [done], None)):
            with self.subTest(name):
                self.assertEqual(rules.approval_of_parts(parts), did)

    def test_only_a_pending_approval_that_is_not_done_waits(self):
        for given, waits in ((approval("pending"), True), (approval("open"), False), (approval("pending", status="done"), False), (node(), False)):
            with self.subTest(given["meta"].get("approval_state"), status=given["status"]):
                self.assertIs(rules.approval_waits(given), waits)

    def test_an_opened_approval_has_the_due_time_of_its_level(self):
        opened = {"approval_state": "open", "opened_at": "2026-12-03T12:00:00Z"}
        for name, given, want in (
                ("manager", approval("pending", "manager", on_timeout="hold"), {"due_at": "2026-12-03T13:00:00Z", "decide_by": "2026-12-03"}),
                ("human", approval("pending"), {"due_at": "2026-12-03T22:00:00Z", "decide_by": "2026-12-04", "decider": "operator"}),
                ("human that holds", approval("pending", on_timeout="hold"), {"decider": "operator"})):
            with self.subTest(name):
                self.assertEqual(rules.opened_approval(given, self.POLICY, "Asia/Singapore", NOON), {**opened, **want})

    def test_the_line_and_the_notice_of_an_open_approval(self):
        step = "run.py stage 3 approve spec"
        self.assertEqual(rules.opened_line(approval(), {"due_at": LATER}),
                         (f"spec of #3 merged; the human approval is open, due {LATER}, default approve", step))
        self.assertEqual(rules.opened_line(approval(default="hold"), {}),
                         ("spec of #3 merged; the human approval is open, no deadline: it waits for you", step))
        self.assertEqual(rules.opened_line(approval(level="manager", default="x"), {"due_at": LATER})[0],
                         f"spec of #3 merged; the manager approval is open, due {LATER}, default x")
        self.assertEqual(rules.opened_notice(approval()), f"answer it with {step} --by operator")
        self.assertEqual(rules.opened_notice({**approval(), "blocks": [{"id": 8}, 9]}), f"answer it with {step} --by operator; #8, #9 wait for it")


# ------------------------------------------------------------------ the state

class StateTest(rule_script.Case):
    def test_the_lowest_decided_or_defaulted_row_wins(self):
        rows = rules.answer_rows([row(9, "OVERRIDE"), row(8), row(5, "DEFAULTED"), row(3, "OVERRIDE"), row(1, kind="task"), row(10, "REPLANNED"),
                                  row(11, "REPLANNED")])
        self.assertEqual([r["id"] for r in rows], [3, 5, 8, 9, 10, 11])
        winner, overrides, replanned = rules.decided_in_rows(rows)
        self.assertEqual((winner["id"], [r["id"] for r in overrides], replanned["id"]), (5, [3, 9], 10))
        self.assertEqual(rules.decided_in_rows([]), (None, [], None))

    def test_a_custom_winner_needs_a_re_plan_until_it_has_one(self):
        for name, winner, replanned, needs in (("custom", CUSTOM_ROW, None, True), ("re-planned", CUSTOM_ROW, REPLANNED_ROW, False),
                                               ("an option", row(5), None, False), ("no winner", None, None, False)):
            with self.subTest(name):
                self.assertIs(rules.needs_replan(winner, replanned), needs)

    def test_the_state_of_an_answer_is_written_when_the_meta_and_the_status_follow_its_row(self):
        for name, given, winner, replanned, written in (
                ("an option, done", node(status="done", decided_row=5), row(5), None, True),
                ("an option, open", node(decided_row=5), row(5), None, False),
                ("an option, done without its meta", node(status="done"), row(5), None, False),
                ("custom, waits", node(status="in_progress", decided_row=20, needs_replan=True), CUSTOM_ROW, None, True),
                ("custom, closed outside", node(status="done", decided_row=20), CUSTOM_ROW, None, True),
                ("custom, not started", node(decided_row=20, needs_replan=True), CUSTOM_ROW, None, False),
                ("custom, no mark", node(status="in_progress", decided_row=20), CUSTOM_ROW, None, False),
                ("re-planned, done", node(status="done"), CUSTOM_ROW, REPLANNED_ROW, True),
                ("re-planned, still marked", node(status="done", needs_replan=True), CUSTOM_ROW, REPLANNED_ROW, False),
                ("re-planned, not done", node(status="in_progress"), CUSTOM_ROW, REPLANNED_ROW, False)):
            with self.subTest(name):
                self.assertIs(rules.answered_state(given, winner, replanned), written)

    def test_the_seen_row(self):
        for value, seen in ((5, 5), ("6", 6), (None, 0), ("x", 0), ([1], 0)):
            with self.subTest(value):
                self.assertEqual(rules.seen_of(node(decided_seen=value)), seen)

    def test_a_decision_with_no_meta_has_no_card_no_deadline_and_no_state(self):
        bare = {"id": 7, "status": "done", "parent": 3, "meta": None}
        manager = {"human_due_hours": 10, "manager_due_hours": 1}
        for call, want in (
                (lambda: rules.default_text(bare), None), (lambda: rules.default_answer(bare), None), (lambda: rules.seen_of(bare), 0),
                (lambda: rules.decision_due(bare, "UTC", Script(bare, rules.DrainOps)), None), (lambda: rules.shown_decisions([bare]), [bare]),
                (lambda: rules.approval_waits({**bare, "status": "open"}), False), (lambda: rules.answered_state(bare, row(5), None), False),
                (lambda: rules.closed_unanswered([{**bare, "type": "decision"}], {}), []),
                (lambda: rules.opened_approval(bare, manager, "UTC", NOON)["due_at"], LATER),
                (lambda: rules.opened_line(bare, {})[1], "run.py stage 3 approve None"),
                (lambda: rules.opened_notice(bare), "answer it with run.py stage 3 approve None --by operator")):
            self.assertEqual(call(), want)

    def test_a_late_caller_is_told_who_won(self):
        self.assertEqual(rules.lost_payload(row(5, choice="A", label="Migrate first", via="page")),
                         rules.answer_payload("already_decided", f"Already decided by you at {AT}: A: Migrate first",
                                              winner={"choice": "A", "label": "Migrate first", "custom": None, "via": "page", "at": AT, "row": 5}))
        for given, state_word, message in (
                (row(5, choice="A", via="manager"), "already_decided", "Already decided by the Manager at {}: A"),
                (row(5, choice="A", via="cli"), "already_decided", "Already decided by the terminal at {}: A"),
                (row(5, choice="A", via="run.py"), "already_decided", "Already decided by someone at {}: A"),
                (CUSTOM_ROW, "already_decided", "Already decided by the terminal at {}: your own answer"),
                (row(5, "DEFAULTED", choice="B", label="Ship first", via="default"), "defaulted", "Default applied at {}: B: Ship first")):
            with self.subTest(message):
                payload = rules.lost_payload(given)
                self.assertEqual((payload["state"], payload["message"]), (state_word, message.format(AT)))


# ------------------------------------------------------------------ the request

class RequestTest(rule_script.Case):
    NONE = dict(choice=None, custom_file=None, note_file=None, default=False, replanned=False, override=False, via="cli", by=None)

    def request(self, files=None, **args):
        return rules.decide_request(types.SimpleNamespace(**{**self.NONE, **args}), (files or {}).__getitem__)

    def test_each_kind_of_answer(self):
        R = rules.AnswerRequest
        files = {"n": " soon \n", "c": "Neither.\r\n", "blank": " \n"}
        for args, want in ((dict(choice="A", note_file="n", via="page", by="me", override=True), R("A", None, "soon", "page", "me", override=True)),
                           (dict(choice="A", note_file="blank"), R("A")), (dict(custom_file="c"), R(custom="Neither.")),
                           (dict(default=True), R(via="default", default=True)),
                           (dict(replanned=True, note_file="n", via="manager"), R(note="soon", via="manager", replanned=True))):
            with self.subTest(args):
                self.assertEqual(self.request(files, **args), want)
        self.assertEqual(rules.DEADLINE, R(None, None, None, "default", "run.py", True, False, False))

    def test_flags_that_do_not_fit_together_are_refused_before_a_file_is_read(self):
        whole = "--custom-file is the whole answer: it excludes --note-file and --choice"
        one = "give exactly one of --choice, --custom-file, --default or --replanned"
        override = "--override sends an answer: use --choice or --custom-file with it"
        for args, text in ((dict(custom_file="c", note_file="n"), whole), (dict(custom_file="c", choice="A"), whole), ({}, one),
                           (dict(choice="A", default=True), one), (dict(custom_file="c", replanned=True), one),
                           (dict(default=True, override=True), override), (dict(replanned=True, override=True), override)):
            with self.subTest(args):
                self.assertEqual(self.refused(lambda: self.request(**args)), (text, 2))

    def test_the_texts_are_checked(self):
        for args, files, text in ((dict(custom_file="c"), {"c": " \x07"}, "the custom answer is empty"),
                                  (dict(custom_file="c"), {"c": "\0"}, "the custom answer holds a NUL byte"),
                                  (dict(choice="A", note_file="n"), {"n": "\0"}, "the note holds a NUL byte")):
            with self.subTest(text):
                self.assertEqual(self.refused(lambda: self.request(files, **args)), (text, 2))

    def test_the_logins_of_a_decider(self):
        for settings, logins in (({"deciders": {"operator": ["me", 3, "you"]}}, ["me", "you"]), ({"deciders": {"other": ["me"]}}, []),
                                 ({}, []), ({"deciders": {"operator": "me"}}, [])):
            with self.subTest(settings):
                self.assertEqual(rules.allowed_logins(settings, "operator"), logins)


class AllowedTest(rule_script.Case):
    def check(self, given, logins=None, **req):
        ops = Script(given, rules.AnswerOps, **({"page_logins": logins} if logins is not None else {}))
        return rules.check_allowed(given, ops, rules.AnswerRequest(**req))

    def test_calls_that_may_answer(self):
        manager = node(decider="manager")
        for name, given, args in (
                ("an option", node(), dict(choice="A")), ("the approval's option", approval(), dict(choice="approve")),
                ("a custom answer", node(), dict(custom="Neither.")), ("the page", node(), dict(choice="A", via="page", by="me", logins=["me"])),
                ("a default", node(), dict(default=True)), ("the default of a manager approval", approval(decider="manager"), dict(default=True)),
                ("a re-plan", node(options=None), dict(replanned=True)), ("a custom answer with no options", node(options=None), dict(custom="x"))):
            with self.subTest(name):
                self.assertIsNone(self.check(given, **args))
        self.assertEqual(self.refused(lambda: self.check(manager, default=True)),
                         ("#7 is not an operator decision, so it has no deadline default", 2))

    def test_calls_that_may_not(self):
        for given, args, text in (
                (approval("pending"), dict(default=True), "the approval #7 is not open yet: its stage has not merged"),
                (node(decider="manager"), dict(choice="A"), "#7 is not an operator decision (its decider is manager)"),
                (node(decider=None), dict(choice="A"), "#7 is not an operator decision (its decider is none)"),
                (approval(decider="manager"), dict(choice="approve"),
                 "#7 is not an operator decision (its decider is manager); answer an approval with run.py stage 3 approve spec"),
                (node(hold_for="orders"), dict(custom="x"),
                 "#7 takes no custom answer: pick --choice A or --choice B, and put the words in --note-file"),
                (approval(), dict(custom="x"),
                 "the approval #7 takes no custom answer: approve it (--choice approve), or answer in the Manager session"),
                (node(), dict(custom=""), "the custom answer is empty"),
                (node(), dict(choice="Z"), "'Z' is not an option of #7 (options: A, B)"),
                (node(options=None), dict(choice="A"), "'A' is not an option of #7 (options: none: use --custom-file)")):
            with self.subTest(text):
                self.assertEqual(self.refused(lambda: self.check(given, **args)), (text, 2))

    def test_the_page_must_name_a_login_that_is_allowed(self):
        for by, logins in (("you", ["me"]), (None, None), ("", None)):
            with self.subTest(by), self.assertRaises(rules.Outcome) as caught:
                self.check(node(), logins, choice="A", via="page", by=by)
            self.assertEqual((caught.exception.code, caught.exception.payload),
                             (2, rules.answer_payload("refused", "the identity is not allowed to answer this decision", reason="identity")))

    def test_the_fields_of_each_answer(self):
        R = rules.AnswerRequest
        nobody = fields("B", "default", label="Ship first", note="Nobody answered by {}.")
        for name, given, req, want in (
                ("an option", node(), R("A", note="soon", via="page"), fields(label="Migrate first", via="page", note="soon")),
                ("no note", node(), R("A", note=""), fields(label="Migrate first", note=None)),
                ("custom", node(), R(custom="Neither."), fields("custom", custom="Neither.")),
                ("a due time", node(due_at=PAST, decide_by="x"), rules.DEADLINE, {**nobody, "note": f"Nobody answered by {PAST}."}),
                ("a day", {**node(decide_by="2026-12-02"), "due": "x"}, rules.DEADLINE, {**nobody, "note": "Nobody answered by 2026-12-02."}),
                ("a Taskgraph date", {**node(), "due": "2026-12-01"}, rules.DEADLINE, {**nobody, "note": "Nobody answered by 2026-12-01."})):
            with self.subTest(name):
                self.assertEqual(rules.answer_fields(given, req, AT), want)


# ------------------------------------------------------------------ `decide`

class RecordCase(rule_script.Case):
    NEW = dict(now=AT, add_row={"id": 30})

    def ops(self, given, rows=(), **more):
        return Script(given, rules.AnswerOps, rows=list(rows), **more)

    def record(self, given, req, rows=(), **more):
        ops = self.ops(given, rows, **more)
        return rules.record_answer(given, ops, req, "UTC"), ops.log

    def ends(self, given, req, rows=(), **more):
        """(code, message, log) of a call that ends early."""
        ops = self.ops(given, rows, **more)
        with self.assertRaises(Refused) as caught:
            rules.record_answer(given, ops, req, "UTC")
        return caught.exception.code, str(caught.exception), ops.log


class DecideTest(RecordCase):
    PICK = fields(label="Migrate first", note=None)
    ADDED = ("add_row", "DECIDED", "operator", "A: Migrate first", PICK)

    def test_an_option_is_a_row_then_its_state_then_a_doorbell(self):
        self.assertEqual(self.record(node(notes="Why."), rules.AnswerRequest("A"), **self.NEW),
                         (rules.Recorded(30, False, True),
                          [("rows",), NOW, self.ADDED, state(30), ("edit_notes", "Decided #30: A: Migrate first\n\n---\nWhy."), ("mark_done",), ("flush",)]))

    def test_an_answer_of_the_manager_is_seen_and_rings_no_doorbell(self):
        picked = {**self.PICK, "via": "manager"}
        seen, none = ("record_state", {"decided_seen": 30}), ("record_state", {"decided_delivery": "none"})
        for given, writes in ((node(), [seen, none]), (node(hold_for="orders"), [none]), (node(hold_for="4"), [seen, none])):
            with self.subTest(given["meta"].get("hold_for")):
                self.assertEqual(self.record(given, rules.AnswerRequest("A", via="manager"), **self.NEW),
                                 (rules.Recorded(30, False, False),
                                  [("rows",), NOW, ("add_row", "DECIDED", "operator", "A: Migrate first", picked), state(30),
                                   ("edit_notes", "Decided #30: A: Migrate first"), ("mark_done",), *writes, ("flush",)]))

    def test_a_custom_answer_starts_the_decision_and_the_tasks_wait(self):
        said = fields("custom", custom="Neither.")
        self.assertEqual(self.record(node(), rules.AnswerRequest(custom="Neither."), **self.NEW),
                         (rules.Recorded(30, True, True),
                          [("rows",), NOW, ("add_row", "DECIDED", "operator", "custom: Neither.", said),
                           state(30, "custom", needs_replan=True), ("edit_notes", "Custom answer #30:\nNeither."), ("start_unless_closed",), ("flush",)]))

    def test_a_passed_deadline_records_the_default(self):
        given = node(due_at=PAST)
        taken = fields("B", "default", label="Ship first", note=f"Nobody answered by {PAST}.")
        self.assertEqual(self.record(given, rules.DEADLINE, due_time=read_time, clock=NOON, **self.NEW),
                         (rules.Recorded(30, False, False),
                          [("rows",), ("due_time", PAST, 7), CLOCK, NOW, ("add_row", "DEFAULTED", "run.py", "B: Ship first", taken), state(30, "B", "run.py"),
                           ("edit_notes", f"Decided #30: B: Ship first\nNobody answered by {PAST}."), ("mark_done",),
                           ("record_state", {"decided_delivery": "none"}), ("flush",)]))
        self.assertEqual(self.ends(node(due_at=LATER), rules.DEADLINE, due_time=read_time, clock=NOON),
                         (2, "the deadline of #7 has not passed", [("rows",), ("due_time", LATER, 7), CLOCK]))

    def test_a_state_that_cannot_be_written_leaves_the_row_and_the_doorbell(self):
        result, log = self.record(node(), rules.AnswerRequest("A"), mark_done=Refused("tg failed", 1), **self.NEW)
        self.assertEqual((result, log[-1]), (rules.Recorded(30, False, True), ("mark_done",)))

    def test_a_call_that_may_not_answer_reads_no_row(self):
        given = node()
        ops = Script(given, rules.AnswerOps)
        self.assertEqual(self.refused(lambda: rules.record_answer(given, ops, rules.AnswerRequest("Z"), "UTC"))[0],
                         "'Z' is not an option of #7 (options: A, B)")
        self.assertEqual(ops.log, [])

    def test_a_late_answer_is_told_who_won(self):
        given = node(status="done", decided_row=5)
        for winner, code, word in ((row(5), 3, "Already decided by the terminal"), (row(5, "DEFAULTED"), 5, "Default applied")):
            with self.subTest(code):
                self.assertEqual(self.ends(given, rules.AnswerRequest("B"), [winner]), (code, f"{word} at {AT}: A: Migrate first", [("rows",)]))

    def test_a_late_answer_finishes_the_state_of_the_winner_first(self):
        repaired = [state(5), ("edit_notes", "Decided #5: A: Migrate first"), ("mark_done",), ("flush",)]
        self.assertEqual(self.ends(node(), rules.AnswerRequest("B"), [row(5)]),
                         (3, f"Already decided by the terminal at {AT}: A: Migrate first",
                          [("rows",), *repaired, ("say", "decision-repaired", '"Migrate?": finished the state of answer #5')]))
        code, _, log = self.ends(node(), rules.AnswerRequest("B"), [row(5)], flush=Refused("tg failed", 1))
        self.assertEqual((code, log), (3, [("rows",), *repaired]))

    def test_a_decision_that_was_closed_takes_no_answer(self):
        text = "Closed without an answer (#7 is done). Nothing was recorded."
        given = node(status="done")
        self.assertEqual(self.ends(given, rules.AnswerRequest("A")), (4, text, [("rows",)]))
        with self.assertRaises(rules.Outcome) as caught:
            rules.record_answer(given, self.ops(given), rules.AnswerRequest("A"), "UTC")
        self.assertEqual(caught.exception.payload, rules.answer_payload("closed", text))

    def test_a_dropped_decision_takes_no_answer(self):
        text = "The decision was dropped (#7). Nothing was recorded."
        for winners in ([], [row(5)]):
            self.assertEqual(self.ends(node(status="dropped"), rules.AnswerRequest("A"), winners), (4, text, [("rows",)]))

    def test_an_override_is_a_row_and_changes_no_state(self):
        req = rules.AnswerRequest("A", override=True, via="manager")
        for given, winner, waits in ((node(status="done", decided_row=5), row(5), False),
                                     (node(status="in_progress", decided_row=20, needs_replan=True), CUSTOM_ROW, True)):
            with self.subTest(waits=waits):
                self.assertEqual(self.record(given, req, [winner], **self.NEW),
                                 (rules.Recorded(30, waits, True, override=True),
                                  [("rows",), NOW, ("add_row", "OVERRIDE", "operator", "A: Migrate first", {**self.PICK, "via": "manager"})]))
        self.assertEqual(self.ends(node(), req), (2, "#7 has no answer to override; answer it", [("rows",)]))

    def report(self, recorded, **more):
        ops = Script(node(), rules.AnswerOps, **more)
        return rules.report_answer(recorded, ops), ops.log

    def test_the_report_rings_the_manager_and_keeps_how_it_was_delivered(self):
        ring, kept = ("ring_manager", 30), ("record_state", {"decided_delivery": "socket"})
        done = rules.answer_payload("recorded", "Recorded · Delivered to the Manager", delivery="socket", row=30)
        self.assertEqual(self.report(rules.Recorded(30, False, True), ring_manager="socket"), (done, [ring, kept, ("flush",)]))
        self.assertEqual(self.report(rules.Recorded(30, False, True), ring_manager="socket", flush=Refused("tg failed", 1)),
                         (done, [ring, kept, ("flush",)]))
        self.assertEqual(self.report(rules.Recorded(30, True, True, override=True), ring_manager="failed"),
                         (rules.answer_payload("recorded", "Recorded · Tasks stay blocked until the Manager re-plans · Manager offline: picked up at "
                                               "the next drain", needs_replan=True, delivery="failed", row=30), [ring]))
        self.assertEqual(self.report(rules.Recorded(30, False, False)),
                         (rules.answer_payload("recorded", "Recorded · Manager offline: picked up at the next drain", delivery="none", row=30), []))
        self.assertEqual(self.report(rules.Recorded(30, False, False, replan=True)),
                         (rules.answer_payload("recorded", "Recorded · Re-planned", delivery="none", row=30), []))


class ReplanTest(RecordCase):
    PLAN = rules.AnswerRequest(note="The\nplan.", via="manager", replanned=True)
    MINE = dict(own_session="mgr", manager_session="mgr")
    ASKED = [("rows",), ("own_session",), ("manager_session",)]
    WAITS = dict(status="in_progress", decided_row=20, needs_replan=True)
    FILED = ("add_row", "REPLANNED", "manager", "re-planned: The plan.", {"choice": "replanned", "via": "manager", "at": AT, "plan": "The\nplan."})
    RELEASED = ("say", "decision-replanned", '"Migrate?": the plan after the custom answer is filed; its tasks are released')

    def written(self, rid, plan, notes=""):
        return [NOW, ("record_state", {"replanned_row": rid, "replanned_at": AT}, {"unset": ("needs_replan",)}),
                ("edit_notes", f"{notes}\n\n---\nRe-planned #{rid}:\n{plan}"), ("mark_done",)]

    def test_the_plan_is_a_row_and_its_tasks_are_released(self):
        self.assertEqual(self.record(node(notes="Why.\n", **self.WAITS), self.PLAN, [CUSTOM_ROW], **self.MINE, **self.NEW),
                         (rules.Recorded(30, False, False, replan=True),
                          [*self.ASKED, NOW, self.FILED, *self.written(30, "The\nplan.", "Why."), ("record_state", {"decided_seen": 30}), ("flush",),
                           self.RELEASED]))

    def test_a_state_that_cannot_be_written_leaves_the_row_and_says_nothing(self):
        result, log = self.record(node(**self.WAITS), self.PLAN, [CUSTOM_ROW], flush=Refused("tg failed", 1), **self.MINE, **self.NEW)
        self.assertEqual((result.row, log[-1]), (30, ("flush",)))

    def test_only_the_session_of_the_manager_files_a_plan(self):
        text = ("only the Manager's own session may file a re-plan: $CLAUDE_CODE_SESSION_ID must be the session in the run directory's "
                "rkit-manager-session file")
        waits = node(**self.WAITS)
        self.assertEqual(self.ends(waits, self.PLAN, [CUSTOM_ROW], own_session=""), (2, text, self.ASKED[:2]))
        self.assertEqual(self.ends(waits, self.PLAN, [CUSTOM_ROW], own_session="me", manager_session="mgr"), (2, text, self.ASKED))
        self.assertEqual(self.ends(waits, rules.AnswerRequest(replanned=True), [CUSTOM_ROW], **self.MINE),
                         (2, "--replanned needs --note-file with the plan", self.ASKED))

    def test_a_decision_that_waits_for_no_plan_takes_none(self):
        none = ("#7 waits for no re-plan: no custom answer won. After an override of an option or default winner, re-plan by editing "
                "the tasks; there is nothing to file")
        closed = "#7 waits for no re-plan: it is closed, or its custom answer is not recorded as waiting yet"
        for name, given, rows, text in (
                ("no answer", node(), [], none), ("an option", node(status="done", decided_row=5), [row(5), row(6, "OVERRIDE", choice="custom", custom="x")], none),
                ("closed by hand", node(status="done", decided_row=20, needs_replan=True), [CUSTOM_ROW], closed),
                ("re-planned", node(status="done"), [CUSTOM_ROW, REPLANNED_ROW], "#7 waits for no re-plan: it was re-planned already (row #21)")):
            with self.subTest(name):
                self.assertEqual(self.ends(given, self.PLAN, rows, **self.MINE), (2, text, self.ASKED))

    def test_a_custom_answer_whose_state_failed_is_finished_first(self):
        repaired = [state(20, "custom", needs_replan=True), ("edit_notes", "Custom answer #20:\nExport first."), ("start_unless_closed",), ("flush",)]
        self.assertEqual(self.record(node(), self.PLAN, [CUSTOM_ROW], read_decision=node(**self.WAITS), **self.MINE, **self.NEW)[1],
                         [*self.ASKED, *repaired, ("say", "decision-repaired", '"Migrate?": finished the state of the newest answer'),
                          ("read_decision",), NOW, self.FILED, *self.written(30, "The\nplan."), ("record_state", {"decided_seen": 30}), ("flush",),
                          self.RELEASED])
        self.assertEqual(self.ends(node(), self.PLAN, [CUSTOM_ROW], flush=Refused("tg failed", 1), **self.MINE),
                         (2, "#7 waits for no re-plan: it is closed, or its custom answer is not recorded as waiting yet", [*self.ASKED, *repaired]))

    def test_a_plan_that_was_cut_short_is_finished_from_its_row(self):
        self.assertEqual(self.ends(node(**self.WAITS), self.PLAN, [CUSTOM_ROW, REPLANNED_ROW], now=AT, read_decision=node(status="done"), **self.MINE),
                         (2, "#7 waits for no re-plan: it was re-planned already (row #21)",
                          [*self.ASKED, *self.written(21, "The plan."), ("flush",),
                           ("say", "decision-repaired", '"Migrate?": finished the state of the newest answer'), ("read_decision",)]))


class FinishTest(rule_script.Case):
    def finish(self, given, answer, by="operator", **more):
        ops = Script(given, rules.AnswerOps, **more)
        rules.finish_answer(given, ops, 5, answer, by)
        return ops.log

    def test_an_approval_closes_with_the_text_of_its_approval(self):
        self.assertEqual(self.finish(approval(), fields("approve", "page")),
                         [state(5, "approve"), ("end_approval", f"Approved by operator via page at {AT}.", "operator", "operator")])
        self.assertEqual(self.finish(approval(due_at=PAST), fields("approve", "default"), "run.py", now=LATER),
                         [state(5, "approve", "run.py"), NOW,
                          ("end_approval", f"Approved by default at {LATER}: nobody answered by {PAST}.", "defaulted", "run.py")])
        self.assertEqual(self.finish(approval(), fields("custom", custom="No.")),
                         [state(5, "custom", needs_replan=True), ("edit_notes", "Approval of stage spec.\n\n---\nCustom answer #5:\nNo."),
                          ("start_unless_closed",)])

    def test_a_repair_writes_only_what_is_missing(self):
        custom = fields("custom", custom="Neither.")
        for name, given, answer, log in (
                ("the notes have it", node(notes="Decided #5: A"), fields(), [state(5), ("mark_done",)]),
                ("it is done", node(status="done"), fields(), [state(5), ("edit_notes", "Decided #5: A")]),
                ("a custom answer that started", node(status="in_progress", notes="Custom answer #5:\nNeither."), custom,
                 [state(5, "custom", needs_replan=True)])):
            with self.subTest(name):
                self.assertEqual(self.finish(given, answer), log)

    def test_a_re_plan_that_is_noted_and_done_writes_its_meta_only(self):
        given = node(status="done", notes="x\n\n---\nRe-planned #21:\nThe plan.")
        ops = Script(given, rules.AnswerOps, now=AT)
        rules.finish_replan(given, ops, 21, "The plan.")
        self.assertEqual(ops.log, [NOW, ("record_state", {"replanned_row": 21, "replanned_at": AT}, {"unset": ("needs_replan",)})])

    def test_the_winner_is_finished_once(self):
        def finish(given, winner, replanned=None, **more):
            ops = Script(given, rules.AnswerOps, **more)
            return rules.finish_winner(given, ops, winner, replanned), ops.log
        self.assertEqual(finish(node(), None), (False, []))
        self.assertEqual(finish(node(status="done", decided_row=5), row(5)), (False, []))
        self.assertEqual(finish(node(), row(5, "DEFAULTED", choice="B")),
                         (True, [state(5, "B", "run.py"), ("edit_notes", "Decided #5: B"), ("mark_done",), ("flush",)]))
        self.assertEqual(finish(node(), CUSTOM_ROW, row(21, "REPLANNED", choice="replanned"), now=AT)[1][2],
                         ("edit_notes", "\n\n---\nRe-planned #21:\n"))


# ------------------------------------------------------------------ `record`

class DefaultsTest(rule_script.Case):
    def apply(self, *given, **more):
        ops = Script({}, rules.DrainOps, **more)
        return rules.apply_defaults(list(given), ops, "UTC"), ops.log

    DUE = dict(due_time=read_time, clock=NOON)
    READ = [("due_time", PAST, 7), CLOCK]

    def test_a_passed_deadline_applies_the_default_and_says_so(self):
        taken = (0, {"row": 30})
        for given, text in ((node(due_at=PAST), 'applied the default B "Ship first"'),
                            (node(due_at=PAST, options=[{"key": "B"}]), "applied the default B"),
                            (node(due_at=PAST, options=None, default="keep it"), "applied the default keep it")):
            with self.subTest(text):
                self.assertEqual(self.apply(given, apply_default=taken, **self.DUE),
                                 ([7], [*self.READ, ("apply_default", 7), ("mark_seen", 7, 30),
                                        ("say", "decision-defaulted", 7, f'"Migrate?": nobody answered by {PAST}; {text}')]))
        for given in (node(decide_by="2026-12-02"), {**node(), "due": "2026-12-02"}):
            self.assertEqual(self.apply(given, apply_default=taken, clock=NOON)[1][-1],
                             ("say", "decision-defaulted", 7, '"Migrate?": nobody answered by 2026-12-02; applied the default B "Ship first"'))

    def test_a_decision_that_has_no_default_to_apply_is_left(self):
        for name, given in (("an approval", approval(due_at=PAST)), ("a manager decision", node(decider="manager", due_at=PAST)),
                            ("a custom answer waits", node(status="in_progress", due_at=PAST)), ("hold", node(default="hold", due_at=PAST))):
            with self.subTest(name):
                self.assertEqual(self.apply(given), ([], []))
        self.assertEqual(self.apply(node()), ([], []))
        self.assertEqual(self.apply(node(due_at=LATER), **self.DUE), ([], [("due_time", LATER, 7), CLOCK]))

    def test_an_answer_that_came_first_keeps_its_decision_among_the_open_ones(self):
        self.assertEqual(self.apply(node(due_at=PAST), apply_default=(3, {}), **self.DUE), ([], [*self.READ, ("apply_default", 7)]))

    def test_a_default_that_cannot_be_applied_warns_and_the_others_go_on(self):
        def apply(did):
            if did == 7:
                raise Refused("the lock is held\nby 12", 1)
            return 0, {"row": 30}
        done, log = self.apply(node(due_at=PAST), node(8, due_at=PAST), apply_default=apply, **self.DUE)
        self.assertEqual((done, log[3]), ([8], ("say", "warn", 7, "decision #7: the default could not be applied: the lock is held")))
        self.assertEqual(self.apply(node(default="Z", due_at=LATER), **self.DUE),
                         ([], [("due_time", LATER, 7), CLOCK, ("say", "warn", 7, "decision #7: its default 'Z' is not an option key; the default is not applied")]))

    def test_an_old_decision_with_a_free_text_default_is_warned_about_once_after_its_day(self):
        old = dict(options=None, default="keep\n" + "x" * 90)
        text = (f'decision #7 "Migrate?" has a free-text default (\'keep {"x" * 75}\') from before the card fields and its deadline has passed. '
                "run.py does not apply it: answer it in this session (tg edit --notes, then tg done, as before)")
        warned = [CLOCK, ("say", "warn", 7, text), ("mark_warned", 7)]
        self.assertEqual(self.apply(node(decide_by="2026-12-02", **old), clock=NOON), ([], warned))
        self.assertEqual(self.apply(node(decide_by="2026-12-02", **old), clock=NOON, mark_warned=Refused("tg failed", 1)), ([], warned))
        self.assertEqual(self.apply(node(decide_by="2026-12-02", legacy_default_warned=True, **old), clock=NOON), ([], [CLOCK]))
        self.assertEqual(self.apply(node(decide_by="2026-12-03", **old), clock=NOON), ([], [CLOCK]))
        self.assertEqual(self.apply(node(**old)), ([], []))


class PickUpTest(rule_script.Case):
    DONE = dict(status="done", decided_row=5)

    def pick(self, given, *rows, unanswered=(), **more):
        ops = Script({}, rules.DrainOps, **more)
        rules.pick_up_answers(rules.rows_by_decision(rows), {given["id"]: given} if given else {}, list(unanswered), ops)
        return ops.log

    def test_the_rows_are_grouped_by_decision_in_order(self):
        rows = [row(9), row(4, task=8), row(5), row(1, kind="task")]
        self.assertEqual({k: [r["id"] for r in v] for k, v in rules.rows_by_decision(rows).items()}, {7: [5, 9], 8: [4]})

    def test_a_decision_closed_with_no_answer_is_said_once(self):
        closed = node(status="done")
        for name, given, found in (("closed", closed, True), ("open", node(), False), ("answered", {**closed, "id": 8}, False),
                                   ("no card", node(status="done", options=None), False), ("said", node(status="done", decided_seen=0), False),
                                   ("an approval", approval("done", status="done", options=OPTIONS), False), ("a task", {**closed, "type": "task"}, False)):
            with self.subTest(name):
                self.assertEqual(rules.closed_unanswered([given], {8: []}), [given] if found else [])
        self.assertEqual(self.pick(None, unanswered=[closed]),
                         [("mark_seen", 7, 0), ("say", "decision-closed-unanswered", 7, '"Migrate?" was closed with no answer row')])

    def test_a_new_answer_is_said_once(self):
        given = node(**self.DONE)
        for answer, text in ((row(5), 'A "Migrate first" (operator via cli)'), (row(5, choice="keep it", label="keep it"), "keep it (operator via cli)"),
                             (row(5, choice="A", via="page"), "A (operator via page)"),
                             (row(5, "DEFAULTED", choice="B", via="default"), "B (default)")):
            with self.subTest(text):
                self.assertEqual(self.pick(given, answer), [("say", "decided", 7, text), ("mark_seen", 7, 5)])
        self.assertEqual(self.pick(node(decided_seen=5, **self.DONE), row(5)), [])
        self.assertEqual(self.pick(None, row(5)), [])
        self.assertEqual(self.pick(given, row(5, "OVERRIDE")), [])

    def test_an_approval_of_the_orders_names_the_values(self):
        orders = dict(hold_for="orders", hold_values={"merge": "x"}, **self.DONE)
        self.assertEqual(self.pick(node(**orders), row(5, choice="approve"), orders_text="MERGE: x", answered_by="operator via page, decision #7"),
                         [("orders_text", {"merge": "x"}), ("answered_by", 7),
                          ("say", "orders-approved", None, "MERGE: x; approved by operator via page, decision #7"), ("mark_seen", 7, 5)])
        self.assertEqual(self.pick(node(**orders), row(5, choice="keep")), [("say", "decided", 7, "keep (operator via cli)"), ("mark_seen", 7, 5)])
        self.assertEqual(self.pick(node(hold_for="4", **self.DONE), row(5, choice="approve")),
                         [("say", "decided", 7, "approve (operator via cli)"), ("mark_seen", 7, 5)])

    STEP = "re-plan, then run decide 7 --replanned --note-file <plan>"

    def test_a_custom_answer_is_said_and_then_its_re_plan_is_asked_for_at_every_drain(self):
        waits = dict(status="in_progress", decided_row=20, needs_replan=True)
        self.assertEqual(self.pick(node(**waits), row(20, choice="custom", custom="Neither.\nExport.")),
                         [("say", "decided", 7, "custom (operator via cli) — needs re-plan\n    Neither.\n    Export.", self.STEP), ("mark_seen", 7, 20)])
        for stamp, shown in (("2026-12-03 12:00 UTC", "2026-12-03 12:00 UTC"), (None, "an unknown time")):
            with self.subTest(shown):
                given = node(decided_seen=20, decided_at=AT, **waits)
                self.assertEqual(self.pick(given, CUSTOM_ROW, zone_time=stamp, open_blocks=[8, 9]),
                                 [("zone_time", AT), ("open_blocks", given), ("say", "decision", 7, f"needs re-plan since {shown}; blocks #8 #9", self.STEP)])
        self.assertEqual(self.pick(node(status="done", decided_row=20, decided_seen=20), CUSTOM_ROW), [])

    def test_a_re_plan_is_said_once(self):
        said = [("say", "decision-replanned", 7, '"Migrate?": the plan after the custom answer is filed'), ("mark_seen", 7, 21)]
        self.assertEqual(self.pick(node(status="done", decided_seen=20), CUSTOM_ROW, REPLANNED_ROW), said)
        self.assertEqual(self.pick(node(status="done", decided_seen=21), CUSTOM_ROW, REPLANNED_ROW), [])

    def test_an_override_names_the_first_answer_and_what_follows(self):
        follows, later = "the merge rules follow the new answer", "nothing: a later question took its place"
        replan = "re-plan what the new answer changes; the first answer A still stands for the rules"
        first, second = row(5), row(6, "OVERRIDE", choice="B")
        head = "winner A (operator via cli), owner now says "
        for hold, held, step in ((None, None, replan), ("orders", None, follows), ("4", {"decision": 7}, follows), ("4", {"decision": 9}, later)):
            with self.subTest(hold=hold, held=held):
                asked = {"read_task": {"id": 4, "meta": {"merge_hold": held}}} if held else {}
                self.assertEqual(self.pick(node(decided_seen=5, hold_for=hold, **self.DONE), first, second, **asked),
                                 [*([("read_task", 4)] if held else []), ("say", "decision-override", 7, head + "B", step), ("mark_seen", 7, 6)])
        self.assertEqual(self.pick(node(decided_seen=5, **self.DONE), row(5, "DEFAULTED"), row(6, "OVERRIDE", choice="custom", custom="No\n" + "x" * 200))[0],
                         ("say", "decision-override", 7, "winner A (default), owner now says custom: No " + "x" * 117, replan))
        self.assertEqual(self.pick(node(decided_seen=6, **self.DONE), first, second), [])

    def test_an_answer_whose_state_was_not_written_is_repaired(self):
        said = [("say", "decided", 7, 'A "Migrate first" (operator via cli)'), ("mark_seen", 7, 5)]
        repair, read = ("repair", 7), ("read_decision", 7)
        fixed = ("say", "decision-repaired", 7, '"Migrate?": finished the state of answer #5')
        self.assertEqual(self.pick(node(), row(5), repair=True, read_decision=node(**self.DONE)), [repair, read, fixed, *said])
        self.assertEqual(self.pick(node(), row(5), repair=True, read_decision=node(decided_seen=5, **self.DONE)), [repair, read, fixed])
        self.assertEqual(self.pick(node(), row(5), repair=False), [repair, *said])
        self.assertEqual(self.pick(node(), row(5), repair=Refused("tg failed", 1)), [repair, *said])
        self.assertEqual(self.pick(node(), row(5), repair=True, read_decision=Refused("gone", 1)), [repair, read, *said])
        self.assertEqual(self.pick(node(decided_seen=5), row(5), repair=False), [repair])


# ------------------------------------------------------------------ boundaries

SHELLS = {answers.AnswerShell: rules.AnswerOps, answers.DrainShell: rules.DrainOps, decisions.DecisionShell: rules.FinishOps}
# due_time warns about a time with no zone; apply_default is a whole `decide` call.
SHELL_PRINTS = {"due_time", "apply_default"}


class BoundaryTest(unittest.TestCase):
    def test_only_listed_shell_methods_print_or_decide(self):
        found = [method for cls in SHELLS for method in rule_boundaries.shell_methods(cls.__name__) if method.name != "say"]
        for method in found:
            refuses = any(isinstance(part, ast.Raise) for part in ast.walk(method))
            self.assertFalse(rule_boundaries.emits(method) or refuses, f"{method.name} prints or refuses; a rule does that")
        self.assertEqual(rule_boundaries.printing_methods(found), SHELL_PRINTS)


if __name__ == "__main__":
    unittest.main()
