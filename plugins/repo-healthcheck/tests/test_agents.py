"""Tests for the `agents` dimension: detect.py's agent_docs facts, score.py's levels and gaps, render.py's rows.

Run: python -m unittest discover -s plugins/repo-healthcheck/tests
"""

import os
import shutil
import tempfile
import unittest

from test_detect import Fixture, detect, git
from test_render import card_rows, rec, render, row, sample_findings, sample_score
from test_render import gap as render_gap
from test_score import NOW, det, dim, gap_ids, run, score, sub


def code(lines, text="x = 1"):
    return "".join("%s\n" % text for _ in range(lines))


# --------------------------------------------------------------------------
# detect.py: agent_docs
# --------------------------------------------------------------------------

class AgentFixture(Fixture):
    def agent(self):
        return self.run_detect()["agent_docs"]

    def files(self):
        return [(f["path"], f.get("imported_by")) for f in self.agent()["files"]]

    def pointers(self):
        return [(p["line"], p["target"], p["exists"]) for p in self.agent()["decisions"]["pointers"]]


class AgentFiles(AgentFixture):
    def test_no_file(self):
        self.write("app.py", code(40))
        self.write("README.md", "# x\n\n## Tech stack\n\nPython, see `docs/adr/`.\n")
        self.assertEqual(self.agent(), {
            "files": [],
            "stack": {"heading": None, "languages_named": [], "languages_missing": ["python"]},
            "decisions": {"pointers": [], "heading": None},
            "imports": [], "agents_md": {"paths": [], "claude_roots": [], "imported": False},
            "local_tracked": [], "stale_paths": [], "tool_mentions": [], "hooks": []})

    def test_the_three_names_claude_code_reads(self):
        self.write(".claude/CLAUDE.md", "# c\n")
        self.write("CLAUDE.md", "# b\n")
        self.write("AGENTS.md", "# a\n")
        self.write("docs/AGENTS.md", "# not at the root\n")
        self.write("AGENTS.txt", "no\n")
        self.assertEqual(self.files(), [("AGENTS.md", None), ("CLAUDE.md", None), (".claude/CLAUDE.md", None)])
        self.write("CLAUDE.local.md", "# l\n")
        self.write(".claude/rules/r.md", "# r\n")
        self.assertEqual([f["kind"] for f in self.agent()["files"]], ["agents", "claude", "claude", "local", "rule"])

    def test_names_in_another_case_are_not_instruction_files(self):
        self.write("agents.md", "## Tech stack\n")
        self.write("Claude.md", "## Tech stack\n")
        self.write(".claude/claude.md", "## Tech stack\n")
        self.write(".claude/AGENTS.md", "## Tech stack\n")
        self.assertEqual(self.files(), [])
        self.assertIsNone(self.agent()["stack"]["heading"])

    def test_a_subfolder_scan_reads_the_instructions_above_it(self):
        self.write("AGENTS.md", "## Tech stack\n\nPython. Decisions: `docs/adr/`.\n")
        self.write("docs/adr/0001.md", "# 1\n")
        self.write("svc/CLAUDE.md", "See [the first](../docs/adr/0001.md) and docs/adr/.\n")
        self.write("svc/app.py", code(40))
        self.write("svc/deep/AGENTS.md", "## Tech stack\n")
        git(self.root, "init", "-q")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "x")
        info = detect.Detector(os.path.join(self.root, "svc"), 10).run()["agent_docs"]
        self.assertEqual([f["path"] for f in info["files"]], ["CLAUDE.md", "../AGENTS.md"])
        self.assertEqual(info["stack"], {"heading": {"path": "../AGENTS.md", "line": 1, "text": "Tech stack"},
                                         "languages_named": ["python"], "languages_missing": []})
        self.assertEqual([(p["path"], p["line"], p["target"], p["exists"]) for p in info["decisions"]["pointers"]],
                         [("CLAUDE.md", 1, "../docs/adr/0001.md", True), ("CLAUDE.md", 1, "../docs/adr", True),
                          ("../AGENTS.md", 3, "../docs/adr", True)])

    def test_at_most_20_files(self):
        self.write("CLAUDE.md", "".join("@docs/rules/r%02d.md\n" % i for i in range(60)))
        for i in range(60):
            self.write("docs/rules/r%02d.md" % i, "# r\n")
        files = self.files()
        self.assertEqual(len(files), detect.AGENT_FILE_CAP)
        self.assertEqual(files[-1], ("docs/rules/r48.md", "CLAUDE.md"))

    def test_a_file_is_read_up_to_1_mb_and_an_imported_file_up_to_200000_characters(self):
        self.write("docs/adr/0001.md", "# 1\n")
        late = "\n## Tech stack\n\nPython, see `docs/adr/`.\n"
        self.write("app.py", code(40))
        self.write("AGENTS.md", "word word\n" * 104858 + late)             # the heading starts after 1 MB
        info = self.agent()
        self.assertEqual((info["stack"]["heading"], info["stack"]["languages_named"], info["decisions"]["pointers"]),
                         (None, [], []))
        self.assertEqual(info["files"][0]["lines"], 104858)
        self.write("AGENTS.md", "@docs/big.md\n")
        self.write("docs/big.md", "word word\n" * 20000 + late)             # after 200,000 characters
        info = self.agent()
        self.assertEqual((info["stack"]["heading"], info["decisions"]["pointers"]), (None, []))
        self.assertEqual(info["files"][1], {"path": "docs/big.md", "kind": "import", "imported_by": "AGENTS.md",
                                            "hops": 1, "lines": 20000, "chars": 200000, "counts": True,
                                            "last_commit": None})
        self.write("docs/big.md", "word word\n" * 19000 + late)
        self.assertEqual(self.agent()["stack"]["heading"]["line"], 19002)

    def test_claude_md_that_imports_agents_md(self):
        self.write("AGENTS.md", "# Rules\n\n## Tech stack\n\n- Language: Python 3.12\n")
        self.write("CLAUDE.md", "@AGENTS.md\n@docs/agents/style.md\n\nMail bot@example.com, ask @alice.\n")
        self.write("docs/agents/style.md", "# Style\n\n@docs/agents/deeper.md\n")
        self.write("docs/agents/deeper.md", "# Deeper\n")
        info = self.agent()
        self.assertEqual([(f["path"], f.get("imported_by"), f["lines"], f["last_commit"]) for f in info["files"]],
                         [("AGENTS.md", None, 5, None), ("CLAUDE.md", None, 4, None),
                          ("docs/agents/style.md", "CLAUDE.md", 3, None),
                          ("docs/agents/deeper.md", "docs/agents/style.md", 1, None)])
        self.assertEqual(info["stack"]["heading"], {"path": "AGENTS.md", "line": 3, "text": "Tech stack"})

    def test_an_import_is_read_from_the_folder_of_its_file(self):
        self.write(".claude/CLAUDE.md", "@rules/stack.md\n@../docs/more.md.\n@~/.claude/private.md\n@missing.md\n")
        self.write(".claude/rules/stack.md", "## Stack\n")
        self.write("docs/more.md", "x\n")
        self.assertEqual(self.files(), [(".claude/CLAUDE.md", None), (".claude/rules/stack.md", None),
                                        ("docs/more.md", ".claude/CLAUDE.md")])
        self.assertEqual(self.agent()["stack"]["heading"]["path"], ".claude/rules/stack.md")

    def test_code_is_not_an_import(self):
        self.write("CLAUDE.md", "```\n@docs/a.md\n```\n\nWrite `@docs/b.md` to import.\n")
        self.write("docs/a.md", "a\n")
        self.write("docs/b.md", "b\n")
        self.assertEqual(self.files(), [("CLAUDE.md", None)])

    def test_last_commit_comes_from_git(self):
        self.write("AGENTS.md", "# a\n")
        git(self.root, "init", "-q")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "x")
        self.write("CLAUDE.md", "@AGENTS.md\n")
        dates = {f["path"]: f["last_commit"] for f in self.agent()["files"]}
        self.assertRegex(dates["AGENTS.md"], r"^\d{4}-\d\d-\d\dT")
        self.assertIsNone(dates["CLAUDE.md"])


