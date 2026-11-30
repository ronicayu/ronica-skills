import type { Card, Urgency } from "@/lib/api";
import { parse, span, when } from "@/lib/time";
import { s } from "@/strings";
import { CalendarClock, CircleDashed, Clock, ClockAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { tone } from "@/lib/tone";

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

const STYLE: Record<Urgency, string> = { overdue: tone.urgent, soon: tone.soon, later: tone.later, none: tone.muted };
const ICON = { overdue: ClockAlert, soon: Clock, later: CalendarClock, none: CircleDashed };

export function DueChip({ card, now }: { card: Pick<Card, "due_at" | "default">; now: number }) {
  const urgency = urgencyAt(card.due_at, now);
  const Icon = ICON[urgency];
  return (
    <Badge variant="secondary" className={`min-h-[26px] gap-1.5 pr-2.5 pl-2 font-semibold ${STYLE[urgency]}`} data-urgency={urgency}>
      <Icon />
      {dueLabel(card, now)}
    </Badge>
  );
}
