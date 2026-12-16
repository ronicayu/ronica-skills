"""Tests for the review fixes of the Claude Code loading checks, the dependency reader and the evals rule.

Run: python -m unittest discover -s plugins/repo-healthcheck/tests
"""

import json
import os
import unittest

from test_detect import Fixture, detect
from test_render import render, rec, sample_findings, sample_score
from test_score import ci_row, det, gap_ids, hot, run, sub


class Facts(Fixture):
    def agent(self):
        return self.run_detect()["agent_docs"]

    def settings(self, *commands):
        hooks = [{"hooks": [{"type": "command", "command": c}]} for c in commands]
        self.write(".claude/settings.json", json.dumps({"hooks": {"PostToolUse": hooks}}))

    def mentions(self):
        return [(m["tool"], m["line"]) for m in self.agent()["tool_mentions"]]

    def stale(self):
        return [s["target"] for s in self.agent()["stale_paths"]]

    def imports(self):
        return [i["target"] for i in self.agent()["imports"]]

    # 1 hooks
    def test_a_hook_script_named_with_the_project_dir_variable_is_read(self):
        self.write(".claude/hooks/x.sh", "#!/bin/sh\nuv run ruff check .\n")
        forms = ['"$CLAUDE_PROJECT_DIR"/.claude/hooks/x.sh', '${CLAUDE_PROJECT_DIR}/.claude/hooks/x.sh',
                 '$CLAUDE_PROJECT_DIR/.claude/hooks/x.sh', '"$CLAUDE_PROJECT_DIR/.claude/hooks/x.sh"',
                 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/x.sh"']
        for form in forms:
            self.settings(form)
            self.assertEqual([h["tools"] for h in self.agent()["hooks"]], [["ruff"]], form)
        self.settings("$OTHER_DIR/.claude/hooks/x.sh")
        self.assertEqual([h["tools"] for h in self.agent()["hooks"]], [[]])

    # 2 symlink
    def test_claude_md_linked_to_agents_md_is_read_once_and_loads_it(self):
        self.write("AGENTS.md", "# a\nRun ruff.\n")
        os.symlink("AGENTS.md", os.path.join(self.root, "CLAUDE.md"))
        info = self.agent()
        self.assertEqual([f["path"] for f in info["files"]], ["AGENTS.md"])
        self.assertEqual((info["agents_md"]["claude_roots"], info["agents_md"]["imported"]), (["CLAUDE.md"], True))
        self.assertEqual(self.mentions(), [("ruff", 2)])

    def test_two_different_files_are_both_read(self):
        self.write("AGENTS.md", "# a\n")
        self.write("CLAUDE.md", "# c\n")
        info = self.agent()
        self.assertEqual(([f["path"] for f in info["files"]], info["agents_md"]["imported"]),
                         (["AGENTS.md", "CLAUDE.md"], False))

    # 3 import resolution
    def test_an_import_is_resolved_from_its_own_folder_only(self):
        self.write("AGENTS.md", "# a\n")
        self.write(".claude/CLAUDE.md", "@AGENTS.md\n")
        info = self.agent()
        self.assertEqual([(i["target"], i["exists"]) for i in info["imports"]], [("AGENTS.md", False)])
        self.assertFalse(info["agents_md"]["imported"])
        self.write(".claude/CLAUDE.md", "@../AGENTS.md\n")
        self.assertTrue(self.agent()["agents_md"]["imported"])

    # 8 what an import is
    def test_decorators_scopes_and_names_are_not_imports(self):
        self.write("CLAUDE.md", "Use @pytest.fixture and @app.route. Install @types/node and @scope/pkg. Ask @alice.\n")
        self.assertEqual(self.imports(), [])

    def test_files_are_imports(self):
        self.write("CLAUDE.md", "@docs/guide.md @notes.txt @docs/a/b @./c.json @../d.yml\n")
        self.assertEqual(self.imports(), ["docs/guide.md", "notes.txt", "docs/a/b", "./c.json", "../d.yml"])

    # 6 stale paths
    def test_stale_path_needs_an_extension_or_a_trailing_slash(self):
        self.write("src/app.py", "x\n")
        self.write("AGENTS.md", "See `src/old.py`, `src/missing/`, `src/word`, `src/a/b`.\n")
        self.assertEqual(self.stale(), ["src/old.py", "src/missing/"])

    def test_a_stale_path_that_starts_an_existing_name_is_not_stale(self):
        self.write("docs/02-x.md", "x\n")
        self.write("AGENTS.md", "See `docs/02.md` and `docs/02-x.md` and `docs/03.md`; see `docs/02/`.\n")
        self.assertEqual(self.stale(), ["docs/02.md", "docs/03.md"])

    def test_a_negated_path_is_not_stale(self):
        self.write("src/app.py", "x\n")
        self.write("AGENTS.md", "Do not create `src/new.py`.\nNever touch `src/gone.py`.\nWork without `src/x.py`.\n"
                                "Do not. Edit `src/old.py`.\n")
        self.assertEqual(self.stale(), ["src/old.py"])

    # 7 mentions
    def test_a_negated_tool_is_not_a_mention(self):
        self.write("AGENTS.md", "Never use pylint.\nUse `flake8`. We do not run `mypy`.\nRun ruff, not flake8.\n")
        self.assertEqual(self.mentions(), [("flake8", 2), ("ruff", 3)])

    def test_a_chinese_negation_is_a_negation(self):
        self.write("AGENTS.md", "不对已有文件跑 `ruff format`。\n用 `mypy` 检查。\n")
        self.assertEqual(self.mentions(), [("mypy", 2)])

    def test_a_tool_of_several_words_needs_code_when_written_with_a_space(self):
        self.write("AGENTS.md", "Use the import linter.\nUse import-linter.\nRun `go vet` and `import linter`.\n")
        self.assertEqual(self.mentions(), [("go-vet", 3), ("import-linter", 2), ("import-linter", 3)])

    # nits
    def test_front_matter_block_scalars_and_continuation_lines_are_valid(self):
        for name, text in {
                "a": "---\ndescription: >\n  multi line\n  folded\npaths: [\"a/**\"]\n---\nx\n",
                "b": "---\ndescription: |-\n  one\n\n  two\npaths:\n  - \"a/**\"\n---\nx\n",
                "c": "---\ndescription: a long\n  plain value\npaths: \"a/**\"\n---\nx\n"}.items():
            self.write(".claude/rules/r.md", text)
            found = self.agent()["files"][0]["frontmatter"]
            self.assertEqual((name, found["status"], found["paths"]), (name, "ok", ["a/**"]))

    def test_front_matter_is_still_strict(self):
        self.write(".claude/rules/r.md", "---\ndescription: >\nnot indented\npaths: [\"a\"]\n---\nx\n")
        self.assertEqual(self.agent()["files"][0]["frontmatter"]["status"], "invalid")
        self.write(".claude/rules/r.md", "---\npaths:\n  - a\n  stray\n---\nx\n")
        self.assertEqual(self.agent()["files"][0]["frontmatter"]["status"], "invalid")

    def test_a_binary_instruction_file_is_skipped(self):
        self.write("AGENTS.md", "# a\n")
        self.write(".claude/rules/bin.md", "x\x00y\n")
        self.assertEqual([f["path"] for f in self.agent()["files"]], ["AGENTS.md"])


class Dependencies(Fixture):
    def sdks(self):
        return [s["sdk"] for s in self.sub(self.run_detect(), ".")["llm_sdks"]]

    def eval_tools(self):
        return [e["tool"] for e in self.run_detect()["evals"]]

    def test_keywords_test_paths_and_script_names_are_not_dependencies(self):
        self.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\nkeywords = ["openai", "llm"]\n'
                                     'dependencies = ["requests"]\n[project.scripts]\nevals = "x:y"\n'
                                     '[tool.pytest.ini_options]\ntestpaths = ["tests", "evals"]\n')
        self.write("main.py", "x = 1\n")
        self.assertEqual((self.sdks(), self.eval_tools()), ([], []))

    def test_dependency_places_are_read(self):
        self.write("pyproject.toml", '[project]\nname = "x"\ndependencies = [\n  "openai>=1",\n]\n')
        self.write("main.py", "x = 1\n")
        self.assertEqual(self.sdks(), ["openai"])

    def test_other_places_of_a_manifest_are_read(self):
        cases = {
            "pyproject.toml": ('[project.optional-dependencies]\nai = ["anthropic"]\n', "anthropic"),
            "pyproject.toml#2": ('[dependency-groups]\ndev = ["openai"]\n', "openai"),
            "pyproject.toml#3": ('[tool.poetry.dependencies]\npython = "^3.9"\nopenai = "^1"\n', "openai"),
            "pyproject.toml#4": ('[tool.poetry.group.dev.dependencies]\nanthropic = "*"\n', "anthropic"),
            "pyproject.toml#5": ('[tool.uv]\ndev-dependencies = ["openai"]\n', "openai"),
            "setup.cfg": ('[options]\ninstall_requires =\n    openai\n', "openai"),
            "Pipfile": ('[packages]\nopenai = "*"\n', "openai"),
            "tox.ini": ('[testenv]\ndeps =\n    pytest\n    anthropic\n', "anthropic"),
            "requirements.txt": ('# openai\nopenai==1.0  # llm\n', "openai"),
        }
        for name, (text, sdk) in sorted(cases.items()):
            self.write(name.split("#")[0], text)
            self.write("main.py", "x = 1\n")
            self.assertEqual(self.sdks(), [sdk], name)
            os.remove(os.path.join(self.root, name.split("#")[0]))

    def test_a_requirement_followed_by_a_comment_is_read(self):
        names = detect.python_dependency_names("openai>=1 # llm client\n  # anthropic\n", "requirements.txt")
        self.assertEqual(names, [("openai", 1)])


