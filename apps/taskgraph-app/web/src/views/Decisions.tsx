import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Info, ShieldCheck, TriangleAlert } from "lucide-react";
import { DecisionCard } from "@/components/DecisionCard";
import { Banner, Dot, EmptyState, Rail, RailPanel, Stat, btnOutline, gridClass, headClass, titleClass } from "@/components/parts";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import type { AnswerBody, AnswerReply, Card, DecisionsPayload, ManagerState } from "@/lib/api";
import { useNow } from "@/lib/hooks";
import { problemText } from "@/lib/problem";
import { ago, parse, when } from "@/lib/time";
import { urgencyAt } from "@/components/DueChip";
import { s } from "@/strings";
import { History } from "./History";

const seg =
  "h-11 flex-none rounded-lg px-3.5 text-sm font-medium text-muted-foreground data-[state=active]:bg-card data-[state=active]:text-foreground data-[state=active]:shadow-[0_1px_2px_rgb(0_0_0/.12)] dark:text-muted-foreground dark:data-[state=active]:border-transparent dark:data-[state=active]:bg-card dark:data-[state=active]:text-foreground";

export interface DecisionsViewProps {
  data: DecisionsPayload | null;
  error: Error | null;
  project: string;
  manager: ManagerState;
  workers: number | null;
  focusId: number | null;
  onAnswer: (id: number, body: AnswerBody) => Promise<AnswerReply>;
  onReload: () => void;
  leaveAfterMs?: number;
}

// A card that shows a result stays in the list until it leaves, even when a poll no longer lists its decision.
export function mergeSticky(prev: number[], next: Card[], sticky: Map<number, Card>): Card[] {
  const out = [...next];
  const have = new Set(out.map((c) => c.id));
  for (const id of prev) {
    const card = sticky.get(id);
    if (card && !have.has(id)) out.splice(Math.min(prev.indexOf(id), out.length), 0, card);
  }
  return out;
}

