import { useEffect, useRef } from 'react'

/** Al 100% fijo, la ficha (~794px de ancho, dos columnas -- especificaciones
 * + imagen, ver TechnicalSheetDocument.tsx) no entra en un celular en
 * portrait (~360-430px): la columna de la imagen queda fuera de pantalla y
 * hay que scrollear para encontrarla (reportado por Jhordy). En el mismo
 * corte móvil que PreviewToolbar (<640px), arranca con `fitToWidth()` en vez
 * de 100% -- UNA sola vez por apertura del visor, nunca vuelve a forzarlo si
 * el usuario ya zoomeó (a mano o con el pinch). Extraído como hook aparte
 * para poder probar la condición de disparo sin depender de un
 * `ResizeObserver` real (ausente en jsdom, con stub no-op en tests). */
export function useInitialMobileFit(activo: boolean, anchoDisponiblePx: number, fitToWidth: () => void) {
  const yaAplicado = useRef(false)

  useEffect(() => {
    if (yaAplicado.current || !activo || anchoDisponiblePx <= 0) return
    fitToWidth()
    yaAplicado.current = true
  }, [activo, anchoDisponiblePx, fitToWidth])
}
