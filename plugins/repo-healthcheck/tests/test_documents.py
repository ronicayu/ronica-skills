"""Tests for the documents profile: detect.py's documents tools and doc_links, score.py's rules for a
documents repository, render.py's rows, and that a code repository is scored as before.

Run: python -m unittest discover -s plugins/repo-healthcheck/tests
"""

import hashlib
import os
import shutil
import tempfile
import unittest
from unittest import mock

from test_detect import Fixture, detect, git
from test_render import rec, render, sample_findings, sample_score
from test_score import NOW, cfg_row, ci_row, det, dim, gap_ids, gh, hfile, hot, run, score, sub

MD = "markdown"


def code(lines, text="x = 1"):
    return "".join("%s\n" % text for _ in range(lines))


class DocsFixture(Fixture):
    """A repository of Markdown files: five documents unless a test writes more."""

    def documents(self, count=5):
        for number in range(count):
            self.write("notes/n%d.md" % number, "# Note %d\n" % number)

    def rows(self, category):
        return {r["tool"]: r for r in self.sub(self.run_detect())["categories"][category]}

    def links(self):
        return self.run_detect()["doc_links"]

    def broken(self):
        return [(b["path"], b["line"], b["target"]) for b in self.links()["broken"]]


# --------------------------------------------------------------------------
# detect.py: the documents tools
# --------------------------------------------------------------------------

CONFIGS = {
    "lint": {
        "markdownlint": [".markdownlint.json", ".markdownlint.jsonc", ".markdownlint.yaml", ".markdownlint.yml",
                         ".markdownlint.cjs", ".markdownlint.mjs", ".markdownlint-cli2.jsonc",
                         ".markdownlint-cli2.yaml", ".markdownlint-cli2.cjs", ".markdownlint-cli2.mjs",
                         ".markdownlintignore"],
        "remark-lint": [".remarkrc", ".remarkrc.json", ".remarkrc.js", ".remarkrc.cjs", ".remarkrc.mjs",
                        ".remarkrc.yaml", ".remarkrc.yml"],
        "vale": [".vale.ini"],
        "textlint": [".textlintrc", ".textlintrc.json", ".textlintrc.js", ".textlintrc.yml", ".textlintrc.yaml"],
        "doc8": ["doc8.ini", ".config/doc8.ini"],
        "rstcheck": [".rstcheck.cfg"],
        "cspell": ["cspell.json", ".cspell.json", "cSpell.json", ".cSpell.json", "cspell.config.yaml",
                   "cspell.config.mjs", "cspell.yaml", "cspell.yml", "cspell.jsonc", ".cspell.jsonc",
                   ".cspell.config.yaml", ".cspell.config.mjs", ".cspell.yaml"],
        "typos": ["typos.toml", "_typos.toml", ".typos.toml"],
        "codespell": [".codespellrc"],
    },
    "format": {"mdformat": [".mdformat.toml"], "prettier": [".prettierrc"]},
    "static": {
        "lychee": ["lychee.toml", ".lycheeignore"],
        "markdown-link-check": ["mlc_config.json"],
        "linkinator": ["linkinator.config.json"],
        "htmltest": [".htmltest.yml"],
    },
}


class ToolsByConfig(DocsFixture):
    def test_every_config_file_name_is_found(self):
        for category, tools in CONFIGS.items():
            for tool, names in tools.items():
                for name in names:
                    root = tempfile.mkdtemp(prefix="repo-healthcheck-docs-cfg-")
                    self.addCleanup(shutil.rmtree, root, ignore_errors=True)
                    self.root = root
                    self.write(name, '{"plugins": ["remark-preset-lint-recommended"]}\n')
                    self.documents()
                    found = self.rows(category)
                    self.assertEqual(sorted(found), [tool], name)
                    self.assertEqual((found[tool]["file"], found[tool]["how"]), (name, "config"))

    def test_sections_and_keys_in_shared_files(self):
        self.documents()
        self.write("setup.cfg", "[doc8]\nmax-line-length = 100\n\n[rstcheck]\nreport_level = warning\n\n[codespell]\nskip = x\n")
        self.write("pyproject.toml", "[tool.typos]\n\n[tool.doc8]\n")
        self.write("package.json", '{"private": true, "remarkConfig": {"plugins": ["remark-validate-links"]},\n'
                                   ' "textlint": {"rules": {}}, "cspell": {"words": []}}\n')
        self.write("mkdocs.yml", "site_name: x\nstrict: true\n")
        result = self.run_detect()
        record = self.sub(result)
        self.assertEqual(self.tools(record, "lint"), ["codespell", "cspell", "doc8", "rstcheck", "textlint", "typos"])
        self.assertEqual(self.tools(record, "static"), ["mkdocs-strict", "remark-validate-links"])
        rider = [r for r in record["categories"]["static"] if r["tool"] == "remark-validate-links"][0]
        self.assertEqual((rider["file"], rider["rides_on"]), ("package.json", "remark-lint"))

    def test_other_sections_of_the_same_files_are_no_tool(self):
        self.documents()
        self.write("setup.cfg", "[metadata]\nname = x\n")
        self.write("tox.ini", "[tox]\n")
        self.write("pyproject.toml", "[tool.other]\n")
        self.write("package.json", '{"private": true}\n')
        self.write("mkdocs.yml", "site_name: x\n")
        record = self.sub(self.run_detect())
        self.assertEqual((self.tools(record, "lint"), self.tools(record, "static")), ([], []))

    def test_remark_config_with_the_links_plugin(self):
        self.documents()
        self.write(".remarkrc.json", '{"plugins": ["preset-lint-recommended", "validate-links"]}\n')
        record = self.sub(self.run_detect())
        self.assertEqual((self.tools(record, "lint"), self.tools(record, "static")),
                         (["remark-lint"], ["remark-validate-links"]))

    def test_a_remark_config_with_only_the_links_plugin_is_no_linter(self):
        for name, text in ((".remarkrc", '{"plugins": ["remark-validate-links"]}\n'),
                           (".remarkrc.yml", "plugins:\n  - validate-links\n"),
                           (".remarkrc.json", '{"plugins": ["remark-toc"]}\n')):
            self.root = tempfile.mkdtemp(prefix="repo-healthcheck-docs-remark-")
            self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
            self.documents()
            self.write(name, text)
            record = self.sub(self.run_detect())
            self.assertEqual((self.tools(record, "lint"), self.tools(record, "static")),
                             ([], [] if "toc" in text else ["remark-validate-links"]), name)

    def test_remark_lint_named_in_package_json(self):
        self.documents()
        self.write("package.json", '{"private": true, "devDependencies": {"remark-cli": "12", "remark-preset-lint-'
                                   'recommended": "7"},\n "remarkConfig": {"plugins": ["preset-lint-recommended"]}}\n')
        self.assertEqual(self.tools(self.sub(self.run_detect()), "lint"), ["remark-lint"])

    def test_mkdocs_strict_is_a_top_level_line(self):
        for text, found in (("strict: true\n", True), ("site_name: x\nstrict:   True   # fail on warnings\n", True),
                            ("strict:\ttrue\n", True),
                            ("# strict: true\n", False), ("validation:\n  strict: true\n", False),
                            ("plugins:\n  - search:\n      strict: true\n", False), ("strict: true_ish\n", False),
                            ("strict: false\n", False), ("xstrict: true\n", False), ("strict: 'true'\n", False),
                            ("note: strict: true\n", False), ("strictness: true\n", False)):
            self.root = tempfile.mkdtemp(prefix="repo-healthcheck-docs-mkdocs-")
            self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
            self.documents()
            self.write("mkdocs.yml", "site_name: x\n" + text)
            self.assertEqual(self.tools(self.sub(self.run_detect()), "static"), ["mkdocs-strict"] if found else [], text)

    def test_a_package_script_is_a_row(self):
        self.documents()
        self.write("package.json", '{"private": true, "scripts": {"lint:md": "markdownlint-cli2 \\"**/*.md\\"",\n'
                                   ' "links": "lychee --offline ."}}\n')
        record = self.sub(self.run_detect())
        self.assertEqual((self.tools(record, "lint", "script"), self.tools(record, "static", "script")),
                         (["markdownlint"], ["lychee"]))

    def test_a_config_above_a_subproject_is_inherited(self):
        self.documents()
        self.write(".markdownlint.yaml", "default: true\n")
        self.write("website/package.json", '{"name": "site", "private": true}\n')
        self.write("website/lychee.toml", "offline = true\n")
        record = self.sub(self.run_detect(), "website")
        self.assertEqual([(r["tool"], r["file"], r.get("inherited_from")) for r in record["categories"]["lint"]],
                         [("markdownlint", ".markdownlint.yaml", ".")])
        self.assertEqual(self.tools(record, "static"), ["lychee"])


WORKFLOW = """
name: docs
on:
  pull_request:
jobs:
  docs:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
%s
"""


class ToolsByCI(DocsFixture):
    def ci(self, *steps):
        self.documents()
        body = "".join("      - %s\n" % step for step in steps)
        path = os.path.join(self.root, ".github", "workflows", "docs.yml")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write((WORKFLOW % body).lstrip("\n"))
        rows = self.run_detect()["ci"]["files"][0]["tools"]
        return {r["tool"]: r for r in rows}

    def test_commands(self):
        rows = self.ci(
            'run: npx --yes markdownlint-cli2 "**/*.md"', "run: markdownlint docs", "run: vale docs",
            'run: npx textlint "**/*.md"', "run: doc8 docs", "run: rstcheck -r docs", 'run: npx cspell "**"',
            "run: typos", "run: codespell", "run: uvx mdformat --check .", "run: lychee --offline .",
            "run: npx markdown-link-check README.md", 'run: npx linkinator "**/*.md" --markdown',
            "run: python -m linkcheckmd docs", "run: htmltest", "run: muffet http://localhost:8000")
        self.assertEqual(sorted(rows), sorted([
            "markdownlint", "vale", "textlint", "doc8", "rstcheck", "cspell", "typos", "codespell", "mdformat",
            "lychee", "markdown-link-check", "linkinator", "linkcheckmd", "htmltest", "muffet"]))
        for name, row in rows.items():
            self.assertEqual((row["language"], row["pull_request"], row["non_blocking"]), (MD, True, False), name)
        self.assertEqual({r["category"] for r in rows.values()}, {"lint", "format", "static"})
        self.assertEqual(rows["mdformat"]["category"], "format")
        self.assertNotIn("writes", rows["mdformat"])

    def test_actions(self):
        rows = self.ci(
            "uses: DavidAnson/markdownlint-cli2-action@v25", "uses: lycheeverse/lychee-action@v2",
            "uses: tcort/github-action-markdown-link-check@v1", "uses: vale-cli/vale-action@v3",
            "uses: streetsidesoftware/cspell-action@v9", "uses: crate-ci/typos@v1.50.2",
            "uses: codespell-project/actions-codespell@v2", "uses: JustinBeckwith/linkinator-action@v1")
        self.assertEqual(sorted(rows), ["codespell", "cspell", "linkinator", "lychee", "markdown-link-check",
                                        "markdownlint", "typos", "vale"])
        self.assertEqual({r["language"] for r in rows.values()}, {MD})

    def test_the_older_action_names(self):
        rows = self.ci("uses: gaurav-nelson/github-action-markdown-link-check@v1", "uses: errata-ai/vale-action@v2")
        self.assertEqual(sorted(rows), ["markdown-link-check", "vale"])

    def test_words_inside_other_words_are_no_tool(self):
        rows = self.ci("run: prevale docs", "run: typoscript build", "run: remarkable .", "uses: some/valentine@v1")
        self.assertEqual(rows, {})

    def test_remark_fails_only_with_frail(self):
        rows = self.ci("run: npx remark . --frail --quiet")
        self.assertEqual({k: v["non_blocking"] for k, v in rows.items()}, {"remark-lint": False})
        rows = self.ci("run: npx remark .")
        self.assertEqual({k: v["non_blocking"] for k, v in rows.items()}, {"remark-lint": True})

    def test_remark_frail_inside_a_bundle_of_short_flags(self):
        for step, blocks in (("run: npx remark . -qf", True), ("run: npx remark . -q -f", True),
                             ("run: remark -fq .", True), ("run: npx remark . -q", False),
                             ("run: npx remark . --quiet --no-stdout", False)):
            rows = self.ci(step)
            self.assertEqual({k: v["non_blocking"] for k, v in rows.items()}, {"remark-lint": not blocks}, step)

    def test_remark_runs_what_its_config_names(self):
        self.write(".remarkrc.json", '{"plugins": ["remark-validate-links"]}\n')
        rows = self.ci("run: npx remark . --frail")
        self.assertEqual({k: (v["category"], v["non_blocking"]) for k, v in rows.items()},
                         {"remark-validate-links": ("static", False)})
        self.write(".remarkrc.json", '{"plugins": ["remark-validate-links", "remark-preset-lint-recommended"]}\n')
        self.assertEqual(sorted(self.ci("run: npx remark . --frail")), ["remark-lint", "remark-validate-links"])
        self.write(".remarkrc.json", '{"plugins": ["remark-preset-lint-recommended"]}\n')
        self.assertEqual(sorted(self.ci("run: npx remark . --frail")), ["remark-lint"])

    def test_lychee_in_its_container(self):
        rows = self.ci('run: docker run --init --rm -w /input -v "$(pwd)":/input lycheeverse/lychee --offline '
                       '--no-progress --root-dir /input .')
        self.assertEqual({k: (v["category"], v["non_blocking"]) for k, v in rows.items()}, {"lychee": ("static", False)})
        self.assertEqual(sorted(self.ci("run: docker run --rm ghcr.io/lycheeverse/lychee:latest .")), ["lychee"])
        self.assertEqual(self.ci("run: docker run --rm lycheeverse/lychee --dump .", "run: docker pull lycheeverse/lychee",
                                 "run: docker run --rm alpine lychee ."), {})

    def test_runs_that_check_nothing(self):
        rows = self.ci("run: lychee --dump .", "run: lychee --version", "run: vale sync", "run: vale --config .vale.ini sync",
                       "run: typos --help", "run: codespell --version", "run: remark --version",
                       "run: pip install codespell mdformat doc8", "run: cargo install lychee typos-cli",
                       'run: git commit -m "fix typos"')
        self.assertEqual(rows, {})

    def test_spelling_tools_that_rewrite_do_not_check(self):
        rows = self.ci("run: typos --write-changes", "run: codespell -w")
        self.assertEqual({k: v.get("writes") for k, v in rows.items()}, {"typos": True, "codespell": True})
        rows = self.ci("run: typos -w docs")
        self.assertEqual({k: v.get("writes") for k, v in rows.items()}, {"typos": True})
        rows = self.ci("run: typos", "run: codespell docs", "run: vale docs")
        self.assertEqual({k: v.get("writes") for k, v in rows.items()}, {"typos": None, "codespell": None, "vale": None})

    def test_remark_with_named_plugins(self):
        rows = self.ci("run: npx remark --use remark-validate-links --frail .")
        self.assertEqual({k: (v["category"], v["non_blocking"]) for k, v in rows.items()},
                         {"remark-validate-links": ("static", False)})
        rows = self.ci("run: remark -u remark-preset-lint-recommended -u validate-links -f .")
        self.assertEqual(sorted(rows), ["remark-lint", "remark-validate-links"])
        rows = self.ci("run: remark --use=remark-validate-links .")
        self.assertEqual({k: v["non_blocking"] for k, v in rows.items()}, {"remark-validate-links": True})

    def test_mdformat_and_prettier_without_a_check_flag_rewrite(self):
        rows = self.ci("run: mdformat .", 'run: npx prettier --write "**/*.md"')
        self.assertEqual({k: v.get("writes") for k, v in rows.items()}, {"mdformat": True, "prettier": True})
        rows = self.ci('run: npx prettier --check "**/*.md"')
        self.assertEqual({k: (v["language"], v.get("writes")) for k, v in rows.items()},
                         {"prettier": ("typescript", None)})

    def test_sphinx_build_counts_as_a_link_check_by_its_flags(self):
        for step in ("run: sphinx-build -b linkcheck docs out", "run: sphinx-build -M linkcheck docs out",
                     "run: sphinx-build --builder linkcheck docs out", "run: sphinx-build -W -b html docs out",
                     "run: python -m sphinx --fail-on-warning docs out"):
            self.assertEqual(sorted(self.ci(step)), ["sphinx-build"], step)
        self.assertEqual(self.ci("run: sphinx-build -b html docs out"), {})

    def test_mkdocs_build_needs_strict(self):
        self.assertEqual(sorted(self.ci("run: mkdocs build --strict")), ["mkdocs-strict"])
        self.assertEqual(sorted(self.ci("run: python -m mkdocs build -f mkdocs.yml --strict")), ["mkdocs-strict"])
        self.assertEqual(sorted(self.ci("run: mkdocs build -s")), ["mkdocs-strict"])
        self.assertEqual(self.ci("run: mkdocs build", "run: mkdocs serve --strict", "run: mkdocs gh-deploy"), {})

    def test_mkdocs_build_with_strict_in_the_config(self):
        self.write("mkdocs.yml", "site_name: x\nstrict: true\n")
        self.assertEqual(sorted(self.ci("run: mkdocs build")), ["mkdocs-strict"])

    def test_mkdocs_build_with_strict_only_in_a_comment(self):
        self.write("mkdocs.yml", "site_name: x\n# strict: true\nvalidation:\n  strict: true\n")
        self.assertEqual(self.ci("run: mkdocs build"), {})

    def test_a_swallowed_run_is_not_blocking(self):
        rows = self.ci("run: lychee --offline . || true", "run: markdownlint docs\n        continue-on-error: true")
        self.assertEqual({k: v["non_blocking"] for k, v in rows.items()}, {"lychee": True, "markdownlint": True})


