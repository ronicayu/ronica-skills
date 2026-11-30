import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BigCheck, InfoCircle, TriangleWarn } from "@/components/Icons";
import { DecisionCard } from "@/components/DecisionCard";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import type { AnswerBody, AnswerReply, Card, DecisionsPayload, ManagerState } from "@/lib/api";
import { useNow } from "@/lib/hooks";
import { ago, parse, when } from "@/lib/time";
import { urgencyAt } from "@/components/DueChip";
import { s } from "@/strings";
import { History } from "./History";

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
      <div className="grid">
        <div>
          <Tabs value={tab} onValueChange={(v) => setTab(v as "open" | "hist")}>
            <div className="head">
              <div>
                <h1 id="decisions-title" ref={title} tabIndex={-1}>
                  {s.decisions.title}
                </h1>
                <p className="sub">{data ? s.decisions.sub(cards.length, overdue > 0) : s.common.loading}</p>
              </div>
              <TabsList className="seg" aria-label={s.decisions.lists}>
                <TabsTrigger value="open">
                  {s.decisions.needs} · {cards.length}
                </TabsTrigger>
                <TabsTrigger value="hist">
                  {s.decisions.history} · {history.length}
                </TabsTrigger>
              </TabsList>
            </div>

            {error && (
              <div className="banner bad" role="alert">
                <TriangleWarn />
                <span>{data ? s.error.server : s.error.decisions}</span>
                <Button onClick={onReload}>{s.common.retry}</Button>
              </div>
            )}
            {data && data.needs_replan.length > 0 && (
              <div className="banner warn">
                <InfoCircle />
                <span>
                  {s.decisions.waitingReplan(data.needs_replan.length)} {data.needs_replan.map((d) => `#${d.id}`).join(", ")}
                </span>
              </div>
            )}

            <TabsContent value="open" forceMount hidden={tab !== "open"}>
              {data && cards.length === 0 ? (
                <div className="empty">
                  <div className="art">
                    <BigCheck />
                  </div>
                  <h2>{s.decisions.emptyTitle}</h2>
                  <p>
                    {s.decisions.emptyBody}
                    <br />
                    {s.decisions.emptyNew}
                  </p>
                </div>
              ) : (
                <div className="list">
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

        <aside className="rail" aria-label="Summary">
          <div className="panel">
            <h2>{s.rail.needs}</h2>
            <div className="big">{cards.length}</div>
            <div className="small rail-gap">{s.rail.count(cards.length, waiting)}</div>
            <div className="rail-gap-lg">
              <div className="stat"><span><i className="sw-urgent" />{s.rail.overdue}</span><b>{by("overdue")}</b></div>
              <div className="stat"><span><i className="sw-soon" />{s.rail.soon}</span><b>{by("soon")}</b></div>
              <div className="stat"><span><i className="sw-later" />{s.rail.later}</span><b>{by("later")}</b></div>
              <div className="stat"><span><i className="sw-none" />{s.rail.none}</span><b>{by("none")}</b></div>
            </div>
            {upcoming !== undefined && (
              <div className="small rail-gap-lg">
                {s.rail.next}: {when(new Date(upcoming).toISOString(), now)}
              </div>
            )}
          </div>
          <div className="panel">
            <h2>{s.rail.manager}</h2>
            <div className="rail-manager">
              <span className={`dot${manager.online ? "" : " off"}`} aria-hidden="true" />
              {manager.online === null ? s.rail.unknown : manager.online ? s.rail.online : s.rail.offline}
            </div>
            {(manager.last_drain || workers !== null) && (
              <div className="small rail-gap">
                {[manager.last_drain ? s.rail.lastDrain(ago(manager.last_drain, now)) : null, workers !== null ? s.rail.workers(workers) : null].filter(Boolean).join(" · ")}
              </div>
            )}
            <div className="small rail-gap-lg">{s.rail.managerNote}</div>
          </div>
        </aside>
      </div>
    </section>
  );
}
