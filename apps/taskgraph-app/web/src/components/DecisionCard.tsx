import { useEffect, useId, useReducer, useRef, type ReactNode } from "react";
import { ExternalLink, FileText, LoaderCircle } from "lucide-react";
import type { AnswerBody, AnswerReply, Card, Option, Winner } from "@/lib/api";
import { useAnnounce } from "@/lib/announce";
import { apiPath } from "@/lib/api";
import { picturesIn } from "@/lib/pictures";
import { ago, hhmm, parse, when } from "@/lib/time";
import { s } from "@/strings";
import { Description } from "./Description";
import { DueChip } from "./DueChip";
import { Link } from "./Link";
import { Notice } from "./notice";
import { Badge } from "./ui/badge";
import { RadioGroup, RadioGroupItem } from "./ui/radio-group";
import { Button } from "./ui/registry-button";
import { Textarea } from "./ui/registry-textarea";

export const MAX_CUSTOM = 4000;
const WARN_AT = 3600;

/** What the reader has chosen and written, kept while another decision is on screen. */
export interface Draft {
  choice: string | null;
  note: string;
  custom: string;
}

interface State extends Draft {
  phase: "idle" | "sending" | "done";
  reply: AnswerReply | null;
  sent: { choice: string; override: boolean } | null;
  error: string | null;
}

type Action =
  | { type: "write"; draft: Partial<Draft> }
  | { type: "sending" }
  | { type: "done"; reply: AnswerReply; sent: State["sent"] }
  | { type: "error"; error: string };

function reduce(state: State, action: Action): State {
  switch (action.type) {
    case "write":
      return { ...state, ...action.draft, error: null };
    case "sending":
      return { ...state, phase: "sending", error: null };
    case "done":
      return { ...state, phase: "done", reply: action.reply, sent: action.sent };
    case "error":
      return { ...state, phase: "idle", error: action.error };
  }
}

export interface DecisionCardProps {
  card: Card;
  project: string;
  now: number;
  login?: string | null;
  draft?: Draft;
  onDraft?: (draft: Draft) => void;
  onAnswer: (project: string, id: number, body: AnswerBody) => Promise<AnswerReply>;
  /** The answer is settled: the next poll no longer lists the decision. */
  onSettled?: () => void;
  onLeave?: () => void;
  leaveAfterMs?: number;
}

function whoOf(via: Winner["via"]): string {
  return via === "manager" ? s.who.manager : via === "page" ? `${s.who.you} ${s.who.page}` : via === "cli" ? s.who.cli : via === "default" ? s.who.default : s.who.other;
}

function excerpt(text: string, max = 120): string {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length > max ? `${flat.slice(0, max)}…` : flat;
}

function errorText(reply: AnswerReply): string {
  if (reply.code === "csrf") return s.result.csrf;
  if (reply.code === "network" || reply.code === "bad_reply" || reply.http_status === 0) return s.result.network;
  if (reply.state === "refused" && reply.message) return reply.message;
  return s.result.failed;
}

