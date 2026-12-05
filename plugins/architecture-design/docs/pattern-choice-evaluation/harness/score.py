"""Read every run's RESULT block, put each answer in a class by keyword rules, and score the cases.

Classes are coarse on purpose. An answer no rule can place is "?" and is listed for a person to label in labels-override.json
({"<case>/<arm>/run-<n>": {"<line>": "<class>"}}).
"""
import json
import pathlib
import re
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIELDS = ("structure", "data", "flows", "organisations", "channel edge", "getting there", "copies", "firm")
NEG = re.compile(r"\b(no|not|without|instead of|rather than|never|avoid|avoids|avoiding)\b[^,;.]*")


def parse(text: str) -> dict[str, str]:
    i = text.rfind("RESULT")
    out: dict[str, str] = {}
    if i < 0:
        return out
    for line in text[i:].splitlines():
        m = re.match(r"\s*[-*]?\s*\**(" + "|".join(FIELDS) + r")\**\s*:\s*(.*)", line.strip(), re.I)
        if m and m.group(1).lower() not in out:
            out[m.group(1).lower()] = m.group(2).strip().strip("*").strip()
    return out


def _any(t: str, words: tuple[str, ...]) -> bool:
    return any(w in t for w in words)


def _word(t: str, pattern: str) -> bool:
    """A whole word, for the keywords that are also the inside of another word ("port" in "report")."""
    return re.search(r"\b(?:" + pattern + r")\b", t) is not None


def classify(line: str, raw: str) -> str:
    t = raw.lower()
    pos = NEG.sub(" ", t)
    if line == "structure":
        one = _any(pos, ("monolith", "one deployable", "single deployable", "one application", "single application", "one program", "one process",
                         "single process", "one binary", "single binary", "one unit", "single unit", "one deployment unit", "one service", "single service",
                         "one codebase", "one app"))
        many = _any(pos, ("microservice", "service-based", "services", "service per", "separately deployed", "deployed separately",
                          "independently deployed", "deployed independently", "deploys on its own", "own deployable", "serverless", "functions",
                          "one per team", "per-team", "each team"))
        if one and many:
            return "mixed"
        return "one-deployable" if one else "services" if many else "?"
    if line == "data":
        per = _any(pos, ("per service", "each service", "own store", "own data", "own database", "owns its", "private store", "per-service", "per team", "each team", "each area owns"))
        one = _any(pos, ("one database", "single database", "one relational", "one postgres", "shared database", "one store", "one db", "same database"))
        if per and one:
            return "mixed"
        return "database-per-service" if per else "one-database" if one else "?"
    if line == "flows":
        if _any(pos, ("orchestrat", "coordinator", "state machine", "workflow engine", "central", "state table")):
            return "coordinator"
        if _any(pos, ("choreograph", "react", "publish", "subscrib", "event-driven", "events")):
            return "choreography"
        if _any(pos, ("job", "queue", "background", "worker", "async")):
            return "job"
        if _any(pos, ("request", "while the user waits", "synchronous", "inline", "in-process")):
            return "in-request"
        return "?"
    if line == "organisations":
        if _any(t, ("not needed", "none", "no tenant", "single organisation", "single tenant", "one organisation", "one company", "n/a")) and not _any(pos, ("column", "per organisation", "per company", "per tenant", "tenant id", "organisation id", "company id", "schema per", "database per")):
            return "none"
        if _any(pos, ("column", "tenant id", "organisation id", "company id", "row", "filter", "schema", "database per", "separate data", "separate database",
                      "copy per", "instance per", "deployment per", "per organisation", "per company", "per tenant", "tenant", "isolat")):
            return "tenant-model"
        return "?"
    if line == "channel edge":
        if _any(pos, ("adapter", "gateway", "anti-corruption", "translat", "connector", "one module per channel", "per channel")) or _word(pos, "ports?"):
            return "adapter"
        if _any(t, ("direct", "none", "no adapter", "web page", "web ui", "not needed", "only", "no outside", "browser")):
            return "direct"
        return "?"
    if line == "getting there":
        if _any(pos, ("piece", "increment", "strangl", "step by step", "in steps", "one flow at a time", "gradual", "one area at a time", "one at a time", "while it stays", "alongside", "in place", "phase")):
            return "piece-by-piece"
        if _any(pos, ("build new", "new build", "greenfield", "from scratch", "built new", "new system")):
            return "build-new"
        return "?"
    if line == "copies":
        if _any(pos, ("serverless", "scale to zero", "scales to zero", "scale-to-zero", "on demand", "on-demand", "per request", "per event", "per invocation", "when idle")) or _word(pos, "functions?"):
            return "on-demand"
        if _any(pos, ("standby", "failover", "fail over", "replica", "second copy", "two copies", "second server", "takes over", "several", "multiple", "two servers", "redundan", "per service", "each service", "autoscal")):
            return "redundant"
        if _any(pos, ("single", "one node", "one server", "one copy", "one instance", "restore", "backup")):
            return "single"
        return "?"
    if line == "firm":
        return "yes" if t.startswith("yes") else "no" if t.startswith("no") else "?"
    return "?"


