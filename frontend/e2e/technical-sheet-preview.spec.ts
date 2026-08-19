import { test, expect } from '@playwright/test'
import { loginFast as login } from './helpers'

// Producto de referencia de la auditoría visual (docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md):
// SKU 24928, Modelo 8100B-S/24, TILER -- confirmado real en BD_PRODUCTOS y con
// imagen real en el repositorio operativo (safari/24928.png). Usado en el
// escenario de la grilla (búsqueda por SKU vía POST /search-bulk).
//
// HALLAZGO (no introducido por esta fase, ver informe final): el propio
// Modelo de referencia "8100B-S/24" contiene una barra "/" -- al navegar a
// `/productos/{modelo}` el navegador/ASGI decodifica "%2F" en un separador de
// ruta real antes de que el backend pueda matchear `{modelo}` como un único
// segmento, y `GET /api/products/by-model/...` devuelve 404. Es una
// limitación PREEXISTENTE de ProductEditPage/by-model para cualquier Modelo
// con "/", no relacionada con la vista previa de ficha ni corregida aquí
// (fuera del alcance autorizado de esta fase). Por eso los escenarios de
// ProductEditPage (un solo producto) usan un Modelo real sin "/" ya validado
// en otros specs (241208); el escenario de la grilla sí usa el SKU 24928 real
// porque la búsqueda masiva no pasa el Modelo por la URL.
const MODELO_SIN_SLASH = '241208'
const SKU_REFERENCIA = '24928'
const SHOT_DIR = '../reports/frontend/technical-sheet-preview'

