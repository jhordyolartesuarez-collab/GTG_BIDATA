import { useEffect } from 'react'

/** Con el teclado del celular abierto, lo `fixed` sigue midiendo la pantalla entera y la caja de escribir queda
 * tapada. Deja en `--alto-visible` y `--arriba-visible` lo que de verdad se ve (los usa chat.css). */
export function useAltoVisible() {
  useEffect(() => {
    const vv = window.visualViewport
    if (!vv) return
    const raiz = document.documentElement.style
    const medir = () => {
      // Con zoom de dos dedos no se toca: encogería el chat.
      if (vv.scale > 1.01) return
      raiz.setProperty('--alto-visible', `${vv.height}px`)
      raiz.setProperty('--arriba-visible', `${vv.offsetTop}px`)
    }
    medir()
    vv.addEventListener('resize', medir)
    vv.addEventListener('scroll', medir)
    return () => {
      vv.removeEventListener('resize', medir)
      vv.removeEventListener('scroll', medir)
      raiz.removeProperty('--alto-visible')
      raiz.removeProperty('--arriba-visible')
    }
  }, [])
}
