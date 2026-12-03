// La ventanita que sale de abajo en un chat (menú de un mensaje, reenviar, elegir una tarjeta): <dialog> nativo.
import { useEffect, useRef, type ReactNode } from 'react'
import { useAlIrse } from '../../hooks/useAlIrse'
import { IconoChat } from './IconoChat'

export function HojaChat({ titulo, alta = false, onCerrar, children }: {
  titulo: string
  /** Con buscador: ocupa lo que el teclado del celular deja libre. */
  alta?: boolean
  onCerrar: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useAlIrse(ref)
  useEffect(() => {
    const d = ref.current
    if (!d || d.open) return
    d.showModal()
    d.querySelector('input')?.focus()
  }, [])
  return (
    <dialog ref={ref} className={`chat-hoja ${alta ? 'alta' : ''}`} aria-label={titulo} onClose={onCerrar}
      // Las teclas son de la ventanita: con el visor del packing detrás, las flechas cambiarían de foto.
      onKeyDown={(e) => e.stopPropagation()}
      onClick={(e) => { if (e.target === e.currentTarget) e.currentTarget.close() }}>
      <div className="chat-hoja-cuerpo">
        <header>
          <h2>{titulo}</h2>
          <button type="button" className="chat-boton" aria-label="Cerrar" onClick={() => ref.current?.close()}><IconoChat nombre="cerrar" /></button>
        </header>
        {children}
      </div>
    </dialog>
  )
}
