import AxeBuilder from "@axe-core/playwright";
import { expect, noSidewaysScroll, test } from "./fixtures";

// Axe runs with every rule except the one on the desktop summary rail, an older finding that the description does not touch.
const open = (app: { url: string }) => `${app.url}/?project=vmt#/decisions`;

test("a short description is visible under the title, as safe Markdown, without a toggle", async ({ page, app }) => {
  await page.goto(open(app));
  const card = page.locator(`[data-slot="card"][data-id="${app.ids.decisions.d64}"]`);
  const text = card.locator("[data-description]");
  await expect(text).toBeVisible();
  await expect(text).toContainText("过去 90 天没有任何调用。");
  await expect(text.locator("strong")).toHaveText("不可撤回");
  await expect(text).toHaveAttribute("lang", "zh-CN");
  await expect(card.getByRole("button", { name: "Show more" })).toHaveCount(0);
  const above = await card.evaluate((el) => el.querySelector("h2")!.compareDocumentPosition(el.querySelector("[data-description]")!) & Node.DOCUMENT_POSITION_FOLLOWING);
  expect(above).toBeTruthy();
  const beforeOptions = await text.evaluate((el) => el.compareDocumentPosition(el.closest('[data-slot="card"]')!.querySelector('[role="radiogroup"], ul[aria-label]')!) & Node.DOCUMENT_POSITION_FOLLOWING);
  expect(beforeOptions).toBeTruthy();
});

test("a long description is clamped to about six lines and Show more opens it", async ({ page, app }) => {
  await page.goto(open(app));
  const card = page.locator(`[data-slot="card"][data-id="${app.ids.decisions.d63}"]`);
  const text = card.locator("[data-description]");
  await expect(text).toBeVisible();
  const clamped = (await text.boundingBox())!.height;
  expect(clamped).toBeLessThanOrEqual(133);
  const more = card.getByRole("button", { name: "Show more" });
  await expect(more).toBeVisible();
  await expect(more).toHaveAttribute("aria-expanded", "false");
  await noSidewaysScroll(page);
  expect((await new AxeBuilder({ page }).disableRules(["landmark-complementary-is-top-level"]).analyze()).violations.map((v) => v.id)).toEqual([]);
  await more.click();
  await expect(card.getByRole("button", { name: "Show less" })).toHaveAttribute("aria-expanded", "true");
  expect((await text.boundingBox())!.height).toBeGreaterThan(clamped + 20);
  await noSidewaysScroll(page);
  expect((await new AxeBuilder({ page }).disableRules(["landmark-complementary-is-top-level"]).analyze()).violations.map((v) => v.id)).toEqual([]);
  await card.getByRole("button", { name: "Show less" }).click();
  expect((await text.boundingBox())!.height).toBeLessThanOrEqual(133);
});

test("a history row keeps the description collapsed and shows it without the Decided block", async ({ page, app }) => {
  await page.goto(open(app));
  await page.getByRole("tab", { name: /^History/ }).click();
  const row = page.locator(".hrow", { hasText: "字幕默认字体" });
  await expect(row.getByText("新字体覆盖更多字符")).toBeHidden();
  await row.getByRole("button", { name: "Description" }).click();
  await expect(row.getByText("新字体覆盖更多字符，但旧项目会变样。")).toBeVisible();
  await expect(row).not.toContainText("Decided #7");
  expect((await new AxeBuilder({ page }).disableRules(["landmark-complementary-is-top-level"]).analyze()).violations.map((v) => v.id)).toEqual([]);
});
