import { test, expect } from '@playwright/test'
import { loginFast as login } from './helpers'

test('la navegación se adapta entre sidebar (escritorio) y drawer (celular)', async ({ page }, testInfo) => {
  await login(page)
  const isMobile = testInfo.project.name === 'mobile-390'

  const hamburger = page.getByRole('button', { name: 'Abrir menú de navegación' })
  const sidebarNav = page.getByRole('navigation', { name: 'Navegación principal' })

  if (isMobile) {
    await expect(hamburger).toBeVisible()
    // El nav vive dentro del drawer oculto -- no debe ocupar espacio visible hasta abrirlo.
    await hamburger.click()
    await expect(sidebarNav).toBeVisible()
    await expect(page.getByRole('link', { name: 'Buscar productos' })).toBeVisible()
    await page.getByRole('button', { name: 'Cerrar menú' }).click()
  } else {
    await expect(hamburger).toBeHidden()
    await expect(sidebarNav).toBeVisible()
  }
})

test('no hay desbordamiento horizontal de la página en el viewport de la prueba', async ({ page }) => {
  await login(page)
  const hasHorizontalOverflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1)
  expect(hasHorizontalOverflow).toBe(false)
})

// Regresión real (2026-09-15, reportada con captura de celular): el panel de
// NotificationBell se anclaba con `absolute right-0` al wrapper angosto del
// propio botón campana (no al header ni al viewport) -- en celular la
// campana no está pegada al borde derecho real (Instalar/usuario/Cerrar
// sesión van después), así que el panel de 320px se salía por la izquierda
// de la pantalla. El chequeo genérico de arriba no lo detecta porque nunca
// abre el panel.
test('el panel de notificaciones no se desborda al abrirse en celular', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'mobile-390', 'Anclaje específico de celular -- en escritorio el panel siempre entró.')
  await login(page)
  await page.getByRole('button', { name: 'Notificaciones' }).click()
  await expect(page.getByRole('dialog', { name: 'Notificaciones' })).toBeVisible()
  const hasHorizontalOverflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1)
  expect(hasHorizontalOverflow).toBe(false)
  const box = await page.getByRole('dialog', { name: 'Notificaciones' }).boundingBox()
  expect(box?.x).toBeGreaterThanOrEqual(0)
})
