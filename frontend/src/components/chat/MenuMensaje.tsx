// Lo que se puede hacer con un mensaje, como en WhatsApp: reaccionar, responder, copiar, reenviar, destacar y ver quién
// lo leyó. Nada de esto cambia el mensaje.
import { useRef, useState } from 'react'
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
import { colorDe } from './tema'

const EMOJIS = ['👍', '❤️', '😂', '😮', '🙏', '✅']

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

export function MenuMensaje({ m, yo, leidos, onReaccionar, onResponder, onReenviar, onDestacar, onCerrar }: {
  m: MensajeDeChat
  yo: string | undefined
  leidos: Leidos | undefined
  onReaccionar: (emoji: string) => void
  onResponder: () => void
  onReenviar: () => void
  onDestacar: () => void
  onCerrar: () => void
}) {
  const mia = m.reacciones?.find((r) => yo !== undefined && r.usuarios.includes(yo))?.emoji
  const otros = Object.entries(leidos ?? {}).filter(([u]) => u !== yo)
  const leyeron = otros.filter(([, hasta]) => hasta >= m.id).map(([u]) => u)
  const y = (hacer: () => void) => () => { onCerrar(); hacer() }
  return (
    <HojaChat titulo="Mensaje" onCerrar={onCerrar}>
      <p className="chat-cita"><b>{m.usuario === yo ? 'Tú' : m.usuario}</b><span>{enCorto(m)}</span></p>
      <div className="chat-emojis" role="group" aria-label="Reaccionar">
        {EMOJIS.map((e) => <button key={e} type="button" aria-pressed={mia === e} onClick={y(() => onReaccionar(e))}>{e}</button>)}
      </div>
      <div className="chat-acciones">
        <button type="button" onClick={y(onResponder)}><span aria-hidden="true">↩️</span>Responder</button>
        {/* Por HTTP en la red de la oficina no hay portapapeles. */}
        {m.texto && navigator.clipboard && (
          <button type="button" onClick={y(() => void navigator.clipboard.writeText(m.texto))}><span aria-hidden="true">📋</span>Copiar</button>
        )}
        <button type="button" onClick={y(onReenviar)}><span aria-hidden="true">↪️</span>Reenviar</button>
        <button type="button" onClick={y(onDestacar)}><span aria-hidden="true">⭐</span>{m.destacado ? 'Quitar de destacados' : 'Destacar'}</button>
      </div>
      {m.reacciones?.map((r) => <Personas key={r.emoji} titulo={r.emoji} personas={r.usuarios} />)}
      {m.usuario === yo && leidos && (
        <details className="chat-quienes">
          <summary>✓✓ Leído por {leyeron.length} de {otros.length}</summary>
          <Personas titulo="Lo leyeron" personas={leyeron} />
          <Personas titulo="Todavía no" personas={otros.map(([u]) => u).filter((u) => !leyeron.includes(u))} />
        </details>
      )}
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
