// The rules of the Plan view: what a card says, which lines are drawn, and where everything stands. Nothing here touches the page.
export interface PlanNode {
  id: number;
  title: string;
  project: string;
  status: string;
  derived_status: string;
  type: string;
  priority?: string | null;
  notes?: string | null;
  due?: string | null;
  done_at?: string | null;
  parent?: number | null;
  /** The open risks to it. */
  threats?: number[];
  /** A decision that has its answer and waits for the Manager. */
  answered?: boolean;
}

export interface Edge {
  source: number;
  target: number;
}

export interface GraphPayload {
  nodes: PlanNode[];
  edges: Edge[];
  version: string | null;
}

export type Kind = "you" | "running" | "ready" | "blocked" | "outside" | "done" | "dropped";
/** The kinds of open work, most urgent first. */
export const KINDS: Kind[] = ["you", "running", "ready", "blocked", "outside"];

export function kindOf(node: PlanNode): Kind {
  if (node.status === "done" || node.status === "dropped") return node.status;
  if (node.derived_status === "blocked" || node.answered) return "blocked";
  if (node.type === "decision") return "you";
  if (node.type === "external") return "outside";
  return node.status === "in_progress" ? "running" : "ready";
}

export interface Plan {
  nodes: PlanNode[];
  /** From what is needed to what needs it. */
  edges: Edge[];
  /** Done and dropped tasks, the last finished first. */
  finished: PlanNode[];
  /** Every line of the project, also those of finished tasks. */
  links: Edge[];
  /** The task whose needs the plan shows, or null for the whole project. */
  goal: number | null;
}

const CLOSED = new Set(["done", "dropped"]);

/** The work of one project. A finished task holds nothing back, so the drawing leaves it and its lines out. */
export function planOf(graph: Pick<GraphPayload, "nodes" | "edges">, project: string, answered: number[] = []): Plan {
  const mine = graph.nodes.filter((n) => n.project === project);
  const nodes = mine.filter((n) => !CLOSED.has(n.status)).map((n) => (answered.includes(n.id) ? { ...n, answered: true } : n));
  const within = (some: PlanNode[]) => {
    const ids = new Set(some.map((n) => n.id));
    return graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target));
  };
  const finished = mine.filter((n) => CLOSED.has(n.status)).sort((a, b) => (b.done_at ?? "").localeCompare(a.done_at ?? "") || b.id - a.id);
  return { nodes, edges: within(nodes), finished, links: within(mine), goal: null };
}

const GOALS = new Set(["milestone", "objective"]);

/** What a plan can be narrowed to: its milestones and objectives, and the open tasks that a chain of open work ends in. */
export function goalsOf(plan: Plan): { goals: PlanNode[]; ends: PlanNode[] } {
  const order = (n: PlanNode) => `${CLOSED.has(n.status) ? 1 : 0}${n.due ?? "9999"}`;
  const goals = [...plan.nodes, ...plan.finished].filter((n) => GOALS.has(n.type) && n.status !== "dropped").sort((a, b) => order(a).localeCompare(order(b)) || a.id - b.id);
  const [needed, waiting] = [new Set(plan.edges.map((e) => e.source)), new Set(plan.edges.map((e) => e.target))];
  return { goals, ends: plan.nodes.filter((n) => !GOALS.has(n.type) && waiting.has(n.id) && !needed.has(n.id)) };
}

/** The part of a plan that a goal needs, all the way down: what it waits for, the tasks inside it, what a task inherits from its parents, and the risks. */
export function planFor(plan: Plan, goal: number): Plan {
  const all = [...plan.nodes, ...plan.finished];
  const by = new Map(all.map((n) => [n.id, n]));
  const needs = targets(plan.links.map((e) => ({ source: e.target, target: e.source })));
  const inside = targets(all.flatMap((n) => (n.parent ? [{ source: n.parent, target: n.id }] : [])));
  const found = new Set<number>();
  const todo = [goal];
  while (todo.length) {
    const id = todo.pop()!;
    const node = by.get(id);
    if (!node || found.has(id)) continue;
    found.add(id);
    todo.push(...(needs.get(id) ?? []), ...(inside.get(id) ?? []), ...(node.threats ?? []));
    const above = new Set<number>();
    for (let p = node.parent; p && !above.has(p); p = by.get(p)?.parent) {
      above.add(p);
      todo.push(...(needs.get(p) ?? []));
    }
  }
  const part = (edges: Edge[]) => edges.filter((e) => found.has(e.source) && found.has(e.target));
  return { nodes: plan.nodes.filter((n) => found.has(n.id)), edges: part(plan.edges), finished: plan.finished.filter((n) => found.has(n.id)), links: part(plan.links), goal };
}

