import { Fragment, useId, useState, type ReactNode } from "react";
import { Link } from "@/components/Link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/registry-button";
import { Description } from "@/components/Description";
import { apiPath, type HistoryRow, type Via } from "@/lib/api";
import { picturesIn } from "@/lib/pictures";
import { hhmm, when } from "@/lib/time";
import { cn } from "@/lib/utils";
import { s } from "@/strings";

function viaText(via: Via): string {
  return via === "page" ? s.who.page : via === "cli" ? s.who.cli : "";
}

function actor(row: HistoryRow): string {
  return row.via === "default" ? s.who.default : row.via === "manager" ? s.who.manager : row.by_you ? s.who.you : s.who.other;
}

function CustomText({ text, lang }: { text: string; lang: string }) {
  const [all, setAll] = useState(false);
  const long = text.split("\n").length > 8 || text.length > 600;
  return (
    <div>
      <div className={cn("whitespace-pre-wrap [overflow-wrap:anywhere]", long && !all && "line-clamp-8")} lang={lang} data-custom>
        {text}
      </div>
      {long && (
        <Button variant="link" size="sm" className="px-0" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? s.common.showLess : s.common.showAll}
        </Button>
      )}
    </div>
  );
}

function Tag({ tag, className, children }: { tag: string; className?: string; children: ReactNode }) {
  return (
    <Badge variant="secondary" className={className} data-tag={tag}>
      {children}
    </Badge>
  );
}

function Progress({ row, project }: { row: HistoryRow; project: string }) {
  if (row.needs_replan) {
    return (
      <p className="text-warning">
        {row.blocks.length ? (
          <>
            {s.history.waitingReplanTasks}{" "}
            {row.blocks.map((b, n) => (
              <Fragment key={b.id}>
                {n > 0 && ", "}
                <Link to={{ project, view: "plan", id: b.id }} className="underline underline-offset-2">
                  #{b.id}
                </Link>
              </Fragment>
            ))}{" "}
            {s.history.waitingReplanTail}
          </>
        ) : (
          s.history.waitingReplanNone
        )}
      </p>
    );
  }
  if (row.picked_up_at) return <p>{s.history.pickedUp(hhmm(row.picked_up_at))}</p>;
  if (row.via === "page") return <p>{row.delivery === "socket" ? s.history.delivered : s.history.waitingDrain}</p>;
  return null;
}

/** An answered decision: what was asked, and what the answer was. */
export function HistoryDetail({ row, project, now }: { row: HistoryRow; project: string; now: number }) {
  const titleId = useId();
  const over = row.override;
  return (
    <article className="mx-auto grid max-w-6xl gap-x-10 gap-y-6 xl:grid-cols-[minmax(0,1fr)_22rem]" aria-labelledby={titleId} data-answered={row.id}>
      <div className="flex min-w-0 flex-col gap-5">
        <header className="flex flex-col gap-1.5">
          <p className="text-muted-foreground">
            {project} · #{row.id}
          </p>
          <h1 id={titleId} className="font-heading text-2xl font-semibold text-pretty [overflow-wrap:anywhere]" lang={row.lang}>
            {row.title}
          </h1>
        </header>
        {row.description && (
          <Description text={row.description} lang={row.lang} pictures={picturesIn(row.description, row.pictures)} src={(link) => apiPath("picture", project, { task: String(row.id), link })} />
        )}
      </div>
      <div className="flex min-w-0 flex-col gap-3 self-start rounded-lg border bg-card p-4">
        <div className="flex flex-wrap items-center gap-2">
          <b className="font-semibold" lang={row.choice === "custom" ? undefined : row.lang}>
            {row.choice === "custom" ? s.history.own : (row.label ?? row.choice)}
          </b>
          {row.outcome === "defaulted" && <Tag tag="default">{s.history.defaulted}</Tag>}
          {row.outcome === "overridden" && <Tag tag="override" className="bg-warning-subtle text-warning">{s.history.overridden}</Tag>}
          {row.needs_replan && <Tag tag="replan" className="bg-warning-subtle text-warning">{s.history.replan}</Tag>}
          {row.replanned_at && <Tag tag="done" className="bg-success-subtle text-success">{s.history.replanned}</Tag>}
        </div>
        {row.custom && <CustomText text={row.custom} lang={row.lang} />}
        {row.note && (
          <p className="text-muted-foreground" lang={row.lang}>
            {row.note}
          </p>
        )}
        {over && <p lang={row.lang}>{s.history.override(over.choice === "custom" ? (over.custom ?? "") : (over.label ?? over.choice ?? ""))}</p>}
        <div className="flex flex-col gap-1 text-xs text-muted-foreground">
          <p>{s.history.answeredBy(actor(row), viaText(row.via), when(row.at, now))}</p>
          <Progress row={row} project={project} />
        </div>
      </div>
    </article>
  );
}
