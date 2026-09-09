import { test, expect, type Page } from '@playwright/test'
import { loginFast as login } from './helpers'

/**
 * Migración global CJ/CK/CL (fase 2026-08-24).
 *
 * Las respuestas del backend se interceptan con `page.route()` a propósito.
 * Ejecutar la auditoría real aquí leería el XLSM PRODUCTIVO (~9 s) y generar
 * la copia escribiría un archivo de 3,6 MB en cada corrida y en cada uno de los
 * dos viewports -- el encargo prohíbe usar el libro productivo como destino de
 * una prueba. Lo que estos specs verifican es la INTERFAZ: qué se muestra, qué
 * botones existen y, sobre todo, cuál NO existe. El pipeline real lo cubren
 * `test_global_migration_service.py` (31) y `test_global_migration_api.py` (12).
 */

const OP = 'a1b2c3d4e5f60718293a4b5c6d7e8f90'
const RUTA = '/administracion/migracion-columnas-calculadas'

function envelope(data: unknown) {
  return {
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      success: true, data, errors: [], warnings: [], metadata: {}, request_id: 'e2e',
    }),
  }
}

const resumen = {
  total_productos: 7622,
  rango_migrado: 'CJ2:CL7623',
  columnas: { avance: 'CJ', vigente: 'CK', ftweb: 'CL', norden: 'CI' },
  tabla: { nombre: 'data', ref: 'A1:CL7623' },
  hojas: ['BD_PRODUCTOS'],
  columnas_totales: 90,
  filas_que_cambiaran: 7559,
  filas_ya_migradas: 63,
  filas_bloqueadas: 0,
  modelos_no_encontrados_en_zk: 0,
  modelos_ambiguos_en_zk: 0,
  inventario_formulas_antes: {
    formulas_por_columna: { CJ: 7498, CK: 7559, CL: 7498 },
    formulas_totales: 22555,
    grupos_compartidos: 262,
    grupos_sin_maestra: [],
  },
  naturaleza_diferencias: {
    avance: { MEJORA_REDACCION: 2785, MEJORA_REGLA_MAS_ESTRICTA: 15 },
    vigente: { DATO_DESACTUALIZADO_VS_FUENTE: 3 },
    ftweb: { CONSECUENCIA_DEL_NUEVO_AVANCE: 15 },
  },
  version_reglas: '2026-08-24.cjckcl.v1',
}

const estadoAuditado = {
  operation_id: OP,
  estado: 'PLAN_CREATED',
  modo: 'GLOBAL_CALCULATED_COLUMNS_MIGRATION',
  usuario: 'JOLARTE',
  inicio: '2026-08-24T18:00:00',
  fin: null,
  archivo_origen: 'Información de datos técnicos.xlsm',
  archivo_candidato: null,
  hash_origen_corto: '17720BECB3CC…',
  hash_zk_corto: '3AECCC5C5B8F…',
  hash_candidato_corto: null,
  produccion_modificada: false,
  commit_productivo_disponible: false,
  listo_para_validacion_manual: false,
  resumen,
  verificacion: { passed: null, fallos: [], advertencias: [], comparacion_celdas: {}, comparacion_componentes: {} },
  eventos: [
    { timestamp: '2026-08-24T18:00:00', estado: 'AUDIT_STARTED', detalle: null },
    { timestamp: '2026-08-24T18:00:09', estado: 'AUDIT_COMPLETED', detalle: null },
    { timestamp: '2026-08-24T18:00:09', estado: 'PLAN_CREATED', detalle: null },
  ],
  bloqueos: [],
  reportes: ['audit_summary.json'],
}

