import { useEffect, useState } from 'react'

/** Retrasa la propagación de un valor que cambia con cada pulsación.
 *
 * Se usa para poner el término de búsqueda ya "reposado" dentro de la
 * queryKey de TanStack Query: al cambiar la clave, la petición anterior se
 * aborta con su propio AbortSignal y cada término conserva su propia entrada
 * de caché -- por eso una respuesta lenta de un término viejo nunca puede
 * sobrescribir los resultados de uno más reciente, sin escribir ninguna
 * lógica de "ignorar respuestas obsoletas" a mano. */
export function useDebouncedValue<T>(value: T, delayMs = 300): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), delayMs)
    return () => clearTimeout(t)
  }, [value, delayMs])
  return debounced
}