class ToolsByHook(DocsFixture):
    def test_pre_commit_hook_ids(self):
        self.documents()
        self.write(".pre-commit-config.yaml", """
            repos:
              - repo: https://github.com/igorshubovych/markdownlint-cli
                rev: v0.45.0
                hooks:
                  - id: markdownlint
              - repo: https://github.com/DavidAnson/markdownlint-cli2
                rev: v0.24.2
                hooks:
                  - id: markdownlint-cli2
              - repo: https://github.com/lycheeverse/lychee
                rev: v0.24.2
                hooks:
                  - id: lychee
              - repo: https://github.com/tcort/markdown-link-check
                rev: v3.14.2
                hooks:
                  - id: markdown-link-check
              - repo: https://github.com/codespell-project/codespell
                rev: v2.4.1
                hooks:
                  - id: codespell
              - repo: https://github.com/rstcheck/rstcheck
                rev: v6.2.5
                hooks:
                  - id: rstcheck
              - repo: local
                hooks:
                  - id: prose
                    entry: vale docs
                    language: system
                  - id: spelling
                    entry: typos
                    language: system
            """)
        tools = self.run_detect()["precommit"]["tools"]
        self.assertEqual(sorted((r["tool"], r["category"]) for r in tools), [
            ("codespell", "lint"), ("lychee", "static"), ("markdown-link-check", "static"),
            ("markdownlint", "lint"), ("rstcheck", "lint"), ("typos", "lint"), ("vale", "lint")])
        self.assertEqual({(r["language"], r["how"]) for r in tools}, {(MD, "precommit")})

    def test_hook_ids_name_the_tool(self):
        self.documents()
        ids = ("mdformat", "vale", "typos", "cspell", "doc8", "markdownlint-fix", "markdownlint-docker",
               "markdownlint-cli2-docker", "vale-sync", "trailing-whitespace")
        self.write(".pre-commit-config.yaml", "repos:\n  - repo: https://example.com/hooks\n    rev: v1\n    hooks:\n" +
                   "".join("      - id: %s\n" % name for name in ids))
        found = self.run_detect()["precommit"]
        self.assertEqual([h["id"] for h in found["hooks"]], list(ids))
        self.assertEqual(sorted((r["tool"], r["category"], r["line"]) for r in found["tools"]), [
            ("cspell", "lint", 8), ("doc8", "lint", 9), ("markdownlint", "lint", 10), ("mdformat", "format", 5),
            ("typos", "lint", 7), ("vale", "lint", 6)])

    def test_vale_sync_alone_is_no_prose_linter(self):
        self.documents()
        self.write(".pre-commit-config.yaml", "repos:\n  - repo: https://github.com/errata-ai/vale\n    rev: v3\n"
                                              "    hooks:\n      - id: vale-sync\n")
        self.write(".github/workflows/ci.yml", (WORKFLOW % "      - run: pre-commit run --all-files\n").lstrip("\n"))
        found = self.run_detect()
        self.assertEqual(found["precommit"]["tools"], [])
        self.assertEqual([r["tool"] for r in found["ci"]["files"][0]["tools"]], ["pre-commit"])

    def test_pre_commit_run_in_ci_gives_ci_rows(self):
        self.documents()
        self.write(".pre-commit-config.yaml", """
            repos:
              - repo: https://github.com/DavidAnson/markdownlint-cli2
                rev: v0.24.2
                hooks:
                  - id: markdownlint-cli2
            """)
        self.write(".github/workflows/ci.yml", (WORKFLOW % "      - run: pre-commit run --all-files\n").lstrip("\n"))
        rows = self.run_detect()["ci"]["files"][0]["tools"]
        self.assertEqual([(r["tool"], r.get("via"), r["non_blocking"]) for r in rows],
                         [("markdownlint", "pre-commit", False), ("pre-commit", None, False)])


# --------------------------------------------------------------------------
# detect.py: documents and doc_links
# --------------------------------------------------------------------------

class DocumentFiles(DocsFixture):
    def fact(self):
        return self.run_detect()["documents"]

    def profile(self):
        result = self.run_detect()
        self.assertEqual(result["doc_links"] is not None, result["documents"]["profile"])
        return result["documents"]["profile"]

    def test_the_count_and_the_extensions(self):
        for name in ("README.md", "a.mdx", "b.markdown", "c.rst", "d.adoc", "e.txt", "f.MD", "docs/g.md"):
            self.write(name, "x\n")
        self.write("node_modules/pkg/README.md", "x\n")
        self.write("vendor/lib/notes.md", "x\n")
        result = self.run_detect()
        self.assertEqual(result["documents"], {"files": 7, "code_lines": 0, "profile": True, "why_not": []})
        self.assertEqual(result["doc_links"]["files_scanned"], 5)      # .rst and .adoc are counted, not scanned

    def test_housekeeping_files_are_no_documents(self):
        for name in ("README.md", "CHANGELOG.md", "changelog.rst", "CHANGES.md", "HISTORY.md", "LICENSE.md",
                     "LICENCE.md", "LICENSE-MIT.md", "COPYING.md", "NOTICE.md", "CONTRIBUTING.md", "SECURITY.md",
                     "CODE_OF_CONDUCT.md", "code-of-conduct.md", "docs/CONTRIBUTING.md",
                     ".github/PULL_REQUEST_TEMPLATE.md", ".github/ISSUE_TEMPLATE/bug.md", ".github/README.md"):
            self.write(name, "[gone](gone.md)\n")
        fact = self.fact()
        self.assertEqual((fact["files"], fact["profile"], fact["why_not"]), (1, False, ["1 document files, under 5"]))
        for number in range(4):
            self.write("guide/g%d.md" % number, "x\n")
        result = self.run_detect()
        self.assertEqual((result["documents"]["files"], result["documents"]["profile"]), (5, True))
        self.assertEqual(result["doc_links"]["files_scanned"], 21)      # their links are read all the same
        self.assertEqual(result["doc_links"]["broken_count"], 17)
        for name in ("security-model.md", "history-of-the-product.md", "changes-in-2026.md", "notice-board.md"):
            self.assertTrue(detect.is_document(name), name)

    def test_four_documents_are_no_documents_repository(self):
        self.documents(4)
        result = self.run_detect()
        self.assertEqual((result["documents"]["files"], result["doc_links"]), (4, None))
        self.assertEqual(result["documents"]["why_not"], ["4 document files, under 5"])
        self.write("fifth.md", "x\n")
        self.assertEqual(self.run_detect()["doc_links"]["files_scanned"], 5)

    def test_299_code_lines_are_a_helper_script_300_are_code(self):
        self.documents()
        self.write("tools/export.py", code(299))
        self.assertEqual((self.fact()["code_lines"], self.profile()), (299, True))
        self.write("tools/export.py", code(300))
        fact = self.fact()
        self.assertEqual((fact["code_lines"], fact["profile"], fact["why_not"]), (300, False, ["300 or more code lines"]))
        self.assertFalse(self.profile())

    def test_every_other_source_language_counts(self):
        for name in ("main.tf", "prod.tfvars", "x.hcl", "run.sh", "run.bash", "run.zsh", "run.ps1", "schema.sql", "x.lua",
                     "x.dart", "x.R", "x.m", "x.pl", "x.ex", "x.exs", "x.erl", "x.hs", "x.clj", "x.groovy", "x.scala",
                     "x.swift", "x.php", "x.rb", "x.cs", "x.c", "x.h", "x.cc", "x.cpp", "x.hpp", "x.vue", "x.svelte",
                     "Dockerfile", "Makefile", "docker/Dockerfile.prod", "infra/Makefile"):
            self.root = tempfile.mkdtemp(prefix="repo-healthcheck-docs-code-")
            self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
            self.documents()
            self.write(name, code(299, "x = 1"))
            self.assertEqual((self.fact()["code_lines"], self.profile()), (299, True), name)
            self.write(name, code(300, "x = 1"))
            self.assertEqual((self.fact()["why_not"], self.profile()), (["300 or more code lines"], False), name)

    def test_data_and_config_formats_are_not_code(self):
        self.documents()
        for name in ("data.yaml", "data.yml", "data.json", "data.toml", "data.xml", "data.csv", "notes.txt", "x.ini",
                     ".github/workflows/x.yml"):
            self.write(name, code(400, "a: 1") if name.endswith((".yaml", ".yml")) else code(400, "x"))
        self.assertEqual((self.fact()["code_lines"], self.profile()), (0, True))

    def test_the_languages_add_up(self):
        self.documents()
        self.write("tools/export.py", code(100))
        self.write("infra/main.tf", code(100, 'a = "b"'))
        self.write("run.sh", code(99, "echo x"))
        self.assertEqual((self.fact()["code_lines"], self.profile()), (299, True))
        self.write("db/schema.sql", "select 1;\n")
        self.assertEqual((self.fact()["code_lines"], self.profile()), (300, False))

    def test_generated_and_vendored_code_is_not_counted(self):
        self.documents()
        self.write("vendor/lib/big.sh", code(500, "echo x"))
        self.write("gen.sh", "# Code generated by tool. DO NOT EDIT.\n" + code(500, "echo x"))
        self.assertEqual((self.fact()["code_lines"], self.profile()), (0, True))

    def test_counting_stops_at_the_threshold(self):
        self.documents()
        for number in range(40):
            self.write("infra/m%02d.tf" % number, code(100, 'a = "b"'))
        read = []
        real = detect.Detector.other_lines

        def other_lines(detector, rel):
            read.append(rel)
            return real(detector, rel)

        with mock.patch.object(detect.Detector, "other_lines", other_lines):
            fact = self.fact()
        self.assertEqual((fact["code_lines"], fact["profile"], len(read)), (300, False, 3))
        self.write("app.py", code(300))
        read[:] = []
        with mock.patch.object(detect.Detector, "other_lines", other_lines):
            self.assertEqual(self.fact()["code_lines"], 300)
        self.assertEqual(read, [])

    def test_a_small_package_with_tests_and_ci_is_a_code_project(self):
        self.documents(6)
        self.write("pyproject.toml", '[project]\nname = "small"\n\n[build-system]\nrequires = ["hatchling"]\n\n'
                                     '[tool.ruff]\nline-length = 100\n')
        self.write("src/small/core.py", code(180))
        self.write("tests/test_core.py", "def test_a():\n    assert True\n" + code(58))
        self.write(".github/workflows/ci.yml", (WORKFLOW % "      - run: uvx ruff check .\n      - run: pytest\n").lstrip("\n"))
        result = self.run_detect()
        fact = result["documents"]
        self.assertEqual((fact["files"], fact["code_lines"], fact["profile"]), (6, 240, False))
        self.assertEqual(fact["why_not"], ["1 test files", "pyproject.toml publishes a package",
                                           "pytest is a tool for code (.github/workflows/ci.yml:10)",
                                           "ruff is a tool for code (.github/workflows/ci.yml:9)",
                                           "ruff is a tool for code (pyproject.toml:7)"])
        self.assertIsNone(result["doc_links"])

    def test_each_sign_of_a_code_project(self):
        cases = [
            ({"tests/test_x.py": "def test_a():\n    pass\n"}, ["1 test files"]),
            ({"package.json": '{"name": "lib", "version": "1.0.0"}\n'}, ["package.json publishes a package"]),
            ({"package.json": '{"private": true, "bin": {"tool": "cli.js"}}\n'}, ["package.json declares a command"]),
            ({"pyproject.toml": '[project]\nname = "x"\n\n[project.scripts]\nx = "x:main"\n'},
             ["pyproject.toml declares a command"]),
            ({"go.mod": "module example.com/x\n"}, ["go.mod is the manifest of a compiled language"]),
            ({"Cargo.toml": '[package]\nname = "x"\npublish = false\n'},
             ["Cargo.toml is the manifest of a compiled language"]),
            ({"tools/export.py": code(20), "ruff.toml": "line-length = 100\n"},
             ["ruff is a tool for code (ruff.toml:1)"]),
            ({"tools/build.ts": "export const a = 1;\n", "tsconfig.json": "{}\n"},
             ["tsc is a tool for code (tsconfig.json:1)"]),
            ({"tools/export.py": code(20), ".pre-commit-config.yaml":
              "repos:\n  - repo: https://github.com/psf/black\n    rev: 24.1.0\n    hooks:\n      - id: black\n"},
             ["black is a tool for code (.pre-commit-config.yaml:5)"]),
            ({".github/workflows/ci.yml": (WORKFLOW % "      - run: go vet ./...\n").lstrip("\n")},
             ["go-vet is a tool for code (.github/workflows/ci.yml:9)"]),
        ]
        for files, why in cases:
            self.root = tempfile.mkdtemp(prefix="repo-healthcheck-docs-sign-")
            self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
            self.documents()
            for name, text in files.items():
                path = os.path.join(self.root, name)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w") as handle:
                    handle.write(text)
            fact = self.fact()
            self.assertEqual((fact["profile"], fact["why_not"]), (False, why), sorted(files))

    def test_a_docs_site_and_its_tools_stay_documents(self):
        self.documents()
        self.write("package.json", '{"private": true, "scripts": {"build": "docusaurus build", "start": "docusaurus start",\n'
                                   ' "lint:md": "markdownlint-cli2 \\"**/*.md\\""}, "dependencies": {"@docusaurus/core": "3"}}\n')
        self.write(".prettierrc", "{}\n")
        self.write(".markdownlint.json", "{}\n")
        self.write("mkdocs.yml", "site_name: x\n")
        self.write("requirements.txt", "mkdocs\n")
        self.write("docusaurus.config.js", "module.exports = {};\n")
        self.write(".pre-commit-config.yaml", "repos:\n  - repo: https://github.com/gitleaks/gitleaks\n    rev: v8\n"
                                              "    hooks:\n      - id: gitleaks\n      - id: prettier\n")
        self.write(".github/workflows/ci.yml", (WORKFLOW % ("      - run: npm ci\n      - run: npm run lint:md\n"
                                                            "      - run: npx prettier --check .\n      - run: semgrep ci\n"
                                                            "      - run: mkdocs build --strict\n")).lstrip("\n"))
        fact = self.fact()
        self.assertEqual((fact["profile"], fact["why_not"], fact["code_lines"]), (True, [], 1))

    def test_a_code_repository_has_no_doc_links(self):
        self.documents(8)
        self.write("README.md", "[gone](gone.md)\n")
        self.write("app/main.py", code(400))
        result = self.run_detect()
        self.assertEqual((result["documents"]["files"], result["doc_links"]), (9, None))


