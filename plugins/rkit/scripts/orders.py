"""Standing orders: the format of one order, the filter that a brief applies, and the checks of `config.py check`.

An order is a numbered line, `N. [scope] <imperative>, because <reason>. (<source>, <YYYY-MM-DD>)`, with any wrapped lines
under it. The scope is `all`, `code`, `design-doc`, `schema`, `paths:<glob>[,<glob>]` or `role:<name>`. A line with no scope
tag is a legacy order and applies to every brief. `STOP:` and `MERGE:` lines and headings are not orders: a filter keeps them.
Pure functions; nothing here reads the repository, Taskgraph or the clock.
"""

import fnmatch
import re
from typing import Any

KINDS = ("code", "design-doc", "schema")
START = re.compile(r"^(\d+)\.\s+(.*)$")
TAG = re.compile(r"^\[([^\]]*)\]\s*(.*)$", re.S)
SOURCE = re.compile(r"\(([^()]+),\s*(\d{4}-\d{2}-\d{2})\)\s*$")
HEADING = re.compile(r"^#{1,6}\s")
BUDGET = 40  # orders that apply to one brief, about
TOTAL_WARN = 60  # a file longer than this warns even when its scopes keep each brief under the budget
DUPLICATE = 0.8  # a share of an order's words that one sentence of worker.md or a role holds: a near-duplicate
DUPLICATE_MIN_WORDS = 6  # a shorter order is never called a duplicate
EXAMPLES = 3
STOPWORDS = frozenset("the and for that with this you your are not any all but from into its was were has have can will "
                      "when then than them they their one each only also does did out per via use".split())


def scope_of(tag: str | None) -> tuple[str, Any] | None:
    """(kind of scope, value) of a tag's text, or None when it is not a scope: ("all", None), ("kind", "code"),
    ("paths", [globs]) or ("role", name)."""
    if tag is None:
        return None
    text = tag.strip()
    if text == "all":
        return ("all", None)
    if text in KINDS:
        return ("kind", text)
    if text.startswith("paths:"):
        globs = [g.strip() for g in text[6:].split(",") if g.strip()]
        return ("paths", globs) if globs else None
    if text.startswith("role:") and re.fullmatch(r"[a-z0-9-]+", text[5:].strip()):
        return ("role", text[5:].strip())
    return None


def parse(text: str) -> list[dict[str, Any]]:
    """The blocks of a file: {"order": False, "text": line} for each line that is no order or continuation, and for each order
    {"order": True, "number", "lines": [...], "tag", "scope", "body", "source", "date"}. A line after an order that is not blank,
    not numbered, not a heading and not a `STOP`/`MERGE` line continues it."""
    blocks: list[dict[str, Any]] = []
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        start = START.match(line.strip())
        last = blocks[-1] if blocks else None
        plain = line.strip()
        if start and not plain.upper().startswith(("STOP", "MERGE:")):
            tag_match = TAG.match(start.group(2))
            tag = tag_match.group(1) if tag_match else None
            body = tag_match.group(2) if tag_match else start.group(2)
            blocks.append({"order": True, "number": int(start.group(1)), "lines": [line], "tag": tag, "scope": scope_of(tag),
                           "body": body, "source": None, "date": None})
        elif last and last["order"] and plain and not HEADING.match(plain) and not re.match(r"^(STOP\b|MERGE:)", plain):
            last["lines"].append(line)
            last["body"] += " " + plain
        else:
            blocks.append({"order": False, "text": line})
    for block in blocks:
        if block["order"]:
            found = SOURCE.search(block["body"])
            if found:
                block["source"], block["date"] = found.group(1).strip(), found.group(2)
    return blocks


def literal_prefix(glob: str) -> str:
    return re.split(r"[*?\[]", glob, 1)[0]


def path_matches(path: str, globs: list[str]) -> bool:
    """True when a SCOPE path and a glob overlap: the glob matches the path, or one holds the other's fixed prefix (a SCOPE
    directory holds the files that a glob names, and a glob of a directory holds a file path)."""
    path = path.lstrip("./")
    for glob in globs:
        glob = glob.lstrip("./")
        prefix = literal_prefix(glob)
        if fnmatch.fnmatch(path, glob) or fnmatch.fnmatch(path.rstrip("/") + "/", glob):
            return True
        if prefix and (prefix.startswith(path) or path.startswith(prefix)) and (path.endswith("/") or prefix != glob):
            return True
        if prefix == glob and (path == glob or path.startswith(glob.rstrip("/") + "/")):
            return True
    return False


def applies(block: dict[str, Any], kind: str | None, paths: list[str], role: str | None) -> bool:
    """Whether an order belongs in the brief of a task of verify kind `kind`, with SCOPE write paths `paths` and role `role`.
    A legacy order (no valid scope tag) always does."""
    scope = block["scope"]
    if scope is None or scope[0] == "all":
        return True
    if scope[0] == "kind":
        return kind == scope[1]
    if scope[0] == "role":
        return role == scope[1]
    return any(path_matches(p, scope[1]) for p in paths)


