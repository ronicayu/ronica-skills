import { readFileSync } from "node:fs";

export function readCents(path: string): number[] {
	return readFileSync(path, "utf8").trim().split("\n").map(Number);
}
