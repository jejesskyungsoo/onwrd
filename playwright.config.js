import { defineConfig, devices } from "@playwright/test";

const realUrl = process.env.ONWRD_UI_REAL_URL;
const baseURL = realUrl || "http://127.0.0.1:8011";
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL)) throw new Error("ONWRD UI tests require a loopback URL.");
process.env.ONWRD_E2E_PASSWORD ||= "only-for-the-isolated-browser-tests-2026";

export default defineConfig({
  testDir: "./tests/browser",
  outputDir: ".local/playwright",
  workers: 1,
  reporter: "list",
  use: {
    ...devices["Desktop Edge"], channel: "msedge", baseURL,
    screenshot: "off", trace: "off",
  },
  webServer: realUrl ? undefined : {
    command: '.venv\\Scripts\\python.exe -X utf8 -m tests.browser_server',
    url: baseURL + "/api/health",
    reuseExistingServer: false,
    timeout: 35000,
    stdout: "ignore",
    stderr: "pipe",
  },
});
