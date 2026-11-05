import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useCallback, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import * as auditApi from '../../api/audit'
import * as metadataApi from '../../api/metadata'
import { useAuth } from '../auth/AuthContext'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { TsvPasteForm } from '../../components/audit/TsvPasteForm'
import { ImportPanel } from '../../components/export/ImportPanel'
import { AuditPreviewPanel } from '../../components/audit/AuditPreviewPanel'
import { DryRunPanel } from '../../components/audit/DryRunPanel'
import { ProductExcelGrid, type ProductExcelGridHandle } from '../../components/grid/ProductExcelGrid'
import { buildServerIssuesFromPreview, pastedRowToGridRow } from '../../components/grid/gridRowBuilders'
import { TechnicalSheetPreview, type TechnicalSheetPreviewProduct } from '../../components/technical-sheet/TechnicalSheetPreview'
import { buildTechnicalSheetData } from '../../utils/technicalSheetMapping'
import type { ClasificacionHibrida, ColumnChange, ProductAuditDetail } from '../../types/api'

const CATEGORIAS: { value: ClasificacionHibrida | 'TODOS'; label: string }[] = [
  { value: 'TODOS', label: 'Todas' },
  { value: 'EXISTENTE', label: 'Existente' },
  { value: 'NUEVO', label: 'Nuevo' },
  { value: 'CONFLICTIVO', label: 'Conflictivo' },
  { value: 'DUPLICADO_EN_CARGA', label: 'Duplicado en carga' },
  { value: 'INVALIDO', label: 'Inválido' },
  { value: 'SIN_CAMBIOS', label: 'Sin cambios' },
]

