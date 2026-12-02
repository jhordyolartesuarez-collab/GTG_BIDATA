// El marco de un chat: cabecera, colores de la persona y «Personalizar chat» (docs/CHATS.md). Lo usan el chat del
// packing y el de una solicitud, en su pantalla de siempre y en /chats.
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useAjustesChat } from '../../hooks/useAjustesChat'
import { AvatarDelChat } from './AvatarDelChat'
import { IconoChat } from './IconoChat'
import { PersonalizarChat } from './PersonalizarChat'
import { estiloDelChat, type TipoChat } from './tema'
import './chat.css'

export interface PropsDelMarco {
  tipo: TipoChat
  /** «packing:P2026-88» o «solicitud:39». */
  chat: string
  titulo: string
  detalle?: string
  /** Con `onVolver`, el botón de la izquierda: «atrás» o «cerrar». */
  onVolver?: () => void
  volver?: { icono: 'atras' | 'cerrar'; texto: string }
  /** Lleva a la pantalla de la que habla el chat. */
  enlace?: { to: string; texto: string }
}

export function MarcoChat({ tipo, chat, titulo, detalle, onVolver, volver, enlace, children }: PropsDelMarco & { children: ReactNode }) {
  const { data: ajustes } = useAjustesChat(chat)
  const [personalizando, setPersonalizando] = useState(false)
  const { fondo, variables } = estiloDelChat(tipo, ajustes)
  const bajo = [ajustes?.nombre ? titulo : null, detalle, ajustes?.silenciado_hasta ? '🔕 Silenciado' : null].filter(Boolean).join(' · ')
  return (
    <div className="chat chat-marco h-full w-full" style={variables}>
      <header className="chat-cab">
        {onVolver && volver && (
          <button type="button" className="chat-boton" aria-label={volver.texto} onClick={onVolver}><IconoChat nombre={volver.icono} /></button>
        )}
        <AvatarDelChat tipo={tipo} ajustes={ajustes} />
        <div className="chat-cab-titulo">
          <h2>{ajustes?.nombre ?? titulo}</h2>
          {bajo && <small>{bajo}</small>}
        </div>
        {enlace && <Link to={enlace.to} className="chat-boton marca" aria-label={enlace.texto} title={enlace.texto}><IconoChat nombre="abrir" /></Link>}
        {/* Sin respuesta (servidor sin actualizar o sin conexión) no hay nada que personalizar. */}
        {ajustes && (
          <button type="button" className="chat-boton marca" aria-label="Personalizar chat" title="Personalizar chat" onClick={() => setPersonalizando(true)}>
            <IconoChat nombre="pincel" />
          </button>
        )}
      </header>
      <div className="chat-pared" data-fondo={fondo}>{children}</div>
      {personalizando && ajustes && (
        <PersonalizarChat tipo={tipo} chat={chat} titulo={titulo} ajustes={ajustes} onCerrar={() => setPersonalizando(false)} />
      )}
    </div>
  )
}
