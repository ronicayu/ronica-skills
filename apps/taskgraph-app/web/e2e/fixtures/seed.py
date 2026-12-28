"""Seeds one temporary Taskgraph project with the decisions and sessions of the UI mockup.

usage: seed.py <folder> [--no-gate] [--no-handler] [--no-provider]
--no-provider writes no registration at all; --no-handler writes one without a decide command.
Writes <folder>/tg.db, handler.json, provider.json and <folder>/home/.taskgraph/ (providers, gate-proof).
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ENV = {**os.environ, "TASKGRAPH_CONFIG": ""}
folder = Path(sys.argv[1])
flags = set(sys.argv[2:])
TG = Path(__file__).resolve().parents[5] / "plugins" / "taskgraph" / "skills" / "taskgraph" / "scripts" / "tg.py"
PROJECT = "vmt"
db = folder / "tg.db"


def tg(*cmd):
    done = subprocess.run([sys.executable, str(TG), "--db", str(db), "--project", PROJECT, "--json", *cmd], capture_output=True, text=True, env=ENV)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout) if done.stdout.strip() else None


def other_project():
    done = subprocess.run([sys.executable, str(TG), "--db", str(db), "--project", "web-docs", "--json", "add", "Write the install guide"], capture_output=True, text=True, env=ENV)
    assert done.returncode == 0, done.stderr


def stamp(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%SZ")


def task(title, *deps, start=False):
    made = tg("add", title, *[a for d in deps for a in ("--depends", str(d))])["id"]
    if start:
        tg("start", str(made))
    return made


def decision(title, options, *, due=None, blocks=(), notes=None, **meta):
    meta = {"decider": "operator", "options": options, **meta, **({"due_at": due} if due else {})}
    made = tg("add", title, "--type", "decision", *(["--notes", notes] if notes else []), "--meta", *[f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in meta.items()])["id"]
    for t in blocks:
        tg("dep", "add", str(t), str(made))
    return made


def row(task_id, status, choice, via, by="operator", label="", text=None, at=None):
    body = f"Choice: {choice}\nVia: {via}\nAt: {at or stamp()}\n"
    if choice == "custom":
        body += "Custom:\n" + "\n".join("    " + line for line in text.splitlines())
    else:
        body += f"Label: {label}\n"
    tg("result", "add", str(task_id), "--kind", "decision", "--status", status, "--by", by, "--body", body, "--summary", f"{choice}: {label or 'custom'}")


t412 = task("字幕编辑器 v2", start=True)
t418 = task("导出 SRT 时间轴修正")
t420 = task("v2.3 发布", t418)
t430 = task("渲染队列重构", start=True)
t433 = task("队列监控面板", t430)
t441 = task("付费墙改版", start=True)
t442 = task("定价页同步", t441)
t450 = task("清理导出模块")
t377 = task("缩略图队列监控")
t380 = task("缩略图按需生成")
t460 = task("导出模块的配额提示")
tg("start", str(t460))
tg("done", str(t460))

d57 = decision(
    "发布 v2.3 前，要不要先迁移旧的字幕数据？",
    [
        {"key": "A", "label": "先迁移，再发布", "detail": "发布推迟约 1 天。迁移脚本已写好，需要在 staging 跑一遍全量数据。"},
        {"key": "B", "label": "先发布，迁移下周做", "detail": "按时发布。新编辑器打开旧字幕时走兼容分支，下周再迁移。"},
        {"key": "C", "label": "不迁移，旧数据只读", "detail": "旧项目里的字幕不能再编辑，只能导出。"},
    ],
    due=stamp(minutes=-40), blocks=[t412, t418, t420],
    recommended="A", default="B", long_term="A，因为旧格式会让之后每个字幕功能都多一条兼容分支；现在多花 1 天。",
    asked_by={"session": "manager", "task": t412, "ask": 91},
    context="> 新编辑器读取旧字幕时，有 3,214 条记录的时间码是帧数而不是毫秒。SCOPE 里没有迁移脚本，所以我先停下来问。\n\nManager 的判断：兼容层大约 120 行，以后每个读取字幕的地方都要经过它。\n\n- 迁移脚本 `#405` 已经合并\n- 只差在 staging 上跑一次",
    evidence=[{"label": "src/subtitles/legacy_reader.ts:88", "ref": "src/subtitles/legacy_reader.ts:88"}, {"label": "Report of attempt 2 (result #1187)", "ref": "https://example.com/result/1187"}],
)
d61 = decision(
    "渲染队列的并发上限：保持 2，还是升到 4？",
    [
        {"key": "A", "label": "保持 2", "detail": "不动配置。长视频队列平均等待 11 分钟。"},
        {"key": "B", "label": "按显存动态调整（2–4）", "detail": "每个任务启动前读空闲显存。多一个 30 行的调度函数和一组测试。"},
        {"key": "C", "label": "固定升到 4", "detail": "压测里 4K 素材有 2 次显存溢出。"},
    ],
    due=stamp(hours=5), blocks=[t430, t433],
    recommended="B", default="A", long_term="B，因为显卡和素材都会变，固定数字迟早要改；现在多半天工作量。",
    asked_by={"session": "manager", "task": t430, "ask": 88},
    context="压测：20 个 1080p 任务，并发 2 用时 38 分钟，并发 4 用时 21 分钟。",
)
d63 = decision(
    "付费墙文案：沿用旧版，还是换成 A/B 测试胜出的新版？",
    [
        {"key": "A", "label": "换成新版", "detail": "转化率 +1.8%（两周，p = 0.03）。需要更新 4 种语言的翻译。"},
        {"key": "B", "label": "沿用旧版", "detail": "不改文案，只做布局改动。"},
    ],
    due=stamp(days=2), blocks=[t441, t442],
    recommended="A", default="B", long_term="A，因为数据已经支持新版；翻译成本只付一次。",
    asked_by={"session": "verify-441-1", "task": t441},
    notes="\n\n".join(f"第 {n} 段：A/B 测试跑了两周，新版文案在 {n} 个地区的转化率都更高，只有一个地区持平。" for n in range(1, 9)),
)
d64 = decision(
    "删除已废弃的 v1 导出 API 吗？",
    [
        {"key": "A", "label": "删除", "detail": "过去 90 天没有调用。删除后少维护 1,900 行代码。不可撤回。"},
        {"key": "B", "label": "保留，再观察一个季度", "detail": "不改代码。"},
    ],
    blocks=[t450], recommended="A", default="hold", long_term="A，因为没有用户还在调用；删除是不可撤回的，所以等你确认。",
    notes="过去 90 天没有任何调用。\n\n删除是**不可撤回**的。",
)

h48 = decision("素材库的缩略图要不要改成按需生成？", [{"key": "A", "label": "按需生成"}, {"key": "B", "label": "保持预生成"}], blocks=[t377, t380], default="hold")
row(h48, "DECIDED", "custom", "page", text="两个方案都先不做。先查清楚为什么缩略图队列在周末会积压到 2 万张，原因找到后再决定。这周只加监控。", at=stamp(hours=-30))
tg("edit", str(h48), "--meta", "needs_replan=true")
tg("start", str(h48))
h52 = decision("字幕默认字体换成思源黑体吗？", [{"key": "A", "label": "换"}, {"key": "B", "label": "换，但只用于新项目"}], notes="Decided #7: B: 换，但只用于新项目\n\n---\n新字体覆盖更多字符，但旧项目会变样。")
row(h52, "DECIDED", "B", "page", label="换，但只用于新项目", at=stamp(hours=-12))
tg("done", str(h52))

home = folder / "home" / ".taskgraph"
(home / "providers").mkdir(parents=True)
here = Path(__file__).resolve().parent
if "--no-provider" not in flags:
    registration = {
        "version": 1, "project": PROJECT, "cwd": str(folder), "written_by": "e2e",
        "sessions": [sys.executable, str(here / "fake_provider.py")],
        "settings": [str(here.parents[4] / "plugins" / "rkit" / "scripts" / "config"), "show", "--details"],
        "change_settings": [str(here.parents[4] / "plugins" / "rkit" / "scripts" / "config"), "set"],
        **({} if "--no-handler" in flags else {"decide": [sys.executable, str(here / "fake_handler.py")]}),
    }
    (home / "providers" / f"{PROJECT}.json").write_text(json.dumps(registration))
(folder / ".agentic-team.toml").write_text('[taskgraph]\nproject = "vmt"\n[constraints]\nforbidden = ["Do not force push."]\n[models]\nimplementation = { model = "sonnet", effort = "high" }\n')
(folder / ".agentic-team.local.toml").write_text("[sessions]\nmax_parallel = 4\n")
if "--no-gate" not in flags:
    (home / "gate-proof").write_text("e2e-proof-0123456789\n")
    (home / "gate-proof").chmod(0o600)  # the app refuses a proof that others can read
(folder / "handler.json").write_text(json.dumps({"project": PROJECT, "race": {str(d63): {"choice": "A", "via": "manager"}}, "delivery": "socket"}))


def session(sid, status, task_id, *, role="worker", attempt=1, model="sonnet", started=-90, tail=(), **extra):
    return {
        "id": sid, "role": role, "attempt": attempt, "name": f"task-{task_id}", "status": status, "model": model,
        "started_at": stamp(minutes=started), "last_write": stamp(seconds=-4), "transcript": "local", "tail": list(tail), "skipped": {"sidechain": 2, "thinking": 3}, **extra,
    }


def proof(*items, status="PASS", row=812):
    return {"row": row, "status": status, "items": [{"kind": k, "text": text, "ref": ref} for k, text, ref in items]}


def item(kind, text, minutes, **extra):
    return {"at": stamp(minutes=minutes), "kind": kind, "text": text, **extra}


provider = {
    "manager": {"online": True, "last_drain": stamp(minutes=-2)},
    "tasks": {
        str(t412): {"sessions": [session("a1b2c3d4", "waiting_prompt", t412, attempt=2, waiting_for="Bash: pnpm --filter api db:reset --force", tail=[
            item("text", "旧字幕的时间码已经按迁移后的格式读取。接下来跑 API 测试。", -20),
            item("tool", "pnpm test --filter api", -20, tool="Bash"),
            item("result", "Test Files  12 passed (12)\n     Tests  48 passed (48)", -19, error=False, cut=0),
            item("tool", "apps/api/.env.test", -17, tool="Read"),
            item("result", "[file content hidden]", -17, error=False, cut=0),
            item("tool", "pnpm --filter api db:reset --force", -16, tool="Bash"),
        ])]},
        str(t460): {"sessions": [session("d4e5f6a1", "ended", t460, attempt=2, tail=[], proof=proof(
            ("test", "red at base, green at head", "tests/test_quota.py::test_over_limit_refused"),
            ("shot", "the banner shows Quota reached", "/abs/project/.agentic-team/proof/task-460-2/limit-banner.png"),
            ("url", "the CI run", "https://ci.example.com/runs/812"),
            ("doc", "no ref on this line", None),
        ))]},
        str(t430): {"sessions": [session("e5f6a7b8", "waiting_answer", t430, started=-200, ask=88, decision=d61, tail=[
            item("tool", "python3 scripts/loadtest.py --jobs 20 --concurrency 4", -170, tool="Bash"),
            item("result", "CUDA out of memory: tried to allocate 1.20 GiB (23.4 GiB in use)", -169, error=True, cut=2184),
            item("text", "Waiting for answer to ask #88.", -168),
        ])]},
        str(t441): {"sessions": [session("c9d0e1f2", "busy", t441, role="verifier", model="opus", started=-30, tail=[
            item("tool", '"paywall_copy" in src/', -3, tool="Grep"),
            item("result", "src/paywall/copy.ts:12, src/paywall/Paywall.tsx:40", -3, error=False, cut=0),
            item("tool", 'curl -H "Authorization: Bearer [redacted:token]" localhost:3000/api/plans', -2, tool="Bash"),
            item("text", "The layout matches the brief. The copy is the old version, as SCOPE says.", -1),
        ])]},
    },
}
(folder / "provider.json").write_text(json.dumps(provider))
other_project()
print(json.dumps({"project": PROJECT, "decisions": {"d57": d57, "d61": d61, "d63": d63, "d64": d64, "h48": h48, "h52": h52}, "tasks": {"t412": t412, "t430": t430, "t441": t441, "t460": t460, "t380": t380}}))
