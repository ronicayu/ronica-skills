import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { test as base, expect, type Page } from "@playwright/test";

const here = dirname(fileURLToPath(import.meta.url));
const TG = join(here, "..", "..", "scripts", "tg.py");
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

export interface SeedOptions {
  gate?: boolean;
  handler?: boolean;
  provider?: boolean;
  python?: string; // stands in for the interpreter's version in tg serve (tests only): "3.10"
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
    this.proc.kill();
    await new Promise((r) => this.proc.once("exit", r));
    rmSync(this.dir, { recursive: true, force: true });
  }
}

export function seedInto(py: string, dir: string, flags: string[]) {
  const seed = spawnSync(py, [SEED, dir, ...flags], { encoding: "utf8" });
  if (seed.status !== 0) throw new Error(`seed failed: ${seed.stderr}`);
  writeFileSync(join(dir, "ids.json"), seed.stdout);
  return JSON.parse(seed.stdout);
}

export { python };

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
  const proc = spawn(py, [TG, "--db", join(dir, "tg.db"), "--project", "vmt", "serve", "--no-open", "--port", "0"], {
    env: { ...process.env, HOME: home, TASKGRAPH_PROVIDERS: join(home, ".taskgraph", "providers"), TASKGRAPH_PROVIDER_TIMEOUT: "5", TASKGRAPH_CONFIG: "", ...(options.python ? { TASKGRAPH_TEST_PYTHON: options.python } : {}) },
    stdio: ["ignore", "pipe", "inherit"],
  });
  const url = await new Promise<string>((resolve, reject) => {
    let out = "";
    proc.stdout!.on("data", (chunk) => {
      out += chunk;
      const m = /(http:\/\/127\.0\.0\.1:\d+)\//.exec(out);
      if (m) resolve(m[1]);
    });
    proc.once("exit", (code) => reject(new Error(`tg serve exited with ${code}`)));
  });
  // The origin of a POST is the page's own: the port is known only now.
  mkdirSync(join(home, ".taskgraph"), { recursive: true });
  writeFileSync(join(home, ".taskgraph", "serve.toml"), `[serve]\norigin = "${url}"\n\n[deciders]\noperator = ["${LOGIN}"]\n`);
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
