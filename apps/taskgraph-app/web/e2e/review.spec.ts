import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import { expect, startApp, test } from "./fixtures";

test("an old Taskgraph shows the update banner on both views and no card", async ({ page }) => {
  const app = await startApp({ tg: join(dirname(fileURLToPath(import.meta.url)), "fixtures", "old_tg.py") });
  try {
    await app.identify(page);
    await page.goto(`${app.url}/?project=vmt#/decisions`);
    const alert = page.getByRole("alert").filter({ hasText: "Taskgraph is too old" });
    await expect(alert).toContainText("older than 1.26.0");
    await expect(alert).toContainText("claude plugin update taskgraph@ronica-skills");
    await expect(page.locator('[data-slot="card"][data-id]')).toHaveCount(0);
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
    await page.goto(`${app.url}/?project=vmt#/live`);
    await expect(page.getByRole("alert").filter({ hasText: "Taskgraph is too old" })).toBeVisible();
    expect((await page.request.get(`${app.url}/version?project=vmt`)).status()).toBe(503);
  } finally {
    await app.stop();
  }
});

test("the graph page still draws under its content security policy", async ({ page, app }) => {
  const problems: string[] = [];
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(String(e)));
  const response = await page.goto(`${app.url}/graph?project=vmt`);
  expect(response?.headers()["content-security-policy"]).toContain("default-src 'none'");
  await expect(page.locator("canvas").first()).toBeVisible();
  expect(problems.filter((p) => /content security policy|refused to/i.test(p))).toEqual([]);
});
