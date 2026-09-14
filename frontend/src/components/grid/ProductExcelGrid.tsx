import {
  forwardRef,
  useCallback,
  useEffect,
  useId,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from 'react'
import { AgGridReact } from 'ag-grid-react'
import {
  AllCommunityModule,
  ModuleRegistry,
  themeQuartz,
  type CellClassParams,
  type CellKeyDownEvent,
  type CellMouseDownEvent,
  type CellMouseOverEvent,
  type ColDef,
  type ColGroupDef,
  type FilterChangedEvent,
  type GetRowIdParams,
  type GridApi,
  type GridReadyEvent,
  type IRowNode,
  type ITooltipParams,
  type ColumnHeaderClickedEvent,
} from 'ag-grid-community'
import { buildColumnMeta, type GridColumnMeta } from '../../utils/gridColumnMapping'
import { evaluateCampoValorPairs } from './cellState'
import { useGridEditState } from './useGridEditState'
import { useRangeSelection } from './useRangeSelection'
import { useGridClipboard } from './useGridClipboard'
import {
  loadGridPreferences,
  resetGridPreferences,
  saveGridPreferences,
  type GridColumnPreference,
} from './gridPreferences'
import { ColumnSelectorPanel } from './ColumnSelectorPanel'
import { reportUnsavedChanges } from '../../app/unsavedChanges'
import type { CellErrorInfo, GridMode, GridRow } from './types'
import './ProductExcelGrid.css'

ModuleRegistry.registerModules([AllCommunityModule])

const bdMejoradaGridTheme = themeQuartz.withParams({
  backgroundColor: 'var(--color-surface)',
  foregroundColor: 'var(--color-text)',
  borderColor: 'var(--color-border)',
  chromeBackgroundColor: 'var(--color-bg)',
  headerBackgroundColor: 'var(--color-bg)',
  headerTextColor: 'var(--color-text)',
  headerFontWeight: 600,
  oddRowBackgroundColor: 'var(--color-bg)',
  rowHoverColor: 'var(--color-neutral-bg)',
  selectedRowBackgroundColor: 'var(--color-info-bg)',
  accentColor: 'var(--color-info)',
  fontFamily: 'inherit',
  fontSize: 13,
  spacing: 6,
})

export interface ProductExcelGridHandle {
  focusCell: (rowId: string, logical: string) => void
  /** Fila completa (todas las columnas editables, valor efectivo = editado o
   * original) lista para enviarse tal cual como un elemento de `filas` a
   * POST /api/audit/preview-edit|add|hybrid. */
  getPayloadRows: () => Record<string, string | null>[]
  /** Edición directa desde la ficha técnica (sección 3 del encargo): escribe
   * en el MISMO overlay que ya usa la grilla -- nunca un estado paralelo. */
  setCell: (rowId: string, logical: string, value: string) => void
  /** Igual que `setCell`, pero TODAS las celdas en un solo commit del overlay
   * -- ver `usePrecargarCambiosLocales`: llamar a `setCell` una vez por
   * campo en un loop (varias filas nuevas x varios campos cada una) dispara
   * esa cantidad de re-renders encadenados y a partir de cierto volumen
   * (confirmado con 7 filas nuevas de "Alta desde ZK") tumba la grilla con
   * "Maximum update depth exceeded" (React #185) dentro del recálculo de
   * columnas de AG Grid. Un solo `setCells` es un solo re-render. */
  setCells: (edits: { rowId: string; logical: string; value: string }[]) => void
  restoreCell: (rowId: string, logical: string) => void
  restoreCells: (rowId: string, logicals: string[]) => void
  undo: () => void
  redo: () => void
  canUndo: () => boolean
  canRedo: () => boolean
  getRowChangeCount: (rowId: string) => number
}

export interface ProductExcelGridProps {
  mode: GridMode
  rows: GridRow[]
  /** Encabezados reales en el orden real de Excel (A:CL), tal como los
   * entrega GET /api/metadata/workbook -- NUNCA se reordena esta fuente. */
  columnHeaders: string[]
  storageKey: string
  loading?: boolean
  /** Errores/advertencias que ya devolvió el backend en la última auditoría
   * previa (autoritativos) -- se muestran encima de la validación local. */
  serverIssues?: Map<string, Map<string, CellErrorInfo>>
  onChangeSummary?: (summary: { totalChangedCells: number; totalDirtyRows: number }) => void
  /** Vista previa de ficha técnica (sección 28 del encargo): botón de barra
   * de herramientas que abre la ficha de la fila actualmente enfocada. Nunca
   * una columna del Excel ni parte del payload -- puramente de UI. Ausente
   * = el botón no se muestra (páginas que todavía no integran la vista
   * previa). */
  onOpenTechnicalSheet?: (rowId: string) => void
}

function buildGroupedColumnDefs(meta: GridColumnMeta[]): (ColDef | ColGroupDef)[] {
  const groups: ColGroupDef[] = []
  let current: ColGroupDef | null = null
  for (const col of meta) {
    if (!current || current.groupId !== col.group) {
      current = { headerName: col.group, groupId: col.group, children: [] }
      groups.push(current)
    }
    ;(current.children as ColDef[]).push({
      colId: col.logical,
      field: col.logical,
      headerName: col.header,
      // Ceros iniciales / guiones / acentos nunca deben perderse por una
      // coerción numérica implícita de AG Grid -- todo el contenido es texto.
      cellDataType: 'text',
      editable: !col.calculated,
      minWidth: col.logical === 'modelo' || col.logical === 'sku' ? 140 : 120,
      resizable: true,
    })
  }
  return groups
}

export const ProductExcelGrid = forwardRef<ProductExcelGridHandle, ProductExcelGridProps>(
  function ProductExcelGrid(
    { mode, rows, columnHeaders, storageKey, loading, serverIssues, onChangeSummary, onOpenTechnicalSheet },
    ref,
  ) {
    const containerRef = useRef<HTMLDivElement>(null)
    const gridApiRef = useRef<GridApi | null>(null)
    const [gridApi, setGridApi] = useState<GridApi | null>(null)
    const [selectorOpen, setSelectorOpen] = useState(false)
    const [requiredWarning, setRequiredWarning] = useState<string | null>(null)
    const [confirmClearOpen, setConfirmClearOpen] = useState(false)
    // Aviso de alcance de Ctrl+A (2ª pulsación) -- nunca sustituye a la
    // selección, solo explica qué queda fuera.
    const [scopeNotice, setScopeNotice] = useState<string | null>(null)
    const selectAllPressedRef = useRef(false)
    // Fila actualmente enfocada -- solo para "Ver ficha técnica" (sección 28
    // del encargo); nunca se envía al backend ni forma parte del payload.
    const [focusedRowId, setFocusedRowId] = useState<string | null>(null)
    // Columna enfocada: hasta ahora solo se seguía la fila (para la ficha
    // técnica). Restaurar UNA celda necesita las dos coordenadas.
    const [focusedLogical, setFocusedLogical] = useState<string | null>(null)

    const columnMeta = useMemo(() => buildColumnMeta(columnHeaders), [columnHeaders])

    const [prefs, setPrefs] = useState<GridColumnPreference[]>(() => {
      const stored = loadGridPreferences(storageKey)
      if (stored) return stored.columns
      return columnMeta.map((c) => ({ logical: c.logical, visible: true }))
    })
    const visibleMap = useMemo(() => {
      const m: Record<string, boolean> = {}
      for (const p of prefs) m[p.logical] = p.visible
      return m
    }, [prefs])

    const editState = useGridEditState(rows)
    const editStateRef = useRef(editState)
    useEffect(() => {
      editStateRef.current = editState
    })

    const displayedColumnIds = useMemo(
      () => columnMeta.filter((c) => visibleMap[c.logical] !== false).map((c) => c.logical),
      [columnMeta, visibleMap],
    )
    const rangeSelection = useRangeSelection(displayedColumnIds, rows.length)

    const serverIssuesRef = useRef(serverIssues)
    useEffect(() => {
      serverIssuesRef.current = serverIssues
    })

    useGridClipboard(
      containerRef,
      gridApiRef,
      rows,
      useMemo(
        () => columnMeta.filter((c) => visibleMap[c.logical] !== false),
        [columnMeta, visibleMap],
      ),
      editState,
    )

    // Recalcula las celdas visibles cuando cambia el overlay de edición o la
    // selección de rango -- refreshCells solo toca las filas RENDERIZADAS
    // (virtualización), nunca las 500+ filas completas.
    useEffect(() => {
      gridApi?.refreshCells({ force: true })
    }, [gridApi, editState.overlay, rangeSelection.range])

    useEffect(() => {
      onChangeSummary?.({
        totalChangedCells: editState.totalChangedCells,
        totalDirtyRows: editState.totalDirtyRows,
      })
    }, [editState.totalChangedCells, editState.totalDirtyRows, onChangeSummary])

    // Reporta a la señal global de "cambios locales sin auditar" (sección 27
    // del encargo de la fase PWA) -- un solo punto para las 3 páginas que
    // usan esta grilla (Editar en grilla, Agregar, Híbrido), en vez de
    // repetir la misma lógica en cada una. Se limpia al desmontar.
    const unsavedKey = useId()
    useEffect(() => {
      reportUnsavedChanges(unsavedKey, editState.totalChangedCells > 0)
    }, [unsavedKey, editState.totalChangedCells])
    useEffect(() => () => reportUnsavedChanges(unsavedKey, false), [unsavedKey])

    /** Retroalimentación temprana (no autoritativa) de las 31 parejas
     * Campo/Valor para UNA fila -- sección 16 del encargo. */
    const campoValorIssuesForRow = useCallback((rowId: string) => {
      const pairs = evaluateCampoValorPairs((logical) => editStateRef.current.getEffectiveValue(rowId, logical))
      const byLogical = new Map<string, { bloqueante: boolean; huecoIntermedio: boolean }>()
      for (const p of pairs) {
        if (!p.bloqueante && !p.huecoIntermedio) continue
        byLogical.set(p.campoLogical, { bloqueante: p.bloqueante, huecoIntermedio: p.huecoIntermedio })
        byLogical.set(p.valorLogical, { bloqueante: p.bloqueante, huecoIntermedio: p.huecoIntermedio })
      }
      return byLogical
    }, [])

    // Filtros (sección 19 del encargo): SOLO afectan qué se ve, nunca qué se
    // envía -- getPayloadRows() siempre recorre `rows` completo, no lo que
    // esté filtrado en pantalla. Se implementan con isExternalFilterPresent/
    // doesExternalFilterPass (API nativa de AG Grid Community) para no tener
    // que mantener un segundo array de filas filtradas.
    const [filters, setFilters] = useState({
      texto: '',
      marca: '',
      familia: '',
      subfamilia: '',
      lnegocio: '',
      vigente: '',
      ftweb: '',
      completitud: '' as '' | 'completo' | 'incompleto',
      clasificacion: '',
      soloConErrores: false,
      soloConCambios: false,
    })
    const [visibleCount, setVisibleCount] = useState(rows.length)

    const uniqueValues = useMemo(() => {
      const of = (logical: string) => {
        const set = new Set<string>()
        for (const r of rows) {
          const v = (r.original[logical] ?? '').toString().trim()
          if (v) set.add(v)
        }
        return [...set].sort()
      }
      return { marca: of('marca'), familia: of('familia'), subfamilia: of('subfamilia'), lnegocio: of('lnegocio') }
    }, [rows])

    const isFilterActive =
      !!filters.texto ||
      !!filters.marca ||
      !!filters.familia ||
      !!filters.subfamilia ||
      !!filters.lnegocio ||
      !!filters.vigente ||
      !!filters.ftweb ||
      !!filters.completitud ||
      !!filters.clasificacion ||
      filters.soloConErrores ||
      filters.soloConCambios

    const doesFilterPass = useCallback(
      (row: GridRow): boolean => {
        if (filters.texto) {
          const q = filters.texto.toLowerCase()
          const hay = [row.modelo, row.sku, row.original['descripcion']]
            .filter(Boolean)
            .some((v) => String(v).toLowerCase().includes(q))
          if (!hay) return false
        }
        if (filters.marca && (row.original['marca'] ?? '') !== filters.marca) return false
        if (filters.familia && (row.original['familia'] ?? '') !== filters.familia) return false
        if (filters.subfamilia && (row.original['subfamilia'] ?? '') !== filters.subfamilia) return false
        if (filters.lnegocio && (row.original['lnegocio'] ?? '') !== filters.lnegocio) return false
        if (filters.vigente && editStateRef.current.getEffectiveValue(row.rowId, 'vigente') !== filters.vigente)
          return false
        if (filters.ftweb && editStateRef.current.getEffectiveValue(row.rowId, 'ftweb') !== filters.ftweb)
          return false
        if (filters.completitud) {
          const avance = editStateRef.current.getEffectiveValue(row.rowId, 'avance').trim()
          if (filters.completitud === 'completo' && avance === '') return false
          if (filters.completitud === 'incompleto' && avance !== '') return false
        }
        if (filters.clasificacion && row.clasificacion !== filters.clasificacion) return false
        if (filters.soloConCambios && !editStateRef.current.isRowDirty(row.rowId)) return false
        if (filters.soloConErrores) {
          const serverBloqueante = [...(serverIssuesRef.current?.get(row.rowId)?.values() ?? [])].some(
            (i) => i.bloqueante,
          )
          const localBloqueante = [...campoValorIssuesForRow(row.rowId).values()].some((i) => i.bloqueante)
          if (!serverBloqueante && !localBloqueante) return false
        }
        return true
      },
      [filters, campoValorIssuesForRow],
    )

    useEffect(() => {
      gridApi?.onFilterChanged()
    }, [gridApi, filters, editState.overlay])

    useEffect(() => {
      if (!isFilterActive) setVisibleCount(rows.length)
    }, [rows.length, isFilterActive])

    const clearFilters = useCallback(() => {
      setFilters({
        texto: '',
        marca: '',
        familia: '',
        subfamilia: '',
        lnegocio: '',
        vigente: '',
        ftweb: '',
        completitud: '',
        clasificacion: '',
        soloConErrores: false,
        soloConCambios: false,
      })
    }, [])

    const cellClassForCol = useCallback(
      (params: CellClassParams, col: GridColumnMeta): string[] => {
        const row = params.data as GridRow | undefined
        if (!row) return []
        const classes: string[] = []
        if (col.calculated) {
          classes.push('bd-grid-cell-calculada')
          const calcIssue = serverIssuesRef.current?.get(row.rowId)?.get(col.logical)
          if (calcIssue?.bloqueante) classes.push('bd-grid-cell-error')
          else if (calcIssue) classes.push('bd-grid-cell-advertencia')
          return classes
        }
        const state = editStateRef.current.getCellState(row.rowId, col.logical)
        if (state === 'MODIFICADO') classes.push('bd-grid-cell-modificado')
        else if (state === 'BORRADO') classes.push('bd-grid-cell-borrado')
        else if (state === 'NUEVO_VALOR') classes.push('bd-grid-cell-nuevo')

        const issue = serverIssuesRef.current?.get(row.rowId)?.get(col.logical)
        if (issue?.bloqueante) classes.push('bd-grid-cell-error')
        else if (issue) classes.push('bd-grid-cell-advertencia')
        else if (col.logical.startsWith('campo') || col.logical.startsWith('valor')) {
          const local = campoValorIssuesForRow(row.rowId).get(col.logical)
          if (local?.bloqueante) classes.push('bd-grid-cell-error')
          else if (local?.huecoIntermedio) classes.push('bd-grid-cell-advertencia')
        }

        if (col.requerido) {
          const value = editStateRef.current.getEffectiveValue(row.rowId, col.logical)
          if (value.trim() === '') classes.push('bd-grid-cell-requerido-vacio')
        }

        if (params.node.rowIndex != null) {
          const inRange = rangeSelection.isInRange(params.node.rowIndex, col.logical)
          if (inRange) classes.push('bd-grid-cell-en-rango')
        }
        return classes
      },
      [rangeSelection, campoValorIssuesForRow],
    )

    const tooltipForCol = useCallback(
      (params: ITooltipParams, col: GridColumnMeta): string => {
        const row = params.data as GridRow | undefined
        if (!row) return ''
        if (col.calculated) {
          const calcIssue = serverIssuesRef.current?.get(row.rowId)?.get(col.logical)
          const base = `${col.header}: columna calculada automáticamente por la aplicación.`
          return calcIssue ? `${base} ${calcIssue.bloqueante ? 'Error' : 'Advertencia'}: ${calcIssue.mensaje}` : base
        }
        const state = editStateRef.current.getCellState(row.rowId, col.logical)
        const original = row.original[col.logical] ?? '(vacío)'
        const issue = serverIssuesRef.current?.get(row.rowId)?.get(col.logical)
        const parts: string[] = []
        if (state !== 'SIN_CAMBIO') parts.push(`${state} -- valor original: ${original}`)
        if (issue) parts.push(`${issue.bloqueante ? 'Error' : 'Advertencia'}: ${issue.mensaje}`)
        else {
          const local = campoValorIssuesForRow(row.rowId).get(col.logical)
          if (local?.bloqueante) parts.push('Especificación incompleta: falta su Campo o su Valor pareja.')
          else if (local?.huecoIntermedio) parts.push('Advertencia: hueco intermedio en las especificaciones.')
        }
        return parts.join(' | ')
      },
      [campoValorIssuesForRow],
    )

    const columnDefs = useMemo<(ColDef | ColGroupDef)[]>(() => {
      const groups = buildGroupedColumnDefs(columnMeta)
      for (const group of groups) {
        for (const child of (group as ColGroupDef).children as ColDef[]) {
          const col = columnMeta.find((c) => c.logical === child.colId)!
          child.hide = visibleMap[col.logical] === false
          const pref = prefs.find((p) => p.logical === col.logical)
          if (pref?.width) child.width = pref.width
          child.pinned = pref?.pinned ?? (col.logical === 'modelo' || col.logical === 'sku' ? 'left' : null)
          child.cellClass = (p: CellClassParams) => cellClassForCol(p, col)
          child.tooltipValueGetter = (p: ITooltipParams) => tooltipForCol(p, col)
          child.valueGetter = (p) => {
            const row = p.data as GridRow | undefined
            if (!row) return ''
            return editStateRef.current.getEffectiveValue(row.rowId, col.logical)
          }
          child.valueSetter = (p) => {
            if (col.calculated) return false
            const row = p.data as GridRow | undefined
            if (!row) return false
            const newValue = p.newValue == null ? '' : String(p.newValue)
            if (col.requerido && newValue.trim() === '') {
              setRequiredWarning(`${col.header} no puede quedar vacío -- edición rechazada.`)
              // AG Grid no repinta la celda cuando valueSetter devuelve
              // false (asume que nada cambió) -- se fuerza para que vuelva
              // a mostrar el valor real en vez del texto que se rechazó.
              gridApiRef.current?.refreshCells({
                force: true,
                columns: [col.logical],
                rowNodes: p.node ? [p.node] : undefined,
              })
              return false
            }
            editStateRef.current.setCell(row.rowId, col.logical, newValue)
            return true
          }
        }
      }
      if (mode === 'HYBRID') {
        groups.unshift({
          colId: 'estado_hibrido',
          field: 'clasificacion',
          headerName: 'Estado',
          pinned: 'left',
          editable: false,
          minWidth: 130,
          cellDataType: 'text',
          valueGetter: (p) => (p.data as GridRow | undefined)?.clasificacion ?? '',
        } as ColDef)
      }
      return groups
       
    }, [columnMeta, prefs, visibleMap, mode, cellClassForCol, tooltipForCol])

    const getRowId = useCallback((params: GetRowIdParams) => (params.data as GridRow).rowId, [])

    const onGridReady = useCallback((event: GridReadyEvent) => {
      gridApiRef.current = event.api
      setGridApi(event.api)
    }, [])

    const onCellMouseDown = useCallback(
      (event: CellMouseDownEvent) => {
        if (event.rowIndex == null) return
        rangeSelection.beginDrag(
          { rowIndex: event.rowIndex, colId: event.column.getColId() },
          (event.event as MouseEvent | null)?.shiftKey ?? false,
        )
      },
      [rangeSelection],
    )

    const onCellMouseOver = useCallback(
      (event: CellMouseOverEvent) => {
        if (event.rowIndex == null) return
        if (((event.event as MouseEvent | null)?.buttons ?? 0) !== 1) return
        rangeSelection.dragOver({ rowIndex: event.rowIndex, colId: event.column.getColId() })
      },
      [rangeSelection],
    )

    useEffect(() => {
      function onMouseUp() {
        rangeSelection.endDrag()
      }
      window.addEventListener('mouseup', onMouseUp)
      return () => window.removeEventListener('mouseup', onMouseUp)
    }, [rangeSelection])

    const onCellKeyDown = useCallback(
      (event: CellKeyDownEvent) => {
        const native = event.event as KeyboardEvent | null
        if (!native) return
        const row = event.data as GridRow | undefined
        if (!row) return
        const colId = event.column.getColId()
        const col = columnMeta.find((c) => c.logical === colId)

        const ctrlOrCmd = native.ctrlKey || native.metaKey
        const editando = (gridApiRef.current?.getEditingCells().length ?? 0) > 0

        // Ctrl+A -- alcance EXPLÍCITO (sección 15 del encargo).
        //
        // 1ª pulsación: todas las filas MOSTRADAS por todas las columnas
        // visibles. 2ª: el mismo alcance, más un aviso que dice cuántas filas
        // y columnas quedan fuera. No amplía la selección a lo oculto a
        // propósito: seleccionar filas que el filtro esconde permitiría
        // borrarlas sin verlas. Para incluirlas hay que quitar el filtro.
        if (ctrlOrCmd && (native.key === 'a' || native.key === 'A') && !editando) {
          native.preventDefault()
          const ocultasPorFiltro = rows.length - visibleCount
          const columnasOcultas = columnMeta.length - displayedColumnIds.length
          if (selectAllPressedRef.current) {
            setScopeNotice(
              ocultasPorFiltro > 0 || columnasOcultas > 0
                ? `Seleccionadas las ${visibleCount} fila(s) y ${displayedColumnIds.length} columna(s) a la vista. ` +
                  `Quedan fuera ${ocultasPorFiltro} fila(s) ocultas por el filtro y ${columnasOcultas} columna(s) ocultas; ` +
                  'quítalos para incluirlas.'
                : `Seleccionado todo: ${visibleCount} fila(s) × ${displayedColumnIds.length} columna(s). No hay nada oculto.`,
            )
          } else {
            rangeSelection.selectAll(visibleCount)
            selectAllPressedRef.current = true
          }
          return
        }
        // Los MODIFICADORES no cuentan como "otra tecla": pulsar Ctrl emite
        // su propio keydown antes que el de la letra, así que resetear aquí sin
        // filtrar hacía que la segunda pulsación de Ctrl+A nunca se detectara.
        if (!['Control', 'Shift', 'Alt', 'Meta'].includes(native.key)) {
          selectAllPressedRef.current = false
        }

        // Escape cancela la SELECCIÓN. Si hay una celda en edición, no se
        // intercepta: AG Grid ya usa Escape para cancelar la edición, y
        // robárselo dejaría sin salida al editor.
        if (native.key === 'Escape' && !editando) {
          native.preventDefault()
          rangeSelection.clearSelection()
          setScopeNotice(null)
          return
        }

        if (native.shiftKey && native.key.startsWith('Arrow')) {
          const delta =
            native.key === 'ArrowDown'
              ? { rows: 1 }
              : native.key === 'ArrowUp'
                ? { rows: -1 }
                : native.key === 'ArrowLeft'
                  ? { cols: -1 }
                  : native.key === 'ArrowRight'
                    ? { cols: 1 }
                    : {}
          rangeSelection.extendWithKeyboard(delta)
          return
        }

        if (native.key === 'Delete' || native.key === 'Backspace') {
          const editing = (gridApiRef.current?.getEditingCells().length ?? 0) > 0
          if (editing) return
          native.preventDefault()
          const range = rangeSelection.range
          const targets: { rowId: string; logical: string }[] = []
          if (range && (range.startRow !== range.endRow || range.startCol !== range.endCol)) {
            for (let r = range.startRow; r <= range.endRow; r++) {
              const node = gridApiRef.current?.getDisplayedRowAtIndex(r)
              const rowData = node?.data as GridRow | undefined
              if (!rowData) continue
              for (let c = range.startCol; c <= range.endCol; c++) {
                const logical = displayedColumnIds[c]
                targets.push({ rowId: rowData.rowId, logical })
              }
            }
          } else if (col) {
            targets.push({ rowId: row.rowId, logical: col.logical })
          }

          const blockedRequired: string[] = []
          const edits: { rowId: string; logical: string; value: string }[] = []
          for (const t of targets) {
            const meta = columnMeta.find((c) => c.logical === t.logical)
            if (!meta || meta.calculated) continue
            if (meta.requerido) {
              blockedRequired.push(meta.header)
              continue
            }
            edits.push({ rowId: t.rowId, logical: t.logical, value: '' })
          }
          editStateRef.current.setCells(edits)
          if (blockedRequired.length > 0) {
            setRequiredWarning(`No se borraron: ${blockedRequired.join(', ')} (Modelo/SKU no pueden quedar vacíos).`)
          }
        }
      },
      [columnMeta, rangeSelection, displayedColumnIds, rows.length, visibleCount],
    )

    /** Clic en el encabezado -> selecciona la columna VISIBLE completa
     * (sección 15). `columnHeaderClicked` es un evento público de AG Grid
     * Community: no hace falta un headerComponent propio ni nada de
     * Enterprise. Las columnas calculadas también pueden seleccionarse --
     * para copiarlas--, pero la edición y el borrado las siguen ignorando. */
    const onColumnHeaderClicked = useCallback(
      // `column` puede ser una columna o un GRUPO de columnas (ag-grid 36).
      // Un grupo no tiene `getColId`, asi que se comprueba antes de llamarlo.
      (event: ColumnHeaderClickedEvent) => {
        const columna = event.column
        const colId = columna && 'getColId' in columna ? columna.getColId() : undefined
        if (!colId) return
        rangeSelection.selectColumn(colId, visibleCount)
      },
      [rangeSelection, visibleCount],
    )

    /** Copia el valor de la celda superior izquierda del rango al resto de la
     * selección. NO es una fórmula ni un relleno de series: es "aplicar este
     * valor a estas celdas", en UNA sola operación de deshacer.
     * Las columnas calculadas y Modelo/SKU se saltan, igual que al borrar. */
    const aplicarValorASeleccion = useCallback(() => {
      const range = rangeSelection.range
      const api = gridApiRef.current
      if (!range || !api) return

      const origenRow = api.getDisplayedRowAtIndex(range.startRow)?.data as GridRow | undefined
      const origenLogical = displayedColumnIds[range.startCol]
      if (!origenRow || !origenLogical) return
      const valor = editStateRef.current.getEffectiveValue(origenRow.rowId, origenLogical)

      const edits: { rowId: string; logical: string; value: string }[] = []
      const bloqueadas: string[] = []
      for (let r = range.startRow; r <= range.endRow; r++) {
        const fila = api.getDisplayedRowAtIndex(r)?.data as GridRow | undefined
        if (!fila) continue
        for (let c = range.startCol; c <= range.endCol; c++) {
          const logical = displayedColumnIds[c]
          const meta = columnMeta.find((m) => m.logical === logical)
          if (!meta || meta.calculated) continue
          if (meta.requerido && !valor.trim()) {
            bloqueadas.push(meta.header)
            continue
          }
          edits.push({ rowId: fila.rowId, logical, value: valor })
        }
      }
      editStateRef.current.setCells(edits)
      setRequiredWarning(
        bloqueadas.length > 0
          ? `No se aplicó a: ${[...new Set(bloqueadas)].join(', ')} (Modelo/SKU no pueden quedar vacíos).`
          : null,
      )
    }, [rangeSelection, displayedColumnIds, columnMeta])

    // Habilitación de "Restaurar celda"/"Restaurar fila": solo tienen sentido
    // sobre algo que de verdad se modificó localmente.
    const celdaEnfocadaModificada =
      !!focusedRowId && !!focusedLogical && !!editState.overlay.get(focusedRowId)?.has(focusedLogical)
    const filaEnfocadaModificada = !!focusedRowId && editState.isRowDirty(focusedRowId)

    const togglePinnedColumn = useCallback((logical: string) => {
      setPrefs((prev) => {
        const existing = prev.find((p) => p.logical === logical)
        const nextPinned: 'left' | null = existing?.pinned === 'left' ? null : 'left'
        const rest = prev.filter((p) => p.logical !== logical)
        return [...rest, { logical, visible: existing?.visible ?? true, width: existing?.width, pinned: nextPinned }]
      })
    }, [])

    useEffect(() => {
      saveGridPreferences(storageKey, { columns: prefs })
    }, [storageKey, prefs])

    const toggleColumnVisible = useCallback((logical: string) => {
      setPrefs((prev) => {
        const existing = prev.find((p) => p.logical === logical)
        const rest = prev.filter((p) => p.logical !== logical)
        return [...rest, { logical, visible: existing ? !existing.visible : false, width: existing?.width, pinned: existing?.pinned }]
      })
    }, [])

    const resetView = useCallback(() => {
      resetGridPreferences(storageKey)
      setPrefs(columnMeta.map((c) => ({ logical: c.logical, visible: true })))
    }, [storageKey, columnMeta])

    useImperativeHandle(
      ref,
      () => ({
        focusCell: (rowId, logical) => {
          const api = gridApiRef.current
          if (!api) return
          let rowIndex: number | null = null
          api.forEachNodeAfterFilterAndSort((node, index) => {
            if ((node.data as GridRow | undefined)?.rowId === rowId) rowIndex = index
          })
          if (rowIndex === null) return
          api.ensureIndexVisible(rowIndex, 'middle')
          api.ensureColumnVisible(logical)
          api.setFocusedCell(rowIndex, logical)
          rangeSelection.clearSelection({ rowIndex, colId: logical })
          // Resaltado temporal al navegar hacia una celda (encargo, sección
          // "AG GRID"): API nativa de AG Grid, un solo destello de fondo en
          // la celda de destino -- nada de transform ni animación del
          // contenedor. Nunca se reimplementa esto a mano.
          const node = api.getDisplayedRowAtIndex(rowIndex)
          if (node) api.flashCells({ rowNodes: [node], columns: [logical] })
        },
        getPayloadRows: () => {
          return rows.map((row) => {
            const payload: Record<string, string | null> = { modelo: row.modelo, sku: row.sku }
            for (const col of columnMeta) {
              if (col.calculated) continue
              payload[col.logical] = editStateRef.current.getEffectiveValue(row.rowId, col.logical) || null
            }
            return payload
          })
        },
        setCell: (rowId, logical, value) => editStateRef.current.setCell(rowId, logical, value),
        setCells: (edits) => editStateRef.current.setCells(edits),
        restoreCell: (rowId, logical) => editStateRef.current.restoreCell(rowId, logical),
        restoreCells: (rowId, logicals) => editStateRef.current.restoreCells(rowId, logicals),
        undo: () => editStateRef.current.undo(),
        redo: () => editStateRef.current.redo(),
        canUndo: () => editStateRef.current.canUndo,
        canRedo: () => editStateRef.current.canRedo,
        getRowChangeCount: (rowId) => editStateRef.current.overlay.get(rowId)?.size ?? 0,
      }),
      [rows, columnMeta, rangeSelection],
    )

    return (
      <div className="space-y-2">
        <div className="bd-grid-toolbar">
          <span className="text-sm font-medium">
            {editState.totalDirtyRows} fila(s) con cambios · {editState.totalChangedCells} celda(s)
          </span>
          <button type="button" onClick={editState.undo} disabled={!editState.canUndo}>
            ↶ Deshacer
          </button>
          <button type="button" onClick={editState.redo} disabled={!editState.canRedo}>
            ↷ Rehacer
          </button>
          <button
            type="button"
            disabled={!celdaEnfocadaModificada}
            onClick={() => {
              if (focusedRowId && focusedLogical) editState.restoreCell(focusedRowId, focusedLogical)
            }}
            title="Devuelve esta celda a su valor original"
          >
            Restaurar celda
          </button>
          <button
            type="button"
            disabled={!filaEnfocadaModificada}
            onClick={() => {
              if (focusedRowId) editState.restoreRow(focusedRowId)
            }}
            title="Devuelve todas las celdas de esta fila a su valor original"
          >
            Restaurar fila
          </button>
          <button
            type="button"
            disabled={!rangeSelection.isMultiCell}
            onClick={aplicarValorASeleccion}
            title="Copia el valor de la celda superior izquierda al resto de la selección. No es una fórmula."
          >
            Aplicar valor a selección
          </button>
          <button
            type="button"
            disabled={editState.totalDirtyRows === 0}
            onClick={() => setConfirmClearOpen(true)}
          >
            Descartar todos los cambios
          </button>
          {onOpenTechnicalSheet && (
            <button
              type="button"
              disabled={!focusedRowId}
              onClick={() => focusedRowId && onOpenTechnicalSheet(focusedRowId)}
              title={focusedRowId ? undefined : 'Selecciona una celda de la fila que quieres ver'}
            >
              Ver ficha técnica
            </button>
          )}
          <div className="relative ml-auto">
            <button type="button" onClick={() => setSelectorOpen((v) => !v)} aria-expanded={selectorOpen}>
              Columnas ▾
            </button>
            {selectorOpen && (
              <ColumnSelectorPanel
                columns={columnMeta}
                visible={visibleMap}
                pinned={Object.fromEntries(prefs.map((p) => [p.logical, p.pinned === 'left']))}
                onToggle={toggleColumnVisible}
                onTogglePin={togglePinnedColumn}
                onReset={resetView}
                onClose={() => setSelectorOpen(false)}
              />
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 rounded-b-lg border border-t-0 border-[var(--color-border)] bg-[var(--color-surface)] p-2 text-sm">
          <input
            value={filters.texto}
            onChange={(e) => setFilters((f) => ({ ...f, texto: e.target.value }))}
            placeholder="Buscar Modelo/SKU/Descripción…"
            aria-label="Buscar en la grilla"
            className="w-48 rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
          />
          <select
            aria-label="Filtrar por marca"
            value={filters.marca}
            onChange={(e) => setFilters((f) => ({ ...f, marca: e.target.value }))}
            className="rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
          >
            <option value="">Marca (todas)</option>
            {uniqueValues.marca.map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
          <select
            aria-label="Filtrar por familia"
            value={filters.familia}
            onChange={(e) => setFilters((f) => ({ ...f, familia: e.target.value }))}
            className="rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
          >
            <option value="">Familia (todas)</option>
            {uniqueValues.familia.map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
          <select
            aria-label="Filtrar por línea de negocio"
            value={filters.lnegocio}
            onChange={(e) => setFilters((f) => ({ ...f, lnegocio: e.target.value }))}
            className="rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
          >
            <option value="">L. Negocio (todas)</option>
            {uniqueValues.lnegocio.map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
          <select
            aria-label="Filtrar por VIGENTE"
            value={filters.vigente}
            onChange={(e) => setFilters((f) => ({ ...f, vigente: e.target.value }))}
            className="rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
          >
            <option value="">VIGENTE (todos)</option>
            <option value="VIGENTE">VIGENTE</option>
            <option value="DESCONTINUADO">DESCONTINUADO</option>
          </select>
          <select
            aria-label="Filtrar por completitud"
            value={filters.completitud}
            onChange={(e) => setFilters((f) => ({ ...f, completitud: e.target.value as '' | 'completo' | 'incompleto' }))}
            className="rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
          >
            <option value="">AVANCE (todos)</option>
            <option value="completo">Completo</option>
            <option value="incompleto">Incompleto</option>
          </select>
          {mode === 'HYBRID' && (
            <select
              aria-label="Filtrar por estado híbrido"
              value={filters.clasificacion}
              onChange={(e) => setFilters((f) => ({ ...f, clasificacion: e.target.value }))}
              className="rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
            >
              <option value="">Estado (todos)</option>
              <option value="EXISTENTE">Existente</option>
              <option value="NUEVO">Nuevo</option>
              <option value="CONFLICTIVO">Conflictivo</option>
              <option value="DUPLICADO_EN_CARGA">Duplicado en carga</option>
              <option value="INVALIDO">Inválido</option>
              <option value="SIN_CAMBIOS">Sin cambios</option>
            </select>
          )}
          <label className="flex items-center gap-1">
            <input
              type="checkbox"
              checked={filters.soloConErrores}
              onChange={(e) => setFilters((f) => ({ ...f, soloConErrores: e.target.checked }))}
            />
            Con errores
          </label>
          <label className="flex items-center gap-1">
            <input
              type="checkbox"
              checked={filters.soloConCambios}
              onChange={(e) => setFilters((f) => ({ ...f, soloConCambios: e.target.checked }))}
            />
            Con cambios locales
          </label>
          {isFilterActive && (
            <button type="button" onClick={clearFilters} className="text-xs underline">
              Limpiar filtros
            </button>
          )}
          <span className="ml-auto text-xs text-[var(--color-text-muted)]">
            {visibleCount} de {rows.length} fila(s) visibles
          </span>
        </div>

        {rangeSelection.range && (
          <p className="text-xs text-[var(--color-text-muted)]" aria-live="polite">
            Selección:{' '}
            <strong>
              {rangeSelection.range.endRow - rangeSelection.range.startRow + 1} fila(s) ×{' '}
              {rangeSelection.range.endCol - rangeSelection.range.startCol + 1} columna(s)
            </strong>{' '}
            ({rangeSelection.cellCount.toLocaleString('es')} celda(s)) · Escape para cancelar
          </p>
        )}

        {scopeNotice && (
          <div className="rounded-md border border-[var(--color-info)] bg-[var(--color-info-bg)] p-2 text-sm" role="status">
            {scopeNotice}
            <button type="button" className="ml-2 underline" onClick={() => setScopeNotice(null)}>
              Entendido
            </button>
          </div>
        )}

        {requiredWarning && (
          <div role="alert" className="rounded-md bg-[var(--color-danger-bg)] p-2 text-sm text-[var(--color-danger)]">
            {requiredWarning}
            <button type="button" className="ml-2 underline" onClick={() => setRequiredWarning(null)}>
              Cerrar
            </button>
          </div>
        )}

        {confirmClearOpen && (
          <div role="alertdialog" aria-label="Confirmar descarte de cambios" className="rounded-md border border-[var(--color-danger)] bg-[var(--color-danger-bg)] p-3 text-sm">
            <p>¿Descartar los {editState.totalChangedCells} cambio(s) locales de esta sesión? No se puede deshacer después de confirmar.</p>
            <div className="mt-2 flex gap-2">
              <button
                type="button"
                className="rounded-md bg-[var(--color-danger)] px-3 py-1.5 font-medium text-white"
                onClick={() => {
                  editState.clearAll()
                  setConfirmClearOpen(false)
                }}
              >
                Sí, descartar
              </button>
              <button type="button" className="rounded-md border border-[var(--color-border)] px-3 py-1.5" onClick={() => setConfirmClearOpen(false)}>
                Cancelar
              </button>
            </div>
          </div>
        )}

        <div ref={containerRef} className="bd-grid-container" style={{ height: 480, width: '100%' }}>
          <AgGridReact
            theme={bdMejoradaGridTheme}
            rowData={rows}
            columnDefs={columnDefs}
            getRowId={getRowId}
            loading={loading}
            onGridReady={onGridReady}
            onColumnHeaderClicked={onColumnHeaderClicked}
            onCellMouseDown={onCellMouseDown}
            onCellMouseOver={onCellMouseOver}
            onCellKeyDown={onCellKeyDown}
            isExternalFilterPresent={() => isFilterActive}
            doesExternalFilterPass={(node: IRowNode) => doesFilterPass(node.data as GridRow)}
            onFilterChanged={(e: FilterChangedEvent) => setVisibleCount(e.api.getDisplayedRowCount())}
            stopEditingWhenCellsLoseFocus
            suppressExcelExport
            suppressCsvExport
            rowBuffer={20}
            animateRows={false}
            headerHeight={32}
            groupHeaderHeight={28}
            rowHeight={32}
            ensureDomOrder
            onCellFocused={(e) => {
              if (e.rowIndex == null || !e.column || typeof e.column === 'string') return
              rangeSelection.clearSelection({ rowIndex: e.rowIndex, colId: e.column.getColId() })
              const node = gridApiRef.current?.getDisplayedRowAtIndex(e.rowIndex)
              const rowId = (node?.data as GridRow | undefined)?.rowId
              if (rowId) setFocusedRowId(rowId)
              setFocusedLogical(e.column.getColId())
            }}
          />
        </div>
        <p className="text-xs text-[var(--color-text-muted)]">
          {editState.totalDirtyRows > 0
            ? `${editState.totalDirtyRows} fila(s) modificadas localmente -- nada se ha guardado en el Excel.`
            : 'Sin cambios locales pendientes.'}
        </p>
      </div>
    )
  },
)
