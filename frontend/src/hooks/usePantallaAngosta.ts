import { useEffect, useState } from 'react'

/** Debajo de este ancho se prefiere una lista de tarjetas a una tabla ancha. */
const BREAKPOINT_PX = 768

/** jsdom no implementa `matchMedia` -- sin él, se asume pantalla ancha (el
 * comportamiento de siempre), nunca se rompe un render por su ausencia. */
export function usePantallaAngosta(): boolean {
  const [angosta, setAngosta] = useState(() =>
    typeof window.matchMedia === 'function'
      ? !window.matchMedia(`(min-width: ${BREAKPOINT_PX}px)`).matches
      : false,
  )
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia(`(min-width: ${BREAKPOINT_PX}px)`)
    const onChange = () => setAngosta(!mq.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])
  return angosta
}
