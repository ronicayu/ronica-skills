"""Tests for the architecture inputs page checker."""

import os
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..", "skills", "architecture-inputs", "scripts",
)
sys.path.insert(0, SCRIPTS)

import check_inputs_page as cip  # noqa: E402

READY = """# Architecture inputs: Fieldbook

- **Status:** Ready for design (2026-02-12, confirmed by the owner)
- **Covers:** the whole product
- **Last updated:** 2026-02-12
- **Sources read:** docs/owner-notes.md

## 1 Goal and outcomes

- **Goal:** shorten the time from request to delivery [said 2026-02-10]
- **Judged by:** the owner [said 2026-02-10]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Lead time | days | unknown | set after the baseline | [said 2026-02-10] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Staff | 14 | no | the team chat | [said 2026-02-10] |

1. **First design**: request to drawings. Unhappy paths: rejected, superseded. [found docs/flows.md]

## 3 Scope and design freedom

- **First version does:** request and change to drawings [said 2026-02-10]
- **Design freedom:** may replace the existing structure [said 2026-02-10]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Parts list | specgen | 30 a year | 10 years | staff | [said 2026-02-10] |

## 5 Quality goals, ranked

1. **No extra data entry for staff** [said 2026-02-10]
2. **No change is lost** [said 2026-02-10]
3. **Fast regeneration** [said 2026-02-10]

- **When they conflict:** goal 1 wins over goal 3 [said 2026-02-10]
- **Defends against:** staff mistakes [said 2026-02-10]
- **Does not defend against:** outside attackers [said 2026-02-10]
- **Exposed:** the chat channel only [said 2026-02-10]

## 6 Constraints and stage

- **Stage:** not live [said 2026-02-10]
- **Acceptable downtime:** half a day [default] adds no failover

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| Other companies use it | unlikely | none | [said 2026-02-10] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| PostgreSQL | owner | 2025-11-15 | docs/api-design.md | fixed | - |

## Defaults in force

| Default | Costs the design |
| --- | --- |
| Half a day of downtime is acceptable | no failover is designed |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| version | a design version | docs/flows.md |
"""

DRAFT = READY.replace(
    "- **Status:** Ready for design (2026-02-12, confirmed by the owner)",
    "- **Status:** Draft, 1 blocking gaps",
).replace(
    "## 1 Goal and outcomes",
    "## Blocking questions\n\n1. **(first)** Who could misuse this?\n"
    "   Default: staff only. If different: per-person login.\n\n## 1 Goal and outcomes",
).replace(
    "- **Defends against:** staff mistakes [said 2026-02-10]",
    "- **Defends against:** staff mistakes [default] adds no per-person login",
)


def codes(text, level="ERROR"):
    return sorted({f[1] for f in cip.check(text) if f[0] == level})


class ValidPages(unittest.TestCase):
    def test_ready_page_has_no_error(self):
        self.assertEqual(codes(READY), [])

    def test_draft_page_has_no_error(self):
        self.assertEqual(codes(DRAFT), [])


class Status(unittest.TestCase):
    def test_missing_status_line(self):
        self.assertIn("S1", codes(READY.replace("- **Status:**", "- **State:**")))

    def test_unknown_status_value(self):
        self.assertIn("S1", codes(READY.replace("Ready for design (2026-02-12, confirmed by the owner)", "Done")))

    def test_missing_section(self):
        self.assertIn("S2", codes(READY.replace("## 7 Expected change", "## Expected change")))

    def test_draft_count_differs_from_questions(self):
        self.assertIn("S3", codes(DRAFT.replace("Draft, 1 blocking gaps", "Draft, 4 blocking gaps")))

    def test_draft_without_questions(self):
        self.assertIn("S4", codes(DRAFT.replace("1. **(first)** Who could misuse this?", "Who could misuse this?")))


