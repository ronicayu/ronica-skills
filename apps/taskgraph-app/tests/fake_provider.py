"""A session provider for tests. argv[1] is a state folder; provider.json in it says what to do, and each call is logged."""
import json
import os
import sys
import time
from pathlib import Path

state = Path(sys.argv[1])
config = json.loads((state / "provider.json").read_text())
request = json.loads(sys.stdin.read())
started = time.time()
time.sleep(config.get("sleep", 0))
while (state / "hold").exists():
    time.sleep(0.01)
with (state / "provider-calls.jsonl").open("a") as f:
    f.write(json.dumps({"request": request, "start": started, "end": time.time(), "cwd": str(Path.cwd()), "env": sorted(os.environ)}) + "\n")
mode = config.get("mode", "ok")
if mode == "exit1":
    print("boom: the provider broke\nsecond line", file=sys.stderr)
    sys.exit(1)
if mode == "refuse":
    print("refused: no such task", file=sys.stderr)
    sys.exit(2)
if mode == "badjson":
    print("not json")
    sys.exit(0)
tasks = {str(t): config.get("sessions", {}).get(str(t), {"sessions": []}) for t in request["tasks"]}
print(json.dumps({"version": 1, "at": "2026-12-02T08:11:04Z", "tasks": tasks, **({"manager": config["manager"]} if "manager" in config else {})}))
