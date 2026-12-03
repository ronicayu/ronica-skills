"""Tests for scripts/orders.py (the format and the filter of standing orders) and the standing-orders warnings of `config.py check`.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)
"""

import contextlib
import io
import os
import sys
import tempfile
import textwrap
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))

import config  # noqa: E402
import orders  # noqa: E402

SOURCE = "(operator, 2026-12-01)"


def line(number, scope, text="do the thing, because it matters."):
    return f"{number}. {'[' + scope + '] ' if scope else ''}{text} {SOURCE}"


class ParseTest(unittest.TestCase):
    def test_scope_tags(self):
        self.assertEqual(orders.scope_of("all"), ("all", None))
        self.assertEqual(orders.scope_of("code"), ("kind", "code"))
        self.assertEqual(orders.scope_of("design-doc"), ("kind", "design-doc"))
        self.assertEqual(orders.scope_of("schema"), ("kind", "schema"))
        self.assertEqual(orders.scope_of("paths:apps/web/**, docs/*.md"), ("paths", ["apps/web/**", "docs/*.md"]))
        self.assertEqual(orders.scope_of("role:software-engineer"), ("role", "software-engineer"))
        for bad in ("paths:", "role:", "role:Big Name", "ui", "", None):
            self.assertIsNone(orders.scope_of(bad), bad)

    def test_an_order_has_a_number_scope_body_source_and_date_and_a_wrapped_line_joins_it(self):
        text = "1. [code] Run the linter, because CI fails, and\n   wrap here. (finding:stale-ref, 2026-12-03)\n\n2. no tag at all"
        blocks = orders.parse(text)
        found = [b for b in blocks if b["order"]]
        self.assertEqual([(b["number"], b["tag"], b["scope"]) for b in found], [(1, "code", ("kind", "code")), (2, None, None)])
        self.assertEqual((found[0]["source"], found[0]["date"], len(found[0]["lines"])), ("finding:stale-ref", "2026-12-03", 2))
        self.assertIn("and wrap here.", found[0]["body"])
        self.assertEqual((found[1]["source"], len(found[1]["lines"])), (None, 1))

    def test_stop_merge_headings_and_blank_lines_are_no_orders_and_end_an_order(self):
        text = "STOP: now\nMERGE: operator grant\n\n## General\n\n1. one\nMERGE: after one\n## Next\n2. two"
        blocks = orders.parse(text)
        self.assertEqual([b["number"] for b in blocks if b["order"]], [1, 2])
        self.assertEqual([len(b["lines"]) for b in blocks if b["order"]], [1, 1])
        self.assertIn("MERGE: after one", [b.get("text") for b in blocks])


class FilterTest(unittest.TestCase):
    TEXT = "\n".join(["MERGE: grant", "", "## General", "", line(1, "all"), "", line(2, None), "", line(3, "code"), "",
                      line(4, "design-doc"), "", line(5, "schema"), "", "## Web", "", line(6, "paths:apps/web/**"), "",
                      line(7, "role:architect"), "", "## Other", "", line(8, "role:rebase")])

    def kept(self, kind, paths=(), role=None):
        text, count, total = orders.filtered(self.TEXT, kind, list(paths), role)
        return [int(n) for n in __import__("re").findall(r"(?m)^(\d+)\.", text)], count, total, text

    def test_by_verify_kind(self):
        self.assertEqual(self.kept("code")[:3], ([1, 2, 3], 3, 8))
        self.assertEqual(self.kept("design-doc")[:3], ([1, 2, 4], 3, 8))
        self.assertEqual(self.kept("schema")[:3], ([1, 2, 5], 3, 8))

    def test_by_scope_paths(self):
        self.assertEqual(self.kept("code", ["apps/web/src/app.ts"])[0], [1, 2, 3, 6])
        self.assertEqual(self.kept("code", ["apps/web"])[0], [1, 2, 3, 6])  # a directory that holds the glob's files
        self.assertEqual(self.kept("code", ["apps/api/x.py"])[0], [1, 2, 3])
        self.assertEqual(orders.path_matches("docs/a.md", ["docs/"]), True)
        self.assertEqual(orders.path_matches("src/x.py", ["docs/**", "tests/*.py"]), False)
        self.assertEqual(orders.path_matches("tests/test_a.py", ["tests/*.py"]), True)

    def test_by_role(self):
        self.assertEqual(self.kept("design-doc", role="architect")[0], [1, 2, 4, 7])
        self.assertEqual(self.kept("code", role="rebase")[0], [1, 2, 3, 8])

    def test_a_legacy_unscoped_line_reaches_every_brief_and_a_file_with_no_tag_is_unchanged(self):
        for kind in (None, "code", "design-doc", "schema"):
            self.assertIn(2, self.kept(kind)[0])
        plain = "1. one\n\n2. two\n\nMERGE: x"
        self.assertFalse(orders.has_scopes(orders.parse(plain)))
        self.assertTrue(orders.has_scopes(orders.parse(self.TEXT)))
        self.assertEqual(orders.filtered(plain, "code", [], None), (plain, 2, 2))

    def test_stop_and_merge_lines_stay_and_a_heading_with_nothing_left_goes(self):
        kept = self.kept("code")[3]
        self.assertIn("MERGE: grant", kept)
        self.assertIn("## General", kept)
        self.assertNotIn("## Web", kept)
        self.assertNotIn("## Other", kept)
        self.assertNotIn("\n\n\n", kept)
        self.assertEqual(orders.filtered("STOP: halt\n\n" + line(1, "schema"), "code", [], None)[0], "STOP: halt")


