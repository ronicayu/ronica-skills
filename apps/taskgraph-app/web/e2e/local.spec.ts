import { LOGIN, expect, noSidewaysScroll, openDecision, startApp, test } from "./fixtures";

// The page is opened at http://127.0.0.1:<port>/ with no page-gate header, as on a Mac of the owner.
test("with local trust the page at 127.0.0.1 answers a decision as the first decider", async ({ page }) => {
  const app = await startApp({ gate: false });
  try {
    const card = await openDecision(page, app, app.ids.decisions.d61);
    await expect(page.locator("[data-local-login]")).toHaveText(`You answer as ${LOGIN} (trusted localhost).`);
    await card.getByRole("radio", { name: /按显存动态调整/ }).click();
    await card.getByRole("button", { name: /^Answer: 按显存动态调整/ }).click();
    await expect(card.locator('[data-result="recorded"]')).toBeVisible();
    expect(app.handlerCalls[0].argv).toEqual(expect.arrayContaining(["--choice=B", "--via=page", `--by=${LOGIN}`]));
    await noSidewaysScroll(page);
  } finally {
    await app.stop();
  }
});

test("with trust_localhost = false the page at 127.0.0.1 stays read-only and shows no note", async ({ page }) => {
  const app = await startApp({ gate: false, trust: false });
  try {
    const card = await openDecision(page, app, app.ids.decisions.d61);
    await expect(card.getByText("You cannot answer this one here")).toBeVisible();
    await expect(page.locator("[data-local-login]")).toHaveCount(0);
  } finally {
    await app.stop();
  }
});
