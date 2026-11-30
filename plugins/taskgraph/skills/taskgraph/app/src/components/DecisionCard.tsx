import { Fragment, useEffect, useReducer, useRef, type ReactNode } from "react";
import { graphUrl, type AnswerBody, type AnswerReply, type Card as CardData, type Winner } from "@/lib/api";
import { useAnnounce } from "@/lib/announce";
import { Markdown } from "@/lib/markdown";
import { ago, hhmm, parse, when } from "@/lib/time";
import { s } from "@/strings";
import { DueChip } from "./DueChip";
import { ArrowIcon, CheckIcon, CheckSmall, Chevron, ClockWarn, FileIcon, InfoCircle, LockIcon, TriangleWarn } from "./Icons";
import { Button } from "./ui/button";
import { Card, CardContent, CardFooter } from "./ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "./ui/collapsible";
import { RadioGroup, RadioGroupItem } from "./ui/radio-group";
import { Textarea } from "./ui/textarea";

export const MAX_CUSTOM = 4000;
const WARN_AT = 3600;
const SHOWN_BLOCKS = 3;

interface State {
  choice: string | null;
  note: string;
  custom: string;
  phase: "idle" | "sending" | "done";
  reply: AnswerReply | null;
  sent: { choice: string; override: boolean } | null;
  error: string | null;
  leaving: boolean;
}

type Action =
  | { type: "choose"; choice: string }
  | { type: "cancel" }
  | { type: "note"; text: string }
  | { type: "custom"; text: string }
  | { type: "sending" }
  | { type: "done"; reply: AnswerReply; sent: State["sent"] }
  | { type: "error"; error: string }
  | { type: "leave" };

const start: State = { choice: null, note: "", custom: "", phase: "idle", reply: null, sent: null, error: null, leaving: false };

function reduce(state: State, action: Action): State {
  switch (action.type) {
    case "choose":
      return { ...state, choice: action.choice, error: null };
    case "cancel":
      return { ...start };
    case "note":
      return { ...state, note: action.text };
    case "custom":
      return { ...state, custom: action.text, error: null };
    case "sending":
      return { ...state, phase: "sending", error: null };
    case "done":
      return { ...state, phase: "done", reply: action.reply, sent: action.sent };
    case "error":
      return { ...state, phase: "idle", error: action.error };
    case "leave":
      return { ...state, leaving: true };
  }
}

export interface DecisionCardProps {
  card: CardData;
  project: string;
  now: number;
  focused?: boolean;
  onAnswer: (id: number, body: AnswerBody) => Promise<AnswerReply>;
  onSettled?: (card: CardData) => void;
  onLeave?: (id: number) => void;
  leaveAfterMs?: number;
}

function whoOf(via: Winner["via"]): string {
  return via === "manager" ? s.who.manager : via === "page" ? `${s.who.you} ${s.who.page}` : via === "cli" ? s.who.cli : via === "default" ? s.who.default : s.who.other;
}

function excerpt(text: string, max = 120): string {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length > max ? `${flat.slice(0, max)}…` : flat;
}

