import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import * as dashboardApi from '../../api/dashboard'
import { LoadingBlock, ErrorBanner, EmptyState } from '../../components/feedback/StateViews'
import { buildProductEditUrl } from '../../utils/productRoutes'
import type { GroupBreakdown } from '../../types/api'

function Card({
  label,
  value,
  to,
  tone,
}: {
  label: string
  value: string | number
  to?: string
  tone?: 'danger' | 'warning' | 'success' | 'default'
}) {
  const toneClass =
    tone === 'danger'
      ? 'border-[var(--color-danger)] text-[var(--color-danger)]'
      : tone === 'warning'
        ? 'border-[var(--color-warning)] text-[var(--color-warning)]'
        : tone === 'success'
          ? 'border-[var(--color-success)] text-[var(--color-success)]'
          : 'border-[var(--color-border)] text-[var(--color-text)]'

  const content = (
    <div
      className={`rounded-xl border bg-[var(--color-surface)] p-4 shadow-sm transition-shadow hover:shadow-md ${toneClass}`}
    >
      <p className="text-2xl font-semibold tracking-tight">{value}</p>
      <p className="mt-1 text-sm text-[var(--color-text-muted)]">{label}</p>
    </div>
  )
  return to ? (
    <Link to={to} className="block transition-transform hover:-translate-y-0.5 motion-reduce:hover:translate-y-0">
      {content}
    </Link>
  ) : (
    content
  )
}

function PendingRow({ label, value, to }: { label: string; value: number; to: string }) {
  return (
    <Link
      to={to}
      className="flex items-center justify-between rounded-md px-3 py-2 text-sm hover:bg-[var(--color-neutral-bg)]"
    >
      <span>{label}</span>
      <span className="font-semibold text-[var(--color-warning)]">{value.toLocaleString('es')}</span>
    </Link>
  )
}

function GroupTable({ title, data }: { title: string; data: GroupBreakdown[] | undefined }) {
  if (!data) return <LoadingBlock label={`Cargando ${title}…`} />
  if (data.length === 0) return <EmptyState title={`Sin datos de ${title}`} />
  return (
    <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
      <h3 className="font-semibold">{title}</h3>
      <p className="mt-1 text-xs text-[var(--color-text-muted)]">
        Completo = sin ningún Error Campo/Valor. Pendiente = con al menos uno.
      </p>
      <div className="mt-3 max-h-72 overflow-y-auto">
        <table className="w-full text-sm">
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
    <div className="rounded-lg border border-[var(--color-danger)] bg-[var(--color-surface)] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Desglose de errores Campo/Valor</h2>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm"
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
              className="rounded-md border border-[var(--color-border)] bg-transparent px-3 py-2 text-sm"
            >
              <option value="">Todos los tipos</option>
              {Object.entries(query.data.por_tipo).map(([codigo, n]) => (
                <option key={codigo} value={codigo}>
                  {ETIQUETA_TIPO[codigo] ?? codigo} ({n})
                </option>
              ))}
            </select>
          </div>

          <div className="mt-3 max-h-96 overflow-y-auto">
            <table className="w-full text-sm">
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

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold">Dashboard</h1>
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
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        <Card label="Total de productos" value={s.total_productos.toLocaleString('es')} to="/productos" />
        <Card
          label="Errores Campo/Valor (productos)"
          value={s.productos_con_errores_campo_valor.toLocaleString('es')}
          tone="danger"
          to="/productos?con_errores=true"
        />
        <Card
          label="FT.WEB actual = SI"
          value={s.ft_web_actual_si.toLocaleString('es')}
          to="/productos?ft_web_actual=SI"
        />
        <Card
          label="FT.WEB actual = NO"
          value={s.ft_web_actual_no.toLocaleString('es')}
          to="/productos?ft_web_actual=NO"
        />
        <Card
          label="VIGENTE"
          value={s.vigente.toLocaleString('es')}
          tone="success"
          to="/productos?vigente_actual=VIGENTE"
        />
        <Card
          label="DESCONTINUADO"
          value={s.descontinuado.toLocaleString('es')}
          tone="danger"
          to="/productos?vigente_actual=DESCONTINUADO"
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

      <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
        <h2 className="font-semibold">Pendientes por sección</h2>
        <div className="mt-2 grid grid-cols-1 sm:grid-cols-2">
          <PendingRow label="Pendientes de Aplicación" value={s.pendientes_aplicacion} to="/productos" />
          <PendingRow
            label="Pendientes de Recomendaciones"
            value={s.pendientes_recomendaciones}
            to="/productos"
          />
          <PendingRow
            label="Pendientes de Observaciones"
            value={s.pendientes_observaciones}
            to="/productos"
          />
          <PendingRow label="Pendientes de Accesorios" value={s.pendientes_accesorios} to="/productos" />
          <PendingRow label="Pendientes de Medidas" value={s.pendientes_medidas} to="/productos" />
          <PendingRow label="Pendientes de Peso" value={s.pendientes_peso} to="/productos" />
          <PendingRow label="Pendientes de Empaque" value={s.pendientes_empaque} to="/productos" />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <GroupTable title="Por marca" data={data.por_marca} />
        <GroupTable title="Por familia" data={data.por_familia} />
        <GroupTable title="Por línea de negocio" data={data.por_linea_negocio} />
      </div>
    </div>
  )
}
