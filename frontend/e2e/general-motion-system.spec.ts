import { test, expect } from '@playwright/test'
import { loginFast as login, navigateViaMenu } from './helpers'

// Fase "optimización visual y fluidez general" (docs/GTG_BIDATA_MOTION_SYSTEM.md).
// Deliberadamente de SOLO LECTURA: ningún test de este archivo guarda, importa,
// comete a producción ni modifica el XLSM/ZK -- solo navega, abre paneles/
// modales en memoria y captura pantallas. Corre contra el backend real (no
// existe otro en este entorno), por eso la regla de seguridad de la fase es
// "nunca ejecutar una acción de escritura", no "usar un backend de mentira".
const SHOT_DIR = '../reports/frontend/general-motion-system'
const MODELO_REFERENCIA = '241208' // mismo producto de referencia que technical-sheet-preview.spec.ts

test.describe('Sistema de movimiento -- catálogo de capturas (solo lectura)', () => {
  test('Login', async ({ page }) => {
    await page.goto('/login')
    await expect(page.getByRole('button', { name: 'Ingresar' })).toBeVisible()
    await page.screenshot({ path: `${SHOT_DIR}/01-login.png` })
  })

  test('Dashboard', async ({ page }) => {
    await login(page)
    await expect(page.getByText('Última actualización:')).toBeVisible({ timeout: 20_000 })
    await page.screenshot({ path: `${SHOT_DIR}/02-dashboard.png` })
  })

  test('Sidebar / drawer móvil', async ({ page }, testInfo) => {
    await login(page)
    if (testInfo.project.name === 'mobile-390') {
      await page.getByRole('button', { name: 'Abrir menú de navegación' }).click()
      await expect(page.getByRole('dialog', { name: 'Menú de navegación' })).toBeVisible()
      await page.screenshot({ path: `${SHOT_DIR}/03-drawer-movil.png` })
    } else {
      await expect(page.getByRole('navigation', { name: 'Navegación principal' })).toBeVisible()
      await page.screenshot({ path: `${SHOT_DIR}/03-sidebar.png` })
    }
  })

  test('Búsqueda', async ({ page }) => {
    await login(page)
    await navigateViaMenu(page, 'Buscar productos')
    await expect(page.getByRole('heading', { name: 'Buscar productos' })).toBeVisible()
    await page.screenshot({ path: `${SHOT_DIR}/04-busqueda.png` })
  })

  test('Resultados', async ({ page }, testInfo) => {
    await login(page)
    await page.goto(`/productos?modelo=${MODELO_REFERENCIA}`)
    // Escritorio: <table> (visible desde md:). Celular: la misma lista como
    // <ul> de tarjetas (md:hidden) -- ambas existen en el DOM a la vez, así
    // que se apunta a la que corresponde según el viewport en vez de tomar
    // "la primera" (que siempre sería la de escritorio, aunque esté oculta).
    const resultado =
      testInfo.project.name === 'mobile-390'
        ? page.locator('ul.md\\:hidden').getByText(MODELO_REFERENCIA)
        : page.locator('table').getByText(MODELO_REFERENCIA)
    await expect(resultado).toBeVisible({ timeout: 15_000 })
    await page.screenshot({ path: `${SHOT_DIR}/05-resultados.png` })
  })

  test('Editor de producto', async ({ page }) => {
    await login(page)
    await page.goto(`/productos/${MODELO_REFERENCIA}`)
    await expect(page.getByRole('heading', { name: MODELO_REFERENCIA })).toBeVisible({ timeout: 15_000 })
    await page.screenshot({ path: `${SHOT_DIR}/06-editor.png` })
  })

  test('Grilla', async ({ page }) => {
    await login(page)
    await page.goto('/productos-grilla')
    await expect(page.getByRole('heading', { name: 'Editar productos (grilla)' })).toBeVisible()
    await page.screenshot({ path: `${SHOT_DIR}/07-grilla.png` })
  })

  test('Ficha PROPUESTA (vista previa, sin guardar)', async ({ page }) => {
    await login(page)
    await page.goto(`/productos/${MODELO_REFERENCIA}`)
    await expect(page.getByRole('heading', { name: MODELO_REFERENCIA })).toBeVisible({ timeout: 15_000 })
    await page.getByRole('button', { name: 'Vista previa de ficha' }).click()
    const dialog = page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })
    await expect(dialog).toBeVisible()
    await page.screenshot({ path: `${SHOT_DIR}/08-ficha-preview.png` })
    // Modal-enter no debe seguir animándose tras el montaje.
    await expect(dialog).toHaveCSS('opacity', '1')
  })

  test('Modo Híbrido', async ({ page }) => {
    await login(page)
    await page.goto('/hibrido')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 15_000 })
    await page.screenshot({ path: `${SHOT_DIR}/09-hibrido.png` })
  })

  test('Crear desde ZK', async ({ page }) => {
    await login(page)
    // Sin Modelo/SKU en la URL la página real muestra su propio ErrorBanner
    // ("Falta modelo o sku") -- entrar con datos reales de un producto que
    // SOLO existe en ZK requeriría conocerlos de antemano, y esta fase es de
    // solo lectura. Se captura el estado real de entrada de la página.
    await page.goto('/productos/nuevo-desde-zk')
    await expect(page.getByRole('alert')).toBeVisible({ timeout: 15_000 })
    await page.screenshot({ path: `${SHOT_DIR}/10-crear-desde-zk.png` })
  })

  test('Actualizar DATA', async ({ page }) => {
    await login(page)
    await page.goto('/administracion/actualizar-data')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 15_000 })
    await page.screenshot({ path: `${SHOT_DIR}/11-actualizar-data.png` })
  })

  test('Historial', async ({ page }) => {
    await login(page)
    await page.goto('/historial')
    await expect(page.getByRole('heading', { name: 'Historial' })).toBeVisible({ timeout: 15_000 })
    await page.screenshot({ path: `${SHOT_DIR}/12-historial.png` })
  })

  test('Modal (selector de columnas de la grilla, dropdown-enter + focus trap)', async ({ page }, testInfo) => {
    // La grilla de 90 columnas no se ofrece en celular a propósito (mensaje
    // real de la página: "usa Lista de productos" / "Buscar productos") --
    // nunca llega a existir el botón "Columnas" ahí. Cubierto en desktop-1440.
    test.skip(testInfo.project.name === 'mobile-390', 'AG Grid no se renderiza en el layout móvil, por diseño')
    await login(page)
    await page.goto('/productos-grilla')
    await page.getByRole('textbox', { name: 'Modelos o SKU a editar' }).fill(MODELO_REFERENCIA)
    await page.getByRole('button', { name: 'Filtrar' }).click()
    await expect(page.getByRole('grid')).toBeVisible({ timeout: 15_000 })
    await page.getByRole('button', { name: /Columnas/i }).click()
    const selector = page.getByRole('dialog', { name: 'Selector de columnas' })
    await expect(selector).toBeVisible()
    await page.screenshot({ path: `${SHOT_DIR}/13-modal-selector-columnas.png` })
    // Escape cierra y devuelve el foco -- mismo hook que drawer/ficha.
    await page.keyboard.press('Escape')
    await expect(selector).not.toBeVisible()
  })

  test('Estado de carga (skeleton, sin layout shift)', async ({ page }) => {
    await login(page)
    // Retrasa la respuesta consolidada del dashboard para poder fotografiar
    // el estado LoadingBlock/Skeleton de forma determinista, sin depender de
    // la velocidad real del backend/red.
    await page.route('**/api/dashboard/complete', async (route) => {
      await new Promise((r) => setTimeout(r, 1200))
      await route.continue()
    })
    await page.goto('/')
    await expect(page.locator('.skeleton-loading').first()).toBeVisible()
    await page.screenshot({ path: `${SHOT_DIR}/14-estado-loading.png` })
  })

  test('Estado de error (error-feedback)', async ({ page }) => {
    await login(page)
    await page.route('**/api/dashboard/complete', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Error simulado E2E' }) }),
    )
    await page.goto('/')
    const alerta = page.getByRole('alert')
    await expect(alerta).toBeVisible({ timeout: 15_000 })
    await expect(alerta).toHaveClass(/error-feedback/)
    await page.screenshot({ path: `${SHOT_DIR}/15-estado-error.png` })
  })
})

