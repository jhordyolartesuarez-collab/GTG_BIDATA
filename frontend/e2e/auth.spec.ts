import { test, expect } from '@playwright/test'
import { login } from './helpers'
import { E2E_USERNAME, E2E_PASSWORD } from './test-credentials'

test.describe('Autenticación', () => {
  test('una ruta protegida sin sesión redirige a /login', async ({ page }) => {
    await page.goto('/')
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.getByRole('heading', { name: 'GTG.BIDATA' })).toBeVisible()
  })

  test('login incorrecto muestra un mensaje de error, sin navegar', async ({ page }) => {
    await page.goto('/login')
    await page.getByRole('textbox', { name: 'Usuario' }).fill(E2E_USERNAME)
    await page.getByRole('textbox', { name: 'Contraseña' }).fill(`${E2E_PASSWORD}-incorrecta`)
    await page.getByRole('button', { name: 'Ingresar' }).click()
    await expect(page.getByText('Usuario o contraseña incorrectos.')).toBeVisible()
    await expect(page).toHaveURL(/\/login$/)
  })

  test('login correcto navega al dashboard y muestra el usuario en el encabezado', async ({ page }, testInfo) => {
    await login(page)
    await expect(page).toHaveURL('/')
    // El nombre de usuario del encabezado usa `hidden sm:inline`
    // (AppShell.tsx) -- deliberadamente oculto bajo el breakpoint `sm` de
    // Tailwind (640px) para ahorrar espacio en móvil, no es un defecto:
    // mobile-390 (390px de ancho) siempre queda por debajo de 640px.
    // Confirmado real (no un timing flake) reproduciendo el fallo: Playwright
    // reporta el `<span>` presente pero `Received: hidden`.
    if (testInfo.project.name !== 'mobile-390') {
      await expect(page.getByText(E2E_USERNAME)).toBeVisible()
    }
  })

  test('logout invalida la sesión y vuelve a exigir login', async ({ page }) => {
    await login(page)
    await page.getByRole('button', { name: 'Cerrar sesión' }).click()
    await expect(page).toHaveURL(/\/login$/)
    await page.goto('/')
    await expect(page).toHaveURL(/\/login$/)
  })

  test('el aviso de modo de prueba es visible en toda la aplicación', async ({ page }, testInfo) => {
    await login(page)
    // AppShell (ver src/components/layout/AppShell.tsx) duplica este aviso a
    // propósito: una versión dentro del encabezado (`hidden sm:inline`,
    // escritorio) y una versión en un <p> aparte inmediatamente debajo
    // (`sm:hidden`, móvil) -- nunca ambas visibles a la vez. `.first()`
    // siempre resuelve al primero en el DOM (el del encabezado), que en
    // mobile-390 está oculto -- confirmado real (`Received: hidden`), no un
    // timing flake. Se apunta al <p> correcto según el proyecto en vez de
    // depender del orden del DOM.
    const aviso =
      testInfo.project.name === 'mobile-390'
        ? page.locator('p').filter({ hasText: 'MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO' })
        : page.getByText('MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO').first()
    await expect(aviso).toBeVisible()
  })
})
