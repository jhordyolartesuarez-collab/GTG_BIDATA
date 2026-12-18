// Los mensajes de un chat: días, quién habla, lo que falta leer y el salto al último.
import { Fragment, useCallback, useEffect, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import * as api from '../../api/misAvisos'
import type { Cita, Leidos } from '../../api/misAvisos'
import { ErrorBanner, Skeleton, describeApiError } from '../feedback/StateViews'
import { enCorto } from './adjuntos'
import { Burbuja, type MensajeDeChat } from './Burbuja'
import { IconoChat } from './IconoChat'
import { BarraMensaje, EditarMensaje, EliminarMensaje, InfoMensaje, Reenviar } from './MenuMensaje'
import { diaTexto, horaTexto } from './tema'
import { useVidaDelChat } from './useVidaDelChat'

const esEvento = (m: MensajeDeChat) => m.tipo === 'EVENTO'

export function Mensajes({ chat, mensajes, yo, cargando, error, vacio, leidoHasta, leidos, irA, personas = [], onModelo, onResponder, alCambiar }: {
  chat: string
  mensajes: MensajeDeChat[]
  yo: string | undefined
  cargando: boolean
  error: unknown
  vacio: string
  /** Hasta dónde estaba leído (undefined: todavía no se sabe). Solo cuenta el primero: lo de «sin leer» no salta. */
  leidoHasta: number | undefined
  /** Quién leyó hasta dónde; un servidor sin actualizar no lo manda y los mensajes solo se leen. */
  leidos: Leidos | undefined
  /** Mensaje al que se llega desde los destacados. */
  irA?: number
  personas?: string[]
  onModelo?: (modelo: string) => void
  onResponder: (cita: Cita) => void
  /** Cambió una reacción o un destacado. */
  alCambiar: () => void
}) {
  const cajaRef = useRef<HTMLDivElement | null>(null)
  // La misma caja como estado: la barra de opciones se dibuja dentro del marco del chat y ubica al mensaje marcado.
  const [caja, setCaja] = useState<HTMLDivElement | null>(null)
  const ponerCaja = useCallback((el: HTMLDivElement | null) => { cajaRef.current = el; setCaja(el) }, [])
  const nuevosRef = useRef<HTMLParagraphElement>(null)
  const abiertoRef = useRef(false)
  const [lejos, setLejos] = useState(false)
  const [menuDe, setMenuDe] = useState<number | null>(null)
  const [reenviando, setReenviando] = useState<MensajeDeChat | null>(null)
  const [hoja, setHoja] = useState<{ que: 'info' | 'eliminar' | 'editar'; m: MensajeDeChat } | null>(null)
  const accion = useMutation({ mutationFn: (hacer: () => Promise<unknown>) => hacer(), onSuccess: alCambiar })
  useVidaDelChat(cajaRef, mensajes, yo, leidos)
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

  /** Lleva a un mensaje y lo marca un momento. */
  function ver(id: number) {
    const el = cajaRef.current?.querySelector<HTMLElement>(`[data-id="${id}"]`)
    el?.scrollIntoView?.({ block: 'center' })
    el?.animate?.([{ boxShadow: '0 0 0 4px var(--ch-acento)' }, { boxShadow: '0 0 0 4px transparent' }], 1800)
  }
  // Va después de los de arriba: llegar desde un destacado manda sobre «lo que falta leer».
  const hayMensajes = ultimoId > 0
  useEffect(() => { if (irA && hayMensajes) ver(irA) }, [irA, hayMensajes, primero])

  const responder = (m: MensajeDeChat) => onResponder({ id: m.id, usuario: m.usuario, texto: enCorto(m).slice(0, 140) })
  const reaccionar = (m: MensajeDeChat, emoji: string) => {
    const puesta = m.reacciones?.some((r) => r.emoji === emoji && yo !== undefined && r.usuarios.includes(yo))
    accion.mutate(() => api.reaccionar(chat, m.id, puesta ? null : emoji))
  }
  const elegido = mensajes.find((m) => m.id === menuDe)
  const marco = elegido ? caja?.closest<HTMLElement>('.chat-marco') : null
  const quitarSeleccion = useCallback(() => setMenuDe(null), [])

  return (
    <>
      <div ref={ponerCaja} className="chat-mensajes" role="log" aria-live="polite" aria-label="Mensajes"
        onScroll={(e) => {
          const { scrollHeight, scrollTop, clientHeight } = e.currentTarget
          setLejos(scrollHeight - scrollTop - clientHeight > 150)
        }}
        // Con un mensaje marcado, tocar otro lo marca a él y tocar fuera quita la marca (como en WhatsApp).
        onClickCapture={(e) => {
          if (menuDe === null) return
          const otra = (e.target as HTMLElement).closest<HTMLElement>('.chat-burbuja')
          if (otra && Number(otra.dataset.id) === menuDe && (e.target as HTMLElement).closest('.chat-opciones-msj')) return
          e.preventDefault()
          e.stopPropagation()
          setMenuDe(otra ? Number(otra.dataset.id) : null)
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
          const primera = otroDia || raya || antes.usuario !== m.usuario || esEvento(antes)
          return (
            <Fragment key={m.id}>
              {otroDia && <p className="chat-dia">{dia}</p>}
              {raya && <p ref={nuevosRef} className="chat-nuevos">{sinLeer.length === 1 ? '1 mensaje sin leer' : `${sinLeer.length} mensajes sin leer`}</p>}
              {esEvento(m) ? (
                <p className="chat-evento">{m.usuario} · {m.texto} · {horaTexto(m.creado_at)}</p>
              ) : (
                <Burbuja m={m} yo={yo} primera={primera} personas={personas} leidos={leidos} onModelo={onModelo} onIrA={ver}
                  seleccionada={m.id === menuDe}
                  onMenu={leidos && m.reacciones ? () => setMenuDe(menuDe === m.id ? null : m.id) : undefined}
                  onResponder={() => { if (!m.eliminado) responder(m) }} onReaccionar={(e) => reaccionar(m, e)} />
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
      {accion.error && <p role="alert" className="chat-evento">{describeApiError(accion.error)}</p>}
      {elegido && marco && (
        <BarraMensaje m={elegido} yo={yo} marco={marco} ancla={caja?.querySelector<HTMLElement>(`[data-id="${elegido.id}"]`) ?? null}
          onCerrar={quitarSeleccion}
          onReaccionar={(e) => reaccionar(elegido, e)} onResponder={() => responder(elegido)} onReenviar={() => setReenviando(elegido)}
          onDestacar={() => accion.mutate(() => api.destacar(chat, elegido.id, !elegido.destacado))}
          onInfo={() => setHoja({ que: 'info', m: elegido })}
          // Un servidor sin actualizar no manda `eliminado`: ahí no se edita ni se elimina.
          onEliminar={elegido.eliminado === undefined ? undefined : () => setHoja({ que: 'eliminar', m: elegido })}
          onEditar={elegido.eliminado === undefined ? undefined : () => setHoja({ que: 'editar', m: elegido })} />
      )}
      {hoja?.que === 'info' && <InfoMensaje m={hoja.m} yo={yo} leidos={leidos} onCerrar={() => setHoja(null)} />}
      {hoja?.que === 'eliminar' && <EliminarMensaje chat={chat} m={hoja.m} yo={yo} alCambiar={alCambiar} onCerrar={() => setHoja(null)} />}
      {hoja?.que === 'editar' && <EditarMensaje chat={chat} m={hoja.m} alCambiar={alCambiar} onCerrar={() => setHoja(null)} />}
      {reenviando && <Reenviar chat={chat} m={reenviando} onCerrar={() => setReenviando(null)} />}
    </>
  )
}