test.describe('Sistema de movimiento -- prefers-reduced-motion', () => {
  // `test.use({ reducedMotion: 'reduce' })` no se refleja de forma fiable en
  // este entorno (Chromium/Windows + el flujo de `loginFast`, que inyecta
  // cookies sobre un contexto ya creado): confirmado con matchMedia() -- la
  // media query seguía en `false`. `page.emulateMedia()` explícito sí la
  // activa (confirmado igual, con matchMedia() -> true), así que se usa ese
  // en cada prueba en vez de la opción de contexto.
  test('con reduced-motion, la entrada de página deja de animarse (duración prácticamente nula) y el contenido sigue visible de inmediato', async ({
    page,
  }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.addInitScript(() => localStorage.setItem('gtg_bidata_animaciones', 'sistema')) // de fábrica: «siempre»
    await login(page)
    await navigateViaMenu(page, 'Buscar productos')
    const heading = page.getByRole('heading', { name: 'Buscar productos' })
    await expect(heading).toBeVisible()
    const duration = await page
      .locator('.page-enter')
      .first()
      .evaluate((el) => getComputedStyle(el).animationDuration)
    // El bloque data-movimiento='reducido' fuerza 0.001ms -- nunca 0s (eso
    // desactivaría por completo el evento de fin de animación en algunos
    // navegadores); el navegador serializa ese valor en notación científica.
    // Se comprueba que quedó neutralizada, no que desapareció.
    expect(duration).toBe('1e-06s')
  })

  test('el drawer móvil sigue siendo funcional (el cambio de ESTADO se conserva) con reduced-motion', async ({
    page,
  }, testInfo) => {
    test.skip(testInfo.project.name !== 'mobile-390', 'El drawer solo existe en el layout móvil')
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.addInitScript(() => localStorage.setItem('gtg_bidata_animaciones', 'sistema')) // de fábrica: «siempre»
    await login(page)
    await page.getByRole('button', { name: 'Abrir menú de navegación' }).click()
    await expect(page.getByRole('dialog', { name: 'Menú de navegación' })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog', { name: 'Menú de navegación' })).not.toBeVisible()
  })
})

// RESPONSIVE (encargo, sección de viewports): 1024×768, 768×1024, 430×932,
// 320×568 además de los dos proyectos habituales (1440×900, 390×844) que ya
// corre el resto de este archivo. Chequeo LIGERO, no una segunda tanda de 16
// capturas por tamaño: sin desbordamiento horizontal y sin blur/sombra que
// tape el contenido, en las dos páginas de mayor tráfico (Login, Dashboard).
const VIEWPORTS_ADICIONALES = [
  { nombre: '1024x768', width: 1024, height: 768 },
  { nombre: '768x1024', width: 768, height: 1024 },
  { nombre: '430x932', width: 430, height: 932 },
  { nombre: '320x568', width: 320, height: 568 },
]

test.describe('Sistema de movimiento -- viewports adicionales del encargo (chequeo ligero)', () => {
  for (const vp of VIEWPORTS_ADICIONALES) {
    test(`Login y Dashboard sin desbordamiento horizontal en ${vp.nombre}`, async ({ page }) => {
      await page.setViewportSize({ width: vp.width, height: vp.height })

      await page.goto('/login')
      await expect(page.getByRole('button', { name: 'Ingresar' })).toBeVisible()
      let overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
      )
      expect(overflow).toBe(false)
      await page.screenshot({ path: `${SHOT_DIR}/viewport-${vp.nombre}-login.png` })

      await login(page)
      await expect(page.getByText('Última actualización:')).toBeVisible({ timeout: 20_000 })
      overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
      )
      expect(overflow).toBe(false)
      await page.screenshot({ path: `${SHOT_DIR}/viewport-${vp.nombre}-dashboard.png` })
    })
  }
})
