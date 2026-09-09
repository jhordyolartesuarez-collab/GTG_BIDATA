import { describe, it, expect, beforeEach, vi } from 'vitest'
import {
  agregarASeleccion,
  alternarSeleccion,
  clearForNewSearch,
  clearSearchWorkspace,
  discardLocalChanges,
  getSearchWorkspace,
  hasPendingChanges,
  markRevisado,
  saveLocalChanges,
  setScrollPosition,
  setSearchResults,
  setSelectedIndex,
  subscribeSearchWorkspace,
  SCHEMA_VERSION,
  estaSeleccionado,
  limpiarSeleccion,
  quitarDeSeleccion,
} from './searchWorkspace'
import type { BulkSearchResponse } from '../../types/api'

function makeResponse(): BulkSearchResponse {
  return {
    total_recibido: 2,
    total_validas: 2,
    total_encontrado: 2,
    total_no_encontrado: 0,
    total_duplicado: 0,
    total_ambiguo: 0,
    total_invalida: 0,
    tiempo_procesamiento_ms: 5,
    resultados: [
      {
        posicion: 1,
        entrada_original: '24928',
        entrada_normalizada: '24928',
        estado: 'ENCONTRADO_POR_SKU',
        tipo_coincidencia: 'SKU',
        mensaje: null,
        // @ts-expect-error -- fixture mínimo, no todos los campos de Product importan a este módulo
        producto: { modelo: 'MODELO-1', sku: '24928' },
      },
      {
        posicion: 2,
        entrada_original: '10006',
        entrada_normalizada: '10006',
        estado: 'ENCONTRADO_POR_SKU',
        tipo_coincidencia: 'SKU',
        mensaje: null,
        // @ts-expect-error -- ver nota arriba
        producto: { modelo: 'MODELO-2', sku: '10006' },
      },
    ],
  }
}

describe('searchWorkspace', () => {
  beforeEach(() => {
    clearSearchWorkspace()
    sessionStorage.clear()
    vi.restoreAllMocks()
  })

  it('empieza vacío', () => {
    const s = getSearchWorkspace()
    expect(s.resultados).toHaveLength(0)
    expect(s.cambiosLocales).toEqual({})
  })

  it('setSearchResults guarda texto/tipo/resultados y notifica a los suscriptores', () => {
    const listener = vi.fn()
    subscribeSearchWorkspace(listener)
    setSearchResults('24928\n10006', 'sku', makeResponse())
    expect(listener).toHaveBeenCalled()
    const s = getSearchWorkspace()
    expect(s.textoOriginal).toBe('24928\n10006')
    expect(s.tipo).toBe('sku')
    expect(s.resultados).toHaveLength(2)
  })

  it('sobrevive a "recargar" el módulo -- se espeja en sessionStorage con versión', () => {
    setSearchResults('24928', 'sku', makeResponse())
    const raw = sessionStorage.getItem('bd_mejorada_search_workspace')
    expect(raw).not.toBeNull()
    const parsed = JSON.parse(raw!)
    expect(parsed.version).toBe(SCHEMA_VERSION)
    expect(parsed.resultados).toHaveLength(2)
  })

  it('cambiosLocales: guardar, detectar pendientes y descartar', () => {
    expect(hasPendingChanges()).toBe(false)
    saveLocalChanges('MODELO-1', { modelo: 'MODELO-1', descripcion: 'nueva' })
    expect(hasPendingChanges()).toBe(true)
    expect(getSearchWorkspace().cambiosLocales['MODELO-1'].descripcion).toBe('nueva')
    discardLocalChanges('MODELO-1')
    expect(hasPendingChanges()).toBe(false)
  })

  it('markRevisado agrega el Modelo una sola vez', () => {
    markRevisado('MODELO-1')
    markRevisado('MODELO-1')
    expect(getSearchWorkspace().revisados).toEqual(['MODELO-1'])
  })

  it('clearForNewSearch limpia directo si no hay cambios pendientes', () => {
    setSearchResults('24928', 'sku', makeResponse())
    const ok = clearForNewSearch()
    expect(ok).toBe(true)
    expect(getSearchWorkspace().resultados).toHaveLength(0)
  })

  it('clearForNewSearch pide confirmación si hay cambios pendientes; cancelar conserva el workspace', () => {
    setSearchResults('24928', 'sku', makeResponse())
    saveLocalChanges('MODELO-1', { modelo: 'MODELO-1' })
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    const ok = clearForNewSearch()
    expect(ok).toBe(false)
    expect(getSearchWorkspace().resultados).toHaveLength(2)
    expect(hasPendingChanges()).toBe(true)
  })

  it('clearForNewSearch confirmado limpia todo, incluidos los cambios locales', () => {
    setSearchResults('24928', 'sku', makeResponse())
    saveLocalChanges('MODELO-1', { modelo: 'MODELO-1' })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const ok = clearForNewSearch()
    expect(ok).toBe(true)
    expect(getSearchWorkspace().resultados).toHaveLength(0)
    expect(hasPendingChanges()).toBe(false)
  })

  it('clearSearchWorkspace (logout) borra memoria y sessionStorage sin preguntar', () => {
    setSearchResults('24928', 'sku', makeResponse())
    saveLocalChanges('MODELO-1', { modelo: 'MODELO-1' })
    clearSearchWorkspace()
    expect(getSearchWorkspace().resultados).toHaveLength(0)
    expect(sessionStorage.getItem('bd_mejorada_search_workspace')).toBeNull()
  })

  it('al importar el módulo, un esquema de sessionStorage con versión distinta se descarta (nunca se usa a medias)', async () => {
    sessionStorage.setItem('bd_mejorada_search_workspace', JSON.stringify({ version: 999, resultados: ['algo'] }))
    vi.resetModules()
    const fresh = await import('./searchWorkspace')
    expect(fresh.getSearchWorkspace().resultados).toEqual([])
    expect(fresh.getSearchWorkspace().version).toBe(SCHEMA_VERSION)
  })

  it('al importar el módulo, datos válidos previos de sessionStorage se recuperan (sobrevive una recarga de pestaña)', async () => {
    setSearchResults('24928', 'sku', makeResponse())
    vi.resetModules()
    const fresh = await import('./searchWorkspace')
    expect(fresh.getSearchWorkspace().resultados).toHaveLength(2)
    expect(fresh.getSearchWorkspace().textoOriginal).toBe('24928')
  })

  it('setScrollPosition y setSelectedIndex actualizan el estado', () => {
    setScrollPosition(450)
    setSelectedIndex(3)
    const s = getSearchWorkspace()
    expect(s.scrollY).toBe(450)
    expect(s.indiceSeleccionado).toBe(3)
  })
})


