// Size budget of the built UI (spec 10.2): gzip sizes of the first-load JS and of the CSS, and the whole folder uncompressed.
import { readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const dir = resolve(process.argv[2] ?? join(dirname(fileURLToPath(import.meta.url)), "..", "..", "scripts", "web"));
const KB = 1024;
const budget = { js: 150 * KB, css: 25 * KB, total: 600 * KB };

function walk(folder) {
  return readdirSync(folder).flatMap((name) => {
    const path = join(folder, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
}

const files = walk(dir);
const gz = (path) => gzipSync(readFileSync(path), { level: 9 }).length;
const js = files.filter((f) => f.endsWith(".js")).reduce((n, f) => n + gz(f), 0);
const css = files.filter((f) => f.endsWith(".css")).reduce((n, f) => n + gz(f), 0);
const total = files.reduce((n, f) => n + statSync(f).size, 0);

const rows = [
  ["JS of the first load (gzip)", js, budget.js],
  ["CSS (gzip)", css, budget.css],
  ["whole folder (uncompressed)", total, budget.total],
];
let failed = false;
for (const [name, size, max] of rows) {
  const over = size > max;
  failed ||= over;
  console.log(`${over ? "FAIL" : "ok  "} ${name}: ${(size / KB).toFixed(1)} KB of ${(max / KB).toFixed(0)} KB`);
}
process.exit(failed ? 1 : 0);
