import type { Card, Urgency } from "@/lib/api";
import { parse, span, when } from "@/lib/time";
import { s } from "@/strings";
import { CircleEmpty, ClockEmpty, ClockFilled, ClockHalf } from "./Icons";

const HOUR = 3_600_000;

export function urgencyAt(due: string | null, now: number): Urgency {
  const t = parse(due);
  if (t === null) return "none";
  return t <= now ? "overdue" : t - now <= 24 * HOUR ? "soon" : "later";
}

export function dueLabel(card: Pick<Card, "due_at" | "default">, now: number): string {
  const t = parse(card.due_at);
  if (t === null) return card.default === "hold" ? s.due.hold : s.due.none;
  return t <= now ? s.due.overdue(span(now - t)) : s.due.in(span(t - now), when(card.due_at, now));
}

const STYLE: Record<Urgency, string> = { overdue: "due-urgent", soon: "due-soon", later: "due-later", none: "due-none" };
const ICON = { overdue: ClockFilled, soon: ClockHalf, later: ClockEmpty, none: CircleEmpty };

export function DueChip({ card, now }: { card: Pick<Card, "due_at" | "default">; now: number }) {
  const urgency = urgencyAt(card.due_at, now);
  const Icon = ICON[urgency];
  return (
    <span className={`chip-due ${STYLE[urgency]}`}>
      <Icon />
      {dueLabel(card, now)}
    </span>
  );
}
