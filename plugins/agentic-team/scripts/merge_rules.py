"""The merge rules and the owner-approved orders: what a diff hits, and which changes of the values need the owner.

Pure functions: run.py holds the git, Taskgraph and decision parts.
"""

from __future__ import annotations

import re

HOLD_PATHS = ["CODEOWNERS", "**/CODEOWNERS", ".github/workflows/**", "**/migrations/**", "**/.gitattributes", ".agentic-team.toml",
              ".agentic-team.local.toml", ".agentic-team/**", ".claude/**", ".githooks/**", ".husky/**"]
JS_FAMILY = "{ts,tsx,mts,cts,js,jsx,mjs,cjs}"
TEST_GLOBS = ["**/test_*.py", "**/*_test.py", "**/conftest.py", "**/tests/**", "**/__tests__/**", "**/*_test.go",
              f"**/*.test.{JS_FAMILY}", f"**/*.spec.{JS_FAMILY}", "**/__snapshots__/**", "**/fixtures/**", "**/testdata/**"]
TEST_CONFIG = ["**/conftest.py", "**/pytest.ini", "**/tox.ini", "**/{jest,vitest,playwright}.config.*"]  # one that is added bends tests too
MAX_FILES, MAX_LINES = 25, 800
LIMITS = ("max_files", "max_lines")
SETS = ("hold_paths", "test_globs")
LEVELS = ("none", "pr-manager", "any")  # who the standing orders let merge, from the strictest
MERGE_LINE = re.compile(r"^(?:\d+\.\s*)?MERGE:\s*(.*)$")


def merge_level(lines):
    """The level of the stripped lines of the standing orders: `any` with a MERGE: line, `pr-manager` when every one
    is exactly `MERGE: pr-manager`, else `none`."""
    found = [m.group(1) for line in lines if (m := MERGE_LINE.match(line))]
    if not found:
        return "none"
    return "pr-manager" if set(found) == {"pr-manager"} else "any"


def expand_braces(pattern):
    m = re.search(r"\{([^{}]*)\}", pattern)
    if not m:
        return [pattern]
    return [p for part in m.group(1).split(",")
            for p in expand_braces(pattern[:m.start()] + part + pattern[m.end():])]


def glob_regex(pattern):
    """A glob over a whole repository path: `**/` is any folders (or none), `**` anything, `*` and `?` stay in one name."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return "".join(out)


def matches(path, globs):
    return any(re.fullmatch(glob_regex(p), path, re.S) for g in globs for p in expand_braces(g))


def tests_allowed(value):
    """The globs that a task's `tests_may_change` meta allows: true is every test, else a list or a comma-separated
    string of globs."""
    if value is True or str(value).strip().lower() in ("true", "yes"):
        return ["**"]
    if isinstance(value, str):
        value = value.split(",")
    return [str(v).strip() for v in value if str(v).strip()] if isinstance(value, list) else []


def parse_names(raw):
    """[(status letter, old path, new path)] of `git diff --name-status -z -M`."""
    parts = raw.split("\0")
    found, i = [], 0
    while i + 1 < len(parts):
        status = parts[i][:1]
        if status in ("R", "C"):
            found.append((status, parts[i + 1], parts[i + 2]))
            i += 3
        else:
            found.append((status, parts[i + 1], parts[i + 1]))
            i += 2
    return found


def count_lines(raw):
    """The added plus deleted lines of `git diff --numstat -z -M`; a binary file counts none."""
    total = 0
    for record in raw.split("\0"):
        fields = record.split("\t")
        if len(fields) == 3:  # a rename's two paths follow as records of their own, with no tab
            total += sum(int(f) for f in fields[:2] if f.isdigit())
    return total


def hits(rules, entries, lines, allowed=()):
    """The rules that a diff matches, one stable string each, sorted."""
    found = set()
    for status, old, new in entries:
        for path in {old, new}:
            if matches(path, rules["hold_paths"]):
                found.add(f"hold path {path}")
            if matches(path, TEST_CONFIG) and not matches(path, allowed):
                found.add(f"test configuration {path}")
        if status in ("M", "D", "R", "T") and matches(old, rules["test_globs"]) and not matches(old, [*allowed, *TEST_CONFIG]):
            found.add(f"existing test {old}")
    if rules["max_files"] and len(entries) > rules["max_files"]:
        found.add("more files than max_files")
    if rules["max_lines"] and lines > rules["max_lines"]:
        found.add("more lines than max_lines")
    return sorted(found)


def rules_values(section):
    return {"enabled": bool(section["enabled"]), **{k: sorted(set(section[k])) for k in SETS},
            **{k: section[k] for k in LIMITS}}


def stricter_limit(a, b):
    """0 turns a limit off, so it is the loosest value."""
    return min(a, b) if a and b else a or b


def apply(approved, current):
    """The values in force: `current` where it is as strict as `approved` or stricter, else `approved`. A table that
    was approved as off has nothing to loosen. `pr_manager` (a pr-manager that merges without a MERGE: line) stays while
    other MERGE: lines come and go, and ends when `MERGE: pr-manager`, which says the same, is in force."""
    level = min(approved["merge"], current["merge"], key=LEVELS.index)
    old, new = approved["merge_rules"], current["merge_rules"]
    if not old["enabled"]:
        rules = new
    else:
        rules = {"enabled": True, **{k: sorted(set(old[k]) | set(new[k])) for k in SETS},
                 **{k: stricter_limit(old[k], new[k]) for k in LIMITS}}
    return {"merge": level, "merge_rules": rules, "pr_manager": level != "pr-manager" and approved.get("pr_manager") is True}


def loosened(effective, current):
    """[(field, value in force, value the files ask for)] that wait for the owner."""
    found = []
    if current["merge"] != effective["merge"]:
        found.append(("MERGE:", effective["merge"], current["merge"]))
    for key, value in current["merge_rules"].items():
        if value != effective["merge_rules"][key]:
            found.append((f"[merge_rules] {key}", effective["merge_rules"][key], value))
    return found


def valid(values):
    """True for stored values that `apply` can read."""
    rules = values.get("merge_rules") if isinstance(values, dict) else None
    return isinstance(rules, dict) and values.get("merge") in LEVELS and {"enabled", *SETS, *LIMITS} <= set(rules)


def strictest():
    """What holds when the approved values cannot be read: nothing may merge, and the default rules apply."""
    return {"merge": "none", "merge_rules": {"enabled": True, "hold_paths": sorted(HOLD_PATHS),
                                             "test_globs": sorted(TEST_GLOBS), "max_files": MAX_FILES,
                                             "max_lines": MAX_LINES}}


def codeowners(hold_paths, owner):
    """CODEOWNERS lines for the hold paths. CODEOWNERS has no braces, and a leading `/` anchors a path at the root."""
    lines = ["# agentic-team hold paths: the host asks these owners to review them"]
    for glob in hold_paths:
        for pattern in expand_braces(glob):
            if pattern.endswith("/**"):
                pattern = pattern[:-2]
            if not pattern.startswith("**/"):
                pattern = "/" + pattern
            line = f"{pattern.replace(' ', chr(92) + ' ')} {owner}"
            if line not in lines:
                lines.append(line)
    return "\n".join(lines) + "\n"
