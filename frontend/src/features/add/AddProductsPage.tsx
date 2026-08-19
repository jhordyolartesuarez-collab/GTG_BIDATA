import { useMemo, useRef, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import * as auditApi from '../../api/audit'
import * as metadataApi from '../../api/metadata'
import { useAuth } from '../auth/AuthContext'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { TsvPasteForm } from '../../components/audit/TsvPasteForm'
import { AuditPreviewPanel } from '../../components/audit/AuditPreviewPanel'
import { DryRunPanel } from '../../components/audit/DryRunPanel'
import { ProductExcelGrid, type ProductExcelGridHandle } from '../../components/grid/ProductExcelGrid'
import { buildServerIssuesFromPreview, pastedRowToGridRow } from '../../components/grid/gridRowBuilders'
import { TechnicalSheetPreview, type TechnicalSheetPreviewProduct } from '../../components/technical-sheet/TechnicalSheetPreview'
import { buildTechnicalSheetData } from '../../utils/technicalSheetMapping'
import type { ColumnChange, ProductAuditDetail } from '../../types/api'

export function AddProductsPage() {
  const { user } = useAuth()
  const gridRef = useRef<ProductExcelGridHandle>(null)
  const [parsedRows, setParsedRows] = useState<Record<string, string | null>[]>([])
  const [changeSummary, setChangeSummary] = useState({ totalChangedCells: 0, totalDirtyRows: 0 })

  const metadataQuery = useQuery({
    queryKey: ['metadata', 'workbook'],
    queryFn: ({ signal }) => metadataApi.obtenerWorkbookMetadata(signal),
    enabled: parsedRows.length > 0,
  })

  const previewMutation = useMutation({
    mutationFn: (textoPegado: string) =>
      auditApi.previewAdd({ texto_pegado: textoPegado, usuario: user?.username ?? 'desconocido' }),
  })

  const rows = useMemo(() => parsedRows.map((r, i) => pastedRowToGridRow(r, i)), [parsedRows])

  const gridPreviewMutation = useMutation({
    mutationFn: () =>
      auditApi.previewAdd({
        filas: gridRef.current?.getPayloadRows() ?? [],
        usuario: user?.username ?? 'desconocido',
      }),
  })

  const serverIssues = useMemo(
    () => (gridPreviewMutation.data ? buildServerIssuesFromPreview(gridPreviewMutation.data.data, rows) : undefined),
    [gridPreviewMutation.data, rows],
  )

  function handleFocusChange(detail: ProductAuditDetail, cambio?: ColumnChange) {
    const row = rows[detail.indice_original - 1]
    if (!row) return
    gridRef.current?.focusCell(row.rowId, cambio?.columna ?? 'modelo')
  }

  const [previewProductos, setPreviewProductos] = useState<TechnicalSheetPreviewProduct[] | null>(null)
  const [previewIndiceInicial, setPreviewIndiceInicial] = useState(0)

  function abrirFichaTecnica(rowId: string) {
    const payloadRows = gridRef.current?.getPayloadRows() ?? []
    const productos: TechnicalSheetPreviewProduct[] = rows.map((row, i) => ({
      id: row.rowId,
      etiqueta: `${row.modelo ?? '(sin Modelo)'} / ${row.sku ?? '(sin SKU)'}`,
      actual: buildTechnicalSheetData((l) => row.original[l]),
      propuesta: buildTechnicalSheetData((l) => payloadRows[i]?.[l]),
    }))
    const indice = rows.findIndex((r) => r.rowId === rowId)
    setPreviewIndiceInicial(indice >= 0 ? indice : 0)
    setPreviewProductos(productos)
  }

  function handlePreviewFocusField(productoId: string, numero: number) {
    setPreviewProductos(null)
    gridRef.current?.focusCell(productoId, `campo${numero}`)
  }

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Agregar productos</h1>
      <p className="text-sm text-[var(--color-text-muted)]">
        No es necesario pegar Nº ORDEN, AVANCE, VIGENTE ni FT.WEB -- la aplicación los calcula. Un Modelo que
        aún no aparezca en ZK_ORDENAMIENTO.xlsx quedará bloqueado: GTG.BIDATA no crea registros en ZK, solo
        los consulta.
      </p>

      <TsvPasteForm
        title="Pegar tabla de productos nuevos"
        hint="Pega una tabla completa desde Excel (encabezados en la primera línea)."
        generando={previewMutation.isPending}
        onGenerarAuditoria={(texto) => previewMutation.mutate(texto)}
        onFilasParsed={setParsedRows}
      />

      {previewMutation.isError && <ErrorBanner error={previewMutation.error} />}

      {previewMutation.data && (
        <>
          <AuditPreviewPanel preview={previewMutation.data.data} />
          <DryRunPanel
            previewId={previewMutation.data.previewId}
            puedeGuardarse={previewMutation.data.data.resumen.puede_guardarse}
            productos={previewMutation.data.data.resumen.total_recibidos}
            celdas={previewMutation.data.data.resumen.celdas_modificadas}
          />
        </>
      )}

      {parsedRows.length > 0 && (
        <div className="space-y-4 border-t border-[var(--color-border)] pt-4">
          <h2 className="font-semibold">Corregir en grilla ({parsedRows.length} fila(s) analizadas)</h2>
          <p className="text-sm text-[var(--color-text-muted)]">
            Corrige los datos aquí antes de generar la auditoría -- las columnas calculadas (Nº ORDEN, AVANCE,
            VIGENTE, FT.WEB) se muestran en morado y no son editables, la aplicación las calcula siempre.
          </p>

          {metadataQuery.isLoading && <LoadingBlock label="Cargando estructura de columnas…" />}

          {metadataQuery.data && (
            <>
              <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-sm md:hidden">
                La grilla de 90 columnas requiere una pantalla más ancha. En celular, usa el botón "Generar
                auditoría previa" de arriba con el texto pegado directamente.
              </div>
              <div className="hidden md:block">
                <ProductExcelGrid
                  ref={gridRef}
                  mode="ADD"
                  rows={rows}
                  columnHeaders={metadataQuery.data.encabezados}
                  storageKey="agregar"
                  serverIssues={serverIssues}
                  onChangeSummary={setChangeSummary}
                  onOpenTechnicalSheet={abrirFichaTecnica}
                />
              </div>

              <div className="hidden justify-end md:flex">
                <button
                  type="button"
                  disabled={gridPreviewMutation.isPending}
                  onClick={() => gridPreviewMutation.mutate()}
                  className="min-h-11 rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
                >
                  {gridPreviewMutation.isPending ? 'Generando auditoría…' : 'Generar auditoría previa desde la grilla'}
                </button>
              </div>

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
                    productos={gridPreviewMutation.data.data.resumen.total_recibidos}
                    celdas={gridPreviewMutation.data.data.resumen.celdas_modificadas}
                  />
                </>
              )}
            </>
          )}
        </div>
      )}
      <p className="text-xs text-[var(--color-text-muted)]">
        {changeSummary.totalChangedCells > 0 &&
          `${changeSummary.totalDirtyRows} fila(s) editadas en la grilla desde el pegado original.`}
      </p>

      {previewProductos && (
        <TechnicalSheetPreview
          productos={previewProductos}
          indiceInicial={previewIndiceInicial}
          vistaInicial="PROPUESTA"
          onClose={() => setPreviewProductos(null)}
          onFocusField={handlePreviewFocusField}
        />
      )}
    </div>
  )
}
