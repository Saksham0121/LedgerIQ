import { defineConfig } from '@playwright/test'

// The smoke test drives the real stack (docker compose up). Google Chrome is used as installed,
// so there is no browser download: it ships on GitHub's Ubuntu runners and most desktops.
export default defineConfig({
  testDir: './e2e',
  testMatch: '*.e2e.ts', // not *.test.ts: those are Vitest's
  timeout: 240_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['github'], ['list']] : 'list',
  use: {
    baseURL: process.env.E2E_URL ?? 'http://localhost',
    channel: 'chrome',
    trace: 'retain-on-failure',
  },
})
