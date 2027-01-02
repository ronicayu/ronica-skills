"""The reports of earlier sessions as a brief carries them: the sections of a report that are kept, how a long one is cut
to its share of the brief, and whether its files are the ones that SCOPE names. Nothing here reaches outside its arguments."""

import re

from lifecycle import strip_comments
from merge_rules import matches
from report_summary import SECTION_PATTERN


SECTION_LINE = re.compile(r"^(" + SECTION_PATTERN + r"):(?:[ \t]|$)")  # the labels that start a report section at column 0 (report_summary.SECTION_LABELS)
PRIORITY = ("Status", "Asked", "Head", "Branch", "Files", "Issues", "Findings", "Follow-ups", "Deviations", "Proof", "Evidence")  # kept first when a report is cut
# The end of the Ran block in a Ran section: right after a blank line, outside a ``` fence, a line at column 0 (no list
# marker, quote, heading, table bar or backtick first) that reads `<label>:`: up to 40 characters with no colon, then a
# colon and a space or the line end, or a full-width colon. What follows (`Root cause:`, say) is the worker's own text,
# and a carried report keeps it. A label line with no blank line before it (`Exit code: 0`) is still log.
RAN_END = re.compile(r"^[^\s\-*+>#|`][^:\uff1a]{0,40}(?::(?:\s|$)|\uff1a)")
VERIFIER_FIELDS = ("Status", "Verdict", "Issues", "Findings", "Follow-ups")  # of a verifier report carried into a fix round
UPSTREAM_FIELDS = ("Status", "Head", "Branch", "Files", "Issues", "Findings", "Follow-ups", "Deviations")
OMIT_ROOM = 300  # bytes of a report that must fit before a report is cut to the room left; else it is left out


def describe_result(result):
    attempt = f", attempt {result['attempt']}" if result.get("attempt") is not None else ""
    return f"result #{result['id']}, {result['status']}{attempt}"


def utf8(text):
    return len(text.encode("utf-8"))


def report_sections(body):
    """[(label, text)] of a report. A section runs from its `Label:` line (SECTION_LINE) at column 0 to the next one, so a
    section of many lines is one section. A line inside a ``` fence never starts a section. Text before the first label
    has the label None. Every section is kept, whatever its label."""
    sections, fenced = [], False
    for line in body.splitlines():
        match = None if fenced else SECTION_LINE.match(line)
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if match or not sections:
            sections.append((match.group(1) if match else None, []))
        sections[-1][1].append(line)
    return [(label, "\n".join(lines)) for label, lines in sections]


def without_ran(sections):
    """report_sections with the Ran block left out. The block runs from the `Ran:` line to the end of its section, or to
    the first RAN_END line; that line and the rest of the section stay, as a section with no label."""
    out = []
    for label, text in sections:
        if label != "Ran":
            out.append((label, text))
            continue
        lines, fenced = text.splitlines(), False
        for i, line in enumerate(lines):
            if line.lstrip().startswith("```"):
                fenced = not fenced
            elif i and not fenced and not lines[i - 1].strip() and RAN_END.match(line):
                out.append((None, "\n".join(lines[i:])))
                break
    return out


def carried_body(body, pointers, cap, keep=(), only=None, always=False, hard=None):
    """The text of a carried report: no Ran block (without_ran), and with `only` just those sections. `pointers` is (the
    line that ends a cut report, the line that ends a whole one). Over `cap` UTF-8 bytes the report is cut at a line
    boundary: the sections of PRIORITY come first, then the others in order. The sections named in `keep` are cut only
    at `hard` bytes, so the text may pass the cap. `always` ends a whole text with the second line. None when a cut
    leaves nothing but the pointer."""
    cut_line, full_line = pointers
    sections = [(label, text.splitlines()) for label, text in without_ran(report_sections(strip_comments(body or "").strip()))
                if only is None or label in only]
    if sum(utf8(line) + 1 for _, lines in sections for line in lines) - 1 <= cap:
        kept = [lines for _, lines in sections]
        tail = [full_line] if always else []
    else:
        kept, tail = [[] for _ in sections], [cut_line]
        fixed = (hard if hard is not None else 10**12) - utf8(cut_line) - 1
        for i, (label, lines) in enumerate(sections):
            if label in keep:
                for line in lines:
                    if fixed - utf8(line) - 1 < 0:
                        break
                    kept[i].append(line)
                    fixed -= utf8(line) + 1
        room = cap - sum(utf8(line) + 1 for lines in kept for line in lines) - utf8(cut_line) - 1
        rest = [i for i, (label, _) in enumerate(sections) if label not in keep]
        for i in sorted(rest, key=lambda i: (PRIORITY.index(sections[i][0]) if sections[i][0] in PRIORITY else len(PRIORITY), i)):
            for line in sections[i][1]:
                if room - utf8(line) - 1 < 0:
                    break
                kept[i].append(line)
                room -= utf8(line) + 1
        if not any(line.strip() for lines in kept for line in lines):
            return None
    out = [line for lines in kept for line in lines]
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out + tail)


def result_pointer(tg_cmd, tid, row):
    """(the command that prints the result's attempt, the line that ends a cut report, the line that ends a whole one)."""
    attempt = f" --attempt {row['attempt']}" if row.get("attempt") is not None else ""
    command = f"{tg_cmd} result ls {tid} --kind {row['kind']}{attempt}"
    return (command, f"[cut: the full report is result #{row['id']}; print it with `{command}`]",
            f"[full report, with any Ran log: result #{row['id']}; print it with `{command}`]")


