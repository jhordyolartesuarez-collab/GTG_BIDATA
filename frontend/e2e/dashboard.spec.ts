import { test, expect, type Page } from '@playwright/test'
import { loginFast as login } from './helpers'

/** Censo real de BD_PRODUCTOS, LEÍDO del backend en vez de congelado como
 * literal.
 *
 * Hasta el 2026-08-25 esta prueba exigía `7571`, la cifra de la auditoría de
 * la Etapa 1. Cada alta real por el modo ADD incrementa ese número -- hoy son
 * 7.622 --, así que la prueba fallaba por un cambio de datos legítimo, no por
 * una regresión. Es el mismo problema que el backend ya resolvió con la
 * fixture `total_productos` de su `conftest.py`, y se resuelve igual.
 *
 * Lo que esta prueba debe garantizar es que el dashboard RENDERIZA el total
 * que el backend calcula; comparar contra la API detecta cualquier fallo de
 * render o de formato, que es el defecto que un E2E puede ver y una prueba de
 * backend no. */
async function totalDeProductos(page: Page): Promise<number> {
  // `page.request` comparte las cookies de la pagina, asi que va autenticado.
  // Un contexto nuevo no las lleva y el backend responde 401.
  const r = await page.request.get('http://127.0.0.1:8000/api/dashboard/summary')
  if (!r.ok()) throw new Error(`no se pudo leer el censo real (HTTP ${r.status()})`)
  return (await r.json()).data.total_productos as number
}

test('el dashboard carga los indicadores reales de BD_PRODUCTOS', async ({ page }) => {
  await login(page)
  const total = await totalDeProductos(page)
  await expect(page.getByText('Total de productos')).toBeVisible()
  await expect(page.getByText(String(total), { exact: true }).first()).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText('Por marca')).toBeVisible()
  await expect(page.getByText('Por línea de negocio')).toBeVisible()
})

test('un indicador del dashboard navega al listado filtrado', async ({ page }) => {
  await login(page)
  // El dashboard recalcula sobre 7.622 productos + 18.280 filas de ZK; en frio
  // tarda varios segundos y sus indicadores no existen hasta que termina. Se
  // espera explicitamente por el contenido antes de pulsar uno de ellos.
  await expect(page.getByText('Total de productos')).toBeVisible({ timeout: 30_000 })
  await page.getByRole('link', { name: /Errores Campo\/Valor/ }).click()
  await expect(page).toHaveURL(/con_errores=true/)
  await expect(page.getByRole('heading', { name: 'Lista de productos' })).toBeVisible()
})
