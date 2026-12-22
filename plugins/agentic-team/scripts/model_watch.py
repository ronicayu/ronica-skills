"""Which model serves each tier, and the tasks that a verifier must check after it changed.

`run.py` keeps the state in `.agentic-team/models-seen.json` and holds a lock around every change. The state is
{tier: {"alias", "served", "since", "change"}}: the model that the config names, the model that the transcripts name, the
start of the first session it served, and the last change or None. A change is {"at", "from", "tasks", "acked"}; `tasks`
holds the ids of the tasks that closed on a verifier's verdict since then, so a task counts once however often it closes.
Pure functions; nothing here reads a file or the clock.
"""

from collections import Counter
from typing import Any, Iterable

CHECKED_TASKS = 5  # the code tasks of a tier that go to a verifier after its model changed
SYNTHETIC = "<synthetic>"  # the model of a record that Claude Code wrote itself

State = dict[str, dict[str, Any]]


def served_by(messages: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    """{"model", "settled", "started"} of one session's own messages, oldest first, or None when no model answered: the
    model of most messages (the later one of a tie). `settled` says that it also gave the last answer. A session that
    left its model for a few answers and came back, or that ended on a fallback, is not settled on the other model."""
    real = [m for m in messages if m.get("model") and m["model"] != SYNTHETIC]
    if not real:
        return None
    counts = Counter(m["model"] for m in real)
    last = {m["model"]: i for i, m in enumerate(real)}
    model = max(counts, key=lambda name: (counts[name], last[name]))
    return {"model": model, "settled": real[-1]["model"] == model, "started": min((m["at"] for m in real if m.get("at")), default=None)}


def describe(tier: str, entry: dict[str, Any]) -> str:
    return f"tier {tier}: {entry['change']['from']} -> {name_of(entry)}"


def name_of(entry: dict[str, Any]) -> str:
    return f"{entry['alias']} ({entry['served'] or 'no session yet'})"


def change(entry: dict[str, Any], now: str, **new: Any) -> None:
    entry["change"] = {"at": now, "from": name_of(entry), "tasks": [], "acked": False}
    entry.update(new)


def see_aliases(state: State, aliases: dict[str, str], now: str) -> list[str]:
    """The tiers whose alias in the config changed. A tier seen for the first time is noted and is no change."""
    found = []
    for tier, alias in aliases.items():
        entry = state.setdefault(tier, {"alias": alias, "served": None, "since": None, "change": None})
        if entry["alias"] != alias:
            change(entry, now, alias=alias, served=None, since=None)
            found.append(tier)
    return found


def see_served(state: State, tier: str, alias: str | None, served: dict[str, Any], now: str) -> bool:
    """Note the model that served a session of the tier; True when it is a change. Only a session that ran on the tier's
    alias counts, and only one that started after the session that set the present model: a task that was launched before the
    switch and ends after it is no switch back. A new alias takes any session on it, one from before the drain that saw the
    config change too."""
    entry = state.get(tier)
    started = served["started"]
    if not entry or entry["alias"] != alias or not served["settled"] or not started or (entry["since"] and started <= entry["since"]):
        return False
    if entry["served"] is None:
        entry.update(served=served["model"], since=started)
        return False
    if entry["served"] == served["model"]:
        return False
    change(entry, now, served=served["model"], since=started)
    return True


def checks_left(state: State, tier: str, alias: str | None, model: str) -> int:
    """How many more tasks of the tier must go to a verifier, for a task that `model` served under `alias`."""
    entry = state.get(tier)
    if not entry or not entry["change"] or entry["alias"] != alias or entry["served"] != model:
        return 0
    return max(0, CHECKED_TASKS - len(entry["change"]["tasks"]))


def count_task(state: State, tier: str, tid: int) -> None:
    tasks = state[tier]["change"]["tasks"]
    if tid not in tasks:
        tasks.append(tid)


def open_changes(state: State) -> list[str]:
    """The tiers with a change that nobody has acknowledged."""
    return [tier for tier, entry in state.items() if entry["change"] and not entry["change"]["acked"]]


def acknowledge(state: State) -> list[str]:
    tiers = open_changes(state)
    for tier in tiers:
        state[tier]["change"]["acked"] = True
    return tiers
