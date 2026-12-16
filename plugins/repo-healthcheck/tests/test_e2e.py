"""End to end: detect, hotspots, score and render on a small temporary git repository (no gh).

Run: python -m unittest discover -s plugins/repo-healthcheck/tests
"""

import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "skills", "repo-healthcheck", "scripts")

ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="T",
           GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="T", GIT_COMMITTER_EMAIL="t@example.com")

WORKFLOW = """name: ci
on:
  pull_request:
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: python -m unittest discover -s app/tests
"""


class TempRepo(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="rh-e2e-")
        self.out = tempfile.mkdtemp(prefix="rh-e2e-out-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.out, ignore_errors=True)

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)

    def git(self, *args):
        subprocess.run(["git", "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false"] + list(args),
                       cwd=self.root, env=ENV, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def script(self, name, *args, **kw):
        done = subprocess.run([sys.executable, os.path.join(SCRIPTS, name)] + list(args), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True, cwd=self.out, **kw)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout


class EndToEnd(TempRepo):
    def test_whole_pipeline(self):
        self.write("app/main.py", "def f(x):\n    if x:\n        return 1\n    return 2\n")
        self.write("app/tests/test_main.py", "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n")
        self.write("other/tests/test_other.py", "def test_b():\n    pass\n")
        self.write("README.md", "# demo\n\n## Install\n\n    pip install x\n")
        self.write(".github/workflows/ci.yml", WORKFLOW)
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "first")
        stamp = "2026-11-10T0930"
        names = {key: "%s-%s.json" % (key, stamp) for key in ("detect", "hotspots", "score", "findings")}
        paths = {key: os.path.join(self.out, name) for key, name in names.items()}
        for key, script in (("detect", "detect.py"), ("hotspots", "hotspots.py")):
            text = self.script(script, self.root)
            with open(paths[key], "w") as handle:
                handle.write(text)
        self.script("score.py", "--detect", paths["detect"], "--hotspots", paths["hotspots"], "-o", paths["score"],
                    "--now", "2026-11-10")
        with open(paths["score"]) as handle:
            score = json.load(handle)
        tests = [r for r in score["dimensions"] if r["id"] == "tests"][0]
        self.assertEqual(tests["rule"], "tests.1p")
        self.assertEqual(tests["partial"]["missing"], ["other/tests"])
        self.assertEqual([r for r in score["dimensions"] if r["id"] == "ci"][0]["level"], 2)
        self.assertFalse(score["ci_health"]["available"])
        self.assertEqual([r for r in score["dimensions"] if r["id"] == "secrets"][0]["status"], "unknown")
        agents = [r for r in score["dimensions"] if r["id"] == "agents"][0]
        self.assertEqual((agents["status"], agents["rule"]), ("not_applicable", "agents.na"))
        top = score["gaps"][0]
        self.assertEqual(top["id"], "tests:.:missing-suite:other/tests")
        findings = {
            "schema": 2, "lang": "en", "repo": "demo", "stamp": stamp, "headline": "Run the other suite in CI first.",
            "score": names["score"], "inputs": {"detect": names["detect"], "hotspots": names["hotspots"]},
            "overrides": [],
            "recommendations": [{
                "gap": top["id"], "title": "Run the other suite in CI", "why": "CI misses one suite.",
                "impact": "high", "effort": "small",
                "first_step": {"file": ".github/workflows/ci.yml", "snippet": None,
                              "command": "python -m unittest discover -s other/tests",
                              "verify": "python -m unittest discover -s other/tests"},
                "reorder_reason": None}],
            "reviews": {}, "not_checked": [{"what": "tier 1", "why": "needs consent"}]}
        with open(paths["findings"], "w") as handle:
            json.dump(findings, handle)
        out = self.script("render.py", paths["findings"])
        self.assertIn("Run the other suite in CI", out)
        self.assertIn("Report: " + os.path.join(os.path.realpath(self.out), "report-%s.md" % stamp), out.replace(
            "Report: " + self.out, "Report: " + os.path.realpath(self.out)))
        with open(os.path.join(self.out, "report-%s.md" % stamp)) as handle:
            report = handle.read()
        self.assertIn("| Tests | 1 present (partial: 1 of 2 test suites) |", report)
        self.assertIn("`tests:.:missing-suite:other/tests`", report)
        self.assertIn("python -m unittest discover -s other/tests", report)
        self.assertIn("| Secret scanning | unknown", report)
        self.assertIn("| Agent instructions | n/a | Under 300 code lines:", report)
        self.assertNotIn("## Since last run", report)
        self.assertTrue(os.path.exists(os.path.join(self.out, "share-%s.md" % stamp)))


