import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "./fixtures";

// Screenshots for review. Run with SHOTS_DIR=<folder>; skipped otherwise.
const dir = process.env.SHOTS_DIR;
test.skip(!dir, "set SHOTS_DIR to take screenshots");

test("screenshots of Decisions and Live", async ({ page, app }, info) => {
  mkdirSync(dir!, { recursive: true });
  const name = info.project.name;
  const tag = name.replace("phone", "375").replace("desktop", "1280");
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await expect(page.locator("article.card")).toHaveCount(4);
  await page.screenshot({ path: join(dir!, `app-decisions-${tag}.png`), fullPage: true });
  await page.goto(`${app.url}/?project=vmt#/live`);
  await expect(page.locator(".live-card")).toHaveCount(3);
  await page.screenshot({ path: join(dir!, `app-live-${tag}.png`), fullPage: true });
});
