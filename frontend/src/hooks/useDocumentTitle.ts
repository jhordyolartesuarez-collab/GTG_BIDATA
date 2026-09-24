import { useEffect } from 'react'

/** Fija `document.title` mientras la página está montada (Tanda 3, plan mega
 * UX/UI 2026-09-24) -- útil para pantallas pensadas para abrirse en pestaña/
 * ventana propia (ficha, fotos-fuentes). No lo restaura al desmontar: la
 * siguiente página que se monte vuelve a llamar este hook y fija la suya. */
export function useDocumentTitle(titulo: string): void {
  useEffect(() => {
    document.title = `${titulo} · GTG.BIDATA`
  }, [titulo])
}
