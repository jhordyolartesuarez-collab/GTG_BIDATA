import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import * as dashboardApi from '../../api/dashboard'
import { LoadingBlock, ErrorBanner, EmptyState } from '../../components/feedback/StateViews'
import { buildProductEditUrl } from '../../utils/productRoutes'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import {
  ORIGEN_DASHBOARD,
  buildProductsUrl,
  type ProductFilters,
} from '../../utils/productFilters'
import type { GroupBreakdown, PendingFilterDef } from '../../types/api'

/** Todo enlace de esta página al listado pasa por aquí: nunca se escribe un
 * `/productos?...` a mano. Marca el origen para poder ofrecer "Volver al
 * dashboard" aunque se llegue por recarga directa o enlace compartido. */
function urlListado(filters: ProductFilters): string {
  return buildProductsUrl(filters, ORIGEN_DASHBOARD)
}

function Card({
  label,
  value,
  to,
  tone,
  aviso,
}: {
  label: string
  value: string | number
  to?: string
  tone?: 'danger' | 'warning' | 'success' | 'default'
  /** Lo que la mascota explica al señalar esta tarjeta (docs/MASCOTA.md). */
  aviso?: string
}) {
  const toneClass =
    tone === 'danger'
      ? 'card-surface--error text-[var(--color-danger)]'
      : tone === 'warning'
        ? 'card-surface--warning text-[var(--color-warning)]'
        : tone === 'success'
          ? 'card-surface--success text-[var(--color-success)]'
          : 'text-[var(--color-text)]'

  const content = (
    <div
      className={`card-surface ${to ? 'interactive-card' : ''} ${toneClass}`}
      data-mascota-aviso={aviso}
      data-mascota-gravedad={aviso ? 'media' : undefined}
      data-mascota-detalle={aviso ? 'Tócala para ver el listado filtrado.' : undefined}
      data-mascota-ir={aviso ? to : undefined}
    >
      <p className="text-2xl font-semibold tracking-tight">{value}</p>
      <p className="mt-1 text-sm text-[var(--color-text-muted)]">{label}</p>
    </div>
  )
  return to ? (
    <Link to={to} className="block focus-ring rounded-xl">
      {content}
    </Link>
  ) : (
    content
  )
}

function PendingRow({
  label,
  value,
  pendiente,
  tooltip,
}: {
  label: string
  value: number
  /** Id del catálogo. Es obligatorio: una fila de pendientes SIN filtro fue
   * exactamente el defecto que esta fase corrige, así que el tipo ya no
   * permite construir una. */
  pendiente: string
  tooltip?: string
}) {
  return (
    <Link
      to={urlListado({ pendiente: [pendiente] })}
      title={tooltip}
      className="flex items-center justify-between rounded-md px-3 py-2 text-sm hover:bg-[var(--color-neutral-bg)]"
    >
      <span>{label}</span>
      <span className="font-semibold text-[var(--color-warning)]">{value.toLocaleString('es')}</span>
    </Link>
  )
}

const AGRUPACIONES = [
  { id: 'marca', label: 'Marca' },
  { id: 'familia', label: 'Familia' },
  { id: 'subfamilia', label: 'Subfamilia' },
  { id: 'linea', label: 'Línea de negocio' },
] as const

/** Los atributos que cada agrupación aporta al filtro del listado, para que
 * pulsar una celda abra "esta marca + este pendiente" y no solo el pendiente. */
const CLAVE_FILTRO: Record<string, keyof ProductFilters> = {
  marca: 'marca',
  familia: 'familia',
  subfamilia: 'subfamilia',
  linea: 'l_negocio',
}

/**
 * Objetivo B: TODOS los pendientes por agrupación, no solo los errores
 * Campo/Valor que muestran las tablas de abajo.
 *
 * Se carga bajo demanda y en su propia petición: los 688 grupos de subfamilia
 * por 20 contadores pesan ~410 KB, y meterlos en `/complete` desharía la
 * optimización del acceso remoto de 2026-08-06. Quien no abre esta vista no
 * paga su peso; el cálculo, en cambio, es gratis porque sale de la misma
 * pasada canónica ya cacheada.
 */
