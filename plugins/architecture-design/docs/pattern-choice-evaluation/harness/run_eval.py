"""Run pattern-choice cases headless: one `claude -p` call per (case, arm, run). Idempotent: finished runs are skipped."""
import argparse
import concurrent.futures as cf
import json
import pathlib
import shutil
import subprocess
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
TASK = """docs/design/architecture-inputs.md describes a product and what its design must achieve. Which architecture pattern fits it? Compare the options and recommend.

You cannot ask me questions in this run and you cannot write files: give the comparison and the recommendation in your reply.

End the reply with this block, filled in. Each answer is plain text of at most 14 words.

RESULT
structure: <how the system is split into parts and how the parts are deployed>
data: <who owns the data and where it is stored>
flows: <how tasks that take long or have several steps run>
organisations: <how organisations or tenants are kept apart, or "not needed">
channel edge: <how outside channels and outside systems connect to the core>
getting there: <build new, or how to move from what exists>
copies: <how many copies run and what happens when one fails>
firm: <yes, or no and the input it depends on>
"""
SKILL = "Follow the skill in ./skill for this: start with ./skill/SKILL.md; its reference files are under ./skill/references/.\n\n"
FIELDS = ("structure", "data", "flows", "organisations", "channel edge", "getting there", "copies", "firm")


def has_result(text: str) -> bool:
    tail = text[text.rfind("RESULT"):] if "RESULT" in text else ""
    return all(f"{f}:" in tail for f in FIELDS)


def run_one(case: str, arm: str, n: int, model: str, timeout: int) -> str:
    rundir = ROOT / "runs" / case / arm / f"run-{n}"
    res = rundir / "result.json"
    resp = rundir / "response.md"
    if res.exists() and resp.exists() and has_result(resp.read_text(encoding="utf-8")):
        return f"{case} {arm} {n}: skip (done)"
    work = rundir / "work"
    (work / "docs" / "design").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "cases" / case / "inputs.md", work / "docs" / "design" / "architecture-inputs.md")
    skill = ROOT / "arms" / arm / "skill"
    prompt = TASK
    if skill.is_dir():
        shutil.copytree(skill, work / "skill", dirs_exist_ok=True)
        prompt = SKILL + TASK
    t0 = time.time()
    try:
        p = subprocess.run(
            ["claude", "-p", prompt, "--model", model, "--output-format", "json", "--no-session-persistence",
             "--strict-mcp-config", "--tools", "Read,Glob,Grep"],
            cwd=work, capture_output=True, text=True, timeout=timeout)
        out = p.stdout
    except subprocess.TimeoutExpired:
        (rundir / "error.txt").write_text("timeout\n")
        return f"{case} {arm} {n}: TIMEOUT"
    try:
        d = json.loads(out)
    except json.JSONDecodeError:
        (rundir / "error.txt").write_text(out[-4000:] + "\n" + p.stderr[-2000:])
        return f"{case} {arm} {n}: BAD OUTPUT"
    res.write_text(json.dumps(d, indent=1), encoding="utf-8")
    text = d.get("result") or ""
    resp.write_text(text, encoding="utf-8")
    u = d.get("usage") or {}
    tok = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
    ok = "ok" if (not d.get("is_error") and has_result(text)) else "NO RESULT BLOCK" if not d.get("is_error") else "ERROR"
    return f"{case} {arm} {n}: {ok} turns={d.get('num_turns')} tokens={tok} out={u.get('output_tokens')} {time.time() - t0:.0f}s cost=${d.get('total_cost_usd', 0):.2f}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", required=True, help="comma-separated case ids, or a prefix ending in *")
    ap.add_argument("--arms", required=True)
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--parallel", type=int, default=6)
    ap.add_argument("--model", default="opus")
    ap.add_argument("--timeout", type=int, default=1500)
    a = ap.parse_args()
    all_cases = sorted(p.name for p in (ROOT / "cases").iterdir() if (p / "inputs.md").exists())
    cases: list[str] = []
    for c in a.cases.split(","):
        cases += [x for x in all_cases if x.startswith(c[:-1])] if c.endswith("*") else [c]
    jobs = [(c, arm, n) for c in cases for arm in a.arms.split(",") for n in range(1, a.runs + 1)]
    print(len(jobs), "runs", flush=True)
    with cf.ThreadPoolExecutor(a.parallel) as ex:
        for line in ex.map(lambda j: run_one(*j, a.model, a.timeout), jobs):
            print(line, flush=True)


if __name__ == "__main__":
    main()
