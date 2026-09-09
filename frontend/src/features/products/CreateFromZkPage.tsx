import { useCallback, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import * as productsApi from '../../api/products'
import * as auditApi from '../../api/audit'
import * as metadataApi from '../../api/metadata'
import { useAuth } from '../auth/AuthContext'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { AuditPreviewPanel } from '../../components/audit/AuditPreviewPanel'
import { DryRunPanel } from '../../components/audit/DryRunPanel'
import { ProductExcelGrid, type ProductExcelGridHandle } from '../../components/grid/ProductExcelGrid'
import { pastedRowToGridRow } from '../../components/grid/gridRowBuilders'
import {
  TechnicalSheetPreview,
  type TechnicalSheetPreviewProduct,
} from '../../components/technical-sheet/TechnicalSheetPreview'
import { buildTechnicalSheetData } from '../../utils/technicalSheetMapping'
import { buildProductEditUrl } from '../../utils/productRoutes'
import type { ZKCandidatoIdentidad } from '../../types/api'
// Los 9 campos confiables de ZK (sección 3 del encargo) -- mismo orden que
// `zk_consulta_service.CONSULTA_FIELD_SOURCES` en el backend.
const CAMPOS_ZK: [string, string][] = [
  ['modelo', 'Modelo'],
  ['sku', 'SKU'],
  ['descripcion', 'Descripción corta'],
  ['marca', 'Marca'],
  ['codigo_familia', 'Código familia'],
  ['familia', 'Familia'],
  ['codigo_subfamilia', 'Código subfamilia'],
  ['subfamilia', 'Subfamilia'],
  ['lnegocio', 'L. Negocio'],
  ['orden', 'Orden'],
]

const CAMPOS_PENDIENTES_FIJOS = [
  'Aplicación', 'Recomendaciones', 'Observaciones',
  'Especificaciones técnicas (31 parejas Campo/Valor)', 'Características web',
]

function BloqueoAlta({
  modelo, mensaje, candidatos,
}: {
  modelo: string | null
  mensaje: string
  candidatos?: ZKCandidatoIdentidad[] | null
}) {
  return (
    <div className="space-y-3 rounded-lg border border-[var(--color-warning)] bg-[var(--color-warning-bg)] p-4">
      <p className="font-medium text-[var(--color-warning)]">No se puede crear el producto todavía</p>
      <p className="text-sm">{mensaje}</p>
      {candidatos && candidatos.length > 0 && (
        <ul className="space-y-2">
          {candidatos.map((c) => (
            <li key={c.sku}>
              <Link
                to={`/productos/nuevo-desde-zk?sku=${encodeURIComponent(c.sku ?? '')}`}
                className="inline-block rounded-md border border-[var(--color-info)] px-3 py-1.5 text-sm font-medium text-[var(--color-info)]"
              >
                SKU {c.sku ?? '—'} · {c.descripcion ?? '(sin descripción)'}
              </Link>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-3 text-sm">
        <Link to="/buscar" className="text-[var(--color-info)] underline">
          ← Volver a la búsqueda
        </Link>
        {modelo && (
          <Link to={buildProductEditUrl(modelo)} className="text-[var(--color-info)] underline">
            Ver / editar "{modelo}" en BD_PRODUCTOS
          </Link>
        )}
      </div>
    </div>
  )
}

/** ALTA DESDE ZK (ADD_FROM_ZK internamente): borrador de alta prellenado con
 * los 9 campos confiables de ZK_ORDENAMIENTO.xlsx para un Modelo/SKU que no
 * existe en BD_PRODUCTOS. Termina usando EXACTAMENTE el mismo pipeline que
 * "Agregar productos" (ProductExcelGrid modo ADD + preview-add + dry-run):
 * no hay una segunda vía de escritura, solo una forma distinta de rellenar
 * la primera fila. */
export function CreateFromZkPage() {
  const [params] = useSearchParams()
  const modeloParam = params.get('modelo')
  const skuParam = params.get('sku')
  const { user } = useAuth()
  const gridRef = useRef<ProductExcelGridHandle>(null)
  const [changeSummary, setChangeSummary] = useState({ totalChangedCells: 0, totalDirtyRows: 0 })

  const identidad = useQuery({
    queryKey: ['zk-identidad', modeloParam, skuParam],
    queryFn: ({ signal }) =>
      productsApi.zkIdentidad({ modelo: modeloParam ?? undefined, sku: skuParam ?? undefined }, signal),
    enabled: Boolean(modeloParam || skuParam),
  })

  const puedeCrear = identidad.data?.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA'
  const datosZk = puedeCrear ? identidad.data!.datos! : null

  const metadataQuery = useQuery({
    queryKey: ['metadata', 'workbook'],
    queryFn: ({ signal }) => metadataApi.obtenerWorkbookMetadata(signal),
    enabled: puedeCrear,
  })

  const rows = useMemo(() => (datosZk ? [pastedRowToGridRow(datosZk, 0)] : []), [datosZk])
  const rowId = rows[0]?.rowId

  const camposConDato = CAMPOS_ZK.filter(([logical]) => (datosZk?.[logical] ?? '').toString().trim() !== '')
  const camposVacios = CAMPOS_ZK.filter(([logical]) => (datosZk?.[logical] ?? '').toString().trim() === '')

  const [previewOpen, setPreviewOpen] = useState(false)
  const [previewProductos, setPreviewProductos] = useState<TechnicalSheetPreviewProduct[]>([])

  const buildPreviewProductos = useCallback((): TechnicalSheetPreviewProduct[] => {
    if (!rowId) return []
    const payload = gridRef.current?.getPayloadRows() ?? []
    return [
      {
        id: rowId,
        etiqueta: `${payload[0]?.modelo ?? '(sin Modelo)'} / ${payload[0]?.sku ?? '(sin SKU)'}`,
        actual: buildTechnicalSheetData(() => null),
        propuesta: buildTechnicalSheetData((l) => payload[0]?.[l]),
        edicion: {
          onEditField: (logical: string, value: string) => gridRef.current?.setCell(rowId, logical, value),
          onRestoreField: (logical: string) => gridRef.current?.restoreCell(rowId, logical),
          onRestoreFields: (logicals: string[]) => gridRef.current?.restoreCells(rowId, logicals),
          onUndo: () => gridRef.current?.undo(),
          onRedo: () => gridRef.current?.redo(),
          canUndo: gridRef.current?.canUndo() ?? false,
          canRedo: gridRef.current?.canRedo() ?? false,
          cambiosPendientes: gridRef.current?.getRowChangeCount(rowId) ?? 0,
        },
      },
    ]
  }, [rowId])

  function abrirFichaTecnica() {
    setPreviewOpen(true)
    setPreviewProductos(buildPreviewProductos())
  }

  const handleChangeSummary = useCallback(
    (summary: { totalChangedCells: number; totalDirtyRows: number }) => {
      setChangeSummary(summary)
      if (previewOpen) setPreviewProductos(buildPreviewProductos())
    },
    [previewOpen, buildPreviewProductos],
  )

  function handlePreviewFocusField(_productoId: string, numero: number) {
    setPreviewOpen(false)
    gridRef.current?.focusCell(rowId ?? '', `campo${numero}`)
  }

  // Revalidación (sección 7 del encargo): reconsulta BD_PRODUCTOS y ZK con el
  // Modelo/SKU VIGENTES en la grilla (pudieron editarse) justo antes de
  // auditar -- nunca se confía en la respuesta de la carga inicial.
  const previewMutation = useMutation({
    mutationFn: async () => {
      const payload = gridRef.current?.getPayloadRows() ?? []
      const fila = payload[0] ?? {}
      const revalidacion = await productsApi.zkIdentidad({
        modelo: fila.modelo ?? undefined, sku: fila.sku ?? undefined,
      })
      if (revalidacion.clasificacion === 'EXISTE_EN_BD') {
        throw new Error(
          'El producto fue creado mientras trabajabas. Ve a editarlo en vez de crearlo de nuevo.',
        )
      }
      if (revalidacion.clasificacion !== 'SOLO_EN_ZK_COINCIDENCIA_UNICA') {
        throw new Error(revalidacion.mensaje)
      }
      return auditApi.previewAdd({ filas: payload, usuario: user?.username ?? 'desconocido' })
    },
  })

  if (identidad.isLoading) return <LoadingBlock label="Consultando ZK_ORDENAMIENTO.xlsx…" />
  if (identidad.isError) return <ErrorBanner error={identidad.error} onRetry={() => void identidad.refetch()} />
  if (!identidad.data) {
    return (
      <ErrorBanner
        error={new Error('Falta "modelo" o "sku" en la URL. Vuelve a la búsqueda.')}
      />
    )
  }
  if (!puedeCrear) {
    return <BloqueoAlta modelo={modeloParam} mensaje={identidad.data.mensaje} candidatos={identidad.data.candidatos} />
  }

  return (
    <div className="space-y-4">
      <Link to="/buscar" className="inline-block text-sm text-[var(--color-info)] underline">
        ← Volver a la búsqueda
      </Link>

      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-xl font-semibold">Nuevo producto desde ZK</h1>
        <span className="rounded-full bg-[var(--color-info-bg)] px-3 py-1 text-xs font-semibold text-[var(--color-info)]">
          Nuevo desde ZK
        </span>
      </div>

      <div className="card-surface text-sm">
        <p className="text-[var(--color-text-muted)]">
          Precargado desde ZK_ORDENAMIENTO.xlsx. Nº ORDEN, AVANCE, VIGENTE y FT.WEB los calcula GTG.BIDATA;
          no se toman de ZK ni se pueden editar.
        </p>
        <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <p className="font-medium text-[var(--color-success)]">
              Precargado desde ZK ({camposConDato.length}/{CAMPOS_ZK.length})
            </p>
            <p className="text-[var(--color-text-muted)]">{camposConDato.map(([, label]) => label).join(', ')}</p>
          </div>
          <div>
            <p className="font-medium text-[var(--color-warning)]">Falta completar</p>
            <p className="text-[var(--color-text-muted)]">
              {[...camposVacios.map(([, label]) => label), ...CAMPOS_PENDIENTES_FIJOS].join(', ')}
            </p>
          </div>
        </div>
      </div>

      {metadataQuery.isLoading && <LoadingBlock label="Cargando estructura de columnas…" />}
      {metadataQuery.isError && <ErrorBanner error={metadataQuery.error} onRetry={() => void metadataQuery.refetch()} />}

      {metadataQuery.data && (
        <>
          <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-sm md:hidden">
            La grilla de 90 columnas requiere una pantalla más ancha. En celular, usa "Vista previa de ficha"
            para completar los datos y luego "Generar auditoría" desde una pantalla más ancha.
          </div>

          <div className="flex justify-end">
            <button
              type="button"
              onClick={abrirFichaTecnica}
              className="min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm font-medium"
            >
              Vista previa / editar en ficha
            </button>
          </div>

          <div className="hidden md:block">
            <ProductExcelGrid
              ref={gridRef}
              mode="ADD"
              rows={rows}
              columnHeaders={metadataQuery.data.encabezados}
              storageKey="crear-desde-zk"
              onChangeSummary={handleChangeSummary}
              onOpenTechnicalSheet={abrirFichaTecnica}
            />
          </div>

          <div className="hidden justify-end md:flex">
            <button
              type="button"
              disabled={previewMutation.isPending}
              onClick={() => previewMutation.mutate()}
              className="min-h-11 rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {previewMutation.isPending ? 'Auditando…' : 'Generar auditoría previa'}
            </button>
          </div>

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
        </>
      )}

      <p className="text-xs text-[var(--color-text-muted)]">
        {changeSummary.totalChangedCells > 0 && `${changeSummary.totalDirtyRows} fila editada desde el borrador.`}
      </p>

      {previewOpen && (
        <TechnicalSheetPreview
          productos={previewProductos}
          indiceInicial={0}
          vistaInicial="PROPUESTA"
          onClose={() => setPreviewOpen(false)}
          onFocusField={handlePreviewFocusField}
        />
      )}
    </div>
  )
}
