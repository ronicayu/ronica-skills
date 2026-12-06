import { Fragment, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Markdown } from "@/lib/markdown";
import { Separator } from "@/components/ui/separator";
import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";
import { tone } from "@/lib/tone";
import type { HistoryRow, Via } from "@/lib/api";
import { hhmm, when } from "@/lib/time";
import { s } from "@/strings";

function viaText(via: Via): string {
  return via === "page" ? s.who.page : via === "cli" ? s.who.cli : via === "manager" ? "via the Manager" : "";
}

function actor(row: HistoryRow): string {
  return row.via === "default" ? s.who.default : row.via === "manager" ? s.who.manager : row.by_you ? s.who.you : s.who.other;
}

function CustomText({ text, lang }: { text: string; lang: string }) {
  const [all, setAll] = useState(false);
  const long = text.split("\n").length > 4 || text.length > 300;
  return (
    <>
      <div
        className={cn("rounded-sm border bg-muted px-3 py-2 text-sm leading-[21px] whitespace-pre-wrap [overflow-wrap:anywhere]", long && !all && "line-clamp-4")}
        lang={lang}
        data-custom
      >
        {text}
      </div>
      {long && (
        <Button variant="link" className="h-6 justify-start p-0 text-xs font-semibold" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? s.common.showLess : s.common.showAll}
        </Button>
      )}
    </>
  );
}

function Tag({ tag, className, children }: { tag: string; className: string; children: string }) {
  return (
    <Badge variant="secondary" className={cn("h-[22px] rounded-md px-2 text-[11px] font-bold tracking-[.02em] uppercase", className)} data-tag={tag}>
      {children}
    </Badge>
  );
}

function Progress({ row }: { row: HistoryRow }) {
  if (row.needs_replan) {
    return (
      <span className="text-soon">
        ◷{" "}
        {row.blocks.length ? (
          <>
            {s.history.waitingReplanTasks}{" "}
            {row.blocks.map((b, n) => (
              <Fragment key={b.id}>
                {n > 0 && ", "}
                <a href={`#/live/${b.id}`} className="underline">
                  #{b.id}
                </a>
              </Fragment>
            ))}{" "}
            {s.history.waitingReplanTail}
          </>
        ) : (
          s.history.waitingReplanNone
        )}
      </span>
    );
  }
  if (row.picked_up_at) return <span className="text-ok">✓ {s.history.pickedUp(hhmm(row.picked_up_at))}</span>;
  if (row.via === "page") {
    return row.delivery === "socket" ? <span className="text-ok">✓ {s.history.delivered}</span> : <span className="text-soon">◷ {s.history.waitingDrain}</span>;
  }
  return null;
}

export function History({ rows, now }: { rows: HistoryRow[]; now: number }) {
  if (rows.length === 0) {
    return <Card className="gap-0 overflow-hidden px-4 py-7 text-center text-sm text-muted-foreground shadow-(--shadow)">{s.decisions.emptyHistory}</Card>;
  }
  return (
    <Card className="gap-0 overflow-hidden py-0 shadow-(--shadow)">
      {rows.map((row, n) => (
        <Fragment key={row.id}>
          {n > 0 && <Separator />}
          <div className="hrow grid grid-cols-[minmax(0,1fr)] gap-1.5 px-4 py-3.5" data-id={row.id}>
          <div className="text-base leading-[22px] font-semibold" lang={row.lang}>
            {row.title}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            {row.choice === "custom" ? (
              <Tag className={tone.violet} tag="custom">{s.history.own}</Tag>
            ) : (
              <Badge variant="secondary" className="gap-1.5 rounded-md bg-primary-soft px-2.5 py-0.5 text-sm font-medium text-foreground">
                <span className="font-mono text-xs font-bold text-primary">{row.choice}</span>
                {row.label && <span lang={row.lang}>{row.label}</span>}
              </Badge>
            )}
            {row.outcome === "defaulted" && <Tag className="border-dashed border-input bg-muted text-muted-foreground" tag="default">{s.history.defaulted}</Tag>}
            {row.outcome === "overridden" && <Tag className={tone.urgent} tag="override">{s.history.overridden}</Tag>}
            {row.choice === "custom" && row.needs_replan && <Tag className={tone.soon} tag="replan">{s.history.replan}</Tag>}
            {row.choice === "custom" && row.replanned_at && <Tag className={tone.ok} tag="done">{s.history.replanned}</Tag>}
          </div>
          {row.description && (
            <Collapsible data-description-row>
              <CollapsibleTrigger asChild>
                <Button variant="ghost" className="group h-8 justify-start px-0 text-xs font-medium text-muted-foreground hover:bg-transparent">
                  <ChevronRight className="transition-transform group-data-[state=open]:rotate-90" />
                  {s.history.description}
                </Button>
              </CollapsibleTrigger>
              <CollapsibleContent className="pb-1 text-xs leading-[18px] text-muted-foreground" lang={row.lang}>
                <Markdown text={row.description} />
              </CollapsibleContent>
            </Collapsible>
          )}
          {row.custom && <CustomText text={row.custom} lang={row.lang} />}
          {row.note && (
            <div className="text-xs text-muted-foreground" lang={row.lang}>
              {row.note}
            </div>
          )}
          {row.override && (
            <div className="text-xs text-muted-foreground" lang={row.lang}>
              {s.history.override(row.override.choice === "custom" ? (row.override.custom ?? "") : `${row.override.choice}${row.override.label ? ` · ${row.override.label}` : ""}`)}
            </div>
          )}
          <div className="flex flex-wrap gap-x-3 gap-y-1.5 text-xs text-muted-foreground">
            <span>#{row.id}</span>
            <span>{s.history.answeredBy(actor(row), viaText(row.via), when(row.at, now))}</span>
            <Progress row={row} />
          </div>
          </div>
        </Fragment>
      ))}
    </Card>
  );
}
