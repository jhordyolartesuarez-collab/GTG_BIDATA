// OT de Garantías desde una observación de packing (2026-12-01; docs/OT_GARANTIAS.md).
// La contraseña de Garantías solo viaja al guardarla: el servidor nunca la devuelve.
import { apiRequest, BASE_URL } from './client'

export interface MiUsuarioGarantias {
  activo: boolean
  configurado: boolean
  usuario_garantias?: string
  estado?: 'CONECTADO' | 'RECHAZADA'
  probado_at?: string
}

export type EstadoPedidoOT = 'ENVIANDO' | 'CREADA' | 'FALLIDA' | 'INCIERTA'

export interface PedidoOT {
  id: number
  estado: EstadoPedidoOT
  ot: string | null
  codigo: string
  cantidad: number
  problema: string
  creado_por: string
  usuario_garantias: string
  creado_at: string
  terminado_at: string | null
  detalle: { error?: string; avisos?: string[]; videos_enviados?: number; collage_subido?: boolean | null }
}

export interface PreparacionOT {
  packing: string
  modelo: string
  empresa: 'SF' | 'IE' | null
  ruc: string | null
  razon_social: string | null
  codigo: string | null
  descripcion: string | null
  problema: string
  fotos: number
  videos: number
  pedido: PedidoOT | null
  mi_usuario: MiUsuarioGarantias
}

const P = '/api/ot-packing'

export const miUsuario = () => apiRequest<MiUsuarioGarantias>(`${P}/mi-usuario`)
export const guardarMiUsuario = (usuario: string, clave: string) =>
  apiRequest<MiUsuarioGarantias>(`${P}/mi-usuario`, { method: 'POST', body: { usuario, clave } })
export const quitarMiUsuario = () => apiRequest<MiUsuarioGarantias>(`${P}/mi-usuario/quitar`, { method: 'POST' })

export const preparar = (prefijo: string, numero: number, modelo: string) =>
  apiRequest<PreparacionOT>(`${P}/preparar`, { query: { prefijo, numero, modelo } })

export const urlCollage = (prefijo: string, numero: number, modelo: string) => {
  const url = new URL(`${P}/collage`, BASE_URL)
  url.search = new URLSearchParams({ prefijo, numero: String(numero), modelo }).toString()
  return url.toString()
}

export const crearOT = (body: { prefijo: string; numero: number; modelo: string; codigo: string; cantidad: number; problema: string }) =>
  apiRequest<{ pedido: PedidoOT; nuevo: boolean }>(P, { method: 'POST', body })

export const pedido = (id: number) => apiRequest<PedidoOT>(`${P}/pedidos/${id}`)