// ---------------------------------------------------------------------------
// workspace_id y selección (fase 2026-08-25, sección 13 del encargo)
// ---------------------------------------------------------------------------

describe('searchWorkspace — conjunto de trabajo y selección', () => {
  beforeEach(() => {
    clearSearchWorkspace()
  })

  it('siempre hay un workspaceId, incluso sin búsqueda', () => {
    expect(getSearchWorkspace().workspaceId).toBeTruthy()
  })

  it('una búsqueda nueva estrena conjunto de trabajo', () => {
    const antes = getSearchWorkspace().workspaceId
    setSearchResults('A B', 'auto', makeResponse())
    const despues = getSearchWorkspace().workspaceId
    expect(despues).toBeTruthy()
    expect(despues).not.toBe(antes)
  })

  it('una búsqueda nueva vacía la selección anterior', () => {
    agregarASeleccion(['VIEJO-1', 'VIEJO-2'])
    setSearchResults('A', 'auto', makeResponse())
    // Conservarla dejaría marcados Modelos que ya no están a la vista.
    expect(getSearchWorkspace().seleccion).toEqual([])
  })

  it('alternar marca y desmarca el mismo Modelo', () => {
    alternarSeleccion('M-1')
    expect(estaSeleccionado('M-1')).toBe(true)
    alternarSeleccion('M-1')
    expect(estaSeleccionado('M-1')).toBe(false)
  })

  it('agregar no duplica ni pierde lo ya seleccionado', () => {
    agregarASeleccion(['M-1', 'M-2'])
    agregarASeleccion(['M-2', 'M-3'])
    expect(getSearchWorkspace().seleccion).toEqual(['M-1', 'M-2', 'M-3'])
  })

  it('quitar solo retira lo indicado', () => {
    agregarASeleccion(['M-1', 'M-2', 'M-3'])
    quitarDeSeleccion(['M-2'])
    expect(getSearchWorkspace().seleccion).toEqual(['M-1', 'M-3'])
  })

  it('limpiar deja la selección vacía sin tocar el resto', () => {
    setSearchResults('A', 'auto', makeResponse())
    saveLocalChanges('M-1', { modelo: 'M-1' })
    agregarASeleccion(['M-1'])
    limpiarSeleccion()
    expect(getSearchWorkspace().seleccion).toEqual([])
    expect(hasPendingChanges()).toBe(true)
  })

  it('la selección sobrevive a una recarga (sessionStorage)', () => {
    agregarASeleccion(['M-1', 'M-2'])
    const guardado = JSON.parse(sessionStorage.getItem('bd_mejorada_search_workspace')!)
    expect(guardado.seleccion).toEqual(['M-1', 'M-2'])
    expect(guardado.workspaceId).toBeTruthy()
  })

  it('nunca persiste filas completas de producto, solo Modelos', () => {
    setSearchResults('A', 'auto', makeResponse())
    agregarASeleccion(['M-1'])
    const guardado = JSON.parse(sessionStorage.getItem('bd_mejorada_search_workspace')!)
    expect(guardado.seleccion.every((v: unknown) => typeof v === 'string')).toBe(true)
  })

  it('cerrar sesión borra el conjunto de trabajo entero', () => {
    agregarASeleccion(['M-1'])
    clearSearchWorkspace()
    expect(getSearchWorkspace().seleccion).toEqual([])
    expect(sessionStorage.getItem('bd_mejorada_search_workspace')).toBeNull()
  })
})
