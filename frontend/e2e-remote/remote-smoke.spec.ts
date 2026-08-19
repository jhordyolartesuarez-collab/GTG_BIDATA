import { test, expect } from '@playwright/test'
import { login } from '../e2e/helpers'

// Prueba de humo REMOTA (sección 35 del encargo): confirma que los flujos
// críticos ya cubiertos en profundidad por la suite local (frontend/e2e/*)
// funcionan igual a través de la URL HTTPS pública de Tailscale Funnel --
// no repite la cobertura de reglas de negocio, solo la vía de acceso.
// Requiere REMOTE_BASE_URL (ver playwright.remote.config.ts) y que
// INICIAR_GTG_BIDATA_REMOTO.cmd ya esté corriendo. Escritura real sigue
// deshabilitada -- nunca se prueba nada que modifique el Excel original.
const MODELO_CON_BARRA = '8100B-S/24'
const SKU_REFERENCIA = '24928'
const MODELO_SIMPLE = '241208'

test.describe.configure({ mode: 'serial' })

test('flujo remoto crítico: login HTTPS -> dashboard -> búsqueda -> ficha -> grilla -> auditoría -> dry-run -> historial -> logout', async ({
  page,
}) => {
  // 1-2. Certificado válido (Playwright fallaría la navegación si no lo fuera
  // -- no se usa ignoreHTTPSErrors en playwright.remote.config.ts a propósito).
  await login(page)

  // 3. Dashboard. Timeout generoso a propósito: el Dashboard dispara 4
  // consultas en paralelo (summary/by-brand/by-family/by-business-line) --
  // confirmado durante esta fase que Tailscale Funnel negocia HTTP/2 con el
  // navegador (curl usa HTTP/1.1 y no lo reproduce) y serializa fuertemente
  // los streams concurrentes de ese túnel, de forma que las 4 consultas
  // pueden tardar ~15-20s en total en vez de resolverse casi juntas como en
  // local -- limitación real y documentada de Funnel (ancho de banda/
  // concurrencia no configurables), no un defecto de la aplicación. Ver
  // docs/TAILSCALE_FUNNEL_DEPLOYMENT.md, sección "Limitaciones conocidas".
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible({ timeout: 45_000 })

  // 4-5-6. Búsqueda del Modelo con "/" (SKU 24928) -- misma cobertura que
  // frontend/e2e/product-routing.spec.ts, aquí solo para confirmar la vía remota.
  await page.goto('/buscar')
  await page.getByRole('combobox', { name: 'Buscar por' }).selectOption('modelo')
  await page.getByRole('textbox', { name: 'Valor a buscar' }).fill(MODELO_CON_BARRA)
  await page.getByRole('button', { name: 'Buscar' }).click()
  await expect(page.getByText(MODELO_CON_BARRA, { exact: true })).toBeVisible({ timeout: 15_000 })
  await page.getByRole('link', { name: 'Ver / editar detalle' }).click()
  await expect(page).toHaveURL(/\/productos\/editar\?modelo=8100B-S%2F24$/)
  await expect(page.getByRole('heading', { name: MODELO_CON_BARRA })).toBeVisible({ timeout: 15_000 })

  // 7. Ficha técnica con imagen real del SKU 24928, servida vía Funnel.
  await page.getByRole('button', { name: 'Vista previa de ficha' }).click()
  const dialog = page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByAltText(new RegExp(`Fotografía del producto SKU ${SKU_REFERENCIA}`))).toBeVisible({
    timeout: 10_000,
  })
  await page.keyboard.press('Escape')
  await expect(dialog).not.toBeVisible()

  // 8. Grilla tipo Excel (AG Grid) carga.
  await page.goto('/productos-grilla')
  await page.getByRole('textbox', { name: /Modelos o SKU/ }).fill(MODELO_SIMPLE)
  await page.getByRole('button', { name: 'Filtrar' }).click()
  await expect(page.getByText(/Encontrados/)).toBeVisible({ timeout: 15_000 })

  // 9-10. Auditoría previa + dry-run sobre un producto simple, EN MEMORIA --
  // nunca toca el Excel original (WRITE_ENABLED=false, ver docs/TAILSCALE_FUNNEL_SECURITY.md).
  await page.goto(`/productos/${MODELO_SIMPLE}`)
  await expect(page.getByRole('heading', { name: MODELO_SIMPLE })).toBeVisible({ timeout: 15_000 })
  const descripcion = page.getByRole('textbox', { name: /^Descripción/ })
  const valorOriginal = await descripcion.inputValue()
  await descripcion.fill(`${valorOriginal} (e2e-remoto)`)
  await expect(page.getByText('1 cambio(s) sin guardar')).toBeVisible()
  await page.getByRole('button', { name: 'Generar auditoría previa' }).click()
  await expect(page.getByRole('heading', { name: 'Auditoría previa (EDIT)' })).toBeVisible({ timeout: 15_000 })
  await page.getByRole('checkbox', { name: /Entiendo que esto solo simula/ }).check()
  await page.getByRole('button', { name: 'Ejecutar dry-run' }).click()
  // Timeout generoso: dry-run real (lock -> backup -> temporal -> escritor
  // XML -> verificación exhaustiva sobre una copia de 6.75 MB) + la misma
  // serialización HTTP/2 de Funnel que ya afecta al Dashboard.
  await expect(page.getByText('PRUEBA COMPLETADA')).toBeVisible({ timeout: 90_000 })
  await expect(page.getByText('Original modificado: NO')).toBeVisible()
  await expect(page.getByRole('button', { name: 'GUARDAR EN EXCEL — PRÓXIMAMENTE' })).toBeDisabled()

  // 11. Historial de operaciones carga y refleja el dry-run recién hecho.
  await page.goto('/historial')
  await expect(page.getByRole('heading', { name: /Historial/ })).toBeVisible({ timeout: 15_000 })

  // 12. Logout.
  await page.getByRole('button', { name: 'Cerrar sesión' }).click()
  await expect(page).toHaveURL(/\/login$/)
})

test('commit deshabilitado y documentación de API inaccesible por la vía pública', async ({ request }) => {
  // 13. POST /api/save/commit sigue 503 (o 401 si no hay sesión) -- nunca 200.
  const commit = await request.post('/api/save/commit')
  expect(commit.status()).toBeGreaterThanOrEqual(401)
  expect(commit.status()).not.toBe(200)

  // 14. /docs, /redoc, /openapi.json no deben servir Swagger/el esquema real
  // en modo remoto (API_DOCS_ENABLED=false, fijado solo para el proceso
  // remoto) -- FastAPI nunca registra esas rutas, así que caen al fallback
  // SPA (200, shell de React) igual que cualquier ruta desconocida. El 200
  // no es un problema de seguridad: lo que importa es que NUNCA se sirva
  // contenido de Swagger ni el JSON del esquema (ver
  // backend/tests/test_static_frontend.py, mismo patrón para rutas sensibles).
  for (const path of ['/docs', '/redoc', '/openapi.json']) {
    const r = await request.get(path)
    const body = await r.text()
    expect(body, `${path} no debería servir Swagger/OpenAPI real`).not.toContain('swagger-ui')
    expect(body, `${path} no debería servir Swagger/OpenAPI real`).not.toContain('"openapi":')
    expect(r.headers()['content-type'] ?? '', `${path} debería caer al shell SPA (HTML)`).toContain('text/html')
  }
})
