// Una solicitud de repuestos: sus líneas, lo que esta persona puede hacer ahora
// (lo decide el servidor en `acciones`) y el chat con el almacén. El chat y el
// estado se refrescan solos mientras la pantalla está abierta.
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import type { Accion, Solicitud } from '../../api/almacen'
import { StatusBadge } from '../../components/common/StatusBadge'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { ErrorBanner, LoadingBlock, describeApiError } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { ChatSolicitud } from './ChatSolicitud'
import { FotoRepuesto } from './Piezas'
import { ReferenciaGarantias } from './ReferenciaGarantias'
import { ESTADO_TEXTO, fechaHora, tonoEstado, ubicacion } from './comun'
import { ListaViva } from '../../components/common/ListaViva'

export function SolicitudPage() {
  const id = Number(useParams().id)
  useDocumentTitle(`Solicitud #${id}`)
  const query = useQuery({
    queryKey: ['almacen', 'solicitud', id],
    queryFn: ({ signal }) => api.obtenerSolicitud(id, signal),
    refetchInterval: 10_000,
  })
  if (query.isPending) return <div className="page-shell"><LoadingBlock /></div>
  if (query.isError) return <div className="page-shell"><ErrorBanner error={query.error} onRetry={() => void query.refetch()} /></div>
  const s = query.data.solicitud
  return (
    <div className="page-shell grid grid-cols-1 gap-4 lg:grid-cols-2">
      <section className="flex flex-col gap-3">
        <header className="flex flex-wrap items-center gap-2">
          <h1 className="page-title">Solicitud #{s.id}</h1>
          <StatusBadge label={ESTADO_TEXTO[s.estado]} tone={tonoEstado(s.estado)} />
        </header>
        <p className="text-sm">
          <b>{s.solicitante}</b> · {s.area.toLowerCase()} · {s.motivo.toLowerCase()} ·{' '}
          {s.ref_numero ?? 'sin TK/OT'} {s.nota && <span className="text-[var(--color-text-muted)]">· {s.nota}</span>}
        </p>
        <p className="text-xs text-[var(--color-text-muted)]">
          Enviada {fechaHora(s.creado_at)}{s.atendido_por && ` · atendida por ${s.atendido_por}`}
        </p>
        <ReferenciaGarantias tipo={s.ref_tipo} numero={s.ref_numero} />
        <ListaViva className="flex flex-col gap-2">
          {s.lineas.map((l) => (
            <li key={l.codigo} className="card-surface flex gap-3 p-3 text-sm">
              <FotoRepuesto foto_sku={l.foto_sku} foto_modelo={l.foto_modelo} tam={56} alt={`Repuesto ${l.codigo}`} />
              <div className="flex min-w-0 flex-1 flex-col gap-1">
                <div className="flex flex-wrap gap-2">
                  <Link to={`/almacen/kardex/${encodeURIComponent(l.codigo)}`} className="font-semibold underline">{l.codigo}</Link>
                  <span className="min-w-0 flex-1">{l.descripcion}</span>
                </div>
                <p className="text-xs text-[var(--color-text-muted)]">
                  Pidió {l.cantidad_pedida} {l.unidad}
                  {l.cantidad_aprobada !== null && ` · aprobado ${l.cantidad_aprobada}`}
                  {l.entregada_neta > 0 && ` · entregado ${l.entregada_neta}`}
                  {' · '}disponible {l.disponible} · ubicación {ubicacion(l)}
                </p>
              </div>
            </li>
          ))}
        </ListaViva>
        {s.acciones.length > 0 && <Acciones s={s} />}
      </section>
      <section className="h-[min(80dvh,44rem)] min-h-80 overflow-hidden rounded-2xl border border-[var(--color-border)]" aria-label="Chat con el almacén">
        <ChatSolicitud solicitudId={s.id} titulo="Chat con el almacén" detalle={`Solicitud #${s.id}`} />
      </section>
    </div>
  )
}