const estadoListo = {
  ...estadoAuditado,
  estado: 'READY_FOR_MANUAL_VALIDATION',
  fin: '2026-08-24T18:01:00',
  listo_para_validacion_manual: true,
  archivo_candidato: 'GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_20260824_180100.xlsm',
  hash_candidato_corto: 'CE92488527EA…',
  verificacion: {
    passed: true,
    fallos: [],
    advertencias: [],
    comparacion_celdas: {
      celdas_distintas_en_rango_migrado: 22861,
      filas_afectadas: 7621,
      total_celdas_distintas_fuera_del_rango: 0,
    },
    comparacion_componentes: { identicas: 20, modificadas: ['xl/worksheets/sheet1.xml'] },
  },
  eventos: [
    ...estadoAuditado.eventos,
    { timestamp: '2026-08-24T18:00:40', estado: 'TEMP_CREATED', detalle: null },
    { timestamp: '2026-08-24T18:00:41', estado: 'VALUES_WRITTEN', detalle: null },
    { timestamp: '2026-08-24T18:01:00', estado: 'TEMP_VERIFIED', detalle: null },
    { timestamp: '2026-08-24T18:01:00', estado: 'READY_FOR_MANUAL_VALIDATION', detalle: null },
  ],
}

function celda(tipo: string, clase: string, naturaleza: string, actual: string | null, propuesto: string | null) {
  return { tipo, clase, naturaleza, actual, propuesto }
}

const FILAS = {
  cambiaran: [
    {
      fila: 1238, modelo: 'BS-SF115', sku: '24928', n_orden: '1237', l_negocio: 'MAQUINARIA',
      clasificacion: 'WILL_CHANGE', zk: 'VIGENTE',
      celdas: {
        CJ: celda('FORMULA_COMPARTIDA_SEGUIDORA', 'FORMULA_DIFFERS_FROM_PROPOSED',
                   'MEJORA_REGLA_MAS_ESTRICTA', '', 'Campo6 contiene "30-300A", pero Valor6 está vacío.'),
        CK: celda('FORMULA_COMPLETA', 'FORMULA_MATCHES_PROPOSED', 'SIN_DIFERENCIA', 'VIGENTE', 'VIGENTE'),
        CL: celda('FORMULA_COMPARTIDA_SEGUIDORA', 'FORMULA_DIFFERS_FROM_PROPOSED',
                   'CONSECUENCIA_DEL_NUEVO_AVANCE', 'SI', 'NO'),
      },
      errores: [], advertencias: [],
    },
    {
      fila: 7237, modelo: 'TY817', sku: '30012', n_orden: '7244', l_negocio: 'AUTOPARTES',
      clasificacion: 'WILL_CHANGE', zk: 'VIGENTE',
      celdas: {
        CJ: celda('FORMULA_COMPARTIDA_SEGUIDORA', 'FORMULA_MATCHES_PROPOSED', 'SIN_DIFERENCIA', '', ''),
        CK: celda('FORMULA_COMPLETA', 'FORMULA_DIFFERS_FROM_PROPOSED',
                   'DATO_DESACTUALIZADO_VS_FUENTE', 'DESCONTINUADO', 'VIGENTE'),
        CL: celda('FORMULA_COMPARTIDA_SEGUIDORA', 'FORMULA_MATCHES_PROPOSED', 'SIN_DIFERENCIA', 'SI', 'SI'),
      },
      errores: [], advertencias: [],
    },
  ],
  bloqueados: [
    {
      fila: 5000, modelo: 'SIN-ZK-1', sku: '99999', n_orden: '5000', l_negocio: 'MAQUINARIA',
      clasificacion: 'BLOCKED_BY_ZK', zk: 'NO_ENCONTRADO',
      celdas: {
        CJ: celda('FORMULA_COMPARTIDA_SEGUIDORA', 'FORMULA_MATCHES_PROPOSED', 'SIN_DIFERENCIA', '', ''),
        CK: celda('FORMULA_COMPLETA', 'UNDETERMINED', 'INDETERMINADA', 'VIGENTE', null),
        CL: celda('FORMULA_COMPARTIDA_SEGUIDORA', 'FORMULA_MATCHES_PROPOSED', 'SIN_DIFERENCIA', 'SI', 'SI'),
      },
      errores: ['VIGENTE no determinable desde ZK (estado: NO_ENCONTRADO).'],
      advertencias: [],
    },
  ],
}

