import { createContext, useCallback, useContext, useState, type ReactNode } from 'react'

export type ToastKind = 'success' | 'error' | 'warning' | 'info'

interface Toast {
  id: number
  kind: ToastKind
  message: string
  leaving: boolean
}

/** Debe coincidir con --motion-duration-modal (index.css): tiempo que se le
 * da a la animación de salida antes de quitar el nodo del DOM de verdad. */
const EXIT_MS = 280

interface ToastContextValue {
  show: (kind: ToastKind, message: string) => void
}

const ToastContext = createContext<ToastContextValue | null>(null)

const KIND_STYLES: Record<ToastKind, string> = {
  success: 'bg-[var(--color-success-bg)] text-[var(--color-success)] border-[var(--color-success)]',
  error: 'bg-[var(--color-danger-bg)] text-[var(--color-danger)] border-[var(--color-danger)]',
  warning: 'bg-[var(--color-warning-bg)] text-[var(--color-warning)] border-[var(--color-warning)]',
  info: 'bg-[var(--color-info-bg)] text-[var(--color-info)] border-[var(--color-info)]',
}

const KIND_LABEL: Record<ToastKind, string> = {
  success: 'Éxito',
  error: 'Error',
  warning: 'Advertencia',
  info: 'Información',
}

/** Destello breve de una sola vez al aparecer -- 'info' no tiene una clase
 * de estado propia en el sistema de movimiento (no es éxito/advertencia/
 * error), así que no destella. */
const FEEDBACK_CLASS: Record<ToastKind, string> = {
  success: 'success-feedback',
  error: 'error-feedback',
  warning: 'warning-feedback',
  info: '',
}

let nextId = 1

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])

  // Marca "leaving" primero (dispara la animación de salida vía CSS) y solo
  // quita el nodo del DOM cuando esa animación ya tuvo tiempo de terminar --
  // nunca desaparece de golpe.
  const dismiss = useCallback((id: number) => {
    setToasts((prev) => prev.map((t) => (t.id === id ? { ...t, leaving: true } : t)))
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id))
    }, EXIT_MS)
  }, [])

  const show = useCallback(
    (kind: ToastKind, message: string) => {
      const id = nextId++
      setToasts((prev) => [...prev, { id, kind, message, leaving: false }])
      window.setTimeout(() => dismiss(id), 6000)
    },
    [dismiss],
  )

  return (
    <ToastContext.Provider value={{ show }}>
      {children}
      <div
        className="fixed bottom-[calc(1rem+env(safe-area-inset-bottom,0px))] right-4 z-50 flex w-full max-w-sm flex-col gap-2 px-4 sm:px-0"
        role="region"
        aria-live="polite"
        aria-label="Notificaciones"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            role={t.kind === 'error' ? 'alert' : 'status'}
            className={`section-enter rounded-md border px-4 py-3 text-sm shadow-md transition-[opacity,transform] duration-[var(--motion-duration-modal)] ${KIND_STYLES[t.kind]} ${FEEDBACK_CLASS[t.kind]} ${t.leaving ? 'opacity-0 translate-x-4' : 'opacity-100 translate-x-0'}`}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="font-semibold">{KIND_LABEL[t.kind]}</p>
                <p>{t.message}</p>
              </div>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                aria-label="Cerrar notificación"
                className="shrink-0 text-lg leading-none"
              >
                ×
              </button>
            </div>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext)
  if (!ctx) throw new Error('useToast debe usarse dentro de <ToastProvider>')
  return ctx
}
