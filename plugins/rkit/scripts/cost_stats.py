"""The figures of `run.py cost`: tokens per merged task, by group.

Pure functions over plain data. A task dict holds: id, outcome ("merged", "abandoned" or "dropped"), cost (the `cost` meta
that run.py wrote at that moment, or None for a task from before it did) and forced (it had to go to a verifier only
because the model of its tier was new). `tokens` of a `cost` is left out when no transcript was read, and such a task is
"not measured", never zero; within `tokens`, a part that is left out is zero.
"""

import math
import statistics
from typing import Any

FORMAT = 1  # goes up when a field of `cost` changes its meaning, or what is counted changes; a new field alone is no change
FEW = 10  # a group with fewer measured tasks shows no 90th percentile, and gives a direction only
BY = {"tier": "tier", "role": "role", "verify_kind": "verify_kind", "model": "worker_model", "cause": None}  # the key of `cost`; by model, a group is one tier and model
KINDS = ("out", "in", "cache_read")
NO_REPAIR = ("first", "rebase", "escalated", "retry-stopped")  # causes of an attempt that repairs nothing
UNKNOWN = "unknown"

TOKENS = ("output", "input", "cache_read", "cache_write")  # four counts that do not overlap: `input` is what no cache gave or took

Tokens = dict[str, int]


def add(*many: Tokens) -> Tokens:
    return {key: sum(tokens[key] for tokens in many) for key in TOKENS}


def merge(*many: dict[str, Tokens]) -> dict[str, Tokens]:
    """The sum of several splits, name by name; a name that counted nothing is left out."""
    total = {name: add(*(split[name] for split in many if name in split)) for name in dict.fromkeys(name for split in many for name in split)}
    return {name: tokens for name, tokens in total.items() if any(tokens.values())}


def shown(tokens: Tokens) -> dict[str, int]:
    """The three figures of a report: output, what was sent uncached (input plus cache write), and cache read."""
    return {"out": tokens["output"], "in": tokens["input"] + tokens["cache_write"], "cache_read": tokens["cache_read"]}


def readable(cost: Any) -> dict[str, Any] | None:
    """The `cost` meta, or None when there is none or when a version of run.py that counts otherwise wrote it."""
    return cost if isinstance(cost, dict) and cost.get("format") == FORMAT else None


def measured(cost: dict[str, Any] | None) -> bool:
    return cost is not None and "tokens" in cost


def part(cost: dict[str, Any], name: str) -> Tokens:
    """The tokens of the `worker` or the `verifier` sessions of a measured task."""
    return cost["tokens"].get(name) or add()


def later_causes(cost: dict[str, Any]) -> list[str]:
    return list(dict.fromkeys((cost.get("attempt_causes") or {}).values()))


def first_pass(cost: dict[str, Any]) -> bool:
    """True when nothing repaired the work: no revision, and no attempt after a failure."""
    return not cost.get("revisions") and all(cause in NO_REPAIR for cause in later_causes(cost))


def pieces(cost: dict[str, Any], by: str) -> list[tuple[str, Tokens | None, Tokens | None]]:
    """[(group, all tokens, verifier tokens)] of one task. By cause, a task is in the group of each cause that its attempts
    had, with the tokens of those attempts, or None when they counted none; else it is in one group."""
    total = add(part(cost, "worker"), part(cost, "verifier")) if measured(cost) else None
    key = BY[by]
    if key is not None:
        name = str(cost.get(key) or UNKNOWN)
        return [(f"{cost.get('tier') or UNKNOWN} / {name}" if by == "model" else name, total, part(cost, "verifier") if total else None)]
    split = cost["tokens"].get("by_cause", {"first": total}) if total else {}
    first = () if "1" in (cost.get("attempt_causes") or {}) else ("first",)
    return [(cause, split.get(cause), None) for cause in (*first, *later_causes(cost))]


def figures(values: list[int]) -> dict[str, float | int | None]:
    if not values:
        return {"median": None, "p90": None, "mean": None}
    ranked = sorted(values)
    return {"median": round(statistics.median(ranked)), "mean": round(statistics.fmean(ranked)),
            "p90": ranked[math.ceil(0.9 * len(ranked)) - 1] if len(ranked) >= FEW else None}


def mean(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 2) if values else None