class Stack(AgentFixture):
    def heading(self, line):
        self.write("AGENTS.md", "# Rules\n\n%s\n\ntext\n" % line)
        return self.agent()["stack"]["heading"]

    def test_stack_by_heading(self):
        for line in ("## Tech stack", "## Technology Stack", "## 2. Tech-stack and tools", "### Stack",
                     "## **Technologies**", "## Technical stack", "## 技术栈", "## 三、技术选型", "## 技術棧",
                     "## Stack and tools", "## Stack & tooling", "## Stack: what we use", "## Technologies and tools",
                     "## Our tech stack", "**Tech stack**", "**Tech stack:**", "__Tech stack__",
                     "Tech stack\n----------", "Tech stack\n===", "   ## Tech stack"):
            self.assertEqual((self.heading(line) or {}).get("line"), 3, line)
        self.assertEqual(self.heading("## Tech Stack ##"), {"path": "AGENTS.md", "line": 3, "text": "Tech Stack"})
        self.assertEqual(self.heading("**Tech stack:**"), {"path": "AGENTS.md", "line": 3, "text": "Tech stack"})
        self.assertEqual(self.heading("Tech stack\n---"), {"path": "AGENTS.md", "line": 3, "text": "Tech stack"})

    def test_other_headings_are_not_the_stack(self):
        long_title = "# Project rules (2026-10-04; slimmed 2026-11-09; 2026-11-21 added tech stack, layout and commands)"
        for line in ("## Stack traces", "## Call stack", "## Technologies we avoid", "## Setup", "Tech stack",
                     "```\n## Tech stack\n```", long_title, "## Biotech stacking order", "## Fintech stack",
                     "## Stackoverflow answers", "**Tech stack** is Python.", "The **Tech stack** follows.",
                     "Tech stack\n\n---", "<!-- ## Tech stack -->", "<!--\n## Tech stack\n-->",
                     "    ```\n    ## Tech stack\n    ```", "> ```\n> ## Tech stack\n> ```"):
            self.assertIsNone(self.heading(line), line)

    def test_a_heading_has_at_most_60_characters(self):
        self.assertEqual(detect.AGENT_HEADING_MAX, 60)
        text = "Tech stack " + "x" * 49
        self.assertEqual(self.heading("## " + text), {"path": "AGENTS.md", "line": 3, "text": text})
        self.assertIsNone(self.heading("## " + text + "x"))

    def test_a_byte_order_mark_before_a_first_line_heading(self):
        self.write("AGENTS.md", "\ufeff## Tech stack\n\nPython\n")
        self.assertEqual(self.agent()["stack"]["heading"], {"path": "AGENTS.md", "line": 1, "text": "Tech stack"})

    def test_crlf_line_ends(self):
        self.write("app.py", code(40))
        self.write("docs/adr/0001.md", "# 1\n")
        self.write("docs/notes.md", "x\n")
        with open(os.path.join(self.root, "AGENTS.md"), "wb") as handle:
            handle.write(b"## Tech stack\r\n\r\nPython 3.12\r\n\r\n```\r\n`docs/decisions/`\r\n```\r\n\r\n"
                         b"## ADRs\r\n\r\nSee `docs/adr/`.\r\n")
        info = self.agent()
        self.assertEqual(info["stack"], {"heading": {"path": "AGENTS.md", "line": 1, "text": "Tech stack"},
                                         "languages_named": ["python"], "languages_missing": []})
        self.assertEqual(info["decisions"], {"pointers": [{"path": "AGENTS.md", "line": 11, "target": "docs/adr",
                                                           "exists": True}],
                                             "heading": {"path": "AGENTS.md", "line": 9, "text": "ADRs"}})
        self.assertEqual(info["files"][0]["lines"], 11)

    def test_a_language_in_code_or_in_a_comment_does_not_state_the_stack(self):
        self.write("app.py", code(40))
        for text in ("```python\nprint(1)\n```", "Run `python -m pytest` first.", "<!-- Python -->",
                     "<!--\nPython 3.12\n-->", "~~~python\nx\n~~~", "    ```\n    Python\n    ```",
                     "Use ``python`` here.", "x" * 1995 + " Python"):
            self.write("AGENTS.md", "# Rules\n\n%s\n\nText.\n" % text)
            self.assertEqual(self.agent()["stack"], {"heading": None, "languages_named": [],
                                                     "languages_missing": ["python"]}, text[:40])
        self.write("AGENTS.md", "# Rules\n\n<!-- a --> Written in Python. <!-- b\n-->\n")
        self.assertEqual(self.agent()["stack"]["languages_named"], ["python"])

    def test_stack_by_named_languages(self):
        self.write("app.py", code(80))
        self.write("web/a.ts", code(30, "export const a = 1;"))
        self.write("tool.go", code(5, "var a = 1"))
        self.write("AGENTS.md", "The service is written in Python 3.12; the UI is TypeScript.\n")
        self.assertEqual(self.agent()["stack"], {"heading": None, "languages_named": ["python", "typescript"],
                                                 "languages_missing": []})
        self.write("AGENTS.md", "Run pytest before you commit. Types: mypy.\n")
        self.assertEqual(self.agent()["stack"], {"heading": None, "languages_named": [],
                                                 "languages_missing": ["python", "typescript"]})

    def test_a_language_named_in_an_imported_file_counts(self):
        self.write("app.py", code(40))
        self.write("CLAUDE.md", "@docs/stack.md\n")
        self.write("docs/stack.md", "Python only.\n")
        self.assertEqual(self.agent()["stack"]["languages_named"], ["python"])

    def test_go_the_language_and_go_the_verb(self):
        self.write("go.mod", "module x\n\ngo 1.22\n")
        self.write("main.go", code(40, "var a = 1"))
        self.write("AGENTS.md", "Go to `docs/` first, then go ahead and run `go test ./...`.\n")
        self.assertEqual(self.agent()["stack"]["languages_missing"], ["go"])
        self.write("AGENTS.md", "Go to `docs/` first. Services are written in Go 1.22.\n")
        self.assertEqual(self.agent()["stack"]["languages_named"], ["go"])
        self.write("AGENTS.md", "The services are written in Go\nto keep the binaries small.\n")
        self.assertEqual(self.agent()["stack"]["languages_named"], ["go"])

    def test_primary_languages_have_a_fifth_of_the_source_lines(self):
        def stats(**loc):
            return {lang: {"files": 1, "loc": n, "test_files": 0, "test_loc": 0} for lang, n in loc.items()}
        self.assertEqual(detect.primary_languages(stats(python=80, typescript=20, go=0)), ["python", "typescript"])
        self.assertEqual(detect.primary_languages(stats(python=81, typescript=19)), ["python"])
        self.assertEqual(detect.primary_languages(stats(go=30, rust=30, java=30, kotlin=10)), ["rust", "java", "go"])
        self.assertEqual(detect.primary_languages(stats(python=0)), [])
        self.assertEqual(detect.primary_languages({}), [])
        only_tests = {"python": {"files": 0, "loc": 0, "test_files": 2, "test_loc": 50}}
        self.assertEqual(detect.primary_languages(only_tests), ["python"])


