import { apiRequest } from './client'
import type {
  CampoValorDetalle,
  DashboardComplete,
  DashboardSummary,
  GroupBreakdown,
} from '../types/api'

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
