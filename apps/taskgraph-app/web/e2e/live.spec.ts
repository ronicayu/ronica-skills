import { expect, noSidewaysScroll, startApp, test } from "./fixtures";

const live = (app: { url: string }) => `${app.url}/?project=vmt#/live`;

test("Live shows each task in progress with its badges, the waiting prompt and the transcript tail", async ({ page, app }) => {
  await page.goto(live(app));
  const cards = page.locator("[data-task]");
  await expect(cards).toHaveCount(3);
  await expect(page.locator(".term")).toHaveCount(0);
  for (const button of await page.getByRole("button", { name: /Transcript/ }).all()) await button.click();
  await expect(cards.nth(0)).toContainText("字幕编辑器 v2");
  await expect(cards.nth(0).locator('[data-slot="badge"]')).toHaveText("Waiting: permission");
  await expect(cards.nth(0).locator('[data-slot="alert"]')).toContainText("Bash wants to run pnpm --filter api db:reset --force");
  await expect(cards.nth(0)).toContainText("Attempt 2");
  await expect(cards.nth(1)).toContainText("付费墙改版");
  await expect(cards.nth(1).locator('[data-slot="badge"]')).toHaveText("Working");
  await expect(cards.nth(1).locator(".red")).toHaveText("[redacted:token]");
  await expect(cards.nth(2).locator('[data-slot="badge"]')).toHaveText("Asked #88");
  await expect(cards.nth(2).getByRole("link", { name: /Asked #88/ })).toHaveAttribute("href", `#/decisions/${app.ids.decisions.d61}`);
  await expect(cards.nth(2).locator(".ln.res.err")).toContainText("2,184 chars cut");
  await expect(cards.nth(0).locator(".ln.res .red")).toHaveText("[file content hidden]");
  await expect(cards.nth(0)).toContainText("2 subagent and 3 thinking records hidden");
  await expect(page.getByRole("tab", { name: /^Live/ })).toContainText("1");
  await noSidewaysScroll(page);
});

test("a transcript starts closed, opens and closes again", async ({ page, app }) => {
  await page.goto(live(app));
  const card = page.locator("[data-task]").first();
  await expect(card.locator(".term")).toBeHidden();
  await card.getByRole("button", { name: /Transcript/ }).click();
  await expect(card.locator(".term")).toBeVisible();
  await card.getByRole("button", { name: /Transcript/ }).click();
  await expect(card.locator(".term")).toBeHidden();
});

test("Live polls every 5 s while the page is visible and stops when it is hidden", async ({ page, app }) => {
  await page.clock.install();
  const requests: string[] = [];
  page.on("request", (r) => r.url().includes("/api/live") && requests.push(r.url()));
  await page.goto(live(app));
  await expect(page.locator("[data-task]")).toHaveCount(3);
  const first = requests.length;
  expect(first).toBeGreaterThanOrEqual(1);

  app.update("provider.json", (c) => (c.tasks[String(app.ids.tasks.t412)].sessions[0].status = "busy"));
  await page.clock.runFor(2_000);
  expect(requests.length).toBe(first);
  await page.clock.runFor(3_500);
  await expect.poll(() => requests.length).toBe(first + 1);
  await expect(page.locator("[data-task]").first().locator('[data-slot="badge"]')).toHaveText("Working", { timeout: 10_000 });

  const hide = (state: "hidden" | "visible") =>
    page.evaluate((v) => {
      Object.defineProperty(document, "visibilityState", { configurable: true, get: () => v });
      Object.defineProperty(document, "hidden", { configurable: true, get: () => v === "hidden" });
      document.dispatchEvent(new Event("visibilitychange"));
    }, state);
  await hide("hidden");
  const frozen = requests.length;
  await page.clock.runFor(30_000);
  expect(requests.length).toBe(frozen);
  await hide("visible");
  await expect.poll(() => requests.length).toBe(frozen + 1);
});

test("a failing provider shows its message and keeps the task list", async ({ page, app }) => {
  app.update("provider.json", (c) => (c.fail = "boom: the provider broke"));
  await page.goto(live(app));
  await expect(page.getByRole("alert")).toContainText("provider failed: boom: the provider broke");
  await expect(page.locator("[data-task]")).toHaveCount(3);
  await expect(page.locator("[data-task]").first()).toContainText("No session is running for this task.");
});

test("without a provider Live says so", async ({ page }) => {
  const app = await startApp({ provider: false });
  try {
    await page.goto(live(app));
    await expect(page.locator('[data-slot="alert"]')).toContainText("No session provider for vmt");
  } finally {
    await app.stop();
  }
});

test("Live shows the Proof of the latest attempt: an https ref is a link, a path is text, nothing is embedded", async ({ page, app }) => {
  app.update("provider.json", (c) => {
    const t412 = c.tasks[String(app.ids.tasks.t412)];
    const [latest] = t412.sessions;
    latest.proof = { row: 9, status: "PASS", items: [
      { kind: "url", text: "the CI run", ref: "https://ci.example.com/runs/9" },
      { kind: "shot", text: "the banner shows Quota reached", ref: "/abs/project/.agentic-team/proof/task-412-2/limit-banner.png" },
    ] };
    t412.sessions.unshift({ ...latest, id: "old-attempt", attempt: 1, status: "ended", proof: { row: 3, status: "ISSUES", items: [{ kind: "doc", text: "the stale attempt", ref: null }] } });
  });
  await page.goto(live(app));
  const card = page.locator(`[data-task="${app.ids.tasks.t412}"]`);
  const proof = card.locator("[data-proof]");
  await expect(proof).toHaveCount(1);
  await expect(proof).toContainText("PASS · row #9");
  await expect(card).not.toContainText("the stale attempt");
  const link = proof.getByRole("link");
  await expect(link).toHaveCount(1);
  await expect(link).toHaveAttribute("href", "https://ci.example.com/runs/9");
  await expect(link).toHaveAttribute("target", "_blank");
  await expect(link).toHaveAttribute("rel", /noopener/);
  await expect(proof.locator(".ref")).toHaveText("limit-banner.png");
  await expect(proof.locator(".ref")).toHaveAttribute("title", /\/limit-banner\.png$/);
  await expect(page.locator("img, video, iframe")).toHaveCount(0);
  await noSidewaysScroll(page);
});

test("#/live/<id> shows one closed task with its proof and asks the provider for that task", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/live/${app.ids.tasks.t460}`);
  const cards = page.locator("[data-task]");
  await expect(cards).toHaveCount(1);
  await expect(cards.first()).toContainText("导出模块的配额提示");
  const proof = cards.first().locator("[data-proof]");
  await expect(proof).toContainText("test");
  await expect(proof.locator("[data-kind]")).toHaveCount(4);
  await expect(proof.getByRole("link")).toHaveAttribute("href", "https://ci.example.com/runs/812");
  await expect(page.getByRole("link", { name: "All tasks" })).toBeVisible();
  expect(app.providerCalls.some((c) => c.tasks.length === 1 && c.tasks[0] === app.ids.tasks.t460)).toBe(true);
});

test("a task number that does not exist says so", async ({ page, app }) => {
  await page.goto(`${app.url}/?project=vmt#/live/99999`);
  await expect(page.getByText("Task #99999 was not found in this project.")).toBeVisible();
});
