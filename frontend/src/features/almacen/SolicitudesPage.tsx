// Solicitudes de repuestos. El encargado del almacén ve la bandeja de todas
// (las abiertas primero); el resto, solo las suyas. Se refresca sola.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import { StatusBadge } from '../../components/common/StatusBadge'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useAuth } from '../auth/AuthContext'
import { ESTADO_TEXTO, fechaHora, tonoEstado } from './comun'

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
        <ul className="grid grid-cols-1 gap-2 xl:grid-cols-2">
          {query.data.solicitudes.map((s) => (
            <li key={s.id} className="card-surface flex flex-col gap-1 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <Link to={`/almacen/solicitudes/${s.id}`} className="font-semibold underline-offset-2 hover:underline">
                  #{s.id} · {s.solicitante}
                </Link>
                <StatusBadge label={ESTADO_TEXTO[s.estado]} tone={tonoEstado(s.estado)} />
                <span className="ml-auto text-xs text-[var(--color-text-muted)]">{fechaHora(s.creado_at)}</span>
              </div>
              <p className="text-sm">
                {s.n_lineas} repuesto(s), {s.unidades} unidad(es) · {s.ref_numero ?? 'nota'} · {s.motivo.toLowerCase()} · {s.area.toLowerCase()}
              </p>
              {s.atendido_por && <p className="text-xs text-[var(--color-text-muted)]">Atendió {s.atendido_por}</p>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
