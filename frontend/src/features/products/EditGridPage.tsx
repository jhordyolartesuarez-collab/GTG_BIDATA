import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useCallback, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import * as productsApi from '../../api/products'
import * as auditApi from '../../api/audit'
import * as metadataApi from '../../api/metadata'
import { useAuth } from '../auth/AuthContext'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { AuditSelectionPanel } from '../../components/audit/AuditSelectionPanel'
import { ProductExcelGrid, type ProductExcelGridHandle } from '../../components/grid/ProductExcelGrid'
import { buildServerIssuesFromPreview, productToGridRow } from '../../components/grid/gridRowBuilders'
import { usePrecargarCambiosLocales } from '../../components/grid/usePrecargarCambiosLocales'
import { TechnicalSheetPreview, type TechnicalSheetPreviewProduct } from '../../components/technical-sheet/TechnicalSheetPreview'
import { buildTechnicalSheetData } from '../../utils/technicalSheetMapping'
import { discardLocalChanges, saveLocalChanges, useSearchWorkspace } from '../search/searchWorkspace'
import { useVolver } from '../../utils/useVolver'
import type { ColumnChange, ProductAuditDetail, TipoBusqueda } from '../../types/api'

const ORIGEN_WORKSPACE = 'workspace'

/** Editar productos como grilla tipo Excel (Nivel 2, sección 20 del encargo):
 * 1) pegar Modelos/SKU -> 2) filtrar (búsqueda masiva ya existente) ->
 * 3) mostrar encontrados en ProductExcelGrid -> 4) editar -> 5) auditoría
 * previa -> 6) dry-run. Nunca carga los 7,571 productos completos: solo los
 * que el usuario pidió explícitamente.
 *
 * Con `?origen=workspace` (sección 13 del encargo: "Editar resultados en
 * grilla" desde /buscar o desde un listado filtrado) usa DIRECTAMENTE
 * `workspace.resultados` -- ya vinieron de una búsqueda masiva real, así que
 * no hace falta repetirla aquí. El formulario de pegado manual se oculta en
 * ese modo (una sola fuente de filas a la vez, nunca mezcladas). */