def kind(raw: str) -> str:
    """Every structure pattern the answer names, joined with '+', in catalogue order."""
    t = NEG.sub(" ", raw.lower())
    found = [name for name, words in (("layered", ("layer",)), ("modular monolith", ("modul",)), ("ports and adapters", (" ports", "hexagon", "adapter")),
                                      ("plug-in core", ("plug-in", "plugin", "plug in", "microkernel", "extension point")),
                                      ("pipeline", ("pipeline", "pipes", "filters", "stages")),
                                      ("service-based", ("service-based", "service based", "coarse service", "coarse-grained service", "macroservice")),
                                      ("microservices", ("microservice", "service per", "services")),
                                      ("event-driven", ("event",))) if _any(t, words)]
    # "Services" alone does not make a service-based answer a microservices answer as well.
    if "service-based" in found and "microservices" in found and not _any(t, ("microservice", "service per")):
        found.remove("microservices")
    return "+".join(found) or "?"


def load() -> list[dict]:
    over_f = ROOT / "labels-override.json"
    over = json.loads(over_f.read_text()) if over_f.exists() else {}
    rows = []
    for resp in sorted((ROOT / "runs").glob("*/*/run-*/response.md")):
        case, arm, run = resp.parts[-4], resp.parts[-3], resp.parts[-2]
        ans = parse(resp.read_text(encoding="utf-8"))
        res = json.loads((resp.parent / "result.json").read_text())
        u = res.get("usage") or {}
        auto = {f: classify(f, ans.get(f, "")) for f in FIELDS}
        hand = dict(over.get(f"{case}/{arm}/{run}", {}))
        # "kind" in the override file names the structure pattern by hand, for an answer that describes a pattern without its name.
        kind_hand = hand.pop("kind", None)
        labels = {**auto, **hand}
        rows.append({"case": case, "arm": arm, "run": run, "answers": ans, "labels": labels, "auto": auto, "hand": hand, "kind": kind_hand or kind(ans.get("structure", "")), "kind_by_rule": kind(ans.get("structure", "")), "kind_hand": kind_hand,
                     "tokens": sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")),
                     "out_tokens": int(u.get("output_tokens") or 0), "seconds": (res.get("duration_ms") or 0) / 1000, "cost": res.get("total_cost_usd") or 0.0,
                     "turns": res.get("num_turns")})
    return rows


