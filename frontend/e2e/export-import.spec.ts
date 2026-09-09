import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { test, expect, type Page } from '@playwright/test'
import { loginFast as login, navigateViaMenu } from './helpers'
import { editarXlsx, leerExportId, moverValorExportado } from './xlsx-fixtures'

/**
 * Exportar, editar fuera y volver a subir -- contra el backend REAL.
 *
 * Nada de esto escribe en el XLSM ni en ZK: exportar solo registra en la base
 * auxiliar y reimportar no escribe nada en absoluto. El archivo editado vive
 * en un directorio temporal del sistema, nunca en el repositorio.
 *
 * Los dos proyectos (`desktop-1440` y `mobile-390`) ejecutan este archivo. Lo
 * que solo tiene sentido en uno de los dos se salta explícitamente, en vez de
 * escribirse dos veces.
 */

const FILTRO = { marca: '3D' }
const CARPETA = mkdtempSync(path.join(tmpdir(), 'gtg-e2e-xlsx-'))

function esMovil(page: Page): boolean {
  return (page.viewportSize()?.width ?? 0) < 768
}

async function exportarDesdeElListado(page: Page, nombre: string): Promise<string> {
  await page.goto(`/productos?marca=${FILTRO.marca}`)
  const boton = page.getByRole('button', { name: /Exportar todos los encontrados/ })
  await expect(boton).toBeEnabled({ timeout: 30_000 })
  const descarga = page.waitForEvent('download')
  await boton.click()
  const archivo = path.join(CARPETA, nombre)
  await (await descarga).saveAs(archivo)
  return archivo
}

async function subirParaImportar(page: Page, archivo: string) {
  await page.goto('/hibrido')
  await page.getByLabel('Archivo .xlsx editado').setInputFiles(archivo)
}

// --------------------------------------------------------------------------
// 1. Dashboard filtrado
// --------------------------------------------------------------------------

test('el dashboard abre el listado YA filtrado y desde ahí se puede exportar', async ({ page }) => {
  await login(page)
  await navigateViaMenu(page, 'Dashboard')

  const fila = page.getByRole('link', { name: /Errores Campo\/Valor/ }).first()
  await expect(fila).toBeVisible({ timeout: 60_000 })
  await fila.click()

  await expect(page).toHaveURL(/\/productos\?/)
  await expect(page.getByText('Exportar a Excel')).toBeVisible({ timeout: 30_000 })
  // El total de "todos los encontrados" es el del FILTRO, no el de la página.
  await expect(page.getByRole('button', { name: /Exportar todos los encontrados/ })).toBeVisible()
})

// --------------------------------------------------------------------------
// 2. Grilla avanzada
// --------------------------------------------------------------------------

test('las filas reimportadas llegan a la grilla avanzada', async ({ page }) => {
  test.skip(esMovil(page), 'la grilla de 90 columnas no se ofrece en 390x844, por diseño')
  await login(page)
  const original = await exportarDesdeElListado(page, 'grilla.xlsx')
  const editado = path.join(CARPETA, 'grilla-editado.xlsx')
  editarXlsx(original, editado, [
    { fila: 2, encabezado: 'Observaciones', valor: 'EDITADO POR PLAYWRIGHT (GRILLA)' },
  ])

  await subirParaImportar(page, editado)
  await expect(page.getByText('Archivo verificado')).toBeVisible({ timeout: 60_000 })
  await page.getByRole('button', { name: /Llevar a la auditoría previa/ }).click()

  await expect(page.getByRole('heading', { name: /Corregir en grilla/ })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText('EDITADO POR PLAYWRIGHT (GRILLA)').first()).toBeVisible({ timeout: 60_000 })
})

// --------------------------------------------------------------------------
// 3. Exportación y reimportación (viaje de ida y vuelta limpio)
// --------------------------------------------------------------------------

test('un archivo exportado y devuelto sin tocar no reporta ni un cambio', async ({ page }) => {
  await login(page)
  const archivo = await exportarDesdeElListado(page, 'ida-y-vuelta.xlsx')
  await subirParaImportar(page, archivo)

  await expect(page.getByText('Archivo verificado')).toBeVisible({ timeout: 60_000 })
  // `getByRole('term')` y no `getByText`: "Conflictos" es a la vez una cifra
  // del resumen y un botón de filtro.
  await expect(page.getByRole('term').filter({ hasText: 'Conflictos' })).toBeVisible()
  // Sin cambios que decidir, el lote puede continuar de inmediato.
  await expect(page.getByRole('button', { name: /Llevar a la auditoría previa/ })).toBeEnabled()
})

