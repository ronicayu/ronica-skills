import { describe, expect, it } from "vitest";
import type { LiveTask, Session } from "@/lib/api";
import { current, needLook, stateOf } from "@/lib/live";

const session = (status: Session["status"], extra: Partial<Session> = {}): Session => ({ id: status, status, ...extra });
const said = (text: string) => [{ at: "2026-12-02T09:00:00Z", kind: "text" as const, text }];
const task = (...sessions: Session[]): LiveTask => ({ id: 1, title: "t", attempt: 1, sessions });
const proof = { row: 1, status: "PASS", items: [] };

describe("the state of a task", () => {
  it.each([
    ["a permission prompt", [session("waiting_prompt", { waiting_for: "Bash wants to run x" })], "look", "Needs your permission", 0],
    ["a question", [session("waiting_answer", { decision: 57 })], "look", "Waits for your answer", 0],
    ["a stuck session", [session("stuck")], "look", "Stuck", 0],
    ["a quiet session", [session("quiet")], "look", "No activity", 0],
    ["a lost session", [session("ghost")], "look", "The session is gone", 0],
    ["a builder at work", [session("busy")], "working", "Building", 0],
    ["a checker at work", [session("ended", { proof }), session("busy", { role: "verifier" })], "working", "Checking", 1],
    ["an idle builder", [session("idle")], "next", "Idle", 0],
    ["a build with its proof", [session("ended", { proof })], "next", "Ready to check", 1],
    ["a build without a result", [session("ended")], "look", "Ended without a result", 0],
    ["a finished check", [session("ended", { proof }), session("ended", { role: "verifier" })], "next", "Check finished", 2],
    ["a check that failed", [session("ended", { role: "verifier", proof: { ...proof, status: "ISSUES" } })], "next", "The check found problems", 0],
    ["no session", [], "next", "Not running", 0],
  ] as const)("%s", (_name, sessions, group, state, step) => {
    expect(stateOf(task(...sessions))).toMatchObject({ group, state, step });
  });

  it("the session that a person must see speaks for the task", () => {
    expect(stateOf(task(session("waiting_prompt"), session("busy"))).group).toBe("look");
  });

  it.each(["quiet", "idle", "ended"] as const)("a usage limit is named, also when the session is %s", (status) => {
    const got = stateOf(task(session(status, { tail: said("You've hit your weekly limit · resets Dec 27 at 8am (Asia/Singapore)") })));
    expect(got).toMatchObject({ group: "look", state: "Usage limit reached", says: "Stopped. The limit resets Dec 27 at 8am." });
  });

  it("only the latest attempt counts", () => {
    const t = task(session("stuck", { attempt: 1 }), session("busy", { attempt: 2 }));
    expect(current(t)).toHaveLength(1);
    expect(stateOf(t)).toMatchObject({ group: "working", attempt: 2 });
  });

  it("counts the tasks that need a look", () => {
    expect(needLook([task(session("stuck")), task(session("busy")), task(session("quiet"), session("stuck"))])).toBe(2);
  });
});
