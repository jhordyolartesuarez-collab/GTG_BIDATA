// Una solicitud de repuestos: sus líneas, lo que esta persona puede hacer ahora
// (lo decide el servidor en `acciones`) y el chat con el almacén. El chat y el
// estado se refrescan solos mientras la pantalla está abierta.
import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import type { Accion, Solicitud } from '../../api/almacen'
import { Avatar } from '../../components/common/Avatar'
import { SilenciarChat } from '../../components/common/SilenciarChat'
import { StatusBadge } from '../../components/common/StatusBadge'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { ErrorBanner, LoadingBlock, describeApiError } from '../../components/feedback/StateViews'
import { useAvisosDelChat } from '../../hooks/useAvisosDelChat'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import type { RespuestaGuardada } from '../../utils/avisos'
import { useAuth } from '../auth/AuthContext'
import { mencionEnCurso } from '../../utils/textos'
import { FotoRepuesto } from './Piezas'
import { ReferenciaGarantias } from './ReferenciaGarantias'
import { ESTADO_TEXTO, fechaHora, tonoEstado, ubicacion, usePersistente } from './comun'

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
        <ul className="flex flex-col gap-2">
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
        </ul>
        {s.acciones.length > 0 && <Acciones s={s} />}
      </section>
      <Chat solicitudId={s.id} />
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

function Chat({ solicitudId }: { solicitudId: number }) {
  const { user } = useAuth()
  const qc = useQueryClient()
  const [texto, setTexto] = usePersistente(`almacen.chat.${solicitudId}`, '')
  const [cursor, setCursor] = useState(0)
  // Respuesta escrita en el aviso que no salió: vuelve a la caja (ver ChatPacking).
  const [recuperada, setRecuperada] = useState<RespuestaGuardada | null>(null)
  const fin = useRef<HTMLDivElement>(null)
  // Al escribir @ se sugieren los mismos usuarios que el servidor acepta (`mencionables`).
  const catalogos = useQuery({ queryKey: ['almacen', 'catalogos'], queryFn: ({ signal }) => api.obtenerCatalogos(signal), staleTime: 300_000 })
  const enCurso = mencionEnCurso(texto, cursor)
  const sugerencias = enCurso
    ? (catalogos.data?.mencionables ?? []).filter((n) => n !== user?.username && n.toLowerCase().startsWith(enCurso.prefijo)).slice(0, 8)
    : []
  function elegir(nombre: string) {
    if (!enCurso) return
    setTexto(`${texto.slice(0, enCurso.inicio)}@${nombre} ${texto.slice(cursor)}`)
    setCursor(enCurso.inicio + nombre.length + 2)
  }
  function teclas(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter' && sugerencias.length > 0 && !e.nativeEvent.isComposing) {
      e.preventDefault()
      elegir(sugerencias[0])
    }
  }
  // ponytail: sondeo cada 5 s con la pantalla abierta (como el chat del packing); SSE si hiciera falta inmediatez.
  const mensajes = useQuery({
    queryKey: ['almacen', 'mensajes', solicitudId],
    queryFn: ({ signal }) => api.listarMensajes(solicitudId, 0, signal),
    refetchInterval: 5_000,
  })
  const enviar = useMutation({
    mutationFn: () => api.enviarMensaje(solicitudId, texto.trim(), texto === recuperada?.texto ? recuperada.clienteId : undefined),
    onSuccess: () => {
      setTexto('')
      setRecuperada(null)
      void qc.invalidateQueries({ queryKey: ['almacen', 'mensajes', solicitudId] })
    },
  })
  const cantidad = mensajes.data?.mensajes.length ?? 0
  useAvisosDelChat(`solicitud:${solicitudId}`, {
    visible: true, ultimoId: mensajes.data?.mensajes.at(-1)?.id ?? 0,
    alRecuperar: (r) => {
      setRecuperada(r)
      setTexto((t) => (t.trim() ? `${t} ${r.texto}` : r.texto))
    },
  })
  useEffect(() => { fin.current?.scrollIntoView({ block: 'nearest' }) }, [cantidad])

  return (
    <section className="card-surface flex max-h-[80vh] flex-col gap-2 p-3" aria-label="Chat con el almacén">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-semibold">Chat con el almacén</h2>
        <SilenciarChat chat={`solicitud:${solicitudId}`} />
      </div>
      <div className="flex min-h-40 flex-1 flex-col gap-2 overflow-y-auto">
        {mensajes.isError && <ErrorBanner error={mensajes.error} />}
        {mensajes.data?.mensajes.map((m) => m.tipo === 'EVENTO' ? (
          <p key={m.id} className="self-center text-center text-xs text-[var(--color-text-muted)]">
            {m.usuario} · {m.texto} · {fechaHora(m.creado_at)}
          </p>
        ) : (
          <div key={m.id} className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${m.usuario === user?.username ? 'self-end bg-[var(--color-info-bg)]' : 'self-start bg-[var(--color-neutral-bg)]'}`}>
            <p className="flex items-center gap-2 text-xs font-semibold"><Avatar usuario={m.usuario} className="h-6 w-6 text-[10px]" />{m.usuario}</p>
            <p className="whitespace-pre-wrap">{m.texto}</p>
            <p className="text-right text-[10px] text-[var(--color-text-muted)]">{fechaHora(m.creado_at)}</p>
          </div>
        ))}
        <div ref={fin} />
      </div>
      <form className="relative flex gap-2" onSubmit={(e) => { e.preventDefault(); if (texto.trim()) enviar.mutate() }}>
        <input className="input-field min-w-0 flex-1 text-base" placeholder="Escribe un mensaje… (menciona con @USUARIO)" maxLength={1000}
          aria-label="Mensaje" value={texto} onKeyDown={teclas}
          onChange={(e) => { setTexto(e.target.value); setCursor(e.target.selectionStart ?? e.target.value.length) }}
          onClick={(e) => setCursor(e.currentTarget.selectionStart ?? 0)} />
        {sugerencias.length > 0 && (
          <ul role="listbox" aria-label="Mencionar a" className="absolute bottom-full left-0 z-10 mb-1 w-56 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-1 shadow-lg">
            {sugerencias.map((n) => (
              <li key={n}>
                <button type="button" role="option" aria-selected="false" className="w-full rounded px-2 py-1 text-left text-sm hover:bg-[var(--color-neutral-bg)]"
                  onMouseDown={(e) => e.preventDefault()} onClick={() => elegir(n)}>@{n}</button>
              </li>
            ))}
          </ul>
        )}
        <button type="submit" className="btn-primary" disabled={!texto.trim() || enviar.isPending}>Enviar</button>
      </form>
      {enviar.isError && <p role="alert" className="text-sm text-[var(--color-danger)]">{describeApiError(enviar.error)}</p>}
    </section>
  )
}
