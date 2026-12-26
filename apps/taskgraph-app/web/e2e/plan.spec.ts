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

test("the plan links to the page with the timeline and the finished work", async ({ page, app }, info) => {
  test.skip(info.project.name.startsWith("phone"), "the link is not on a phone");
  await page.goto(plan(app));
  await page.getByRole("link", { name: "Timeline and finished work" }).click();
  await expect(page).toHaveURL(/\/graph\?project=vmt/);
});
