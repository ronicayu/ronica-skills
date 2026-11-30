import { Fragment, useEffect, useRef, type ReactNode } from "react";
import type { Session, TailItem } from "@/lib/api";
import { ago, hhmm } from "@/lib/time";
import { s } from "@/strings";
import { Chevron } from "./Icons";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "./ui/collapsible";

const MARK = /(\[redacted:[A-Za-z-]+\]|\[file content hidden\])/g;

// The provider redacts; the page only shows its markers in a quiet chip. Text is never HTML.
function marked(text: string): ReactNode {
  return text.split(MARK).map((part, n) =>
    n % 2 ? (
      <i key={n} className="red">
        {part}
      </i>
    ) : (
      <Fragment key={n}>{part}</Fragment>
    ),
  );
}

function Line({ item }: { item: TailItem }) {
  const time = <time dateTime={item.at}>{hhmm(item.at)}</time>;
  switch (item.kind) {
    case "tool":
      return (
        <div className="ln tool">
          {time}
          <div className="t">
            <b>{item.tool}</b> {marked(item.text)}
          </div>
        </div>
      );
    case "result":
      return (
        <div className={`ln res${item.error ? " err" : ""}`}>
          {time}
          <div className="t">
            {marked(item.text)}
            {item.cut ? <span className="cut"> … {item.cut.toLocaleString("en")} chars cut</span> : null}
          </div>
        </div>
      );
    case "user":
      return (
        <div className="ln usr">
          {time}
          <div className="t">{marked(item.text)}</div>
        </div>
      );
    case "system":
      return (
        <div className="ln sys">
          {time}
          <div className="t">{marked(item.text)}</div>
        </div>
      );
    default:
      return (
        <div className="ln txt">
          {time}
          <div className="t">{marked(item.text)}</div>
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
      className="term"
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

export function SessionPanel({ session, taskId, now, defaultOpen = true }: { session: Session; taskId: number; now: number; defaultOpen?: boolean }) {
  const tail = session.tail ?? [];
  const hidden = s.live.hidden(session.skipped?.sidechain ?? 0, session.skipped?.thinking ?? 0);
  const who = [session.role, session.name].filter(Boolean).join(" ");
  return (
    <Collapsible className="sess" defaultOpen={defaultOpen}>
      <CollapsibleTrigger className="sess-h">
        <Chevron />
        <b>{s.live.transcript}</b>
        {who && <span>{who}</span>}
        {tail.length > 0 && <span>{s.live.last(tail.length)}</span>}
        {session.last_write && <span>{s.live.lastWrite(ago(session.last_write, now))}</span>}
        {hidden && <span className="sp">{hidden}</span>}
      </CollapsibleTrigger>
      <CollapsibleContent>
        {session.transcript === "none" ? (
          <div className="term-empty">{s.live.otherMachine}</div>
        ) : session.transcript === "unreadable" ? (
          <div className="term-empty">{s.live.unreadable}</div>
        ) : tail.length === 0 ? (
          <div className="term-empty">{s.live.emptyTail}</div>
        ) : (
          <Tail items={tail} label={s.live.log(taskId)} />
        )}
      </CollapsibleContent>
    </Collapsible>
  );
}
