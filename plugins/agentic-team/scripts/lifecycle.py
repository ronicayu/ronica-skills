"""What a task's stored state means, the texts of the next steps that follow from it, and how a command refuses. Nothing
here reaches outside its arguments."""

from host import HostError

ABANDON_HINT = "<{}>"  # the placeholder of an abandon hint, filled with the reason codes below
ABANDON_MODES = ("died", "tool-error", "stuck", "failed", "scope-wrong", "superseded", "operator")  # why a task is dropped; --why adds the words


CHECK_PASS, CHECK_FAIL, CHECK_SKIPPED = "pass", "fail", "could not check"  # the outcomes of [merge] after_rebase


class Refused(HostError):
    """A refusal or tool failure: `code` is the exit code, `message` goes to stderr."""

    def __init__(self, message, code=2):
        super().__init__(message, code)


def wanted_attempt(task):
    value = (task.get("meta") or {}).get("attempt")
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def round_count(task):
    try:
        return int((task.get("meta") or {}).get("rounds") or 0)
    except (TypeError, ValueError):
        return 0


def abandon_placeholder():
    return ABANDON_HINT.format("|".join(ABANDON_MODES))


def merged_by_of(task, head, default="operator"):
    """Who merged `head`: the `by` of the `merge_requested` mark when it names this head, else `default`."""
    mark = (task.get("meta") or {}).get("merge_requested")
    return mark["by"] if isinstance(mark, dict) and mark.get("head") == head and mark.get("by") else default


def redo_text(task):
    """How to make a new attempt of a closed task that waits for its merge: abandon, then launch the next attempt, which
    works on the same branch and pushes to the same request. A task that an older run.py marked done cannot be
    abandoned; its fix is a new task."""
    tid = task["id"]
    if task["status"] == "done":
        return f"#{tid} is done (closed by 0.18.0), so a fix is a new task"
    return f"to redo it, run.py abandon {tid} {abandon_placeholder()} --why \"<one line>\", then run.py launch {tid} --attempt {(wanted_attempt(task) or 1) + 1}"


def round_next(task, cap):
    """The rebase round that start_round lets through for a conflict: from `cap` rounds on, a round needs the --attempt
    override."""
    tid = task["id"]
    if round_count(task) < cap:
        return f"run.py round {tid} rebase"
    return f"run.py round {tid} rebase --attempt {(wanted_attempt(task) or 1) + 1} to override the cap of {cap} rounds"


def conflict_next(task, cap, decision):
    """The next step of a conflict line: a rebase round on the same request below `cap` rounds, else the decision with
    the override."""
    rounds = round_next(task, cap)
    if round_count(task) < cap:
        return f"{rounds} (a new attempt on the same request), or {decision}"
    return f"{decision}; or {rounds}"