export function DecisionCard({ card, project, now, login = null, draft, onDraft, onAnswer, onSettled, onLeave, leaveAfterMs = 4000 }: DecisionCardProps) {
  const [st, dispatch] = useReducer(reduce, draft, (kept): State => ({ choice: card.recommended, note: "", custom: "", ...kept, phase: "idle", reply: null, sent: null, error: null }));
  const announce = useAnnounce();
  const customRef = useRef<HTMLTextAreaElement>(null);
  const titleId = useId();
  const labelOf = (key: string | null) => (key === "custom" ? s.card.own : (card.options.find((o) => o.key === key)?.label ?? key ?? ""));
  const { reply, sent } = st;
  const busy = st.phase === "sending";
  const done = st.phase === "done";
  const lost = reply?.state === "already_decided" || reply?.state === "defaulted";

  const { choice, note, custom } = st;
  useEffect(() => onDraft?.({ choice, note, custom }), [onDraft, choice, note, custom]);

  useEffect(() => {
    if (!done || !reply) return;
    onSettled?.();
    announce(announcement(card, reply, sent, labelOf));
    if (lost && !sent?.override) return;
    const timer = setTimeout(() => onLeave?.(), leaveAfterMs);
    return () => clearTimeout(timer);
    // Only a new reply starts this again: the callbacks change with every poll.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [done, reply]);

  async function send(override: boolean) {
    const key = override && sent ? sent.choice : st.choice;
    if (!key) return;
    const body: AnswerBody = key === "custom" ? { choice: key, custom: st.custom.trim() } : { choice: key, ...(st.note.trim() ? { note: st.note.trim() } : {}) };
    if (override) body.override = true;
    dispatch({ type: "sending" });
    const got = await onAnswer(project, card.id, body);
    if (got.state === "refused" || got.state === "failed") dispatch({ type: "error", error: errorText(got) });
    else dispatch({ type: "done", reply: got, sent: { choice: key, override } });
  }

  const asked = card.asked_by;
  const by = asked?.session ? (asked.session === "manager" ? "the Manager" : asked.session) : null;
  const more = card.blocks_open - card.blocks.length;

  return (
    <article className="mx-auto grid max-w-6xl gap-x-10 gap-y-6 xl:grid-cols-[minmax(0,1fr)_22rem]" aria-labelledby={titleId} data-decision={card.id}>
      <div className="flex min-w-0 flex-col gap-5">
        <header className="flex flex-col gap-1.5">
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-muted-foreground">
            <DueChip card={card} now={now} />
            <span>
              {project} · #{card.id}
              {asked && (by || asked.at) ? ` · ${s.card.asked(by, asked.at ? when(asked.at, now) : "")}` : ""}
              {asked?.task != null && (
                <>
                  {" "}
                  {s.card.from} <Link to={{ project, view: "plan", id: asked.task }} className="underline underline-offset-2">#{asked.task}</Link>
                </>
              )}
            </span>
          </p>
          <h1 id={titleId} className="font-heading text-2xl font-semibold text-pretty [overflow-wrap:anywhere]" lang={card.lang}>
            {card.title}
          </h1>
        </header>
        {(card.description || !!card.pictures?.length) && <Description text={card.description ?? ""} lang={card.lang} clamp pictures={picturesIn(card.description ?? "", card.pictures, card.evidence)} src={(link) => apiPath("picture", project, { task: String(card.id), link })} />}
        {card.evidence.length > 0 && (
          <section className="max-xl:hidden">
            <EvidenceList card={card} />
          </section>
        )}
        {card.blocks.length > 0 && (
          <section className="max-xl:hidden">
            <WaitingList card={card} project={project} more={more} />
          </section>
        )}
      </div>

      <div className="flex min-w-0 flex-col gap-3 xl:sticky xl:top-0 xl:self-start">
        {done && reply ? (
          <Result card={card} reply={reply} sent={sent} custom={st.custom} labelOf={labelOf} now={now} onOverride={() => void send(true)} />
        ) : !card.answerable ? (
          <>
            {card.options.length > 0 && (
              <ul className="flex flex-col gap-2" aria-label={s.card.answers}>
                {card.options.map((o) => (
                  <li key={o.key} className="rounded-lg border bg-card p-3">
                    <OptionText option={o} card={card} />
                  </li>
                ))}
              </ul>
            )}
            <Notice title={s.readOnly.title} description={s.readOnly.body(card.read_only, card.id)} />
          </>
        ) : (
          <form
            className="flex flex-col gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              void send(false);
            }}
          >
            <RadioGroup
              className="gap-2"
              aria-labelledby={titleId}
              value={st.choice ?? ""}
              onValueChange={(next) => {
                dispatch({ type: "write", draft: { choice: next } });
              }}
              disabled={busy}
            >
              {card.options.map((o) => (
                <label key={o.key} className={option}>
                  <RadioGroupItem value={o.key} className={radio} />
                  <OptionText option={o} card={card} />
                </label>
              ))}
              {!card.approval && (
                <label className={option}>
                  <RadioGroupItem value="custom" className={radio} onClick={() => setTimeout(() => customRef.current?.focus())} />
                  <span className="min-w-0">
                    <span className="block font-medium">{s.card.other}</span>
                    {card.options.length === 0 && <span className="block text-muted-foreground">{s.card.noOptions}</span>}
                  </span>
                </label>
              )}
            </RadioGroup>
            {st.choice === "custom" ? (
              <CustomField card={card} value={st.custom} busy={busy} field={customRef} onChange={(text) => dispatch({ type: "write", draft: { custom: text } })} />
            ) : (
              <Textarea aria-label={s.card.note} placeholder={s.card.note} rows={2} lang={card.lang} value={st.note} readOnly={busy} onChange={(e) => dispatch({ type: "write", draft: { note: e.target.value } })} />
            )}
            {st.error && <Notice tone="error" role="alert" title={st.error} />}
            <Button type="submit" size="lg" className="h-auto min-h-9 py-1.5 whitespace-normal pointer-coarse:min-h-11" disabled={busy || !st.choice || (st.choice === "custom" && (!st.custom.trim() || st.custom.length > MAX_CUSTOM))}>
              {busy ? (
                <>
                  <LoaderCircle className="animate-spin motion-reduce:animate-none" aria-hidden />
                  {s.card.sending}
                </>
              ) : st.choice && st.choice !== "custom" ? (
                <span>
                  {s.card.answer} <span lang={card.lang}>{labelOf(st.choice)}</span>
                </span>
              ) : (
                s.card.send
              )}
            </Button>
          </form>
        )}
        {!done && (
          <div className="flex flex-col gap-1.5 text-xs text-muted-foreground">
            {card.long_term && (
              <p data-why>
                <b className="font-medium text-foreground">{s.card.why}</b> <span lang={card.lang}>{card.long_term}</span>
              </p>
            )}
            <p>{consequence(card, now, labelOf)}</p>
            {login && card.answerable && <p data-local-login>{s.decisions.localLogin(login)}</p>}
          </div>
        )}
      </div>

      {(card.evidence.length > 0 || card.blocks.length > 0) && (
        <div className="flex min-w-0 flex-col gap-5 xl:hidden">
          {card.evidence.length > 0 && <EvidenceList card={card} />}
          {card.blocks.length > 0 && <WaitingList card={card} project={project} more={more} />}
        </div>
      )}
    </article>
  );
}

