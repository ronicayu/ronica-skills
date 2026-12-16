#!/usr/bin/env python3
"""Levels, gaps and changes for the repo-healthcheck skill: the rules of references/dimensions.md as code.

    score.py --detect D.json --hotspots H.json [--ghfacts G.json] [--tier1 T.json]
             [--decisions decisions.json] [--previous OLD-score.json] [--now YYYY-MM-DD]
             -o score.json
    score.py decide GAP_ID (--dismiss | --later | --done) --reason TEXT [--file decisions.json] [--date YYYY-MM-DD]

The model never sets a tier 0 level. This script reads the JSON of detect.py,
hotspots.py and ghfacts.py (see their docstrings for the shapes) and applies every
rule of dimensions.md. The same inputs give the same bytes: keys are sorted, every
list is ordered, and the only date inside is `as_of` (--now, today by default),
which decides the 90-day lockfile age of deps.3 and the 30-day age of security data.
Standard library only; Python 3.9+.
A missing or unavailable ghfacts ({"available": false}) is the same as no ghfacts.

Tier 1 input (--tier1), written by the skill after it ran tools:

    {"counts":     {"lint:<subproject>": {"errors": 0}, "types:<subproject>": {"errors": 0}},
     "suite_runs": [{"subproject": ".", "passed": true, "duration_s": 95}],
     "security_runs": [{"dimension": "secrets|static|deps", "tool": "gitleaks", "high": 0, "critical": 0,
                        "findings": 0, "ran_at": "YYYY-MM-DD"}]}

security_runs are the configured security tools that the user agreed to run because their data
was stale. A run makes the freshness entry of its dimension fresh and, for deps, a run with no
high and no critical finding gives deps.3. static and secrets levels do not change.

Output (score.json)

    as_of, repo, commit, default_branch
    profile      {authors: solo|team, visibility: public|private|unknown,
                  kind: application|library|scripts|documents, facts: {authors, visibility, kind: [...]}}
    dimensions[] {id, subproject, level 0-3 or null, status checked|unknown|not_applicable,
                  rule ("tests.1p"), partial null or {covered, total, missing, unit},
                  needs null or text, facts [short strings], summary (15 words at most, English)}
                 Facts are "file:line (tool)" for the repository or a pointer such as
                 "ghfacts.json#/runs/overall/pass_rate" or "detect.json#/docs/run".
                 Repository-wide dimensions (static, secrets, ci, docs, agents, deps) use
                 subproject "."; so does lint in a documents repository.
    hotspots[]   the top 15 of hotspots.json plus tests_in_ci (true, false or "unknown"),
                 suppressions (count when the file is among detect's top files, else null),
                 linted_in_ci, the owning test suite
    security_freshness[]  one entry per security dimension (static, secrets, deps) that has a
                  tool configured: {dimension, tools [...], last_data (YYYY-MM-DD or null),
                  source ("ci:<workflow file>", "code-scanning", "tier1" or null),
                  age_days, stale, why, run (null, or the summed security_runs counts)}.
                  last_data is the newest of: the last completed run of a workflow file that holds
                  a CI row of one of the dimension's tools (ghfacts runs.workflows[].path and
                  last_run), the newest code scanning analysis (static) and a tier 1 run. A lockfile
                  commit is not audit data. Stale: older than SECURITY_STALE_DAYS, or no
                  date visible ("no run date visible"). GitHub secret scanning or push
                  protection on makes secrets continuous: never stale. Levels ignore freshness.
    contention   from hotspots.json: {available, window_days, changes, min_changes, note, layer 1,
                 files[] {path, changes, share, kind, additive_share, version_only_share,
                 union_merge}}: the files that most changes edit. Gaps: see "ci_speed and contention".
    ci_health    from ghfacts: {available, default_branch_pass_rate, median_duration_s,
                 rerun_rate, last_failure, completed_runs, workflows, pull_requests, why}
    gaps[]       {id, dimension, subproject, rule, what, facts, hotspot_files,
                  effort enforce|add|large, priority, layer, decision?}, sorted by priority
                 (high first), then layer (lower first), then dimension order, then id. id = dimension:subproject:slug,
                 where slug is the rule that set the level, or rule and a detail for
                 a specific cause (tests:.:missing-suite:plugins/x/tests).
    dismissed[], regressed[], deferred[], not_applicable[]   see "Decisions"
    changes      null, or {compared_with, dimensions: [{id, subproject, change, before, after}],
                 gaps: {closed: [{id, dimension, what}], new: [ids], still_open: [ids]}}
                 change is up, down, same, new or changed (a row without a level whose
                 summary or facts differ). When the profile kind became or stopped being
                 documents since the previous score, the rows and gaps mean other things:
                 every row is new, no gap is closed or still open, and the block carries
                 profile_changed {before, after}.

Profile heuristics
    authors     solo when hotspots.active_authors_12m is 1 or less, else team (also when the
                history is not usable: the lower reading).
    visibility  ghfacts.visibility: public, private (internal counts as private), else unknown.
    kind        per subproject, then for the repository (application beats library beats
                scripts). A subproject that detect calls publishable (package.json with a
                name and no "private": true, pyproject with [project] and [build-system],
                Cargo [package] without publish = false, maven-publish) and that has no
                Dockerfile or compose file inside it and no workflow file named like deploy
                is a library. Else a subproject with no third-party dependencies
                (dependencies.direct is 0) is scripts. Else application. Only application
                subprojects need a lockfile (setup); a library or scripts subproject does
                not, and the report says so.
                documents beats all three, and detect.py decides it: detect.json's
                documents.profile is true (5 or more document files, under 300 code lines
                of any language, and no test files, publishing or compiled-language
                manifest, command or code tool; detect.py's docstring has the rule and
                documents.why_not the reasons). See "A documents repository" below.

Joins and approximations (each is the lower reading of dimensions.md)
    * A CI row counts for a subproject when its language is one of the subproject's
      languages (or "shared"); detect rows carry no subproject. A row is blocking when
      pull_request is true or "push-default" and it is not non_blocking.
    * A test suite is covered by a blocking CI test row of its language when one command
      names the suite folder, a folder above it, a file inside it, a workspace member
      (cargo -p, pnpm --filter, npm -w) on the path, or names no path at all and runs from
      the folder of its package.json (else the repository root). A path made of a shell
      variable covers nothing and the suite is reported as unknown for tests_in_ci.
    * A hotspot belongs to the test suite with the deepest scope that holds it and has
      its language; the scope of X/tests is X, the scope of any other suite folder is itself.
      A hotspot with a suite that CI misses is covered by the missing-suite gap; a hotspot
      with no suite at all gets its own gap (hotspots:<sub>:no-tests:<path>).
    * lint.3 suppressions per 1,000 lines use detect's per-language totals over the whole
      repository (detect has no per-subproject counts) and loc + test_loc.
    * tests.3 needs at least 10 completed default-branch runs in ghfacts.
    * static.3 needs open-alert counts that ghfacts does not emit: level 2 with `needs`.
      GitHub code scanning counts as on when security_and_analysis shows advanced_security
      or code_security enabled.
    * ci.3 needs lint at level 2 or more in every subproject that has source files.
    * setup toolchain pins and task runners under tests, test, fixtures or testdata do not
      count; a root-level pin or runner counts for every subproject below it; the task
      entry may also be a README command that detect found to exist.
    * setup.3: any locked install in CI (ci.locked_installs) or a devcontainer.
    * types.2c: any blocking CI row of the language (build, test or lint).
    * A CI-sourced strictness fact applies by language; a config fact by its subproject.
    * arch is per subproject: not_applicable for a scripts project or under 3,000 source
      lines. A tool that rides on the tests (ArchUnit, Spring Modulith, Konsist, pytestarch)
      counts when every suite of the subproject is covered by blocking CI (detect does not
      say which suite holds the architecture tests); a plugin on a linter needs a blocking
      row of that linter; a CLI tool needs its own blocking row; a Cargo workspace with two
      or more members counts. arch.3 needs an architecture doc, ADR or model whose
      last_commit is within 365 days of as_of (the README section counts with the README's date).
    * agents is scored once for the repository from detect's agent_docs. It is not_applicable
      (agents.na) when the subprojects hold under DOCUMENTS_MAX_LOC lines of code in the supported
      languages: source and test lines together, and for a subproject beyond detect's cap
      (more_subprojects) its source lines only, since detect gives no more. A documents
      repository needs no tech stack or decisions pointer, and gets no agents gap. agents.na is
      checked first; then a detect.json without agent_docs (an older detect.py) gives unknown.
      The stack is stated when a stack heading exists or every primary language is named (and
      there is at least one). agents.3 needs an instruction file whose last_commit is within
      FRESH_DOC_DAYS of as_of. When none is that recent: if a file has no commit date (no git,
      not committed) the level is 2 with `needs` naming the file and no gap; if every file has
      a date, the gap agents:.:agents.2. Wrong pointers count once per target; the gap id of a
      target that is cut at 60 characters ends in a hash (target_slug).

A documents repository (profile.kind documents)
    * The rows of the documents tools are the rows of detect's language "markdown" in the
      categories of every subproject, the pre-commit rows and the CI rows. In a code repository
      they are facts only: no rule reads them, and static and the security freshness leave them
      out.
    * lint is one row for the repository: a Markdown or prose linter or a spelling tool
      (category lint), or a formatter of Markdown (mdformat, Prettier; a CI run counts as
      blocking only as a check, not when it rewrites). lint.3 needs the tier 1 count
      `lint:.` to be 0; no formatter check and no suppression rule.
    * static is the link check: 0 no link checker, 1 configured or run, 2 a blocking CI row
      (remark-validate-links rides on remark: a blocking remark row counts), 3 level 2 and
      detect's doc_links scanned at least one file, found no broken link and hit no cap.
      Without that fact level 2 says what it needs and raises no gap. Broken links raise one
      gap at any level, static:.:broken-links, with the count in its text and the first five
      as facts; it is "enforce" (a quick fix), so it ranks above the gap that adds the tool.
      A path or target in such a fact that holds anything but letters, digits and ._/-~#?%=&+@:,
      or a space is written as a JSON string, and cut at 80 characters.
    * A gap whose rule means something else here than in a code repository carries a detail in
      its id (lint:.:lint.0:markdown, static:.:static.1:links, ci:.:ci.1:markdown-lint,
      ci:.:ci.2:links, docs:.:docs.0:documents), so a decision on one does not carry over when
      the profile changes.
    * ci reads the Markdown lint where it reads the tests and the link check where it reads
      lint; the rule ids stay (ci.1, ci.2, ci.3a, ci.3s).
    * types, tests, coverage and arch (per subproject) and agents are not_applicable
      ("Documents repository."). setup, deps and docs are not_applicable when the repository
      has no manifest (no subproject manifest and no requirements file); with one, the rules
      of a code repository apply. Without a manifest docs still asks for a README (docs.0).
    * No hotspot gap asks for tests (hotspots:<sub>:no-tests:<path>).

ci_speed and contention (rules in dimensions.md)
    * ci_speed (layer 6, weight 6) is one row for the repository: n/a without CI, unknown without a
      run time, else level 0 to 3 from the median wall time of a pull request's CI (ghfacts pr_ci;
      without it the default-branch median, never level 3). Thresholds: CI_SPEED_LEVEL2_S,
      CI_SPEED_LEVEL1_S, CI_SPEED_P90_S. Lever gaps (effort enforce) below level 3 or unknown:
      no-cache, no-cancel, no-affected, no-test-parallel, read from the `speed` facts of detect's
      CI files (none are raised when detect.json has no `speed`). serial-merge needs
      branch_protection.strict_up_to_date true and merge_queue not true; it ignores the level and
      has double priority.
    * contention (layer 1, weight 5) has no row. Each listed file with a share of 0.30 or more and at
      least 10 changes gets contention:.:<kind>:<target_slug(path)> (kinds version, changelog,
      registry, generated, large_module, docs; lockfile and other get none); a share of 0.6 or more
      doubles the weight. A file that only adds lines (additive_share 0.8 or more, no merge=union,
      kind not lockfile or generated) gets one sentence about merge=union and effort enforce.
      Shares are compared on whole numbers (changes against the window's changes).

deadcode, testdepth and evals (rules in dimensions.md)
    * deadcode and testdepth are per subproject and not_applicable for a scripts project or
      under 3,000 source lines (arch.na); deadcode also for a subproject with no language that
      has a dead-code tool (Java, Kotlin). evals is not_applicable without an LLM SDK in the
      subproject's llm_sdks. In a documents repository all three are not_applicable.
    * testdepth reads the subproject's test_techniques. A technique counts as run when the
      deepest suite whose folder holds its file is covered by blocking CI (a file that is in no
      suite: any covered suite of the subproject). Mutation tools count as run by any CI row of
      the subproject's languages.
    * evals reads detect's evals[]: evidence at the top of the repository, or inside the
      subproject. A CI row runs it when it is a row of the same tool, a script row inside the
      eval folder, or a command that names the folder.
    * assurance (formal, runtime, hermetic) is copied from detect.json with the layer of each
      group (4, 5, 6). It sets no level and no gap.
    * Every row, gap, hotspot, security_freshness entry and ci_health carries a `layer` (1-7;
      LAYER_NAMES). Gaps of equal priority rank the lower layer first.

Priority = weight x hotspot factor x effort factor x moot (x 2 for ci_speed:.:serial-merge and for a
contention gap with a share of 0.6 or more), as in dimensions.md. Weights:
tests 10, ci 9, hotspots 8 (a hotspot gap), lint 7, types 6, secrets 6 (public) or 3
(otherwise), ci_speed 6, contention 5, coverage 4, setup 4, deps 4, evals 4, static 3, docs 3, agents 3, arch 3,
deadcode 3, testdepth 3. A wrong README
command, a decisions pointer in the agent instructions whose target does not exist and broken
in-repository links count as "enforce" (a quick fix), a missing one as "add".

Decisions
    .repo-healthcheck/decisions.json (in the scanned repository, or --decisions) maps a gap id to
    {"status": "dismissed" | "later" | "done", "reason": "...", "date": "YYYY-MM-DD"}.
    dismissed: the gap leaves `gaps` and appears under `dismissed`. later: it stays with
    priority x 0.5 and its id is listed under `deferred`. done: informational; a gap marked
    done that is detected again is listed under `regressed`. Gap ids are printed next to
    each recommendation of the report. Edit the file by hand or run:

        score.py decide tests:.:missing-suite:plugins/x/tests --dismiss --reason "run by make ci"

    which creates the file when it is missing, keeps the other entries and sorts the keys.
"""

import argparse
import datetime
import hashlib
import json
import os
import posixpath
import re
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import detect  # noqa: E402  (tool names, languages and manifests are one table)

DIMENSION_ORDER = ["contention", "lint", "types", "static", "secrets", "tests", "coverage", "ci", "ci_speed", "setup",
                   "docs", "agents", "deps", "arch", "deadcode", "testdepth", "evals", "hotspots"]
WEIGHTS = {"tests": 10, "ci": 9, "hotspots": 8, "lint": 7, "types": 6, "secrets": 6, "ci_speed": 6, "contention": 5,
           "coverage": 4, "setup": 4, "deps": 4, "evals": 4, "static": 3, "docs": 3, "agents": 3, "arch": 3,
           "deadcode": 3, "testdepth": 3}
# The seven guardrail layers, lowest first: a rule belongs in the lowest layer that can decide it.
LAYER_NAMES = {1: "Codebase shape", 2: "Static analysis", 3: "Testing", 4: "Formal methods", 5: "Runtime",
               6: "Feedback loop", 7: "Agent judgment"}
