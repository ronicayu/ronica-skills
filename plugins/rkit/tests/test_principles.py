"""The principles: every one that a text names exists, the index lists each, only the user can start one, no text loads one with
the Skill tool, and no text names the plugins that rkit replaced.
Run: "$PY" plugins/rkit/tests/run_parallel.py (all tests, in parallel)"""

import json
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SKILLS = os.path.join(PLUGIN, "skills")
METHODS = {"why", "how", "blast-radius"}
NOT_PRINCIPLES = {"manager", "principles", "setup", "standing-orders"}
SKIPPED = {"__pycache__", ".git", "node_modules"}
HISTORY = (os.path.join(PLUGIN, "CHANGELOG.md"), os.path.join(PLUGIN, "docs", "design"), os.path.join(PLUGIN, "docs", "audit"),
           os.path.join(PLUGIN, "model"))


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def texts(*suffixes):
    for folder, dirs, names in os.walk(PLUGIN):
        dirs[:] = [d for d in dirs if d not in SKIPPED]
        for name in names:
            path = os.path.join(folder, name)
            if name.endswith(suffixes) and not path.startswith(HISTORY) and path != os.path.abspath(__file__):
                yield os.path.relpath(path, PLUGIN), read(path)


def principles():
    return sorted(n for n in os.listdir(SKILLS) if os.path.isfile(os.path.join(SKILLS, n, "SKILL.md")) and n not in NOT_PRINCIPLES)


def loaded_with_the_skill_tool(text):
    """The principles that `text` tells an agent to load; the Skill tool refuses them, so the call would fail."""
    found = re.findall(r"[Ll]oad\s+`rkit:([a-z][a-z0-9-]*)`(?:\s+and\s+`rkit:([a-z][a-z0-9-]*)`)?", text)
    return [name for pair in found for name in pair if name in principles()]


class PrinciplesTest(unittest.TestCase):
    def test_every_named_skill_or_agent_exists(self):
        agents = {n[:-len(".md")] for n in os.listdir(os.path.join(PLUGIN, "agents"))}
        known = agents | NOT_PRINCIPLES | set(principles())
        for name, text in texts(".md", ".py", ".toml", ".txt"):
            with self.subTest(name):
                self.assertLessEqual(set(re.findall(r"(?<![\w.-])rkit:([a-z][a-z0-9-]*)(?![<a-z0-9-])", text)), known)

    def test_the_index_lists_every_principle_once(self):
        rows = re.findall(r"^\|.*\| `([a-z-]+)` \|$", read(os.path.join(SKILLS, "principles", "SKILL.md")), re.M)
        self.assertEqual(sorted(rows), principles())

    def test_a_principle_has_the_prefix_and_a_method_has_not(self):
        self.assertEqual({n for n in principles() if not n.startswith("principle-")}, METHODS)

    def test_only_the_user_starts_a_principle(self):
        for name in principles():
            with self.subTest(name):
                self.assertIn("\ndisable-model-invocation: true\n", read(os.path.join(SKILLS, name, "SKILL.md")).split("---\n")[1])

    def test_no_text_loads_a_principle_with_the_skill_tool(self):
        self.assertEqual(loaded_with_the_skill_tool("Load `rkit:how` and\n`rkit:why` with the Skill tool"), ["how", "why"])
        self.assertEqual(loaded_with_the_skill_tool("load `rkit:principles` with the Skill tool"), [])
        for name, text in texts(".md", ".py", ".txt"):
            with self.subTest(name):
                self.assertEqual(loaded_with_the_skill_tool(text), [])

    def test_no_text_names_a_plugin_that_rkit_replaced(self):
        for name, text in texts(".md", ".py", ".toml", ".txt"):
            if name in (os.path.join("scripts", "usage.py"), os.path.join("tests", "test_usage_rules.py")):
                continue  # they read transcripts from before the new name
            with self.subTest(name):
                self.assertEqual(re.findall(r"(?<![\w.-])principles:[a-z<]|agentic-team:(?!hold\b)[a-z<]", text), [])

    def test_the_marketplace_lists_the_version_of_the_manifest(self):
        market = json.loads(read(os.path.join(os.path.dirname(os.path.dirname(PLUGIN)), ".claude-plugin", "marketplace.json")))
        listed = {p["name"]: p.get("version") for p in market["plugins"]}
        self.assertEqual(listed["rkit"], json.loads(read(os.path.join(PLUGIN, ".claude-plugin", "plugin.json")))["version"])


if __name__ == "__main__":
    unittest.main()
