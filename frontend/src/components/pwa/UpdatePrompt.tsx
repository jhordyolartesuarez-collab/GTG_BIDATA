import { useState } from 'react'
import { useRegisterSW } from 'virtual:pwa-register/react'
import { hasUnsavedChanges } from '../../app/unsavedChanges'
import { MARCA_VERSION_NUEVA } from '../feedback/mahoraga'

// Aviso de actualización controlada (sección 13 del encargo de la fase
// PWA). `registerType: 'prompt'` en vite.config.ts hace que el service
// worker NUNCA tome control solo -- este componente es la única forma de
// aplicar una versión nueva. Si hay cambios de edición locales sin auditar
// (frontend/src/app/unsavedChanges.ts, reportados por ProductEditPage y
// ProductExcelGrid), pide confirmación explícita antes de recargar en vez
// de perderlos en silencio.
export function UpdatePrompt() {
  const [confirmOpen, setConfirmOpen] = useState(false)
  const { needRefresh: [needRefresh, setNeedRefresh], updateServiceWorker } = useRegisterSW({
    onRegisterError: (error) => console.error('No se pudo registrar el service worker de GTG.BIDATA:', error),
  })

  if (!needRefresh) return null

  function dismiss() {
    setNeedRefresh(false)
    setConfirmOpen(false)
  }

  // La página recarga con la versión nueva: la marca hace girar la rueda de Mahoraga al volver.
  function aplicar() {
    try {
      sessionStorage.setItem(MARCA_VERSION_NUEVA, '1')
    } catch {
      // sin sessionStorage solo se pierde la animación
    }
    void updateServiceWorker(true)
  }

  function requestUpdate() {
    if (hasUnsavedChanges()) {
      setConfirmOpen(true)
      return
    }
    aplicar()
  }

  return (
    <div
      role="status"
      className="fixed inset-x-0 bottom-0 z-40 flex flex-col items-center gap-2 border-t border-[var(--color-border)] bg-[var(--color-surface)] p-3 shadow-lg sm:flex-row sm:justify-center"
    >
      <p className="text-sm font-medium">Hay una nueva versión de GTG.BIDATA disponible.</p>
      <div className="flex gap-2">
        <button
          type="button"
          onClick={requestUpdate}
          className="btn-primary"
        >
          Actualizar ahora
        </button>
        <button
          type="button"
          onClick={dismiss}
          className="btn-secondary"
        >
          Más tarde
        </button>
      </div>

      {confirmOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="w-full max-w-sm rounded-lg bg-[var(--color-surface)] p-4 shadow-xl">
            <p className="font-semibold text-[var(--color-warning)]">Tienes cambios sin auditar</p>
            <p className="mt-1 text-sm text-[var(--color-text-muted)]">
              Actualizar ahora recargará la página y perderá los cambios de edición locales que no se han
              enviado a auditoría previa. ¿Actualizar de todas formas?
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmOpen(false)}
                className="btn-secondary"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={aplicar}
                className="btn-danger"
              >
                Actualizar y perder cambios
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
