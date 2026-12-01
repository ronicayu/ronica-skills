"""A decision handler for tests. argv[1] is a state folder; handler.json in it says what to answer, and each call is logged with the content of its files."""
import json
import os
import sys
import time
from pathlib import Path

state = Path(sys.argv[1])
raw = sys.argv[2:]
argv = [part for item in raw for part in (item.split("=", 1) if item.startswith("--") and "=" in item else [item])]  # `--k=v` reads as `--k v`
config = json.loads((state / "handler.json").read_text())
files = {}
for flag in ("--note-file", "--custom-file"):
    if flag in argv:
        path = Path(argv[argv.index(flag) + 1])
        files[flag] = {"text": path.read_text(), "mode": oct(path.stat().st_mode & 0o777), "path": str(path)}
with (state / "handler-calls.jsonl").open("a") as f:
    f.write(json.dumps({"argv": argv, "raw": raw, "files": files, "cwd": str(Path.cwd()), "env": {k: os.environ[k] for k in ("TASKGRAPH_CONFIG", "TASKGRAPH_DB") if k in os.environ}, "env_names": sorted(os.environ)}) + "\n")
time.sleep(config.get("sleep", 0))
if config.get("stdout") is not None:
    print(config["stdout"])
else:
    print(json.dumps(config.get("reply", {"state": "recorded", "delivery": "socket", "row": 1201, "needs_replan": False})))
if config.get("stderr"):
    print(config["stderr"], file=sys.stderr)
sys.exit(config.get("exit", 0))
