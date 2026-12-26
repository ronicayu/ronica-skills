import type { Card, Urgency } from "@/lib/api";
import { parse, span, when } from "@/lib/time";
import { s } from "@/strings";
import { CalendarClock, Clock, ClockAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";

const HOUR = 3_600_000;

export function urgencyAt(due: string | null, now: number): Urgency {
  const t = parse(due);
  if (t === null) return "none";
  return t <= now ? "overdue" : t - now <= 24 * HOUR ? "soon" : "later";
}

export function dueLabel(card: Pick<Card, "due_at" | "default">, now: number): string {
  const t = parse(card.due_at);
  if (t === null) return s.due.none;
  return t <= now ? s.due.overdue(span(now - t)) : s.due.in(span(t - now), when(card.due_at, now));
}

const TONE = { overdue: "bg-destructive-subtle text-destructive-text", soon: "bg-warning-subtle text-warning", later: "bg-secondary text-secondary-foreground" };
const ICON = { overdue: ClockAlert, soon: Clock, later: CalendarClock };

/** The deadline of a decision. One without a deadline shows nothing. */
export function DueChip({ card, now }: { card: Pick<Card, "due_at" | "default">; now: number }) {
  const urgency = urgencyAt(card.due_at, now);
  if (urgency === "none") return null;
  const Icon = ICON[urgency];
  return (
    <Badge variant="secondary" className={TONE[urgency]} data-urgency={urgency}>
      <Icon aria-hidden />
      {dueLabel(card, now)}
    </Badge>
  );
}