const option =
  "flex cursor-pointer gap-3 rounded-lg border bg-card p-3 hover:bg-muted has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-focus-ring has-data-[state=checked]:border-mark has-data-[state=checked]:bg-accent has-disabled:cursor-default";
const radio = "mt-0.5 border-input focus-visible:ring-0";

function consequence(card: Card, now: number, labelOf: (key: string | null) => string): string {
  const due = parse(card.due_at);
  if (!card.default || card.default === "hold" || due === null) return s.card.holds(card.blocks_open);
  return due <= now ? s.card.defaultNow(labelOf(card.default)) : s.card.defaultAt(labelOf(card.default));
}

function OptionText({ option: o, card }: { option: Option; card: Card }) {
  return (
    <span className="min-w-0">
      <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
        {o.key.length < 3 && <span className="font-medium text-muted-foreground">{o.key}</span>}
        <span className="font-medium" lang={card.lang}>
          {o.label}
        </span>
        {o.key === card.recommended && <Badge variant="outline" className="bg-card" data-pill="recommended">{s.card.recommended}</Badge>}
        {o.key === card.default && <Badge variant="outline" className="border-dashed bg-card text-muted-foreground" data-pill="default">{s.card.default}</Badge>}
      </span>
      {o.detail && (
        <span className="mt-0.5 block text-muted-foreground" lang={card.lang}>
          {o.detail}
        </span>
      )}
    </span>
  );
}

function CustomField({ card, value, busy, field, onChange }: { card: Card; value: string; busy: boolean; field: React.RefObject<HTMLTextAreaElement | null>; onChange: (text: string) => void }) {
  const id = useId();
  const over = value.length > MAX_CUSTOM;
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="font-medium">
          {s.card.yourAnswer}
        </label>
        <span className={`text-xs ${over ? "font-medium text-destructive-text" : "text-muted-foreground"}`} aria-live="polite" data-count>
          {value.length >= WARN_AT ? s.card.counter(value.length, MAX_CUSTOM) : ""}
        </span>
      </div>
      <Textarea ref={field} id={id} rows={4} required aria-invalid={over} aria-describedby={`${id}-hint`} lang={card.lang} value={value} readOnly={busy} onChange={(e) => onChange(e.target.value)} />
      <p id={`${id}-hint`} className={`text-xs ${over ? "text-destructive-text" : "text-muted-foreground"}`}>
        {over ? s.card.tooLong(value.length, MAX_CUSTOM) : s.card.customHint}
      </p>
    </div>
  );
}