class Labels(unittest.TestCase):
    def test_bullet_without_label(self):
        self.assertIn("L1", codes(READY.replace("- **Judged by:** the owner [said 2026-02-10]", "- **Judged by:** the owner")))

    def test_numbered_flow_without_label(self):
        self.assertIn("L1", codes(READY.replace(" [found docs/flows.md]", "")))

    def test_table_row_without_source(self):
        self.assertIn("L2", codes(READY.replace("| Staff | 14 | no | the team chat | [said 2026-02-10] |", "| Staff | 14 | no | the team chat | |")))

    def test_decision_without_place(self):
        self.assertIn("L3", codes(READY.replace("| docs/api-design.md | fixed |", "| | fixed |")))

    def test_field_paragraph_without_label(self):
        page = READY.replace("## 5 Quality goals, ranked", "**Core, supporting, generic:** specgen is the core\n\n## 5 Quality goals, ranked")
        self.assertNotEqual(page, READY)
        self.assertIn("L1", codes(page))

    def test_field_paragraph_with_label(self):
        page = READY.replace("## 5 Quality goals, ranked", "**Core, supporting, generic:** specgen is the core [said 2026-02-10]\n\n## 5 Quality goals, ranked")
        self.assertEqual(codes(page), [])

    def test_pointer_to_the_glossary_needs_no_label(self):
        page = READY.replace("## 5 Quality goals, ranked", "**Terms with more than one meaning:** version; see Appendix A.\n\n## 5 Quality goals, ranked")
        self.assertEqual(codes(page), [])

    def test_label_word_inside_a_path_is_not_a_label(self):
        page = READY.replace("| Staff | 14 | no | the team chat | [said 2026-02-10] |", "| Staff | 14 | no | the team chat | docs/founders.md |")
        self.assertIn("L2", codes(page))

    def test_label_word_inside_a_sentence_is_not_a_label(self):
        page = READY.replace("| Staff | 14 | no | the team chat | [said 2026-02-10] |", "| Staff | 14 | no | the team chat | the owner said so |")
        self.assertIn("L2", codes(page))

    def test_bare_label_at_the_start_of_the_cell_counts(self):
        page = READY.replace("| Staff | 14 | no | the team chat | [said 2026-02-10] |", "| Staff | 14 | no | the team chat | said 2026-02-10 |")
        self.assertEqual(codes(page), [])

    def test_separator_row_with_colons_is_not_a_data_row(self):
        for sep in ("| :-- | :-: | --: | - |", "|:---|:---:|---:|---|", "| :--- | :--- | :--- | :--- |"):
            page = READY.replace(
                "| Direction | Likely, possible or unlikely | Horizon | Source |\n| --- | --- | --- | --- |",
                "| Direction | Likely, possible or unlikely | Horizon | Source |\n" + sep,
            )
            self.assertNotEqual(page, READY)
            self.assertEqual(codes(page), [], sep)


class ReaderAids(unittest.TestCase):
    LEGEND = (
        "Each line carries its source, in square brackets. `said`: the owner said it, on that date. `found`: read in that file. "
"`found, proposed`: a document proposes it and nobody has accepted it. `default`: an assumption nobody has confirmed, followed by what it costs the design. "
        "`gap`: nobody knows yet. Under Decided, `fixed` means the design must keep the decision, `open` means the design may change it, "
        "`not asked` means it waits for the owner's answer, and a dash means the question does not apply.\n\n"
    )

    def test_the_legend_of_the_template_is_not_a_fact_line(self):
        for page in (READY.replace("## 1 Goal and outcomes", self.LEGEND + "## 1 Goal and outcomes"),
                     READY.replace("## 1 Goal and outcomes\n", "## 1 Goal and outcomes\n\n" + self.LEGEND)):
            self.assertNotEqual(page, READY)
            self.assertEqual([f[:2] for f in cip.check(page)], [f[:2] for f in cip.check(READY)])

    def test_the_legend_in_the_template_matches_the_tested_one(self):
        with open(os.path.join(SCRIPTS, "..", "references", "inputs-template.md"), encoding="utf-8") as handle:
            self.assertIn(self.LEGEND.strip(), handle.read())

    def test_open_decision_without_source(self):
        page = READY.replace("## Defaults in force", "**Open:**\n\n| Decision | Options already named | Blocks | Source |\n| --- | --- | --- | --- |\n| Which store | A; B | the data model | |\n\n## Defaults in force")
        self.assertIn("L2", codes(page))

    def test_open_decision_with_source(self):
        page = READY.replace("## Defaults in force", "**Open:**\n\n| Decision | Options already named | Blocks | Source |\n| --- | --- | --- | --- |\n| Which store | A; B | the data model | [found docs/x.md] |\n\n## Defaults in force")
        self.assertEqual(codes(page), [])


