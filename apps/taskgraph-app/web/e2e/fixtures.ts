import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { test as base, expect, type Page } from "@playwright/test";

const here = dirname(fileURLToPath(import.meta.url));
const APP = join(here, "..", "..");
const REPO = join(APP, "..", "..");
export const PLUGIN_TG = join(REPO, "plugins", "taskgraph", "skills", "taskgraph", "scripts", "tg.py");
const ENTRY = join(APP, "server", "taskgraph-app");
const SEED = join(here, "fixtures", "seed.py");
export const LOGIN = "owner@example.com";
const PROOF = "e2e-proof-0123456789";

function python(): string {
  const wanted = [process.env.TG_PYTHON, "python3.13", "python3.12", "python3.11", "python3"].filter(Boolean) as string[];
  for (const bin of wanted) {
    const ok = spawnSync(bin, ["-c", "import sys; sys.exit(sys.version_info < (3, 11))"]);
    if (ok.status === 0) return bin;
  }
  throw new Error("The e2e suite needs Python 3.11 or later (set TG_PYTHON)");
}

// The tg the app reads with: the plugin's own tg.py, or the one TASKGRAPH_TEST_TG names (another checkout's, for example).
export function readTg(): string {
  return process.env.TASKGRAPH_TEST_TG || PLUGIN_TG;
}

export interface SeedOptions {
  gate?: boolean;
  handler?: boolean;
  provider?: boolean;
  trust?: boolean; // false writes trust_localhost = false; the default leaves it out, so local trust is on
  tg?: string; // the tg the app reads with, instead of readTg(): a script that exits 2 stands for an old Taskgraph
}

export class App {
  constructor(
    readonly url: string,
    readonly dir: string,
    readonly ids: { decisions: Record<string, number>; tasks: Record<string, number> },
    private proc: ChildProcess,
    readonly gate: boolean,
  ) {}

  file(name: string) {
    return join(this.dir, name);
  }

  json(name: string) {
    return JSON.parse(readFileSync(this.file(name), "utf8"));
  }

  update(name: string, change: (data: any) => void) {
    const data = this.json(name);
    change(data);
    writeFileSync(this.file(name), JSON.stringify(data));
  }

  lines(name: string): any[] {
    return existsSync(this.file(name)) ? readFileSync(this.file(name), "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l)) : [];
  }

  get handlerCalls() {
    return this.lines("handler-calls.jsonl");
  }

  get providerCalls() {
    return this.lines("provider-calls.log");
  }

  // As page-gate would: the identity headers ride on every request of the page.
  async identify(page: Page) {
    if (!this.gate) return;
    await page.setExtraHTTPHeaders({ "X-Page-Gate-Login": LOGIN, "X-Page-Gate-Proof": PROOF });
  }

  async stop() {
    // The commands that the app runs are process groups of their own. One that outlives the app writes into the folder while it is deleted.
    const pid = this.proc.pid!;
    const gone = new Promise((r) => this.proc.once("exit", r));
    this.proc.kill("SIGSTOP");
    for (const child of spawnSync("pgrep", ["-P", String(pid)], { encoding: "utf8" }).stdout.split("\n").filter(Boolean)) {
      try {
        process.kill(-Number(child), "SIGKILL");
      } catch {
        // it has ended by itself
      }
    }
    this.proc.kill("SIGKILL");
    await gone;
    rmSync(this.dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  }
}

export function seedInto(py: string, dir: string, flags: string[]) {
  const seed = spawnSync(py, [SEED, dir, ...flags], { encoding: "utf8" });
  if (seed.status !== 0) throw new Error(`seed failed: ${seed.stderr}`);
  writeFileSync(join(dir, "ids.json"), seed.stdout);
  return JSON.parse(seed.stdout);
}

export { python };

function cleanEnv() {
  return Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(TASKGRAPH_|GH_|GITHUB_|CLAUDE_)/.test(k)));
}

export async function startApp(options: SeedOptions = {}): Promise<App> {
  const py = python();
  const dir = mkdtempSync(join(tmpdir(), "tg-e2e-"));
  const flags = [options.gate === false ? "--no-gate" : "", options.handler === false ? "--no-handler" : "", options.provider === false ? "--no-provider" : ""].filter(Boolean);
  const template = process.env.TG_E2E_TEMPLATE;
  let ids;
  if (template && flags.length === 0) {
    // The default scenario is seeded once per run (see global-setup.ts) and copied.
    cpSync(template, dir, { recursive: true });
    ids = JSON.parse(readFileSync(join(dir, "ids.json"), "utf8"));
    const registration = join(dir, "home", ".taskgraph", "providers", "vmt.json");
    writeFileSync(registration, JSON.stringify({ ...JSON.parse(readFileSync(registration, "utf8")), cwd: dir }));
  } else {
    ids = seedInto(py, dir, flags);
  }
  const home = join(dir, "home");
  const proc = spawn(py, [ENTRY, "--port", "0", "--rescan", "0", "--version-ttl", "0", "--projects-ttl", "0"], {
    env: { ...cleanEnv(), HOME: home, TASKGRAPH_PROVIDERS: join(home, ".taskgraph", "providers"), TASKGRAPH_PROVIDER_TIMEOUT: "5", TASKGRAPH_TG: options.tg ?? readTg() },
    stdio: ["ignore", "pipe", "inherit"],
  });
  const url = await new Promise<string>((resolve, reject) => {
    let out = "";
    proc.stdout!.on("data", (chunk) => {
      out += chunk;
      const m = /(http:\/\/127\.0\.0\.1:\d+)\//.exec(out);
      if (m) resolve(m[1]);
    });
    proc.once("exit", (code) => reject(new Error(`the app exited with ${code}`)));
  });
  // The origin of a POST is the page's own: the port is known only now.
  mkdirSync(join(home, ".taskgraph"), { recursive: true });
  writeFileSync(join(home, ".taskgraph", "serve.toml"), `[app]\ndefault_db = "${join(dir, "tg.db")}"\n\n[serve]\norigin = "${url}"\n${options.trust === false ? "trust_localhost = false\n" : ""}\n[deciders]\noperator = ["${LOGIN}"]\n`);
  return new App(url, dir, ids, proc, options.gate !== false);
}

export const test = base.extend<{ app: App }>({
  app: async ({ page }, use) => {
    const app = await startApp();
    await app.identify(page);
    await use(app);
    await app.stop();
  },
});

export { expect };

export async function noSidewaysScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
}

/** One decision with its answers. On a phone the list is a page of its own, so the address is the way that works at every size. */
export async function openDecision(page: Page, app: App, id: number) {
  await page.goto(`${app.url}/?project=vmt#/decisions/${id}`);
  const decision = page.locator(`[data-decision="${id}"]`);
  await expect(decision).toBeVisible();
  return decision;
}

/** The parts of the page that a phone keeps in the menu. */
export async function openProjects(page: Page) {
  const menu = page.getByRole("button", { name: "Open projects" });
  if (await menu.isVisible()) await menu.click();
  return page.getByRole("navigation", { name: "Projects" });
}
