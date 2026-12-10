import { defineConfig, devices } from "@playwright/test";

const externalBaseUrl = process.env.LAVA_E2E_BASE_URL;

export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 35_000,
  forbidOnly: true,
  workers: 2,
  use: {
    baseURL: externalBaseUrl || "http://127.0.0.1:5175",
    trace: "off",
    video: "off",
    screenshot: "off",
  },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
  ],
  webServer: externalBaseUrl
    ? undefined
    : {
        command: "npm run dev",
        url: "http://127.0.0.1:5175",
        reuseExistingServer: !process.env.CI,
      },
});