class DocLinks(DocsFixture):
    def setUp(self):
        super().setUp()
        self.documents()

    def test_the_shape_of_a_clean_repository(self):
        self.write("README.md", "See [one](notes/n0.md).\n")
        self.assertEqual(self.links(), {"files_scanned": 6, "files_skipped": 0, "links_checked": 1, "lines_skipped": 0,
                                        "broken_count": 0, "broken": [], "truncated": False})

    def test_relative_parent_and_root_relative_targets(self):
        self.write("docs/guide/intro.md", """
            [same folder](setup.md) [dot](./setup.md) [parent](../index.md) [two up](../../README.md)
            [root](/docs/index.md) [root file](/README.md) [the root](/) [up to the root](../..)
            [no 1](other.md) [no 2](../setup.md) [no 3](/guide/intro.md) [no 4](/docs/Index.md)
            """)
        self.write("docs/guide/setup.md", "x\n")
        self.write("docs/index.md", "x\n")
        self.write("README.md", "x\n")
        self.assertEqual(self.broken(), [("docs/guide/intro.md", 3, "other.md"), ("docs/guide/intro.md", 3, "../setup.md"),
                                         ("docs/guide/intro.md", 3, "/guide/intro.md"),
                                         ("docs/guide/intro.md", 3, "/docs/Index.md")])
        self.assertEqual(self.links()["links_checked"], 12)

    def test_images_and_reference_definitions(self):
        self.write("img/flow.png", "png")
        self.write("a.md", """
            ![flow](img/flow.png) ![gone](img/gone.png "Title")
            [![badge](img/flow.png)](notes/n0.md)

            Read [the note][n] and [the other][o].

            [n]: notes/n1.md
            [o]: <notes/missing note.md> "A title"
               [p]: notes/nope.md 'x'
            [^1]: notes/footnote-is-no-link.md
            """)
        self.assertEqual(self.broken(), [("a.md", 1, "img/gone.png"), ("a.md", 7, "notes/missing note.md"),
                                         ("a.md", 8, "notes/nope.md")])
        self.assertEqual(self.links()["links_checked"], 7)

    def test_fragment_query_and_title_are_cut(self):
        self.write("a.md", """
            [a](notes/n0.md#section) [b](notes/n0.md?plain=1) [c](notes/n0.md?x=1#y) [d](notes/n0.md "Title")
            [e](notes/gone.md#section) [f](notes/gone.md?x "T")
            """)
        self.assertEqual(self.broken(), [("a.md", 2, "notes/gone.md#section"), ("a.md", 2, "notes/gone.md?x")])
        self.assertEqual(self.links()["links_checked"], 6)

    def test_percent_encoded_names(self):
        self.write("notes/my note.md", "x\n")
        self.write("notes/设计.md", "x\n")
        self.write("notes/a#b.md", "x\n")
        self.write("a.md", """
            [a](notes/my%20note.md) [b](<notes/my note.md>) [c](notes/%E8%AE%BE%E8%AE%A1.md) [d](notes/设计.md)
            [e](notes/a%23b.md) [f](notes/other%20note.md) [g](notes/my note.md) [h](notes/no such.md)
            """)
        self.assertEqual(self.broken(), [("a.md", 2, "notes/other%20note.md")])      # a bare target with a space: no link
        self.assertEqual(self.links()["links_checked"], 6)

    def test_parentheses_in_a_target(self):
        self.write("notes/spec (v2).md", "x\n")
        self.write("notes/f(1).md", "x\n")
        self.write("a.md", "[a](notes/f(1).md) [b](<notes/spec (v2).md>) [c](notes/g(2).md) (see [d](notes/n0.md))\n")
        self.assertEqual(self.broken(), [("a.md", 1, "notes/g(2).md")])

    def test_links_in_code_and_comments_are_not_read(self):
        self.write("a.md", """
            Inline `[x](gone-1.md)` and ``[y](gone-2.md)``.

            ```md
            [z](gone-3.md)
            ```

            ~~~
            [ref]: gone-4.md
            ~~~

            <!-- [c](gone-5.md) -->
            <!--
            [d](gone-6.md)
            -->
            > ```
            > [e](gone-7.md)
            > ```
            [real](gone-8.md)
            """)
        self.assertEqual(self.broken(), [("a.md", 18, "gone-8.md")])
        self.assertEqual(self.links()["links_checked"], 1)

    def test_urls_fragments_and_placeholders_are_out_of_scope(self):
        self.write("a.md", """
            [a](https://example.com/x.md) [b](http://example.com) [c](mailto:a@example.com) [d](tel:+123)
            [e](//cdn.example.com/x.js) [f](#top) [g](?tab=1) [h](ftp://example.com/x) [i](data:text/plain,x)
            [j]({{ site.baseurl }}/x.md) [k](${BASE}/x.md) [l](<url>) [m](<your-file>.md) [n]({% link x.md %})
            [o](vscode://file/x) [p](javascript:void(0)) [q]()
            [r]: https://example.com/ref
            """)
        self.assertEqual(self.links(), {"files_scanned": 6, "files_skipped": 0, "links_checked": 0, "lines_skipped": 0,
                                        "broken_count": 0, "broken": [], "truncated": False})

    def test_a_folder_counts_as_existing(self):
        os.makedirs(os.path.join(self.root, "empty"))
        self.write("a.md", "[a](notes) [b](notes/) [c](./notes/) [d](empty/) [e](nothing/) [f](empty)\n")
        self.assertEqual(self.broken(), [("a.md", 1, "nothing/")])

    def test_a_file_is_no_folder(self):
        self.write("a.md", "[a](a.md/) [b](notes/n0.md/) [c](notes/n0.md/x) [d](a.md)\n")
        self.assertEqual(self.broken(), [("a.md", 1, "a.md/"), ("a.md", 1, "notes/n0.md/"), ("a.md", 1, "notes/n0.md/x")])

    def test_a_target_without_extension_is_the_route_of_a_page(self):
        self.write("docs/guide.md", "x\n")
        self.write("docs/api.mdx", "x\n")
        self.write("docs/intro/index.md", "x\n")
        self.write("docs/faq/README.md", "x\n")
        self.write("docs/other.rst", "x\n")
        self.write("docs/page.md", """
            [a](guide) [b](./guide) [c](/docs/guide) [d](guide/) [e](guide#install) [f](api) [g](intro) [h](faq/)
            [i](../docs/guide?x=1) [j](nope) [k](other) [l](guide.html) [m](gui) [n](/guide) [o](api.md)
            """)
        self.assertEqual([b[2] for b in self.broken()], ["nope", "other", "guide.html", "gui", "/guide", "api.md"])
        self.assertEqual(self.links()["links_checked"], 15)

    def test_a_listed_file_behind_a_symlinked_folder_exists(self):
        self.write("docs/v2/guide.md", "x\n")
        os.symlink("v2", os.path.join(self.root, "docs", "latest"))
        os.symlink("docs/v2", os.path.join(self.root, "current"))
        self.write("a.md", "[a](docs/latest/guide.md) [b](current/guide.md) [c](docs/latest/) [d](current) "
                           "[e](docs/latest/gone.md) [f](current/../v2/guide.md) [g](docs/latest/Guide.md)\n")
        git(self.root, "init", "-q")
        self.assertEqual([b[2] for b in self.broken()], ["docs/latest/gone.md", "current/../v2/guide.md",
                                                         "docs/latest/Guide.md"])

    def test_mdx_and_markdown_files_are_read(self):
        self.write("a.mdx", "import X from './x'\n\n[a](gone-1.md) ![b](gone-2.png)\n")
        self.write("b.markdown", "[ref]: gone-3.md\n")
        self.write("c.MD", "[c](gone-4.md)\n")
        self.assertEqual(self.broken(), [("a.mdx", 3, "gone-1.md"), ("a.mdx", 3, "gone-2.png"),
                                         ("b.markdown", 1, "gone-3.md"), ("c.MD", 1, "gone-4.md")])

    def test_a_reference_definition_ends_its_line_or_has_a_title(self):
        self.write("a.md", """
            [note]: see below
            [todo]: fix this later, please
            [a]: gone-1.md
            [b]: gone-2.md "Title"
            [c]: gone-3.md 'Title'
            [d]: gone-4.md (Title)
            [e]: <gone 5.md>
            [f]: gone-6.md trailing words
            [g]: gone-7.md"no space before the title"
            """)
        self.assertEqual([b[2] for b in self.broken()], ["gone-1.md", "gone-2.md", "gone-3.md", "gone-4.md", "gone 5.md"])
        self.assertEqual(self.links()["links_checked"], 5)

    def test_brackets_after_a_word_are_no_link(self):
        self.write("a.md", """
            Call array[i](x) and fn_table[key](arg.md), then handlers[0](event.md).
            See [real](gone-1.md), ![image](gone-2.png), ([in brackets](gone-3.md)), *[emphasis](gone-4.md)*.
            A stray ](gone-5.md) and a second [link](gone-6.md)[twice](gone-7.md).
            """)
        self.assertEqual([b[2] for b in self.broken()], ["gone-1.md", "gone-2.png", "gone-3.md", "gone-4.md",
                                                         "gone-6.md", "gone-7.md"])

    def test_indented_code_is_not_read(self):
        self.write("a.md", "\n".join([
            "Intro:", "", "    [code](gone-1.md)", "    [code](gone-2.md)", "", "    [still code](gone-3.md)", "",
            "Text", "    [lazy continuation](gone-4.md)", "",
            "\t[tab code](gone-5.md)", "",
            "- item", "", "    [in the item](gone-6.md)", "", "  1. nested", "", "        [deep in the item](gone-7.md)", "",
            "After the list.", "", "    [code again](gone-8.md)", "",
            "   [three spaces](gone-9.md)", ""]))
        self.assertEqual([b[2] for b in self.broken()], ["gone-4.md", "gone-6.md", "gone-7.md", "gone-9.md"])

    def test_html_links_are_not_read(self):
        self.write("a.md", '<a href="gone-1.md">x</a> <img src="gone-2.png"> <a href="notes/n0.md">ok</a>\n')
        self.assertEqual((self.links()["links_checked"], self.links()["broken_count"]), (0, 0))

    def test_a_backslash_is_no_separator(self):
        self.write("a.md", "[a](notes\\n0.md) [b](notes/n0.md)\n")
        self.assertEqual(self.broken(), [("a.md", 1, "notes\\n0.md")])

    def test_a_utf_16_file_is_not_read_and_the_scan_is_not_complete(self):
        for name, data in (("u16.md", "[x](gone.md)\n".encode("utf-16")), ("u16be.md", b"\xfe\xff\x00[\x00x"),
                           ("bin.md", b"[a](gone.md)\n\x00\x01")):
            with open(os.path.join(self.root, name), "wb") as handle:
                handle.write(data)
        links = self.links()
        self.assertEqual((links["files_scanned"], links["files_skipped"], links["broken_count"], links["truncated"]),
                         (5, 3, 0, True))

    def test_a_utf_8_byte_order_mark_is_read(self):
        with open(os.path.join(self.root, "bom.md"), "wb") as handle:
            handle.write(b"\xef\xbb\xbf[x](gone.md)\n")
        self.assertEqual(self.broken(), [("bom.md", 1, "gone.md")])

    def test_a_target_of_too_many_parts_is_not_looked_up(self):
        deep = "/".join(["d"] * 70)
        self.write(deep + "/f.md", "x\n")
        os.makedirs(os.path.join(self.root, "empty", *["e"] * 70))
        self.write("a.md", "[listed](%s/f.md) [on disk](empty/%s)\n" % (deep, "/".join(["e"] * 70)))
        self.assertEqual([b[2][:8] for b in self.broken()], ["empty/e/"])

    def test_spelling_is_exact(self):
        self.write("a.md", "[a](Notes/n0.md) [b](notes/N0.md) [c](notes/n0.MD)\n")
        self.assertEqual(len(self.broken()), 3)

    def test_a_long_line_with_a_link_is_skipped_and_the_scan_is_not_complete(self):
        self.write("a.md", "[a](gone.md) " + "x" * 2000 + "\n[b](gone-too.md)\n")
        links = self.links()
        self.assertEqual(self.broken(), [("a.md", 2, "gone-too.md")])
        self.assertEqual((links["lines_skipped"], links["truncated"]), (1, True))
        self.write("a.md", "[ref]: " + "x" * 2000 + "\n   [ref2]: " + "y" * 2000 + "\n")
        self.assertEqual((self.links()["lines_skipped"], self.links()["truncated"]), (2, True))

    def test_a_long_line_without_a_link_changes_nothing(self):
        self.write("a.md", "x" * 3000 + "\n" + "words ]: more " + "y" * 3000 + "\n```\n[a](b) " + "z" * 3000 + "\n```\n"
                   "<!-- [a](b) " + "c" * 3000 + " -->\n[b](notes/n0.md)\n")
        self.assertEqual(self.links(), {"files_scanned": 6, "files_skipped": 0, "links_checked": 1, "lines_skipped": 0,
                                        "broken_count": 0, "broken": [], "truncated": False})

    def test_a_long_target_is_cut_in_the_list(self):
        self.write("a.md", "[a](%s.md)\n" % ("x" * 500))
        self.assertEqual([len(b["target"]) for b in self.links()["broken"]], [200])

    def test_control_characters_are_broken_and_not_looked_up(self):
        self.write("a.md", "[a](notes/n0.md%00) [b](notes%0A/n0.md)\n")
        self.assertEqual(len(self.broken()), 2)

    def test_rst_and_adoc_links_are_not_scanned(self):
        self.write("a.rst", "`x <gone.rst>`_ and [md](gone.md)\n")
        self.write("b.adoc", "link:gone.adoc[x] and [md](gone.md)\n")
        self.assertEqual((self.links()["files_scanned"], self.links()["broken_count"]), (5, 0))

    def test_a_target_in_a_skipped_folder_is_asked_of_the_disk(self):
        self.write("node_modules/pkg/README.md", "x\n")
        self.write("a.md", "[a](node_modules/pkg/README.md) [b](node_modules/pkg/GONE.md)\n")
        self.assertEqual(self.broken(), [("a.md", 1, "node_modules/pkg/GONE.md")])

    def test_the_order_is_by_path_then_line(self):
        self.write("b.md", "intro\n[x](gone.md)\n[y](gone.md)\n")
        self.write("a/z.md", "[x](gone.md)\n")
        self.assertEqual(self.broken(), [("a/z.md", 1, "gone.md"), ("b.md", 2, "gone.md"), ("b.md", 3, "gone.md")])


