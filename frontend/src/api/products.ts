import { apiRequest } from './client'
import type {
  BulkSearchResponse,
  FacetOptions,
  PagedProductList,
  SingleSearchResult,
  TipoBusqueda,
  ZKIdentidadResultado,
} from '../types/api'

export function buscarPorModelo(modelo: string, signal?: AbortSignal) {
  // Query parameter, no segmento de path: un Modelo con '/' (p. ej. "8100B-S/24")
  // rompe la variante de path tanto en Starlette como en recargas directas del
  // navegador. Ver frontend/src/utils/productRoutes.ts.
  return apiRequest<SingleSearchResult>('/api/products/by-model', { query: { modelo }, signal })
}

export function buscarPorSku(sku: string, signal?: AbortSignal) {
  return apiRequest<SingleSearchResult>(`/api/products/by-sku/${encodeURIComponent(sku)}`, { signal })
}

/** ALTA DESDE ZK: reconstruye la identidad SIEMPRE en el servidor. Se llama
 * al abrir el borrador y de nuevo justo antes de auditarlo -- nunca se
 * confía en un `datos` de ZK que ya tenga el navegador de una consulta
 * anterior (sección 9 del encargo). */
export function zkIdentidad(params: { modelo?: string; sku?: string }, signal?: AbortSignal) {
  return apiRequest<ZKIdentidadResultado>('/api/products/zk-identidad', { query: params, signal })
}

export function busquedaMasiva(params: { textoPegado: string; tipo: TipoBusqueda }, signal?: AbortSignal) {
  return apiRequest<BulkSearchResponse>('/api/products/search-bulk', {
    method: 'POST',
    body: { texto_pegado: params.textoPegado, tipo: params.tipo },
    signal,
  })
}

export interface ListarProductosParams {
  page: number
  page_size: number
  marca?: string
  familia?: string
  subfamilia?: string
  l_negocio?: string
  ft_web_actual?: string
  vigente_actual?: string
  con_errores?: boolean
  /** Ids del catálogo de pendientes. Varios = OR entre ellos; combinado con
   * marca/familia/etc. = AND. Viaja como parámetro repetido. */
  pendiente?: string[]
  q?: string
  /** Acota `q` al campo elegido en el selector Modelo/SKU. Sin él, el backend
   * busca en Modelo + SKU + Descripción a la vez (comportamiento previo). */
  q_campo?: 'modelo' | 'sku' | 'auto'
  orden?: string
}

export function listarProductos(params: ListarProductosParams, signal?: AbortSignal) {
  return apiRequest<PagedProductList>('/api/products', { query: params, signal })
}

export function opcionesFiltro(signal?: AbortSignal) {
  return apiRequest<FacetOptions>('/api/products/facets', { signal })
}
