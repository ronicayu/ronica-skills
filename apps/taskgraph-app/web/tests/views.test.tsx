import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { parseRoute } from "@/App";
import { SessionPanel } from "@/components/SessionPanel";
import { StatusBadge } from "@/components/StatusBadge";
import { ProjectSwitcher, TopBar } from "@/components/TopBar";
import { Tabs } from "@/components/ui/tabs";
import { ApiError, type LiveTask, type ProblemCode, type Session } from "@/lib/api";
import { Markdown } from "@/lib/markdown";
import { History } from "@/views/History";
import { DecisionsView, mergeSticky } from "@/views/Decisions";
import { LiveView, needAttention, sortTasks } from "@/views/Live";
import { card, history, NOW, SQLITE } from "./fixtures";

describe("History", () => {
  it("shows a listed answer with its label and pick-up", () => {
    render(<History rows={[history()]} now={NOW} />);
    const row = screen.getByText("Switch the default font?").closest(".hrow") as HTMLElement;
    expect(within(row).getByText("Yes, new projects only")).toBeInTheDocument();
    expect(row).toHaveTextContent("Answered by you · on this page");
    expect(row).toHaveTextContent(/Picked up by the Manager \d\d:\d\d/);
  });

  it("keeps the description of an answered decision collapsed until it is opened", async () => {
    const user = userEvent.setup();
    render(<History rows={[history({ description: "Why we **asked**." }), history({ id: 53, title: "No text" })]} now={NOW} />);
    expect(screen.queryByText("asked")).not.toBeInTheDocument();
    expect(document.querySelectorAll("[data-description-row]")).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Description" }));
    expect(screen.getByText("asked", { selector: "strong" })).toBeInTheDocument();
  });

  it("says in Decisions who a trusted local request answers as", () => {
    const data = { project: "demo", at: "", answerable: true, read_only: null, local_login: "me@example.com", manager: { online: null, last_drain: null }, store: SQLITE, projects: [], open: [], needs_replan: [], history: [] };
    const props = { project: "demo", manager: data.manager, workers: null, focusId: null, onAnswer: async () => { throw new Error("no"); }, onReload: () => {} };
    const { rerender } = render(<DecisionsView {...props} data={data} error={null} />);
    expect(screen.getByRole("note")).toHaveTextContent("Answering as me@example.com (trusted localhost)");
    rerender(<DecisionsView {...props} data={{ ...data, local_login: null }} error={null} />);
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("shows a custom answer with a re-plan tag, a clamp and Show all", async () => {
    const text = ["one", "two", "three", "four", "five"].join("\n");
    render(<History rows={[history({ choice: "custom", label: null, outcome: "custom", custom: text, needs_replan: true, picked_up_at: null, blocks: [{ id: 377, title: "a" }, { id: 380, title: "b" }] })]} now={NOW} />);
    expect(screen.getByText("Own answer")).toBeInTheDocument();
    expect(screen.getByText("Needs re-plan")).toBeInTheDocument();
    expect(screen.getByText(/wait for the Manager's re-plan/).textContent).toBe("◷ Tasks #377, #380 wait for the Manager's re-plan");
    expect(screen.getByRole("link", { name: "#377" })).toHaveAttribute("href", "#/live/377");
    expect(screen.getByRole("link", { name: "#380" })).toHaveAttribute("href", "#/live/380");
    const box = screen.getByText(/one/, { selector: "[data-custom]" });
    expect(box).toHaveClass("line-clamp-4");
    expect(box).toHaveTextContent("five");
    await userEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(box).not.toHaveClass("line-clamp-4");
    expect(screen.getByRole("button", { name: "Show less" })).toHaveAttribute("aria-expanded", "true");
  });

  it("short custom text has no Show all", () => {
    render(<History rows={[history({ choice: "custom", label: null, custom: "short" })]} now={NOW} />);
    expect(screen.queryByRole("button", { name: "Show all" })).not.toBeInTheDocument();
  });

  it("tags a defaulted, an overridden and a re-planned answer", () => {
    render(
      <History
        rows={[
          history({ id: 1, outcome: "defaulted", via: "default", by_you: false }),
          history({ id: 2, outcome: "overridden", override: { choice: "A", label: "x", custom: null, at: "t" } }),
          history({ id: 3, choice: "custom", label: null, custom: "c", replanned_at: "2026-12-02T08:00:00Z" }),
        ]}
        now={NOW}
      />,
    );
    expect(screen.getByText("Default applied")).toBeInTheDocument();
    expect(screen.getByText("Answered by the deadline default · ", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("Overridden")).toBeInTheDocument();
    expect(screen.getByText("Re-planned")).toBeInTheDocument();
  });

  it("says when there is no history", () => {
    render(<History rows={[]} now={NOW} />);
    expect(screen.getByText(/No decision was answered/)).toBeInTheDocument();
  });
});

describe("Live", () => {
  const session = (status: Session["status"], extra: Partial<Session> = {}): Session => ({ id: status, status, ...extra });
  const task = (id: number, ...sessions: Session[]): LiveTask => ({ id, title: `t${id}`, attempt: 1, sessions });

  it("sorts the sessions that need the owner first, then busy, then the rest", () => {
    const sorted = sortTasks([task(1, session("idle")), task(2, session("busy")), task(3, session("quiet")), task(4), task(5, session("waiting_prompt")), task(6, session("ended"), session("stuck"))]);
    expect(sorted.map((t) => t.id)).toEqual([3, 5, 6, 2, 1, 4]);
  });

  it("counts the sessions that need attention", () => {
    expect(needAttention({ project: "p", at: "", provider: "ok", error: null, store: SQLITE, tasks: [task(1, session("stuck"), session("busy")), task(2, session("quiet"))] })).toBe(2);
    expect(needAttention(null)).toBe(0);
  });

  it.each([
    ["ended", "Ended"],
    ["waiting_prompt", "Waiting: permission"],
    ["stuck", "Stuck"],
    ["busy", "Working"],
    ["idle", "Idle"],
    ["ghost", "No process"],
  ] as const)("badge for %s", (status, text) => {
    render(<StatusBadge session={session(status)} now={NOW} />);
    expect(screen.getByText(text)).toBeInTheDocument();
  });

  it("badge for a session asked: a link when a decision exists, and the quiet minutes", () => {
    render(<StatusBadge session={session("waiting_answer", { ask: 41, decision: 57 })} now={NOW} />);
    expect(screen.getByRole("link", { name: "Asked #41" })).toHaveAttribute("href", "#/decisions/57");
    render(<StatusBadge session={session("quiet", { last_write: new Date(NOW - 34 * 60_000).toISOString() })} now={NOW} />);
    expect(screen.getByText("Quiet 34 min")).toBeInTheDocument();
  });

  it("renders tool lines, cut results, redaction markers and the hidden counts as text", () => {
    const s = session("busy", {
      skipped: { sidechain: 2, thinking: 3 },
      tail: [
        { at: NOW_ISO(), kind: "tool", tool: "Bash", text: "curl -H Bearer [redacted:token] <b>x</b>" },
        { at: NOW_ISO(), kind: "result", text: "boom", error: true, cut: 2184 },
        { at: NOW_ISO(), kind: "result", text: "[file content hidden]" },
      ],
    });
    render(<SessionPanel session={s} taskId={9} now={NOW} defaultOpen />);
    const log = screen.getByRole("log", { name: "Transcript tail of task 9" });
    expect(within(log).getByText("Bash")).toBeInTheDocument();
    expect(log).toHaveTextContent("<b>x</b>");
    expect(log.querySelector("b + b, .t b b")).toBeNull();
    expect(within(log).getByText("[redacted:token]")).toHaveClass("red");
    expect(within(log).getByText("[file content hidden]")).toHaveClass("red");
    expect(within(log).getByText(/2,184 chars cut/)).toBeInTheDocument();
    expect(log.querySelector(".err")).not.toBeNull();
    expect(screen.getByText("2 subagent and 3 thinking records hidden")).toBeInTheDocument();
  });

  it("keeps the transcript closed until it is opened", async () => {
    render(<SessionPanel session={session("busy", { tail: [{ at: NOW_ISO(), kind: "text", text: "working" }] })} taskId={4} now={NOW} />);
    expect(screen.queryByRole("log", { name: "Transcript tail of task 4" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Transcript/ }));
    expect(screen.getByRole("log", { name: "Transcript tail of task 4" })).toBeInTheDocument();
  });

  it("shows the proof: an https ref is a safe link, any other ref is text, nothing is embedded", () => {
    const proof = { row: 7, status: "PASS", items: [
      { kind: "url", text: "the CI run", ref: "https://ci.example.com/1" },
      { kind: "shot", text: "the banner", ref: "/abs/proof/task-1-1/banner.png" },
      { kind: "test", text: "javascript link", ref: "javascript:alert(1)" },
      { kind: "http", text: "plain http", ref: "http://example.com/x" },
      { kind: "doc", text: "no ref", ref: null },
    ] };
    const { container } = render(<SessionPanel session={session("ended", { proof })} taskId={1} now={NOW} />);
    const block = screen.getByRole("region", { name: "Proof" });
    const links = within(block).getAllByRole("link");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "https://ci.example.com/1");
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0].getAttribute("rel")).toContain("noopener");
    expect(within(block).getByText("banner.png")).toHaveAttribute("title", "/abs/proof/task-1-1/banner.png");
    expect(within(block).getByText("javascript:alert(1)".split("/").pop()!)).toBeInTheDocument();
    expect(container.querySelector("img, video, iframe, embed, object")).toBeNull();
    expect(block).toHaveTextContent("PASS · row #7");
  });

  it("shows no proof block for a session without proof or when asked not to", () => {
    const proof = { row: 7, status: "PASS", items: [{ kind: "doc", text: "x", ref: null }] };
    const { rerender } = render(<SessionPanel session={session("ended")} taskId={1} now={NOW} />);
    expect(screen.queryByRole("region", { name: "Proof" })).toBeNull();
    rerender(<SessionPanel session={session("ended", { proof })} taskId={1} now={NOW} showProof={false} />);
    expect(screen.queryByRole("region", { name: "Proof" })).toBeNull();
  });

  it("explains a transcript on another machine", () => {
    render(<SessionPanel session={session("idle", { transcript: "none" })} taskId={1} now={NOW} defaultOpen />);
    expect(screen.getByText("Transcript is on another machine")).toBeInTheDocument();
  });
});

function NOW_ISO() {
  return new Date(NOW - 60_000).toISOString();
}

describe("Decisions when Taskgraph cannot be read", () => {
  const props = { project: "demo", manager: { online: null, last_drain: null }, workers: null, focusId: null, onAnswer: async () => { throw new Error("no"); }, onReload: () => {} };
  const fail = (code: ProblemCode, message: string) => new ApiError(code === "tg_too_old" ? 503 : 502, "api/decisions", { error: code, message });

  it("says that Taskgraph is too old and what to run", () => {
    render(<DecisionsView {...props} data={null} error={fail("tg_too_old", "taskgraph is older than 1.26.0. Run: claude plugin update taskgraph@ronica-skills")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Taskgraph is too old. taskgraph is older than 1.26.0. Run: claude plugin update taskgraph@ronica-skills");
  });

  it("says that a project cannot be read and why", () => {
    render(<DecisionsView {...props} data={null} error={fail("project_error", "not in .taskgraph.toml")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("This project cannot be read. not in .taskgraph.toml");
  });

  it("keeps the generic line for an error that carries no problem", () => {
    render(<DecisionsView {...props} data={null} error={new Error("network")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("The decisions did not load.");
  });
});

describe("Live when Taskgraph is too old", () => {
  it("shows the same banner", () => {
    render(<LiveView live={null} updatedAt={null} project="demo" onRetry={() => {}} error={new ApiError(503, "api/live", { error: "tg_too_old", message: "update taskgraph" })} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Taskgraph is too old. update taskgraph");
  });
});

describe("helpers", () => {
  it("parses the hash route", () => {
    expect(parseRoute("#/live")).toEqual({ view: "live", id: null });
    expect(parseRoute("#/decisions/57")).toEqual({ view: "decisions", id: 57 });
    expect(parseRoute("#/live/412")).toEqual({ view: "live", id: 412 });
    expect(parseRoute("#/plan")).toEqual({ view: "plan", id: null });
    expect(parseRoute("")).toEqual({ view: "decisions", id: null });
    expect(parseRoute("#/nonsense")).toEqual({ view: "decisions", id: null });
  });

  it("keeps a settled card at its place when a poll drops it", () => {
    const a = card({ id: 1 }), b = card({ id: 2 }), c = card({ id: 3 });
    const sticky = new Map([[2, b]]);
    expect(mergeSticky([1, 2, 3], [a, c], sticky).map((x) => x.id)).toEqual([1, 2, 3]);
    expect(mergeSticky([1, 2, 3], [a, b, c], new Map()).map((x) => x.id)).toEqual([1, 2, 3]);
    expect(mergeSticky([1, 2], [a], new Map()).map((x) => x.id)).toEqual([1]);
  });

  it("renders the Markdown subset without HTML", () => {
    const { container } = render(<Markdown text={"First **bold** and `code`.\n\n- one\n- two\n\n```\nlet x = <i>1</i>\n```\n\n> quoted\n\n[site](https://example.com) [bad](javascript:alert(1)) <img src=x onerror=alert(1)>"} />);
    expect(container.querySelectorAll("li")).toHaveLength(2);
    expect(container.querySelector("strong")).toHaveTextContent("bold");
    expect(container.querySelector("pre code")).toHaveTextContent("let x = <i>1</i>");
    expect(container.querySelector("blockquote")).toHaveTextContent("quoted");
    expect(container.querySelector("a")).toHaveAttribute("rel", "noopener noreferrer");
    expect(container.querySelectorAll("a")).toHaveLength(1);
    expect(container.querySelector("img")).toBeNull();
    expect(container).toHaveTextContent("[bad](javascript:alert(1)) <img");
  });

  it("does not link a protocol-relative address", () => {
    const { container } = render(<Markdown text={"[evil](//evil.example/x) [ok](/path) [rel](./a) [anchor](#top)"} />);
    expect(Array.from(container.querySelectorAll("a")).map((a) => a.getAttribute("href"))).toEqual(["/path", "./a", "#top"]);
    expect(container).toHaveTextContent("[evil](//evil.example/x)");
  });
});

describe("the project switcher", () => {
  const projects = [{ name: "demo", backend: "sqlite" as const }, { name: "honest-router", backend: "github" as const }];

  it("lists every project, marks the GitHub ones and opens the one that is chosen", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, hash: "#/live", assign });
    render(<ProjectSwitcher project="demo" projects={projects} />);
    const select = screen.getByRole("combobox", { name: "Project" });
    expect(select).toHaveValue("demo");
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["demo", "honest-router · GitHub"]);
    await userEvent.selectOptions(select, "honest-router");
    expect(assign).toHaveBeenCalledWith("?project=honest-router#/live");
    vi.unstubAllGlobals();
  });

  it("is only a name when there is one project, and says when GitHub could not be reached", () => {
    const bar = { project: "demo", decisions: 0, attention: 0, manager: { online: null, last_drain: null } };
    const bare = (extra: object) => (
      <Tabs value="decisions">
        <TopBar {...bar} {...extra} />
      </Tabs>
    );
    const { rerender } = render(bare({ projects: projects.slice(0, 1) }));
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(screen.queryByText("Out of date")).not.toBeInTheDocument();
    rerender(bare({ projects, store: { backend: "github", stale: true, error: "rate limit", refreshed_at: null } }));
    expect(screen.getByRole("combobox", { name: "Project" })).toBeInTheDocument();
    expect(screen.getByText("Out of date")).toHaveAttribute("title", expect.stringContaining("rate limit"));
  });
});
