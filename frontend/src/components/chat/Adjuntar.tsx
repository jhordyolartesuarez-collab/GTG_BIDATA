// El clip (galería, cámara o documento) y la bandeja con lo elegido y todavía sin mandar.
import { Suspense, lazy, useEffect, useRef, useState, type ChangeEvent } from 'react'
import { createPortal } from 'react-dom'
import { EXTENSIONES, MAX_ADJUNTOS, TIPOS_FOTO, extension, pesoTexto, sobreTodo } from './adjuntos'
import { IconoChat } from './IconoChat'
import type { EnvioChat, Pieza } from './useEnvioChat'

const CameraCapture = lazy(async () => ({ default: (await import('../camera/CameraCapture')).CameraCapture }))
const GRUPOS = [{ valor: 'CHAT' as const, etiqueta: 'Chat' }]

export function Adjuntar({ envio }: { envio: EnvioChat }) {
  const menu = useRef<HTMLDetailsElement>(null)
  const galeria = useRef<HTMLInputElement>(null)
  const documento = useRef<HTMLInputElement>(null)
  const [camara, setCamara] = useState(false)
  const cerrar = () => { if (menu.current) menu.current.open = false }

  useEffect(() => {
    const alTocarFuera = (e: PointerEvent) => { if (!menu.current?.contains(e.target as Node)) cerrar() }
    document.addEventListener('pointerdown', alTocarFuera)
    return () => document.removeEventListener('pointerdown', alTocarFuera)
  }, [])

  const elegidos = (comoArchivo: boolean) => (e: ChangeEvent<HTMLInputElement>) => {
    void envio.agregar([...(e.target.files ?? [])], comoArchivo)
    e.target.value = '' // el mismo archivo se puede volver a elegir
  }
  return (
    <>
      <details ref={menu} className="chat-adjuntar"
        onKeyDown={(e) => { if (e.key === 'Escape' && menu.current?.open) { e.stopPropagation(); cerrar() } }}>
        <summary aria-label="Adjuntar" title="Adjuntar"><IconoChat nombre="clip" /></summary>
        <div onClick={cerrar}>
          <button type="button" onClick={() => galeria.current?.click()}><span aria-hidden="true">🖼️</span>Galería</button>
          <button type="button" onClick={() => setCamara(true)}><span aria-hidden="true">📷</span>Cámara</button>
          <button type="button" onClick={() => documento.current?.click()}><span aria-hidden="true">📄</span>Documento</button>
        </div>
      </details>
      <input ref={galeria} type="file" hidden multiple accept={TIPOS_FOTO.join(',')} aria-label="Elegir fotos" onChange={elegidos(false)} />
      <input ref={documento} type="file" hidden multiple accept={EXTENSIONES.map((e) => `.${e}`).join(',')} aria-label="Elegir documentos" onChange={elegidos(true)} />
      {camara && createPortal(
        <Suspense fallback={null}>
          <CameraCapture
            grupos={GRUPOS} grupoInicial="CHAT"
            onCaptura={({ file }) => {
              void envio.agregar([file])
              if (envio.piezas.length + 1 >= MAX_ADJUNTOS) setCamara(false) // al llegar al máximo se vuelve al chat
            }}
            onCorregida={() => undefined} estadoPorId={{}}
            onCerrar={() => setCamara(false)}
            onNoSoportado={() => { setCamara(false); galeria.current?.click() }}
          />
        </Suspense>,
        sobreTodo(),
      )}
    </>
  )
}

function Foto({ archivo }: { archivo: File }) {
  const ref = useRef<HTMLImageElement>(null)
  useEffect(() => {
    const url = URL.createObjectURL(archivo)
    if (ref.current) ref.current.src = url
    return () => URL.revokeObjectURL(url)
  }, [archivo])
  return <img ref={ref} alt="" />
}

const nombreDe = (p: Pieza, i: number) => (p.foto ? `foto ${i + 1}` : p.archivo.name)

export function Bandeja({ envio }: { envio: EnvioChat }) {
  const { piezas, aviso, avance, enviando } = envio
  return (
    <>
      {aviso && <p role="alert" className="chat-sobre">{aviso}</p>}
      {avance && <p role="status" className="chat-sobre">{avance}</p>}
      {piezas.length > 0 && (
        <ul className="chat-bandeja" aria-label="Para enviar">
          {piezas.map((p, i) => (
            <li key={p.id}>
              {p.foto
                ? <Foto archivo={p.archivo} />
                : <span className="chat-bandeja-archivo"><b>{extension(p.archivo.name)}</b><small>{p.archivo.name}</small><small>{pesoTexto(p.archivo.size)}</small></span>}
              <button type="button" aria-label={`Quitar ${nombreDe(p, i)}`} disabled={enviando} onClick={() => envio.quitar([p.id])}>
                <IconoChat nombre="cerrar" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
