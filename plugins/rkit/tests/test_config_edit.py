"""Tests for scripts/config_edit.py and `config.py set`. Run: "$PY" plugins/rkit/tests/run_parallel.py (all tests, in parallel)"""

import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))

import config  # noqa: E402
from config_edit import EDITABLE, Refused, edited, new_value  # noqa: E402

FILE = """# mine
[sessions]
timezone = "UTC"
max_parallel = 6  # six are enough # really

[merge]
draft = true
disposable = [
  "a/",
]
"""


class TextTest(unittest.TestCase):
    def test_one_line_changes_and_its_comment_stays(self):
        self.assertEqual(edited(FILE, "sessions", "max_parallel", 4), FILE.replace("= 6", "= 4"))

    def test_a_key_is_taken_out(self):
        self.assertEqual(edited(FILE, "merge", "draft", None), FILE.replace("draft = true\n", ""))
        self.assertEqual(edited(FILE, "rounds", "cap", None), FILE)

    def test_a_new_key_goes_under_its_section(self):
        self.assertEqual(edited(FILE, "merge", "method", "squash"), FILE.replace("[merge]\n", '[merge]\nmethod = "squash"\n'))

    def test_a_new_section_goes_to_the_end(self):
        self.assertEqual(edited(FILE, "rounds", "cap", 2), FILE + "\n[rounds]\ncap = 2\n")
        self.assertEqual(edited("", "rounds", "cap", 2), "[rounds]\ncap = 2\n")
        self.assertEqual(edited("[sessions]", "sessions", "max_parallel", 2), "[sessions]\nmax_parallel = 2\n")

    def test_the_line_ends_of_the_file_stay(self):
        self.assertEqual(edited("[rounds]\r\ncap = 3\r\n", "rounds", "cap", 2), "[rounds]\r\ncap = 2\r\n")

    def test_a_hash_in_a_text_is_no_comment(self):
        self.assertEqual(edited('[advisor]\nmodel = "a#b"\n', "advisor", "model", "opus"), '[advisor]\nmodel = "opus"\n')

    def test_a_form_that_one_line_cannot_change_is_refused(self):
        for text in ('[models.judgement]\nmodel = "opus"\n', 'models.judgement = "opus"\n', 'models = { judgement = "opus" }\n',
                     '[advisor]\nmodel = """\nopus"""\n[models]\njudgement = {\n'):
            with self.subTest(text), self.assertRaises((Refused, tomllib.TOMLDecodeError)):
                edited(text, "models", "judgement", "sonnet")

    def test_a_look_alike_in_a_long_text_does_not_break_the_file(self):
        text = '[sessions]\ntimezone_label = """\nmax_parallel = 1\n"""\nmax_parallel = 6\n'
        with self.assertRaises(Refused):
            edited(text, "sessions", "max_parallel", 4)


class ValueTest(unittest.TestCase):
    def test_what_the_page_offers_is_taken(self):
        for section, key, value, stored in (
                ("sessions", "max_parallel", 30, 30), ("merge", "draft", False, False), ("merge", "method", "squash", "squash"),
                ("advisor", "model", "claude-x", "claude-x"), ("models", "judgement", {"model": "opus", "effort": None}, "opus"),
                ("models", "judgement", {"model": "opus", "effort": "high"}, {"model": "opus", "effort": "high"})):
            with self.subTest(key=key):
                self.assertEqual(new_value(section, key, "claude-x", value), stored)

    def test_anything_else_is_refused(self):
        for section, key, value in (
                ("sessions", "max_parallel", 0), ("sessions", "max_parallel", 31), ("sessions", "max_parallel", True),
                ("sessions", "max_parallel", "4"), ("merge", "draft", 1), ("merge", "method", "octopus"), ("merge", "method", ["merge"]),
                ("models", "judgement", "opus"), ("models", "judgement", {"model": "gpt", "effort": None}),
                ("models", "judgement", {"model": "opus", "effort": "huge"}), ("models", "judgement", {"model": "opus", "extra": 1}),
                ("sessions", "permission_mode", "bypassPermissions"), ("merge", "after_rebase", "rm x"), ("no", "key", 1)):
            with self.subTest(key=key, value=value), self.assertRaises(Refused):
                new_value(section, key, None, value)

    def test_no_key_that_loosens_a_permission_or_runs_a_command_is_editable(self):
        self.assertFalse({s for s, _ in EDITABLE} & {"constraints", "autonomy", "merge_rules", "hooks", "report", "taskgraph", "roles"})
        self.assertFalse({k for _, k in EDITABLE} & {"permission_mode", "after_rebase", "remote", "branch", "base"})


