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
  /** «2026-86» (la carpeta es P2026-86). Lo traen los servidores desde el 2026-12-04. */
  packing?: string
  modelo?: string
  empresa?: string
  /** A quiénes avisó quien la pidió (2026-12-04). */
  mencionados?: string[]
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
  /** A quiénes se puede avisar (2026-12-04); sin él, el servidor todavía no se reinició. */
  mencionables?: string[]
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

export const crearOT = (body: {
  prefijo: string; numero: number; modelo: string; codigo: string; cantidad: number; problema: string; mencionados?: string[]
}) =>
  apiRequest<{ pedido: PedidoOT; nuevo: boolean }>(P, { method: 'POST', body })

export const pedido = (id: number) => apiRequest<PedidoOT>(`${P}/pedidos/${id}`)
export const listarPedidos = (signal?: AbortSignal) =>
  apiRequest<{ pedidos: PedidoOT[]; tope: number }>(`${P}/pedidos`, { signal })
