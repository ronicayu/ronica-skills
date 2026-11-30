import { useState } from "react";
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
      <div className={`custom-text${long && !all ? " clamp" : ""}`} lang={lang}>
        {text}
      </div>
      {long && (
        <button type="button" className="linkbtn" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? s.common.showLess : s.common.showAll}
        </button>
      )}
    </>
  );
}

function Progress({ row }: { row: HistoryRow }) {
  if (row.needs_replan) {
    const ids = row.blocks.map((b) => `#${b.id}`).join(", ");
    return <span className="wait">◷ {ids ? s.history.waitingReplan(ids) : s.history.waitingReplanNone}</span>;
  }
  if (row.picked_up_at) return <span className="ok">✓ {s.history.pickedUp(hhmm(row.picked_up_at))}</span>;
  if (row.via === "page") {
    return row.delivery === "socket" ? <span className="ok">✓ {s.history.delivered}</span> : <span className="wait">◷ {s.history.waitingDrain}</span>;
  }
  return null;
}

export function History({ rows, now }: { rows: HistoryRow[]; now: number }) {
  if (rows.length === 0) return <div className="hist"><div className="hist-empty">{s.decisions.emptyHistory}</div></div>;
  return (
    <div className="hist">
      {rows.map((row) => (
        <div className="hrow" key={row.id} data-id={row.id}>
          <div className="hq" lang={row.lang}>
            {row.title}
          </div>
          <div className="hans">
            {row.choice === "custom" ? (
              <span className="tag tag-custom">{s.history.own}</span>
            ) : (
              <span className="choice-tag">
                <span className="key">{row.choice}</span>
                {row.label && <span lang={row.lang}>{row.label}</span>}
              </span>
            )}
            {row.outcome === "defaulted" && <span className="tag tag-default">{s.history.defaulted}</span>}
            {row.outcome === "overridden" && <span className="tag tag-override">{s.history.overridden}</span>}
            {row.choice === "custom" && row.needs_replan && <span className="tag tag-replan">{s.history.replan}</span>}
            {row.choice === "custom" && row.replanned_at && <span className="tag tag-done">{s.history.replanned}</span>}
          </div>
          {row.custom && <CustomText text={row.custom} lang={row.lang} />}
          {row.note && (
            <div className="small" lang={row.lang}>
              {row.note}
            </div>
          )}
          {row.override && (
            <div className="small" lang={row.lang}>
              {s.history.override(row.override.choice === "custom" ? (row.override.custom ?? "") : `${row.override.choice}${row.override.label ? ` · ${row.override.label}` : ""}`)}
            </div>
          )}
          <div className="hmeta">
            <span>#{row.id}</span>
            <span>{s.history.answeredBy(actor(row), viaText(row.via), when(row.at, now))}</span>
            <Progress row={row} />
          </div>
        </div>
      ))}
    </div>
  );
}
