import { useCallback, useMemo, useRef, useState } from 'react'
import { useMutation, useQueries, useQuery } from '@tanstack/react-query'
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
import { usePrecargarCambiosLocales } from '../../components/grid/usePrecargarCambiosLocales'
import { discardLocalChanges, useSearchWorkspace } from '../search/searchWorkspace'
import {
  TechnicalSheetPreview,
  type TechnicalSheetPreviewProduct,
} from '../../components/technical-sheet/TechnicalSheetPreview'
import { buildTechnicalSheetData } from '../../utils/technicalSheetMapping'
import { buildProductEditUrl } from '../../utils/productRoutes'
import { useVolver } from '../../utils/useVolver'
import type { ClasificacionIdentidadZK, ZKCandidatoIdentidad } from '../../types/api'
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

/** Un solo Modelo/SKU bloqueado (N=1, `?sku=` de un candidato ambiguo, o
 * cuando nada del lote N>1 se puede crear): pantalla completa, sin cambios
 * desde antes de T5 -- ningún test de este componente debe romperse. */
function BloqueoAlta({
  modelo, mensaje, candidatos,
}: {
  modelo: string | null
  mensaje: string
  candidatos?: ZKCandidatoIdentidad[] | null
}) {
  const volver = useVolver()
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
        <Link
          to="/buscar"
          onClick={(e) => {
            e.preventDefault()
            volver()
          }}
          className="text-[var(--color-info)] underline"
        >
          ← Volver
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

/** Un ítem bloqueado dentro de un lote N>1 (mezclado con creables, o todos
 * bloqueados). Mismos textos que `BloqueoAlta`, pero "Ver / editar" se
 * condiciona estrictamente a EXISTE_EN_BD -- en un lote real (`?modelo=` x N)
 * siempre hay Modelo, a diferencia del `?sku=` de un candidato ambiguo. */
function MotivoBloqueo({
  modelo, mensaje, candidatos, clasificacion,
}: {
  modelo: string | null
  mensaje: string
  candidatos?: ZKCandidatoIdentidad[] | null
  clasificacion: ClasificacionIdentidadZK
}) {
  return (
    <li className="space-y-2 rounded-lg border border-[var(--color-warning)] bg-[var(--color-warning-bg)] p-3 text-sm">
      <p>
        <strong>{modelo ?? '(sin Modelo)'}:</strong> {mensaje}
      </p>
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
      {clasificacion === 'EXISTE_EN_BD' && modelo && (
        <Link to={buildProductEditUrl(modelo)} className="text-[var(--color-info)] underline">
          Ver / editar "{modelo}" en BD_PRODUCTOS
        </Link>
      )}
    </li>
  )
}

/** ALTA DESDE ZK (ADD_FROM_ZK internamente): borrador de alta prellenado con
 * los 9 campos confiables de ZK_ORDENAMIENTO.xlsx para uno o varios Modelo/SKU
 * que no existen en BD_PRODUCTOS (`?modelo=` repetido -- lote de TOGroup con
 * varios faltantes en un solo envío, sección 7 del encargo T5; `?sku=` sigue
 * siendo de un solo valor, lo usan los enlaces de candidatos ambiguos).
 * Termina usando EXACTAMENTE el mismo pipeline que "Agregar productos"
 * (ProductExcelGrid modo ADD + preview-add + dry-run): no hay una segunda vía
 * de escritura, solo una forma distinta de rellenar las filas iniciales. */
export function CreateFromZkPage() {
  const volver = useVolver()
  const workspace = useSearchWorkspace()
  const [params] = useSearchParams()
  const skuParam = params.get('sku')
  const modelosParam = params.getAll('modelo')
  const { user } = useAuth()
  const gridRef = useRef<ProductExcelGridHandle>(null)
  const [changeSummary, setChangeSummary] = useState({ totalChangedCells: 0, totalDirtyRows: 0 })

  // `?sku=` (candidato ambiguo elegido) y `?modelo=` x N (lote) son
  // mutuamente excluyentes: si hay sku, es SIEMPRE un solo ítem.
  const searchKey = params.toString()
  const targets = useMemo(() => {
    if (skuParam) return [{ modelo: null as string | null, sku: skuParam as string | null }]
    return modelosParam.map((m) => ({ modelo: m as string | null, sku: null as string | null }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchKey])

  const identidades = useQueries({
    queries: targets.map((t) => ({
      queryKey: ['zk-identidad', t.modelo, t.sku],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        productsApi.zkIdentidad({ modelo: t.modelo ?? undefined, sku: t.sku ?? undefined }, signal),
    })),
  })

  const resultados = targets.map((target, i) => ({ target, query: identidades[i], i }))
  const cargando = resultados.some((r) => r.query.isLoading)
  const conError = resultados.find((r) => r.query.isError)
  const creatables = resultados.filter((r) => r.query.data?.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA')
  const bloqueados = resultados.filter(
    (r) => r.query.data && r.query.data.clasificacion !== 'SOLO_EN_ZK_COINCIDENCIA_UNICA',
  )

  const metadataQuery = useQuery({
    queryKey: ['metadata', 'workbook'],
    queryFn: ({ signal }) => metadataApi.obtenerWorkbookMetadata(signal),
    enabled: creatables.length > 0,
  })

  // Memoizado directo sobre `identidades` (no sobre `resultados`, que es un
  // literal nuevo cada render): v5 de TanStack Query devuelve el mismo array
  // de `identidades` mientras nada cambió de verdad (structural
  // sharing en QueriesObserver), así que esto solo recalcula cuando alguna
  // consulta trae datos nuevos -- necesario para que `rows` sea estable
  // entre renders: si cambiara de referencia en cada render, `onChangeSummary`
  // (pasado a ProductExcelGrid más abajo) también cambiaría, y ese prop está
  // en las deps de un efecto propio de la grilla -- entra en bucle (mismo
  // defecto ya documentado en EditGridPage.tsx: "Maximum update depth
  // exceeded").
  const rows = useMemo(
    () =>
      identidades
        .map((q) => q.data)
        .filter((data): data is NonNullable<typeof data> => data?.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA')
        .map((data, i) => pastedRowToGridRow(data.datos!, i)),
    [identidades],
  )

  // Lo que Copilot (TOGroup) ya completó para un modelo "Solo en ZK" queda
  // guardado bajo el Modelo de ZK en `enviarAGrilla` (`TogroupPipelinePage`) --
  // acá se aplica igual que en `EditGridPage`, mismo hook compartido. Sin
  // gate propio (`activo: true`): esta página no tiene un modo "sin
  // workspace" que deba excluirlo.
  usePrecargarCambiosLocales({
    activo: true,
    rows,
    cambiosLocales: workspace.cambiosLocales,
    gridRef,
    listo: Boolean(metadataQuery.data),
  })

  const datosZkUnico = creatables.length === 1 ? creatables[0].query.data!.datos! : null
  const camposConDato = datosZkUnico
    ? CAMPOS_ZK.filter(([logical]) => (datosZkUnico[logical] ?? '').toString().trim() !== '')
    : []
  const camposVacios = datosZkUnico
    ? CAMPOS_ZK.filter(([logical]) => (datosZkUnico[logical] ?? '').toString().trim() === '')
    : []

  const [previewOpen, setPreviewOpen] = useState(false)
  const [previewProductos, setPreviewProductos] = useState<TechnicalSheetPreviewProduct[]>([])
  const [previewIndiceInicial, setPreviewIndiceInicial] = useState(0)

  // Ficha de 1 o N productos, con edición inline -- mismo patrón que
  // `EditGridPage.tsx`'s `buildPreviewProductos`: cada producto de la ficha
  // escribe en SU fila de la grilla (`row.rowId`), como antes de T5 para el
  // caso de un solo producto. `onUndo`/`onRedo` son del grid completo (una
  // sola pila, no por fila) -- así se comportaba ya el undo/redo de la
  // grilla, no es nuevo de T5.
  // useCallback (no una función plana): se pasa a ProductExcelGrid vía
  // `onChangeSummary`, que lo lee dentro de un useEffect propio -- una
  // identidad nueva en cada render reactivaría ese efecto en bucle (mismo
  // defecto ya documentado en EditGridPage.tsx: "Maximum update depth
  // exceeded" dentro de AG Grid).
  const buildPreviewProductos = useCallback((): TechnicalSheetPreviewProduct[] => {
    const payloadRows = gridRef.current?.getPayloadRows() ?? []
    return rows.map((row, i) => ({
      id: row.rowId,
      etiqueta: `${row.modelo ?? '(sin Modelo)'} / ${row.sku ?? '(sin SKU)'}`,
      actual: buildTechnicalSheetData(() => null),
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

  function abrirFichaTecnica(rowId: string) {
    const indice = rows.findIndex((r) => r.rowId === rowId)
    setPreviewIndiceInicial(indice >= 0 ? indice : 0)
    setPreviewProductos(buildPreviewProductos())
    setPreviewOpen(true)
  }

  // El linter (simulación estática del React Compiler, sin el transform de
  // Babel real instalado en este proyecto -- ver package.json/vite.config.ts,
  // así que esto es solo una sugerencia sin efecto en tiempo de ejecución) no
  // logra rastrear `useQueries` (primer uso en el repo, con un array de
  // queries construido dinámicamente) y por eso no puede verificar estas
  // deps. Están bien: `rows` es estable entre renders mientras `identidades`
  // no cambie de verdad (structural sharing de TanStack Query v5), así que
  // `buildPreviewProductos` también lo es.
  const handleChangeSummary = useCallback(
    // eslint-disable-next-line react-hooks/preserve-manual-memoization
    (summary: { totalChangedCells: number; totalDirtyRows: number }) => {
      setChangeSummary(summary)
      if (previewOpen) setPreviewProductos(buildPreviewProductos())
    },
    [previewOpen, buildPreviewProductos],
  )

  function handlePreviewFocusField(productoId: string, numero: number) {
    setPreviewOpen(false)
    gridRef.current?.focusCell(productoId, `campo${numero}`)
  }

  // Tras un guardado real (patrón de T4): el borrador precargado por
  // `usePrecargarCambiosLocales` ya cumplió su función, y como la fila
  // original de "Solo en ZK" ya no existe más (ahora es un producto real en
  // BD_PRODUCTOS), dejarlo en `cambiosLocales` no tendría a quién aplicarse.
  function handleGuardado() {
    for (const row of rows) {
      if (row.modelo) discardLocalChanges(row.modelo)
    }
  }

  // Revalidación (sección 7 del encargo): reconsulta BD_PRODUCTOS y ZK con
  // los Modelo/SKU VIGENTES en la grilla (pudieron editarse) justo antes de
  // auditar -- nunca se confía en la respuesta de la carga inicial. Con N
  // filas, `Promise.all`: si CUALQUIERA ya existe en BD o dejó de ser única,
  // no se audita nada y el error nombra los modelos afectados.
  const previewMutation = useMutation({
    mutationFn: async () => {
      const payload = gridRef.current?.getPayloadRows() ?? []
      const revalidaciones = await Promise.all(
        payload.map((fila) =>
          productsApi.zkIdentidad({ modelo: fila.modelo ?? undefined, sku: fila.sku ?? undefined }),
        ),
      )
      const invalidas = payload
        .map((fila, i) => ({ fila, r: revalidaciones[i] }))
        .filter(({ r }) => r.clasificacion !== 'SOLO_EN_ZK_COINCIDENCIA_UNICA')
      if (invalidas.length > 0) {
        const detalle = invalidas
          .map(({ fila, r }) =>
            r.clasificacion === 'EXISTE_EN_BD'
              ? `${fila.modelo ?? '(sin Modelo)'}: fue creado mientras trabajabas, ve a editarlo`
              : `${fila.modelo ?? '(sin Modelo)'}: ${r.mensaje}`,
          )
          .join(' · ')
        throw new Error(`Ya no se puede crear -- revisa la búsqueda: ${detalle}`)
      }
      return auditApi.previewAdd({ filas: payload, usuario: user?.username ?? 'desconocido' })
    },
  })

  if (targets.length === 0) {
    return (
      <ErrorBanner
        error={new Error('Falta "modelo" o "sku" en la URL. Vuelve a la búsqueda.')}
      />
    )
  }
  if (cargando) return <LoadingBlock label="Consultando ZK_ORDENAMIENTO.xlsx…" />
  if (conError) {
    return (
      <ErrorBanner
        error={conError.query.error}
        onRetry={() => identidades.forEach((q) => void q.refetch())}
      />
    )
  }

  if (creatables.length === 0) {
    if (targets.length === 1) {
      const unico = bloqueados[0]!
      return (
        <BloqueoAlta
          modelo={unico.target.modelo}
          mensaje={unico.query.data!.mensaje}
          candidatos={unico.query.data!.candidatos}
        />
      )
    }
    return (
      <div className="space-y-4">
        <Link
          to="/buscar"
          onClick={(e) => {
            e.preventDefault()
            volver()
          }}
          className="inline-block text-sm text-[var(--color-info)] underline"
        >
          ← Volver
        </Link>
        <h1 className="text-xl font-semibold">Nuevo producto desde ZK</h1>
        <p className="text-sm text-[var(--color-warning)]">
          Ninguno de los {targets.length} modelos se puede crear todavía:
        </p>
        <ul className="space-y-2">
          {bloqueados.map((b) => (
            <MotivoBloqueo
              key={b.i}
              modelo={b.target.modelo}
              mensaje={b.query.data!.mensaje}
              candidatos={b.query.data!.candidatos}
              clasificacion={b.query.data!.clasificacion}
            />
          ))}
        </ul>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <Link
        to="/buscar"
        onClick={(e) => {
          e.preventDefault()
          volver()
        }}
        className="inline-block text-sm text-[var(--color-info)] underline"
      >
        ← Volver
      </Link>

      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-xl font-semibold">
          {rows.length > 1 ? `Nuevos productos desde ZK (${rows.length})` : 'Nuevo producto desde ZK'}
        </h1>
        <span className="rounded-full bg-[var(--color-info-bg)] px-3 py-1 text-xs font-semibold text-[var(--color-info)]">
          Nuevo desde ZK
        </span>
      </div>

      {bloqueados.length > 0 && (
        <div className="space-y-2">
          <p className="text-sm font-medium text-[var(--color-warning)]">
            No se puede crear ({bloqueados.length}):
          </p>
          <ul className="space-y-2">
            {bloqueados.map((b) => (
              <MotivoBloqueo
                key={b.i}
                modelo={b.target.modelo}
                mensaje={b.query.data!.mensaje}
                candidatos={b.query.data!.candidatos}
                clasificacion={b.query.data!.clasificacion}
              />
            ))}
          </ul>
        </div>
      )}

      {datosZkUnico && (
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
      )}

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
              onClick={() => abrirFichaTecnica(rows[0].rowId)}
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
                onCommitted={handleGuardado}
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
          indiceInicial={previewIndiceInicial}
          vistaInicial="PROPUESTA"
          onClose={() => setPreviewOpen(false)}
          onFocusField={handlePreviewFocusField}
        />
      )}
    </div>
  )
}
