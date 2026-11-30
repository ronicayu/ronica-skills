import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, startApp, test } from "./fixtures";

async function serious(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  return violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
}

test("Live has no serious accessibility violation", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/live`);
  await expect(page.locator("[data-task]")).toHaveCount(3);
  expect(await serious(page)).toEqual([]);
});

test("Decisions, open and history, have no serious accessibility violation", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await expect(page.locator('[data-slot="card"][data-id]')).toHaveCount(4);
  expect(await serious(page)).toEqual([]);
  await page.getByRole("tab", { name: /^History/ }).click();
  await expect(page.locator(".hrow")).toHaveCount(2);
  expect(await serious(page)).toEqual([]);
});

test("a card in each confirm state has no serious accessibility violation", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  const card = page.locator(`[data-slot="card"][data-id="${app.ids.decisions.d61}"]`);
  await card.getByRole("button", { name: /Context and evidence/ }).click();
  await card.getByRole("radio", { name: /保持 2/ }).click();
  expect(await serious(page)).toEqual([]);
  await card.getByRole("radio", { name: /Other answer/ }).click();
  await card.getByLabel(/Your answer/).fill("x".repeat(4100));
  expect(await serious(page)).toEqual([]);
  await card.getByLabel(/Your answer/).fill("my own answer");
  await card.getByRole("button", { name: "Answer with your own" }).click();
  await expect(card.locator(".result")).toBeVisible();
  expect(await serious(page)).toEqual([]);
});

test("a lost race and the read-only footer have no serious accessibility violation", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  const card = page.locator(`[data-slot="card"][data-id="${app.ids.decisions.d63}"]`);
  await card.getByRole("radio", { name: /沿用旧版/ }).click();
  await card.getByRole("button", { name: "Answer B" }).click();
  await expect(card.locator(".result.bad")).toBeVisible();
  expect(await serious(page)).toEqual([]);
});

test("the read-only page has no serious accessibility violation", async ({ page }) => {
  const app = await startApp({ gate: false });
  try {
    await page.goto(`${app.url}/?project=vmt#/decisions`);
    await expect(page.locator('[data-slot="card"][data-id]')).toHaveCount(4);
    expect(await serious(page)).toEqual([]);
  } finally {
    await app.stop();
  }
});
