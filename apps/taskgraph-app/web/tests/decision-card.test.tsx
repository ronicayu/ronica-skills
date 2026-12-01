import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DecisionCard, type DecisionCardProps } from "@/components/DecisionCard";
import type { AnswerBody } from "@/lib/api";
import { card, NOW, reply } from "./fixtures";

function setup(props: Partial<DecisionCardProps> = {}) {
  const onAnswer = vi.fn<(id: number, body: AnswerBody) => ReturnType<DecisionCardProps["onAnswer"]>>().mockResolvedValue(reply());
  const onLeave = vi.fn();
  const onSettled = vi.fn();
  const user = userEvent.setup();
  render(<DecisionCard card={card()} project="vmt" now={NOW} onAnswer={onAnswer} onLeave={onLeave} onSettled={onSettled} {...props} />);
  return { user, onAnswer, onLeave, onSettled };
}

const option = (name: RegExp) => screen.getByRole("radio", { name });

describe("choosing", () => {
  it("shows the card fields", () => {
    setup();
    expect(screen.getByRole("heading", { name: "Migrate the old subtitles first?" })).toBeInTheDocument();
    expect(screen.getByText("Overdue 40 min")).toBeInTheDocument();
    expect(screen.getByText("Recommended")).toBeInTheDocument();
    expect(screen.getByText("Default")).toBeInTheDocument();
    expect(screen.getByText("Long-term right")).toBeInTheDocument();
    expect(screen.getByText(/Blocks/, { selector: ".impact" })).toHaveTextContent("Blocks 4 tasks");
    expect(screen.getByText("+1")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /#412 Subtitle editor/ })).toHaveAttribute("href", "./graph?project=vmt&task=412");
    expect(screen.getAllByRole("radio")).toHaveLength(3);
  });

  it("selects an option by click and shows the note box and the confirm button", async () => {
    const { user } = setup();
    expect(screen.queryByRole("button", { name: "Answer B" })).not.toBeInTheDocument();
    await user.click(option(/Release now/));
    expect(option(/Release now/)).toBeChecked();
    expect(screen.getByLabelText("Note for the Manager (optional)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Answer B" })).toBeEnabled();
  });

  it("moves the choice with the arrow keys and selects with Space", async () => {
    const { user } = setup();
    option(/Migrate, then release/).focus();
    await user.keyboard("{ArrowDown}");
    expect(option(/Release now/)).toHaveFocus();
    await user.keyboard(" ");
    expect(option(/Release now/)).toBeChecked();
    await user.keyboard("{ArrowDown}");
    expect(option(/Other answer/)).toHaveFocus();
  });

  it("cancel clears the choice", async () => {
    const { user } = setup();
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(option(/Release now/)).not.toBeChecked();
    expect(screen.queryByRole("button", { name: "Answer B" })).not.toBeInTheDocument();
  });

  it("opens the evidence", async () => {
    const { user } = setup();
    expect(screen.queryByText("legacy_reader.ts:88")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Evidence/ }));
    expect(screen.getByText("legacy_reader.ts:88")).toBeInTheDocument();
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

  it("clamps a long description and toggles it with Show more", async () => {
    const long = Array.from({ length: 12 }, (_, n) => `Line ${n + 1}`).join("\n\n");
    const { user } = setup({ card: card({ description: long }) });
    const box = document.querySelector("[data-description]") as HTMLElement;
    const more = screen.getByRole("button", { name: "Show more" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    expect(box).toHaveAttribute("data-open", "false");
    expect(box.className).toContain("max-h-[132px]");
    await user.click(more);
    const less = screen.getByRole("button", { name: "Show less" });
    expect(less).toHaveAttribute("aria-expanded", "true");
    expect(box).toHaveAttribute("data-open", "true");
    expect(box.className).not.toContain("max-h-");
    await user.click(less);
    expect(box).toHaveAttribute("data-open", "false");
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
    await user.click(option(/Other answer/));
    const field = screen.getByLabelText(/Your answer/);
    expect(field).toHaveFocus();
    expect(field).toBeRequired();
    const send = screen.getByRole("button", { name: "Answer with your own" });
    expect(send).toBeDisabled();
    await user.type(field, "   ");
    expect(send).toBeDisabled();
    await user.type(field, "my own plan");
    expect(send).toBeEnabled();
  });

  it("shows a counter from 3,600 characters and disables send over 4,000", async () => {
    const { user } = setup();
    await user.click(option(/Other answer/));
    const field = screen.getByLabelText(/Your answer/);
    const send = screen.getByRole("button", { name: "Answer with your own" });
    await user.click(field);
    await user.paste("x".repeat(3599));
    expect(screen.queryByText(/\/ 4,000/)).not.toBeInTheDocument();
    await user.paste("xx");
    expect(screen.getByText("3,601 / 4,000")).toBeInTheDocument();
    expect(send).toBeEnabled();
    await user.paste("x".repeat(400));
    expect(screen.getByText("4,001 / 4,000")).toHaveClass("text-urgent");
    expect(screen.getByText("Too long: 4,001 of 4,000 characters.")).toBeInTheDocument();
    expect(field).toBeInvalid();
    expect(send).toBeDisabled();
  });

  it("sends the trimmed text as a custom answer", async () => {
    const { user, onAnswer } = setup();
    await user.click(option(/Other answer/));
    await user.type(screen.getByLabelText(/Your answer/), "  two plans, neither  ");
    await user.click(screen.getByRole("button", { name: "Answer with your own" }));
    expect(onAnswer).toHaveBeenCalledWith(57, { choice: "custom", custom: "two plans, neither" });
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
    await user.type(screen.getByLabelText("Note for the Manager (optional)"), "  next Wednesday ");
    await user.click(screen.getByRole("button", { name: "Answer B" }));
    expect(screen.getByRole("button", { name: /Recording/ })).toBeDisabled();
    expect(option(/Release now/)).toBeDisabled();
    await act(async () => finish(reply()));
    expect(screen.getByText(/Recorded: B/)).toBeInTheDocument();
  });

  it("passes the note in the body", async () => {
    const { user, onAnswer } = setup();
    await user.click(option(/Release now/));
    await user.type(screen.getByLabelText("Note for the Manager (optional)"), "  next Wednesday ");
    await user.click(screen.getByRole("button", { name: "Answer B" }));
    expect(onAnswer).toHaveBeenCalledWith(57, { choice: "B", note: "next Wednesday" });
  });

  it("recorded and delivered", async () => {
    const { user, onSettled } = setup();
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer B" }));
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("Recorded: B · Release now");
    expect(result).toHaveTextContent("Delivered to the Manager.");
    expect(result).toHaveTextContent("Blocked tasks are released.");
    expect(result).toHaveClass("ok");
    expect(onSettled).toHaveBeenCalled();
  });

  it("recorded, Manager offline", async () => {
    const { user } = setup({ onAnswer: vi.fn().mockResolvedValue(reply({ delivery: "queued" })) });
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer B" }));
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("Manager offline: picked up at the next drain.");
    expect(result).toHaveClass("warn");
  });

  it("a custom answer needs a re-plan", async () => {
    const { user } = setup({ onAnswer: vi.fn().mockResolvedValue(reply({ needs_replan: true })) });
    await user.click(option(/Other answer/));
    await user.type(screen.getByLabelText(/Your answer/), "mine");
    await user.click(screen.getByRole("button", { name: "Answer with your own" }));
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("Recorded: your own answer");
    expect(result).toHaveTextContent("Tasks stay blocked until the Manager re-plans.");
    expect(result).toHaveTextContent("Re-plan");
  });

  it("already decided: shows the winner and sends an override", async () => {
    const winner = { choice: "A", label: "Migrate, then release", custom: null, via: "manager" as const, at: "2026-12-02T09:18:00Z", row: 1199 };
    const onAnswer = vi.fn().mockResolvedValueOnce(reply({ http_status: 409, state: "already_decided", winner })).mockResolvedValueOnce(reply());
    const { user } = setup({ onAnswer });
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer B" }));
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("Already decided by the Manager 2 min ago: A");
    expect(result).toHaveTextContent("“Migrate, then release”");
    expect(result).toHaveTextContent("Your answer B was not recorded.");
    await user.click(within(result).getByRole("button", { name: "Send B as override" }));
    expect(onAnswer).toHaveBeenLastCalledWith(57, { choice: "B", override: true });
    expect(await screen.findByText("Override sent: B")).toBeInTheDocument();
  });

  it("a custom answer that lost can be sent as an override too", async () => {
    const winner = { choice: "B", label: "Release now", custom: null, via: "page" as const, at: "2026-12-02T09:19:00Z", row: 3 };
    const onAnswer = vi.fn().mockResolvedValueOnce(reply({ http_status: 409, state: "already_decided", winner })).mockResolvedValueOnce(reply({ needs_replan: true }));
    const { user } = setup({ onAnswer });
    await user.click(option(/Other answer/));
    await user.type(screen.getByLabelText(/Your answer/), "mine");
    await user.click(screen.getByRole("button", { name: "Answer with your own" }));
    expect(await screen.findByText(/Already decided by you on this page/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Send your own answer as override" }));
    expect(onAnswer).toHaveBeenLastCalledWith(57, { choice: "custom", custom: "mine", override: true });
  });

  it("the default won", async () => {
    const winner = { choice: "B", label: "Release now", custom: null, via: "default" as const, at: "2026-12-02T09:00:00Z", row: 1199 };
    const { user } = setup({ onAnswer: vi.fn().mockResolvedValue(reply({ http_status: 409, state: "defaulted", winner })) });
    await user.click(option(/Migrate, then release/));
    await user.click(screen.getByRole("button", { name: "Answer A" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/Default applied at \d\d:\d\d: B/);
    expect(screen.getByRole("button", { name: "Send A as override" })).toBeInTheDocument();
  });

  it("closed without an answer", async () => {
    const { user } = setup({ onAnswer: vi.fn().mockResolvedValue(reply({ http_status: 410, state: "closed", delivery: null })) });
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer B" }));
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("Closed without an answer");
    expect(result).toHaveTextContent("Nothing was recorded.");
  });

  it.each([
    ["a failure", reply({ http_status: 502, state: "failed", delivery: null }), /Not recorded\. Try again\./],
    ["a refusal", reply({ http_status: 400, state: "refused", message: "Unknown choice.", delivery: null }), /Unknown choice\./],
    ["a stale token", reply({ http_status: 403, state: "refused", code: "csrf", message: "stale" }), /Press send again/],
    ["no network", reply({ http_status: 0, state: "failed", code: "network", message: "" }), /server did not answer/],
  ])("%s keeps the choice selected so the owner can try again", async (_name, got, text) => {
    const onAnswer = vi.fn().mockResolvedValueOnce(got).mockResolvedValueOnce(reply());
    const { user } = setup({ onAnswer });
    await user.click(option(/Release now/));
    await user.type(screen.getByLabelText("Note for the Manager (optional)"), "keep me");
    await user.click(screen.getByRole("button", { name: "Answer B" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(option(/Release now/)).toBeChecked();
    expect(screen.getByLabelText("Note for the Manager (optional)")).toHaveValue("keep me");
    await user.click(screen.getByRole("button", { name: "Answer B" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Recorded: B");
  });

  it("leaves the list four seconds after a recorded answer", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user, onLeave } = setup();
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer B" }));
    await screen.findByRole("status");
    await act(async () => vi.advanceTimersByTime(3900));
    expect(onLeave).not.toHaveBeenCalled();
    await act(async () => vi.advanceTimersByTime(600));
    expect(onLeave).toHaveBeenCalledWith(57);
  });

  it("a lost race stays until the owner acts", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const winner = { choice: "A", label: "x", custom: null, via: "manager" as const, at: "2026-12-02T09:18:00Z", row: 1 };
    const { user, onLeave } = setup({ onAnswer: vi.fn().mockResolvedValue(reply({ http_status: 409, state: "already_decided", winner })) });
    await user.click(option(/Release now/));
    await user.click(screen.getByRole("button", { name: "Answer B" }));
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
    expect(screen.queryByText("Other answer…")).not.toBeInTheDocument();
  });

  it("keeps the own answer on a plain decision", () => {
    setup();
    expect(screen.getByText("Other answer…")).toBeInTheDocument();
  });
});

describe("read-only", () => {
  it("shows the options without choose controls and says why", () => {
    setup({ card: card({ answerable: false, read_only: "no_identity" }) });
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(screen.getByText("Read-only here")).toBeInTheDocument();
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
    [{ due_at: null, default: "hold" }, "No deadline · waits for you"],
    [{ due_at: null, default: "B" }, "No deadline"],
  ])("%j", (over, label) => {
    setup({ card: card(over) });
    expect(screen.getByText(label, { selector: "[data-urgency]" })).toBeInTheDocument();
  });
});