class LanguageNames(unittest.TestCase):
    """The alias list is short on purpose: a name that is missed costs one line in the instructions."""

    NAMED = {
        "python": ["Python", "python3.12", "Python 3.12.", "使用Python编写", "PYTHON", "Do not use Python 2."],
        "typescript": ["TypeScript", "typescript 5", "JavaScript (ES2022)", "前端用TypeScript。", "Node.js 22", "NodeJS"],
        "rust": ["Rust 1.80", "rust"],
        "java": ["Java 21", "java21", "Java.", "Java/Kotlin"],
        "go": ["Go 1.22", "written in Go.", "Go and TypeScript", "golang", "Golang 1.22", "后端用Go，前端用React",
               "We use Go to build the API.", "written in Go\nto keep it small", "- Go 1.22\n- to do: tests",
               "Go, Python.", "Language: Go", "Go/Python", "The CLI (Go) reads it.",
               "Use Go and read the style guide.", "Python/Go", "Languages: Kotlin/Go."],
        "kotlin": ["Kotlin", "kotlin 2.0"],
    }
    NOT_NAMED = {
        "python": ["pythonic", "jython", "py", "pytest", "`python -m unittest`", "```python\nx = 1\n```",
                   "<!-- Python -->"],
        "typescript": ["ts", "JS", "Java", "scripts", "`.ts` files", "node", "the node_modules folder"],
        "rust": ["trust", "rusty", "robust", "`rust-toolchain.toml`"],
        "java": ["JavaScript", "javascript", "javac"],
        "go": ["go to the docs", "Go to `docs/adr`", "Go ahead and run the tests", "Go back to the plan",
               "`go test ./...`", "Google", "Gopher", "go.mod", "two days ago", "GO", "let it go",
               "Go and read the docs.", "Done. Go to the next step.", "- Go to docs first", "1. Go ahead",
               "> Go back to the plan", "Read it: Go through every file.", "No-Go", "The Go/No-Go meeting",
               "a No/Go call", "Go\tto the docs"],
        "kotlin": ["kotlinx"],
    }

    def named(self, text, lang):
        prose = "\n".join(line[2] for line in detect.markdown_prose(text))
        return dict(detect.languages_named(prose, [lang]))[lang]

    def test_every_supported_language_has_names(self):
        self.assertEqual(sorted(detect.LANGUAGE_NAMES), sorted(detect.LANGUAGES))
        self.assertEqual(sorted(self.NAMED), sorted(detect.LANGUAGES))

    def test_names(self):
        for lang, texts in self.NAMED.items():
            for text in texts:
                self.assertTrue(self.named(text, lang), "%s should name %s" % (text, lang))

    def test_look_alikes(self):
        for lang, texts in self.NOT_NAMED.items():
            for text in texts:
                self.assertFalse(self.named(text, lang), "%s should not name %s" % (text, lang))