AGENTS_MD = """# Rules for agents

## Tech stack
- Language: Python 3.12
- Tests, lint, types: unittest, ruff, mypy

Use these. Changing one of them is an architecture decision: record it first.

## Architecture decisions
- Recorded decisions: `docs/adr` (one file per decision).
- Read the records that touch your change before you write a spec or code.
"""


class AgentInstructions(TempRepo):
    def score(self):
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-q", "--allow-empty", "-m", "first")
        paths = {key: os.path.join(self.out, key + ".json") for key in ("d", "h", "s")}
        for key, script in (("d", "detect.py"), ("h", "hotspots.py")):
            with open(paths[key], "w") as handle:
                handle.write(self.script(script, self.root))
        self.script("score.py", "--detect", paths["d"], "--hotspots", paths["h"], "-o", paths["s"],
                    "--now", datetime.date.today().isoformat())
        with open(paths["s"]) as handle:
            return json.load(handle)

    def code(self):
        self.write("app/main.py", "".join("x%d = %d\n" % (n, n) for n in range(320)))
        self.write("docs/adr/0001-database.md", "# 1. Database\n")

    def test_a_code_repository_with_instructions_reaches_level_3(self):
        self.code()
        self.write("AGENTS.md", AGENTS_MD)
        self.write("CLAUDE.md", "@AGENTS.md\n")
        result = self.score()
        row = [r for r in result["dimensions"] if r["id"] == "agents"]
        self.assertEqual([(r["subproject"], r["level"], r["rule"]) for r in row], [(".", 3, "agents.3")])
        self.assertEqual(row[0]["facts"], ["AGENTS.md:3 (tech stack heading)", "AGENTS.md:10 (points to docs/adr)"])
        self.assertFalse([g["id"] for g in result["gaps"] if g["dimension"] == "agents" and ":unenforced:" not in g["id"]])

    def test_a_pointer_to_a_folder_that_is_not_there(self):
        self.code()
        self.write("AGENTS.md", AGENTS_MD.replace("`docs/adr`", "`docs/decisions`"))
        result = self.score()
        row = [r for r in result["dimensions"] if r["id"] == "agents"][0]
        self.assertEqual((row["level"], row["rule"]), (1, "agents.1"))
        self.assertEqual([g["id"] for g in result["gaps"] if g["dimension"] == "agents" and ":unenforced:" not in g["id"]],
                         ["agents:.:dangling-pointer:docs/decisions"])

    def test_a_plain_prose_path_is_a_pointer_only_when_it_exists(self):
        self.code()
        self.write("AGENTS.md", AGENTS_MD.replace("`docs/adr`", "docs/adr/"))
        result = self.score()
        self.assertEqual([r["rule"] for r in result["dimensions"] if r["id"] == "agents"], ["agents.3"])
        with open(os.path.join(self.root, "AGENTS.md"), "w") as handle:
            handle.write(AGENTS_MD.replace("`docs/adr`", "docs/decisions/"))
        result = self.score()
        self.assertEqual([r["rule"] for r in result["dimensions"] if r["id"] == "agents"], ["agents.1"])
        self.assertEqual([g["id"] for g in result["gaps"] if g["dimension"] == "agents" and ":unenforced:" not in g["id"]],
                         ["agents:.:agents.1:decisions"])

    def test_the_first_step_of_shared_md_closes_the_decisions_gap(self):
        self.write("app/main.py", "".join("x%d = %d\n" % (n, n) for n in range(320)))
        self.write("AGENTS.md", AGENTS_MD)                           # the pointer, before the folder exists
        result = self.score()
        self.assertEqual([g["id"] for g in result["gaps"] if g["dimension"] == "agents" and ":unenforced:" not in g["id"]],
                         ["agents:.:agents.1:decisions"])
        self.assertEqual([g["what"] for g in result["gaps"] if g["dimension"] == "agents" and ":unenforced:" not in g["id"]],
                         ["Create an ADR folder (docs/adr) and point to it in AGENTS.md"])
        os.makedirs(os.path.join(self.root, "docs", "adr"))          # an empty folder: git does not track it
        result = self.score()
        self.assertEqual([r["rule"] for r in result["dimensions"] if r["id"] == "agents"], ["agents.3"])
        self.write("docs/adr/README.md", "Architecture decision records: one file per decision (NNNN-title.md).\n")
        result = self.score()
        self.assertEqual([r["rule"] for r in result["dimensions"] if r["id"] == "agents"], ["agents.3"])
        self.assertFalse([g["id"] for g in result["gaps"] if g["dimension"] == "agents" and ":unenforced:" not in g["id"]])

    def test_a_code_repository_without_instructions(self):
        self.code()
        result = self.score()
        self.assertEqual([r["rule"] for r in result["dimensions"] if r["id"] == "agents"], ["agents.0"])
        self.assertIn("agents:.:agents.0", [g["id"] for g in result["gaps"]])

    def test_a_documents_repository(self):
        """Six Markdown files and a markdownlint config: the documents profile, its rows, its gaps and its links."""
        self.write("README.md", "# Product documents\n\nSee [checkout](prd/checkout.md) and the [handbook](handbook/).\n")
        self.write("prd/checkout.md", "# Checkout\n\n## Goals\n\nSee [payments](payments.md), [missing](missing.md) and "
                                      "[site](https://example.com).\n\n![flow](../handbook/img/flow.png)\n")
        self.write("prd/payments.md", "# Payments\n\nBack to [checkout](./checkout.md#goals) and [root](/README.md). "
                                      "Old: [refunds](/prd/refunds.md).\n")
        self.write("handbook/index.md", "# Handbook\n\n[onboarding]: onboarding.md\n[gone]: ../archive/2019.md\n\n"
                                        "Read [onboarding][] first.\n")
        self.write("handbook/onboarding.md", "# Onboarding\n\n`[not a link](nowhere.md)`\n\n```\n[code](nowhere-too.md)\n"
                                             "```\n<!-- [hidden](nope.md) -->\n[outside](../../etc/passwd)\n")
        self.write("handbook/glossary.md", "# Glossary\n")
        self.write("handbook/img/flow.png", "png")
        self.write(".markdownlint.json", '{"default": true, "MD013": false}\n')
        result = self.score()
        with open(os.path.join(self.out, "d.json")) as handle:
            found = json.load(handle)
        self.assertEqual(found["documents"], {"files": 6, "code_lines": 0, "profile": True, "why_not": []})
        links = found["doc_links"]
        self.assertEqual((links["files_scanned"], links["links_checked"], links["broken_count"], links["truncated"]),
                         (6, 11, 4, False))
        self.assertEqual((links["files_skipped"], links["lines_skipped"]), (0, 0))
        self.assertEqual([(b["path"], b["line"], b["target"]) for b in links["broken"]], [
            ("handbook/index.md", 4, "../archive/2019.md"), ("handbook/onboarding.md", 9, "../../etc/passwd"),
            ("prd/checkout.md", 5, "missing.md"), ("prd/payments.md", 3, "/prd/refunds.md")])
        self.assertEqual(result["profile"]["kind"], "documents")
        self.assertEqual([(r["id"], r["level"], r["rule"], r["summary"]) for r in result["dimensions"]], [
            ("lint", 1, "lint.1", "Markdown or prose linter configured, not blocking in CI."),
            ("types", None, "types.na", "Documents repository."),
            ("static", 0, "static.0", "No link checker; 4 broken in-repository links."),
            ("secrets", None, "secrets.unknown", "Secret scanning setting not visible."),
            ("tests", None, "tests.na", "Documents repository."),
            ("coverage", None, "coverage.na", "Documents repository."),
            ("ci", 0, "ci.0", "No CI configuration."),
            ("ci_speed", None, "ci_speed.na", "No CI."),
            ("setup", None, "setup.na", "Documents repository without a manifest."),
            ("docs", None, "docs.na", "Documents repository without a manifest."),
            ("agents", None, "agents.na", "Documents repository."),
            ("deps", None, "deps.na", "Documents repository without a manifest."),
            ("arch", None, "arch.na", "Documents repository."),
            ("deadcode", None, "deadcode.na", "Documents repository."),
            ("testdepth", None, "testdepth.na", "Documents repository."),
            ("evals", None, "evals.na", "Documents repository.")])
        self.assertEqual([(g["id"], g["priority"], g["what"]) for g in result["gaps"]], [
            ("lint:.:lint.1:markdown", 10.5, "Run the Markdown linter as a blocking CI step"),
            ("ci:.:ci.0", 9.0, "Add CI that runs on pull requests"),
            ("static:.:broken-links", 4.5, "Fix the 4 broken in-repository links"),
            ("static:.:static.0:links", 3.0, "Add a check of in-repository links (lychee --offline) to pull request CI")])
        self.assertEqual([g["facts"] for g in result["gaps"] if g["id"] == "static:.:broken-links"], [[
            "handbook/index.md:4 (../archive/2019.md does not exist)",
            "handbook/onboarding.md:9 (../../etc/passwd does not exist)",
            "prd/checkout.md:5 (missing.md does not exist)", "prd/payments.md:3 (/prd/refunds.md does not exist)"]])

    def test_three_documents_keep_the_rules_of_before(self):
        """Markdown only, under 5 documents: no documents profile. agents is not applicable; the other rules stay."""
        self.write("README.md", "# Product documents\n\nRequirements for the product.\n")
        self.write("prd/checkout.md", "# Checkout\n\n## Goals\n\ntext\n")
        self.write("prd/notes.md", "# Notes\n")
        result = self.score()
        rows = {r["id"]: r for r in result["dimensions"]}
        self.assertEqual((rows["agents"]["status"], rows["agents"]["rule"], rows["agents"]["level"]),
                         ("not_applicable", "agents.na", None))
        self.assertEqual(rows["agents"]["summary"],
                         "No code in supported languages: a documents repository needs no tech stack or decisions pointer.")
        self.assertFalse([g["id"] for g in result["gaps"] if g["dimension"] == "agents" and ":unenforced:" not in g["id"]])
        self.assertFalse([n["id"] for n in result["not_applicable"] if n["dimension"] == "agents"])
        self.assertEqual({key: r["rule"] for key, r in rows.items()}, {
            "lint": "lint.na", "types": "types.na", "coverage": "coverage.na", "deps": "deps.na", "arch": "arch.na",
            "deadcode": "deadcode.na", "testdepth": "testdepth.na", "evals": "evals.na",
            "agents": "agents.na", "secrets": "secrets.unknown",
            "static": "static.0", "tests": "tests.0", "ci": "ci.0", "ci_speed": "ci_speed.na", "setup": "setup.0",
            "docs": "docs.1"})
        self.assertEqual(sorted(g["id"] for g in result["gaps"]),
                         ["ci:.:ci.0", "docs:.:docs.1", "setup:.:setup.0", "static:.:static.0", "tests:.:tests.0"])
        self.assertEqual(result["profile"]["kind"], "scripts")

    def test_a_helper_script_does_not_make_a_documents_repository_a_code_repository(self):
        self.write("README.md", "# Product documents\n")
        self.write("tools/export.py", "".join("x%d = %d\n" % (n, n) for n in range(120)))
        result = self.score()
        row = [r for r in result["dimensions"] if r["id"] == "agents"][0]
        self.assertEqual((row["rule"], row["summary"]), (
            "agents.na", "Under 300 code lines: a documents repository needs no tech stack or decisions pointer."))
        self.assertFalse([g["id"] for g in result["gaps"] if g["dimension"] == "agents" and ":unenforced:" not in g["id"]])


