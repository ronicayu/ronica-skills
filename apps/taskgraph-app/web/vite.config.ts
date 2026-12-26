import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const src = fileURLToPath(new URL("./src", import.meta.url));
const api = "http://127.0.0.1:7777";

export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": src, "react-style-singleton": `${src}/lib/style-singleton.ts` } },
  build: {
    outDir: "../dist",
    emptyOutDir: true,
    sourcemap: false,
    target: "es2022",
    assetsInlineLimit: 0,
    cssCodeSplit: false,
    modulePreload: { polyfill: false },
    reportCompressedSize: false,
  },
  // The app answers only a Host of 127.0.0.1:<port> or localhost:<port>, so the proxy sends the target's Host (changeOrigin).
  // Dev: run `server/taskgraph-app --port 7777`, then `pnpm dev`; the page's own index.html has no CSRF token, so answers stay off there.
  server: { proxy: Object.fromEntries(["/api", "/graph", "/data.json", "/details.json", "/version"].map((path) => [path, { target: api, changeOrigin: true }])) },
  test: {
    environment: "jsdom",
    setupFiles: ["./tests/setup.ts"],
    include: ["tests/**/*.test.{ts,tsx}"],
    css: false,
  },
});