class Decisions(AgentFixture):
    def test_pointer_to_an_existing_adr_folder(self):
        self.write("docs/adr/0001-database.md", "# 1\n")
        self.write("ARCHITECTURE.md", "# a\n")
        self.write("AGENTS.md", """
            # Rules

            ## Architecture decisions

            - Recorded decisions: `docs/adr/` (one file per decision). Overview: [the map](ARCHITECTURE.md#layers).
            - Read `docs/adr/0001-database.md:3` first.
            @docs/adr/0001-database.md
        """)
        info = self.agent()
        self.assertEqual(info["decisions"]["pointers"], [
            {"path": "AGENTS.md", "line": 5, "target": "docs/adr", "exists": True},
            {"path": "AGENTS.md", "line": 5, "target": "ARCHITECTURE.md", "exists": True},
            {"path": "AGENTS.md", "line": 6, "target": "docs/adr/0001-database.md", "exists": True}])
        self.assertEqual(info["decisions"]["heading"],
                         {"path": "AGENTS.md", "line": 3, "text": "Architecture decisions"})
        self.assertEqual([(f["path"], f.get("imported_by")) for f in info["files"]],
                         [("AGENTS.md", None), ("docs/adr/0001-database.md", "AGENTS.md")])

    def test_dangling_pointer(self):
        self.write("docs/notes.md", "x\n")
        self.write("AGENTS.md", "Decisions live in `docs/adr/`, see [overview](docs/architecture.md)\n"
                                "and @docs/decisions/index.md.\n\nThe map is `ARCHITECTURE.md`.\n")
        self.assertEqual(self.pointers(), [(1, "docs/adr", False), (1, "docs/architecture.md", False),
                                           (2, "docs/decisions/index.md", False), (4, "ARCHITECTURE.md", False)])

    def test_targets_named_like_a_decisions_folder(self):
        self.write("docs/notes.md", "x\n")
        self.write("doc/notes.md", "x\n")
        for target in ("docs/adr", "docs/adrs", "doc/decisions", "docs/architecture-decisions", "docs/architecture",
                       "docs/design", "docs/design.md", "docs/architecture-overview.md", "ARCHITECTURE.md",
                       "docs/decisions.rst", "docs/adr.txt", "docs/architecture.adoc", "docs/design.mdx"):
            self.write("AGENTS.md", "Read `%s` first.\n" % target)
            self.assertEqual(self.pointers(), [(1, target, False)], target)
        self.write("records/0001.md", "# 1\n")
        self.write("AGENTS.md", "Read `records/` and `docs/designs/` and `src/app.py`.\n")
        self.assertEqual(self.pointers(), [])

    def test_code_and_assets_are_not_decision_documents(self):
        for path in ("app/decisions/models.py", "app/decisions/__init__.py", "design/logo.svg",
                     "models/architecture.py", "src/adr.go", "docs/architecture.png", "docs/adr/diagram.drawio"):
            self.write(path, "x = 1\n")
            for form in ("`%s`", "[it](%s)", "%s", "`%s:12`"):
                self.write("AGENTS.md", "Read " + form % path + " first.\n")
                self.assertEqual(self.pointers(), [], form % path)
        self.write("AGENTS.md", "The app lives in `app/decisions/`, the records in `docs/adr/`.\n")
        self.assertEqual(self.pointers(), [(1, "app/decisions", True), (1, "docs/adr", True)])
        for path in ("docs/decisions.json", "docs/architecture.html", "design/missing.svg"):
            self.write("AGENTS.md", "Read `%s` first.\n" % path)
            self.assertEqual(self.pointers(), [], path)

    def test_a_folder_counts_whatever_its_name_ends_with(self):
        self.write("docs/adr/v1.2/0001.md", "# 1\n")
        self.write("AGENTS.md", "Read `docs/adr/v1.2` first.\n")
        self.assertEqual(self.pointers(), [(1, "docs/adr/v1.2", True)])

    def test_nothing_in_a_skipped_folder_is_a_pointer(self):
        self.write("node_modules/pkg/docs/adr/0001.md", "# 1\n")
        self.write("vendor/lib/ARCHITECTURE.md", "# a\n")
        self.write(".repo-healthcheck/decisions.json", "{}\n")
        self.write(".repo-healthcheck/adr/0001.md", "# 1\n")
        self.write("AGENTS.md", "See `node_modules/pkg/docs/adr/`, [a](vendor/lib/ARCHITECTURE.md), "
                                "`.repo-healthcheck/decisions.json`, `.repo-healthcheck/adr/0001.md`, "
                                ".repo-healthcheck/adr/ and `node_modules/pkg/docs/adr/9999.md`.\n")
        self.assertEqual(self.pointers(), [])

    def test_a_missing_target_is_wrong_only_when_its_first_folder_exists(self):
        self.write("docs/notes.md", "x\n")
        self.write("AGENTS.md", "Branch `feature/architecture`, repository `acme/architecture`, `adr/0001.md`,\n"
                                "[x](design/overview.md) and `wiki/decisions/`.\n")
        self.assertEqual(self.pointers(), [])
        self.write("AGENTS.md", "Read `docs/adr/0001.md`, `ARCHITECTURE.md` and [x](DESIGN.md).\n")
        self.assertEqual(self.pointers(), [(1, "docs/adr/0001.md", False), (1, "ARCHITECTURE.md", False),
                                           (1, "DESIGN.md", False)])
        self.write(".claude/CLAUDE.md", "Branch `feature/architecture`; read `docs/decisions/a.md`.\n")
        self.write("AGENTS.md", "x\n")
        self.assertEqual(self.pointers(), [(1, "docs/decisions/a.md", False)])

    def test_an_empty_or_ignored_folder_exists(self):
        self.write("AGENTS.md", "Decisions: `docs/adr/`, also docs/decisions/ and [x](docs/architecture).\n")
        self.write("docs/notes.md", "x\n")
        self.write(".gitignore", "docs/decisions/\n")
        os.makedirs(os.path.join(self.root, "docs", "adr"))
        self.write("docs/decisions/0001.md", "# 1\n")
        expected = [(1, "docs/adr", True), (1, "docs/architecture", False), (1, "docs/decisions", True)]
        self.assertEqual(self.pointers(), expected)
        git(self.root, "init", "-q")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "x")
        self.assertEqual(self.pointers(), expected)

    def test_a_path_is_compared_exactly(self):
        self.write("docs/adr/0001.md", "# 1\n")
        self.write("AGENTS.md", "Read `docs/ADR/0001.md` and `Docs/adr/`.\n")
        self.assertEqual(self.pointers(), [(1, "docs/ADR/0001.md", False)])
        self.assertFalse(detect.Detector(self.root, 10).spelled_on_disk("docs/Adr"))
        self.assertTrue(detect.Detector(self.root, 10).spelled_on_disk("docs/adr"))

    def test_dot_slash_in_a_nested_file_also_reads_from_the_root(self):
        self.write("docs/adr/0001.md", "# 1\n")
        self.write(".claude/decisions/index.md", "# i\n")
        self.write(".claude/CLAUDE.md", "See `./docs/adr/` and `./decisions/index.md`.\n")
        self.assertEqual(self.pointers(), [(1, "docs/adr", True), (1, ".claude/decisions/index.md", True)])

    def test_at_most_20_pointers_and_the_wrong_ones_stay(self):
        for i in range(30):
            self.write("docs/adr/%04d.md" % i, "# x\n")
        self.write("AGENTS.md", "".join("`docs/adr/%04d.md`\n" % i for i in range(30)) + "`docs/adr/nope.md`\n"
                   + "`docs/adr/gone.md`\n")
        pointers = self.pointers()
        self.assertEqual(len(pointers), detect.AGENT_LIST_CAP)
        self.assertEqual(pointers[17:], [(18, "docs/adr/0017.md", True), (31, "docs/adr/nope.md", False),
                                         (32, "docs/adr/gone.md", False)])
        self.write("AGENTS.md", "".join("`docs/adr/missing-%d.md`\n" % i for i in range(30)) + "`docs/adr/0001.md`\n")
        pointers = self.pointers()
        self.assertEqual((len(pointers), {p[2] for p in pointers}), (20, {False}))

    def test_html_comments_hold_no_pointer(self):
        self.write("docs/adr/0001.md", "# 1\n")
        self.write("AGENTS.md", "<!-- see `docs/adr/` -->\n<!--\n## ADRs\n`docs/decisions/x.md` docs/adr/\n-->\n"
                                "Text <!-- [a](docs/adr/0001.md) --> more <!-- docs/adr/ -->.\n")
        self.assertEqual(self.agent()["decisions"], {"pointers": [], "heading": None})
        self.write("AGENTS.md", "<!-- a --> See `docs/adr/`. <!-- b\nc -->\n## ADRs\n")
        self.assertEqual(self.agent()["decisions"], {
            "pointers": [{"path": "AGENTS.md", "line": 1, "target": "docs/adr", "exists": True}],
            "heading": {"path": "AGENTS.md", "line": 3, "text": "ADRs"}})

    def test_indented_and_quoted_fences_are_fences(self):
        self.write("app.py", code(40))
        self.write("docs/notes.md", "x\n")
        for block in ("    ```\n    `docs/decisions/` Python\n    ```", "> ```\n> `docs/decisions/` Python\n> ```",
                      "~~~\n`docs/decisions/` Python\n~~~", "````\n```\n`docs/decisions/` Python\n```\n````",
                      "\t```sh\n\t`docs/decisions/` Python\n\t```", "```\n`docs/decisions/` Python\n"):
            self.write("AGENTS.md", "- step\n\n%s\n" % block)
            info = self.agent()
            self.assertEqual((info["decisions"]["pointers"], info["stack"]["languages_missing"]), ([], ["python"]), block)
        self.write("AGENTS.md", "```\ncode\n```\n\n`docs/decisions/` Python\n")
        self.assertEqual(self.pointers(), [(5, "docs/decisions", False)])

    def test_names_match_in_any_case_and_at_any_depth(self):
        self.write("handbook/decisions/0001.md", "# 1\n")
        self.write("handbook/Architecture.md", "# a\n")
        self.write("AGENTS.md", "Read [the records](handbook/decisions/0001.md)\nand `handbook/Architecture.md`.\n")
        self.assertEqual(self.pointers(), [(1, "handbook/decisions/0001.md", True),
                                           (2, "handbook/Architecture.md", True)])

    def test_what_is_not_a_pointer(self):
        self.write("docs/adr/0001.md", "# 1\n")
        self.write("AGENTS.md", """
            See https://example.com/docs/adr/ and [the wiki](https://example.com/architecture/x.md).
            Use the `adr` skill and the `design` tokens of `@acme/design`, ask @architecture or @acme/design.
            Run `ls docs/adr` or read `/srv/docs/adr` and `~/notes/decisions/a.md`.
            Hosted at `github.com/acme/widgets/docs/adr`. Plain docs/decisions/ and and/or are not there.

            ```
            docs/decisions/
            `docs/decisions/0001.md`
            ```
        """)
        self.assertEqual(self.pointers(), [])

    def test_design_counts_at_the_top_level_and_under_docs_only(self):
        self.write("docs/notes.md", "x\n")
        self.write("doc/notes.md", "x\n")
        for target in ("docs/design/overview.md", "DESIGN.md", "doc/design.md", "docs/Design"):
            self.write("AGENTS.md", "Read `%s` first.\n" % target)
            self.assertEqual(self.pointers(), [(1, target, False)], target)
        self.write("design/tokens.md", "# t\n")
        self.write("AGENTS.md", "Read `design/tokens.md` and design/ first.\n")
        self.assertEqual(self.pointers(), [(1, "design/tokens.md", True), (1, "design", True)])
        self.write("src/design/x.ts", "export const a = 1;\n")
        self.write("src/design.ts", "export const b = 1;\n")
        for target in ("src/design/x.ts", "src/design/", "src/design.ts", "docs/ui/design.md",
                       "packages/web/design/tokens.ts"):
            self.write("AGENTS.md", "Read `%s` first, see [it](%s) or %s.\n" % (target, target, target))
            self.assertEqual(self.pointers(), [], target)

    def test_decision_target_names(self):
        yes = ("adr", "docs/adr/0001.md", "docs/ADRs", "handbook/decisions/a.md", "x/architecture-decisions",
               "ARCHITECTURE.md", "docs/architecture-overview.md", "services/api/architecture/layers.md",
               "design", "design/a.md", "DESIGN.md", "docs/design", "docs/design/a/b.md", "doc/design.md")
        yes += ("docs/adr/0001.rst", "docs/decisions.txt", "docs/adr/0001.adoc", "docs/adr/0001.mdx", "docs/adr/LICENSE",
                "docs/ADR/0001.MD")
        no = ("src/design/tokens.ts", "src/design.ts", "docs/ui/design.md", "docs", "docs/designs/a.md",
              "architecture-design/SKILL.md", "README.md", "src/app.py", "records/0001.md",
              "app/decisions/models.py", "design/logo.svg", "models/architecture.py", "docs/adr/diagram.png",
              "docs/decisions.json", "docs/adr/v1.2")
        for target in yes:
            self.assertTrue(detect.decision_target(target), target)
        for target in no:
            self.assertFalse(detect.decision_target(target), target)
        self.assertTrue(detect.decision_target("docs/adr/v1.2", True))
        self.assertFalse(detect.decision_target("docs/adr.d"))
        self.assertFalse(detect.decision_target("src/design.d", True))

    def test_a_path_in_plain_prose_counts_when_it_exists(self):
        self.write("docs/adr/0001.md", "# 1\n")
        self.write("AGENTS.md", "# Rules\n\nDecisions are recorded in docs/adr/ (one file per decision).\n"
                                "Start with docs/adr/0001.md and docs/adr/NNNN-title.md for a new one.\n")
        self.assertEqual(self.agent()["decisions"]["pointers"], [
            {"path": "AGENTS.md", "line": 3, "target": "docs/adr", "exists": True},
            {"path": "AGENTS.md", "line": 4, "target": "docs/adr/0001.md", "exists": True}])

    def test_a_path_in_plain_prose_that_does_not_exist_is_no_pointer(self):
        self.write("docs/notes.md", "x\n")
        self.write("AGENTS.md", "See docs/adr/ and docs/decisions/0001.md, or ARCHITECTURE.md and/or docs/architecture.\n")
        self.assertEqual(self.pointers(), [])
        self.write("AGENTS.md", "See docs/adr/ and `docs/decisions/0001.md`.\n")
        self.assertEqual(self.pointers(), [(1, "docs/decisions/0001.md", False)])

    def test_plain_prose_drops_the_punctuation_around_a_path(self):
        self.write("docs/adr/0001.md", "# 1\n")
        for line in ("See docs/adr/.", "See docs/adr, then code.", "Records (docs/adr) first;", "Where: docs/adr:",
                     "In docs/adr; read them.", "Is it docs/adr/?", "**docs/adr/**", '"docs/adr"',
                     "决策记录在 docs/adr/。", "见 docs/adr/，再写代码。", "记录（见 docs/adr）", "位置： docs/adr；",
                     "决策在docs/adr/目录下。", "已记录的决策见docs/adr。"):
            self.write("AGENTS.md", line + "\n")
            self.assertEqual(self.pointers(), [(1, "docs/adr", True)], line)
        self.write("AGENTS.md", "详见docs/adr/0001.md；\n")
        self.assertEqual(self.pointers(), [(1, "docs/adr/0001.md", True)])

    def test_plain_prose_is_not_a_url_an_absolute_path_or_code(self):
        self.write("docs/adr/0001.md", "# 1\n")
        for line in ("See https://example.com/docs/adr/ for the idea.", "见https://example.com/docs/adr/。",
                     "Mounted at /docs/adr on the server.", "Copy to ~/docs/adr first.",
                     "```\ndocs/adr/\n```", "Run `ls docs/adr` to list them.", "Folders: docs/ and src/."):
            self.write("AGENTS.md", line + "\n")
            self.assertEqual(self.pointers(), [], line)

    def test_plain_prose_in_a_nested_file_reads_from_the_root_first(self):
        self.write("docs/adr/0001.md", "# 1\n")
        self.write(".claude/decisions/index.md", "# i\n")
        self.write(".claude/CLAUDE.md", "Read docs/adr/ and decisions/index.md first.\n")
        self.assertEqual(self.pointers(), [(1, "docs/adr", True), (1, ".claude/decisions/index.md", True)])

    def test_a_pattern_points_at_its_folder(self):
        self.write("docs/adr/0001.md", "# 1\n")
        for line in ("New file: `docs/adr/NNNN-title.md`", "Read `docs/adr/*.md`.", "`docs/adr/<number>-<slug>.md`",
                     "In `./docs/adr/`.", "[records](/docs/adr/)", "[records](<docs/adr> \"ADRs\")",
                     "[records]: docs/adr/"):
            self.write("AGENTS.md", line + "\n")
            self.assertEqual(self.pointers(), [(1, "docs/adr", True)], line)

    def test_paths_in_a_nested_file_resolve_from_the_root_or_from_the_file(self):
        self.write("docs/adr/0001.md", "# 1\n")
        self.write(".claude/decisions/index.md", "# i\n")
        self.write(".claude/CLAUDE.md", "Read `docs/adr`, [the folder](../docs/adr/0001.md)\nand [ours](decisions/index.md).\n")
        self.assertEqual(self.pointers(), [(1, "docs/adr", True), (1, "docs/adr/0001.md", True),
                                           (2, ".claude/decisions/index.md", True)])

    def test_one_entry_per_file_and_target(self):
        self.write("docs/adr/0001.md", "# 1\n")
        self.write("AGENTS.md", "`docs/adr`\n\n`docs/adr/`\n\n[x](docs/adr)\n")
        self.write("CLAUDE.md", "@AGENTS.md\n\n`docs/adr`\n")
        self.assertEqual([(p["path"], p["line"]) for p in self.agent()["decisions"]["pointers"]],
                         [("AGENTS.md", 1), ("CLAUDE.md", 3)])

    def test_chinese_headings(self):
        self.write("main.go", code(40, "var a = 1"))
        self.write("docs/adr/0001.md", "# 1\n")
        self.write("AGENTS.md", "# 约定\n\n## 技术栈\n\n后端用Go，前端用TypeScript。\n\n## 架构决策\n\n"
                                "已记录的决策在 `docs/adr/`。\n")
        info = self.agent()
        self.assertEqual(info["stack"], {"heading": {"path": "AGENTS.md", "line": 3, "text": "技术栈"},
                                         "languages_named": ["go"], "languages_missing": []})
        self.assertEqual(info["decisions"]["heading"], {"path": "AGENTS.md", "line": 7, "text": "架构决策"})
        self.assertEqual(self.pointers(), [(9, "docs/adr", True)])

    def test_decision_headings(self):
        for line, found in (("## Architecture decisions", True), ("## Architectural Decision Records", True),
                            ("## ADRs", True), ("## Design decisions", True), ("## 设计决策", True),
                            ("## Decisions", False), ("## Roadmap", False), ("## Padres", False)):
            self.write("AGENTS.md", "# Rules\n\n%s\n" % line)
            self.assertEqual(self.agent()["decisions"]["heading"] is not None, found, line)


