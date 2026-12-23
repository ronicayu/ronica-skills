"""The merge rules and the owner-approved orders: what a diff hits, and which changes of the values need the owner.

Pure functions: run.py holds the git, Taskgraph and decision parts.
"""

from __future__ import annotations

import re

DIFF = ("diff", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none", "-M", "-z")  # the git diff that the rules read
HOLD_PATHS = ["CODEOWNERS", "**/CODEOWNERS", ".github/workflows/**", "**/.gitattributes", ".agentic-team.toml",
              ".agentic-team.local.toml", ".agentic-team/**", ".claude/settings*.json", ".claude/hooks/**", ".githooks/**",
              ".husky/**"]
JS_FAMILY = "{ts,tsx,mts,cts,js,jsx,mjs,cjs}"
TEST_GLOBS = ["**/test_*.py", "**/*_test.py", "**/conftest.py", "**/tests/**", "**/__tests__/**", "**/*_test.go",
              f"**/*.test.{JS_FAMILY}", f"**/*.spec.{JS_FAMILY}", "**/__snapshots__/**", "**/fixtures/**", "**/testdata/**"]
TEST_CONFIG = ["**/conftest.py", "**/pytest.ini", "**/tox.ini", "**/{jest,vitest,playwright}.config.*"]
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


def parse_counts(raw):
    """{old path: (added, deleted)} lines of `git diff --numstat -z -M`; (None, None) for a binary file."""
    parts = raw.split("\0")
    found, i = {}, 0
    while i + 1 < len(parts):
        added, deleted, path = parts[i].split("\t", 2)
        counts = tuple(int(n) if n.isdigit() else None for n in (added, deleted))
        if path:
            found[path] = counts
            i += 1
        else:  # a rename: its old and its new path follow
            found[parts[i + 1]] = counts
            i += 3
    return found


def hits(rules, entries, counts):
    """The rules that hold a diff for the owner, one stable string each, sorted."""
    found = {f"hold path {path}" for _, old, new in entries for path in (old, new) if matches(path, rules["hold_paths"])}
    if rules["max_files"] and len(entries) > rules["max_files"]:
        found.add("more files than max_files")
    if rules["max_lines"] and sum(n or 0 for pair in counts.values() for n in pair) > rules["max_lines"]:
        found.add("more lines than max_lines")
    return sorted(found)


def test_edits(rules, entries, counts):
    """The existing tests whose edit a verifier must judge, sorted: one that loses lines (a binary file may), is deleted or
    gets a name that is no test, and an existing test configuration that changes at all."""
    found = set()
    for status, old, new in entries:
        if status not in ("M", "D", "R", "T"):
            continue
        if matches(old, TEST_CONFIG) or matches(old, rules["test_globs"]) and (
                status in ("D", "T") or counts.get(old, (0, 0))[1] != 0 or not matches(new, rules["test_globs"])):
            found.add(old)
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
                                             "test_globs": sorted(TEST_GLOBS), "max_files": 0, "max_lines": 0}}