export function DecisionCard({ card, project, now, focused, onAnswer, onSettled, onLeave, leaveAfterMs = 4000 }: DecisionCardProps) {
  const [st, dispatch] = useReducer(reduce, start);
  const announce = useAnnounce();
  const customRef = useRef<HTMLTextAreaElement>(null);
  const ref = useRef<HTMLElement>(null);
  const qid = `q${card.id}`;
  const optionOf = (key: string | null) => card.options.find((o) => o.key === key);
  const labelOf = (key: string | null) => (key === "custom" ? s.card.ownAnswer : optionOf(key)?.label ?? key ?? "");
  const busy = st.phase === "sending";
  const done = st.phase === "done";
  const customLength = st.custom.length;
  const customOver = customLength > MAX_CUSTOM;
  const customEmpty = st.custom.trim().length === 0;
  const readOnly = !card.answerable;

  useEffect(() => {
    if (st.choice === "custom") customRef.current?.focus({ preventScroll: true });
  }, [st.choice]);

  const reply = st.reply;
  const conflict = done && reply !== null && (reply.state === "already_decided" || reply.state === "defaulted");
  const closing = done && !conflict;

  useEffect(() => {
    if (!done || !reply) return;
    onSettled?.(card);
    announce(announcement(card, reply, st.sent, labelOf));
    if (!closing) return;
    const first = setTimeout(() => dispatch({ type: "leave" }), leaveAfterMs);
    const second = setTimeout(() => onLeave?.(card.id), leaveAfterMs + 380);
    return () => {
      clearTimeout(first);
      clearTimeout(second);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [done, reply, closing]);

  useEffect(() => {
    if (focused) ref.current?.scrollIntoView?.({ block: "start", behavior: "auto" });
  }, [focused]);

  async function send(override: boolean) {
    const choice = override && st.sent ? st.sent.choice : st.choice;
    if (!choice) return;
    const body: AnswerBody =
      choice === "custom" ? { choice, custom: st.custom.trim() } : { choice, ...(st.note.trim() ? { note: st.note.trim() } : {}) };
    if (override) body.override = true;
    dispatch({ type: "sending" });
    const got = await onAnswer(card.id, body);
    if (got.state === "recorded" || got.state === "already_decided" || got.state === "defaulted" || got.state === "closed") {
      dispatch({ type: "done", reply: got, sent: { choice, override } });
    } else {
      dispatch({ type: "error", error: errorText(got) });
    }
  }

  const sendDisabled = busy || (st.choice === "custom" && (customEmpty || customOver));
  const active = st.choice !== null || done;
  const asked = card.asked_by;
  const askedWho = asked?.session ? (asked.session === "manager" ? "Manager" : asked.session) : null;
  const dueMs = parse(card.due_at);
  const defaultNote = card.default === "hold" ? s.card.holds : card.default ? (dueMs !== null && dueMs <= now ? s.card.defaultNow(card.default) : s.card.defaultAt(card.default)) : null;
  const askedParts: ReactNode[] = [];
  if (askedWho) askedParts.push(s.card.askedBy(askedWho));
  if (asked?.task != null) askedParts.push(<span key="from">{s.card.from} <a href={graphUrl(project, asked.task)}>#{asked.task}</a></span>);
  if (asked?.at) askedParts.push(when(asked.at, now));
  if (defaultNote) askedParts.push(defaultNote);

  return (
    <Card
      ref={ref}
      className={[active ? "active" : "", st.leaving ? "leaving" : "", focused ? "focused" : ""].join(" ").trim()}
      aria-labelledby={qid}
      data-id={card.id}
    >
      <CardContent>
        <div className="meta-row">
          <DueChip card={card} now={now} />
          <span className="id">#{card.id}</span>
          {card.blocks_open > 0 && (
            <span className="impact">
              {s.card.blocks} <b>{card.blocks_open}</b> {s.card.blocksCount(card.blocks_open)}
            </span>
          )}
        </div>
        <h2 className="q" id={qid} lang={card.lang}>
          {card.title}
        </h2>
        {askedParts.length > 0 && (
          <p className="asked">
            {askedParts.map((part, n) => (
              <Fragment key={n}>
                {n > 0 && " · "}
                {part}
              </Fragment>
            ))}
          </p>
        )}

        {readOnly ? (
          <ul className="opts" aria-label={s.card.choose(card.id)}>
            {card.options.map((o) => (
              <li key={o.key} className={`opt static${o.key === card.recommended ? " is-rec" : ""}`}>
                <span className="radio" aria-hidden="true" />
                <OptionBody option={o} card={card} lang={card.lang} />
              </li>
            ))}
          </ul>
        ) : (
          <RadioGroup
            aria-labelledby={qid}
            value={st.choice ?? ""}
            onValueChange={(choice) => dispatch({ type: "choose", choice })}
            disabled={busy || done}
          >
            {card.options.map((o) => (
              <RadioGroupItem key={o.key} value={o.key} className={o.key === card.recommended ? "is-rec" : ""}>
                <span className="radio" aria-hidden="true" />
                <OptionBody option={o} card={card} lang={card.lang} />
              </RadioGroupItem>
            ))}
            <RadioGroupItem value="custom" className="other">
              <span className="radio" aria-hidden="true" />
              <span>
                <span className="opt-top">
                  <span className="label">{s.card.other}</span>
                </span>
                <span className="detail">{card.options.length ? s.card.otherHint : s.card.noOptions}</span>
              </span>
            </RadioGroupItem>
          </RadioGroup>
        )}

        {card.long_term && (
          <div className="lt" lang={card.lang}>
            <b lang="en">{s.card.longTerm}</b>
            {card.long_term}
          </div>
        )}

        {card.blocks.length > 0 && (
          <div className="blocks">
            <span className="lbl">{s.card.blocks}</span>
            {card.blocks.slice(0, SHOWN_BLOCKS).map((b) => (
              <a key={b.id} className="tchip" href={graphUrl(project, b.id)}>
                <b>#{b.id}</b>
                <span lang={card.lang}>{b.title}</span>
              </a>
            ))}
            {card.blocks_open > SHOWN_BLOCKS && (
              <span className="tchip">
                <b>{s.card.more(card.blocks_open - SHOWN_BLOCKS)}</b>
                <span>{s.card.moreWord}</span>
              </span>
            )}
          </div>
        )}

        {(card.context || card.evidence.length > 0) && (
          <Collapsible className="ctx">
            <CollapsibleTrigger className="ctx-trigger">
              <Chevron />
              {s.card.context}
            </CollapsibleTrigger>
            <CollapsibleContent className="ctx-body" lang={card.lang}>
              {card.context && <Markdown text={card.context} />}
              {card.evidence.length > 0 && (
                <ul className="ev" lang="en">
                  {card.evidence.map((e, n) => (
                    <li key={n}>
                      {/^https?:\/\//.test(e.ref) ? (
                        <a href={e.ref} target="_blank" rel="noopener noreferrer">
                          <ArrowIcon />
                          {e.label}
                        </a>
                      ) : (
                        <span className="ref" title={e.ref}>
                          <FileIcon />
                          {e.label}
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </CollapsibleContent>
          </Collapsible>
        )}
      </CardContent>

      {readOnly && (
        <CardFooter>
          <div className="readonly">
            <LockIcon />
            <div>
              <b>{s.readOnly.title}</b>
              {s.readOnly.body(card.read_only, card.id)}
            </div>
          </div>
        </CardFooter>
      )}

      {!readOnly && st.choice !== null && !done && (
        <CardFooter>
          {st.choice === "custom" ? (
            <>
              <div className="custom-lbl">
                <label htmlFor={`custom-${card.id}`}>
                  {s.card.yourAnswer} <span className="req">{s.card.required}</span>
                </label>
                <span className={`count${customOver ? " over" : ""}`} aria-live="polite">
                  {customLength >= WARN_AT ? s.card.counter(customLength, MAX_CUSTOM) : ""}
                </span>
              </div>
              <Textarea
                ref={customRef}
                id={`custom-${card.id}`}
                className="custom"
                required
                aria-required="true"
                aria-invalid={customOver}
                aria-describedby={`hint-${card.id}${customOver ? ` over-${card.id}` : ""}`}
                placeholder={s.card.customPlaceholder}
                lang={card.lang}
                value={st.custom}
                readOnly={busy}
                onChange={(e) => dispatch({ type: "custom", text: e.target.value })}
              />
              {customOver && (
                <div className="form-error" id={`over-${card.id}`}>
                  {s.card.tooLong(customLength, MAX_CUSTOM)}
                </div>
              )}
              <div className="hint" id={`hint-${card.id}`}>
                <InfoCircle />
                <span>{s.card.customHint}</span>
              </div>
            </>
          ) : (
            <>
              <label className="sr" htmlFor={`note-${card.id}`}>
                {s.card.note}
              </label>
              <Textarea
                id={`note-${card.id}`}
                placeholder={s.card.note}
                lang={card.lang}
                value={st.note}
                readOnly={busy}
                onChange={(e) => dispatch({ type: "note", text: e.target.value })}
              />
            </>
          )}
          {st.error && (
            <div className="form-error" role="alert">
              {st.error}
            </div>
          )}
          <div className="actions">
            <Button disabled={busy} onClick={() => dispatch({ type: "cancel" })}>
              {s.common.cancel}
            </Button>
            <Button variant="default" disabled={sendDisabled} onClick={() => void send(false)}>
              {busy ? (
                <>
                  <span className="spin" aria-hidden="true" />
                  {s.card.sending}
                </>
              ) : st.choice === "custom" ? (
                s.card.answerCustom
              ) : (
                s.card.answer(st.choice)
              )}
            </Button>
          </div>
        </CardFooter>
      )}

      {done && reply && (
        <CardFooter>
          <Result card={card} reply={reply} sent={st.sent} labelOf={labelOf} now={now} busy={busy} onOverride={() => void send(true)} />
        </CardFooter>
      )}
    </Card>
  );
}

function OptionBody({ option, card, lang }: { option: CardData["options"][number]; card: CardData; lang: string }) {
  return (
    <span>
      <span className="opt-top">
        <span className="key">{option.key}</span>
        <span className="label" lang={lang}>
          {option.label}
        </span>
        {option.key === card.recommended && (
          <span className="pill pill-rec">
            <CheckSmall />
            {s.card.recommended}
          </span>
        )}
        {option.key === card.default && <span className="pill pill-def">{s.card.default}</span>}
      </span>
      {option.detail && (
        <span className="detail" lang={lang}>
          {option.detail}
        </span>
      )}
    </span>
  );
}

function errorText(reply: AnswerReply): string {
  if (reply.code === "csrf") return s.result.csrf;
  if (reply.code === "network" || reply.http_status === 0) return s.result.network;
  if (reply.state === "refused" && reply.message) return reply.message;
  return s.result.failed;
}

function announcement(card: CardData, reply: AnswerReply, sent: State["sent"], labelOf: (k: string | null) => string): string {
  if (reply.state === "closed") return `${s.result.closed}. ${s.result.closedBody(card.id)}`;
  if (reply.state === "recorded") {
    if (sent?.override) return s.result.override(labelOf(sent.choice));
    const tail = reply.needs_replan ? s.result.replan : reply.delivery === "socket" ? s.result.delivered : s.result.offline;
    return s.result.announceRecorded(card.id, tail);
  }
  return s.result.already(whoOf(reply.winner?.via ?? null), "", labelOf(reply.winner?.choice ?? null));
}

function Result({ card, reply, sent, labelOf, now, busy, onOverride }: {
  card: CardData;
  reply: AnswerReply;
  sent: State["sent"];
  labelOf: (key: string | null) => string;
  now: number;
  busy: boolean;
  onOverride: () => void;
}) {
  const choice = sent?.choice ?? "";
  const mine = choice === "custom" ? s.card.ownAnswer : choice;
  if (reply.state === "closed") {
    return (
      <div className="result bad" role="status">
        <span className="ic">
          <TriangleWarn />
        </span>
        <div>
          <h3>{s.result.closed}</h3>
          <p>{s.result.closedBody(card.id)}</p>
        </div>
      </div>
    );
  }
  if (reply.state === "already_decided" || reply.state === "defaulted") {
    const w = reply.winner;
    const what = w?.choice === "custom" ? `“${excerpt(w.custom ?? "")}”` : w?.choice ?? "";
    const label = w?.choice && w.choice !== "custom" ? labelOf(w.choice) : "";
    const t = w?.at ?? null;
    const heading =
      reply.state === "defaulted"
        ? s.result.defaulted(hhmm(t), what)
        : s.result.already(whoOf(w?.via ?? null), ago(t, now), what);
    return (
      <div className="result bad" role="status">
        <span className="ic">
          <TriangleWarn />
        </span>
        <div>
          <h3>{heading}</h3>
          <p lang={card.lang}>
            {label ? `“${label}” · ` : ""}
            {s.result.notRecorded(choice === "custom" ? s.card.ownAnswer : `Your answer ${choice}`)}
          </p>
          <Button disabled={busy} onClick={onOverride}>
            {busy ? <span className="spin" aria-hidden="true" /> : null}
            {s.result.sendOverride(choice === "custom" ? s.card.ownAnswer : choice)}
          </Button>
        </div>
      </div>
    );
  }
  if (sent?.override) {
    return (
      <div className="result warn" role="status">
        <span className="ic">
          <ClockWarn />
        </span>
        <div>
          <h3>{s.result.override(mine)}</h3>
          <p>{s.result.overrideBody}</p>
        </div>
      </div>
    );
  }
  const online = reply.delivery === "socket";
  const replan = reply.needs_replan;
  const tone = replan || !online ? "warn" : "ok";
  return (
    <div className={`result ${tone}`} role="status">
      <span className="ic">{tone === "ok" ? <CheckIcon /> : replan ? <CheckIcon /> : <ClockWarn />}</span>
      <div>
        <h3>
          {s.result.recorded(mine)}
          {!replan && choice !== "custom" && (
            <>
              {" · "}
              <span lang={card.lang}>{labelOf(choice)}</span>
            </>
          )}
        </h3>
        <p>
          {replan ? s.result.replan : s.result.released} {online ? s.result.delivered : s.result.offline}
        </p>
        <div className="steps">
          <span className="step on">✓ {s.result.stepRecorded}</span>
          {online ? <span className="step on">✓ {s.result.stepDelivered}</span> : <span className="step wait">◷ {s.result.stepDrain}</span>}
          {replan && <span className="step wait">◷ {s.result.stepReplan}</span>}
        </div>
      </div>
    </div>
  );
}
