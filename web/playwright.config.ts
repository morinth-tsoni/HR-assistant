import { defineConfig } from "@playwright/test";

const origin = process.env.HR_E2E_ORIGIN;
if (!origin || !["localhost", "127.0.0.1"].includes(new URL(origin).hostname) || process.env.HR_E2E_DISPOSABLE !== "1") {
  throw new Error("E2E requires HR_E2E_ORIGIN on localhost and HR_E2E_DISPOSABLE=1 for a disposable demo instance");
}

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 10_000 },
  workers: 1,
  retries: 0,
  reporter: "list",
  outputDir: "../artifacts/e2e",
  use: { baseURL: origin, browserName: "chromium", trace: "off", screenshot: "only-on-failure" },
});
