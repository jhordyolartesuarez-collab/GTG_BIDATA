// Señal global mínima: "¿hay cambios de edición locales sin auditar en este
// momento?" (sección 27 del encargo de la fase PWA). No persiste nada -- es
// solo un contador en memoria que cada superficie de edición reporta al
// montarse/cambiar/desmontarse. Consumido por UpdatePrompt.tsx para advertir
// antes de aplicar una actualización de service worker que recargaría la
// página. Mismo patrón pub/sub que ../api/authEvents.ts.
type Listener = (hasChanges: boolean) => void

const listeners = new Set<Listener>()
// Varias superficies de edición pueden reportar a la vez (p. ej. el
// editor de un producto y, en teoría, una grilla en otra pestaña) -- se
// identifican por una clave arbitraria para que una se limpie sin pisar
// el estado de otra.
const sources = new Map<string, boolean>()

function hasAnyChanges(): boolean {
  for (const v of sources.values()) if (v) return true
  return false
}

function notify(): void {
  const value = hasAnyChanges()
  for (const listener of listeners) listener(value)
}

export function reportUnsavedChanges(sourceKey: string, hasChanges: boolean): void {
  if (hasChanges) sources.set(sourceKey, true)
  else sources.delete(sourceKey)
  notify()
}

export function hasUnsavedChanges(): boolean {
  return hasAnyChanges()
}

export function onUnsavedChangesUpdate(listener: Listener): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}
