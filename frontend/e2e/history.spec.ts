import { test, expect } from '@playwright/test'
import { loginFast as login } from './helpers'

test('el historial muestra la operación de dry-run recién ejecutada y su detalle', async ({ page }) => {
  // Mismo hallazgo real que edit-audit-dryrun.spec.ts: el pipeline real de
  // dry-run mide 27-47s bajo carga real de esta fase (ver ese archivo para
  // la evidencia completa) -- el timeout por defecto de la prueba (30s) y de
  // este expect necesitan el mismo margen medido, no solo uno de los dos.
  test.setTimeout(90_000)
  await login(page)

  // Genera una operación de dry-run real para tener algo determinista que
  // buscar en el historial (evita depender de datos residuales de otras corridas).
  await page.goto('/productos/241208')
  const descripcion = page.getByRole('textbox', { name: /^Descripción/ })
  const original = await descripcion.inputValue()
  await descripcion.fill(`${original} (e2e-historial)`)
  await page.getByRole('button', { name: 'Generar auditoría previa' }).click()
  await expect(page.getByRole('heading', { name: 'Auditoría previa (EDIT)' })).toBeVisible({ timeout: 15_000 })
  await page.getByRole('checkbox', { name: /Entiendo que esto solo simula/ }).check()
  await page.getByRole('button', { name: 'Ejecutar dry-run' }).click()
  await expect(page.getByText('PRUEBA COMPLETADA')).toBeVisible({ timeout: 60_000 })

  await page.goto('/historial')
  const primeraFila = page.locator('tbody tr').first()
  await expect(primeraFila).toContainText('EDIT')
  await expect(primeraFila).toContainText('Sí') // columna Dry-run

  await primeraFila.getByRole('link', { name: 'Ver detalle' }).click()
  await expect(page.getByRole('heading', { name: /[Oo]peración/ })).toBeVisible()

  // Desde la fase de conciliación (2026-08-24) las transiciones viven dentro
  // del panel técnico plegable: la pantalla empieza por el resumen humano
  // (sección 17 del encargo) y el detalle técnico solo aparece si se pide.
  await page.getByRole('group').filter({ hasText: 'Ver información técnica' }).click()
  await expect(page.getByText('PREVIEW_CREATED')).toBeVisible()
})
