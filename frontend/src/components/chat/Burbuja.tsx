// Un mensaje: lo que cita, su tarjeta, sus fotos, las reacciones y los ✓✓.
import type { CSSProperties, ReactNode } from 'react'
import type { ExtrasMensaje, Leidos } from '../../api/misAvisos'
import { Avatar } from '../common/Avatar'
import { AdjuntosMensaje } from './AdjuntosMensaje'
import { IconoChat } from './IconoChat'
import { TarjetaMensaje } from './Tarjetas'
import { colorDePersona, horaTexto } from './tema'
import { useGestos } from './useGestos'

export interface MensajeDeChat extends ExtrasMensaje {
  id: number
  usuario: string
  texto: string
  creado_at: string
  /** EVENTO: lo que pasó (aprobada, entregada); no es algo que alguien escribió. */
  tipo?: 'MENSAJE' | 'EVENTO'
  modelo?: string | null
}

/** Las @menciones a personas que existen, resaltadas. */
function Texto({ texto, personas }: { texto: string; personas: string[] }) {
  if (personas.length === 0) return texto
  return texto.split(/(@[A-Za-z0-9_.-]+)/).map((t, i) =>
    i % 2 && personas.includes(t.slice(1).toUpperCase()) ? <span key={i} className="chat-mencion">{t}</span> : t)
}

/** ✓ enviado, ✓✓ lo leyó alguien, ✓✓ de color: lo leyeron todos. */
function Marca({ id, yo, leidos }: { id: number; yo: string; leidos: Leidos | undefined }) {
  const otros = Object.entries(leidos ?? {}).filter(([u]) => u !== yo)
  const cuantos = otros.filter(([, hasta]) => hasta >= id).length
  if (cuantos === 0) return <span aria-label="enviado"> ✓</span>
  const todos = cuantos === otros.length
  return <span className={todos ? 'chat-leido' : undefined} aria-label={todos ? 'leído por todos' : `leído por ${cuantos} de ${otros.length}`}> ✓✓</span>
}

function ConGestos({ onMenu, onResponder, children, ...resto }: {
  onMenu: () => void; onResponder: () => void; children: ReactNode; className: string; style: CSSProperties; 'data-id': number
}) {
  return <div {...resto} {...useGestos(onMenu, onResponder)}>{children}</div>
}

export function Burbuja({ m, yo, primera, personas, leidos, seleccionada = false, onModelo, onMenu, onResponder, onReaccionar, onIrA }: {
  m: MensajeDeChat
  yo: string | undefined
  /** Marcada con la barra de opciones abierta (como en WhatsApp). */
  seleccionada?: boolean
  /** La primera de varias seguidas de la misma persona. */
  primera: boolean
  personas: string[]
  leidos: Leidos | undefined
  onModelo?: (modelo: string) => void
  /** Sin menú (servidor sin actualizar) el mensaje solo se lee. */
  onMenu?: () => void
  onResponder: () => void
  onReaccionar: (emoji: string) => void
  onIrA: (id: number) => void
}) {
  const soyYo = m.usuario === yo
  const comun = {
    className: `chat-burbuja ${soyYo ? 'yo' : ''} ${primera ? 'primera' : ''} ${m.reacciones?.length ? 'con-reacciones' : ''} ${seleccionada ? 'seleccionada' : ''}`,
    style: { '--u': colorDePersona(m.usuario) } as CSSProperties,
    'data-id': m.id,
  }
  const contenido = (
    <>
      {!soyYo && primera && <span className="chat-burbuja-foto"><Avatar usuario={m.usuario} className="h-7 w-7 text-[10px]" /></span>}
      <span className={soyYo || !primera ? 'sr-only' : 'chat-persona'}>{soyYo ? 'Tú' : m.usuario}</span>
      {m.reenviado && <span className="chat-reenviado">↪ Reenviado</span>}
      {m.cita && (
        <button type="button" className="chat-cita" style={{ '--u': colorDePersona(m.cita.usuario) } as CSSProperties} onClick={() => onIrA(m.cita!.id)}>
          <b>{m.cita.usuario === yo ? 'Tú' : m.cita.usuario}</b><span>{m.cita.texto}</span>
        </button>
      )}
      {m.modelo && <button type="button" className="chat-modelo" onClick={() => onModelo?.(m.modelo!)}>{m.modelo}</button>}
      {m.adjuntos && m.adjuntos.length > 0 && <AdjuntosMensaje adjuntos={m.adjuntos} />}
      {m.tarjeta && <TarjetaMensaje tarjeta={m.tarjeta} />}
      {m.texto && <span className="chat-texto"><Texto texto={m.texto} personas={personas} /></span>}
      {m.eliminado && <span className="chat-texto chat-eliminado">🚫 {soyYo ? 'Eliminaste este mensaje' : 'Se eliminó este mensaje'}</span>}
      <span className="chat-hora" title={new Date(m.creado_at).toLocaleString('es')}>
        {m.destacado && <span role="img" aria-label="destacado">★ </span>}
        {m.editado && 'Editado '}
        {horaTexto(m.creado_at)}{soyYo && !m.eliminado && <Marca id={m.id} yo={yo} leidos={leidos} />}
      </span>
      {onMenu && (
        <button type="button" className="chat-opciones-msj" aria-label={`Opciones del mensaje: ${m.texto.slice(0, 40) || m.usuario}`} aria-pressed={seleccionada} onClick={onMenu}>
          <IconoChat nombre="bajar" />
        </button>
      )}
      {m.reacciones && m.reacciones.length > 0 && (
        <span className="chat-reacciones">
          {m.reacciones.map((r) => (
            <button key={r.emoji} type="button" aria-pressed={yo !== undefined && r.usuarios.includes(yo)} title={r.usuarios.join(', ')}
              aria-label={`${r.emoji} ${r.usuarios.join(', ')}`} disabled={!onMenu} onClick={() => onReaccionar(r.emoji)}>
              {r.emoji}{r.usuarios.length > 1 && <small>{r.usuarios.length}</small>}
            </button>
          ))}
        </span>
      )}
    </>
  )
  return onMenu
    ? <ConGestos {...comun} onMenu={onMenu} onResponder={onResponder}>{contenido}</ConGestos>
    : <div {...comun}>{contenido}</div>
}
