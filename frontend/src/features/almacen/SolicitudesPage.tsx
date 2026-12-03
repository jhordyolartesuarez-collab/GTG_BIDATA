// Solicitudes de repuestos. El encargado del almacén ve la bandeja de todas
// (las abiertas primero); el resto, solo las suyas. Se refresca sola. Cada tarjeta
// ya muestra lo pedido (con foto) y en qué paso va, antes de abrirla.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import type { EstadoSolicitud, LineaResumen, SolicitudResumen } from '../../api/almacen'
import { StatusBadge } from '../../components/common/StatusBadge'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useAuth } from '../auth/AuthContext'
import { ESTADO_TEXTO, fechaHora, tonoEstado, ubicacion } from './comun'
import { FotoRepuesto } from './Piezas'
import { ListaViva } from '../../components/common/ListaViva'

type Vista = 'abiertas' | 'todas' | 'mias'

export function SolicitudesPage() {
  useDocumentTitle('Solicitudes de repuestos')
  const { user } = useAuth()
  const catalogos = useQuery({ queryKey: ['almacen', 'catalogos'], queryFn: ({ signal }) => api.obtenerCatalogos(signal) })
  const atiende = Boolean(catalogos.data?.es_almacen) || user?.role === 'ADMINISTRADOR'
  const [vista, setVista] = useState<Vista>('abiertas')
  const filtros = atiende && vista !== 'mias'
    ? { todas: true, estado: vista === 'abiertas' ? 'ABIERTAS' : undefined }
    : {}
  const query = useQuery({
    queryKey: ['almacen', 'solicitudes', filtros],
    queryFn: ({ signal }) => api.listarSolicitudes(filtros, signal),
    refetchInterval: 15_000,
    enabled: catalogos.isSuccess,
  })

  return (
    <div className="page-shell flex flex-col gap-3">
      <header className="flex flex-wrap items-center gap-2">
        <h1 className="page-title">Solicitudes de repuestos</h1>
        <Link to="/almacen" className="btn-primary ml-auto text-sm">+ Nueva (desde Consulta)</Link>
      </header>
      {atiende && (
        <div role="tablist" aria-label="Qué solicitudes ver" className="flex flex-wrap gap-1">
          {([['abiertas', 'Por atender'], ['todas', 'Todas'], ['mias', 'Mías']] as const).map(([v, t]) => (
            <button key={v} type="button" role="tab" aria-selected={vista === v}
              className={vista === v ? 'btn-primary text-sm' : 'btn-secondary text-sm'} onClick={() => setVista(v)}>{t}</button>
          ))}
        </div>
      )}
      {query.isPending || catalogos.isPending ? (
        <LoadingBlock label="Cargando solicitudes…" />
      ) : query.isError ? (
        <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.solicitudes.length === 0 ? (
        <EmptyState title="Sin solicitudes" description={atiende && vista === 'abiertas' ? 'No hay nada por atender.' : 'Cuando pidas un repuesto aparecerá acá.'} />
      ) : (
        <ListaViva className="grid grid-cols-1 gap-2 xl:grid-cols-2">
          {query.data.solicitudes.map((s) => <Tarjeta key={s.id} s={s} />)}
        </ListaViva>
      )}
    </div>
  )
}

// Pasos: enviada -> aprobada -> entregada. Rechazada/cancelada llenan la barra en su color.
const PASOS: Record<EstadoSolicitud, [number, string]> = {
  ENVIADA: [1, 'var(--color-warning)'],
  APROBADA: [2, 'var(--color-info)'],
  ENTREGADA: [3, 'var(--color-success)'],
  RECHAZADA: [3, 'var(--color-danger)'],
  CANCELADA: [3, 'var(--color-neutral)'],
}

function Tarjeta({ s }: { s: SolicitudResumen }) {
  const [abierta, setAbierta] = useState(false)
  const [pasos, color] = PASOS[s.estado]
  const [primera, ...resto] = s.lineas
  return (
    <li className="card-surface interactive-card flex flex-col gap-2 p-3">
      <div className="flex items-center gap-3">
        <span aria-hidden="true" className="alm-icono bg-[var(--color-info-bg)] text-xs font-semibold text-[var(--color-info)]">
          {s.solicitante.slice(0, 2)}
        </span>
        <div className="min-w-0">
          <Link to={`/almacen/solicitudes/${s.id}`} className="font-semibold underline-offset-2 hover:underline">
            #{s.id} · {s.solicitante}
          </Link>
          <p className="text-xs text-[var(--color-text-muted)]">
            {fechaHora(s.creado_at)} · {s.ref_numero ?? 'nota'} · {s.motivo.toLowerCase()} · {s.area.toLowerCase()}
          </p>
        </div>
        <span className={`ml-auto flex-none ${s.estado === 'ENVIADA' ? 'alm-late' : ''}`}>
          <StatusBadge label={ESTADO_TEXTO[s.estado]} tone={tonoEstado(s.estado)} />
        </span>
      </div>
      <div className="flex gap-1" aria-hidden="true">
        {[1, 2, 3].map((n) => (
          <div key={n} className="alm-paso"><span style={{ width: n <= pasos ? '100%' : 0, background: color }} /></div>
        ))}
      </div>
      {primera && <Linea l={primera} />}
      {resto.length > 0 && (
        <div className="alm-acordeon" data-abierto={abierta}>
          <div className="flex flex-col gap-2" inert={!abierta}>{resto.map((l) => <Linea key={l.codigo} l={l} />)}</div>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--color-text-muted)]">
        {resto.length > 0 && (
          <button type="button" className="underline-offset-2 hover:underline" aria-expanded={abierta} onClick={() => setAbierta((a) => !a)}>
            {abierta ? 'Ver menos' : `+${resto.length} repuesto${resto.length === 1 ? '' : 's'} más`} <span className="alm-chev">▾</span>
          </button>
        )}
        {s.atendido_por && <span>Atendió {s.atendido_por}</span>}
        <Link to={`/almacen/solicitudes/${s.id}`} className="btn-secondary ml-auto px-3 text-xs">Abrir →</Link>
      </div>
    </li>
  )
}

function Linea({ l }: { l: LineaResumen }) {
  const aprobada = l.cantidad_aprobada !== null && l.cantidad_aprobada !== l.cantidad_pedida
  return (
    <div className="flex items-center gap-3">
      <FotoRepuesto foto_sku={l.foto_sku} foto_modelo={l.foto_modelo} tam={44} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm">{l.descripcion}</p>
        <p className="text-xs text-[var(--color-text-muted)]">{l.codigo} · ubic. {ubicacion(l)}</p>
      </div>
      <span className="whitespace-nowrap font-semibold">
        ×{l.cantidad_pedida}{aprobada && <span className="text-xs font-normal text-[var(--color-text-muted)]"> (aprob. {l.cantidad_aprobada})</span>}
      </span>
    </div>
  )
}
