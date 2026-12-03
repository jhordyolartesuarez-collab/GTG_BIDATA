// Las fotos y los archivos de un mensaje ya enviado.
import { useState, type CSSProperties } from 'react'
import { createPortal } from 'react-dom'
import { urlAdjunto, type Adjunto } from '../../api/misAvisos'
import { VisorImagen } from '../images/VisorImagen'
import { extension, pesoTexto, sobreTodo } from './adjuntos'

const A_LA_VISTA = 4

/** El mosaico de fotos con su visor; y cada archivo, en su tarjeta. */
export function AdjuntosMensaje({ adjuntos }: { adjuntos: Adjunto[] }) {
  const [viendo, setViendo] = useState<number | null>(null)
  const fotos = adjuntos.filter((a) => a.foto)
  const sola = fotos.length === 1 ? fotos[0] : null
  return (
    <>
      {fotos.length > 0 && (
        <div className="chat-fotos" data-cuantas={Math.min(fotos.length, A_LA_VISTA)}>
          {fotos.slice(0, A_LA_VISTA).map((f, i) => {
            const resto = i === A_LA_VISTA - 1 ? fotos.length - A_LA_VISTA : 0
            return (
              <button key={f.id} type="button" onClick={() => setViendo(i)}
                aria-label={resto > 0 ? `Ver foto ${i + 1} y ${resto} más` : `Ver foto ${i + 1} de ${fotos.length}`}
                // El lugar se aparta antes de que baje la foto: los mensajes no saltan.
                style={sola ? { aspectRatio: `${sola.ancho} / ${sola.alto}` } as CSSProperties : undefined}>
                <img src={urlAdjunto(f.id, true)} alt="" loading="lazy" />
                {resto > 0 && <span className="chat-fotos-mas" aria-hidden="true">+{resto}</span>}
              </button>
            )
          })}
        </div>
      )}
      {adjuntos.filter((a) => !a.foto).map((a) => (
        // Un PDF se abre; lo demás se descarga (así lo manda el servidor).
        <a key={a.id} className="chat-archivo" href={urlAdjunto(a.id)} target="_blank" rel="noreferrer">
          <span className="chat-archivo-tipo" aria-hidden="true">{extension(a.nombre)}</span>
          <span className="chat-archivo-nombre"><b>{a.nombre}</b><small>{pesoTexto(a.bytes)}</small></span>
        </a>
      ))}
      {viendo !== null && createPortal(
        <VisorImagen inicio={viendo} onCerrar={() => setViendo(null)}
          items={fotos.map((f) => ({ src: urlAdjunto(f.id), srcInicial: urlAdjunto(f.id, true), nombre: f.nombre }))} />,
        sobreTodo(),
      )}
    </>
  )
}
