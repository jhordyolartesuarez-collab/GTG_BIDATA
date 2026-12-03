// Los mensajes de un chat: días, quién habla, lo que falta leer y el salto al último.
import { Fragment, useEffect, useRef, useState, type CSSProperties } from 'react'
import type { Adjunto } from '../../api/misAvisos'
import { Avatar } from '../common/Avatar'
import { ErrorBanner, Skeleton } from '../feedback/StateViews'
import { AdjuntosMensaje } from './AdjuntosMensaje'
import { IconoChat } from './IconoChat'
import { colorDePersona, diaTexto, horaTexto } from './tema'

export interface MensajeDeChat {
  id: number
  usuario: string
  texto: string
  creado_at: string
  /** EVENTO: lo que pasó (aprobada, entregada); no es algo que alguien escribió. */
  tipo?: 'MENSAJE' | 'EVENTO'
  modelo?: string | null
  adjuntos?: Adjunto[]
}

const esEvento = (m: MensajeDeChat) => m.tipo === 'EVENTO'

/** Las @menciones a personas que existen, resaltadas. */
function Texto({ texto, personas }: { texto: string; personas: string[] }) {
  if (personas.length === 0) return texto
  return texto.split(/(@[A-Za-z0-9_.-]+)/).map((t, i) =>
    i % 2 && personas.includes(t.slice(1).toUpperCase()) ? <span key={i} className="chat-mencion">{t}</span> : t)
}

export function Mensajes({ mensajes, yo, cargando, error, vacio, leidoHasta, personas = [], onModelo }: {
  mensajes: MensajeDeChat[]
  yo: string | undefined
  cargando: boolean
  error: unknown
  vacio: string
  /** Hasta dónde estaba leído (undefined: todavía no se sabe). Solo cuenta el primero: lo de «sin leer» no salta. */
  leidoHasta: number | undefined
  personas?: string[]
  onModelo?: (modelo: string) => void
}) {
  const cajaRef = useRef<HTMLDivElement>(null)
  const nuevosRef = useRef<HTMLParagraphElement>(null)
  const abiertoRef = useRef(false)
  const [lejos, setLejos] = useState(false)
  const ultimo = mensajes.at(-1)
  const ultimoId = ultimo?.id ?? 0

  // La raya de «sin leer» se fija al abrir: marcarlos leídos no la mueve.
  const [alAbrir, setAlAbrir] = useState<{ desde: number; hasta: number } | null>(null)
  if (!alAbrir && leidoHasta !== undefined && ultimoId > 0) setAlAbrir({ desde: leidoHasta, hasta: ultimoId })
  const sinLeer = alAbrir && alAbrir.desde > 0
    ? mensajes.filter((m) => m.id > alAbrir.desde && m.id <= alAbrir.hasta && m.usuario !== yo && !esEvento(m)) : []

  // Al abrir: a lo que falta leer, o al final. Después, al final solo si ya estaba ahí o si lo escribí yo.
  const mio = ultimo?.usuario === yo
  useEffect(() => {
    const caja = cajaRef.current
    if (!caja || ultimoId === 0) return
    if (!abiertoRef.current && nuevosRef.current) nuevosRef.current.scrollIntoView?.({ block: 'center' })
    else if (!abiertoRef.current || !lejos || mio) caja.scrollTop = caja.scrollHeight
    abiertoRef.current = true
    // eslint-disable-next-line react-hooks/exhaustive-deps -- solo al llegar un mensaje, no al subir o bajar.
  }, [ultimoId])
  // La raya puede saberse después de pintar los mensajes (se lee del servidor): se va a ella una vez.
  const primero = sinLeer[0]?.id
  useEffect(() => { if (primero) nuevosRef.current?.scrollIntoView?.({ block: 'center' }) }, [primero])

  return (
    <>
      <div ref={cajaRef} className="chat-mensajes" role="log" aria-live="polite" aria-label="Mensajes"
        onScroll={(e) => {
          const { scrollHeight, scrollTop, clientHeight } = e.currentTarget
          setLejos(scrollHeight - scrollTop - clientHeight > 150)
        }}>
        {Boolean(error) && <ErrorBanner error={error} />}
        {cargando && (
          <div role="status" className="flex flex-col gap-2">
            <span className="sr-only">Cargando mensajes…</span>
            <Skeleton className="h-10 w-2/3" />
            <Skeleton className="h-10 w-1/2 self-end" />
          </div>
        )}
        {mensajes.length === 0 && !cargando && !error && <p className="chat-evento">{vacio}</p>}
        {mensajes.map((m, i) => {
          const antes = mensajes[i - 1]
          const dia = diaTexto(m.creado_at)
          const otroDia = !antes || diaTexto(antes.creado_at) !== dia
          const raya = m.id === primero
          const soyYo = m.usuario === yo
          const primera = otroDia || raya || antes.usuario !== m.usuario || esEvento(antes)
          return (
            <Fragment key={m.id}>
              {otroDia && <p className="chat-dia">{dia}</p>}
              {raya && <p ref={nuevosRef} className="chat-nuevos">{sinLeer.length === 1 ? '1 mensaje sin leer' : `${sinLeer.length} mensajes sin leer`}</p>}
              {esEvento(m) ? (
                <p className="chat-evento">{m.usuario} · {m.texto} · {horaTexto(m.creado_at)}</p>
              ) : (
                <div className={`chat-burbuja ${soyYo ? 'yo' : ''} ${primera ? 'primera' : ''}`} style={{ '--u': colorDePersona(m.usuario) } as CSSProperties}>
                  {!soyYo && primera && <span className="chat-burbuja-foto"><Avatar usuario={m.usuario} className="h-7 w-7 text-[10px]" /></span>}
                  <span className={soyYo || !primera ? 'sr-only' : 'chat-persona'}>
                    {soyYo ? 'Tú' : m.usuario}
                  </span>
                  {m.modelo && (
                    <button type="button" className="chat-modelo" onClick={() => onModelo?.(m.modelo!)}>{m.modelo}</button>
                  )}
                  {m.adjuntos && m.adjuntos.length > 0 && <AdjuntosMensaje adjuntos={m.adjuntos} />}
                  {m.texto && <span className="chat-texto"><Texto texto={m.texto} personas={personas} /></span>}
                  <span className="chat-hora" title={new Date(m.creado_at).toLocaleString('es')}>
                    {horaTexto(m.creado_at)}{soyYo && <span aria-label="enviado"> ✓</span>}
                  </span>
                </div>
              )}
            </Fragment>
          )
        })}
      </div>
      {lejos && (
        <div className="relative">
          <button type="button" className="chat-bajar" aria-label="Ir al último mensaje"
            onClick={() => { const c = cajaRef.current; if (c) c.scrollTo({ top: c.scrollHeight, behavior: 'smooth' }) }}>
            <IconoChat nombre="bajar" />
          </button>
        </div>
      )}
    </>
  )
}
