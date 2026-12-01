import { defineConfig, devices } from "@playwright/test";

const PORT = Number(process.env.E2E_PORT ?? 3100);
// The stand-in for core-api that server rendering reads (e2e/stub-core.mjs).
const STUB_PORT = Number(process.env.E2E_STUB_PORT ?? PORT + 100);

// Runs against the production build: `pnpm build` first.
export default defineConfig({
  testDir: "./e2e",
  forbidOnly: !!process.env.CI,
  reporter: process.env.CI ? "github" : "list",
  use: { baseURL: `http://127.0.0.1:${PORT}`, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "mobile", use: { ...devices["Pixel 7"], viewport: { width: 390, height: 844 } } },
  ],
  webServer: [
    {
      command: "node e2e/stub-core.mjs",
      url: `http://127.0.0.1:${STUB_PORT}/health`,
      env: { STUB_PORT: String(STUB_PORT) },
      reuseExistingServer: !process.env.CI,
    },
    {
      command: `pnpm start --port ${PORT}`,
      url: `http://127.0.0.1:${PORT}`,
      env: { CORE_API_INTERNAL_URL: `http://127.0.0.1:${STUB_PORT}/api/v1` },
      reuseExistingServer: !process.env.CI,
    },
  ],
});
