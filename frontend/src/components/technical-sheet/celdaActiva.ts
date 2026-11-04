import { createContext } from 'react'

/** Celda seleccionada de "Editar en ficha" y el contenedor de su barra de
 * edición en el panel lateral -- ver InlineEditableField y TechnicalSheetPreview. */
export const CeldaActivaContext = createContext<{
  seleccionId: string | null
  seleccionar: (id: string) => void
  barra: HTMLElement | null
} | null>(null)
