"""Tests for the Claude Code loading rules in the `agents` dimension: detect.py facts and score.py gaps.

Fixture repositories are made in temporary directories; score.py rules are fed with inline detect JSON.

Run: python -m unittest discover -s plugins/repo-healthcheck/tests
"""

import json
import os
import unittest

from test_detect import Fixture, detect, git
from test_score import ci_row, det, gap_ids, hot, run, sub

NOW_FILE = "2026-06-01T00:00:00+00:00"


def code(lines):
    return "".join("x = 1\n" for _ in range(lines))


class Facts(Fixture):
    def agent(self):
        return self.run_detect()["agent_docs"]

    def kinds(self):
        return [(f["path"], f["kind"], f["counts"]) for f in self.agent()["files"]]

    def imports(self):
        return [(i["path"], i["target"], i["kind"], i["exists"]) for i in self.agent()["imports"]]

    def test_local_file_and_rules_are_read_in_order(self):
        self.write("AGENTS.md", "# a\n")
        self.write("CLAUDE.local.md", "# l\n")
        self.write(".claude/rules/b.md", "# b\n")
        self.write(".claude/rules/a/c.md", "# c\n")
        self.assertEqual(self.kinds(), [("AGENTS.md", "agents", True), ("CLAUDE.local.md", "local", True),
                                        (".claude/rules/a/c.md", "rule", True), (".claude/rules/b.md", "rule", True)])

    def test_a_scoped_rule_does_not_count_and_an_unscoped_rule_does(self):
        self.write("app.py", code(40))
        self.write(".claude/rules/py.md", "---\npaths:\n  - \"src/**/*.py\"\n---\n## Tech stack\n\nPython. `docs/adr/`\n")
        self.write("docs/adr/0001.md", "# 1\n")
        info = self.agent()
        self.assertEqual([(f["scope"], f["counts"]) for f in info["files"]], [("scoped", False)])
        self.assertIsNone(info["stack"]["heading"])
        self.assertEqual(info["decisions"]["pointers"], [])
        self.write(".claude/rules/py.md", "## Tech stack\n\nPython. `docs/adr/`\n")
        info = self.agent()
        self.assertEqual([(f["scope"], f["counts"]) for f in info["files"]], [("unscoped", True)])
        self.assertEqual(info["stack"]["heading"]["path"], ".claude/rules/py.md")
        self.assertEqual(len(info["decisions"]["pointers"]), 1)

    def test_a_file_imported_only_by_a_scoped_rule_does_not_count(self):
        self.write(".claude/rules/py.md", "---\npaths: [\"*.py\"]\n---\n@../../docs/stack.md\n")
        self.write("docs/stack.md", "## Tech stack\n")
        info = self.agent()
        self.assertEqual([(f["path"], f["counts"]) for f in info["files"]],
                         [(".claude/rules/py.md", False), ("docs/stack.md", False)])

    def test_imports_are_followed_for_4_hops_not_5(self):
        self.write("AGENTS.md", "@a1.md\n")
        for i in range(1, 6):
            self.write("a%d.md" % i, "@a%d.md\n" % (i + 1) if i < 6 else "x\n")
        self.write("a6.md", "x\n")
        paths = [f["path"] for f in self.agent()["files"]]
        self.assertEqual(paths, ["AGENTS.md", "a1.md", "a2.md", "a3.md", "a4.md"])
        self.assertEqual([i["hops"] for i in self.agent()["imports"]], [1, 2, 3, 4])

    def test_a_quoted_import_and_a_mention_are_not_imports(self):
        self.write("CLAUDE.md", "Write @\"docs/a.md\" or ask @alice, mail bot@example.com. Real: @docs/b.md\n")
        self.write("docs/a.md", "a\n")
        self.write("docs/b.md", "b\n")
        self.assertEqual(self.imports(), [("CLAUDE.md", "docs/b.md", "repo", True)])

    def test_import_kinds(self):
        self.write("CLAUDE.md", "@~/.claude/me.md\n@/etc/rules.md\n@missing/x.md\n@docs/a.md\n")
        self.write("docs/a.md", "a\n")
        self.assertEqual(self.imports(), [("CLAUDE.md", "~/.claude/me.md", "home", None),
                                          ("CLAUDE.md", "/etc/rules.md", "absolute", None),
                                          ("CLAUDE.md", "missing/x.md", "repo", False),
                                          ("CLAUDE.md", "docs/a.md", "repo", True)])

    def test_agents_md_imported_through_another_file(self):
        self.write("AGENTS.md", "# a\n")
        self.write("CLAUDE.md", "@docs/shared.md\n")
        self.write("docs/shared.md", "@../AGENTS.md\n")
        info = self.agent()
        self.assertEqual((info["agents_md"]["paths"], info["agents_md"]["imported"]), (["AGENTS.md"], True))

    def test_agents_md_not_imported(self):
        self.write("AGENTS.md", "# a\n")
        self.write("CLAUDE.md", "# c\n")
        info = self.agent()
        self.assertEqual((info["agents_md"]["claude_roots"], info["agents_md"]["imported"]), (["CLAUDE.md"], False))

    def test_frontmatter_status(self):
        cases = {"ok": "---\npaths:\n  - \"a/**\"\n---\nx\n", "none": "x\n",
                 "ok2": "---\ndescription: d\n---\nx\n",
                 "alias": "---\npaths: **/*.py\n---\nx\n",
                 "quote": "---\npaths: [\"a\n---\nx\n",
                 "open": "---\npaths:\n  - a\nx\n",
                 "empty": "---\npaths:\n---\nx\n"}
        want = {"ok": "ok", "none": "none", "ok2": "ok", "alias": "invalid", "quote": "invalid", "open": "invalid",
                "empty": "invalid"}
        for name, text in sorted(cases.items()):
            self.write(".claude/rules/r.md", text)
            self.assertEqual(self.agent()["files"][0]["frontmatter"]["status"], want[name], name)

    def test_long_file_facts(self):
        self.write("AGENTS.md", "x\n" * 201)
        info = self.agent()["files"][0]
        self.assertEqual((info["lines"], info["chars"]), (201, 402))

    def test_local_file_tracked_by_git(self):
        self.write("CLAUDE.local.md", "# l\n")
        git(self.root, "init", "-q")
        self.assertEqual(self.agent()["local_tracked"], [])
        git(self.root, "add", "-f", "CLAUDE.local.md")
        git(self.root, "commit", "-q", "-m", "x")
        self.assertEqual(self.agent()["local_tracked"], ["CLAUDE.local.md"])

    def test_local_file_ignored_by_git_is_not_read(self):
        self.write("CLAUDE.local.md", "# l\n")
        self.write(".gitignore", "CLAUDE.local.md\n")
        git(self.root, "init", "-q")
        self.assertEqual(self.agent()["files"], [])
        self.assertEqual(self.agent()["local_tracked"], [])

    def test_stale_path(self):
        self.write("docs/adr/0001.md", "# 1\n")
        self.write("src/app.py", "x\n")
        self.write("AGENTS.md", "Run `src/app.py`, then `src/old.py` and `docs/adr/0002.md`, `nodir/x.py`, "
                                "`a/b c`, `https://x/y/z`. Fix `src/gone.py:12`.\n```\n`src/inblock.py`\n```\n")
        got = [(s["line"], s["target"]) for s in self.agent()["stale_paths"]]
        self.assertEqual(got, [(1, "src/old.py"), (1, "src/gone.py")])

    def test_a_decisions_pointer_is_not_a_stale_path(self):
        self.write("docs/x.md", "x\n")
        self.write("AGENTS.md", "Decisions are in `docs/adr/`.\n")
        self.assertEqual(self.agent()["stale_paths"], [])
        self.assertEqual(len(self.agent()["decisions"]["pointers"]), 1)

    def test_tool_mentions_in_prose_code_and_fences(self):
        self.write("AGENTS.md", "Use ruff for lint. Run `mypy .` too.\n\nI like black coffee.\n\n"
                                "```\nbandit -r .\n```\nRun `black .`\n")
        got = [(m["tool"], m["line"], m["how"]) for m in self.agent()["tool_mentions"]]
        self.assertEqual(got, [("black", 8, "code"), ("mypy", 1, "code"), ("ruff", 1, "prose")])

    def test_a_tool_in_an_imported_file_is_not_a_mention(self):
        self.write("AGENTS.md", "@docs/t.md\n")
        self.write("docs/t.md", "Use ruff.\n")
        self.assertEqual(self.agent()["tool_mentions"], [])

    def test_claude_hooks(self):
        self.write("AGENTS.md", "# a\n")
        self.write(".claude/settings.json", json.dumps({"hooks": {"PostToolUse": [
            {"matcher": "Edit", "hooks": [{"type": "command", "command": "ruff check ."}]}]}}, indent=2))
        hooks = self.agent()["hooks"]
        self.assertEqual([(h["event"], h["command"], h["tools"]) for h in hooks],
                         [("PostToolUse", "ruff check .", ["ruff"])])