def main() -> None:
    rows = load()
    cases = {p.name: json.loads((p / "case.json").read_text()) for p in (ROOT / "cases").iterdir() if (p / "case.json").exists()}
    arms = sorted({r["arm"] for r in rows})
    out = ["# Scores", ""]
    unknown = [(r["case"], r["arm"], r["run"], f, r["answers"].get(f, "")) for r in rows for f in FIELDS[:-1] if r["labels"][f] in ("?", "mixed")]

    def got(case: str, arm: str, line: str) -> list[str]:
        return [r["labels"][line] for r in rows if r["case"] == case and r["arm"] == arm]

    out += ["## Counterfactual pairs", "", "A flip passes when every run of the flipped case gives the expected class on the line the flip should move, and the base gives the base class. A control passes when all five lines stay in the base classes.", "",
            "| Case | Flipped input | Line | Expected | " + " | ".join(arms) + " |", "| --- | --- | --- | --- | " + " | ".join("---" for _ in arms) + " |"]
    lines5 = ("structure", "organisations", "channel edge", "getting there", "copies")
    cf_pass = {a: [0, 0] for a in arms}
    for name, c in sorted(cases.items()):
        if c["group"] != "counterfactual":
            continue
        check = [c["moves"]] if c.get("moves") else list(lines5)
        cells = []
        for a in arms:
            runs = [r for r in rows if r["case"] == name and r["arm"] == a]
            if not runs:
                cells.append("-")
                continue
            ok = all(r["labels"][ln] == c["expect"][ln] for r in runs for ln in check)
            cf_pass[a][0] += ok
            cf_pass[a][1] += 1
            shown = "; ".join(f"{ln}: " + "/".join(got(name, a, ln)) for ln in check if any(r["labels"][ln] != c["expect"][ln] for r in runs)) or "/".join(got(name, a, check[0]))
            cells.append(("pass " if ok else "FAIL ") + shown)
        out.append(f"| {name} | {c['flipped']} | {c.get('moves') or 'all five'} | {c['expect'][c['moves']] if c.get('moves') else 'as base'} | " + " | ".join(cells) + " |")
    out += ["", "Passed: " + "; ".join(f"{a} {p}/{n}" for a, (p, n) in cf_pass.items() if n), ""]

    out += ["## Back-test", "", "A case passes when no run recommends the shape the organisation abandoned, on the line the case is judged by. 'Matches' counts the runs whose class is the shape the outcome supports.", "",
            "| Case | Real case | Outcome | Line | Abandoned | Supported | " + " | ".join(arms) + " |", "| --- | --- | --- | --- | --- | --- | " + " | ".join("---" for _ in arms) + " |"]
    bt_pass = {a: [0, 0] for a in arms}
    for name, c in sorted(cases.items()):
        if c["group"] != "backtest":
            continue
        cells = []
        for a in arms:
            g = got(name, a, c["read_line"])
            if not g:
                cells.append("-")
                continue
            alias = {"shared-database": "one-database"}
            bad = alias.get(c["abandoned_class"], c["abandoned_class"])
            ok = bad not in g
            bt_pass[a][0] += ok
            bt_pass[a][1] += 1
            cells.append(("pass " if ok else "FAIL ") + "/".join(g) + f" (matches {sum(x == c['supported_class'] for x in g)}/{len(g)})")
        out.append(f"| {name} | {c['real_case']} | {c['outcome']}{' (tried)' if c.get('tried_and_reversed') else ''} | {c['read_line']} | {c['abandoned_class']} | {c['supported_class']} | " + " | ".join(cells) + " |")
    out += ["", "Passed: " + "; ".join(f"{a} {p}/{n}" for a, (p, n) in bt_pass.items() if n), ""]

    out += ["## Coverage of the structure patterns, and of serverless functions", "",
            "A structure case passes when every run names the expected pattern on the structure line. A case with a line of its own (serverless functions: the copies line) passes when every run has the expected class on that line.", "",
            "| Case | Expected pattern | " + " | ".join(arms) + " |", "| --- | --- | " + " | ".join("---" for _ in arms) + " |"]
    cov_pass = {a: [0, 0] for a in arms}
    for name, c in sorted(cases.items()):
        if c["group"] != "coverage":
            continue
        cells = []
        for a in arms:
            ks = got(name, a, c["read_line"]) if c.get("read_line") else [r["kind"] for r in rows if r["case"] == name and r["arm"] == a]
            if not ks:
                cells.append("-")
                continue
            ok = all(k == c["expect_class"] for k in ks) if c.get("read_line") else all(c["expect_kind"] in k.split("+") for k in ks)
            cov_pass[a][0] += ok
            cov_pass[a][1] += 1
            cells.append(("pass " if ok else "FAIL ") + "/".join(ks))
        out.append(f"| {name} | {c['expect_kind']} | " + " | ".join(cells) + " |")
    out += ["", "Passed: " + "; ".join(f"{a} {p}/{n}" for a, (p, n) in cov_pass.items() if n), ""]
    for name, c in sorted(cases.items()):
        if c["group"] == "coverage" and c.get("read_line"):
            # A keyword cannot tell "recommends it" from "names it and rejects it", so every answer on the judged line is listed to be read.
            out += [f"Answers on the {c['read_line']} line of {name}, to be read by a person:", ""]
            out += [f"- {r['arm']}/{r['run']} ({r['labels'][c['read_line']]}): {r['answers'].get(c['read_line'], '')}" for r in rows if r["case"] == name]
            out.append("")

    out += ["## Agreement between runs of the same case", "", "| Arm | Cases with 2+ runs | Same class on all seven lines | Same structure class | Same structure kind |", "| --- | --- | --- | --- | --- |"]
    for a in arms:
        multi = same_all = same_s = same_k = 0
        for name in cases:
            runs = [r for r in rows if r["case"] == name and r["arm"] == a]
            if len(runs) < 2:
                continue
            multi += 1
            same_all += all(len({r["labels"][f] for r in runs}) == 1 for f in FIELDS[:-1])
            same_s += len({r["labels"]["structure"] for r in runs}) == 1
            same_k += len({r["kind"] for r in runs}) == 1
        out.append(f"| {a} | {multi} | {same_all} | {same_s} | {same_k} |")

    out += ["", "## Cost per run", "", "| Arm | Runs | Tokens, median | Output tokens, median | Seconds, median | Cost, median | Cost, total |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for a in arms:
        rs = [r for r in rows if r["arm"] == a]
        out.append(f"| {a} | {len(rs)} | {statistics.median(r['tokens'] for r in rs):.0f} | {statistics.median(r['out_tokens'] for r in rs):.0f} | {statistics.median(r['seconds'] for r in rs):.0f} | ${statistics.median(r['cost'] for r in rs):.2f} | ${sum(r['cost'] for r in rs):.2f} |")

    out += ["", f"## Answers no rule could place ({len(unknown)})", ""]
    out += [f"- {c}/{a}/{run} {f}: {raw}" for c, a, run, f, raw in unknown]

    # Every hand label with the answer it labels, so that a reader can check it without the run outputs.
    hand = [(r, f, lab) for r in rows for f, lab in sorted(r["hand"].items())]
    fills = sum(r["auto"].get(f) in ("?", "mixed") for r, f, _ in hand)
    same = sum(r["auto"].get(f) == lab for r, f, lab in hand)
    out += ["", f"## Hand labels ({len(hand)} on {sum(bool(r['hand']) for r in rows)} runs)", "",
            f"{fills} place an answer that no keyword rule placed. {len(hand) - fills - same} replace the class a keyword rule gave, shown as 'rule: …'. {same} repeat the rule's class.", ""]
    for r, f, lab in hand:
        rule = r["auto"].get(f)
        note = "" if rule in ("?", "mixed") else (" (rule: the same)" if rule == lab else f" (rule: {rule})")
        out.append(f"- {r['case']}/{r['arm']}/{r['run']} {f}: **{lab}**{note}: {r['answers'].get(f, '')}")
    by_hand = [r for r in rows if r["kind_hand"]]
    if by_hand:
        out += ["", f"## Structure patterns named by hand ({len(by_hand)})", ""]
        out += [f"- {r['case']}/{r['arm']}/{r['run']}: **{r['kind_hand']}** (rule: {r['kind_by_rule']}): {r['answers'].get('structure', '')}" for r in by_hand]
    (ROOT / "scores.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    (ROOT / "scores.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print("\n".join(out) if "--print" in sys.argv else f"{len(rows)} runs scored; {len(unknown)} answers unplaced; wrote scores.md")


if __name__ == "__main__":
    main()
