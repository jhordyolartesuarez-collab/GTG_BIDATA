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
  /** El modelo que contestó el primer paso del turno: el resto del turno sigue con él (fase 7C). */
  modelo?: string
}

export interface RespuestaPensar {
  content: ContenidoGemini
  // Opcionales: un backend sin la fase 7C (sin reiniciar) no los manda.
  modelo?: string
  nombre?: string
  /** true = el principal no respondió (sin cuota o saturado) y contestó el respaldo. */
  respaldo?: boolean
}

export const pensar = (body: PedidoPensar) =>
  apiRequest<RespuestaPensar>('/api/mascota/pensar', { method: 'POST', body })

/** Modelo de la mascota en Estado técnico (fase 7C, solo administrador). */
export interface ModeloMascota {
  modelo: string
  respaldo: string
  nombre_respaldo: string
  configurada: boolean
  modelos: { id: string; nombre: string }[]
}

export const obtenerModeloMascota = () => apiRequest<ModeloMascota>('/api/mascota/modelo')
export const cambiarModeloMascota = (modelo: string) =>
  apiRequest<ModeloMascota>('/api/mascota/modelo', { method: 'POST', body: { modelo } })

export const leerArchivo = (ruta: string) =>
  apiRequest<{ texto: string }>('/api/mascota/archivos/leer', { method: 'POST', body: { ruta } })

export const buscarEnCodigo = (texto: string) =>
  apiRequest<{ coincidencias: string[] }>('/api/mascota/archivos/buscar', { method: 'POST', body: { texto } })
