import { test, expect } from '@playwright/test'
import { loginFast as login } from './helpers'
import { ejecutarEnBackend } from './limpiar-usuario-e2e'

/**
 * Comparador de imagen (fase 2026-08-29, Flujo 4 del encargo de cierre):
 * analizar el fondo del original real, comparar variantes, aprobar y
 * confirmar que la ficha pasa a usar la variante aprobada.
 *
 * SKU real 10006 (Modelo 241208): verificado manualmente contra el
 * repositorio real como UNIFORM_BACKGROUND (fondo blanco uniforme) -- no
 * CHECKERBOARD_EMBEDDED como pide el encargo original, porque no hay forma
 * de generar de forma segura un fixture real con cuadrícula incrustada sin
 * escribir en el repositorio de imágenes real (prohibido) ni mockear el
 * backend (esta suite corre exclusivamente contra el backend real). El
 * flujo -- analizar, comparar, aprobar, confirmar uso en ficha -- es
 * idéntico para cualquier clasificación con derivado; solo cambia la
 * etiqueta de clasificación mostrada.
 *
 * Nunca escribe el archivo original: solo genera un derivado en
 * PRODUCT_IMAGE_DERIVED_DIR y registra la decisión en la base auxiliar
 * SQLite. El `afterAll` deja el SKU sin aprobación pendiente (mismo criterio
 * de limpieza que `limpiar-usuario-e2e.ts` para el usuario E2E), para no
 * dejar un derivado "aprobado" permanente de una corrida de prueba.
 */
const MODELO_REAL = '241208'
const SKU_REAL = '10006'

test.describe('Comparador de imagen -- fondo de producto', () => {
  test.afterAll(() => {
    ejecutarEnBackend(`
    cur = conn.execute("SELECT id FROM image_background_derivatives WHERE sku=? ORDER BY id DESC LIMIT 1", (${JSON.stringify(SKU_REAL)},))
    fila = cur.fetchone()
    if fila:
        conn.execute("UPDATE image_background_derivatives SET estado_revision='PENDIENTE_REVISION', revisado_por=NULL, revisado_at=NULL WHERE id=?", (fila["id"],))
    print("estado de revisión del SKU de prueba restablecido a pendiente")
`)
  })

  test('analizar, comparar, aprobar y confirmar que la ficha usa la variante aprobada', async ({ page }) => {
    test.setTimeout(45_000)

    await login(page)
    await page.goto(`/productos/editar?modelo=${MODELO_REAL}`)
    await expect(page.getByRole('heading', { name: MODELO_REAL })).toBeVisible({ timeout: 15_000 })

    await page.getByRole('button', { name: 'Imagen del producto' }).click()
    // El heading "Fondo de la imagen (SKU ...)" vive en la fila de
    // encabezado del comparador; el contenedor real (badges, comparador,
    // botones) es DOS niveles arriba -- ver ImageBackgroundComparator.tsx.
    const panel = page
      .getByRole('heading', { name: `Fondo de la imagen (SKU ${SKU_REAL})` })
      .locator('..')
      .locator('..')

    // "Analizar fondo" la primera vez, "Regenerar" si una corrida anterior ya
    // dejó un análisis -- cualquiera de los dos dispara el mismo endpoint.
    const analizarOregenerar = panel.getByRole('button', { name: /Analizar fondo|Regenerar/ })
    await analizarOregenerar.click()
    await expect(panel.getByText(/Fondo de color uniforme|Cuadrícula de transparencia incrustada/)).toBeVisible({
      timeout: 20_000,
    })

    // Comparador: Original / Procesada, con el toggle de fondo claro/cuadriculado.
    await expect(panel.getByText('Original', { exact: true })).toBeVisible()
    await expect(panel.getByText('Procesada (candidata)')).toBeVisible()
    await panel.getByRole('radio', { name: 'Fondo claro' }).click()
    await panel.getByRole('radio', { name: /Cuadriculado/ }).click()

    // Aprobar dentro del propio editor.
    await panel.getByRole('button', { name: 'Aprobar' }).click()
    await expect(panel.getByText('Aprobada -- en uso en la ficha')).toBeVisible()

    // Confirmar en la ficha real: la imagen pasa a pedir la variante aprobada.
    await page.getByRole('button', { name: 'Vista previa de ficha' }).click()
    const dialog = page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })
    await expect(dialog).toBeVisible()
    const imagenFicha = dialog.locator('[data-testid="ts-image-frame"] img')
    await expect(imagenFicha).toBeVisible({ timeout: 10_000 })
    await expect(imagenFicha).toHaveAttribute('src', /variant=derived(?!_preview)/)
  })
})
