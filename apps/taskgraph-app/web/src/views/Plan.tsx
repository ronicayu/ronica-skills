import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { CheckIcon, MaximizeIcon, MinusIcon, PlusIcon, SearchIcon, XIcon } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { Link } from "@/components/Link";
import { Notice } from "@/components/notice";
import { Button } from "@/components/ui/registry-button";
import { NativeSelect, NativeSelectOptGroup, NativeSelectOption } from "@/components/ui/registry-native-select";
import { Input } from "@/components/ui/registry-input";
import { getJson, type Card } from "@/lib/api";
import { useNow, usePoll } from "@/lib/hooks";
import { Markdown } from "@/lib/markdown";
import { around, byDay, CARD, goalsOf, planFor, progress, KINDS, kindOf, planOf, type Drawing, type GraphPayload, type Kind, type Plan, type PlanNode } from "@/lib/plan";
import { problemText } from "@/lib/problem";
import { href, navigate } from "@/lib/route";
import { dayName, hhmm } from "@/lib/time";
import { s } from "@/strings";

const VERSION_MS = 10_000;
const READABLE = 0.8;
const ZOOM = { min: 0.2, max: 3 };
const ROWS = 100;
const DOT: Record<Kind, string> = { you: "bg-warning", running: "bg-success", ready: "bg-mark", blocked: "bg-input/50", outside: "bg-input/50", done: "bg-input/50", dropped: "bg-input/50" };
const WORD: Record<Kind, string> = { you: "text-warning", running: "text-success", ready: "text-link", blocked: "text-muted-foreground", outside: "text-muted-foreground", done: "text-muted-foreground", dropped: "text-muted-foreground" };
const TINT: Record<Kind, string> = { you: "border-warning/50 bg-warning-subtle", running: "border-success/50 bg-success-subtle", ready: "border-mark/50 bg-accent", blocked: "bg-card", outside: "border-dashed bg-card", done: "bg-card", dropped: "bg-card" };

export interface PlanViewProps {
  project: string | null;
  projects: string[];
  picked: number | null;
  decisions: Card[];
  /** The decisions that have an answer, in the text form of a list so that a poll without news draws nothing again. */
  answered: string;
}

export function PlanView({ project, projects, picked, decisions, answered }: PlanViewProps) {
  if (project) return <ProjectPlan key={project} project={project} picked={picked} decisions={decisions} answered={answered} />;
  return (
    <EmptyState
      title={s.project.pick}
      description={s.project.pickBody}
      actions={projects.map((name) => (
        <Button key={name} asChild variant="outline">
          <Link to={{ project: name, view: "plan" }}>{name}</Link>
        </Button>
      ))}
    />
  );
}

/** The graph data of the store, read again only when the store has changed. */
function useGraph(project: string) {
  const version = usePoll<{ version: string | null }>((signal) => getJson(`version?${new URLSearchParams({ project })}`, signal), VERSION_MS, `version-${project}`);
  return usePoll<GraphPayload>((signal) => getJson(`data.json?${new URLSearchParams({ project, finished: "slim" })}`, signal), null, `graph-${project}-${version.data?.version ?? ""}`, version.data !== null || version.error !== null);
}

function useDrawing(plan: Plan | null, wanted: boolean) {
  const [drawn, setDrawn] = useState<{ plan: Plan; drawing: Drawing | null } | null>(null);
  useEffect(() => {
    if (!plan || !wanted) return;
    let alive = true;
    import("@/lib/layout")
      .then(({ layout }) => layout(plan))
      .then(
        (drawing) => alive && setDrawn({ plan, drawing }),
        (error: unknown) => {
          console.error(error);
          if (alive) setDrawn({ plan, drawing: null });
        },
      );
    return () => {
      alive = false;
    };
  }, [plan, wanted]);
  return drawn;
}

