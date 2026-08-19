import { apiRequest } from './client'
import type { TechnicalStatus } from '../types/api'

export function technicalStatus(signal?: AbortSignal) {
  return apiRequest<TechnicalStatus>('/api/status/technical', { signal })
}
