import { existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { defineConfig, devices } from '@playwright/test';

// End-to-end tests: a real browser, the real frontend and the real backend.
// They use their own ports and a new database on every run, so they never
// touch the development database.
const BACKEND_URL = 'http://127.0.0.1:8001';
const FRONTEND_URL = 'http://127.0.0.1:5174';

const python =
  ['Scripts/python.exe', 'bin/python']
    .map((path) => resolve('../backend/.venv', path))
    .find(existsSync) ?? 'python';

export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: FRONTEND_URL,
    locale: 'en-GB',
    timezoneId: 'Europe/Istanbul',
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'phone', use: { ...devices['Pixel 7'] } },
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
  ],
  webServer: [
    {
      name: 'backend',
      command: `"${python}" -m uvicorn app.main:app --port 8001 --log-level warning`,
      cwd: '../backend',
      url: `${BACKEND_URL}/health`,
      // These win over backend/.env, so a run never sends real alerts.
      env: {
        DATABASE_URL: `sqlite:///${join(tmpdir(), `eventtracker-e2e-${Date.now()}.db`)}`,
        JWT_SECRET: 'only-for-end-to-end-tests-0123456789',
        EMAIL_NOTIFIER: 'console',
        SMS_NOTIFIER: 'console',
      },
    },
    {
      name: 'frontend',
      command: 'npm run dev -- --host 127.0.0.1 --port 5174 --strictPort',
      url: FRONTEND_URL,
      env: { BACKEND_URL },
    },
  ],
});
