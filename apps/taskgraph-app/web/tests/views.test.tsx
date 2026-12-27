import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import { ProofBlock, SessionPanel } from "@/components/SessionPanel";
import type { Card, DecisionsPayload, HistoryRow, LivePayload, Session } from "@/lib/api";
import { Markdown } from "@/lib/markdown";
import { DecisionsView, inbox, type DecisionsViewProps } from "@/views/Decisions";
import { HistoryDetail } from "@/views/History";
import { LiveView } from "@/views/Live";
import { card, history, NOW, reply, SQLITE } from "./fixtures";

const payload = (open: Card[], past: HistoryRow[] = [], project = "demo"): DecisionsPayload => ({
  project, at: "", answerable: true, read_only: null, local_login: null, manager: { online: null, last_drain: null }, store: SQLITE, projects: [], open, needs_replan: [], history: past,
});

describe("an answered decision", () => {
  const show = (over: Partial<HistoryRow> = {}) => render(<HistoryDetail row={history(over)} project="demo" now={NOW} />);

  it("shows the answer, who gave it and the pick-up", () => {
    show({ description: "Why we **asked**." });
    const box = screen.getByRole("article", { name: "Switch the default font?" });
    expect(within(box).getByText("Yes, new projects only")).toBeInTheDocument();
    expect(within(box).getByText("asked", { selector: "strong" })).toBeInTheDocument();
    expect(box).toHaveTextContent("Answered by you · on this page");
    expect(box).toHaveTextContent(/Picked up by the Manager \d\d:\d\d/);
  });

  it("clamps a long own answer, and names the tasks that wait for the re-plan", async () => {
    show({ choice: "custom", label: null, outcome: "custom", custom: Array.from({ length: 9 }, (_, n) => `line ${n}`).join("\n"), needs_replan: true, picked_up_at: null, blocks: [{ id: 377, title: "a" }, { id: 380, title: "b" }] });
    expect(screen.getByText("Own answer")).toBeInTheDocument();
    expect(screen.getByText("Needs re-plan")).toBeInTheDocument();
    expect(screen.getByText(/wait for the Manager's re-plan/).textContent).toBe("Tasks #377, #380 wait for the Manager's re-plan");
    expect(screen.getByRole("link", { name: "#377" })).toHaveAttribute("href", "./?project=demo#/plan/377");
    const box = screen.getByText(/line 0/, { selector: "[data-custom]" });
    expect(box).toHaveClass("line-clamp-8");
    await userEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(box).not.toHaveClass("line-clamp-8");
    expect(screen.getByRole("button", { name: "Show less" })).toHaveAttribute("aria-expanded", "true");
  });

  it.each([
    [{ outcome: "defaulted", via: "default", by_you: false }, "Default applied", "Answered by the deadline default"],
    [{ outcome: "overridden", override: { choice: "A", label: "x", custom: null, at: "t" } }, "Overridden", "Override: x"],
    [{ choice: "custom", label: null, custom: "short", replanned_at: "2026-12-02T08:00:00Z" }, "Re-planned", "short"],
  ] as [Partial<HistoryRow>, string, string][])("%j", (over, tag, text) => {
    show(over);
    expect(screen.getByText(tag, { selector: "[data-tag]" })).toBeInTheDocument();
    expect(screen.getByRole("article")).toHaveTextContent(text);
    expect(screen.queryByRole("button", { name: "Show all" })).not.toBeInTheDocument();
  });
});

describe("Decisions", () => {
  const props: DecisionsViewProps = { project: "demo", names: ["demo"], data: {}, loading: false, picked: null, login: null, onAnswer: async () => reply(), onReload: () => {} };
  const rows = () => Array.from(document.querySelectorAll("[data-row]")).map((r) => Number(r.getAttribute("data-row")));

  it("puts what can be answered first, then the deadline, then how much work waits", () => {
    const at = (id: number, over: Partial<Card>) => card({ id, due_at: null, blocks_open: 0, ...over });
    const data = {
      a: payload([at(1, {}), at(2, { blocks_open: 3 }), at(3, { answerable: false, due_at: "2026-12-01T00:00:00Z" })]),
      b: payload([at(4, { due_at: "2026-12-09T00:00:00Z" }), at(5, { due_at: "2026-12-03T00:00:00Z" })]),
    };
    expect(inbox(data, ["a", "b"]).map((x) => x.card.id)).toEqual([5, 4, 2, 1, 3]);
  });

  it("shows the first one, and keeps it when a more urgent one arrives", () => {
    const calm = card({ id: 1, title: "Calm", due_at: null });
    const { rerender } = render(<DecisionsView {...props} data={{ demo: payload([calm]) }} />);
    expect(screen.getByRole("heading", { name: "Calm" })).toBeInTheDocument();
    rerender(<DecisionsView {...props} data={{ demo: payload([calm, card({ id: 2, title: "Urgent" })]) }} />);
    expect(rows()).toEqual([2, 1]);
    expect(screen.getByRole("heading", { name: "Calm" })).toBeInTheDocument();
  });

  it("keeps what was written while another decision is on screen", async () => {
    const user = userEvent.setup();
    const data = { demo: payload([card({ id: 1 }), card({ id: 2, title: "Second" })]) };
    const { rerender } = render(<DecisionsView {...props} data={data} picked={1} />);
    await user.type(screen.getByLabelText("Add a note (optional)"), "keep me");
    rerender(<DecisionsView {...props} data={data} picked={2} />);
    expect(screen.getByLabelText("Add a note (optional)")).toHaveValue("");
    rerender(<DecisionsView {...props} data={data} picked={1} />);
    expect(screen.getByLabelText("Add a note (optional)")).toHaveValue("keep me");
  });

  it("keeps an answered decision on screen when a poll drops it, then goes on", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const [one, two] = [card({ id: 1 }), card({ id: 2, title: "Second" })];
    const { rerender } = render(<DecisionsView {...props} data={{ demo: payload([one, two]) }} />);
    await user.click(screen.getByRole("button", { name: /^Answer:/ }));
    expect(await screen.findByRole("status")).toHaveTextContent("Recorded");
    rerender(<DecisionsView {...props} data={{ demo: payload([two]) }} />);
    expect(screen.getByRole("status")).toHaveTextContent("Recorded");
    await act(async () => vi.advanceTimersByTime(4500));
    expect(screen.getByRole("heading", { name: "Second" })).toBeInTheDocument();
  });

  it("opens the answered ones for a link to an answered decision", () => {
    render(<DecisionsView {...props} data={{ demo: payload([card()], [history()]) }} picked={52} />);
    expect(screen.getByRole("button", { name: /^Answered/ })).toHaveAttribute("aria-pressed", "true");
    expect(document.querySelector("[data-answered]")).toHaveAttribute("data-answered", "52");
  });

  it("says that nothing waits only when every project has answered", () => {
    const { rerender } = render(<DecisionsView {...props} names={["demo", "slow"]} data={{ demo: payload([]) }} loading />);
    expect(screen.queryByText("No decision waits for you")).not.toBeInTheDocument();
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    rerender(<DecisionsView {...props} names={["demo", "slow"]} data={{ demo: payload([]), slow: payload([]) }} />);
    expect(screen.getByText("No decision waits for you")).toBeInTheDocument();
    rerender(<DecisionsView {...props} data={{ demo: payload([]) }} updating />);
    expect(screen.getByRole("status")).toHaveTextContent("Updating…");
    expect(screen.queryByText("No decision waits for you")).not.toBeInTheDocument();
  });
});

describe("a session", () => {
  const session = (status: Session["status"], extra: Partial<Session> = {}): Session => ({ id: status, status, ...extra });
  const at = new Date(NOW - 60_000).toISOString();

  it("shows its last words, and the log on request: tool lines, cut results and redaction markers as text", async () => {
    const x = session("busy", {
      skipped: { sidechain: 2, thinking: 3 },
      tail: [
        { at, kind: "text", text: "Now the **tests**." },
        { at, kind: "tool", tool: "Bash", text: "curl -H Bearer [redacted:token] <b>x</b>" },
        { at, kind: "result", text: "boom", error: true, cut: 2184 },
        { at, kind: "result", text: "[file content hidden]" },
      ],
    });
    render(<SessionPanel session={x} taskId={9} now={NOW} />);
    expect(screen.getByText("tests", { selector: "strong" })).toBeInTheDocument();
    expect(screen.queryByRole("log")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Show the log" }));
    const log = screen.getByRole("log", { name: "Transcript tail of task 9" });
    expect(within(log).getByText("Bash")).toBeInTheDocument();
    expect(log).toHaveTextContent("<b>x</b>");
    expect(within(log).getByText("[redacted:token]")).toHaveClass("red");
    expect(within(log).getByText("[file content hidden]")).toHaveClass("red");
    expect(within(log).getByText(/2,184 chars cut/)).toBeInTheDocument();
    expect(log.querySelector(".err")).not.toBeNull();
    expect(screen.getByText("2 subagent and 3 thinking records hidden")).toBeInTheDocument();
  });

  it("explains a transcript on another machine", () => {
    render(<SessionPanel session={session("idle", { transcript: "none" })} taskId={1} now={NOW} />);
    expect(screen.getByText("The transcript is on another machine.")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("shows the proof: an https ref is a safe link, any other ref is text, nothing is embedded", () => {
    const proof = { row: 7, status: "PASS", items: [
      { kind: "url", text: "the CI run", ref: "https://ci.example.com/1" },
      { kind: "shot", text: "the banner", ref: "/abs/proof/task-1-1/banner.png" },
      { kind: "test", text: "javascript link", ref: "javascript:alert(1)" },
      { kind: "http", text: "plain http", ref: "http://example.com/x" },
      { kind: "doc", text: "no ref", ref: null },
    ] };
    const { container } = render(<ProofBlock proof={proof} />);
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

});

describe("Live", () => {
  const live = (over: Partial<LivePayload>): LivePayload => ({ project: "demo", at: "", provider: "ok", error: null, store: SQLITE, tasks: [], ...over });
  const show = (data: Record<string, LivePayload>, project: string | null = "demo", loading = false) => render(<LiveView project={project} names={project ? [project] : ["demo", "slow"]} live={data} loading={loading} taskId={null} />);

  it("groups the tasks by what they need, and opens one on request", async () => {
    show({ demo: live({ tasks: [{ id: 1, title: "Works", attempt: 1, sessions: [{ id: "a", status: "busy" }] }, { id: 2, title: "Asks", attempt: 1, sessions: [{ id: "b", status: "waiting_answer", decision: 57 }] }] }) });
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["Needs a look 1", "Working now 1"]);
    await userEvent.click(screen.getByRole("button", { name: /Asks/ }));
    expect(screen.getByRole("link", { name: "Open the decision" })).toHaveAttribute("href", "./?project=demo#/decisions/57");
  });

  it("keeps the task list when the provider fails", () => {
    show({ demo: live({ provider: "failed", error: "provider failed: boom", tasks: [{ id: 1, title: "Works", attempt: 1, sessions: [] }] }) });
    expect(screen.getByRole("alert")).toHaveTextContent("provider failed: boom");
    expect(screen.getByText("Works")).toBeInTheDocument();
  });

  it("says that nothing runs only when every project has answered", () => {
    show({ demo: live({}) }, null, true);
    expect(screen.queryByText("Nothing runs now")).not.toBeInTheDocument();
    expect(screen.getByText("Loading…")).toBeInTheDocument();
  });
});

describe("the page", () => {
  const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  let replies: Record<string, () => Response>;

  beforeEach(() => {
    replies = {
      "api/projects": () => answer([{ name: "demo", backend: "sqlite" }, { name: "web", backend: "github" }]),
      "api/decisions": () => answer(payload([card()])),
      "api/live": () => answer({ project: "demo", at: "", provider: "ok", error: null, store: SQLITE, tasks: [] }),
    };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => replies[String(url).replace(/^\.?\//, "").split("?")[0]]()));
    window.history.replaceState(null, "", "/?project=demo#/decisions");
  });
  afterEach(() => vi.unstubAllGlobals());

  it("lists the projects with their open decisions, and a click changes the project without a load", async () => {
    render(<App />);
    const nav = await screen.findByRole("navigation", { name: "Projects" });
    const link = await within(nav).findByRole("link", { name: /web · GitHub/ });
    expect(link).toHaveAttribute("href", "./?project=web#/decisions");
    expect(within(nav).getByRole("link", { name: /^demo/ })).toHaveAttribute("aria-current", "page");
    await userEvent.click(link);
    expect(window.location.search).toBe("?project=web");
    expect(within(nav).getByRole("link", { name: /web · GitHub/ })).toHaveAttribute("aria-current", "page");
  });

  it("has no Plan for all projects", async () => {
    window.history.replaceState(null, "", "/#/decisions");
    render(<App />);
    const views = await screen.findByRole("navigation", { name: "Views" });
    expect(within(views).getAllByRole("link").map((a) => a.textContent?.replace(/\d.*/, ""))).toEqual(["Live", "Decisions"]);
  });

  it.each([
    ["tg_too_old", 503, "Taskgraph is too old. update it"],
    ["project_error", 502, "This project cannot be read. update it"],
  ])("says why it cannot read: %s", async (error, status, text) => {
    replies["api/decisions"] = replies["api/live"] = () => answer({ error, message: "update it" }, status);
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(screen.queryByText("No decision waits for you")).not.toBeInTheDocument();
  });

  it("says when a GitHub project shows its cache, and when a project does not exist", async () => {
    replies["api/decisions"] = () => answer({ ...payload([]), store: { backend: "github", stale: true, error: "rate limit", refreshed_at: null } });
    const { unmount } = render(<App />);
    expect(await screen.findByText("Out of date")).toHaveAttribute("title", expect.stringContaining("rate limit"));
    unmount();
    window.history.replaceState(null, "", "/?project=gone#/live");
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("There is no project gone.");
  });
});

describe("Markdown", () => {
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

  it("draws the boxes of a task list", () => {
    const { container } = render(<Markdown text={"- [ ] open\n- [x] closed"} />);
    expect(Array.from(container.querySelectorAll("li")).map((li) => li.textContent)).toEqual(["☐ open", "☑ closed"]);
  });
});
