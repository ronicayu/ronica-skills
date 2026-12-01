import { LOGIN, expect, noSidewaysScroll, python, startApp, test } from "./fixtures";

const open = (app: { url: string }) => `${app.url}/?project=vmt#/decisions`;

test("answer with a listed option and a note", async ({ page, app }) => {
  await page.goto(open(app));
  const card = page.locator(`[data-slot="card"][data-id="${app.ids.decisions.d61}"]`);
  await card.getByRole("radio", { name: /按显存动态调整/ }).click();
  await expect(card.getByRole("radio", { name: /按显存动态调整/ })).toBeChecked();
  await card.getByLabel("Note for the Manager (optional)").fill("下周三之前做完");
  await card.getByRole("button", { name: "Answer B" }).click();
  await expect(card.locator(".result.ok")).toContainText("Recorded: B");
  await expect(card.locator(".result")).toContainText("Delivered to the Manager.");
  const call = app.handlerCalls[0];
  expect(call.argv).toEqual(expect.arrayContaining(["--choice=B", "--via=page", `--by=${LOGIN}`, "--json"]));
  expect(call.files.note).toBe("下周三之前做完");
  expect(call.argv.join(" ")).not.toContain("下周三");
  await expect(page.locator('[data-slot="card"][data-id]')).toHaveCount(3, { timeout: 10_000 });
  await expect(page.getByRole("tab", { name: /^History/ })).toContainText("3");
  await expect(page.getByRole("tab", { name: /^Decisions/ })).toContainText("3");
  await noSidewaysScroll(page);
});

test("keyboard: arrow keys move the choice and Space selects", async ({ page, app }) => {
  await page.goto(open(app));
  const card = page.locator(`[data-slot="card"][data-id="${app.ids.decisions.d57}"]`);
  const radios = card.getByRole("radio");
  await radios.first().focus();
  await page.keyboard.press("ArrowDown");
  await expect(radios.nth(1)).toBeFocused();
  await page.keyboard.press("Space");
  await expect(radios.nth(1)).toBeChecked();
  await expect(card.getByRole("button", { name: "Answer B" })).toBeEnabled();
  await card.getByRole("button", { name: "Cancel" }).click();
  await expect(radios.nth(1)).not.toBeChecked();
  await expect(card.getByRole("button", { name: "Answer B" })).toHaveCount(0);
});

test("Other answer: focus moves into the field, send needs 1 to 4,000 characters", async ({ page, app }) => {
  await page.goto(open(app));
  const card = page.locator(`[data-slot="card"][data-id="${app.ids.decisions.d61}"]`);
  await card.getByRole("radio", { name: /Other answer/ }).click();
  const field = card.getByLabel(/Your answer/);
  await expect(field).toBeFocused();
  const send = card.getByRole("button", { name: "Answer with your own" });
  await expect(send).toBeDisabled();
  await field.fill("   ");
  await expect(send).toBeDisabled();
  await field.fill("x".repeat(4001));
  await expect(card.locator('[data-slot="alert"]')).toContainText("Too long: 4,001 of 4,000 characters.");
  await expect(card.locator(".count")).toHaveText("4,001 / 4,000");
  await expect(send).toBeDisabled();
  await field.fill("先保持 2，4K 任务单独排队。");
  await expect(card.locator(".count")).toHaveText("");
  await expect(send).toBeEnabled();
  await send.click();
  await expect(card.locator(".result.warn")).toContainText("Recorded: your own answer");
  await expect(card.locator(".result")).toContainText("Tasks stay blocked until the Manager re-plans.");
  const call = app.handlerCalls[0];
  expect(call.argv.some((a: string) => a.startsWith("--custom-file="))).toBe(true);
  expect(call.argv.some((a: string) => a.startsWith("--choice"))).toBe(false);
  expect(call.files.custom).toBe("先保持 2，4K 任务单独排队。");
  await expect(page.locator('[data-slot="card"][data-id]')).toHaveCount(3, { timeout: 10_000 });
  await page.getByRole("tab", { name: /^History/ }).click();
  const row = page.locator(".hrow", { hasText: "渲染队列的并发上限" });
  await expect(row.locator('[data-tag="replan"]')).toHaveText("Needs re-plan");
  await expect(row).toContainText("先保持 2，4K 任务单独排队。");
});

