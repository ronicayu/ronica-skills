import { defineConfig } from "vitest/config";

export default defineConfig({
	test: {
		projects: [
			{
				test: {
					name: "unit",
					dir: "tests/unit",
				},
			},
			{ test: { name: "integration", dir: "tests/integration" } },
		],
		coverage: {
			include: ["src/domain/**"],
			thresholds: { lines: 100, branches: 100 },
		},
	},
});
