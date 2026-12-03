// Almacén de repuestos (2026-10-22, docs/ALMACEN_REPUESTOS.md). Lo que cada persona
// puede hacer lo decide el servidor (`es_almacen`, `acciones`) y lo revalida en
// cada pedido: la interfaz solo muestra eso.
import { apiRequest } from './client'
import { descargarBinario } from './fotosFuentes'
import type { ConElMensaje, ExtrasMensaje, Leidos } from './misAvisos'

export interface Repuesto {
  codigo: string
  sku: string | null
  descripcion: string
  unidad: string
  estante: string | null
  fila: string | null
  activo: boolean
  modelo: string | null
  estado_zk: string | null
  // Del ZK: por su SKU o, sin SKU, por el modelo que nombra la descripción.
  familia: string | null
  subfamilia: string | null
  marca: string | null
  // Foto propia (por SKU) o, con `foto_modelo`, la del producto de ese modelo: referencia, no el repuesto.
  foto_sku: string | null
  foto_modelo: string | null
  saldo: number
  reservado: number
  disponible: number
}

export type TipoMovimiento = 'INVENTARIO_INICIAL' | 'INGRESO' | 'SALIDA' | 'AJUSTE' | 'ANULACION' | 'DEVOLUCION'
export type RefTipo = 'TK' | 'OT' | 'PR' | 'NOTA'

export interface Movimiento {
  id: number
  codigo: string
  descripcion?: string
  tipo: TipoMovimiento
  cantidad: number
  fecha: string
  motivo: string | null
  ref_tipo: RefTipo | null
  ref_numero: string | null
  nota: string | null
  solicitante: string | null
  solicitud_id: number | null
  anula_id: number | null
  anulado_por: number | null
  origen: string | null
  registrado_por: string
  registrado_at: string
  saldo_despues?: number
}

export interface Catalogos {
  motivos_salida: string[]
  motivos_ingreso: string[]
  unidades: string[]
  referencias_por_area: Record<string, RefTipo[]>
  estados: string[]
  es_almacen: boolean
  encargados: string[]
  // Usuarios activos con almacén: los que un @ del chat alcanza.
  mencionables: string[]
}

export type EstadoSolicitud = 'ENVIADA' | 'APROBADA' | 'RECHAZADA' | 'ENTREGADA' | 'CANCELADA'
export type Accion = 'APROBAR' | 'RECHAZAR' | 'ENTREGAR' | 'DEVOLVER' | 'CANCELAR'

export interface SolicitudResumen {
  id: number
  solicitante: string
  area: string
  motivo: string
  ref_tipo: RefTipo
  ref_numero: string | null
  nota: string | null
  estado: EstadoSolicitud
  atendido_por: string | null
  creado_at: string
  actualizado_at: string
  n_lineas: number
  unidades: number
  lineas: LineaResumen[]
}

export interface LineaResumen {
  codigo: string
  descripcion: string
  unidad: string
  estante: string | null
  fila: string | null
  cantidad_pedida: number
  cantidad_aprobada: number | null
  foto_sku: string | null
  foto_modelo: string | null
}

export interface LineaSolicitud {
  codigo: string
  descripcion: string
  unidad: string
  estante: string | null
  fila: string | null
  cantidad_pedida: number
  cantidad_aprobada: number | null
  entregada_neta: number
  saldo: number
  disponible: number
  foto_sku: string | null
  foto_modelo: string | null
}

export interface Solicitud extends Omit<SolicitudResumen, 'n_lineas' | 'unidades' | 'lineas'> {
  acciones: Accion[]
  lineas: LineaSolicitud[]
}

export interface Mensaje extends ExtrasMensaje {
  id: number
  solicitud_id: number
  tipo: 'MENSAJE' | 'EVENTO'
  usuario: string
  texto: string
  creado_at: string
}

export interface NuevaSolicitud {
  area: string
  motivo: string
  ref_tipo: RefTipo
  ref_numero?: string
  nota?: string
  mensaje?: string
  lineas: { codigo: string; cantidad: number }[]
}

export const obtenerCatalogos = (signal?: AbortSignal) => apiRequest<Catalogos>('/api/almacen/catalogos', { signal })

export const listarRepuestos = (signal?: AbortSignal) =>
  apiRequest<{ repuestos: Repuesto[] }>('/api/almacen/repuestos', { signal })

/** Excel con los repuestos indicados, en ese orden (lo que la Consulta muestra filtrado). */
export const descargarExcelRepuestos = (codigos: string[]) =>
  descargarBinario('/api/almacen/excel', undefined, 'almacen_repuestos.xlsx', { codigos })

export const obtenerKardex = (codigo: string, signal?: AbortSignal) =>
  apiRequest<{ repuesto: Repuesto; movimientos: Movimiento[] }>(
    `/api/almacen/repuestos/${encodeURIComponent(codigo)}/kardex`, { signal })

export const listarMovimientos = (
  filtros: { desde?: string; hasta?: string; tipo?: string; buscar?: string }, signal?: AbortSignal,
) => apiRequest<{ movimientos: Movimiento[] }>('/api/almacen/movimientos', { query: filtros, signal })