test("a lost race shows the winner and can be sent as an override", async ({ page, app }) => {
  await page.goto(open(app));
  const card = page.locator(`[data-slot="card"][data-id="${app.ids.decisions.d63}"]`);
  await card.getByRole("radio", { name: /沿用旧版/ }).click();
  await card.getByRole("button", { name: "Answer B" }).click();
  const result = card.locator(".result.bad");
  await expect(result).toContainText("Already decided by the Manager");
  await expect(result).toContainText("A");
  await expect(result).toContainText("换成新版");
  await expect(result).toContainText("Your answer B was not recorded.");
  await result.getByRole("button", { name: "Send B as override" }).click();
  await expect(card.locator(".result.warn")).toContainText("Override sent: B");
  expect(app.handlerCalls.at(-1).argv).toContain("--override");
  expect(app.handlerCalls.at(-1).argv).toEqual(expect.arrayContaining(["--choice=B"]));
});

test("a failure before the row keeps the choice, and a retry works", async ({ page, app }) => {
  app.update("handler.json", (c) => (c.fail = [app.ids.decisions.d64]));
  await page.goto(open(app));
  const card = page.locator(`[data-slot="card"][data-id="${app.ids.decisions.d64}"]`);
  await card.getByRole("radio", { name: /保留，再观察/ }).click();
  await card.getByRole("button", { name: "Answer B" }).click();
  await expect(card.getByRole("alert")).toContainText("Not recorded");
  await expect(card.getByRole("radio", { name: /保留，再观察/ })).toBeChecked();
  app.update("handler.json", (c) => (c.fail = []));
  await card.getByRole("button", { name: "Answer B" }).click();
  await expect(card.locator(".result")).toContainText("Recorded: B");
});

test("a stale CSRF token is renewed and the choice stays", async ({ page, app }) => {
  await page.goto(open(app));
  let first = true;
  await page.route("**/api/decisions/*/answer?*", (route) => {
    if (!first) return route.continue();
    first = false;
    return route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({ http_status: 403, state: "refused", code: "csrf", message: "stale" }) });
  });
  const card = page.locator(`[data-slot="card"][data-id="${app.ids.decisions.d61}"]`);
  await card.getByRole("radio", { name: /保持 2/ }).click();
  await card.getByRole("button", { name: "Answer A" }).click();
  await expect(card.getByRole("alert")).toContainText("Press send again");
  await expect(card.getByRole("radio", { name: /保持 2/ })).toBeChecked();
  await card.getByRole("button", { name: "Answer A" }).click();
  await expect(card.locator(".result.ok")).toContainText("Recorded: A");
});

test("without page-gate the cards are read-only and a POST is refused", async ({ page }) => {
  const app = await startApp({ gate: false });
  try {
    await page.goto(open(app));
    const card = page.locator('[data-slot="card"][data-id]').first();
    await expect(card.getByText("Read-only here")).toBeVisible();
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
    await page.goto(open(app));
    await expect(page.locator('[data-slot="card"][data-id]').first().getByText("No decision handler is registered")).toBeVisible();
    await expect(page.getByRole("radio")).toHaveCount(0);
  } finally {
    await app.stop();
  }
});

test("when every decision is answered the page says so", async ({ page, app }) => {
  for (const id of Object.values(app.ids.decisions).slice(0, 4)) {
    const { spawnSync } = await import("node:child_process");
    spawnSync(python(), [`${new URL("../../scripts/tg.py", import.meta.url).pathname}`, "--db", app.file("tg.db"), "--project", "vmt", "done", String(id)]);
  }
  await page.goto(open(app));
  await expect(page.getByRole("heading", { name: "Nothing needs you" })).toBeVisible();
  await expect(page.getByRole("tab", { name: /^Decisions/ })).not.toContainText("0");
});
