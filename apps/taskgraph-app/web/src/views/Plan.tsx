import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { MaximizeIcon, MinusIcon, PlusIcon, SearchIcon, XIcon } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { Link } from "@/components/Link";
import { Notice } from "@/components/notice";
import { Button } from "@/components/ui/registry-button";
import { Input } from "@/components/ui/registry-input";
import { getJson, graphUrl, type Card } from "@/lib/api";
import { usePoll } from "@/lib/hooks";
import { Markdown } from "@/lib/markdown";
import { around, CARD, KINDS, kindOf, planOf, type Drawing, type GraphPayload, type Kind, type Plan, type PlanNode } from "@/lib/plan";
import { problemText } from "@/lib/problem";
import { href, navigate } from "@/lib/route";
import { s } from "@/strings";

const VERSION_MS = 10_000;
const READABLE = 0.8;
const DOT: Record<Kind, string> = { you: "bg-warning", running: "bg-success", ready: "bg-mark", blocked: "bg-input/50", outside: "bg-input/50" };
const WORD: Record<Kind, string> = { you: "text-warning", running: "text-success", ready: "text-foreground", blocked: "text-muted-foreground", outside: "text-muted-foreground" };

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
  const plan = useMemo(() => (graph.data ? planOf(graph.data, project, answered.split(",").map(Number)) : null), [graph.data, project, answered]);
  const [view, setView] = useState<"graph" | "list">(() => (window.matchMedia("(max-width: 47.99rem)").matches ? "list" : "graph"));
  const [query, setQuery] = useState("");
  const [only, setOnly] = useState<Kind | null>(null);
  const drawn = useDrawing(plan, view === "graph");

  const words = query.trim().toLowerCase();
  const matches = (n: PlanNode) => (!only || kindOf(n) === only) && (!words || `#${n.id} ${n.title}`.toLowerCase().includes(words));
  const pick = (id: number | null) => navigate(href({ project, view: "plan", id }));

  if (!plan) {
    return graph.error ? (
      <Notice className="m-4 w-auto" tone="error" role="alert" title={problemText(graph.error) ?? s.error.server} actions={<Button variant="outline" size="sm" onClick={graph.reload}>{s.common.retry}</Button>} />
    ) : (
      <p role="status" className="p-6 text-muted-foreground">
        {s.common.loading}
      </p>
    );
  }
  const full = (
    <Button asChild variant="link" size="sm">
      <a href={graphUrl(project)}>{s.plan.full}</a>
    </Button>
  );
  if (!plan.nodes.length) return <EmptyState title={s.plan.emptyTitle} description={s.plan.emptyBody(plan.done)} actions={full} />;

  const chosen = plan.nodes.find((n) => n.id === picked);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <h1 className="sr-only">{s.tab.plan}</h1>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b px-4 py-2">
        <div className="relative w-56 max-md:min-w-0 max-md:flex-1">
          <SearchIcon aria-hidden className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input type="search" aria-label={s.plan.find} placeholder={s.plan.find} value={query} onChange={(e) => setQuery(e.target.value)} className="pl-8" />
        </div>
        <div role="group" aria-label={s.plan.only} className="-mx-1 flex gap-1 overflow-x-auto p-1 max-md:order-last max-md:w-full">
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
        </div>
        <div className="ml-auto flex items-center gap-3">
          <span className="text-muted-foreground max-xl:hidden">{s.plan.done(plan.done)}</span>
          <span className="max-lg:hidden">{full}</span>
          <div role="group" aria-label={s.plan.view} className="flex rounded-lg border p-0.5">
            {(["graph", "list"] as const).map((v) => (
              <Button key={v} size="xs" variant={view === v ? "secondary" : "ghost"} className="pointer-coarse:h-9" aria-pressed={view === v} onClick={() => setView(v)}>
                {s.plan[v]}
              </Button>
            ))}
          </div>
        </div>
      </div>
      <div className="flex min-h-0 flex-1">
        <div className={`relative min-w-0 flex-1 ${chosen ? "max-md:hidden" : ""}`}>
          {view === "list" || (drawn && !drawn.drawing) ? (
            <PlanList plan={plan} matches={matches} failed={view === "graph"} onPick={pick} />
          ) : drawn?.drawing ? (
            <PlanGraph plan={drawn.plan} drawing={drawn.drawing} picked={chosen?.id ?? null} matches={matches} onPick={pick} />
          ) : (
            <p role="status" className="p-6 text-muted-foreground">
              {s.common.loading}
            </p>
          )}
        </div>
        {chosen && <TaskPanel project={project} plan={plan} node={chosen} text={chosen.notes || decisions.find((c) => c.id === chosen.id)?.description || null} onClose={() => pick(null)} />}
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
                  <span aria-hidden className={`size-2 rounded-full ${DOT[kind]}`} />
                  {s.plan.kinds[kind]} <span className="font-normal text-muted-foreground">{mine.length}</span>
                </h2>
                <ul className="divide-y overflow-hidden rounded-lg border bg-card shadow-card">
                  {mine.map((n) => (
                    <li key={n.id}>
                      <button type="button" data-node={n.id} onClick={() => onPick(n.id)} className="flex w-full gap-3 px-3 py-2.5 text-left hover:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus-ring">
                        <span className="min-w-11 shrink-0 whitespace-nowrap text-muted-foreground">#{n.id}</span>
                        <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{n.title}</span>
                        {kind === "blocked" && <span className="shrink-0 text-xs leading-5 text-muted-foreground">{s.plan.after(plan.edges.filter((e) => e.target === n.id).length)}</span>}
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

function PlanGraph({ plan, drawing, picked, matches, onPick }: { plan: Plan; drawing: Drawing; picked: number | null; matches: (n: PlanNode) => boolean; onPick: (id: number | null) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(1);
  const near = useMemo(() => (picked === null ? null : around(plan.edges, picked)), [picked, plan]);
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

  return (
    <>
      <div ref={box} className="h-full overflow-auto p-6 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus-ring" tabIndex={0} role="region" aria-label={s.plan.canvas}>
        <div style={{ width: width * zoom, height: height * zoom }}>
          <div className="relative origin-top-left" style={{ width, height, transform: `scale(${zoom})` }}>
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
                  className={`absolute flex flex-col justify-between overflow-hidden rounded-lg border py-1.5 pr-2.5 pl-3.5 text-left shadow-card hover:border-input focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring aria-pressed:border-mark aria-pressed:ring-1 aria-pressed:ring-mark ${faint ? "bg-background" : "bg-card"}`}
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
          </div>
        </div>
      </div>
      <div className="absolute right-5 bottom-5 flex rounded-lg border bg-popover p-0.5 shadow-overlay">
        <Button size="icon-sm" variant="ghost" className="pointer-coarse:size-10" aria-label={s.plan.zoomOut} onClick={() => setZoom((z) => Math.max(0.2, z / 1.2))}>
          <MinusIcon aria-hidden />
        </Button>
        <Button size="icon-sm" variant="ghost" className="pointer-coarse:size-10" aria-label={s.plan.fit} onClick={() => fit(0.2)}>
          <MaximizeIcon aria-hidden />
        </Button>
        <Button size="icon-sm" variant="ghost" className="pointer-coarse:size-10" aria-label={s.plan.zoomIn} onClick={() => setZoom((z) => Math.min(1.6, z * 1.2))}>
          <PlusIcon aria-hidden />
        </Button>
      </div>
    </>
  );
}

function TaskPanel({ project, plan, node, text, onClose }: { project: string; plan: Plan; node: PlanNode; text: string | null; onClose: () => void }) {
  const kind = kindOf(node);
  const by = new Map(plan.nodes.map((n) => [n.id, n]));
  const links = [
    { title: s.plan.waitsFor, nodes: plan.edges.filter((e) => e.target === node.id).map((e) => by.get(e.source)!) },
    { title: s.plan.unlocks, nodes: plan.edges.filter((e) => e.source === node.id).map((e) => by.get(e.target)!) },
  ];
  return (
    <aside aria-label={s.plan.task} className="w-96 shrink-0 overflow-y-auto border-l bg-card max-md:w-full max-md:border-l-0" data-panel={node.id}>
      <div className="flex flex-col gap-4 p-4">
        <div className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            <p className="text-xs text-muted-foreground">
              #{node.id} · <span className={`font-medium ${WORD[kind]}`}>{s.plan.kinds[kind]}</span>
              {node.priority && ` · ${node.priority}`}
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
                        <span aria-hidden className={`size-2 shrink-0 rounded-full ${DOT[kindOf(n)]}`} />
                        <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{n.title}</span>
                        <span className="text-xs text-muted-foreground">#{n.id}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </section>
            ),
        )}
        {text && (
          <section className="border-t pt-4 leading-relaxed [overflow-wrap:anywhere]">
            <Markdown text={text} />
          </section>
        )}
      </div>
    </aside>
  );
}
