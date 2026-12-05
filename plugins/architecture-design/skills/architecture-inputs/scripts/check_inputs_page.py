#!/usr/bin/env python3
"""Check an architecture inputs page against the rules of the architecture-inputs skill.

Usage: check_inputs_page.py PAGE.md

Prints one line per finding: PATH:LINE: ERROR|WARN CODE: message.
Exit status: 0 when there is no error (warnings are allowed), 1 when there is
an error, 2 when the page cannot be read.

The checker reads the template's headings, field names and source labels, so
the page keeps those in English whatever language its content is in.
"""

from __future__ import annotations

import os
import re
import sys

LABELS = ("[said", "[found", "[default", "[gap")
# A label in a table cell: in brackets anywhere in the cell, or as the cell's first word.
CELL_LABEL = re.compile(r"\[(said|found|default|gap)\b|^(said|found|default|gap)\b")
# "found, proposed" marks a decision a document proposes and nobody accepted: it is not the owner's.
PROPOSED = re.compile(r"\[?found\s*,\s*proposed\b[^\]|]*\]?")
NUMBERED = re.compile(r"^(\d+)\.\s")
STATUS = re.compile(r"^- \*\*Status:\*\*\s*(.*)$")
DRAFT = re.compile(r"^Draft,\s*(\d+)\s+blocking gaps?\b")
SECTION = re.compile(r"^## ([1-8])(\s|$)")
# A field written as a paragraph, as the template writes "**Core, supporting, generic:** …". A bare "**Decided:**" heads a table and is not one.
FIELD_PARAGRAPH = re.compile(r"^\*\*([^*]+):\*\*\s*\S")
# The template gives this paragraph no source label: it only points to the glossary, where each term has its place.
UNLABELLED_PARAGRAPHS = ("Terms with more than one meaning",)
SEPARATOR = re.compile(r"^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")

# Gate lines that must come from the owner before the page is Ready for design.
GATE_FIELDS = {
    "3": ("Design freedom",),
    "5": ("When they conflict", "Defends against", "Does not defend against", "Exposed"),
    "6": ("Stage",),
}
WARN_LINES = 120
MAX_LINES = 150
TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", "inputs-template.md")
PLACEHOLDER = re.compile(r"\{[^{}]*\}")
INDENTED = re.compile(r"^\s+\S")
CODE_SPAN = re.compile(r"`[^`]*`")
# The date placeholder is leftover template text in a label or on a header line; elsewhere it can be a fact, such as a date format.
DATE_PLACEHOLDER = re.compile(r"\[[^\]]*YYYY-MM-DD")


def _placeholders() -> set[str]:
    """The template's own placeholders, such as {n} and {who}. Without the template file, only {…} is known."""
    try:
        with open(TEMPLATE, encoding="utf-8") as handle:
            return set(PLACEHOLDER.findall(handle.read())) | {"{…}"}
    except OSError:
        return {"{…}"}


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _has(text: str, labels: tuple[str, ...]) -> bool:
    return any(label in text for label in labels)


def _cell_labels(cell: str) -> set[str]:
    return {m.group(1) or m.group(2) for m in CELL_LABEL.finditer(cell)}


def _owners(text: str, in_cell: bool = False) -> bool:
    """True when the text carries the owner's word: said, or found and not only proposed, and no default or gap."""
    rest = PROPOSED.sub(" ", text).strip()
    if in_cell:
        labels = _cell_labels(rest)
        return bool(labels & {"said", "found"}) and not labels & {"default", "gap"}
    return _has(rest, ("[said", "[found")) and not _has(rest, ("[default", "[gap"))


def _unanswered(cell: str) -> bool:
    """A 'For this design' cell the user has not answered: empty, or any wording of 'not asked'."""
    value = cell.strip().lower()
    return not value or "not asked" in value or "未问" in value


def _field(line: str) -> str | None:
    m = re.match(r"^- \*\*(.+?):\*\*", line)
    return m.group(1) if m else None


