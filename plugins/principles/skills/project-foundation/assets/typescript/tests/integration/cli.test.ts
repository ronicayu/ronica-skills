import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test } from "vitest";

test("the command prints the total", () => {
	const file = join(mkdtempSync(join(tmpdir(), "shop-")), "prices.txt");
	writeFileSync(file, "100\n99\n");
	expect(
		execFileSync("node", ["src/index.ts", file, "50"], { encoding: "utf8" }),
	).toBe("99\n");
});
