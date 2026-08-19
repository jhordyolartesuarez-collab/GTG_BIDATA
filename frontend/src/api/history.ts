import { apiRequest } from './client'
import type { OperationDetail, PagedOperations } from '../types/api'

export interface ListarOperacionesParams {
  page: number
  page_size: number
  usuario?: string
  estado?: string
  modelo?: string
  sku?: string
  desde?: string
  hasta?: string
}

export function listarOperaciones(params: ListarOperacionesParams, signal?: AbortSignal) {
  return apiRequest<PagedOperations>('/api/history/operations', { query: params, signal })
}

export function detalleOperacion(operationId: string, signal?: AbortSignal) {
  return apiRequest<OperationDetail>(`/api/history/operations/${encodeURIComponent(operationId)}`, { signal })
}
