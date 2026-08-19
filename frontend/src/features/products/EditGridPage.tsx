import { useMemo, useRef, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import * as productsApi from '../../api/products'
import * as auditApi from '../../api/audit'
import * as metadataApi from '../../api/metadata'
import { useAuth } from '../auth/AuthContext'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { AuditPreviewPanel } from '../../components/audit/AuditPreviewPanel'
import { DryRunPanel } from '../../components/audit/DryRunPanel'
import { ProductExcelGrid, type ProductExcelGridHandle } from '../../components/grid/ProductExcelGrid'
import { buildServerIssuesFromPreview, productToGridRow } from '../../components/grid/gridRowBuilders'
import { TechnicalSheetPreview, type TechnicalSheetPreviewProduct } from '../../components/technical-sheet/TechnicalSheetPreview'
import { buildTechnicalSheetData } from '../../utils/technicalSheetMapping'
import type { ColumnChange, ProductAuditDetail, TipoBusqueda } from '../../types/api'

/** Editar productos como grilla tipo Excel (Nivel 2, sección 20 del encargo):
 * 1) pegar Modelos/SKU -> 2) filtrar (búsqueda masiva ya existente) ->
 * 3) mostrar encontrados en ProductExcelGrid -> 4) editar -> 5) auditoría
 * previa -> 6) dry-run. Nunca carga los 7,571 productos completos: solo los
 * que el usuario pidió explícitamente. */
export function EditGridPage() {
  const { user } = useAuth()
  const [texto, setTexto] = useState('')
  const [tipo, setTipo] = useState<TipoBusqueda>('auto')
  const gridRef = useRef<ProductExcelGridHandle>(null)
  const [changeSummary, setChangeSummary] = useState({ totalChangedCells: 0, totalDirtyRows: 0 })

  const metadataQuery = useQuery({
    queryKey: ['metadata', 'workbook'],
    queryFn: ({ signal }) => metadataApi.obtenerWorkbookMetadata(signal),
  })

  const bulkSearch = useMutation({
    mutationFn: (vars: { texto: string; tipo: TipoBusqueda }) =>
      productsApi.busquedaMasiva({ textoPegado: vars.texto, tipo: vars.tipo }),
  })

  const rows = useMemo(() => {
    if (!bulkSearch.data) return []
    return bulkSearch.data.resultados.filter((r) => r.producto).map((r) => productToGridRow(r.producto!))
  }, [bulkSearch.data])

  const previewMutation = useMutation({
    mutationFn: () =>
      auditApi.previewEdit({
        filas: gridRef.current?.getPayloadRows() ?? [],
        usuario: user?.username ?? 'desconocido',
      }),
  })

  const serverIssues = useMemo(
    () => (previewMutation.data ? buildServerIssuesFromPreview(previewMutation.data.data, rows) : undefined),
    [previewMutation.data, rows],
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
      <h1 className="text-xl font-semibold">Editar productos (grilla)</h1>
      <p className="text-sm text-[var(--color-text-muted)]">
        Pega una lista de Modelos o SKU, filtra, y edita varios productos a la vez en una grilla tipo Excel.
        Para editar un solo producto con el formulario por secciones, usa{' '}
        <Link to="/productos" className="underline">
          Editar productos
        </Link>
        .
      </p>

      <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
          <label className="flex-1">
            <span className="sr-only">Modelos o SKU a editar</span>
            <textarea
              value={texto}
              onChange={(e) => setTexto(e.target.value)}
              rows={5}
              placeholder={'241208\n10006\n...'}
              className="w-full rounded-md border border-[var(--color-border)] bg-transparent px-3 py-2 font-mono text-sm"
            />
          </label>
          <div className="flex flex-col gap-2">
            <select
              aria-label="Tipo de búsqueda"
              value={tipo}
              onChange={(e) => setTipo(e.target.value as TipoBusqueda)}
              className="rounded-md border border-[var(--color-border)] bg-transparent px-3 py-2 text-sm"
            >
              <option value="auto">Automático</option>
              <option value="modelo">Modelo</option>
              <option value="sku">SKU</option>
            </select>
            <button
              type="button"
              disabled={!texto.trim() || bulkSearch.isPending}
              onClick={() => bulkSearch.mutate({ texto, tipo })}
              className="min-h-11 rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {bulkSearch.isPending ? 'Filtrando…' : 'Filtrar'}
            </button>
          </div>
        </div>
      </div>

      {bulkSearch.isError && <ErrorBanner error={bulkSearch.error} />}

      {bulkSearch.data && (
        <p className="text-sm">
          Recibidos: <strong>{bulkSearch.data.total_recibido}</strong> · Encontrados:{' '}
          <strong className="text-[var(--color-success)]">{bulkSearch.data.total_encontrado}</strong> · No
          encontrados: <strong className="text-[var(--color-danger)]">{bulkSearch.data.total_no_encontrado}</strong>
        </p>
      )}

      {metadataQuery.isLoading && rows.length > 0 && <LoadingBlock label="Cargando estructura de columnas…" />}

      {rows.length > 0 && metadataQuery.data && (
        <>
          <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-sm md:hidden">
            La grilla de 90 columnas requiere una pantalla más ancha. En celular, usa{' '}
            <Link to="/productos" className="underline">
              Editar productos
            </Link>{' '}
            para editar un producto a la vez, o busca cada producto desde{' '}
            <Link to="/buscar" className="underline">
              Buscar productos
            </Link>
            .
          </div>
          <div className="hidden md:block">
            <ProductExcelGrid
              ref={gridRef}
              mode="EDIT"
              rows={rows}
              columnHeaders={metadataQuery.data.encabezados}
              storageKey="editar"
              serverIssues={serverIssues}
              onChangeSummary={setChangeSummary}
              onOpenTechnicalSheet={abrirFichaTecnica}
            />
          </div>

          <div className="sticky bottom-0 flex justify-end gap-2 border-t border-[var(--color-border)] bg-[var(--color-bg)] py-3">
            <button
              type="button"
              disabled={changeSummary.totalChangedCells === 0 || previewMutation.isPending}
              onClick={() => previewMutation.mutate()}
              className="min-h-11 rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {previewMutation.isPending ? 'Generando auditoría…' : 'Generar auditoría previa'}
            </button>
          </div>

          {previewMutation.isError && <ErrorBanner error={previewMutation.error} />}

          {previewMutation.data && (
            <>
              <AuditPreviewPanel
                preview={previewMutation.data.data}
                onFocusChange={handleFocusChange}
                onViewTechnicalSheet={(detail) => {
                  const row = rows[detail.indice_original - 1]
                  if (row) abrirFichaTecnica(row.rowId)
                }}
              />
              <DryRunPanel
                previewId={previewMutation.data.previewId}
                puedeGuardarse={previewMutation.data.data.resumen.puede_guardarse}
                productos={previewMutation.data.data.resumen.total_recibidos}
                celdas={previewMutation.data.data.resumen.celdas_modificadas}
              />
            </>
          )}
        </>
      )}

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
