// Lo que se puede hacer con un mensaje, como en WhatsApp (2026-12-18): al dejarlo apretado (o con su flechita) el
// mensaje queda marcado, la cabecera del chat pasa a ser la barra de opciones y encima del mensaje salen las
// reacciones. Editar y eliminar nunca cambian la fila del mensaje: el servidor lo guarda aparte.
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react'
import { createPortal } from 'react-dom'
import { useMutation } from '@tanstack/react-query'
import * as api from '../../api/misAvisos'
import type { Leidos } from '../../api/misAvisos'
import { useChats } from '../../hooks/useAjustesChat'
import { normalizar } from '../../features/fotos-fuentes/busquedaCatalogo'
import { Avatar } from '../common/Avatar'
import { ErrorBanner, LoadingBlock } from '../feedback/StateViews'
import { enCorto, nuevoId } from './adjuntos'
import { AvatarDelChat } from './AvatarDelChat'
import type { MensajeDeChat } from './Burbuja'
import { HojaChat } from './HojaChat'
import { IconoChat } from './IconoChat'
import { colorDe } from './tema'

const EMOJIS = ['👍', '❤️', '😂', '😮', '🙏', '✅']
/** Los plazos de WhatsApp; el servidor los vuelve a revisar (`chat_mensajes_service`). */
const EDITAR_MS = 15 * 60_000
const ELIMINAR_MS = 60 * 3_600_000
const dentroDe = (m: MensajeDeChat, ms: number) => Date.now() - new Date(m.creado_at).getTime() < ms
const puedeEditar = (m: MensajeDeChat, yo: string | undefined) =>
  m.eliminado === false && m.usuario === yo && dentroDe(m, EDITAR_MS)
const puedeEliminarParaTodos = (m: MensajeDeChat, yo: string | undefined) =>
  m.eliminado === false && m.usuario === yo && dentroDe(m, ELIMINAR_MS)

function Personas({ titulo, personas }: { titulo: string; personas: string[] }) {
  if (personas.length === 0) return null
  return (
    <>
      <h3>{titulo}</h3>
      <ul className="chat-personas">
        {personas.map((p) => <li key={p}><Avatar usuario={p} className="h-7 w-7 text-[10px]" />{p}</li>)}
      </ul>
    </>
  )
}

function Boton({ icono, texto, onClick, ...resto }: {
  icono: Parameters<typeof IconoChat>[0]['nombre']; texto: string; onClick: () => void; 'aria-expanded'?: boolean
}) {
  return <button type="button" className="chat-boton" aria-label={texto} title={texto} onClick={onClick} {...resto}><IconoChat nombre={icono} /></button>
}

/** Las reacciones flotan justo encima del mensaje marcado y lo siguen al desplazar la conversación. */
function useSobreElMensaje(marco: HTMLElement, ancla: HTMLElement | null, yo: boolean) {
  const [estilo, setEstilo] = useState<CSSProperties>({ visibility: 'hidden' })
  useLayoutEffect(() => {
    if (!ancla) return
    const lista = ancla.closest('.chat-mensajes')
    const ubicar = () => {
      const caja = marco.getBoundingClientRect()
      const b = ancla.getBoundingClientRect()
      const cabecera = marco.querySelector('.chat-cab')?.getBoundingClientRect().bottom ?? caja.top
      const top = b.top - caja.top - 58
      setEstilo({
        top: Math.max(cabecera - caja.top + 6, top < cabecera - caja.top ? b.bottom - caja.top + 6 : top),
        ...(yo ? { right: Math.max(6, caja.right - b.right) } : { left: Math.max(6, b.left - caja.left) }),
      })
    }
    ubicar()
    lista?.addEventListener('scroll', ubicar, { passive: true })
    return () => lista?.removeEventListener('scroll', ubicar)
  }, [marco, ancla, yo])
  return estilo
}

