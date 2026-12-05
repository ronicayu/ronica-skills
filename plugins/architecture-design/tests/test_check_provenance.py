"""Tests for the pattern provenance checker."""

import os
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..", "skills", "architecture-design", "scripts",
)
sys.path.insert(0, SCRIPTS)

import check_provenance as cp  # noqa: E402

CATALOGUE_HEAD = """# Patterns: how the system is split

Read `../pattern-selection.md` first.

Contents: layered single deployable · modular monolith

"""

CATALOGUE_LAYERED = """## Layered single deployable

- **Shape:** one deployable, split by layer.
- **Fits when:** one small team; one business area.
- **Costs:** every feature touches every layer.
- **Goes wrong when:** the product grows several business areas.
- **Start with:** three layers.

"""

CATALOGUE_MODULAR = """## Modular monolith

- **Shape:** one deployable, split by module.
- **Fits when:** one team, or a few that release together.
- **Costs:** one release train.
- **Goes wrong when:** boundaries erode.
- **Start with:** two modules.
"""

CATALOGUE = CATALOGUE_HEAD + CATALOGUE_LAYERED + CATALOGUE_MODULAR

PROVENANCE_HEAD = "# Provenance: structure.md\n\n"

PROV_LAYERED = """## Layered single deployable

### Fits when
- definition | Fowler. Patterns of Enterprise Application Architecture. 2002. Chapter 1 | https://example.org/layers | "one small team and one business area"
- case | Example Org. A layered system. 2020 | https://example.org/layers-case | "the team shipped one business area at a time"

### Costs
- definition | Fowler. Patterns of Enterprise Application Architecture. 2002. Chapter 1 | https://example.org/layers | "every feature touches every layer"
- case | Example Org. A layered system. 2020 | https://example.org/layers-case | "a change in the data layer reached every screen"

### Goes wrong when
- definition | Fowler. Patterns of Enterprise Application Architecture. 2002. Chapter 1 | https://example.org/layers | "the product grows several business areas"
- case | Example Org. A layered system. 2020 | https://example.org/layers-case | "two business areas broke each other"

"""

PROV_MODULAR = """## Modular monolith

### Fits when
- definition | Fowler. Patterns of Enterprise Application Architecture. 2002. Chapter 1 | https://example.org/modules | "one team releases together"
- case | Example Org. A modular monolith. 2021 | https://example.org/modules-case | "the team split the product into two modules"

### Costs
- definition | Fowler. Patterns of Enterprise Application Architecture. 2002. Chapter 1 | https://example.org/modules | "one release train"
- case | Example Org. A modular monolith. 2021 | https://example.org/modules-case | "a slow module held the release"

### Goes wrong when
- definition | Fowler. Patterns of Enterprise Application Architecture. 2002. Chapter 1 | https://example.org/modules | "the module boundaries erode"
- case | Example Org. A modular monolith. 2021 | https://example.org/modules-case | "the import rule was dropped from the build"

"""

PROVENANCE = PROVENANCE_HEAD + PROV_LAYERED + PROV_MODULAR

RULES = """# Patterns: which choices combine

| # | If you choose | Then | Because |
| --- | --- | --- | --- |
| 1 | One deployable | The parts call each other in process | There is one process |
| 2 | A work queue | The work is safe to run twice | A queue may deliver twice |
"""

RULES_HEAD = "# Provenance: combinations.md\n\n"

RULE_ONE = """## 1. One deployable calls in process
- definition | Author. Title. 2021 | https://example.org/rule-1 | "one process and one release"
- case | Example Org. A post. 2022 | https://example.org/rule-1-case | "the parts called each other in process"

"""

RULE_TWO = """## 2. A work queue needs safe work
- definition | Author. Title. 2021 | https://example.org/rule-2 | "a queue may deliver a message more than once"
- case | Example Org. A post. 2022 | https://example.org/rule-2-case | "the retried job ran twice"
"""

RULES_PROVENANCE = RULES_HEAD + RULE_ONE + RULE_TWO

FILES = {
    "structure.md": CATALOGUE,
    "provenance/structure.md": PROVENANCE,
    "combinations.md": RULES,
    "provenance/combinations.md": RULES_PROVENANCE,
}

WORDS_31 = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty twenty-one twenty-two twenty-three "
    "twenty-four twenty-five twenty-six twenty-seven twenty-eight twenty-nine thirty thirty-one"
)


def mutate(text, old, new):
    assert old in text, old
    return text.replace(old, new, 1)


def drop_line(text, marker):
    lines = text.splitlines(keepends=True)
    kept = [line for line in lines if marker not in line]
    assert len(kept) < len(lines), marker
    return "".join(kept)


