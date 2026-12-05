import { defineConfig, devices } from "@playwright/test";

// Staging run (B9: E2E on the staging compose, plan C11 section 8): the real web, core-api and
// ai-service, nothing mocked and no server started here. STAGING_URL is the origin Caddy serves;
// e2e-staging/staging.ts lists the accounts and settings the flows need.
//
//   STAGING_URL=https://staging.example pnpm exec playwright test -c playwright.staging.config.ts
const baseURL = process.env.STAGING_URL;
if (!baseURL) throw new Error("Set STAGING_URL to the origin under test, e.g. https://staging.example");

export default defineConfig({
  testDir: "./e2e-staging",
  outputDir: "./test-results/staging",
  forbidOnly: !!process.env.CI,
  // One at a time: every flow writes to one shared database and shares the per-IP limits.
  workers: 1,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  reporter: process.env.CI ? "github" : [["list"], ["html", { outputFolder: "playwright-report/staging", open: "never" }]],
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    ignoreHTTPSErrors: process.env.STAGING_INSECURE === "1",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "mobile", use: { ...devices["Pixel 7"], viewport: { width: 390, height: 844 } } },
  ],
});
