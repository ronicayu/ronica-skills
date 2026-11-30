import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { python, seedInto } from "./fixtures";

// The default scenario is seeded once and copied for each test.
export default function setup() {
  const dir = mkdtempSync(join(tmpdir(), "tg-e2e-template-"));
  seedInto(python(), dir, []);
  process.env.TG_E2E_TEMPLATE = dir;
  return () => rmSync(dir, { recursive: true, force: true });
}
