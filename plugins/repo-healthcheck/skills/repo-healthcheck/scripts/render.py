#!/usr/bin/env python3
"""Render a repo-healthcheck findings.json (schema 2) and its score.json as a Markdown report.

    render.py findings.json [-o report.md] [--share share.md] [--previous OLD.json | --no-previous]

Writes the report (default report-<stamp>.md beside the input), a share file of at
most 15 lines for a pull request or chat (default share-<stamp>.md beside the input),
then prints a terminal summary: the headline, the top five actions with their first
command, the "since last run" counts and the absolute report path. Standard library
only; Python 3.9+.

render.py lays out; it does not judge. Levels, gaps, the profile, hotspots, the contention table
(layer 1, at most 8 rows) and changes come from the score.json that findings["score"] names (beside the findings file); the
model writes the headline, the recommendations, overrides and reviews.

findings.json, schema 2 (an error names the field):

    schema 2, repo, stamp (YYYY-MM-DDTHHMM, local time), headline, score (file name),
    recommendations[], not_checked[]
    optional: lang (the report's language, e.g. en or zh), text {English string: translation}, commit, inputs {detect, hotspots, ghfacts: file names},
              overrides[] {dimension, subproject, level 0-3, reason}, reviews {}
    recommendations[]  {gap, title, why, impact high|medium|low, effort small|medium|large,
                        first_step {file, snippet, command, verify}, reorder_reason, layer?}
                       layer (1-7, optional) is the layer of a tier 2 ("extra:") recommendation;
                       a shape finding's recommendation uses 1. A recommendation of a score.json gap
                       shows that gap's layer.
                       gap is a gap id of score.json, or "extra:<slug>" for a tier 2 finding.
    not_checked[]      {what, why, how_to_run?}

Validation
    * first_step needs `verify` and a `snippet` or a `command`.
    * A first_step text (snippet, command, verify) that is prose is rejected: more than one
      sentence (two or more of . ! ? followed by space or the end) and none of the code
      characters ` $ | = / { } ( ) < >. A command is at most 12 lines.
    * Every `gap` exists in score.json (or starts with "extra:").
    * The order of recommendations follows the gaps' priority order in score.json. A
      recommendation placed above one with a higher-priority gap needs `reorder_reason`.

Previous runs: the newest findings-<stamp>.json older than this one beside it (an old
findings-YYYY-MM-DD.json counts; schema 1 files give level changes only, no gap changes).
The score.json `changes` block (made with score.py --previous) wins when present.
A "Security data" section after the scorecard lists score.json's security_freshness (tools, last
data and source, age, fresh or stale, and the counts of a tier 1 security run). share.md gets one
line only when an entry is stale. The Change column is left out on a first run (no previous run).

Language. The scripts hold English only. For a report in another language the model writes the
fixed wording itself: findings["text"] maps each English string this report prints to its
translation (class Text has the rules), and

    render.py findings.json --strings

prints exactly those strings, one JSON string per line, and writes no file. A string without a
translation stays English; a key the report does not print, or a translation that drops a %s or
%d, is ignored with a warning on stderr and is never an error.
For a documents repository (score.json profile.kind is documents) the line under the title says so,
and the lint and static rows are named for what they check there: Markdown and prose lint, links
inside the repository. The report of a code repository does not change.
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score as scoring  # noqa: E402  (changes_between for a previous run without a changes block)

DIMENSIONS = [("lint", "Lint and formatting"), ("types", "Type checking"), ("static", "Static analysis and security"),
              ("secrets", "Secret scanning"), ("tests", "Tests"), ("coverage", "Coverage"), ("ci", "CI"),
              ("ci_speed", "CI speed"), ("setup", "Setup and reproducibility"), ("docs", "Docs"), ("agents", "Agent instructions"),
              ("deps", "Dependencies"), ("arch", "Architecture"), ("deadcode", "Dead code"),
              ("testdepth", "Test depth"), ("evals", "Evals")]
DIMENSION_ORDER = {key: i for i, (key, _n) in enumerate(DIMENSIONS)}
NAMES = dict(DIMENSIONS)
LEVEL_NAMES = {0: "absent", 1: "present", 2: "enforced", 3: "effective"}

# Every fixed string of a report, in English. A report in another language gets them from
# findings["text"] (English string -> translation); see Text.
STRINGS = {
    "title": "Repo healthcheck report: %s", "commit": "Commit: %s", "date": "Date: %s",
    "compared": "compared with %s", "first": "Do these first", "no_recs": "No recommendations.",
    "why": "Why: %s", "verify": "Verify: %s", "touches": "Touches hotspots: %s",
    "since": "Since last run", "closed": "Closed gaps (%d)", "new": "New gaps (%d)",
    "regressed": "Regressions: marked done, detected again (%d)", "levels_changed": "Level changes (%d)",
    "nothing": "none", "scorecard": "Scorecard", "columns": ["Dimension", "Level", "Summary", "Change"],
    "legend": "Levels: 0 absent, 1 present, 2 enforced, 3 effective. unknown: a fact is not visible, "
              "the level is not guessed. n/a: does not apply to this repository.",
    "more": "More recommendations", "hotspots": "Hotspots",
    "hot_columns": ["File", "Commits", "LOC", "Tests in CI", "Top author"], "evidence": "Evidence",
    "override": "Override to level %s: %s", "not_checked": "Not checked", "to_run": "To run it: %s",
    "none_skipped": "Nothing was skipped.", "dismissed": "Dismissed", "reason": "reason",
    "levels": LEVEL_NAMES, "unknown": "unknown (needs: %s)", "na": "n/a", "partial": "partial: %d of %d %s",
    "searched": "Searched: %s",
    "searched_in": {"lint": "linter configs, package scripts, hooks, CI steps",
                    "types": "type checker configs, package scripts, CI steps",
                    "static": "security analysis configs, CI steps, GitHub settings",
                    "secrets": "scanner configs, CI steps, GitHub settings",
                    "tests": "test files and CI steps", "coverage": "coverage configs and CI steps",
                    "ci": "CI workflow files", "ci_speed": "pull request CI run times, branch protection, CI files",
                    "setup": "lockfiles, toolchain pins, task runners",
                    "docs": "README and CONTRIBUTING",
                    "agents": "AGENTS.md, CLAUDE.md, .claude/CLAUDE.md and the files they import",
                    "deps": "lockfiles, update bot configs, CI audits",
                    "arch": "architecture docs and rule tool configs",
                    "deadcode": "dead-code tool configs, package scripts, CI steps",
                    "testdepth": "test dependencies, mutation tool configs, CI steps",
                    "evals": "eval tool configs, eval folders, LLM SDK dependencies, CI steps"},
    "yes": "yes", "no": "no", "unk": "unknown", "new_row": "new", "names": NAMES,
    "documents": "Profile: documents repository",
    "profile_changed": "The profile changed from %s to %s: the rows are new and the gaps are not compared.",
    "doc_names": {"lint": "Markdown and prose lint", "static": "Links inside the repository"},
    "doc_searched_in": {"lint": "Markdown, prose and spelling tool configs, package scripts, hooks, CI steps",
                        "static": "link checker configs, hooks, CI steps, the links between the Markdown files"},
    "summary_first": "Do these first:", "summary_cmd": "first step: %s", "report": "Report: %s",
    "summary_since": "Since last run: %d closed, %d new, %d regressed.", "share_first": "Do first:",
    "share_card": "Scorecard: %s",
    "security": "Security data",
    "security_columns": ["Check", "Tools", "Last data", "Age", "State"],
    "security_note": "Security tools are checked by config, CI rows and GitHub settings. Data older than %d days, "
                     "or with no visible run date, is stale: the skill runs the tools only if you agree.",
    "age": "%d days", "fresh": "fresh", "stale": "stale", "continuous": "continuous",
    "why_old": "older than %d days", "why_none": "no run date visible",
    "security_run": "%s ran %s: %d high, %d critical, %d findings (%s)",
    "share_stale": "Security data is %d days old: rerun with consent",
    "share_no_date": "Security data has no visible run date: rerun with consent",
    "layer_heading": "Layer %d: %s", "layer": "Layer: %d %s",
    "layer_names": {"1": "Codebase shape", "2": "Static analysis", "3": "Testing", "4": "Formal methods",
                    "5": "Runtime", "6": "Feedback loop", "7": "Agent judgment"},
    "shape_note": "Shape findings of the tier 2 review (no level):",
    "contention_note": "Files that most changes edit (%d changes in the last %d days; no level):",
    "contention_columns": ["File", "Kind", "Changes", "Share"],
    "assurance_names": {"formal": "formal", "runtime": "runtime", "hermetic": "hermetic build"},
    "assurance_ci": "checked in CI", "assurance_no_ci": "not checked in CI",
    "no_gaps_note": "Gap changes are not available: the previous run has no score file.",
}
PLACEHOLDER = re.compile(r"%[sd]")

STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{4}$")
FINDINGS_NAME = re.compile(r"^findings-(\d{4}-\d{2}-\d{2}(?:T\d{4})?).*\.json$")
IMPACT = ("high", "medium", "low")
EFFORT = ("small", "medium", "large")
TOP = 5
MAX_COMMAND_LINES = 12
SHARE_LINES = 15
CODE_CHARS = set("`$|=/{}()<>")
HOTSPOT_ROWS = 10
SHAPE_ROWS = 5
ASSURANCE_ROWS = 8
CONTENTION_ROWS = 8


class FindingsError(ValueError):
    """The findings file is not valid; the message names the field."""


class Text:
    """The wording of one report: STRINGS, each string replaced by its translation in findings["text"].

    findings["text"] maps an English string to the same string in the report's language. The keys
    are the English strings themselves, exactly as `render.py --strings` prints them: the fixed
    strings of STRINGS that this report uses (with their %s and %d), the dimension names, and the
    English texts that come from score.json (each row's summary and `needs`, the unit of a partial
    row, the `what` of a gap in "Since last run"). A string without an entry stays English. An
    entry that is not text, is empty, or does not keep the %s and %d of its key in the same order
    is not used. Nothing here is an error: warnings() lists what was ignored.
    """

    def __init__(self, findings, source=None, parent=None):
        table = findings.get("text") if isinstance(findings, dict) else None
        self.table = table if isinstance(table, dict) else {}
        self.source = STRINGS if source is None else source
        self.root = parent or self
        if parent is None:
            self.used = {}              # English string -> True, in the order of first use
            self.bad = {}               # key -> why its translation was not used
            self.not_an_object = table is not None and not isinstance(table, dict)

    def __getitem__(self, key):
        value = self.source[key]
        if isinstance(value, dict):
            return Text({"text": self.table}, value, self.root)
        if isinstance(value, (list, tuple)):
            return [self.say(item) for item in value]
        return self.say(value)

    def __contains__(self, key):
        return key in self.source

    def say(self, english):
        """The translation of an English string, or the string itself."""
        if not isinstance(english, str) or not english:
            return english
        root = self.root
        root.used[english] = True
        if english not in self.table:
            return english
        other = self.table[english]
        if not isinstance(other, str) or not other.strip():
            root.bad[english] = "the translation is not text"
        elif PLACEHOLDER.findall(other) != PLACEHOLDER.findall(english):
            root.bad[english] = "the translation does not keep the %s and %d of the English string"
        elif "\n" in other:
            root.bad[english] = "the translation has a line break"
        else:
            return other
        return english

    def warnings(self, findings):
        """What of findings["text"] was not used, as lines for stderr (call after rendering)."""
        out = []
        if self.not_an_object:
            out.append("text must be an object of English string -> translation: ignored")
        for key in sorted(self.bad):
            out.append("text[%s] is not used: %s" % (json.dumps(key, ensure_ascii=False)[:80], self.bad[key]))
        unknown = sorted(key for key in self.table if key not in self.used)
        if unknown:
            shown = ", ".join(json.dumps(key, ensure_ascii=False)[:60] for key in unknown[:5])
            out.append("text has %d key(s) that this report does not print (see --strings): %s%s" % (
                len(unknown), shown, ", ..." if len(unknown) > 5 else ""))
        lang = findings.get("lang") if isinstance(findings, dict) else None
        missing = [key for key in self.used if key not in self.table or key in self.bad]
        if isinstance(lang, str) and lang.strip() and not lang.lower().startswith("en") and missing:
            out.append("lang is %s and %d of the %d strings of this report have no translation in text: they "
                       "stay English (render.py --strings lists them)" % (lang.strip()[:20], len(missing), len(self.used)))
        return out


def text_for(findings):
    return Text(findings)


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

def _require(obj, field, where, kind=None):
    prefix = where + "." if where else ""
    if not isinstance(obj, dict):
        raise FindingsError("%s must be an object" % (where or "findings"))
    if field not in obj or obj[field] is None:
        raise FindingsError("missing required field: %s%s" % (prefix, field))
    if kind is not None and not isinstance(obj[field], kind):
        raise FindingsError("%s%s must be %s" % (prefix, field, kind.__name__))
    return obj[field]


def is_prose(text):
    """More than one sentence and no code characters."""
    sentences = len(re.findall(r"[.!?。！？](?:\s|$)", text.strip()))
    return sentences > 1 and not (CODE_CHARS & set(text))


def validate(findings, gap_order=None):
    """Raise FindingsError for the first problem. gap_order maps gap id to its priority index."""
    if not isinstance(findings, dict):
        raise FindingsError("findings must be a JSON object")
    if _require(findings, "schema", "") != 2:
        raise FindingsError("schema must be 2, got %r" % (findings["schema"],))
    _require(findings, "repo", "", str)
    if not STAMP.match(_require(findings, "stamp", "", str)):
        raise FindingsError("stamp must look like 2026-11-10T0930, got %r" % findings["stamp"])
    if not _require(findings, "headline", "", str).strip():
        raise FindingsError("headline must not be empty")
    _require(findings, "score", "", str)
    recs = _require(findings, "recommendations", "", list)
    not_checked = _require(findings, "not_checked", "", list)
    for i, item in enumerate(findings.get("overrides") or []):
        where = "overrides[%d]" % i
        _require(item, "dimension", where, str)
        _require(item, "subproject", where, str)
        _require(item, "reason", where, str)
        level = _require(item, "level", where)
        if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 3:
            raise FindingsError("%s.level must be an integer 0-3, got %r" % (where, level))
    for i, rec in enumerate(recs):
        where = "recommendations[%d]" % i
        gap = _require(rec, "gap", where, str)
        _require(rec, "title", where, str)
        _require(rec, "why", where, str)
        if _require(rec, "impact", where, str) not in IMPACT:
            raise FindingsError("%s.impact must be one of %s" % (where, "|".join(IMPACT)))
        if _require(rec, "effort", where, str) not in EFFORT:
            raise FindingsError("%s.effort must be one of %s" % (where, "|".join(EFFORT)))
        layer = rec.get("layer")
        if layer is not None and (isinstance(layer, bool) or layer not in scoring.LAYER_NAMES):
            raise FindingsError("%s.layer must be an integer 1-7 or null, got %r" % (where, layer))
        step = _require(rec, "first_step", where, dict)
        w = where + ".first_step"
        for field in ("file", "snippet", "command", "verify"):
            if step.get(field) is not None and not isinstance(step[field], str):
                raise FindingsError("%s.%s must be text or null" % (w, field))
        if not (step.get("verify") or "").strip():
            raise FindingsError("%s.verify is required: a command whose output proves it worked" % w)
        if not ((step.get("snippet") or "").strip() or (step.get("command") or "").strip()):
            raise FindingsError("%s needs a snippet or a command" % w)
        for field in ("snippet", "command", "verify"):
            if step.get(field) and is_prose(step[field]):
                raise FindingsError("%s.%s is prose, not code or a command" % (w, field))
        if len((step.get("command") or "").strip().splitlines()) > MAX_COMMAND_LINES:
            raise FindingsError("%s.command is longer than %d lines" % (w, MAX_COMMAND_LINES))
        if gap_order is not None and not gap.startswith("extra:") and gap not in gap_order:
            raise FindingsError("%s.gap %r is not a gap of score.json" % (where, gap))
    for i, item in enumerate(not_checked):
        where = "not_checked[%d]" % i
        _require(item, "what", where, str)
        _require(item, "why", where, str)
    if gap_order is not None:
        indexes = [gap_order.get(r["gap"]) for r in recs]
        for i, rec in enumerate(recs):
            if indexes[i] is None:
                continue
            later_higher = any(j is not None and j < indexes[i] for j in indexes[i + 1:])
            if later_higher and not (rec.get("reorder_reason") or "").strip():
                raise FindingsError("recommendations[%d].reorder_reason is required: it is placed above a "
                                    "recommendation with a higher-priority gap" % i)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def cell(text):
    return re.sub(r"\s+", " ", str(text)).replace("|", "\\|").strip()


def fence(text):
    longest = max([len(m) for m in re.findall(r"`+", text)] or [0])
    ticks = "`" * max(3, longest + 1)
    return "%s\n%s\n%s" % (ticks, text.strip("\n"), ticks)


def is_documents(score):
    profile = score.get("profile")
    return isinstance(profile, dict) and profile.get("kind") == "documents"


def dimension_name(dim_id, t, documents=False):
    """The name of a dimension; in a documents repository lint and static are named for what they check there."""
    if documents and dim_id in t["doc_names"]:
        return t["doc_names"][dim_id]
    return t["names"][dim_id] if dim_id in t["names"] else dim_id


def table_head(columns):
    return ["| %s |" % " | ".join(cell(c) for c in columns), "|%s" % (" --- |" * len(columns))]


def first_command(rec):
    step = rec["first_step"]
    command = (step.get("command") or "").strip()
    if command:
        return command.splitlines()[0]
    return (step.get("file") or (step.get("snippet") or "").strip().splitlines()[0]).strip()


def pointer_names(findings):
    inputs = findings.get("inputs") or {}
    return {key: inputs[key] for key in ("detect", "hotspots", "ghfacts") if isinstance(inputs.get(key), str)}


def real_fact(fact, names):
    for key, name in names.items():
        fact = fact.replace("%s.json#" % key, "%s#" % name)
    return fact


def effective_rows(score, findings):
    """Dimension rows with overrides applied: [(row, level, override or None)]."""
    overrides = {(o["dimension"], o["subproject"]): o for o in findings.get("overrides") or []}
    out = []
    for row in score["dimensions"]:
        override = overrides.get((row["id"], row["subproject"]))
        out.append((row, override["level"] if override else row["level"], override))
    out.sort(key=lambda p: (DIMENSION_ORDER.get(p[0]["id"], 99), p[0]["subproject"]))
    return out


def level_text(row, level, t):
    if row["status"] == "not_applicable":
        return t["na"]
    if level is None:
        return t["unknown"] % (t.say(row.get("needs")) or "?")
    text = "%d %s" % (level, t["levels"][level])
    partial = row.get("partial")
    if partial and level == row["level"]:
        text += " (%s)" % (t["partial"] % (partial["covered"], partial["total"], t.say(partial.get("unit", ""))))
    return text


def security_state(entry, t):
    if not entry.get("stale"):
        return t["fresh"] + (" (%s)" % t["continuous"] if entry.get("last_data") is None else "")
    why = t["why_none"] if entry.get("age_days") is None else t["why_old"] % scoring.SECURITY_STALE_DAYS
    return "%s (%s)" % (t["stale"], why)


def security_section(score, t):
    entries = score.get("security_freshness") or []
    if not entries:
        return []
    out = ["## " + t["security"], "", t["security_note"] % scoring.SECURITY_STALE_DAYS, ""]
    out += table_head(t["security_columns"])
    for entry in entries:
        last = "%s (%s)" % (entry["last_data"], entry["source"]) if entry.get("last_data") else "—"
        age = t["age"] % entry["age_days"] if entry.get("age_days") is not None else "—"
        out.append("| %s | %s | %s | %s | %s |" % (
            cell(dimension_name(entry["dimension"], t)), cell(", ".join(entry.get("tools") or [])), cell(last), age,
            cell(security_state(entry, t))))
    for entry in entries:
        run = entry.get("run")
        if run:
            out += ["", "- " + t["security_run"] % (dimension_name(entry["dimension"], t), run["ran_at"], run["high"],
                                                    run["critical"], run["findings"], ", ".join(run["tools"]))]
    return out + [""]


def row_layer(row):
    return row.get("layer") or scoring.DIMENSION_LAYER.get(row["id"], 7)


def rec_layer(rec, gaps):
    """The layer of a recommendation: its gap's layer, or the layer a tier 2 finding names (1-7), else none."""
    gap = gaps.get(rec["gap"])
    layer = gap.get("layer") if gap else rec.get("layer")
    return layer if layer in scoring.LAYER_NAMES else None


