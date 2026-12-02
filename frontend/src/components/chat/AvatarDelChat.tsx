import type { CSSProperties } from 'react'
import { urlFoto, type AjustesChat } from '../../api/misAvisos'
import { ICONO, type TipoChat } from './tema'

/** La foto que la persona le puso al chat, o su dibujo. Decorativo: el nombre siempre va al lado. */
export function AvatarDelChat({ tipo, ajustes, style }: { tipo: TipoChat; ajustes: AjustesChat | undefined; style?: CSSProperties }) {
  return (
    <span className="chat-avatar" aria-hidden="true" style={style}>
      {ajustes?.foto ? <img src={urlFoto(ajustes.foto)} alt="" /> : ICONO[tipo]}
    </span>
  )
}