async function interceptar(page: Page, { listo = false }: { listo?: boolean } = {}) {
  await page.route('**/api/admin/global-migration', (route) =>
    route.fulfill(envelope({
      operaciones: [], bloqueos: [], commit_productivo_disponible: false,
      version_reglas: '2026-08-24.cjckcl.v1', version_codigo: 'ABCDEF012345',
    })),
  )
  await page.route('**/api/admin/global-migration/audit', (route) => route.fulfill(envelope(estadoAuditado)))
  await page.route(`**/api/admin/global-migration/${OP}/candidate`, (route) =>
    route.fulfill(envelope(estadoListo)),
  )
  await page.route(`**/api/admin/global-migration/${OP}/rows*`, (route) => {
    const filtro = new URL(route.request().url()).searchParams.get('filtro') ?? 'todos'
    const filas = filtro === 'bloqueados' ? FILAS.bloqueados : FILAS.cambiaran
    return route.fulfill(envelope({
      operation_id: OP, filtro, total: filas.length, pagina: 1, por_pagina: 25, filas,
    }))
  })
  await page.route(`**/api/admin/global-migration/${OP}`, (route) =>
    route.fulfill(envelope(listo ? estadoListo : estadoAuditado)),
  )
}

test.describe('Migración global CJ/CK/CL', () => {
  test.beforeEach(async ({ page }) => {
    await login(page)
    await interceptar(page)
  })

  test('la pantalla declara desde el inicio que producción no se toca', async ({ page }) => {
    await page.goto(RUTA)
    await expect(page.getByRole('heading', { name: /migración de columnas calculadas/i })).toBeVisible()
    await expect(page.getByText(/nunca modifica el archivo productivo/i)).toBeVisible()
    await expect(page.getByRole('button', { name: /generar copia para validar/i })).toBeDisabled()
  })

  test('la auditoría muestra el resumen global y el rango real', async ({ page }) => {
    await page.goto(RUTA)
    await page.getByRole('button', { name: /ejecutar auditoría/i }).click()

    await expect(page.getByRole('status')).toContainText(/plan listo, sin bloqueantes/i)
    await expect(page.getByRole('status')).toContainText(/producción no ha sido modificada/i)
    await expect(page.getByText('7622')).toBeVisible()
    await expect(page.getByText('CJ2:CL7623')).toBeVisible()
    await expect(page.getByText('22555')).toBeVisible()
    await expect(page.getByText(/CJ: 7498 · CK: 7559 · CL: 7498/)).toBeVisible()
  })

  test('las diferencias se explican por su naturaleza, no como errores', async ({ page }) => {
    await page.goto(RUTA)
    await page.getByRole('button', { name: /ejecutar auditoría/i }).click()

    await expect(page.getByText(/misma sustancia, redacción normalizada/i)).toBeVisible()
    await expect(page.getByText(/la regla mejorada detecta un pendiente que la fórmula no veía/i)).toBeVisible()
    await expect(page.getByText(/el valor guardado quedó atrás respecto de la fuente/i)).toBeVisible()
    await expect(page.getByText(/cambia porque cambió el AVANCE/i)).toBeVisible()
  })

  test('se puede ver el actual y el propuesto de CJ, CK y CL de un producto', async ({ page }) => {
    await page.goto(RUTA)
    await page.getByRole('button', { name: /ejecutar auditoría/i }).click()

    const tarjeta = page.locator('div').filter({ hasText: /^BS-SF115$/ }).first()
    await expect(tarjeta).toBeVisible()
    await page.getByRole('button', { name: /ver detalle/i }).first().click()

    await expect(page.getByText(/Campo6 contiene "30-300A"/)).toBeVisible()
    await expect(page.getByText(/\(vacío — sin pendientes\)/).first()).toBeVisible()
    await expect(page.getByText('NO', { exact: true }).first()).toBeVisible()
  })

  test('el filtro de bloqueados muestra el motivo y no inventa un valor', async ({ page }) => {
    await page.goto(RUTA)
    await page.getByRole('button', { name: /ejecutar auditoría/i }).click()
    await page.getByRole('button', { name: 'Bloqueados' }).click()

    await expect(page.getByText('SIN-ZK-1')).toBeVisible()
    await expect(page.getByText(/bloqueada por zk/i)).toBeVisible()
    await page.getByRole('button', { name: /ver detalle/i }).first().click()
    await expect(page.getByText(/no determinable/i).first()).toBeVisible()
    await expect(page.getByText(/VIGENTE no determinable desde ZK/i)).toBeVisible()
  })

  test('la copia generada queda en READY_FOR_MANUAL_VALIDATION con sus instrucciones', async ({ page }) => {
    await page.goto(RUTA)
    await page.getByRole('button', { name: /ejecutar auditoría/i }).click()
    await page.getByRole('button', { name: /generar copia para validar/i }).click()

    await expect(page.getByRole('status')).toContainText(/copia lista para validación manual/i)
    await expect(page.getByRole('status')).toContainText(/producción no ha sido modificada/i)
    await expect(page.getByText('GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_20260824_180100.xlsm').first()).toBeVisible()
    await expect(page.getByText(/verificación automática superada/i)).toBeVisible()
    await expect(page.getByText(/0 — ninguna/)).toBeVisible()
    await expect(page.getByText(/no empieza con «=»/i)).toBeVisible()
    await expect(page.getByText(/cierra sin guardar/i)).toBeVisible()
  })

  test('no existe ningún botón que migre producción', async ({ page }) => {
    await page.goto(RUTA)
    await page.getByRole('button', { name: /ejecutar auditoría/i }).click()
    await page.getByRole('button', { name: /generar copia para validar/i }).click()
    await expect(page.getByRole('status')).toContainText(/copia lista/i)

    for (const prohibido of [/migrar producción/i, /reemplazar/i, /aplicar en producción/i,
                              /confirmar migración/i, /commit/i, /forzar/i]) {
      await expect(page.getByRole('button', { name: prohibido })).toHaveCount(0)
    }
  })

  test('no muestra rutas del servidor ni hashes completos', async ({ page }) => {
    await page.goto(RUTA)
    await page.getByRole('button', { name: /ejecutar auditoría/i }).click()
    await expect(page.getByRole('status')).toBeVisible()

    const texto = (await page.locator('body').innerText()) ?? ''
    expect(texto).not.toMatch(/\\\\192\.168/)
    expect(texto).not.toMatch(/[A-F0-9]{64}/)
    expect(texto).toContain('Información de datos técnicos.xlsm')
  })
})

test.describe('Migración global en móvil', () => {
  test.skip(({ viewport }) => (viewport?.width ?? 0) > 500, 'solo el viewport de 390 px')

  test('a 390 px la página no desborda y el detalle es navegable', async ({ page }) => {
    await login(page)
    await interceptar(page)
    await page.goto(RUTA)
    await page.getByRole('button', { name: /ejecutar auditoría/i }).click()
    await expect(page.getByRole('status')).toBeVisible()

    const desborde = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    )
    expect(desborde).toBeLessThanOrEqual(1)

    // Contadores y filtros siguen alcanzables; no hay tabla de 90 columnas.
    await expect(page.getByText('7622')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Cambiarán' })).toBeVisible()
    await expect(page.locator('table')).toHaveCount(0)

    const verDetalle = page.getByRole('button', { name: /ver detalle/i }).first()
    const caja = await verDetalle.boundingBox()
    expect(caja?.height ?? 0).toBeGreaterThanOrEqual(40) // objetivo táctil mínimo
    await verDetalle.click()
    await expect(page.getByText(/Campo6 contiene "30-300A"/)).toBeVisible()
  })
})