def check(text: str) -> list[tuple[str, str, int, str]]:
    """Return findings as (level, code, line number, message)."""
    out: list[tuple[str, str, int, str]] = []

    def err(code: str, line: int, msg: str) -> None:
        out.append(("ERROR", code, line, msg))

    def warn(code: str, line: int, msg: str) -> None:
        out.append(("WARN", code, line, msg))

    lines = text.splitlines()
    placeholders = _placeholders()
    gate_parent: str | None = None
    section = "head"
    in_fence = False
    header: list[str] | None = None
    status_line = 0
    draft_n: int | None = None
    ready = False
    seen_sections: set[str] = set()
    blocking_items = 0
    default_lines = 0
    defaults_rows = 0
    gate_seen: set[tuple[str, str]] = set()
    goals_seen: set[int] = set()
    change_rows = 0
    body_lines = 0
    has_appendix = False
    gate_problems: list[tuple[int, str]] = []
    not_asked: list[int] = []
    blocking_conflicts: list[int] = []

    for i, raw in enumerate(lines, 1):
        line = raw.rstrip()
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        if line.startswith("## "):
            header = None
            m = SECTION.match(line)
            title = line[3:].strip().lower()
            if m:
                section = m.group(1)
                seen_sections.add(section)
            elif title.startswith("blocking questions"):
                section = "blocking"
            elif title.startswith("conflicts"):
                section = "conflicts"
            elif title.startswith("defaults in force"):
                section = "defaults"
            elif title.startswith("appendix"):
                section = "appendix"
                has_appendix = True
            else:
                section = "other"

        if section != "appendix" and line.strip():
            body_lines += 1

        if "<!--" in line:
            err("T1", i, "template comment left in the page")
        # Text in a code span is the writer's own, such as a path `/reports/{date}`.
        bare = CODE_SPAN.sub(" ", line)
        left = sorted(set(PLACEHOLDER.findall(bare)) & placeholders)
        if "{…" in bare and "{…}" not in left:
            left.append("{…")
        if "YYYY-MM-DD" in bare and (section == "head" or DATE_PLACEHOLDER.search(bare)):
            left.append("YYYY-MM-DD")
        if left:
            err("T2", i, "template placeholder left in the page: " + ", ".join(left))

        if section == "head":
            m = STATUS.match(line)
            if m and not status_line:
                status_line = i
                value = m.group(1)
                d = DRAFT.match(value)
                if d:
                    draft_n = int(d.group(1))
                elif value.startswith("Ready for design"):
                    ready = True
                else:
                    err("S1", i, "status must be 'Draft, N blocking gaps' or 'Ready for design (...)'")
            continue

        is_table_row = line.startswith("|")
        if not is_table_row:
            header = None
        elif SEPARATOR.match(line):
            continue
        elif header is None:
            header = [c.lower() for c in _cells(line)]
            continue

        if section == "blocking":
            if NUMBERED.match(line):
                blocking_items += 1
            continue

        if section == "conflicts":
            if is_table_row and header:
                last = _cells(line)[-1].lower().strip("*_ ")
                if last.startswith(("yes", "是")):
                    blocking_conflicts.append(i)
            continue

        if section == "defaults":
            if is_table_row and header:
                defaults_rows += 1
                cells = _cells(line)
                if len(cells) < 2 or not cells[1]:
                    err("D2", i, "a default has no cost")
            continue

        if section not in "12345678" or len(section) != 1:
            continue

        if "[default" in line:
            default_lines += 1

        # What is still unknown about a gate line is written below it and belongs to it: an indented line in any form, or a list item with no field name.
        indented = bool(INDENTED.match(line))
        below = gate_parent is not None and (indented or (line.startswith("- ") and _field(line) is None))
        if below and _has(line, ("[gap", "[default")):
            gate_problems.append((i, str(gate_parent)))
        if indented:
            continue
        if line.strip() and not below:
            gate_parent = None

        if is_table_row and header:
            cells = _cells(line)
            row = dict(zip(header, cells))
            if "source" in row:
                if not _cell_labels(row["source"]):
                    err("L2", i, "table row has no source label (said, found, default or gap) in its Source cell")
                if section == "7":
                    change_rows += 1
                    if not _owners(row["source"], in_cell=True):
                        gate_problems.append((i, "an expected change"))
            if "written in" in row and not row["written in"]:
                err("L3", i, "a decision does not say where it is written")
            if "for this design" in row and _unanswered(row["for this design"]):
                not_asked.append(i)
            continue

        numbered = NUMBERED.match(line)
        paragraph = FIELD_PARAGRAPH.match(line)
        if line.startswith("- ") or numbered or (paragraph and paragraph.group(1) not in UNLABELLED_PARAGRAPHS):
            if not _has(line, LABELS):
                err("L1", i, "line has no source label ([said …], [found …], [default] or [gap …])")
            name = _field(line)
            if name in GATE_FIELDS.get(section, ()):
                gate_seen.add((section, name))
                gate_parent = name
                if not _owners(line):
                    gate_problems.append((i, name))
            if section == "5" and numbered and int(numbered.group(1)) <= 3:
                goals_seen.add(int(numbered.group(1)))
                gate_parent = f"quality goal {numbered.group(1)}"
                if not _owners(line):
                    gate_problems.append((i, f"quality goal {numbered.group(1)}"))

    if not status_line:
        err("S1", 1, "no '- **Status:**' line at the top of the page")
    for n in "12345678":
        if n not in seen_sections:
            err("S2", 1, f"section '## {n} …' is missing")

    if draft_n is not None:
        if blocking_items == 0:
            err("S4", status_line, "a Draft page lists no blocking questions")
        elif blocking_items != draft_n:
            err("S3", status_line, f"status counts {draft_n} blocking gaps, the page lists {blocking_items} blocking questions")

    if ready:
        for line_no, name in gate_problems:
            err("G2", line_no, f"Ready for design, but {name} is not the owner's: it needs [said …] or a confirmed [found …], and [found, proposed …] is not confirmed")
        for sec, names in GATE_FIELDS.items():
            for name in names:
                if (sec, name) not in gate_seen:
                    err("G1", status_line, f"Ready for design, but section {sec} has no '{name}' line")
        for goal in (1, 2, 3):
            if goal not in goals_seen:
                err("G1", status_line, f"Ready for design, but quality goal {goal} is missing")
        if change_rows == 0:
            err("G1", status_line, "Ready for design, but no expected change is recorded")
        for line_no in not_asked:
            err("G3", line_no, "Ready for design, but an earlier decision is not marked fixed or open (or a dash where the question does not apply)")
        if blocking_items:
            err("G4", status_line, "Ready for design, but blocking questions remain")
        for line_no in blocking_conflicts:
            err("G5", line_no, "Ready for design, but a conflict still blocks the design")

    if default_lines and not defaults_rows:
        err("D1", 1, "the page has [default] lines but no row under 'Defaults in force'")
    elif defaults_rows < default_lines:
        warn("D3", 1, f"the page has {default_lines} [default] lines and {defaults_rows} rows under 'Defaults in force': check that each default is covered there with its cost (one row may cover two lines that state one assumption)")

    if body_lines > MAX_LINES:
        err("P1", 1, f"the page has {body_lines} non-blank lines before the appendix (limit {MAX_LINES})")
    elif body_lines > WARN_LINES:
        warn("P1", 1, f"the page has {body_lines} non-blank lines before the appendix (aim for about {WARN_LINES})")
    if not has_appendix:
        warn("A1", 1, "no glossary appendix")

    return sorted(out, key=lambda f: (f[2], f[1]))


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    path = argv[1]
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        print(f"{path}: cannot read: {exc}", file=sys.stderr)
        return 2
    findings = check(text)
    for level, code, line, msg in findings:
        print(f"{path}:{line}: {level} {code}: {msg}")
    errors = sum(1 for f in findings if f[0] == "ERROR")
    warnings = len(findings) - errors
    print(f"{path}: {errors} error(s), {warnings} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
