import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DecisionCard, type DecisionCardProps } from "@/components/DecisionCard";
import { card, NOW, reply } from "./fixtures";

function setup(props: Partial<DecisionCardProps> = {}) {
  const onAnswer = vi.fn<DecisionCardProps["onAnswer"]>().mockResolvedValue(reply());
  const onLeave = vi.fn();
  const onSettled = vi.fn();
  const user = userEvent.setup();
  render(<DecisionCard card={card()} project="vmt" now={NOW} onAnswer={onAnswer} onLeave={onLeave} onSettled={onSettled} {...props} />);
  return { user, onAnswer, onLeave, onSettled };
}

const option = (name: RegExp) => screen.getByRole("radio", { name });

describe("choosing", () => {
  it("shows the question, what waits for it and what happens without an answer", () => {
    setup();
    expect(screen.getByRole("heading", { name: "Migrate the old subtitles first?" })).toBeInTheDocument();
    expect(screen.getByText("Overdue 40 min")).toBeInTheDocument();
    expect(screen.getByText("Recommended")).toBeInTheDocument();
    expect(screen.getByText("Default")).toBeInTheDocument();
    expect(document.querySelector("[data-why]")).toHaveTextContent("Why it is recommended. A, because the old format costs a branch in every feature.");
    expect(screen.getByText(/The deadline has passed: “Release now” applies/)).toBeInTheDocument();
    const waiting = document.querySelector("[data-waiting]") as HTMLElement;
    expect(within(waiting).getByRole("link", { name: /#412\s*Subtitle editor/ })).toHaveAttribute("href", "./?project=vmt#/plan/412");
    expect(waiting).toHaveTextContent("and 1 more");
    expect(screen.getAllByRole("radio")).toHaveLength(3);
  });

  it("starts with the recommended option, and the button names the answer that it sends", async () => {
    const { user } = setup();
    expect(option(/Migrate, then release/)).toBeChecked();
    expect(screen.getByRole("button", { name: "Answer: Migrate, then release" })).toBeEnabled();
    await user.click(option(/Release now/));
    expect(option(/Release now/)).toBeChecked();
    expect(screen.getByRole("button", { name: "Answer: Release now" })).toBeEnabled();
  });

  it("sends nothing without a choice when nothing is recommended", () => {
    setup({ card: card({ recommended: null }) });
    for (const radio of screen.getAllByRole("radio")) expect(radio).not.toBeChecked();
    expect(screen.getByRole("button", { name: "Send answer" })).toBeDisabled();
  });

  it("starts with the draft that was kept", () => {
    setup({ draft: { choice: "custom", note: "", custom: "half a thought" } });
    expect(screen.getByLabelText("Your answer")).toHaveValue("half a thought");
  });

  it("moves the choice with the arrow keys and selects with Space", async () => {
    const { user } = setup();
    option(/Migrate, then release/).focus();
    await user.keyboard("{ArrowDown}");
    expect(option(/Release now/)).toHaveFocus();
    await user.keyboard(" ");
    expect(option(/Release now/)).toBeChecked();
    await user.keyboard("{ArrowDown}");
    expect(option(/Something else/)).toHaveFocus();
  });

  it("shows the evidence: a link for an address, text for a path", () => {
    setup({ card: card({ evidence: [{ label: "reader.ts:88", ref: "src/reader.ts:88" }, { label: "The report", ref: "https://example.com/r" }] }) });
    const list = within(document.querySelector("[data-evidence]") as HTMLElement);
    expect(list.getByText("reader.ts:88")).toHaveAttribute("title", "src/reader.ts:88");
    expect(list.getAllByRole("link")).toHaveLength(1);
    expect(list.getByRole("link", { name: "The report" }).getAttribute("rel")).toContain("noopener");
  });

  it("shows the description under the title as safe Markdown, before the options", () => {
    setup({ card: card({ description: "**Why** we ask.\n\n<img src=x onerror=alert(1)> and `code`", lang: "zh-CN" }) });
    const box = document.querySelector("[data-description]") as HTMLElement;
    expect(box).toHaveAttribute("lang", "zh-CN");
    expect(within(box).getByText("Why", { selector: "strong" })).toBeInTheDocument();
    expect(box.querySelector("img")).toBeNull();
    expect(box.textContent).toContain("<img src=x onerror=alert(1)>");
    expect(box.compareDocumentPosition(screen.getByRole("radiogroup")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Show more" })).not.toBeInTheDocument();
  });

  it("shows the description of a read-only card as well", () => {
    setup({ card: card({ answerable: false, read_only: "legacy", description: "Why we ask." }) });
    expect(screen.getByText("Why we ask.")).toBeInTheDocument();
  });

  it("shows no description block without one", () => {
    setup({ card: card({ description: null }) });
    expect(document.querySelector("[data-description]")).toBeNull();
  });
});

describe("Other answer", () => {
  it("opens the field, moves focus into it and keeps send off until there is text", async () => {
    const { user } = setup();
    await user.click(option(/Something else/));
    const field = screen.getByLabelText(/Your answer/);
    expect(field).toHaveFocus();
    expect(field).toBeRequired();
    const send = screen.getByRole("button", { name: "Send answer" });
    expect(send).toBeDisabled();
    await user.type(field, "   ");
    expect(send).toBeDisabled();
    await user.type(field, "my own plan");
    expect(send).toBeEnabled();
  });

  it("shows a counter from 3,600 characters and disables send over 4,000", async () => {
    const { user } = setup();
    await user.click(option(/Something else/));
    const field = screen.getByLabelText(/Your answer/);
    const send = screen.getByRole("button", { name: "Send answer" });
    await user.click(field);
    await user.paste("x".repeat(3599));
    expect(screen.queryByText(/\/ 4,000/)).not.toBeInTheDocument();
    await user.paste("xx");
    expect(screen.getByText("3,601 / 4,000")).toBeInTheDocument();
    expect(send).toBeEnabled();
    await user.paste("x".repeat(400));
    expect(screen.getByText("4,001 / 4,000")).toHaveClass("text-destructive-text");
    expect(screen.getByText("Too long: 4,001 of 4,000 characters.")).toBeInTheDocument();
    expect(field).toBeInvalid();
    expect(send).toBeDisabled();
  });

  it("sends the trimmed text as a custom answer", async () => {
    const { user, onAnswer } = setup();
    await user.click(option(/Something else/));
    await user.type(screen.getByLabelText(/Your answer/), "  two plans, neither  ");
    await user.click(screen.getByRole("button", { name: "Send answer" }));
    expect(onAnswer).toHaveBeenCalledWith("vmt", 57, { choice: "custom", custom: "two plans, neither" });
  });

  it("a decision without options offers only the own answer", () => {
    setup({ card: card({ options: [], recommended: null, default: null }) });
    expect(screen.getAllByRole("radio")).toHaveLength(1);
    expect(screen.getByText(/no listed options/)).toBeInTheDocument();
  });
});

describe("sending", () => {
  it("sends the choice with a trimmed note and shows a spinner, then the result", async () => {
    let finish: (v: ReturnType<typeof reply>) => void = () => {};
    const { user } = setup({ onAnswer: vi.fn<DecisionCardProps["onAnswer"]>(() => new Promise((r) => (finish = r))) });
    await user.click(option(/Release now/));
    await user.type(screen.getByLabelText("Add a note (optional)"), "  next Wednesday ");
    await user.click(screen.getByRole("button", { name: "Answer: Release now" }));
    expect(screen.getByRole("button", { name: /Recording/ })).toBeDisabled();
    expect(option(/Release now/)).toBeDisabled();
    await act(async () => finish(reply()));
    expect(screen.getByText(/Recorded: Release now/)).toBeInTheDocument();
  });

  it("passes the note in the body", async () => {
    const { user, onAnswer } = setup();
    await user.click(option(/Release now/));
    await user.type(screen.getByLabelText("Add a note (optional)"), "  next Wednesday ");
    await user.click(screen.getByRole("button", { name: "Answer: Release now" }));
    expect(onAnswer).toHaveBeenCalledWith("vmt", 57, { choice: "B", note: "next Wednesday" });
  });

  it("recorded and delivered", async () => {
    const { user, onSettled } = setup();
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer: Release now" }));
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("Recorded: Release now");
    expect(result).toHaveTextContent("The Manager has it.");
    expect(result).toHaveTextContent("4 tasks can go on.");
    expect(onSettled).toHaveBeenCalled();
  });

  it("recorded, Manager offline", async () => {
    const { user } = setup({ onAnswer: vi.fn().mockResolvedValue(reply({ delivery: "queued" })) });
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer: Release now" }));
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("The Manager is offline and gets it when it looks next.");
  });

  it("a custom answer needs a re-plan", async () => {
    const { user } = setup({ onAnswer: vi.fn().mockResolvedValue(reply({ needs_replan: true })) });
    await user.click(option(/Something else/));
    await user.type(screen.getByLabelText(/Your answer/), "mine");
    await user.click(screen.getByRole("button", { name: "Send answer" }));
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("Recorded: “mine”");
    expect(result).toHaveTextContent("The tasks wait until the Manager has planned again.");
  });

  it("already decided: shows the winner and sends an override", async () => {
    const winner = { choice: "A", label: "Migrate, then release", custom: null, via: "manager" as const, at: "2026-12-02T09:18:00Z", row: 1199 };
    const onAnswer = vi.fn().mockResolvedValueOnce(reply({ http_status: 409, state: "already_decided", winner })).mockResolvedValueOnce(reply());
    const { user } = setup({ onAnswer });
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer: Release now" }));
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("Already decided by the Manager 2 min ago: Migrate, then release");
    expect(result).toHaveTextContent("Your answer was not recorded: Release now");
    await user.click(within(result).getByRole("button", { name: "Send mine as override" }));
    expect(onAnswer).toHaveBeenLastCalledWith("vmt", 57, { choice: "B", override: true });
    expect(await screen.findByText("Override sent: Release now")).toBeInTheDocument();
  });

  it("a custom answer that lost can be sent as an override too", async () => {
    const winner = { choice: "B", label: "Release now", custom: null, via: "page" as const, at: "2026-12-02T09:19:00Z", row: 3 };
    const onAnswer = vi.fn().mockResolvedValueOnce(reply({ http_status: 409, state: "already_decided", winner })).mockResolvedValueOnce(reply({ needs_replan: true }));
    const { user } = setup({ onAnswer });
    await user.click(option(/Something else/));
    await user.type(screen.getByLabelText(/Your answer/), "mine");
    await user.click(screen.getByRole("button", { name: "Send answer" }));
    expect(await screen.findByText(/Already decided by you on this page/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Send mine as override" }));
    expect(onAnswer).toHaveBeenLastCalledWith("vmt", 57, { choice: "custom", custom: "mine", override: true });
  });

  it("the default won", async () => {
    const winner = { choice: "B", label: "Release now", custom: null, via: "default" as const, at: "2026-12-02T09:00:00Z", row: 1199 };
    const { user } = setup({ onAnswer: vi.fn().mockResolvedValue(reply({ http_status: 409, state: "defaulted", winner })) });
    await user.click(option(/Migrate, then release/));
    await user.click(screen.getByRole("button", { name: "Answer: Migrate, then release" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/The default was applied at \d\d:\d\d: Release now/);
    expect(screen.getByRole("button", { name: "Send mine as override" })).toBeInTheDocument();
  });

  it("closed without an answer", async () => {
    const { user } = setup({ onAnswer: vi.fn().mockResolvedValue(reply({ http_status: 410, state: "closed", delivery: null })) });
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer: Release now" }));
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("Closed without an answer");
    expect(result).toHaveTextContent("Nothing was recorded.");
  });

  it.each([
    ["a failure", reply({ http_status: 502, state: "failed", delivery: null }), /Not recorded\. Try again\./],
    ["a refusal", reply({ http_status: 400, state: "refused", message: "Unknown choice.", delivery: null }), /Unknown choice\./],
    ["a stale token", reply({ http_status: 403, state: "refused", code: "csrf", message: "stale" }), /Press send again/],
    ["no network", reply({ http_status: 0, state: "failed", code: "network", message: "" }), /may be recorded/],
    ["an error page of a proxy", reply({ http_status: 502, state: "failed", code: "bad_reply", message: "" }), /may be recorded/],
  ])("%s keeps the choice selected so the owner can try again", async (_name, got, text) => {
    const onAnswer = vi.fn().mockResolvedValueOnce(got).mockResolvedValueOnce(reply());
    const { user } = setup({ onAnswer });
    await user.click(option(/Release now/));
    await user.type(screen.getByLabelText("Add a note (optional)"), "keep me");
    await user.click(screen.getByRole("button", { name: "Answer: Release now" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(option(/Release now/)).toBeChecked();
    expect(screen.getByLabelText("Add a note (optional)")).toHaveValue("keep me");
    await user.click(screen.getByRole("button", { name: "Answer: Release now" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Recorded: Release now");
  });

  it("leaves the list four seconds after a recorded answer", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user, onLeave } = setup();
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer: Release now" }));
    await screen.findByRole("status");
    await act(async () => vi.advanceTimersByTime(3900));
    expect(onLeave).not.toHaveBeenCalled();
    await act(async () => vi.advanceTimersByTime(600));
    expect(onLeave).toHaveBeenCalled();
  });

  it("a lost race stays until the owner acts", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const winner = { choice: "A", label: "x", custom: null, via: "manager" as const, at: "2026-12-02T09:18:00Z", row: 1 };
    const { user, onLeave } = setup({ onAnswer: vi.fn().mockResolvedValue(reply({ http_status: 409, state: "already_decided", winner })) });
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer: Release now" }));
    await screen.findByRole("status");
    await act(async () => vi.advanceTimersByTime(20_000));
    expect(onLeave).not.toHaveBeenCalled();
  });
});

describe("an approval", () => {
  it("offers its approve option and no own answer", () => {
    setup({ card: card({ approval: true, options: [{ key: "approve", label: "Approve", detail: "" }], recommended: null, default: "approve" }) });
    expect(screen.getAllByRole("radio")).toHaveLength(1);
    expect(screen.getByText("Approve")).toBeInTheDocument();
    expect(screen.queryByText("Something else")).not.toBeInTheDocument();
  });

  it("keeps the own answer on a plain decision", () => {
    setup();
    expect(screen.getByText("Something else")).toBeInTheDocument();
  });
});

describe("read-only", () => {
  it("shows the options without choose controls and says why", () => {
    setup({ card: card({ answerable: false, read_only: "no_identity" }) });
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(screen.getByText("You cannot answer this one here")).toBeInTheDocument();
    expect(screen.getByText(/run: run\.py decide 57 --choice <key>/)).toBeInTheDocument();
    expect(screen.getByText("Migrate, then release")).toBeInTheDocument();
  });

  it("tells a legacy decision to be answered in the Manager session", () => {
    setup({ card: card({ answerable: false, read_only: "legacy" }) });
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(screen.getByText(/Answer it in the Manager session/)).toBeInTheDocument();
  });

  it("names a missing handler", () => {
    setup({ card: card({ answerable: false, read_only: "no_handler" }) });
    expect(screen.getByText(/No decision handler is registered/)).toBeInTheDocument();
  });
});

describe("deadline chips", () => {
  it.each([
    [{ due_at: "2026-12-02T14:30:00Z" }, /^in 5 h/],
    [{ due_at: "2026-12-05T09:20:00Z" }, /^in 3 d/],
  ])("%j", (over, label) => {
    setup({ card: card(over) });
    expect(screen.getByText(label, { selector: "[data-urgency]" })).toBeInTheDocument();
  });

  it("a decision without a deadline has none", () => {
    setup({ card: card({ due_at: null, default: "hold" }) });
    expect(document.querySelector("[data-urgency]")).toBeNull();
    expect(screen.getByText("The work waits until you answer.")).toBeInTheDocument();
  });
});
