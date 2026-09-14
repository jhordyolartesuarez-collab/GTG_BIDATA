import { describe, it, expect } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import { useRangeSelection } from './useRangeSelection'

const COLS = ['modelo', 'sku', 'marca', 'avance']
const FILAS = 10

function montar(cols = COLS, filas = FILAS) {
  return renderHook(() => useRangeSelection(cols, filas))
}

describe('useRangeSelection — estabilidad de referencia', () => {
  // Incidente 2026-09-14: el objeto devuelto era un literal sin `useMemo` --
  // una referencia nueva en cada render aunque nada cambiara. Como
  // `ProductExcelGrid` lo pasa entero como dependencia de un `useCallback`
  // (`cellClassForCol`), eso rompía la memoización de `columnDefs` y AG Grid
  // recalculaba columnas en cada render -- con varias filas nuevas a la vez
  // ("Alta desde ZK" en lote), terminaba en "Maximum update depth exceeded"
  // (React #185).
  it('devuelve la MISMA referencia entre renders si nada del estado cambió', () => {
    const { result, rerender } = montar()
    const primero = result.current
    rerender()
    expect(result.current).toBe(primero)
  })

  it('devuelve una referencia NUEVA cuando el estado sí cambia', () => {
    const { result } = montar()
    const antes = result.current
    act(() => result.current.selectAll(FILAS))
    expect(result.current).not.toBe(antes)
  })
})

describe('useRangeSelection — seleccionar todo', () => {
  it('cubre todas las filas mostradas por todas las columnas visibles', () => {
    const { result } = montar()
    act(() => result.current.selectAll(FILAS))
    expect(result.current.range).toEqual({ startRow: 0, endRow: 9, startCol: 0, endCol: 3 })
    expect(result.current.cellCount).toBe(40)
    expect(result.current.isMultiCell).toBe(true)
  })

  it('usa las filas MOSTRADAS, no el total cargado', () => {
    // Con un filtro activo, seleccionar más allá señalaría filas que no
    // existen en pantalla -- y permitiría borrar algo que no se ve.
    const { result } = montar(COLS, 100)
    act(() => result.current.selectAll(3))
    expect(result.current.range?.endRow).toBe(2)
  })

  it('sin filas mostradas no selecciona nada', () => {
    const { result } = montar()
    act(() => result.current.selectAll(0))
    expect(result.current.range).toBeNull()
  })

  it('sin columnas visibles no selecciona nada', () => {
    const { result } = montar([], FILAS)
    act(() => result.current.selectAll(FILAS))
    expect(result.current.range).toBeNull()
  })
})

describe('useRangeSelection — seleccionar columna y fila', () => {
  it('una columna abarca todas las filas mostradas y solo esa columna', () => {
    const { result } = montar()
    act(() => result.current.selectColumn('marca', FILAS))
    expect(result.current.range).toEqual({ startRow: 0, endRow: 9, startCol: 2, endCol: 2 })
    expect(result.current.cellCount).toBe(10)
  })

  it('una columna que no está visible no selecciona nada', () => {
    const { result } = montar()
    act(() => result.current.selectColumn('inexistente', FILAS))
    expect(result.current.range).toBeNull()
  })

  it('una fila abarca todas las columnas visibles', () => {
    const { result } = montar()
    act(() => result.current.selectRow(4))
    expect(result.current.range).toEqual({ startRow: 4, endRow: 4, startCol: 0, endCol: 3 })
  })
})

describe('useRangeSelection — cancelar', () => {
  it('clearSelection sin argumento deja el rango vacío', () => {
    const { result } = montar()
    act(() => result.current.selectAll(FILAS))
    expect(result.current.range).not.toBeNull()
    act(() => result.current.clearSelection())
    expect(result.current.range).toBeNull()
    expect(result.current.cellCount).toBe(0)
  })

  it('clearSelection con celda colapsa a una sola', () => {
    const { result } = montar()
    act(() => result.current.selectAll(FILAS))
    act(() => result.current.clearSelection({ rowIndex: 2, colId: 'sku' }))
    expect(result.current.range).toEqual({ startRow: 2, endRow: 2, startCol: 1, endCol: 1 })
    expect(result.current.isMultiCell).toBe(false)
  })
})

describe('useRangeSelection — extender con teclado', () => {
  it('Shift+abajo crece desde la celda enfocada', () => {
    const { result } = montar()
    act(() => result.current.beginDrag({ rowIndex: 3, colId: 'sku' }, false))
    act(() => result.current.endDrag())
    act(() => result.current.extendWithKeyboard({ rows: 1 }))
    expect(result.current.range).toEqual({ startRow: 3, endRow: 4, startCol: 1, endCol: 1 })
  })

  it('no se sale de los límites de la grilla', () => {
    const { result } = montar()
    act(() => result.current.beginDrag({ rowIndex: 0, colId: 'modelo' }, false))
    act(() => result.current.endDrag())
    act(() => result.current.extendWithKeyboard({ rows: -5, cols: -5 }))
    expect(result.current.range).toEqual({ startRow: 0, endRow: 0, startCol: 0, endCol: 0 })

    act(() => result.current.selectAll(FILAS))
    act(() => result.current.extendWithKeyboard({ rows: 99, cols: 99 }))
    expect(result.current.range?.endRow).toBe(FILAS - 1)
    expect(result.current.range?.endCol).toBe(COLS.length - 1)
  })
})

describe('useRangeSelection — isInRange', () => {
  it('solo devuelve true dentro del rectángulo', () => {
    const { result } = montar()
    act(() => result.current.beginDrag({ rowIndex: 1, colId: 'sku' }, false))
    act(() => result.current.dragOver({ rowIndex: 3, colId: 'marca' }))
    act(() => result.current.endDrag())

    expect(result.current.isInRange(2, 'sku')).toBe(true)
    expect(result.current.isInRange(2, 'marca')).toBe(true)
    expect(result.current.isInRange(2, 'modelo')).toBe(false)  // columna fuera
    expect(result.current.isInRange(0, 'sku')).toBe(false)      // fila fuera
    expect(result.current.isInRange(2, 'avance')).toBe(false)
  })
})
