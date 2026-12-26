import { describe, expect, it } from "vitest";
import { layout } from "@/lib/layout";
import { around, byDay, CARD, essential, kindOf, planOf, withLoose, type Edge, type PlanNode } from "@/lib/plan";

const node = (id: number, over: Partial<PlanNode> = {}): PlanNode => ({ id, title: `t${id}`, project: "demo", status: "todo", derived_status: "ready", type: "task", ...over });
const edges = (...pairs: [number, number][]): Edge[] => pairs.map(([source, target]) => ({ source, target }));

it.each([
  [{}, "ready"],
  [{ status: "in_progress", derived_status: "in_progress" }, "running"],
  [{ derived_status: "blocked" }, "blocked"],
  [{ type: "decision" }, "you"],
  [{ type: "decision", derived_status: "blocked" }, "blocked"],
  [{ type: "decision", answered: true }, "blocked"],
  [{ type: "external" }, "outside"],
  [{ type: "decision", status: "done", derived_status: "done" }, "done"],
] as const)("%j is %s", (over, kind) => {
  expect(kindOf(node(1, over))).toBe(kind);
});

it("a plan holds the open work of its project", () => {
  const plan = planOf({ nodes: [node(1, { status: "done" }), node(2), node(3), node(4, { status: "dropped" }), node(5, { project: "other" })], edges: edges([1, 2], [2, 3], [4, 3], [5, 3]) }, "demo");
  expect(plan.nodes.map((n) => n.id)).toEqual([2, 3]);
  expect(plan.edges).toEqual(edges([2, 3]));
  expect(plan.finished.map((n) => n.id)).toEqual([4, 1]);
  expect(plan.links).toEqual(edges([1, 2], [2, 3], [4, 3]));
  expect(planOf({ nodes: [node(1, { type: "decision" })], edges: [] }, "demo", [1]).nodes[0].answered).toBe(true);
});

it("puts finished work under its day, the last one first, and work without a time at the end", () => {
  const at = (id: number, day: number, hour: number) => node(id, { status: "done", done_at: new Date(2026, 11, day, hour).toISOString() });
  const { finished } = planOf({ nodes: [node(1, { status: "dropped" }), at(2, 24, 0), at(3, 25, 9), at(4, 24, 23)], edges: [] }, "demo");
  expect(byDay(finished).map((d) => [d.start && new Date(d.start).getDate(), d.nodes.map((n) => n.id)])).toEqual([[25, [3]], [24, [4, 2]], [null, [1]]]);
  expect(byDay([])).toEqual([]);
});

it("leaves out a line that a longer way says already", () => {
  expect(essential(edges([1, 2], [2, 3], [1, 3], [3, 4], [1, 4]))).toEqual(edges([1, 2], [2, 3], [3, 4]));
  expect(essential(edges([1, 2], [1, 3], [2, 4], [3, 4]))).toHaveLength(4);
});

it("finds what a task waits for and what waits for it, and not its neighbours", () => {
  const all = edges([1, 2], [2, 3], [2, 4], [5, 3]);
  expect([...around(all, 3)].sort()).toEqual([1, 2, 3, 5]);
  expect([...around(all, 1)].sort()).toEqual([1, 2, 3, 4]);
});

describe("the drawing", () => {
  it("puts tasks without a line into rows", () => {
    const drawn = withLoose({ at: new Map(), lines: [], width: 0, height: 0 }, [1, 2, 3, 4, 5]);
    expect(new Set([...drawn.at.values()].map(([, y]) => y)).size).toBe(2);
    expect(drawn.looseTop).toBe(0);
  });

  it("goes from left to right, and no line crosses a card", async () => {
    const pairs = edges([1, 3], [2, 3], [3, 4], [3, 5], [4, 6], [5, 6], [2, 7], [7, 6], [8, 9]);
    const drawing = await layout({ nodes: Array.from({ length: 11 }, (_, n) => node(n + 1)), edges: pairs, finished: [], links: [] });
    expect(drawing.at.size).toBe(11);
    expect(drawing.lines).toHaveLength(pairs.length);
    const cards = [...drawing.at.entries()];
    for (const { source, target, points } of drawing.lines) {
      expect(points[0][0]).toBeCloseTo(drawing.at.get(source)![0] + CARD.width);
      expect(points[points.length - 1][0]).toBeCloseTo(drawing.at.get(target)![0]);
      for (let n = 1; n < points.length; n++) {
        const [[ax, ay], [bx, by]] = [points[n - 1], points[n]];
        for (const [id, [x, y]] of cards) {
          const crosses = Math.max(ax, bx) > x + 1 && Math.min(ax, bx) < x + CARD.width - 1 && Math.max(ay, by) > y + 1 && Math.min(ay, by) < y + CARD.height - 1;
          expect(crosses, `line ${source}-${target} and card ${id}`).toBe(false);
        }
      }
    }
    for (const [a, [ax, ay]] of cards) for (const [b, [bx, by]] of cards) if (a < b) expect(Math.abs(ax - bx) >= CARD.width || Math.abs(ay - by) >= CARD.height, `cards ${a} and ${b}`).toBe(true);
  });
});