class Gate(unittest.TestCase):
    def test_ready_with_default_adversary(self):
        text = READY.replace(
            "- **Defends against:** staff mistakes [said 2026-02-10]",
            "- **Defends against:** staff mistakes [default] adds nothing",
        )
        self.assertIn("G2", codes(text))

    def test_ready_with_gap_stage(self):
        self.assertIn("G2", codes(READY.replace("- **Stage:** not live [said 2026-02-10]", "- **Stage:** unknown [gap: the owner]")))

    def test_ready_with_default_goal(self):
        text = READY.replace(
            "2. **No change is lost** [said 2026-02-10]",
            "2. **No change is lost** [default] adds an audit record",
        )
        self.assertIn("G2", codes(text))

    def test_ready_with_default_change(self):
        text = READY.replace(
            "| Other companies use it | unlikely | none | [said 2026-02-10] |",
            "| Other companies use it | unlikely | none | [default] |",
        )
        self.assertIn("G2", codes(text))

    def test_ready_without_design_freedom(self):
        self.assertIn("G1", codes(READY.replace("- **Design freedom:** may replace the existing structure [said 2026-02-10]\n", "")))

    def test_ready_with_decision_not_asked(self):
        self.assertIn("G3", codes(READY.replace("| docs/api-design.md | fixed |", "| docs/api-design.md | not asked |")))

    def test_ready_with_decision_not_asked_in_other_words(self):
        for cell in ("Not asked yet", "not asked (2026-02-11)", ""):
            page = READY.replace("| docs/api-design.md | fixed |", f"| docs/api-design.md | {cell} |")
            self.assertIn("G3", codes(page), cell)

    def test_ready_with_decision_open_or_not_applicable(self):
        for cell in ("open", "-", "—"):
            page = READY.replace("| docs/api-design.md | fixed |", f"| docs/api-design.md | {cell} |")
            self.assertEqual(codes(page), [], cell)

    def test_ready_with_proposed_stage(self):
        page = READY.replace("- **Stage:** not live [said 2026-02-10]", "- **Stage:** not live [found, proposed docs/design.md 2026-01-05]")
        self.assertIn("G2", codes(page))

    def test_ready_with_proposed_goal(self):
        page = READY.replace("2. **No change is lost** [said 2026-02-10]", "2. **No change is lost** [found,proposed docs/design.md]")
        self.assertIn("G2", codes(page))

    def test_ready_with_proposed_change(self):
        page = READY.replace("| Other companies use it | unlikely | none | [said 2026-02-10] |", "| Other companies use it | unlikely | none | [found, proposed docs/design.md] |")
        self.assertIn("G2", codes(page))

    def test_ready_with_found_stage(self):
        page = READY.replace("- **Stage:** not live [said 2026-02-10]", "- **Stage:** not live [found docs/owner-notes.md 2026-02-01]")
        self.assertEqual(codes(page), [])

    def test_proposed_beside_the_owners_word_is_confirmed(self):
        page = READY.replace("- **Stage:** not live [said 2026-02-10]", "- **Stage:** not live [found, proposed docs/design.md] [said 2026-02-10]")
        self.assertEqual(codes(page), [])

    def test_proposed_is_still_a_source_label(self):
        page = DRAFT.replace("- **Stage:** not live [said 2026-02-10]", "- **Stage:** not live [found, proposed docs/design.md]")
        self.assertEqual(codes(page), [])

    def test_ready_with_blocking_conflict_in_bold(self):
        page = READY.replace(
            "## 1 Goal and outcomes",
            "## Conflicts between sources\n\n| About | Source A says | Source B says | Blocks the design? |\n| --- | --- | --- | --- |\n"
            "| Who signs in | staff only | customers too | **Yes** |\n\n## 1 Goal and outcomes",
        )
        self.assertIn("G5", codes(page))

    def test_ready_with_a_gap_under_a_gate_line(self):
        page = READY.replace("- **Stage:** not live [said 2026-02-10]", "- **Stage:** not live [said 2026-02-10]\n  - whether old data must be kept [gap: the owner]")
        self.assertIn("G2", codes(page))

    def test_ready_with_a_default_under_a_goal(self):
        page = READY.replace("2. **No change is lost** [said 2026-02-10]", "2. **No change is lost** [said 2026-02-10]\n   - how long a change may wait [default] adds a queue")
        self.assertIn("G2", codes(page))

    def test_ready_with_a_gap_below_a_gate_line_in_any_form(self):
        for below in ("  whether old data must be kept [gap: the owner]", "  1. whether old data must be kept [gap: the owner]", "- whether old data must be kept [gap: the owner]"):
            page = READY.replace("- **Stage:** not live [said 2026-02-10]", "- **Stage:** not live [said 2026-02-10]\n" + below)
            self.assertIn("G2", codes(page), below)

    def test_ready_with_a_note_under_a_gate_line(self):
        page = READY.replace("- **Stage:** not live [said 2026-02-10]", "- **Stage:** not live [said 2026-02-10]\n  - first users in March [said 2026-02-10]")
        self.assertEqual(codes(page), [])

    def test_ready_with_a_gap_under_a_line_that_is_not_a_gate(self):
        page = READY.replace("- **Judged by:** the owner [said 2026-02-10]", "- **Judged by:** the owner [said 2026-02-10]\n  - who stands in for the owner [gap: the owner]")
        self.assertEqual(codes(page), [])

    def test_ready_with_blocking_question(self):
        text = READY.replace("## 1 Goal and outcomes", "## Blocking questions\n\n1. Who?\n\n## 1 Goal and outcomes")
        self.assertIn("G4", codes(text))

    def test_ready_with_blocking_conflict(self):
        text = READY.replace(
            "## 1 Goal and outcomes",
            "## Conflicts between sources\n\n| About | Source A says | Source B says | Blocks the design? |\n"
            "| --- | --- | --- | --- |\n| The product | a platform | a tool | Yes |\n\n## 1 Goal and outcomes",
        )
        self.assertIn("G5", codes(text))

    def test_draft_may_hold_defaults_on_gate_lines(self):
        self.assertNotIn("G2", codes(DRAFT))


