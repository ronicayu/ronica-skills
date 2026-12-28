"""The settings that the owner may change on the page of the Taskgraph app, and the change of one of them in the text of the local file.

The functions take data and return data; `config.py set` reads and writes the file. A key that loosens a permission, runs a command or
names the project is not in EDITABLE: it changes in the files only."""

import json
import re
import tomllib

from config import MODEL_KINDS, SCHEMA, TRACKED, normalize_model, toml_value

MODELS = ("haiku", "sonnet", "opus", "fable")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
EDITABLE = {
    ("sessions", "max_parallel"): {"type": "number", "min": 1, "max": 30},
    ("models", "mechanical"): {"type": "model"},
    ("models", "implementation"): {"type": "model"},
    ("models", "judgement"): {"type": "model"},
    ("models", "verifier"): {"type": "model"},
    ("merge", "method"): {"type": "choice"},
    ("merge", "draft"): {"type": "switch"},
    ("notifications", "digest"): {"type": "choice"},
    ("advisor", "mode"): {"type": "choice"},
    ("advisor", "model"): {"type": "choice", "options": MODELS},
    ("rounds", "cap"): {"type": "number", "min": 1, "max": 10},
}


class Refused(Exception):
    """The change is not made. The message is for the owner."""


def with_current(options, current):
    return [*options, *([current] if isinstance(current, str) and current not in options else [])]


def plain(value):
    """The value as it comes back from the page: JSON has no dates."""
    return json.loads(json.dumps(value, default=str))


def field(section, key, current):
    """How the page edits this key, with the value it has now, or None when the page only shows it."""
    given = EDITABLE.get((section, key))
    if given is None:
        return None
    out = dict(given, value=plain(current))
    if given["type"] == "choice":
        kind = SCHEMA[section][key][0]
        out["options"] = with_current(given["options"], current) if "options" in given else kind.removeprefix("choice:").split(",")
    elif given["type"] == "model":
        now = normalize_model(current) or {"model": None, "effort": None}
        out.update(models=with_current(MODELS, now["model"]), efforts=with_current(EFFORTS, now["effort"]))
    return out


def fits(form, value):
    if form["type"] == "number":
        return isinstance(value, int) and not isinstance(value, bool) and form["min"] <= value <= form["max"]
    if form["type"] == "switch":
        return isinstance(value, bool)
    if form["type"] == "choice":
        return isinstance(value, str) and value in form["options"]
    return (isinstance(value, dict) and set(value) <= {"model", "effort"} and value.get("model") in form["models"]
            and (value.get("effort") is None or value["effort"] in form["efforts"]))


def new_value(section, key, current, value):
    """The value as the file gets it. Raises Refused for a key that the page may not change and for a value it does not offer."""
    form = field(section, key, current)
    if form is None:
        raise Refused(f"{section}.{key} cannot be changed here. Edit {TRACKED}.")
    if not fits(form, value):
        limits = f" from {form['min']} to {form['max']}" if form["type"] == "number" else ""
        raise Refused(f"{section}.{key} must be a {form['type']}{limits} that the page offers.")
    if SCHEMA[section][key][0] in MODEL_KINDS and value.get("effort") is None:
        return value["model"]  # a table without effort would take the effort of the tracked file
    return value


def comment_of(line):
    """The comment that ends a `key = value` line, with the space before it, or ""."""
    for at in (m.start() for m in re.finditer(r"\s*#", line)):
        try:
            tomllib.loads(line[:at])
        except tomllib.TOMLDecodeError:
            continue
        return line[at:].rstrip("\r\n")
    return ""


def changed_data(data, section, key, value):
    out = {name: dict(body) if isinstance(body, dict) else body for name, body in data.items()}
    table = out.setdefault(section, {})
    if value is None:
        table.pop(key, None)
    else:
        table[key] = value
    return {name: body for name, body in out.items() if body != {}}


def edited(text, section, key, value):
    """The text of the local file with this one key set, or taken out for None. Every other line stays as it is. Raises Refused when the
    file sets the key in a form that a change of one line cannot follow, for example as a table of its own."""
    end = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    head = next((n for n, line in enumerate(lines) if re.match(rf"\s*\[\s*{section}\s*\]\s*(#.*)?$", line)), None)
    if head is None:
        if value is not None:
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += end
            lines += ([end] if lines else []) + [f"[{section}]{end}", f"{key} = {toml_value(value)}{end}"]
    else:
        stop = next((n for n in range(head + 1, len(lines)) if re.match(r"\s*\[", lines[n])), len(lines))
        at = next((n for n in range(head + 1, stop) if re.match(rf"\s*[\"']?{key}[\"']?\s*=", lines[n])), None)
        new = f"{key} = {toml_value(value)}"
        if at is not None:
            lines[at:at + 1] = [] if value is None else [new + comment_of(lines[at]) + end]
        elif value is not None:
            if not lines[head].endswith("\n"):
                lines[head] += end
            lines.insert(head + 1, new + end)
    out = "".join(lines)
    try:
        right = {k: v for k, v in tomllib.loads(out).items() if v != {}} == changed_data(tomllib.loads(text), section, key, value)
    except tomllib.TOMLDecodeError:
        right = False
    if not right:
        raise Refused(f"The local file sets {section}.{key} in a form that this page cannot change. Edit the file by hand.")
    return out
