import { CircleHelp, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { Session } from "@/lib/api";
import { tone } from "@/lib/tone";
import { parse } from "@/lib/time";
import { cn } from "@/lib/utils";
import { s } from "@/strings";

export function quietMinutes(session: Session, now: number): number {
  const t = parse(session.last_write);
  return t === null ? 0 : Math.max(0, Math.round((now - t) / 60_000));
}

const shape = "min-h-[26px] gap-1.5 px-2.5 font-semibold";
const outlined = "bg-transparent border-[1.5px]";

export function StatusBadge({ session, now }: { session: Session; now: number }) {
  switch (session.status) {
    case "ended":
      return <Badge variant="secondary" className={cn(shape, "bg-accent text-muted-foreground")}>{s.badge.ended}</Badge>;
    case "waiting_prompt":
      return (
        <Badge variant="secondary" className={cn(shape, tone.soon)}>
          <TriangleAlert className="fill-current" />
          {s.badge.waiting_prompt}
        </Badge>
      );
    case "waiting_answer": {
      const body = (
        <>
          <CircleHelp />
          {s.badge.asked(session.ask)}
        </>
      );
      const style = cn(shape, tone.violet);
      return session.decision ? (
        <Badge variant="secondary" asChild className={cn(style, "no-underline [a&]:hover:bg-violet-soft [a&]:hover:underline")}>
          <a href={`#/decisions/${session.decision}`}>{body}</a>
        </Badge>
      ) : (
        <Badge variant="secondary" className={style}>{body}</Badge>
      );
    }
    case "stuck":
      return <Badge variant="secondary" className={cn(shape, tone.urgent)}>{s.badge.stuck}</Badge>;
    case "busy":
      return (
        <Badge variant="secondary" className={cn(shape, tone.ok)}>
          <span className="size-2 rounded-full bg-current animate-pulse-ring motion-reduce:animate-none" aria-hidden="true" />
          {s.badge.busy}
        </Badge>
      );
    case "quiet":
      return <Badge variant="outline" className={cn(shape, outlined, "border-urgent text-urgent")}>{s.badge.quiet(quietMinutes(session, now))}</Badge>;
    case "ghost":
      return <Badge variant="outline" className={cn(shape, outlined, "border-dashed border-input text-muted-foreground")}>{s.badge.ghost}</Badge>;
    default:
      return <Badge variant="secondary" className={cn(shape, tone.later)}>{s.badge.idle}</Badge>;
  }
}
