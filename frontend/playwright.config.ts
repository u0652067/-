import { defineConfig, devices } from "@playwright/test";

// End-to-end against the real backend on a SYNTHETIC database (seeded by backend/tests/test_web_e2e_seed.py).
// AQT_E2E_DATABASE_URL must point at that database; nothing here ever touches production.
const db = process.env.AQT_E2E_DATABASE_URL ?? "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/aqt_web_e2e";
export const WRITE_TOKEN = "SYNTHETIC-e2e-token";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  workers: 1,
  reporter: "list",
  use: { baseURL: "http://127.0.0.1:3100", trace: "off" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1366, height: 900 } } },
    { name: "mobile", use: { ...devices["Pixel 7"] } },
  ],
  webServer: [
    {
      command: "cd ../backend && python -m uvicorn aqt.api.main:app --host 127.0.0.1 --port 8100",
      url: "http://127.0.0.1:8100/api/health",
      env: { AQT_DATABASE_URL: db, AQT_API_WRITE_TOKEN: WRITE_TOKEN },
      reuseExistingServer: false, timeout: 60_000,
    },
    {
      command: "npx next start -p 3100",
      url: "http://127.0.0.1:3100",
      env: { AQT_API_URL: "http://127.0.0.1:8100" },
      reuseExistingServer: false, timeout: 60_000,
    },
  ],
});