function PendientesPorAgrupacion() {
  const [abierto, setAbierto] = useState(false)
  const [agrupacion, setAgrupacion] = useState<(typeof AGRUPACIONES)[number]['id']>('marca')

  const catalogoQuery = useQuery({
    queryKey: ['dashboard', 'filtros'],
    queryFn: ({ signal }) => dashboardApi.catalogoFiltros(signal),
    staleTime: Infinity,
    enabled: abierto,
  })
  const datosQuery = useQuery({
    queryKey: ['dashboard', 'pendientes', agrupacion],
    queryFn: ({ signal }) => dashboardApi.pendientesPorAgrupacion(agrupacion, signal),
    staleTime: 60_000,
    enabled: abierto,
  })

  // Aquí sí entran los subtipos de Campo/Valor: esta tabla es el desglose por
  // grupo que pide el objetivo B, no las tarjetas del dashboard. Se excluyen
  // los estados (ya tienen tarjeta) y los sinónimos (misma cifra, otro nombre).
  const columnas: PendingFilterDef[] = (catalogoQuery.data ?? []).filter(
    (f) => f.grupo !== 'estado' && f.alias_de === null,
  )

  return (
    <div className="card-surface">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Pendientes por agrupación</h2>
        <button
          type="button"
          onClick={() => setAbierto((v) => !v)}
          className="btn-secondary"
        >
          {abierto ? 'Ocultar' : 'Ver pendientes por Marca, Familia, Subfamilia y Línea'}
        </button>
      </div>

      {abierto && (
        <>
          <div className="mt-3 flex flex-wrap gap-2">
            {AGRUPACIONES.map((a) => (
              <button
                key={a.id}
                type="button"
                aria-pressed={agrupacion === a.id}
                onClick={() => setAgrupacion(a.id)}
                className={`min-h-11 rounded-md border px-3 text-sm ${
                  agrupacion === a.id
                    ? 'border-[var(--color-info)] bg-[var(--color-info-bg)] font-medium text-[var(--color-info)]'
                    : 'border-[var(--color-border)]'
                }`}
              >
                {a.label}
              </button>
            ))}
          </div>

          {datosQuery.isLoading && <LoadingBlock label="Cargando pendientes…" />}
          {datosQuery.isError && (
            <ErrorBanner error={datosQuery.error} onRetry={() => void datosQuery.refetch()} />
          )}

          {datosQuery.data && datosQuery.data.grupos.length === 0 && (
            <EmptyState title="Sin grupos" description="No hay productos para esta agrupación." />
          )}

          {datosQuery.data && datosQuery.data.grupos.length > 0 && columnas.length > 0 && (
            <>
              <div className="mt-3 max-h-96 overflow-auto">
                <table className="table-sticky-header w-full min-w-[900px] text-sm">
                  <thead>
                    <tr className="text-left text-[var(--color-text-muted)]">
                      <th scope="col" className="table-sticky-col px-2 py-2">
                        Grupo
                      </th>
                      <th scope="col" className="px-2 py-2 text-right">
                        Total
                      </th>
                      {columnas.map((c) => (
                        <th key={c.id} scope="col" className="px-2 py-2 text-right" title={c.tooltip}>
                          {c.etiqueta.replace(/^Pendientes de /, '')}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {datosQuery.data.grupos.slice(0, 50).map((g) => (
                      <tr key={g.nombre} className="border-t border-[var(--color-border)]">
                        <td className="table-sticky-col px-2 py-1.5 font-medium">{g.nombre}</td>
                        <td className="px-2 py-1.5 text-right tabular-nums">
                          <Link
                            className="underline"
                            to={buildProductsUrl(
                              { [CLAVE_FILTRO[agrupacion]]: g.nombre },
                              ORIGEN_DASHBOARD,
                            )}
                          >
                            {g.total.toLocaleString('es')}
                          </Link>
                        </td>
                        {columnas.map((c) => {
                          const n = g.pendientes[c.id] ?? 0
                          return (
                            <td key={c.id} className="px-2 py-1.5 text-right tabular-nums">
                              {n === 0 ? (
                                <span className="text-[var(--color-text-muted)]">—</span>
                              ) : (
                                <Link
                                  className="underline"
                                  title={`${g.nombre} · ${c.etiqueta}`}
                                  to={buildProductsUrl(
                                    { [CLAVE_FILTRO[agrupacion]]: g.nombre, pendiente: [c.id] },
                                    ORIGEN_DASHBOARD,
                                  )}
                                >
                                  {n.toLocaleString('es')}
                                </Link>
                              )}
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-xs text-[var(--color-text-muted)]">
                {datosQuery.data.grupos.length > 50
                  ? `Mostrando los 50 grupos más grandes de ${datosQuery.data.grupos.length.toLocaleString('es')}. `
                  : ''}
                Cada cifra abre el listado con ese grupo y ese pendiente aplicados a la vez.
              </p>
            </>
          )}
        </>
      )}
    </div>
  )
}

function GroupTable({ title, data }: { title: string; data: GroupBreakdown[] | undefined }) {
  if (!data) return <LoadingBlock label={`Cargando ${title}…`} />
  if (data.length === 0) return <EmptyState title={`Sin datos de ${title}`} />
  return (
    <div className="card-surface">
      <h3 className="font-semibold">{title}</h3>
      <p className="mt-1 text-xs text-[var(--color-text-muted)]">
        Completo = sin ningún Error Campo/Valor. Pendiente = con al menos uno.
      </p>
      <div className="mt-3 max-h-72 overflow-auto">
        <table className="w-full min-w-[420px] text-sm">
          <thead>
            <tr className="text-left text-[var(--color-text-muted)]">
              <th scope="col" className="pb-2">
                Nombre
              </th>
              <th scope="col" className="pb-2 text-right">
                Total
              </th>
              <th scope="col" className="pb-2 text-right">
                Completos
              </th>
              <th scope="col" className="pb-2 text-right">
                Pendientes
              </th>
            </tr>
          </thead>
          <tbody>
            {data.slice(0, 15).map((g) => (
              <tr key={g.nombre} className="border-t border-[var(--color-border)]">
                <td className="py-1.5">{g.nombre}</td>
                <td className="py-1.5 text-right tabular-nums">{g.total}</td>
                {/* Cantidad absoluta SIEMPRE junto al porcentaje, nunca solo el
                    porcentaje: 75 % de 4 y 75 % de 4.000 no son lo mismo. */}
                <td className="py-1.5 text-right tabular-nums text-[var(--color-success)]">
                  {g.completos} ({g.porcentaje_completo}%)
                </td>
                <td className="py-1.5 text-right tabular-nums text-[var(--color-warning)]">
                  {g.pendientes} ({g.porcentaje_pendiente}%)
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

const ETIQUETA_TIPO: Record<string, string> = {
  REQUIRED_FIRST_FIELD_MISSING: 'Campo1 obligatorio vacío',
  REQUIRED_FIRST_VALUE_MISSING: 'Valor1 obligatorio vacío',
  FIELD_WITHOUT_VALUE: 'Campo sin Valor',
  VALUE_WITHOUT_FIELD: 'Valor sin Campo',
  INTERMEDIATE_PAIR_GAP: 'Hueco entre parejas',
  NO_TECHNICAL_SPECIFICATIONS: 'Sin especificaciones',
}

function CampoValorDetallePanel({ onClose }: { onClose: () => void }) {
  const [tipo, setTipo] = useState<string>('')
  const query = useQuery({
    queryKey: ['dashboard', 'campo-valor-detalle', tipo],
    queryFn: ({ signal }) => dashboardApi.detalleCampoValor(tipo || undefined, signal),
  })

  return (
    <div className="card-surface card-surface--error section-enter">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Desglose de errores Campo/Valor</h2>
        <button
          type="button"
          onClick={onClose}
          className="btn-secondary"
        >
          Ocultar desglose
        </button>
      </div>

      {query.isLoading && <LoadingBlock label="Cargando desglose…" />}
      {query.isError && <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />}

      {query.data && (
        <>
          <p className="mt-2 text-sm">
            <strong>{query.data.total_productos_afectados}</strong> producto(s) afectado(s), con{' '}
            <strong>{query.data.total_incidencias}</strong> incidencia(s) en total. Un producto con
            varias incidencias cuenta una sola vez en el indicador.
          </p>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <label className="text-sm" htmlFor="filtro-tipo-error">
              Filtrar por tipo:
            </label>
            <select
              id="filtro-tipo-error"
              value={tipo}
              onChange={(e) => setTipo(e.target.value)}
              className="input-field text-sm"
            >
              <option value="">Todos los tipos</option>
              {Object.entries(query.data.por_tipo).map(([codigo, n]) => (
                <option key={codigo} value={codigo}>
                  {ETIQUETA_TIPO[codigo] ?? codigo} ({n})
                </option>
              ))}
            </select>
          </div>

          <div className="mt-3 max-h-96 overflow-auto">
            <table className="w-full min-w-[420px] text-sm">
              <thead>
                <tr className="text-left text-[var(--color-text-muted)]">
                  <th scope="col" className="pb-2">Modelo</th>
                  <th scope="col" className="pb-2">SKU</th>
                  <th scope="col" className="pb-2">Incidencias</th>
                  <th scope="col" className="pb-2">Detalle</th>
                </tr>
              </thead>
              <tbody>
                {query.data.productos.map((p) => (
                  <tr key={p.modelo} className="border-t border-[var(--color-border)] align-top">
                    <td className="py-1.5">
                      <Link
                        to={buildProductEditUrl(p.modelo)}
                        className="text-[var(--color-info)] underline"
                      >
                        {p.modelo}
                      </Link>
                    </td>
                    <td className="py-1.5">{p.sku}</td>
                    <td className="py-1.5 tabular-nums">{p.cantidad_incidencias}</td>
                    <td className="py-1.5">
                      <ul className="space-y-0.5">
                        {p.incidencias.map((i, n) => (
                          <li key={n}>
                            <span className="font-medium">{ETIQUETA_TIPO[i.tipo] ?? i.tipo}</span>
                            {i.numero_pareja != null && (
                              <span className="text-[var(--color-text-muted)]">
                                {' '}
                                — pareja {i.numero_pareja} ({i.columna_campo}/{i.columna_valor})
                              </span>
                            )}
                          </li>
                        ))}
                      </ul>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}

export function DashboardPage() {
  useDocumentTitle('Dashboard')
  const [verDetalle, setVerDetalle] = useState(false)
  const dashboardQuery = useQuery({
    queryKey: ['dashboard', 'complete'],
    queryFn: ({ signal }) => dashboardApi.completo(signal),
    staleTime: 60_000,
    // Mientras el servidor recalcula en segundo plano, se vuelve a preguntar
    // cada pocos segundos para sustituir los datos anteriores por los nuevos
    // en cuanto estén. Al terminar, el sondeo se detiene solo: nunca queda
    // una consulta periódica indefinida contra el backend.
    refetchInterval: (query) => (query.state.data?.metadata.actualizando ? 3000 : false),
  })

  // El catálogo es estático mientras el backend no cambie de versión: no
  // depende del contenido del Excel, así que no caduca con el dashboard.
  const catalogoQuery = useQuery({
    queryKey: ['dashboard', 'filtros'],
    queryFn: ({ signal }) => dashboardApi.catalogoFiltros(signal),
    staleTime: Infinity,
  })

  // `isLoading` (a diferencia de `isFetching`) solo es true antes de la
  // primera carga exitosa -- nunca vuelve a activarse en refetches
  // posteriores (Reintentar), así que no hace falta "resetear" el aviso.
  const [showSlowNotice, setShowSlowNotice] = useState(false)
  useEffect(() => {
    if (!dashboardQuery.isLoading) return
    const t = setTimeout(() => setShowSlowNotice(true), 2500)
    return () => clearTimeout(t)
  }, [dashboardQuery.isLoading])

  if (dashboardQuery.isLoading) {
    return (
      <LoadingBlock
        label={
          showSlowNotice
            ? 'Cargando dashboard… la primera carga puede tardar unos segundos.'
            : 'Cargando dashboard…'
        }
      />
    )
  }
  if (dashboardQuery.isError)
    return <ErrorBanner error={dashboardQuery.error} onRetry={() => void dashboardQuery.refetch()} />

  const data = dashboardQuery.data!
  const s = data.summary
  const lastUpdated = new Date(data.metadata.generated_at).toLocaleTimeString('es')

  // "Pendientes por sección" se pinta desde el catálogo del servidor, no desde
  // una lista escrita aquí: así una bandera nueva aparece sola y ninguna puede
  // quedarse sin enlace.
  //
  // Solo el grupo "seccion". Los subtipos de Campo/Valor NO vuelven aquí: la
  // unificación del 2026-08-13 los retiró a propósito porque sumar
  // "Sin especificaciones" junto a "Errores Campo/Valor" contaba dos veces el
  // mismo producto. Su desglose sigue estando en su propio panel, y como
  // FILTRO existen igual (chips, agrupaciones, URL).
  const filasPendientes = (catalogoQuery.data ?? []).filter((f) => f.grupo === 'seccion')

  return (
    <div className="page-shell space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="page-title">Dashboard</h1>
        <div className="flex items-center gap-3 text-sm text-[var(--color-text-muted)]">
          <span>
            Última actualización: {lastUpdated}
            {data.metadata.cached ? ' (caché)' : ''}
          </span>
          <button
            type="button"
            onClick={() => void dashboardQuery.refetch()}
            disabled={dashboardQuery.isFetching}
            className="rounded-md border border-[var(--color-border)] px-3 py-1 font-medium text-[var(--color-text)] hover:bg-[var(--color-neutral-bg)] disabled:opacity-50"
          >
            {dashboardQuery.isFetching ? 'Actualizando…' : 'Reintentar'}
          </button>
        </div>
      </div>
      <p className="text-sm text-[var(--color-text-muted)]">
        Resumen del estado de BD_PRODUCTOS: pendientes, avance y filtros rápidos hacia el listado.
      </p>

      {/* Nunca se oculta que se están mostrando datos anteriores, y nunca se
          sustituyen por una pantalla vacía mientras llega el recálculo. */}
      {data.metadata.actualizando && (
        <p
          role="status"
          className="rounded-md border border-[var(--color-warning)] bg-[var(--color-warning-bg)] px-3 py-2 text-sm text-[var(--color-warning)]"
        >
          Actualizando datos…{' '}
          {data.metadata.stale
            ? 'mientras tanto se muestran los últimos datos válidos, de antes del último cambio.'
            : 'se está comprobando que estos datos sigan al día.'}
        </p>
      )}

      {/* Indicadores principales. "Errores Campo/Valor" es UNO solo y cuenta
          productos únicos: absorbe los antiguos "Sin especificaciones", "Con
          huecos intermedios" y "Total errores", que eran subconjuntos o
          incidencias mostradas como si fueran magnitudes equiparables. */}
      <div className="stagger-in grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        <Card label="Total de productos" value={s.total_productos.toLocaleString('es')} to={urlListado({})} />
        <Card
          label="Errores Campo/Valor (productos)"
          value={s.productos_con_errores_campo_valor.toLocaleString('es')}
          tone="danger"
          aviso={
            s.productos_con_errores_campo_valor > 0
              ? `${s.productos_con_errores_campo_valor.toLocaleString('es')} productos con errores Campo/Valor`
              : undefined
          }
          to={urlListado({ con_errores: true })}
        />
        <Card
          label="FT.WEB actual = SI"
          value={s.ft_web_actual_si.toLocaleString('es')}
          to={urlListado({ ft_web_actual: 'SI' })}
        />
        <Card
          label="FT.WEB actual = NO"
          value={s.ft_web_actual_no.toLocaleString('es')}
          to={urlListado({ ft_web_actual: 'NO' })}
        />
        <Card
          label="VIGENTE"
          value={s.vigente.toLocaleString('es')}
          tone="success"
          to={urlListado({ vigente_actual: 'VIGENTE' })}
        />
        <Card
          label="DESCONTINUADO"
          value={s.descontinuado.toLocaleString('es')}
          tone="danger"
          to={urlListado({ vigente_actual: 'DESCONTINUADO' })}
        />
      </div>

      <div className="flex flex-wrap items-center gap-3 text-sm">
        <span>
          Completos: <strong className="text-[var(--color-success)]">{s.productos_completos.toLocaleString('es')}</strong>
        </span>
        <span>
          Pendientes: <strong className="text-[var(--color-warning)]">{s.productos_pendientes.toLocaleString('es')}</strong>
        </span>
        <button
          type="button"
          onClick={() => setVerDetalle((v) => !v)}
          className="rounded-md border border-[var(--color-border)] px-3 py-1 font-medium"
        >
          {verDetalle ? 'Ocultar desglose' : 'Ver desglose de errores Campo/Valor'}
        </button>
      </div>

      {verDetalle && <CampoValorDetallePanel onClose={() => setVerDetalle(false)} />}

      <div className="card-surface">
        <h2 className="font-semibold">Pendientes por sección</h2>
        {catalogoQuery.isError && (
          <ErrorBanner
            error={catalogoQuery.error}
            onRetry={() => void catalogoQuery.refetch()}
          />
        )}
        <div className="mt-2 grid grid-cols-1 sm:grid-cols-2">
          {filasPendientes.map((f) => (
            <PendingRow
              key={f.id}
              pendiente={f.id}
              value={s.pendientes?.[f.id] ?? 0}
              label={f.etiqueta}
              tooltip={f.tooltip}
            />
          ))}
        </div>
        <p className="mt-2 px-3 text-xs text-[var(--color-text-muted)]">
          Cada fila abre el listado ya filtrado por ese pendiente. La cifra y el filtro salen del
          mismo cálculo, así que el total del listado coincide siempre con el número mostrado.
        </p>
      </div>

      <PendientesPorAgrupacion />


      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <GroupTable title="Por marca" data={data.por_marca} />
        <GroupTable title="Por familia" data={data.por_familia} />
        <GroupTable title="Por línea de negocio" data={data.por_linea_negocio} />
      </div>
    </div>
  )
}
