import AxeBuilder from "@axe-core/playwright";
import { expect, noSidewaysScroll, openProjects, test } from "./fixtures";

const serious = async (page: Parameters<typeof openProjects>[0]) => (await new AxeBuilder({ page }).analyze()).violations.filter((v) => v.impact === "serious" || v.impact === "critical");

test("a GitHub project that could not refresh says that it is out of date", async ({ page, app }) => {
  await page.route("**/api/projects", (route) => route.fulfill({ json: [{ name: "vmt", backend: "github", error: null }, { name: "web-docs", backend: "sqlite", error: null }] }));
  await page.route("**/api/decisions?*", async (route) => {
    const res = await route.fetch();
    await route.fulfill({ response: res, json: { ...(await res.json()), store: { backend: "github", stale: true, error: "gh: API rate limit exceeded", refreshed_at: "2026-12-02T09:20:04Z" } } });
  });
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await expect(page.getByText("Out of date")).toHaveAttribute("title", /rate limit/);
  await expect(page.locator("[data-row]")).toHaveCount(4);
  await noSidewaysScroll(page);
  expect(await serious(page)).toEqual([]);
  await expect((await openProjects(page)).getByRole("link", { name: /vmt · GitHub/ })).toBeVisible();
});

test("a project that cannot be read says why and keeps the project list", async ({ page, app }) => {
  const broken = { status: 502, json: { http_status: 502, error: "project_error", message: "error: project vmt is not in .taskgraph.toml" } };
  await page.route("**/api/{decisions,live}?*", (route) => route.fulfill(broken));
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await expect(page.getByRole("alert").filter({ hasText: "This project cannot be read" })).toContainText("not in .taskgraph.toml");
  expect(await serious(page)).toEqual([]);
  await expect((await openProjects(page)).getByRole("link", { name: /web-docs/ })).toBeVisible();
});
