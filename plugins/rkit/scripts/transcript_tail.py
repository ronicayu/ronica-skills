#!/usr/bin/env python3
"""The tail of a Claude Code transcript for `run.py session`: a backward reader, a filter that keeps what a person reads,
and the redaction that runs before any text leaves the provider.

The reader seeks to the end of the JSONL file and reads backwards in 64 KiB blocks, so its cost does not depend on the
size of the file. Stdlib only.
"""

import fnmatch
import glob
import json
import os
import re

BLOCK = 64 * 1024  # bytes read at a time
MAX_BYTES = 2 * 1024 * 1024  # bytes read in all; a line longer than this is left out
TEXT_CAP = 4000  # characters of an assistant or user text; a result is cut to the caller's max_chars
TOOL_CAP = 120  # characters of a tool line that has no better one-line form
KINDS = ("assistant", "user", "system")  # the record types that are read; every other type is ignored
HIDDEN_TEXT = "[file content hidden]"
HIDDEN_FILES = (".env", ".env.*", ".envrc", ".netrc", "*.pem", "*.key", "id_rsa*")  # the result of a Read of such a file is never shown
MIN_ENV_VALUE = 8  # characters; a shorter value of a .env file is not hidden: it would match ordinary words
ENV_SKIP = frozenset({"node_modules", ".git", "venv", ".venv", "env", "__pycache__", "dist", "build", ".tox", ".mypy_cache", ".cache"})
ENV_DEPTH, ENV_FOLDERS, ENV_VALUES, ENV_FILE_BYTES = 4, 400, 2000, 64 * 1024  # bounds of the walk for .env files
PRE_CUT = 4000  # characters of a tool input that are redacted; the shown line is shorter, so what is cut off never shows