function ProjectPlan({ project, picked, decisions, answered }: { project: string; picked: number | null; decisions: Card[]; answered: string }) {
  const graph = useGraph(project);
  const whole = useMemo(() => (graph.data ? planOf(graph.data, project, answered.split(",").map(Number)) : null), [graph.data, project, answered]);
  const [goal, setGoal] = useState<number | null>(null);
  // A goal that has left the store narrows nothing.
  const plan = useMemo(() => (whole && goal !== null && [...whole.nodes, ...whole.finished].some((n) => n.id === goal) ? planFor(whole, goal) : whole), [whole, goal]);
  const [view, setView] = useState<"graph" | "list" | "finished">(() => (window.matchMedia("(max-width: 39.99rem)").matches ? "list" : "graph"));
  const [query, setQuery] = useState("");
  const [only, setOnly] = useState<Kind | null>(null);
  const drawn = useDrawing(plan, view === "graph");

  const words = query.trim().toLowerCase();
  const matches = (n: PlanNode) => (view === "finished" || !only || kindOf(n) === only) && (!words || `#${n.id} ${n.title}`.toLowerCase().includes(words));
  const pick = (id: number | null) => navigate(href({ project, view: "plan", id }));

  if (!plan || !whole) {
    return graph.error ? (
      <Notice className="m-4 w-auto" tone="error" role="alert" title={problemText(graph.error) ?? s.error.server} actions={<Button variant="outline" size="sm" onClick={graph.reload}>{s.common.retry}</Button>} />
    ) : (
      <p role="status" className="p-6 text-muted-foreground">
        {s.common.loading}
      </p>
    );
  }
  const chosen = whole.nodes.find((n) => n.id === picked) ?? whole.finished.find((n) => n.id === picked);
  const { goals, ends } = goalsOf(whole);
  const { done, all } = progress(plan);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <h1 className="sr-only">{s.tab.plan}</h1>
      <div className="flex min-h-13 flex-wrap items-center gap-x-4 gap-y-2 border-b px-4 py-2">
        <div className="relative w-56 max-md:min-w-0 max-md:flex-1">
          <SearchIcon aria-hidden className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input type="search" aria-label={s.plan.find} placeholder={s.plan.find} value={query} onChange={(e) => setQuery(e.target.value)} className="pl-8" />
        </div>
        {goals.length + ends.length > 0 && (
          <div className="flex items-center gap-2 max-md:order-last max-md:w-full">
            <div className="w-52 max-md:min-w-0 max-md:flex-1">
              <NativeSelect aria-label={s.plan.goal} value={plan.goal ?? ""} onChange={(e) => setGoal(Number(e.target.value) || null)}>
                <NativeSelectOption value="">{s.plan.allGoals}</NativeSelectOption>
                {[
                  { label: s.plan.goals, nodes: goals },
                  { label: s.plan.ends, nodes: ends },
                ].map(
                  ({ label, nodes }) =>
                    nodes.length > 0 && (
                      <NativeSelectOptGroup key={label} label={label}>
                        {nodes.map((n) => (
                          <NativeSelectOption key={n.id} value={n.id}>
                            {n.status === "done" ? "✓ " : ""}#{n.id} {n.title}
                          </NativeSelectOption>
                        ))}
                      </NativeSelectOptGroup>
                    ),
                )}
              </NativeSelect>
            </div>
            {plan.goal !== null && <span className="shrink-0 text-muted-foreground">{s.plan.progress(done, all)}</span>}
          </div>
        )}
        {view !== "finished" && plan.nodes.length > 0 && <div role="group" aria-label={s.plan.only} className="-mx-1 flex gap-1 overflow-x-auto p-1 max-md:order-last max-md:w-full">
          {KINDS.map((kind) => {
            const n = plan.nodes.filter((x) => kindOf(x) === kind).length;
            return (
              n > 0 && (
                <Button key={kind} variant={only === kind ? "secondary" : "ghost"} size="sm" className="pointer-coarse:h-10" aria-pressed={only === kind} onClick={() => setOnly(only === kind ? null : kind)}>
                  <span aria-hidden className={`size-2 rounded-full ${DOT[kind]}`} />
                  {s.plan.kinds[kind]} <span className="text-muted-foreground">{n}</span>
                </Button>
              )
            );
          })}
        </div>}
          <div role="group" aria-label={s.plan.view} className="ml-auto flex rounded-lg border p-0.5">
            {(["graph", "list", "finished"] as const).map((v) => (
              <Button key={v} size="xs" variant={view === v ? "secondary" : "ghost"} className="pointer-coarse:h-9" aria-pressed={view === v} onClick={() => setView(v)}>
                {s.plan[v]}
              </Button>
            ))}
          </div>
      </div>
      <div className="flex min-h-0 flex-1">
        <div className={`relative min-w-0 flex-1 ${chosen ? "max-md:hidden" : ""}`}>
          {view === "finished" ? (
            <Finished key={words} plan={plan} matches={matches} onPick={pick} />
          ) : !plan.nodes.length ? (
            <EmptyState title={s.plan.emptyTitle} description={s.plan.emptyBody(plan.finished.length)} actions={plan.finished.length > 0 && <Button variant="outline" onClick={() => setView("finished")}>{s.plan.seeFinished}</Button>} />
          ) : view === "list" || (drawn && !drawn.drawing) ? (
            <PlanList plan={plan} matches={matches} failed={view === "graph"} onPick={pick} />
          ) : drawn?.drawing ? (
            <PlanGraph key={drawn.plan.goal} plan={drawn.plan} drawing={drawn.drawing} picked={drawn.plan.nodes.some((n) => n.id === picked) ? picked : null} matches={matches} onPick={pick} />
          ) : (
            <p role="status" className="p-6 text-muted-foreground">
              {s.common.loading}
            </p>
          )}
        </div>
        {chosen && <TaskPanel project={project} plan={whole} node={chosen} text={chosen.notes || decisions.find((c) => c.id === chosen.id)?.description || null} key={chosen.id} onClose={() => pick(null)} />}
      </div>
    </div>
  );
}

