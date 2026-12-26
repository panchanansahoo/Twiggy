import { defineConfig } from "@playwright/test";

const url = "http://127.0.0.1:3100";
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(process.env.TWIGGY_INTERNAL_URL ?? ""))
  throw new Error("Run via tests/web_journeys.py");
export default defineConfig({
  testDir: "./live",
  outputDir: "./test-results/live",
  workers: 1,
  retries: 0,
  timeout: 60000,
  expect: { timeout: 12000 },
  reporter: "list",
  use: {
    baseURL: url,
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
    viewport: { width: 1440, height: 950 },
    screenshot: "only-on-failure",
  },
  webServer: {
    command:
      "node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3100",
    url: url + "/status",
    timeout: 60000,
  },
});
