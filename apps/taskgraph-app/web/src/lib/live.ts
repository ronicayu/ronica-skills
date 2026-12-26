import type { LiveTask, Session } from "@/lib/api";
import { s } from "@/strings";

export type Group = "look" | "working" | "next";
/** 0 build, 1 check, 2 merge. */
export type Step = 0 | 1 | 2;

export interface TaskState {
  group: Group;
  state: string;
  /** What happens, in one line: the last words of the session, or what stopped it. */
  says: string;
  step: Step;
  attempt: number;
  at: string | null;
  /** The decision that the session waits for. */
  decision: number | null;
}

const LIMIT = /\b(?:weekly|session|usage|\d+-hour) limit\b.*?\bresets ([^(\n]+)/i;

const plain = (text: string) => text.replace(/[*`#]/g, "").replace(/\s+/g, " ").trim();

export function spoken(session: Session | undefined): string[] {
  return (session?.tail ?? []).filter((x) => x.kind === "text").map((x) => x.text);
}

/** The sessions of the latest attempt, in the order they started. */
export function current(task: LiveTask): Session[] {
  const attempt = Math.max(1, ...task.sessions.map((x) => x.attempt ?? 1));
  return task.sessions.filter((x) => (x.attempt ?? 1) === attempt);
}

const STOPPED = new Set(["waiting_prompt", "waiting_answer", "stuck", "quiet", "ghost"]);

/** One plain state for a task, from the sessions of its latest attempt. */
export function stateOf(task: LiveTask): TaskState {
  const sessions = current(task);
  // Two sessions can be alive at once. The one that a person must see speaks for the task, then the last one that works.
  const lead = sessions.find((x) => STOPPED.has(x.status)) ?? [...sessions].reverse().find((x) => x.status === "busy") ?? sessions[sessions.length - 1];
  const words = spoken(lead);
  const checking = lead?.role === "verifier";
  const base: TaskState = {
    group: "next",
    state: s.state.none,
    says: plain(words[words.length - 1] ?? ""),
    step: checking ? 1 : 0,
    attempt: lead?.attempt ?? task.attempt ?? 1,
    at: lead?.last_write ?? null,
    decision: null,
  };
  if (!lead) return { ...base, says: s.live.noSessions };
  const limit = LIMIT.exec(words[words.length - 1] ?? "");
  if (limit && !["busy", "waiting_prompt", "waiting_answer"].includes(lead.status)) return { ...base, group: "look", state: s.state.limit, says: s.state.limitResets(limit[1].trim()) };
  switch (lead.status) {
    case "waiting_prompt":
      return { ...base, group: "look", state: s.state.permission, says: lead.waiting_for ?? base.says };
    case "waiting_answer":
      return { ...base, group: "look", state: s.state.answer, decision: lead.decision ?? null };
    case "stuck":
    case "quiet":
    case "ghost":
      return { ...base, group: "look", state: lead.status === "stuck" ? s.state.stuck : lead.status === "ghost" ? s.state.ghost : s.state.quiet };
    case "busy":
      return { ...base, group: "working", state: checking ? s.state.checking : s.state.building, says: base.says || s.state.commands };
    case "idle":
      return { ...base, state: s.state.idle };
    default:
      if (checking && lead.proof && lead.proof.status !== "PASS") return { ...base, state: s.state.problems, step: 0 };
      if (checking) return { ...base, state: s.state.checked, step: 2 };
      return lead.proof ? { ...base, state: s.state.built, step: 1 } : { ...base, group: "look", state: s.state.noResult };
  }
}

/** How many tasks a person must look at. */
export function needLook(tasks: LiveTask[]): number {
  return tasks.filter((t) => stateOf(t).group === "look").length;
}
