import { defineConfig, devices } from '@playwright/test'

const FRONTEND_URL = 'http://127.0.0.1:5173'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false, // los specs comparten el usuario de prueba y el backend real -- se ejecutan en serie a propósito
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: [['html', { outputFolder: 'playwright-report', open: 'never' }], ['list']],
  globalSetup: './e2e/global-setup.ts',
  globalTeardown: './e2e/global-teardown.ts',
  // El backend real recalcula el dashboard sobre 7,571 productos + 18,013
  // filas de ZK en frío (varios segundos, ver docs/RESPONSIVE_DESIGN.md) --
  // un timeout de expect() generoso evita falsos negativos por eso, sin
  // ocultar una regresión real (que tardaría muchísimo más que esto).
  expect: { timeout: 30_000 },
  use: {
    baseURL: FRONTEND_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'desktop-1440', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
    { name: 'mobile-390', use: { ...devices['Desktop Chrome'], viewport: { width: 390, height: 844 } } },
  ],
  webServer: [
    {
      command: 'npm run dev -- --host 127.0.0.1 --port 5173',
      url: FRONTEND_URL,
      reuseExistingServer: true,
      timeout: 30_000,
    },
    {
      command: '"../backend/.venv/Scripts/python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --app-dir ../backend',
      url: 'http://127.0.0.1:8000/',
      reuseExistingServer: true,
      timeout: 30_000,
    },
  ],
})
