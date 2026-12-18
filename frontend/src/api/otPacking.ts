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

/** ANULADA: una CREADA que Garantías anuló (2026-12-04); ya no cuenta como vigente. */
export type EstadoPedidoOT = 'ENVIANDO' | 'CREADA' | 'FALLIDA' | 'INCIERTA' | 'ANULADA'
/** El estado que tiene la OT en Garantías, leído de su página (GTG nunca lo cambia). */
export type EstadoGarantias = 'Abierto' | 'Proceso' | 'Terminado' | 'Cerrado' | 'Anulado'

export interface PedidoOT {
  id: number
  /** «2026-86» (la carpeta es P2026-86). Lo traen los servidores desde el 2026-12-04. */
  packing?: string
  modelo?: string
  empresa?: string
  /** A quiénes avisó quien la pidió (2026-12-04). */
  mencionados?: string[]
  /** Estado en Garantías y cuándo se leyó (2026-12-04); null si todavía no se leyó. */
  estado_garantias?: EstadoGarantias | null
  estado_leido_at?: string | null
  /** Cada cambio de estado, con cuándo lo vio GTG. */
  historial?: { estado: EstadoGarantias; visto_at: string }[]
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
  /** Para elegir SF o IE cuando importaciones no lo dice (2026-12-18); sin él, servidor anterior. */
  empresas?: Record<'SF' | 'IE', { ruc: string; razon_social: string }>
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
  empresa?: 'SF' | 'IE'
}) =>
  apiRequest<{ pedido: PedidoOT; nuevo: boolean }>(P, { method: 'POST', body })

export const pedido = (id: number) => apiRequest<PedidoOT>(`${P}/pedidos/${id}`)
export interface ListaPedidos {
  pedidos: PedidoOT[]
  tope: number
  /** Cuándo terminó la última lectura de estados en Garantías (sin la clave: servidor anterior). */
  leido_at?: string | null
  /** Por qué no se pudo leer la última vez (Garantías caído); null si salió bien. */
  error?: string | null
  leyendo?: boolean
}
export const CLAVE_PEDIDOS = ['ot-packing', 'pedidos']
/** `leer`: «Leer ahora» -- el servidor lee el estado en Garantías en segundo plano (`leyendo`). */
export const listarPedidos = (leer = false, signal?: AbortSignal) =>
  apiRequest<ListaPedidos>(`${P}/pedidos`, { signal, query: leer ? { leer: 1 } : undefined })