export function DecisionsView({ data, error, project, manager, workers, focusId, onAnswer, onReload, leaveAfterMs }: DecisionsViewProps) {
  const now = useNow(30_000);
  const [tab, setTab] = useState<"open" | "hist">("open");
  const [sticky, setSticky] = useState<Map<number, Card>>(() => new Map());
  const order = useRef<number[]>([]);
  const title = useRef<HTMLHeadingElement>(null);

  const cards = useMemo(() => mergeSticky(order.current, data?.open ?? [], sticky), [data, sticky]);
  useEffect(() => {
    order.current = cards.map((c) => c.id);
  }, [cards]);

  useEffect(() => {
    if (focusId !== null && data?.history.some((h) => h.id === focusId) && !cards.some((c) => c.id === focusId)) setTab("hist");
  }, [focusId, data, cards]);

  const settled = useCallback((card: Card) => setSticky((m) => (m.has(card.id) ? m : new Map(m).set(card.id, card))), []);
  const left = useCallback(
    (id: number) => {
      const active = document.activeElement;
      if (!active || active === document.body || document.querySelector(`[data-id="${id}"]`)?.contains(active)) title.current?.focus();
      setSticky((m) => {
        const next = new Map(m);
        next.delete(id);
        return next;
      });
      onReload();
    },
    [onReload],
  );

  const overdue = cards.filter((c) => urgencyAt(c.due_at, now) === "overdue").length;
  const by = (u: string) => cards.filter((c) => urgencyAt(c.due_at, now) === u).length;
  const waiting = cards.reduce((n, c) => n + c.blocks_open, 0);
  const upcoming = cards.map((c) => parse(c.due_at)).filter((t): t is number => t !== null && t > now).sort((a, b) => a - b)[0];
  const history = data?.history ?? [];

  return (
    <section aria-labelledby="decisions-title">
      <div className={gridClass}>
        <div>
          <Tabs value={tab} onValueChange={(v) => setTab(v as "open" | "hist")} className="gap-0">
            <div className={headClass}>
              <div>
                <h1 id="decisions-title" className={titleClass} ref={title} tabIndex={-1}>
                  {s.decisions.title}
                </h1>
                <p className="mt-0.5 text-sm text-muted-foreground">{data ? s.decisions.sub(cards.length, overdue > 0) : s.common.loading}</p>
              </div>
              <TabsList className="h-auto rounded-[10px] bg-accent group-data-[orientation=horizontal]/tabs:h-auto" aria-label={s.decisions.lists}>
                <TabsTrigger value="open" className={seg}>
                  {s.decisions.needs} · {cards.length}
                </TabsTrigger>
                <TabsTrigger value="hist" className={seg}>
                  {s.decisions.history} · {history.length}
                </TabsTrigger>
              </TabsList>
            </div>

            {error && (
              <Banner kind="bad" role="alert" icon={<TriangleAlert />}>
                <span>{problemText(error) ?? (data ? s.error.server : s.error.decisions)}</span>
                <Button variant="outline" className={`${btnOutline} ml-auto h-9`} onClick={onReload}>
                  {s.common.retry}
                </Button>
              </Banner>
            )}
            {data?.local_login && (
              <Alert className="mb-3.5 items-center px-3.5 py-2 text-xs leading-5 text-muted-foreground" role="note" data-local-login>
                <ShieldCheck />
                <AlertDescription className="text-xs">{s.decisions.localLogin(data.local_login)}</AlertDescription>
              </Alert>
            )}
            {data && data.needs_replan.length > 0 && (
              <Banner kind="warn" role="status" icon={<Info />}>
                <span>
                  {s.decisions.waitingReplan(data.needs_replan.length)} {data.needs_replan.map((d) => `#${d.id}`).join(", ")}
                </span>
              </Banner>
            )}

            <TabsContent value="open" forceMount hidden={tab !== "open"}>
              {data && cards.length === 0 ? (
                <EmptyState title={s.decisions.emptyTitle}>
                  {s.decisions.emptyBody}
                  <br />
                  {s.decisions.emptyNew}
                </EmptyState>
              ) : (
                <div className="flex flex-col gap-3.5">
                  {cards.map((card) => (
                    <DecisionCard
                      key={card.id}
                      card={card}
                      project={project}
                      now={now}
                      focused={card.id === focusId}
                      onAnswer={onAnswer}
                      onSettled={settled}
                      onLeave={left}
                      leaveAfterMs={leaveAfterMs}
                    />
                  ))}
                </div>
              )}
            </TabsContent>
            <TabsContent value="hist" forceMount hidden={tab !== "hist"}>
              <History rows={history} now={now} />
            </TabsContent>
          </Tabs>
        </div>

        <Rail label="Summary">
          <RailPanel title={s.rail.needs}>
            <div className="text-[28px] leading-none font-bold tracking-[-.02em]">{cards.length}</div>
            <div className="mt-1 text-xs text-muted-foreground">{s.rail.count(cards.length, waiting)}</div>
            <div className="mt-3.5">
              <Stat swatch="bg-urgent" label={s.rail.overdue} value={by("overdue")} />
              <Stat swatch="bg-soon" label={s.rail.soon} value={by("soon")} />
              <Stat swatch="bg-later" label={s.rail.later} value={by("later")} />
              <Stat swatch="bg-input" label={s.rail.none} value={by("none")} />
            </div>
            {upcoming !== undefined && (
              <div className="mt-3.5 text-xs text-muted-foreground">
                {s.rail.next}: {when(new Date(upcoming).toISOString(), now)}
              </div>
            )}
          </RailPanel>
          <RailPanel title={s.rail.manager}>
            <div className="flex items-center gap-2 font-semibold">
              <Dot on={Boolean(manager.online)} />
              {manager.online === null ? s.rail.unknown : manager.online ? s.rail.online : s.rail.offline}
            </div>
            {(manager.last_drain || workers !== null) && (
              <div className="mt-1 text-xs text-muted-foreground">
                {[manager.last_drain ? s.rail.lastDrain(ago(manager.last_drain, now)) : null, workers !== null ? s.rail.workers(workers) : null].filter(Boolean).join(" · ")}
              </div>
            )}
            <div className="mt-3.5 text-xs text-muted-foreground">{s.rail.managerNote}</div>
          </RailPanel>
        </Rail>
      </div>
    </section>
  );
}