def shape_findings(findings):
    review = (findings.get("reviews") or {}).get("review")
    items = review.get("findings") if isinstance(review, dict) else None
    return [i for i in items or [] if isinstance(i, dict) and i.get("lens") == "shape" and i.get("what")]


def contention_lines(score, t):
    """The table of the files that most changes edit (layer 1), at most CONTENTION_ROWS rows."""
    signal = score.get("contention") if isinstance(score.get("contention"), dict) else {}
    files = [f for f in signal.get("files") or [] if isinstance(f, dict) and f.get("path")]
    if not files:
        return []
    out = [t["contention_note"] % (signal.get("changes") or 0, signal.get("window_days") or 0), ""]
    out += table_head(t["contention_columns"])
    for item in files[:CONTENTION_ROWS]:
        share = "%d%%" % round((item.get("share") or 0) * 100)
        out.append("| `%s` | %s | %s | %s |" % (cell(item["path"]), cell(item.get("kind") or "?"),
                                              item.get("changes", "—"), share))
    if len(files) > CONTENTION_ROWS:
        out.append("")
        out.append("- … %d" % (len(files) - CONTENTION_ROWS))
    return out + [""]


def layer_extras(layer, score, findings, t):
    """Lines under a layer heading that are not scorecard rows: shape findings (1), assurance items (4, 5, 6)."""
    out = []
    if layer == 1:
        out += contention_lines(score, t)
        items = shape_findings(findings)
        if items:
            out += [t["shape_note"], ""]
            for item in items[:SHAPE_ROWS]:
                where = "%s:%s" % (item.get("path", "?"), item["line"]) if item.get("line") else item.get("path", "?")
                out.append("- `%s` %s (%s)" % (where, cell(t.say(item["what"])), item.get("severity", "?")))
            out.append("")
    assurance = score.get("assurance") if isinstance(score.get("assurance"), dict) else {}
    for key, items in sorted(assurance.items()):
        shown = [i for i in items or [] if isinstance(i, dict) and i.get("layer", scoring.ASSURANCE_LAYER.get(key)) == layer]
        for item in shown[:ASSURANCE_ROWS]:
            where = "%s:%s" % (item.get("file"), item["line"]) if item.get("line") else str(item.get("file"))
            state = ""
            if key == "formal" and item.get("ci") is not None:
                state = ", " + (t["assurance_ci"] if item["ci"] else t["assurance_no_ci"])
            out.append("- %s: %s `%s`%s" % (t["assurance_names"][key] if key in t["assurance_names"] else key,
                                            cell(item.get("tool") or item.get("kind") or "?"), where, state))
        if len(shown) > ASSURANCE_ROWS:
            out.append("- … %d" % (len(shown) - ASSURANCE_ROWS))
    return out + ([""] if out and out[-1] != "" else [])


