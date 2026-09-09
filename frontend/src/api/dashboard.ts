import { apiRequest } from './client'
import type {
  CampoValorDetalle,
  DashboardComplete,
  DashboardSummary,
  GroupBreakdown,
  PendingByGroup,
  PendingFilterDef,
} from '../types/api'

export type Agrupacion = 'marca' | 'familia' | 'subfamilia' | 'linea'

/** Catálogo de filtros de pendientes. El backend es la fuente de verdad de la
 * definición; la interfaz no mantiene su propia lista de etiquetas. */
export function catalogoFiltros(signal?: AbortSignal) {
  return apiRequest<PendingFilterDef[]>('/api/dashboard/filtros', { signal })
}

/** Todos los pendientes agrupados por marca/familia/subfamilia/línea. Deriva
 * de la misma pasada canónica que `/complete`, así que no cuesta un recálculo. */
export function pendientesPorAgrupacion(agrupacion: Agrupacion, signal?: AbortSignal) {
  return apiRequest<PendingByGroup>('/api/dashboard/pendientes', { query: { agrupacion }, signal })
}

/** Desglose de la tarjeta "Errores Campo/Valor". `tipo` filtra por código
 * normalizado (FIELD_WITHOUT_VALUE, INTERMEDIATE_PAIR_GAP, ...). */
export function detalleCampoValor(tipo?: string, signal?: AbortSignal) {
  return apiRequest<CampoValorDetalle>('/api/dashboard/campo-valor-detalle', {
    query: tipo ? { tipo } : undefined,
    signal,
  })
}

export function completo(signal?: AbortSignal, refresh?: boolean) {
  const qs = refresh ? '?refresh=true' : ''
  return apiRequest<DashboardComplete>(`/api/dashboard/complete${qs}`, { signal })
}

export function resumen(signal?: AbortSignal) {
  return apiRequest<DashboardSummary>('/api/dashboard/summary', { signal })
}

export function porMarca(signal?: AbortSignal) {
  return apiRequest<GroupBreakdown[]>('/api/dashboard/by-brand', { signal })
}

export function porFamilia(signal?: AbortSignal) {
  return apiRequest<GroupBreakdown[]>('/api/dashboard/by-family', { signal })
}

export function porSubfamilia(signal?: AbortSignal) {
  return apiRequest<GroupBreakdown[]>('/api/dashboard/by-subfamily', { signal })
}

export function porLineaNegocio(signal?: AbortSignal) {
  return apiRequest<GroupBreakdown[]>('/api/dashboard/by-business-line', { signal })
}
