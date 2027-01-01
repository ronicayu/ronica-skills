"""The merged project config as the Taskgraph app shows it: each key with its value, where the value comes from and what it means.

`describe` takes data and returns data; `config.py show --details` prints it, and the provider file names that command."""

import re

import names
from config import DESCRIPTIONS, RULES, SCHEMA, SECTION_NOTES, merge
from config_edit import field

VIEW_VERSION = 1
MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\((?!https?://)[^)]*\)")  # a link relative to docs/ leads nowhere on the page


def shown(value, redact):
    """The value with every text redacted and every unset part left out. A model reads as `sonnet · high`; a TOML date as its text."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [shown(v, redact) for v in value]
    if isinstance(value, dict) and "model" in value and set(value) <= {"model", "effort"}:
        return redact(" · ".join(str(value[k]) for k in ("model", "effort") if value.get(k) is not None))
    if isinstance(value, dict):
        return {redact(str(k)): shown(v, redact) for k, v in value.items() if v is not None}
    return value if value is None or isinstance(value, (bool, int, float)) else str(value)


def source_of(section, key, tracked, local, files):
    for name, data in ((files["local"], local), (files["config"], tracked)):
        table = data.get(section)
        if isinstance(table, dict) and key in table:
            return name
    return None


def editing(config, tracked, local, section, key, redact, files):
    """{"edit": ...} for a key that `config.py set` changes, else {}. `restore` is the value without the one of the local file."""
    form = field(section, key, config[section][key])
    if form is None or shown(form["value"], redact) != shown(form["value"], str):  # a hidden value would come back as the new one
        return {}
    if source_of(section, key, {}, local, files):
        rest = {name: {k: v for k, v in body.items() if (name, k) != (section, key)} if isinstance(body, dict) else body
                for name, body in local.items()}
        form["restore"] = shown(merge(config.root, tracked, rest)[section][key], redact)
    return {"edit": form}


def describe(config, tracked, local, problems, redact=lambda text: text):
    """`tracked` and `local` are the two files as they were read. `source` is the file that sets the key, or None for a default.
    `edit` is there for a key that the owner may change on the page."""
    files = names.layout(config.root)
    sections = []
    for section, keys in SCHEMA.items():
        rows = [{"name": key, "value": shown(config[section][key], redact), "source": source_of(section, key, tracked, local, files),
                 "about": MARKDOWN_LINK.sub(r"\1", DESCRIPTIONS[section][key]),
                 **editing(config, tracked, local, section, key, redact, files)} for key in keys]
        sections.append({"name": section, "about": MARKDOWN_LINK.sub(r"\1", SECTION_NOTES.get(section, "")), "keys": rows})
    rules = config.get(RULES) or []
    if rules:
        source = files["local" if RULES in local else "config"]
        sections.append({"name": RULES, "about": "The hard rules of the workflows.", "keys": [
            {"name": str(rule.get("name") or n) if isinstance(rule, dict) else str(n), "value": shown(rule, redact), "source": source, "about": ""}
            for n, rule in enumerate(rules, 1)]})
    return {"version": VIEW_VERSION, "file": files["config"], "local_file": files["local"], "problems": [redact(p) for p in problems], "sections": sections}
