#!/usr/bin/env python3
"""List the rule-like lines of the plugin's prose, for the prose audit (docs/design/structure-evidence-prose.md, section 7).

    python3 scripts/prose_audit.py <file>... [--out audit.tsv]

Standard library only, no model, and one input gives one output. A file is split into units: a table row, or a sentence of a
paragraph or list item (a unit never crosses a list item, so an item that holds several rules gives one unit for each).
Headings, fenced blocks, the front matter and blank lines are skipped. A unit is rule-like when it starts with an imperative
verb, or with `if`, `when`, `on`, `after`, `once` or `unless` and an imperative verb follows its first comma, or holds `must`,
`never`, `always`, `do not`, `only`, `refuse`, `needs` or `before you`. Each gets the id `<file stem>:<line>:<n>` (`n` counts
the units that start on that line). The output is a TSV: id, text, and the empty columns class, evidence and action, which the
audit fills.
"""

import argparse
import os
import re
import sys

COLUMNS = ("id", "text", "class", "evidence", "action")
MARKER = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z`*(\[\"])")
RULE_WORDS = re.compile(r"\b(?:must|never|always|do not|don't|only|refuse[sd]?|needs?|before you)\b", re.I)
IMPERATIVES = frozenset("""add allow ask assume avoid back break build call cancel change check choose clean clear close commit compare
confirm copy count create cut decide define delete describe diff disable do document drop edit end ensure enter exit explain file
find finish fix follow give go grep handle hold identify ignore include inspect install keep launch leave let limit list log look make
mark match merge mention move name note open pass paste pick plan prefer pick print prove push put quote re-read read record refuse
remove repeat replace report reproduce rerun restore reuse review run save say search see send set show skip split start state stay
stop store take tell test treat try update use verify wait watch write""".split())


CONDITIONAL = frozenset("if when on after once unless".split())


def unit_text(text):
    return " ".join(text.split())


def split_units(path):
    """[(line number, text)] of one file: its units in order, rule-like or not."""
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                start = i + 1
                break
    units, para, fenced = [], [], False

    def flush():
        if not para:
            return
        joined, starts = "", []
        for number, line in para:
            starts.append((len(joined), number))
            joined += line + " "
        pos = 0
        for sentence in SENTENCE_END.split(joined.strip()):
            at = joined.find(sentence, pos)
            number = [n for offset, n in starts if offset <= at][-1]
            units.append((number, unit_text(sentence)))
            pos = at + len(sentence)
        para.clear()

    in_item = False
    for number, raw in enumerate(lines[start:], start + 1):
        line = raw.strip()
        if line.startswith("```"):
            flush()
            in_item, fenced = False, not fenced
            continue
        if fenced or not line or line.startswith("#"):
            flush()
            in_item = False
            continue
        if line.startswith("|"):
            flush()
            in_item = False
            if not set(line) <= set("|-: "):
                units.append((number, unit_text(line)))
        elif MARKER.match(line):
            flush()
            in_item = True
            para.append((number, MARKER.sub("", line)))
        elif in_item and raw.startswith((" ", "\t")):
            para.append((number, line))
        else:
            if in_item:
                flush()
            in_item = False
            para.append((number, line))
    flush()
    return units


def first_word(text):
    stripped = re.sub(r"^[\s*_`\"'(\[]+", "", text)
    match = re.match(r"[A-Za-z][A-Za-z'-]*", stripped)
    return match.group(0).lower() if match else ""


def rule_like(text):
    if first_word(text) in IMPERATIVES or RULE_WORDS.search(text):
        return True
    return first_word(text) in CONDITIONAL and "," in text and first_word(text.split(",", 1)[1]) in IMPERATIVES


def audit(paths):
    """[(id, text)] of the rule-like units of `paths`, in file order then line order."""
    rows = []
    for path in paths:
        stem = os.path.splitext(os.path.basename(path))[0]
        seen = {}
        for number, text in split_units(path):
            if text and rule_like(text):
                seen[number] = seen.get(number, 0) + 1
                rows.append((f"{stem}:{number}:{seen[number]}", text))
    return rows


def render(rows):
    return "\t".join(COLUMNS) + "\n" + "".join(f"{rid}\t{text.replace(chr(9), ' ')}\t\t\t\n" for rid, text in rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("files", nargs="+", help="Markdown files to read")
    parser.add_argument("--out", help="write the TSV here (default: standard output)")
    args = parser.parse_args(argv)
    text = render(audit(args.files))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
