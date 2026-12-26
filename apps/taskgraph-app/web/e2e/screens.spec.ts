import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { expect, openDecision, test } from "./fixtures";

// Screenshots for review. Run with SHOTS_DIR=<folder> and optional SHOTS_PREFIX (default "app"); skipped otherwise.
const dir = process.env.SHOTS_DIR;
const prefix = process.env.SHOTS_PREFIX ?? "app";
test.skip(!dir, "set SHOTS_DIR to take screenshots");

test("screenshots of Decisions, Live and Plan", async ({ page, app }, info) => {
  mkdirSync(dir!, { recursive: true });
  const tag = info.project.name.replace("phone", "375").replace("desktop", "1280");
  const shot = (view: string) => page.screenshot({ path: join(dir!, `${prefix}-${view}-${tag}.png`) });
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await expect(page.locator("[data-row]")).toHaveCount(4);
  await shot("decisions");
  await openDecision(page, app, app.ids.decisions.d57);
  await shot("decision");
  await page.goto(`${app.url}/?project=vmt#/live`);
  await expect(page.locator("[data-task]")).toHaveCount(3);
  await shot("live");
  await page.goto(`${app.url}/?project=vmt#/plan`);
  await expect(page.locator("[data-node]").first()).toBeVisible();
  await shot("plan");
  await page.getByRole("button", { name: "Graph" }).click();
  await expect(page.locator("[data-sheet]")).toBeVisible();
  await shot("graph");
  await page.getByLabel("Show only what a goal needs").selectOption({ index: 1 });
  await expect(page.getByText(/of \d+ done/)).toBeVisible();
  await page.waitForTimeout(500);
  await shot("goal");
  await page.getByLabel("Show only what a goal needs").selectOption("");
  await page.getByRole("button", { name: "Done", exact: true }).click();
  await shot("done");
});
