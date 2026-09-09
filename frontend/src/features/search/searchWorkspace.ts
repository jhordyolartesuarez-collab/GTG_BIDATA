// Workspace de búsqueda masiva + edición en memoria de la sesión (Objetivo C,
// fase UX remota 2026-08-06): antes, salir de SearchPage (p. ej. al abrir un
// producto encontrado) descartaba el texto pegado, los resultados y la
// posición -- al volver, pantalla vacía. Este módulo vive FUERA de React
// (mismo patrón pub/sub que ../../app/unsavedChanges.ts / ../../api/authEvents.ts)
// y se consume con useSyncExternalStore -- así SearchPage y ProductEditPage
// comparten una única fuente de verdad sin un Provider nuevo en el árbol ni
// duplicar estado entre pantallas.
//
// Se espeja en sessionStorage (nunca localStorage) para sobrevivir una
// recarga accidental de la pestaña -- nunca guarda contraseñas, cookies ni
// previews consumibles; solo Modelos/SKU/campos de edición ya visibles para
// el usuario autenticado. Se limpia al cerrar sesión (AuthContext.logout) y
// al iniciar una búsqueda nueva (con confirmación si hay cambios sin auditar).
import { useSyncExternalStore } from 'react'
import type { BulkSearchItemResult, BulkSearchResponse, TipoBusqueda } from '../../types/api'

const STORAGE_KEY = 'bd_mejorada_search_workspace'
/** Exportada para que las pruebas comprueben la version SIN escribir el
 * numero a mano: al subir de 1 a 2 (selección + workspaceId) dos pruebas
 * fallaron solo por tener el literal `1` incrustado. */
export const SCHEMA_VERSION = 2

export interface SearchWorkspaceState {
  version: number
  /** Identificador del CONJUNTO DE TRABAJO actual. Cambia con cada búsqueda
   * nueva y al limpiar el workspace.
   *
   * Existe para que una exportación pueda pedirse por referencia
   * (`workspace_id`) en vez de enviando al servidor la lista de productos que
   * el navegador cree tener: el backend reconstruye por su cuenta el conjunto
   * autorizado. Nunca es un secreto ni una credencial -- solo una etiqueta de
   * sesión; la autorización real la sigue dando la cookie. */
  workspaceId: string
  textoOriginal: string
  tipo: TipoBusqueda
  resultados: BulkSearchItemResult[]
  indiceSeleccionado: number | null
  scrollY: number
  /** Modelo -> snapshot completo del formulario editado, aún sin auditar. */
  cambiosLocales: Record<string, Record<string, string>>
  /** Modelos marcados manualmente como revisados por el usuario. */
  revisados: string[]
  /** Modelos SELECCIONADOS (casillas), para acciones sobre un subconjunto.
   *
   * Se guarda aquí y no en el estado local de cada página porque la selección
   * debe sobrevivir a abrir un producto y volver -- el mismo problema que
   * este módulo resolvió para los resultados. Son Modelos, no filas
   * completas: nunca se persiste el contenido de un producto. */
  seleccion: string[]
  generadoEn: string
}

function emptyState(): SearchWorkspaceState {
  return {
    version: SCHEMA_VERSION,
    workspaceId: nuevoWorkspaceId(),
    textoOriginal: '',
    tipo: 'auto',
    resultados: [],
    indiceSeleccionado: null,
    scrollY: 0,
    cambiosLocales: {},
    revisados: [],
    seleccion: [],
    generadoEn: '',
  }
}

/** `crypto.randomUUID` no existe en contextos no seguros (HTTP sin
 * localhost); el respaldo no necesita ser criptográfico porque esto no
 * autoriza nada, solo etiqueta un conjunto de trabajo. */
