"""Build one skill copy per arm from this plugin's skill. Each call writes a new arms-<stamp> folder and repoints the arms symlink; earlier folders are kept. The only deletes are inside the new folder: the provenance copy of the arms that must not have it."""
import pathlib
import re
import shutil
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = ROOT.parent.parent / "skills" / "architecture-design"
FILES = ("structure", "data", "integration", "workflow", "deployment")


def copy_skill(dst: pathlib.Path) -> None:
    shutil.copytree(SKILL, dst, ignore=shutil.ignore_patterns("scripts", "__pycache__"))


def drop_tree(path: pathlib.Path, inside: pathlib.Path) -> None:
    """Delete a folder of an arm just built. Refuses a path that is not inside this call's own arms-<stamp> folder."""
    assert inside.name.startswith("arms-") and inside.parent == ROOT and inside in path.resolve().parents, path
    shutil.rmtree(path)


def sub(path: pathlib.Path, old: str, new: str) -> None:
    s = path.read_text(encoding="utf-8")
    assert s.count(old) == 1, (path.name, old[:50], s.count(old))
    path.write_text(s.replace(old, new), encoding="utf-8")


def main() -> None:
    out = ROOT / f"arms-{time.strftime('%H%M%S')}"
    (out / "none").mkdir(parents=True)

    copy_skill(out / "full" / "skill")
    # The same copy under a second name. Runs made after the owner's rulings (common names, "Considered and rejected") and after
    # "Serverless functions" joined the catalogue use this name, so that they stay apart from the earlier `full` runs.
    copy_skill(out / "shipped" / "skill")

    m = out / "method" / "skill"
    copy_skill(m)
    for f in FILES:
        (m / "references" / "patterns" / f"{f}.md").unlink()
    drop_tree(m / "references" / "patterns" / "provenance", out)
    sub(m / "references" / "pattern-selection.md", "# Choosing an architecture pattern\n",
        "# Choosing an architecture pattern\n\n(This copy of the skill has no pattern catalogue: the five files named in step 1 are not included. Follow the method with what you know.)\n")

    o = out / "onefile" / "skill"
    copy_skill(o)
    pat = o / "references" / "patterns"
    parts = []
    for f in FILES:
        text = (pat / f"{f}.md").read_text(encoding="utf-8")
        parts.append(re.sub(r"^## ", "### ", re.sub(r"^# Patterns: ", "## ", text, flags=re.M), flags=re.M))
        (pat / f"{f}.md").unlink()
    (pat / "catalogue.md").write_text("# Pattern catalogue\n\nOne part per structural question.\n\n" + "\n".join(parts), encoding="utf-8")
    ps = o / "references" / "pattern-selection.md"
    s = ps.read_text(encoding="utf-8")
    for f in FILES:
        assert f"`patterns/{f}.md`" in s
        s = s.replace(f"`patterns/{f}.md`", "`patterns/catalogue.md`")
    s = s.replace("read only the catalogue files you need", "read the catalogue file")
    ps.write_text(s, encoding="utf-8")

    w = out / "walk" / "skill"
    copy_skill(w)
    ps = w / "references" / "pattern-selection.md"
    s = ps.read_text(encoding="utf-8")
    a = s.index("**Compare the rest**")
    b = s.index("## Step 5: Check that the choices combine")
    s = s[:a] + ("**Compare the rest** by walking the scenarios, one question at a time. For each candidate, take the scenarios in rank order and say in one or two sentences what this candidate does when the scenario happens, then give the verdict: **meets**, **meets at a cost** (name the cost) or **fails**. End each candidate with the cost to build and to run it with the stated team. Use no table of ratings.\n\n"
                 "- Each verdict points to an input: a constraint, a number, a line of the inputs page. A verdict with no input behind it is an opinion.\n"
                 "- Do not score with numbers.\n"
                 "- A change the inputs call unlikely earns no credit. Paying for it is a cost.\n"
                 "- A change the inputs call possible gets no scenario. Name it under \"What would change the answer\".\n"
                 "- A likely change that restates a goal shares that goal's scenario.\n"
                 "- A ranked goal that asks for a part to be replaceable counts like a likely change: it can earn a boundary.\n\n") + s[b:]
    ps.write_text(s, encoding="utf-8")

    i = out / "inline" / "skill"
    copy_skill(i)
    pat = i / "references" / "patterns"
    for f in FILES:
        prov = (pat / "provenance" / f"{f}.md").read_text(encoding="utf-8")
        cites: dict[tuple[str, str], list[str]] = {}
        pattern = field = ""
        for line in prov.splitlines():
            if line.startswith("## "):
                pattern = line[3:].strip()
            elif line.startswith("### "):
                field = line[4:].strip()
            elif line.startswith("- definition |") or line.startswith("- case |"):
                cells = [c.strip() for c in line[2:].split(" | ")]
                cites.setdefault((pattern, field), []).append(f"{cells[1]} <{cells[2]}>")
        lines = []
        pattern = ""
        for line in (pat / f"{f}.md").read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                pattern = line[3:].strip()
            mm = re.match(r"- \*\*(Fits when|Costs|Goes wrong when):\*\*", line)
            if mm and (pattern, mm.group(1)) in cites:
                line += " [Sources: " + "; ".join(cites[(pattern, mm.group(1))]) + "]"
            lines.append(line)
        (pat / f"{f}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    drop_tree(pat / "provenance", out)

    # Added after the first scoring: the skill arms treated the whole team line of cf-team-four-teams as open because one word of it (billing) contradicts section 3.
    # The sentence is in the skill since then, so this arm now equals `full`.
    nw = out / "narrow" / "skill"
    copy_skill(nw)
    old = "each make the affected line open, not a fact. Name them first."
    fix = " A contradiction opens only what the two lines disagree on: the rest of each line stands."
    if fix not in (nw / "references" / "pattern-selection.md").read_text(encoding="utf-8"):
        sub(nw / "references" / "pattern-selection.md", old, old + fix)

    link = ROOT / "arms"
    if link.is_symlink():
        link.unlink()
    elif link.exists():
        link.rename(ROOT / f"arms-old-{time.strftime('%H%M%S')}")
    link.symlink_to(out.name)
    print("arms ->", out.name, sorted(p.name for p in out.iterdir()))


if __name__ == "__main__":
    assert len(sys.argv) == 1
    main()
