// Pub/sub minúsculo, gemelo de authEvents.ts: avisa de un error de la API a
// quien quiera escucharlo (hoy, la mascota) sin acoplar el cliente HTTP a React.
// Solo informa: quien llamó a la API sigue recibiendo su excepción como siempre.
import type { ApiClientError } from './client'

type Listener = (err: ApiClientError, metodo: string) => void

const listeners = new Set<Listener>()

export function onApiError(listener: Listener): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function emitApiError(err: ApiClientError, metodo: string): void {
  for (const listener of listeners) {
    try {
      listener(err, metodo)
    } catch {
      // un oyente roto nunca debe cambiar el error que recibe quien llamó a la API
    }
  }
}
