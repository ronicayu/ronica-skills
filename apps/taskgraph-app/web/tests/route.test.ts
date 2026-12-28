import { expect, it } from "vitest";
import { href, parseRoute } from "@/lib/route";

it.each([
  ["?project=demo", "#/live", { project: "demo", view: "live", id: null }],
  ["?project=demo", "#/plan/412", { project: "demo", view: "plan", id: 412 }],
  ["", "#/decisions/57", { project: null, view: "decisions", id: 57 }],
  ["?project=", "", { project: null, view: "decisions", id: null }],
  ["?project=demo", "#/settings", { project: "demo", view: "settings", id: null }],
  ["", "#/nonsense", { project: null, view: "decisions", id: null }],
] as const)("reads %s%s", (search, hash, route) => {
  expect(parseRoute(search, hash)).toEqual(route);
});

it("writes an address that it reads back", () => {
  expect(href({ project: "a b", view: "live", id: 3 })).toBe("./?project=a+b#/live/3");
  expect(parseRoute("?project=a+b", "#/live/3")).toEqual({ project: "a b", view: "live", id: 3 });
  expect(href({ project: null, view: "decisions" })).toBe("./#/decisions");
});
