import { expect, test } from "vitest";
import { total } from "../../src/domain/price.ts";

test("the discount rounds down", () => {
	expect(total([100, 99], 50)).toBe(99);
});

test("a discount over 100 is refused", () => {
	expect(() => total([1], 101)).toThrow("not 101");
});
