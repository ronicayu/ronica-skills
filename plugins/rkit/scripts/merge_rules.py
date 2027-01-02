"""The merge rules and the owner-approved orders: what a diff hits, and which changes of the values need the owner.

Pure functions: run.py holds the git, Taskgraph and decision parts.
"""

from __future__ import annotations

import re

DIFF = ("diff", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none", "-M", "-z")  # the git diff that the rules read
HOLD_PATHS = ["CODEOWNERS", "**/CODEOWNERS", ".github/workflows/**", ".gitlab-ci.yml", "**/.gitattributes", ".rkit.toml",
              ".rkit.local.toml", ".rkit", ".rkit/**", ".claude/rkit", ".claude/rkit/pr-manager.md", ".agentic-team.toml",
              ".agentic-team.local.toml", ".agentic-team", ".agentic-team/**", ".claude/agentic-team",
              ".claude/agentic-team/pr-manager.md", ".claude/settings*.json",
              ".claude/hooks/**", ".mcp.json", ".githooks/**", ".husky/**"]
JS_FAMILY = "{ts,tsx,mts,cts,js,jsx,mjs,cjs}"
TEST_GLOBS = ["**/test_*.py", "**/*_test.py", "**/conftest.py", "**/tests/**", "**/__tests__/**", "**/*_test.go",
              f"**/*.test.{JS_FAMILY}", f"**/*.spec.{JS_FAMILY}", "**/__snapshots__/**", "**/fixtures/**", "**/testdata/**"]
TEST_CONFIG = ["**/conftest.py", "**/pytest.ini", "**/tox.ini", "**/{jest,vitest,playwright}.config.*"]
SKIP = re.compile("|".join((  # an added line that switches a test off
    r"\bmark\.(?:skip|skipif|xfail)\b", r"@(?:\w+\.)*(?:skip|skipIf|skipUnless|expectedFailure)\b",  # pytest, unittest
    r"\b(?:skip|xfail|skipTest|SkipTest|importorskip)\s*\(",
    r"\.(?:only|todo|fixme|failing|fails|skipIf|runIf)\s*\(", r"\.(?:only|skip)\.\w",  # jest, vitest, playwright, mocha
    r"\b(?:xit|xtest|xdescribe|xcontext)\b", r"(?<![\w.])(?:fit|fdescribe|fcontext)\s*\(\s*[\"'`]",
    r"\.Skip(?:f|Now)?\s*\(",  # Go
    r"#\[\s*ignore\b", r"#\[\s*cfg_attr\([^\]]*\bignore\b")))  # Rust
LIMITS = ("max_files", "max_lines")
SETS = ("hold_paths", "test_globs")
LEVELS = ("none", "pr-manager", "any")  # who the standing orders let merge, from the strictest
MERGE_LINE = re.compile(r"^(?:\d+\.\s*)?MERGE:\s*(.*)$")
NAMES_PR_MANAGER = re.compile(r"\bpr[-_ ]?manager\b", re.IGNORECASE)


def merge_level(lines):
    """The level of the stripped lines of the standing orders: `pr-manager` when every MERGE: line names the pr-manager,
    `any` when one does not, `none` without one. A line with more words than `MERGE: pr-manager` (a date, a reason)
    takes the narrower level: the broader one would let `record` merge too."""
    found = [m.group(1) for line in lines if (m := MERGE_LINE.match(line))]
    if not found:
        return "none"
    return "pr-manager" if all(NAMES_PR_MANAGER.search(value) for value in found) else "any"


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


def test_edits(rules, entries, counts, patch):
    """The test files whose edit a verifier must judge, sorted: an existing test that loses lines (a binary file may), is
    deleted, gets a name that is no test or a line that switches a test off, and any new or changed test configuration.
    `patch(pathspecs)` gives the `git diff -U0 --no-color` of these files."""
    found, grown = set(), []
    for status, old, new in entries:
        config = [path for path in (old, new) if matches(path, TEST_CONFIG)]
        if config:
            found.add(config[0])
        elif status != "A" and matches(old, rules["test_globs"]):
            added, deleted = counts.get(old, (0, 0))
            if status in ("D", "T") or deleted != 0 or not matches(new, rules["test_globs"]):
                found.add(old)
            elif added:
                grown.append((old, new))

    def switched_off(files):
        raw = patch([f":(top,literal){path}" for path in sorted({path for pair in files for path in pair})])
        return any(SKIP.search(line) for line in re.findall(r"^\+(?!\+\+ )(.*)", raw, re.M))

    if grown and switched_off(grown):
        found.update(pair[0] for pair in grown if switched_off([pair]))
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
