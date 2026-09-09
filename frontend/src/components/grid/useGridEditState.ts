import { useCallback, useMemo, useState } from 'react'
import { deriveCellState } from './cellState'
import type { CellTipoCambio, GridRow } from './types'

interface Patch {
  rowId: string
  logical: string
  /** valor anterior en el overlay (undefined = la celda no estaba tocada). */
  prev: string | undefined
  /** valor nuevo en el overlay (undefined = restaurar al original). */
  next: string | undefined
}

type Overlay = Map<string, Map<string, string>>

function applyPatchesTo(overlay: Overlay, patches: Patch[], direction: 'forward' | 'backward'): Overlay {
  const next = new Map(overlay)
  for (const p of patches) {
    const value = direction === 'forward' ? p.next : p.prev
    const rowMap = new Map(next.get(p.rowId) ?? [])
    if (value === undefined) rowMap.delete(p.logical)
    else rowMap.set(p.logical, value)
    if (rowMap.size === 0) next.delete(p.rowId)
    else next.set(p.rowId, rowMap)
  }
  return next
}

/** Estado de edición local de la grilla: overlay de valores propuestos +
 * pila de deshacer/rehacer por LOTE (una edición de celda = 1 entrada, un
 * pegado de rango = 1 entrada con N celdas). Nunca se persiste en el Excel --
 * solo vive en memoria del navegador durante la sesión (sección 15). */
export function useGridEditState(rows: GridRow[]) {
  const [overlay, setOverlay] = useState<Overlay>(new Map())
  const [past, setPast] = useState<Patch[][]>([])
  const [future, setFuture] = useState<Patch[][]>([])

  const rowsById = useMemo(() => new Map(rows.map((r) => [r.rowId, r])), [rows])

  const commit = useCallback((patches: Patch[]) => {
    if (patches.length === 0) return
    setOverlay((prev) => applyPatchesTo(prev, patches, 'forward'))
    setPast((p) => [...p, patches])
    setFuture([])
  }, [])

  const setCell = useCallback(
    (rowId: string, logical: string, value: string) => {
      const prev = overlay.get(rowId)?.get(logical)
      if (prev === value) return
      commit([{ rowId, logical, prev, next: value }])
    },
    [overlay, commit],
  )

  const setCells = useCallback(
    (edits: { rowId: string; logical: string; value: string }[]) => {
      const patches: Patch[] = []
      for (const e of edits) {
        const prev = overlay.get(e.rowId)?.get(e.logical)
        if (prev === e.value) continue
        patches.push({ rowId: e.rowId, logical: e.logical, prev, next: e.value })
      }
      commit(patches)
    },
    [overlay, commit],
  )

  const restoreCell = useCallback(
    (rowId: string, logical: string) => {
      const prev = overlay.get(rowId)?.get(logical)
      if (prev === undefined) return
      commit([{ rowId, logical, prev, next: undefined }])
    },
    [overlay, commit],
  )

  const restoreRow = useCallback(
    (rowId: string) => {
      const rowMap = overlay.get(rowId)
      if (!rowMap || rowMap.size === 0) return
      const patches: Patch[] = [...rowMap.entries()].map(([logical, prev]) => ({
        rowId,
        logical,
        prev,
        next: undefined,
      }))
      commit(patches)
    },
    [overlay, commit],
  )

  /** Restaura solo un subconjunto de columnas de una fila -- "restaurar
   * sección" desde la ficha técnica (p. ej. las 31 parejas Campo/Valor o solo
   * Aplicación/Recomendaciones/Observaciones), sin tocar el resto de la fila. */
  const restoreCells = useCallback(
    (rowId: string, logicals: string[]) => {
      const rowMap = overlay.get(rowId)
      if (!rowMap) return
      const patches: Patch[] = []
      for (const logical of logicals) {
        if (!rowMap.has(logical)) continue
        patches.push({ rowId, logical, prev: rowMap.get(logical), next: undefined })
      }
      commit(patches)
    },
    [overlay, commit],
  )

  const clearAll = useCallback(() => {
    const patches: Patch[] = []
    for (const [rowId, rowMap] of overlay) {
      for (const [logical, prev] of rowMap) patches.push({ rowId, logical, prev, next: undefined })
    }
    commit(patches)
  }, [overlay, commit])

  const undo = useCallback(() => {
    setPast((p) => {
      if (p.length === 0) return p
      const patches = p[p.length - 1]
      setOverlay((ov) => applyPatchesTo(ov, patches, 'backward'))
      setFuture((f) => [patches, ...f])
      return p.slice(0, -1)
    })
  }, [])

  const redo = useCallback(() => {
    setFuture((f) => {
      if (f.length === 0) return f
      const patches = f[0]
      setOverlay((ov) => applyPatchesTo(ov, patches, 'forward'))
      setPast((p) => [...p, patches])
      return f.slice(1)
    })
  }, [])

  const getEffectiveValue = useCallback(
    (rowId: string, logical: string): string => {
      const overlayValue = overlay.get(rowId)?.get(logical)
      if (overlayValue !== undefined) return overlayValue
      const row = rowsById.get(rowId)
      return row?.original[logical] ?? ''
    },
    [overlay, rowsById],
  )

  const getCellState = useCallback(
    (rowId: string, logical: string): CellTipoCambio => {
      const row = rowsById.get(rowId)
      return deriveCellState(row?.original[logical], overlay.get(rowId)?.get(logical))
    },
    [overlay, rowsById],
  )

  const isRowDirty = useCallback((rowId: string) => (overlay.get(rowId)?.size ?? 0) > 0, [overlay])

  const totalChangedCells = useMemo(() => {
    let total = 0
    for (const rowMap of overlay.values()) total += rowMap.size
    return total
  }, [overlay])

  const totalDirtyRows = overlay.size

  return {
    overlay,
    setCell,
    setCells,
    restoreCell,
    restoreRow,
    restoreCells,
    clearAll,
    undo,
    redo,
    canUndo: past.length > 0,
    canRedo: future.length > 0,
    getEffectiveValue,
    getCellState,
    isRowDirty,
    totalChangedCells,
    totalDirtyRows,
  }
}

export type GridEditState = ReturnType<typeof useGridEditState>