def layers_present(rows, score, findings, t):
    """Layer numbers that have a row or extra lines, in order."""
    found = {row_layer(r) for r, _l, _o in rows}
    found.update(n for n in scoring.LAYER_NAMES if layer_extras(n, score, findings, t))
    return sorted(found)


def changes_text(change, t):
    return {"up": "↑", "down": "↓", "same": "=", "new": t["new_row"], "changed": "~"}.get(change, "—")


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------

def rec_block(number, rec, gaps, t):
    gap = gaps.get(rec["gap"])
    layer = rec_layer(rec, gaps)
    step = rec["first_step"]
    label = "" if rec["gap"].startswith("extra:") else " (`%s`)" % rec["gap"]
    out = ["### %d. %s%s" % (number, rec["title"].strip(), label)]
    out += [""]
    if layer:
        out += [t["layer"] % (layer, t["layer_names"][str(layer)]), ""]
    out += [t["why"] % rec["why"].strip(), ""]
    if step.get("file"):
        out += ["`%s`" % step["file"], ""]
    if (step.get("snippet") or "").strip():
        out += [fence(step["snippet"]), ""]
    if (step.get("command") or "").strip():
        out += [fence(step["command"]), ""]
    out += [t["verify"] % ("`%s`" % step["verify"].strip().replace("`", "'")), ""]
    files = (gap or {}).get("hotspot_files") or []
    if files:
        out += [t["touches"] % ", ".join("`%s`" % f for f in files[:3]), ""]
    return out


