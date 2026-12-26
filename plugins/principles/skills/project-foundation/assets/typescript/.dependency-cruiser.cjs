module.exports = {
	forbidden: [
		{
			name: "domain-imports-only-domain",
			comment:
				"A rule takes data and returns data. Reach the world from src/adapters.",
			severity: "error",
			from: { path: "^src/domain" },
			to: { pathNot: "^src/domain" },
		},
		{
			name: "adapters-do-not-import-the-command-line",
			severity: "error",
			from: { path: "^src/adapters" },
			to: { path: "^src/[^/]+$" },
		},
		{
			name: "unit-tests-start-nothing",
			comment:
				"Test the rule as a function, or move this test to tests/integration.",
			severity: "error",
			from: { path: "^tests/unit" },
			to: {
				path: "^(node:)?(child_process|cluster|net|tls|http|https|http2|dgram|worker_threads|sqlite)$",
				reachable: true,
			},
		},
		{
			name: "no-circular",
			severity: "error",
			from: {},
			to: { circular: true },
		},
		{
			name: "no-unresolved",
			severity: "error",
			from: {},
			to: { couldNotResolve: true },
		},
	],
	options: {
		tsConfig: { fileName: "tsconfig.json" },
		tsPreCompilationDeps: true,
		doNotFollow: { path: "node_modules" },
	},
};
