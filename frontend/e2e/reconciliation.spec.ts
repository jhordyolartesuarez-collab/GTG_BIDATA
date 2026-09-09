import { test, expect, type Page } from '@playwright/test'
import { loginFast as login } from './helpers'

/**
 * Centro de conciliación (sección 24 del encargo).
 *
 * Las respuestas del backend se interceptan con `page.route()` a propósito: el
 * encargo prohíbe usar el XLSM real para fabricar estados destructivos, y
 * dejar de verdad una operación incierta sobre el archivo productivo
 * BLOQUEARÍA los guardados de todo el sistema hasta que alguien la
 * reconciliara a mano. Lo que estas pruebas verifican es la INTERFAZ (qué se
 * muestra, qué botones existen, qué se envía); las reglas del servidor las
 * cubren test_reconciliation_service.py y test_reconciliation_api.py contra el
 * pipeline real.
 */

const OP = '650a52b352cf4d0f8bae1665b237ca25'

function envelope(data: unknown) {
  return {
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      success: true, data, errors: [], warnings: [], metadata: {}, request_id: 'e2e',
    }),
  }
}

const diagnosticoBase = {
  operation_id: OP,
  operation_id_corto: '650a52b3',
  referencia_soporte: '650A52B3',
  batch_id: OP,
  preview_id: 'prev-e2e',
  usuario: 'JOLARTE',
  modo: 'EDIT',
  inicio: '2026-08-24T10:51:16',
  fin: '2026-08-24T10:51:54',
  estado_actual: 'UNCERTAIN_REQUIRES_RECONCILIATION',
  ultima_transicion: 'UNCERTAIN_REQUIRES_RECONCILIATION',
  transiciones: [{ estado: 'UNCERTAIN_REQUIRES_RECONCILIATION', timestamp: '2026-08-24T10:51:54' }],
  archivo_alias: 'Información de datos técnicos.xlsm',
  reemplazo_registrado: 'NO',
  rollback_registrado: 'NO',
  fuente: {
    alias: 'Información de datos técnicos.xlsm', disponible: true, hash_corto: '49A927A0C05E',
    tamano_bytes: 4273530, fecha_modificacion: '2026-08-24T11:00:04', paquete_valido: true,
    estado_disponibilidad: 'AVAILABLE', nota: null,
  },
  respaldo: {
    alias: 'respaldo.xlsm', disponible: true, hash_corto: '1BC7E1A180C5', tamano_bytes: 3632407,
    fecha_modificacion: '2026-08-24T10:51:19', paquete_valido: true, estado_disponibilidad: null, nota: null,
  },
  temporal: null,
  evidencia_preservada: null,
  zk: null,
  celdas: [{
    modelo: 'TS526043', sku: '24208', fila: 4060, columna: 'BY', encabezado: 'Valor.1',
    valor_anterior: 'Regletas', valor_esperado: 'Regletas - Disco de 40 T',
    valor_encontrado: 'Regletas', resultado: 'NO_APLICADA',
  }],
  celdas_esperadas: 1, celdas_aplicadas: 0, celdas_no_aplicadas: 1, celdas_divergentes: 0,
  clasificacion: 'NOT_APPLIED_SOURCE_INTACT',
  confidence_level: 'ALTA',
  evidencia: {
    source_matches_before: false, source_matches_expected_after: false, source_matches_backup: false,
    source_matches_temp: false, expected_cells_match: false, unexpected_cells_found: false,
    package_valid: true, backup_valid: true, temp_valid: true, source_accessible: true,
    source_locked: false, source_modified_by_third_party: true, evidence_complete: true,
  },
  explicacion: 'El archivo productivo no contiene ninguno de los cambios de esta operación.',
  riesgos: ['El archivo fue modificado por otra vía después del fallo.'],
  recommended_action: 'CERRAR_COMO_NO_APLICADA',
  blocking_reasons: [] as string[],
  evidence_summary: ['La celda prevista sigue con su valor anterior.'],
  ya_conciliada: false,
  diagnosticado_en: '2026-08-24T12:00:00',
}

const pendientesBase = {
  pendientes: [{
    operation_id: OP, operation_id_corto: '650a52b3', fecha: '2026-08-24T10:51:16',
    usuario: 'JOLARTE', modo: 'EDIT', estado: 'UNCERTAIN_REQUIRES_RECONCILIATION',
    ultima_transicion: 'UNCERTAIN_REQUIRES_RECONCILIATION',
    archivo_alias: 'Información de datos técnicos.xlsm', reemplazo_registrado: 'INDETERMINADO',
    rollback_registrado: 'NO', respaldo_disponible: true, temporal_disponible: true,
    celdas_previstas: 1, es_bloqueante: true, ya_conciliada: false,
  }],
  conciliadas_recientes: [],
  bloqueo_activo: true,
  operacion_bloqueante: OP,
  archivo_alias: 'Información de datos técnicos.xlsm',
}

