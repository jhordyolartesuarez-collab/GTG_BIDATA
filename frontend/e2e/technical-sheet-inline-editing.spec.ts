import { test, expect } from '@playwright/test'
import { loginFast as login } from './helpers'

/**
 * "Editar en ficha" (fase 2026-08-29, Flujo 3 del encargo de cierre):
 * abrir la ficha PROPUESTA, activar el modo, modificar una especificación,
 * confirmar que se refleja en el editor y en la auditoría previa (de solo
 * lectura -- POST /api/audit/preview-edit, nunca escribe en el XLSM),
 * deshacer y restaurar.
 *
 * Modelo real ya usado en el resto de la suite (grid.spec.ts,
 * workspace.spec.ts): 241208 / SKU 10006. Pareja 1 = Campo1 "Voltaje" /
 * Valor1 "220 V", confirmado real contra BD_PRODUCTOS (product_service).
 * Las etiquetas accesibles de los campos editables de la ficha son
 * "Campo1"/"Valor1" (el nombre lógico, ver TechnicalSpecificationList.tsx),
 * no el contenido "Voltaje" -- nunca se confunden aquí con las del editor
 * lateral, que sí llevan "(pareja 1)" en su nombre accesible.
 */
const MODELO_REAL = '241208'

test.describe('Editar en ficha', () => {
  test('modificar una especificación desde la ficha se refleja en el editor y en la auditoría previa; deshacer y restaurar funcionan', async ({
    page,
  }) => {
    test.setTimeout(60_000) // incluye una auditoría previa real

    await login(page)
    await page.goto(`/productos/editar?modelo=${MODELO_REAL}`)
    await expect(page.getByRole('heading', { name: MODELO_REAL })).toBeVisible({ timeout: 15_000 })

    await page.getByRole('button', { name: 'Vista previa de ficha' }).click()
    const dialog = page.getByRole('dialog', { name: /Vista previa de ficha técnica/ })
    await expect(dialog).toBeVisible()

    // Apagado por defecto.
    const editarToggle = dialog.getByRole('button', { name: 'Editar en ficha' })
    await expect(editarToggle).toHaveAttribute('aria-pressed', 'false')

    // Activarlo fuerza la vista a Propuesta (regla 1: solo Propuesta se edita).
    await editarToggle.click()
    await expect(dialog.getByRole('radio', { name: 'Propuesta' })).toHaveAttribute('aria-checked', 'true')
    await expect(dialog.getByRole('button', { name: 'Editando en ficha' })).toBeVisible()

    const valor1 = dialog.getByLabel('Valor1', { exact: true })
    await expect(valor1).toHaveValue('220 V')
    await valor1.fill('220-240 V')
    await valor1.blur()

    await expect(dialog.getByText('1 cambio(s) pendiente(s)')).toBeVisible()
    await expect(valor1).toHaveClass(/ts-editable-field--dirty/)
    await expect(dialog.getByRole('button', { name: 'Restaurar "Valor1" a su valor actual' })).toBeVisible()

    // Deshacer revierte el cambio dentro de la propia ficha.
    await dialog.getByRole('button', { name: 'Deshacer' }).click()
    await expect(valor1).toHaveValue('220 V')
    await expect(dialog.getByText('1 cambio(s) pendiente(s)')).not.toBeVisible()

    // Vuelve a editar para comprobar el reflejo en editor + auditoría.
    await valor1.fill('220-240 V')
    await valor1.blur()
    await expect(dialog.getByText('1 cambio(s) pendiente(s)')).toBeVisible()

    await dialog.getByRole('button', { name: 'Cerrar vista previa' }).click()
    await expect(dialog).not.toBeVisible()

    // Reflejo en el editor: el formulario lateral (misma fuente de verdad)
    // muestra el valor editado desde la ficha, sin haberlo tocado a mano.
    await page.getByRole('button', { name: /Especificaciones técnicas/ }).click()
    const valor1Editor = page.getByLabel(/Valor1 \(pareja 1\)/)
    await expect(valor1Editor).toHaveValue('220-240 V')
    await expect(page.getByText('1 cambio(s) sin guardar')).toBeVisible()

    // Reflejo en la auditoría previa (solo lectura -- nunca escribe en el XLSM).
    // Cada producto empieza COLECTADO (AuditPreviewPanel, useState(false)):
    // hay que expandirlo para ver la tabla Campo/Anterior/Propuesto.
    await page.getByRole('button', { name: 'Generar auditoría previa' }).click()
    await expect(page.getByRole('heading', { name: 'Auditoría previa (EDIT)' })).toBeVisible({ timeout: 15_000 })
    await page.getByRole('button', { name: new RegExp(MODELO_REAL) }).first().click()
    await expect(page.getByText('220-240 V')).toBeVisible()

    // Restaurar: descartar todos los cambios locales deja el producto como estaba.
    await page.getByRole('button', { name: 'Descartar cambios' }).click()
    await expect(page.getByText('0 cambio(s) sin guardar')).toBeVisible()
    await expect(valor1Editor).toHaveValue('220 V')
  })
})
