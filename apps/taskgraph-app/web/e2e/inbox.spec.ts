import { expect, noSidewaysScroll, test } from "./fixtures";

test("the inbox lists the open decisions, most urgent first", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  const cards = page.locator('[data-slot="card"][data-id]');
  await expect(cards).toHaveCount(4);
  const d = app.ids.decisions;
  await expect(cards.nth(0)).toHaveAttribute("data-id", String(d.d57));
  await expect(cards.nth(1)).toHaveAttribute("data-id", String(d.d61));
  await expect(cards.nth(2)).toHaveAttribute("data-id", String(d.d63));
  await expect(cards.nth(3)).toHaveAttribute("data-id", String(d.d64));
  await expect(page.getByRole("tab", { name: /^Decisions/ })).toContainText("4");
  await expect(cards.nth(0)).toContainText(/Overdue \d+ min/);
  await expect(cards.nth(1)).toContainText(/in [45] h/);
  await expect(cards.nth(2)).toContainText(/in 2 d/);
  await expect(cards.nth(3)).toContainText("No deadline · waits for you");
  await expect(cards.nth(0).locator('[data-pill="recommended"]')).toHaveText("Recommended");
  await expect(cards.nth(0).locator('[data-pill="default"]')).toHaveText("Default");
  await expect(cards.nth(0).locator(".lt")).toContainText("Long-term right");
  await expect(cards.nth(0).locator(".tchip").first()).toContainText("字幕编辑器 v2");
  await expect(cards.nth(0).locator(".impact")).toContainText("Blocks 3 tasks");
  await noSidewaysScroll(page);
});

test("the description shows the worker's question and the evidence opens", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  const card = page.locator('[data-slot="card"][data-id]').first();
  await expect(card.locator("[data-description] blockquote")).toContainText("3,214");
  await expect(card.getByRole("link", { name: /Report of attempt 2/ })).toBeHidden();
  await card.getByRole("button", { name: /Evidence/ }).click();
  await expect(card.getByRole("link", { name: /Report of attempt 2/ })).toHaveAttribute("rel", /noopener/);
  await expect(card.locator(".ev .ref")).toContainText("legacy_reader.ts:88");
});

test("history lists the answered decisions and a custom answer that waits for a re-plan", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await page.getByRole("tab", { name: /^History/ }).click();
  const rows = page.locator(".hrow");
  await expect(rows).toHaveCount(2);
  await expect(page.locator(".hrow", { hasText: "字幕默认字体" })).toContainText("换，但只用于新项目");
  const custom = page.locator(".hrow", { hasText: "素材库的缩略图" });
  await expect(custom.locator('[data-tag="custom"]')).toHaveText("Own answer");
  await expect(custom.locator('[data-tag="replan"]')).toHaveText("Needs re-plan");
  await expect(custom).toContainText("两个方案都先不做");
  await expect(custom).toContainText("wait for the Manager's re-plan");
  await expect(custom.getByRole("link", { name: `#${app.ids.tasks.t380}` })).toHaveAttribute("href", `#/live/${app.ids.tasks.t380}`);
  await noSidewaysScroll(page);
});

test("a decision link opens the history when the decision is answered", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions/${app.ids.decisions.h52}`);
  await expect(page.getByRole("tab", { name: /^History/ })).toHaveAttribute("aria-selected", "true");
});

test("the Plan tab leads to the graph page", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await page.getByRole("tab", { name: "Plan" }).click();
  await expect(page).toHaveURL(/\/graph\?project=vmt/);
});

test("the page runs under its CSP without a console error", async ({ page, app }) => {
  const problems: string[] = [];
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(String(e)));
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await expect(page.locator('[data-slot="card"][data-id]')).toHaveCount(4);
  await page.getByRole("radio", { name: /Other answer/ }).first().click();
  await page.goto(`${app.url}/?project=vmt#/live`);
  await expect(page.locator("[data-task]")).toHaveCount(3);
  expect(problems).toEqual([]);
  const csp = (await page.request.get(`${app.url}/`)).headers()["content-security-policy"];
  expect(csp).toContain("style-src-attr 'unsafe-inline'");
  expect(csp).toContain("frame-ancestors 'none'");
});
