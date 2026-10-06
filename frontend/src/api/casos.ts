// Casos de Fotos de fuentes (Fase 4, 2026-10-06; docs/CASOS_FOTOS_FUENTES.md).
// Todo lo que cada persona puede hacer lo decide el servidor (`acciones`,
// `campos_editables`): la interfaz solo muestra eso, y el servidor lo vuelve
// a validar en cada pedido.
import { apiRequest, BASE_URL } from './client'
import type { Observaciones } from './fotosFuentes'

export type TipoEvento = 'CREADO' | 'COMENTARIO' | 'DECISION' | 'DATOS' | 'EVIDENCIA'

export interface EventoCaso {
  id: number
  caso_id: number
  tipo: TipoEvento
  accion: string | null
  usuario: string
  creado_at: string
  estado_anterior: string | null
  estado_nuevo: string | null
  comentario: string | null
  cambios: Record<string, [unknown, unknown]> | null
  menciones: string[]
  /** Solo en el stream general (todos los casos). */
  modelo?: string
  packing_id?: string
  estado_caso?: string
}

export interface CasoResumen {
  id: number
  packing_id: string
  prefijo: string
  numero: number
  modelo: string
  sku: string | null
  codigo: string | null
  descripcion: string | null
  cantidad: number | null
  sede_actual: string | null
  sede_destino: string | null
  motivo: string | null
  observacion: string | null
  solucion_propuesta: string | null
  solucion_aplicada: string | null
  ot_numero: string | null
  sin_ot: boolean | null
  responsable: string | null
  prioridad: string
  estado: string
  estado_texto: string
  creado_por: string
  creado_at: string
  actualizado_at: string
  visto_bueno_por: string | null
  visto_bueno_at: string | null
  cerrado_por: string | null
  cerrado_at: string | null
  version: number
  te_toca: boolean
}

export interface AccionDisponible {
  accion: string
  etiqueta: string
  comentario_obligatorio: boolean
  estado_nuevo: string
}

export interface Participante {
  username: string
  role: string
  permisos: string[]
}

export interface EvidenciaCaso {
  id: number
  evento_id: number | null
  bytes: number
  subido_por: string
  subido_at: string
}

export interface CasoDetalle extends CasoResumen {
  eventos: EventoCaso[]
  evidencias: EvidenciaCaso[]
  acciones: AccionDisponible[]
  campos_editables: string[]
  participantes: Participante[]
  mencionados: string[]
  ultimo_evento_id: number
  observacion_origen: (Observaciones & { revisado_por?: string; revisado_at?: string }) | null
}

export const SEDES = ['ATE CENTRAL', 'CANGALLO'] as const
export const PRIORIDADES = ['BAJA', 'NORMAL', 'ALTA', 'URGENTE'] as const

export const ETIQUETAS_CAMPO: Record<string, string> = {
  codigo: 'Código',
  sku: 'SKU',
  descripcion: 'Descripción',
  cantidad: 'Cantidad observada',
  sede_actual: 'Sede actual',
  sede_destino: 'Sede de destino',
  motivo: 'Motivo',
  observacion: 'Observación detallada',
  prioridad: 'Prioridad',
  responsable: 'Responsable asignado',
  solucion_propuesta: 'Solución propuesta',
  solucion_aplicada: 'Solución aplicada',
  ot_numero: 'Orden de Trabajo',
  sin_ot: 'Sin Orden de Trabajo',
}

/** Identificador por envío: un reintento tras perder la red reusa el mismo y
 * el servidor no lo duplica. */
export function nuevoClienteId(): string {
  const c = globalThis.crypto
  if (c && typeof c.randomUUID === 'function') return c.randomUUID()
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
}

export interface FiltrosCasos {
  estado?: string
  packing?: string
  mios?: boolean
  cerrados?: boolean
}

export const listarCasos = (filtros: FiltrosCasos = {}, signal?: AbortSignal) =>
  apiRequest<{ casos: CasoResumen[]; estados: Record<string, string> }>('/api/casos', {
    query: { ...filtros, mios: filtros.mios || undefined, cerrados: filtros.cerrados || undefined },
    signal,
  })

export const obtenerCaso = (id: number, signal?: AbortSignal) =>
  apiRequest<CasoDetalle>(`/api/casos/${id}`, { signal })

export const crearCaso = (prefijo: string, numero: number, modelo: string) =>
  apiRequest<{ caso: CasoResumen; creado: boolean }>('/api/casos', {
    method: 'POST', body: { prefijo, numero, modelo, cliente_id: nuevoClienteId() },
  })

export const editarDatos = (id: number, version: number, cambios: Record<string, unknown>, clienteId = nuevoClienteId()) =>
  apiRequest<CasoResumen>(`/api/casos/${id}/datos`, {
    method: 'POST', body: { version, cambios, cliente_id: clienteId },
  })

export const ejecutarAccion = (
  id: number, accion: string,
  cuerpo: { version: number; comentario?: string; datos?: Record<string, unknown>; cliente_id: string },
) => apiRequest<CasoResumen>(`/api/casos/${id}/acciones/${encodeURIComponent(accion)}`, { method: 'POST', body: cuerpo })

export const comentar = (id: number, texto: string, clienteId: string) =>
  apiRequest<EventoCaso>(`/api/casos/${id}/comentarios`, { method: 'POST', body: { texto, cliente_id: clienteId } })

export const subirEvidencia = (id: number, foto: Blob, clienteId: string) =>
  apiRequest<{ id: number; repetida: boolean }>(`/api/casos/${id}/evidencias`, {
    method: 'POST', body: foto, query: { cliente_id: clienteId },
  })

export const marcarPresencia = (id: number, escribiendo: boolean) =>
  apiRequest<{ ok: boolean }>(`/api/casos/${id}/presencia`, { method: 'POST', body: { escribiendo } })

export const evidenciaMiniaturaUrl = (casoId: number, evidenciaId: number) =>
  new URL(`/api/casos/${casoId}/evidencias/${evidenciaId}/miniatura`, BASE_URL).toString()

export const evidenciaOriginalUrl = (casoId: number, evidenciaId: number) =>
  new URL(`/api/casos/${casoId}/evidencias/${evidenciaId}/original`, BASE_URL).toString()

/** Para `new EventSource(...)`: misma sesión por cookie (mismo origen). */
export function streamUrl(casoId?: number, desde?: number): string {
  const url = new URL('/api/casos/stream', BASE_URL)
  if (casoId !== undefined) url.searchParams.set('caso', String(casoId))
  if (desde !== undefined) url.searchParams.set('desde', String(desde))
  return url.toString()
}

export const rutaCaso = (id: number, enVentana = false) => `/fotos-fuentes/casos/${id}${enVentana ? '/ventana' : ''}`

/** Ventana propia del navegador (no pestaña), como el visor del packing.
 * Sin `ruta` abre una vacía que se dirige después (`window.open` tiene que
 * salir del mismo toque: tras un `await` el navegador la bloquea). */
export function abrirEnVentanaPropia(ruta?: string): Window | null {
  const w = window.screen?.availWidth ?? 1200
  const h = window.screen?.availHeight ?? 900
  return window.open(ruta ?? '', '_blank', `popup,left=0,top=0,width=${Math.min(w, 1100)},height=${h}`)
}
