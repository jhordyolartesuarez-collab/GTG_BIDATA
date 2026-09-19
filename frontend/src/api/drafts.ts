import { apiRequest } from './client'

export interface BorradorRemoto {
  modelo: string
  form: Record<string, string>
  origen: string
  hora: string
}

export function listarBorradores(signal?: AbortSignal) {
  return apiRequest<{ borradores: BorradorRemoto[]; version: string }>('/api/drafts', { signal })
}

export function guardarBorrador(modelo: string, form: Record<string, string>, origen: string) {
  return apiRequest<{ ok: boolean }>(`/api/drafts/${encodeURIComponent(modelo)}`, {
    method: 'POST',
    body: { form, origen },
  })
}

export function descartarBorrador(modelo: string) {
  return apiRequest<{ ok: boolean }>(`/api/drafts/${encodeURIComponent(modelo)}/descartar`, { method: 'POST' })
}
