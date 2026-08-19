import { test, expect } from '@playwright/test'
import { loginFast as login } from './helpers'

test('el dashboard carga los indicadores reales de BD_PRODUCTOS', async ({ page }) => {
  await login(page)
  await expect(page.getByText('Total de productos')).toBeVisible()
  await expect(page.getByText('7571', { exact: true })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText('Por marca')).toBeVisible()
  await expect(page.getByText('Por línea de negocio')).toBeVisible()
})

test('un indicador del dashboard navega al listado filtrado', async ({ page }) => {
  await login(page)
  await page.getByRole('link', { name: /Con errores Campo\/Valor/ }).click()
  await expect(page).toHaveURL(/con_errores=true/)
  await expect(page.getByRole('heading', { name: 'Editar productos' })).toBeVisible()
})
