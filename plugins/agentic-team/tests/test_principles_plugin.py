"""The principles plugin and agentic-team's dependency on it: every principle agentic-team names by `principles:<name>`
exists, the index lists every principle, no text loads a principle as a skill, no file still names a moved skill by its old path or name, and the declared version range is satisfied.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import json
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
PRINCIPLES = os.path.join(os.path.dirname(PLUGIN), "principles")

MOVED = ("why", "how", "prove-it-works", "explain-the-number", "long-term-right", "foundational-thinking",
         "make-operations-idempotent", "exhaust-the-design-space", "decision-forks", "blast-radius")
TEXT_SUFFIXES = (".md", ".py", ".toml", ".json", ".sh", ".mmd", ".js", ".mjs")
SKILLS = ("principles", "project-foundation")
REFERENCES = os.path.join(PRINCIPLES, "skills", "principles", "references")
SKIPPED = {"__pycache__", ".git", "node_modules"}


def plugin_files(*suffixes):
    for folder, dirs, names in os.walk(PLUGIN):
        dirs[:] = [d for d in dirs if d not in SKIPPED]
        for name in names:
            if name.endswith(suffixes or TEXT_SUFFIXES):
                yield os.path.join(folder, name)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def principle_file(name):
    if name in SKILLS:
        return os.path.join(PRINCIPLES, "skills", name, "SKILL.md")
    return os.path.join(REFERENCES, f"{name}.md")


def loads_a_principle_as_a_skill(text):
    """The principles that `text` tells an agent to load with the Skill tool; they are files, so the call would fail."""
    found = re.findall(r"[Ll]oad\s+`principles:([a-z][a-z0-9-]*)`(?:\s+and\s+`principles:([a-z][a-z0-9-]*)`)?", text)
    return [name for pair in found for name in pair if name and name not in SKILLS]


def old_names():
    """Each moved skill's earlier path or name: the `principle-` prefix for seven, the `skills/` folder for all."""
    prefixed = {"prove-it-works", "explain-the-number", "long-term-right", "foundational-thinking",
                "make-operations-idempotent", "exhaust-the-design-space", "decision-forks"}
    return [f"skills/{n}" for n in MOVED] + [f"principle-{n}" for n in sorted(prefixed)]


class PrinciplesPluginTest(unittest.TestCase):
    def test_every_named_principle_exists(self):
        named = {}
        for path in plugin_files(".md", ".py", ".toml"):
            for name in re.findall(r"principles:([a-z][a-z0-9-]*)", read(path)):
                named.setdefault(name, path)
        self.assertTrue(named)
        for name, path in sorted(named.items()):
            with self.subTest(name):
                self.assertTrue(os.path.isfile(principle_file(name)),
                                f"{os.path.relpath(path, PLUGIN)} names principles:{name}, which the plugin does not ship")

    def test_the_index_lists_every_principle_once(self):
        rows = re.findall(r"^\|.*\| `([a-z-]+)` \|$", read(principle_file("principles")), re.M)
        self.assertEqual(sorted(rows), sorted(n[:-len(".md")] for n in os.listdir(REFERENCES)))

    def test_no_text_loads_a_principle_as_a_skill(self):
        self.assertEqual(loads_a_principle_as_a_skill("Load `principles:how` and\n`principles:why` with the Skill tool"), ["how", "why"])
        self.assertEqual(loads_a_principle_as_a_skill("load `principles:principles` with the Skill tool"), [])
        own = os.path.abspath(__file__)
        history = (os.path.join(PLUGIN, "CHANGELOG.md"), os.path.join(PLUGIN, "docs", "design"), os.path.join(PLUGIN, "docs", "audit"))
        for path in plugin_files(".md", ".py", ".txt"):
            if os.path.abspath(path) != own and not path.startswith(history):
                with self.subTest(os.path.relpath(path, PLUGIN)):
                    self.assertEqual(loads_a_principle_as_a_skill(read(path)), [])

    def test_no_file_names_a_moved_skill_by_its_old_path_or_name(self):
        own = os.path.abspath(__file__)
        history = (os.path.join(PLUGIN, "CHANGELOG.md"), os.path.join(PLUGIN, "docs", "design"), os.path.join(PLUGIN, "docs", "audit"))
        for path in plugin_files():
            if os.path.abspath(path) == own or path.startswith(history):
                continue
            text = read(path)
            for old in old_names():
                with self.subTest(os.path.relpath(path, PLUGIN), old=old):
                    pattern = r"(?<![A-Za-z0-9_.-])" + re.escape(old) + r"(?![A-Za-z0-9-])"
                    hits = re.findall(pattern, text)
                    self.assertEqual(hits, [], f"{os.path.relpath(path, PLUGIN)} still names {old}")

    def test_the_manifest_declares_a_principles_range_that_the_plugin_satisfies(self):
        manifest = json.loads(read(os.path.join(PLUGIN, ".claude-plugin", "plugin.json")))
        declared = [d for d in manifest["dependencies"] if isinstance(d, dict) and d.get("name") == "principles"]
        self.assertEqual(len(declared), 1)
        match = re.fullmatch(r"\^(\d+)\.(\d+)(?:\.(\d+))?", declared[0]["version"])
        self.assertIsNotNone(match, declared[0]["version"])
        floor = tuple(int(g or 0) for g in match.groups())
        have = json.loads(read(os.path.join(PRINCIPLES, ".claude-plugin", "plugin.json")))["version"]
        version = tuple(int(x) for x in have.split("."))
        self.assertGreaterEqual(version, floor)
        self.assertEqual(version[0], floor[0], "a caret range stays inside one major version")

    def test_the_marketplace_lists_both_plugins_at_the_versions_of_their_manifests(self):
        market = json.loads(read(os.path.join(os.path.dirname(os.path.dirname(PLUGIN)), ".claude-plugin", "marketplace.json")))
        listed = {p["name"]: p.get("version") for p in market["plugins"]}
        for name, folder in (("agentic-team", PLUGIN), ("principles", PRINCIPLES)):
            with self.subTest(name):
                manifest = json.loads(read(os.path.join(folder, ".claude-plugin", "plugin.json")))
                self.assertEqual(listed[name], manifest["version"])


if __name__ == "__main__":
    unittest.main()
