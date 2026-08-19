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

  return {
    range,
    isMultiCell,
    isInRange,
    beginDrag,
    dragOver,
    endDrag,
    extendWithKeyboard,
    clearSelection,
    focusCell: focus,
  }
}

export type RangeSelection = ReturnType<typeof useRangeSelection>
