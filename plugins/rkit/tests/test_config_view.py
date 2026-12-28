"""Tests for scripts/config_view.py. Run: "$PY" plugins/rkit/tests/run_parallel.py (all tests, in parallel)"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))

import config  # noqa: E402
import config_view  # noqa: E402


class DescribeTest(unittest.TestCase):
    def view(self, tracked="", local=None, redact=lambda text: text):
        with tempfile.TemporaryDirectory() as root:
            for name, text in ((config.TRACKED, tracked), (config.LOCAL, local)):
                if text is not None:
                    with open(os.path.join(root, name), "w") as fh:
                        fh.write(text)
            loaded = config.load(root)
            return config_view.describe(loaded, loaded.tracked, loaded.local, config.problems(loaded), redact)

    def key(self, view, section, name):
        return next(k for s in view["sections"] if s["name"] == section for k in s["keys"] if k["name"] == name)

    def test_each_key_of_the_schema_is_there_with_its_meaning(self):
        view = self.view()
        self.assertEqual([(s["name"], [k["name"] for k in s["keys"]]) for s in view["sections"]],
                         [(name, list(keys)) for name, keys in config.SCHEMA.items()])
        self.assertTrue(all(k["about"] for s in view["sections"] for k in s["keys"]))

    def test_the_source_is_the_file_that_wins_or_nothing_for_a_default(self):
        view = self.view("[sessions]\nmax_parallel = 3\ntimezone = 'UTC'\n", "[sessions]\nmax_parallel = 5\n")
        found = {name: (self.key(view, "sessions", name)["value"], self.key(view, "sessions", name)["source"])
                 for name in ("max_parallel", "timezone", "permission_mode")}
        self.assertEqual(found, {"max_parallel": (5, config.LOCAL), "timezone": ("UTC", config.TRACKED), "permission_mode": ("auto", None)})

    def test_a_model_reads_as_one_text(self):
        view = self.view("[models]\njudgement = 'opus'\n[models.overrides]\n'data migration' = { model = 'opus', effort = 'high' }\n")
        self.assertEqual([self.key(view, "models", name)["value"] for name in ("judgement", "implementation", "overrides", "verifier")],
                         ["opus", "sonnet \u00b7 high", {"data migration": "opus \u00b7 high"}, None])

    def test_every_text_is_redacted(self):
        view = self.view("[constraints]\nforbidden = ['say s3cret']\n[models.overrides]\n's3cret work' = 's3cret'\n",
                         redact=lambda text: text.replace("s3cret", "[hidden]"))
        self.assertNotIn("s3cret", json.dumps(view))
        self.assertEqual(self.key(view, "constraints", "forbidden")["value"], ["say [hidden]"])

    def test_the_rules_of_the_workflows_are_a_section_of_their_own(self):
        view = self.view("[[workflow_rule]]\nname = 'billing'\nmatch_paths = ['src/billing/**']\nrisk = 'high'\n")
        self.assertEqual(view["sections"][-1]["keys"], [{"name": "billing", "about": "", "source": config.TRACKED,
                                                         "value": {"name": "billing", "match_paths": ["src/billing/**"], "risk": "high"}}])

    def test_a_key_that_may_be_changed_says_how(self):
        view = self.view("[models]\njudgement = 'claude-x'\n[sessions]\nmax_parallel = 3\n", "[sessions]\nmax_parallel = 5\n")
        self.assertEqual(self.key(view, "sessions", "max_parallel")["edit"], {"type": "number", "min": 1, "max": 30, "value": 5, "restore": 3})
        judgement = self.key(view, "models", "judgement")["edit"]
        self.assertEqual((judgement["value"], judgement["models"][-1]), ({"model": "claude-x", "effort": None}, "claude-x"))
        self.assertNotIn("restore", judgement)
        self.assertEqual(self.key(view, "merge", "method")["edit"]["options"], ["merge", "squash", "rebase"])
        for section, name in (("autonomy", "grant"), ("sessions", "permission_mode"), ("merge", "after_rebase"), ("taskgraph", "project")):
            self.assertNotIn("edit", self.key(view, section, name))

    def test_a_hidden_value_is_not_edited(self):
        view = self.view("[advisor]\nmodel = 's3cret'\n", redact=lambda text: text.replace("s3cret", "[hidden]"))
        self.assertNotIn("edit", self.key(view, "advisor", "model"))

    def test_a_relative_link_becomes_text(self):
        self.assertNotRegex(json.dumps(self.view()), r"\]\((?!https?://)")


class CommandTest(unittest.TestCase):
    def details(self, text):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as root, contextlib.redirect_stdout(out):
            with open(os.path.join(root, config.TRACKED), "w") as fh:
                fh.write(text)
            config.main(["--root", root, "show", "--details"])
        return json.loads(out.getvalue())

    def test_a_token_is_hidden_and_view_redact_applies(self):
        token = "ghp_" + "a" * 30
        view = self.details(f"[constraints]\nforbidden = ['use {token}', 'ask Mallory']\n[view]\nredact = ['Mallory']\n")
        forbidden = next(k["value"] for s in view["sections"] for k in s["keys"] if k["name"] == "forbidden")
        self.assertEqual(forbidden, ["use [redacted:github-token]", "ask [redacted:config]"])

    def test_a_broken_config_is_shown_with_its_problems(self):
        view = self.details("[taskgraph]\nproject = 'demo'\n[sessions]\nmax_parallel = 2026-01-02\n[view]\nredact = ['(']\n")
        self.assertEqual(len(view["problems"]), 2)
        self.assertIn("max_parallel", view["problems"][0])
        self.assertIn("2026-01-02", json.dumps(view["sections"]))


if __name__ == "__main__":
    unittest.main()