class InsideTheRepository(AgentFixture):
    """Nothing outside the repository is read or reported as existing."""

    def setUp(self):
        super(InsideTheRepository, self).setUp()
        self.outside = tempfile.mkdtemp(prefix="repo-healthcheck-agents-out-")
        self.addCleanup(shutil.rmtree, self.outside, ignore_errors=True)
        os.makedirs(os.path.join(self.outside, "adr"))
        for rel in ("adr/0001.md", "secret.md"):
            with open(os.path.join(self.outside, rel), "w") as handle:
                handle.write("## Tech stack\n\nPython, see `adr/`.\n")
        self.write("app.py", code(40))

    def link(self, rel, target):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.symlink(os.path.join(self.outside, target), path)

    def commit(self):
        git(self.root, "init", "-q")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "x")

    def both(self, check):
        check()
        self.commit()
        check()

    def test_a_path_that_climbs_out_is_no_import_and_no_pointer(self):
        out = "../../" + os.path.basename(self.outside)
        self.write(".claude/CLAUDE.md", "@%s/secret.md\n[x](%s/adr) `%s/adr/0001.md` %s/adr/ [y](/../%s/adr/)\n"
                   "`/etc/adr` `~/adr/0001.md` `docs/../../%s/adr/0001.md` @/etc/hostname\n"
                   % (out, out, out, out, os.path.basename(self.outside), os.path.basename(self.outside)))
        self.assertTrue(os.path.isdir(os.path.join(self.root, ".claude", out, "adr")))

        def check():
            info = self.agent()
            self.assertEqual([(f["path"], f["lines"]) for f in info["files"]], [(".claude/CLAUDE.md", 3)])
            self.assertEqual(info["stack"], {"heading": None, "languages_named": [], "languages_missing": ["python"]})
            self.assertEqual(info["decisions"], {"pointers": [], "heading": None})
        self.both(check)

    def test_a_symlinked_instruction_file_or_import_that_leaves_is_not_read(self):
        self.link("AGENTS.md", "secret.md")
        self.link("docs/rules.md", "secret.md")
        self.link(".claude/CLAUDE.md", "secret.md")
        self.write("CLAUDE.md", "@docs/rules.md\n")

        def check():
            info = self.agent()
            self.assertEqual([(f["path"], f["lines"]) for f in info["files"]], [("CLAUDE.md", 1)])
            self.assertEqual((info["stack"]["heading"], info["stack"]["languages_named"]), (None, []))
        self.both(check)

    def test_a_symlinked_folder_does_not_lead_out(self):
        self.link("node_modules/adr", "adr")                # inside a skipped folder
        self.link("adr", "adr")                             # at the root
        self.link("docs/decisions", "adr")
        self.write("node_modules/x.js", "1\n")
        self.write("docs/notes.md", "x\n")
        self.write("AGENTS.md", "Read `node_modules/adr/0001.md`, node_modules/adr/, `adr/0001.md`, adr/, `adr/`,\n"
                                "[x](docs/decisions/) and docs/decisions/0001.md.\n")
        self.assertTrue(os.path.exists(os.path.join(self.root, "node_modules", "adr", "0001.md")))

        def check():
            self.assertEqual(self.pointers(), [(2, "docs/decisions", False)])
        self.both(check)

    def test_a_symlink_that_stays_inside_counts(self):
        self.write("handbook/records/0001.md", "# 1\n")
        os.makedirs(os.path.join(self.root, "docs"))
        os.symlink(os.path.join(self.root, "handbook", "records"), os.path.join(self.root, "docs", "adr"))
        self.write("AGENTS.md", "Read `docs/adr/`.\n")
        self.assertEqual(self.pointers(), [(1, "docs/adr", True)])


