import AxeBuilder from "@axe-core/playwright";
import { expect, noSidewaysScroll, test } from "./fixtures";

test("Settings shows how the Manager is set up, and every setting on request", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/live`);
  await page.getByRole("navigation", { name: "Views" }).getByRole("link", { name: "Settings" }).click();
  const rows = page.locator("[data-setting]");
  await expect(rows).toHaveCount(4);
  await expect(page.locator('[data-setting="implementation"]')).toContainText("sonnet \u00b7 high");
  await expect(page.locator('[data-setting="max_parallel"]')).toContainText(".agentic-team.local.toml");
  await page.getByRole("button", { name: "All settings" }).click();
  await expect(page.locator('[data-setting="permission_mode"]')).toContainText("Default");
  await noSidewaysScroll(page);
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => v.id)).toEqual([]);
});
