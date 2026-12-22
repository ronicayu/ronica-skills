"""The figures of `run.py cost`: tokens per merged task, by group.

Pure functions over plain data. A task dict holds: id, outcome ("merged", "abandoned" or "dropped") and cost (the `cost`
meta that run.py wrote at that moment, or None for a task from before it did). In a `cost`, `task` and `verify` are the
tokens of the worker and the verifier sessions as [output, input, cache read, cache write]; they are left out when no
transcript was read, and such a task is "not measured", never zero.
"""

import math
import statistics
from typing import Any

PERCENTILE_MIN = 10  # a group with fewer measured tasks shows no 90th percentile
BY = {"tier": "tier", "role": "role", "verify_kind": "kind", "model": "model", "cause": None}
KINDS = ("out", "in", "cache_read")
NO_REPAIR = ("first", "rebase", "escalated", "retry-stopped")  # causes of an attempt that repairs nothing
UNKNOWN = "unknown"

Tokens = list[int]


def add(*many: Tokens) -> Tokens:
    return [sum(values) for values in zip([0, 0, 0, 0], *many)]


def shown(tokens: Tokens) -> dict[str, int]:
    """The three figures of a report: output, what was sent uncached (input plus cache write), and cache read."""
    return {"out": tokens[0], "in": tokens[1] + tokens[3], "cache_read": tokens[2]}


def measured(cost: dict[str, Any] | None) -> bool:
    return bool(cost) and "task" in cost


def first_pass(cost: dict[str, Any]) -> bool:
    """True when nothing repaired the work: no revision, and no attempt after a failure."""
    return not cost.get("revisions") and all(cause in NO_REPAIR for cause in cost.get("causes") or {})


def pieces(cost: dict[str, Any], by: str) -> list[tuple[str, Tokens | None, Tokens | None]]:
    """[(group, all tokens, verifier tokens)] of one task. By cause, a task is in the group of each cause that its attempts
    had, with the tokens of those attempts; else it is in one group."""
    total = add(cost["task"], cost["verify"]) if measured(cost) else None
    if by != "cause":
        return [(str(cost.get(BY[by]) or UNKNOWN), total, cost["verify"] if total else None)]
    later = cost.get("causes") or {}
    first = [t - l for t, l in zip(total, add(*later.values()))] if total else None
    return [("first", first, None), *((cause, tokens if total else None, None) for cause, tokens in later.items())]


def figures(values: list[int]) -> dict[str, float | int | None]:
    if not values:
        return {"median": None, "p90": None, "mean": None}
    ranked = sorted(values)
    return {"median": round(statistics.median(ranked)), "mean": round(statistics.fmean(ranked)),
            "p90": ranked[math.ceil(0.9 * len(ranked)) - 1] if len(ranked) >= PERCENTILE_MIN else None}


def mean(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 2) if values else None


def group_row(name: str, found: list[tuple[str, dict[str, Any], Tokens | None, Tokens | None]]) -> dict[str, Any]:
    """One group. The token figures come from the complete measurements only: a partial one is too low."""
    merged = [f for f in found if f[0] == "merged"]
    lost = [f for f in found if f[0] != "merged"]
    whole = [f for f in merged if f[2] and not f[1].get("partial")]
    split = [shown(tokens) for _, _, tokens, _ in whole]
    checks = [verify[0] for _, _, _, verify in whole if verify]
    spent = sum(s["out"] for s in split)
    return {"group": name, "merged": len(merged), "measured": len(whole),
            "tokens": {kind: figures([s[kind] for s in split]) for kind in KINDS},
            "attempts": mean([cost["attempts"] for _, cost, _, _ in merged]),
            "first_pass": mean([float(first_pass(cost)) for _, cost, _, _ in merged]),
            "asks": mean([cost["asks"] for _, cost, _, _ in merged]),
            "verifier_share": round(sum(checks) / spent, 2) if checks and spent else None,
            "wasted": {"tasks": len(lost), **shown(add(*(tokens for _, _, tokens, _ in lost if tokens)))}}


def compute(tasks: list[dict[str, Any]], by: str) -> dict[str, Any]:
    groups: dict[str, list] = {}
    for task in tasks:
        if task["cost"]:
            for name, tokens, verify in pieces(task["cost"], by):
                groups.setdefault(name, []).append((task["outcome"], task["cost"], tokens, verify))
    rows = [group_row(name, found) for name, found in groups.items()]
    merged = [t for t in tasks if t["outcome"] == "merged"]
    return {"by": by, "merged": len(merged), "not_measured": sum(not measured(t["cost"]) for t in merged),
            "partial": sum(measured(t["cost"]) and bool(t["cost"].get("partial")) for t in merged),
            "groups": sorted(rows, key=lambda r: (-r["merged"], r["group"]))}


def overhead(tokens: Tokens, merged: int) -> dict[str, Any]:
    """The tokens of the Manager and pr-manager sessions of the period, and their share for each task merged in it."""
    return {**shown(tokens), "per_task": {k: round(v / merged) for k, v in shown(tokens).items()} if merged else None}


def short(value: float | None) -> str:
    if value is None:
        return "–"
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if value >= size:
            return f"{value / size:.1f}{unit}"
    return str(round(value))


def share(value: float | None) -> str:
    return "–" if value is None else f"{value:.0%}"


def render(result: dict[str, Any], since: str) -> str:
    def spread(f: dict[str, Any]) -> str:
        return " / ".join(short(f[k]) for k in ("median", "p90", "mean"))

    def plain(value: float | None) -> str:
        return "–" if value is None else f"{value:g}"

    out = [f"# Cost per merged task since {since}, by {result['by']}", "",
           f"{result['merged']} tasks merged; {result['not_measured']} not measured (merged before 0.54.0, or no transcript found) and "
           f"{result['partial']} measured in part, both left out of the token figures.", ""]
    if result["groups"]:
        out += ["Tokens per merged task as median / 90th percentile / mean.", "",
                f"| {result['by'].replace('_', ' ').capitalize()} | Merged | Measured | Output | Input + cache write | Cache read | Attempts | First pass | Asks | Verifier share "
                "| Wasted output |", "|" + "---|" * 11]
        for g in result["groups"]:
            wasted = f"{short(g['wasted']['out'])} in {g['wasted']['tasks']}" if g["wasted"]["tasks"] else "–"
            out.append("| " + " | ".join([g["group"].replace("|", "\\|"), str(g["merged"]), str(g["measured"]),
                                          *(spread(g["tokens"][k]) for k in KINDS), plain(g["attempts"]), share(g["first_pass"]),
                                          plain(g["asks"]), share(g["verifier_share"]), wasted]) + " |")
        out.append("")
    extra = result["overhead"]
    if not extra:
        out.append("Manager and pr-manager: not measured, no transcript of their sessions found.")
        return "\n".join(out) + "\n"
    per = extra["per_task"]

    def line(f: dict[str, int]) -> str:
        return f"{short(f['out'])} output, {short(f['in'])} input + cache write, {short(f['cache_read'])} cache read"
    out.append(f"Manager and pr-manager ({extra['sessions']} sessions): {line(extra)}"
               + (f"; per merged task: {line(per)}." if per else "; no task merged, so there is no share."))
    return "\n".join(out) + "\n"