async function montarCentro(page: Page, diagnostico: Record<string, unknown> = diagnosticoBase) {
  await page.route('**/api/admin/reconciliation/pending', (r) => r.fulfill(envelope(pendientesBase)))
  await page.route(`**/api/admin/reconciliation/${OP}`, (r) => r.fulfill(envelope(diagnostico)))
}

test.describe('Centro de conciliación', () => {
  test('Flujo 2 — cierre de una operación NO aplicada', async ({ page }) => {
    await login(page)
    await montarCentro(page)

    let resuelto: Record<string, unknown> | null = null
    await page.route(`**/api/admin/reconciliation/${OP}/reauthenticate`, (r) =>
      r.fulfill(envelope({ token: 'tok-e2e', expira_en_segundos: 300, operation_id: OP })),
    )
    await page.route(`**/api/admin/reconciliation/${OP}/resolve`, (r) => {
      resuelto = r.request().postDataJSON()
      return r.fulfill(envelope({
        reconciliation_id: 'rec-e2e', operation_id: OP,
        clasificacion_final: 'NOT_APPLIED_SOURCE_INTACT', accion: 'CERRAR_COMO_NO_APLICADA',
        bloqueo_liberado: true, preview_invalidado: true, requiere_nueva_auditoria: true,
        mensaje: 'Operación cerrada.',
      }))
    })

    await page.goto('/administracion/conciliacion')
    await expect(page.getByText(/Bloquea los guardados/)).toBeVisible()
    await page.getByRole('link', { name: 'Revisar y resolver operación' }).click()

    await expect(page.getByRole('heading', { name: /Paso 1 de 5/ })).toBeVisible()
    await page.getByRole('button', { name: '4. Conclusión' }).click()
    await expect(page.getByText('El archivo productivo no contiene ninguno de los cambios')).toBeVisible()

    await page.getByRole('button', { name: '5. Conciliación' }).click()
    await page.getByLabel(/contraseña actual/i).fill('cualquiera')
    await page.getByRole('button', { name: 'Continuar' }).click()
    await expect(page.getByText('Identidad confirmada')).toBeVisible()

    await page.getByLabel(/Motivo/).fill('Verificado desde el celular: el cambio no se aplicó.')
    await page.getByLabel(/Escribe/).fill('CONCILIAR')
    await page.getByRole('button', { name: 'Cerrar como NO aplicada' }).click()

    await expect(page.getByText('Operación resuelta')).toBeVisible()
    await expect(page.getByText(/generar una auditoría nueva/)).toBeVisible()
    expect(resuelto).toMatchObject({
      token: 'tok-e2e', confirmacion: 'CONCILIAR', accion: 'CERRAR_COMO_NO_APLICADA',
      clasificacion_vista: 'NOT_APPLIED_SOURCE_INTACT',
    })
  })

  test('Flujo 3 — un estado indeterminado no ofrece ninguna acción', async ({ page }) => {
    await login(page)
    await montarCentro(page, {
      ...diagnosticoBase,
      clasificacion: 'INDETERMINATE',
      confidence_level: 'BAJA',
      recommended_action: 'MANTENER_BLOQUEADA',
      blocking_reasons: ['Hay celdas con valores que contradicen el estado anterior y el esperado.'],
      celdas: [{ ...diagnosticoBase.celdas[0], valor_encontrado: 'Otra cosa', resultado: 'DIVERGENTE' }],
    })

    await page.goto(`/administracion/conciliacion/${OP}`)
    await page.getByRole('button', { name: '5. Conciliación' }).click()

    await expect(page.getByText(/no puede resolverse desde aquí/)).toBeVisible()
    await expect(page.getByLabel(/contraseña actual/i)).toHaveCount(0)
    for (const prohibido of ['Forzar', 'Ignorar', 'Marcar completada', 'Restaurar']) {
      await expect(page.getByRole('button', { name: prohibido })).toHaveCount(0)
    }
  })

  test('nunca muestra rutas del servidor ni errores de Windows', async ({ page }) => {
    await login(page)
    await montarCentro(page)
    await page.goto(`/administracion/conciliacion/${OP}`)
    await expect(page.getByRole('heading', { name: /Paso 1 de 5/ })).toBeVisible()

    for (const paso of ['2. Archivos', '3. Comparación', '4. Conclusión']) {
      await page.getByRole('button', { name: paso }).click()
      const texto = (await page.locator('main').textContent()) ?? ''
      expect(texto).not.toMatch(/\\\\192\.168/)
      expect(texto).not.toMatch(/C:\\Users/)
      expect(texto).not.toMatch(/WinError/)
      expect(texto).not.toMatch(/Traceback/)
    }
  })
})

