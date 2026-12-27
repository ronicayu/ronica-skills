import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeftIcon, InboxIcon } from "lucide-react";
import { DecisionCard, type Draft } from "@/components/DecisionCard";
import { dueLabel, urgencyAt } from "@/components/DueChip";
import { EmptyState } from "@/components/empty-state";
import { Link } from "@/components/Link";
import { Button } from "@/components/ui/registry-button";
import type { AnswerBody, AnswerReply, Card, DecisionsPayload, HistoryRow } from "@/lib/api";
import { useNow } from "@/lib/hooks";
import { href, navigate } from "@/lib/route";
import { ago, parse } from "@/lib/time";
import { s } from "@/strings";
import { HistoryDetail } from "./History";

export interface Asked {
  project: string;
  card: Card;
}

export interface Answered {
  project: string;
  row: HistoryRow;
}

const keyOf = ({ project, card }: Asked) => `${project}/${card.id}`;

/** The order of the inbox: what can be answered here, then by deadline, then by how much work waits, then the oldest. */
export function inbox(data: Record<string, DecisionsPayload>, names: string[]): Asked[] {
  const due = (c: Card) => parse(c.due_at) ?? Infinity;
  const rank = (a: number, b: number) => (a === b ? 0 : a < b ? -1 : 1);
  return names
    .flatMap((project) => (data[project]?.open ?? []).map((card) => ({ project, card })))
    .sort((a, b) => Number(b.card.answerable) - Number(a.card.answerable) || rank(due(a.card), due(b.card)) || b.card.blocks_open - a.card.blocks_open || a.card.id - b.card.id);
}

export interface DecisionsViewProps {
  project: string | null;
  names: string[];
  data: Record<string, DecisionsPayload>;
  /** Some project has not answered yet. */
  loading: boolean;
  /** What `data` holds is old, and a newer reply is on its way. */
  updating?: boolean;
  picked: number | null;
  login: string | null;
  onAnswer: (project: string, id: number, body: AnswerBody) => Promise<AnswerReply>;
  onReload: () => void;
  leaveAfterMs?: number;
}

interface RowProps {
  id: number;
  scope: string | null;
  current: boolean;
  title: string;
  lang: string;
  from: string | null;
  detail: string;
  urgent?: boolean;
  time: string;
  strong?: boolean;
}

function Row({ id, scope, current, title, lang, from, detail, urgent, time, strong }: RowProps) {
  return (
    <li>
      <Link
        to={{ project: scope, view: "decisions", id }}
        aria-current={current ? "true" : undefined}
        data-row={id}
        className="relative flex flex-col gap-0.5 border-b px-4 py-3 hover:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus-ring lg:aria-[current=true]:bg-accent lg:aria-[current=true]:before:absolute lg:aria-[current=true]:before:inset-y-0 lg:aria-[current=true]:before:left-0 lg:aria-[current=true]:before:border-l-2 lg:aria-[current=true]:before:border-mark"
      >
        <span className={`line-clamp-2 [overflow-wrap:anywhere] ${strong ? "font-medium" : ""}`} lang={lang}>
          {title}
        </span>
        <span className="flex justify-between gap-3 text-xs text-muted-foreground">
          <span className="truncate">
            {from && `${from} · `}
            <span className={urgent ? "font-medium text-warning" : ""}>{detail}</span>
          </span>
          <span className="shrink-0">{time}</span>
        </span>
      </Link>
    </li>
  );
}

