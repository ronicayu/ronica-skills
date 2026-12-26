import { LOGIN, PLUGIN_TG, expect, noSidewaysScroll, openDecision, python, startApp, test } from "./fixtures";

const open = (app: { url: string }) => `${app.url}/?project=vmt#/decisions`;

test("answer with a listed option and a note", async ({ page, app }) => {
  const card = await openDecision(page, app, app.ids.decisions.d61);
  await card.getByRole("radio", { name: /按显存动态调整/ }).click();
  await expect(card.getByRole("radio", { name: /按显存动态调整/ })).toBeChecked();
  await card.getByLabel("Add a note (optional)").fill("下周三之前做完");
  await card.getByRole("button", { name: /^Answer: 按显存动态调整/ }).click();
  await expect(card.locator('[data-result="recorded"]')).toContainText(/Recorded: 按显存动态调整/);
  await expect(card.locator("[data-result]")).toContainText("The Manager has it.");
  const call = app.handlerCalls[0];
  expect(call.argv).toEqual(expect.arrayContaining(["--choice=B", "--via=page", `--by=${LOGIN}`, "--json"]));
  expect(call.files.note).toBe("下周三之前做完");
  expect(call.argv.join(" ")).not.toContain("下周三");
  await expect(page.locator("[data-row]")).toHaveCount(3, { timeout: 10_000 });
  await expect(page.locator("[data-row]").first()).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("button", { name: /^Answered/ })).toContainText("3");
  await expect(page.getByRole("link", { name: /^Decisions/ })).toContainText("3 decisions wait for you");
  await noSidewaysScroll(page);
});

test("keyboard: arrow keys move the choice and Space selects", async ({ page, app }) => {
  const card = await openDecision(page, app, app.ids.decisions.d57);
  const radios = card.getByRole("radio");
  await radios.first().focus();
  await page.keyboard.press("ArrowDown");
  await expect(radios.nth(1)).toBeFocused();
  await page.keyboard.press("Space");
  await expect(radios.nth(1)).toBeChecked();
  await expect(card.getByRole("button", { name: /^Answer: / })).toBeEnabled();
});

test("Other answer: focus moves into the field, send needs 1 to 4,000 characters", async ({ page, app }) => {
  const card = await openDecision(page, app, app.ids.decisions.d61);
  await card.getByRole("radio", { name: /Something else/ }).click();
  const field = card.getByLabel(/Your answer/);
  await expect(field).toBeFocused();
  const send = card.getByRole("button", { name: "Send answer" });
  await expect(send).toBeDisabled();
  await field.fill("   ");
  await expect(send).toBeDisabled();
  await field.fill("x".repeat(4001));
  await expect(card).toContainText("Too long: 4,001 of 4,000 characters.");
  await expect(card.locator("[data-count]")).toHaveText("4,001 / 4,000");
  await expect(send).toBeDisabled();
  await field.fill("先保持 2，4K 任务单独排队。");
  await expect(card.locator("[data-count]")).toHaveText("");
  await expect(send).toBeEnabled();
  await send.click();
  await expect(card.locator('[data-result="recorded"]')).toContainText("Recorded: “先保持 2");
  await expect(card.locator("[data-result]")).toContainText("The tasks wait until the Manager has planned again.");
  const call = app.handlerCalls[0];
  expect(call.argv.some((a: string) => a.startsWith("--custom-file="))).toBe(true);
  expect(call.argv.some((a: string) => a.startsWith("--choice"))).toBe(false);
  expect(call.files.custom).toBe("先保持 2，4K 任务单独排队。");
  await expect(page.locator("[data-row]").first()).toBeVisible({ timeout: 10_000 });
  await page.getByRole("button", { name: /^Answered/ }).click();
  await page.locator("[data-row]", { hasText: "渲染队列的并发上限" }).click();
  const row = page.locator("[data-answered]");
  await expect(row.locator('[data-tag="replan"]')).toHaveText("Needs re-plan");
  await expect(row).toContainText("先保持 2，4K 任务单独排队。");
});

