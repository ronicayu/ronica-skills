import { expect, noSidewaysScroll, openProjects, test } from "./fixtures";

test("the projects of the server are in the menu, and a click opens one without a new load", async ({ page, app }) => {
  const problems: string[] = [];
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(String(e)));
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await expect(page.locator("[data-row]")).toHaveCount(4);
  await page.evaluate(() => Object.assign(window, { kept: true }));
  const menu = await openProjects(page);
  await expect(menu.getByRole("link")).toHaveText([/^All projects/, /^vmt/, /^web-docs/]);
  await menu.getByRole("link", { name: /web-docs/ }).click();
  await expect(page).toHaveURL(/\/\?project=web-docs#\/decisions$/);
  await expect(page.locator("[data-row]")).toHaveCount(0);
  expect(await page.evaluate(() => "kept" in window)).toBe(true);
  await noSidewaysScroll(page);
  expect(problems).toEqual([]);
});

test("All projects shows the decisions of each one with its name", async ({ page, app }) => {
  await page.goto(`${app.url}/#/decisions`);
  await expect(page.locator("[data-row]")).toHaveCount(4);
  await expect(page.locator("[data-row]").first()).toContainText("vmt · ");
  await expect(page.getByRole("navigation", { name: "Views" }).getByRole("link")).toHaveCount(2);
});

test("the appearance menu changes to dark, and a new load keeps it", async ({ page, app }) => {
  const problems: string[] = [];
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await page.getByRole("button", { name: "Appearance" }).click();
  await page.getByRole("menuitemradio", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  expect(problems).toEqual([]);
});
