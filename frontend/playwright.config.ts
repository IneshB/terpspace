import { defineConfig, devices } from "@playwright/test";

const WEB = "http://localhost:3010";
const API = "http://localhost:8010";

// Runs the real backend on the demo schedule with its clock pinned to a class day.
export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? "github" : "list",
  timeout: 20_000,
  use: { baseURL: WEB, actionTimeout: 5_000 },
  projects: [
    { name: "phone", use: devices["Pixel 7"] },
    { name: "desktop", use: devices["Desktop Chrome"] },
  ],
  webServer: [
    {
      command:
        // Migrating down and up empties check-ins left by an interrupted run.
        "uv run alembic upgrade head && uv run alembic downgrade 0001 && uv run alembic upgrade head && uv run python -m app.cli seed-demo && uv run uvicorn app.main:app --port 8010 --no-access-log",
      cwd: "../backend",
      url: `${API}/api/health`,
      stderr: "ignore",
      env: {
        DATABASE_URL:
          process.env.E2E_DATABASE_URL ??
          "postgresql+psycopg://terpspace:terpspace@localhost:5432/terpspace_e2e",
        TERPSPACE_CORS_ORIGINS: WEB,
        TERPSPACE_FIXED_NOW: "2027-02-03T10:30",
        CRON_SECRET: "browser-tests-only-not-a-real-secret",
      },
    },
    {
      command: "npm run build && npx next start -p 3010",
      url: WEB,
      timeout: 120_000,
      env: { NEXT_PUBLIC_API_BASE_URL: API },
    },
  ],
});