test("a lost race shows the winner and can be sent as an override", async ({ page, app }) => {
  const card = await openDecision(page, app, app.ids.decisions.d63);
  await card.getByRole("radio", { name: /沿用旧版/ }).click();
  await card.getByRole("button", { name: /^Answer: 沿用旧版/ }).click();
  const result = card.locator('[data-result="lost"]');
  await expect(result).toContainText("Already decided by the Manager");
  await expect(result).toContainText("换成新版");
  await expect(result).toContainText("Your answer was not recorded: 沿用旧版");
  await result.getByRole("button", { name: "Send mine as override" }).click();
  await expect(card.locator('[data-result="override"]')).toContainText("Override sent: 沿用旧版");
  expect(app.handlerCalls.at(-1).argv).toContain("--override");
  expect(app.handlerCalls.at(-1).argv).toEqual(expect.arrayContaining(["--choice=B"]));
});

test("a failure before the row keeps the choice, and a retry works", async ({ page, app }) => {
  app.update("handler.json", (c) => (c.fail = [app.ids.decisions.d64]));
  const card = await openDecision(page, app, app.ids.decisions.d64);
  await card.getByRole("radio", { name: /保留，再观察/ }).click();
  await card.getByRole("button", { name: /^Answer: 保留，再观察/ }).click();
  await expect(card.getByRole("alert")).toContainText("Not recorded");
  await expect(card.getByRole("radio", { name: /保留，再观察/ })).toBeChecked();
  app.update("handler.json", (c) => (c.fail = []));
  await card.getByRole("button", { name: /^Answer: 保留，再观察/ }).click();
  await expect(card.locator("[data-result]")).toContainText("Recorded: 保留，再观察");
});

test("a stale CSRF token is renewed and the choice stays", async ({ page, app }) => {
  let first = true;
  await page.route("**/api/decisions/*/answer?*", (route) => {
    if (!first) return route.continue();
    first = false;
    return route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({ http_status: 403, state: "refused", code: "csrf", message: "stale" }) });
  });
  const card = await openDecision(page, app, app.ids.decisions.d61);
  await card.getByRole("radio", { name: /保持 2/ }).click();
  await card.getByRole("button", { name: /^Answer: 保持 2/ }).click();
  await expect(card.getByRole("alert")).toContainText("Press send again");
  await expect(card.getByRole("radio", { name: /保持 2/ })).toBeChecked();
  await card.getByRole("button", { name: /^Answer: 保持 2/ }).click();
  await expect(card.locator("[data-result]")).toContainText("Recorded: 保持 2");
});

test("without page-gate the cards are read-only and a POST is refused", async ({ page }) => {
  const app = await startApp({ gate: false, trust: false });
  try {
    const card = await openDecision(page, app, app.ids.decisions.d57);
    await expect(card.getByText("You cannot answer this one here")).toBeVisible();
    await expect(card.getByText(/run: run\.py decide \d+ --choice/)).toBeVisible();
    await expect(page.getByRole("radio")).toHaveCount(0);
    const token = await page.locator('meta[name="tg-csrf"]').getAttribute("content");
    const res = await page.request.post(`${app.url}/api/decisions/${app.ids.decisions.d57}/answer`, { data: { choice: "A" }, headers: { "X-Taskgraph-CSRF": token! } });
    expect(res.status()).toBe(403);
    expect((await res.json()).message).toContain("run.py decide");
    expect(app.handlerCalls).toHaveLength(0);
  } finally {
    await app.stop();
  }
});

test("without a handler the cards are read-only", async ({ page }) => {
  const app = await startApp({ handler: false });
  try {
    await app.identify(page);
    const card = await openDecision(page, app, app.ids.decisions.d57);
    await expect(card.getByText("No decision handler is registered")).toBeVisible();
    await expect(page.getByRole("radio")).toHaveCount(0);
  } finally {
    await app.stop();
  }
});

test("when every decision is answered the page says so", async ({ page, app }) => {
  for (const id of Object.values(app.ids.decisions).slice(0, 4)) {
    const { spawnSync } = await import("node:child_process");
    spawnSync(python(), [PLUGIN_TG, "--db", app.file("tg.db"), "--project", "vmt", "done", String(id)]);
  }
  await page.goto(open(app));
  await expect(page.getByText("No decision waits for you")).toBeVisible();
  await expect(page.getByRole("link", { name: /^Decisions/ })).toHaveText("Decisions");
});