class DefaultsAndLeftovers(unittest.TestCase):
    def test_default_without_summary_row(self):
        self.assertIn("D1", codes(READY.replace("| Half a day of downtime is acceptable | no failover is designed |\n", "")))

    def test_indented_default_without_summary_row(self):
        page = READY.replace("| Half a day of downtime is acceptable | no failover is designed |\n", "")
        page = page.replace("[default]", "[said 2026-02-10]").replace("- **Judged by:** the owner [said 2026-02-10]", "- **Judged by:** the owner [said 2026-02-10]\n  - how often they look [default] adds a weekly report")
        self.assertNotIn("[default]", READY.replace("| Half a day of downtime is acceptable | no failover is designed |\n", "").replace("[default]", "[said 2026-02-10]"))
        self.assertIn("D1", codes(page))

    def test_default_row_without_cost(self):
        self.assertIn("D2", codes(READY.replace("| no failover is designed |", "| |")))

    def test_template_comment_left(self):
        self.assertIn("T1", codes(READY.replace("## 7 Expected change", "## 7 Expected change\n\n<!-- guidance -->")))

    def test_named_placeholder_left(self):
        for text in ("- **Judged by:** {who decides it worked} [said 2026-02-10]", "- **Judged by:** the owner [said YYYY-MM-DD]", "- **Judged by:** {… [said 2026-02-10]"):
            page = READY.replace("- **Judged by:** the owner [said 2026-02-10]", text)
            self.assertIn("T2", codes(page), text)

    def test_placeholder_in_the_status_line(self):
        page = READY.replace("Ready for design (2026-02-12, confirmed by the owner)", "Ready for design ({date}, confirmed by {who})")
        self.assertIn("T2", codes(page))

    def test_braces_that_are_not_a_placeholder(self):
        page = READY.replace("- **Judged by:** the owner [said 2026-02-10]", "- **Judged by:** the owner of {jobdesk, specgen} [said 2026-02-10]")
        self.assertEqual(codes(page), [])

    def test_template_words_that_are_the_writers_own(self):
        for text in ("- **Judged by:** the owner, on the page `/reports/{date}` for `{who}` [said 2026-02-10]", "- **Judged by:** the owner; dates are sent as YYYY-MM-DD [said 2026-02-10]"):
            page = READY.replace("- **Judged by:** the owner [said 2026-02-10]", text)
            self.assertEqual(codes(page), [], text)

    def test_fewer_default_rows_than_default_lines_warns(self):
        page = READY.replace("- **Stage:** not live [said 2026-02-10]", "- **Stage:** not live [said 2026-02-10]\n- **Team, time, money:** two developers [default] adds no hand-over plan")
        self.assertEqual(codes(page), [])
        self.assertIn("D3", codes(page, "WARN"))
        self.assertNotIn("D3", codes(READY, "WARN"))

    def test_placeholder_left(self):
        self.assertIn("T2", codes(READY.replace("the whole product", "{…}")))