def since_section(changes, score, t):
    gaps_now = {g["id"]: g for g in score["gaps"]}
    out = ["## " + t["since"], ""]
    flip = changes.get("profile_changed")
    if isinstance(flip, dict):
        out += ["- " + t["profile_changed"] % (flip.get("before"), flip.get("after")), ""]
        return out
    if changes.get("gaps") is not None:
        gaps = changes["gaps"]
        for label, items in ((t["closed"], [(g["id"], g["what"]) for g in gaps["closed"]]),
                             (t["new"], [(i, gaps_now[i]["what"]) for i in gaps["new"] if i in gaps_now])):
            out.append("- %s: %s" % (label % len(items), "" if items else t["nothing"]))
            out += ["  - `%s` %s" % (i, t.say(w)) for i, w in items]
        out.append("- %s: %s" % (t["regressed"] % len(score["regressed"]), "" if score["regressed"] else t["nothing"]))
        out += ["  - `%s` %s" % (g["id"], t.say(g["what"])) for g in score["regressed"]]
    else:
        out.append("- %s" % t["no_gaps_note"])
    moved = [c for c in changes["dimensions"] if c["change"] in ("up", "down")]
    out.append("- %s: %s" % (t["levels_changed"] % len(moved), "" if moved else t["nothing"]))
    out += ["  - %s%s: %s → %s %s" % (c["id"], "" if c["subproject"] == "." else " (%s)" % c["subproject"],
                                       c["before"], c["after"], changes_text(c["change"], t)) for c in moved]
    return out + [""]


