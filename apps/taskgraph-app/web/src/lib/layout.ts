import ELK, { type ElkExtendedEdge, type ElkNode } from "elkjs/lib/elk.bundled.js";
import { CARD, essential, withLoose, type Drawing, type Plan } from "@/lib/plan";

const OPTIONS = {
  "elk.algorithm": "layered",
  "elk.direction": "RIGHT",
  "elk.edgeRouting": "ORTHOGONAL",
  "elk.aspectRatio": "1.5",
  "elk.padding": "[top=0,left=0,bottom=0,right=0]",
  "elk.spacing.componentComponent": "36",
  "elk.spacing.nodeNode": "16",
  "elk.spacing.edgeNode": "12",
  "elk.spacing.edgeEdge": "9",
  "elk.layered.spacing.nodeNodeBetweenLayers": "44",
  "elk.layered.spacing.edgeNodeBetweenLayers": "14",
  "elk.layered.spacing.edgeEdgeBetweenLayers": "9",
};

/** Draws a plan from left to right with ELK. This file is loaded only with the graph: ELK is larger than the rest of the page. */
export async function layout(plan: Plan): Promise<Drawing> {
  const edges = essential(plan.edges);
  const linked = new Set(edges.flatMap((e) => [e.source, e.target]));
  const loose = plan.nodes.map((n) => n.id).filter((id) => !linked.has(id));
  if (!linked.size) return withLoose({ at: new Map(), lines: [], width: 0, height: 0 }, loose);
  const graph: ElkNode = {
    id: "plan",
    layoutOptions: OPTIONS,
    children: plan.nodes.filter((n) => linked.has(n.id)).map((n): ElkNode => ({ id: String(n.id), ...CARD })),
    edges: edges.map((e, n): ElkExtendedEdge => ({ id: `e${n}`, sources: [String(e.source)], targets: [String(e.target)] })),
  };
  const done = await new ELK().layout(graph);
  const at = new Map((done.children ?? []).map((c): [number, [number, number]] => [Number(c.id), [c.x ?? 0, c.y ?? 0]]));
  const lines = (done.edges ?? []).map((e, n) => {
    const part = e.sections![0];
    return { ...edges[n], points: [part.startPoint, ...(part.bendPoints ?? []), part.endPoint].map((p): [number, number] => [p.x, p.y]) };
  });
  return withLoose({ at, lines, width: done.width ?? 0, height: done.height ?? 0 }, loose);
}
