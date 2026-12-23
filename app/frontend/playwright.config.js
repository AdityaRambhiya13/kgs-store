// Playwright E2E configuration scaffold for KGS critical user journeys.
// Install locally when running E2E: npm i -D @playwright/test && npx playwright install chromium
import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  timeout: 30000,
  retries: process.env.CI ? 1 : 0,
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://127.0.0.1:5173',
    headless: true,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'desktop-chrome', use: { viewport: { width: 1440, height: 900 } } },
    { name: 'mobile-chrome', use: { viewport: { width: 375, height: 812 } } },
  ],
})