DIMENSION_LAYER = {"contention": 1, "lint": 2, "types": 2, "static": 2, "secrets": 2, "deadcode": 2, "arch": 2,
                   "tests": 3, "coverage": 3, "testdepth": 3, "hotspots": 3,
                   "ci": 6, "ci_speed": 6, "setup": 6, "deps": 6, "evals": 6, "docs": 7, "agents": 7}
ASSURANCE_LAYER = {"formal": 4, "runtime": 5, "hermetic": 6}
AGENT_LONG_LINES = 200
AGENT_LONG_CHARS = 40000
DEADCODE_LANGUAGES = frozenset(row[0] for row in detect.TOOLS if row[2] == "deadcode")
TECHNIQUES_IN_SUITES = ("property", "fuzz", "snapshot", "contract")
EFFORT_FACTOR = {"enforce": 1.5, "add": 1.0, "large": 0.7}
LANGUAGES = list(detect.LANGUAGES)
TOOL_LANGUAGE = {row[1]: row[0] for row in detect.TOOLS}
TEST_DIR_NAMES = detect.TEST_DIR_NAMES
IGNORED_SETUP_DIRS = ("tests", "test", "fixtures", "testdata", "__tests__")
RECENT_DAYS = 90
SECURITY_STALE_DAYS = 30
SECURITY_DIMENSIONS = ("static", "secrets", "deps")
ARCH_MIN_LOC = 3000
DOCUMENTS_MAX_LOC = detect.DOCUMENTS_MAX_LOC          # under this many lines of supported code: agents.na
DOCUMENT_LANGUAGE = detect.DOCUMENT_LANGUAGE
DOCUMENT_FORMATTERS = ("mdformat",) + tuple(detect.MARKDOWN_FROM_TYPESCRIPT)   # count as a Markdown lint
DOCUMENT_SUMMARY = "Documents repository."
NO_MANIFEST_SUMMARY = "Documents repository without a manifest."
BROKEN_LINK_FACTS = 5
FACT_TEXT_CHARS = 80
FACT_SAFE_CHARS = frozenset("._/-~#?%=&+@:, ")
FRESH_DOC_DAYS = 365
LANGUAGE_TITLES = {"python": "Python", "typescript": "TypeScript/JavaScript", "rust": "Rust", "java": "Java",
                   "go": "Go", "kotlin": "Kotlin"}
MIN_RUNS = 10
CI_SPEED_LEVEL2_S = 600        # median wall time of a pull request's CI: at most this is level 2
CI_SPEED_LEVEL1_S = 1800       # at most this is level 1; above it is level 0
CI_SPEED_P90_S = 1200          # level 3 also needs the p90 wall time at most this
QUEUE_DEPTH_ASSUMED = 5        # merge queue depth when ghfacts does not give max_entries_to_build
QUEUE_FAILURE_P = 0.10         # a default-branch failure rate of at least this raises queue-failures
CONTENTION_GAP_SHARE = (3, 10)      # a listed file in at least this share of the changes gets a gap
CONTENTION_GAP_CHANGES = 10         # ... and needs at least this many changes
CONTENTION_DOUBLE_SHARE = (3, 5)    # a share of at least this doubles the weight
CONTENTION_ADDITIVE_SHARE = 0.8
STRUCTURED_EXT = frozenset((".json", ".yaml", ".yml", ".toml", ".xml"))   # break under merge=union
CONTENTION_UNION_ADVICE = ("Changes only add lines: `merge=union` in .gitattributes removes most conflicts "
                           "until the file is split.")
CONTENTION_ADVICE = {
    "version": ("bump versions when releasing, not in each pull request (changesets, release-please, "
                "semantic-release, or a version computed in CI)", "add"),
    "changelog": ("write one fragment file per change (changesets, towncrier, scriv, changie) and join them "
                  "at release", "add"),
    "registry": ("let the code find its entries (a glob or an import scan), or keep one file per entry", "add"),
    "generated": ("generate the file in CI and do not commit it, or give it a merge driver", "add"),
    "large_module": ("split the file along its co-change clusters", "large"),
    "docs": ("split the file per area, or generate the part that every change edits", "add"),
}
SUPPRESSIONS_PER_KLOC = 2.0
FAST_SUITE_SECONDS = 600
HOTSPOT_TOP = 15
STRICT_PYTHON = ("mypy-strict", "mypy-disallow-untyped-defs", "pyright-strict")
WARNING_FACTS = {"rust": ("clippy-deny-warnings", "rustflags-deny-warnings", "cargo-lints-deny-warnings"),
                 "java": ("javac-werror",), "kotlin": ("kotlin-all-warnings-as-errors", "javac-werror"),
                 "go": ("go-vet",)}
THRESHOLD_LANGUAGE = {"fail_under": "python", "cov-fail-under": "python", "jacoco-violation-rules": "java",
                      "kover-min-bound": "kotlin", "vitest-thresholds": "typescript",
                      "jest-coverage-threshold": "typescript", "codecov-patch-target": None}
ECOSYSTEM_OF_LANGUAGE = {"python": "python", "typescript": "typescript", "rust": "rust", "go": "go",
                         "java": "java", "kotlin": "java"}
VALUE_FLAGS = {"-k", "-m", "-n", "-c", "-p", "-W", "-o", "--ignore", "--deselect", "--maxfail", "--cov",
               "--cov-report", "--cov-config", "--durations", "--junitxml", "--backend", "-j", "--features",
               "--rootdir", "--config", "-t", "--top-level-directory"}
PATH_FLAGS = {"-s", "--start-directory", "-C", "--prefix", "--manifest-path"}
NAME_FLAGS = {"cargo": {"-p", "--package"}, "npm": {"-w", "--workspace"}, "pnpm": {"-F", "--filter"},
              "yarn": {"--filter"}, "turbo": {"--filter"}, "nx": {"-p", "--projects"}, "lerna": {"--scope"}}


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def blocking(row):
    """A CI row that runs on pull requests and is not swallowed."""
    return row.get("pull_request") in (True, "push-default") and not row.get("non_blocking")


def lang_ok(language, languages):
    return language == "shared" or language in languages


def document_tool(row):
    """A row of a documents tool (detect's language "markdown"): a fact only in a code repository."""
    return (row.get("language") or TOOL_LANGUAGE.get(row.get("tool"))) == DOCUMENT_LANGUAGE


def fact_text(value):
    """A path or link target for a fact line: as written when it is plain, else as a JSON string
    (control characters, backticks, pipes and brackets cannot reach the report), 80 characters at most."""
    text = value if isinstance(value, str) else str(value)
    cut = text[:FACT_TEXT_CHARS]
    if not all(ch.isalnum() or ch in FACT_SAFE_CHARS for ch in cut):
        cut = json.dumps(cut)
    return cut + ("..." if len(text) > FACT_TEXT_CHARS else "")


def evidence(row):
    return "%s:%s (%s)" % (row.get("file"), row.get("line"), row.get("tool", row.get("kind", "")))


def words(text):
    return len(text.split())


def slug(text):
    return re.sub(r"[^A-Za-z0-9._/\-]+", "-", text.strip()).strip("-")[:60]


def target_slug(target):
    """slug() of a path for a gap id; one that is cut at 60 characters ends in a hash of the whole path."""
    full = re.sub(r"[^A-Za-z0-9._/\-]+", "-", target.strip()).strip("-")
    if len(full) <= 60:
        return full
    return "%s-%s" % (full[:51], hashlib.sha1(target.encode("utf-8")).hexdigest()[:8])


def norm(path):
    path = posixpath.normpath(path)
    return "" if path == "." else path


def under(path, folder):
    """path is folder or inside it ("" and "." are the repository root)."""
    folder = norm(folder)
    path = norm(path)
    return folder == "" or path == folder or path.startswith(folder + "/")


def dir_of(rel):
    return posixpath.dirname(rel) or "."


def suite_scope(path):
    return posixpath.dirname(path) or "." if posixpath.basename(path) in TEST_DIR_NAMES else path


def in_ignored_dir(rel):
    return any(part in IGNORED_SETUP_DIRS for part in rel.split("/")[:-1])


