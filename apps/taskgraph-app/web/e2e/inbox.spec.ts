import { expect, noSidewaysScroll, openDecision, test } from "./fixtures";

test("the inbox lists the open decisions, most urgent first", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  const rows = page.locator("[data-row]");
  await expect(rows).toHaveCount(4);
  const d = app.ids.decisions;
  for (const [n, id] of [d.d57, d.d61, d.d63, d.d64].entries()) await expect(rows.nth(n)).toHaveAttribute("data-row", String(id));
  await expect(rows.nth(0)).toContainText(/Overdue \d+ min/);
  await expect(rows.nth(1)).toContainText(/in [45] h/);
  await expect(rows.nth(2)).toContainText(/in 2 d/);
  await expect(rows.nth(3)).toContainText(/wait/);
  await expect(page.getByRole("link", { name: /^Decisions/ })).toContainText("4 decisions wait for you");
  await noSidewaysScroll(page);
});

test("a decision shows the question, its evidence and what waits for it", async ({ page, app }) => {
  const card = await openDecision(page, app, app.ids.decisions.d57);
  await expect(card.locator('[data-pill="recommended"]')).toHaveText("Recommended");
  await expect(card.locator('[data-pill="default"]')).toHaveText("Default");
  await expect(card.locator("[data-why]")).toContainText("Why it is recommended.");
  await expect(card.locator("[data-description] blockquote")).toContainText("3,214");
  await expect(card.locator("[data-waiting]").filter({ visible: true })).toContainText("字幕编辑器 v2");
  await expect(card.getByRole("link", { name: /Report of attempt 2/ })).toHaveAttribute("rel", /noopener/);
  await expect(card.locator("[data-ref]").filter({ visible: true })).toContainText("legacy_reader.ts:88");
  await noSidewaysScroll(page);
});

test("the answered ones show the answer, and an own answer that waits for a re-plan", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await page.getByRole("button", { name: /^Answered/ }).click();
  await expect(page.locator("[data-row]")).toHaveCount(2);
  await expect(page.locator("[data-row]", { hasText: "字幕默认字体" })).toContainText("换，但只用于新项目");
  await page.locator("[data-row]", { hasText: "素材库的缩略图" }).click();
  const custom = page.locator("[data-answered]");
  await expect(custom).toContainText("Own answer");
  await expect(custom.locator('[data-tag="replan"]')).toHaveText("Needs re-plan");
  await expect(custom).toContainText("两个方案都先不做");
  await expect(custom.getByRole("link", { name: `#${app.ids.tasks.t380}` })).toHaveAttribute("href", `./?project=vmt#/plan/${app.ids.tasks.t380}`);
  await noSidewaysScroll(page);
});

test("a link to an answered decision opens it", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions/${app.ids.decisions.h52}`);
  await expect(page.locator(`[data-answered="${app.ids.decisions.h52}"]`)).toContainText("新字体覆盖更多字符，但旧项目会变样。");
});

test("the page runs under its CSP without a console error", async ({ page, app }) => {
  const problems: string[] = [];
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(String(e)));
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await expect(page.locator("[data-row]")).toHaveCount(4);
  await page.locator("[data-row]").first().click();
  await page.getByRole("radio", { name: /Something else/ }).click();
  await page.goto(`${app.url}/?project=vmt#/live`);
  await expect(page.locator("[data-task]")).toHaveCount(3);
  await page.goto(`${app.url}/?project=vmt#/plan`);
  await page.getByRole("button", { name: "Graph" }).click();
  await expect(page.locator("[data-node]").first()).toBeVisible();
  expect(problems).toEqual([]);
  const csp = (await page.request.get(`${app.url}/`)).headers()["content-security-policy"];
  expect(csp).toContain("style-src-attr 'unsafe-inline'");
  expect(csp).toContain("frame-ancestors 'none'");
});