def llm_sub(**kw):
    return sub(llm_sdks=[{"sdk": "openai", "file": "pyproject.toml", "line": 1}], **kw)


class Evals(unittest.TestCase):
    def rule(self, rows):
        result = run(det([llm_sub()], rows=rows), hot())
        return [(r["level"], r["rule"]) for r in result["dimensions"] if r["id"] == "evals"][0], gap_ids(result)

    def test_a_ci_eval_row_is_evidence_by_itself(self):
        row = ci_row("promptfoo", "evals", "shared", pr=False, commands=["npx promptfoo eval -c x.yaml"])
        self.assertEqual(self.rule([row])[0], (2, "evals.2"))
        self.assertEqual(self.rule([dict(row, pull_request=True)])[0], (3, "evals.3"))

    def test_no_ci_eval_row_and_no_evidence_is_evals_0(self):
        level, gaps = self.rule([ci_row("pytest", "tests", "python")])
        self.assertEqual(level, (0, "evals.0"))
        self.assertIn("evals:.:evals.0", gaps)


def agent_info(**extra):
    base = {"files": [{"path": "AGENTS.md", "kind": "agents", "lines": 20, "chars": 400, "hops": 0, "counts": True,
                       "last_commit": "2026-06-01T00:00:00+00:00"}],
            "stack": {"heading": {"path": "AGENTS.md", "line": 3, "text": "Tech stack"}, "languages_named": ["python"],
                      "languages_missing": []},
            "decisions": {"pointers": [{"path": "AGENTS.md", "line": 9, "target": "docs/adr", "exists": True}],
                          "heading": None},
            "imports": [], "agents_md": {"paths": ["AGENTS.md"], "claude_roots": [], "imported": False},
            "local_tracked": [], "stale_paths": [], "tool_mentions": [], "hooks": []}
    base.update(extra)
    return base


