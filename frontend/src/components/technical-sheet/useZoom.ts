// Control de zoom del documento reproducido (sección 34 del encargo). El
// zoom NUNCA modifica el contenido ni la medición base del documento -- solo
// aplica un `transform: scale()` visual sobre el DOM ya renderizado a tamaño
// real (595.28pt de ancho).
import { useCallback, useState } from 'react'

export const SHEET_WIDTH_PT = 595.28
export const SHEET_HEIGHT_PT = 841.89
// 1pt = 96/72 px, exacto por definición de CSS -- sin necesidad de medir.
export const SHEET_WIDTH_PX = SHEET_WIDTH_PT * (96 / 72)
export const SHEET_HEIGHT_PX = SHEET_HEIGHT_PT * (96 / 72)

const ZOOM_MIN = 0.25
const ZOOM_MAX = 2
const ZOOM_STEP = 0.1

export function useZoom(containerWidthPx: number, containerHeightPx = 0) {
  const [zoom, setZoom] = useState(1)

  const clamp = useCallback((z: number) => Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Number(z.toFixed(2)))), [])

  const zoomIn = useCallback(() => setZoom((z) => clamp(z + ZOOM_STEP)), [clamp])
  const zoomOut = useCallback(() => setZoom((z) => clamp(z - ZOOM_STEP)), [clamp])
  const zoomTo100 = useCallback(() => setZoom(1), [])
  // Para gestos continuos (pinch): el valor propuesto puede pasarse de los
  // límites en cualquier frame, así que se recorta acá en vez de exigirle
  // el clamp a cada llamador.
  const setZoomClamped = useCallback((z: number) => setZoom(clamp(z)), [clamp])
  const fitToWidth = useCallback(() => {
    if (containerWidthPx <= 0) return
    setZoom(clamp(containerWidthPx / SHEET_WIDTH_PX))
  }, [containerWidthPx, clamp])

  /** "Ajustar a página": la hoja A4 COMPLETA cabe dentro del área visible,
   * así que manda la dimensión más restrictiva de las dos -- si solo se
   * ajustara el alto, un documento estrecho se saldría a lo ancho. */
  const fitToPage = useCallback(() => {
    if (containerWidthPx <= 0 || containerHeightPx <= 0) return
    setZoom(clamp(Math.min(containerWidthPx / SHEET_WIDTH_PX, containerHeightPx / SHEET_HEIGHT_PX)))
  }, [containerWidthPx, containerHeightPx, clamp])

  return {
    zoom, zoomIn, zoomOut, zoomTo100, fitToWidth, fitToPage, setZoomClamped,
    canZoomIn: zoom < ZOOM_MAX, canZoomOut: zoom > ZOOM_MIN,
  }
}
