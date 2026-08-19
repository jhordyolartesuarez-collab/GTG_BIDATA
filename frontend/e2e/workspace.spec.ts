import { test, expect } from '@playwright/test'
import { login } from './helpers'

// Fase UX 2026-08-06 (Objetivo C): antes, salir de un producto abierto desde
// una búsqueda masiva y volver perdía la búsqueda, la lista y la posición.
// Productos reales conocidos (ya usados en otros specs): SKU 24928 / Modelo
// "8100B-S/24" (TILER) y SKU 10006 / Modelo "241208".
test.describe('Workspace de búsqueda masiva + edición', () => {
  test('buscar, editar, volver conserva resultados; Anterior/Siguiente conserva cambios; auditoría conjunta', async ({
    page,
  }) => {
    await login(page)
    // Navegación directa por URL (no por el <nav>): en el proyecto móvil el
    // <nav> vive dentro del drawer cerrado -- abrirlo no es el objeto de esta
    // prueba, que es la persistencia del workspace, igual en ambos layouts.
    await page.goto('/buscar')
    await expect(page.getByRole('heading', { name: 'Buscar productos' })).toBeVisible()

    await page.getByRole('textbox', { name: 'Texto pegado' }).fill('24928\n10006')
    await page.getByRole('button', { name: 'Filtrar' }).click()
    await expect(page.getByText('Encontradas: 2')).toBeVisible()

    // Abrir el primer producto encontrado.
    const filas = page.locator('table tbody tr')
    await filas.nth(0).getByRole('link', { name: 'Ver / editar' }).click()
    await expect(page.getByText('Producto 1 de 2')).toBeVisible()
    await expect(page.getByRole('button', { name: '← Anterior' })).toBeDisabled()

    // Editar y avanzar a Siguiente -- el cambio debe persistir en memoria.
    await page.getByLabel('Descripción').fill('PRUEBA E2E WORKSPACE - DESCRIPCION MODIFICADA')
    await page.getByRole('button', { name: 'Siguiente →' }).click()
    await expect(page.getByText('Producto 2 de 2')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Siguiente →' })).toBeDisabled()
    await expect(page.getByText('0 cambio(s) sin guardar')).toBeVisible()

    await page.getByRole('button', { name: '← Anterior' }).click()
    await expect(page.getByText('Producto 1 de 2')).toBeVisible()
    await expect(page.getByText('1 cambio(s) sin guardar')).toBeVisible()
    await expect(page.getByLabel('Descripción')).toHaveValue('PRUEBA E2E WORKSPACE - DESCRIPCION MODIFICADA')

    // Volver a resultados: la búsqueda, la lista y el badge "Modificado" siguen ahí.
    await page.getByRole('button', { name: '← Volver a resultados' }).click()
    await expect(page.getByRole('heading', { name: 'Buscar productos' })).toBeVisible()
    await expect(page.getByRole('textbox', { name: 'Texto pegado' })).toHaveValue('24928\n10006')
    await expect(page.getByText('Encontradas: 2')).toBeVisible()
    await expect(page.getByText('Modificado', { exact: true })).toBeVisible()

    // Auditoría conjunta de los cambios acumulados.
    await expect(page.getByText('Modificados sin auditar: 1')).toBeVisible()
    await page.getByRole('button', { name: /Auditar los 1 cambio/ }).click()
    await expect(page.getByText('Auditoría previa (EDIT)')).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText('Puede guardarse')).toBeVisible()
  })

  test('el gesto Atrás del navegador vuelve al workspace sin pantalla vacía', async ({ page }) => {
    await login(page)
    await page.goto('/buscar')
    await page.getByRole('textbox', { name: 'Texto pegado' }).fill('24928')
    await page.getByRole('button', { name: 'Filtrar' }).click()
    await expect(page.getByText('Encontradas: 1')).toBeVisible()

    await page.getByRole('link', { name: 'Ver / editar' }).click()
    await expect(page.getByRole('heading', { name: '8100B-S/24' })).toBeVisible()

    await page.goBack()
    await expect(page.getByRole('heading', { name: 'Buscar productos' })).toBeVisible()
    await expect(page.getByText('Encontradas: 1')).toBeVisible()
  })

  test('recarga directa del editor sin workspace: sigue funcionando, sin Anterior/Siguiente', async ({ page }) => {
    await login(page)
    await page.goto('/productos/editar?modelo=241208')
    await expect(page.getByRole('heading', { name: '241208' })).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole('button', { name: '← Anterior' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: '← Volver a búsqueda general' })).toBeVisible()
  })
})
