import { useEffect, type RefObject } from 'react'
import { useAlIrse } from './useAlIrse'

/** Focus trap + cierre con Escape + restauración de foco, para cualquier
 * superficie modal (diálogo, drawer, dropdown). Extraído del `useFocusTrap`
 * que ya vivía dentro de TechnicalSheetPreview (única implementación previa
 * en el repo) para que Drawer móvil y ColumnSelectorPanel dejen de necesitar
 * su propia copia. Comportamiento sin cambios respecto al original. */
export function useFocusTrap(containerRef: RefObject<HTMLElement | null>, onClose: () => void) {
  useAlIrse(containerRef)
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const previouslyFocused = document.activeElement as HTMLElement | null

    const focusables = () =>
      Array.from(
        container.querySelectorAll<HTMLElement>(
          'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((el) => !el.hasAttribute('disabled'))

    const initial = focusables()[0]
    initial?.focus()

    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        // Un control con algo a medio escribir usa Esc para descartarlo
        // (p. ej. un campo de "Editar en ficha"), no para cerrar.
        if ((e.target as HTMLElement | null)?.closest?.('[data-escape-local]')) return
        e.stopPropagation()
        onClose()
        return
      }
      if (e.key !== 'Tab') return
      const items = focusables()
      if (items.length === 0) return
      const first = items[0]
      const last = items[items.length - 1]
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault()
        last.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault()
        first.focus()
      }
    }

    container.addEventListener('keydown', onKeyDown)
    return () => {
      container.removeEventListener('keydown', onKeyDown)
      previouslyFocused?.focus()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
}