class DocLinksAndTheFence(DocsFixture):
    """Nothing outside the repository is read, listed or followed."""

    def setUp(self):
        super().setUp()
        self.top = self.root                                              # removed by Fixture's cleanup
        self.root = os.path.join(self.top, "repo")                        # one level down: "../x.md" is ours too
        self.outside = os.path.join(self.top, "outside")
        os.makedirs(self.root)
        os.makedirs(self.outside)
        self.documents()

    def test_a_link_that_climbs_out_is_broken_and_never_looked_up(self):
        with open(os.path.join(self.top, "x.md"), "w") as handle:
            handle.write("a real file outside the repository\n")
        up = os.path.relpath(self.outside, os.path.join(self.root, "notes"))
        with open(os.path.join(self.outside, "y.md"), "w") as handle:
            handle.write("x\n")
        self.write("notes/a.md", "[a](../../x.md) [b](../../../x) [c](/../x.md) [d](%s/y.md) [e](../a/../../x.md)\n" % up)
        touched = []
        real = {"listdir": os.listdir, "realpath": os.path.realpath, "exists": os.path.exists, "isdir": os.path.isdir}

        def spy(name):
            def call(path, *args, **kwargs):
                touched.append(str(path))
                return real[name](path, *args, **kwargs)
            return call

        detector = detect.Detector(self.root, 10)
        with mock.patch.object(detect.os, "listdir", spy("listdir")), \
                mock.patch.object(detect.os.path, "realpath", spy("realpath")), \
                mock.patch.object(detect.os.path, "exists", spy("exists")), \
                mock.patch.object(detect.os.path, "isdir", spy("isdir")):
            links = detector.doc_links(["notes/a.md"])
        self.assertEqual((links["links_checked"], links["broken_count"]), (5, 5))
        self.assertEqual(touched, [])

    def test_a_symlink_that_leaves_the_repository_is_not_followed(self):
        with open(os.path.join(self.outside, "secret.md"), "w") as handle:
            handle.write("x\n")
        os.symlink(self.outside, os.path.join(self.root, "out"))
        os.symlink(os.path.join(self.outside, "secret.md"), os.path.join(self.root, "notes", "link.md"))
        os.symlink("n0.md", os.path.join(self.root, "notes", "inside.md"))
        self.write("a.md", "[a](out/secret.md) [b](out/) [c](notes/link.md) [d](notes/inside.md)\n")
        listed = []
        real_listdir = os.listdir

        def listdir(path="."):
            listed.append(os.path.realpath(path))
            return real_listdir(path)

        with mock.patch.object(detect.os, "listdir", listdir):
            result = self.run_detect()
        self.assertEqual([b["target"] for b in result["doc_links"]["broken"]],
                         ["out/secret.md", "out/", "notes/link.md"])
        self.assertEqual(sorted(listed), sorted(set(listed)))                   # one listing per real folder
        self.assertFalse([p for p in listed if p == self.outside or p.startswith(self.outside + os.sep)], listed)

    def test_an_ignored_file_is_no_file_of_the_repository(self):
        self.write(".gitignore", "build-notes.md\nscratch/\n")
        self.write("build-notes.md", "x\n")
        self.write("scratch/a.md", "x\n")
        self.write("a.md", "[a](build-notes.md) [b](scratch/) [c](scratch/a.md)\n")
        git(self.root, "init", "-q")
        self.assertEqual(self.broken(), [("a.md", 1, "build-notes.md"), ("a.md", 1, "scratch/a.md")])

    def test_a_subfolder_of_a_git_repository(self):
        self.write("handbook/a.md", "[up](../README.md) [root](/README.md) [here](/handbook/b.md) [gone](/b.md) "
                                    "[out](../../x.md) [own root](..) [sibling](../notes/n0.md)\n")
        self.write("handbook/b.md", "x\n")
        for number in range(4):
            self.write("handbook/c%d.md" % number, "x\n")
        self.write("README.md", "x\n")
        git(self.root, "init", "-q")
        top = self.root
        self.root = os.path.join(top, "handbook")
        self.assertEqual(self.broken(), [("a.md", 1, "/b.md"), ("a.md", 1, "../../x.md")])


class DocLinkCaps(DocsFixture):
    def test_the_file_cap(self):
        self.documents(6)
        with mock.patch.object(detect, "DOC_LINK_FILES", 4):
            links = self.links()
        self.assertEqual((links["files_scanned"], links["truncated"]), (4, True))
        with mock.patch.object(detect, "DOC_LINK_FILES", 6):
            links = self.links()
        self.assertEqual((links["files_scanned"], links["truncated"]), (6, False))

    def test_the_size_cap_of_one_file_drops_the_cut_line(self):
        self.documents()
        self.write("a.md", "[a](gone-1.md)\n[b](gone-2.md)\n[c](gone-3.md)\n")
        with mock.patch.object(detect, "DOC_LINK_FILE_BYTES", 35):
            links = self.links()
        self.assertEqual(([b["target"] for b in links["broken"]], links["truncated"]), (["gone-1.md", "gone-2.md"], True))

    def test_the_cap_on_all_bytes(self):
        self.documents()                                                  # five files of 9 bytes
        with mock.patch.object(detect, "DOC_LINK_BYTES", 20):
            links = self.links()
        self.assertEqual((links["files_scanned"], links["truncated"]), (3, True))

    def test_the_link_cap(self):
        self.documents()
        self.write("a.md", "[a](gone.md)\n" * 10)
        with mock.patch.object(detect, "DOC_LINK_MAX", 4):
            links = self.links()
        self.assertEqual((links["links_checked"], links["broken_count"], links["truncated"]), (4, 4, True))

    def test_the_list_cap_keeps_counting(self):
        self.documents()
        self.write("a.md", "".join("[a](gone-%d.md)\n" % n for n in range(60)))
        links = self.links()
        self.assertEqual((links["broken_count"], len(links["broken"]), links["truncated"]), (60, 50, True))
        self.write("a.md", "".join("[a](gone-%d.md)\n" % n for n in range(50)))
        links = self.links()
        self.assertEqual((links["broken_count"], len(links["broken"]), links["truncated"]), (50, 50, False))


class LinkParser(unittest.TestCase):
    def test_targets_of_one_line(self):
        targets = detect.markdown_link_targets
        self.assertEqual(targets("[a](b.md) and ![i](c.png \"t\") and [d](<e f.md> 't')"), ["b.md", "c.png", "e f.md"])
        self.assertEqual(targets("[a]( b.md ) [c](\td.md)"), ["b.md", "d.md"])
        self.assertEqual(targets("[id]: x.md"), ["x.md"])
        self.assertEqual(targets("   [id]: <x y.md>"), ["x y.md"])
        self.assertEqual(targets("    [id]: x.md"), [])                       # four spaces: code
        self.assertEqual(targets("[^1]: x.md"), [])
        self.assertEqual(targets("- [id]: x.md"), [])
        self.assertEqual(targets("[a] b [c]: x.md"), [])
        self.assertEqual(targets("[a](<b"), [])
        self.assertEqual(targets("[a](<b>c) [d](<e>) [f](<g/h>)"), ["g/h"])
        self.assertEqual(targets("no links ]( "), [])
        self.assertEqual(targets("[a](b(c)d.md) [e](f).md)"), ["b(c)d.md", "f"])
        self.assertEqual(targets("[a](b c.md) [d](e.md \"t\") [f](g.md 't') [h](i.md (t)) [j](k.md x)"),
                         ["e.md", "g.md", "i.md"])
        self.assertEqual(targets("[a](b.md"), [])
        self.assertEqual(targets("x[a](b.md) _[c](d.md) 9[e](f.md) é[g](h.md) ![i](j.md) x![k](l.md) )[m](n.md)"),
                         ["h.md", "j.md", "n.md"])
        self.assertEqual(targets("[![badge](a.png)](b.md) [[c]](d.md) [e [f] g](h.md)"), ["a.png", "b.md", "d.md", "h.md"])
        self.assertEqual(targets("[note]: see below"), [])
        self.assertEqual(targets("[id]: x.md \"T\""), ["x.md"])

    def test_indented_code_lines(self):
        lines = detect.indented_code_lines
        self.assertEqual(lines(["    a", "", "b", "    c", "", "    d", "\te", "f"]), {1, 6, 7})
        self.assertEqual(lines(["- a", "", "    b", "", "c", "", "    d"]), {7})
        self.assertEqual(lines(["1. a", "", "    b", "2) c", "", "        d", "", "  e", "", "    f"]), set())
        self.assertEqual(lines(["12345678901. a", "", "    b"]), {3})
        self.assertEqual(lines([]), set())

    def test_link_path(self):
        path = detect.link_path
        self.assertEqual([path(t) for t in ("a.md", "a%20b.md#x", "/a/b.md?c", "./a", "a:b/c.md", "docs/a:b.md")],
                         ["a.md", "a b.md", "/a/b.md", "./a", None, "docs/a:b.md"])
        self.assertEqual([path(t) for t in ("#x", "?x", "//h/p", "HTTP://x", "mailto:x", "{{x}}", "a/${b}", "<x>",
                                            "{%", "c:\\x")], [None] * 10)


# --------------------------------------------------------------------------
# score.py: the documents profile
# --------------------------------------------------------------------------

CLEAN = {"files_scanned": 12, "files_skipped": 0, "links_checked": 40, "lines_skipped": 0, "broken_count": 0,
         "broken": [], "truncated": False}


def broken_links(count=2):
    entries = [{"path": "docs/a.md", "line": n + 1, "target": "gone-%d.md" % n} for n in range(min(count, 50))]
    return dict(CLEAN, broken_count=count, broken=entries, truncated=count > 50)


def docs_sub(path=".", cats=None, **extra):
    return sub(path, langs=(), cats=cats, loc=0, test_files=0, direct=0, **extra)