test('una edición y un vaciado se ven como cambio y como borrado propuesto', async ({ page }) => {
  await login(page)
  const original = await exportarDesdeElListado(page, 'editado.xlsx')
  const editado = path.join(CARPETA, 'editado-final.xlsx')
  editarXlsx(original, editado, [
    { fila: 2, encabezado: 'Observaciones', valor: 'TEXTO NUEVO DE PRUEBA' },
    { fila: 3, encabezado: 'Observaciones', valor: null },
    // Columna calculada: se muestra y se ignora, pase lo que pase.
    { fila: 2, encabezado: 'AVANCE', valor: 'VALOR INVENTADO' },
  ])

  await subirParaImportar(page, editado)
  await expect(page.getByText('Archivo verificado')).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText('Lo cambiaste tú').first()).toBeVisible()
  await expect(page.getByText('Lo vaciaste (borrado)').first()).toBeVisible()
  await expect(page.getByText('Columna calculada: se ignora').first()).toBeVisible()
  await expect(page.getByText(/Lo que traiga el archivo se ignora siempre/).first()).toBeVisible()
})

// --------------------------------------------------------------------------
// 4. Conflicto de tres vías
// --------------------------------------------------------------------------

test('un conflicto de tres vías bloquea hasta que alguien decide', async ({ page }) => {
  await login(page)
  const original = await exportarDesdeElListado(page, 'conflicto.xlsx')
  // "Producción cambió después de exportar": se mueve el valor A registrado.
  moverValorExportado(leerExportId(original), 2, 'observaciones', 'LO QUE HABIA AL EXPORTAR')
  const editado = path.join(CARPETA, 'conflicto-editado.xlsx')
  editarXlsx(original, editado, [
    { fila: 2, encabezado: 'Observaciones', valor: 'LO QUE ESCRIBIO EL USUARIO' },
  ])

  await subirParaImportar(page, editado)
  await expect(page.getByText(/Conflicto: cambió de dos formas/).first()).toBeVisible({ timeout: 60_000 })
  await expect(page.getByRole('button', { name: /Llevar a la auditoría previa/ })).toBeDisabled()
  await expect(page.getByText(/Quedan 1 conflicto\(s\) sin decidir/)).toBeVisible()

  // Los tres valores están a la vista antes de decidir nada.
  await expect(page.getByText('A · exportado').first()).toBeVisible()
  await expect(page.getByText('B · en el sistema').first()).toBeVisible()
  await expect(page.getByText('C · en tu archivo').first()).toBeVisible()

  await page.getByRole('button', { name: 'Usar el del archivo' }).first().click()
  await expect(page.getByRole('button', { name: /Llevar a la auditoría previa/ })).toBeEnabled()

  // Y se puede deshacer: la decisión no es irreversible.
  await page.getByRole('button', { name: /Deshacer \(1\)/ }).click()
  await expect(page.getByRole('button', { name: /Llevar a la auditoría previa/ })).toBeDisabled()
})

// --------------------------------------------------------------------------
// 5. Móvil 390 x 844
// --------------------------------------------------------------------------

test('en 390x844 se puede cargar, revisar y decidir sin grilla', async ({ page }) => {
  test.skip(!esMovil(page), 'esta prueba describe el layout de celular')
  await login(page)
  const original = await exportarDesdeElListado(page, 'movil.xlsx')
  const editado = path.join(CARPETA, 'movil-editado.xlsx')
  editarXlsx(original, editado, [
    { fila: 2, encabezado: 'Observaciones', valor: 'CAMBIO DESDE EL CELULAR' },
    { fila: 3, encabezado: 'Observaciones', valor: null },
  ])

  await subirParaImportar(page, editado)
  await expect(page.getByText('Archivo verificado')).toBeVisible({ timeout: 60_000 })

  // Resumen, tarjetas y los tres valores, sin tabla de 90 columnas.
  await expect(page.getByText('Celdas comparadas')).toBeVisible()
  await expect(page.getByText('A · exportado').first()).toBeVisible()
  await expect(page.getByText('C · en tu archivo').first()).toBeVisible()
  await expect(page.locator('.bd-grid-container')).toHaveCount(0)

  // Filtros y navegación anterior/siguiente.
  await page.getByRole('button', { name: 'Borrados' }).click()
  await expect(page.getByText('Lo vaciaste (borrado)').first()).toBeVisible()
  await page.getByRole('button', { name: 'Todo' }).click()
  await page.getByRole('button', { name: /Siguiente/ }).click()
  await expect(page.getByText(/ de \d+$/).first()).toBeVisible()

  // Nada se sale del ancho de la pantalla.
  const anchoDocumento = await page.evaluate(() => document.documentElement.scrollWidth)
  expect(anchoDocumento).toBeLessThanOrEqual(390)

  // Y el lote se puede llevar a la auditoría previa desde el celular.
  await page.getByRole('button', { name: /Llevar a la auditoría previa/ }).click()
  await expect(page.getByRole('heading', { name: /Auditoría previa/ })).toBeVisible({ timeout: 60_000 })
})