# --------------------------------------------------------------------------
# score.py: levels and gaps
# --------------------------------------------------------------------------

def pointer(target="docs/adr", exists=True, line=9, path="AGENTS.md"):
    return {"path": path, "line": line, "target": target, "exists": exists}


def agent_docs(files=("AGENTS.md",), heading=True, named=("python",), missing=(), pointers=None,
               commit="2026-06-01T00:00:00+00:00"):
    return {"files": [{"path": f, "lines": 20, "last_commit": commit} for f in files],
            "stack": {"heading": {"path": "AGENTS.md", "line": 3, "text": "Tech stack"} if heading else None,
                      "languages_named": list(named), "languages_missing": list(missing)},
            "decisions": {"pointers": [pointer()] if pointers is None else list(pointers), "heading": None}}


def scored(subs=None, **kw):
    top = {key: kw.pop(key) for key in ("docs", "architecture_docs", "more_subprojects") if key in kw}
    return run(det(subs, agent_docs=agent_docs(**kw), **top))


def agent_gaps(result):
    return [g for g in gap_ids(result) if g.startswith("agents:")]


class Levels(unittest.TestCase):
    def test_agents_0_no_file(self):
        result = scored(files=())
        item = dim(result, "agents")
        self.assertEqual((item["level"], item["rule"], item["status"], item["summary"]),
                         (0, "agents.0", "checked", "No AGENTS.md or CLAUDE.md."))
        self.assertEqual(agent_gaps(result), ["agents:.:agents.0"])
        gap = [g for g in result["gaps"] if g["id"] == "agents:.:agents.0"][0]
        self.assertEqual((gap["priority"], gap["effort"], gap["dimension"], gap["rule"]), (3.0, "add", "agents",
                                                                                         "agents.0"))

    def test_agents_1_no_stack(self):
        result = scored(heading=False, named=(), missing=("python", "typescript"))
        item = dim(result, "agents")
        self.assertEqual((item["level"], item["rule"], item["summary"]),
                         (1, "agents.1", "Agent instructions lack the tech stack."))
        self.assertEqual(agent_gaps(result), ["agents:.:agents.1:stack"])
        gap = [g for g in result["gaps"] if g["id"] == "agents:.:agents.1:stack"][0]
        self.assertEqual(gap["what"], "State the tech stack in AGENTS.md (language: Python, TypeScript/JavaScript, "
                                      "framework, data store, tools)")
        self.assertIn("detect.json#/agent_docs/stack/heading = None", item["facts"])
        self.assertIn("detect.json#/agent_docs/stack/languages_missing = python, typescript", item["facts"])
        self.assertIn("AGENTS.md:9 (points to docs/adr)", item["facts"])

    def test_some_languages_named_without_a_heading_is_not_a_stated_stack(self):
        self.assertEqual(dim(scored(heading=False, named=("python",), missing=("go",)), "agents")["rule"], "agents.1")
        self.assertEqual(dim(scored(heading=False, named=(), missing=()), "agents")["rule"], "agents.1")

    def test_agents_1_no_decisions_pointer(self):
        result = scored(pointers=())
        item = dim(result, "agents")
        self.assertEqual((item["level"], item["rule"], item["summary"]),
                         (1, "agents.1", "Agent instructions lack a decisions pointer."))
        self.assertEqual(agent_gaps(result), ["agents:.:agents.1:decisions"])
        self.assertIn("detect.json#/agent_docs/decisions/pointers = []", item["facts"])
        self.assertIn("AGENTS.md:3 (tech stack heading)", item["facts"])

    def test_the_decisions_gap_names_the_place_or_says_to_create_it(self):
        def what(**top):
            result = scored(pointers=(), **top)
            return [g["what"] for g in result["gaps"] if g["id"] == "agents:.:agents.1:decisions"][0]
        docs = {"readme": "README.md", "headings": [], "commands": [], "install": {"found": True},
                "run": {"found": True}, "test": {"found": True}, "contributing": None}
        self.assertEqual(what(), "Create an ADR folder (docs/adr) and point to it in AGENTS.md")
        self.assertEqual(what(docs=dict(docs, adr_dirs=["doc/decisions"], architecture_docs=["docs/design.md"])),
                         "Point to the architecture decisions (doc/decisions) in AGENTS.md")
        arch = [{"kind": "architecture", "path": "ARCHITECTURE.md", "last_commit": None}]
        self.assertEqual(what(architecture_docs=arch), "Point to the architecture decisions (ARCHITECTURE.md) in AGENTS.md")
        self.assertEqual(what(docs=dict(docs, adr_dirs=[], architecture_docs=["docs/design.md"])),
                         "Point to the architecture decisions (docs/design.md) in AGENTS.md")
        self.assertEqual(what(docs=dict(docs, adr_dirs=[], architecture_docs=["src/design.ts", "docs/ui/design.md"])),
                         "Create an ADR folder (docs/adr) and point to it in AGENTS.md")
        section = [{"kind": "readme-section", "path": "README.md", "line": 9, "last_commit": None}]
        self.assertEqual(what(architecture_docs=section), "Create an ADR folder (docs/adr) and point to it in AGENTS.md")

    def test_agents_1_lacks_both(self):
        result = scored(heading=False, named=(), missing=("python",), pointers=(), files=("CLAUDE.md",))
        self.assertEqual(dim(result, "agents")["summary"], "Agent instructions lack the tech stack and a decisions pointer.")
        self.assertEqual(agent_gaps(result), ["agents:.:agents.1:decisions", "agents:.:agents.1:stack"])
        for gap in result["gaps"]:
            if gap["dimension"] == "agents":
                self.assertIn("in CLAUDE.md", gap["what"])

    def test_agents_1_dangling_pointer(self):
        wrong = pointer("docs/decisions/0001 db.md", False, 12)
        result = scored(pointers=[pointer(), wrong, pointer("docs/decisions/0001 db.md", False, 2, "CLAUDE.md"),
                                  pointer("ARCHITECTURE.md", False, 14)])
        item = dim(result, "agents")
        self.assertEqual((item["level"], item["rule"], item["summary"]),     # two targets, one of them written twice
                         (1, "agents.1", "2 decision pointers in the agent instructions do not exist."))
        self.assertEqual(agent_gaps(result), ["agents:.:dangling-pointer:ARCHITECTURE.md",
                                              "agents:.:dangling-pointer:docs/decisions/0001-db.md"])
        gap = [g for g in result["gaps"] if g["id"] == "agents:.:dangling-pointer:docs/decisions/0001-db.md"][0]
        self.assertEqual((gap["effort"], gap["priority"], gap["facts"], gap["rule"]),
                         ("enforce", 4.5, ["AGENTS.md:12"], "dangling-pointer"))
        self.assertEqual(gap["what"], "Fix the pointer to `docs/decisions/0001 db.md` in AGENTS.md (it does not exist)")
        self.assertIn("AGENTS.md:12 (docs/decisions/0001 db.md does not exist)", item["facts"])

    def test_one_wrong_pointer_is_singular(self):
        result = scored(pointers=[pointer(), pointer("docs/adr/gone.md", False, 12),
                                  pointer("docs/adr/gone.md", False, 3, "CLAUDE.md")])
        item = dim(result, "agents")
        self.assertEqual(item["summary"], "1 decision pointer in the agent instructions does not exist.")
        self.assertEqual(agent_gaps(result), ["agents:.:dangling-pointer:docs/adr/gone.md"])

    def test_two_long_targets_get_two_gap_ids(self):
        long = "docs/adr/" + "a" * 60
        result = scored(pointers=[pointer(long + "-one.md", False), pointer(long + "-two.md", False),
                                  pointer("docs/adr/" + "b" * 51, False), pointer("docs/adr/" + "b" * 52, False)])
        ids = set(agent_gaps(result))
        self.assertEqual(len(ids), 4)
        whole = "agents:.:dangling-pointer:docs/adr/" + "b" * 51                         # 60 characters: as written
        self.assertIn(whole, ids)
        for gap_id in ids - {whole}:
            self.assertRegex(gap_id, r"^agents:\.:dangling-pointer:docs/adr/[ab]{42}-[0-9a-f]{8}$")
        again = agent_gaps(scored(pointers=[pointer(long + "-one.md", False)]))            # the id is stable
        self.assertEqual((len(again), again[0] in ids), (1, True))

    def test_a_wrong_pointer_ranks_above_a_missing_stack(self):
        result = scored(heading=False, named=(), missing=("python",), pointers=[pointer("docs/adr", False)])
        self.assertEqual(agent_gaps(result), ["agents:.:dangling-pointer:docs/adr", "agents:.:agents.1:stack"])

    def test_agents_2_stack_by_heading_or_by_every_language(self):
        for kw in ({"heading": True, "named": (), "missing": ()}, {"heading": False, "named": ("python", "go")}):
            result = scored(commit="2024-06-01T00:00:00+00:00", **kw)
            item = dim(result, "agents")
            self.assertEqual((item["level"], item["rule"], item["needs"]), (2, "agents.2", None))
            self.assertEqual(item["summary"], "Agent instructions state the stack and point to the decisions.")
            self.assertEqual(agent_gaps(result), ["agents:.:agents.2"])

    def test_agents_2_when_a_primary_language_is_not_named(self):
        result = scored(named=("python",), missing=("go", "typescript"))
        self.assertEqual(dim(result, "agents")["rule"], "agents.2")
        self.assertEqual(agent_gaps(result), ["agents:.:unnamed-languages"])
        gap = [g for g in result["gaps"] if g["id"] == "agents:.:unnamed-languages"][0]
        self.assertEqual(gap["what"], "Name the primary languages in the agent instructions: Go, TypeScript/JavaScript")
        self.assertEqual(gap["priority"], 3.0)

    def test_the_language_gap_keeps_its_id_at_level_1(self):
        result = scored(missing=("go",), pointers=())
        self.assertEqual(agent_gaps(result), ["agents:.:agents.1:decisions", "agents:.:unnamed-languages"])

    def test_agents_2_without_a_commit_date_says_what_it_needs(self):
        result = scored(commit=None)
        item = dim(result, "agents")
        self.assertEqual((item["level"], item["rule"]), (2, "agents.2"))
        self.assertIn("commit date", item["needs"])
        self.assertEqual(agent_gaps(result), [])

    def test_an_undated_file_beside_an_old_one_needs_a_date_and_raises_no_gap(self):
        info = agent_docs(files=("AGENTS.md", "CLAUDE.md", "docs/rules.md"), commit="2024-06-01T00:00:00+00:00")
        info["files"][1]["last_commit"] = None
        result = run(det(agent_docs=info))
        item = dim(result, "agents")
        self.assertEqual((item["level"], item["rule"], item["needs"]), (2, "agents.2", "a commit date of CLAUDE.md"))
        self.assertEqual(agent_gaps(result), [])
        info["files"][2]["last_commit"] = "2026-06-01T00:00:00+00:00"          # a recent file settles it
        item = dim(run(det(agent_docs=info)), "agents")
        self.assertEqual((item["level"], item["rule"], item["needs"]), (3, "agents.3", None))
        info["stack"]["languages_missing"] = ["go"]                            # level 2 for the language, not the date
        result = run(det(agent_docs=info))
        self.assertEqual((dim(result, "agents")["level"], dim(result, "agents")["needs"]), (2, None))
        self.assertEqual(agent_gaps(result), ["agents:.:unnamed-languages"])

    def test_agents_3(self):
        result = scored()
        item = dim(result, "agents")
        self.assertEqual((item["level"], item["rule"], item["needs"]), (3, "agents.3", None))
        self.assertEqual(agent_gaps(result), [])
        self.assertEqual(item["facts"], ["AGENTS.md:3 (tech stack heading)", "AGENTS.md:9 (points to docs/adr)"])
        self.assertEqual(dim(scored(heading=False), "agents")["level"], 3)

    def test_agents_3_needs_one_file_changed_in_the_last_12_months(self):
        info = agent_docs(files=("AGENTS.md", "CLAUDE.md"), commit="2024-06-01T00:00:00+00:00")
        self.assertEqual(dim(run(det(agent_docs=info)), "agents")["level"], 2)
        info["files"][1]["last_commit"] = "2025-11-10T08:00:00+08:00"
        self.assertEqual(dim(run(det(agent_docs=info)), "agents")["level"], 3)
        info["files"][1]["last_commit"] = "2025-11-09T08:00:00+08:00"
        self.assertEqual(dim(run(det(agent_docs=info)), "agents")["level"], 2)
        self.assertEqual(dim(scored(commit=NOW.isoformat() + "T09:00:00+08:00"), "agents")["level"], 3)


