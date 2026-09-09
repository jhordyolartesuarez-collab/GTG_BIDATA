import { test, expect, type Page } from '@playwright/test'
import { loginFast as login, navigateViaMenu } from './helpers'

const BACKEND_URL = 'http://127.0.0.1:8000'

/** Doce escenarios (Fase 6, punto 5) contra el backend REAL: analizar,
 * modos, candidatas, plan inmutable, auditoría final y el ensayo aislado de
 * la Fase 5. Todo de solo lectura o sobre una copia descartable -- ninguno
 * modifica el XLSM ni el ZK productivos.
 *
 * Un solo `describe.serial` con una página compartida: `POST /analizar`
 * está limitado a 6 por minuto (backend real) y el análisis sobre 7.622
 * productos no es instantáneo -- doce pruebas independientes repitiendo
 * login + análisis desperdiciarían el límite y el tiempo sin ganar nada,
 * cuando el flujo real del usuario es exactamente esta misma secuencia. */
test.describe.serial('Actualizar DATA (Fase 5/6, backend real)', () => {
  let page: Page

  test.beforeAll(async ({ browser }) => {
    page = await browser.newPage()
    await login(page)
  })

  test.afterAll(async () => {
    await page.close()
  })

  // 1. Navegación por el menú, igual en escritorio y en el drawer móvil.
  test('1. navega a Actualizar DATA desde el menú', async () => {
    await navigateViaMenu(page, 'Actualizar DATA')
    await expect(page.getByRole('heading', { name: 'Actualizar DATA' })).toBeVisible()
  })

  // 2. Analizar es de solo lectura y muestra el resumen real.
  test('2. analizar cambios muestra el resumen real, con el aviso de solo lectura', async () => {
    await expect(page.getByText('Analizar no modifica ningún archivo.')).toBeVisible()
    await page.getByRole('button', { name: 'Analizar cambios' }).click()
    // El análisis sobre 7.622 productos + ZK en frío puede tardar varios
    // segundos (mismo hallazgo real documentado en dashboard.spec.ts).
    await expect(page.getByText('Productos en BD_PRODUCTOS')).toBeVisible({ timeout: 30_000 })
  })

  // 3. Las dos fuentes muestran hash y fecha reales (evidencia, no ruta).
  test('3. las dos fuentes muestran su huella y fecha, y el CSV exporta esta sección', async () => {
    await expect(page.getByText('Información de datos técnicos', { exact: true })).toBeVisible()
    await expect(page.getByText('ZK_ORDENAMIENTO', { exact: true })).toBeVisible()
    const href = await page.getByRole('link', { name: /Exportar auditoría/ }).getAttribute('href')
    expect(href).toMatch(/\/api\/actualizar-data\/[^/]+\/exportar/)
  })

  // 4. Los tres modos traen conteo EN VIVO, verificado contra el backend.
  test('4. los tres modos muestran el conteo real del backend', async () => {
    await expect(page.getByRole('radio')).toHaveCount(3)

    const analisisId = await obtenerAnalisisId(page)
    const modosResponse = await page.request.get(`${BACKEND_URL}/api/actualizar-data/${analisisId}/modos`)
    expect(modosResponse.ok()).toBeTruthy()
    const modos = (await modosResponse.json()).data as { productos: number; celdas: number }[]
    for (const m of modos) {
      await expect(
        page.getByText(`${m.productos.toLocaleString('es')} productos · ${m.celdas.toLocaleString('es')} celdas`),
      ).toBeVisible()
    }
  })

  // 5. Cambiar de modo actualiza el total de candidatas mostrado.
  //
  // Vuelve a SOLO_CAMBIOS_SUSTANTIVOS (radio 0) al terminar, a propósito: es
  // el modo por defecto Y el único con un tiempo de ensayo medido y acotado
  // (~8 min para 491 celdas contra el archivo real, ver
  // docs/UPDATE_DATA_DRYRUN.md). SOLO_NORMALIZACIONES ronda 14.143 celdas --
  // dejar seleccionado ese modo haría que el plan de los escenarios 8-11 sea
  // ese, y el ensayo tardaría horas, no minutos.
  test('5. elegir un modo distinto actualiza el total de candidatas', async () => {
    const resumenCeldas = page.getByText(/^Celdas de este modo \(/)
    const antes = await resumenCeldas.innerText()
    // El radio real es `sr-only` (la tarjeta completa es la etiqueta
    // visible); `force` evita el chequeo de accionabilidad de Playwright que
    // lo confunde con un elemento tapado por el encabezado fijo.
    await page.getByRole('radio').nth(1).check({ force: true })
    await expect(resumenCeldas).not.toHaveText(antes)
    await page.getByRole('radio').nth(0).check({ force: true })
    await expect(resumenCeldas).toHaveText(antes)
  })

  // 6. Filtrar candidatas por clasificación reduce la lista a esa sola clase.
  test('6. filtrar candidatas por clasificación', async () => {
    const select = page.getByLabel('Clasificación')
    const opciones = await select.locator('option').allTextContents()
    const clasificacionReal = opciones.find((o) => o !== 'Todas')
    test.skip(!clasificacionReal, 'este modo no tiene ninguna celda que filtrar ahora mismo')
    await select.selectOption(clasificacionReal!)
    await expect(page.getByText(/^Celdas de este modo \(/)).toBeVisible()
  })

  // 7. Excluir un producto lo marca sin borrarlo de la lista.
  test('7. excluir un producto lo marca como Excluido', async () => {
    const primeraCasilla = page.locator('input[type="checkbox"][id^="incluir-"]').first()
    test.skip((await primeraCasilla.count()) === 0, 'no hay candidatas en esta página para excluir')
    await primeraCasilla.uncheck()
    await expect(page.getByText('Excluido').first()).toBeVisible()
  })

  // 7b. Detalle de un producto con navegación anterior/siguiente (Fase
  // 2026-08-27). Antes estaba diferido: la lista mostraba sólo los nombres de
  // los campos y no había forma de ver qué valor concreto se propone sin
  // exportar el CSV.
  test('7b. el detalle de un producto navega anterior/siguiente y muestra actual vs propuesto', async () => {
    // El escenario 6 deja puesto un filtro de clasificacion que, segun el modo,
    // puede dejar la pagina sin candidatas (eso hacia que este escenario se
    // SALTARA en movil, es decir, que la navegacion movil no se probara). Se
    // vuelve a "Todas" para que la comprobacion corra en los dos viewports.
    await page.getByLabel('Clasificación').selectOption('')
    const botones = page.getByTestId('ver-detalle-producto')
    await expect.poll(() => botones.count(), { timeout: 30_000 }).toBeGreaterThan(1)
    await botones.first().click()

    const detalle = page.getByTestId('detalle-producto')
    await expect(detalle).toBeVisible()
    await expect(page.getByTestId('detalle-posicion')).toHaveText('1 de ' + (await botones.count()))
    // `exact` es obligatorio: sin el, 'Actual' tambien casa por subcadena con la
    // insignia de clasificacion ACTUALIZAR_DESDE_ZK y Playwright falla por
    // ambiguedad (modo estricto), no porque falte la etiqueta.
    await expect(detalle.getByText('Actual', { exact: true })).toBeVisible()
    await expect(detalle.getByText('Propuesto', { exact: true })).toBeVisible()

    // En el primero no hay anterior; avanzar cambia la posición.
    await expect(page.getByTestId('detalle-anterior')).toBeDisabled()
    await page.getByTestId('detalle-siguiente').click()
    await expect(page.getByTestId('detalle-posicion')).toContainText('2 de ')
    await page.getByTestId('detalle-anterior').click()
    await expect(page.getByTestId('detalle-posicion')).toContainText('1 de ')

    await detalle.getByRole('button', { name: 'Cerrar' }).click()
    await expect(detalle).toBeHidden()
  })

  // 8. Crear el plan inmutable: hash SHA-256 y huella reales, de 64 caracteres.
  //
  // `crear_plan` arma un preview real (build_rows_from_selection ->
  // preview_edit -> create_preview) para ~426 productos: medido en 0,33s en
  // condiciones normales, pero esta corre contra el recurso compartido real
  // (red SMB + eventuales usuarios concurrentes) -- se le da el mismo margen
  // que el resto de la suite le da a operaciones bajo carga real.
  test('8. crear plan inmutable muestra un hash real de 64 caracteres', async () => {
    test.setTimeout(90_000)
    await page.getByRole('button', { name: 'Crear plan inmutable' }).click()
    await expect(page.getByRole('heading', { name: /^Plan / })).toBeVisible({ timeout: 60_000 })
    const hash = await page.getByTestId('plan-hash-xlsm').getAttribute('title')
    expect(hash).toMatch(/^[0-9a-fA-F]{64}$/)
  })

  // 9. La auditoría final compara tres vías contra producción real.
  test('9. ejecutar auditoría final compara contra producción real', async () => {
    await page.getByRole('button', { name: 'Ejecutar auditoría final' }).click()
    await expect(page.getByText('Puede continuar').or(page.getByText('Bloqueado'))).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText(/\d+ aplicables · \d+ bloqueantes/)).toBeVisible()
  })

  // 10. El ensayo aislado (Fase 5) nunca reclama un reemplazo productivo.
  //
  // Desde la Fase 2026-08-27 el ensayo usa `write_plan_batch` (una carga y una
  // serialización por ensayo): 90 s medidos para las 491 celdas de
  // SOLO_CAMBIOS_SUSTANTIVOS, frente a los ~8,4 min del escritor celda a
  // celda. El timeout se mantiene holgado porque la copia y la verificación
  // van contra el recurso SMB real, cuya latencia sí varía.
  test('10. ejecutar ensayo aislado muestra un resultado sin reclamar un reemplazo productivo', async () => {
    test.setTimeout(700_000)
    await page.getByRole('button', { name: 'Ejecutar ensayo aislado' }).click()
    const panel = page.getByTestId('ensayo-aislado-resultado')
    await expect(panel).toBeVisible({ timeout: 660_000 })
    await expect(panel.getByText('COMPLETED')).toHaveCount(0)
    await expect(panel.getByText('Previstas')).toBeVisible()
  })

  // 11. Repetirlo es seguro: un segundo clic dispara un ensayo NUEVO (no
  // reutiliza el resultado anterior). No se espera a que termine -- ya se
  // midió una vez en el escenario 10 (~9 min); repetir la espera completa
  // solo duplicaría el costo sin una aserción nueva que justificarlo. La
  // prueba de servicio dedicada
  // (`test_cada_ejecucion_usa_una_copia_propia_y_no_deja_temporales`) ya
  // confirma que cada ejecución produce un `operation_id` distinto.
  test('11. repetir el ensayo aislado dispara un ensayo nuevo (no un resultado en caché)', async () => {
    const idAntes = await page.getByTestId('ensayo-operation-id').getAttribute('title')
    const boton = page.getByRole('button', { name: 'Ejecutar ensayo aislado' })
    await boton.click()
    await expect(page.getByRole('button', { name: 'Ejecutando ensayo…' })).toBeVisible({ timeout: 5_000 })
    // El resultado ANTERIOR sigue en pantalla mientras el nuevo esta en
    // curso (no se limpia de golpe) -- lo que prueba que es un ensayo nuevo,
    // no una relectura, es que el id no cambio TODAVIA (la mutacion previa
    // sigue siendo la que se ve) y el boton SI paso a pendiente.
    expect(await page.getByTestId('ensayo-operation-id').getAttribute('title')).toBe(idAntes)
  })

  // 12. La selección manual (Fase 1/2) sigue siendo una vía independiente.
  //
  // Las casillas viven en "Comparación antes / después" (`cambios-titulo`),
  // pero el botón que reaccionan a ellas vive en la sección "Auditoría
  // final" (`auditoria-titulo`), más abajo -- son dos `<section>` distintas.
  test('12. la selección manual campo a campo exige al menos una celda marcada', async () => {
    const seccionComparacion = page.getByRole('region', { name: /Comparación antes.*después/ })
    const botonGenerar = page.getByRole('region', { name: 'Auditoría final' }).getByRole('button', {
      name: /Generar auditoría previa/,
    })
    await expect(botonGenerar).toBeDisabled()
    // `:visible` es obligatorio: `ComparacionTabla` renderiza DOS maquetas --
    // una tabla `hidden md:block` y unas tarjetas `md:hidden`-- asi que en
    // 390 px la primera casilla del DOM pertenece a la tabla oculta y
    // `.check()` se queda esperando para siempre a un elemento invisible.
    // Defecto de la prueba, no del producto: las dos maquetas tienen casilla.
    const primeraCasilla = seccionComparacion.locator('input[type="checkbox"]:visible').first()
    if ((await primeraCasilla.count()) > 0) {
      await primeraCasilla.check()
      await expect(botonGenerar).toBeEnabled()
    }
  })
})

async function obtenerAnalisisId(page: Page): Promise<string> {
  // El id no vive en la URL (SPA de una sola ruta): se lee del href del
  // enlace de exportación en vez de pedirlo de nuevo (el análisis está
  // limitado a 6/min).
  const href = await page.getByRole('link', { name: /Exportar auditoría/ }).getAttribute('href')
  const match = href?.match(/\/actualizar-data\/([^/]+)\/exportar/)
  if (!match) throw new Error(`No se pudo leer analisis_id del enlace de exportación: '${href}'`)
  return match[1]
}
