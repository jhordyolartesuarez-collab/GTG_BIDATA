// Pinch-to-zoom con dos dedos, mapeado al estado `zoom` de useZoom.ts --
// deliberadamente NO se depende del zoom nativo de página (aunque nada lo
// restringe: sin `touch-action` en el CSS del proyecto ni `user-scalable`/
// `maximum-scale` en index.html). Dentro de un modal `fixed inset-0` con
// toolbar fija, el zoom nativo de página agranda también los botones y en el
// celular real no se percibe (reportado por Jhordy) -- probablemente porque
// varios navegadores móviles deshabilitan el pinch de página cuando el
// viewport está cubierto por un elemento `position: fixed` a pantalla
// completa. Este hook intercepta el gesto DENTRO del contenedor y listo.
//
// Solo el gesto de DOS dedos se intercepta (con `preventDefault` en
// touchmove): con un dedo, el scroll nativo del contenedor
// (`overflow-auto`) sigue intacto sin reimplementarlo.
import { useEffect, useRef, useState } from 'react'

function distanciaEntre(touches: TouchList) {
  const a = touches[0]
  const b = touches[1]
  return Math.hypot(b.clientX - a.clientX, b.clientY - a.clientY)
}

/** `isPinching` sirve para que el llamador apague la `transition` del zoom
 * mientras dura el gesto -- ese suavizado es para los saltos discretos de
 * los botones +/-, pero durante un pinch en curso solo genera un retraso
 * entre el gesto real y lo que se ve (deja de sentirse 1:1 con los dedos). */
export function usePinchZoom(
  ref: React.RefObject<HTMLElement | null>,
  zoom: number,
  setZoomClamped: (z: number) => void,
) {
  const zoomRef = useRef(zoom)
  const gesto = useRef<{ distancia: number; zoomInicial: number } | null>(null)
  const [isPinching, setIsPinching] = useState(false)

  useEffect(() => {
    zoomRef.current = zoom
  }, [zoom])

  useEffect(() => {
    const el = ref.current
    if (!el) return

    function onTouchStart(e: TouchEvent) {
      if (e.touches.length !== 2) return
      gesto.current = { distancia: distanciaEntre(e.touches), zoomInicial: zoomRef.current }
      setIsPinching(true)
    }

    function onTouchMove(e: TouchEvent) {
      if (e.touches.length !== 2 || !gesto.current) return
      e.preventDefault()
      const factor = distanciaEntre(e.touches) / gesto.current.distancia
      setZoomClamped(gesto.current.zoomInicial * factor)
    }

    function onTouchEnd(e: TouchEvent) {
      if (e.touches.length < 2) {
        gesto.current = null
        setIsPinching(false)
      }
    }

    el.addEventListener('touchstart', onTouchStart, { passive: true })
    // `passive: false` es necesario para poder `preventDefault()` el pinch
    // -- sin esto el navegador puede scrollear/zoomear la página igual.
    el.addEventListener('touchmove', onTouchMove, { passive: false })
    el.addEventListener('touchend', onTouchEnd, { passive: true })
    el.addEventListener('touchcancel', onTouchEnd, { passive: true })
    return () => {
      el.removeEventListener('touchstart', onTouchStart)
      el.removeEventListener('touchmove', onTouchMove)
      el.removeEventListener('touchend', onTouchEnd)
      el.removeEventListener('touchcancel', onTouchEnd)
    }
  }, [ref, setZoomClamped])

  return { isPinching }
}
