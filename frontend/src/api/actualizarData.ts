import { apiRequest, apiRequestFull, BASE_URL } from './client'
import type { AuditPreviewResponse } from '../types/api'

export type ClasificacionActualizarData =
  | 'COINCIDENTE_SIN_CAMBIOS'
  | 'COINCIDENTE_CON_CAMBIOS'
  | 'SOLO_EN_BD_PRODUCTOS'
  | 'SOLO_EN_ZK'
  | 'DUPLICADO_EN_BD_PRODUCTOS'
  | 'DUPLICADO_EN_ZK'
  | 'CONFLICTO_DE_NORMALIZACION'
  | 'DATOS_ZK_INCOMPLETOS'
  | 'ERROR_DE_FUENTE'

export type TipoCambio = 'MODIFICADO' | 'NUEVO_VALOR' | 'SIN_CAMBIO'

export interface CampoComparado {
  campo: string
  encabezado: string
  valor_antes: string | null
  valor_despues: string | null
  tipo_cambio: TipoCambio
  hoja_zk: string | null
  encabezado_zk: string | null
  fila_zk: number | null
  bloqueante: boolean
  advertencia: string | null
  seleccionable: boolean
}

export interface ProductoComparado {
  clave: string
  modelo: string | null
  modelo_original: string | null
  sku: string | null
  descripcion: string | null
  clasificacion: ClasificacionActualizarData
  excel_row: number | null
  fila_total_zk: number | null
  fila_sistemas: number | null
  campos: CampoComparado[]
  errores: string[]
  advertencias: string[]
  cambios_seleccionables: number
}

export interface AnalisisResumen {
  total_bd_productos: number
  total_zk_total_zk: number
  total_zk_sistemas: number
  coincidentes_sin_cambios: number
  coincidentes_con_cambios: number
  solo_en_bd_productos: number
  solo_en_zk: number
  duplicados_bd: number
  duplicados_zk: number
  conflictos_normalizacion: number
  datos_zk_incompletos: number
  errores_de_fuente: number
  celdas_con_cambio: number
  celdas_seleccionables: number
  bloqueantes: number
  advertencias: number
  cambios_por_campo: Record<string, number>
}

export interface FuenteEstado {
  ruta_redactada: string
  existe: boolean
  hash_sha256: string | null
  tamano_bytes: number | null
  fecha_modificacion: string | null
}

export interface AnalisisResponse {
  analisis_id: string
  generado_en: string
  usuario: string | null
  entorno: string
  version_algoritmo: string
  excel: FuenteEstado
  zk: FuenteEstado
  resumen: AnalisisResumen
  duracion_ms: number
  solo_lectura: boolean
}

export interface ProductosPage {
  analisis_id: string
  total: number
  offset: number
  limit: number
  items: ProductoComparado[]
}

export interface CampoOrigen {
  campo: string
  hoja_zk: string
  encabezado_zk: string
}

export interface SeleccionProducto {
  clave: string
  campos: string[]
}

export interface CrearPreviewResponse {
  preview_id: string
  analisis_id: string
  productos_seleccionados: number
  celdas_seleccionadas: number
  campos_involucrados: string[]
  auditoria: AuditPreviewResponse
}

/** Secciones de la interfaz. El backend traduce cada una a las
 * clasificaciones que incluye -- nunca se duplica ese mapeo aquí. */
export type SeccionActualizarData =
  | 'cambios'
  | 'sin-cambios'
  | 'solo-bd'
  | 'duplicados'
  | 'conflictos'
  | 'incompletos'
  | 'errores'

export function obtenerCampos() {
  return apiRequest<CampoOrigen[]>('/api/actualizar-data/campos')
}

/** Analizar NUNCA modifica ningún archivo: solo lee BD_PRODUCTOS y ZK. */
export function analizar(usuario?: string) {
  return apiRequest<AnalisisResponse>('/api/actualizar-data/analizar', {
    method: 'POST',
    query: usuario ? { usuario } : undefined,
  })
}

export function obtenerResumen(analisisId: string) {
  return apiRequest<AnalisisResponse>(`/api/actualizar-data/${analisisId}/resumen`)
}

export interface ProductosParams {
  seccion?: SeccionActualizarData
  buscar?: string
  campo?: string
  offset?: number
  limit?: number
}

export function obtenerProductos(analisisId: string, params: ProductosParams = {}) {
  return apiRequest<ProductosPage>(`/api/actualizar-data/${analisisId}/productos`, { query: params })
}

export function obtenerSeleccionables(analisisId: string) {
  return apiRequest<SeleccionProducto[]>(`/api/actualizar-data/${analisisId}/seleccionables`)
}

export async function crearPreview(analisisId: string, usuario: string, seleccion: SeleccionProducto[]) {
  const envelope = await apiRequestFull<CrearPreviewResponse>('/api/actualizar-data/preview', {
    method: 'POST',
    body: { analisis_id: analisisId, usuario, seleccion },
  })
  return {
    data: envelope.data as CrearPreviewResponse,
    expiresAt: String(envelope.metadata.expires_at ?? ''),
  }
}

/** URL de descarga de la auditoría. Es un `<a href>` directo (no fetch) para
 * que el navegador maneje la descarga; por eso necesita la base absoluta. */
export function urlExportar(analisisId: string, seccion?: SeccionActualizarData): string {
  const url = new URL(`/api/actualizar-data/${analisisId}/exportar`, BASE_URL)
  if (seccion) url.searchParams.set('seccion', seccion)
  return url.toString()
}
