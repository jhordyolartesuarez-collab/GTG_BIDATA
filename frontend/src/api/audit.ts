import { apiRequest, apiRequestFull } from './client'
import type { AuditPreviewResponse } from '../types/api'

export interface TsvParseResult {
  encabezados_reconocidos: string[]
  encabezados_desconocidos: string[]
  encabezados_duplicados: string[]
  encabezados_criticos_faltantes: string[]
  cantidad_filas: number
  filas_vacias: number
  columnas_calculadas_recibidas: string[]
  errores_estructura: string[]
  /** Filas ya parseadas (columna_logica -> valor) -- reutilizadas por la
   * grilla en vez de volver a parsear el TSV en el cliente (el parser real
   * sigue siendo tsv_parser_service.py, nunca se duplica en el frontend). */
  filas: Record<string, string | null>[]
}

export function parseTsv(textoPegado: string) {
  return apiRequest<TsvParseResult>('/api/audit/parse-tsv', {
    method: 'POST',
    body: { texto_pegado: textoPegado },
  })
}

export interface AuditPreviewRequest {
  filas?: Record<string, string | null>[]
  texto_pegado?: string
  usuario?: string
}

export interface AuditPreviewResult {
  data: AuditPreviewResponse
  previewId: string
  expiresAt: string
}

async function callPreview(path: string, request: AuditPreviewRequest): Promise<AuditPreviewResult> {
  const envelope = await apiRequestFull<AuditPreviewResponse>(path, { method: 'POST', body: request })
  return {
    data: envelope.data as AuditPreviewResponse,
    previewId: String(envelope.metadata.preview_id ?? ''),
    expiresAt: String(envelope.metadata.expires_at ?? ''),
  }
}

export function previewEdit(request: AuditPreviewRequest) {
  return callPreview('/api/audit/preview-edit', request)
}

export function previewAdd(request: AuditPreviewRequest) {
  return callPreview('/api/audit/preview-add', request)
}

export function previewHybrid(request: AuditPreviewRequest) {
  return callPreview('/api/audit/preview-hybrid', request)
}