function PlanList({ plan, matches, failed, onPick }: { plan: Plan; matches: (n: PlanNode) => boolean; failed: boolean; onPick: (id: number) => void }) {
  const shown = plan.nodes.filter(matches);
  return (
    <div className="h-full overflow-y-auto p-4 md:p-6">
      <div className="mx-auto flex max-w-4xl flex-col gap-6">
        {failed && <Notice tone="warning" title={s.plan.failed} />}
        {shown.length === 0 && <EmptyState title={s.plan.noMatch} />}
        {KINDS.map((kind) => {
          const mine = shown.filter((n) => kindOf(n) === kind);
          return (
            mine.length > 0 && (
              <section key={kind} aria-labelledby={`kind-${kind}`}>
                <h2 id={`kind-${kind}`} className="mb-2 flex items-center gap-2 font-semibold">
                  <span className={`flex items-center gap-2 rounded-md border px-2 py-0.5 ${TINT[kind]} ${WORD[kind]}`}>
                    <span aria-hidden className={`size-2 rounded-full ${DOT[kind]}`} />
                    {s.plan.kinds[kind]}
                  </span>
                  <span className="font-normal text-muted-foreground">{mine.length}</span>
                </h2>
                <ul className="divide-y overflow-hidden rounded-lg border bg-card shadow-card">
                  {mine.map((n) => (
                    <li key={n.id}>
                      <button type="button" data-node={n.id} onClick={() => onPick(n.id)} className="flex w-full gap-3 px-3 py-2.5 text-left hover:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus-ring">
                        <span className="min-w-11 shrink-0 whitespace-nowrap text-muted-foreground">#{n.id}</span>
                        <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{n.title}</span>
                        {n.due && <span className="shrink-0 text-xs leading-5 text-muted-foreground">{s.plan.due(n.due)}</span>}
                        {kind === "blocked" && !n.answered && <span className="shrink-0 text-xs leading-5 text-muted-foreground">{s.plan.after(plan.edges.filter((e) => e.target === n.id).map((e) => e.source))}</span>}
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )
          );
        })}
      </div>
    </div>
  );
}

/** The finished work, day by day, the last one first. */
function Finished({ plan, matches, onPick }: { plan: Plan; matches: (n: PlanNode) => boolean; onPick: (id: number) => void }) {
  const now = useNow(60_000);
  const [rows, setRows] = useState(ROWS);
  const found = plan.finished.filter(matches);
  const total = new Map(byDay(found).map((day) => [day.start, day.nodes.length]));
  if (!found.length) return <EmptyState title={plan.finished.length ? s.plan.noMatch : s.plan.noFinished} />;
  return (
    <div className="h-full overflow-y-auto p-4 md:p-6">
      <div className="mx-auto flex max-w-4xl flex-col gap-6">
        {byDay(found.slice(0, rows)).map(({ start, nodes }) => (
          <section key={start} aria-labelledby={`day-${start}`}>
            <h2 id={`day-${start}`} className="mb-2 flex items-center gap-2 font-semibold">
              {start === null ? s.plan.noDay : dayName(start, now)} <span className="font-normal text-muted-foreground">{total.get(start)}</span>
            </h2>
            <ul className="divide-y overflow-hidden rounded-lg border bg-card shadow-card">
              {nodes.map((n) => (
                <li key={n.id}>
                  <button type="button" data-node={n.id} onClick={() => onPick(n.id)} className="flex w-full items-start gap-3 px-3 py-2.5 text-left hover:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus-ring">
                    {n.status === "done" ? <CheckIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-success" /> : <XIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}
                    <span className="min-w-11 shrink-0 whitespace-nowrap text-muted-foreground">#{n.id}</span>
                    <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{n.title}</span>
                    <span className="shrink-0 text-xs leading-5 text-muted-foreground">{n.status === "dropped" ? s.plan.kinds.dropped : hhmm(n.done_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))}
        {found.length > rows && (
          <Button variant="outline" className="self-center pointer-coarse:h-11" onClick={() => setRows(rows + ROWS)}>
            {s.plan.more}
          </Button>
        )}
      </div>
    </div>
  );
}

function PlanGraph({ plan, drawing, picked, matches, onPick }: GraphProps) {
  const box = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(1);
  const { width, height } = drawing;
  const fit = (least: number) => {
    const el = box.current;
    if (el) setZoom(Math.min(1, Math.max(least, Math.min((el.clientWidth - 48) / width, (el.clientHeight - 48) / height))));
  };
  const show = (id: number | undefined) => id !== undefined && requestAnimationFrame(() => box.current?.querySelector(`[data-node="${id}"]`)?.scrollIntoView({ block: "center", inline: "center" }));

  // A large plan opens at a size that can be read, at the first card that a person or a session works on.
  const opened = useRef(false);
  useLayoutEffect(() => {
    if (opened.current) return;
    opened.current = true;
    fit(READABLE);
    const x = (n: PlanNode) => drawing.at.get(n.id)?.[0] ?? 0;
    const [first] = plan.nodes.filter((n) => plan.edges.some((e) => e.source === n.id || e.target === n.id)).sort((a, b) => KINDS.indexOf(kindOf(a)) - KINDS.indexOf(kindOf(b)) || x(a) - x(b));
    show(picked ?? first?.id);
  });
  useEffect(() => {
    if (picked !== null) box.current?.querySelector(`[data-node="${picked}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [picked]);

  /** The place on the drawing that is under a point of the screen, and the size it has there. */
  const under = (x: number, y: number) => {
    const at = sheet.current!.getBoundingClientRect();
    const size = at.width / width;
    return { x: (x - at.left) / size, y: (y - at.top) / size, size };
  };
  /** Draws at a new size and moves the drawing so that the place stays under the point. */
  const zoomTo = (size: number, place: { x: number; y: number }, x: number, y: number) => {
    const to = Math.min(ZOOM.max, Math.max(ZOOM.min, size));
    flushSync(() => setZoom(to));
    const at = sheet.current!.getBoundingClientRect();
    box.current!.scrollBy({ left: at.left + place.x * to - x, top: at.top + place.y * to - y, behavior: "instant" });
  };
  const step = (by: number) => {
    const at = box.current!.getBoundingClientRect();
    const [x, y] = [at.left + at.width / 2, at.top + at.height / 2];
    const place = under(x, y);
    zoomTo(place.size * by, place, x, y);
  };

  // Two fingers zoom the drawing, not the page. React's own touch handlers cannot stop the browser, because they are passive.
  const gestures = useRef({ under, zoomTo });
  gestures.current = { under, zoomTo };
  useEffect(() => {
    const el = box.current!.parentElement!; // with the buttons, so that a finger on them counts too
    let held: { place: { x: number; y: number; size: number }; apart: number } | null = null;
    const fingers = ([a, b]: TouchList) => ({ x: (a.clientX + b.clientX) / 2, y: (a.clientY + b.clientY) / 2, apart: Math.max(1, Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY)) });
    const start = (e: TouchEvent) => {
      held = null;
      if (e.touches.length !== 2) return;
      e.preventDefault();
      const { x, y, apart } = fingers(e.touches);
      held = { place: gestures.current.under(x, y), apart };
    };
    const move = (e: TouchEvent) => {
      if (!held || e.touches.length !== 2) return;
      if (e.cancelable) e.preventDefault();
      const { x, y, apart } = fingers(e.touches);
      gestures.current.zoomTo((held.place.size * apart) / held.apart, held.place, x, y);
    };
    const end = () => {
      held = null;
    };
    el.addEventListener("touchstart", start, { passive: false });
    el.addEventListener("touchmove", move, { passive: false });
    el.addEventListener("touchend", end);
    el.addEventListener("touchcancel", end);
    return () => {
      el.removeEventListener("touchstart", start);
      el.removeEventListener("touchmove", move);
      el.removeEventListener("touchend", end);
      el.removeEventListener("touchcancel", end);
    };
  }, []);

  return (
    <div className="h-full touch-pan-x touch-pan-y">
      <div ref={box} className="h-full touch-pan-x touch-pan-y overflow-auto p-6 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus-ring" tabIndex={0} role="region" aria-label={s.plan.canvas}>
        <div ref={sheet} data-sheet style={{ width: width * zoom, height: height * zoom }}>
          <div className="relative origin-top-left" style={{ width, height, transform: `scale(${zoom})` }}>
            <Cards plan={plan} drawing={drawing} picked={picked} matches={matches} onPick={onPick} />
          </div>
        </div>
      </div>
      <div className="absolute right-5 bottom-5 flex rounded-lg border bg-popover p-0.5 shadow-overlay">
        <Button size="icon-sm" variant="ghost" className="pointer-coarse:size-10" aria-label={s.plan.zoomOut} onClick={() => step(1 / 1.2)}>
          <MinusIcon aria-hidden />
        </Button>
        <Button size="icon-sm" variant="ghost" className="pointer-coarse:size-10" aria-label={s.plan.fit} onClick={() => fit(ZOOM.min)}>
          <MaximizeIcon aria-hidden />
        </Button>
        <Button size="icon-sm" variant="ghost" className="pointer-coarse:size-10" aria-label={s.plan.zoomIn} onClick={() => step(1.2)}>
          <PlusIcon aria-hidden />
        </Button>
      </div>
    </div>
  );
}

interface GraphProps {
  plan: Plan;
  drawing: Drawing;
  picked: number | null;
  matches: (n: PlanNode) => boolean;
  onPick: (id: number | null) => void;
}

/** What is drawn. Apart from PlanGraph, so that a zoom does not draw every card again. */
const Cards = memo(function Cards({ plan, drawing, picked, matches, onPick }: GraphProps) {
  const near = useMemo(() => (picked === null ? null : around(plan.edges, picked)), [picked, plan]);
  const { width, height } = drawing;
  return (
    <>
            <svg width={width} height={height} className="absolute inset-0 overflow-visible" aria-hidden>
              <defs>
                {[
                  ["arrow", "fill-input"],
                  ["arrow-on", "fill-mark"],
                ].map(([id, fill]) => (
                  <marker key={id} id={id} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
                    <path d="M0 0.5L7 4L0 7.5z" className={fill} />
                  </marker>
                ))}
              </defs>
              {drawing.lines.map((l) => {
                const on = near !== null && near.has(l.source) && near.has(l.target);
                return <path key={`${l.source}-${l.target}`} d={`M${l.points.map((p) => p.join(" ")).join("L")}`} fill="none" strokeLinejoin="round" strokeWidth={on ? 1.75 : 1.25} markerEnd={`url(#${on ? "arrow-on" : "arrow"})`} className={on ? "stroke-mark" : near ? "stroke-border" : "stroke-input"} />;
              })}
            </svg>
            {drawing.looseTop !== null && (
              <p className="absolute text-muted-foreground" style={{ top: drawing.looseTop }}>
                {s.plan.loose}
              </p>
            )}
            {plan.nodes.map((n) => {
              const [left, top] = drawing.at.get(n.id) ?? [0, 0];
              const kind = kindOf(n);
              const faint = !matches(n) || (near !== null && !near.has(n.id));
              return (
                <button
                  key={n.id}
                  type="button"
                  data-node={n.id}
                  aria-pressed={n.id === picked}
                  onClick={() => onPick(n.id === picked ? null : n.id)}
                  style={{ left, top, width: CARD.width, height: CARD.height }}
                  className={`absolute flex flex-col justify-between overflow-hidden rounded-lg border py-1.5 pr-2.5 pl-3.5 text-left shadow-card hover:border-input focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring aria-pressed:border-mark aria-pressed:ring-1 aria-pressed:ring-mark ${faint ? "bg-background" : TINT[kind]}`}
                >
                  <span aria-hidden className={`absolute inset-y-0 left-0 w-1 ${DOT[kind]} ${faint ? "opacity-30" : ""}`} />
                  <span className={`line-clamp-2 leading-snug ${faint ? "text-muted-foreground" : "font-medium"}`}>{n.title}</span>
                  <span className="flex justify-between text-xs">
                    <span className={faint ? "text-muted-foreground" : `font-medium ${WORD[kind]}`}>{s.plan.kinds[kind]}</span>
                    <span className="text-muted-foreground">#{n.id}</span>
                  </span>
                </button>
              );
            })}
    </>
  );
});

function TaskPanel({ project, plan, node, text, onClose }: { project: string; plan: Plan; node: PlanNode; text: string | null; onClose: () => void }) {
  const kind = kindOf(node);
  const closed = kind === "done" || kind === "dropped";
  const by = new Map([...plan.nodes, ...plan.finished].map((n) => [n.id, n]));
  const edges = closed ? plan.links : plan.edges;
  const finished = new Set(plan.finished.map((n) => n.id));
  // The graph data leaves out the text of finished tasks.
  const details = usePoll<{ details: Record<string, { notes?: string | null }> }>((signal) => getJson(`details.json?${new URLSearchParams({ project, task: String(node.id) })}`, signal), null, `details-${project}-${node.id}`, closed && !text);
  const shown = text || details.data?.details[node.id]?.notes;
  const before = closed ? [] : plan.links.filter((e) => e.target === node.id && finished.has(e.source)).map((e) => by.get(e.source)!);
  const links = [
    { title: closed ? s.plan.waitedFor : s.plan.waitsFor, nodes: edges.filter((e) => e.target === node.id).map((e) => by.get(e.source)!) },
    { title: closed ? s.plan.unlocked : s.plan.unlocks, nodes: edges.filter((e) => e.source === node.id).map((e) => by.get(e.target)!) },
    { title: s.plan.doneBefore, nodes: before },
  ];
  return (
    <aside aria-label={s.plan.task} className="w-96 shrink-0 overflow-y-auto border-l bg-card max-md:w-full max-md:border-l-0" data-panel={node.id}>
      <div className="flex flex-col gap-4 p-4">
        <div className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            <p className="text-xs text-muted-foreground">
              #{node.id} · <span className={`font-medium ${WORD[kind]}`}>{s.plan.kinds[kind]}</span>
              {node.priority && ` · ${node.priority}`}
              {!closed && node.due && ` · ${s.plan.due(node.due)}`}
              {closed && node.done_at && ` · ${dayName(Date.parse(node.done_at), Date.now())} ${hhmm(node.done_at)}`}
            </p>
            <h2 className="font-heading text-lg leading-snug font-semibold [overflow-wrap:anywhere]">{node.title}</h2>
          </div>
          <Button size="icon-sm" variant="ghost" className="pointer-coarse:size-11" aria-label={s.common.close} onClick={onClose}>
            <XIcon aria-hidden />
          </Button>
        </div>
        {kind === "you" && (
          <Button asChild>
            <Link to={{ project, view: "decisions", id: node.id }}>{s.plan.answer}</Link>
          </Button>
        )}
        {kind === "running" && (
          <Button asChild variant="outline">
            <Link to={{ project, view: "live", id: node.id }}>{s.plan.sessions}</Link>
          </Button>
        )}
        {links.map(
          ({ title, nodes }) =>
            nodes.length > 0 && (
              <section key={title}>
                <h3 className="mb-1 text-xs font-medium text-muted-foreground">{title}</h3>
                <ul>
                  {nodes.map((n) => (
                    <li key={n.id}>
                      <Link to={{ project, view: "plan", id: n.id }} className="-mx-2 flex items-baseline gap-2 rounded-md px-2 py-1 hover:bg-muted focus-visible:outline-2 focus-visible:outline-focus-ring pointer-coarse:py-2.5">
                        {finished.has(n.id) ? <CheckIcon aria-hidden className="size-3.5 shrink-0 self-center text-success" /> : <span aria-hidden className={`size-2 shrink-0 rounded-full ${DOT[kindOf(n)]}`} />}
                        <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{n.title}</span>
                        <span className="text-xs text-muted-foreground">#{n.id}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </section>
            ),
        )}
        {closed && !shown && !details.data && <p role="status" className="text-muted-foreground">{details.error ? s.plan.noText : s.plan.loading}</p>}
        {shown && (
          <section className="border-t pt-4 leading-relaxed [overflow-wrap:anywhere]">
            <Markdown text={shown} />
          </section>
        )}
      </div>
    </aside>
  );
}
