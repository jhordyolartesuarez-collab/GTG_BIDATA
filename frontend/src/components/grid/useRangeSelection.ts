import { useCallback, useMemo, useState } from 'react'

export interface GridCellRef {
  rowIndex: number
  colId: string
}

export interface CellRange {
  startRow: number
  endRow: number
  startCol: number
  endCol: number
}

/** Selección de rango rectangular (mouse arrastrando o Shift+flechas) sin
 * depender de RangeSelectionModule/ClipboardModule -- ambos son de pago
 * (AG Grid Enterprise, ver docs/EXCEL_GRID_USER_GUIDE.md sección de
 * limitaciones). Solo usa la API pública de foco de celda de AG Grid
 * Community + eventos nativos del navegador (mousedown/mouseover/keydown). */
export function useRangeSelection(colIds: string[], rowCount: number) {
  const [anchor, setAnchor] = useState<GridCellRef | null>(null)
  const [focus, setFocus] = useState<GridCellRef | null>(null)
  const [dragging, setDragging] = useState(false)

  const colIndex = useCallback((colId: string) => colIds.indexOf(colId), [colIds])

  const range: CellRange | null = useMemo(() => {
    if (!anchor || !focus) return null
    const c1 = colIndex(anchor.colId)
    const c2 = colIndex(focus.colId)
    if (c1 < 0 || c2 < 0) return null
    return {
      startRow: Math.min(anchor.rowIndex, focus.rowIndex),
      endRow: Math.max(anchor.rowIndex, focus.rowIndex),
      startCol: Math.min(c1, c2),
      endCol: Math.max(c1, c2),
    }
  }, [anchor, focus, colIndex])

  const startSelection = useCallback(
    (cell: GridCellRef, extend: boolean) => {
      setAnchor((prev) => (extend && prev ? prev : cell))
      setFocus(cell)
    },
    [],
  )

  const beginDrag = useCallback(
    (cell: GridCellRef, shiftKey: boolean) => {
      startSelection(cell, shiftKey)
      setDragging(true)
    },
    [startSelection],
  )

  const dragOver = useCallback(
    (cell: GridCellRef) => {
      if (!dragging) return
      setFocus(cell)
    },
    [dragging],
  )

  const endDrag = useCallback(() => setDragging(false), [])

  const extendWithKeyboard = useCallback(
    (delta: { rows?: number; cols?: number }) => {
      const base = focus ?? anchor
      if (!base) return
      setAnchor((prev) => prev ?? base)
      const nextRow = Math.max(0, Math.min(rowCount - 1, base.rowIndex + (delta.rows ?? 0)))
      const c = colIndex(base.colId)
      const nextColIdx = Math.max(0, Math.min(colIds.length - 1, c + (delta.cols ?? 0)))
      setFocus({ rowIndex: nextRow, colId: colIds[nextColIdx] })
    },
    [focus, anchor, rowCount, colIds, colIndex],
  )

  const clearSelection = useCallback((cell?: GridCellRef) => {
    setAnchor(cell ?? null)
    setFocus(cell ?? null)
  }, [])

  /** Todas las filas MOSTRADAS por todas las columnas visibles.
   *
   * `filasMostradas` lo pasa quien llama porque con un filtro activo no
   * coincide con `rowCount`: los índices del rango son posiciones en la lista
   * mostrada, así que seleccionar más allá señalaría filas que no existen en
   * pantalla. Nunca selecciona filas ocultas por el filtro -- borrar algo que
   * no se ve no debe ser posible por accidente. */
  const selectAll = useCallback(
    (filasMostradas: number) => {
      if (filasMostradas <= 0 || colIds.length === 0) return
      setAnchor({ rowIndex: 0, colId: colIds[0] })
      setFocus({ rowIndex: filasMostradas - 1, colId: colIds[colIds.length - 1] })
    },
    [colIds],
  )

  const selectColumn = useCallback(
    (colId: string, filasMostradas: number) => {
      if (filasMostradas <= 0 || colIndex(colId) < 0) return
      setAnchor({ rowIndex: 0, colId })
      setFocus({ rowIndex: filasMostradas - 1, colId })
    },
    [colIndex],
  )

  const selectRow = useCallback(
    (rowIndex: number) => {
      if (colIds.length === 0) return
      setAnchor({ rowIndex, colId: colIds[0] })
      setFocus({ rowIndex, colId: colIds[colIds.length - 1] })
    },
    [colIds],
  )

  /** Celdas del rango. 0 si no hay selección. */
  const cellCount = useMemo(() => {
    if (!range) return 0
    return (range.endRow - range.startRow + 1) * (range.endCol - range.startCol + 1)
  }, [range])

  const isInRange = useCallback(
    (rowIndex: number, colId: string) => {
      if (!range) return false
      const c = colIndex(colId)
      return (
        rowIndex >= range.startRow && rowIndex <= range.endRow && c >= range.startCol && c <= range.endCol
      )
    },
    [range, colIndex],
  )

  const isMultiCell = !!range && (range.startRow !== range.endRow || range.startCol !== range.endCol)

  // Incidente 2026-09-14: este objeto se devolvía como literal, sin
  // `useMemo` -- una referencia NUEVA en cada render aunque nada del
  // contenido cambiara. `ProductExcelGrid` lo pasa entero como dependencia
  // de `cellClassForCol` (`useCallback`), que a su vez es dependencia de
  // `columnDefs` (`useMemo`): con `rangeSelection` inestable, `columnDefs`
  // también lo era, y AG Grid recibía "columnas nuevas" en CADA render y
  // recalculaba sus controladores de encabezado. Con pocas filas esto es
  // solo trabajo de más; con varias filas nuevas a la vez (confirmado con
  // 7, "Alta desde ZK" en lote) ese recálculo dispara un `setState`
  // síncrono propio de AG Grid (`agFlushSync`) en cada vuelta y termina en
  // "Maximum update depth exceeded" (React #185) antes de estabilizarse.
  return useMemo(
    () => ({
      range,
      isMultiCell,
      isInRange,
      cellCount,
      beginDrag,
      dragOver,
      endDrag,
      extendWithKeyboard,
      clearSelection,
      selectAll,
      selectColumn,
      selectRow,
      focusCell: focus,
    }),
    [
      range, isMultiCell, isInRange, cellCount, beginDrag, dragOver, endDrag,
      extendWithKeyboard, clearSelection, selectAll, selectColumn, selectRow, focus,
    ],
  )
}

export type RangeSelection = ReturnType<typeof useRangeSelection>