export function EditGridPage() {
  useDocumentTitle('Editar productos (grilla)')
  const { user } = useAuth()
  const volver = useVolver()
  const queryClient = useQueryClient()
  const [params] = useSearchParams()
  const desdeWorkspace = params.get('origen') === ORIGEN_WORKSPACE
  const workspace = useSearchWorkspace()
  const [texto, setTexto] = useState('')
  const [tipo, setTipo] = useState<TipoBusqueda>('auto')
  const gridRef = useRef<ProductExcelGridHandle>(null)
  const [changeSummary, setChangeSummary] = useState({ totalChangedCells: 0, totalDirtyRows: 0 })
  const [guardado, setGuardado] = useState<{ pendientes: number } | null>(null)

  const metadataQuery = useQuery({
    queryKey: ['metadata', 'workbook'],
    queryFn: ({ signal }) => metadataApi.obtenerWorkbookMetadata(signal),
  })

  const bulkSearch = useMutation({
    mutationFn: (vars: { texto: string; tipo: TipoBusqueda }) =>
      productsApi.busquedaMasiva({ textoPegado: vars.texto, tipo: vars.tipo }),
  })

  const resultadosOrigen = desdeWorkspace ? workspace.resultados : bulkSearch.data?.resultados
  const rows = useMemo(() => {
    if (!resultadosOrigen) return []
    return resultadosOrigen.filter((r) => r.producto).map((r) => productToGridRow(r.producto!))
  }, [resultadosOrigen])

  // `workspace.cambiosLocales` (Modelo -> campos) lo escriben ProductEditPage
  // (borrador de ficha individual) y "Enviar a grilla" del pipeline TOGroup --
  // hasta acá nunca se leía del lado de la grilla, así que esos cambios
  // guardados no se veían nunca al llegar por `?origen=workspace`.
  usePrecargarCambiosLocales({
    activo: desdeWorkspace,
    rows,
    cambiosLocales: workspace.cambiosLocales,
    gridRef,
    listo: Boolean(metadataQuery.data),
  })

  const auditarFilas = (filas: Record<string, string | null>[]) =>
    auditApi.previewEdit({ filas, usuario: user?.username ?? 'desconocido' })
  const previewMutation = useMutation({ mutationFn: auditarFilas, onMutate: () => setGuardado(null) })

  const serverIssues = useMemo(
    () => (previewMutation.data ? buildServerIssuesFromPreview(previewMutation.data.data, rows) : undefined),
    [previewMutation.data, rows],
  )

  function handleFocusChange(detail: ProductAuditDetail, cambio?: ColumnChange) {
    const row = rows[detail.indice_original - 1]
    if (!row) return
    gridRef.current?.focusCell(row.rowId, cambio?.columna ?? 'modelo')
  }

  // rowId en previsualización, o null si está cerrada. `previewProductos` NO
  // es un snapshot congelado: se reconstruye tanto al abrir como en cada
  // `onChangeSummary` (que ya dispara la grilla en cada edición -- venga de
  // la grilla o de la ficha, ya que la ficha escribe en el MISMO overlay vía
  // `gridRef`), así ficha y grilla quedan sincronizadas en ambas direcciones
  // (sección 3 del encargo). Se hace en manejadores de evento, nunca en un
  // efecto ni durante el render -- `gridRef.current` es un handle imperativo.
  const [previewRowId, setPreviewRowId] = useState<string | null>(null)
  const [previewProductos, setPreviewProductos] = useState<TechnicalSheetPreviewProduct[]>([])

  // useCallback (no una función plana): esto se pasa a ProductExcelGrid vía
  // `onChangeSummary`, que lo lee dentro de un useEffect propio -- una
  // identidad nueva en cada render reactivaría ese efecto en bucle
  // (defecto real encontrado al probar en navegador: "Maximum update depth
  // exceeded" dentro de AG Grid, porque `handleChangeSummary` pasó de una
  // función plana a un `setChangeSummary` inestable).
  const buildPreviewProductos = useCallback((): TechnicalSheetPreviewProduct[] => {
    const payloadRows = gridRef.current?.getPayloadRows() ?? []
    return rows.map((row, i) => ({
      id: row.rowId,
      etiqueta: `${row.modelo ?? '(sin Modelo)'} / ${row.sku ?? '(sin SKU)'}`,
      actual: buildTechnicalSheetData((l) => row.original[l]),
      propuesta: buildTechnicalSheetData((l) => payloadRows[i]?.[l]),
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
    }))
  }, [rows])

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

  // Lo guardado deja de ser borrador; lo que no se eligió (o quedó bloqueado)
  // pasa a "Pendientes de auditar", para no perderse al salir de la grilla.
  function handleGuardado(indicesGuardados: number[]) {
    const guardados = new Set(indicesGuardados)
    let pendientes = 0
    for (const d of previewMutation.data?.data.detalle ?? []) {
      const modelo = rows[d.indice_original - 1]?.modelo
      if (!modelo) continue
      if (guardados.has(d.indice_original)) {
        discardLocalChanges(modelo)
      } else if (d.clasificacion !== 'SIN_CAMBIOS') {
        pendientes++
        const fila = previewMutation.variables?.[d.indice_original - 1] ?? {}
        saveLocalChanges(
          modelo,
          Object.fromEntries(Object.entries(fila).map(([campo, valor]) => [campo, valor ?? ''])),
          'Grilla',
        )
      }
    }
    void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    void queryClient.invalidateQueries({ queryKey: ['products'] })
    setGuardado({ pendientes })
  }

  return (
    <div className="space-y-4">
      <h1 className="page-title">Editar productos (grilla)</h1>
      <p className="text-sm text-[var(--color-text-muted)]">
        Edición masiva estilo Excel sobre los productos ya en BD_PRODUCTOS.
      </p>

      {desdeWorkspace ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-sm">
          <span>
            Editando <strong>{rows.length}</strong> resultado(s) de tu búsqueda.
          </span>
          <Link
            to="/buscar"
            onClick={(e) => {
              e.preventDefault()
              volver()
            }}
            className="font-medium text-[var(--color-info)] underline"
          >
            ← Volver a resultados
          </Link>
        </div>
      ) : (
        <>
          <p className="text-sm text-[var(--color-text-muted)]">
            Pega una lista de Modelos o SKU, filtra, y edita varios productos a la vez en una grilla tipo Excel.
            Para editar un solo producto con el formulario por secciones, usa{' '}
            <Link to="/productos" className="underline">
              Lista de productos
            </Link>
            .
          </p>

          <div className="card-surface">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
              <label className="flex-1">
                <span className="sr-only">Modelos o SKU a editar</span>
                <textarea
                  value={texto}
                  onChange={(e) => setTexto(e.target.value)}
                  rows={5}
                  placeholder={'241208\n10006\n...'}
                  className="input-field w-full font-mono text-sm"
                />
              </label>
              <div className="flex flex-col gap-2">
                <select
                  aria-label="Tipo de búsqueda"
                  value={tipo}
                  onChange={(e) => setTipo(e.target.value as TipoBusqueda)}
                  className="input-field text-sm"
                >
                  <option value="auto">Automático</option>
                  <option value="modelo">Modelo</option>
                  <option value="sku">SKU</option>
                </select>
                <button
                  type="button"
                  disabled={!texto.trim() || bulkSearch.isPending}
                  onClick={() => bulkSearch.mutate({ texto, tipo })}
                  aria-busy={bulkSearch.isPending}
                  className="btn-primary"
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
        </>
      )}

      {metadataQuery.isLoading && rows.length > 0 && <LoadingBlock label="Cargando estructura de columnas…" />}

      {rows.length > 0 && metadataQuery.data && (
        <>
          <div className="card-surface text-sm md:hidden">
            La grilla de 90 columnas requiere una pantalla más ancha. En celular, usa{' '}
            <Link to="/productos" className="underline">
              Lista de productos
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
              onChangeSummary={handleChangeSummary}
              onOpenTechnicalSheet={abrirFichaTecnica}
            />
          </div>

          <div className="sticky bottom-0 flex justify-end gap-2 border-t border-[var(--color-border)] bg-[var(--color-bg)] py-3">
            <button
              type="button"
              disabled={changeSummary.totalChangedCells === 0 || previewMutation.isPending}
              onClick={() => previewMutation.mutate(gridRef.current?.getPayloadRows() ?? [])}
              aria-busy={previewMutation.isPending}
              className="btn-primary"
            >
              {previewMutation.isPending ? 'Generando auditoría…' : 'Generar auditoría previa'}
            </button>
          </div>

          {previewMutation.isError && <ErrorBanner error={previewMutation.error} />}

          {previewMutation.data && (
            <>
              <AuditSelectionPanel
                auditoria={previewMutation.data}
                obtenerFilas={() => previewMutation.variables}
                auditar={auditarFilas}
                onFocusChange={handleFocusChange}
                onViewTechnicalSheet={(detail) => {
                  const row = rows[detail.indice_original - 1]
                  if (row) abrirFichaTecnica(row.rowId)
                }}
                onCommitted={handleGuardado}
              />
              {guardado && (
                <div
                  role="status"
                  className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--color-success)] bg-[var(--color-success-bg)] px-3 py-2 text-sm text-[var(--color-success)]"
                >
                  <span>
                    <span className="font-medium">Guardado ✓</span>
                    {guardado.pendientes > 0 &&
                      ` Quedan ${guardado.pendientes} producto(s) sin guardar: siguen en la grilla y en «Pendientes de auditar» de Buscar.`}
                  </span>
                  <button
                    type="button"
                    onClick={() => volver()}
                    className="rounded-md border border-current px-3 py-1.5 font-medium"
                  >
                    ← Volver
                  </button>
                </div>
              )}
            </>
          )}
        </>
      )}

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
