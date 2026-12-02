// Bandeja de las OT de Garantías (2026-11-30, docs/OT_ADJUNTOS.md): fotos y videos que el técnico adjunta
// a su OT. La ficha de la OT sale de `consultarGarantias` (api/almacen.ts).
import { apiRequest, BASE_URL } from './client'

export interface AdjuntoOt {
  id: number
  tipo: 'FOTO' | 'VIDEO'
  bytes: number
  subido_por: string
  subido_at: string
}

export const listarAdjuntos = (ot: number, signal?: AbortSignal) =>
  apiRequest<{ ot: number; adjuntos: AdjuntoOt[] }>(`/api/ot/${ot}/adjuntos`, { signal })

/** `clienteId` viaja con cada reintento: el servidor no duplica lo que ya guardó. */
export const subirAdjunto = (ot: number, archivo: Blob, video: boolean, clienteId: string) =>
  apiRequest<{ id: number; repetida: boolean }>(`/api/ot/${ot}/${video ? 'videos' : 'fotos'}`, {
    method: 'POST', body: archivo, query: { cliente_id: clienteId },
  })

export const miniaturaUrl = (ot: number, id: number) => new URL(`/api/ot/${ot}/adjuntos/${id}/miniatura`, BASE_URL).toString()
export const archivoUrl = (ot: number, id: number) => new URL(`/api/ot/${ot}/adjuntos/${id}`, BASE_URL).toString()