class UnenforcedLanguage(unittest.TestCase):
    def gaps(self, tool, langs):
        info = agent_info(tool_mentions=[{"tool": tool, "path": "AGENTS.md", "line": 5, "how": "prose"}])
        result = run(det([sub(langs=langs)], agent_docs=info), hot())
        return [g for g in gap_ids(result) if ":unenforced:" in g]

    def test_a_tool_of_a_language_the_repository_has(self):
        self.assertEqual(self.gaps("ruff", ("python",)), ["agents:.:unenforced:ruff"])

    def test_a_tool_of_another_language_is_not_a_gap(self):
        self.assertEqual(self.gaps("eslint", ("python",)), [])

    def test_a_shared_tool_is_a_gap_in_any_language(self):
        self.assertEqual(self.gaps("gitleaks", ("python",)), ["agents:.:unenforced:gitleaks"])

    def test_gap_texts(self):
        info = agent_info(tool_mentions=[{"tool": "ruff", "path": "AGENTS.md", "line": 5, "how": "prose"}],
                          files=[dict(agent_info()["files"][0], lines=300)])
        result = run(det([sub()], agent_docs=info), hot())
        what = {g["id"]: g["what"] for g in result["gaps"]}
        self.assertIn("then delete the sentence", what["agents:.:unenforced:ruff"])
        self.assertIn("move procedures into skills and area-specific text into path-scoped rules",
                      what["agents:.:long-file:AGENTS.md"])


class RenderLayerOne(unittest.TestCase):
    def test_a_tier_2_recommendation_with_layer_1_shows_layer_1(self):
        findings = sample_findings(1)
        findings["recommendations"].append(dict(rec("extra:invalid-states"), layer=1))
        findings["reviews"] = {"review": {"findings": [
            {"path": "src/a.py", "line": 3, "what": "Parallel booleans.", "severity": "high", "lens": "shape"}]}}
        text = render.render(findings, sample_score())
        self.assertIn("### Layer 1: Codebase shape", text)
        block = text[text.index("### 2."):]
        self.assertIn("Layer: 1 Codebase shape", block[:block.index("Why:")])


if __name__ == "__main__":
    unittest.main()
