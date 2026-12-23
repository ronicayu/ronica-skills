"""Which model serves each tier, and the tasks that a verifier must check after it changed.

`run.py` keeps the state in `.agentic-team/models-seen.json` and holds a lock around every change. The state is, for each
tier, {"alias", "aliases", "since", "models", "change"}:
- `alias` is what the config names now, and `aliases` maps each alias the tier had to the model last seen behind it, or None;
- `since` is when the first session on the present model started to use it;
- `models` maps each model that served the tier to the ids of its tasks that closed on a verifier's verdict, at most the first
  CHECKED_TASKS, or to None for the tier's first model, which needs no check. So a task counts once however often it closes,
  and a tier that goes back to a model it had starts nothing again;
- `change` is the last change, {"at", "from", "to", "alias", "acked"}, or None; its `alias` is the new alias that the config gave,
  or None when a session showed the new model.
Pure functions; nothing here reads a file or the clock.
"""

from collections import Counter
from typing import Any, Iterable

CHECKED_TASKS = 5  # the code tasks that go to a verifier for each model that is new to a tier
SYNTHETIC = "<synthetic>"  # the model of a record that Claude Code wrote itself

State = dict[str, dict[str, Any]]


def served_by(messages: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    """{"model", "settled", "started"} of one session's own messages, oldest first, or None when no model answered: the
    model of most messages (the later one of a tie), and the time of its first answer. `settled` says that it also gave the
    last answer: a session that left its model for a few answers, or that ended on a fallback, is not settled on the other."""
    real = [m for m in messages if m.get("model") and m["model"] != SYNTHETIC]
    if not real:
        return None
    counts = Counter(m["model"] for m in real)
    last = {m["model"]: i for i, m in enumerate(real)}
    model = max(counts, key=lambda name: (counts[name], last[name]))
    return {"model": model, "settled": real[-1]["model"] == model,
            "started": min((m["at"] for m in real if m["model"] == model and m.get("at")), default=None)}


def valid(state: Any) -> bool:
    return isinstance(state, dict) and all(
        isinstance(e, dict) and {"alias", "aliases", "since", "models", "change"} <= set(e) and isinstance(e["models"], dict)
        and isinstance(e["aliases"], dict) and e["alias"] in e["aliases"] for e in state.values())


def name_of(entry: dict[str, Any]) -> str:
    return f"{entry['alias']} ({entry['aliases'][entry['alias']] or 'no session yet'})"


def describe(tier: str, entry: dict[str, Any]) -> str:
    return f"tier {tier}: {entry['change']['from']} -> {entry['change']['to']}"


def see_aliases(state: State, aliases: dict[str, str], now: str) -> list[str]:
    """The tiers that the config gave an alias they never had. The first alias of a tier, and one it had before, is no change."""
    found = []
    for tier, alias in aliases.items():
        entry = state.setdefault(tier, {"alias": alias, "aliases": {alias: None}, "since": None, "models": {}, "change": None})
        if entry["alias"] == alias:
            continue
        before, known = name_of(entry), alias in entry["aliases"]
        entry["alias"] = alias
        entry["aliases"].setdefault(alias, None)
        if not known:
            entry.update(since=None, change={"at": now, "from": before, "to": name_of(entry), "alias": alias, "acked": False})
            found.append(tier)
    return found


def see_served(state: State, tier: str, alias: str | None, served: dict[str, Any], now: str) -> bool:
    """Note the model that served a session of the tier; True when it is new to the tier and nothing told of it yet. Only a
    session that ran on the tier's alias counts, and only when its model started after the one that set the present model: a
    task that was launched before a switch and ends after it is no switch back."""
    entry, model = state.get(tier), served["model"]
    if not entry or entry["alias"] != alias or not served["settled"] or not served["started"]:
        return False
    present = entry["aliases"][alias]
    if model == present or (entry["since"] and served["started"] <= entry["since"]):
        return False
    first, new = not entry["models"] and not entry["change"], model not in entry["models"]
    before = name_of(entry)
    entry["aliases"][alias], entry["since"] = model, served["started"]
    if new:
        entry["models"][model] = None if first else []
    if present is None and entry["change"] and entry["change"]["alias"] == alias:
        entry["change"]["to"] = name_of(entry)  # `see_aliases` told of this alias
        return False
    if new and not first:
        entry["change"] = {"at": now, "from": before, "to": name_of(entry), "alias": None, "acked": False}
    return new and not first


def checks_left(state: State, tier: str, alias: str | None, model: str) -> int:
    """How many more tasks of the tier must go to a verifier, for a task that `model` served under `alias`."""
    entry = state.get(tier)
    checked = entry["models"].get(model) if entry and entry["alias"] == alias else None
    return 0 if checked is None else max(0, CHECKED_TASKS - len(checked))


def count_task(state: State, tier: str, model: str, tid: int) -> bool:
    """Count a task that a verifier checked; True when it is the last one that the model needs."""
    checked = state[tier]["models"][model]
    if tid in checked:
        return False
    checked.append(tid)
    return len(checked) == CHECKED_TASKS


def checked_tasks(state: State) -> set[int]:
    return {tid for entry in state.values() for checked in entry["models"].values() for tid in checked or ()}


def open_changes(state: State) -> list[str]:
    """The tiers with a change that nobody has acknowledged."""
    return [tier for tier, entry in state.items() if entry["change"] and not entry["change"]["acked"]]


def acknowledge(state: State) -> None:
    for tier in open_changes(state):
        state[tier]["change"]["acked"] = True