export function BarraMensaje({ m, yo, marco, ancla, onCerrar, onReaccionar, onResponder, onReenviar, onDestacar, onEliminar, onEditar, onInfo }: {
  m: MensajeDeChat
  yo: string | undefined
  /** `.chat-marco`: la barra tapa su cabecera. */
  marco: HTMLElement
  /** La burbuja marcada. */
  ancla: HTMLElement | null
  onCerrar: () => void
  onReaccionar: (emoji: string) => void
  onResponder: () => void
  onReenviar: () => void
  onDestacar: () => void
  /** Sin él (servidor sin actualizar) no se elimina ni se edita. */
  onEliminar?: () => void
  onEditar?: () => void
  onInfo: () => void
}) {
  const [mas, setMas] = useState(false)
  const masRef = useRef<HTMLDivElement>(null)
  const mia = m.reacciones?.find((r) => yo !== undefined && r.usuarios.includes(yo))?.emoji
  const sobre = useSobreElMensaje(marco, ancla, m.usuario === yo)
  const y = (hacer: () => void) => () => { onCerrar(); hacer() }
  const vivo = !m.eliminado
  // Del mismo alto que la cabecera que tapa (con o sin la zona segura del celular).
  const alto = marco.querySelector<HTMLElement>('.chat-cab')?.offsetHeight || undefined
  const editar = onEditar && puedeEditar(m, yo)
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => { if (e.key === 'Escape') onCerrar() }
    document.addEventListener('keydown', tecla)
    return () => document.removeEventListener('keydown', tecla)
  }, [onCerrar])
  useEffect(() => { if (mas) masRef.current?.querySelector('button')?.focus() }, [mas])
  return createPortal(
    <>
      <div className="chat-cab chat-seleccion" role="toolbar" aria-label="Opciones del mensaje" style={{ height: alto }}>
        <Boton icono="atras" texto="Quitar la selección" onClick={onCerrar} />
        <span className="chat-seleccion-cuenta" aria-hidden="true">1</span>
        {vivo && <Boton icono="responder" texto="Responder" onClick={y(onResponder)} />}
        {vivo && <Boton icono="estrella" texto={m.destacado ? 'Quitar de destacados' : 'Destacar'} onClick={y(onDestacar)} />}
        {onEliminar && <Boton icono="basura" texto="Eliminar" onClick={y(onEliminar)} />}
        {/* Por HTTP en la red de la oficina no hay portapapeles. */}
        {vivo && m.texto && navigator.clipboard && (
          <Boton icono="copiar" texto="Copiar" onClick={y(() => void navigator.clipboard.writeText(m.texto))} />
        )}
        {vivo && <Boton icono="reenviar" texto="Reenviar" onClick={y(onReenviar)} />}
        {vivo && <Boton icono="puntos" texto="Más opciones" aria-expanded={mas} onClick={() => setMas(!mas)} />}
        {mas && (
          <div ref={masRef} className="chat-seleccion-menu" role="menu">
            <button type="button" role="menuitem" onClick={y(onInfo)}><IconoChat nombre="info" />Info</button>
            {editar && <button type="button" role="menuitem" onClick={y(onEditar)}><IconoChat nombre="lapiz" />Editar</button>}
          </div>
        )}
      </div>
      {vivo && (
        <div className="chat-reaccionar" role="group" aria-label="Reaccionar" style={sobre}>
          {EMOJIS.map((e) => <button key={e} type="button" aria-pressed={mia === e} onClick={y(() => onReaccionar(e))}>{e}</button>)}
        </div>
      )}
    </>,
    marco,
  )
}

/** «Info.»: quién reaccionó y, en los míos, quién lo leyó. */
export function InfoMensaje({ m, yo, leidos, onCerrar }: { m: MensajeDeChat; yo: string | undefined; leidos: Leidos | undefined; onCerrar: () => void }) {
  const otros = Object.entries(leidos ?? {}).filter(([u]) => u !== yo)
  const leyeron = otros.filter(([, hasta]) => hasta >= m.id).map(([u]) => u)
  return (
    <HojaChat titulo="Info. del mensaje" onCerrar={onCerrar}>
      <p className="chat-cita"><b>{m.usuario === yo ? 'Tú' : m.usuario}</b><span>{enCorto(m)}</span></p>
      <p className="chat-vacio">{new Date(m.creado_at).toLocaleString('es')}{m.editado && ' · Editado'}</p>
      {m.reacciones?.map((r) => <Personas key={r.emoji} titulo={r.emoji} personas={r.usuarios} />)}
      {m.usuario === yo && leidos && (
        <details className="chat-quienes" open>
          <summary>✓✓ Leído por {leyeron.length} de {otros.length}</summary>
          <Personas titulo="Lo leyeron" personas={leyeron} />
          <Personas titulo="Todavía no" personas={otros.map(([u]) => u).filter((u) => !leyeron.includes(u))} />
        </details>
      )}
    </HojaChat>
  )
}