SHAPE_WORKFLOW = """name: ci
on:
  pull_request:
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: python -m mypy pkg
      - run: python pkg/tests/run_parallel.py
"""

PEOPLE = (("Yu Rong", "yu@home.example"), ("Ronica", "yu@home.example"), ("Yu Rong", "yu@work.example"),
          ("ronica", "yu@home.example"), ("Claude", "noreply@anthropic.com"))


class OnePersonScriptRunner(TempRepo):
    """A repository shaped like the one this plugin was first tried on: one person under several names and
    e-mails plus an agent, a suite CI runs through a script, Python type-checked in CI, and a few .mjs files."""

    def commit_as(self, name, email, message):
        env = dict(ENV, GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=email)
        subprocess.run(["git", "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", message],
                       cwd=self.root, env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def test_no_false_gaps(self):
        self.write("pkg/scripts/run.py", "def run(x):\n    if x:\n        return 1\n    return 2\n")
        self.write("pkg/tests/test_run.py", "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n")
        self.write("pkg/tests/run_parallel.py", "import unittest\nunittest.main(module=None, argv=['x', 'discover'])\n")
        for n in range(5):
            self.write("tools/t%d.mjs" % n, "export const a = %d;\n" % n)
        self.write(".github/workflows/ci.yml", SHAPE_WORKFLOW)
        self.git("init", "-q")
        self.git("add", ".")
        for n, (name, email) in enumerate(PEOPLE):
            with open(os.path.join(self.root, "pkg", "scripts", "run.py"), "a") as handle:
                handle.write("# %d\n" % n)
            self.git("add", ".")
            self.commit_as(name, email, "change %d" % n)
        paths = {key: os.path.join(self.out, key + ".json") for key in ("d", "h", "s")}
        for key, script in (("d", "detect.py"), ("h", "hotspots.py")):
            with open(paths[key], "w") as handle:
                handle.write(self.script(script, self.root))
        self.script("score.py", "--detect", paths["d"], "--hotspots", paths["h"], "-o", paths["s"], "--now", "2026-11-10")
        with open(paths["s"]) as handle:
            result = json.load(handle)
        ids = [g["id"] for g in result["gaps"]]
        self.assertFalse([i for i in ids if ":missing-suite:" in i], ids[:5])
        self.assertEqual(result["profile"]["authors"], "solo")
        self.assertFalse([i for i in ids if ":single-author:" in i], ids[:5])
        types = [r for r in result["dimensions"] if r["id"] == "types" and r["subproject"] == "."][0]
        self.assertEqual((types["level"], types["rule"]), (2, "types.2"))
        run = [h for h in result["hotspots"] if h["path"] == "pkg/scripts/run.py"]
        self.assertEqual([h["tests_in_ci"] for h in run], [True])


if __name__ == "__main__":
    unittest.main()