const post = <T>(ruta: string, body: unknown) => apiRequest<T>(ruta, { method: 'POST', body })

export const registrarIngreso = (datos: Record<string, unknown>) => post<{ id: number }>('/api/almacen/ingresos', datos)
export const registrarSalida = (datos: Record<string, unknown>) => post<{ id: number }>('/api/almacen/salidas', datos)
export const registrarAjuste = (datos: Record<string, unknown>) => post<{ id: number }>('/api/almacen/ajustes', datos)
export const anularMovimiento = (id: number, nota: string) =>
  post<{ id: number }>(`/api/almacen/movimientos/${id}/anular`, { nota })
export const altaRepuesto = (datos: Record<string, unknown>) => post<{ codigo: string }>('/api/almacen/repuestos', datos)
export const editarRepuesto = (codigo: string, cambios: Record<string, unknown>) =>
  post<{ cambios: Record<string, unknown> }>(`/api/almacen/repuestos/${encodeURIComponent(codigo)}`, cambios)

export const listarSolicitudes = (filtros: { estado?: string; todas?: boolean }, signal?: AbortSignal) =>
  apiRequest<{ solicitudes: SolicitudResumen[] }>('/api/almacen/solicitudes', {
    query: { estado: filtros.estado || undefined, todas: filtros.todas || undefined }, signal,
  })
export const crearSolicitud = (datos: NuevaSolicitud) => post<{ solicitud: Solicitud }>('/api/almacen/solicitudes', datos)
export const obtenerSolicitud = (id: number, signal?: AbortSignal) =>
  apiRequest<{ solicitud: Solicitud }>(`/api/almacen/solicitudes/${id}`, { signal })
export const ejecutarAccion = (
  id: number, accion: Accion, datos: { comentario?: string; cantidades?: Record<string, number>; codigo?: string; cantidad?: number } = {},
) => post<{ solicitud: Solicitud }>(`/api/almacen/solicitudes/${id}/acciones/${accion.toLowerCase()}`, datos)
export const listarMensajes = (id: number, desde: number, signal?: AbortSignal) =>
  apiRequest<{ mensajes: Mensaje[]; leidos?: Leidos }>(`/api/almacen/solicitudes/${id}/mensajes`, { query: { desde }, signal })
export const enviarMensaje = (id: number, texto: string, clienteId: string, con: ConElMensaje) =>
  post<{ mensaje: Mensaje }>(`/api/almacen/solicitudes/${id}/mensajes`, { texto, cliente_id: clienteId, ...con })

export const obtenerClavePush = () => apiRequest<{ public_key: string }>('/api/almacen/push/clave')
export const registrarPush = (subscription: PushSubscriptionJSON) =>
  post<{ ok: boolean }>('/api/almacen/push/suscripcion', subscription)

// Guía de repuestos (2026-12-01): las salidas del kardex en la plantilla que el almacén llenaba a mano.
export interface FilaGuia {
  id: number
  fecha: string
  codigo: string
  sku: string | null // null = repuesto sin SKU (código 100xxx)
  descripcion: string
  cantidad: number
  referencia: string | null // TK7653 / OT2985 / PR317, o el TK escrito en la nota
  motivo: string
  salida: string
  solicitante: string | null
  nota: string | null
}
export interface ClienteGarantias { documento: string; razon_social: string; tecnico: string }
export const listarGuia = (desde: string, hasta: string, signal?: AbortSignal) =>
  apiRequest<{ filas: FilaGuia[] }>('/api/almacen/guia', { query: { desde, hasta }, signal })
/** Hasta 10 referencias por pedido, leídas con el usuario de Garantías de quien exporta (null = no existe). */
export const clientesGarantias = (refs: string[]) =>
  post<{ datos: Record<string, ClienteGarantias | null> }>('/api/almacen/guia/garantias', { refs })
export const descargarGuia = (filas: Record<string, unknown>[]) =>
  descargarBinario('/api/almacen/guia/excel', undefined, 'guia_de_repuestos.xlsx', { filas })

// Sistema de Garantías, solo lectura (2026-11-25). `disponible=false`: apagado o caído, no se muestra nada.
export interface FichaGarantias {
  tipo: 'TK' | 'OT'
  numero: string
  estado: string
  tecnico: string
  sku: string
  producto: string
  marca: string
  cantidad: string
  problema: string
  solucion: string
  fecha: string
  ticket?: string // OT: el TK de origen
  modelo?: string
  ot?: string // TK: la OT ligada
  tipo_solicitud?: string
  tipo_problema?: string
  tipo_solucion?: string
  repuestos?: { codigo: string; descripcion: string; cantidad: string }[]
}
export const consultarGarantias = (tipo: 'TK' | 'OT', numero: string, signal?: AbortSignal) =>
  apiRequest<{ disponible: boolean; motivo?: string; referencia: FichaGarantias | null }>(
    `/api/almacen/garantias/${tipo}/${encodeURIComponent(numero)}`, { signal })