def has_scopes(blocks: list[dict[str, Any]]) -> bool:
    return any(b["order"] and b["scope"] is not None for b in blocks)


def filtered(text: str, kind: str | None, paths: list[str], role: str | None) -> tuple[str, int, int]:
    """(the text for one brief, the orders kept, the orders in all). Orders that do not apply go, with the blank lines and the
    headings that were left with nothing; every other line stays."""
    blocks = parse(text)
    total = sum(1 for b in blocks if b["order"])
    out: list[str] = []
    kept = 0
    for block in blocks:
        if not block["order"]:
            out.append(block["text"])
        elif applies(block, kind, paths, role):
            out += block["lines"]
            kept += 1
    lines: list[str] = []
    for index, line in enumerate(out):  # drop a heading that nothing follows before the next heading
        if HEADING.match(line.strip()):
            rest = []
            for later in out[index + 1:]:
                if HEADING.match(later.strip()):
                    break
                rest.append(later)
            if not any(l.strip() for l in rest):
                continue
        lines.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(), kept, total


# ------------------------------------------------------------------ the checks of `config.py check`

def words(text: str) -> set[str]:
    return {w for w in (x.strip(".-_") for x in re.findall(r"[a-z0-9][a-z0-9_.-]{2,}", text.lower())) if len(w) > 2 and w not in STOPWORDS}


def sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", re.sub(r"[`*_>#|-]+", " ", text))
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", flat) if len(s.split()) >= DUPLICATE_MIN_WORDS]


def near_duplicates(blocks: list[dict[str, Any]], references: dict[str, str]) -> list[tuple[dict[str, Any], str]]:
    """(order, name of the reference) for each order that one sentence of a reference text (worker.md, a role) holds: at least
    DUPLICATE of the order's words, which has at least DUPLICATE_MIN_WORDS. The order's tag and source are not words."""
    index = [(name, words(s)) for name, text in references.items() for s in sentences(text)]
    found = []
    for block in blocks:
        if not block["order"]:
            continue
        own = words(SOURCE.sub("", block["body"]))
        if len(own) < DUPLICATE_MIN_WORDS:
            continue
        for name, ref in index:
            if len(own & ref) / len(own) >= DUPLICATE:
                found.append((block, name))
                break
    return found


def applicable_counts(blocks: list[dict[str, Any]]) -> dict[str, int]:
    """The orders of a brief of each verify kind, with no role and no SCOPE path matched: legacy and `all` orders plus those of
    the kind. An order of a role or of paths is not counted, so the figure is the common case."""
    return {kind: sum(1 for b in blocks if b["order"] and (b["scope"] is None or b["scope"][0] == "all"
                                                         or b["scope"] == ("kind", kind))) for kind in KINDS}


def check(text: str, references: dict[str, str]) -> list[str]:
    """The warnings for a standing-orders file: one summary line with counts, then up to EXAMPLES examples of each problem. Empty
    when the file has no problem. A file with no numbered order has none."""
    blocks = parse(text)
    orders = [b for b in blocks if b["order"]]
    if not orders:
        return []
    untagged = [b for b in orders if b["scope"] is None]
    nosource = [b for b in orders if b["source"] is None]
    multi = [b for b in orders if len(b["lines"]) > 1]
    dupes = near_duplicates(blocks, references)
    counts = applicable_counts(blocks)
    worst = max(counts.values())
    over = worst > BUDGET or (len(orders) > TOTAL_WARN and worst >= len(orders))
    problems = [(len(untagged), "without a scope tag"), (len(nosource), "without a source and date"),
                (len(multi), "over more than one line"), (len(dupes), "near-duplicates of worker.md or a role")]
    if not any(n for n, _ in problems) and not over:
        return []
    summary = [f"{n} {what}" for n, what in problems if n]
    if over:
        summary.append("a brief of one verify kind gets up to " + str(worst) + f" (budget about {BUDGET})")
    out = [f"standing-orders.md: {len(orders)} orders, " + "; ".join(summary)
           + ". Add scope and source with the standing-orders skill"]

    def short(block: dict[str, Any]) -> str:
        text = re.sub(r"\s+", " ", block["body"])
        return text if len(text) <= 70 else text[:69] + "…"

    for block, name in dupes[:EXAMPLES]:
        out.append(f"  order {block['number']} repeats {name}: {short(block)}; delete it, a duplicate goes stale and a stale order wins")
    for label, group in (("has no scope tag", untagged), ("has no source and date", [b for b in nosource if b not in untagged]),
                         ("spans several lines", multi)):
        for block in group[:1]:
            out.append(f"  e.g. order {block['number']} {label}: {short(block)}")
    return out
