import { Fragment, useEffect, useReducer, useRef, type ReactNode } from "react";
import { graphUrl, type AnswerBody, type AnswerReply, type Card as CardData, type Winner } from "@/lib/api";
import { useAnnounce } from "@/lib/announce";
import { ago, hhmm, parse, when } from "@/lib/time";
import { s } from "@/strings";
import { DueChip } from "./DueChip";
import { Description } from "./Description";
import { Check, ChevronRight, ClockAlert, ExternalLink, FileText, Info, LoaderCircle, Lock, TriangleAlert } from "lucide-react";
import { tone } from "@/lib/tone";
import { cn } from "@/lib/utils";
import { btn, btnOutline } from "./parts";
import { Alert, AlertDescription } from "./ui/alert";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card, CardContent, CardFooter } from "./ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "./ui/collapsible";
import { RadioGroup, RadioGroupItem } from "./ui/radio-group";
import { Separator } from "./ui/separator";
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
  const ref = useRef<HTMLDivElement>(null);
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
      className={cn(
        "gap-0 overflow-hidden py-0 shadow-(--shadow) transition-[box-shadow,border-color,opacity,transform] motion-reduce:transform-none motion-reduce:transition-none",
        active && "border-primary-line shadow-(--shadow-lift)",
        focused && "border-primary",
        st.leaving && "-translate-y-1.5 scale-[.99] opacity-0",
      )}
      aria-labelledby={qid}
      data-id={card.id}
    >
      <CardContent className="px-4 pt-4 last:pb-4 min-[600px]:px-[22px] min-[600px]:pt-5">
        <div className="mb-2.5 flex flex-wrap items-center gap-2">
          <DueChip card={card} now={now} />
          <span className="text-xs font-semibold text-muted-foreground">#{card.id}</span>
          {card.blocks_open > 0 && (
            <span className="impact ml-auto text-xs whitespace-nowrap text-muted-foreground">
              {s.card.blocks} <b className="text-foreground">{card.blocks_open}</b> {s.card.blocksCount(card.blocks_open)}
            </span>
          )}
        </div>
        <h2 className="mb-1 text-lg leading-[26px] font-semibold tracking-[.005em]" id={qid} lang={card.lang}>
          {card.title}
        </h2>
        {askedParts.length > 0 && (
          <p className="mb-3.5 text-xs text-muted-foreground [&_a]:text-inherit [&_a]:underline [&_a]:decoration-input [&_a]:underline-offset-2">
            {askedParts.map((part, n) => (
              <Fragment key={n}>
                {n > 0 && " · "}
                {part}
              </Fragment>
            ))}
          </p>
        )}

        {card.description && <Description text={card.description} lang={card.lang} className="mb-3.5" />}

        {readOnly ? (
          <ul className="flex flex-col gap-2" aria-label={s.card.choose(card.id)}>
            {card.options.map((o) => (
              <li key={o.key} className={cn(row, "cursor-default", o.key === card.recommended && "border-recommended-line")}>
                <span className="mt-px size-[22px] flex-none rounded-full border-2 border-input" aria-hidden="true" />
                <OptionBody option={o} card={card} lang={card.lang} />
              </li>
            ))}
          </ul>
        ) : (
          <RadioGroup
            className="gap-2"
            aria-labelledby={qid}
            value={st.choice ?? ""}
            onValueChange={(choice) => dispatch({ type: "choose", choice })}
            disabled={busy || done}
          >
            {card.options.map((o) => (
              <label key={o.key} className={cn(row, choosable, o.key === card.recommended && "border-recommended-line")}>
                <RadioGroupItem value={o.key} className={radio} />
                <OptionBody option={o} card={card} lang={card.lang} />
              </label>
            ))}
            {!card.approval && (
              <label className={cn(row, choosable, "border-dashed has-data-[state=checked]:border-solid")}>
                <RadioGroupItem value="custom" className={radio} />
                <span className="min-w-0">
                  <span className="flex flex-wrap items-baseline gap-2">
                    <span className="text-base leading-[22px] font-medium">{s.card.other}</span>
                  </span>
                  <span className="mt-0.5 block text-sm leading-5 text-muted-foreground">{card.options.length ? s.card.otherHint : s.card.noOptions}</span>
                </span>
              </label>
            )}
          </RadioGroup>
        )}

        {card.long_term && (
          <div className="lt mt-3.5 rounded-r-sm border-l-[3px] border-recommended bg-recommended-soft px-3 py-2.5 text-sm leading-5" lang={card.lang}>
            <b lang="en" className="mb-0.5 block text-[11px] font-bold tracking-[.06em] text-recommended uppercase">
              {s.card.longTerm}
            </b>
            {card.long_term}
          </div>
        )}

        {card.blocks.length > 0 && (
          <div className="mt-3.5 flex flex-wrap items-center gap-1.5">
            <span className="mr-0.5 text-xs text-muted-foreground">{s.card.blocks}</span>
            {card.blocks.slice(0, SHOWN_BLOCKS).map((b) => (
              <Badge key={b.id} variant="secondary" className={cn(chip, "tchip [a&]:hover:border-input [a&]:hover:bg-muted")} asChild>
                <a href={graphUrl(project, b.id)}>
                  <b className="font-bold text-muted-foreground">#{b.id}</b>
                  <span className="truncate" lang={card.lang}>
                    {b.title}
                  </span>
                </a>
              </Badge>
            ))}
            {card.blocks_open > SHOWN_BLOCKS && (
              <Badge variant="secondary" className={cn(chip, "tchip")}>
                <b className="font-bold text-muted-foreground">{s.card.more(card.blocks_open - SHOWN_BLOCKS)}</b>
                <span>{s.card.moreWord}</span>
              </Badge>
            )}
          </div>
        )}

        {card.evidence.length > 0 && (
          <Collapsible className="-mx-4 mt-3.5 border-t min-[600px]:-mx-[22px]">
            <CollapsibleTrigger asChild>
              <Button
                variant="ghost"
                className="group h-11 w-full justify-start rounded-none px-4 text-sm font-medium text-muted-foreground focus-visible:ring-inset min-[600px]:px-[22px]"
              >
                <ChevronRight className="transition-transform group-data-[state=open]:rotate-90" />
                {s.card.evidence}
              </Button>
            </CollapsibleTrigger>
            <CollapsibleContent className="px-4 pb-4 text-sm leading-[22px] min-[600px]:px-[22px] min-[600px]:pb-[18px]" lang={card.lang}>
              {card.evidence.length > 0 && (
                <ul className="ev flex flex-col gap-1.5" lang="en">
                  {card.evidence.map((e, n) => (
                    <li key={n}>
                      {/^https?:\/\//.test(e.ref) ? (
                        <a href={e.ref} target="_blank" rel="noopener noreferrer" className={evidence + " no-underline hover:underline"}>
                          <ExternalLink className="size-3.5 flex-none" />
                          {e.label}
                        </a>
                      ) : (
                        <span className={cn("ref", evidence)} title={e.ref}>
                          <FileText className="size-3.5 flex-none" />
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
        <Foot>
          <div className="flex items-start gap-2.5 text-xs leading-[18px] text-muted-foreground">
            <Lock className="mt-px size-4 flex-none" />
            <div>
              <b className="block text-sm font-semibold text-foreground">{s.readOnly.title}</b>
              {s.readOnly.body(card.read_only, card.id)}
            </div>
          </div>
        </Foot>
      )}

      {!readOnly && st.choice !== null && !done && (
        <Foot>
          {st.choice === "custom" ? (
            <>
              <div className="mb-1.5 flex items-baseline justify-between gap-2 text-xs font-semibold">
                <label htmlFor={`custom-${card.id}`}>
                  {s.card.yourAnswer} <span className="font-semibold text-urgent">{s.card.required}</span>
                </label>
                <span className={cn("count font-medium text-muted-foreground", customOver && "font-semibold text-urgent")} aria-live="polite">
                  {customLength >= WARN_AT ? s.card.counter(customLength, MAX_CUSTOM) : ""}
                </span>
              </div>
              <Textarea
                ref={customRef}
                id={`custom-${card.id}`}
                className={cn(field, "min-h-28 border-primary-line")}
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
              {customOver && <FormError id={`over-${card.id}`} role="note">{s.card.tooLong(customLength, MAX_CUSTOM)}</FormError>}
              <div className="mt-2 flex items-start gap-2 text-xs leading-[18px] text-muted-foreground" id={`hint-${card.id}`}>
                <Info className="mt-px size-3.5 flex-none text-soon" />
                <span>{s.card.customHint}</span>
              </div>
            </>
          ) : (
            <>
              <label className="sr-only" htmlFor={`note-${card.id}`}>
                {s.card.note}
              </label>
              <Textarea
                id={`note-${card.id}`}
                className={field}
                placeholder={s.card.note}
                lang={card.lang}
                value={st.note}
                readOnly={busy}
                onChange={(e) => dispatch({ type: "note", text: e.target.value })}
              />
            </>
          )}
          {st.error && <FormError role="alert">{st.error}</FormError>}
          <div className="mt-2.5 flex flex-wrap justify-end gap-2">
            <Button variant="outline" className={btnOutline} disabled={busy} onClick={() => dispatch({ type: "cancel" })}>
              {s.common.cancel}
            </Button>
            <Button className={cn(btn, "flex-auto min-[600px]:min-w-40 min-[600px]:flex-none")} disabled={sendDisabled} onClick={() => void send(false)}>
              {busy ? (
                <>
                  <Spin />
                  {s.card.sending}
                </>
              ) : st.choice === "custom" ? (
                s.card.answerCustom
              ) : (
                s.card.answer(st.choice)
              )}
            </Button>
          </div>
        </Foot>
      )}

      {done && reply && (
        <Foot>
          <Result card={card} reply={reply} sent={st.sent} labelOf={labelOf} now={now} busy={busy} onOverride={() => void send(true)} />
        </Foot>
      )}
    </Card>
  );
}

const row = "flex w-full items-start gap-3 rounded-lg border-[1.5px] border-border bg-card px-3.5 py-3 min-h-[52px]";
const choosable =
  "cursor-pointer text-left transition-colors hover:border-input has-data-[state=checked]:border-primary has-data-[state=checked]:bg-primary-soft has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-primary has-disabled:cursor-default";
const radio = "mt-px size-[22px] border-2 focus-visible:ring-0 data-[state=checked]:border-primary [&_svg]:size-2.5";
const chip = "h-auto min-h-[30px] max-w-full justify-start gap-1.5 rounded-lg border-border bg-muted px-2.5 py-1 font-normal text-foreground";
const evidence = "inline-flex items-center gap-2 font-mono text-[13px] [overflow-wrap:anywhere]";
const field = "min-h-[72px] field-sizing-fixed resize-y bg-card text-sm leading-5 dark:bg-card";

function Foot({ children }: { children: ReactNode }) {
  return (
    <>
      <Separator />
      <CardFooter className="block bg-muted px-4 py-3 min-[600px]:px-[22px] min-[600px]:py-3.5">{children}</CardFooter>
    </>
  );
}

function FormError({ children, ...props }: { children: ReactNode; id?: string; role: "alert" | "note" }) {
  return (
    <Alert variant="destructive" className="mt-2.5 border-transparent bg-urgent-soft px-3 py-2 *:data-[slot=alert-description]:text-urgent" {...props}>
      <AlertDescription className="text-sm leading-5 text-urgent">{children}</AlertDescription>
    </Alert>
  );
}

function Spin() {
  return <LoaderCircle className="animate-spin motion-reduce:animate-none" aria-hidden="true" />;
}

function OptionBody({ option, card, lang }: { option: CardData["options"][number]; card: CardData; lang: string }) {
  return (
    <span className="min-w-0">
      <span className="flex flex-wrap items-baseline gap-2">
        <span className="font-mono text-xs font-bold text-muted-foreground">{option.key}</span>
        <span className="text-base leading-[22px] font-medium" lang={lang}>
          {option.label}
        </span>
        {option.key === card.recommended && (
          <Badge variant="outline" className={cn(pill, "border-recommended-line bg-recommended-soft text-recommended")} data-pill="recommended">
            <Check className="size-2.5 stroke-[3]" />
            {s.card.recommended}
          </Badge>
        )}
        {option.key === card.default && (
          <Badge variant="outline" className={cn(pill, "border-dashed border-input bg-muted text-muted-foreground")} data-pill="default">
            {s.card.default}
          </Badge>
        )}
      </span>
      {option.detail && (
        <span className="mt-0.5 block text-sm leading-5 text-muted-foreground" lang={lang}>
          {option.detail}
        </span>
      )}
    </span>
  );
}

const pill = "h-[22px] gap-1 rounded-md px-2 text-[11px] font-bold tracking-[.02em] uppercase";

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


function ResultBox({ kind, icon, children }: { kind: "ok" | "warn" | "bad"; icon: ReactNode; children: ReactNode }) {
  return (
    <div className={cn("result flex items-start gap-3", kind)} role="status">
      <span className={cn("grid size-8 flex-none place-items-center rounded-full", kind === "ok" ? tone.ok : kind === "warn" ? tone.soon : tone.urgent)}>{icon}</span>
      <div className="min-w-0">{children}</div>
    </div>
  );
}

const heading = "text-sm leading-5 font-semibold [overflow-wrap:anywhere]";
const sub = "mt-0.5 text-xs leading-[18px] text-muted-foreground [overflow-wrap:anywhere]";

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
      <ResultBox kind="bad" icon={<TriangleAlert className="size-4" />}>
        <h3 className={heading}>{s.result.closed}</h3>
        <p className={sub}>{s.result.closedBody(card.id)}</p>
      </ResultBox>
    );
  }
  if (reply.state === "already_decided" || reply.state === "defaulted") {
    const w = reply.winner;
    const what = w?.choice === "custom" ? `“${excerpt(w.custom ?? "")}”` : w?.choice ?? "";
    const label = w?.choice && w.choice !== "custom" ? labelOf(w.choice) : "";
    const t = w?.at ?? null;
    const head =
      reply.state === "defaulted"
        ? s.result.defaulted(hhmm(t), what)
        : s.result.already(whoOf(w?.via ?? null), ago(t, now), what);
    return (
      <ResultBox kind="bad" icon={<TriangleAlert className="size-4" />}>
        <h3 className={heading}>{head}</h3>
        <p className={sub} lang={card.lang}>
          {label ? `“${label}” · ` : ""}
          {s.result.notRecorded(choice === "custom" ? s.card.ownAnswer : `Your answer ${choice}`)}
        </p>
        <Button variant="outline" className={cn(btnOutline, "mt-2.5")} disabled={busy} onClick={onOverride}>
          {busy ? <Spin /> : null}
          {s.result.sendOverride(choice === "custom" ? s.card.ownAnswer : choice)}
        </Button>
      </ResultBox>
    );
  }
  if (sent?.override) {
    return (
      <ResultBox kind="warn" icon={<ClockAlert className="size-4" />}>
        <h3 className={heading}>{s.result.override(mine)}</h3>
        <p className={sub}>{s.result.overrideBody}</p>
      </ResultBox>
    );
  }
  const online = reply.delivery === "socket";
  const replan = reply.needs_replan;
  const kind = replan || !online ? "warn" : "ok";
  const step = "rounded-md bg-card px-2 py-[3px] text-xs font-semibold";
  return (
    <ResultBox kind={kind} icon={kind === "ok" || replan ? <Check className="size-4 stroke-[2.5]" /> : <ClockAlert className="size-4" />}>
      <h3 className={heading}>
        {s.result.recorded(mine)}
        {!replan && choice !== "custom" && (
          <>
            {" · "}
            <span lang={card.lang}>{labelOf(choice)}</span>
          </>
        )}
      </h3>
      <p className={sub}>
        {replan ? s.result.replan : s.result.released} {online ? s.result.delivered : s.result.offline}
      </p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        <Badge variant="outline" className={cn(step, "border-ok/40 text-ok")}>✓ {s.result.stepRecorded}</Badge>
        {online ? (
          <Badge variant="outline" className={cn(step, "border-ok/40 text-ok")}>✓ {s.result.stepDelivered}</Badge>
        ) : (
          <Badge variant="outline" className={cn(step, "border-soon/40 text-soon")}>◷ {s.result.stepDrain}</Badge>
        )}
        {replan && <Badge variant="outline" className={cn(step, "border-soon/40 text-soon")}>◷ {s.result.stepReplan}</Badge>}
      </div>
    </ResultBox>
  );
}
