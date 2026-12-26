#!/usr/bin/env python3
"""Plant one fault at a time in a copy of a project, and see that its check command refuses it for the right reason.

    plant.py <project> [--only NAME] [--jobs N]

The project has the layout of assets/python (src/<package>/domain, scripts/check) or assets/typescript (src/domain,
`npm run check`). It must be a git repository whose check passes. The project itself is not changed: every fault goes into a
temporary copy of its tracked files. Exit code 0: every fault was refused for its own reason.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

LIMIT = 300  # seconds of wall time for one check


class Fault(NamedTuple):
    name: str
    files: dict[str, str]  # path -> text
    reason: str  # a pattern that the output of the check must hold


def lines(count: int, one: str) -> str:
    return "".join(one.format(i=i, j=i + 2) for i in range(count))


def python_faults(p: str) -> list[Fault]:
    src, unit = f"src/{p}", "tests/unit/test_planted.py"
    head = '"""Planted."""\n\n'
    start = "    subprocess.run([sys.executable, \"-c\", \"\"], check=True)\n"
    copied = "def planted_{n}(a: int, b: int) -> int:\n" + lines(10, "    v{i} = a * {j} + b - {i}\n") + "    return " + " + ".join(
        f"v{i}" for i in range(10)) + "\n"
    return [
        Fault("rule-imports-adapter", {f"{src}/adapters/planted.py": head + "LIMIT = 3\n",
                                       f"{src}/domain/planted.py": f"{head}from {p}.adapters.planted import LIMIT\n\nTWICE = LIMIT * 2\n"},
              rf"{p}\.domain is not allowed to import {p}\.adapters"),
        Fault("rule-imports-process-module", {f"{src}/domain/planted.py": head + "import subprocess\n\nPIPE = subprocess.PIPE\n"},
              rf"{p}\.domain is not allowed to import subprocess"),
        Fault("rule-opens-a-file", {f"{src}/domain/planted.py": f'{head}\ndef planted(name: str) -> str:\n    with open(name) as fh:\n        return fh.read()\n'},
              r"PTH123"),
        Fault("unit-test-starts-a-process", {unit: f"import subprocess\nimport sys\n\n\ndef test_planted() -> None:\n{start}"},
              r"a unit test must not use subprocess\.Popen"),
        Fault("unit-test-starts-a-process-through-an-adapter", {
            f"{src}/adapters/planted.py": f"{head}import subprocess\nimport sys\n\n\ndef go() -> None:\n{start}",
            unit: f"from {p}.adapters.planted import go\n\n\ndef test_planted() -> None:\n    go()\n"},
              r"a unit test must not use subprocess\.Popen"),
        Fault("unit-test-opens-a-connection", {
            unit: 'import socket\n\n\ndef test_planted() -> None:\n    socket.create_connection(("127.0.0.1", 9))\n'},
              r"a unit test must not use socket\.connect"),
        Fault("unit-test-opens-a-database", {unit: 'import sqlite3\n\n\ndef test_planted() -> None:\n    sqlite3.connect(":memory:")\n'},
              r"a unit test must not use sqlite3\.connect"),
        Fault("any", {f"{src}/planted.py": f"{head}from typing import Any\n\nCOUNT: Any = 3\n"}, r'Explicit "Any" is not allowed'),
        Fault("wrong-type", {f"{src}/planted.py": f'{head}COUNT: int = "x"\n'}, r"Incompatible types in assignment"),
        Fault("wrong-type-with-a-bare-ignore", {f"{src}/planted.py": f'{head}COUNT: int = "x"  # type: ignore\n'}, r"PGH003"),
        Fault("bare-noqa", {f"{src}/planted.py": f"{head}import os  # noqa\n"}, r"PGH004"),
        Fault("hidden-error", {f"{src}/planted.py": f"{head}\ndef planted(text: str) -> int:\n    try:\n        return int(text)\n"
                                                    "    except Exception:\n        return 0\n"}, r"BLE001"),
        Fault("copied-code", {f"{src}/planted_{n}.py": f"{head}\n{copied.replace('{n}', n)}" for n in ("one", "two")}, r"duplicate-code"),
        Fault("untested-branch", {
            f"{src}/domain/planted.py": f"{head}\ndef planted(a: int) -> int:\n    if a > 1:\n        return 2\n    return 3\n",
            unit: f"from {p}.domain.planted import planted\n\n\ndef test_planted() -> None:\n    assert planted(0) == 3\n"},
              r"Coverage failure|less than fail-under|Required test coverage of [\d.]+% not reached"),
        Fault("endless-unit-test", {unit: "def test_planted() -> None:\n    n = 0\n    while True:\n        n += 1\n"}, r"processor time|CPU"),
        Fault("unit-test-that-waits", {unit: "import threading\n\n\ndef test_planted() -> None:\n    threading.Event().wait()\n"}, r"^Timeout \("),
    ]


def typescript_faults() -> list[Fault]:
    unit = "tests/unit/planted.test.ts"
    test = 'import { test } from "vitest";\n'
    go = 'import { execFileSync } from "node:child_process";\n'
    use = 'import { planted } from "./domain/planted.ts";\n\nconsole.log(planted);\n'
    copied = "export function planted_{n}(a: number, b: number): number {\n" + lines(10, "\tconst v{i} = a * {j} + b - {i};\n").replace(
        "{", "{{").replace("}", "}}").replace("{{n}}", "{n}") + "\treturn [" + ", ".join(f"v{i}" for i in range(10)) + "].length;\n}\n"
    entry = "src/planted-entry.ts"
    return [
        Fault("rule-imports-adapter", {"src/adapters/planted.ts": "export const limit = 3;\n",
                                       "src/domain/planted.ts": 'import { limit } from "../adapters/planted.ts";\n\nexport const planted = limit * 2;\n',
                                       entry: use}, r"domain-imports-only-domain: src/domain/planted\.ts → src/adapters/planted\.ts"),
        Fault("rule-imports-process-module", {"src/domain/planted.ts": 'import { spawn } from "node:child_process";\n\nexport const planted = spawn;\n',
                                              entry: use}, r"domain-imports-only-domain: src/domain/planted\.ts → child_process"),
        Fault("rule-calls-the-network", {"src/domain/planted.ts": 'export const planted = () => fetch("http://127.0.0.1:9");\n', entry: use},
              r"noRestrictedGlobals"),
        Fault("unit-test-starts-a-process", {unit: f'{go}{test}\ntest("planted", () => {{\n\texecFileSync("true");\n}});\n'},
              r"unit-tests-start-nothing: tests/unit/planted\.test\.ts → child_process"),
        Fault("unit-test-starts-a-process-through-an-adapter", {
            "src/adapters/planted.ts": f'{go}\nexport const go = () => execFileSync("true");\n',
            unit: f'{test}import {{ go }} from "../../src/adapters/planted.ts";\n\ntest("planted", () => {{\n\tgo();\n}});\n'},
              r"unit-tests-start-nothing: tests/unit/planted\.test\.ts → child_process"),
        Fault("wrong-type", {entry: 'const count: number = "x";\nconsole.log(count);\n'}, r"error TS2322"),
        *(Fault(f"wrong-type-with-{word}", {entry: f'// @ts-{word}\nconst count: number = "x";\nconsole.log(count);\n'},
                rf"noTsIgnore|planted-entry\.ts:1:// @ts-{word}") for word in ("ignore", "expect-error", "nocheck")),
        Fault("any", {entry: "const count = (x: any) => x;\nconsole.log(count);\n"}, r"noExplicitAny"),
        Fault("promise-nobody-waits-for", {entry: "async function go(): Promise<void> {}\ngo();\n"}, r"noFloatingPromises"),
        Fault("copied-code", {**{f"src/planted-{n}.ts": copied.replace("{n}", n).replace("{{", "{").replace("}}", "}") for n in ("one", "two")},
                              entry: 'import { planted_one } from "./planted-one.ts";\nimport { planted_two } from "./planted-two.ts";\n\n'
                                     "console.log(planted_one(1, 2), planted_two(1, 2));\n"}, r"Clone found"),
        Fault("untested-branch", {
            "src/domain/planted.ts": "export function planted(a: number): number {\n\tif (a > 1) {\n\t\treturn 2;\n\t}\n\treturn 3;\n}\n",
            entry: use, unit: 'import { expect, test } from "vitest";\nimport { planted } from "../../src/domain/planted.ts";\n\n'
                              'test("planted", () => {\n\texpect(planted(0)).toBe(3);\n});\n'}, r"does not meet global threshold"),
        Fault("endless-unit-test", {unit: f'{test}\ntest("planted", () => {{\n\tfor (let n = 0; ; n++) {{\n\t\tif (n < 0) {{\n\t\t\tbreak;\n\t\t}}\n\t}}\n}});\n'},
              r"SIGXCPU|CPU"),
    ]


def copy_project(project: pathlib.Path, to: pathlib.Path) -> None:
    listed = subprocess.run(["git", "-c", "core.fsmonitor=false", "ls-files", "-z"], cwd=project, capture_output=True, text=True, check=True).stdout
    for name in filter(None, listed.split("\0")):
        (to / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(project / name, to / name)
    if (project / "node_modules").is_dir():
        shutil.copytree(project / "node_modules", to / "node_modules", symlinks=True)
    changes = [("scripts/check", r"ulimit -t \d+", "ulimit -t 5"), ("package.json", r"ulimit -t \d+", "ulimit -t 5"),  # an endless test ends soon
               ("pyproject.toml", r"faulthandler_timeout = \d+", "faulthandler_timeout = 5"),
               ("package.json", r"\A\{", '{\n\t"knip": {\n\t\t"entry": [\n\t\t\t"src/planted-entry.ts"\n\t\t]\n\t},')]  # planted code counts as used
    for name, old, new in changes:
        if (to / name).is_file():
            (to / name).write_text(re.sub(old, new, (to / name).read_text(encoding="utf-8")), encoding="utf-8")


def check(folder: pathlib.Path, command: list[str]) -> tuple[int | None, str]:
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"} | {"NO_COLOR": "1"}
    done = subprocess.Popen(command, cwd=folder, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        out = done.communicate(timeout=LIMIT)[0]
    except subprocess.TimeoutExpired:
        os.killpg(done.pid, signal.SIGKILL)  # its own group, started above
        return None, done.communicate()[0]
    return done.returncode, re.sub(r"\x1b(\[[0-9;]*[A-Za-z]|\]8;;[^\x1b\x07]*(\x1b\\|\x07))", "", out)


def try_fault(project: pathlib.Path, fault: Fault | None, command: list[str]) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="plant-") as temp:
        folder = pathlib.Path(temp) / project.name
        folder.mkdir()
        copy_project(project, folder)
        for name, text in (fault.files if fault else {}).items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text, encoding="utf-8")
        code, out = check(folder, command)
    if fault is None:
        return code == 0, "passes" if code == 0 else f"exit {code}\n{out[-3000:]}"
    if code is None:
        return False, f"NOT REFUSED: still running after {LIMIT} s"
    if code == 0:
        return False, "NOT REFUSED: the check passed"
    found = next((line.strip() for line in out.splitlines() if re.search(fault.reason, line)), None)
    return (True, f"refused, exit {code}: {found[:140]}") if found else (False, f"exit {code}, for ANOTHER REASON:\n{out[-1500:]}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project", type=pathlib.Path)
    parser.add_argument("--only", help="the name of one fault")
    parser.add_argument("--jobs", type=int, default=4, help="faults at a time (default 4)")
    args = parser.parse_args()
    project = args.project.resolve()
    packages = [d.parent.name for d in project.glob("src/*/domain") if d.is_dir()]
    if (project / "scripts/check").is_file() and len(packages) == 1:
        faults, command = python_faults(packages[0]), ["scripts/check"]
    elif (project / "package.json").is_file() and (project / "src/domain").is_dir():
        faults, command = typescript_faults(), ["npm", "run", "check"]
    else:
        print("this project has neither layout; plant the faults by hand (SKILL.md, step 3)", file=sys.stderr)
        return 2
    faults = [f for f in faults if args.only in (None, f.name)]
    began = time.monotonic()
    good, said = try_fault(project, None, command)
    print(f"no fault: {said}", flush=True)
    if not good:
        return 1
    with ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(lambda f: try_fault(project, f, command), faults))
    for fault, (good, said) in zip(faults, results):
        print(f"{'ok  ' if good else 'FAIL'} {fault.name}: {said}")
    bad = sum(not good for good, _ in results)
    print(f"{len(results) - bad} of {len(results)} faults refused for their own reason, {time.monotonic() - began:.0f} s")
    return 1 if bad or not results else 0


if __name__ == "__main__":
    sys.exit(main())
