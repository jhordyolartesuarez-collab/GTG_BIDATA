import { useCallback, useMemo, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import * as api from '../../api/actualizarData'
import type { ProductoComparado, SeccionActualizarData } from '../../api/actualizarData'
import { AuditPreviewPanel } from '../../components/audit/AuditPreviewPanel'
import { CommitPanel } from '../../components/audit/CommitPanel'
import { DryRunPanel } from '../../components/audit/DryRunPanel'
import { ErrorBanner, LoadingBlock, EmptyState } from '../../components/feedback/StateViews'
import { StatusBadge } from '../../components/common/StatusBadge'
import { useAuth } from '../auth/AuthContext'
import { buildCreateFromZkUrl } from '../../utils/productRoutes'
import { ComparacionTabla, ComparacionTarjetas, type SeleccionState } from './ComparacionTabla'
import { PlanPanel } from './PlanPanel'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'

/** «Solo en ZK» no es una `SeccionActualizarData`: no hay fila en BD_PRODUCTOS
 * que comparar, así que el backend la sirve por un endpoint de solo lectura
 * aparte (`/solo-en-zk`), no por `/productos?seccion=`. */
type SeccionChip = SeccionActualizarData | 'solo-zk'

const SECCIONES: { id: SeccionChip; label: string }[] = [
  { id: 'cambios', label: 'Cambios propuestos' },
  { id: 'sin-cambios', label: 'Sin cambios' },
  { id: 'solo-bd', label: 'Solo en BD_PRODUCTOS' },
  { id: 'solo-zk', label: 'Solo en ZK' },
  { id: 'duplicados', label: 'Duplicados' },
  { id: 'conflictos', label: 'Conflictos' },
  { id: 'incompletos', label: 'Datos incompletos' },
  { id: 'errores', label: 'Errores de fuente' },
]

function SoloEnZkLista({ items }: { items: api.SoloEnZkItem[] }) {
  return (
    <ul className="table-shell divide-y divide-[var(--color-border)]">
      {items.map((it) => (
        <li key={it.clave} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
          <div className="min-w-0">
            <p className="font-medium">{it.clave}</p>
            <p className="truncate text-xs text-[var(--color-text-muted)]">
              {it.sku ? `SKU ${it.sku}` : 'Sin SKU'}
              {it.descripcion ? ` · ${it.descripcion}` : ''}
            </p>
          </div>
          <Link
            to={buildCreateFromZkUrl([it.clave])}
            className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs whitespace-nowrap hover:bg-[var(--color-neutral-bg)]"
          >
            Crear desde ZK
          </Link>
        </li>
      ))}
    </ul>
  )
}

const PAGE_SIZE = 100

function Tarjeta({
  label,
  value,
  tone,
}: {
  label: string
  value: number
  tone?: 'danger' | 'warning' | 'success' | 'info'
}) {
  const color =
    tone === 'danger'
      ? 'text-[var(--color-danger)]'
      : tone === 'warning'
        ? 'text-[var(--color-warning)]'
        : tone === 'success'
          ? 'text-[var(--color-success)]'
          : tone === 'info'
            ? 'text-[var(--color-info)]'
            : 'text-[var(--color-text)]'
  return (
    <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
      <p className={`text-xl font-semibold tabular-nums ${color}`}>{value.toLocaleString('es')}</p>
      <p className="mt-0.5 text-xs text-[var(--color-text-muted)]">{label}</p>
    </div>
  )
}

function Fuente({ titulo, fuente }: { titulo: string; fuente: api.FuenteEstado }) {
  return (
    <div className="min-w-0">
      <p className="font-medium">{titulo}</p>
      <p className="truncate text-xs text-[var(--color-text-muted)]">{fuente.ruta_redactada}</p>
      <p className="truncate font-mono text-xs text-[var(--color-text-muted)]" title={fuente.hash_sha256 ?? ''}>
        {fuente.hash_sha256 ? `${fuente.hash_sha256.slice(0, 16)}…` : 'sin huella'}
      </p>
      <p className="text-xs text-[var(--color-text-muted)]">
        {fuente.fecha_modificacion ? new Date(fuente.fecha_modificacion).toLocaleString('es') : '—'}
      </p>
    </div>
  )
}

export function ActualizarDataPage() {
  useDocumentTitle('Actualizar DATA')
  const { user } = useAuth()
  const [analisisId, setAnalisisId] = useState<string | null>(null)
  const [seccion, setSeccion] = useState<SeccionChip | null>('cambios')
  const [buscar, setBuscar] = useState('')
  const [campo, setCampo] = useState('')
  const [offset, setOffset] = useState(0)
  const [seleccion, setSeleccion] = useState<Map<string, Set<string>>>(new Map())
  const [previewResult, setPreviewResult] = useState<api.CrearPreviewResponse | null>(null)

  const camposQuery = useQuery({ queryKey: ['actualizar-data', 'campos'], queryFn: api.obtenerCampos })

  const analisisMutation = useMutation({
    mutationFn: () => api.analizar(user?.username),
    onSuccess: (data) => {
      setAnalisisId(data.analisis_id)
      setSeleccion(new Map())
      setPreviewResult(null)
      setOffset(0)
    },
  })

  const productosQuery = useQuery({
    queryKey: ['actualizar-data', analisisId, seccion, buscar, campo, offset],
    queryFn: () =>
      api.obtenerProductos(analisisId!, {
        seccion: seccion === 'solo-zk' ? undefined : (seccion ?? undefined),
        buscar: buscar || undefined,
        campo: campo || undefined,
        offset,
        limit: PAGE_SIZE,
      }),
    enabled: analisisId !== null && seccion !== 'solo-zk',
  })

  const soloEnZkQuery = useQuery({
    queryKey: ['actualizar-data', analisisId, 'solo-en-zk', buscar, offset],
    queryFn: () => api.obtenerSoloEnZk(analisisId!, { buscar: buscar || undefined, offset, limit: PAGE_SIZE }),
    enabled: analisisId !== null && seccion === 'solo-zk',
  })

  const previewMutation = useMutation({
    mutationFn: () => {
      const items = [...seleccion.entries()]
        .filter(([, campos]) => campos.size > 0)
        .map(([clave, campos]) => ({ clave, campos: [...campos] }))
      return api.crearPreview(analisisId!, user?.username ?? 'desconocido', items)
    },
    onSuccess: (r) => setPreviewResult(r.data),
  })

  // Con filtros (sección/búsqueda/campo) selecciona solo lo filtrado y lo SUMA
  // a lo ya marcado: se puede filtrar por un campo, seleccionar, cambiar de
  // filtro y seguir sumando sin perder lo anterior.
  const hayFiltro = buscar !== '' || campo !== ''
  const seleccionarTodosMutation = useMutation({
    mutationFn: () =>
      api.obtenerSeleccionables(analisisId!, {
        seccion: seccion ?? undefined,
        buscar: buscar || undefined,
        campo: campo || undefined,
      }),
    onSuccess: (items) => {
      setSeleccion((prev) => {
        const next = new Map(prev)
        for (const i of items) next.set(i.clave, new Set([...(next.get(i.clave) ?? []), ...i.campos]))
        return next
      })
    },
  })

  const alternarCampo = useCallback((clave: string, nombreCampo: string) => {
    setSeleccion((prev) => {
      const next = new Map(prev)
      const actuales = new Set(next.get(clave) ?? [])
      if (actuales.has(nombreCampo)) actuales.delete(nombreCampo)
      else actuales.add(nombreCampo)
      if (actuales.size === 0) next.delete(clave)
      else next.set(clave, actuales)
      return next
    })
  }, [])

  const alternarProducto = useCallback((producto: ProductoComparado) => {
    setSeleccion((prev) => {
      const next = new Map(prev)
      const seleccionables = producto.campos.filter((c) => c.seleccionable).map((c) => c.campo)
      if (next.has(producto.clave)) next.delete(producto.clave)
      else if (seleccionables.length > 0) next.set(producto.clave, new Set(seleccionables))
      return next
    })
  }, [])

  const estadoSeleccion: SeleccionState = useMemo(
    () => ({
      mapa: seleccion,
      alternarCampo,
      alternarProducto,
      estaSeleccionado: (clave, nombreCampo) => seleccion.get(clave)?.has(nombreCampo) ?? false,
    }),
    [seleccion, alternarCampo, alternarProducto],
  )

  const totalCeldas = useMemo(
    () => [...seleccion.values()].reduce((acc, s) => acc + s.size, 0),
    [seleccion],
  )

  const analisis = analisisMutation.data
  const page = productosQuery.data

  return (
    <div className="space-y-4">
      <header className="page-shell space-y-2">
        <h1 className="page-title">Actualizar DATA</h1>
        <p className="max-w-3xl text-sm text-[var(--color-text-muted)]">
          Compara los nueve campos de identificación de cada producto de BD_PRODUCTOS contra
          ZK_ORDENAMIENTO, reproduciendo exactamente la lógica de la hoja CONSULTA. Sustituye el
          procedimiento manual de pegar Modelos en ZK y copiar los resultados de vuelta.
        </p>
        <p className="rounded-md bg-[var(--color-info-bg)] p-3 text-sm text-[var(--color-info)]">
          <strong>Analizar no modifica ningún archivo.</strong> Solo lee los dos Excel y muestra las
          diferencias. Nada se escribe hasta que selecciones cambios, generes la auditoría previa y la
          confirmes.
        </p>
      </header>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => analisisMutation.mutate()}
          disabled={analisisMutation.isPending}
          aria-busy={analisisMutation.isPending}
          className="btn-primary"
        >
          {analisisMutation.isPending ? 'Analizando…' : 'Analizar cambios'}
        </button>
        {analisis && (
          <span className="text-sm text-[var(--color-text-muted)]">
            Leído el {new Date(analisis.generado_en).toLocaleString('es')} · {Math.round(analisis.duracion_ms)} ms
          </span>
        )}
        {analisis && <StatusBadge label={`Entorno: ${analisis.entorno}`} tone="neutral" />}
      </div>

      {analisisMutation.isPending && (
        <LoadingBlock label="Comparando BD_PRODUCTOS contra ZK… la primera lectura puede tardar unos segundos." />
      )}
      {analisisMutation.isError && (
        <ErrorBanner error={analisisMutation.error} onRetry={() => analisisMutation.mutate()} />
      )}

      {analisis && (
        <>
          <section className="grid grid-cols-1 gap-4 card-surface sm:grid-cols-2">
            <Fuente titulo="Información de datos técnicos" fuente={analisis.excel} />
            <Fuente titulo="ZK_ORDENAMIENTO" fuente={analisis.zk} />
            <p className="col-span-full text-xs text-[var(--color-text-muted)]">
              Algoritmo {analisis.version_algoritmo}. Si cualquiera de los dos archivos cambia antes de
              confirmar, la operación se bloquea y hay que volver a analizar.
            </p>
          </section>

          <section aria-labelledby="resumen-titulo" className="space-y-2">
            <h2 id="resumen-titulo" className="font-semibold">
              Resumen
            </h2>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              <Tarjeta label="Productos en BD_PRODUCTOS" value={analisis.resumen.total_bd_productos} />
              <Tarjeta label="Códigos en TOTAL_ZK" value={analisis.resumen.total_zk_total_zk} />
              <Tarjeta label="Códigos en SISTEMAS" value={analisis.resumen.total_zk_sistemas} />
              <Tarjeta label="Sin cambios" value={analisis.resumen.coincidentes_sin_cambios} tone="success" />
              <Tarjeta label="Con cambios" value={analisis.resumen.coincidentes_con_cambios} tone="info" />
              <Tarjeta label="Solo en BD_PRODUCTOS" value={analisis.resumen.solo_en_bd_productos} tone="warning" />
              <Tarjeta label="Solo en ZK" value={analisis.resumen.solo_en_zk} tone="warning" />
              <Tarjeta label="Duplicados en BD" value={analisis.resumen.duplicados_bd} tone="danger" />
              <Tarjeta label="Duplicados en ZK" value={analisis.resumen.duplicados_zk} tone="danger" />
              <Tarjeta label="Conflictos" value={analisis.resumen.conflictos_normalizacion} tone="danger" />
              <Tarjeta label="Datos de ZK incompletos" value={analisis.resumen.datos_zk_incompletos} tone="warning" />
              <Tarjeta label="Bloqueantes" value={analisis.resumen.bloqueantes} tone="danger" />
              <Tarjeta label="Celdas con cambio" value={analisis.resumen.celdas_con_cambio} tone="info" />
              <Tarjeta label="Productos seleccionados" value={seleccion.size} tone="info" />
              <Tarjeta label="Celdas seleccionadas" value={totalCeldas} tone="info" />
            </div>

            <details className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
              <summary className="cursor-pointer text-sm font-medium">Cambios por campo</summary>
              <ul className="mt-2 grid grid-cols-1 gap-1 text-sm sm:grid-cols-3">
                {Object.entries(analisis.resumen.cambios_por_campo).map(([nombre, total]) => (
                  <li key={nombre} className="flex justify-between gap-2 px-1">
                    <span>{camposQuery.data?.find((c) => c.campo === nombre)?.campo ?? nombre}</span>
                    <span className="tabular-nums font-medium">{total.toLocaleString('es')}</span>
                  </li>
                ))}
              </ul>
            </details>
          </section>

          <PlanPanel analisisId={analisis.analisis_id} usuario={user?.username ?? 'desconocido'} />

          <section aria-labelledby="cambios-titulo" className="space-y-3">
            <h2 id="cambios-titulo" className="font-semibold">
              Comparación antes / después (selección manual, campo por campo)
            </h2>

            <div className="flex flex-wrap gap-2" role="group" aria-label="Secciones">
              {SECCIONES.map((s) => {
                const activo = seccion === s.id
                return (
                  <button
                    key={s.id}
                    type="button"
                    aria-pressed={activo}
                    onClick={() => {
                      setSeccion(activo ? null : s.id)
                      setOffset(0)
                    }}
                    className={`flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm ${
                      activo
                        ? 'border-[var(--color-info)] bg-[var(--color-info-bg)] font-medium text-[var(--color-info)]'
                        : 'border-[var(--color-border)] hover:bg-[var(--color-neutral-bg)]'
                    }`}
                  >
                    {s.label}
                    {activo && (
                      <span aria-hidden="true" className="text-xs">
                        ×
                      </span>
                    )}
                  </button>
                )
              })}
            </div>

            <div className="flex flex-wrap items-end gap-3">
              <div>
                <label htmlFor="ad-buscar" className="block text-xs text-[var(--color-text-muted)]">
                  Buscar Modelo, SKU o descripción
                </label>
                <input
                  id="ad-buscar"
                  type="search"
                  value={buscar}
                  onChange={(e) => {
                    setBuscar(e.target.value)
                    setOffset(0)
                  }}
                  className="mt-0.5 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-sm"
                />
              </div>
              {seccion !== 'solo-zk' && (
                <>
                  <div>
                    <label htmlFor="ad-campo" className="block text-xs text-[var(--color-text-muted)]">
                      Filtrar por campo con cambio
                    </label>
                    <select
                      id="ad-campo"
                      value={campo}
                      onChange={(e) => {
                        setCampo(e.target.value)
                        setOffset(0)
                      }}
                      className="mt-0.5 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-sm"
                    >
                      <option value="">Todos</option>
                      {(camposQuery.data ?? []).map((c) => (
                        <option key={c.campo} value={c.campo}>
                          {c.campo} ({c.hoja_zk})
                        </option>
                      ))}
                    </select>
                  </div>
                  <button
                    type="button"
                    onClick={() => seleccionarTodosMutation.mutate()}
                    disabled={seleccionarTodosMutation.isPending}
                    className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm hover:bg-[var(--color-neutral-bg)] disabled:opacity-50"
                  >
                    {hayFiltro ? 'Seleccionar los válidos filtrados' : 'Seleccionar todos los válidos'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setSeleccion(new Map())}
                    disabled={seleccion.size === 0}
                    className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm hover:bg-[var(--color-neutral-bg)] disabled:opacity-50"
                  >
                    Deseleccionar todo
                  </button>
                  <a
                    href={api.urlExportar(analisis.analisis_id, seccion ?? undefined)}
                    className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm hover:bg-[var(--color-neutral-bg)]"
                  >
                    Exportar auditoría (CSV)
                  </a>
                </>
              )}
            </div>

            {seccion === 'solo-zk' ? (
              <>
                {soloEnZkQuery.isPending && <LoadingBlock label="Cargando claves de TOTAL_ZK…" />}
                {soloEnZkQuery.isError && (
                  <ErrorBanner error={soloEnZkQuery.error} onRetry={() => void soloEnZkQuery.refetch()} />
                )}
                {soloEnZkQuery.data && soloEnZkQuery.data.total === 0 && (
                  <EmptyState title="Sin resultados" description="Ninguna clave de TOTAL_ZK coincide con el filtro." />
                )}
                {soloEnZkQuery.data && soloEnZkQuery.data.total > 0 && (
                  <>
                    <p className="text-sm text-[var(--color-text-muted)]" aria-live="polite">
                      {soloEnZkQuery.data.total.toLocaleString('es')} claves en ZK sin fila en BD_PRODUCTOS. Solo
                      lectura -- para darlas de alta usa «Crear desde ZK». Mostrando{' '}
                      {soloEnZkQuery.data.offset + 1}–
                      {Math.min(soloEnZkQuery.data.offset + soloEnZkQuery.data.limit, soloEnZkQuery.data.total)}.
                    </p>
                    <SoloEnZkLista items={soloEnZkQuery.data.items} />
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                        disabled={offset === 0}
                        className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm disabled:opacity-50"
                      >
                        Anterior
                      </button>
                      <button
                        type="button"
                        onClick={() => setOffset(offset + PAGE_SIZE)}
                        disabled={offset + PAGE_SIZE >= soloEnZkQuery.data.total}
                        className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm disabled:opacity-50"
                      >
                        Siguiente
                      </button>
                    </div>
                  </>
                )}
              </>
            ) : (
              <>
                {productosQuery.isPending && <LoadingBlock label="Cargando comparación…" />}
                {productosQuery.isError && (
                  <ErrorBanner error={productosQuery.error} onRetry={() => void productosQuery.refetch()} />
                )}
                {page && page.total === 0 && (
                  <EmptyState title="Sin resultados" description="Ningún producto coincide con esta sección o filtro." />
                )}
                {page && page.total > 0 && (
                  <>
                    <p className="text-sm text-[var(--color-text-muted)]" aria-live="polite">
                      {page.total.toLocaleString('es')} productos en esta sección. Mostrando{' '}
                      {page.offset + 1}–{Math.min(page.offset + page.limit, page.total)}.
                    </p>
                    <ComparacionTabla productos={page.items} seleccion={estadoSeleccion} />
                    <ComparacionTarjetas productos={page.items} seleccion={estadoSeleccion} />
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                        disabled={offset === 0}
                        className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm disabled:opacity-50"
                      >
                        Anterior
                      </button>
                      <button
                        type="button"
                        onClick={() => setOffset(offset + PAGE_SIZE)}
                        disabled={offset + PAGE_SIZE >= page.total}
                        className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm disabled:opacity-50"
                      >
                        Siguiente
                      </button>
                    </div>
                  </>
                )}
              </>
            )}
          </section>

          <section aria-labelledby="auditoria-titulo" className="space-y-3">
            <h2 id="auditoria-titulo" className="font-semibold">
              Auditoría final
            </h2>
            <div className="card-surface">
              <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-4">
                <dt className="text-[var(--color-text-muted)]">Usuario</dt>
                <dd>{user?.username ?? '—'}</dd>
                <dt className="text-[var(--color-text-muted)]">Productos seleccionados</dt>
                <dd className="tabular-nums">{seleccion.size.toLocaleString('es')}</dd>
                <dt className="text-[var(--color-text-muted)]">Celdas seleccionadas</dt>
                <dd className="tabular-nums">{totalCeldas.toLocaleString('es')}</dd>
                <dt className="text-[var(--color-text-muted)]">Archivo destino</dt>
                <dd className="truncate">{analisis.excel.ruta_redactada}</dd>
              </dl>
              <button
                type="button"
                onClick={() => previewMutation.mutate()}
                disabled={seleccion.size === 0 || previewMutation.isPending}
                aria-busy={previewMutation.isPending}
                className="btn-primary mt-3"
              >
                {previewMutation.isPending
                  ? 'Generando auditoría…'
                  : `Generar auditoría previa (${totalCeldas} celdas)`}
              </button>
              {previewMutation.isError && <ErrorBanner error={previewMutation.error} />}
            </div>

            {previewResult && (
              <>
                <AuditPreviewPanel preview={previewResult.auditoria} />
                <DryRunPanel
                  previewId={previewResult.preview_id}
                  puedeGuardarse={previewResult.auditoria.resumen.puede_guardarse}
                  requiereRevision={previewResult.auditoria.resumen.requiere_revision}
                />
                <CommitPanel
                  previewId={previewResult.preview_id}
                  puedeGuardarse={previewResult.auditoria.resumen.puede_guardarse}
                  requiereRevision={previewResult.auditoria.resumen.requiere_revision}
                  productos={previewResult.productos_seleccionados}
                  celdas={previewResult.celdas_seleccionadas}
                  onCommitted={() => {
                    // Un preview solo puede consumirse una vez: tras guardar,
                    // el análisis en pantalla ya no refleja el archivo real.
                    setPreviewResult(null)
                    setSeleccion(new Map())
                    analisisMutation.mutate()
                  }}
                />
              </>
            )}
          </section>
        </>
      )}
    </div>
  )
}
