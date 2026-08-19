import { test, expect } from '@playwright/test'
import { loginFast as login } from './helpers'

test('un producto nuevo con Modelo ausente en ZK queda bloqueado en Agregar productos', async ({ page }) => {
  await login(page)
  await page.goto('/agregar')
  await page
    .getByRole('textbox', { name: 'Tabla pegada desde Excel' })
    .fill('Modelo\tSku\tDescripción Corta\nZZZ-E2E-FICTICIO-001\t888777\tProducto ficticio E2E')
  await page.getByRole('button', { name: 'Generar auditoría previa' }).click()

  await expect(page.getByRole('heading', { name: 'Auditoría previa (ADD)' })).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('BLOQUEADO').first()).toBeVisible()
  await expect(page.getByRole('button', { name: 'Ejecutar dry-run' })).toBeDisabled()
})

test('analizar encabezados muestra reconocidos y desconocidos antes de auditar', async ({ page }) => {
  await login(page)
  await page.goto('/agregar')
  await page
    .getByRole('textbox', { name: 'Tabla pegada desde Excel' })
    .fill('Modelo\tSku\tColumnaInventadaQA\n241208\t10006\tX')
  await page.getByRole('button', { name: 'Analizar encabezados' }).click()

  await expect(page.getByText('Encabezados reconocidos')).toBeVisible({ timeout: 15_000 })
  // `exact: true` es obligatorio: sin él, el texto también coincide (por
  // subcadena) con el <textarea> que todavía contiene "...ColumnaInventadaQA..."
  // pegado por el usuario -- confirmado por reproducción (2 coincidencias:
  // el textarea y el badge). La intención real de esta aserción es
  // verificar el badge "Encabezados desconocidos (se ignorarán)", cuyo texto
  // propio es exactamente "ColumnaInventadaQA" (sin texto adicional), a
  // diferencia del textarea (todo el TSV pegado) -- nunca fue un problema
  // de la aplicación, que distingue ambos claramente.
  await expect(page.getByText('Encabezados desconocidos (se ignorarán)')).toBeVisible()
  await expect(page.getByText('ColumnaInventadaQA', { exact: true })).toBeVisible()
})

test('modo híbrido permite filtrar el detalle por categoría', async ({ page }) => {
  await login(page)
  await page.goto('/hibrido')
  await page
    .getByRole('textbox', { name: 'Tabla pegada desde Excel' })
    .fill('Modelo\tSku\n241208\t10006\nZZZ-E2E-HIBRIDO-001\t777666')
  await page.getByRole('button', { name: 'Generar auditoría previa' }).click()

  await expect(page.getByRole('heading', { name: 'Auditoría previa (HYBRID)' })).toBeVisible({ timeout: 15_000 })
  await page.getByLabel('Filtrar por categoría').selectOption('NUEVO')
  await expect(page.getByText('ZZZ-E2E-HIBRIDO-001')).toBeVisible()
})