export function DecisionsView({ project, names, data, loading, updating, picked, login, onAnswer, onReload, leaveAfterMs }: DecisionsViewProps) {
  const now = useNow(30_000);
  const all = project === null;
  const open = inbox(data, names);
  const past: Answered[] = names.flatMap((p) => (data[p]?.history ?? []).map((row) => ({ project: p, row }))).sort((a, b) => (b.row.at ?? "").localeCompare(a.row.at ?? ""));
  const pastPicked = picked !== null && !open.some((x) => x.card.id === picked) && past.some((x) => x.row.id === picked);
  const [tab, setTab] = useState<"open" | "past">("open");
  // An answered decision stays on screen with its result, also when a poll no longer lists it.
  const [held, setHeld] = useState<Asked | null>(null);
  const drafts = useRef(new Map<string, Draft>());
  const list = useRef<HTMLElement>(null);
  // With none picked, the first one shows, and stays when a more urgent one arrives.
  const first = useRef("");

  useEffect(() => {
    if (pastPicked && !held) setTab("past");
  }, [pastPicked, held]);
  useEffect(() => setHeld((h) => (h && picked !== null && h.card.id !== picked ? null : h)), [picked]);

  const asked = tab === "open" ? (held ?? open.find((x) => x.card.id === picked) ?? (loading && picked !== null ? undefined : (open.find((x) => keyOf(x) === first.current) ?? open[0]))) : undefined;
  const answered = tab === "past" ? (past.find((x) => x.row.id === picked) ?? past[0]) : undefined;
  const complete = names.length > 0 && names.every((p) => data[p]);
  const replans = names.reduce((n, p) => n + (data[p]?.needs_replan.length ?? 0), 0);
  const key = asked ? keyOf(asked) : "";
  if (!loading) first.current = key;

  const keep = useCallback((draft: Draft) => void drafts.current.set(key, draft), [key]);
  const leave = () => {
    drafts.current.delete(key);
    setHeld(null);
    onReload();
    navigate(href({ project, view: "decisions" }));
    list.current?.focus();
  };

  return (
    <div className="flex min-h-0 flex-1">
      <section ref={list} tabIndex={-1} aria-label={s.decisions.list} className={`w-full shrink-0 outline-none lg:w-80 lg:overflow-y-auto lg:border-r ${picked === null && !held ? "" : "max-lg:hidden"}`}>
        <div role="group" aria-label={s.decisions.lists} className="flex gap-1 border-b p-2">
          {(
            [
              ["open", s.decisions.open, open.length],
              ["past", s.decisions.answered, past.length],
            ] as const
          ).map(([name, label, n]) => (
            <Button
              key={name}
              variant={tab === name ? "secondary" : "ghost"}
              size="sm"
              className="pointer-coarse:h-10"
              aria-pressed={tab === name}
              onClick={() => {
                setHeld(null);
                setTab(name);
                navigate(href({ project, view: "decisions" }));
              }}
            >
              {label} <span className="text-muted-foreground">{n}</span>
            </Button>
          ))}
        </div>
        {tab === "open" ? (
          open.length ? (
            <ul>
              {open.map(({ project: p, card }) => {
                const urgency = urgencyAt(card.due_at, now);
                return (
                  <Row
                    key={`${p}/${card.id}`}
                    id={card.id}
                    scope={project}
                    current={asked?.card.id === card.id}
                    title={card.title}
                    lang={card.lang}
                    from={all ? p : null}
                    detail={!card.answerable ? s.decisions.readOnly : urgency === "none" ? s.decisions.wait(card.blocks_open) : dueLabel(card, now)}
                    urgent={card.answerable && (urgency === "overdue" || urgency === "soon")}
                    time={ago(card.asked_by?.at, now)}
                    strong
                  />
                );
              })}
            </ul>
          ) : (
            complete && !updating && <EmptyState icon={<InboxIcon />} title={s.decisions.emptyTitle} description={s.decisions.emptyBody} />
          )
        ) : past.length ? (
          <ul>
            {past.map(({ project: p, row }) => (
              <Row
                key={`${p}/${row.id}`}
                id={row.id}
                scope={project}
                current={answered?.row.id === row.id}
                title={row.title}
                lang={row.lang}
                from={all ? p : null}
                detail={row.needs_replan ? s.history.replan : row.choice === "custom" ? s.decisions.ownAnswer : (row.label ?? row.choice ?? "")}
                urgent={row.needs_replan}
                time={ago(row.at, now)}
              />
            ))}
          </ul>
        ) : (
          complete && <EmptyState title={s.decisions.emptyHistory} />
        )}
        {(loading || (updating && tab === "open" && !open.length)) && <p role="status" className="px-4 py-3 text-muted-foreground">{loading ? s.common.loading : s.common.updating}</p>}
        {replans > 0 && tab === "open" && <p className="px-4 py-3 text-xs text-muted-foreground">{s.decisions.waitingReplan(replans)}</p>}
      </section>
      {(asked || answered) && (
        <div className={`min-w-0 flex-1 p-4 md:p-6 lg:overflow-y-auto xl:p-8 ${picked === null && !held ? "max-lg:hidden" : ""}`}>
          <Button asChild variant="ghost" size="sm" className="mb-3 -ml-2 lg:hidden pointer-coarse:h-10">
            <Link to={{ project, view: "decisions" }} onClick={() => setHeld(null)}>
              <ArrowLeftIcon aria-hidden />
              {s.decisions.back}
            </Link>
          </Button>
          {asked && (
            <DecisionCard key={key} card={asked.card} project={asked.project} now={now} login={login} draft={drafts.current.get(key)} onDraft={keep} onAnswer={onAnswer} onSettled={() => setHeld(asked)} onLeave={leave} leaveAfterMs={leaveAfterMs} />
          )}
          {answered && <HistoryDetail key={answered.row.id} row={answered.row} project={answered.project} now={now} />}
        </div>
      )}
    </div>
  );
}
