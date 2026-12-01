import { join } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, noSidewaysScroll, test } from "./fixtures";

// A GitHub project that could not refresh: the page shows its cache with the "Out of date" badge, and the switcher marks the GitHub project.
test("an out-of-date GitHub store shows the badge and the switcher marks GitHub", async ({ page, app }, info) => {
  await page.route("**/api/decisions?*", async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    await route.fulfill({
      response: res,
      json: {
        ...body,
        store: { backend: "github", stale: true, error: "gh: API rate limit exceeded", refreshed_at: "2026-12-02T09:20:04Z" },
        projects: [{ name: "vmt", backend: "github", error: null }, { name: "web-docs", backend: "sqlite", error: null }],
      },
    });
  });
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  const badge = page.getByText("Out of date");
  await expect(badge).toBeVisible();
  await expect(badge).toHaveAttribute("title", /rate limit/);
  await expect(page.getByRole("combobox", { name: "Project" }).getByRole("option")).toHaveText(["vmt · GitHub", "web-docs"]);
  await expect(page.locator('[data-slot="card"][data-id]')).toHaveCount(4);
  await noSidewaysScroll(page);
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
  if (process.env.SHOTS_DIR) {
    const tag = info.project.name.replace("phone", "375").replace("desktop", "1280");
    await page.screenshot({ path: join(process.env.SHOTS_DIR, `${process.env.SHOTS_PREFIX ?? "app"}-switcher-stale-${tag}.png`), fullPage: false });
  }
});

test("a project that cannot be read says why and keeps the switcher", async ({ page, app }) => {
  await page.route("**/api/decisions?*", (route) =>
    route.fulfill({
      status: 502,
      json: { http_status: 502, error: "project_error", message: "error: project vmt is not in .taskgraph.toml", projects: [{ name: "vmt", backend: "github", error: "not in .taskgraph.toml" }, { name: "web-docs", backend: "sqlite", error: null }] },
    }),
  );
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await expect(page.getByRole("alert").filter({ hasText: "This project cannot be read" })).toContainText("not in .taskgraph.toml");
  await expect(page.getByRole("combobox", { name: "Project" })).toBeVisible();
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
});
