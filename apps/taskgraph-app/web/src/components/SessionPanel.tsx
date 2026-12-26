import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import type { Proof, Session, TailItem } from "@/lib/api";
import { spoken } from "@/lib/live";
import { Markdown } from "@/lib/markdown";
import { ago, hhmm } from "@/lib/time";
import { cn } from "@/lib/utils";
import { s } from "@/strings";
import { ExternalLink, FileText } from "lucide-react";
import { Badge } from "./ui/badge";
import { Button } from "./ui/registry-button";

const MARK = /(\[redacted:[A-Za-z-]+\]|\[file content hidden\])/g;

// The provider redacts; the page only shows its markers in a quiet chip. Text is never HTML.
function marked(text: string): ReactNode {
  return text.split(MARK).map((part, n) =>
    n % 2 ? (
      <i key={n} className="red rounded-sm bg-accent px-1 text-muted-foreground not-italic">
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
    <time dateTime={item.at} className="pt-px text-right font-mono text-xs text-muted-foreground">
      {hhmm(item.at)}
    </time>
  );
  switch (item.kind) {
    case "tool":
      return (
        <div className={`${line} tool`}>
          {time}
          <div className={`t ${text} font-mono text-xs text-muted-foreground`}>
            <b className="font-semibold text-foreground">{item.tool}</b> {marked(item.text)}
          </div>
        </div>
      );
    case "result":
      return (
        <div className={`${line} res${item.error ? " err" : ""}`}>
          {time}
          <div className={cn("t", text, "rounded-md px-2 py-1 font-mono text-xs whitespace-pre-wrap", item.error ? "bg-destructive-subtle text-destructive-text" : "bg-muted text-muted-foreground")}>
            {marked(item.text)}
            {item.cut ? <span className="cut italic"> … {item.cut.toLocaleString("en")} chars cut</span> : null}
          </div>
        </div>
      );
    case "user":
      return (
        <div className={`${line} usr`}>
          {time}
          <div className={`t ${text} text-foreground`}>{marked(item.text)}</div>
        </div>
      );
    case "system":
      return (
        <div className={`${line} sys`}>
          {time}
          <div className={`t ${text} text-xs text-muted-foreground italic`}>{marked(item.text)}</div>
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
      className="term max-h-90 overflow-auto rounded-lg border bg-card py-2 focus-visible:outline-2 focus-visible:outline-focus-ring"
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

const refClass = "inline-flex items-center gap-1.5 [overflow-wrap:anywhere]";

function fileName(ref: string): string {
  return ref.split("/").filter(Boolean).pop() ?? ref;
}

// A ref is a link only when it starts with https://. Any other ref is text: the page embeds nothing and serves no file.
function ProofRef({ target }: { target: string }) {
  return /^https:\/\//.test(target) ? (
    <a href={target} target="_blank" rel="noopener noreferrer" className={`${refClass} text-link underline decoration-link/40 underline-offset-4 hover:decoration-link`}>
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
    <section className="proof" aria-label={s.live.proof} data-proof>
      <h3 className="mb-2 flex flex-wrap items-baseline gap-2 font-medium">
        {s.live.proof}
        <span className="font-normal text-muted-foreground">{s.live.proofFrom(proof.status, proof.row)}</span>
      </h3>
      <ul className="flex flex-col gap-2">
        {proof.items.map((item, n) => (
          <li key={n} className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
            <Badge variant="secondary"  data-kind={item.kind}>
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

/** What one session said, and its log on request. */
export function SessionPanel({ session, taskId, now }: { session: Session; taskId: number; now: number }) {
  const [open, setOpen] = useState(false);
  const tail = session.tail ?? [];
  const said = spoken(session).slice(-3);
  const hidden = s.live.hidden(session.skipped?.sidechain ?? 0, session.skipped?.thinking ?? 0);
  const facts = [session.name, session.started_at ? s.live.started(ago(session.started_at, now)) : null, session.model?.startsWith("<") ? null : session.model].filter(Boolean).join(" · ");
  const gone = session.transcript === "none" ? s.live.otherMachine : session.transcript === "unreadable" ? s.live.unreadable : null;
  return (
    <section className="flex flex-col gap-2" data-session={session.id}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="min-w-0 font-medium [overflow-wrap:anywhere]">
          {session.role === "verifier" ? s.live.checker : s.live.builder}
          {facts && <span className="font-normal text-muted-foreground"> · {facts}</span>}
        </h3>
        {tail.length > 0 && !gone && (
          <Button variant="outline" size="xs" className="pointer-coarse:h-10" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? s.live.hideLog : s.live.showLog}
          </Button>
        )}
      </div>
      {session.detail && <p className="text-muted-foreground">{session.detail}</p>}
      {gone ? (
        <p className="text-muted-foreground">{gone}</p>
      ) : open ? (
        <>
          <Tail items={tail} label={s.live.log(taskId)} />
          {hidden && <p className="text-xs text-muted-foreground">{hidden}</p>}
        </>
      ) : said.length ? (
        said.map((words, n) => (
          <div key={n} className="border-l-2 pl-3 leading-relaxed *:last:mb-0">
            <Markdown text={words} />
          </div>
        ))
      ) : (
        <p className="text-muted-foreground">{s.live.silent}</p>
      )}
    </section>
  );
}
