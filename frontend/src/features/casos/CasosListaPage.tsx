// Lista de casos de Fotos de fuentes. "Me toca" primero: lo que espera una
// decisión de esta persona (o un caso que tiene asignado). Se actualiza sola
// con el stream general de casos (un solo SSE para toda la lista).
import { useCallback, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/casos'
import type { CasoResumen } from '../../api/casos'
import { StatusBadge } from '../../components/common/StatusBadge'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AvisoConexion } from './AvisoConexion'
import { ESTADO_TEXTO, fechaHora, tonoEstado, tonoPrioridad } from './formato'
import { useCasosEnVivo, useRecargarAlReconectar } from './useCasosEnVivo'

type Vista = 'mios' | 'abiertos' | 'cerrados'

const VISTAS: { valor: Vista; texto: string }[] = [
  { valor: 'mios', texto: 'Me toca' },
  { valor: 'abiertos', texto: 'Abiertos' },
  { valor: 'cerrados', texto: 'Todos (con cerrados)' },
]

const ORDEN_PRIORIDAD: Record<string, number> = { URGENTE: 0, ALTA: 1, NORMAL: 2, BAJA: 3 }

function coincide(c: CasoResumen, texto: string): boolean {
  if (!texto) return true
  const t = texto.toLowerCase()
  return [c.modelo, c.packing_id, c.sku, c.codigo, c.descripcion, c.responsable, String(c.id)]
    .some((v) => v && v.toLowerCase().includes(t))
}

function FilaCaso({ c, enVentana }: { c: CasoResumen; enVentana: boolean }) {
  return (
    <li className="card-surface flex flex-col gap-1 p-3" data-caso-id={c.id}>
      <div className="flex flex-wrap items-center gap-2">
        <Link to={api.rutaCaso(c.id, enVentana)} className="font-semibold underline-offset-2 hover:underline">
          #{c.id} · {c.modelo}
        </Link>
        <StatusBadge label={ESTADO_TEXTO[c.estado] ?? c.estado_texto} tone={tonoEstado(c.estado)} />
        {c.prioridad !== 'NORMAL' && <StatusBadge label={c.prioridad.toLowerCase()} tone={tonoPrioridad(c.prioridad)} />}
        {c.te_toca && <StatusBadge label="Te toca" tone="warning" />}
        <button type="button" className="btn-secondary ml-auto px-2 text-xs" aria-label={`Abrir el caso ${c.id} en ventana propia`}
          onClick={() => api.abrirEnVentanaPropia(api.rutaCaso(c.id, true))}>↗</button>
      </div>
      <p className="text-sm text-[var(--color-text-muted)]">
        Packing {c.packing_id}
        {c.sede_actual && ` · ${c.sede_actual}${c.sede_destino && c.sede_destino !== c.sede_actual ? ` → ${c.sede_destino}` : ''}`}
        {c.cantidad ? ` · ${c.cantidad} u.` : ''}
        {' · '}Responsable: {c.responsable ?? 'sin asignar'}
      </p>
      {c.observacion && <p className="line-clamp-2 text-sm">{c.observacion}</p>}
      <p className="text-xs text-[var(--color-text-muted)]">Actualizado {fechaHora(c.actualizado_at)}</p>
    </li>
  )
}

function Lista({ enVentana }: { enVentana: boolean }) {
  useDocumentTitle('Casos')
  const qc = useQueryClient()
  const [vista, setVista] = useState<Vista>('mios')
  const [estado, setEstado] = useState('')
  const [texto, setTexto] = useState('')

  const query = useQuery({
    queryKey: ['casos', vista],
    queryFn: ({ signal }) => api.listarCasos({ mios: vista === 'mios', cerrados: vista === 'cerrados' }, signal),
  })

  const recargar = useCallback(() => void qc.invalidateQueries({ queryKey: ['casos'] }), [qc])
  const conexion = useCasosEnVivo({ onEvento: recargar })
  useRecargarAlReconectar(conexion, recargar)

  const casos = useMemo(() => (query.data?.casos ?? [])
    .filter((c) => (!estado || c.estado === estado) && coincide(c, texto.trim()))
    .sort((a, b) => Number(b.te_toca) - Number(a.te_toca)
      || (ORDEN_PRIORIDAD[a.prioridad] ?? 2) - (ORDEN_PRIORIDAD[b.prioridad] ?? 2)
      || b.actualizado_at.localeCompare(a.actualizado_at)),
  [query.data, estado, texto])

  return (
    <div className="flex flex-col gap-3">
      <header className="flex flex-wrap items-center gap-2">
        <h1 className="page-title">Casos de Control Packing UL</h1>
        {!enVentana && (
          <button type="button" className="btn-secondary ml-auto text-sm" onClick={() => api.abrirEnVentanaPropia('/fotos-fuentes/casos/ventana')}>
            ↗ Abrir en ventana propia
          </button>
        )}
      </header>
      <p className="text-sm text-[var(--color-text-muted)]">
        Un caso nace de una observación en la hoja de revisión del packing (botón «Abrir caso»).
      </p>
      <AvisoConexion estado={conexion} />

      <div className="flex flex-wrap items-end gap-2">
        <div role="tablist" aria-label="Qué casos ver" className="flex flex-wrap gap-1">
          {VISTAS.map((v) => (
            <button key={v.valor} type="button" role="tab" aria-selected={vista === v.valor}
              className={vista === v.valor ? 'btn-primary text-sm' : 'btn-secondary text-sm'} onClick={() => setVista(v.valor)}>
              {v.texto}
            </button>
          ))}
        </div>
        <label className="flex flex-col gap-1 text-xs">Estado
          <select className="input-field text-base" value={estado} onChange={(e) => setEstado(e.target.value)}>
            <option value="">Todos</option>
            {Object.entries(ESTADO_TEXTO)
              .filter(([k]) => vista === 'cerrados' || k !== 'CERRADO')
              .map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="flex min-w-0 flex-1 flex-col gap-1 text-xs">Buscar
          <input type="search" className="input-field text-base" placeholder="Modelo, packing, código, responsable…"
            value={texto} onChange={(e) => setTexto(e.target.value)} />
        </label>
      </div>

      {query.isPending ? (
        query.fetchStatus === 'paused'
          ? <p role="status" className="text-sm text-[var(--color-text-muted)]">Sin conexión a internet: la lista se cargará al volver la red.</p>
          : <LoadingBlock label="Cargando casos…" />
      ) : query.isError ? (
        <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
      ) : casos.length === 0 ? (
        <EmptyState
          title={vista === 'mios' ? 'Nada pendiente para ti' : 'Sin casos'}
          description={vista === 'mios' ? 'Cuando un caso espere una decisión tuya aparecerá acá.' : 'No hay casos con estos filtros.'}
        />
      ) : (
        <ul className="grid grid-cols-1 gap-2 xl:grid-cols-2">
          {casos.map((c) => <FilaCaso key={c.id} c={c} enVentana={enVentana} />)}
        </ul>
      )}
    </div>
  )
}

export function CasosListaPage() {
  return <div className="page-shell"><Lista enVentana={false} /></div>
}

export function CasosListaVentanaPage() {
  return (
    <div className="min-h-screen bg-[var(--color-bg)] px-4 py-3 text-[var(--color-text)]">
      <Lista enVentana />
    </div>
  )
}
