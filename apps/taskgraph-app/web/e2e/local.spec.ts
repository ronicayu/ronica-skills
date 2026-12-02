import { LOGIN, expect, noSidewaysScroll, startApp, test } from "./fixtures";

// The page is opened at http://127.0.0.1:<port>/ with no page-gate header, as on a Mac of the owner.
test("with local trust the page at 127.0.0.1 answers a decision as the first decider", async ({ page }) => {
  const app = await startApp({ gate: false });
  try {
    await page.goto(`${app.url}/?project=vmt#/decisions`);
    await expect(page.locator("[data-local-login]")).toHaveText(`Answering as ${LOGIN} (trusted localhost)`);
    const card = page.locator(`[data-slot="card"][data-id="${app.ids.decisions.d61}"]`);
    await card.getByRole("radio", { name: /按显存动态调整/ }).click();
    await card.getByRole("button", { name: "Answer B" }).click();
    await expect(card.locator(".result.ok")).toContainText("Recorded: B");
    expect(app.handlerCalls[0].argv).toEqual(expect.arrayContaining(["--choice=B", "--via=page", `--by=${LOGIN}`]));
    await noSidewaysScroll(page);
  } finally {
    await app.stop();
  }
});

test("with trust_localhost = false the page at 127.0.0.1 stays read-only and shows no note", async ({ page }) => {
  const app = await startApp({ gate: false, trust: false });
  try {
    await page.goto(`${app.url}/?project=vmt#/decisions`);
    await expect(page.locator('[data-slot="card"][data-id]').first().getByText("Read-only here")).toBeVisible();
    await expect(page.locator("[data-local-login]")).toHaveCount(0);
  } finally {
    await app.stop();
  }
});
