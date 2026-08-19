import { test, expect } from '@playwright/test'
import { loginFast as login } from './helpers'

// Corrección de enrutamiento (2026-08-05): Modelo '8100B-S/24' (SKU 24928,
// TILER, fila 4743 de BD_PRODUCTOS) contiene una barra real -- antes de esta
// corrección `/productos/{modelo}` (segmento de path) rompía tanto la
// recarga directa como `GET /api/products/by-model/{modelo}` en el backend
// (Starlette decodifica '%2F' antes de resolver la ruta). Ahora el editor
// vive en `/productos/editar?modelo=...` (query parameter), que no tiene esa
// ambigüedad. Ver frontend/src/utils/productRoutes.ts y
// backend/app/api/routes/products.py (`GET /api/products/by-model`).
const MODELO_CON_BARRA = '8100B-S/24'
const SKU_REFERENCIA = '24928'

test.describe.configure({ mode: 'serial' })

test('Modelo con "/": buscar, abrir editor, ficha técnica, recarga directa, logout', async ({ page }) => {
  await login(page)

  // 1-2. Buscar por Modelo.
  await page.goto('/buscar')
  await page.getByRole('combobox', { name: 'Buscar por' }).selectOption('modelo')
  await page.getByRole('textbox', { name: 'Valor a buscar' }).fill(MODELO_CON_BARRA)
  await page.getByRole('button', { name: 'Buscar' }).click()
  await expect(page.getByText(MODELO_CON_BARRA, { exact: true })).toBeVisible({ timeout: 15_000 })

  // 3. Abrir el editor individual del producto.
  await page.getByRole('link', { name: 'Ver / editar detalle' }).click()

  // 4. URL segura: Modelo va en el query string, no como segmento de path.
  await expect(page).toHaveURL(/\/productos\/editar\?modelo=8100B-S%2F24$/)

  // 5-6. Modelo completo y SKU visibles.
  await expect(page.getByRole('heading', { name: MODELO_CON_BARRA })).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText(`SKU ${SKU_REFERENCIA}`)).toBeVisible()

  // 7-8. Ficha técnica con imagen real del SKU.
  await page.getByRole('button', { name: 'Vista previa de ficha' }).click()
  const dialog = page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByText(MODELO_CON_BARRA)).toBeVisible()
  await expect(dialog.getByText(SKU_REFERENCIA)).toBeVisible()
  await expect(dialog.getByAltText(new RegExp(`Fotografía del producto SKU ${SKU_REFERENCIA}`))).toBeVisible({
    timeout: 10_000,
  })

  // 9. ACTUAL/PROPUESTA sigue funcionando para este producto.
  await dialog.getByRole('radio', { name: 'Actual' }).click()
  await expect(dialog.getByRole('radio', { name: 'Actual' })).toBeChecked()

  // 10. Cerrar ficha.
  await page.keyboard.press('Escape')
  await expect(dialog).not.toBeVisible()

  // 11-12. Recargar la URL directamente -- antes de la corrección esto daba
  // 404 (segmento de path con '/'); ahora es un query parameter, sin ambigüedad.
  await page.reload()
  await expect(page.getByRole('heading', { name: MODELO_CON_BARRA })).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText(`SKU ${SKU_REFERENCIA}`)).toBeVisible()

  // 13. Logout.
  await page.getByRole('button', { name: 'Cerrar sesión' }).click()
  await expect(page).toHaveURL(/\/login$/)
})

test('flujo alternativo: buscar por SKU llega al mismo editor con el Modelo completo', async ({ page }) => {
  await login(page)
  await page.goto('/buscar')
  await page.getByRole('combobox', { name: 'Buscar por' }).selectOption('sku')
  await page.getByRole('textbox', { name: 'Valor a buscar' }).fill(SKU_REFERENCIA)
  await page.getByRole('button', { name: 'Buscar' }).click()
  await expect(page.getByText(`SKU ${SKU_REFERENCIA}`)).toBeVisible({ timeout: 15_000 })

  await page.getByRole('link', { name: 'Ver / editar detalle' }).click()
  await expect(page).toHaveURL(/\/productos\/editar\?modelo=8100B-S%2F24$/)
  await expect(page.getByRole('heading', { name: MODELO_CON_BARRA })).toBeVisible({ timeout: 15_000 })
})

test('ruta antigua sin "/" redirige a la ruta segura por query parameter', async ({ page }) => {
  await login(page)
  await page.goto('/productos/241208')
  await expect(page).toHaveURL(/\/productos\/editar\?modelo=241208$/)
  await expect(page.getByRole('heading', { name: '241208' })).toBeVisible({ timeout: 15_000 })
})

test('falta el parámetro modelo: mensaje claro, sin stack trace ni ruta local', async ({ page }) => {
  await login(page)
  await page.goto('/productos/editar')
  await expect(page.getByText(/Falta el parámetro "modelo"/)).toBeVisible()
  const texto = await page.textContent('body')
  expect(texto).not.toContain('C:\\')
  expect(texto).not.toContain('Traceback')
})
