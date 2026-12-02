import type { AnswerReply, Card, HistoryRow, StoreHint } from "@/lib/api";

export const SQLITE: StoreHint = { backend: "sqlite", stale: false, error: null, refreshed_at: null };
export const NOW = Date.parse("2026-12-02T09:20:00Z");

export function card(over: Partial<Card> = {}): Card {
  return {
    id: 57, title: "Migrate the old subtitles first?", lang: "en", state: "open",
    options: [
      { key: "A", label: "Migrate, then release", detail: "One day later." },
      { key: "B", label: "Release now", detail: "Migrate next week." },
    ],
    recommended: "A", default: "B", long_term: "A, because the old format costs a branch in every feature.",
    due_at: "2026-12-02T08:40:00Z", urgency: "overdue",
    blocks: [{ id: 412, title: "Subtitle editor" }, { id: 418, title: "SRT export" }, { id: 420, title: "Release" }], blocks_open: 4,
    asked_by: { session: "manager", task: 412, ask: 91, at: "2026-12-02T07:52:00Z" },
    context: "> The worker asked.\n\nSee `legacy_reader.ts`.", description: "> The worker asked.\n\nSee `legacy_reader.ts`.", evidence: [{ label: "legacy_reader.ts:88", ref: "src/legacy_reader.ts:88" }],
    decider: "operator", answerable: true, read_only: null, ...over,
  };
}

export function reply(over: Partial<AnswerReply> = {}): AnswerReply {
  return { http_status: 200, state: "recorded", needs_replan: false, delivery: "socket", row: 1201, winner: null, message: "Recorded", ...over };
}

export function history(over: Partial<HistoryRow> = {}): HistoryRow {
  return {
    id: 52, title: "Switch the default font?", lang: "en", outcome: "answered", choice: "B", label: "Yes, new projects only", custom: null, note: null, description: null,
    by_you: true, via: "page", at: "2026-12-01T13:14:00Z", delivery: "socket", picked_up_at: "2026-12-01T13:15:00Z", replanned_at: null,
    needs_replan: false, override: null, blocks: [], ...over,
  };
}