def agent_info(files=None, **extra):
    base = {"files": files if files is not None else [
        {"path": "AGENTS.md", "kind": "agents", "lines": 20, "chars": 400, "hops": 0, "counts": True,
         "last_commit": NOW_FILE}],
        "stack": {"heading": {"path": "AGENTS.md", "line": 3, "text": "Tech stack"}, "languages_named": ["python"],
                  "languages_missing": []},
        "decisions": {"pointers": [{"path": "AGENTS.md", "line": 9, "target": "docs/adr", "exists": True}],
                      "heading": None},
        "imports": [], "agents_md": {"paths": ["AGENTS.md"], "claude_roots": [], "imported": False},
        "local_tracked": [], "stale_paths": [], "tool_mentions": [], "hooks": []}
    base.update(extra)
    return base


def scored(info, rows=(), authors=3, **kw):
    return run(det([sub()], rows=rows, agent_docs=info, **kw), hot(authors=authors))


def agent_gaps(result):
    return [g for g in gap_ids(result) if g.startswith("agents:")]


class Gaps(unittest.TestCase):
    def gap(self, result, gap_id):
        return [g for g in result["gaps"] if g["id"] == gap_id][0]

    def test_agents_md_not_loaded(self):
        info = agent_info(agents_md={"paths": ["AGENTS.md"], "claude_roots": ["CLAUDE.md"], "imported": False})
        result = scored(info)
        self.assertEqual(agent_gaps(result), ["agents:.:agents-md-not-loaded"])
        gap = self.gap(result, "agents:.:agents-md-not-loaded")
        self.assertEqual((gap["effort"], gap["layer"]), ("enforce", 7))
        self.assertIn("@AGENTS.md", gap["what"])

    def test_agents_md_not_loaded_names_the_import_relative_to_the_claude_file(self):
        info = agent_info(agents_md={"paths": ["AGENTS.md"], "claude_roots": [".claude/CLAUDE.md"], "imported": False})
        self.assertIn("`@../AGENTS.md`", self.gap(scored(info), "agents:.:agents-md-not-loaded")["what"])

    def test_agents_md_not_loaded_boundaries(self):
        for agents_md in ({"paths": ["AGENTS.md"], "claude_roots": ["CLAUDE.md"], "imported": True},
                          {"paths": ["AGENTS.md"], "claude_roots": [], "imported": False},
                          {"paths": [], "claude_roots": ["CLAUDE.md"], "imported": False}):
            self.assertEqual(agent_gaps(scored(agent_info(agents_md=agents_md))), [])

    def test_a_loading_gap_does_not_change_the_level(self):
        clean = scored(agent_info())
        busy = scored(agent_info(agents_md={"paths": ["AGENTS.md"], "claude_roots": ["CLAUDE.md"], "imported": False},
                                 local_tracked=["CLAUDE.local.md"]))
        level = lambda r: [(d["level"], d["rule"]) for d in r["dimensions"] if d["id"] == "agents"]
        self.assertEqual(level(clean), level(busy))

    def test_broken_import(self):
        broken = {"path": "CLAUDE.md", "line": 2, "target": "docs/x.md", "kind": "repo", "resolved": None,
                  "exists": False, "hops": 1}
        good = dict(broken, target="docs/y.md", exists=True, resolved="docs/y.md")
        result = scored(agent_info(imports=[broken, good]))
        self.assertEqual(agent_gaps(result), ["agents:.:broken-import:docs/x.md"])
        self.assertEqual(self.gap(result, agent_gaps(result)[0])["effort"], "enforce")

    def test_external_import_team_and_solo(self):
        item = {"path": "CLAUDE.md", "line": 2, "target": "~/.claude/me.md", "kind": "home", "resolved": None,
                "exists": None, "hops": 1}
        info = agent_info(imports=[item])
        team = scored(info)
        self.assertEqual(agent_gaps(team), ["agents:.:external-import:home/.claude/me.md"])
        solo = scored(info, authors=1)
        self.assertEqual(agent_gaps(solo), [])
        self.assertIn("agents:.:external-import:home/.claude/me.md", [n["id"] for n in solo["not_applicable"]])
        item["kind"], item["target"] = "absolute", "/etc/x.md"
        self.assertEqual(agent_gaps(scored(agent_info(imports=[item]))), ["agents:.:external-import:/etc/x.md"])

    def test_rule_frontmatter(self):
        bad = {"path": ".claude/rules/r.md", "kind": "rule", "lines": 5, "chars": 50, "hops": 0, "counts": True,
               "scope": "unscoped", "frontmatter": {"status": "invalid", "paths": [], "reason": "unclosed", "line": 1},
               "last_commit": NOW_FILE}
        ok = dict(bad, path=".claude/rules/s.md", frontmatter={"status": "ok", "paths": ["a/**"], "reason": None,
                                                                 "line": 1})
        files = agent_info()["files"]
        result = scored(agent_info(files=files + [bad, ok]))
        self.assertEqual(agent_gaps(result), ["agents:.:rule-frontmatter:.claude/rules/r.md"])

    def test_long_file_lines(self):
        for lines, expect in ((200, []), (201, ["agents:.:long-file:AGENTS.md"])):
            files = [dict(agent_info()["files"][0], lines=lines, chars=lines * 10)]
            self.assertEqual(agent_gaps(scored(agent_info(files=files))), expect)

    def test_long_file_chars(self):
        for chars, expect in ((40000, []), (40001, ["agents:.:long-file:AGENTS.md"])):
            files = [dict(agent_info()["files"][0], lines=10, chars=chars)]
            self.assertEqual(agent_gaps(scored(agent_info(files=files))), expect)

    def test_an_imported_file_over_200_lines_is_not_long_by_lines(self):
        files = agent_info()["files"] + [{"path": "docs/big.md", "kind": "import", "lines": 900, "chars": 9000,
                                          "hops": 1, "counts": True, "imported_by": "AGENTS.md", "last_commit": NOW_FILE}]
        self.assertEqual(agent_gaps(scored(agent_info(files=files))), [])
        files[1]["chars"] = 40001
        self.assertEqual(agent_gaps(scored(agent_info(files=files))), ["agents:.:long-file:docs/big.md"])

    def test_local_committed(self):
        self.assertEqual(agent_gaps(scored(agent_info(local_tracked=["CLAUDE.local.md"]))),
                         ["agents:.:local-committed"])
        self.assertEqual(agent_gaps(scored(agent_info(local_tracked=[]))), [])

    def test_stale_path(self):
        item = {"path": "AGENTS.md", "line": 4, "target": "src/old.py"}
        result = scored(agent_info(stale_paths=[item]))
        self.assertEqual(agent_gaps(result), ["agents:.:stale-path:src/old.py"])
        self.assertEqual(self.gap(result, agent_gaps(result)[0])["effort"], "enforce")
        self.assertEqual(agent_gaps(scored(agent_info(stale_paths=[]))), [])

    def test_unenforced_tool(self):
        mention = [{"tool": "ruff", "path": "AGENTS.md", "line": 5, "how": "prose"}]
        self.assertEqual(agent_gaps(scored(agent_info(tool_mentions=mention))), ["agents:.:unenforced:ruff"])

    def test_a_blocking_ci_row_enforces_the_tool(self):
        mention = [{"tool": "ruff", "path": "AGENTS.md", "line": 5, "how": "prose"}]
        self.assertEqual(agent_gaps(scored(agent_info(tool_mentions=mention),
                                           rows=[ci_row("ruff", "lint", "python")])), [])

    def test_a_non_blocking_ci_row_does_not_enforce_the_tool(self):
        mention = [{"tool": "ruff", "path": "AGENTS.md", "line": 5, "how": "prose"}]
        self.assertEqual(agent_gaps(scored(agent_info(tool_mentions=mention),
                                           rows=[ci_row("ruff", "lint", "python", nb=True)])),
                         ["agents:.:unenforced:ruff"])

    def test_a_hook_enforces_the_tool(self):
        mention = [{"tool": "ruff", "path": "AGENTS.md", "line": 5, "how": "prose"}]
        hook = {"file": ".claude/settings.json", "line": 3, "event": "PostToolUse", "command": "ruff check .",
                "tools": ["ruff"]}
        self.assertEqual(agent_gaps(scored(agent_info(tool_mentions=mention, hooks=[hook]))), [])

    def test_no_loading_gaps_without_instruction_files(self):
        result = scored(agent_info(files=[], tool_mentions=[{"tool": "ruff", "path": "x", "line": 1, "how": "code"}],
                                   local_tracked=["CLAUDE.local.md"]))
        self.assertEqual(agent_gaps(result), ["agents:.:agents.0"])


if __name__ == "__main__":
    unittest.main()
