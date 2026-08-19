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
