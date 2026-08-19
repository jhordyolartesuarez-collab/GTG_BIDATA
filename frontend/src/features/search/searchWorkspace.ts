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
const SCHEMA_VERSION = 1

export interface SearchWorkspaceState {
  version: number
  textoOriginal: string
  tipo: TipoBusqueda
  resultados: BulkSearchItemResult[]
  indiceSeleccionado: number | null
  scrollY: number
  /** Modelo -> snapshot completo del formulario editado, aún sin auditar. */
  cambiosLocales: Record<string, Record<string, string>>
  /** Modelos marcados manualmente como revisados por el usuario. */
  revisados: string[]
  generadoEn: string
}

function emptyState(): SearchWorkspaceState {
  return {
    version: SCHEMA_VERSION,
    textoOriginal: '',
    tipo: 'auto',
    resultados: [],
    indiceSeleccionado: null,
    scrollY: 0,
    cambiosLocales: {},
    revisados: [],
    generadoEn: '',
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
  commit({
    textoOriginal: texto,
    tipo,
    resultados: respuesta.resultados,
    indiceSeleccionado: null,
    scrollY: 0,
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