function nuevoWorkspaceId(): string {
  try {
    return crypto.randomUUID()
  } catch {
    return `ws-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
  }
}

function loadInitial(): SearchWorkspaceState {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return emptyState()
    const parsed = JSON.parse(raw) as Partial<SearchWorkspaceState>
    if (parsed?.version !== SCHEMA_VERSION) return emptyState() // esquema incompatible: se descarta, nunca se intenta migrar a mano
    return { ...emptyState(), ...parsed }
  } catch {
    return emptyState()
  }
}

let state: SearchWorkspaceState = loadInitial()
const listeners = new Set<() => void>()

function persist(): void {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state))
  } catch {
    // ponytail: si sessionStorage falla (cuota agotada, modo privado), el
    // workspace sigue funcionando en memoria durante la sesión -- solo deja
    // de sobrevivir una recarga. No hace falta un fallback más elaborado.
  }
}

function commit(patch: Partial<SearchWorkspaceState>): void {
  state = { ...state, ...patch }
  persist()
  for (const l of listeners) l()
}

export function getSearchWorkspace(): SearchWorkspaceState {
  return state
}

export function subscribeSearchWorkspace(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useSearchWorkspace(): SearchWorkspaceState {
  return useSyncExternalStore(subscribeSearchWorkspace, getSearchWorkspace)
}

export function setSearchResults(texto: string, tipo: TipoBusqueda, respuesta: BulkSearchResponse): void {
  // Búsqueda nueva = conjunto de trabajo nuevo: id nuevo y selección vacía.
  // Conservar la selección anterior dejaría marcados Modelos que ya no están
  // en los resultados a la vista.
  commit({
    workspaceId: nuevoWorkspaceId(),
    textoOriginal: texto,
    tipo,
    resultados: respuesta.resultados,
    indiceSeleccionado: null,
    scrollY: 0,
    seleccion: [],
    generadoEn: new Date().toISOString(),
  })
}

export function hasPendingChanges(): boolean {
  return Object.keys(state.cambiosLocales).length > 0
}

/** Antes de empezar una búsqueda nueva: si hay cambios locales sin auditar de
 * la búsqueda anterior, confirma con el usuario (confirm nativo -- no hace
 * falta un modal propio para esto). Devuelve false si el usuario cancela. */
export function clearForNewSearch(): boolean {
  if (hasPendingChanges()) {
    const ok = window.confirm(
      'Tienes cambios sin auditar de productos de una búsqueda anterior. Empezar una búsqueda nueva los descarta. ¿Continuar?',
    )
    if (!ok) return false
  }
  commit(emptyState())
  return true
}

export function clearSearchWorkspace(): void {
  state = emptyState()
  try {
    sessionStorage.removeItem(STORAGE_KEY)
  } catch {
    /* ver nota en persist() */
  }
  for (const l of listeners) l()
}

export function setScrollPosition(scrollY: number): void {
  commit({ scrollY })
}

export function setSelectedIndex(indice: number | null): void {
  commit({ indiceSeleccionado: indice })
}

export function saveLocalChanges(modelo: string, effectiveForm: Record<string, string>): void {
  commit({ cambiosLocales: { ...state.cambiosLocales, [modelo]: effectiveForm } })
}

export function discardLocalChanges(modelo: string): void {
  if (!(modelo in state.cambiosLocales)) return
  const next = { ...state.cambiosLocales }
  delete next[modelo]
  commit({ cambiosLocales: next })
}

export function markRevisado(modelo: string): void {
  if (state.revisados.includes(modelo)) return
  commit({ revisados: [...state.revisados, modelo] })
}

// ---------------------------------------------------------------------------
// Selección
//
// Qué NO vive aquí, a propósito: los FILTROS, el ORDEN y la agrupación de
// origen. Esos viven en la URL (ver utils/productFilters.ts), que ya da gratis
// recarga, gesto Atrás y enlace compartible. Copiarlos también aquí crearía una
// segunda fuente de verdad que habría que mantener sincronizada, que es
// exactamente el defecto que esta fase corrigió en el dashboard.
// ---------------------------------------------------------------------------

export function estaSeleccionado(modelo: string): boolean {
  return state.seleccion.includes(modelo)
}

export function alternarSeleccion(modelo: string): void {
  const seleccion = state.seleccion.includes(modelo)
    ? state.seleccion.filter((m) => m !== modelo)
    : [...state.seleccion, modelo]
  commit({ seleccion })
}

/** Añade sin duplicar y conservando lo ya seleccionado: "seleccionar todo" en
 * una página no debe borrar lo marcado en otra. */
export function agregarASeleccion(modelos: string[]): void {
  commit({ seleccion: [...new Set([...state.seleccion, ...modelos])] })
}

export function quitarDeSeleccion(modelos: string[]): void {
  const fuera = new Set(modelos)
  commit({ seleccion: state.seleccion.filter((m) => !fuera.has(m)) })
}

export function limpiarSeleccion(): void {
  commit({ seleccion: [] })
}