def docs_det(rows=(), cats=None, files=12, links=CLEAN, subs=None, **top):
    top.setdefault("documents", {"files": files, "code_lines": 0, "profile": files >= 5,
                                 "why_not": [] if files >= 5 else ["%d document files, under 5" % files]})
    top.setdefault("doc_links", links)
    return det(subs or [docs_sub(cats=cats)], rows=rows, **top)


def lint_ci(tool="markdownlint", **kw):
    return ci_row(tool, kw.pop("category", "lint"), kw.pop("language", MD), **kw)


def link_ci(tool="lychee", **kw):
    return ci_row(tool, "static", MD, **kw)


def rules(result):
    return {(r["id"], r["subproject"]): r["rule"] for r in result["dimensions"]}


class Profile(unittest.TestCase):
    def test_a_documents_repository(self):
        result = run(docs_det(), hot(authors=1))
        self.assertEqual(result["profile"]["kind"], "documents")
        self.assertEqual(result["profile"]["facts"]["kind"][:3], [
            "detect.json#/documents/profile = true", "detect.json#/documents/files = 12",
            "detect.json#/documents/code_lines = 0"])

    def test_four_documents_keep_the_rules_of_today(self):
        result = run(docs_det(files=4))
        self.assertEqual(result["profile"]["kind"], "scripts")
        self.assertEqual(rules(result), {
            ("lint", "."): "lint.na", ("types", "."): "types.na", ("static", "."): "static.0",
            ("secrets", "."): "secrets.unknown", ("tests", "."): "tests.0", ("coverage", "."): "coverage.na",
            ("ci", "."): "ci.1", ("ci_speed", "."): "ci_speed.unknown", ("setup", "."): "setup.0", ("docs", "."): "docs.2", ("agents", "."): "agents.na",
            ("deps", "."): "deps.0", ("arch", "."): "arch.na", ("deadcode", "."): "deadcode.na",
            ("testdepth", "."): "testdepth.na", ("evals", "."): "evals.na"})
        self.assertEqual(dim(result, "agents")["summary"],
                         "No code in supported languages: a documents repository needs no tech stack or decisions pointer.")
        self.assertEqual(run(docs_det(files=5))["profile"]["kind"], "documents")

    def test_no_documents_fact_keeps_the_rules_of_today(self):
        result = run(det([docs_sub()]))                                       # a detect.json of an older detect.py
        self.assertEqual((result["profile"]["kind"], dim(result, "tests")["rule"]), ("scripts", "tests.0"))

    def test_detect_decides_and_score_does_not_count_again(self):
        big = sub("app", langs=("python",), loc=5000, test_files=3, direct=4)
        yes = {"files": 5, "code_lines": 0, "profile": True, "why_not": []}
        no = {"files": 40, "code_lines": 0, "profile": False, "why_not": ["go.mod is the manifest of a compiled language"]}
        self.assertEqual(run(docs_det(subs=[docs_sub(), big], documents=yes))["profile"]["kind"], "documents")
        result = run(docs_det(documents=no))
        self.assertEqual((result["profile"]["kind"], dim(result, "tests")["rule"]), ("scripts", "tests.0"))
        self.assertFalse(hasattr(score, "DOCUMENTS_MIN_FILES"))

    def test_only_a_true_profile_is_a_documents_repository(self):
        for value in ("many", None, [1], {"files": 12}, {"files": 12, "profile": "true"}, {"profile": 1},
                      {"files": 12, "code_lines": 0, "profile": None}):
            self.assertEqual(run(docs_det(documents=value))["profile"]["kind"], "scripts", value)
        result = run(docs_det(documents={"profile": True}))
        self.assertEqual((result["profile"]["kind"], result["profile"]["facts"]["kind"][1]),
                         ("documents", "detect.json#/documents/files = None"))


class NotApplicable(unittest.TestCase):
    def test_rows_without_a_manifest(self):
        result = run(docs_det(), hot(authors=1))
        for dimension in ("types", "tests", "coverage", "arch", "agents"):
            item = dim(result, dimension)
            self.assertEqual((item["status"], item["level"], item["rule"], item["summary"], item["facts"]),
                             ("not_applicable", None, dimension + ".na", "Documents repository.", []))
        for dimension in ("setup", "deps", "docs"):
            item = dim(result, dimension)
            self.assertEqual((item["status"], item["level"], item["rule"], item["summary"]),
                             ("not_applicable", None, dimension + ".na", "Documents repository without a manifest."))
        self.assertEqual({g["dimension"] for g in result["gaps"]}, {"lint", "static", "ci"})
        self.assertEqual(result["not_applicable"], [])

    def test_no_gap_asks_for_tests_types_coverage_architecture_or_a_stack(self):
        helper = sub("tools", langs=("python", "typescript"), loc=100, test_files=0, direct=0)
        hotspots = hot([hfile("tools/export.py"), hfile("tools/build.ts", language="typescript")])
        result = run(docs_det(subs=[docs_sub(), helper], links=broken_links()), hotspots)
        self.assertEqual(result["profile"]["kind"], "documents")
        self.assertEqual({(r["id"], r["subproject"]): r["rule"] for r in result["dimensions"]
                          if r["id"] in ("types", "tests", "coverage", "arch")},
                         {(d, s): d + ".na" for d in ("types", "tests", "coverage", "arch") for s in (".", "tools")})
        self.assertEqual([r["subproject"] for r in result["dimensions"] if r["id"] == "lint"], ["."])
        for gap in result["gaps"]:
            self.assertNotIn(gap["dimension"], ("tests", "types", "coverage", "arch", "agents", "hotspots"), gap["id"])
            self.assertNotRegex(gap["what"].lower(), r"\btests?\b|type check|coverage|tech stack", gap["id"])
        self.assertEqual([h["path"] for h in result["hotspots"]], ["tools/export.py", "tools/build.ts"])

    def test_a_hotspot_gap_about_authors_stays(self):
        helper = sub("tools", langs=("python",), loc=100, test_files=0, direct=0)
        result = run(docs_det(subs=[docs_sub(), helper]), hot([hfile("tools/export.py", share=0.95)], authors=3))
        self.assertEqual([g["id"] for g in result["gaps"] if g["dimension"] == "hotspots"],
                         ["hotspots:tools:single-author:tools/export.py"])

    def test_a_manifest_keeps_setup_deps_and_docs(self):
        site = docs_sub("website", manifests=[{"file": "website/package.json", "parse_error": None}],
                        dependencies={"direct": 5, "dev": 0, "files": []})
        result = run(docs_det(subs=[site]))
        self.assertEqual(result["profile"]["kind"], "documents")
        found = rules(result)
        self.assertEqual((found[("setup", "website")], found[("docs", ".")], found[("deps", ".")]),
                         ("setup.0", "docs.2", "deps.0"))
        self.assertEqual(dim(result, "setup", "website")["summary"], "No lockfile, toolchain pin or task entry.")
        self.assertEqual((found[("tests", "website")], found[("agents", ".")]), ("tests.na", "agents.na"))

    def test_a_requirements_file_is_a_manifest(self):
        setup = dict(det()["setup"], requirements_files=["requirements.txt"])
        found = rules(run(docs_det(setup=setup)))
        self.assertEqual((found[("setup", ".")], found[("docs", ".")], found[("deps", ".")]),
                         ("setup.0", "docs.2", "deps.0"))

    def test_a_manifest_beyond_the_cap_counts(self):
        more = [{"path": "site", "manifest": "site/package.json", "languages": [], "loc": 0}]
        self.assertEqual(rules(run(docs_det(more_subprojects=more)))[("docs", ".")], "docs.2")

    def test_no_readme_is_still_docs_0(self):
        docs = dict(det()["docs"], readme=None)
        result = run(docs_det(docs=docs))
        self.assertEqual((dim(result, "docs")["rule"], dim(result, "docs")["level"]), ("docs.0", 0))
        self.assertEqual([g["what"] for g in result["gaps"] if g["id"] == "docs:.:docs.0:documents"],
                         ["Add a README that says what the documents are and where to start"])

    def test_a_readme_without_commands_is_no_gap(self):
        docs = dict(det()["docs"], install={"found": False}, run={"found": False}, test={"found": False},
                    commands=[{"line": 3, "command": "make build", "kind": "build", "check": "missing", "why": "no Makefile"}])
        result = run(docs_det(docs=docs))
        self.assertEqual(dim(result, "docs")["rule"], "docs.na")
        self.assertFalse([g for g in result["gaps"] if g["dimension"] == "docs"])


class DocumentsLint(unittest.TestCase):
    def lint(self, **kw):
        t1 = kw.pop("t1", None)
        result = run(docs_det(**kw), t1=t1)
        return result, dim(result, "lint")

    def gaps(self, result):
        return [(g["id"], g["what"], g["effort"]) for g in result["gaps"] if g["dimension"] == "lint"]

    def test_level_0(self):
        result, row = self.lint()
        self.assertEqual((row["level"], row["rule"], row["summary"], row["facts"]),
                         (0, "lint.0", "No Markdown or prose linter.", []))
        self.assertEqual(self.gaps(result), [("lint:.:lint.0:markdown", "Add a Markdown linter (markdownlint-cli2) and run it in CI",
                                              "add")])

    def test_level_1_by_config_hook_or_a_run_that_does_not_block(self):
        cases = [
            dict(cats={"lint": [cfg_row("markdownlint", "lint", ".markdownlint.json")]}),
            dict(cats={"lint": [cfg_row("typos", "lint", "typos.toml")]}),
            dict(cats={"format": [cfg_row("prettier", "format", ".prettierrc")]}),
            dict(cats={"format": [cfg_row("mdformat", "format", ".mdformat.toml")]}),
            dict(precommit={"tools": [cfg_row("markdownlint", "lint", ".pre-commit-config.yaml", how="precommit",
                                              language=MD)]}),
            dict(rows=[lint_ci(nb=True)]),
            dict(rows=[lint_ci(pr=False)]),
            dict(rows=[lint_ci("remark-lint", nb=True)]),
            dict(rows=[lint_ci("mdformat", category="format", writes=True)]),
            dict(rows=[lint_ci("prettier", category="format", language="typescript", writes=True)]),
        ]
        for case in cases:
            result, row = self.lint(**case)
            self.assertEqual((row["level"], row["rule"], row["summary"]),
                             (1, "lint.1", "Markdown or prose linter configured, not blocking in CI."), case)
            self.assertEqual(self.gaps(result), [("lint:.:lint.1:markdown", "Run the Markdown linter as a blocking CI step",
                                                  "enforce")], case)
        self.assertEqual(row["facts"], [".github/workflows/ci.yml:10 (prettier)"])

    def test_level_2_by_a_blocking_row(self):
        for rows in ([lint_ci()], [lint_ci(pr="push-default")], [lint_ci("vale")], [lint_ci("codespell")],
                     [lint_ci("mdformat", category="format")],
                     [lint_ci("prettier", category="format", language="typescript")]):
            result, row = self.lint(rows=rows)
            self.assertEqual((row["level"], row["rule"], row["summary"], row["needs"]),
                             (2, "lint.2", "Markdown or prose linter blocks in CI.", "tier 1 lint count"), rows)
            self.assertEqual(self.gaps(result), [("lint:.:lint.2:markdown", "Run the tier 1 lint count and fix its errors",
                                                  "add")])

    def test_level_2_with_errors_and_level_3_with_none(self):
        result, row = self.lint(rows=[lint_ci()], t1={"counts": {"lint:.": {"errors": 7}}})
        self.assertEqual((row["level"], row["summary"]), (2, "Markdown or prose linter blocks in CI, but 7 errors remain."))
        self.assertEqual(self.gaps(result), [("lint:.:lint.2:markdown", "Fix the 7 lint errors", "add")])
        result, row = self.lint(rows=[lint_ci()], t1={"counts": {"lint:.": {"errors": 0}}})
        self.assertEqual((row["level"], row["rule"], row["summary"], row["needs"]),
                         (3, "lint.3", "Markdown or prose linter blocks in CI; zero errors.", None))
        self.assertEqual(self.gaps(result), [])

    def test_a_linter_of_code_is_no_markdown_linter(self):
        rows = [ci_row("eslint", "lint", "typescript"), ci_row("ruff", "lint", "python"),
                ci_row("black", "format", "python"), ci_row("semgrep", "static", "shared")]
        cats = {"lint": [cfg_row("eslint", "lint"), cfg_row("ruff", "lint")], "format": [cfg_row("black", "format")]}
        result, row = self.lint(rows=rows, cats=cats)
        self.assertEqual((row["level"], row["rule"]), (0, "lint.0"))
        self.assertEqual(dim(result, "static")["rule"], "static.0")

    def test_one_row_for_the_repository_and_rows_are_not_doubled(self):
        shared_row = cfg_row("markdownlint", "lint", ".markdownlint.json")
        subs = [docs_sub(cats={"lint": [dict(shared_row)]}),
                docs_sub("website", cats={"lint": [dict(shared_row, inherited_from=".")]})]
        result = run(docs_det(subs=subs))
        self.assertEqual([(r["subproject"], r["facts"]) for r in result["dimensions"] if r["id"] == "lint"],
                         [(".", [".markdownlint.json:1 (markdownlint)"])])