class Length(unittest.TestCase):
    def filler(self, n):
        rows = "".join(f"| Data {i} | specgen | few | 1 year | staff | [said 2026-02-10] |\n" for i in range(n))
        return READY.replace("| Parts list | specgen |", rows + "| Parts list | specgen |")

    def test_long_page_warns(self):
        text = self.filler(80)
        self.assertEqual(codes(text), [])
        self.assertIn("P1", codes(text, "WARN"))

    def test_very_long_page_fails(self):
        self.assertIn("P1", codes(self.filler(120)))

    def test_glossary_does_not_count(self):
        rows = "".join(f"| term {i} | meaning | docs/x.md |\n" for i in range(200))
        text = READY + rows
        self.assertEqual(codes(text), [])
        self.assertNotIn("P1", codes(text, "WARN"))


class CommandLine(unittest.TestCase):
    def run_cli(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            page = os.path.join(tmp, "architecture-inputs.md")
            with open(page, "w", encoding="utf-8") as handle:
                handle.write(text)
            return subprocess.run(
                [sys.executable, os.path.join(SCRIPTS, "check_inputs_page.py"), page],
                capture_output=True, text=True, check=False,
            )

    def test_exit_zero_on_valid_page(self):
        result = self.run_cli(READY)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("0 error(s)", result.stdout)

    def test_exit_one_and_line_number_on_error(self):
        result = self.run_cli(READY.replace("- **Judged by:** the owner [said 2026-02-10]", "- **Judged by:** the owner"))
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stdout, r"architecture-inputs\.md:11: ERROR L1")

    def test_exit_two_on_missing_file(self):
        result = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "check_inputs_page.py"), "/nonexistent/page.md"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