class CommandTest(unittest.TestCase):
    TRACKED = "[taskgraph]\nproject = 'demo'\n[models]\nimplementation = { model = 'sonnet', effort = 'high' }\n[sessions]\nmax_parallel = 3\n"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.local = os.path.join(self.root, config.LOCAL)
        self.write(config.TRACKED, self.TRACKED)

    def write(self, name, text):
        with open(os.path.join(self.root, name), "w") as fh:
            fh.write(text)

    def set(self, section, key, was, **more):
        request = {"version": 1, "section": section, "key": key, "was": was, **more}
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(json.dumps(request))), contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as end:
            config.main(["--root", self.root, "set"])
        return end.exception.code, json.loads(out.getvalue())["state"]

    def test_a_value_is_saved_in_the_local_file_and_restored(self):
        self.assertEqual(self.set("sessions", "max_parallel", 3, value=5), (0, "saved"))
        self.assertEqual(config.load(self.root)["sessions"]["max_parallel"], 5)
        self.assertEqual(self.set("sessions", "max_parallel", 5, reset=True), (0, "saved"))
        self.assertEqual(config.load(self.root)["sessions"]["max_parallel"], 3)
        with open(os.path.join(self.root, config.TRACKED)) as fh:
            self.assertEqual(fh.read(), self.TRACKED)
        self.assertEqual(sorted(os.listdir(self.root)), sorted([config.TRACKED, config.LOCAL]))

    def test_a_model_without_effort_does_not_keep_the_effort_of_the_tracked_file(self):
        self.set("models", "implementation", {"model": "sonnet", "effort": "high"}, value={"model": "opus", "effort": None})
        self.assertEqual(config.load(self.root)["models"]["implementation"], {"model": "opus", "effort": None})

    def test_a_value_that_changed_meanwhile_stays(self):
        self.write(config.LOCAL, "[sessions]\nmax_parallel = 7\n")
        self.assertEqual(self.set("sessions", "max_parallel", 3, value=5), (3, "changed"))
        self.assertEqual(config.load(self.root)["sessions"]["max_parallel"], 7)

    def test_a_key_outside_the_list_is_refused_and_writes_nothing(self):
        for more in ({"value": "bypassPermissions"}, {"reset": True}):
            self.assertEqual(self.set("sessions", "permission_mode", "auto", **more), (2, "refused"))
        self.assertEqual(self.set("sessions", ["x"], "auto", value=1), (2, "refused"))
        self.assertFalse(os.path.exists(self.local))

    def test_a_file_that_does_not_parse_stays_as_it_is(self):
        self.write(config.LOCAL, "[sessions\n")
        self.assertEqual(self.set("sessions", "max_parallel", 3, value=5), (2, "refused"))
        with open(self.local) as fh:
            self.assertEqual(fh.read(), "[sessions\n")

    def test_the_mode_and_a_symlink_stay(self):
        self.write("real.toml", "[rounds]\ncap = 3\n")
        real = os.path.join(self.root, "real.toml")
        os.chmod(real, 0o600)
        os.symlink("real.toml", self.local)
        self.assertEqual(self.set("rounds", "cap", 3, value=2), (0, "saved"))
        self.assertTrue(os.path.islink(self.local))
        self.assertEqual(stat.S_IMODE(os.stat(real).st_mode), 0o600)
        self.assertEqual(config.load(self.root)["rounds"]["cap"], 2)


if __name__ == "__main__":
    unittest.main()
