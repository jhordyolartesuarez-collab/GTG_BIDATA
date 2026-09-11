import type { Page } from '@playwright/test'
import { expect, request as playwrightRequest } from '@playwright/test'
import { E2E_USERNAME, E2E_PASSWORD } from './test-credentials'
import { aprobarDispositivosPendientes } from './limpiar-usuario-e2e'

const BACKEND_URL = 'http://127.0.0.1:8000'

export async function login(page: Page) {
  await page.goto('/login')
  await page.getByRole('textbox', { name: 'Usuario' }).fill(E2E_USERNAME)
  await page.getByRole('textbox', { name: 'Contraseña' }).fill(E2E_PASSWORD)
  await page.getByRole('button', { name: 'Ingresar' }).click()
  // Prueba que la SESIÓN quedó establecida (ProtectedRoute renderizó AppShell)
  // -- deliberadamente NO espera a que termine de cargar el dashboard (esa
  // consulta puede tardar bastante en frío, ver docs/RESPONSIVE_DESIGN.md /
  // hallazgo de rendimiento de Etapa 6); cada spec que sí necesita datos del
  // dashboard espera explícitamente por ellos con su propio timeout.
  //
  // "Cerrar sesión" (no la navegación) porque en el proyecto mobile-390 el
  // <nav> vive DENTRO del drawer cerrado -- no existe en el DOM hasta que se
  // abre el menú hamburguesa -- mientras que el botón de cerrar sesión está
  // siempre visible en el encabezado, en ambos layouts.
  // Mismo flujo de dos pasos que `loginFast`: cada contexto de navegador es un
  // DISPOSITIVO distinto, asi que su primer login crea una solicitud y el
  // backend responde 403 -- por diseno desde 2026-08-13. Se espera un momento
  // corto por la sesion; si no llega, se aprueba la solicitud recien creada y
  // se reintenta UNA vez. No se omite autenticacion: se completa el segundo
  // paso del flujo real, el mismo que hace `login_con_dispositivo_autorizado`
  // en el conftest del backend.
  try {
    await expect(page.getByRole('button', { name: 'Cerrar sesión' })).toBeVisible({ timeout: 7_000 })
    return
  } catch {
    aprobarDispositivosPendientes(E2E_USERNAME)
    await page.getByRole('button', { name: 'Ingresar' }).click()
    await expect(page.getByRole('button', { name: 'Cerrar sesión' })).toBeVisible({ timeout: 20_000 })
  }
}

// Hallazgo real (fase de estabilización de la regresión completa,
// 2026-08-06): el login del recurso "login" está limitado a 20 solicitudes
// por IP cada 60s (`backend/app/core/rate_limit.py`, deliberado -- protege
// contra fuerza bruta, nunca se debilita). Con `workers: 1` toda la suite
// corre desde la MISMA IP (127.0.0.1); antes de esta corrección, cada una de
// las ~35 pruebas hacía su propio login real por el formulario, y una
// corrida completa de la suite superaba las 20 solicitudes dentro de la
// ventana de 60s -- confirmado reproduciendo 25 POST reales a
// `/api/auth/login` seguidos: las primeras 20 respondieron 401/200 según
// credenciales, la 21ª en adelante respondió `429 LIMITE_DE_TASA_EXCEDIDO`
// antes de siquiera validar las credenciales. Eso, no "la carga" en
// abstracto, es lo que hacía fallar `login()` (el botón "Cerrar sesión"
// nunca aparecía) en `auth.spec.ts`/`edit-audit-dryrun.spec.ts` dentro de la
// suite completa, mientras cada archivo pasaba aislado.
//
// `loginFast` autentica UNA sola vez por proceso de worker (caché a nivel de
// módulo) mediante una petición HTTP real fuera del navegador, y reutiliza
// esa cookie de sesión real inyectándola en cada `page.context()` -- sigue
// siendo la MISMA cookie que emite el backend real (nunca se inventa ni se
// omite autenticación), solo se evita repetir la solicitud POST. Los specs
// cuyo propósito es probar el formulario de login real (`auth.spec.ts`)
// siguen usando `login()` sin cambios.
async function fetchSharedAuthCookies() {
  const apiContext = await playwrightRequest.newContext({ baseURL: BACKEND_URL })
  try {
    const credenciales = { username: E2E_USERNAME, password: E2E_PASSWORD }
    // Login REAL de dos pasos: el primer intento desde un dispositivo
    // desconocido crea la solicitud de autorización y responde 403
    // DISPOSITIVO_NO_AUTORIZADO -- por diseño desde 2026-08-13. Se aprueba esa
    // solicitud en la base auxiliar local y se repite el login, igual que hace
    // `login_con_dispositivo_autorizado` en el conftest del backend. No se
    // omite ni se simula autenticación: se completa el segundo paso del flujo.
    let response = await apiContext.post('/api/auth/login', { data: credenciales })
    if (!response.ok()) {
      aprobarDispositivosPendientes(E2E_USERNAME)
      response = await apiContext.post('/api/auth/login', { data: credenciales })
    }
    if (!response.ok()) {
      throw new Error(
        `loginFast: no se pudo obtener la sesión compartida de E2E (HTTP ${response.status()}): ${await response.text()}`,
      )
    }
    const state = await apiContext.storageState()
    return state.cookies
  } finally {
    await apiContext.dispose()
  }
}

