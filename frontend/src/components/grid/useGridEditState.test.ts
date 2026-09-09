import { act, renderHook } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { useGridEditState } from './useGridEditState'
import type { GridRow } from './types'

const rows: GridRow[] = [
  { rowId: 'fila-1', excelRow: 1, modelo: 'ABC', sku: '100', original: { modelo: 'ABC', sku: '100', marca: 'Safari' } },
  { rowId: 'fila-2', excelRow: 2, modelo: 'DEF', sku: '200', original: { modelo: 'DEF', sku: '200', marca: 'Safari' } },
]

describe('useGridEditState', () => {
  it('getEffectiveValue devuelve el original cuando no hay overlay', () => {
    const { result } = renderHook(() => useGridEditState(rows))
    expect(result.current.getEffectiveValue('fila-1', 'marca')).toBe('Safari')
  })

  it('setCell actualiza el valor efectivo y cuenta cambios', () => {
    const { result } = renderHook(() => useGridEditState(rows))
    act(() => result.current.setCell('fila-1', 'marca', 'OtraMarca'))
    expect(result.current.getEffectiveValue('fila-1', 'marca')).toBe('OtraMarca')
    expect(result.current.getCellState('fila-1', 'marca')).toBe('MODIFICADO')
    expect(result.current.totalChangedCells).toBe(1)
    expect(result.current.totalDirtyRows).toBe(1)
  })

  it('restoreCell revierte una celda al original', () => {
    const { result } = renderHook(() => useGridEditState(rows))
    act(() => result.current.setCell('fila-1', 'marca', 'OtraMarca'))
    act(() => result.current.restoreCell('fila-1', 'marca'))
    expect(result.current.getEffectiveValue('fila-1', 'marca')).toBe('Safari')
    expect(result.current.totalChangedCells).toBe(0)
  })

  it('restoreRow revierte todas las celdas tocadas de una fila', () => {
    const { result } = renderHook(() => useGridEditState(rows))
    act(() => {
      result.current.setCell('fila-1', 'marca', 'X')
      result.current.setCell('fila-1', 'modelo', 'Y')
    })
    expect(result.current.totalChangedCells).toBe(2)
    act(() => result.current.restoreRow('fila-1'))
    expect(result.current.totalChangedCells).toBe(0)
    expect(result.current.getEffectiveValue('fila-1', 'modelo')).toBe('ABC')
  })

  it('restoreCells revierte solo el subconjunto de columnas pedido -- "restaurar sección" desde la ficha', () => {
    const { result } = renderHook(() => useGridEditState(rows))
    act(() => {
      result.current.setCell('fila-1', 'marca', 'X')
      result.current.setCell('fila-1', 'modelo', 'Y')
    })
    act(() => result.current.restoreCells('fila-1', ['marca']))
    expect(result.current.getEffectiveValue('fila-1', 'marca')).toBe('Safari')
    expect(result.current.getEffectiveValue('fila-1', 'modelo')).toBe('Y')
    expect(result.current.totalChangedCells).toBe(1)
  })

  it('undo/redo deshacen y rehacen una edición de celda', () => {
    const { result } = renderHook(() => useGridEditState(rows))
    act(() => result.current.setCell('fila-1', 'marca', 'X'))
    expect(result.current.canUndo).toBe(true)
    act(() => result.current.undo())
    expect(result.current.getEffectiveValue('fila-1', 'marca')).toBe('Safari')
    expect(result.current.canRedo).toBe(true)
    act(() => result.current.redo())
    expect(result.current.getEffectiveValue('fila-1', 'marca')).toBe('X')
  })

  it('setCells aplica un lote (p. ej. un pegado) como UNA sola entrada de deshacer', () => {
    const { result } = renderHook(() => useGridEditState(rows))
    act(() =>
      result.current.setCells([
        { rowId: 'fila-1', logical: 'marca', value: 'X' },
        { rowId: 'fila-2', logical: 'marca', value: 'Y' },
      ]),
    )
    expect(result.current.totalChangedCells).toBe(2)
    act(() => result.current.undo())
    expect(result.current.totalChangedCells).toBe(0)
    expect(result.current.getEffectiveValue('fila-1', 'marca')).toBe('Safari')
    expect(result.current.getEffectiveValue('fila-2', 'marca')).toBe('Safari')
  })

  it('clearAll descarta todos los cambios de la sesión', () => {
    const { result } = renderHook(() => useGridEditState(rows))
    act(() => {
      result.current.setCell('fila-1', 'marca', 'X')
      result.current.setCell('fila-2', 'marca', 'Y')
    })
    act(() => result.current.clearAll())
    expect(result.current.totalChangedCells).toBe(0)
    expect(result.current.totalDirtyRows).toBe(0)
  })

  it('editar de vuelta al valor original no cuenta como cambio', () => {
    const { result } = renderHook(() => useGridEditState(rows))
    act(() => result.current.setCell('fila-1', 'marca', 'X'))
    act(() => result.current.setCell('fila-1', 'marca', 'Safari'))
    expect(result.current.getCellState('fila-1', 'marca')).toBe('SIN_CAMBIO')
  })

  it('preserva ceros iniciales al editar (no se convierte a número)', () => {
    const { result } = renderHook(() => useGridEditState(rows))
    act(() => result.current.setCell('fila-1', 'sku', '0099'))
    expect(result.current.getEffectiveValue('fila-1', 'sku')).toBe('0099')
  })
})