class NotApplicableAndUnknown(unittest.TestCase):
    def test_an_old_detect_json_gives_unknown_not_zero(self):
        result = run(det())
        item = dim(result, "agents")
        self.assertEqual((item["level"], item["status"], item["rule"]), (None, "unknown", "agents.unknown"))
        self.assertIn("agent_docs", item["needs"])
        self.assertEqual(agent_gaps(result), [])
        self.assertEqual(dim(run(det(agent_docs=None)), "agents")["status"], "unknown")

    def test_not_applicable_without_source_code(self):
        empty = sub(langs=(), test_files=0)
        for info in (agent_docs(files=()), agent_docs(), None):
            result = run(det([empty], agent_docs=info))
            item = dim(result, "agents")
            self.assertEqual((item["level"], item["status"], item["rule"]), (None, "not_applicable", "agents.na"))
            self.assertEqual(item["summary"], "No code in supported languages: a documents repository needs no "
                                              "tech stack or decisions pointer.")
            self.assertEqual(agent_gaps(result), [])
            self.assertEqual([n for n in result["not_applicable"] if n["dimension"] == "agents"], [])

    def test_not_applicable_is_checked_before_unknown(self):
        result = run(det([sub(loc=10, direct=0)]))                    # an old detect.json of a documents repository
        self.assertEqual(dim(result, "agents")["rule"], "agents.na")

    def test_a_hand_edited_agent_docs_does_not_crash(self):
        for info, rule in (({}, "agents.0"), ({"files": [{}]}, "agents.0"), ({"files": None}, "agents.0"),
                           ({"files": [{"path": "A.md"}], "stack": None, "decisions": None}, "agents.1"),
                           ({"files": [{"path": "A.md"}], "stack": [], "decisions": {"pointers": [{}, None]}}, "agents.1"),
                           ({"files": [{"path": "A.md"}], "stack": {"heading": "x", "languages_missing": [None]},
                             "decisions": {"pointers": [{"target": "docs/adr"}]}}, "agents.1"),
                           ({"files": [{"path": "A.md"}], "stack": {"heading": {}, "languages_named": ["python"]},
                             "decisions": {"pointers": [{"target": "docs/adr", "exists": True}]}}, "agents.2"),
                           ([], "agents.unknown"), ("x", "agents.unknown")):
            result = run(det(agent_docs=info))
            self.assertEqual(dim(result, "agents")["rule"], rule, info)

    def test_a_trace_of_code_is_not_applicable(self):
        result = run(det([sub(loc=score.DOCUMENTS_MAX_LOC - 11, direct=0)], agent_docs=agent_docs(files=())))
        item = dim(result, "agents")
        self.assertEqual((item["rule"], item["summary"]), (
            "agents.na", "Under 300 code lines: a documents repository needs no tech stack or decisions pointer."))
        self.assertEqual(agent_gaps(result), [])

    def test_300_lines_and_no_agent_file_is_agents_0(self):
        self.assertEqual(score.DOCUMENTS_MAX_LOC, 300)
        result = scored([sub(loc=290)], files=())                      # the helper adds 10 test lines
        self.assertEqual(dim(result, "agents")["rule"], "agents.0")
        self.assertEqual(agent_gaps(result), ["agents:.:agents.0"])
        halves = [sub(path="a", loc=140), sub(path="b", loc=140)]
        self.assertEqual(dim(scored(halves, files=()), "agents")["rule"], "agents.0")
        more = [{"path": "c", "manifest": None, "languages": ["go"], "loc": 500}]
        self.assertEqual(dim(scored([sub(loc=100)], files=(), more_subprojects=more), "agents")["rule"], "agents.0")

    def test_a_small_code_repository_is_scored_where_arch_is_not(self):
        result = scored([sub(loc=1000)], files=())
        self.assertEqual(dim(result, "arch")["rule"], "arch.na")
        self.assertEqual(dim(result, "agents")["rule"], "agents.0")