export function HybridPage() {
  useDocumentTitle('Modo híbrido')
  const { user } = useAuth()
  const gridRef = useRef<ProductExcelGridHandle>(null)
  const [filtro, setFiltro] = useState<ClasificacionHibrida | 'TODOS'>('TODOS')
  const [parsedRows, setParsedRows] = useState<Record<string, string | null>[]>([])
  const [changeSummary, setChangeSummary] = useState({ totalChangedCells: 0, totalDirtyRows: 0 })

  const metadataQuery = useQuery({
    queryKey: ['metadata', 'workbook'],
    queryFn: ({ signal }) => metadataApi.obtenerWorkbookMetadata(signal),
    enabled: parsedRows.length > 0,
  })

  const previewMutation = useMutation({
    mutationFn: (textoPegado: string) =>
      auditApi.previewHybrid({ texto_pegado: textoPegado, usuario: user?.username ?? 'desconocido' }),
  })

  const baseRows = useMemo(() => parsedRows.map((r, i) => pastedRowToGridRow(r, i)), [parsedRows])

  // Un solo camino para las filas: vengan de la grilla o de un XLSX
  // reimportado, entran por el MISMO preview-hybrid. Si hubiera dos mutaciones
  // acabarian divergiendo, que es justo lo que la seccion pide evitar.
  const gridPreviewMutation = useMutation({
    mutationFn: (filas?: Record<string, string | null>[]) =>
      auditApi.previewHybrid({
        filas: filas ?? gridRef.current?.getPayloadRows() ?? [],
        usuario: user?.username ?? 'desconocido',
      }),
  })

  // Las filas resueltas de la reimportacion se vuelcan en `parsedRows`, el
  // MISMO estado que llena el texto pegado: a partir de aqui la grilla, la
  // auditoria previa y el dry-run no distinguen de donde vino el lote.
  function recibirFilasImportadas(filas: Record<string, string | null>[]) {
    setParsedRows(filas)
    gridPreviewMutation.mutate(filas)
  }

  // Enriquece cada fila con su clasificación real (EXISTENTE/NUEVO/...) una
  // vez que el backend la calculó -- nunca se decide en el frontend
  // (sección 22: "No permitas modificar el estado manualmente").
  const rows = useMemo(() => {
    if (!gridPreviewMutation.data) return baseRows
    const clasificacionPorIndice = new Map(
      gridPreviewMutation.data.data.detalle.map((d) => [d.indice_original - 1, d.clasificacion]),
    )
    return baseRows.map((r, i) => ({ ...r, clasificacion: clasificacionPorIndice.get(i) }))
  }, [baseRows, gridPreviewMutation.data])

  const serverIssues = useMemo(
    () => (gridPreviewMutation.data ? buildServerIssuesFromPreview(gridPreviewMutation.data.data, rows) : undefined),
    [gridPreviewMutation.data, rows],
  )

  const previewFiltrado = useMemo(() => {
    if (!previewMutation.data) return null
    if (filtro === 'TODOS') return previewMutation.data.data
    return {
      ...previewMutation.data.data,
      detalle: previewMutation.data.data.detalle.filter((d) => d.clasificacion === filtro),
    }
  }, [previewMutation.data, filtro])

  const puedeGuardarse = previewMutation.data?.data.resumen.puede_guardarse ?? false

  function handleFocusChange(detail: ProductAuditDetail, cambio?: ColumnChange) {
    const row = rows[detail.indice_original - 1]
    if (!row) return
    gridRef.current?.focusCell(row.rowId, cambio?.columna ?? 'modelo')
  }

  // rowId -> errores/advertencias ya calculados por el servidor (sección 30:
  // conflictivos/inválidos deben poder abrirse pero mostrando la capa de
  // advertencia, nunca presentados como listos para guardar).
  const issuesPorFila = useMemo(() => {
    const map = new Map<string, { errores: string[]; advertencias: string[] }>()
    if (!gridPreviewMutation.data) return map
    for (const detail of gridPreviewMutation.data.data.detalle) {
      const row = rows[detail.indice_original - 1]
      if (!row) continue
      map.set(row.rowId, { errores: detail.errores, advertencias: detail.advertencias })
    }
    return map
  }, [gridPreviewMutation.data, rows])

  // rowId en previsualización, o null si está cerrada. `previewProductos` se
  // reconstruye en manejadores de evento (abrir / `onChangeSummary`), nunca
  // en un efecto ni durante el render -- `gridRef.current` es un handle
  // imperativo (react-hooks/refs, react-hooks/set-state-in-effect). Como
  // `onChangeSummary` ya dispara en cada edición -- de la grilla o de la
  // ficha, que escribe en el MISMO overlay vía `gridRef` -- ambas quedan
  // sincronizadas en las dos direcciones (sección 3 del encargo).
  const [previewRowId, setPreviewRowId] = useState<string | null>(null)
  const [previewProductos, setPreviewProductos] = useState<TechnicalSheetPreviewProduct[]>([])

  // useCallback: ver el comentario equivalente en EditGridPage.tsx -- una
  // identidad nueva en cada render de `handleChangeSummary` reactivaba en
  // bucle el efecto interno de ProductExcelGrid ("Maximum update depth
  // exceeded", defecto real encontrado al probar en navegador).
  const buildPreviewProductos = useCallback((): TechnicalSheetPreviewProduct[] => {
    const payloadRows = gridRef.current?.getPayloadRows() ?? []
    return rows.map((row, i) => {
      const issues = issuesPorFila.get(row.rowId)
      const clasificacion = row.clasificacion ? ` (${row.clasificacion})` : ''
      return {
        id: row.rowId,
        etiqueta: `${row.modelo ?? '(sin Modelo)'} / ${row.sku ?? '(sin SKU)'}${clasificacion}`,
        actual: buildTechnicalSheetData((l) => row.original[l]),
        propuesta: buildTechnicalSheetData((l) => payloadRows[i]?.[l]),
        errores: issues?.errores,
        advertencias: issues?.advertencias,
        edicion: {
          onEditField: (logical: string, value: string) => gridRef.current?.setCell(row.rowId, logical, value),
          onRestoreField: (logical: string) => gridRef.current?.restoreCell(row.rowId, logical),
          onRestoreFields: (logicals: string[]) => gridRef.current?.restoreCells(row.rowId, logicals),
          onUndo: () => gridRef.current?.undo(),
          onRedo: () => gridRef.current?.redo(),
          canUndo: gridRef.current?.canUndo() ?? false,
          canRedo: gridRef.current?.canRedo() ?? false,
          cambiosPendientes: gridRef.current?.getRowChangeCount(row.rowId) ?? 0,
        },
      }
    })
  }, [rows, issuesPorFila])

  const previewIndiceInicial = useMemo(() => {
    const idx = rows.findIndex((r) => r.rowId === previewRowId)
    return idx >= 0 ? idx : 0
  }, [rows, previewRowId])

  function abrirFichaTecnica(rowId: string) {
    setPreviewRowId(rowId)
    setPreviewProductos(buildPreviewProductos())
  }

  const handleChangeSummary = useCallback(
    (summary: { totalChangedCells: number; totalDirtyRows: number }) => {
      setChangeSummary(summary)
      if (previewRowId !== null) setPreviewProductos(buildPreviewProductos())
    },
    [previewRowId, buildPreviewProductos],
  )

  function handlePreviewFocusField(productoId: string, numero: number) {
    setPreviewRowId(null)
    gridRef.current?.focusCell(productoId, `campo${numero}`)
  }

  return (
    <div className="space-y-4">
      <h1 className="page-title">Modo híbrido</h1>
      <p className="text-sm text-[var(--color-text-muted)]">
        Pega una tabla que puede contener productos existentes, nuevos, conflictivos o duplicados dentro del
        mismo lote. No se podrá continuar si la operación queda bloqueada.
      </p>

      <ImportPanel
        onFilasResueltas={recibirFilasImportadas}
        onIrACelda={(modelo, columna) => {
          const fila = rows.find((r) => r.modelo === modelo)
          if (fila) gridRef.current?.focusCell(fila.rowId, columna)
        }}
      />

      <TsvPasteForm
        title="Pegar tabla mixta"
        hint="Cada fila se clasifica automáticamente: EXISTENTE, NUEVO, CONFLICTIVO, DUPLICADO EN CARGA, INVÁLIDO o SIN CAMBIOS."
        generando={previewMutation.isPending}
        onGenerarAuditoria={(texto) => previewMutation.mutate(texto)}
        onFilasParsed={setParsedRows}
      />

      {previewMutation.isError && <ErrorBanner error={previewMutation.error} />}

      {previewMutation.data && (
        <>
          {!puedeGuardarse && (
            <div
              role="alert"
              className="rounded-md bg-[var(--color-danger-bg)] p-3 text-sm text-[var(--color-danger)]"
            >
              Esta carga tiene registros bloqueantes (conflictivos, duplicados o inválidos) -- no se puede
              continuar hasta resolverlos.
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="filtro-clasificacion" className="text-sm font-medium">
              Filtrar por categoría
            </label>
            <select
              id="filtro-clasificacion"
              value={filtro}
              onChange={(e) => setFiltro(e.target.value as ClasificacionHibrida | 'TODOS')}
              className="input-field text-sm"
            >
              {CATEGORIAS.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>

          {previewFiltrado && <AuditPreviewPanel preview={previewFiltrado} />}
          <DryRunPanel
            previewId={previewMutation.data.previewId}
            puedeGuardarse={puedeGuardarse}
            requiereRevision={previewMutation.data.data.resumen.requiere_revision}
            productos={previewMutation.data.data.resumen.total_recibidos}
            celdas={previewMutation.data.data.resumen.celdas_modificadas}
          />
        </>
      )}

      {parsedRows.length > 0 && (
        <div className="space-y-4 border-t border-[var(--color-border)] pt-4">
          <h2 className="font-semibold">Corregir en grilla ({parsedRows.length} fila(s) analizadas)</h2>
          <p className="text-sm text-[var(--color-text-muted)]">
            La columna "Estado" (EXISTENTE/NUEVO/CONFLICTIVO/…) aparece después de generar la auditoría desde
            la grilla -- no se puede editar manualmente, la clasifica siempre el servidor.
          </p>

          {metadataQuery.isLoading && <LoadingBlock label="Cargando estructura de columnas…" />}

          {metadataQuery.data && (
            <>
              <div className="card-surface text-sm md:hidden">
                La grilla de 90 columnas requiere una pantalla más ancha. En celular, usa el botón "Generar
                auditoría previa" de arriba con el texto pegado directamente.
              </div>
              <div className="hidden md:block">
                <ProductExcelGrid
                  ref={gridRef}
                  mode="HYBRID"
                  rows={rows}
                  columnHeaders={metadataQuery.data.encabezados}
                  storageKey="hibrido"
                  serverIssues={serverIssues}
                  onChangeSummary={handleChangeSummary}
                  onOpenTechnicalSheet={abrirFichaTecnica}
                />
              </div>

              <div className="hidden justify-end md:flex">
                <button
                  type="button"
                  disabled={gridPreviewMutation.isPending}
                  onClick={() => gridPreviewMutation.mutate(undefined)}
                  aria-busy={gridPreviewMutation.isPending}
                  className="btn-primary"
                >
                  {gridPreviewMutation.isPending ? 'Generando auditoría…' : 'Generar auditoría previa desde la grilla'}
                </button>
              </div>

            </>
          )}
        </div>
      )}

      {/* La auditoria del lote de filas vive FUERA del bloque de la grilla: un
          lote reimportado desde el celular no tiene grilla y aun asi necesita
          ver su auditoria previa y su dry-run. Antes colgaba de
          `metadataQuery.data`, asi que en 390x844 no aparecia nunca. */}
      {gridPreviewMutation.isError && <ErrorBanner error={gridPreviewMutation.error} />}

      {gridPreviewMutation.data && (
        <>
          <AuditPreviewPanel
            preview={gridPreviewMutation.data.data}
            onFocusChange={handleFocusChange}
            onViewTechnicalSheet={(detail) => {
              const row = rows[detail.indice_original - 1]
              if (row) abrirFichaTecnica(row.rowId)
            }}
          />
          <DryRunPanel
            previewId={gridPreviewMutation.data.previewId}
            puedeGuardarse={gridPreviewMutation.data.data.resumen.puede_guardarse}
            requiereRevision={gridPreviewMutation.data.data.resumen.requiere_revision}
            productos={gridPreviewMutation.data.data.resumen.total_recibidos}
            celdas={gridPreviewMutation.data.data.resumen.celdas_modificadas}
          />
        </>
      )}
      <p className="text-xs text-[var(--color-text-muted)]">
        {changeSummary.totalChangedCells > 0 &&
          `${changeSummary.totalDirtyRows} fila(s) editadas en la grilla desde el pegado original.`}
      </p>

      {previewRowId !== null && previewProductos.length > 0 && (
        <TechnicalSheetPreview
          productos={previewProductos}
          indiceInicial={previewIndiceInicial}
          vistaInicial="PROPUESTA"
          onClose={() => setPreviewRowId(null)}
          onFocusField={handlePreviewFocusField}
        />
      )}
    </div>
  )
}
