// Donde se escribe: crece con el texto, Enter envía (Mayús+Enter baja de línea) y @ sugiere a quién mencionar.
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from 'react'
import type { Tarjeta } from '../../api/misAvisos'
import { ErrorBanner } from '../feedback/StateViews'
import { mencionEnCurso } from '../../utils/textos'
import { Adjuntar, Bandeja } from './Adjuntar'
import { IconoChat } from './IconoChat'
import { ElegirTarjeta, TarjetaMensaje } from './Tarjetas'
import { colorDePersona } from './tema'
import type { EnvioChat } from './useEnvioChat'

export function CajaChat({ envio, indicacion, personas = [], children }: {
  envio: EnvioChat
  indicacion: string
  /** A quién se puede mencionar. */
  personas?: string[]
  /** Encima de la caja (p. ej. sobre qué modelo va el mensaje). */
  children?: ReactNode
}) {
  const { texto, puede } = envio
  const onTexto = (t: string) => envio.setTexto(() => t)
  const formulario = useRef<HTMLFormElement>(null)
  const campo = useRef<HTMLTextAreaElement>(null)
  const [cursor, setCursor] = useState(0)
  const [eligiendo, setEligiendo] = useState<Tarjeta['tipo'] | null>(null)
  const enCurso = mencionEnCurso(texto, cursor)
  const sugerencias = enCurso ? personas.filter((n) => n.toLowerCase().startsWith(enCurso.prefijo)).slice(0, 8) : []

  useLayoutEffect(() => {
    const el = campo.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight + 2}px`
  }, [texto])

  // Al responder, a escribir: dentro del mismo toque, para que en el celular salga el teclado.
  const { foco } = envio
  useLayoutEffect(() => { if (foco > 0) campo.current?.focus() }, [foco])

  // Soltar archivos en cualquier parte de la conversación.
  const { disponible, agregar } = envio
  useEffect(() => {
    const pared = formulario.current?.closest<HTMLElement>('.chat-pared')
    if (!pared || !disponible) return
    const alSoltar = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes('Files')) return
      e.preventDefault()
      if (e.type === 'drop') void agregar([...e.dataTransfer.files])
    }
    pared.addEventListener('dragover', alSoltar)
    pared.addEventListener('drop', alSoltar)
    return () => {
      pared.removeEventListener('dragover', alSoltar)
      pared.removeEventListener('drop', alSoltar)
    }
  }, [disponible, agregar])

  function elegir(nombre: string) {
    if (!enCurso) return
    onTexto(`${texto.slice(0, enCurso.inicio)}@${nombre} ${texto.slice(cursor)}`)
    setCursor(enCurso.inicio + nombre.length + 2)
  }
  function teclas(e: KeyboardEvent) {
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return
    e.preventDefault()
    if (sugerencias.length > 0) elegir(sugerencias[0])
    else envio.enviar()
  }
  return (
    <>
    <form ref={formulario} className="chat-caja" onSubmit={(e) => { e.preventDefault(); envio.enviar() }}>
      {Boolean(envio.error) && <ErrorBanner error={envio.error} />}
      {envio.cita && (
        <div className="chat-por-enviar">
          <p className="chat-cita" style={{ '--u': colorDePersona(envio.cita.usuario) } as CSSProperties}>
            <b>Respondes a {envio.cita.usuario}</b><span>{envio.cita.texto}</span>
          </p>
          <button type="button" className="chat-boton" aria-label="No responder a ese mensaje" onClick={envio.quitarCita}><IconoChat nombre="cerrar" /></button>
        </div>
      )}
      {envio.tarjeta && <div className="chat-por-enviar"><TarjetaMensaje tarjeta={envio.tarjeta} onQuitar={() => envio.ponerTarjeta()} /></div>}
      <Bandeja envio={envio} />
      {children}
      {sugerencias.length > 0 && (
        <ul role="listbox" aria-label="Mencionar a" className="chat-sugerencias">
          {sugerencias.map((n) => (
            <li key={n}>
              <button type="button" role="option" aria-selected="false" onMouseDown={(e) => e.preventDefault()} onClick={() => elegir(n)}>@{n}</button>
            </li>
          ))}
        </ul>
      )}
      <div className="chat-caja-fila">
        {disponible && <Adjuntar envio={envio} onTarjeta={setEligiendo} />}
        <textarea ref={campo} aria-label="Mensaje" rows={1} maxLength={1000} placeholder={indicacion} value={texto} onKeyDown={teclas}
          onChange={(e) => { onTexto(e.target.value); setCursor(e.target.selectionStart) }}
          // Una captura copiada se adjunta; si además trae texto (celdas de Excel), se pega el texto.
          onPaste={(e) => {
            if (!disponible || e.clipboardData.files.length === 0 || e.clipboardData.types.includes('text/plain')) return
            e.preventDefault()
            void agregar([...e.clipboardData.files])
          }}
          onClick={(e) => setCursor(e.currentTarget.selectionStart)} />
        {/* preventDefault: el dedo en Enviar no le quita el foco a la caja y el teclado del celular sigue abierto. */}
        <button type="submit" className="chat-enviar" aria-label="Enviar" disabled={!puede} onMouseDown={(e) => e.preventDefault()}>
          <IconoChat nombre="enviar" />
        </button>
      </div>
    </form>
    {/* Fuera del formulario: Enter en su buscador mandaría el mensaje. */}
    {eligiendo && <ElegirTarjeta tipo={eligiendo} onElegir={envio.ponerTarjeta} onCerrar={() => setEligiendo(null)} />}
    </>
  )
}
