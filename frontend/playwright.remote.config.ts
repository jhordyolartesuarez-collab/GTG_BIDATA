import { defineConfig, devices } from '@playwright/test'

// Proyecto de prueba REMOTO, separado a propósito de playwright.config.ts
// (sección 35 del encargo: "no mezclar automáticamente con producción
// local"). No define `webServer` -- el objetivo es la URL HTTPS pública de
// Tailscale Funnel, ya publicada por INICIAR_GTG_BIDATA_REMOTO.cmd antes de
// correr esto; Playwright nunca intenta levantar ni apagar ese proceso.
//
// Uso:
//   set REMOTE_BASE_URL=https://<dispositivo>.<tailnet>.ts.net
//   npx playwright test --config=playwright.remote.config.ts
const REMOTE_BASE_URL = process.env.REMOTE_BASE_URL
if (!REMOTE_BASE_URL) {
  throw new Error(
    'REMOTE_BASE_URL no está definida. Ejecuta INICIAR_GTG_BIDATA_REMOTO.cmd primero y usa la URL HTTPS ' +
      'que muestra al final, p. ej.: set REMOTE_BASE_URL=https://desktop-qsrknno.tail7a3fb3.ts.net',
  )
}

export default defineConfig({
  testDir: './e2e-remote',
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: 1,
  reporter: [['html', { outputFolder: 'playwright-report-remote', open: 'never' }], ['list']],
  globalSetup: './e2e/global-setup.ts',
  globalTeardown: './e2e/global-teardown.ts',
  // Timeout de prueba (no solo de cada expect()) generoso a propósito: la
  // concurrencia HTTP/2 de Funnel serializa fuertemente los streams
  // paralelos (confirmado en esta fase, ver docs/TAILSCALE_FUNNEL_DEPLOYMENT.md
  // "Limitaciones conocidas") -- un flujo con varios pasos reales puede
  // acumular bastante más que el timeout por defecto de 30s de Playwright.
  timeout: 180_000,
  expect: { timeout: 30_000 },
  use: {
    baseURL: REMOTE_BASE_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'remote-desktop-1440', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
    { name: 'remote-mobile-390', use: { ...devices['Desktop Chrome'], viewport: { width: 390, height: 844 } } },
  ],
})