class DocumentsStatic(unittest.TestCase):
    def static(self, **kw):
        result = run(docs_det(**kw))
        return result, dim(result, "static")

    def gaps(self, result):
        return [(g["id"], g["what"], g["effort"]) for g in result["gaps"] if g["dimension"] == "static"]

    ADD = ("static:.:static.0:links", "Add a check of in-repository links (lychee --offline) to pull request CI", "add")
    ENFORCE = ("static:.:static.1:links", "Run the link check as a blocking CI step", "enforce")

    def test_level_0(self):
        result, row = self.static()
        self.assertEqual((row["level"], row["rule"], row["summary"]), (0, "static.0", "No link checker."))
        self.assertEqual(row["facts"], ["detect.json#/doc_links/broken_count = 0"])
        self.assertEqual(self.gaps(result), [self.ADD])

    def test_level_1(self):
        cases = [dict(cats={"static": [cfg_row("lychee", "static", "lychee.toml")]}),
                 dict(cats={"static": [cfg_row("mkdocs-strict", "static", "mkdocs.yml", 2)]}),
                 dict(precommit={"tools": [cfg_row("lychee", "static", ".pre-commit-config.yaml", how="precommit",
                                                   language=MD)]}),
                 dict(rows=[link_ci(nb=True)]), dict(rows=[link_ci("markdown-link-check", pr=False)])]
        for case in cases:
            result, row = self.static(**case)
            self.assertEqual((row["level"], row["rule"], row["summary"]),
                             (1, "static.1", "Link checker configured, not blocking in CI."), case)
            self.assertEqual(self.gaps(result), [self.ENFORCE], case)

    def test_level_3_needs_a_blocking_row_and_a_clean_scan(self):
        for tool in ("lychee", "markdown-link-check", "remark-validate-links", "linkinator", "linkcheckmd", "htmltest",
                     "muffet", "sphinx-build", "mkdocs-strict"):
            result, row = self.static(rows=[link_ci(tool)])
            self.assertEqual((row["level"], row["rule"], row["summary"], row["needs"]),
                             (3, "static.3", "Link checker blocks in CI; no broken in-repository links.", None), tool)
            self.assertEqual(self.gaps(result), [])
        self.assertEqual(row["facts"], [".github/workflows/ci.yml:10 (mkdocs-strict)",
                                        "detect.json#/doc_links/broken_count = 0"])

    def test_level_2_with_broken_links(self):
        result, row = self.static(rows=[link_ci()], links=broken_links(2))
        self.assertEqual((row["level"], row["rule"], row["summary"], row["needs"]),
                         (2, "static.2", "Link checker blocks in CI; 2 broken in-repository links.", None))
        self.assertEqual(self.gaps(result), [("static:.:broken-links", "Fix the 2 broken in-repository links", "enforce")])

    def test_level_2_when_the_scan_is_not_complete(self):
        cut = dict(CLEAN, truncated=True)
        result, row = self.static(rows=[link_ci()], links=cut)
        self.assertEqual((row["level"], row["rule"], row["summary"]), (2, "static.2", "Link checker blocks in CI."))
        self.assertEqual(row["needs"], "a complete in-repository link scan (detect.json doc_links: truncated)")
        self.assertEqual(self.gaps(result), [])
        for links in (None, dict(CLEAN, files_scanned=0), "yes", {"broken_count": 0}):
            result, row = self.static(rows=[link_ci()], links=links)
            self.assertEqual((row["level"], row["rule"]), (2, "static.2"), links)
            self.assertEqual(row["needs"], "a complete in-repository link scan (detect.json doc_links: no file scanned)")
            self.assertEqual(self.gaps(result), [])
            self.assertEqual(row["facts"], [".github/workflows/ci.yml:10 (lychee)"])

    def test_the_broken_links_gap_without_a_tool(self):
        result, row = self.static(links=broken_links(3))
        self.assertEqual((row["level"], row["rule"], row["summary"]),
                         (0, "static.0", "No link checker; 3 broken in-repository links."))
        self.assertEqual(self.gaps(result), [("static:.:broken-links", "Fix the 3 broken in-repository links", "enforce"),
                                             self.ADD])
        gap = [g for g in result["gaps"] if g["id"] == "static:.:broken-links"][0]
        self.assertEqual(gap["facts"], ["docs/a.md:1 (gone-0.md does not exist)", "docs/a.md:2 (gone-1.md does not exist)",
                                        "docs/a.md:3 (gone-2.md does not exist)"])
        self.assertEqual((gap["priority"], gap["rule"]), (4.5, "broken-links"))
        self.assertEqual([g["priority"] for g in result["gaps"] if g["id"] == "static:.:static.0:links"], [3.0])

    def test_the_broken_links_gap_with_a_tool_that_does_not_block(self):
        result, row = self.static(cats={"static": [cfg_row("lychee", "static", "lychee.toml")]}, links=broken_links(1))
        self.assertEqual((row["level"], row["summary"]), (1, "Link checker not blocking in CI; 1 broken in-repository link."))
        self.assertEqual(self.gaps(result), [("static:.:broken-links", "Fix the 1 broken in-repository link", "enforce"),
                                             self.ENFORCE])

    def test_the_gap_lists_five_and_its_id_has_no_count(self):
        ids = set()
        for count in (1, 7, 80):
            result, _row = self.static(links=broken_links(count))
            gap = [g for g in result["gaps"] if g["rule"] == "broken-links"][0]
            ids.add(gap["id"])
            self.assertEqual(len(gap["facts"]), min(count, 5))
            self.assertIn(str(count), gap["what"])
        self.assertEqual(ids, {"static:.:broken-links"})

    def test_no_gap_when_nothing_was_scanned(self):
        for links in (None, dict(broken_links(4), files_scanned=0), {"broken_count": 4}):
            result, row = self.static(links=links)
            self.assertEqual((row["summary"], row["facts"]), ("No link checker.", []), links)
            self.assertEqual(self.gaps(result), [self.ADD])

    def test_remark_validate_links_rides_on_remark(self):
        rider = cfg_row("remark-validate-links", "static", ".remarkrc.json", rides_on="remark-lint")
        result, row = self.static(cats={"static": [rider]}, rows=[lint_ci("remark-lint")])
        self.assertEqual((row["level"], row["rule"]), (3, "static.3"))
        result, row = self.static(cats={"static": [rider]}, rows=[lint_ci("remark-lint", nb=True)])
        self.assertEqual((row["level"], row["rule"]), (1, "static.1"))
        result, row = self.static(cats={"static": [rider]}, rows=[lint_ci("markdownlint")])
        self.assertEqual((row["level"], row["rule"]), (1, "static.1"))
        result, row = self.static(rows=[lint_ci("remark-lint")])                 # remark alone checks no links
        self.assertEqual((row["level"], row["rule"]), (0, "static.0"))

    def test_security_analysis_is_no_link_checker_and_a_link_checker_no_security_tool(self):
        result, row = self.static(rows=[ci_row("semgrep", "static", "shared"), ci_row("bandit", "static", "python")],
                                  shared=[cfg_row("semgrep", "static", ".semgrep.yml")])
        self.assertEqual((row["level"], row["rule"]), (0, "static.0"))
        self.assertEqual([e["tools"] for e in result["security_freshness"] if e["dimension"] == "static"],
                         [["bandit", "semgrep"]])
        result, row = self.static(rows=[link_ci()], cats={"static": [cfg_row("lychee", "static", "lychee.toml")]})
        self.assertEqual(result["security_freshness"], [])

    def test_hostile_broken_entries(self):
        links = dict(broken_links(3), broken=["x", None, {"path": 5}, {"path": "a.md", "line": 2, "target": "b.md"}])
        result, _row = self.static(links=links)
        gap = [g for g in result["gaps"] if g["rule"] == "broken-links"][0]
        self.assertEqual(gap["facts"], ["5:None (None does not exist)", "a.md:2 (b.md does not exist)"])

    def test_a_target_goes_into_a_fact_plain_or_quoted_and_cut(self):
        entries = [{"path": "docs/a b.md", "line": 3, "target": "../x/y-z_1.md#top?q=1&r=%20"},
                   {"path": "a.md", "line": 4, "target": "x`|y.md"},
                   {"path": "a.md", "line": 5, "target": "<b>[c](d)</b>\n# Heading"},
                   {"path": "a|b.md", "line": "7`", "target": "\u8bbe\u8ba1.md"},
                   {"path": "a.md", "line": 9, "target": "d/" * 60}]
        result, _row = self.static(links=dict(broken_links(5), broken=entries))
        gap = [g for g in result["gaps"] if g["rule"] == "broken-links"][0]
        self.assertEqual(gap["facts"], [
            "docs/a b.md:3 (../x/y-z_1.md#top?q=1&r=%20 does not exist)",
            'a.md:4 ("x`|y.md" does not exist)',
            'a.md:5 ("<b>[c](d)</b>\\n# Heading" does not exist)',
            '"a|b.md":"7`" (\u8bbe\u8ba1.md does not exist)',
            "a.md:9 (%s... does not exist)" % ("d/" * 40)])
        for fact in gap["facts"]:
            self.assertNotIn("\n", fact)


class DocumentsCI(unittest.TestCase):
    BOTH = [lint_ci(), link_ci()]

    def ci(self, **kw):
        ghfacts = kw.pop("gh", None)
        hotspots = kw.pop("hot", None)
        result = run(docs_det(**kw), hotspots, ghfacts)
        row = dim(result, "ci")
        return (row["level"], row["rule"], row["summary"]), [(g["id"], g["what"]) for g in result["gaps"]
                                                                if g["dimension"] == "ci"], row

    def test_no_ci_and_no_pull_request_trigger_are_as_for_code(self):
        self.assertEqual(self.ci(ci=False)[:2], ((0, "ci.0", "No CI configuration."),
                                                 [("ci:.:ci.0", "Add CI that runs on pull requests")]))
        self.assertEqual(self.ci(pr=False)[:2], ((1, "ci.1", "CI exists; nothing runs on pull requests."),
                                                 [("ci:.:ci.1", "Trigger CI on pull requests")]))

    def test_the_markdown_lint_stands_where_the_tests_do(self):
        for rows in ([], [link_ci()], [lint_ci(nb=True), link_ci()]):
            self.assertEqual(self.ci(rows=rows)[:2], (
                (1, "ci.1", "CI runs on pull requests; the Markdown lint does not run there."),
                [("ci:.:ci.1:markdown-lint", "Run the Markdown lint on pull requests")]), rows)

    def test_the_link_check_stands_where_lint_does(self):
        for rows in ([lint_ci()], [lint_ci(), link_ci(nb=True)]):
            self.assertEqual(self.ci(rows=rows)[:2], (
                (2, "ci.2", "Pull requests run the Markdown lint; links are not checked."),
                [("ci:.:ci.2:links", "Run the link check on pull requests")]), rows)

    def test_required_checks(self):
        state, gaps, row = self.ci(rows=self.BOTH)
        self.assertEqual(state, (2, "ci.2", "Lint and link checks run on pull requests; required checks unknown."))
        self.assertEqual((gaps, row["needs"]), ([], "branch protection (ghfacts; needs admin access)"))
        state, gaps, row = self.ci(rows=self.BOTH, gh=gh())
        self.assertEqual(state, (2, "ci.2", "Lint and link checks run on pull requests; no required checks."))
        self.assertEqual(gaps, [("ci:.:ci.2", "Require the CI checks on the default branch")])
        protected = gh(branch_protection={"state": "protected", "required_status_checks": ["docs"]})
        state, gaps, row = self.ci(rows=self.BOTH, gh=protected)
        self.assertEqual(state, (3, "ci.3a", "Pull requests run lint and link checks; checks are required."))
        self.assertEqual(gaps, [])

    def test_a_solo_repository_with_a_green_main(self):
        state, gaps, row = self.ci(rows=self.BOTH, gh=gh(), hot=hot(authors=1))
        self.assertEqual(state, (3, "ci.3s", "Solo repository; lint and link checks run, main passes."))

    def test_broken_links_do_not_lower_ci(self):
        state, _gaps, _row = self.ci(rows=self.BOTH, gh=gh(), links=broken_links(2))
        self.assertEqual(state[:2], (2, "ci.2"))
        self.assertIn("Lint and link checks", state[2])


class ProfileChange(unittest.TestCase):
    """The first run after the profile became documents (or stopped being it): nothing compares."""

    def code_score(self):
        return run(det([sub(test_files=0)]))                      # kind scripts: tests.0, lint.0, ci.1 ...

    def test_rows_are_new_and_no_gap_is_closed(self):
        old = self.code_score()
        new = run(docs_det(rows=[lint_ci()]), previous=old, compared_with="score-old.json")
        changes = new["changes"]
        self.assertEqual(changes["profile_changed"], {"before": old["profile"]["kind"], "after": "documents"})
        self.assertEqual({c["change"] for c in changes["dimensions"]}, {"new"})
        self.assertEqual({c["before"] for c in changes["dimensions"]}, {None})
        self.assertEqual((changes["gaps"]["closed"], changes["gaps"]["still_open"]), ([], []))
        self.assertEqual(changes["gaps"]["new"], sorted(g["id"] for g in new["gaps"]))
        self.assertTrue(set(gap_ids(old)) - set(gap_ids(new)))                 # they would have been listed as closed
        back = run(det([sub(test_files=0)]), previous=new, compared_with="score-new.json")
        self.assertEqual(back["changes"]["profile_changed"], {"before": "documents", "after": old["profile"]["kind"]})
        self.assertEqual(back["changes"]["gaps"]["closed"], [])

    def test_the_same_profile_compares_as_before(self):
        old = run(docs_det())
        new = run(docs_det(rows=[lint_ci()]), previous=old, compared_with="score-old.json")
        self.assertNotIn("profile_changed", new["changes"])
        self.assertEqual([c for c in new["changes"]["dimensions"] if c["id"] == "lint"],
                         [{"id": "lint", "subproject": ".", "change": "up", "before": 0, "after": 2}])
        self.assertEqual([g["id"] for g in new["changes"]["gaps"]["closed"]],
                         ["ci:.:ci.1:markdown-lint", "lint:.:lint.0:markdown"])

    def test_two_code_profiles_and_a_score_without_a_profile_compare_as_before(self):
        old = self.code_score()
        for previous in (dict(old, profile=dict(old["profile"], kind="application")),
                         {k: v for k, v in old.items() if k != "profile"}, dict(old, profile="scripts")):
            new = run(det([sub(test_files=0)]), previous=previous)
            self.assertNotIn("profile_changed", new["changes"])
            self.assertEqual({c["change"] for c in new["changes"]["dimensions"]}, {"same"})

    def test_a_gap_decision_of_the_other_profile_does_not_carry_over(self):
        code_ids = set(gap_ids(self.code_score()))
        for case in (docs_det(), docs_det(rows=[lint_ci()]), docs_det(rows=[lint_ci(nb=True), link_ci(nb=True)]),
                     docs_det(rows=[lint_ci(), link_ci()]), docs_det(docs=dict(det()["docs"], readme=None))):
            shared = set(gap_ids(run(case))) & code_ids
            self.assertLessEqual(shared, {"ci:.:ci.2"}, shared)                 # "require the checks": the same advice

    def test_the_report_says_so(self):
        old = self.code_score()
        new = run(docs_det(rows=[lint_ci()]), hot(authors=1), previous=old, compared_with="findings-2026-11-01.json")
        findings = sample_findings(0)
        findings["recommendations"] = [rec(gap["id"]) for gap in new["gaps"]]
        text = render.render(findings, new)
        self.assertIn("## Since last run\n\n- The profile changed from %s to documents: the rows are new and the gaps "
                      "are not compared.\n\n## Scorecard" % old["profile"]["kind"], text)
        self.assertNotIn("Closed gaps", text)
        self.assertNotIn("Level changes", text)
        self.assertIn("| Tests | n/a | Documents repository. | new |", text)
        self.assertNotIn("↓", text)
        self.assertNotIn("Since last run:", render.summary(findings, new))