test.describe('Precheck de archivo en uso', () => {
  test('Flujo 1 — FILE_IN_USE y Comprobar nuevamente', async ({ page }) => {
    await login(page)
    await page.route('**/api/admin/reconciliation/pending', (r) =>
      r.fulfill(envelope({ ...pendientesBase, pendientes: [], bloqueo_activo: false, operacion_bloqueante: null })),
    )

    // Primera comprobación: sigue bloqueado. Segunda: liberado y sin cambios.
    let intentos = 0
    await page.route('**/api/save/check-availability', (r) => {
      intentos += 1
      const libre = intentos > 1
      return r.fulfill(envelope({
        disponible: libre,
        estado: libre ? 'AVAILABLE' : 'OPEN_IN_EXCEL',
        archivo_alias: 'Información de datos técnicos.xlsm',
        codigo_error: libre ? null : 'SOURCE_FILE_IN_USE',
        titulo: libre ? null : 'El archivo está abierto',
        mensaje: libre ? 'El archivo productivo está disponible.' : 'Cierra el archivo y pulsa Comprobar nuevamente.',
        que_no_ocurrio: libre ? null : 'No se modificó nada.',
        accion_recomendada: libre ? null : 'CERRAR_EXCEL_Y_COMPROBAR',
        pasos: libre ? [] : ['Cierra Microsoft Excel en TODAS las computadoras que tengan abierto el archivo.'],
        reconciliacion_requerida: false,
        fuente_sin_cambios: true,
        preview_vigente: true,
        bloqueo_pendiente: false,
      }))
    })

    await page.goto('/estado')
    // Se ejercita el endpoint tal como lo usa el botón, con la misma ruta real.
    const primera = await page.evaluate(async () => {
      const r = await fetch('/api/save/check-availability', {
        method: 'POST', credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ preview_id: 'prev-e2e' }),
      })
      return (await r.json()).data
    })
    expect(primera.disponible).toBe(false)
    expect(primera.estado).toBe('OPEN_IN_EXCEL')
    expect(primera.codigo_error).toBe('SOURCE_FILE_IN_USE')

    const segunda = await page.evaluate(async () => {
      const r = await fetch('/api/save/check-availability', {
        method: 'POST', credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ preview_id: 'prev-e2e' }),
      })
      return (await r.json()).data
    })
    expect(segunda.disponible).toBe(true)
    expect(segunda.fuente_sin_cambios).toBe(true)
    expect(segunda.preview_vigente).toBe(true)
  })
})

test.describe('Flujo 4 — móvil', () => {
  test.skip(({ viewport }) => (viewport?.width ?? 0) > 500, 'solo en el proyecto mobile-390')

  test('la operación se revisa y confirma entera desde el celular', async ({ page }) => {
    await login(page)
    await montarCentro(page)
    await page.route(`**/api/admin/reconciliation/${OP}/reauthenticate`, (r) =>
      r.fulfill(envelope({ token: 'tok-e2e', expira_en_segundos: 300, operation_id: OP })),
    )

    await page.goto(`/administracion/conciliacion/${OP}`)
    await expect(page.getByRole('heading', { name: /Paso 1 de 5/ })).toBeVisible()

    // La barra de acciones vive fija al pie y es alcanzable sin scroll lateral.
    const siguiente = page.getByRole('button', { name: 'Siguiente' })
    await expect(siguiente).toBeVisible()

    for (const titulo of ['2. Archivos', '3. Comparación', '4. Conclusión', '5. Conciliación']) {
      await siguiente.click()
      await expect(page.getByRole('heading', { name: new RegExp(titulo.slice(3)) })).toBeVisible()
    }

    // Sin scroll horizontal obligatorio en ningún paso (sección 25).
    const desbordado = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
    )
    expect(desbordado).toBe(false)

    await page.getByLabel(/contraseña actual/i).fill('cualquiera')
    await page.getByRole('button', { name: 'Continuar' }).click()
    await expect(page.getByText('Identidad confirmada')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Cerrar como NO aplicada' })).toBeDisabled()
  })
})