def render(findings, score, previous_changes=None, compared=None, t=None):
    """The report, as Markdown. previous_changes overrides score["changes"] when given."""
    gap_order = {g["id"]: i for i, g in enumerate(score["gaps"])}
    validate(findings, gap_order)
    t = t or text_for(findings)
    names = pointer_names(findings)
    gaps = {g["id"]: g for g in score["gaps"]}
    changes = score.get("changes") or previous_changes
    if changes and not compared:
        compared = changes.get("compared_with")
    stamp = findings["stamp"]
    meta = []
    if findings.get("commit"):
        meta.append(t["commit"] % ("`%s`" % str(findings["commit"])[:12]))
    meta.append(t["date"] % stamp[:10])
    if changes and compared:
        meta.append(t["compared"] % compared)
    documents = is_documents(score)
    if documents:
        meta.append(t["documents"])
    out = ["# " + t["title"] % findings["repo"], "", " · ".join(meta), "", "**%s**" % findings["headline"].strip(), ""]
    recs = findings["recommendations"]
    out += ["## " + t["first"], ""]
    if recs:
        for number, rec in enumerate(recs[:TOP], 1):
            out += rec_block(number, rec, gaps, t)
    else:
        out += [t["no_recs"], ""]
    if changes:
        out += since_section(changes, score, t)

    rows = effective_rows(score, findings)
    change_of = {(c["id"], c["subproject"]): c["change"] for c in (changes or {}).get("dimensions", [])}
    several = len({r["subproject"] for r, _l, _o in rows}) > 1
    columns = t["columns"]
    out += ["## " + t["scorecard"], ""]
    head = table_head(columns if changes else columns[:3])
    for layer in layers_present(rows, score, findings, t):
        out += ["### " + t["layer_heading"] % (layer, t["layer_names"][str(layer)]), ""]
        layer_rows = [(r, lv, o) for r, lv, o in rows if row_layer(r) == layer]
        if layer_rows:
            out += head
        for row, level, override in layer_rows:
            label = dimension_name(row["id"], t, documents)
            if several and row["subproject"] != ".":
                label += " (%s)" % row["subproject"]
            shown = level_text(row, level, t)
            text = t.say(row["summary"])
            if changes:
                change = changes_text(change_of.get((row["id"], row["subproject"])), t)
                out.append("| %s | %s | %s | %s |" % (cell(label), cell(shown), cell(text), change))
            else:
                out.append("| %s | %s | %s |" % (cell(label), cell(shown), cell(text)))
        if layer_rows:
            out.append("")
        out += layer_extras(layer, score, findings, t)
    out.pop() if out and out[-1] == "" else None
    out += ["", t["legend"], ""]
    out += security_section(score, t)

    if len(recs) > TOP:
        out += ["## " + t["more"], ""]
        for rec in recs[TOP:]:
            out.append("- %s (`%s`) — `%s`" % (rec["title"].strip(), rec["gap"], first_command(rec).replace("`", "'")))
        out.append("")

    table = score.get("hotspots") or []
    if table:
        out += ["## " + t["hotspots"], ""] + table_head(t["hot_columns"])
        for item in table[:HOTSPOT_ROWS]:
            ci = {True: t["yes"], False: t["no"]}.get(item["tests_in_ci"], t["unk"])
            share = "%d%%" % round(item["top_author_share"] * 100) if item.get("top_author_share") is not None else "—"
            out.append("| %s | %s | %s | %s | %s |" % (cell(item["path"]), item.get("commits", "—"),
                                                       item.get("loc", "—"), ci, share))
        out.append("")

    evidence = [(r, lv, o) for r, lv, o in rows if r["status"] != "not_applicable" and
                (lv is None or lv < 2 or r.get("partial") or o)]
    if evidence:
        out += ["## " + t["evidence"], ""]
        for row, level, override in evidence:
            label = dimension_name(row["id"], t, documents) + (
                "" if row["subproject"] == "." else " (%s)" % row["subproject"])
            out.append("**%s** — %s" % (label, level_text(row, level, t)))
            if override:
                out.append("- " + t["override"] % (override["level"], override["reason"].strip()))
            partial = row.get("partial")
            if partial and partial.get("missing"):
                out.append("- %s" % ", ".join("`%s`" % m for m in partial["missing"][:6]))
            out += ["- " + real_fact(f, names) for f in row["facts"][:5]]
            if not row["facts"] and not (partial and partial.get("missing")) and not override:
                where = t["doc_searched_in"] if documents and row["id"] in t["doc_searched_in"] else t["searched_in"]
                out.append("- " + t["searched"] % (where[row["id"]] if row["id"] in where else row["id"]))
            out.append("")

    out += ["## " + t["not_checked"], ""]
    seen = set()
    shown = 0
    for item in findings["not_checked"]:
        key = item["what"].strip()
        if key in seen:
            continue
        seen.add(key)
        why = item["why"].strip()
        if why and why[-1] not in ".!?。！？":
            why += "."
        line = "- **%s** — %s" % (key, why)
        if item.get("how_to_run"):
            line += " " + t["to_run"] % ("`%s`" % item["how_to_run"].strip().replace("`", "'"))
        out.append(line)
        shown += 1
    if not shown:
        out.append(t["none_skipped"])
    out.append("")
    if score["dismissed"]:
        out += ["<details><summary>%s (%d)</summary>" % (t["dismissed"], len(score["dismissed"])), ""]
        out += ["- `%s` — %s: %s (%s)" % (d["id"], t["reason"], d["reason"] or "—", d["date"] or "—")
                for d in score["dismissed"]]
        out += ["", "</details>", ""]
    return "\n".join(out).rstrip("\n") + "\n"