test.describe('Vista previa de ficha técnica -- ProductEditPage (un producto)', () => {
  test('abre, muestra la ficha, sin logotipo gráfico, con pie textual', async ({ page }) => {
    await login(page)
    await page.goto(`/productos/${MODELO_SIN_SLASH}`)
    await expect(page.getByRole('heading', { name: MODELO_SIN_SLASH })).toBeVisible({ timeout: 15_000 })

    await page.getByRole('button', { name: 'Vista previa de ficha' }).click()
    const dialog = page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })
    await expect(dialog).toBeVisible()
    await expect(dialog.getByText('FICHA TÉCNICA')).toBeVisible()
    await expect(dialog.getByText(MODELO_SIN_SLASH)).toBeVisible()

    // Pie textual del PDF de referencia, sin logotipo gráfico SAFARI.
    // (exact:true -- "@SafariGroupPeru" y "@safarigroupperu" ambos están en
    // el pie, distintos solo por mayúsculas, ver docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md sección 22)
    await expect(dialog.getByText('@SafariGroupPeru', { exact: true })).toBeVisible()
    await expect(dialog.getByText('www.safari.com.pe', { exact: true })).toBeVisible()
    const logoImgs = await dialog.locator('img[src*="logo" i]').count()
    expect(logoImgs).toBe(0)

    // No debe aparecer ningún dato calculado ni la frase de la interfaz.
    await expect(dialog.getByText(/Cogito, ergo sum/i)).toHaveCount(0)

    await page.screenshot({ path: `${SHOT_DIR}/01-referencia-editar.png` })
  })

  test('selector Actual/Propuesta refleja los cambios en memoria, en tiempo real', async ({ page }) => {
    await login(page)
    await page.goto(`/productos/${MODELO_SIN_SLASH}`)
    await expect(page.getByRole('heading', { name: MODELO_SIN_SLASH })).toBeVisible({ timeout: 15_000 })

    await page.getByRole('button', { name: 'Textos' }).click() // sección colapsada por defecto
    const observacionesInput = page.getByLabel('Observaciones')
    await observacionesInput.fill('OBSERVACIONES EDITADAS E2E TECHNICAL SHEET')

    await page.getByRole('button', { name: 'Vista previa de ficha' }).click()
    const dialog = page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })
    await expect(dialog).toBeVisible()

    // Se abre directamente en PROPUESTA porque hay cambios.
    await expect(dialog.getByText('OBSERVACIONES EDITADAS E2E TECHNICAL SHEET')).toBeVisible()
    await page.screenshot({ path: `${SHOT_DIR}/03-vista-propuesta.png` })

    await dialog.getByRole('radio', { name: 'Actual' }).click()
    await expect(dialog.getByText('OBSERVACIONES EDITADAS E2E TECHNICAL SHEET')).not.toBeVisible()
    await page.screenshot({ path: `${SHOT_DIR}/02-vista-actual.png` })
  })

  test('zoom: Ajustar al ancho, acercar/alejar y 100% no rompen el documento', async ({ page }) => {
    await login(page)
    await page.goto(`/productos/${MODELO_SIN_SLASH}`)
    await expect(page.getByRole('heading', { name: MODELO_SIN_SLASH })).toBeVisible({ timeout: 15_000 })
    await page.getByRole('button', { name: 'Vista previa de ficha' }).click()
    const dialog = page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })
    await expect(dialog).toBeVisible()

    await dialog.getByRole('button', { name: 'Ajustar al ancho' }).click()
    await expect(dialog.getByText('FICHA TÉCNICA')).toBeVisible()

    await dialog.getByRole('button', { name: 'Acercar' }).click()
    await expect(dialog.getByText('FICHA TÉCNICA')).toBeVisible()

    await dialog.getByRole('button', { name: 'Alejar' }).click()
    await expect(dialog.getByText('FICHA TÉCNICA')).toBeVisible()

    await dialog.getByRole('button', { name: 'Zoom al 100%' }).click()
    await expect(dialog.getByText('FICHA TÉCNICA')).toBeVisible()
    await page.screenshot({ path: `${SHOT_DIR}/09-zoom-100.png` })
  })

  test('Escape cierra la vista previa', async ({ page }) => {
    await login(page)
    await page.goto(`/productos/${MODELO_SIN_SLASH}`)
    await expect(page.getByRole('heading', { name: MODELO_SIN_SLASH })).toBeVisible({ timeout: 15_000 })
    await page.getByRole('button', { name: 'Vista previa de ficha' }).click()
    await expect(page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })).not.toBeVisible()
  })

  test('Campo sin Valor: fila exacta marcada dentro del documento + panel de errores con detalle', async ({ page }) => {
    // Fase UX 2026-08-06 (Objetivo B): antes solo se avisaba "Especificaciones
    // incompletas" en el panel; ahora la fila exacta se marca DENTRO del
    // documento (apagable con "Mostrar revisión"), y el panel detalla número
    // de pareja, etiqueta/valor actuales y severidad.
    await login(page)
    await page.goto(`/productos/${MODELO_SIN_SLASH}`)
    await expect(page.getByRole('heading', { name: MODELO_SIN_SLASH })).toBeVisible({ timeout: 15_000 })

    await page.getByRole('button', { name: /Especificaciones técnicas/ }).click()
    // Garantiza el estado Campo-sin-Valor sin importar el contenido real
    // previo de la pareja 1 para este producto -- se vacía Valor1 primero.
    await page.getByLabel(/Valor1 \(pareja 1\)/).fill('')
    await page.getByLabel(/Campo1 \(pareja 1\)/).fill('Campo de prueba E2E sin valor')

    await page.getByRole('button', { name: 'Vista previa de ficha' }).click()
    const dialog = page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })
    await expect(dialog).toBeVisible()
    await expect(dialog.getByText(/Especificaciones incompletas/)).toBeVisible()

    // Fila exacta marcada dentro del documento reproducido.
    const fila = page.locator('#ts-espec-row-1')
    await expect(fila).toBeVisible()
    await expect(fila).toHaveClass(/ts-espec-row--issue-blocking/)
    await expect(fila.getByRole('img', { name: /falta el Valor de esta pareja/i })).toBeVisible()

    // Panel de errores: número de pareja, etiqueta/valor actuales, severidad.
    await expect(dialog.getByText('Pareja 1:')).toBeVisible()
    await expect(dialog.getByText(/Etiqueta actual: Campo de prueba E2E sin valor/)).toBeVisible()
    await expect(dialog.getByText(/Valor actual: \(vacío\)/)).toBeVisible()
    await expect(dialog.getByText(/Bloqueante: sí/)).toBeVisible()
    await page.screenshot({ path: `${SHOT_DIR}/06-campo-sin-valor.png` })

    // "Mostrar revisión" apagado: el marcado desaparece, el documento vuelve
    // a mostrar solo parejas completas (la pareja 1 rota se omite, igual que
    // antes de esta fase).
    await dialog.getByRole('checkbox', { name: /Mostrar revisión en la ficha/i }).uncheck()
    await expect(page.locator('#ts-espec-row-1')).toHaveCount(0)

    // Reactivar y usar "Ir al campo": cierra la vista previa y enfoca Campo1
    // real del formulario detrás.
    await dialog.getByRole('checkbox', { name: /Mostrar revisión en la ficha/i }).check()
    await dialog.getByRole('button', { name: 'Ir al campo' }).click()
    await expect(dialog).not.toBeVisible()
    await expect(page.getByLabel(/Campo1 \(pareja 1\)/)).toBeFocused()
  })
})