function EvidenceList({ card }: { card: Card }) {
  return (
    <>
      <h2 className="mb-1.5 font-semibold">{s.card.evidence}</h2>
      <ul className="flex flex-col gap-1.5" data-evidence>
        {card.evidence.map((e, n) => (
          <li key={n} className="flex items-start gap-2 [overflow-wrap:anywhere] [&_svg]:mt-0.5 [&_svg]:size-3.5 [&_svg]:shrink-0">
            {/^https?:\/\//.test(e.ref) ? (
              <>
                <ExternalLink aria-hidden />
                <a href={e.ref} target="_blank" rel="noopener noreferrer" className="text-link underline decoration-link/40 underline-offset-4 hover:decoration-link">
                  {e.label}
                </a>
              </>
            ) : (
              <>
                <FileText aria-hidden />
                <span title={e.ref} data-ref>
                  {e.label}
                </span>
              </>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}

function WaitingList({ card, project, more }: { card: Card; project: string; more: number }) {
  return (
    <>
      <h2 className="mb-1.5 font-semibold">{s.card.waiting}</h2>
      <ul className="divide-y rounded-lg border bg-card" data-waiting>
        {card.blocks.map((b) => (
          <li key={b.id}>
            <Link to={{ project, view: "plan", id: b.id }} className="flex gap-3 px-3 py-2 hover:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus-ring">
              <span className="min-w-11 shrink-0 whitespace-nowrap text-muted-foreground">#{b.id}</span>
              <span className="min-w-0 [overflow-wrap:anywhere]" lang={card.lang}>
                {b.title}
              </span>
            </Link>
          </li>
        ))}
        {more > 0 && <li className="px-3 py-2 text-muted-foreground">{s.card.more(more)}</li>}
      </ul>
    </>
  );
}

function announcement(card: Card, reply: AnswerReply, sent: State["sent"], labelOf: (k: string | null) => string): string {
  if (reply.state === "closed") return `${s.result.closed}. ${s.result.closedBody(card.id)}`;
  if (reply.state === "recorded") {
    if (sent?.override) return s.result.override(labelOf(sent.choice));
    return s.result.announceRecorded(card.id, reply.needs_replan ? s.result.replan : reply.delivery === "socket" ? s.result.delivered : s.result.offline);
  }
  return s.result.already(whoOf(reply.winner?.via ?? null), "", labelOf(reply.winner?.choice ?? null));
}

interface ResultProps {
  card: Card;
  reply: AnswerReply;
  sent: State["sent"];
  custom: string;
  labelOf: (key: string | null) => string;
  now: number;
  onOverride: () => void;
}

function Result({ card, reply, sent, custom, labelOf, now, onOverride }: ResultProps) {
  const mine: ReactNode = sent?.choice === "custom" ? `“${excerpt(custom)}”` : labelOf(sent?.choice ?? null);
  const what = String(mine);
  if (reply.state === "closed") return <Notice tone="warning" role="status" title={s.result.closed} description={s.result.closedBody(card.id)} data-result="closed" />;
  if (reply.state === "already_decided" || reply.state === "defaulted") {
    const w = reply.winner;
    const won = w?.choice === "custom" ? `“${excerpt(w.custom ?? "")}”` : labelOf(w?.choice ?? null);
    return (
      <Notice
        tone="warning"
        role="status"
        data-result="lost"
        title={reply.state === "defaulted" ? s.result.defaulted(hhmm(w?.at), won) : s.result.already(whoOf(w?.via ?? null), ago(w?.at, now), won)}
        description={s.result.notRecorded(what)}
        actions={
          <Button variant="outline" size="sm" onClick={onOverride}>
            {s.result.sendOverride}
          </Button>
        }
      />
    );
  }
  if (sent?.override) return <Notice tone="success" role="status" data-result="override" title={s.result.override(what)} description={s.result.overrideBody} />;
  const parts = [reply.delivery === "socket" ? s.result.delivered : s.result.offline, reply.needs_replan ? s.result.replan : s.result.released(card.blocks_open)];
  return <Notice tone="success" role="status" data-result="recorded" title={s.result.recorded(what)} description={parts.filter(Boolean).join(" ")} />;
}
