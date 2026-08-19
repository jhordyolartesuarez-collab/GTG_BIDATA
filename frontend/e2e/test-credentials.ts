// Credenciales EXCLUSIVAS de la suite E2E -- se crean en global-setup.ts y se
// destruyen en global-teardown.ts, siempre contra la base auxiliar LOCAL
// (data/bd_mejorada_meta.sqlite3), nunca contra un usuario real. No son un
// secreto: es una cuenta desechable que solo existe durante `npm run test:e2e`.
export const E2E_USERNAME = 'e2e_playwright_admin'
export const E2E_PASSWORD = 'PlaywrightE2E-Temp-2026'