def share(findings, score, t=None):
    """At most 15 lines of Markdown for a pull request, issue or chat."""
    t = t or text_for(findings)
    worst = {}
    for row, level, _o in effective_rows(score, findings):
        if row["status"] == "not_applicable":
            continue
        value = -1 if level is None else level
        worst[row["id"]] = min(worst.get(row["id"], 9), value)
    card = " · ".join("%s %s" % (k, "?" if v < 0 else v) for k, v in sorted(
        worst.items(), key=lambda kv: DIMENSION_ORDER.get(kv[0], 99)))
    lines = ["**%s**" % findings["headline"].strip(), "", t["share_card"] % card]
    stale = [e for e in score.get("security_freshness") or [] if e.get("stale")]
    if stale:
        ages = [e["age_days"] for e in stale if e.get("age_days") is not None]
        lines.append(t["share_stale"] % max(ages) if ages else t["share_no_date"])
    lines += ["", t["share_first"]]
    for number, rec in enumerate(findings["recommendations"][:3], 1):
        lines.append("%d. %s — `%s`" % (number, rec["title"].strip(), first_command(rec).replace("`", "'")))
    return "\n".join(lines[:SHARE_LINES]) + "\n"


def summary(findings, score, report_path=None, changes=None, t=None):
    t = t or text_for(findings)
    lines = [findings["headline"].strip(), ""]
    recs = findings["recommendations"][:TOP]
    if recs:
        lines.append(t["summary_first"])
        for number, rec in enumerate(recs, 1):
            lines += ["%d. %s" % (number, rec["title"].strip()), "   " + t["summary_cmd"] % first_command(rec)]
    else:
        lines.append(t["no_recs"])
    changes = changes or score.get("changes")
    if changes and changes.get("gaps") is not None and not changes.get("profile_changed"):
        gaps = changes["gaps"]
        lines += ["", t["summary_since"] % (len(gaps["closed"]), len(gaps["new"]), len(score["regressed"]))]
    if report_path:
        lines += ["", t["report"] % report_path]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------

