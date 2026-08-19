import { test, expect } from '@playwright/test'
import { loginFast as login } from './helpers'

// Modelo real usado también en edit-audit-dryrun.spec.ts -- existe en
// BD_PRODUCTOS y en ZK, así que nunca queda bloqueado por VIGENTE.
const MODELO_REAL = '241208'

test('editar en grilla: buscar, editar con teclado, generar auditoría y dry-run sin tocar el Excel', async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name === 'mobile-390', 'La grilla de 90 columnas no se muestra en celular por diseño.')
  test.setTimeout(90_000) // incluye un dry-run real sobre el XLSM, más lento que el resto del spec

  await login(page)
  await page.goto('/productos-grilla')
  await page.getByRole('textbox', { name: /Modelos o SKU/ }).fill(MODELO_REAL)
  await page.getByRole('button', { name: 'Filtrar' }).click()
  await expect(page.getByText(/Encontrados/)).toBeVisible({ timeout: 15_000 })

  const grid = page.locator('[role="grid"]')
  await expect(grid).toBeVisible({ timeout: 15_000 })

  // Editar la celda de Marca con navegación de teclado real.
  const marcaCell = page.locator('[role="gridcell"][col-id="marca"]').first()
  await marcaCell.click()
  await page.keyboard.press('Enter')
  await page.keyboard.type('MarcaE2E')
  await page.keyboard.press('Enter')
  await expect(page.locator('[role="gridcell"][col-id="marca"]').first()).toHaveClass(/bd-grid-cell-modificado/)
  await expect(page.getByText(/fila\(s\) con cambios/)).toContainText('1')

  // Deshacer revierte el cambio.
  await page.getByRole('button', { name: '↶ Deshacer' }).click()
  await expect(page.getByText('0 fila(s) con cambios')).toBeVisible()

  // Generar auditoría previa y dry-run desde la grilla.
  await marcaCell.click()
  await page.keyboard.press('Enter')
  await page.keyboard.type('MarcaE2E-2')
  await page.keyboard.press('Enter')

  await page.getByRole('button', { name: 'Generar auditoría previa' }).click()
  await expect(page.getByRole('heading', { name: 'Auditoría previa (EDIT)' })).toBeVisible({ timeout: 15_000 })

  await page.getByRole('checkbox', { name: /Entiendo que esto solo simula/ }).check()
  await page.getByRole('button', { name: 'Ejecutar dry-run' }).click()
  // El dry-run real hace backup + copia temporal + verificación sobre el
  // XLSM (6.7 MB) -- más lento que un preview, igual que en
  // edit-audit-dryrun.spec.ts.
  await expect(page.getByText('PRUEBA COMPLETADA')).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText('Original modificado: NO')).toBeVisible()

  // Columnas calculadas: AG Grid las virtualiza fuera de la vista horizontal
  // inicial (están al final, tras las 31 parejas Campo/Valor) -- "End" mueve
  // el foco a la última columna, lo que también hace scroll hasta ella. Se
  // revisa al final para no tener que volver a traer Marca a la vista.
  await marcaCell.click()
  await page.keyboard.press('End')
  const calcCell = page.locator('[role="gridcell"].bd-grid-cell-calculada').first()
  await expect(calcCell).toBeVisible()
})

test('selector de columnas oculta y restablece sin alterar el orden real', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === 'mobile-390', 'La grilla de 90 columnas no se muestra en celular por diseño.')

  await login(page)
  await page.goto('/productos-grilla')
  await page.getByRole('textbox', { name: /Modelos o SKU/ }).fill(MODELO_REAL)
  await page.getByRole('button', { name: 'Filtrar' }).click()
  await expect(page.locator('[role="grid"]')).toBeVisible({ timeout: 15_000 })

  await expect(page.getByRole('columnheader', { name: 'Marca' })).toBeVisible()
  await page.getByRole('button', { name: /Columnas/ }).click()
  await page.getByRole('dialog', { name: 'Selector de columnas' }).getByLabel('Marca').uncheck()
  await expect(page.getByRole('columnheader', { name: 'Marca' })).not.toBeVisible()

  await page.getByRole('button', { name: 'Restablecer vista' }).click()
  await expect(page.getByRole('columnheader', { name: 'Marca' })).toBeVisible()
})

test('agregar productos: la vista de grilla protege las columnas calculadas', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === 'mobile-390', 'La grilla de 90 columnas no se muestra en celular por diseño.')

  await login(page)
  await page.goto('/agregar')
  await page
    .getByRole('textbox', { name: 'Tabla pegada desde Excel' })
    .fill('Modelo\tSku\tDescripción Corta\nZZZ-E2E-GRID-001\t999888\tProducto de prueba grilla')
  await page.getByRole('button', { name: 'Analizar encabezados' }).click()
  await expect(page.getByText('Corregir en grilla')).toBeVisible({ timeout: 15_000 })

  const modeloCell = page.locator('[role="gridcell"][col-id="modelo"]').first()
  await modeloCell.click()
  await page.keyboard.press('End')
  const calcCell = page.locator('[role="gridcell"].bd-grid-cell-calculada').first()
  await expect(calcCell).toBeVisible()
  await calcCell.dblclick()
  await expect(page.locator('[role="gridcell"] input')).toHaveCount(0)
})

test('en celular, la página de grilla explica que se necesita una pantalla más ancha', async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== 'mobile-390', 'Solo aplica a la vista de celular.')

  await login(page)
  await page.goto('/productos-grilla')
  await page.getByRole('textbox', { name: /Modelos o SKU/ }).fill(MODELO_REAL)
  await page.getByRole('button', { name: 'Filtrar' }).click()
  await expect(page.getByText(/pantalla más ancha/)).toBeVisible({ timeout: 15_000 })
})
