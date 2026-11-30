import { defineConfig } from "@playwright/test";

const phone = { width: 375, height: 812 };
const desktop = { width: 1280, height: 900 };

export default defineConfig({
  testDir: "e2e",
  globalSetup: "./e2e/global-setup.ts",
  testMatch: "**/*.spec.ts",
  timeout: 60_000,
  fullyParallel: true,
  workers: process.env.CI ? 2 : 4,
  retries: 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { trace: "retain-on-failure", reducedMotion: "reduce" },
  projects: [
    { name: "phone-light", use: { browserName: "chromium", viewport: phone, colorScheme: "light", hasTouch: true, isMobile: true } },
    { name: "phone-dark", use: { browserName: "chromium", viewport: phone, colorScheme: "dark", hasTouch: true, isMobile: true } },
    { name: "desktop-light", use: { browserName: "chromium", viewport: desktop, colorScheme: "light" } },
    { name: "desktop-dark", use: { browserName: "chromium", viewport: desktop, colorScheme: "dark" } },
  ],
});