def load_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except OSError as exc:
        raise FindingsError("cannot read %s: %s" % (path, exc))
    except ValueError as exc:
        raise FindingsError("%s is not valid JSON: %s" % (path, exc))


def current_stamp(path, findings):
    own = FINDINGS_NAME.match(os.path.basename(path))
    return own.group(1) if own else str(findings.get("stamp", ""))


def find_previous(path, findings):
    """(path, data, stamp) of the newest findings file beside `path` that is older, or None."""
    folder = os.path.dirname(os.path.abspath(path))
    current = current_stamp(path, findings)
    candidates = []
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    for name in names:
        m = FINDINGS_NAME.match(name)
        if m and m.group(1) < current and os.path.join(folder, name) != os.path.abspath(path):
            candidates.append((m.group(1), name))
    for stamp, name in sorted(candidates, reverse=True):
        full = os.path.join(folder, name)
        try:
            data = load_json(full)
        except FindingsError as exc:
            sys.stderr.write("render.py: skipping %s\n" % exc)
            continue
        if isinstance(data, dict) and (isinstance(data.get("dimensions"), list) or data.get("schema") == 2):
            return full, data, stamp
    return None


def previous_changes(score, previous_path, previous):
    """changes block against an earlier findings file (schema 1: levels only)."""
    folder = os.path.dirname(os.path.abspath(previous_path))
    if previous.get("schema") == 2 and isinstance(previous.get("score"), str):
        old_path = os.path.join(folder, previous["score"])
        if os.path.exists(old_path):
            return scoring.changes_between(score, load_json(old_path), os.path.basename(previous_path))
    old = {"dimensions": [{"id": d.get("id"), "subproject": d.get("subproject", "."), "level": d.get("level"),
                           "summary": "", "facts": []} for d in previous.get("dimensions") or []
                          if isinstance(d, dict)], "gaps": [], "dismissed": []}
    result = scoring.changes_between(score, old, os.path.basename(previous_path))
    result["gaps"] = None
    return result


