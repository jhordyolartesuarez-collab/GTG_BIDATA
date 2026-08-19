import { apiRequest } from './client'
import type { WorkbookMetadata } from '../types/api'

export function obtenerWorkbookMetadata(signal?: AbortSignal) {
  return apiRequest<WorkbookMetadata>('/api/metadata/workbook', { signal })
}
