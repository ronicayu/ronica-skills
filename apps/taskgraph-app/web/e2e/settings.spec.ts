import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { expect, noSidewaysScroll, test } from "./fixtures";

const row = (page: Page, name: string) => page.locator(`[data-setting="${name}"]`);

async function noAxeFaults(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => v.id)).toEqual([]);
}

test("Settings shows how the Manager is set up, and every setting on request", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/live`);
  await page.getByRole("navigation", { name: "Views" }).getByRole("link", { name: "Settings" }).click();
  await expect(row(page, "implementation")).toContainText("sonnet \u00b7 high");
  await expect(row(page, "max_parallel")).toContainText(".agentic-team.local.toml");
  await expect(row(page, "permission_mode")).toHaveCount(0);
  await page.getByRole("button", { name: "All settings" }).click();
  await expect(row(page, "permission_mode")).toContainText("Default");
  await expect(row(page, "permission_mode").getByRole("button", { name: /^Change/ })).toHaveCount(0);
  await noSidewaysScroll(page);
  await noAxeFaults(page);
});

test("the tabs stay on one line, and the current one is in view when they do not fit", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/settings`);
  const nav = page.getByRole("navigation", { name: "Views" });
  const settings = nav.getByRole("link", { name: "Settings" });
  await expect(settings).toBeInViewport({ ratio: 0.99 });
  await page.evaluate(() => void (document.documentElement.style.fontSize = "20px"));
  await nav.getByRole("link", { name: "Plan" }).click();
  await expect(nav.getByRole("link", { name: "Plan" })).toBeInViewport({ ratio: 0.99 });
  await settings.click();
  await expect(settings).toBeInViewport({ ratio: 0.99 });
  for (const link of await nav.getByRole("link").all()) expect(await link.evaluate((el) => el.scrollHeight - el.clientHeight)).toBe(0);
  await noSidewaysScroll(page);
});

test("a setting is changed and restored on the page", async ({ page, app }) => {
  const local = () => readFileSync(app.file(".agentic-team.local.toml"), "utf8");
  await page.goto(`${app.url}/?project=vmt#/settings`);
  const parallel = row(page, "max_parallel");
  await parallel.getByRole("button", { name: "Change max_parallel" }).click();
  await parallel.getByRole("spinbutton").fill("7");
  await noSidewaysScroll(page);
  await noAxeFaults(page);
  await page.keyboard.press("Enter");
  await expect(parallel.locator("dd")).toContainText("7");
  expect(local()).toBe("[sessions]\nmax_parallel = 7\n");

  const tier = row(page, "implementation");
  await tier.getByRole("button", { name: "Change implementation" }).click();
  await tier.getByRole("combobox", { name: "implementation: Model" }).selectOption("opus");
  await tier.getByRole("combobox", { name: "implementation: Effort" }).selectOption("medium");
  await tier.getByRole("button", { name: "Save" }).click();
  await expect(tier).toContainText("opus \u00b7 medium");
  await tier.getByRole("button", { name: /^Back to sonnet \u00b7 high/ }).click();
  await expect(tier).toContainText("sonnet \u00b7 high");
  await expect(tier.getByRole("button", { name: /^Back to sonnet \u00b7 high/ })).toHaveCount(0);
  expect(local()).not.toContain("implementation");
});
