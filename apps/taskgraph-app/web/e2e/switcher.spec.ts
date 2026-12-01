import { expect, noSidewaysScroll, test } from "./fixtures";

test("the switcher lists the projects of the server and opens the one that is chosen", async ({ page, app }) => {
  const problems: string[] = [];
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(String(e)));
  await page.goto(`${app.url}/?project=vmt#/decisions`);
  await expect(page.locator('[data-slot="card"][data-id]')).toHaveCount(4);
  const switcher = page.getByRole("combobox", { name: "Project" });
  await expect(switcher).toHaveValue("vmt");
  await expect(switcher.getByRole("option")).toHaveText(["vmt", "web-docs"]);
  await switcher.selectOption("web-docs");
  await expect(page).toHaveURL(/\/\?project=web-docs#\/decisions$/);
  await expect(page.getByRole("combobox", { name: "Project" })).toHaveValue("web-docs");
  await expect(page.locator('[data-slot="card"][data-id]')).toHaveCount(0);
  await noSidewaysScroll(page);
  expect(problems).toEqual([]);
});