test.describe('Vista previa de ficha técnica -- móvil', () => {
  test('en 390px, ajustar al ancho mantiene la composición A4', async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== 'mobile-390', 'Solo aplica al proyecto móvil.')
    await login(page)
    await page.goto(`/productos/${MODELO_SIN_SLASH}`)
    await expect(page.getByRole('heading', { name: MODELO_SIN_SLASH })).toBeVisible({ timeout: 15_000 })
    await page.getByRole('button', { name: 'Vista previa de ficha' }).click()
    const dialog = page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })
    await expect(dialog).toBeVisible()
    await dialog.getByRole('button', { name: 'Ajustar al ancho' }).click()
    await expect(dialog.getByText('FICHA TÉCNICA')).toBeVisible()
    await page.screenshot({ path: `${SHOT_DIR}/14-celular-ajustar-ancho.png` })
  })
})

test.describe('Vista previa de ficha técnica -- Editar en grilla (producto de referencia 24928)', () => {
  test('botón "Ver ficha técnica" abre la ficha de la fila enfocada, con la imagen real del SKU', async ({
    page,
  }, testInfo) => {
    test.skip(testInfo.project.name === 'mobile-390', 'La grilla no se muestra en celular por diseño.')
    await login(page)
    await page.goto('/productos-grilla')
    await page.getByRole('textbox', { name: /Modelos o SKU/ }).fill(SKU_REFERENCIA)
    await page.getByRole('button', { name: 'Filtrar' }).click()
    await expect(page.locator('[role="grid"]')).toBeVisible({ timeout: 15_000 })

    const boton = page.getByRole('button', { name: 'Ver ficha técnica' })
    await expect(boton).toBeDisabled() // sin fila enfocada todavía

    const modeloCell = page.locator('[role="gridcell"][col-id="modelo"]').first()
    await modeloCell.click()
    await expect(boton).toBeEnabled()
    await boton.click()

    const dialog = page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })
    await expect(dialog).toBeVisible()
    await expect(dialog.getByText('FICHA TÉCNICA')).toBeVisible()
    await expect(dialog.getByText(SKU_REFERENCIA)).toBeVisible()
    await expect(dialog.getByText('TILER')).toBeVisible()
    // Imagen real del repositorio (safari/24928.png) servida por el endpoint seguro.
    await expect(dialog.getByAltText(/Fotografía del producto SKU 24928/)).toBeVisible({ timeout: 10_000 })
    await page.screenshot({ path: `${SHOT_DIR}/11-desde-grilla-sku-24928.png` })
  })
})
