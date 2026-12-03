import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { SALE, puedeMoverse } from '../../utils/movimiento'

/** Confirmaciones sobre `<dialog>` nativo (Tanda 4, plan mega UX/UI
 * 2026-09-24): sustituye 7 `window.confirm` que rompían la estética, no
 * respetaban el tema Terra/oscuro y bloqueaban la automatización de
 * navegador usada para verificar. Mismo patrón que `ToastProvider.tsx`
 * (contexto + un provider montado una sola vez en `app/providers.tsx`).
 *
 * Un click en Cancelar/Confirmar resuelve la promesa DIRECTO (por eso los
 * botones son `type="button"`, no un `<form method="dialog">`) -- eso deja
 * `peticion` en `null`, y el efecto de abajo cierra el `<dialog>` de verdad
 * en la siguiente pasada. `onClose` solo debe actuar cuando todavía hay una
 * `peticion` pendiente en ese momento: eso significa que el cierre vino de
 * Escape/el navegador, no de un botón que ya resolvió. */

interface OpcionesConfirm {
  tono?: 'danger' | 'neutral'
  textoConfirmar?: string
  textoCancelar?: string
}

interface PeticionConfirm extends OpcionesConfirm {
  mensaje: string
}

function Dialog({
  peticion,
  onResultado,
}: {
  peticion: PeticionConfirm | null
  onResultado: (confirmado: boolean) => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  // Mientras sale sigue mostrando lo que preguntó, en vez de vaciarse.
  const [saliendo, setSaliendo] = useState<PeticionConfirm | null>(null)
  const visible = peticion ?? saliendo

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (peticion && !dialog.open) dialog.showModal()
    else if (!peticion && dialog.open) dialog.close()
    if (!peticion || !puedeMoverse()) return
    return () => {
      setSaliendo(peticion)
      window.setTimeout(() => setSaliendo((s) => (s === peticion ? null : s)), SALE)
    }
  }, [peticion])

  return (
    <dialog
      ref={ref}
      className="card-surface max-w-sm backdrop:bg-black/40"
      onClose={() => {
        if (peticion) onResultado(false)
      }}
    >
      {visible && (
        <div key={visible.mensaje} className="space-y-4">
          <p className="whitespace-pre-line text-sm">{visible.mensaje}</p>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={() => onResultado(false)}>
              {visible.textoCancelar ?? 'Cancelar'}
            </button>
            <button
              type="button"
              autoFocus
              className={visible.tono === 'danger' ? 'btn-danger' : 'btn-primary'}
              onClick={() => onResultado(true)}
            >
              {visible.textoConfirmar ?? 'Confirmar'}
            </button>
          </div>
        </div>
      )}
    </dialog>
  )
}

interface ConfirmContextValue {
  confirm: (mensaje: string, opciones?: OpcionesConfirm) => Promise<boolean>
}

const ConfirmContext = createContext<ConfirmContextValue | null>(null)

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [peticion, setPeticion] = useState<PeticionConfirm | null>(null)
  const resolverRef = useRef<(valor: boolean) => void>(() => {})

  const confirm = useCallback((mensaje: string, opciones?: OpcionesConfirm) => {
    return new Promise<boolean>((resolve) => {
      resolverRef.current = resolve
      setPeticion({ mensaje, ...opciones })
    })
  }, [])

  const onResultado = useCallback((confirmado: boolean) => {
    resolverRef.current(confirmado)
    setPeticion(null)
  }, [])

  return (
    <ConfirmContext.Provider value={{ confirm }}>
      {children}
      <Dialog peticion={peticion} onResultado={onResultado} />
    </ConfirmContext.Provider>
  )
}

/** Devuelve una función `confirm(mensaje, opciones?) => Promise<boolean>` --
 * reemplazo casi 1:1 de `window.confirm(mensaje)`, pero asíncrono: el
 * llamador necesita `await`/`.then()` en vez de una rama síncrona. */
export function useConfirm(): ConfirmContextValue['confirm'] {
  const ctx = useContext(ConfirmContext)
  if (!ctx) throw new Error('useConfirm debe usarse dentro de <ConfirmProvider>')
  return ctx.confirm
}
