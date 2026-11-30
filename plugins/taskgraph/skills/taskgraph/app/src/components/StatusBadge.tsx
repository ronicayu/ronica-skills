import type { Session } from "@/lib/api";
import { parse } from "@/lib/time";
import { s } from "@/strings";
import { QuestionDisc, TriangleSolid } from "./Icons";
import { Badge } from "./ui/badge";

export function quietMinutes(session: Session, now: number): number {
  const t = parse(session.last_write);
  return t === null ? 0 : Math.max(0, Math.round((now - t) / 60_000));
}

export function StatusBadge({ session, now }: { session: Session; now: number }) {
  switch (session.status) {
    case "ended":
      return <Badge variant="ended">{s.badge.ended}</Badge>;
    case "waiting_prompt":
      return (
        <Badge variant="prompt">
          <TriangleSolid />
          {s.badge.waiting_prompt}
        </Badge>
      );
    case "waiting_answer": {
      const body = (
        <>
          <QuestionDisc />
          {s.badge.asked(session.ask)}
        </>
      );
      return session.decision ? (
        <Badge variant="asked" asChild>
          <a href={`#/decisions/${session.decision}`}>{body}</a>
        </Badge>
      ) : (
        <Badge variant="asked">{body}</Badge>
      );
    }
    case "stuck":
      return <Badge variant="stuck">{s.badge.stuck}</Badge>;
    case "busy":
      return (
        <Badge variant="busy">
          <span className="pulse" aria-hidden="true" />
          {s.badge.busy}
        </Badge>
      );
    case "quiet":
      return <Badge variant="quiet">{s.badge.quiet(quietMinutes(session, now))}</Badge>;
    case "ghost":
      return <Badge variant="ghost">{s.badge.ghost}</Badge>;
    default:
      return <Badge variant="idle">{s.badge.idle}</Badge>;
  }
}