def default_name(path, findings, prefix):
    return os.path.join(os.path.dirname(os.path.abspath(path)), "%s-%s.md" % (prefix, findings["stamp"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render a repo-healthcheck findings.json (schema 2) as Markdown.")
    parser.add_argument("findings")
    parser.add_argument("--previous", help="an earlier findings file to compare with")
    parser.add_argument("--no-previous", action="store_true", help="do not look for an earlier findings file")
    parser.add_argument("-o", "--output", help="report path (default: report-STAMP.md beside the input)")
    parser.add_argument("--share", help="share file path (default: share-STAMP.md beside the input)")
    parser.add_argument("--strings", action="store_true",
                        help="write nothing: print every English string this report uses, one JSON string per line "
                             "(the keys of findings.text)")
    args = parser.parse_args(argv)
    try:
        findings = load_json(args.findings)
        if isinstance(findings, dict) and findings.get("schema") == 2:
            score_path = os.path.join(os.path.dirname(os.path.abspath(args.findings)), str(findings.get("score", "")))
            score = load_json(score_path)
        else:
            validate(findings)
            return 2
        gap_order = {g["id"]: i for i, g in enumerate(score["gaps"])}
        validate(findings, gap_order)
        changes = None
        compared = None
        if not score.get("changes") and not args.no_previous:
            found = None
            if args.previous:
                found = (args.previous, load_json(args.previous), None)
            else:
                found = find_previous(args.findings, findings)
            if found:
                changes = previous_changes(score, found[0], found[1])
                compared = found[2] or os.path.basename(found[0])
        t = text_for(findings)
        report = render(findings, score, changes, compared, t)
        output = args.output or default_name(args.findings, findings, "report")
        share_path = args.share or default_name(args.findings, findings, "share")
        shared = share(findings, score, t)
        final = summary(findings, score, os.path.abspath(output), changes, t)
        if args.strings:
            for english in t.used:
                sys.stdout.write(json.dumps(english, ensure_ascii=False) + "\n")
            return 0
        for target, body in ((output, report), (share_path, shared)):
            os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
            with open(target, "w", encoding="utf-8") as handle:
                handle.write(body)
    except (FindingsError, OSError, KeyError) as exc:
        sys.stderr.write("render.py: %s\n" % (("missing key %s in score.json" % exc) if isinstance(exc, KeyError)
                                              else exc))
        return 2
    for warning in t.warnings(findings):
        sys.stderr.write("render.py: %s\n" % warning)
    sys.stdout.write(final)
    return 0


if __name__ == "__main__":
    sys.exit(main())
