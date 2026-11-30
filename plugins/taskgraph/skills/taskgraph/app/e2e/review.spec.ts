import AxeBuilder from "@axe-core/playwright";
import { expect, startApp, test } from "./fixtures";

test("a server on Python below 3.11 shows an alert and read-only cards", async ({ page }) => {
  const app = await startApp({ python: "3.10" });
  try {
    await app.identify(page);
    await page.goto(`${app.url}/?project=vmt#/decisions`);
    const alert = page.getByRole("alert").filter({ hasText: "Answers are off" });
    await expect(alert).toContainText("Answers are off on this server");
    await expect(alert).toContainText("older than 3.11");
    await expect(page.getByRole("radio")).toHaveCount(0);
    await expect(page.getByText("Read-only here").first()).toBeVisible();
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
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