let sharedAuthCookiesPromise: ReturnType<typeof fetchSharedAuthCookies> | null = null

function getSharedAuthCookies() {
  if (!sharedAuthCookiesPromise) sharedAuthCookiesPromise = fetchSharedAuthCookies()
  return sharedAuthCookiesPromise
}

/** Igual que `login()` para el resto de la suite: llega a una sesión
 * autenticada real, pero sin repetir el POST de login por cada prueba (ver
 * nota arriba) -- evita el límite de tasa compartido del recurso "login"
 * bajo la carga de la suite completa. No usar en pruebas cuyo objetivo
 * explícito sea comprobar el formulario de login (`auth.spec.ts`). */
export async function loginFast(page: Page) {
  const cookies = await getSharedAuthCookies()
  await page.context().addCookies(cookies)
  await page.goto('/')
  try {
    await expect(page.getByRole('button', { name: 'Cerrar sesión' })).toBeVisible({ timeout: 5_000 })
    return
  } catch {
    // Hallazgo real (fase de estabilización de la regresión completa,
    // 2026-08-06): `product-routing.spec.ts` corre en modo serie e incluye
    // una prueba que hace un LOGOUT real por la UI -- eso invalida la sesión
    // en el backend (borra la fila de `sessions`), pero la caché de cookies
    // de este módulo (una sola por proceso de worker) sigue guardando esa
    // cookie ya muerta. Cualquier `loginFast` posterior en el MISMO worker
    // inyecta una cookie inválida, `page.goto('/')` redirige a /login, y
    // "Cerrar sesión" nunca aparece -- confirmado reproduciendo el fallo
    // exacto (timeout de 20s esperando el botón) en la suite completa,
    // siempre inmediatamente después de esa prueba con logout real. Esto NO
    // es un reintento para ocultar inestabilidad -- es el único caso real y
    // conocido en el que la caché deja de ser válida por diseño de la propia
    // aplicación (logout real invalida la sesión del lado del servidor); se
    // descarta la caché y se autentica de nuevo una sola vez.
    sharedAuthCookiesPromise = null
    const freshCookies = await getSharedAuthCookies()
    await page.context().addCookies(freshCookies)
    await page.goto('/')
    await expect(page.getByRole('button', { name: 'Cerrar sesión' })).toBeVisible({ timeout: 20_000 })
  }
}

/** Navega usando el <nav aria-label="Navegación principal"> real -- nunca por
 * URL -- funciona igual en escritorio (sidebar siempre visible, `md:flex`) y
 * en móvil (el mismo <nav> vive dentro del drawer, oculto con `display:none`
 * hasta que se abre el menú hamburguesa; AppShell.tsx nunca tiene ambos
 * accesibles a la vez, así que `getByRole` nunca es ambiguo aquí).
 *
 * Hallazgo real (fase de estabilización de Playwright, 2026-08-06): el
 * `beforeEach` original de `search.spec.ts` hacía clic directo en el enlace
 * del `<nav>` sin abrir el drawer primero -- en mobile-390 ese enlace no
 * existe en el árbol de accesibilidad todavía (0 elementos, no ambiguo),
 * así que el `.click()` agotaba el timeout de 30s. Confirmado reproduciendo
 * el fallo aislado 3/3 veces antes de esta corrección; el flujo real de la
 * aplicación (abrir el menú hamburguesa primero) siempre funcionó bien --
 * el defecto era exclusivamente del test. */
export async function navigateViaMenu(page: Page, linkName: string) {
  const nav = page.getByRole('navigation', { name: 'Navegación principal' })
  if (!(await nav.isVisible())) {
    // El <nav> no es accesible todavía -- estamos en el layout móvil con el
    // drawer cerrado. Lo abrimos explícitamente y esperamos su diálogo.
    await page.getByRole('button', { name: 'Abrir menú de navegación' }).click()
    await expect(page.getByRole('dialog', { name: 'Menú de navegación' })).toBeVisible()
  }
  const link = nav.getByRole('link', { name: linkName })
  // T8 (conexión de pantallas): los destinos de administración viven
  // plegados dentro de "Avanzado" salvo que la ruta actual ya sea de ese
  // grupo -- si el link no es visible todavía, abrir el grupo primero.
  if (!(await link.isVisible())) {
    await nav.getByRole('button', { name: 'Avanzado' }).click()
  }
  await link.click()
}