def fit_carried(parts, per_report, total, tg_cmd):
    """The brief text of the carried parts, in order. A part is a string (kept whole: a decision, an open thread) or a
    dict {head, row, task, rank, keep, only, always, label} for a report. Each report is cut at `per_report` bytes. When
    the reports pass `total`, they get the room in order of rank (0 never cut away, then the reports that share files
    with SCOPE, then the rest); a report that has too little room left becomes one line at the end."""
    done = [part if isinstance(part, str) else None for part in parts]
    left, order = total, sorted((i for i, p in enumerate(parts) if not isinstance(p, str)), key=lambda i: (parts[i]["rank"], i))
    omitted = []
    for i in order:
        part = parts[i]
        _, *pointers = result_pointer(tg_cmd, part["task"], part["row"])
        head = part["head"] + "\n\n"

        def make(cap):
            body = carried_body(part["row"]["body"], pointers, cap, part["keep"], part["only"], part["always"], total)
            return None if body is None else head + body
        text = make(per_report)
        if part["rank"] and (text is None or utf8(text) > left):
            text = make(min(per_report, left - utf8(head)))
            if text is None or utf8(text) > left or left - utf8(head) < OMIT_ROOM:
                omitted.append(i)
                continue
        done[i] = text or head + pointers[0]
        left -= utf8(done[i]) + 2  # and the blank line that joins it
    if omitted:
        lines = [f"- {parts[i]['label']}: result #{parts[i]['row']['id']}, {parts[i]['row']['status']}"
                 + (f", attempt {parts[i]['row']['attempt']}" if parts[i]["row"].get("attempt") is not None else "")
                 for i in omitted]
        done.append(f"### Reports not shown\n\nThe carried reports reach `brief.carried_total_bytes` ({total} bytes). Print one "
                    f"with `{tg_cmd} result ls <task id> --kind task --attempt <attempt>`:\n\n" + "\n".join(lines))
    return [text for text in done if text]


SCOPE_TOKEN = re.compile(r"[A-Za-z0-9_./@+~-]+")  # ASCII only: a path in Chinese text must not take its neighbours
PATH_EXTENSIONS = frozenset("py md toml json yaml yml txt sh js ts tsx jsx css html cfg ini lock sql rs go java c h cpp "
                            "csv xml rb php kt swift".split())
# a `;` before "also" goes on with the paths to write
NOT_WRITE = re.compile(r"[;；](?!\s*(?:and\s+|may\s+)?also\b(?!\s+not\b))|不改|不要改|\bdo not\b|\bnever\b|\bnot:|\bread[- ]only\s*:", re.I)  # what follows names paths the task must not change


def strip_dot_slash(word):
    """`word` without a leading `./` or comma; a leading dot stays (`.github/x.yml`)."""
    word = word.lstrip(",")
    return word[2:] if word.startswith("./") else word


def scope_files(text):
    """The path-like words of `text`, without a trailing slash or dot."""
    return {t for t in (strip_dot_slash(w).rstrip(".,").rstrip("/") for w in SCOPE_TOKEN.findall(text or ""))
            if t and ("/" in t or t.rsplit(".", 1)[-1] in PATH_EXTENSIONS)}


def write_paths(scope):
    """The paths a SCOPE value lets the task write: the text before the first `;`, `；` or "do not change" marker, a
    directory with its slash included."""
    head = NOT_WRITE.split(str(scope or ""), maxsplit=1)[0]
    dirs = {strip_dot_slash(w).rstrip(".,").rstrip("/") for w in SCOPE_TOKEN.findall(head) if w.endswith("/")}
    return scope_files(head) | (dirs - {""})


GLOB_WORD = re.compile(r"(?:[A-Za-z0-9_./@+~?*-]|\{[^{}\s]*\})+")


def outside_scope(scope, changed):
    """The paths of `changed` that a SCOPE value does not let the task write, sorted. SCOPE is free text: a path is inside
    when SCOPE names it, names a directory above it or holds a glob that matches it. [] when SCOPE names no path at all,
    so that it cannot be judged."""
    head = NOT_WRITE.split(str(scope or ""), maxsplit=1)[0]
    globs = {strip_dot_slash(w).rstrip(".,") for w in GLOB_WORD.findall(head) if "*" in w and (w.strip("*?") or w == "**")}
    plain = GLOB_WORD.sub(lambda m: " " if "*" in m.group(0) else m.group(0), head)
    words = {strip_dot_slash(w).rstrip(".,").rstrip("/") for w in SCOPE_TOKEN.findall(plain)} - {""}
    paths = write_paths(plain)
    # a bare word counts as a directory too ("src", "and its tests"): the miss costs less than a verifier for every test
    named = {f for f in changed if f in words or any(f.startswith(w + "/") for w in words | paths)}
    if not paths and not globs and not named:
        return []
    return sorted(f for f in set(changed) - named if not matches(f, globs))


def shares_scope(report, scope):
    """True when a file named under `Files:` of the report is, or lies inside or above, a path that SCOPE names."""
    sections = report_sections(strip_comments(report or ""))
    files = scope_files("\n".join(text.partition(":")[2] for label, text in sections if label == "Files"))
    return any(f == s or f.startswith(s + "/") or s.startswith(f + "/") for f in files for s in scope_files(scope))