def days_between(later, earlier_iso):
    try:
        then = datetime.datetime.strptime(earlier_iso[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None
    return (later - then).days


# --------------------------------------------------------------------------
# Test commands and suites
# --------------------------------------------------------------------------

DIR_FLAGS = {"--prefix", "-C", "--project", "--cwd", "--directory", "--manifest-path"}


def row_dir(row):
    """The folder a CI row ran in, relative to the repository root, or None when no path is known.

    From detect's `dir` (working-directory or a `cd` prefix), a `--prefix`, `-C`, `--project`
    (and `tsc -p`) path of its command, or the folder of the package.json of a followed npm script.
    """
    base = row.get("dir")
    base = norm(base) if base else None
    tokens = []
    for command in (row.get("commands") or [])[:1]:
        try:
            tokens = shlex.split(command)
        except ValueError:
            tokens = command.split()
    flags = DIR_FLAGS | ({"-p"} if row.get("tool") == "tsc" else set())
    for index, token in enumerate(tokens):
        flag, _eq, value = token.partition("=")
        if flag in flags and "$" not in token and "{{" not in token:
            if not _eq and index + 1 < len(tokens):
                value = tokens[index + 1]
            if value and "$" not in value:
                if value.endswith(".json") or value.endswith(".toml"):
                    value = posixpath.dirname(value)
                return norm(posixpath.join(base or "", value))
    if base:
        return base
    via = row.get("via_file")
    if via and posixpath.basename(via) == "package.json":
        return norm(dir_of(via))
    return None


def command_reach(row, command, known_dirs):
    """What a test command runs: (paths, names, unresolved) with paths relative to the repository root.

    Empty paths and names with no unresolved variable mean "everything below the
    folder the command runs from" (the folder of package.json for a followed npm
    script, else the repository root); `paths` then holds that folder.
    """
    base = ""
    via = row.get("via_file")
    if via and posixpath.basename(via) == "package.json":
        base = norm(dir_of(via))
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    program = posixpath.basename(tokens[0]) if tokens else ""
    name_flags = NAME_FLAGS.get(program, set())
    paths, names, unresolved = [], [], False
    skip = False
    for index, token in enumerate(tokens[1:], 1):
        if skip:
            skip = False
            continue
        flag, _eq, value = token.partition("=")
        if token.startswith("-"):
            has_value = bool(_eq)
            if flag in name_flags or flag in PATH_FLAGS or flag in VALUE_FLAGS:
                if not has_value and index + 1 < len(tokens):
                    value = tokens[index + 1]
                    skip = True
                    has_value = True
                if not has_value:
                    continue
                if "$" in value or "{{" in value:
                    unresolved = True
                elif flag in name_flags:
                    names.append(value)
                elif flag in PATH_FLAGS:
                    if flag == "--manifest-path":
                        value = dir_of(value)
                    paths.append(norm(posixpath.join(base, value)))
            continue
        if "$" in token or "{{" in token:
            unresolved = True
            continue
        candidate = norm(posixpath.join(base, token))
        looks_like_path = "/" in token or token in (".", "..") or token.endswith((".py", ".ts", ".js", ".rs", ".go"))
        if looks_like_path or any(under(d, candidate) or under(candidate, d) for d in known_dirs if d):
            paths.append(candidate)
    if not paths and not names and not unresolved:
        paths.append(base)
    return paths, names, unresolved


def suite_covered(suite, rows, known_dirs):
    """True, False or "unknown": do the blocking test rows of the suite's language run it."""
    unknown = False
    path = norm(suite["path"])
    for row in rows:
        if not lang_ok(row.get("language"), [suite["language"]]):
            continue
        for command in row.get("commands") or [""]:
            paths, names, unresolved = command_reach(row, command, known_dirs)
            if unresolved and not paths and not names:
                unknown = True
                continue
            if any(under(path, p) or under(p, path) for p in paths):
                return True
            parts = path.split("/")
            if any(n in parts for n in names):
                return True
    return "unknown" if unknown else False


# --------------------------------------------------------------------------
# The scorer
# --------------------------------------------------------------------------

class Scorer(object):
    def __init__(self, det, hot, gh=None, tier1=None, now=None):
        self.det = det
        self.hot = hot or {}
        self.gh = gh if isinstance(gh, dict) and gh.get("available") else None
        self.t1 = tier1 or {}
        self.now = now or datetime.date.today()
        self.subs = sorted(det.get("subprojects") or [], key=lambda s: s["path"])
        self.rows = []
        self.gaps = []
        self.boosts = {}
        self.not_applicable = []
        self.sub_index = {s["path"]: i for i, s in enumerate(det.get("subprojects") or [])}
        ci = det.get("ci") or {}
        self.ci_files = ci.get("files") or []
        self.ci_rows_all = [dict(r, ci_file=f["file"]) for f in self.ci_files for r in f.get("tools") or []]
        self.precommit_rows = (det.get("precommit") or {}).get("tools") or []
        self.hot_files = (self.hot.get("files") or [])[:HOTSPOT_TOP]
        self.kinds = {}
        self.suites = {}
        for sub in self.subs:
            self.suites[sub["path"]] = self.suites_of(sub)
        self.known_dirs = sorted({norm(s["path"]) for sub in self.subs for s in self.suites[sub["path"]]} |
                                 {norm(sub["path"]) for sub in self.subs})
        self.test_rows = [r for r in self.ci_rows_all if r.get("category") == "tests" and blocking(r)]
        self.coverage_cache = {}
        for sub in self.subs:
            self.kinds[sub["path"]] = self.sub_kind(sub)
        info = det.get("documents") if isinstance(det.get("documents"), dict) else {}
        self.documents = info.get("profile") is True            # detect.py decides; score.py does not count again
        self.has_manifest = any(sub.get("manifests") for sub in self.subs) or \
            any(m.get("manifest") for m in det.get("more_subprojects") or []) or \
            bool((det.get("setup") or {}).get("requirements_files"))
        self.profile = self.make_profile()

    # ---- general helpers ---------------------------------------------

    def langs(self, sub):
        return [lang for lang in LANGUAGES if lang in (sub.get("languages") or [])]

    def owned(self, sub):
        return {sub["path"]} | {m["path"] for m in sub.get("members") or []}

    def scope_match(self, sub, fact_sub, file=None):
        """The fact belongs to the subproject (or sits in a folder above it)."""
        if fact_sub is not None and fact_sub in self.owned(sub):
            return True
        if file is not None and not file.startswith("..") and under(sub["path"], dir_of(file)):
            return True
        return False

    def cfg_rows(self, sub, category):
        rows = list(sub["categories"].get(category) or [])
        rows += [r for r in self.precommit_rows if r.get("category") == category]
        for row in rows:
            row.setdefault("language", TOOL_LANGUAGE.get(row.get("tool"), "shared"))
        return rows

    def in_sub(self, row, sub):
        """A CI row that ran in a folder belongs to the subproject that holds the folder; no known folder: yes."""
        where = row_dir(row)
        if where is None:
            return True
        owner = self.owner_of(where if where else ".")
        return owner is None or owner == sub["path"]

    def ci_of(self, category, languages=None, only_blocking=False, sub=None):
        out = []
        for row in self.ci_rows_all:
            if row.get("category") != category:
                continue
            if sub is not None and not self.in_sub(row, sub):
                continue
            if languages is not None and not lang_ok(row.get("language"), languages):
                continue
            if only_blocking and not blocking(row):
                continue
            out.append(row)
        return out

    def pointer(self, file, *parts):
        return "%s.json#/%s" % (file, "/".join(str(p) for p in parts))

    def gh_get(self, *keys):
        node = self.gh
        for key in keys:
            if not isinstance(node, dict) or key not in node:
                return None
            node = node[key]
        return node

    def sub_kind(self, sub):
        path = sub["path"]
        under_sub = lambda f: under(f, path)
        docker = [f for f in (self.det.get("setup") or {}).get("dockerfiles") or [] if under_sub(f)]
        docker += [f for f in (self.det.get("setup") or {}).get("compose") or [] if under_sub(f)]
        deploy = [f["file"] for f in self.ci_files if re.search(r"deploy", f["file"], re.I)]
        if sub.get("publishable") and not docker and not deploy:
            return "library"
        if (sub.get("dependencies") or {}).get("direct", 0) == 0:
            return "scripts"
        return "application"

    def make_profile(self):
        count = self.hot.get("active_authors_12m")
        authors = "solo" if isinstance(count, int) and count <= 1 else "team"
        visibility = (self.gh or {}).get("visibility")
        visibility = "public" if visibility == "public" else (
            "private" if visibility in ("private", "internal") else "unknown")
        kinds = set(self.kinds.values())
        kind = "application" if "application" in kinds else ("library" if "library" in kinds else "scripts")
        kind_facts = ["%s: %s" % (s["path"], self.kinds[s["path"]]) for s in self.subs]
        if self.documents:
            kind = "documents"
            info = self.det["documents"]
            kind_facts = ["detect.json#/documents/profile = true",
                          "detect.json#/documents/files = %s" % info.get("files"),
                          "detect.json#/documents/code_lines = %s" % info.get("code_lines")] + kind_facts
        return {
            "authors": authors, "visibility": visibility, "kind": kind,
            "facts": {
                "authors": ["hotspots.json#/active_authors_12m = %s" % count],
                "visibility": ["ghfacts.json#/visibility = %s" % (self.gh or {}).get("visibility")
                               if self.gh else "ghfacts unavailable"],
                "kind": kind_facts,
            }}

    # ---- rows and gaps ---------------------------------------------------

    def add(self, dim, sub, level, rule, summary, facts, status="checked", partial=None, needs=None):
        if words(summary) > 15:
            raise ValueError("summary too long: " + summary)
        self.rows.append({"id": dim, "subproject": sub, "level": level, "status": status, "rule": rule,
                          "partial": partial, "needs": needs, "facts": list(facts)[:8], "summary": summary,
                          "layer": DIMENSION_LAYER[dim]})

    def gap(self, dim, sub, rule, detail, what, facts, effort, hotspots=(), moot=None):
        gap_id = "%s:%s:%s" % (dim, sub, rule if detail is None else "%s:%s" % (rule, detail))
        if any(g["id"] == gap_id for g in self.gaps):
            return
        if moot:
            self.not_applicable.append({"id": gap_id, "dimension": dim, "subproject": sub, "what": what,
                                        "reason": moot})
            return
        self.gaps.append({"id": gap_id, "dimension": dim, "subproject": sub, "rule": rule, "what": what,
                          "facts": list(facts)[:6], "hotspot_files": list(hotspots), "effort": effort,
                          "priority": 0.0, "layer": DIMENSION_LAYER[dim]})

    def hot_in(self, sub, languages):
        """Paths of the top hotspots in the subproject with one of the languages, hottest first."""
        out = []
        for item in self.hot_files:
            if self.owner_of(item["path"]) == sub["path"] and item.get("language") in languages:
                out.append(item["path"])
        return out

    def owner_of(self, path):
        best = None
        for sub in self.subs:
            owned = self.owned(sub)
            for candidate in owned:
                if under(path, candidate) and (best is None or len(norm(candidate)) > len(norm(best[1]))):
                    best = (sub["path"], candidate)
        return best[0] if best else None

    # ---- test suites -------------------------------------------------------

    def suites_of(self, sub):
        suites = [dict(s) for s in sub.get("test_suites") or []]
        if suites:
            return suites
        for lang, stats in sorted((sub.get("stats") or {}).items()):
            if stats.get("test_files"):
                suites.append({"path": sub["path"], "language": lang, "files": stats["test_files"],
                               "loc": stats.get("test_loc", 0)})
        return suites

    def suite_state(self, sub, suite):
        key = (sub["path"], suite["path"], suite["language"])
        if key not in self.coverage_cache:
            rows = [r for r in self.test_rows if lang_ok(r.get("language"), self.langs(sub)) and self.in_sub(r, sub)]
            self.coverage_cache[key] = suite_covered(suite, rows, self.known_dirs)
        return self.coverage_cache[key]

    def hotspot_suite(self, item):
        best = None
        for sub in self.subs:
            for suite in self.suites[sub["path"]]:
                if suite["language"] != item.get("language"):
                    continue
                scope = norm(suite_scope(suite["path"]))
                if under(item["path"], scope) and (best is None or len(scope) > len(best[2])):
                    best = (sub, suite, scope)
        return best

    # ---- a documents repository ------------------------------------------------

    def documents_na(self, dim, sub):
        self.add(dim, sub, None, dim + ".na", DOCUMENT_SUMMARY, [], status="not_applicable")

    def document_rows(self, kind):
        """(config and hook rows, CI rows) of the documents tools: kind lint (linters, spelling, Markdown
        formatters) or static (link checkers)."""
        def wanted(row):
            if kind == "lint" and row.get("category") == "format":
                return row.get("tool") in DOCUMENT_FORMATTERS
            return row.get("category") == kind and document_tool(row)
        rows = [r for sub in self.subs for category in ("lint", "format", "static")
                for r in sub["categories"].get(category) or []] + list(self.precommit_rows)
        local, seen = [], set()
        for row in rows:
            key = (row.get("tool"), row.get("file"), row.get("line"))
            if wanted(row) and key not in seen:
                seen.add(key)
                local.append(row)
        return local, [r for r in self.ci_rows_all if wanted(r)]

    def documents_lint(self):
        cfg, ci = self.document_rows("lint")
        facts = [evidence(r) for r in (cfg + ci)[:3]]
        if not cfg and not ci:
            self.add("lint", ".", 0, "lint.0", "No Markdown or prose linter.", [])
            return self.gap("lint", ".", "lint.0", DOCUMENT_LANGUAGE, "Add a Markdown linter (markdownlint-cli2) and run it in CI",
                            [], "add")
        if not any(blocking(r) and not r.get("writes") for r in ci):
            self.add("lint", ".", 1, "lint.1", "Markdown or prose linter configured, not blocking in CI.", facts)
            return self.gap("lint", ".", "lint.1", DOCUMENT_LANGUAGE, "Run the Markdown linter as a blocking CI step",
                            facts, "enforce")
        errors = (self.t1.get("counts") or {}).get("lint:.", {}).get("errors")
        if errors == 0:
            return self.add("lint", ".", 3, "lint.3", "Markdown or prose linter blocks in CI; zero errors.", facts)
        if errors is None:
            self.add("lint", ".", 2, "lint.2", "Markdown or prose linter blocks in CI.", facts,
                     needs="tier 1 lint count")
            return self.gap("lint", ".", "lint.2", DOCUMENT_LANGUAGE, "Run the tier 1 lint count and fix its errors",
                            facts, "add")
        self.add("lint", ".", 2, "lint.2", "Markdown or prose linter blocks in CI, but %d errors remain." % errors,
                 facts + ["tier1: %d lint errors" % errors])
        self.gap("lint", ".", "lint.2", DOCUMENT_LANGUAGE, "Fix the %d lint errors" % errors, facts, "add")

    def broken_links(self):
        """(doc_links when detect scanned a file, else None; its broken count)."""
        links = self.det.get("doc_links")
        if not isinstance(links, dict) or not isinstance(links.get("files_scanned"), int) or \
                links["files_scanned"] <= 0:
            return None, 0
        count = links.get("broken_count")
        return links, count if isinstance(count, int) and count > 0 else 0

    def documents_static(self):
        cfg, ci = self.document_rows("static")
        block = [r for r in ci if blocking(r)]
        hosts = {r["rides_on"] for r in cfg if r.get("rides_on")}
        if hosts and not block:                           # a plugin of a linter runs when the linter does
            block = [r for r in self.ci_rows_all if r.get("tool") in hosts and blocking(r)]
        links, broken = self.broken_links()
        facts = [evidence(r) for r in (cfg + ci)[:3]]
        if links is not None:
            facts.append("detect.json#/doc_links/broken_count = %d" % broken)
        found = "%d broken in-repository link%s" % (broken, "" if broken == 1 else "s")
        if broken:
            entries = [b for b in links.get("broken") or [] if isinstance(b, dict)][:BROKEN_LINK_FACTS]
            self.gap("static", ".", "broken-links", None, "Fix the %s" % found,
                     ["%s:%s (%s does not exist)" % (fact_text(b.get("path")), fact_text(b.get("line")),
                                                     fact_text(b.get("target"))) for b in entries],
                     "enforce")
        if not cfg and not ci:
            self.add("static", ".", 0, "static.0", "No link checker; %s." % found if broken else "No link checker.",
                     facts)
            return self.gap("static", ".", "static.0", "links",
                            "Add a check of in-repository links (lychee --offline) to pull request CI", facts, "add")
        if not block:
            self.add("static", ".", 1, "static.1", "Link checker not blocking in CI; %s." % found if broken
                     else "Link checker configured, not blocking in CI.", facts)
            return self.gap("static", ".", "static.1", "links", "Run the link check as a blocking CI step", facts,
                            "enforce")
        if broken:
            return self.add("static", ".", 2, "static.2", "Link checker blocks in CI; %s." % found, facts)
        if links is None or links.get("truncated"):
            return self.add("static", ".", 2, "static.2", "Link checker blocks in CI.", facts,
                            needs="a complete in-repository link scan (detect.json doc_links: no file scanned)"
                                  if links is None else
                                  "a complete in-repository link scan (detect.json doc_links: truncated)")
        self.add("static", ".", 3, "static.3", "Link checker blocks in CI; no broken in-repository links.", facts)

    def ci_documents(self, facts):
        """ci of a documents repository: the Markdown lint stands where the tests do, the link check where lint does."""
        level = lambda dim: max([r["level"] or 0 for r in self.rows if r["id"] == dim and r["subproject"] == "."] or [0])
        if level("lint") < 2:
            self.add("ci", ".", 1, "ci.1", "CI runs on pull requests; the Markdown lint does not run there.", facts)
            return self.gap("ci", ".", "ci.1", "markdown-lint", "Run the Markdown lint on pull requests", facts,
                            "enforce")
        if level("static") < 2:
            self.add("ci", ".", 2, "ci.2", "Pull requests run the Markdown lint; links are not checked.", facts)
            return self.gap("ci", ".", "ci.2", "links", "Run the link check on pull requests", facts, "enforce")
        self.ci_required(facts, "Lint and link checks")

    # ---- lint --------------------------------------------------------------

    def lint(self, sub):
        path = sub["path"]
        langs = self.langs(sub)
        if not langs:
            return self.add("lint", path, None, "lint.na", "No source files.", [], status="not_applicable")
        has, block, facts = {}, {}, []
        for lang in langs:
            cfg = [r for r in self.cfg_rows(sub, "lint") if r["language"] == lang]
            ci = self.ci_of("lint", [lang], sub=sub)
            has[lang] = bool(cfg or ci)
            block[lang] = any(blocking(r) for r in ci)
            for row in (cfg + ci)[:1]:
                facts.append(evidence(row))
        have = [l for l in langs if has[l]]
        missing = [l for l in langs if not has[l]]
        partial = None
        if have and missing:
            partial = {"covered": len(have), "total": len(langs), "missing": missing, "unit": "languages"}
        hot = self.hot_in(sub, langs)
        if not have:
            self.add("lint", path, 0, "lint.0", "No linter for %s." % ", ".join(langs), facts)
            self.gap("lint", path, "lint.0", None, "Add a linter for %s and run it in CI" % ", ".join(langs),
                     facts, "add", hot)
            return
        if not all(block[l] for l in langs):
            self.add("lint", path, 1, "lint.1", "Linter configured, not blocking in CI.", facts, partial=partial)
            if missing:
                for lang in missing:
                    self.gap("lint", path, "missing-language", lang, "Add a linter for %s" % lang, facts, "add",
                             self.hot_in(sub, [lang]))
            for lang in have:
                if not block[lang]:
                    self.gap("lint", path, "lint.1", lang, "Run the %s linter as a blocking CI step" % lang, facts,
                             "enforce", self.hot_in(sub, [lang]))
            return
        formats_ok = all(any(blocking(r) and not r.get("writes") for r in self.ci_of("format", [lang], sub=sub))
                         for lang in langs)
        kloc, supp = self.suppression_density(langs)
        notes = ["detect.json#/suppressions: %.1f per 1,000 lines" % supp] if kloc else []
        errors = (self.t1.get("counts") or {}).get("lint:%s" % path, {}).get("errors")
        if formats_ok and supp < SUPPRESSIONS_PER_KLOC:
            if errors == 0:
                return self.add("lint", path, 3, "lint.3", "Blocking linter and formatter check; zero errors.",
                                facts + notes)
            if errors is None:
                self.add("lint", path, 2, "lint.2", "Blocking linter and formatter check in CI.", facts + notes,
                         needs="tier 1 lint count")
                return self.gap("lint", path, "lint.2", None, "Run the tier 1 lint count and fix its errors",
                                facts, "add", hot)
            self.add("lint", path, 2, "lint.2", "Linter blocks in CI, but %d errors remain." % errors,
                     facts + ["tier1: %d lint errors" % errors])
            return self.gap("lint", path, "lint.2", None, "Fix the %d lint errors" % errors, facts, "add", hot)
        self.add("lint", path, 2, "lint.2", "Linter blocks in CI.", facts + notes)
        if not formats_ok:
            self.gap("lint", path, "lint.2", "format-check", "Add a formatter check (no rewrite) to blocking CI",
                     facts, "add", hot)
        else:
            self.gap("lint", path, "lint.2", "suppressions", "Cut lint suppressions under 2 per 1,000 lines",
                     facts + notes, "large", hot)

    def suppression_density(self, langs):
        total = 0
        loc = 0
        for lang in langs:
            total += ((self.det.get("suppressions") or {}).get(lang) or {}).get("total", 0)
            stats = (self.det.get("languages") or {}).get(lang) or {}
            loc += stats.get("loc", 0) + stats.get("test_loc", 0)
        return loc, (total * 1000.0 / loc if loc else 0.0)

    # ---- types -------------------------------------------------------------

    def types(self, sub):
        path = sub["path"]
        langs = self.langs(sub)
        if not langs:
            return self.add("types", path, None, "types.na", "No source files.", [], status="not_applicable")
        js_only = [l for l in langs if l == "typescript" and
                   ((sub.get("stats") or {}).get(l) or {}).get("ts_files", 0) == 0]
        notes = ["%s: JavaScript only, no TypeScript files: type rules do not apply" % l for l in js_only]
        langs = [l for l in langs if l not in js_only]
        if not langs:
            return self.add("types", path, None, "types.na", "JavaScript only; no TypeScript files.", notes,
                            status="not_applicable")
        per = {}
        for lang in langs:
            per[lang] = self.types_language(sub, lang)
        low = min(per[l][0] for l in langs)
        first = [l for l in langs if per[l][0] == low][0]
        level, rule, facts, needs = per[first]
        covered = [l for l in langs if per[l][0] >= 2]
        partial = None
        if len(langs) > 1 and covered and len(covered) < len(langs):
            partial = {"covered": len(covered), "total": len(langs), "missing": [l for l in langs if l not in covered],
                       "unit": "languages"}
        summary = {"types.0": "No type checker for %s.", "types.1": "Type checker configured, not blocking in CI.",
                   "types.2": "Type checker blocks in CI.", "types.3": "Strict type checker blocks, zero errors.",
                   "types.1c": "CI does not build the code.", "types.2c": "CI builds the code.",
                   "types.3c": "CI builds with warnings as errors."}[rule]
        if "%s" in summary:
            summary = summary % first
        self.add("types", path, level, rule, summary, notes + facts, partial=partial, needs=needs)
        multi = len(langs) > 1
        for lang in langs:
            lvl, lrule, lfacts, lneeds = per[lang]
            if lvl >= 3:
                continue
            detail = lang if multi else None
            hot = self.hot_in(sub, [lang])
            what = {"types.0": "Add a type checker config for %s" % lang,
                    "types.1": "Run the %s type checker as a blocking CI step" % lang,
                    "types.2": "Turn on strict type checking for %s and keep the error count at zero" % lang,
                    "types.1c": "Build the %s code in CI" % lang,
                    "types.2c": "Fail the %s build on warnings in CI" % lang}[lrule]
            effort = "enforce" if lrule in ("types.1", "types.1c") else "add"
            self.gap("types", path, lrule, detail, what, lfacts, effort, hot)

    def types_language(self, sub, lang):
        """(level, rule, facts, needs) of the type rules for one language of a subproject."""
        path = sub["path"]
        if lang in ("python", "typescript"):
            names = ("mypy", "pyright") if lang == "python" else ("tsc",)
            cfg = [r for r in self.cfg_rows(sub, "types") if r["tool"] in names]
            ci = [r for r in self.ci_of("types", [lang], sub=sub) if r["tool"] in names]
            facts = [evidence(r) for r in (cfg + ci)[:2]]
            if not cfg and not ci:
                return 0, "types.0", facts, None
            if not any(blocking(r) for r in ci):
                return 1, "types.1", facts, None
            kinds = STRICT_PYTHON if lang == "python" else ("tsconfig-strict",)
            strict = [f for f in self.det.get("strictness") or []
                      if f["kind"] in kinds and f.get("how") == "config" and f.get("value") is not False
                      and self.scope_match(sub, f.get("subproject"))]
            if not strict:
                return 2, "types.2", facts, None
            facts.append(evidence(strict[0]))
            errors = (self.t1.get("counts") or {}).get("types:%s" % path, {}).get("errors")
            if errors == 0:
                return 3, "types.3", facts, None
            if errors is None:
                return 2, "types.2", facts, "tier 1 type-check count"
            return 2, "types.2", facts + ["tier1: %d type errors" % errors], None
        rows = [r for r in self.ci_rows_all if blocking(r) and r.get("language") == lang and self.in_sub(r, sub)]
        if not rows:
            return 1, "types.1c", [], None
        facts = [evidence(rows[0])]
        strict = [f for f in self.det.get("strictness") or [] if f["kind"] in WARNING_FACTS.get(lang, ())
                  and (f.get("how") in ("ci", "script") or self.scope_match(sub, f.get("subproject")))]
        vet = [r for r in rows if r["tool"] == "go-vet"] if lang == "go" else []
        if strict or vet:
            facts.append(evidence((strict or vet)[0]))
            return 3, "types.3c", facts, None
        return 2, "types.2c", facts, None

    # ---- static, secrets ------------------------------------------------------

    def static(self):
        rows = []
        for sub in self.subs:
            rows += self.cfg_rows(sub, "static")
        rows += [r for r in (self.det.get("shared") or []) if r.get("category") == "static"]
        rows += [r for r in self.precommit_rows if r.get("category") == "static"]
        seen = set()
        local = []
        for row in rows:
            key = (row["tool"], row["file"], row["line"])
            if key not in seen and not document_tool(row):
                seen.add(key)
                local.append(row)
        ci = [r for r in self.ci_of("static") if not document_tool(r)]
        facts = [evidence(r) for r in (local + ci)[:3]]
        gh_on = [k for k in ("advanced_security", "code_security", "code_scanning_default_setup")
                 if self.gh_get("security_and_analysis", k) == "enabled"] if isinstance(
            self.gh_get("security_and_analysis"), dict) else []
        if gh_on:
            facts.append("ghfacts.json#/security_and_analysis/%s = enabled" % gh_on[0])
        if any(blocking(r) for r in ci) or gh_on:
            alerts = self.gh_get("code_scanning_alerts")
            if isinstance(alerts, dict) and not (alerts.get("high") or alerts.get("critical")):
                return self.add("static", ".", 3, "static.3", "Security analysis blocks; no open serious alerts.",
                                facts)
            self.add("static", ".", 2, "static.2", "Security analysis blocks in CI.", facts,
                     needs=None if isinstance(alerts, dict) else "open code-scanning alert counts (ghfacts has none)")
            return self.gap("static", ".", "static.2", None,
                            "Fix open high and critical code-scanning alerts (check the count first)", facts, "add")
        if local or ci:
            self.add("static", ".", 1, "static.1", "Security analysis configured, not blocking in CI.", facts)
            return self.gap("static", ".", "static.1", None, "Run the security analysis as a blocking CI step",
                            facts, "enforce")
        self.add("static", ".", 0, "static.0", "No static security analysis.", [])
        self.gap("static", ".", "static.0", None, "Add CodeQL or semgrep to pull request CI", [], "add")

    def secrets(self):
        names = ("gitleaks", "trufflehog")
        local = [r for r in (self.det.get("shared") or []) if r.get("tool") in names]
        local += [r for r in self.precommit_rows if r.get("tool") in names]
        ci = [r for r in self.ci_of("secrets") if r["tool"] in names]
        block = [r for r in ci if blocking(r)]
        sa = self.gh_get("security_and_analysis")
        visible = isinstance(sa, dict)
        scanning = visible and sa.get("secret_scanning") == "enabled"
        push = visible and sa.get("secret_scanning_push_protection") == "enabled"
        facts = [evidence(r) for r in (local + ci)[:2]]
        if visible:
            facts.append("ghfacts.json#/security_and_analysis: secret_scanning=%s, push_protection=%s" % (
                sa.get("secret_scanning"), sa.get("secret_scanning_push_protection")))
        if push and block:
            return self.add("secrets", ".", 3, "secrets.3", "Push protection and a blocking CI scanner.", facts)
        if scanning and push:
            self.add("secrets", ".", 2, "secrets.2g", "GitHub secret scanning and push protection on.", facts)
            return self.gap("secrets", ".", "secrets.2g", None, "Add a scanner (gitleaks) to blocking CI", facts, "add")
        if block:
            self.add("secrets", ".", 2, "secrets.2", "A secret scanner blocks in CI.", facts)
            return self.gap("secrets", ".", "secrets.2", None, "Turn on GitHub push protection", facts, "enforce")
        if local or ci or scanning:
            self.add("secrets", ".", 1, "secrets.1", "Secret scanning present, not blocking.", facts)
            return self.gap("secrets", ".", "secrets.1", None, "Run a secret scanner in blocking CI", facts, "enforce")
        if not visible:
            return self.add("secrets", ".", None, "secrets.unknown", "Secret scanning setting not visible.", facts,
                            status="unknown",
                            needs="GitHub secret-scanning setting (needs admin access)")
        self.add("secrets", ".", 0, "secrets.0", "No secret scanning.", facts)
        self.gap("secrets", ".", "secrets.0", None, "Add gitleaks to CI and turn on GitHub push protection", facts,
                 "add")

    # ---- tests, coverage ------------------------------------------------------

    def hot_score(self, scope):
        scores = [item.get("score") or 0 for item in self.hot_files if under(item["path"], scope)]
        return max(scores) if scores else 0

    def tests(self, sub):
        path = sub["path"]
        langs = self.langs(sub)
        suites = self.suites[path]
        test_files = sum((s or {}).get("test_files", 0) for s in (sub.get("stats") or {}).values())
        hot = self.hot_in(sub, langs)
        if not suites and not test_files:
            self.add("tests", path, 0, "tests.0", "No test files.", [])
            return self.gap("tests", path, "tests.0", None, "Add tests for the most changed files and run them in CI",
                            [], "add", hot)
        rows = [r for r in self.test_rows if lang_ok(r.get("language"), langs) and self.in_sub(r, sub)]
        state = [(s, self.suite_state(sub, s)) for s in suites]
        covered = [s for s, v in state if v is True]
        missing = sorted([s for s, v in state if v is not True],
                         key=lambda s: (-self.hot_score(suite_scope(s["path"])), s["path"]))
        facts = [evidence(r) for r in rows[:2]]
        if not rows:
            self.add("tests", path, 1, "tests.1", "Tests exist; no blocking CI step runs them.", facts)
            return self.gap("tests", path, "tests.1", None, "Run the tests in pull request CI", facts, "enforce", hot)
        if not covered:
            self.add("tests", path, 1, "tests.1", "Blocking CI test steps do not reach any suite.", facts)
            return self.gap("tests", path, "tests.1", None, "Point a blocking CI test step at the suites", facts,
                            "enforce", hot)
        if missing:
            miss = [s["path"] for s in missing]
            partial = {"covered": len(covered), "total": len(suites), "missing": miss, "unit": "test suites"}
            self.add("tests", path, 1, "tests.1p", "CI runs %d of %d test suites." % (len(covered), len(suites)),
                     facts, partial=partial)
            for suite in missing:
                unknown = self.suite_state(sub, suite) == "unknown"
                scope = norm(suite_scope(suite["path"]))
                held = [p for p in hot if self.hotspot_suite({"path": p, "language": suite["language"]}) and
                        self.hotspot_suite({"path": p, "language": suite["language"]})[1] is not None and
                        norm(suite_scope(self.hotspot_suite({"path": p, "language": suite["language"]})[1]["path"]))
                        == scope]
                self.gap("tests", path, "missing-suite", suite["path"],
                         "Run the %s suite in blocking CI%s" % (suite["path"],
                                                                " (its command uses a variable path)" if unknown else ""),
                         facts + ["detect.json#/subprojects/%s/test_suites: %d files" % (
                             self.sub_index.get(path, 0), suite.get("files", 0))], "enforce", held)
            return
        run = self.tests_health(path)
        if run is True:
            return self.add("tests", path, 3, "tests.3", "Blocking CI runs every suite, and it passes.", facts +
                            self.health_facts())
        if run is None:
            self.add("tests", path, 2, "tests.2", "Blocking CI runs every suite.", facts,
                     needs="ghfacts run history or a tier 1 test run")
        else:
            self.add("tests", path, 2, "tests.2", "Blocking CI runs every suite; results are weak.",
                     facts + self.health_facts())
        self.gap("tests", path, "tests.2", None,
                 "Show the suites pass 90% of runs (tier 1 run or ghfacts)" if run is None else
                 "Fix failing or re-run tests until 90% of runs pass", facts, "add", [])

    def health_facts(self):
        overall = self.gh_get("runs", "overall") or {}
        return ["ghfacts.json#/runs/overall/pass_rate = %s" % overall.get("pass_rate"),
                "ghfacts.json#/runs/overall/rerun_rate = %s" % overall.get("rerun_rate")]

    def tests_health(self, path):
        """True when the history or a tier 1 run is good, False when bad, None when neither exists."""
        overall = self.gh_get("runs", "overall")
        verdicts = []
        if isinstance(overall, dict) and (overall.get("completed") or 0) >= MIN_RUNS and \
                overall.get("pass_rate") is not None:
            rerun = overall.get("rerun_rate")
            verdicts.append(overall["pass_rate"] >= 0.9 and rerun is not None and rerun <= 0.1)
        for run in self.t1.get("suite_runs") or []:
            if run.get("subproject") == path:
                verdicts.append(bool(run.get("passed")) and (run.get("duration_s") or 1e9) < FAST_SUITE_SECONDS)
        if not verdicts:
            return None
        return any(verdicts)

    def coverage(self, sub):
        path = sub["path"]
        langs = self.langs(sub)
        test_files = sum((s or {}).get("test_files", 0) for s in (sub.get("stats") or {}).values())
        if not test_files:
            return self.add("coverage", path, None, "coverage.na", "No tests to measure.", [],
                            status="not_applicable")
        cfg = self.cfg_rows(sub, "coverage")
        ci = [r for r in self.ci_of("coverage", langs, sub=sub) if blocking(r)]
        thresholds = [t for t in self.det.get("coverage_thresholds") or []
                      if THRESHOLD_LANGUAGE.get(t["kind"], "x") in (None, *langs) and
                      (t.get("how") == "ci" or self.scope_match(sub, t.get("subproject")))]
        facts = [evidence(r) for r in (cfg + ci)[:2]] + [evidence(t) for t in thresholds[:1]]
        hot = self.hot_in(sub, langs)
        measured = bool(ci) or any(t.get("how") == "ci" for t in thresholds)
        if thresholds and measured:
            return self.add("coverage", path, 3, "coverage.3", "A coverage threshold fails the build.", facts)
        if measured:
            self.add("coverage", path, 2, "coverage.2", "Blocking CI measures coverage.", facts)
            return self.gap("coverage", path, "coverage.2", None, "Set a coverage threshold that fails the build",
                            facts, "add", hot)
        if cfg or thresholds:
            self.add("coverage", path, 1, "coverage.1", "Coverage configured, not measured in CI.", facts)
            return self.gap("coverage", path, "coverage.1", None, "Measure coverage in blocking CI", facts,
                            "enforce", hot)
        self.add("coverage", path, 0, "coverage.0", "No coverage measurement.", [])
        self.gap("coverage", path, "coverage.0", None, "Measure coverage in CI", [], "add", hot)

    # ---- ci -------------------------------------------------------------------

    def ci(self):
        files = self.ci_files
        facts = ["%s (%s)" % (f["file"], f["provider"]) for f in files[:3]]
        if not files:
            self.add("ci", ".", 0, "ci.0", "No CI configuration.", [])
            return self.gap("ci", ".", "ci.0", None, "Add CI that runs on pull requests", [], "add")
        if not any(f.get("pull_request") in (True, "push-default") for f in files):
            self.add("ci", ".", 1, "ci.1", "CI exists; nothing runs on pull requests.", facts)
            return self.gap("ci", ".", "ci.1", None, "Trigger CI on pull requests", facts, "enforce")
        if self.documents:
            return self.ci_documents(facts)
        tested = [r for r in self.rows if r["id"] == "tests" and r["status"] == "checked" and r["level"] is not None]
        with_tests = [r for r in tested if r["rule"] != "tests.0"]
        if not with_tests or any(r["rule"] in ("tests.1",) for r in with_tests):
            self.add("ci", ".", 1, "ci.1", "CI runs on pull requests; tests do not run there.", facts)
            return self.gap("ci", ".", "ci.1", None, "Run the tests on pull requests", facts, "enforce")
        lints = [r for r in self.rows if r["id"] == "lint" and r["status"] == "checked"]
        lint_ok = bool(lints) and all((r["level"] or 0) >= 2 for r in lints)
        if not lint_ok:
            self.add("ci", ".", 2, "ci.2", "Pull requests run the tests; lint is not enforced.", facts)
            return self.gap("ci", ".", "ci.2", None, "Run lint on pull requests", facts, "enforce")
        self.ci_required(facts, "Tests and lint")

    def ci_required(self, facts, checks_name):
        """The last step of ci: the checks run on pull requests; are they required (or, solo, is main green)."""
        lower = checks_name[0].lower() + checks_name[1:]
        protection = self.gh_get("branch_protection") or {}
        state = protection.get("state")
        checks = protection.get("required_status_checks") or []
        pointer = "ghfacts.json#/branch_protection/state = %s" % state
        if state == "protected" and checks:
            return self.add("ci", ".", 3, "ci.3a", "Pull requests run %s; checks are required." % lower,
                            facts + [pointer])
        overall = self.gh_get("runs", "overall") or {}
        if self.profile["authors"] == "solo" and (overall.get("completed") or 0) >= MIN_RUNS and \
                (overall.get("pass_rate") or 0) >= 0.9:
            return self.add("ci", ".", 3, "ci.3s", "Solo repository; %s run, main passes." % lower,
                            facts + ["ghfacts.json#/runs/overall/pass_rate = %s" % overall.get("pass_rate")])
        needs = "branch protection (ghfacts; needs admin access)" if state in (None, "not_visible") else None
        self.add("ci", ".", 2, "ci.2", "%s run on pull requests; required checks unknown." % checks_name
                 if needs else "%s run on pull requests; no required checks." % checks_name, facts + [pointer],
                 needs=needs)
        if not needs:
            self.gap("ci", ".", "ci.2", None, "Require the CI checks on the default branch", facts + [pointer],
                     "enforce")

    def ci_health(self):
        if not self.gh:
            return {"available": False, "why": "ghfacts unavailable", "layer": 6}
        runs = self.gh.get("runs") or {}
        overall = runs.get("overall") or {}
        return {
            "available": True, "completed_runs": overall.get("completed"),
            "default_branch_pass_rate": overall.get("pass_rate"),
            "median_duration_s": overall.get("median_duration_s"), "rerun_rate": overall.get("rerun_rate"),
            "last_failure": overall.get("last_failure"), "workflows": runs.get("workflows") or {},
            "pull_requests": self.gh.get("pull_requests"), "why": None, "layer": 6}

    def ci_health_gaps(self):
        health = self.ci_health()
        if not health["available"]:
            return
        rate = health["default_branch_pass_rate"]
        if rate is not None and (health["completed_runs"] or 0) >= MIN_RUNS and rate < 0.8:
            self.gap("ci", ".", "red-main", None,
                     "Fix the failing default branch (pass rate %d%%): a red main teaches people to ignore CI"
                     % round(rate * 100), ["ghfacts.json#/runs/overall/pass_rate = %s" % rate], "add")
        prs = health.get("pull_requests") or {}
        share = prs.get("no_review_share") if isinstance(prs, dict) else None
        if self.profile["authors"] == "solo":
            self.not_applicable.append({"id": "ci:.:required-reviews", "dimension": "ci", "subproject": ".",
                                        "what": "Require reviews before merging",
                                        "reason": "solo repository: one active author"})
        elif share is not None and share >= 0.5:
            self.gap("ci", ".", "unreviewed-merges", None, "Require a review before merging (%d%% merge with none)"
                     % round(share * 100), ["ghfacts.json#/pull_requests/no_review_share = %s" % share], "enforce")

    # ---- ci_speed ----------------------------------------------------------------

    @staticmethod
    def minutes(seconds):
        return "%d s" % round(seconds) if seconds < 60 else "%d min" % int(seconds / 60.0 + 0.5)

    def speed_wall(self):
        """(median_s, p90_s, slowest, from_pull_requests); median_s is None when no run time is known."""
        pr_ci = self.gh_get("pr_ci")
        if isinstance(pr_ci, dict) and (pr_ci.get("shas") or 0) > 0 and pr_ci.get("median_wall_s") is not None:
            slowest = pr_ci.get("slowest") if isinstance(pr_ci.get("slowest"), dict) else None
            return pr_ci["median_wall_s"], pr_ci.get("p90_wall_s"), slowest, True
        fallback = (self.gh_get("runs", "overall") or {}).get("median_duration_s")
        return fallback, None, None, False

    def speed_level(self, median, p90):
        if median > CI_SPEED_LEVEL1_S:
            return 0, "ci_speed.0"
        if median > CI_SPEED_LEVEL2_S:
            return 1, "ci_speed.1"
        if p90 is not None and p90 <= CI_SPEED_P90_S:
            return 3, "ci_speed.3"
        return 2, "ci_speed.2"

    def queue_estimate(self):
        """{E, k, p, assumed, source} for a merge queue, or None: no queue, or no pass rate at all.

        p is the failure rate of the merge_group runs (the queue's own runs); without them it is the
        default branch's (source "default-branch").
        E = (1-p)(1-(1-p)^k)/p merges per CI cycle (k when p is 0): a failure rebuilds every entry behind it.
        """
        protection = self.gh_get("branch_protection") or {}
        if protection.get("merge_queue") is not True:
            return None
        group = self.gh_get("merge_group") or {}
        rate, source = group.get("pass_rate"), "merge_group"
        if not isinstance(rate, (int, float)) or not group.get("completed"):
            rate, source = (self.gh_get("runs", "overall") or {}).get("pass_rate"), "default-branch"
        if not isinstance(rate, (int, float)):
            return None
        depth = protection.get("merge_queue_depth")
        assumed = not (isinstance(depth, int) and depth > 0)
        k = QUEUE_DEPTH_ASSUMED if assumed else depth
        p = round(1 - rate, 3)
        merged = float(k) if p <= 0 else (1 - p) * (1 - (1 - p) ** k) / p
        return {"E": round(merged, 1), "k": k, "p": p, "assumed": assumed, "source": source}

    def ci_speed(self):
        if not self.ci_files:
            self.add("ci_speed", ".", None, "ci_speed.na", "No CI.", [], status="not_applicable")
            return
        median, p90, slowest, from_prs = self.speed_wall()
        if median is None:
            self.add("ci_speed", ".", None, "ci_speed.unknown", "Pull request CI time is not known.", [],
                     status="unknown", needs="ghfacts pull request runs")
            level = None
        else:
            level, rule = self.speed_level(median, p90)
            facts = []
            if from_prs:
                facts.append("ghfacts.json#/pr_ci/median_wall_s = %s" % median)
                facts.append("ghfacts.json#/pr_ci/p90_wall_s = %s" % p90)
                pr_ci = self.gh_get("pr_ci") or {}
                skipped = pr_ci.get("skipped") or {}
                if pr_ci.get("counted") is not None:
                    facts.append("counted %d first-attempt successful runs of %d pull request SHAs; skipped %d "
                                 "reruns, %d not successful, %d late" % (
                                     pr_ci["counted"], pr_ci.get("shas") or 0, skipped.get("reruns", 0),
                                     skipped.get("not_success", 0), skipped.get("late", 0)))
                if slowest:
                    facts.append("ghfacts.json#/pr_ci/slowest = %s: %s (%s)" % (
                        slowest.get("workflow"), slowest.get("job"), self.minutes(slowest.get("duration_s") or 0)))
                summary = "Median %s" % self.minutes(median)
                if p90 is not None:
                    summary += ", p90 %s" % self.minutes(p90)
                job = "slowest job %s (%s)" % (slowest["job"], self.minutes(slowest.get("duration_s") or 0)) \
                    if slowest and slowest.get("job") else None
                est = self.queue_estimate()
                queue = None
                if est:
                    facts.append("merge queue estimate: E = %s merges per CI cycle, k = %d%s, p = %s (from %s runs)" % (
                        est["E"], est["k"], " (assumed)" if est["assumed"] else "", est["p"], est["source"]))
                    queue = "queue merges %.1f per CI run%s" % (
                        est["E"], " (depth %d assumed)" % est["k"] if est["assumed"] else "")
                chosen = summary + "."
                for parts in ((job, queue), (None, queue), (job, None)):
                    pieces = [x for x in parts if x]
                    candidate = "; ".join([summary] + pieces) + "."
                    if words(candidate) <= 15:
                        chosen = candidate
                        break
                summary = chosen
            else:
                facts.append("ghfacts.json#/runs/overall/median_duration_s = %s" % median)
                summary = "Default-branch median %s; no pull request runs." % self.minutes(median)
            self.add("ci_speed", ".", level, rule, summary, facts)
        self.speed_gaps(level, slowest)

    def speed_gaps(self, level, slowest):
        protection = self.gh_get("branch_protection") or {}
        if protection.get("strict_up_to_date") is True and protection.get("merge_queue") is not True:
            self.gap("ci_speed", ".", "serial-merge", None,
                     "Add a merge queue: merges are serial and each one waits a full CI run; a merge queue tests "
                     "queued pull requests in parallel on top of each other, so up to %d merges per CI run "
                     "(depth %d assumed)" % (QUEUE_DEPTH_ASSUMED, QUEUE_DEPTH_ASSUMED),
                     ["ghfacts.json#/branch_protection/strict_up_to_date = true",
                      "ghfacts.json#/branch_protection/merge_queue = %s" % str(protection.get("merge_queue")).lower()],
                     "enforce")
            self.boosts["ci_speed:.:serial-merge"] = 2.0
        est = self.queue_estimate()
        if est and est["p"] >= QUEUE_FAILURE_P:
            workflows = {n: w for n, w in (self.gh_get("runs", "workflows") or {}).items()
                         if isinstance(w, dict) and w.get("completed") and w.get("pass_rate") is not None}
            worst = min(workflows, key=lambda n: (workflows[n]["pass_rate"], n)) if workflows else None
            self.gap("ci_speed", ".", "queue-failures", None,
                     "Fix the flaky or failing tests behind the merge queue: each failure in the queue rebuilds "
                     "every entry behind it; with p=%s and depth %d%s, about %s pull requests merge per CI cycle "
                     "instead of %d%s%s" % (est["p"], est["k"], " (assumed)" if est["assumed"] else "", est["E"],
                                            est["k"], "; start with the workflow %s" % worst if worst else "",
                                            " (p is from the default-branch runs: no merge_group runs)"
                                            if est["source"] == "default-branch" else ""),
                     ["ghfacts.json#/merge_group/pass_rate = %s" % (self.gh_get("merge_group") or {}).get("pass_rate"),
                      "ghfacts.json#/runs/overall/pass_rate = %s" % (self.gh_get("runs", "overall") or {}).get("pass_rate"),
                      "ghfacts.json#/branch_protection/merge_queue = true"], "add")
        if level == 3 or not any("speed" in f for f in self.ci_files):
            return
        job = (" (slowest job: %s)" % slowest["job"]) if slowest and slowest.get("job") else ""
        pr_files = [f for f in self.ci_files if f.get("pull_request") in (True, "push-default")]
        test_files = [f for f in self.ci_files if any(r.get("category") == "tests" for r in f.get("tools") or [])]

        def has(files, kind):
            return any((f.get("speed") or {}).get(kind) for f in files)

        setup = self.det.get("setup") or {}
        needs_install = bool(setup.get("lockfiles")) or any((s.get("dependencies") or {}).get("direct", 0) > 0
                                                            for s in self.subs)
        if test_files and needs_install and not has(test_files, "cache"):
            self.gap("ci_speed", ".", "no-cache", None,
                     "Cache the dependency install in the CI jobs that run tests%s" % job,
                     [self.pointer("detect", "ci", "files", "speed", "cache") + " = none"], "enforce")
        if pr_files and not has(pr_files, "cancel_in_progress"):
            self.gap("ci_speed", ".", "no-cancel", None,
                     "Cancel the CI runs that a newer push to the same pull request makes useless "
                     "(concurrency with cancel-in-progress)%s" % job,
                     [self.pointer("detect", "ci", "files", "speed", "cancel_in_progress") + " = none"], "enforce")
        members = {norm(path) for sub in self.subs for path in self.owned(sub)}
        members |= {norm(m.get("path", ".")) for m in self.det.get("more_subprojects") or []}
        if len(members) >= 2 and not has(self.ci_files, "affected_only"):
            self.gap("ci_speed", ".", "no-affected", None,
                     "Run CI only for the projects a pull request changes; the repository has %d projects%s" % (len(members), job),
                     [self.pointer("detect", "ci", "files", "speed", "affected_only") + " = none"], "enforce")
        self.test_parallel_gap(slowest, job)

    def slowest_job_entry(self, slowest):
        """(CI file entry, job entry) of the slowest job: the workflow's file from ghfacts and the job name, or None."""
        if not slowest or not slowest.get("job"):
            return None
        path = ((self.gh_get("runs", "workflows") or {}).get(slowest.get("workflow")) or {}).get("path")
        name = str(slowest["job"]).lower()
        found = []
        for f in self.ci_files:
            if path and f.get("file") != path:
                continue
            for job in f.get("jobs") or []:
                ident = str(job.get("name") or "").lower()
                if ident and (name == ident or name.startswith(ident + " (")):
                    found.append((f, job))
        return found[0] if len(found) == 1 else None

    def test_parallel_gap(self, slowest, job):
        matched = self.slowest_job_entry(slowest)
        if matched:
            f, ci_job = matched
            is_test = any(r.get("category") == "tests" for r in ci_job.get("rows") or []) or \
                bool(re.search(r"test|pytest|spec\b|unit|e2e|integration", str(slowest["job"]).lower()))
            sharded = any(e.get("job") == ci_job.get("name") for e in (f.get("speed") or {}).get("shard") or [])
            if is_test and not sharded:
                self.gap("ci_speed", ".", "no-test-parallel", None,
                         "Split the slowest job (%s) over several jobs (a job matrix, --shard or parallel): it runs "
                         "its tests on one machine" % slowest["job"],
                         [self.pointer("detect", "ci", "files", "speed", "shard") + " = none for job %s of %s" % (
                             ci_job.get("name"), f.get("file"))], "enforce")
            return
        parallel = any((f.get("speed") or {}).get(k) for f in self.ci_files for k in ("test_parallel", "shard"))
        if not parallel and self.slowest_is_tests(slowest):
            facts = [self.pointer("detect", "ci", "files", "speed", "test_parallel") + " = none"]
            if slowest and slowest.get("job"):
                facts.append("the slowest job %s could not be matched to a CI job: any test row was used" %
                             slowest["job"])
            self.gap("ci_speed", ".", "no-test-parallel", None,
                     "Run the tests in parallel (pytest -n, --shard, cargo nextest or a job matrix)%s" % job, facts,
                     "enforce")

    def slowest_is_tests(self, slowest):
        """The slowest job runs a test tool by its name or its steps; unknown slowest job: any blocking test row."""
        if not slowest or not slowest.get("job"):
            return bool(self.test_rows)
        name = str(slowest["job"]).lower()
        if re.search(r"test|pytest|spec\b|unit|e2e|integration", name):
            return True
        for f in self.ci_files:
            for job in f.get("jobs") or []:
                ident = str(job.get("name") or "").lower()
                if ident and (name == ident or name.startswith(ident + " (")) and \
                        any(r.get("category") == "tests" for r in job.get("rows") or []):
                    return True
        return False

    # ---- setup ----------------------------------------------------------------

    def setup(self, sub):
        path = sub["path"]
        if self.documents and not self.has_manifest:
            return self.add("setup", path, None, "setup.na", NO_MANIFEST_SUMMARY, [], status="not_applicable")
        setup = self.det.get("setup") or {}
        kind = self.kinds[path]
        manifests = [m["file"] for m in sub.get("manifests") or []]
        eco = sorted({detect.MANIFESTS.get(posixpath.basename(m)) for m in manifests} - {None})
        needed = kind == "application" and bool(manifests)
        locks = [l for l in setup.get("lockfiles") or [] if self.scope_match(sub, l.get("subproject"), l["file"])]
        lock_ok = {e: any(l["ecosystem"] == e for l in locks) for e in eco}
        pins = [p for p in setup.get("toolchain_pins") or []
                if not in_ignored_dir(p["file"]) and self.scope_match(sub, p.get("subproject"), p["file"])]
        runners = [r for r in setup.get("task_runners") or []
                   if not in_ignored_dir(r["file"]) and self.scope_match(sub, r.get("subproject"), r["file"])]
        commands = [c for c in ((self.det.get("docs") or {}).get("commands") or []) if c.get("check") == "ok"]
        task = bool(runners) or (path == "." and bool(commands))
        facts = []
        conditions = []
        if needed:
            conditions.append(("lockfile", all(lock_ok.values()) if lock_ok else False))
            if locks:
                facts.append("%s (lockfile)" % locks[0]["file"])
        conditions += [("toolchain pin", bool(pins)), ("task entry", task)]
        facts += ["%s:%s (%s)" % (p["file"], p["line"], p["kind"]) for p in pins[:1]]
        facts += ["%s (%s)" % (r["file"], r["kind"]) for r in runners[:1]]
        if not needed:
            facts.append("lockfile not required: %s" % kind)
            self.not_applicable.append({"id": "setup:%s:lockfile" % path, "dimension": "setup", "subproject": path,
                                        "what": "Commit a lockfile", "reason": "%s: no lockfile needed" % kind})
        got = [name for name, ok in conditions if ok]
        lack = [name for name, ok in conditions if not ok]
        if not got:
            level, rule = 0, "setup.0"
        elif lack:
            level, rule = 1, "setup.1"
        else:
            level, rule = 2, "setup.2"
        locked = bool(((self.det.get("ci") or {}).get("locked_installs"))) or bool(setup.get("devcontainer"))
        if rule == "setup.2" and locked:
            level, rule = 3, "setup.3"
        summary = {"setup.0": "No lockfile, toolchain pin or task entry." if needed else "No toolchain pin or task entry.",
                   "setup.1": "Missing: %s." % ", ".join(lack), "setup.2": "Pin, task entry%s present." % (
                       ", lockfile" if needed else ""),
                   "setup.3": "Reproducible setup; CI installs from the lockfile."}[rule]
        self.add("setup", path, level, rule, summary, facts)
        if level < 3:
            what = ("Add " + " and ".join(lack)) if lack else "Install from the lockfile in CI or add a devcontainer"
            self.gap("setup", path, rule, None, what, facts, "add")

    # ---- docs -----------------------------------------------------------------

    def docs(self):
        docs = self.det.get("docs") or {}
        if self.documents and not self.has_manifest:           # nothing to install, run or test
            if docs.get("readme"):
                return self.add("docs", ".", None, "docs.na", NO_MANIFEST_SUMMARY, [], status="not_applicable")
            self.add("docs", ".", 0, "docs.0", "No README.", [])
            return self.gap("docs", ".", "docs.0", "documents",
                            "Add a README that says what the documents are and where to start", [], "add")
        if not docs.get("readme"):
            self.add("docs", ".", 0, "docs.0", "No README.", [])
            return self.gap("docs", ".", "docs.0", None, "Add a README with install, run and test commands", [], "add")
        commands = docs.get("commands") or []
        wrong = [c for c in commands if c.get("check") == "missing"]
        found = {k: (docs.get(k) or {}).get("found") for k in ("install", "run", "test")}
        facts = ["%s:%s (%s)" % (docs["readme"], c["line"], c["why"]) for c in wrong[:3]]
        facts += ["detect.json#/docs/%s/found = %s" % (k, v) for k, v in found.items() if not v]
        if wrong or not all(found.values()):
            lack = [k for k, v in found.items() if not v]
            self.add("docs", ".", 1, "docs.1", ("%d README commands do not exist." % len(wrong)) if wrong
                     else "README lacks %s commands." % ", ".join(lack), facts)
            for command in wrong:
                self.gap("docs", ".", "wrong-command", slug(command["command"]),
                         "Fix the README command `%s` (%s)" % (command["command"], command["why"]),
                         ["%s:%s" % (docs["readme"], command["line"])], "enforce")
            if lack:
                self.gap("docs", ".", "docs.1", None, "Add %s commands to the README" % ", ".join(lack), facts, "add")
            return
        has_lint = any(c.get("kind") == "lint" for c in commands)
        guide = bool(docs.get("contributing")) or any(
            re.search(r"develop|contribut", h.get("text", ""), re.I) for h in docs.get("headings") or [])
        if has_lint and guide:
            return self.add("docs", ".", 3, "docs.3", "README commands work; a guide gives the lint command.", facts)
        self.add("docs", ".", 2, "docs.2", "README has install, run and test commands; all exist.", facts)
        self.gap("docs", ".", "docs.2", None, "Add a CONTRIBUTING file or development section with the lint command",
                 facts, "add")

    # ---- agents (agent instructions) ------------------------------------------

    def code_lines(self):
        """Source and test lines of the supported languages in every subproject (those beyond detect's cap too)."""
        total = sum(v.get("loc", 0) + v.get("test_loc", 0) for sub in self.subs
                    for v in (sub.get("stats") or {}).values() if v)
        return total + sum(m.get("loc") or 0 for m in self.det.get("more_subprojects") or [])

    def agent_loading_gaps(self, info, files):
        """Gaps about how Claude Code loads the instruction files; none of them changes the agents level."""
        ok = lambda items: [i for i in items or [] if isinstance(i, dict)]
        name = lambda item: "%s:%s" % (item.get("path"), item.get("line", "?"))
        main = next((f["path"] for f in files if f.get("kind") in ("agents", "claude", "local")), files[0]["path"])
        agents_md = info.get("agents_md") if isinstance(info.get("agents_md"), dict) else {}
        if agents_md.get("paths") and agents_md.get("claude_roots") and not agents_md.get("imported"):
            root = agents_md["claude_roots"][0]
            self.gap("agents", ".", "agents-md-not-loaded", None,
                     "Import AGENTS.md from %s with a line `@%s`: Claude Code reads CLAUDE.md, not AGENTS.md"
                     % (root, posixpath.relpath(agents_md["paths"][0], posixpath.dirname(root) or ".")),
                     ["detect.json#/agent_docs/agents_md/paths = %s" % ", ".join(agents_md["paths"][:2]),
                      "detect.json#/agent_docs/agents_md/imported = false"], "enforce")
        team = self.profile["authors"] == "team"
        for item in ok(info.get("imports")):
            target = str(item.get("target"))
            if item.get("kind") == "repo" and item.get("exists") is False:
                self.gap("agents", ".", "broken-import", target_slug(target),
                         "Fix the import `@%s` in %s (the file does not exist)" % (target, item.get("path")),
                         [name(item)], "enforce")
            elif item.get("kind") in ("home", "absolute"):
                self.gap("agents", ".", "external-import", target_slug(target.replace("~/", "home/", 1)),
                         "Remove the import `@%s` from %s: it points outside the repository, so teammates do not "
                         "get it" % (target, item.get("path")), [name(item)], "enforce",
                         moot=None if team else "solo repository: one active author")
        for entry in files:
            path = entry["path"]
            front = entry.get("frontmatter") if isinstance(entry.get("frontmatter"), dict) else {}
            if entry.get("kind") == "rule" and front.get("status") == "invalid":
                self.gap("agents", ".", "rule-frontmatter", target_slug(path),
                         "Fix the front matter of %s (%s): Claude Code then loads the rule for every file"
                         % (path, front.get("reason") or "not valid"),
                         ["%s:%s" % (path, front.get("line") or 1)], "enforce")
            lines, chars = entry.get("lines") or 0, entry.get("chars") or 0
            if (entry.get("kind") != "import" and lines > AGENT_LONG_LINES) or chars > AGENT_LONG_CHARS:
                self.gap("agents", ".", "long-file", target_slug(path),
                         "Shorten %s (%d lines, %d characters): long instructions are followed less well; "
                         "move procedures into skills and area-specific text into path-scoped rules"
                         % (path, lines, chars), ["detect.json#/agent_docs/files %s lines = %d chars = %d" % (
                             path, lines, chars)], "add")
        for path in info.get("local_tracked") or []:
            self.gap("agents", ".", "local-committed", None,
                     "Stop tracking %s and add it to .gitignore: it holds personal instructions" % path,
                     ["%s is tracked by git" % path], "enforce")
        for item in ok(info.get("stale_paths")):
            target = str(item.get("target"))
            self.gap("agents", ".", "stale-path", target_slug(target),
                     "Fix or remove `%s` in %s (the path does not exist)" % (target, item.get("path")),
                     [name(item)], "enforce")
        hooked = {t for h in ok(info.get("hooks")) for t in h.get("tools") or []}
        hosts = {}
        for sub in self.subs:
            for rows in (sub.get("categories") or {}).values():
                for row in rows:
                    if row.get("rides_on"):
                        hosts[row.get("tool")] = row["rides_on"]
        mentions = {}
        for item in ok(info.get("tool_mentions")):
            mentions.setdefault(item.get("tool"), []).append(item)
        languages = {lang for sub in self.subs for lang in sub.get("languages") or []} | {"shared"}
        for tool in sorted(t for t in mentions if t):
            if TOOL_LANGUAGE.get(tool, "shared") not in languages:
                continue
            host = hosts.get(tool, tool)
            if tool in hooked or any(blocking(r) and r.get("tool") in (tool, host) for r in self.ci_rows_all):
                continue
            self.gap("agents", ".", "unenforced", tool,
                     "Run %s in a blocking CI job or a hook, then delete the sentence in %s that tells the "
                     "agent to use it: nothing checks it now"
                     % (tool, mentions[tool][0].get("path")), [name(m) for m in mentions[tool][:3]], "enforce")

    def agents(self):
        if self.documents:
            return self.documents_na("agents", ".")
        lines = self.code_lines()
        if lines < DOCUMENTS_MAX_LOC:
            why = "Under %d code lines" % DOCUMENTS_MAX_LOC if lines else "No code in supported languages"
            return self.add("agents", ".", None, "agents.na", why + ": a documents repository needs no tech stack or "
                            "decisions pointer.", [], status="not_applicable")
        info = self.det.get("agent_docs")
        if not isinstance(info, dict):
            return self.add("agents", ".", None, "agents.unknown", "Agent instruction facts are not in detect.json.",
                            [], status="unknown", needs="a detect.json with agent_docs (rerun detect.py)")
        files = [f for f in info.get("files") or [] if isinstance(f, dict) and f.get("path")]
        if not files:
            self.add("agents", ".", 0, "agents.0", "No AGENTS.md or CLAUDE.md.", [])
            return self.gap("agents", ".", "agents.0", None,
                            "Add AGENTS.md with the tech stack and where the architecture decisions are", [], "add")
        self.agent_loading_gaps(info, files)
        stack = info.get("stack") if isinstance(info.get("stack"), dict) else {}
        decisions = info.get("decisions") if isinstance(info.get("decisions"), dict) else {}
        heading = stack.get("heading") if isinstance(stack.get("heading"), dict) else None
        missing = [lang for lang in stack.get("languages_missing") or [] if isinstance(lang, str)]
        pointers = [p for p in decisions.get("pointers") or [] if isinstance(p, dict) and p.get("target")]
        wrong = {}
        for pointer in pointers:
            if not pointer.get("exists"):
                wrong.setdefault(pointer["target"], pointer)
        wrong = list(wrong.values())
        stated = bool(heading) or (bool(stack.get("languages_named")) and not missing)
        main = next((f["path"] for f in files if f.get("kind") in ("agents", "claude", "local")), files[0]["path"])
        unnamed = ", ".join(LANGUAGE_TITLES.get(lang, lang) for lang in missing)
        place = lambda item: "%s:%s" % (item.get("path", main), item.get("line", "?"))
        facts = ["%s (%s does not exist)" % (place(p), p["target"]) for p in wrong[:3]]
        facts += ["%s (tech stack heading)" % place(heading)] if heading else [
            "detect.json#/agent_docs/stack/heading = None"]
        if missing:
            facts.append("detect.json#/agent_docs/stack/languages_missing = %s" % ", ".join(missing))
        facts += ["%s (points to %s)" % (place(p), p["target"]) for p in pointers if p.get("exists")][:2]
        if not pointers:
            facts.append("detect.json#/agent_docs/decisions/pointers = []")
        if heading and missing:
            self.gap("agents", ".", "unnamed-languages", None,
                     "Name the primary languages in the agent instructions: %s" % unnamed, facts, "add")
        if not stated or not pointers or wrong:
            lack = ([] if stated else ["the tech stack"]) + ([] if pointers else ["a decisions pointer"])
            self.add("agents", ".", 1, "agents.1", (
                "1 decision pointer in the agent instructions does not exist." if len(wrong) == 1 else
                "%d decision pointers in the agent instructions do not exist." % len(wrong)) if wrong
                else "Agent instructions lack %s." % " and ".join(lack), facts)
            for pointer in wrong:
                self.gap("agents", ".", "dangling-pointer", target_slug(pointer["target"]),
                         "Fix the pointer to `%s` in %s (it does not exist)" % (
                             pointer["target"], pointer.get("path", main)), [place(pointer)], "enforce")
            if not stated:
                self.gap("agents", ".", "agents.1", "stack", "State the tech stack in %s (language%s, framework, "
                         "data store, tools)" % (main, ": " + unnamed if unnamed else ""), facts, "add")
            if not pointers:
                docs = self.det.get("docs") or {}
                places = [d for d in docs.get("adr_dirs") or [] if detect.decision_target(d, True)]
                others = [d["path"] for d in self.det.get("architecture_docs") or [] if d.get("kind") == "architecture"]
                others += [d.rstrip("/") for d in docs.get("architecture_docs") or []]
                places += [d for i, d in enumerate(others) if d not in others[:i] and detect.decision_target(d)]
                self.gap("agents", ".", "agents.1", "decisions",
                         "Point to the architecture decisions (%s) in %s" % (places[0], main) if places else
                         "Create an ADR folder (docs/adr) and point to it in %s" % main, facts, "add")
            return
        ages = [days_between(self.now, f.get("last_commit") or "") for f in files]
        fresh = any(age is not None and age <= FRESH_DOC_DAYS for age in ages)
        undated = [f["path"] for f, age in zip(files, ages) if age is None]
        if not missing and fresh:
            return self.add("agents", ".", 3, "agents.3",
                            "Agent instructions are current: stack, languages and decisions pointer.", facts)
        self.add("agents", ".", 2, "agents.2", "Agent instructions state the stack and point to the decisions.", facts,
                 needs="a commit date of %s" % ", ".join(undated[:3]) if undated and not fresh else None)
        if not fresh and not undated:
            self.gap("agents", ".", "agents.2", None,
                     "Review the agent instructions (no file changed in 12 months)", facts, "add")

    # ---- deps -----------------------------------------------------------------

    def ecosystems(self):
        present = set()
        setup = self.det.get("setup") or {}
        for sub in self.subs:
            for manifest in sub.get("manifests") or []:
                lang = detect.MANIFESTS.get(posixpath.basename(manifest["file"]))
                if lang:
                    present.add(ECOSYSTEM_OF_LANGUAGE.get(lang, lang))
        for lock in setup.get("lockfiles") or []:
            present.add(ECOSYSTEM_OF_LANGUAGE.get(lock["ecosystem"], lock["ecosystem"]))
        if setup.get("requirements_files"):
            present.add("python")
        if any(f.get("provider") == "github" for f in self.ci_files):
            present.add("actions")
        return sorted(present)

    def deps(self):
        if self.documents and not self.has_manifest:
            return self.add("deps", ".", None, "deps.na", NO_MANIFEST_SUMMARY, [], status="not_applicable")
        setup = self.det.get("setup") or {}
        present = self.ecosystems()
        bots = setup.get("update_bots") or []
        locks = setup.get("lockfiles") or []
        audits = [r for r in self.ci_of("deps_audit") if blocking(r)]
        covered = set()
        for bot in bots:
            covered |= set(present) if "*" in bot["ecosystems"] else set(bot["ecosystems"])
        missing = [e for e in present if e not in covered]
        facts = ["%s:%s (%s)" % (b["file"], b["line"], b["tool"]) for b in bots[:2]]
        facts += [evidence(r) for r in audits[:1]]
        facts += ["%s (lockfile)" % l["file"] for l in locks[:1]]
        if not present and not locks and not bots:
            return self.add("deps", ".", None, "deps.na", "No dependencies to keep current.", [],
                            status="not_applicable")
        bot_ok = bool(bots) and not missing
        if bot_ok or audits:
            return self.deps_two(setup, locks, facts)
        if bots and missing:
            partial = {"covered": len(present) - len(missing), "total": len(present), "missing": missing,
                       "unit": "ecosystems"}
            self.add("deps", ".", 1, "deps.1p", "Update bot misses %s." % ", ".join(missing), facts, partial=partial)
            for eco in missing:
                self.gap("deps", ".", "missing-ecosystem", eco, "Add the %s ecosystem to the update bot" % eco, facts,
                         "enforce")
            return
        if locks:
            self.add("deps", ".", 1, "deps.1", "Lockfile present; no update bot or audit.", facts)
            return self.gap("deps", ".", "deps.1", None, "Add dependabot or renovate for %s" % ", ".join(present),
                            facts, "add")
        self.add("deps", ".", 0, "deps.0", "No lockfile, update bot or audit.", facts)
        self.gap("deps", ".", "deps.0", None, "Add dependabot or renovate for %s" % ", ".join(present), facts, "add")

    def deps_two(self, setup, locks, facts):
        recent = bool(locks)
        for lock in locks:
            age = days_between(self.now, lock.get("last_commit") or "")
            if age is None or age > RECENT_DAYS:
                recent = False
        audits = self.security_runs("deps")
        clean = bool(audits) and all(not (a["high"] or a["critical"]) for a in audits)
        if recent or clean:
            return self.add("deps", ".", 3, "deps.3", "Dependencies are covered and current.", facts)
        known = bool(locks) and all(l.get("last_commit") for l in locks)
        needs = None if known else "lockfile commit dates or a tier 1 audit"
        self.add("deps", ".", 2, "deps.2", "Update bot or CI audit covers the dependencies.", facts, needs=needs)
        self.gap("deps", ".", "deps.2", None, "Refresh the lockfiles", facts, "add")

    # ---- security data freshness -----------------------------------------------

    def security_runs(self, dimension):
        """The tier 1 runs of one security dimension, with counts as integers."""
        runs = []
        for item in self.t1.get("security_runs") or []:
            if isinstance(item, dict) and item.get("dimension") == dimension:
                count = lambda key: item[key] if isinstance(item.get(key), int) and item[key] > 0 else 0
                runs.append({"tool": str(item.get("tool") or "?"), "high": count("high"),
                             "critical": count("critical"), "findings": count("findings"),
                             "ran_at": str(item.get("ran_at") or "")[:10]})
        return runs

    def security_tools(self, dimension):
        """(tool names, CI rows) of the tools configured for a security dimension."""
        category = {"deps": "deps_audit"}.get(dimension, dimension)
        rows = [r for sub in self.subs for r in self.cfg_rows(sub, category)]
        rows += [r for r in (self.det.get("shared") or []) if r.get("category") == category]
        rows += [r for r in self.precommit_rows if r.get("category") == category]
        rows = [r for r in rows if not document_tool(r)]              # a link checker is no security tool
        ci = [r for r in self.ci_of(category) if not document_tool(r)]
        if dimension == "secrets":
            names = ("gitleaks", "trufflehog")
            rows = [r for r in rows if r.get("tool") in names]
            ci = [r for r in ci if r["tool"] in names]
        return sorted({r["tool"] for r in rows + ci}), ci

    def security_freshness(self):
        workflows = self.gh_get("runs", "workflows")
        last_by_path = {}
        for flow in workflows.values() if isinstance(workflows, dict) else []:
            if isinstance(flow, dict) and flow.get("path") and days_between(self.now, flow.get("last_run") or "") is not None:
                last_by_path[flow["path"]] = max(last_by_path.get(flow["path"], ""), flow["last_run"][:10])
        settings = self.gh_get("security_and_analysis")
        settings = settings if isinstance(settings, dict) else {}
        entries = []
        for dimension in SECURITY_DIMENSIONS:
            tools, ci = self.security_tools(dimension)
            if dimension == "static" and any(settings.get(k) == "enabled" for k in (
                    "advanced_security", "code_security", "code_scanning_default_setup")):
                tools = sorted(set(tools) | {"github-code-scanning"})
            continuous = dimension == "secrets" and (settings.get("secret_scanning") == "enabled" or
                                                     settings.get("secret_scanning_push_protection") == "enabled")
            if continuous:
                tools = sorted(set(tools) | {"github-secret-scanning"})
            if not tools:
                continue
            found = [(last_by_path[r["file"]], 1, "ci:" + r["file"]) for r in ci if r.get("file") in last_by_path]
            analysis = self.gh_get("code_scanning", "last_analysis")
            if dimension == "static" and days_between(self.now, analysis or "") is not None:
                found.append((analysis[:10], 0, "code-scanning"))
            runs = [r for r in self.security_runs(dimension) if days_between(self.now, r["ran_at"]) is not None]
            found += [(r["ran_at"], 2, "tier1") for r in runs]
            last = max(found) if found else None
            age = max(days_between(self.now, last[0]), 0) if last else None
            if continuous:
                stale, why = False, "GitHub secret scanning is on: continuous"
            elif last is None:
                stale, why = True, "no run date visible"
            elif age > SECURITY_STALE_DAYS:
                stale, why = True, "last data %d days ago, over %d" % (age, SECURITY_STALE_DAYS)
            else:
                stale, why = False, "last data %d days ago" % age
            counts = {"tools": sorted({r["tool"] for r in runs}), "high": sum(r["high"] for r in runs),
                      "critical": sum(r["critical"] for r in runs), "findings": sum(r["findings"] for r in runs),
                      "ran_at": max(r["ran_at"] for r in runs)} if runs else None
            entries.append({"dimension": dimension, "layer": DIMENSION_LAYER[dimension], "tools": tools,
                            "last_data": last[0] if last else None,
                            "source": last[2] if last else None, "age_days": age, "stale": stale, "why": why,
                            "run": counts})
        return entries

    # ---- arch ---------------------------------------------------------------

    def arch(self, sub):
        path = sub["path"]
        loc = sum((v or {}).get("loc", 0) for v in (sub.get("stats") or {}).values())
        if self.kinds[path] == "scripts" or loc < ARCH_MIN_LOC:
            why = "Scripts project." if self.kinds[path] == "scripts" else "Under 3,000 source lines."
            return self.add("arch", path, None, "arch.na", why, [], status="not_applicable")
        langs = self.langs(sub)
        docs = self.det.get("architecture_docs") or []
        cfg = self.cfg_rows(sub, "arch")
        ci_all = self.ci_of("arch", langs, sub=sub)
        names = sorted({r["tool"] for r in cfg + ci_all})
        facts = ["%s %s%s" % (d["kind"], d["path"], ":%s" % d["line"] if d.get("line") else "") for d in docs[:3]]
        facts += [evidence(r) for r in (cfg + ci_all)[:2]]
        enforced = []
        for name in names:
            row = ([r for r in cfg if r["tool"] == name] + [r for r in ci_all if r["tool"] == name])[0]
            host = row.get("rides_on") or next((r.get("rides_on") for r in cfg if r["tool"] == name), None)
            if host is None:
                ok = any(r["tool"] == name and blocking(r) for r in ci_all)
            elif host == "tests":
                suites = [s for s in self.suites[path] if s["language"] == TOOL_LANGUAGE.get(name, s["language"])
                          or name in ("archunit",)]
                ok = bool(suites) and all(self.suite_state(sub, s) is True for s in suites)
            else:
                ok = any(blocking(r) and r["tool"] == host for r in self.ci_of("lint", langs, sub=sub))
            if ok:
                enforced.append(name)
        members = sub.get("members") or []
        if "rust" in langs and len(members) >= 2 and (sub.get("workspace") or {}).get("kind") == "cargo":
            enforced.append("cargo workspace")
            facts.append("detect.json#/subprojects/%d/members: %d crates" % (self.sub_index.get(path, 0), len(members)))
        if enforced:
            fresh = [d for d in docs if (days_between(self.now, d.get("last_commit") or "") or 1e9) <= 365]
            if fresh:
                return self.add("arch", path, 3, "arch.3", "Architecture rules block in CI; docs are current.", facts)
            self.add("arch", path, 2, "arch.2", "Architecture rules run in blocking CI.", facts)
            return self.gap("arch", path, "arch.2", None, "Update the architecture doc or add an ADR (none changed in 12 months)"
                            if docs else "Write down the architecture: ARCHITECTURE.md or an ADR folder", facts, "add")
        if docs or names:
            self.add("arch", path, 1, "arch.1", "Architecture %s, rules not enforced in CI." % (
                "documented" if docs else "tool configured"), facts)
            if names:
                return self.gap("arch", path, "arch.1", "enforce", "Run %s in blocking CI" % ", ".join(names), facts,
                                "enforce")
            return self.gap("arch", path, "arch.1", "rules", "Add architecture rules to CI (import-linter, ArchUnit, "
                            "dependency-cruiser or similar)", facts, "add")
        self.add("arch", path, 0, "arch.0", "No architecture doc or rule tool.", [])
        self.gap("arch", path, "arch.0", None, "Write ARCHITECTURE.md and add one enforced architecture rule", [], "add")

    # ---- deadcode, testdepth, evals ---------------------------------------------

    def small_or_scripts(self, sub):
        """The arch.na rule: why the dimension does not apply to the subproject, or None."""
        path = sub["path"]
        loc = sum((v or {}).get("loc", 0) for v in (sub.get("stats") or {}).values())
        if self.kinds[path] == "scripts":
            return "Scripts project."
        if loc < ARCH_MIN_LOC:
            return "Under 3,000 source lines."
        return None

    def deadcode(self, sub):
        path = sub["path"]
        why = self.small_or_scripts(sub)
        if why:
            return self.add("deadcode", path, None, "deadcode.na", why, [], status="not_applicable")
        langs = [l for l in self.langs(sub) if l in DEADCODE_LANGUAGES]
        if not langs:
            return self.add("deadcode", path, None, "deadcode.na",
                            "No well-known dead-code tool for %s." % ", ".join(
                                LANGUAGE_TITLES.get(l, l) for l in self.langs(sub)), [], status="not_applicable")
        has, block, facts = {}, {}, []
        for lang in langs:
            cfg = [r for r in self.cfg_rows(sub, "deadcode") if r["language"] == lang]
            ci = self.ci_of("deadcode", [lang], sub=sub)
            has[lang] = bool(cfg or ci)
            block[lang] = any(blocking(r) for r in ci)
            facts += [evidence(r) for r in (cfg + ci)[:1]]
        hot = self.hot_in(sub, langs)
        named = ", ".join(LANGUAGE_TITLES.get(l, l) for l in langs)
        if not any(has.values()):
            self.add("deadcode", path, 0, "deadcode.0", "No dead-code tool for %s." % named, [])
            return self.gap("deadcode", path, "deadcode.0", None,
                            "Add a dead-code tool for %s (vulture, knip, cargo-machete, deadcode) and run it in CI"
                            % named, [], "add", hot)
        if not any(block.values()):
            self.add("deadcode", path, 1, "deadcode.1", "Dead-code tool configured, not blocking in CI.", facts)
            return self.gap("deadcode", path, "deadcode.1", None, "Run the dead-code tool as a blocking CI step",
                            facts, "enforce", hot)
        missing = [l for l in langs if not block[l]]
        if missing:
            partial = {"covered": len(langs) - len(missing), "total": len(langs), "missing": missing,
                       "unit": "languages"}
            self.add("deadcode", path, 2, "deadcode.2", "Dead-code tool blocks for some languages.", facts,
                     partial=partial)
            return self.gap("deadcode", path, "deadcode.2", None,
                            "Run a dead-code tool in blocking CI for %s" % ", ".join(
                                LANGUAGE_TITLES.get(l, l) for l in missing), facts,
                            "enforce" if any(has[l] for l in missing) else "add", hot)
        self.add("deadcode", path, 3, "deadcode.3", "Dead-code tools block in CI for every language.", facts)

    def suite_runs_in_ci(self, sub, technique):
        """The file of a test technique is in a suite that blocking CI runs (a manifest or config file: any suite)."""
        suites = self.suites[sub["path"]]
        file = technique["file"]
        holding = [(norm(suite_scope(s["path"])), s) for s in suites if under(file, norm(suite_scope(s["path"])))]
        deepest = max([len(scope) for scope, _s in holding] or [0])
        pool = [s for scope, s in holding if len(scope) == deepest] or suites
        return any(self.suite_state(sub, s) is True for s in pool)

    def testdepth(self, sub):
        path = sub["path"]
        why = self.small_or_scripts(sub)
        if why:
            return self.add("testdepth", path, None, "testdepth.na", why, [], status="not_applicable")
        langs = self.langs(sub)
        techniques = [t for t in sub.get("test_techniques") or [] if isinstance(t, dict)]
        hot = self.hot_in(sub, langs)
        facts = [evidence(t) for t in techniques[:3]]
        if not techniques:
            self.add("testdepth", path, 0, "testdepth.0", "No property, fuzz, snapshot, contract or mutation tests.",
                     [])
            return self.gap("testdepth", path, "testdepth.0", None,
                            "Add a property-based, snapshot or fuzz test to the most changed module and run it in CI",
                            [], "add", hot)
        core = [t for t in techniques if t.get("technique") in TECHNIQUES_IN_SUITES]
        running = [t for t in core if self.suite_runs_in_ci(sub, t)]
        mutation = [t for t in techniques if t.get("technique") == "mutation"]
        mutation_ci = [r for r in self.ci_of("mutation", langs, sub=sub)]
        if not running:
            if core:
                self.add("testdepth", path, 1, "testdepth.1", "Test technique present, but no blocking CI step runs it.",
                         facts)
                return self.gap("testdepth", path, "testdepth.1", None,
                                "Run the suite that holds %s in blocking CI" % core[0].get("tool"), facts, "enforce",
                                hot)
            self.add("testdepth", path, 1, "testdepth.1", "Mutation testing only; no property, fuzz, snapshot or contract test.",
                     facts)
            return self.gap("testdepth", path, "testdepth.1", None,
                            "Add a property-based, snapshot or fuzz test and run it in blocking CI", facts, "add", hot)
        if not mutation_ci:
            self.add("testdepth", path, 2, "testdepth.2", "Property, snapshot, fuzz or contract tests run in blocking CI.",
                     facts)
            return self.gap("testdepth", path, "testdepth.2", None,
                            "Run a mutation tool (mutmut, Stryker, cargo-mutants, PIT) in CI, on a schedule if it is slow",
                            facts + [evidence(t) for t in mutation[:1]], "enforce" if mutation else "add", hot)
        self.add("testdepth", path, 3, "testdepth.3", "Deep tests run in blocking CI; a mutation tool runs in CI.",
                 facts + [evidence(mutation_ci[0])])

    def eval_item_runs(self, item):
        """The CI rows that run one eval fact."""
        rows = []
        folder = item.get("folder")
        pattern = re.compile(r"(?<![\w./-])(?:\./)?%s(?:/|\s|$)" % re.escape(folder)) if folder else None
        for row in self.ci_rows_all:
            if item["tool"] not in ("evals-folder", "openai-evals") and row.get("tool") == item["tool"]:
                rows.append(row)
            elif folder and row.get("tool") == "eval-script" and under(row.get("via_file") or "", folder):
                rows.append(row)
            elif pattern and any(pattern.search(c) for c in row.get("commands") or []):
                rows.append(row)
            elif item["tool"] == "openai-evals" and any("oaieval" in c for c in row.get("commands") or []):
                rows.append(row)
        return rows

    def evals(self, sub):
        path = sub["path"]
        sdks = [s for s in sub.get("llm_sdks") or [] if isinstance(s, dict)]
        if not sdks:
            return self.add("evals", path, None, "evals.na", "No LLM SDK dependency.", [], status="not_applicable")
        items = [i for i in self.det.get("evals") or [] if isinstance(i, dict) and
                 (under(dir_of(i.get("file") or "."), path) or self.owner_of(i.get("file") or ".") in (None, "."))]
        facts = ["%s:%s (%s SDK)" % (sdks[0]["file"], sdks[0].get("line", 1), sdks[0]["sdk"])]
        facts += [evidence(i) for i in items[:2]]
        ci_runs = self.ci_of("evals", sub=sub)
        facts += [evidence(r) for r in ci_runs[:1]]
        if not items and not ci_runs:
            self.add("evals", path, 0, "evals.0", "LLM SDK in use; no eval suite found.", facts)
            return self.gap("evals", path, "evals.0", None,
                            "Add an eval suite for the LLM calls (promptfoo, inspect_ai or deepeval) and run it in CI",
                            facts, "add")
        runs = [r for i in items for r in self.eval_item_runs(i)] + (ci_runs if not items else [])
        if not runs:
            self.add("evals", path, 1, "evals.1", "Evals exist; no CI step runs them.", facts)
            return self.gap("evals", path, "evals.1", None, "Run the evals in CI", facts, "enforce")
        if not any(blocking(r) for r in runs):
            self.add("evals", path, 2, "evals.2", "CI runs the evals, but not on pull requests.", facts)
            return self.gap("evals", path, "evals.2", None, "Run the evals on pull requests as a blocking step",
                            facts, "enforce")
        self.add("evals", path, 3, "evals.3", "Evals run in blocking CI.", facts)

    def assurance(self):
        """The assurance signal of detect.json: formal methods (layer 4), runtime (5) and hermetic builds (6)."""
        info = self.det.get("assurance") if isinstance(self.det.get("assurance"), dict) else {}
        out = {}
        for key, layer in ASSURANCE_LAYER.items():
            out[key] = [dict(item, layer=layer) for item in info.get(key) or [] if isinstance(item, dict)]
        return out

    # ---- hotspots --------------------------------------------------------------

    def hotspot_table(self):
        out = []
        supp = {}
        for lang_info in (self.det.get("suppressions") or {}).values():
            for item in lang_info.get("top_files") or []:
                supp[item["file"]] = item["count"]
        for index, item in enumerate(self.hot_files):
            match = self.hotspot_suite(item)
            state = False
            suite_path = None
            if match:
                sub, suite, _scope = match
                suite_path = suite["path"]
                state = self.suite_state(sub, suite)
            owner = self.owner_of(item["path"])
            record = [x for x in self.subs if x["path"] == owner]
            linted = any(blocking(r) for r in self.ci_of("lint", [item.get("language")],
                                                         sub=record[0] if record else None))
            out.append({"path": item["path"], "language": item.get("language"), "score": item.get("score"),
                        "loc": item.get("loc"), "commits": item.get("commits"), "authors": item.get("authors"),
                        "top_author_share": item.get("top_author_share"), "tests_in_ci": state,
                        "test_suite": suite_path, "suppressions": supp.get(item["path"]),
                        "linted_in_ci": linted, "rank": index + 1, "layer": DIMENSION_LAYER["hotspots"]})
        return out

    def hotspot_gaps(self, table):
        for row in table:
            owner = self.owner_of(row["path"]) or "."
            no_tests_at_all = any(r["id"] == "tests" and r["subproject"] == owner and r["rule"] == "tests.0"
                                  for r in self.rows)
            if row["test_suite"] is None and not no_tests_at_all and not self.documents:
                self.gap("hotspots", owner, "no-tests", row["path"],
                         "Add tests for the hotspot %s (no test suite covers it)" % row["path"],
                         ["hotspots.json#/files/%d: %s commits" % (row["rank"] - 1, row["commits"])], "add",
                         [row["path"]])
            share = row.get("top_author_share")
            if self.profile["authors"] == "team" and share is not None and share >= 0.9:
                self.gap("hotspots", owner, "single-author", row["path"],
                         "Spread knowledge of %s: one author wrote %d%% of its changes" % (row["path"], round(share * 100)),
                         ["hotspots.json#/files/%d/top_author_share = %s" % (row["rank"] - 1, share)], "large",
                         [row["path"]])

    # ---- contention ----------------------------------------------------------------

    def contention_signal(self):
        info = self.hot.get("contention")
        if not isinstance(info, dict):
            return {"available": False, "why": "hotspots.json has no contention signal", "layer": 1}
        keep = ("path", "changes", "share", "kind", "additive_share", "version_only_share", "union_merge")
        return {"available": True, "window_days": info.get("window_days"), "changes": info.get("changes"),
                "min_changes": info.get("min_changes"), "note": info.get("note"), "layer": 1,
                "files": [{k: f.get(k) for k in keep} for f in info.get("files") or [] if isinstance(f, dict)]}

    def cochange_partners(self, path):
        pairs = []
        for item in self.hot.get("cochange") or []:
            if item.get("a") == path:
                pairs.append((item.get("b"), item.get("commits") or 0))
            elif item.get("b") == path:
                pairs.append((item.get("a"), item.get("commits") or 0))
        return sorted(pairs, key=lambda p: (-p[1], str(p[0])))[:3]

    def contention_gaps(self):
        signal = self.contention_signal()
        total = signal.get("changes") or 0
        for index, item in enumerate(signal.get("files") or []):
            advice = CONTENTION_ADVICE.get(item["kind"])
            count = item.get("changes") or 0
            num, den = CONTENTION_GAP_SHARE
            if advice is None or count < CONTENTION_GAP_CHANGES or count * den < total * num:
                continue
            text, effort = advice
            if item["kind"] == "large_module":
                partners = self.cochange_partners(item["path"])
                if partners:
                    text += " (it changes together with %s)" % ", ".join("%s: %d commits" % p for p in partners)
            what = "Cut merge conflicts on %s (%d of %d changes in %d days): %s." % (
                item["path"], count, total, signal.get("window_days") or 0, text)
            if (item.get("additive_share") or 0) >= CONTENTION_ADDITIVE_SHARE and not item.get("union_merge") \
                    and item["kind"] not in ("lockfile", "generated") \
                    and posixpath.splitext(item["path"])[1].lower() not in STRUCTURED_EXT:
                what += " " + CONTENTION_UNION_ADVICE
                effort = "enforce"
            gap_id = "contention:.:%s:%s" % (item["kind"], target_slug(item["path"]))
            facts = ["hotspots.json#/contention/files/%d: %d changes of %d, kind %s, share %s" % (
                index, count, total, item["kind"], item.get("share")),
                "hotspots.json#/contention/files/%d/additive_share = %s" % (index, item.get("additive_share")),
                "hotspots.json#/contention/files/%d/version_only_share = %s" % (index, item.get("version_only_share"))]
            self.gap("contention", ".", item["kind"], target_slug(item["path"]), what, facts, effort)
            num2, den2 = CONTENTION_DOUBLE_SHARE
            if count * den2 >= total * num2:
                self.boosts[gap_id] = 2.0

    # ---- priority -----------------------------------------------------------------

    def prioritise(self):
        top5 = {item["path"] for item in self.hot_files[:5]}
        top15 = {item["path"] for item in self.hot_files}
        for gap in self.gaps:
            weight = WEIGHTS[gap["dimension"]]
            if gap["dimension"] == "secrets" and self.profile["visibility"] != "public":
                weight = 3
            files = gap["hotspot_files"]
            factor = 2.0 if any(f in top5 for f in files) else (1.5 if any(f in top15 for f in files) else 1.0)
            gap["priority"] = round(weight * factor * EFFORT_FACTOR[gap["effort"]] * self.boosts.get(gap["id"], 1), 3)


def build(det, hot, gh=None, tier1=None, decisions=None, previous=None, now=None, compared_with=None,
          input_names=None):
    """score.json as a dict."""
    scorer = Scorer(det, hot, gh, tier1, now)
    for sub in scorer.subs:
        if scorer.documents:
            for dim in ("types", "tests", "coverage", "arch", "deadcode", "testdepth", "evals"):
                scorer.documents_na(dim, sub["path"])
            scorer.setup(sub)
            continue
        scorer.lint(sub)
        scorer.types(sub)
        scorer.tests(sub)
        scorer.coverage(sub)
        scorer.setup(sub)
        scorer.arch(sub)
        scorer.deadcode(sub)
        scorer.testdepth(sub)
        scorer.evals(sub)
    if scorer.documents:
        scorer.documents_lint()
        scorer.documents_static()
    else:
        scorer.static()
    scorer.secrets()
    scorer.ci()
    scorer.ci_speed()
    scorer.docs()
    scorer.agents()
    scorer.deps()
    table = scorer.hotspot_table()
    scorer.hotspot_gaps(table)
    scorer.ci_health_gaps()
    scorer.contention_gaps()
    scorer.prioritise()
    order = {d: i for i, d in enumerate(DIMENSION_ORDER)}
    scorer.rows.sort(key=lambda r: (order[r["id"]], r["subproject"]))
    dismissed, regressed, deferred = [], [], []
    ranking = []
    for gap in scorer.gaps:
        decision = (decisions or {}).get(gap["id"]) or {}
        status = decision.get("status")
        if status == "dismissed":
            dismissed.append({"id": gap["id"], "what": gap["what"], "reason": decision.get("reason", ""),
                              "date": decision.get("date", "")})
            continue
        if status == "later":
            gap["priority"] = round(gap["priority"] * 0.5, 3)
            gap["decision"] = "later"
            deferred.append(gap["id"])
        if status == "done":
            regressed.append({"id": gap["id"], "what": gap["what"], "reason": decision.get("reason", ""),
                              "date": decision.get("date", "")})
        ranking.append(gap)
    ranking.sort(key=lambda g: (-g["priority"], g["layer"], order[g["dimension"]], g["id"]))
    scorer.not_applicable.sort(key=lambda n: n["id"])
    result = {
        "as_of": scorer.now.isoformat(), "repo": det.get("repo"), "commit": det.get("commit"),
        "default_branch": det.get("default_branch"), "profile": scorer.profile, "dimensions": scorer.rows,
        "hotspots": table, "contention": scorer.contention_signal(), "ci_health": scorer.ci_health(), "security_freshness": scorer.security_freshness(),
        "assurance": scorer.assurance(),
        "gaps": ranking,
        "dismissed": sorted(dismissed, key=lambda d: d["id"]), "regressed": sorted(regressed, key=lambda d: d["id"]),
        "deferred": sorted(deferred), "not_applicable": scorer.not_applicable,
        "tier1": bool(tier1), "inputs": input_names or {}, "changes": None,
    }
    if previous is not None:
        result["changes"] = changes_between(result, previous, compared_with)
    return result


def changes_between(current, previous, compared_with=None):
    """Per-dimension change and gap churn of a score dict against an earlier one."""
    kinds = [(data.get("profile") or {}).get("kind") if isinstance(data.get("profile"), dict) else None
             for data in (previous, current)]
    if None not in kinds and kinds[0] != kinds[1] and "documents" in kinds:
        # The rows and the gap ids of a documents repository mean other things: nothing compares.
        return {"compared_with": compared_with, "profile_changed": {"before": kinds[0], "after": kinds[1]},
                "dimensions": [{"id": row["id"], "subproject": row["subproject"], "change": "new", "before": None,
                                "after": row["level"]} for row in current["dimensions"]],
                "gaps": {"closed": [], "new": sorted(g["id"] for g in current["gaps"]), "still_open": []}}
    before = {(r["id"], r["subproject"]): r for r in previous.get("dimensions") or []}
    rows = []
    for row in current["dimensions"]:
        old = before.get((row["id"], row["subproject"]))
        if old is None:
            change = "new"
        elif row["level"] is not None and old.get("level") is not None:
            change = "up" if row["level"] > old["level"] else ("down" if row["level"] < old["level"] else "same")
        elif row["level"] == old.get("level") and row["summary"] == old.get("summary") and \
                row["facts"] == old.get("facts"):
            change = "same"
        else:
            change = "changed"
        rows.append({"id": row["id"], "subproject": row["subproject"], "change": change,
                     "before": old.get("level") if old else None, "after": row["level"]})
    now_ids = {g["id"] for g in current["gaps"]}
    handled = now_ids | {d["id"] for d in current["dismissed"]} | {n["id"] for n in current["not_applicable"]}
    old_gaps = {g["id"]: g for g in previous.get("gaps") or []}
    old_ids = set(old_gaps) | {d["id"] for d in previous.get("dismissed") or []}
    closed = [{"id": i, "dimension": old_gaps[i]["dimension"], "what": old_gaps[i]["what"]}
              for i in sorted(set(old_gaps) - handled)]
    return {"compared_with": compared_with, "dimensions": rows,
            "gaps": {"closed": closed, "new": sorted(now_ids - old_ids), "still_open": sorted(now_ids & old_ids)}}


# --------------------------------------------------------------------------
# Decisions and the command line
# --------------------------------------------------------------------------

def load_json(path, what):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        raise SystemExit("score.py: cannot read %s %s: %s" % (what, path, exc))


def decide(argv):
    parser = argparse.ArgumentParser(prog="score.py decide", description="Record a decision about a gap.")
    parser.add_argument("gap_id")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dismiss", action="store_const", const="dismissed", dest="status")
    group.add_argument("--later", action="store_const", const="later", dest="status")
    group.add_argument("--done", action="store_const", const="done", dest="status")
    parser.add_argument("--reason", required=True)
    parser.add_argument("--file", default=os.path.join(".repo-healthcheck", "decisions.json"))
    parser.add_argument("--date", default=datetime.date.today().isoformat())
    args = parser.parse_args(argv)
    data = {}
    if os.path.exists(args.file):
        data = load_json(args.file, "decisions")
        if not isinstance(data, dict):
            raise SystemExit("score.py: %s must hold a JSON object" % args.file)
    data[args.gap_id] = {"status": args.status, "reason": args.reason, "date": args.date}
    folder = os.path.dirname(os.path.abspath(args.file))
    os.makedirs(folder, exist_ok=True)
    with open(args.file, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True, ensure_ascii=False)
        handle.write("\n")
    sys.stdout.write("%s: %s\n" % (args.gap_id, args.status))
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "decide":
        return decide(argv[1:])
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0] + " See the module docstring for the output.",
        epilog="Decisions: .repo-healthcheck/decisions.json maps a gap id to "
               '{"status": "dismissed"|"later"|"done", "reason": "...", "date": "YYYY-MM-DD"}. '
               "A dismissed gap leaves the ranking; later halves its priority; done is informational "
               "(listed under regressed when the gap is detected again). Gap ids are printed in the report "
               'next to each recommendation. `score.py decide ID --dismiss --reason "..."` edits the file.')
    parser.add_argument("--detect", required=True)
    parser.add_argument("--hotspots", required=True)
    parser.add_argument("--ghfacts")
    parser.add_argument("--tier1")
    parser.add_argument("--decisions", help="default: .repo-healthcheck/decisions.json in the scanned repository")
    parser.add_argument("--previous", help="an earlier score.json to compare with")
    parser.add_argument("--now", help="YYYY-MM-DD for the lockfile age (default: today)")
    parser.add_argument("-o", "--output")
    args = parser.parse_args(argv)
    det = load_json(args.detect, "detect")
    hot = load_json(args.hotspots, "hotspots")
    gh = load_json(args.ghfacts, "ghfacts") if args.ghfacts else None
    tier1 = load_json(args.tier1, "tier1") if args.tier1 else None
    decisions_path = args.decisions
    if decisions_path is None and det.get("repo"):
        candidate = os.path.join(det["repo"], ".repo-healthcheck", "decisions.json")
        decisions_path = candidate if os.path.exists(candidate) else None
    decisions = load_json(decisions_path, "decisions") if decisions_path else None
    previous = load_json(args.previous, "previous score") if args.previous else None
    try:
        now = datetime.date.fromisoformat(args.now) if args.now else None
    except ValueError:
        raise SystemExit("score.py: --now must be YYYY-MM-DD")
    names = {"detect": os.path.basename(args.detect), "hotspots": os.path.basename(args.hotspots)}
    if args.ghfacts:
        names["ghfacts"] = os.path.basename(args.ghfacts)
    result = build(det, hot, gh, tier1, decisions, previous, now,
                   os.path.basename(args.previous) if args.previous else None, names)
    text = json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if args.output:
        folder = os.path.dirname(os.path.abspath(args.output))
        os.makedirs(folder, exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
