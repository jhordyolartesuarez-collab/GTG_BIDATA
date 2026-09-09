import { test, expect } from '@playwright/test'
import { login, navigateViaMenu } from './helpers'

// Responsabilidad de este archivo: el FORMULARIO de búsqueda (individual y
// masiva) y el acceso a él por el menú real (escritorio + drawer móvil).
// Abrir un producto desde los resultados, volver, y la persistencia del
// workspace entre productos son responsabilidad de workspace.spec.ts -- no
// se duplican aquí (fase de estabilización de Playwright, 2026-08-06).
test.describe('Búsqueda de productos', () => {
  test.beforeEach(async ({ page }) => {
    await login(page)
    await navigateViaMenu(page, 'Buscar productos')
    await expect(page.getByRole('heading', { name: 'Buscar productos' })).toBeVisible()
    await expect(page).toHaveURL(/\/buscar$/)
  })

  test('búsqueda individual por Modelo encuentra un producto real', async ({ page }) => {
    // La busqueda individual FILTRA EN VIVO mientras se escribe desde la fase
    // de mejora de UX: el boton "Buscar" que este spec pulsaba ya no existe en
    // la pagina. Basta con escribir el valor y esperar el resultado.
    await page.getByRole('searchbox', { name: 'Valor a buscar' }).fill('241208')
    await expect(page.getByText('241208', { exact: true }).first()).toBeVisible()
    await expect(page.getByText('SKU 10006')).toBeVisible()
  })

  test('búsqueda individual por SKU encuentra el mismo producto', async ({ page }) => {
    await page.getByLabel('Buscar por').selectOption('sku')
    await page.getByRole('searchbox', { name: 'Valor a buscar' }).fill('10006')
    await expect(page.getByText('241208', { exact: true }).first()).toBeVisible()
  })

  test('búsqueda masiva clasifica encontrados/no encontrados/duplicados', async ({ page }) => {
    await page.getByRole('textbox', { name: 'Texto pegado' }).fill('241208\n241208\nNO-EXISTE-QA-XYZ')
    await page.getByRole('button', { name: 'Filtrar' }).click()
    // `exact: true` es obligatorio aquí: sin él, "Encontradas: 1" también
    // coincide (por subcadena, insensible a mayúsculas) con "No encontradas:
    // 1" -- ambigüedad real de Playwright confirmada y reproducida antes de
    // esta corrección (nunca fue un problema de la aplicación: un usuario ve
    // ambos textos, en colores distintos, sin ninguna ambigüedad).
    await expect(page.getByText('Recibidas: 3', { exact: true })).toBeVisible()
    await expect(page.getByText('Encontradas: 1', { exact: true })).toBeVisible()
    await expect(page.getByText('Duplicadas: 1', { exact: true })).toBeVisible()
    await expect(page.getByText('No encontradas: 1', { exact: true })).toBeVisible()
  })
})

test.describe('Acceso a Buscar productos por el menú -- escritorio', () => {
  test('el enlace del sidebar navega directamente, sin pasar por el drawer', async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop-1440', 'Solo aplica al proyecto de escritorio.')
    await login(page)

    const sidebarNav = page.getByRole('navigation', { name: 'Navegación principal' })
    await expect(sidebarNav).toBeVisible()
    await expect(page.getByRole('button', { name: 'Abrir menú de navegación' })).not.toBeVisible()

    await sidebarNav.getByRole('link', { name: 'Buscar productos' }).click()
    await expect(page).toHaveURL(/\/buscar$/)
    await expect(page.getByRole('heading', { name: 'Buscar productos' })).toBeVisible()
  })
})

test.describe('Acceso a Buscar productos por el menú -- móvil', () => {
  test('el <nav> no es accesible hasta abrir el drawer; al navegar, el drawer se cierra', async ({
    page,
  }, testInfo) => {
    test.skip(testInfo.project.name !== 'mobile-390', 'Solo aplica al proyecto móvil.')
    await login(page)

    // Antes de abrir el drawer, el enlace de navegación no es accesible
    // (existe en el DOM pero con display:none -- confirmado por inspección
    // antes de esta corrección) -- nunca se debe poder hacer clic en él.
    const hamburguesa = page.getByRole('button', { name: 'Abrir menú de navegación' })
    await expect(hamburguesa).toBeVisible()
    await expect(hamburguesa).toHaveAttribute('aria-expanded', 'false')
    await expect(page.getByRole('navigation', { name: 'Navegación principal' })).not.toBeVisible()

    await hamburguesa.click()
    await expect(hamburguesa).toHaveAttribute('aria-expanded', 'true')
    const drawer = page.getByRole('dialog', { name: 'Menú de navegación' })
    await expect(drawer).toBeVisible()

    await drawer.getByRole('link', { name: 'Buscar productos' }).click()

    // La navegación finalizó y el drawer se cerró solo (NavList llama a
    // onNavigate -> setDrawerOpen(false) al hacer clic en un enlace).
    await expect(page).toHaveURL(/\/buscar$/)
    await expect(page.getByRole('heading', { name: 'Buscar productos' })).toBeVisible()
    await expect(drawer).not.toBeVisible()
  })
})