class Fixture(unittest.TestCase):
    def build(self, **overrides):
        root = self.enterContext(tempfile.TemporaryDirectory())
        for name, text in {**FILES, **overrides}.items():
            if text is None:
                continue
            path = os.path.join(root, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
        return root

    def codes(self, patterns):
        return sorted({finding[1] for finding in cp.check(patterns) if finding[0] == "ERROR"})

    def warnings(self, patterns):
        return sorted({finding[1] for finding in cp.check(patterns) if finding[0] == "WARN"})


class Clean(Fixture):
    def test_clean_set_has_no_finding(self):
        self.assertEqual(cp.check(self.build()), [])


class OfflineCodes(Fixture):
    def test_provenance_without_its_catalogue_file(self):
        root = self.build(**{"provenance/data.md": "# Provenance: data.md\n"})
        self.assertIn("K2", self.codes(root))

    def test_missing_provenance_section(self):
        root = self.build(**{"provenance/structure.md": PROVENANCE_HEAD + PROV_LAYERED})
        self.assertIn("V1", self.codes(root))

    def test_missing_definition_row(self):
        text = drop_line(PROVENANCE, "every feature touches every layer")
        self.assertIn("V2", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_missing_case_row(self):
        text = drop_line(PROVENANCE, "a change in the data layer reached every screen")
        self.assertIn("V3", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_unknown_row_kind(self):
        text = mutate(PROVENANCE, "- definition |", "- reference |")
        self.assertIn("V4", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_url_without_https(self):
        text = mutate(PROVENANCE, "https://example.org/layers |", "http://example.org/layers |")
        self.assertIn("V4", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_quote_without_double_quotes(self):
        text = mutate(
            PROVENANCE,
            '"one small team and one business area"',
            "one small team and one business area",
        )
        self.assertIn("V4", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_empty_source(self):
        text = mutate(
            PROVENANCE,
            "| Fowler. Patterns of Enterprise Application Architecture. 2002. Chapter 1 |",
            "|  |",
        )
        self.assertIn("V4", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_quote_longer_than_forty_words(self):
        long_quote = " ".join(f"word{i}" for i in range(41))
        text = mutate(PROVENANCE, '"one release train"', f'"{long_quote}"')
        self.assertIn("V4", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_stale_provenance_section(self):
        text = PROVENANCE + '\n## Old pattern\n\n### Fits when\n- definition | A. B. 2020 | https://example.org/x | "a quote"\n'
        self.assertIn("V5", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_stale_provenance_line(self):
        text = mutate(
            PROVENANCE,
            "## Modular monolith\n",
            '## Modular monolith\n\n### Start with\n- definition | A. B. 2020 | https://example.org/x | "a quote"\n',
        )
        self.assertIn("V5", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_pattern_without_sourced_lines(self):
        text = drop_line(CATALOGUE, "**Fits when:** one team")
        text = drop_line(text, "**Costs:** one release train")
        text = drop_line(text, "**Goes wrong when:** boundaries erode")
        self.assertIn("V6", self.codes(self.build(**{"structure.md": text})))

    def test_catalogue_without_provenance_file(self):
        root = self.build(**{"provenance/structure.md": None})
        self.assertIn("V7", self.codes(root))

    def test_contents_line_out_of_order(self):
        text = mutate(CATALOGUE, "layered single deployable · modular monolith", "modular monolith · layered single deployable")
        self.assertIn("K1", self.codes(self.build(**{"structure.md": text})))

    def test_quote_of_one_letter(self):
        text = mutate(PROVENANCE, '"one small team and one business area"', '"x"')
        self.assertIn("V4", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_url_field_with_words_after_the_address(self):
        text = mutate(PROVENANCE, "https://example.org/layers |", "https://example.org/layers (see also) |")
        self.assertIn("V4", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_url_field_with_two_addresses(self):
        text = mutate(PROVENANCE, "https://example.org/layers |", "https://example.org/layers,https://example.org/other |")
        self.assertIn("V4", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_quote_with_a_short_piece_between_ellipses(self):
        for quote in ('"one ... area"', '"one small team ... area"', '"... ... ..."'):
            text = mutate(PROVENANCE, '"one small team and one business area"', quote)
            self.assertIn("V4", self.codes(self.build(**{"provenance/structure.md": text})), quote)

    def test_row_above_the_first_pattern_heading(self):
        row = '- definition | Author. Title. 2021 | https://example.org/layers | "one small team and one business area"\n'
        self.assertTrue(self.codes(self.build(**{"provenance/structure.md": row + PROVENANCE})))

    def test_row_above_the_first_line_heading(self):
        row = '- definition | Author. Title. 2021 | https://example.org/layers | "one small team and one business area"\n'
        text = mutate(PROVENANCE, "## Layered single deployable\n", "## Layered single deployable\n" + row)
        self.assertIn("V8", self.codes(self.build(**{"provenance/structure.md": text})))

    def test_long_quote_warns_only(self):
        text = mutate(PROVENANCE, '"one release train"', f'"{WORDS_31}"')
        root = self.build(**{"provenance/structure.md": text})
        self.assertEqual(self.codes(root), [])
        self.assertEqual(self.warnings(root), ["W1"])


class Rules(Fixture):
    def test_rule_without_provenance_section(self):
        text = RULES_HEAD + RULE_ONE
        self.assertIn("C1", self.codes(self.build(**{"provenance/combinations.md": text})))

    def test_stale_rule_provenance(self):
        text = RULES_PROVENANCE + '\n## 9. A stale rule\n- definition | A. B. 2020 | https://example.org/x | "a quote of four words"\n'
        self.assertIn("C2", self.codes(self.build(**{"provenance/combinations.md": text})))


class RuleNumbers(Fixture):
    def test_rule_number_used_twice_in_the_table(self):
        text = RULES + "| 2 | A second rule two | Something else | No reason |\n"
        self.assertIn("C3", self.codes(self.build(**{"combinations.md": text})))

    def test_rule_with_two_provenance_sections(self):
        self.assertIn("C3", self.codes(self.build(**{"provenance/combinations.md": RULES_PROVENANCE + "\n" + RULE_TWO})))


class Complete(Fixture):
    def all_files(self, **overrides):
        files = {name: CATALOGUE for name in cp.CATALOGUE_FILES}
        files.update({f"provenance/{name}": PROVENANCE for name in cp.CATALOGUE_FILES})
        return self.build(**{**files, **overrides})

    def codes_complete(self, patterns):
        return sorted({finding[1] for finding in cp.check(patterns, complete=True) if finding[0] == "ERROR"})

    def test_complete_set_has_no_finding(self):
        self.assertEqual(self.codes_complete(self.all_files()), [])

    def test_fixture_with_one_catalogue_file_is_incomplete(self):
        self.assertEqual(self.codes_complete(self.build()), ["K3"])

    def test_rules_file_missing(self):
        patterns = self.all_files(**{"combinations.md": None, "provenance/combinations.md": None})
        self.assertEqual(self.codes_complete(patterns), ["K3"])

    def test_catalogue_file_missing_with_its_provenance(self):
        patterns = self.all_files(**{"data.md": None, "provenance/data.md": None})
        self.assertEqual(self.codes_complete(patterns), ["K3"])

    def test_catalogue_file_the_checker_does_not_know(self):
        self.assertEqual(self.codes_complete(self.all_files(**{"extra.md": CATALOGUE})), ["K3"])

    def test_the_skill_folder_is_complete(self):
        self.assertEqual([f for f in cp.check(cp.DEFAULT_PATTERNS, complete=True) if f[0] == "ERROR"], [])


class Quotes(unittest.TestCase):
    def test_found_after_normalisation(self):
        text = "The team’s work — first line,\nsecond line of the SAME team."
        quote = "the team's work - first line, second line of the same"
        self.assertTrue(cp.quote_in_text(quote, text))

    def test_one_word_differs(self):
        self.assertFalse(cp.quote_in_text("the team owns the data", "the team owns the report"))

    def test_ellipsis_pieces_in_order(self):
        self.assertTrue(cp.quote_in_text("alpha ... delta", "alpha beta gamma delta"))

    def test_ellipsis_pieces_out_of_order(self):
        self.assertFalse(cp.quote_in_text("delta ... alpha", "alpha beta gamma delta"))

    def test_found_when_a_stripped_tag_left_a_space_before_punctuation(self):
        text = cp.extract_text(b"<p>one <em>writer</em>, one <b>owner</b>.</p>", "text/html")
        self.assertTrue(cp.quote_in_text("one writer, one owner.", text))

    def test_found_when_a_pdf_broke_a_word_at_the_line_end(self):
        self.assertTrue(cp.quote_in_text("a response when it arrives at a system", "a response when it ar-\nrives at a system"))

    def test_not_found_when_the_words_differ_after_loosening(self):
        self.assertFalse(cp.quote_in_text("one writer, one owner", "one writer, two owners"))

    def test_not_found_when_two_words_are_one_word_on_the_page(self):
        self.assertFalse(cp.quote_in_text("the service is not able to scale", "the service is notable to scale"))

    def test_found_when_a_stripped_tag_left_a_space_inside_brackets(self):
        text = cp.extract_text(b"<p>content (<abbr>UGC</abbr>) on <i>customer</i> pages</p>", "text/html")
        self.assertTrue(cp.quote_in_text("content (UGC) on customer pages", text))

    def test_found_when_a_pdf_broke_a_compound_at_its_hyphen(self):
        self.assertTrue(cp.quote_in_text("an event-driven system", "an event-\ndriven system"))

    def test_ellipsis_pieces_far_apart(self):
        text = "alpha " + "filler " * 80 + "delta"
        self.assertFalse(cp.quote_in_text("alpha ... delta", text))

    def test_ellipsis_uses_a_later_copy_of_the_first_piece(self):
        text = "alpha " + "filler " * 80 + "alpha beta delta"
        self.assertTrue(cp.quote_in_text("alpha ... delta", text))


class Online(Fixture):
    """The online check, without the network: every page is put in the cache first."""

    def cached(self, patterns, skip=()):
        cache = self.enterContext(tempfile.TemporaryDirectory())
        page = " ".join(row.quote for row in cp.provenance_rows(patterns)).encode("utf-8")
        for row in cp.provenance_rows(patterns):
            if row.url in skip:
                continue
            folder = os.path.join(cache, cp.hashlib.sha256(row.url.encode("utf-8")).hexdigest())
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "body"), "wb") as handle:
                handle.write(b"<p>" + page + b"</p>")
        return cache

    def run_cli(self, patterns, cache, *flags):
        return subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "check_provenance.py"), "--patterns", patterns, "--online", "--cache", cache, *flags],
            capture_output=True, text=True, check=False,
        )

    def test_every_quote_found(self):
        patterns = self.build()
        result = self.run_cli(patterns, self.cached(patterns))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("0 NOT FOUND, 0 FETCH FAILED", result.stdout)

    def test_quote_not_on_its_page_exits_one(self):
        patterns = self.build()
        cache = self.cached(patterns)
        text = mutate(PROVENANCE, '"one small team and one business area"', '"one large team and one business area"')
        changed = self.build(**{"provenance/structure.md": text})
        result = self.run_cli(changed, cache)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("1 NOT FOUND", result.stdout)

    def test_page_that_cannot_be_fetched_fails_only_when_strict(self):
        dead = "https://localhost:1/refused"
        text = mutate(PROVENANCE, "https://example.org/layers-case |", dead + " |")
        patterns = self.build(**{"provenance/structure.md": text})
        cache = self.cached(patterns, skip=(dead,))
        loose = self.run_cli(patterns, cache)
        self.assertEqual(loose.returncode, 0, loose.stdout)
        self.assertIn("1 FETCH FAILED", loose.stdout)
        self.assertEqual(self.run_cli(patterns, cache, "--strict").returncode, 1)


class Extract(unittest.TestCase):
    def test_script_and_style_dropped_and_entities_unescaped(self):
        body = (
            b"<html><head><style>p { color: red; }</style>"
            b"<script>var secret = 1;</script></head>"
            b"<body><p>Fish &amp; chips, 1 &lt; 2</p></body></html>"
        )
        text = cp.extract_text(body, "text/html")
        self.assertNotIn("secret", text)
        self.assertNotIn("color", text)
        self.assertIn("Fish & chips, 1 < 2", text)

    def test_plain_text_is_kept(self):
        self.assertIn("plain text", cp.extract_text(b"plain text", "text/plain"))


class CommandLine(Fixture):
    def run_cli(self, patterns):
        return subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "check_provenance.py"), "--patterns", patterns],
            capture_output=True, text=True, check=False,
        )

    def test_exit_zero_on_clean_set(self):
        result = self.run_cli(self.build())
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("0 error(s)", result.stdout)

    def test_exit_one_on_mutated_set(self):
        text = mutate(CATALOGUE, "layered single deployable · modular monolith", "modular monolith · layered single deployable")
        result = self.run_cli(self.build(**{"structure.md": text}))
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("ERROR K1", result.stdout)

    def test_exit_one_when_complete_is_asked_of_a_partial_set(self):
        result = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "check_provenance.py"), "--patterns", self.build(), "--complete"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("ERROR K3", result.stdout)

    def test_exit_two_on_missing_folder(self):
        result = self.run_cli("/nonexistent/patterns")
        self.assertEqual(result.returncode, 2)

    def test_exit_two_on_a_folder_without_a_catalogue_file(self):
        with tempfile.TemporaryDirectory() as empty:
            result = self.run_cli(empty)
        self.assertEqual(result.returncode, 2)
        self.assertIn("no catalogue file", result.stderr)


if __name__ == "__main__":
    unittest.main()