class OtherDimensions(unittest.TestCase):
    def test_order_and_weight(self):
        order = score.DIMENSION_ORDER
        self.assertEqual(order[order.index("docs"):order.index("docs") + 3], ["docs", "agents", "deps"])
        self.assertEqual(score.WEIGHTS["agents"], score.WEIGHTS["docs"])
        self.assertEqual(score.WEIGHTS["agents"], 3)

    def test_one_row_for_the_repository(self):
        result = scored([sub(path="a"), sub(path="b")])
        self.assertEqual([r["subproject"] for r in result["dimensions"] if r["id"] == "agents"], ["."])
        ids = [r["id"] for r in result["dimensions"]]
        self.assertEqual(ids[ids.index("agents") - 1], "docs")

    def test_the_other_rows_and_gaps_do_not_change(self):
        def others(result):
            rows = [r for r in result["dimensions"] if r["id"] != "agents"]
            return rows, [g for g in result["gaps"] if g["dimension"] != "agents"]
        base = others(run(det()))
        for info in (agent_docs(files=()), agent_docs(pointers=[pointer(exists=False)]), agent_docs()):
            self.assertEqual(others(run(det(agent_docs=info))), base)


# --------------------------------------------------------------------------
# render.py
# --------------------------------------------------------------------------

class Render(unittest.TestCase):
    def score(self, *rows):
        data = sample_score()
        data["dimensions"] += [row("docs", 2), row("deps", 1)] + list(rows)
        return data

    def test_the_scorecard_lists_the_dimension_after_docs(self):
        self.assertIn(("agents", "Agent instructions"), render.DIMENSIONS)
        keys = [key for key, _name in render.DIMENSIONS]
        self.assertEqual(keys[keys.index("docs") + 1], "agents")
        data = self.score(row("agents", 1, "Agent instructions lack the tech stack.",
                              facts=["detect.json#/agent_docs/stack/heading = None"]))
        text = render.render(sample_findings(), data)
        labels = [line.split(" | ")[0] for line in card_rows(text)]
        self.assertEqual(labels[-3:], ["| Docs", "| Agent instructions", "| Dependencies"])
        self.assertIn("| Agent instructions | 1 present | Agent instructions lack the tech stack. |", text)
        evidence = text[text.index("## Evidence"):text.index("## Not checked")]
        self.assertIn("**Agent instructions** — 1 present\n- detect-2026-11-10T0930.json#/agent_docs/stack/heading = None",
                      evidence)

    def test_a_row_without_facts_says_what_was_searched(self):
        text = render.render(sample_findings(), self.score(row("agents", 0, "No AGENTS.md or CLAUDE.md.", facts=[])))
        self.assertIn("**Agent instructions** — 0 absent\n- Searched: AGENTS.md, CLAUDE.md, .claude/CLAUDE.md and the "
                      "files they import", text)

    def test_share_and_not_applicable(self):
        data = self.score(row("agents", 1))
        self.assertIn("docs 2 · agents 1 · deps 1", render.share(sample_findings(), data))
        data = self.score(row("agents", None, "No source code.", status="not_applicable", facts=[]))
        self.assertNotIn("agents", render.share(sample_findings(), data))
        text = render.render(sample_findings(), data)
        self.assertIn("| Agent instructions | n/a | No source code. |", text)
        self.assertNotIn("**Agent instructions**", text)

    def test_translated_name(self):
        findings = sample_findings()
        findings["text"] = {"Agent instructions": "Consignes", "No AGENTS.md or CLAUDE.md.": "Aucune consigne.",
                            "absent": "absent (fr)", "Searched: %s": "Cherché : %s"}
        text = render.render(findings, self.score(row("agents", 0, "No AGENTS.md or CLAUDE.md.", facts=[])))
        self.assertIn("| Consignes | 0 absent (fr) | Aucune consigne. |", text)
        self.assertIn("Cherché : AGENTS.md, CLAUDE.md", text)

    def test_a_recommendation_for_an_agents_gap_validates_and_renders(self):
        data = self.score(row("agents", 0, "No AGENTS.md or CLAUDE.md.", facts=[]))
        data["gaps"].append(render_gap("agents:.:agents.0", dimension="agents", priority=3.0,
                                       what="Add AGENTS.md with the tech stack and where the architecture decisions are"))
        findings = sample_findings(2)
        findings["recommendations"].append(rec(
            "agents:.:agents.0", title="Write AGENTS.md", file="AGENTS.md",
            snippet="## Tech stack\n- Language: Python 3.12\n\n## Architecture decisions\n- Recorded decisions: `docs/adr`",
            command=None, verify="grep -n -e '^## Tech stack' -e '^## Architecture decisions' AGENTS.md"))
        text = render.render(findings, data)
        self.assertIn("`agents:.:agents.0`", text)
        self.assertIn("grep -n -e '^## Tech stack'", text)
        findings["recommendations"][-1]["gap"] = "agents:.:agents.9"
        with self.assertRaises(render.FindingsError):
            render.render(findings, data)


if __name__ == "__main__":
    unittest.main()
