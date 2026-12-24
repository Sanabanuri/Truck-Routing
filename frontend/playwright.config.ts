import { defineConfig, devices } from "@playwright/test";

// End-to-end flows against a real Django and Vite with stub routing and weather (e2e/serve-backend.sh).
// Their own ports, so they run beside a local dev server. Locally they use the installed Chrome;
// CI installs Playwright's Chromium.
export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: "http://127.0.0.1:5174",
    trace: process.env.CI ? "retain-on-failure" : "off",
    ...devices["Desktop Chrome"],
    channel: process.env.CI ? undefined : "chrome",
  },
  webServer: [
    {
      command: "./e2e/serve-backend.sh",
      url: "http://127.0.0.1:8011/api/health",
      timeout: 120_000,
      reuseExistingServer: false,
    },
    {
      command: "npx vite --port 5174 --strictPort --host 127.0.0.1",
      url: "http://127.0.0.1:5174",
      env: { API_PROXY: "http://127.0.0.1:8011" },
      timeout: 60_000,
      reuseExistingServer: false,
    },
  ],
});