class CheckTest(unittest.TestCase):
    WORKER = open(os.path.join(PLUGIN, "agents", "worker.md"), encoding="utf-8").read()

    def check(self, text):
        return orders.check(text, {"worker.md": self.WORKER})

    def test_a_clean_file_and_a_file_with_no_order_have_no_warning(self):
        self.assertEqual(self.check("None yet."), [])
        self.assertEqual(self.check("\n\n".join(line(n, "code", f"keep thing number {n} tidy, because reviewers read it carefully.") for n in range(1, 5))), [])

    def test_a_summary_line_with_counts_then_examples(self):
        text = "\n\n".join(["1. no tag and no source, one rule", f"2. [code] wrapped order, because it is long\n   and wraps. {SOURCE}",
                            "3. [code] tagged but no source"])
        out = self.check(text)
        self.assertEqual(out[0], "standing-orders.md: 3 orders, 1 without a scope tag; 2 without a source and date; 1 over more than one line. "
                                 "Add scope and source with the standing-orders skill")
        self.assertIn("  e.g. order 1 has no scope tag: no tag and no source, one rule", out)
        self.assertTrue(any(l.startswith("  e.g. order 3 has no source and date") for l in out))
        self.assertTrue(any(l.startswith("  e.g. order 2 spans several lines") for l in out))

    def test_each_warning_alone(self):
        self.assertIn("1 without a scope tag", self.check(f"1. keep thing tidy, because reviewers read it. {SOURCE}")[0])
        self.assertIn("1 without a source and date", self.check("1. [code] keep thing tidy, because reviewers read it.")[0])
        self.assertIn("1 over more than one line", self.check(f"1. [code] keep thing tidy,\n  because reviewers read it. {SOURCE}")[0])
        self.assertIn("1 without a scope tag", self.check(f"1. [ui] keep thing tidy, because reviewers read it. {SOURCE}")[0])  # an unknown tag

    def test_a_near_duplicate_of_a_real_worker_line_is_found_and_a_paraphrase_of_nothing_is_not(self):
        sentence = ("Fix the root cause; never hide the symptom with a special case, a loosened check or a new exemption")
        self.assertIn("Fix the root cause", self.WORKER)
        out = self.check(f"1. [all] {sentence}, because we say so. {SOURCE}")
        self.assertIn("1 near-duplicates of worker.md or a role", out[0])
        self.assertTrue(any("order 1 repeats worker.md" in l and "a duplicate goes stale" in l for l in out))
        self.assertEqual(self.check(f"1. [all] Name the staging database host in every migration note, because operators paste it. {SOURCE}"), [])
        self.assertEqual(self.check(f"1. [all] Fix the root cause. {SOURCE}"), [])  # under 6 words: never a duplicate

    def test_the_threshold_is_80_percent_of_the_orders_words_in_one_sentence(self):
        reference = {"role": "Always compile the generated bindings before you run the integration tests locally."}
        same = "Always compile the generated bindings before you run integration tests locally"
        some = "Always compile the bindings, then restart the database container and clear the caches"
        self.assertEqual(len(orders.near_duplicates(orders.parse(f"1. {same}"), reference)), 1)
        self.assertEqual(orders.near_duplicates(orders.parse(f"1. {some}"), reference), [])

    def test_the_budget_counts_legacy_all_and_kind_orders_and_not_role_or_path_orders(self):
        many = "\n\n".join(line(n, "code", f"order {n} says something distinct about topic{n}, because reasons{n}.") for n in range(1, 42))
        out = self.check(many)
        self.assertIn("a brief of one verify kind gets up to 41 (budget about 40)", out[0])
        scoped = "\n\n".join(line(n, "role:architect", f"order {n} says something distinct about topic{n}, because reasons{n}.") for n in range(1, 60))
        self.assertEqual(self.check(scoped), [])
        design = many + "\n\n" + "\n\n".join(line(100 + n, "design-doc", f"design {n} says something distinct about subject{n}, because why{n}.") for n in range(1, 5))
        self.assertEqual(orders.applicable_counts(orders.parse(design)), {"code": 41, "design-doc": 4, "schema": 0})


class ConfigCheckTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write('[taskgraph]\nproject = "demo"\n[sessions]\ntimezone = "UTC"\n')

    def run_check(self):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), unittest.mock.patch.object(
                config, "taskgraph_app_notes", lambda cfg: ([], [])), unittest.mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.root}):
            try:
                config.main(["--root", self.root, "check"])
            except SystemExit as exc:
                code = exc.code or 0
        return code, out.getvalue(), err.getvalue()

    def write_orders(self, text):
        os.makedirs(os.path.join(self.root, ".agentic-team"), exist_ok=True)
        with open(os.path.join(self.root, ".agentic-team", "standing-orders.md"), "w") as fh:
            fh.write(text)

    def test_the_warnings_never_fail_the_check_and_the_comment_header_is_ignored(self):
        self.write_orders(textwrap.dedent("""\
            # Standing orders

            <!--
            1. [code] an example line in the comment, because it shows the format. (operator, 2026-12-01)
            -->

            1. keep it tidy
            2. keep it tidy, again
            """))
        code, out, err = self.run_check()
        self.assertEqual((code, out), (0, "ok\n"))
        self.assertIn("config.py: warning: standing-orders.md: 2 orders, 2 without a scope tag; 2 without a source and date.", err)
        self.assertIn("e.g. order 1 has no scope tag: keep it tidy", err)

    def test_no_file_and_a_clean_file_print_nothing(self):
        self.assertEqual(self.run_check(), (0, "ok\n", ""))
        self.write_orders(f"1. [all] keep thing number one tidy, because reviewers read it. {SOURCE}\n")
        self.assertEqual(self.run_check(), (0, "ok\n", ""))


if __name__ == "__main__":
    import unittest.mock  # noqa: F401
    unittest.main()