class CodeRepositoryIgnoresTheFacts(unittest.TestCase):
    """In a code repository the rows of the documents tools and doc_links change nothing."""

    def test_documents_tools_and_broken_links_change_no_row_and_no_gap(self):
        code_rows = [ci_row("ruff", "lint", "python"), ci_row("pytest", "tests", "python"),
                     ci_row("semgrep", "static", "shared", nb=True)]
        cats = {"lint": [cfg_row("ruff", "lint")], "static": [cfg_row("bandit", "static", "pyproject.toml", 9)]}
        plain = run(det([sub(cats=cats)], rows=code_rows, shared=[cfg_row("gitleaks", "secrets", ".gitleaks.toml")]),
                    hot([hfile("app/main.py")]), gh())
        doc_cats = {"lint": cats["lint"] + [cfg_row("markdownlint", "lint", ".markdownlint.json"),
                                            cfg_row("typos", "lint", "typos.toml")],
                    "static": cats["static"] + [cfg_row("lychee", "static", "lychee.toml"),
                                                cfg_row("remark-validate-links", "static", ".remarkrc",
                                                        rides_on="remark-lint")],
                    "format": [cfg_row("prettier", "format", ".prettierrc"), cfg_row("mdformat", "format", ".mdformat.toml")]}
        hooks = [cfg_row(tool, category, ".pre-commit-config.yaml", how="precommit", language=MD)
                 for tool, category in (("markdownlint", "lint"), ("lychee", "static"), ("codespell", "lint"))]
        doc_rows = [lint_ci(), lint_ci("remark-lint"), lint_ci("mdformat", category="format"), link_ci(),
                    link_ci("markdown-link-check")]
        mixed = run(det([sub(cats=doc_cats)], rows=code_rows + doc_rows, precommit={"tools": hooks},
                        shared=[cfg_row("gitleaks", "secrets", ".gitleaks.toml")],
                        documents={"files": 40, "code_lines": 300, "profile": False,
                                   "why_not": ["300 or more code lines"]}, doc_links=broken_links(9)),
                    hot([hfile("app/main.py")]), gh())
        self.assertEqual(mixed["profile"], plain["profile"])
        self.assertEqual(mixed["dimensions"], plain["dimensions"])
        self.assertEqual(mixed["gaps"], plain["gaps"])
        self.assertEqual(mixed["security_freshness"], plain["security_freshness"])
        self.assertEqual(mixed["not_applicable"], plain["not_applicable"])
        self.assertEqual(dim(mixed, "static")["summary"], "Security analysis configured, not blocking in CI.")
        self.assertEqual([e["tools"] for e in mixed["security_freshness"] if e["dimension"] == "static"],
                         [["bandit", "semgrep"]])

    def test_a_link_checker_alone_is_no_security_analysis(self):
        result = run(det(rows=[link_ci()], shared=[], precommit={"tools": [
            cfg_row("lychee", "static", ".pre-commit-config.yaml", how="precommit", language=MD)]}))
        self.assertEqual((dim(result, "static")["rule"], dim(result, "static")["summary"]),
                         ("static.0", "No static security analysis."))
        self.assertEqual(result["security_freshness"], [])
        self.assertNotIn("static:.:broken-links", gap_ids(result))

    def test_a_markdown_linter_is_no_linter_of_the_code(self):
        result = run(det([sub(cats={"lint": [cfg_row("markdownlint", "lint", ".markdownlint.json")]})],
                         rows=[lint_ci(), ci_row("pytest", "tests", "python")]))
        self.assertEqual((dim(result, "lint")["rule"], dim(result, "lint")["summary"]), ("lint.0", "No linter for python."))
        self.assertEqual(dim(result, "ci")["summary"], "Pull requests run the tests; lint is not enforced.")


# --------------------------------------------------------------------------
# A code repository, pinned
# --------------------------------------------------------------------------

def build_code_repository(write):
    """A small code repository that also holds documents, Markdown tools and a broken link."""
    write("app/main.py", "def f(x):\n    if x:\n        return 1\n    return 2\n" + code(400))
    write("app/tests/test_main.py", "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n")
    write("other/tests/test_other.py", "def test_b():\n    pass\n")
    write("pyproject.toml", "[project]\nname = \"demo\"\ndependencies = [\"requests\"]\n\n[tool.ruff]\nline-length = 100\n")
    write("web/package.json", '{"name": "web", "private": true, "dependencies": {"react": "18.0.0"},\n'
                              ' "scripts": {"lint": "eslint .", "lint:md": "markdownlint-cli2 \\"**/*.md\\""}}\n')
    write("web/src/a.ts", "export const a: number = 1;\n" * 30)
    write("README.md", "# demo\n\n## Install\n\n    pip install -e .\n\nSee [the guide](docs/guide.md) and "
                       "[a page that is gone](docs/gone.md).\n")
    for number in range(6):
        write("docs/page%d.md" % number, "# Page %d\n\n[next](page%d.md)\n" % (number, number + 1))
    write("docs/guide.md", "# Guide\n")
    write(".markdownlint.json", '{"default": true}\n')
    write("lychee.toml", "offline = true\n")
    write(".prettierrc", "{}\n")
    write(".pre-commit-config.yaml",
          "repos:\n  - repo: https://github.com/DavidAnson/markdownlint-cli2\n    rev: v0.24.2\n    hooks:\n"
          "      - id: markdownlint-cli2\n  - repo: https://github.com/lycheeverse/lychee\n    rev: v0.24.2\n"
          "    hooks:\n      - id: lychee\n  - repo: https://github.com/gitleaks/gitleaks\n    rev: v8.0.0\n"
          "    hooks:\n      - id: gitleaks\n")
    write(".github/workflows/ci.yml",
          "name: ci\non:\n  pull_request:\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n"
          "      - uses: actions/checkout@v4\n      - run: uvx ruff check .\n"
          "      - run: python -m unittest discover -s app/tests\n"
          "      - run: npx --yes markdownlint-cli2 \"**/*.md\"\n"
          "      - uses: lycheeverse/lychee-action@v2\n      - run: mkdocs build --strict\n"
          "      - run: semgrep ci || true\n      - run: npx prettier --check .\n")


OTHER_LANGUAGES = {"shell": ("scripts/deploy.sh", "echo step"), "sql": ("db/schema.sql", "select 1;"),
                   "terraform": ("infra/main.tf", 'name = "x"')}


def build_other_language_repository(write, kind):
    """320 lines of shell, SQL or Terraform, six documents with a broken link, Markdown tools in CI."""
    name, line = OTHER_LANGUAGES[kind]
    write(name, code(320, line))
    write("README.md", "# ops\n\nSee [the runbook](docs/runbook.md) and [a page that is gone](docs/gone.md).\n")
    for number in range(5):
        write("docs/page%d.md" % number, "# Page %d\n" % number)
    write("docs/runbook.md", "# Runbook\n")
    write(".markdownlint.json", '{"default": true}\n')
    write(".github/workflows/ci.yml",
          "name: ci\non:\n  pull_request:\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n"
          "      - uses: actions/checkout@v4\n      - uses: DavidAnson/markdownlint-cli2-action@v25\n"
          "      - uses: lycheeverse/lychee-action@v2\n      - run: shellcheck scripts/*.sh\n"
          "      - run: terraform validate\n")


def code_findings(result):
    findings = sample_findings(0)
    findings["recommendations"] = [rec(gap["id"]) for gap in result["gaps"][:7]]
    return findings


# The dimensions that came after the pins below (dead code, test depth, evals): the pinned rows and gaps
# are those of the earlier dimensions, which must not change.
LATER_DIMENSIONS = ("deadcode", "testdepth", "evals", "ci_speed", "contention")

# What score.py and render.py gave for build_code_repository at the commit before the documents profile
# (ebfbed5): every row, every gap and the SHA-256 of the report. The same values must come out now.
PINNED_ROWS = [['lint',
  '.',
  2,
  'checked',
  'lint.2',
  'Linter blocks in CI.',
  None,
  ['pyproject.toml:5 (ruff)', 'detect.json#/suppressions: 0.0 per 1,000 lines']],
 ['lint',
  'web',
  1,
  'checked',
  'lint.1',
  'Linter configured, not blocking in CI.',
  None,
  ['web/package.json:1 (eslint)']],
 ['types', '.', 0, 'checked', 'types.0', 'No type checker for python.', None, []],
 ['types', 'web', 0, 'checked', 'types.0', 'No type checker for typescript.', None, []],
 ['static',
  '.',
  1,
  'checked',
  'static.1',
  'Security analysis configured, not blocking in CI.',
  None,
  ['.github/workflows/ci.yml:14 (semgrep)']],
 ['secrets',
  '.',
  1,
  'checked',
  'secrets.1',
  'Secret scanning present, not blocking.',
  None,
  ['.pre-commit-config.yaml:13 (gitleaks)']],
 ['tests',
  '.',
  1,
  'checked',
  'tests.1p',
  'CI runs 1 of 2 test suites.',
  None,
  ['.github/workflows/ci.yml:10 (unittest)']],
 ['tests', 'web', 0, 'checked', 'tests.0', 'No test files.', None, []],
 ['coverage', '.', 0, 'checked', 'coverage.0', 'No coverage measurement.', None, []],
 ['coverage', 'web', None, 'not_applicable', 'coverage.na', 'No tests to measure.', None, []],
 ['ci',
  '.',
  2,
  'checked',
  'ci.2',
  'Pull requests run the tests; lint is not enforced.',
  None,
  ['.github/workflows/ci.yml (github)']],
 ['setup', '.', 0, 'checked', 'setup.0', 'No lockfile, toolchain pin or task entry.', None, []],
 ['setup',
  'web',
  1,
  'checked',
  'setup.1',
  'Missing: lockfile, toolchain pin.',
  None,
  ['web/package.json (npm scripts)']],
 ['docs',
  '.',
  1,
  'checked',
  'docs.1',
  'README lacks run, test commands.',
  None,
  ['detect.json#/docs/run/found = False', 'detect.json#/docs/test/found = False']],
 ['agents', '.', 0, 'checked', 'agents.0', 'No AGENTS.md or CLAUDE.md.', None, []],
 ['deps', '.', 0, 'checked', 'deps.0', 'No lockfile, update bot or audit.', None, []],
 ['arch', '.', None, 'not_applicable', 'arch.na', 'Under 3,000 source lines.', None, []],
 ['arch', 'web', None, 'not_applicable', 'arch.na', 'Under 3,000 source lines.', None, []]]
PINNED_GAPS = [['tests:.:missing-suite:other/tests',
  15.0,
  'enforce',
  'Run the other/tests suite in blocking CI',
  ['.github/workflows/ci.yml:10 (unittest)', 'detect.json#/subprojects/0/test_suites: 1 files']],
 ['lint:.:lint.2:format-check',
  14.0,
  'add',
  'Add a formatter check (no rewrite) to blocking CI',
  ['pyproject.toml:5 (ruff)']],
 ['ci:.:ci.2', 13.5, 'enforce', 'Run lint on pull requests', ['.github/workflows/ci.yml (github)']],
 ['types:.:types.0', 12.0, 'add', 'Add a type checker config for python', []],
 ['lint:web:lint.1:typescript',
  10.5,
  'enforce',
  'Run the typescript linter as a blocking CI step',
  ['web/package.json:1 (eslint)']],
 ['tests:web:tests.0', 10.0, 'add', 'Add tests for the most changed files and run them in CI', []],
 ['coverage:.:coverage.0', 8.0, 'add', 'Measure coverage in CI', []],
 ['types:web:types.0', 6.0, 'add', 'Add a type checker config for typescript', []],
 ['static:.:static.1',
  4.5,
  'enforce',
  'Run the security analysis as a blocking CI step',
  ['.github/workflows/ci.yml:14 (semgrep)']],
 ['secrets:.:secrets.1',
  4.5,
  'enforce',
  'Run a secret scanner in blocking CI',
  ['.pre-commit-config.yaml:13 (gitleaks)']],
 ['setup:.:setup.0', 4.0, 'add', 'Add lockfile and toolchain pin and task entry', []],
 ['setup:web:setup.1', 4.0, 'add', 'Add lockfile and toolchain pin', ['web/package.json (npm scripts)']],
 ['deps:.:deps.0', 4.0, 'add', 'Add dependabot or renovate for actions, python, typescript', []],
 ['docs:.:docs.1',
  3.0,
  'add',
  'Add run, test commands to the README',
  ['detect.json#/docs/run/found = False', 'detect.json#/docs/test/found = False']],
 ['agents:.:agents.0', 3.0, 'add', 'Add AGENTS.md with the tech stack and where the architecture decisions are', []]]
PINNED_REPORT = 'cb1d2183aca947f6222e365aafb03ea2abb75186a31d20d95240d2fefc16cdcd'