function Acciones({ s }: { s: Solicitud }) {
  const qc = useQueryClient()
  const confirm = useConfirm()
  const [comentario, setComentario] = useState('')
  const [cantidades, setCantidades] = useState<Record<string, number>>(() =>
    Object.fromEntries(s.lineas.map((l) => [l.codigo, Math.min(l.cantidad_pedida, Math.max(l.disponible, 0))])))
  const [devolucion, setDevolucion] = useState({ codigo: s.lineas[0]?.codigo ?? '', cantidad: 1 })
  const [error, setError] = useState('')

  const ejecutar = useMutation({
    meta: { visto: true },
    mutationFn: ({ accion, datos }: { accion: Accion; datos?: Parameters<typeof api.ejecutarAccion>[2] }) =>
      api.ejecutarAccion(s.id, accion, datos),
    onSuccess: () => {
      setComentario('')
      setError('')
      void qc.invalidateQueries({ queryKey: ['almacen'] })
    },
    onError: (e) => setError(describeApiError(e)),
  })
  const hacer = async (accion: Accion, datos: Parameters<typeof api.ejecutarAccion>[2], pregunta?: string) => {
    if (pregunta && !(await confirm(pregunta, { textoConfirmar: 'Sí' }))) return
    ejecutar.mutate({ accion, datos })
  }
  const puede = (a: Accion) => s.acciones.includes(a)
  const ocupado = ejecutar.isPending

  return (
    <div className="card-surface flex flex-col gap-3 p-3">
      <h2 className="font-semibold">Qué hacer</h2>
      {puede('APROBAR') && (
        <div className="flex flex-col gap-2">
          {s.lineas.map((l) => (
            <label key={l.codigo} className="flex items-center gap-2 text-sm">
              <span className="min-w-0 flex-1 truncate">{l.codigo} · {l.descripcion}</span>
              aprobar
              <input type="number" min={0} max={l.cantidad_pedida} inputMode="numeric" className="input-field w-20 text-base"
                value={cantidades[l.codigo] ?? 0}
                onChange={(e) => setCantidades((c) => ({ ...c, [l.codigo]: Math.max(0, Math.min(l.cantidad_pedida, Number(e.target.value) || 0)) }))} />
              de {l.cantidad_pedida}
            </label>
          ))}
        </div>
      )}
      {(puede('APROBAR') || puede('RECHAZAR') || puede('DEVOLVER')) && (
        <label className="flex flex-col gap-1 text-sm">Comentario {puede('RECHAZAR') && '(obligatorio para rechazar)'}
          <input className="input-field text-base" value={comentario} onChange={(e) => setComentario(e.target.value)} />
        </label>
      )}
      {puede('DEVOLVER') && (
        <div className="flex flex-wrap items-end gap-2 text-sm">
          <label className="flex flex-col gap-1">Devuelve
            <select className="input-field text-base" value={devolucion.codigo} onChange={(e) => setDevolucion((d) => ({ ...d, codigo: e.target.value }))}>
              {s.lineas.filter((l) => l.entregada_neta > 0).map((l) => <option key={l.codigo} value={l.codigo}>{l.codigo} (entregado {l.entregada_neta})</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1">Cantidad
            <input type="number" min={1} inputMode="numeric" className="input-field w-20 text-base" value={devolucion.cantidad}
              onChange={(e) => setDevolucion((d) => ({ ...d, cantidad: Math.max(1, Number(e.target.value) || 1) }))} />
          </label>
          <button type="button" className="btn-secondary" disabled={ocupado}
            onClick={() => void hacer('DEVOLVER', { ...devolucion, comentario: comentario || undefined }, `¿Registrar la devolución de ${devolucion.cantidad} de ${devolucion.codigo}? Entra al kardex.`)}>
            Registrar devolución
          </button>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {puede('APROBAR') && (
          <button type="button" className="btn-primary" disabled={ocupado}
            onClick={() => void hacer('APROBAR', { cantidades, comentario: comentario || undefined })}>Aprobar y reservar</button>
        )}
        {puede('ENTREGAR') && (
          <button type="button" className="btn-primary" disabled={ocupado}
            onClick={() => void hacer('ENTREGAR', {}, '¿Ya entregaste los repuestos? Se registran las salidas en el kardex.')}>Marcar entregado</button>
        )}
        {puede('RECHAZAR') && (
          <button type="button" className="btn-danger" disabled={ocupado || !comentario.trim()}
            onClick={() => void hacer('RECHAZAR', { comentario })}>Rechazar</button>
        )}
        {puede('CANCELAR') && (
          <button type="button" className="btn-secondary" disabled={ocupado}
            onClick={() => void hacer('CANCELAR', {}, '¿Cancelar esta solicitud?')}>Cancelar solicitud</button>
        )}
      </div>
      {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
    </div>
  )
}
