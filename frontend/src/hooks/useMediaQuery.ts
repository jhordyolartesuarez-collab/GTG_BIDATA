import { useEffect, useState } from 'react'

/** jsdom no implementa `matchMedia` -- sin él, se usa `fallback` (por
 * defecto `false`, "la condición no aplica") y nunca se rompe un render por
 * su ausencia. `fallback` importa sobre todo a quien NIEGA el resultado
 * (p. ej. `usePantallaAngosta` pregunta `min-width` y devuelve lo
 * contrario): negar un `false` da `true`, así que ese llamador necesita
 * pasar `fallback: true` para que su propio valor por defecto (pantalla
 * ancha) siga siendo el mismo de siempre sin `matchMedia`.
 *
 * Base compartida de `usePantallaAngosta` y de cualquier otra condición de
 * layout basada en `@media` (forma de ventana, orientación, etc.) -- un
 * solo lugar con el guard de jsdom y la limpieza del listener. */
export function useMediaQuery(query: string, fallback = false): boolean {
  const [matches, setMatches] = useState(() =>
    typeof window.matchMedia === 'function' ? window.matchMedia(query).matches : fallback,
  )
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia(query)
    const onChange = () => setMatches(mq.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [query])
  return matches
}