/** How much of the work is done. Milestones, tasks that only hold others, risks and dropped tasks are not work. */
export function progress(plan: Plan): { done: number; all: number } {
  const holds = new Set([...plan.nodes, ...plan.finished].map((n) => n.parent));
  const work = (nodes: PlanNode[]) => nodes.filter((n) => !GOALS.has(n.type) && n.type !== "risk" && n.status !== "dropped" && !holds.has(n.id)).length;
  const done = work(plan.finished);
  return { done, all: done + work(plan.nodes) };
}

export interface Day {
  /** The start of the day where the reader is, or null for tasks without a time. */
  start: number | null;
  nodes: PlanNode[];
}

/** Puts finished tasks, which come sorted, under the day on which they were finished. */
export function byDay(finished: PlanNode[]): Day[] {
  const days: Day[] = [];
  for (const n of finished) {
    const start = n.done_at ? new Date(n.done_at).setHours(0, 0, 0, 0) : null;
    if (days.at(-1)?.start !== start || !days.length) days.push({ start, nodes: [] });
    days.at(-1)!.nodes.push(n);
  }
  return days;
}

function targets(edges: Edge[]): Map<number, number[]> {
  const out = new Map<number, number[]>();
  for (const e of edges) out.set(e.source, [...(out.get(e.source) ?? []), e.target]);
  return out;
}

/** Leaves out a line that a longer way says already: A → C beside A → B → C. */
export function essential(edges: Edge[]): Edge[] {
  const next = targets(edges);
  const detour = ({ source, target }: Edge) => {
    const seen = new Set<number>([source]);
    const todo = (next.get(source) ?? []).filter((x) => x !== target);
    while (todo.length) {
      const at = todo.pop()!;
      if (at === target) return true;
      if (seen.has(at)) continue;
      seen.add(at);
      todo.push(...(next.get(at) ?? []));
    }
    return false;
  };
  return edges.filter((e) => !detour(e));
}

/** The task, everything that it waits for and everything that waits for it. */
export function around(edges: Edge[], id: number): Set<number> {
  const found = new Set([id]);
  for (const way of ["source", "target"] as const) {
    const other = way === "source" ? "target" : "source";
    const seen = new Set([id]);
    const todo = [id];
    while (todo.length) {
      const at = todo.pop()!;
      for (const e of edges) {
        if (e[way] !== at || seen.has(e[other])) continue;
        seen.add(e[other]);
        found.add(e[other]);
        todo.push(e[other]);
      }
    }
  }
  return found;
}

export const CARD = { width: 236, height: 78 };
const GAP = 20;
const TITLE = 28;

export interface Line extends Edge {
  points: [number, number][];
}

export interface Drawing {
  /** The top left corner of each card. */
  at: Map<number, [number, number]>;
  lines: Line[];
  /** Where the cards without a line begin, or null when there are none. */
  looseTop: number | null;
  width: number;
  height: number;
}

/** Puts the cards without a line into rows below the drawing. */
export function withLoose(drawn: Pick<Drawing, "at" | "lines" | "width" | "height">, loose: number[]): Drawing {
  if (!loose.length) return { ...drawn, looseTop: null };
  const step = CARD.width + GAP;
  const columns = Math.max(4, Math.floor((drawn.width + GAP) / step));
  const top = drawn.height ? drawn.height + 44 : 0;
  const at = new Map(drawn.at);
  loose.forEach((id, n) => at.set(id, [(n % columns) * step, top + TITLE + Math.floor(n / columns) * (CARD.height + 16)]));
  return {
    at,
    lines: drawn.lines,
    looseTop: top,
    width: Math.max(drawn.width, Math.min(columns, loose.length) * step - GAP),
    height: top + TITLE + Math.ceil(loose.length / columns) * (CARD.height + 16) - 16,
  };
}
