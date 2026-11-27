// Cerebro Gemini de la mascota (docs/MASCOTA.md, fase 5): el servidor solo piensa; las herramientas
// las corre el navegador (components/mascota/cerebro.ts). Leer código exige MASCOTA_ARCHIVOS.
import { apiRequest } from './client'

export interface ParteGemini {
  text?: string
  thought?: boolean
  functionCall?: { name: string; args?: Record<string, unknown>; id?: string }
  functionResponse?: { name: string; response: Record<string, unknown>; id?: string }
  [otra: string]: unknown // firmas de pensamiento y demás: vuelven a Gemini tal cual
}

export interface ContenidoGemini {
  role: 'user' | 'model'
  parts: ParteGemini[]
}

export interface PedidoPensar {
  contents: ContenidoGemini[]
  pantallas: { ruta: string; nombre: string }[]
  ruta_actual: string
  ayuda: string
}

export const pensar = (body: PedidoPensar) =>
  apiRequest<{ content: ContenidoGemini }>('/api/mascota/pensar', { method: 'POST', body })

export const leerArchivo = (ruta: string) =>
  apiRequest<{ texto: string }>('/api/mascota/archivos/leer', { method: 'POST', body: { ruta } })

export const buscarEnCodigo = (texto: string) =>
  apiRequest<{ coincidencias: string[] }>('/api/mascota/archivos/buscar', { method: 'POST', body: { texto } })
