"""Role files, the choice of role and model for a task, and the workflow library of the project."""

import glob
import os
import re

import launch_rules as lrules
import workflows as wfl
from config import ConfigError, resolve_model
from effects import PLUGIN_ROOT
from lifecycle import Refused, stored_choice, VERIFY_KINDS


ROLE_KEYS = ("fits", "tier", "verify_kind", "skills", "extends")
ROLE_INHERITED = ("fits", "tier", "verify_kind", "skills")
ROLE_SKILL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(?::[A-Za-z0-9][A-Za-z0-9._-]*)?")  # `plugin:skill`, or a bare name
ROLE_NAME = re.compile(r"[a-z0-9-]+")
ROLE_ITEM = re.compile(r"([1-9][0-9]*)\. ")  # a numbered item of Method or Review starts at column 0
ROLE_WORDS_MAX = 600  # Method plus Review; a longer role gets a warning, never a refusal


class Role:
    """One role file. `source` is "plugin" or "project"; `overrides` marks a project file that hides a plugin file of the
    same name. parse_role fills the rest, or sets `error` to one line that names the problem."""

    def __init__(self, name, path, source, overrides=False, hidden=None):
        self.name, self.path, self.source, self.overrides, self.hidden = name, path, source, overrides, hidden
        self.fits = self.tier = self.verify_kind = self.review = self.extends = self.parent = None
        self.skills, self.keys, self.method, self.error = [], set(), "", None

    @property
    def where(self):
        if self.parent:
            return f"project, extends {self.parent.source}:{self.parent.name}"
        return "project, overrides plugin" if self.overrides else self.source

    @property
    def shown_path(self):
        return f"{self.path}, extends {self.parent.path}" if self.parent else self.path

    @property
    def words(self):
        return len(f"{self.method} {self.review or ''}".split())


def role_value(raw):
    """The value of one frontmatter line: a `[...]` list to its closing bracket, else the text up to a `#` comment (a `#`
    that starts the value or follows a space)."""
    value = raw.strip()
    if value.startswith("["):
        close = value.find("]")
        if close < 0:
            raise ValueError("a list has no closing ]")
        if value[close + 1:].strip() and not value[close + 1:].strip().startswith("#"):
            raise ValueError("text after the closing ] of a list")
        return value[:close + 1]
    return re.split(r"(?:^|\s)#", value, maxsplit=1)[0].strip()