def group_row(name: str, by: str, found: list[tuple[str, dict[str, Any], Tokens | None, Tokens | None]]) -> dict[str, Any]:
    """One group. The token figures come from the complete measurements only: a partial one is too low."""
    merged = [f for f in found if f[0] == "merged"]
    lost = [f for f in found if f[0] != "merged"]
    whole = [(cost, tokens, verify) for _, cost, tokens, verify in merged if tokens and not cost["tokens"].get("partial")]
    split = [shown(tokens) for _, tokens, _ in whole]
    checks = [verify["output"] for _, _, verify in whole if verify]
    spent = sum(s["out"] for s in split)
    return {"group": name, "merged": len(merged), "measured": len(whole),
            "tokens": {**({"worker_out": figures([part(cost, "worker")["output"] for cost, _, _ in whole])} if by == "model" else {}),
                       **{kind: figures([s[kind] for s in split]) for kind in KINDS}},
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
    rows = [group_row(name, by, found) for name, found in groups.items()]
    merged = [t for t in tasks if t["outcome"] == "merged"]
    partial = [add(part(t["cost"], "worker"), part(t["cost"], "verifier")) for t in merged if measured(t["cost"]) and t["cost"]["tokens"].get("partial")]
    return {"by": by, "merged": len(merged), "not_measured": sum(not measured(t["cost"]) for t in merged),
            "partial": {"tasks": len(partial), **shown(add(*partial))},
            **({"forced_checks": sum(t["forced"] for t in merged),
                "models": sorted({t["cost"]["worker_model"] for t in merged if measured(t["cost"]) and t["cost"].get("worker_model")})} if by == "model" else {}),
            "groups": sorted(rows, key=lambda r: (r["group"].split(" / ")[0] if by == "model" else "", -r["merged"], r["group"]))}


def overhead(tokens: Tokens, merged: int) -> dict[str, Any]:
    """The tokens of the Manager's or the pr-manager's sessions of the period, and their share for each task merged in it."""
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


def notes(result: dict[str, Any]) -> list[str]:
    """What a reader must know before two rows are compared; only what applies to this table."""
    found = []
    if any(g["measured"] < FEW for g in result["groups"]):
        found.append(f"* Fewer than {FEW} measured tasks: a direction only.")
    if n := result.get("forced_checks"):
        found.append(f"{n} {'task' if n == 1 else 'tasks'} went to a verifier only because the model of the tier was new, which adds verifier tokens "
                     "and lowers the first pass: compare the worker output. It also rises when a verifier's findings send the work back, "
                     "so read it with First pass and Attempts.")
    if len(result.get("models") or ()) > 1:
        found.append("Token counts of different models are not one unit.")
    return found


def render(result: dict[str, Any], since: str) -> str:
    def spread(f: dict[str, Any]) -> str:
        return " / ".join(short(f[k]) for k in ("median", "p90", "mean"))

    def plain(value: float | None) -> str:
        return "–" if value is None else f"{value:g}"

    def line(f: dict[str, int]) -> str:
        return f"{short(f['out'])} output, {short(f['in'])} input + cache write, {short(f['cache_read'])} cache read"

    by_model, partial = result["by"] == "model", result["partial"]
    out = [f"# Cost per merged task since {since}, by {'tier and model' if by_model else result['by']}", "",
           f"{result['merged']} tasks merged; {result['not_measured']} not measured (merged before 0.54.0, or no transcript found)."]
    if n := partial["tasks"]:
        out.append(f"{n} of them measured in part, at least {line(partial)} in all; not in the token figures.")
    out.append("")
    if result["groups"]:
        kinds = (*(("worker_out",) if by_model else ()), *KINDS)
        heads = [("Tier / model" if by_model else result["by"].replace("_", " ").capitalize()), "Merged", "Measured", *(["Worker output"] if by_model else []),
                 "Output", "Input + cache write", "Cache read", "Attempts", "First pass", "Asks", "Verifier share", "Wasted output"]
        out += ["Tokens per merged task as median / 90th percentile / mean.", "", "| " + " | ".join(heads) + " |", "|" + "---|" * len(heads)]
        for g in result["groups"]:
            wasted = f"{short(g['wasted']['out'])} in {g['wasted']['tasks']}" if g["wasted"]["tasks"] else "–"
            out.append("| " + " | ".join([g["group"].replace("|", "\\|") + (" *" if g["measured"] < FEW else ""), str(g["merged"]), str(g["measured"]),
                                          *(spread(g["tokens"][k]) for k in kinds), plain(g["attempts"]), share(g["first_pass"]),
                                          plain(g["asks"]), share(g["verifier_share"]), wasted]) + " |")
        out += ["", *([" ".join(found), ""] if (found := notes(result)) else [])]
    for part, title in (("manager", "Manager"), ("pr_manager", "pr-manager")):
        if not (extra := result["overhead"][part]):
            out.append(f"{title}: not measured, no transcript of its sessions found.")
            continue
        per, n = extra["per_task"], extra["sessions"]
        out.append(f"{title} ({n} {'session' if n == 1 else 'sessions'}, {', '.join(extra['models']) or 'model unknown'}): {line(extra)}"
                   + (f"; per merged task: {line(per)}." if per else "; no task merged, so there is no share."))
    return "\n".join(out) + "\n"
