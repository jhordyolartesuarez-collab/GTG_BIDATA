import { renderHook } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { usePrecargarCambiosLocales } from './usePrecargarCambiosLocales'
import type { GridRow } from './types'
import type { ProductExcelGridHandle } from './ProductExcelGrid'

const rows: GridRow[] = [
  { rowId: 'fila-1', excelRow: 1, modelo: 'ABC', sku: '100', original: { modelo: 'ABC', sku: '100' } },
  { rowId: 'fila-2', excelRow: 2, modelo: 'DEF', sku: '200', original: { modelo: 'DEF', sku: '200' } },
]

function fakeGridRef() {
  const setCell = vi.fn()
  const setCells = vi.fn()
  return { current: { setCell, setCells } as unknown as ProductExcelGridHandle }
}

describe('usePrecargarCambiosLocales', () => {
  // Incidente 2026-09-14: llamar a setCell una vez por campo (varias filas x
  // varios campos) tumbaba la grilla con "Maximum update depth exceeded"
  // (React #185) al precargar 7 filas nuevas desde "Alta desde ZK".
  it('junta todas las celdas de todas las filas en UN solo setCells, nunca setCell suelto', () => {
    const gridRef = fakeGridRef()
    const cambiosLocales = {
      ABC: { aplicacion: 'Uso A', medida: '10x10' },
      DEF: { aplicacion: 'Uso B' },
    }

    renderHook(() =>
      usePrecargarCambiosLocales({ activo: true, rows, cambiosLocales, gridRef, listo: true }),
    )

    expect(gridRef.current.setCell).not.toHaveBeenCalled()
    expect(gridRef.current.setCells).toHaveBeenCalledTimes(1)
    expect(gridRef.current.setCells).toHaveBeenCalledWith(
      expect.arrayContaining([
        { rowId: 'fila-1', logical: 'aplicacion', value: 'Uso A' },
        { rowId: 'fila-1', logical: 'medida', value: '10x10' },
        { rowId: 'fila-2', logical: 'aplicacion', value: 'Uso B' },
      ]),
    )
  })

  it('no llama a setCells si no hay cambios locales para ninguna fila', () => {
    const gridRef = fakeGridRef()
    renderHook(() =>
      usePrecargarCambiosLocales({ activo: true, rows, cambiosLocales: {}, gridRef, listo: true }),
    )
    expect(gridRef.current.setCells).not.toHaveBeenCalled()
  })

  it('no precarga dos veces aunque el hook se vuelva a renderizar', () => {
    const gridRef = fakeGridRef()
    const cambiosLocales = { ABC: { aplicacion: 'Uso A' } }
    const { rerender } = renderHook(
      (props: { rows: GridRow[] }) =>
        usePrecargarCambiosLocales({ activo: true, rows: props.rows, cambiosLocales, gridRef, listo: true }),
      { initialProps: { rows } },
    )
    rerender({ rows: [...rows] })
    expect(gridRef.current.setCells).toHaveBeenCalledTimes(1)
  })

  // Alta desde ZK con varios modelos: filas y metadata listas mientras la
  // página todavía muestra "Consultando ZK" (grilla sin montar). Antes se
  // daba por precargado sin aplicar nada y los datos de Copilot no llegaban.
  it('espera a que la grilla esté montada antes de darse por precargado', () => {
    const grid = fakeGridRef().current
    const gridRef: { current: ProductExcelGridHandle | null } = { current: null }
    const cambiosLocales = { ABC: { aplicacion: 'Uso A' } }
    const { rerender } = renderHook(
      (props: { rows: GridRow[] }) =>
        usePrecargarCambiosLocales({ activo: true, rows: props.rows, cambiosLocales, gridRef, listo: true }),
      { initialProps: { rows } },
    )
    gridRef.current = grid
    rerender({ rows: [...rows] })
    expect(grid.setCells).toHaveBeenCalledTimes(1)
  })
})
