import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { test, expect } from '@playwright/test'
import { loginFast as login } from './helpers'
import { leerExportId } from './xlsx-fixtures'

/**
 * Exportar/editar-en-grilla desde la búsqueda masiva (fase 2026-08-29,
 * Flujos 1 y 2 del encargo de cierre). Nunca escribe en el XLSM ni en ZK:
 * exportar solo registra en la base auxiliar, y "Editar en grilla" reutiliza
 * el mismo workspace en memoria, sin auditoría ni dry-run.
 *
 * Productos reales ya usados en workspace.spec.ts: SKU 24928 (Modelo
 * "8100B-S/24", TILER) y SKU 10006 (Modelo "241208").
 *
 * HALLAZGO durante el cierre (no introducido por esta fase, fuera del
 * alcance autorizado -- exportar ya existía desde 2026-08-25): en el entorno
 * de DESARROLLO, frontend (5173) y backend (8000) son orígenes distintos
 * para el navegador, y `CORSMiddleware` en `app/main.py` no declara
 * `expose_headers` -- por eso `X-GTG-Export-Rows`/`X-GTG-Export-Id` llegan
 * como `null` a `fetch()` en `api/exports.ts::exportarProductos`, y el aviso
 * de la interfaz muestra "Se exportaron 0 producto(s)" aunque la respuesta
 * real (confirmado con la cabecera cruda) sí trae la fila. En PRODUCCIÓN
 * (origen único, ver docs/SINGLE_ORIGIN_ARCHITECTURE.md) esto no puede
 * ocurrir. Por eso esta prueba valida el CONTENIDO real del archivo
 * descargado (el `export_id` de su metadata) en vez del texto del aviso --
 * más riguroso, y no depende de una limitación específica del entorno de
 * desarrollo que corregirla queda fuera del alcance de este cierre.
 */
const CARPETA = mkdtempSync(path.join(tmpdir(), 'gtg-e2e-grid-export-'))

test.describe('Flujo 1 -- exportar seleccionados desde la búsqueda masiva', () => {
  test('buscar varios, seleccionar uno, exportar y validar la descarga', async ({ page }) => {
    await login(page)
    await page.goto('/buscar')
    await expect(page.getByRole('heading', { name: 'Buscar productos' })).toBeVisible()

    await page.getByRole('textbox', { name: 'Texto pegado' }).fill('24928\n10006')
    await page.getByRole('button', { name: 'Filtrar' }).click()
    await expect(page.getByText('Encontradas: 2', { exact: true })).toBeVisible()

    await page.getByLabel('Seleccionar 241208').check()
    await expect(page.getByText('1 marcado(s) · se conservan al abrir un producto y volver')).toBeVisible()

    const boton = page.getByRole('button', { name: 'Exportar seleccionados (1)' })
    await expect(boton).toBeEnabled()
    const descarga = page.waitForEvent('download')
    await boton.click()
    const archivo = path.join(CARPETA, 'seleccionados.xlsx')
    await (await descarga).saveAs(archivo)

    const fs = await import('node:fs')
    expect(fs.statSync(archivo).size).toBeGreaterThan(0)
    // Descarga genuina y completa: trae metadata real de exportación (firma
    // HMAC + export_id), no un archivo vacío o truncado.
    expect(leerExportId(archivo)).toMatch(/^[0-9a-f]{32}$/)
  })

  test('"Exportar todos los encontrados" no se ofrece desde la búsqueda masiva (no hay filtro real)', async ({
    page,
  }) => {
    await login(page)
    await page.goto('/buscar')
    await page.getByRole('textbox', { name: 'Texto pegado' }).fill('24928\n10006')
    await page.getByRole('button', { name: 'Filtrar' }).click()
    await expect(page.getByText('Encontradas: 2', { exact: true })).toBeVisible()

    // Una lista pegada no es un ProductFilters real -- ofrecerlo exportaría
    // potencialmente el catálogo completo. La vía real es "Marcar los N
    // encontrados" + "Exportar seleccionados", ya cubierto en el otro caso.
    await expect(page.getByRole('button', { name: /Exportar todos los encontrados/ })).toBeDisabled()
  })
})

test.describe('Flujo 2 -- editar resultados en grilla', () => {
  test('editar en grilla muestra únicamente los resultados buscados, y volver conserva el contexto', async ({
    page,
  }, testInfo) => {
    await login(page)
    await page.goto('/buscar')
    await page.getByRole('textbox', { name: 'Texto pegado' }).fill('24928\n10006')
    await page.getByRole('button', { name: 'Filtrar' }).click()
    await expect(page.getByText('Encontradas: 2', { exact: true })).toBeVisible()

    await page.getByRole('button', { name: 'Editar resultados en grilla (2)' }).click()
    await expect(page).toHaveURL(/\/productos-grilla\?origen=workspace/)
    await expect(page.getByText('Editando 2 resultado(s) de tu búsqueda.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Filtrar' })).not.toBeVisible() // sin formulario de pegado en este modo

    if (testInfo.project.name !== 'mobile-390') {
      // La grilla de 90 columnas solo se muestra en escritorio, por diseño
      // (igual que en grid.spec.ts) -- en celular basta con confirmar el
      // aviso y el conteo de arriba.
      const grid = page.locator('[role="grid"]')
      await expect(grid).toBeVisible({ timeout: 15_000 })
      await expect(page.getByText('2 de 2 fila(s) visibles')).toBeVisible()
      // Únicamente los dos Modelos buscados están en la grilla -- nunca la
      // base completa (sección 13 del encargo original: "no abrir toda la
      // base").
      await expect(grid.locator('[role="gridcell"][col-id="modelo"]')).toHaveCount(2)
      await expect(grid.getByText('241208', { exact: true })).toBeVisible()
      await expect(grid.getByText('8100B-S/24', { exact: true })).toBeVisible()
    }

    // Volver a resultados conserva la búsqueda y el conteo -- mismo workspace,
    // sin repetir la búsqueda masiva.
    await page.getByRole('link', { name: '← Volver a resultados' }).click()
    await expect(page).toHaveURL(/\/buscar$/)
    await expect(page.getByRole('heading', { name: 'Buscar productos' })).toBeVisible()
    await expect(page.getByRole('textbox', { name: 'Texto pegado' })).toHaveValue('24928\n10006')
    await expect(page.getByText('Encontradas: 2', { exact: true })).toBeVisible()
  })
})