def parse_role(run, role):
    """Read role.path into `role`. Any problem sets role.error and stops."""
    try:
        with open(role.path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        role.error = f"cannot read the file: {exc}"
        return
    try:
        fields, body = role_frontmatter(run, lines)
    except ValueError as exc:
        role.error = str(exc)
        return
    role.fits, role.tier, role.verify_kind, role.skills, role.extends = (fields.get(k) for k in ROLE_KEYS)
    role.skills, role.keys = role.skills or [], set(fields)
    sections, current = {}, None
    for line in body:
        if line.startswith("## "):
            current = line[3:].strip()
            if current in ("Method", "Review"):  # any other `## ` heading ends the section and its text is dropped
                if current in sections:
                    role.error = f"two ## {current} sections"
                    return
                sections[current] = []
            else:
                current = None
        elif current:
            sections[current].append(line)
    role.method = "\n".join(sections.get("Method", [])).strip()
    role.review = "\n".join(sections.get("Review", [])).strip() or None
    if not role.method and not role.extends:
        role.error = "no ## Method section, or it is empty"


def role_frontmatter(run, lines):
    """({key: value}, the lines after the frontmatter) of a role file; ValueError names a problem."""
    if not lines or lines[0].strip() != "---":
        raise ValueError("the file must start with a --- line that opens the frontmatter")
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        raise ValueError("the frontmatter has no closing --- line")
    fields = {}
    for number, line in enumerate(lines[1:end], 2):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        key, colon, raw = text.partition(":")  # the first colon only: a `fits` value holds more
        key = key.strip()
        if not colon:
            raise ValueError(f"line {number}: expected `key: value`")
        if key not in ROLE_KEYS:
            raise ValueError(f"line {number}: unknown key {key!r}; the keys are {', '.join(ROLE_KEYS)}")
        if key in fields:
            raise ValueError(f"line {number}: {key} is set twice")
        try:
            value = role_value(raw)
        except ValueError as exc:
            raise ValueError(f"line {number}: {key}: {exc}")
        if key == "skills":
            fields[key] = role_skills(value, number)
        elif value:
            fields[key] = value
    if fields.get("extends") and not ROLE_NAME.fullmatch(fields["extends"]):
        raise ValueError(f"extends: {fields['extends']!r} is not a role name")
    if not fields.get("fits") and not fields.get("extends"):
        raise ValueError("no `fits` line: say in one line which tasks the role is for")
    if tier := fields.get("tier"):
        try:
            if not resolve_model(run.config, tier)["model"]:
                raise ValueError(f"tier {tier!r} has no model; set [models] {tier} or name another tier")
        except ConfigError as exc:
            raise ValueError(f"tier: {exc}")
    if fields.get("verify_kind") and fields["verify_kind"] not in VERIFY_KINDS:
        raise ValueError(f"verify_kind must be one of {', '.join(VERIFY_KINDS)}, not {fields['verify_kind']!r}")
    return fields, lines[end + 1:]


def role_skills(value, number):
    """The skill names of a `skills:` value: empty, `[]`, or `[plugin:skill, ...]`."""
    if not value:
        return []
    if not value.startswith("["):
        raise ValueError(f"line {number}: skills must be a list in brackets, as [plugin:skill, ...], not {value!r}")
    names = [item.strip() for item in value[1:-1].split(",")] if value[1:-1].strip() else []
    for name in names:
        if not ROLE_SKILL.fullmatch(name):
            raise ValueError(f"line {number}: skills: {name!r} is not a skill name such as plugin:skill")
    return names


def role_items(text):
    """(the text before the first numbered item, [text of each item]) of a Method or Review section. An item runs from its
    `N. ` line to the next one, so its indented and blank lines go with it."""
    lead, items = [], []
    for line in (text or "").splitlines():
        match = ROLE_ITEM.match(line)
        if match:
            items.append([int(match[1]), [line[match.end():]]])
        elif items:
            items[-1][1].append(line)
        else:
            lead.append(line)
    return "\n".join(lead).strip(), ["\n".join(lines).rstrip() for _, lines in items]


def merge_section(parent, child):
    """The parent's section, then the child's, with the child's numbered items numbered on from the parent's."""
    lead, items = role_items(parent)
    child_lead, child_items = role_items(child)
    numbered = lambda texts, start: "\n".join(f"{i}. {t}" for i, t in enumerate(texts, start))  # noqa: E731
    parts = [lead, numbered(items, 1), child_lead, numbered(child_items, len(items) + 1)]
    return "\n\n".join(p for p in parts if p).strip() or None


def read_role(run, role, found):
    """Parse `role` and, when it extends a parent, merge the parent in. Any problem sets role.error."""
    if not ROLE_NAME.fullmatch(role.name):
        role.error = "the file name must be lowercase letters, digits and -"
        return
    parse_role(run, role)
    if role.error or not role.extends:
        return
    if role.source != "project":
        role.error = "extends: only a project role can extend another role"
        return
    name = role.extends
    parent = role.hidden if name == role.name else found.get(name)
    if parent is None or parent is role:
        role.error = f"extends: no role named {name!r} to extend; available roles: {role_list(found)}"
        return
    parent = Role(parent.name, parent.path, parent.source)
    parse_role(run, parent)
    if parent.error:
        role.error = f"extends: the parent role file {parent.path} is broken: {parent.error}"
        return
    if parent.extends:
        role.error = f"extends: the parent role {name} extends {parent.extends} itself; a role extends one level only"
        return
    role.method = merge_section(parent.method, role.method)
    role.review = merge_section(parent.review, role.review)
    for key in ROLE_INHERITED:
        if key not in role.keys:
            setattr(role, key, getattr(parent, key))
    role.parent = parent


def role_files(run):
    """{name: Role} for every role file, not yet parsed. A project file hides the plugin file of the same name. A file
    whose name is not lowercase letters, digits and `-` is kept under its name, with its error set."""
    found = {}
    for source, folder in (("plugin", os.path.join(PLUGIN_ROOT, "templates", "roles")),
                           ("project", os.path.join(run.root, ".claude", "agentic-team", "roles"))):
        for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*.md"))):
            name = os.path.basename(path)[:-3]
            found[name] = Role(name, path, source, overrides=name in found, hidden=found.get(name))
    return found


def role_list(found):
    return ", ".join(f"{name} ({found[name].source})" for name in sorted(found)) or "none"


def load_role(run, name, origin):
    """The parsed role `name`. Refused, with the problem and the roles there are, when no file has that name or its file is
    broken. `origin` says where the name came from, for the message."""
    found = role_files(run)
    role = found.get(name)
    if role is None:
        raise Refused(f"{origin}: no role named {name!r}; available roles: {role_list(found)}")
    read_role(run, role, found)
    if role.error:
        raise Refused(f"{origin}: role file {role.path}: {role.error}; available roles: {role_list(found)}")
    return role


def role_size_warning(run, task, role, attempt=None):
    """One `warn` event when the role is longer than ROLE_WORDS_MAX words."""
    if role and role.words > ROLE_WORDS_MAX:
        run.emit("warn", task["id"], attempt, None,
                 f"role {role.name} ({role.shown_path}) is {role.words} words; over {ROLE_WORDS_MAX} words a worker follows it less "
                 "closely; shorten Method and Review")


def choose(run, task, tier=None, strict=True, kind_strict=None):
    """The role, tier and verify kind of a task, from its meta, its role and the config.

    Role: the task's `role` meta, else [roles] default, else none. A role that has no file, or a broken one, is refused when
    `strict`; otherwise it is one `warn` event and no role.
    Tier: `tier` (--tier), else the `tier` meta, else the role's tier, else implementation.
    Verify kind: the `verify_kind` meta, else the role's, else [verify] kind. A bad meta value is refused when `kind_strict`
    (default: `strict`), else it is passed over."""
    meta = task.get("meta") or {}
    tid = task["id"]
    kind_strict = strict if kind_strict is None else kind_strict
    named, origin = str(meta.get("role") or "").strip(), f"#{tid} role meta"
    if not named:
        named, origin = str(run.config["roles"]["default"]).strip(), "[roles] default"
    role = None
    if named:
        try:
            role = load_role(run, named, origin)
        except Refused as exc:
            if strict:
                raise
            if str(exc) not in run.warned:  # one line for the command, however many readers ask
                run.warned.add(str(exc))
                run.emit("warn", tid, None, None, f"{exc}; read as no role")
    if tier:
        chosen_tier, tier_from = tier, "--tier"
    elif meta.get("tier"):
        chosen_tier, tier_from = str(meta["tier"]), "meta"
    elif role and role.tier:
        chosen_tier, tier_from = role.tier, f"role {role.name}"
    else:
        chosen_tier, tier_from = "implementation", "default"
    value = meta.get("verify_kind")
    if value in (None, "") or (str(value) not in VERIFY_KINDS and not kind_strict):
        value = None
    elif str(value) not in VERIFY_KINDS:
        raise Refused(f'#{tid} verify_kind must be "code", "schema" or "design-doc", not {value}')
    if value:
        kind, kind_from = str(value), "meta"
    elif role and role.verify_kind:
        kind, kind_from = role.verify_kind, f"role {role.name}"
    else:
        kind, kind_from = run.config["verify"]["kind"], "config"
    return lrules.Choice(role, chosen_tier, tier_from, kind, kind_from)


def verify_role(run, task):
    """The role whose Review the verifier gets: the one the attempt was launched with, read from its file now, else the
    one the task names now. Refused when that role has no file or a broken one: the operator fixes the file."""
    stored = stored_choice(task)
    if stored is None:
        return choose(run, task).role
    name = stored.get("role")
    return load_role(run, name, f"#{task['id']} attempt {stored.get('attempt')} role") if name else None


def cmd_roles(run, args):
    """List every role file with its source and defaults. Read only. Exits 1 when a file is broken."""
    found, rows, broken = role_files(run), [], 0
    for name in sorted(found):
        role = found[name]
        read_role(run, role, found)
        broken += bool(role.error)
        rows.append({"name": name, "source": role.where, "path": role.path, "fits": role.fits, "tier": role.tier,
                     "verify_kind": role.verify_kind, "skills": role.skills, "words": None if role.error else role.words,
                     "error": role.error})
        if role.error:
            run.emit("role-broken", None, None, None, f"{name} ({role.where}): {role.path}: {role.error}")
        else:
            run.emit("role", None, None, None,
                     f"{name} ({role.where}); fits: {role.fits}; tier {role.tier or '-'}; verify kind {role.verify_kind or '-'}; "
                     f"skills {', '.join(role.skills) or '-'}")
    if run.json:
        run.payload = rows
    if broken:
        raise Refused(f"{broken} role file{'s' * (broken != 1)} broken; fix {'them' if broken != 1 else 'it'} before a launch", 1)


def role_status(run):
    """{name: the problem of the role file, or None} for every role: what the workflow checks need to know about roles."""
    found = role_files(run)
    for role in found.values():
        read_role(run, role, found)
    return {name: role.error for name, role in found.items()}


def load_workflows(run):
    return wfl.load(PLUGIN_ROOT, run.root, role_status(run))


def workflow_problems(run):
    """Every problem of the stage library and the workflow files, for `config.py check`."""
    return load_workflows(run).problems
