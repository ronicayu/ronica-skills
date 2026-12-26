import { spawnSync } from "node:child_process";
import { PLUGIN_TG, expect, noSidewaysScroll, python, test } from "./fixtures";

const plan = (app: { url: string }) => `${app.url}/?project=vmt#/plan`;

test("the plan opens as a list on a phone and as a graph on a desktop, and both show every open task", async ({ page, app }, info) => {
  await page.goto(plan(app));
  const nodes = page.locator("[data-node]");
  await expect(nodes.first()).toBeVisible();
  const phone = info.project.name.startsWith("phone");
  await expect(page.getByRole("button", { name: phone ? "List" : "Graph" })).toHaveAttribute("aria-pressed", "true");
  const n = await nodes.count();
  await page.getByRole("button", { name: phone ? "Graph" : "List" }).click();
  await expect(nodes).toHaveCount(n);
  await noSidewaysScroll(page);
});

test("a task shows what it waits for, and the way back closes it", async ({ page, app }) => {
  await page.goto(plan(app));
  await page.getByRole("button", { name: "List" }).click();
  await page.locator(`[data-node="${app.ids.tasks.t412}"]`).click();
  const panel = page.getByRole("complementary", { name: "Task" });
  await expect(panel).toContainText("字幕编辑器 v2");
  await expect(page).toHaveURL(new RegExp(`#/plan/${app.ids.tasks.t412}$`));
  await noSidewaysScroll(page);
  await page.goBack();
  await expect(panel).toHaveCount(0);
});

test("the list names what a task waits for, and a task names what is finished before it", async ({ page, app }) => {
  const { t430, t441, t460 } = app.ids.tasks;
  spawnSync(python(), [PLUGIN_TG, "--db", app.file("tg.db"), "--project", "vmt", "dep", "add", String(t441), String(t460)]);
  await page.goto(plan(app));
  await page.getByRole("button", { name: "List" }).click();
  await expect(page.locator("[data-node]", { hasText: "队列监控面板" })).toContainText(`#${t430}`);
  await page.locator(`[data-node="${t441}"]`).click();
  await expect(page.getByRole("complementary", { name: "Task" })).toContainText("now finished导出模块的配额提示");
});

test("a goal narrows every view to what it needs", async ({ page, app }) => {
  await page.goto(plan(app));
  await page.getByRole("button", { name: "List" }).click();
  const nodes = page.locator("[data-node]");
  await expect(nodes.first()).toBeVisible();
  const all = await nodes.count();
  const goal = page.getByLabel("Show only what a goal needs");
  await goal.selectOption({ label: "#5 队列监控面板" });
  await expect(nodes).toHaveCount(3);
  await expect(page.getByText("0 of 3 done")).toBeVisible();
  await page.getByRole("button", { name: "Graph" }).click();
  await expect(page.locator("[data-sheet] [data-node]")).toHaveCount(3);
  await noSidewaysScroll(page);
  await page.getByRole("button", { name: "Done", exact: true }).click();
  await expect(nodes).toHaveCount(0);
  await page.getByRole("button", { name: "List" }).click();
  await goal.selectOption("");
  await expect(nodes).toHaveCount(all);
});

test("the search and the kinds narrow the list", async ({ page, app }) => {
  await page.goto(plan(app));
  await page.getByRole("button", { name: "List" }).click();
  await page.getByLabel("Find a task").fill("字幕编辑器");
  await expect(page.locator("[data-node]")).toHaveCount(1);
  await page.getByLabel("Find a task").fill("");
  await page.getByRole("button", { name: /^Needs you/ }).click();
  await expect(page.locator("[data-node]")).toHaveCount(4);
});

test("a change in the store reaches the open plan", async ({ page, app }) => {
  await page.goto(plan(app));
  await page.getByRole("button", { name: "List" }).click();
  await expect(page.locator("[data-node]").first()).toBeVisible();
  spawnSync(python(), [PLUGIN_TG, "--db", app.file("tg.db"), "--project", "vmt", "add", "A new task"]);
  await expect(page.locator("[data-node]", { hasText: "A new task" })).toBeVisible({ timeout: 20_000 });
});

test("the finished work is listed by day, and a finished task shows its text", async ({ page, app }) => {
  await page.goto(plan(app));
  await page.getByRole("button", { name: "Done", exact: true }).click();
  await expect(page.getByRole("heading", { name: /^Today/ })).toBeVisible();
  await page.getByLabel("Find a task").fill("默认字体");
  await expect(page.locator("[data-node]")).toHaveCount(1);
  await page.locator(`[data-node="${app.ids.decisions.h52}"]`).click();
  await expect(page.getByRole("complementary", { name: "Task" })).toContainText("新字体覆盖更多字符");
  await noSidewaysScroll(page);
});

test("two fingers zoom the graph around the point between them, and the page stays as it is", async ({ page, app }, info) => {
  test.skip(!info.project.name.startsWith("phone"), "needs a touch screen");
  await page.goto(plan(app));
  await page.getByRole("button", { name: "Graph" }).click();
  await expect(page.locator("[data-node]").first()).toBeVisible();
  // The header of a phone grows when the numbers on its tabs arrive.
  await expect(page.getByRole("link", { name: /^Live.*2/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /^Decisions.*4/ })).toBeVisible();
  const [x, y] = [180, 400];
  const look = () =>
    page.evaluate(([px, py]) => {
      const at = document.querySelector("[data-sheet]")!.getBoundingClientRect();
      return { width: at.width, x: (px - at.left) / at.width, y: (py - at.top) / at.height, page: window.visualViewport!.scale };
    }, [x, y]);
  // Away from the top left corner, where the drawing cannot move further.
  await page.getByRole("region", { name: "Graph of the plan" }).evaluate((el) => el.scrollTo(200, 60));
  const before = await look();
  const touch = await page.context().newCDPSession(page);
  const fingers = (apart: number) => [{ x: x - apart, y, id: 0 }, { x: x + apart, y, id: 1 }];
  await touch.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: fingers(40) });
  for (const apart of [50, 60, 70, 80]) await touch.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: fingers(apart) });
  await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  const after = await look();
  expect(after.width / before.width).toBeCloseTo(2, 1);
  expect(after.x).toBeCloseTo(before.x, 2);
  expect(after.y).toBeCloseTo(before.y, 2);
  expect(after.page).toBe(before.page);
  await expect(page.locator("[data-panel]")).toHaveCount(0);
});
