import { useEffect, useState } from 'react'

/** Debajo de este ancho se prefiere una lista de tarjetas a una tabla ancha
 * -- el valor por defecto de `breakpointPx`, para no cambiar a ningún
 * llamador existente. */
const BREAKPOINT_PX = 768

/** jsdom no implementa `matchMedia` -- sin él, se asume pantalla ancha (el
 * comportamiento de siempre), nunca se rompe un render por su ausencia. */
export function usePantallaAngosta(breakpointPx: number = BREAKPOINT_PX): boolean {
  const [angosta, setAngosta] = useState(() =>
    typeof window.matchMedia === 'function'
      ? !window.matchMedia(`(min-width: ${breakpointPx}px)`).matches
      : false,
  )
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia(`(min-width: ${breakpointPx}px)`)
    const onChange = () => setAngosta(!mq.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [breakpointPx])
  return angosta
}