export function EliminarMensaje({ chat, m, yo, onCerrar, alCambiar }: {
  chat: string; m: MensajeDeChat; yo: string | undefined; onCerrar: () => void; alCambiar: () => void
}) {
  const eliminar = useMutation({
    mutationFn: (paraTodos: boolean) => api.eliminarMensaje(chat, m.id, paraTodos),
    onSuccess: () => { alCambiar(); onCerrar() },
  })
  return (
    <HojaChat titulo="¿Eliminar mensaje?" onCerrar={onCerrar}>
      {eliminar.error && <ErrorBanner error={eliminar.error} />}
      <div className="chat-acciones">
        {puedeEliminarParaTodos(m, yo) && (
          <button type="button" disabled={eliminar.isPending} onClick={() => eliminar.mutate(true)}>
            <IconoChat nombre="basura" />Eliminar para todos
          </button>
        )}
        <button type="button" disabled={eliminar.isPending} onClick={() => eliminar.mutate(false)}>
          <IconoChat nombre="basura" />Eliminar para mí
        </button>
        <button type="button" onClick={onCerrar}><IconoChat nombre="cerrar" />Cancelar</button>
      </div>
    </HojaChat>
  )
}

export function EditarMensaje({ chat, m, onCerrar, alCambiar }: {
  chat: string; m: MensajeDeChat; onCerrar: () => void; alCambiar: () => void
}) {
  const [texto, setTexto] = useState(m.texto)
  const guardar = useMutation({
    mutationFn: () => api.editarMensaje(chat, m.id, texto),
    onSuccess: () => { alCambiar(); onCerrar() },
  })
  const vacio = !texto.trim() && !m.adjuntos?.length && !m.tarjeta
  return (
    <HojaChat titulo="Editar mensaje" onCerrar={onCerrar}>
      {guardar.error && <ErrorBanner error={guardar.error} />}
      <form className="chat-editar" onSubmit={(e) => { e.preventDefault(); if (!vacio) guardar.mutate() }}>
        <textarea aria-label="Mensaje editado" maxLength={1000} value={texto} autoFocus
          onFocus={(e) => e.currentTarget.setSelectionRange(texto.length, texto.length)} onChange={(e) => setTexto(e.target.value)} />
        <button type="submit" className="chat-enviar" aria-label="Guardar" disabled={vacio || guardar.isPending || texto.trim() === m.texto}>
          <IconoChat nombre="enviar" />
        </button>
      </form>
    </HojaChat>
  )
}

export function Reenviar({ chat, m, onCerrar }: { chat: string; m: MensajeDeChat; onCerrar: () => void }) {
  const [buscar, setBuscar] = useState('')
  const buscado = normalizar(buscar.trim())
  const query = useChats(true)
  const visibles = (query.data?.chats ?? []).filter((c) => normalizar(`${c.nombre ?? ''} ${c.titulo}`).includes(buscado))
  const [estados, setEstados] = useState<Record<string, 'yendo' | 'listo'>>({})
  // Reintentar el mismo destino no lo manda dos veces.
  const numeros = useRef(new Map<string, string>())
  const mandar = useMutation({
    mutationFn: (destino: string) => {
      const numero = numeros.current.get(destino) ?? nuevoId()
      numeros.current.set(destino, numero)
      setEstados((e) => ({ ...e, [destino]: 'yendo' }))
      return api.reenviar(chat, m.id, destino, numero)
    },
    onSuccess: (_, destino) => setEstados((e) => ({ ...e, [destino]: 'listo' })),
    onError: (_, destino) => setEstados(({ [destino]: _quitado, ...resto }) => resto),
  })
  return (
    <HojaChat titulo="Reenviar a…" alta onCerrar={onCerrar}>
      <p className="chat-cita"><b>{m.usuario}</b><span>{enCorto(m)}</span></p>
      <input type="search" className="chat-hoja-buscar" aria-label="Buscar un chat" placeholder="Buscar un chat" value={buscar} onChange={(e) => setBuscar(e.target.value)} />
      {mandar.error && <ErrorBanner error={mandar.error} />}
      {query.isLoading && <LoadingBlock />}
      {query.error && !query.data && <ErrorBanner error={query.error} />}
      {query.data && visibles.length === 0 && <p className="chat-vacio">Ningún chat coincide.</p>}
      <ul className="chat-elegir">
        {visibles.map((c) => {
          const nombre = c.nombre ?? c.titulo
          const estado = estados[c.chat]
          return (
            <li key={c.chat}>
              <AvatarDelChat tipo={c.tipo} ajustes={c} style={{ background: colorDe(c.tipo, c.color) }} />
              <span><b>{nombre}</b>{c.chat === chat && <small>Este chat</small>}</span>
              <button type="button" className="chat-mandar" disabled={estado !== undefined} aria-label={`Reenviar a ${nombre}`}
                onClick={() => mandar.mutate(c.chat)}>
                {estado === 'listo' ? 'Enviado ✓' : estado === 'yendo' ? 'Enviando…' : 'Enviar'}
              </button>
            </li>
          )
        })}
      </ul>
    </HojaChat>
  )
}
