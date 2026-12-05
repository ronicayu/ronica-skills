#!/usr/bin/env python3
"""Check the pattern catalogue against its provenance files.

Usage: check_provenance.py [--patterns DIR] [--online] [--cache DIR] [--report FILE]

Prints one finding per line: FILE:LINE: ERROR|WARN CODE: message, then a
summary line for the folder. Exit status: 0 when there is no error (warnings
are allowed), 1 when there is an error, 2 when the folder cannot be read or
the arguments are wrong.

With --online every provenance URL is fetched once and each row's quote is
looked up in the page text.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import urllib.request
from dataclasses import dataclass, field

CATALOGUE_FILES = ("structure.md", "data.md", "integration.md", "workflow.md", "deployment.md")
RULES_FILE = "combinations.md"
PROVENANCE_DIR = "provenance"
SOURCED_LINES = ("Fits when", "Costs", "Goes wrong when")
ROW_KINDS = ("definition", "case")
WARN_WORDS = 30
MAX_WORDS = 40
USER_AGENT = "Mozilla/5.0 (compatible; provenance-check)"
UNSUPPORTED = "UNSUPPORTED"
FETCH_TIMEOUT = 30
MAX_BYTES = 20 * 1024 * 1024
DEFAULT_PATTERNS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "references", "patterns"
)

Finding = tuple[str, str, str, str]

_HEADING = re.compile(r"^## (.+)$")
_SUBHEADING = re.compile(r"^### (.+)$")
_LABEL = re.compile(r"^- \*\*(.+?):\*\*")
_RULE_NUMBER = re.compile(r"^(\d+)\s*[.)]\s*")
_SCRIPT_STYLE = re.compile(r"(?is)<(script|style)\b[^>]*>.*?</\1\s*>")
_SCRIPT_STYLE_OPEN = re.compile(r"(?is)<(script|style)\b[^>]*>.*$")
_TAG = re.compile(r"(?s)<[^>]*>")
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…)\s*")

_CHARACTERS = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "‚": "'",
        "‛": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "‟": '"',
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "―": "-",
        "­": "",
    }
)


@dataclass
class Pattern:
    name: str
    line: int
    sourced: dict[str, int] = field(default_factory=dict)


@dataclass
class Catalogue:
    contents: list[str]
    contents_line: int
    patterns: list[Pattern]


@dataclass
class Row:
    line: int
    kind: str
    source: str
    url: str
    quote: str
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Sub:
    name: str
    line: int
    rows: list[Row] = field(default_factory=list)


@dataclass
class Section:
    name: str
    line: int
    rows: list[Row] = field(default_factory=list)
    subs: list[Sub] = field(default_factory=list)


@dataclass
class Provenance:
    sections: list[Section] = field(default_factory=list)


@dataclass
class RowRecord:
    where: str
    file: str
    owner: str
    line_kind: str
    kind: str
    url: str
    quote: str


def _label(line: str) -> str | None:
    match = _LABEL.match(line)
    return match.group(1).strip() if match else None


def parse_catalogue(text: str) -> Catalogue:
    contents: list[str] = []
    contents_line = 0
    patterns: list[Pattern] = []
    current: Pattern | None = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if line.startswith("## "):
            current = Pattern(line[3:].strip(), number)
            patterns.append(current)
        elif line.startswith("Contents:"):
            contents_line = number
            contents = [item.strip() for item in line[len("Contents:"):].split(" · ") if item.strip()]
        elif current is not None:
            label = _label(line)
            if label and label.lower() in {name.lower() for name in SOURCED_LINES}:
                current.sourced[label] = number
    return Catalogue(contents, contents_line, patterns)


def parse_row(line: str, number: int) -> Row:
    fields = line[2:].split(" | ")
    if len(fields) != 4:
        return Row(number, "", "", "", "", ["not four fields separated by ' | '"])
    kind, source, url, quote = (value.strip() for value in fields)
    problems: list[str] = []
    if kind not in ROW_KINDS:
        problems.append(f"unknown row kind '{kind}' (expected definition or case)")
    if not source:
        problems.append("empty source")
    if not url.startswith("https://"):
        problems.append("URL does not start with https://")
    text = quote[1:-1] if len(quote) >= 2 and quote[0] == '"' and quote[-1] == '"' else None
    if text is None:
        problems.append("quote is not inside double quotes")
        words = 0
    elif not text.strip():
        problems.append("empty quote")
        words = 0
    else:
        words = len(text.split())
        if words > MAX_WORDS:
            problems.append(f"quote longer than {MAX_WORDS} words")
    warnings: list[str] = []
    if WARN_WORDS < words <= MAX_WORDS:
        warnings.append(f"quote longer than {WARN_WORDS} words ({words})")
    return Row(number, kind, source, url, text or "", problems, warnings)


def parse_provenance(text: str) -> Provenance:
    provenance = Provenance()
    section: Section | None = None
    sub: Sub | None = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if line.startswith("## "):
            section = Section(line[3:].strip(), number)
            provenance.sections.append(section)
            sub = None
        elif line.startswith("### "):
            if section is None:
                section = Section("", 0)
                provenance.sections.append(section)
            sub = Sub(line[4:].strip(), number)
            section.subs.append(sub)
        elif line.startswith("- ") and section is not None:
            row = parse_row(line, number)
            if sub is not None:
                sub.rows.append(row)
            else:
                section.rows.append(row)
    return provenance


def parse_rules(text: str) -> list[tuple[int, int]]:
    """Return the rule number and line of each row of the combinations table."""
    rules: list[tuple[int, int]] = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if cells and cells[0].isdigit():
            rules.append((int(cells[0]), number))
    return rules


def _section_number(name: str) -> int | None:
    match = _RULE_NUMBER.match(name.strip())
    return int(match.group(1)) if match else None


def _find_sub(section: Section, label: str) -> Sub | None:
    for sub in section.subs:
        if sub.name.lower() == label.lower():
            return sub
    return None


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _row_findings(provenance: Provenance, rel: str, out: list[Finding]) -> None:
    for section in provenance.sections:
        rows = list(section.rows)
        for sub in section.subs:
            rows.extend(sub.rows)
        for row in rows:
            for problem in row.problems:
                out.append(("ERROR", "V4", f"{rel}:{row.line}", problem))
            for warning in row.warnings:
                out.append(("WARN", "W1", f"{rel}:{row.line}", warning))


def _check_catalogue(patterns_dir: str, name: str, out: list[Finding]) -> None:
    path = os.path.join(patterns_dir, name)
    if not os.path.isfile(path):
        if os.path.isfile(os.path.join(patterns_dir, PROVENANCE_DIR, name)):
            out.append(("ERROR", "K2", f"{PROVENANCE_DIR}/{name}:1", f"provenance for a catalogue file that is missing ({name})"))
        return
    catalogue = parse_catalogue(_read(path))
    headings = [pattern.name for pattern in catalogue.patterns]
    if catalogue.contents_line == 0:
        out.append(("ERROR", "K1", f"{name}:1", "no 'Contents:' line"))
    elif [item.lower() for item in catalogue.contents] != [heading.lower() for heading in headings]:
        out.append(
            ("ERROR", "K1", f"{name}:{catalogue.contents_line}",
             "the Contents: line does not list the pattern headings, in order")
        )

    rel = f"{PROVENANCE_DIR}/{name}"
    prov_path = os.path.join(patterns_dir, PROVENANCE_DIR, name)
    if not os.path.isfile(prov_path):
        out.append(("ERROR", "V7", f"{name}:1", f"no provenance file ({rel})"))
        return
    provenance = parse_provenance(_read(prov_path))
    _row_findings(provenance, rel, out)

    by_name = {section.name.lower(): section for section in provenance.sections}
    for pattern in catalogue.patterns:
        if not pattern.sourced:
            out.append(
                ("ERROR", "V6", f"{name}:{pattern.line}",
                 f"'{pattern.name}' has none of the three sourced lines")
            )
        section = by_name.get(pattern.name.lower())
        if section is None:
            out.append(
                ("ERROR", "V1", f"{name}:{pattern.line}",
                 f"'{pattern.name}' has no section in {rel}")
            )
            continue
        for label, line_number in pattern.sourced.items():
            sub = _find_sub(section, label)
            rows = sub.rows if sub is not None else []
            if not any(row.kind == "definition" for row in rows):
                out.append(
                    ("ERROR", "V2", f"{name}:{line_number}",
                     f"the '{label}' line of '{pattern.name}' has no definition row")
                )
            if not any(row.kind == "case" for row in rows):
                out.append(
                    ("ERROR", "V3", f"{name}:{line_number}",
                     f"the '{label}' line of '{pattern.name}' has no case row")
                )

    names = {pattern.name.lower(): pattern for pattern in catalogue.patterns}
    for section in provenance.sections:
        entry = names.get(section.name.lower())
        if entry is None:
            out.append(
                ("ERROR", "V5", f"{rel}:{section.line}",
                 f"stale provenance section '{section.name}'")
            )
            continue
        present = {label.lower() for label in entry.sourced}
        for sub in section.subs:
            if sub.name.lower() not in {label.lower() for label in SOURCED_LINES} or sub.name.lower() not in present:
                out.append(
                    ("ERROR", "V5", f"{rel}:{sub.line}",
                     f"stale provenance line '{sub.name}'")
                )


def _check_rules(patterns_dir: str, out: list[Finding]) -> None:
    path = os.path.join(patterns_dir, RULES_FILE)
    if not os.path.isfile(path):
        return
    rules = parse_rules(_read(path))
    rel = f"{PROVENANCE_DIR}/{RULES_FILE}"
    prov_path = os.path.join(patterns_dir, PROVENANCE_DIR, RULES_FILE)
    if not os.path.isfile(prov_path):
        out.append(("ERROR", "V7", f"{RULES_FILE}:1", f"no provenance file ({rel})"))
        return
    provenance = parse_provenance(_read(prov_path))
    _row_findings(provenance, rel, out)

    sections: dict[int, Section] = {}
    for section in provenance.sections:
        number = _section_number(section.name)
        if number is not None:
            sections[number] = section
    for number, line in rules:
        match = sections.get(number)
        if match is None:
            out.append(
                ("ERROR", "C1", f"{RULES_FILE}:{line}",
                 f"rule {number} has no numbered section in {rel}")
            )
        elif not any(row.kind == "definition" for row in match.rows):
            out.append(
                ("ERROR", "C1", f"{RULES_FILE}:{line}",
                 f"rule {number} has no definition row in {rel}")
            )
    known = {number for number, _ in rules}
    for section in provenance.sections:
        number = _section_number(section.name)
        if number is None or number not in known:
            out.append(
                ("ERROR", "C2", f"{rel}:{section.line}",
                 f"stale provenance section '{section.name}'")
            )


def _finding_key(finding: Finding) -> tuple[str, int, str]:
    path, _, line = finding[2].rpartition(":")
    return (path, int(line) if line.isdigit() else 0, finding[1])


def check(patterns_dir: str) -> list[Finding]:
    """Return findings as (level, code, 'file:line', message)."""
    out: list[Finding] = []
    for name in CATALOGUE_FILES:
        _check_catalogue(patterns_dir, name, out)
    _check_rules(patterns_dir, out)
    out.sort(key=_finding_key)
    return out


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(_CHARACTERS)
    return " ".join(text.split()).casefold()


def _pieces_in_order(pieces: list[str], haystack: str) -> bool:
    position = 0
    for piece in pieces:
        found = haystack.find(piece, position)
        if found < 0:
            return False
        position = found + len(piece)
    return True


def quote_in_text(quote: str, text: str) -> bool:
    pieces = [piece for piece in _ELLIPSIS.split(normalise(quote)) if piece]
    if not pieces:
        return False
    haystack = normalise(text)
    if _pieces_in_order(pieces, haystack):
        return True
    # Stripped tags leave a space before punctuation, and a PDF breaks words with a hyphen at the line end.
    for drop in (" ", " -"):
        table = str.maketrans("", "", drop)
        if _pieces_in_order([piece.translate(table) for piece in pieces], haystack.translate(table)):
            return True
    return False


def extract_text(body: bytes, content_type: str) -> str:
    if body.startswith(b"%PDF") or "application/pdf" in content_type.lower():
        tool = shutil.which("pdftotext")
        if tool is None:
            return UNSUPPORTED
        with tempfile.NamedTemporaryFile(suffix=".pdf") as handle:
            handle.write(body)
            handle.flush()
            done = subprocess.run([tool, "-q", handle.name, "-"], capture_output=True, check=False)
        if done.returncode != 0:
            return UNSUPPORTED
        return done.stdout.decode("utf-8", "replace")
    text = body.decode("utf-8", "replace")
    text = _SCRIPT_STYLE.sub(" ", text)
    text = _SCRIPT_STYLE_OPEN.sub(" ", text)
    text = _TAG.sub(" ", text)
    return html.unescape(text)


def provenance_rows(patterns_dir: str) -> list[RowRecord]:
    rows: list[RowRecord] = []
    for name in CATALOGUE_FILES:
        rel = f"{PROVENANCE_DIR}/{name}"
        path = os.path.join(patterns_dir, rel)
        if not os.path.isfile(path):
            continue
        for section in parse_provenance(_read(path)).sections:
            for sub in section.subs:
                for row in sub.rows:
                    rows.append(RowRecord(f"{rel}:{row.line}", rel, section.name, sub.name, row.kind, row.url, row.quote))
    rel = f"{PROVENANCE_DIR}/{RULES_FILE}"
    path = os.path.join(patterns_dir, rel)
    if os.path.isfile(path):
        for section in parse_provenance(_read(path)).sections:
            for row in section.rows:
                rows.append(RowRecord(f"{rel}:{row.line}", rel, section.name, "Rule", row.kind, row.url, row.quote))
    return rows


def _fetch(url: str, cache_dir: str) -> tuple[bytes | None, str, str]:
    """Return (body, content type, failure reason); body is None on failure."""
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()
    folder = os.path.join(cache_dir, key)
    body_path = os.path.join(folder, "body")
    type_path = os.path.join(folder, "content-type")
    if os.path.isfile(body_path):
        with open(body_path, "rb") as handle:
            body = handle.read()
        content_type = ""
        if os.path.isfile(type_path):
            with open(type_path, encoding="utf-8") as handle:
                content_type = handle.read().strip()
        return body, content_type, ""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT) as response:
            body = response.read(MAX_BYTES + 1)
            content_type = response.headers.get("Content-Type") or ""
        if len(body) > MAX_BYTES:
            return None, "", "larger than 20 MB"
    except Exception as exc:  # noqa: BLE001 - every failure is a failed fetch
        return None, "", str(exc) or type(exc).__name__
    os.makedirs(folder, exist_ok=True)
    with open(body_path, "wb") as handle:
        handle.write(body)
    with open(type_path, "w", encoding="utf-8") as handle:
        handle.write(content_type)
    return body, content_type, ""


def check_online(patterns_dir: str, cache_dir: str, report: str | None) -> bool:
    """Fetch and compare every row; return True when any row is NOT FOUND."""
    pages: dict[str, tuple[str, str]] = {}
    counts = {"VERIFIED": 0, "NOT FOUND": 0, "FETCH FAILED": 0, UNSUPPORTED: 0}
    lines = ["file\tpattern or rule\tline\tkind\turl\tresult"]
    for row in provenance_rows(patterns_dir):
        if not row.url:
            continue
        if row.url not in pages:
            body, content_type, error = _fetch(row.url, cache_dir)
            if body is None:
                pages[row.url] = ("failed", error)
            else:
                text = extract_text(body, content_type)
                pages[row.url] = ("unsupported", "") if text == UNSUPPORTED else ("text", text)
        status, payload = pages[row.url]
        if status == "failed":
            result = f"FETCH FAILED ({payload})"
            counts["FETCH FAILED"] += 1
        elif status == "unsupported":
            result = UNSUPPORTED
            counts[UNSUPPORTED] += 1
        elif quote_in_text(row.quote, payload):
            result = "VERIFIED"
            counts["VERIFIED"] += 1
        else:
            result = "NOT FOUND"
            counts["NOT FOUND"] += 1
        if result != "VERIFIED":
            print(f"{row.where}: {result} {row.url}")
        lines.append("\t".join([row.file, row.owner, row.line_kind, row.kind, row.url, result]))
    print(
        f"online: {counts['VERIFIED']} VERIFIED, {counts['NOT FOUND']} NOT FOUND, "
        f"{counts['FETCH FAILED']} FETCH FAILED, {counts[UNSUPPORTED]} UNSUPPORTED"
    )
    if report:
        with open(report, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    return counts["NOT FOUND"] > 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Check the pattern catalogue against its provenance files."
    )
    parser.add_argument("--patterns", default=DEFAULT_PATTERNS, help="the patterns folder")
    parser.add_argument("--online", action="store_true", help="fetch every URL and check its quotes")
    parser.add_argument("--cache", default=None, help="folder that keeps fetched pages")
    parser.add_argument("--report", default=None, help="write one tab-separated line per row")
    args = parser.parse_args(argv[1:])

    try:
        present = set(os.listdir(args.patterns))
    except OSError as exc:
        print(f"{args.patterns}: cannot read: {exc}", file=sys.stderr)
        return 2
    if not present.intersection(CATALOGUE_FILES):
        print(f"{args.patterns}: no catalogue file ({', '.join(CATALOGUE_FILES)})", file=sys.stderr)
        return 2
    try:
        findings = check(args.patterns)
    except OSError as exc:
        print(f"{args.patterns}: cannot read: {exc}", file=sys.stderr)
        return 2
    for level, code, where, message in findings:
        print(f"{where}: {level} {code}: {message}")
    errors = sum(1 for finding in findings if finding[0] == "ERROR")
    print(f"{args.patterns}: {errors} error(s), {len(findings) - errors} warning(s)")

    not_found = False
    if args.online:
        cache = args.cache or tempfile.mkdtemp(prefix="provenance-cache-")
        try:
            os.makedirs(cache, exist_ok=True)
            not_found = check_online(args.patterns, cache, args.report)
        except OSError as exc:
            print(f"{cache}: cannot read: {exc}", file=sys.stderr)
            return 2
    return 1 if errors or not_found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
