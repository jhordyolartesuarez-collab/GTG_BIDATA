// Pub/sub minúsculo: cualquier 401 real (no el de la propia pantalla de
// login) debe limpiar el estado de sesión del frontend (sección 11 del
// encargo), sin acoplar el cliente HTTP a React directamente.
type Listener = () => void

const listeners = new Set<Listener>()

export function onUnauthenticated(listener: Listener): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function emitUnauthenticated(): void {
  for (const listener of listeners) listener()
}
