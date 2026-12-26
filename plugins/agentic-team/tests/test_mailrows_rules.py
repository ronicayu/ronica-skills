"""The message rows of the mailbox: what their text and the task's meta say."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import mailrows as mail  # noqa: E402


def row(rid, kind, body="", attempt=2, author="manager"):
    return {"id": rid, "kind": kind, "attempt": attempt, "author": author, "body": body}


def finding_steer(rid, attempt=2):
    return row(rid, "steer", "Kind: finding\nF1: one\nF2: two\n", attempt)


def ack(rid, ref, body="", attempt=2):
    return row(rid, "ack", f"Re: #{ref}\n{body}", attempt, "worker")


def listed(*ids, kind="answer"):
    return {"mailbox": {str(i): {"kind": kind} for i in ids}}


class TextTest(unittest.TestCase):
    def test_a_field_is_the_rest_of_its_line(self):
        self.assertEqual(mail.field_line("Re: #3\nWhy:  now \nmore", "Why"), "now")
        for body in ("Re: #3", "", None):
            self.assertEqual(mail.field_line(body, "Why"), "")

    def test_a_field_text_ends_at_the_next_label(self):
        self.assertEqual(mail.field_text("Question: a\nb\nOptions: c", "Question"), "a\nb")
        self.assertEqual(mail.field_text("Question: a\nb\n", "Question"), "a\nb")
        for body in ("Re: #3", "", None):
            self.assertEqual(mail.field_text(body, "Question"), "")

    def test_the_referred_message(self):
        self.assertEqual([mail.ref_of(b) for b in ("Re: #12", "Re: 12 x", "Re: no", "", None)], [12, 12, None, None, None])

    def test_an_ask_blocks_unless_it_says_no(self):
        self.assertEqual([mail.ask_blocking(b) for b in ("Blocking: NO", "Blocking: yes", "", None)], [False, True, True, True])

    def test_the_question_of_an_ask(self):
        self.assertEqual([mail.ask_question(b) for b in ("Question: Which?", "", None)], ["Which?", "(no question)", "(no question)"])

    def test_finding_ids_are_the_lines_that_name_something(self):
        self.assertEqual(mail.finding_ids("P0: x\nF1: y\nF2:\nF0: z\nF10: w"), ["P0", "F1", "F10"])
        self.assertEqual(mail.finding_ids(None), [])

    def test_the_action_of_an_ack(self):
        self.assertEqual(mail.ack_action("Re: #5\nAction: skip it\n"), "skip it")
        self.assertEqual(mail.ack_action("Action: each\nP0: a\nF1: b \nF2:\n"), "each; P0: a; F1: b")
        self.assertEqual(mail.ack_action("F1: b\n"), "F1: b")
        self.assertEqual(mail.ack_action(None), "")


class MetaTest(unittest.TestCase):
    def test_the_listed_ids_are_the_answers_and_steers_under_a_number(self):
        table = {"3": {"kind": "answer"}, "4": {"kind": "steer"}, "5": {"kind": "ask"}, "6": "answer", "x": {"kind": "steer"}}
        self.assertEqual(mail.listed_ids({"mailbox": table}), {3, 4})
        for meta in ({}, None, {"mailbox": None}, {"mailbox": ["3"]}):
            self.assertEqual(mail.listed_ids(meta), set())

    def test_the_mailbox_table_of_a_task(self):
        self.assertEqual(mail.mailbox_table({"meta": {"mailbox": {"3": {}}}}), {"3": {}})
        for task in ({}, {"meta": None}, {"meta": {}}, {"meta": {"mailbox": []}}):
            self.assertEqual(mail.mailbox_table(task), {})

    def test_message_rows_are_the_four_kinds(self):
        rows = [row(n, kind) for n, kind in enumerate(("ask", "task", "answer", "verify", "steer", "ack"))]
        self.assertEqual([r["kind"] for r in mail.message_rows(rows)], ["ask", "answer", "steer", "ack"])


class AckTest(unittest.TestCase):
    def test_only_a_finding_steer_has_findings_to_miss(self):
        steer = finding_steer(5)
        self.assertTrue(mail.is_finding_steer(steer))
        for other in (row(5, "answer", steer["body"]), row(5, "steer", "F1: one\n")):
            self.assertFalse(mail.is_finding_steer(other))
            self.assertEqual(mail.missing_findings(other, ack(6, 5)), [])
        self.assertEqual(mail.missing_findings(steer, ack(6, 5, "F2: done")), ["F1"])
        self.assertEqual(mail.missing_findings(steer, ack(6, 5, "F1: a\nF2: b")), [])
        self.assertEqual(mail.missing_findings(steer, None), ["F1", "F2"])

    def test_an_ack_of_the_attempt_counts_when_it_names_every_finding(self):
        rows = [finding_steer(5), ack(6, 5, "F1: a"), ack(7, 3), ack(8, 4, attempt=1), row(9, "answer", "Re: #2"),
                row(10, "ack", "no reference")]
        self.assertEqual(mail.acked_ids(rows, 2), {3})
        self.assertEqual(mail.acked_ids(rows + [ack(11, 5, "F1: a\nF2: b")], 2), {3, 5})

    def test_a_newer_answer_that_is_acked_settles_the_older_ones_of_its_ask(self):
        answers = [row(3, "answer", "Re: #1"), row(4, "answer", "Re: #2"), row(5, "answer", "Re: #1"), row(6, "answer", "Re: #1")]
        self.assertEqual(mail.settled_ids(answers, 2), set())
        self.assertEqual(mail.settled_ids(answers + [ack(7, 5)], 2), set())  # not the newest answer
        self.assertEqual(mail.settled_ids(answers + [ack(7, 6)], 2), {3, 5})
        self.assertEqual(mail.settled_ids(list(reversed(answers)) + [ack(7, 6)], 2), {3, 5})

    def test_answers_that_name_no_ask_settle_nothing(self):
        self.assertEqual(mail.settled_ids([row(3, "answer"), row(5, "answer"), ack(6, 5)], 2), set())

    def test_only_answers_of_the_attempt_that_name_an_ask_are_settled(self):
        newest = [row(9, "answer", "Re: #1"), ack(10, 9)]
        others = [row(3, "steer", "Re: #1"), row(4, "answer", "Re: #1", attempt=1), row(5, "answer", "no reference")]
        self.assertEqual(mail.settled_ids(others + newest, 2), set())
        for stray in (row(12, "steer", "Re: #1"), row(12, "answer", "Re: #1", attempt=1), row(12, "answer", "")):
            self.assertEqual(mail.settled_ids([row(3, "answer", "Re: #1"), stray, *newest], 2), {3})


class OpenTest(unittest.TestCase):
    ROWS = [row(1, "answer"), row(2, "steer", author="operator"), row(3, "ask"), row(4, "answer", attempt=1),
            row(5, "answer", author="worker"), row(6, "answer"), row(7, "steer")]
    META = listed(1, 2, 3, 4, 5, 7)

    def ids(self, rows, meta=META, listed_=None):
        return [r["id"] for r in mail.open_messages(rows, meta, 2, listed_)]

    def test_what_a_worker_still_has_to_read(self):
        self.assertEqual(self.ids(self.ROWS), [1, 2, 7])
        self.assertEqual(self.ids(self.ROWS + [ack(8, 2)]), [1, 7])

    def test_a_given_list_replaces_the_meta(self):
        self.assertEqual(self.ids(self.ROWS, listed_={6}), [6])
        self.assertEqual(self.ids(self.ROWS, listed_=set()), [])

    def test_a_settled_answer_is_not_open(self):
        rows = [row(1, "answer", "Re: #9"), row(2, "answer", "Re: #9"), ack(3, 2)]
        self.assertEqual(self.ids(rows), [])


if __name__ == "__main__":
    unittest.main()
