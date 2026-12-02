// Donde se escribe: crece con el texto, Enter envía (Mayús+Enter baja de línea) y @ sugiere a quién mencionar.
import { useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { ErrorBanner } from '../feedback/StateViews'
import { mencionEnCurso } from '../../utils/textos'
import { IconoChat } from './IconoChat'

export function CajaChat({ texto, onTexto, onEnviar, enviando, error, indicacion, personas = [], children }: {
  texto: string
  onTexto: (texto: string) => void
  onEnviar: () => void
  enviando: boolean
  error: unknown
  indicacion: string
  /** A quién se puede mencionar. */
  personas?: string[]
  /** Encima de la caja (p. ej. sobre qué modelo va el mensaje). */
  children?: ReactNode
}) {
  const campo = useRef<HTMLTextAreaElement>(null)
  const [cursor, setCursor] = useState(0)
  const enCurso = mencionEnCurso(texto, cursor)
  const sugerencias = enCurso ? personas.filter((n) => n.toLowerCase().startsWith(enCurso.prefijo)).slice(0, 8) : []
  const puede = texto.trim().length > 0 && !enviando

  useLayoutEffect(() => {
    const el = campo.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight + 2}px`
  }, [texto])

  function elegir(nombre: string) {
    if (!enCurso) return
    onTexto(`${texto.slice(0, enCurso.inicio)}@${nombre} ${texto.slice(cursor)}`)
    setCursor(enCurso.inicio + nombre.length + 2)
  }
  function teclas(e: KeyboardEvent) {
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return
    e.preventDefault()
    if (sugerencias.length > 0) elegir(sugerencias[0])
    else if (puede) onEnviar()
  }
  return (
    <form className="chat-caja" onSubmit={(e) => { e.preventDefault(); if (puede) onEnviar() }}>
      {Boolean(error) && <ErrorBanner error={error} />}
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
        <textarea ref={campo} aria-label="Mensaje" rows={1} maxLength={1000} placeholder={indicacion} value={texto} onKeyDown={teclas}
          onChange={(e) => { onTexto(e.target.value); setCursor(e.target.selectionStart) }}
          onClick={(e) => setCursor(e.currentTarget.selectionStart)} />
        {/* preventDefault: el dedo en Enviar no le quita el foco a la caja y el teclado del celular sigue abierto. */}
        <button type="submit" className="chat-enviar" aria-label="Enviar" disabled={!puede} onMouseDown={(e) => e.preventDefault()}>
          <IconoChat nombre="enviar" />
        </button>
      </div>
    </form>
  )
}
