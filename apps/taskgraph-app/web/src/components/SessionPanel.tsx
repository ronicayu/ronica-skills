import { Fragment, useEffect, useRef, type ReactNode } from "react";
import type { Proof, Session, TailItem } from "@/lib/api";
import { ago, hhmm } from "@/lib/time";
import { cn } from "@/lib/utils";
import { s } from "@/strings";
import { ChevronRight, ExternalLink, FileText } from "lucide-react";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "./ui/collapsible";

export const termEmpty = "border-t border-term-line bg-term px-4 py-3 text-sm text-muted-foreground";
const MARK = /(\[redacted:[A-Za-z-]+\]|\[file content hidden\])/g;

// The provider redacts; the page only shows its markers in a quiet chip. Text is never HTML.
function marked(text: string): ReactNode {
  return text.split(MARK).map((part, n) =>
    n % 2 ? (
      <i key={n} className="red rounded-[4px] bg-accent px-1 text-muted-foreground not-italic">
        {part}
      </i>
    ) : (
      <Fragment key={n}>{part}</Fragment>
    ),
  );
}

const line = "ln grid grid-cols-[44px_minmax(0,1fr)] gap-2 py-[3px] pr-4 pl-2";
const text = "min-w-0 [overflow-wrap:anywhere]";

function Line({ item }: { item: TailItem }) {
  const time = (
    <time dateTime={item.at} className="pt-px text-right font-mono text-[11px] text-faint">
      {hhmm(item.at)}
    </time>
  );
  switch (item.kind) {
    case "tool":
      return (
        <div className={`${line} tool`}>
          {time}
          <div className={`t ${text} font-mono text-[12.5px] text-muted-foreground`}>
            <b className="font-semibold text-primary">{item.tool}</b> {marked(item.text)}
          </div>
        </div>
      );
    case "result":
      return (
        <div className={`${line} res${item.error ? " err" : ""}`}>
          {time}
          <div className={cn("t", text, "rounded-md px-2 py-1 font-mono text-xs whitespace-pre-wrap", item.error ? "bg-urgent-soft text-urgent" : "bg-muted text-muted-foreground")}>
            {marked(item.text)}
            {item.cut ? <span className="cut italic"> … {item.cut.toLocaleString("en")} chars cut</span> : null}
          </div>
        </div>
      );
    case "user":
      return (
        <div className={`${line} usr`}>
          {time}
          <div className={`t ${text} text-violet`}>{marked(item.text)}</div>
        </div>
      );
    case "system":
      return (
        <div className={`${line} sys`}>
          {time}
          <div className={`t ${text} text-xs text-faint italic`}>{marked(item.text)}</div>
        </div>
      );
    default:
      return (
        <div className={`${line} txt`}>
          {time}
          <div className={`t ${text}`}>{marked(item.text)}</div>
        </div>
      );
  }
}

// Newest line at the bottom. A new poll keeps the scroll position, unless the reader was at the bottom.
function Tail({ items, label }: { items: TailItem[]; label: string }) {
  const box = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  useEffect(() => {
    const el = box.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [items]);
  return (
    <div
      ref={box}
      className="term max-h-[360px] overflow-auto border-t border-term-line bg-term pt-2.5 pb-3 text-[13px] leading-[19px]"
      role="log"
      aria-live="off"
      aria-label={label}
      tabIndex={0}
      onScroll={(e) => {
        const el = e.currentTarget;
        stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
      }}
    >
      {items.map((item, n) => (
        <Line key={`${item.at}-${n}`} item={item} />
      ))}
    </div>
  );
}

const refClass = "inline-flex items-center gap-1.5 font-mono text-[13px] [overflow-wrap:anywhere]";

function fileName(ref: string): string {
  return ref.split("/").filter(Boolean).pop() ?? ref;
}

// A ref is a link only when it starts with https://. Any other ref is text: the page embeds nothing and serves no file.
function ProofRef({ target }: { target: string }) {
  return /^https:\/\//.test(target) ? (
    <a href={target} target="_blank" rel="noopener noreferrer" className={`${refClass} no-underline hover:underline`}>
      <ExternalLink className="size-3.5 flex-none" />
      {target}
      <span className="sr-only"> ({s.live.openLink})</span>
    </a>
  ) : (
    <span className={`ref ${refClass}`} title={target}>
      <FileText className="size-3.5 flex-none" />
      {fileName(target)}
    </span>
  );
}

export function ProofBlock({ proof }: { proof: Proof }) {
  return (
    <section className="proof border-t px-4 py-3" aria-label={s.live.proof} data-proof>
      <h2 className="mb-2 flex flex-wrap items-baseline gap-2 text-xs font-semibold text-foreground">
        {s.live.proof}
        <span className="font-normal text-muted-foreground">{s.live.proofFrom(proof.status, proof.row)}</span>
      </h2>
      <ul className="flex flex-col gap-2 text-sm">
        {proof.items.map((item, n) => (
          <li key={n} className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
            <Badge variant="secondary" className="h-[22px] rounded-md px-2 font-mono text-[11px]" data-kind={item.kind}>
              {item.kind}
            </Badge>
            <span className="min-w-0 [overflow-wrap:anywhere]">{item.text}</span>
            {item.ref && <ProofRef target={item.ref} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function SessionPanel({ session, taskId, now, defaultOpen = false, showProof = true }: { session: Session; taskId: number; now: number; defaultOpen?: boolean; showProof?: boolean }) {
  const tail = session.tail ?? [];
  const hidden = s.live.hidden(session.skipped?.sidechain ?? 0, session.skipped?.thinking ?? 0);
  const who = [session.role, session.name].filter(Boolean).join(" ");
  return (
    <>
    {showProof && session.proof && session.proof.items.length > 0 && <ProofBlock proof={session.proof} />}
    <Collapsible className="border-t" defaultOpen={defaultOpen}>
      <CollapsibleTrigger asChild>
        <Button
          variant="ghost"
          className="group h-auto min-h-11 w-full flex-wrap justify-start gap-2 rounded-none px-4 py-1 text-left text-xs font-normal whitespace-normal text-muted-foreground focus-visible:ring-inset"
        >
          <ChevronRight className="transition-transform group-data-[state=open]:rotate-90" />
          <b className="font-semibold text-foreground">{s.live.transcript}</b>
          {who && <span>{who}</span>}
          {tail.length > 0 && <span>{s.live.last(tail.length)}</span>}
          {session.last_write && <span>{s.live.lastWrite(ago(session.last_write, now))}</span>}
          {hidden && <span className="ml-auto">{hidden}</span>}
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent>
        {session.transcript === "none" ? (
          <div className={termEmpty}>{s.live.otherMachine}</div>
        ) : session.transcript === "unreadable" ? (
          <div className={termEmpty}>{s.live.unreadable}</div>
        ) : tail.length === 0 ? (
          <div className={termEmpty}>{s.live.emptyTail}</div>
        ) : (
          <Tail items={tail} label={s.live.log(taskId)} />
        )}
      </CollapsibleContent>
    </Collapsible>
    </>
  );
}
