import { expect, noSidewaysScroll, openDecision, test } from "./fixtures";

test("a short description is visible under the title, as safe Markdown, without a toggle", async ({ page, app }) => {
  const card = await openDecision(page, app, app.ids.decisions.d64);
  const text = card.locator("[data-description]");
  await expect(text).toContainText("过去 90 天没有任何调用。");
  await expect(text.locator("strong")).toHaveText("不可撤回");
  await expect(text).toHaveAttribute("lang", "zh-CN");
  await expect(card.getByRole("button", { name: "Show more" })).toHaveCount(0);
  const beforeOptions = await text.evaluate((el) => el.compareDocumentPosition(document.querySelector('[role="radiogroup"]')!) & Node.DOCUMENT_POSITION_FOLLOWING);
  expect(beforeOptions).toBeTruthy();
});

test("where the answers stand below it, a long description is cut and Show more opens it", async ({ page, app }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  const card = await openDecision(page, app, app.ids.decisions.d63);
  const text = card.locator("[data-description]");
  const height = async () => (await text.boundingBox())!.height;
  const cut = await height();
  expect(cut).toBeLessThanOrEqual(224);
  const more = card.getByRole("button", { name: "Show more" });
  await expect(more).toHaveAttribute("aria-expanded", "false");
  await noSidewaysScroll(page);
  await more.click();
  await expect(card.getByRole("button", { name: "Show less" })).toHaveAttribute("aria-expanded", "true");
  expect(await height()).toBeGreaterThan(cut + 20);
  await noSidewaysScroll(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(card.getByRole("button", { name: /^Show/ })).toBeHidden();
});
