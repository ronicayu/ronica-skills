import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, openDecision, openProjects, startApp, test } from "./fixtures";

async function serious(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  return violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
}

test("Live, closed and open, has no serious accessibility violation", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/live`);
  await expect(page.locator("[data-task]")).toHaveCount(3);
  expect(await serious(page)).toEqual([]);
  await page.locator("[data-task] > button").first().click();
  await page.getByRole("button", { name: "Show the log" }).first().click();
  expect(await serious(page)).toEqual([]);
});

test("Plan, as graph, as list, as finished work and with a task open, has no serious accessibility violation", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/plan`);
  await page.getByRole("button", { name: "Graph" }).click();
  await expect(page.locator("[data-node]").first()).toBeVisible();
  expect(await serious(page)).toEqual([]);
  await page.getByRole("button", { name: "Done", exact: true }).click();
  expect(await serious(page)).toEqual([]);
  await page.getByRole("button", { name: "List" }).click();
  expect(await serious(page)).toEqual([]);
  await page.locator("[data-node]").first().click();
  await expect(page.locator("[data-panel]")).toBeVisible();
  expect(await serious(page)).toEqual([]);
});

test("the list of decisions, the answered ones and the project menu have no serious accessibility violation", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await expect(page.locator("[data-row]")).toHaveCount(4);
  expect(await serious(page)).toEqual([]);
  await page.getByRole("button", { name: /^Answered/ }).click();
  await expect(page.locator("[data-row]")).toHaveCount(2);
  expect(await serious(page)).toEqual([]);
  await openProjects(page);
  expect(await serious(page)).toEqual([]);
});

test("a decision in each step of an answer has no serious accessibility violation", async ({ page, app }) => {
  const card = await openDecision(page, app, app.ids.decisions.d61);
  expect(await serious(page)).toEqual([]);
  await card.getByRole("radio", { name: /Something else/ }).click();
  await card.getByLabel(/Your answer/).fill("x".repeat(4100));
  expect(await serious(page)).toEqual([]);
  await card.getByLabel(/Your answer/).fill("my own answer");
  await card.getByRole("button", { name: "Send answer" }).click();
  await expect(card.locator("[data-result]")).toBeVisible();
  expect(await serious(page)).toEqual([]);
});

test("a lost race has no serious accessibility violation", async ({ page, app }) => {
  const card = await openDecision(page, app, app.ids.decisions.d63);
  await card.getByRole("radio", { name: /沿用旧版/ }).click();
  await card.getByRole("button", { name: /^Answer: / }).click();
  await expect(card.locator('[data-result="lost"]')).toBeVisible();
  expect(await serious(page)).toEqual([]);
});

test("the read-only page has no serious accessibility violation", async ({ page }) => {
  const app = await startApp({ gate: false, trust: false });
  try {
    await openDecision(page, app, app.ids.decisions.d57);
    expect(await serious(page)).toEqual([]);
  } finally {
    await app.stop();
  }
});
