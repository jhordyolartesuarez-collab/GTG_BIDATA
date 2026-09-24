import { useEffect, useRef, useState, type RefObject } from 'react'
import type { GridApi } from 'ag-grid-community'
import { useConfirm } from '../feedback/ConfirmDialog'
import { parseTsvBlock } from './clipboard'
import type { GridEditState } from './useGridEditState'
import type { GridColumnMeta } from '../../utils/gridColumnMapping'
import type { GridRow, PasteSummary } from './types'

const LARGE_PASTE_THRESHOLD = 500

/** Copiar/pegar de rangos + deshacer/rehacer por teclado -- implementado a
 * mano sobre eventos nativos del navegador (copy/paste/keydown) porque
 * AG Grid Community NO incluye RangeSelectionModule/ClipboardModule (son de
 * pago, Enterprise). El pegado nunca interpreta `=`/`+`/`-`/`@` como fórmula
 * -- el texto se usa siempre literal (sección 13/28). */
export function useGridClipboard(
  containerRef: RefObject<HTMLDivElement | null>,
  gridApiRef: RefObject<GridApi | null>,
  rows: GridRow[],
  orderedColumns: GridColumnMeta[],
  editState: GridEditState,
) {
  const [pasteSummary, setPasteSummary] = useState<PasteSummary | null>(null)
  const [blockedRequiredWarning, setBlockedRequiredWarning] = useState<string | null>(null)
  const confirm = useConfirm()

  const rowsRef = useRef(rows)
  const columnsRef = useRef(orderedColumns)
  const editStateRef = useRef(editState)
  useEffect(() => {
    rowsRef.current = rows
    columnsRef.current = orderedColumns
    editStateRef.current = editState
  })

  useEffect(() => {
    const el = containerRef.current
    if (!el) return

    function isEditing() {
      return (gridApiRef.current?.getEditingCells().length ?? 0) > 0
    }

    function handleCopy(e: ClipboardEvent) {
      const api = gridApiRef.current
      if (!api || isEditing()) return
      const focused = api.getFocusedCell()
      if (!focused) return
      const cols = columnsRef.current
      const colIdx = cols.findIndex((c) => c.logical === focused.column.getColId())
      if (colIdx < 0) return
      const rowNode = api.getDisplayedRowAtIndex(focused.rowIndex)
      const row = rowNode?.data as GridRow | undefined
      if (!row) return
      const value = editStateRef.current.getEffectiveValue(row.rowId, cols[colIdx].logical)
      e.clipboardData?.setData('text/plain', value)
      e.preventDefault()
    }

    async function handlePaste(e: ClipboardEvent) {
      const api = gridApiRef.current
      if (!api || isEditing()) return
      const focused = api.getFocusedCell()
      if (!focused) return
      const text = e.clipboardData?.getData('text/plain') ?? ''
      if (!text) return
      e.preventDefault()

      const matrix = parseTsvBlock(text)
      if (matrix.length === 0) return

      const cols = columnsRef.current
      const startColIdx = cols.findIndex((c) => c.logical === focused.column.getColId())
      if (startColIdx < 0) return
      const startRowIndex = focused.rowIndex
      const allRows = rowsRef.current

      const edits: { rowId: string; logical: string; value: string }[] = []
      let ignoredCalculated = 0
      let fueraDeRango = 0
      let blockedRequired = 0

      matrix.forEach((line, r) => {
        const rowIndex = startRowIndex + r
        if (rowIndex >= allRows.length) {
          fueraDeRango += line.length
          return
        }
        const targetRow = allRows[rowIndex]
        line.forEach((cellValue, c) => {
          const colIndex = startColIdx + c
          if (colIndex >= cols.length) {
            fueraDeRango += 1
            return
          }
          const col = cols[colIndex]
          if (col.calculated) {
            ignoredCalculated += 1
            return
          }
          if (col.requerido && cellValue.trim() === '') {
            blockedRequired += 1
            return
          }
          edits.push({ rowId: targetRow.rowId, logical: col.logical, value: cellValue })
        })
      })

      if (edits.length > LARGE_PASTE_THRESHOLD) {
        const proceed = await confirm(`Vas a pegar ${edits.length} celdas. ¿Continuar?`)
        if (!proceed) return
      }

      editStateRef.current.setCells(edits)
      setPasteSummary({
        filas: matrix.length,
        columnas: matrix[0]?.length ?? 0,
        celdasEscritas: edits.length,
        celdasIgnoradasCalculadas: ignoredCalculated,
        celdasFueraDeRango: fueraDeRango,
      })
      setBlockedRequiredWarning(
        blockedRequired > 0
          ? `${blockedRequired} celda(s) de Modelo/SKU no se sobrescribieron porque el pegado las habría dejado vacías.`
          : null,
      )
    }

    function handleKeyDown(e: KeyboardEvent) {
      if (isEditing()) return
      const ctrlOrCmd = e.ctrlKey || e.metaKey
      if (!ctrlOrCmd) return
      if (e.key === 'z' || e.key === 'Z') {
        e.preventDefault()
        if (e.shiftKey) editStateRef.current.redo()
        else editStateRef.current.undo()
      } else if (e.key === 'y' || e.key === 'Y') {
        e.preventDefault()
        editStateRef.current.redo()
      }
    }

    el.addEventListener('copy', handleCopy)
    el.addEventListener('paste', handlePaste)
    el.addEventListener('keydown', handleKeyDown)
    return () => {
      el.removeEventListener('copy', handleCopy)
      el.removeEventListener('paste', handlePaste)
      el.removeEventListener('keydown', handleKeyDown)
    }
  }, [containerRef, gridApiRef, confirm])

  return {
    pasteSummary,
    dismissPasteSummary: () => setPasteSummary(null),
    blockedRequiredWarning,
    dismissBlockedRequiredWarning: () => setBlockedRequiredWarning(null),
  }
}
