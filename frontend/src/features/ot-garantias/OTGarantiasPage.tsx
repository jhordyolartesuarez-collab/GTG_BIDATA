// Control de las OT pedidas desde GTG (2026-12-04; docs/OT_GARANTIAS.md): quién la pidió, cuándo, de qué packing,
// su número y a quién avisó. Solo lectura: la OT se crea desde la hoja del modelo y su estado real vive en Garantías.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/otPacking'
import { StatusBadge, type BadgeTone } from '../../components/common/StatusBadge'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useAuth } from '../auth/AuthContext'

const ESTADO: Record<api.EstadoPedidoOT, [string, BadgeTone]> = {
  ENVIANDO: ['Enviando', 'info'], CREADA: ['Creada', 'success'], FALLIDA: ['No se creó', 'neutral'], INCIERTA: ['Revisar en Garantías', 'warning'],
}
const fecha = (iso: string) => new Date(iso).toLocaleString('es', { dateStyle: 'short', timeStyle: 'short' })

/** «2026-86» -> el enlace a la hoja del modelo en el packing (carpeta P2026-86). */
function enlaceHoja(p: api.PedidoOT) {
  if (!p.packing || !p.modelo) return null
  const corte = p.packing.lastIndexOf('-')
  const q = new URLSearchParams({ prefijo: `P${p.packing.slice(0, corte)}`, numero: p.packing.slice(corte + 1), modelo: p.modelo })
  return `/fotos-fuentes/plantilla?${q}`
}

export function OTGarantiasPage() {
  useDocumentTitle('OT en Garantías')
  const { user } = useAuth()
  const [mias, setMias] = useState(false)
  const [buscar, setBuscar] = useState('')
  const q = useQuery({ queryKey: ['ot-packing', 'pedidos'], queryFn: ({ signal }) => api.listarPedidos(signal), refetchInterval: 30_000 })

  const texto = buscar.trim().toLowerCase()
  const filas = (q.data?.pedidos ?? []).filter((p) =>
    (!mias || p.creado_por === user?.username || p.mencionados?.includes(user?.username ?? ''))
    && (!texto || [p.ot && `ot${Number(p.ot)}`, p.packing, p.modelo, p.codigo, p.creado_por, p.problema, ...(p.mencionados ?? [])]
      .some((v) => v?.toLowerCase().includes(texto))))

  return (
    <div className="page-shell flex flex-col gap-3">
      <header className="flex flex-col gap-1">
        <h1 className="page-title">OT en Garantías</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Las OT pedidas desde GTG: quién la pidió, de qué packing y a quién avisó. El estado de la OT se sigue en Garantías.
        </p>
      </header>
      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" aria-label="Qué OT ver" className="flex gap-1">
          {([[false, 'Todas'], [true, 'Mías y donde me mencionaron']] as const).map(([v, t]) => (
            <button key={t} type="button" role="tab" aria-selected={mias === v}
              className={mias === v ? 'btn-primary text-sm' : 'btn-secondary text-sm'} onClick={() => setMias(v)}>{t}</button>
          ))}
        </div>
        <input type="search" className="input-field ml-auto w-full max-w-xs" placeholder="Buscar OT, packing, modelo, persona…"
          aria-label="Buscar" value={buscar} onChange={(e) => setBuscar(e.target.value)} />
      </div>
      {q.isPending ? <LoadingBlock label="Cargando las OT…" />
        : q.isError ? <ErrorBanner error={q.error} onRetry={() => void q.refetch()} />
          : filas.length === 0 ? <EmptyState title="No hay OT" description={texto || mias ? 'Nada coincide con el filtro.' : 'Todavía no se pidió ninguna OT desde GTG.'} />
            : (
              <ul className="grid grid-cols-1 gap-2 xl:grid-cols-2">
                {filas.map((p) => <Tarjeta key={p.id} p={p} />)}
              </ul>
            )}
      {q.data && q.data.pedidos.length >= q.data.tope && (
        <p className="text-xs text-[var(--color-text-muted)]">Se muestran las últimas {q.data.tope}.</p>
      )}
    </div>
  )
}

function Tarjeta({ p }: { p: api.PedidoOT }) {
  const [etiqueta, tono] = ESTADO[p.estado]
  const hoja = enlaceHoja(p)
  return (
    <li className="card-surface flex flex-col gap-2 p-3">
      <div className="flex items-start gap-3">
        <div className="min-w-0">
          <p className="font-serif text-lg font-semibold text-[var(--color-info)]">{p.ot ? `OT${Number(p.ot)}` : 'Sin número'}</p>
          <p className="text-xs text-[var(--color-text-muted)]">
            Packing {p.packing ?? '—'} · {p.modelo ?? '—'} · código {p.codigo} × {p.cantidad}
          </p>
        </div>
        <span className="ml-auto flex-none"><StatusBadge label={etiqueta} tone={tono} /></span>
      </div>
      <p className="line-clamp-2 text-sm" title={p.problema}>{p.problema}</p>
      {p.estado === 'FALLIDA' || p.estado === 'INCIERTA' ? (
        p.detalle.error && <p className="text-xs text-[var(--color-text-muted)]">{p.detalle.error}</p>
      ) : null}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--color-text-muted)]">
        <span>Pidió <b className="text-[var(--color-text)]">{p.creado_por}</b> ({p.usuario_garantias} en Garantías) · {fecha(p.creado_at)}</span>
        {p.mencionados && p.mencionados.length > 0 && <span>Avisó a {p.mencionados.map((n) => `@${n}`).join(', ')}</span>}
        {hoja && <Link to={hoja} className="btn-secondary ml-auto px-3 text-xs">Ver la hoja →</Link>}
      </div>
    </li>
  )
}