class CodeRepositoryPinned(Fixture):
    def raw_write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)

    def test_rows_gaps_and_report_are_those_of_before(self):
        build_code_repository(self.raw_write)
        found = self.run_detect()
        self.assertIsNone(found["doc_links"])
        self.assertEqual(found["documents"]["files"], 8)
        self.assertIn("markdownlint", self.tools(self.sub(found), "lint"))        # recorded as a fact
        self.assertIn("lychee", self.ci_tools(found))
        result = score.build(found, hot([hfile("app/main.py")]), None, None, now=NOW)
        self.assertEqual(result["profile"]["kind"], "application")
        rows = [[r["id"], r["subproject"], r["level"], r["status"], r["rule"], r["summary"], r["needs"], r["facts"]]
                for r in result["dimensions"] if r["id"] not in LATER_DIMENSIONS]
        gaps = [[g["id"], g["priority"], g["effort"], g["what"], g["facts"]] for g in result["gaps"]
                if g["dimension"] not in LATER_DIMENSIONS]
        self.assertEqual(rows, PINNED_ROWS)
        self.assertEqual(gaps, PINNED_GAPS)
        earlier = dict(result, dimensions=[r for r in result["dimensions"] if r["id"] != "ci_speed"],
                       gaps=[g for g in result["gaps"] if g["dimension"] != "ci_speed"])
        report = render.render(code_findings(earlier), earlier)
        self.assertNotIn("Profile:", report)
        self.assertEqual(hashlib.sha256(report.encode("utf-8")).hexdigest(), PINNED_REPORT)


# The same for a repository of shell, SQL or Terraform with documents beside it: its code is in no
# language the skill scores, and before the documents profile it got these rows and gaps. It still does.
PINNED_OTHER = {'shell': ['scripts',
           [['lint', '.', None, 'not_applicable', 'lint.na', 'No source files.', None, []],
            ['types', '.', None, 'not_applicable', 'types.na', 'No source files.', None, []],
            ['static', '.', 0, 'checked', 'static.0', 'No static security analysis.', None, []],
            ['secrets',
             '.',
             None,
             'unknown',
             'secrets.unknown',
             'Secret scanning setting not visible.',
             'GitHub secret-scanning setting (needs admin access)',
             []],
            ['tests', '.', 0, 'checked', 'tests.0', 'No test files.', None, []],
            ['coverage', '.', None, 'not_applicable', 'coverage.na', 'No tests to measure.', None, []],
            ['ci',
             '.',
             1,
             'checked',
             'ci.1',
             'CI runs on pull requests; tests do not run there.',
             None,
             ['.github/workflows/ci.yml (github)']],
            ['setup',
             '.',
             0,
             'checked',
             'setup.0',
             'No toolchain pin or task entry.',
             None,
             ['lockfile not required: scripts']],
            ['docs',
             '.',
             1,
             'checked',
             'docs.1',
             'README lacks install, run, test commands.',
             None,
             ['detect.json#/docs/install/found = False',
              'detect.json#/docs/run/found = False',
              'detect.json#/docs/test/found = False']],
            ['agents',
             '.',
             None,
             'not_applicable',
             'agents.na',
             'No code in supported languages: a documents repository needs no tech stack or decisions pointer.',
             None,
             []],
            ['deps', '.', 0, 'checked', 'deps.0', 'No lockfile, update bot or audit.', None, []],
            ['arch', '.', None, 'not_applicable', 'arch.na', 'Scripts project.', None, []]],
           [['ci:.:ci.1', 13.5, 'enforce', 'Run the tests on pull requests', ['.github/workflows/ci.yml (github)']],
            ['tests:.:tests.0', 10.0, 'add', 'Add tests for the most changed files and run them in CI', []],
            ['setup:.:setup.0', 4.0, 'add', 'Add toolchain pin and task entry', ['lockfile not required: scripts']],
            ['deps:.:deps.0', 4.0, 'add', 'Add dependabot or renovate for actions', []],
            ['static:.:static.0', 3.0, 'add', 'Add CodeQL or semgrep to pull request CI', []],
            ['docs:.:docs.1',
             3.0,
             'add',
             'Add install, run, test commands to the README',
             ['detect.json#/docs/install/found = False',
              'detect.json#/docs/run/found = False',
              'detect.json#/docs/test/found = False']]]],
 'sql': ['scripts',
         [['lint', '.', None, 'not_applicable', 'lint.na', 'No source files.', None, []],
          ['types', '.', None, 'not_applicable', 'types.na', 'No source files.', None, []],
          ['static', '.', 0, 'checked', 'static.0', 'No static security analysis.', None, []],
          ['secrets',
           '.',
           None,
           'unknown',
           'secrets.unknown',
           'Secret scanning setting not visible.',
           'GitHub secret-scanning setting (needs admin access)',
           []],
          ['tests', '.', 0, 'checked', 'tests.0', 'No test files.', None, []],
          ['coverage', '.', None, 'not_applicable', 'coverage.na', 'No tests to measure.', None, []],
          ['ci',
           '.',
           1,
           'checked',
           'ci.1',
           'CI runs on pull requests; tests do not run there.',
           None,
           ['.github/workflows/ci.yml (github)']],
          ['setup',
           '.',
           0,
           'checked',
           'setup.0',
           'No toolchain pin or task entry.',
           None,
           ['lockfile not required: scripts']],
          ['docs',
           '.',
           1,
           'checked',
           'docs.1',
           'README lacks install, run, test commands.',
           None,
           ['detect.json#/docs/install/found = False',
            'detect.json#/docs/run/found = False',
            'detect.json#/docs/test/found = False']],
          ['agents',
           '.',
           None,
           'not_applicable',
           'agents.na',
           'No code in supported languages: a documents repository needs no tech stack or decisions pointer.',
           None,
           []],
          ['deps', '.', 0, 'checked', 'deps.0', 'No lockfile, update bot or audit.', None, []],
          ['arch', '.', None, 'not_applicable', 'arch.na', 'Scripts project.', None, []]],
         [['ci:.:ci.1', 13.5, 'enforce', 'Run the tests on pull requests', ['.github/workflows/ci.yml (github)']],
          ['tests:.:tests.0', 10.0, 'add', 'Add tests for the most changed files and run them in CI', []],
          ['setup:.:setup.0', 4.0, 'add', 'Add toolchain pin and task entry', ['lockfile not required: scripts']],
          ['deps:.:deps.0', 4.0, 'add', 'Add dependabot or renovate for actions', []],
          ['static:.:static.0', 3.0, 'add', 'Add CodeQL or semgrep to pull request CI', []],
          ['docs:.:docs.1',
           3.0,
           'add',
           'Add install, run, test commands to the README',
           ['detect.json#/docs/install/found = False',
            'detect.json#/docs/run/found = False',
            'detect.json#/docs/test/found = False']]]],
 'terraform': ['scripts',
               [['lint', '.', None, 'not_applicable', 'lint.na', 'No source files.', None, []],
                ['types', '.', None, 'not_applicable', 'types.na', 'No source files.', None, []],
                ['static', '.', 0, 'checked', 'static.0', 'No static security analysis.', None, []],
                ['secrets',
                 '.',
                 None,
                 'unknown',
                 'secrets.unknown',
                 'Secret scanning setting not visible.',
                 'GitHub secret-scanning setting (needs admin access)',
                 []],
                ['tests', '.', 0, 'checked', 'tests.0', 'No test files.', None, []],
                ['coverage', '.', None, 'not_applicable', 'coverage.na', 'No tests to measure.', None, []],
                ['ci',
                 '.',
                 1,
                 'checked',
                 'ci.1',
                 'CI runs on pull requests; tests do not run there.',
                 None,
                 ['.github/workflows/ci.yml (github)']],
                ['setup',
                 '.',
                 0,
                 'checked',
                 'setup.0',
                 'No toolchain pin or task entry.',
                 None,
                 ['lockfile not required: scripts']],
                ['docs',
                 '.',
                 1,
                 'checked',
                 'docs.1',
                 'README lacks install, run, test commands.',
                 None,
                 ['detect.json#/docs/install/found = False',
                  'detect.json#/docs/run/found = False',
                  'detect.json#/docs/test/found = False']],
                ['agents',
                 '.',
                 None,
                 'not_applicable',
                 'agents.na',
                 'No code in supported languages: a documents repository needs no tech stack or decisions pointer.',
                 None,
                 []],
                ['deps', '.', 0, 'checked', 'deps.0', 'No lockfile, update bot or audit.', None, []],
                ['arch', '.', None, 'not_applicable', 'arch.na', 'Scripts project.', None, []]],
               [['ci:.:ci.1',
                 13.5,
                 'enforce',
                 'Run the tests on pull requests',
                 ['.github/workflows/ci.yml (github)']],
                ['tests:.:tests.0', 10.0, 'add', 'Add tests for the most changed files and run them in CI', []],
                ['setup:.:setup.0',
                 4.0,
                 'add',
                 'Add toolchain pin and task entry',
                 ['lockfile not required: scripts']],
                ['deps:.:deps.0', 4.0, 'add', 'Add dependabot or renovate for actions', []],
                ['static:.:static.0', 3.0, 'add', 'Add CodeQL or semgrep to pull request CI', []],
                ['docs:.:docs.1',
                 3.0,
                 'add',
                 'Add install, run, test commands to the README',
                 ['detect.json#/docs/install/found = False',
                  'detect.json#/docs/run/found = False',
                  'detect.json#/docs/test/found = False']]]]}


class OtherLanguageRepositoryPinned(Fixture):
    def test_shell_sql_and_terraform_repositories_are_scored_as_before(self):
        for kind in sorted(OTHER_LANGUAGES):
            self.root = tempfile.mkdtemp(prefix="repo-healthcheck-docs-other-")
            self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
            build_other_language_repository(CodeRepositoryPinned.raw_write.__get__(self), kind)
            found = self.run_detect()
            self.assertEqual((found["documents"]["files"], found["documents"]["profile"], found["documents"]["why_not"]),
                             (7, False, ["300 or more code lines"]), kind)
            self.assertIsNone(found["doc_links"])
            result = score.build(found, hot(), None, None, now=NOW)
            rows = [[r["id"], r["subproject"], r["level"], r["status"], r["rule"], r["summary"], r["needs"], r["facts"]]
                    for r in result["dimensions"] if r["id"] not in LATER_DIMENSIONS]
            gaps = [[g["id"], g["priority"], g["effort"], g["what"], g["facts"]] for g in result["gaps"]
                    if g["dimension"] not in LATER_DIMENSIONS]
            self.assertEqual([result["profile"]["kind"], rows, gaps], PINNED_OTHER[kind], kind)

    def test_under_300_lines_the_same_repository_is_a_documents_repository(self):
        build_other_language_repository(CodeRepositoryPinned.raw_write.__get__(self), "terraform")
        CodeRepositoryPinned.raw_write(self, "infra/main.tf", code(299, 'name = "x"'))
        found = self.run_detect()
        self.assertEqual((found["documents"]["code_lines"], found["documents"]["profile"]), (299, True))
        self.assertEqual(found["doc_links"]["broken_count"], 1)
        self.assertEqual(score.build(found, hot(), None, None, now=NOW)["profile"]["kind"], "documents")


# --------------------------------------------------------------------------
# render.py
# --------------------------------------------------------------------------

class RenderDocuments(unittest.TestCase):
    def documents_score(self):
        result = run(docs_det(rows=[lint_ci()], links=broken_links(2)), hot(authors=1))
        self.assertEqual(result["profile"]["kind"], "documents")
        return result

    def findings(self, result, lang="en"):
        findings = sample_findings(0)
        findings["lang"] = lang
        findings["recommendations"] = [rec(gap["id"]) for gap in result["gaps"]]
        return findings

    def test_the_report_shows_the_profile_and_names_the_rows(self):
        result = self.documents_score()
        text = render.render(self.findings(result), result)
        self.assertIn("Commit: `0123456789ab` · Date: 2026-11-10 · Profile: documents repository\n", text)
        self.assertIn("| Markdown and prose lint | 2 enforced | Markdown or prose linter blocks in CI. |", text)
        self.assertIn("| Links inside the repository | 0 absent | No link checker; 2 broken in-repository links. |", text)
        self.assertIn("| Tests | n/a | Documents repository. |", text)
        self.assertIn("| Docs | n/a | Documents repository without a manifest. |", text)
        self.assertIn("**Links inside the repository** — 0 absent\n"
                      "- detect-2026-11-10T0930.json#/doc_links/broken_count = 2", text)
        self.assertNotIn("Lint and formatting", text)
        self.assertNotIn("Static analysis and security", text)

    def test_the_searched_line_of_an_empty_row(self):
        result = run(docs_det(links=None), hot(authors=1))
        text = render.render(self.findings(result), result)
        self.assertIn("**Markdown and prose lint** — 0 absent\n"
                      "- Searched: Markdown, prose and spelling tool configs, package scripts, hooks, CI steps", text)
        self.assertIn("**Links inside the repository** — 0 absent\n"
                      "- Searched: link checker configs, hooks, CI steps, the links between the Markdown files", text)

    def test_another_language(self):
        result = self.documents_score()
        findings = self.findings(result, "xx")
        findings["text"] = {"Profile: documents repository": "Profil : documents",
                            "Markdown and prose lint": "Lint Markdown", "Links inside the repository": "Liens internes",
                            "Documents repository.": "Dépôt de documents.", "n/a": "s.o.", "Tests": "Essais",
                            "No link checker; 2 broken in-repository links.": "Pas de vérification ; 2 liens cassés."}
        text = render.render(findings, result)
        self.assertIn("· Profil : documents\n", text)
        self.assertIn("| Lint Markdown | 2 enforced | Markdown or prose linter blocks in CI. |", text)
        self.assertIn("| Liens internes | 0 absent | Pas de vérification ; 2 liens cassés. |", text)
        self.assertIn("| Essais | s.o. | Dépôt de documents. |", text)

    def test_a_code_repository_has_no_profile_line_and_keeps_its_names(self):
        text = render.render(sample_findings(), sample_score())
        self.assertIn("Commit: `0123456789ab` · Date: 2026-11-10\n", text)
        self.assertNotIn("Profile", text)
        self.assertIn("| Lint and formatting | 1 present |", text)
        without_profile = sample_score()
        del without_profile["profile"]
        self.assertEqual(render.render(sample_findings(), without_profile), text)

    def test_security_data_keeps_the_name_of_the_security_dimension(self):
        result = run(docs_det(rows=[ci_row("semgrep", "static", "shared")]), hot(authors=1))
        text = render.render(self.findings(result), result)
        self.assertIn("| Static analysis and security | semgrep |", text)


if __name__ == "__main__":
    unittest.main()