TOKEN_RULES = (
    ("anthropic-key", re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}")),
    ("api-key", re.compile(r"sk-[A-Za-z0-9_-]{32,}")),
    ("github-token", re.compile(r"(?:gh[pos]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("slack-token", re.compile(r"(?:xox[abprs]-[A-Za-z0-9-]{10,}|xapp-[A-Za-z0-9-]{10,})")),
    ("stripe-key", re.compile(r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{10,}")),
    ("google-key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("npm-token", re.compile(r"\bnpm_[A-Za-z0-9]{36}")),
    ("gitlab-token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    ("aws-key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_-]{5,}\.eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}")),
    ("bearer", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")),
)
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)", re.S)
USERINFO = re.compile(r"(\b\w+://[^:/\s@]+:)[^@\s]+@")  # a password in the user part of a URL
AUTH_HEADER = re.compile(r"(?i)(\bAuthorization[\"']?\s*[:=]\s*[\"']?)(?:basic|token|digest)\s+[^\s\"',;]+")
NETRC = re.compile(r"(?im)(\blogin\s+\S+\s+password\s+)\S+|^(\s*password\s+)\S+[ \t]*$")
MYSQL_PASSWORD = re.compile(r"(\bmysql(?:dump|admin)?\b[^\n]*?\s-p)(?=\S)\S+")
SECRET_PAIR = re.compile(
    r"""(?ix)
    (?P<key>[\w.-]*(?:api[_-]?key|token|secret|passw(?:or)?d|credential)[\w.-]*["']?)
    (?P<sep>\s*[=:]\s*)
    (?P<value>"[^"\n]*"?|'[^'\n]*'?|[^\s,;"'})\]]+)""")
PLAIN_VALUE = re.compile(r"(?i)\d+(?:\.\d+)?|true|false|null|none")  # a count or a flag is not a secret


def one_line(text, cap):
    return " ".join(str(text).split())[:cap]


class Redactor:
    """Replaces what must not leave the provider (spec 5.3). `env_values` are the values of the project's .env files;
    `patterns` are the regular expressions of `[view] redact`."""

    def __init__(self, env_values=(), patterns=()):
        self.env = sorted({v for v in env_values if len(v) >= MIN_ENV_VALUE}, key=len, reverse=True)
        self.patterns = [re.compile(p) for p in patterns]

    @classmethod
    def for_project(cls, root, patterns=()):
        return cls(env_file_values(root), patterns)

    def text(self, text):
        text = PRIVATE_KEY.sub("[redacted:private-key]", text)
        text = USERINFO.sub(r"\1[redacted:userinfo]@", text)
        text = AUTH_HEADER.sub(r"\1[redacted:auth]", text)
        for kind, pattern in TOKEN_RULES:
            text = pattern.sub(f"[redacted:{kind}]", text)
        for value in self.env:
            text = text.replace(value, "[redacted:env]")
        for pattern in self.patterns:
            text = pattern.sub("[redacted:config]", text)
        text = NETRC.sub(lambda m: f"{m[1] or m[2]}[redacted:value]", text)
        text = MYSQL_PASSWORD.sub(r"\1[redacted:value]", text)
        return SECRET_PAIR.sub(self.pair, text)

    @staticmethod
    def pair(match):
        value = match["value"]
        bare = value.strip("\"'")
        if PLAIN_VALUE.fullmatch(bare) or bare.startswith("[redacted:"):
            return match[0]
        return f"{match['key']}{match['sep']}[redacted:value]"


def env_folders(root):
    """The folders to look in for .env files: the project root and the task worktrees under it, and each folder below them
    down to ENV_DEPTH levels, leaving out ENV_SKIP and the `.claude` folder (the worktrees are listed on their own). The
    walk stops at ENV_FOLDERS folders."""
    starts = [root] + sorted(glob.glob(os.path.join(glob.escape(root), ".claude", "worktrees", "*")))
    found = []
    for start in starts:
        for folder, names, _ in os.walk(start):
            depth = os.path.relpath(folder, start).count(os.sep) + (0 if folder == start else 1)
            names[:] = sorted(n for n in names if n not in ENV_SKIP and n != ".claude") if depth < ENV_DEPTH else []
            found.append(folder)
            if len(found) >= ENV_FOLDERS:
                return found
    return found


def env_file_values(root):
    """The values of the `.env*` files of the project, its subfolders and its task worktrees, read once per provider call.
    A bounded walk: at most ENV_FOLDERS folders, files of at most ENV_FILE_BYTES, ENV_VALUES values."""
    values = []
    for folder in env_folders(root):
        for path in sorted(glob.glob(os.path.join(glob.escape(folder), ".env*"))):
            try:
                if not os.path.isfile(path) or os.path.getsize(path) > ENV_FILE_BYTES:
                    continue
                with open(path, encoding="utf-8", errors="replace") as fh:
                    lines = fh.read().splitlines()
            except OSError:
                continue
            for line in lines:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                value = line.partition("=")[2].strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                values.append(value)
                if len(values) >= ENV_VALUES:
                    return values
    return values


def hidden_path(path):
    name = os.path.basename(str(path or ""))
    return any(fnmatch.fnmatch(name, pattern) for pattern in HIDDEN_FILES)


def hidden_command(command):
    """True when a shell command names a hidden file (`cat .env`, `grep x ~/.netrc`): its output may hold the file."""
    words = re.split(r"[\s<>|;&()]+", str(command or ""))
    return any(hidden_path(w.strip("\"'`")) for w in words if w)


class BackwardLines:
    """The non-empty lines of a file open in binary mode, newest first. It seeks to the end and reads backwards in BLOCK
    bytes, at most `budget` bytes in all, and reads no further than the caller iterates. The partial line at the start
    of the last block it read is dropped; `oversize` is then the bytes of it that were read, when the budget ended in
    the middle of a line (0 when it did not)."""

    def __init__(self, fh, size, budget=MAX_BYTES):
        self.fh, self.pos, self.budget, self.oversize = fh, size, budget, 0

    def __iter__(self):
        carry, spent = b"", 0
        while self.pos > 0:
            if spent >= self.budget:
                self.oversize = len(carry) if len(carry) >= BLOCK else 0  # a line that a block could not hold
                return
            step = min(BLOCK, self.pos, self.budget - spent)
            self.pos -= step
            self.fh.seek(self.pos)
            block = self.fh.read(step)
            spent += len(block)
            parts = (block + carry).split(b"\n")
            carry = parts[0]  # a whole line only when the block starts the file
            for line in reversed(parts[1:]):
                if line.strip():
                    yield line
        if carry.strip():
            yield carry


def read_tail(path, tail, max_chars, redactor, budget=MAX_BYTES, opener=open):
    """(items, skipped, last_write, model): the last `tail` display items of a transcript, oldest first; the counts of what
    the filter left out (`sidechain`, `thinking`); the file's modification time; and the model of the newest assistant
    record read, or None. `opener` opens the file in binary mode."""
    records, count, skipped = [], 0, {"sidechain": 0, "thinking": 0}
    with opener(path, "rb") as fh:
        lines = BackwardLines(fh, os.path.getsize(path), budget)
        for line in lines:
            if count >= tail:
                break
            try:
                record = json.loads(line.decode("utf-8", errors="replace"))
            except ValueError:
                continue
            if not isinstance(record, dict) or record.get("type") not in KINDS:
                continue
            if record.get("isSidechain") is True:
                skipped["sidechain"] += 1
                continue
            records.append(record)
            count += len(record_items(record, {}, max_chars, Redactor(), {"thinking": 0}))
    items, paths, model = [], {}, None
    for record in reversed(records):  # a tool result finds its call only in this order
        items += record_items(record, paths, max_chars, redactor, skipped)
        if record["type"] == "assistant" and isinstance(record.get("message"), dict):
            model = record["message"].get("model") or model
    items = items[-tail:] if tail > 0 else []
    if lines.oversize and len(items) < tail:
        items.insert(0, {"at": None, "kind": "system", "text": f"(a record of at least {lines.oversize / 1048576:.1f} MB left out)"})
    return items, {k: v for k, v in skipped.items() if v}, os.path.getmtime(path), model


def cut(text, cap):
    """(text cut to `cap` characters, the characters left out)."""
    return (text[:cap], len(text) - cap) if len(text) > cap else (text, 0)


def tool_line(name, data):
    """(the one line of a tool call, the characters of it to keep). The line is redacted whole before it is cut."""
    data = data if isinstance(data, dict) else {}
    if name == "Bash":
        lines = str(data.get("command") or "").splitlines()
        return (lines[0] if lines else ""), TEXT_CAP
    if name in ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit"):
        return str(data.get("file_path") or data.get("notebook_path") or ""), TEXT_CAP
    if name in ("Grep", "Glob"):
        return str(data.get("pattern") or ""), TEXT_CAP
    if name in ("Agent", "Task"):
        return str(data.get("description") or ""), TEXT_CAP
    return json.dumps(data, ensure_ascii=False)[:PRE_CUT], TOOL_CAP


def block_text(content):
    """The text of a message content: a string, or the text blocks of a list (other blocks are named in brackets)."""
    if isinstance(content, str):
        return content
    parts = []
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            parts.append(str(block.get("text") or ""))
        elif block.get("type") == "image":
            parts.append("[image]")
    return "\n".join(parts)


def record_items(record, paths, max_chars, redactor, skipped):
    at = record.get("timestamp")
    kind = record["type"]
    message = record.get("message") if isinstance(record.get("message"), dict) else {}
    content = message.get("content", record.get("content"))
    out = []

    def add(item, text, cap):
        text, left = cut(redactor.text(text), cap)
        item["text"] = text
        if left or item["kind"] == "result":
            item["cut"] = left
        out.append(item)

    if kind == "system":
        text = block_text(content) or str(record.get("subtype") or "")
        if text:
            add({"at": at, "kind": "system"}, text, TEXT_CAP)
        return out
    if isinstance(content, str):
        if content.strip() and kind in ("user", "assistant"):
            add({"at": at, "kind": "user" if kind == "user" else "text"}, content, TEXT_CAP)
        return out
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        what = block.get("type")
        if what in ("thinking", "redacted_thinking"):
            skipped["thinking"] += 1
        elif what == "text" and str(block.get("text") or "").strip():
            add({"at": at, "kind": "text" if kind == "assistant" else "user"}, str(block["text"]), TEXT_CAP)
        elif what == "tool_use":
            name = str(block.get("name") or "")
            data = block.get("input") if isinstance(block.get("input"), dict) else {}
            paths[block.get("id")] = (name, data.get("file_path"), data.get("command"))
            line, cap = tool_line(name, data)
            add({"at": at, "kind": "tool", "tool": name}, line, cap)
        elif what == "tool_result":
            name, path, command = paths.get(block.get("tool_use_id"), (None, None, None))
            hide = (name == "Read" and hidden_path(path)) or (name == "Bash" and hidden_command(command))
            text = HIDDEN_TEXT if hide else block_text(block.get("content"))
            add({"at": at, "kind": "result", "error": bool(block.get("is_error"))}, text, max(max_chars, len(text)) if hide else max_chars)
    return out
