import { describe, it, expect, beforeEach, vi } from 'vitest'
import {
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
    expect(parsed.version).toBe(1)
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
    expect(fresh.getSearchWorkspace().version).toBe(1)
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
