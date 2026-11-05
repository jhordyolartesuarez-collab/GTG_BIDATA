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

/** Clave presente en TOTAL_ZK y ausente de BD_PRODUCTOS: no hay fila que
 * actualizar, solo lectura. Para darla de alta existe «Alta desde ZK». */
export interface SoloEnZkItem {
  clave: string
  sku: string | null
  descripcion: string | null
}

export interface SoloEnZkPage {
  analisis_id: string
  total: number
  offset: number
  limit: number
  items: SoloEnZkItem[]
}

export interface SoloEnZkParams {
  buscar?: string
  offset?: number
  limit?: number
}

export function obtenerSoloEnZk(analisisId: string, params: SoloEnZkParams = {}) {
  return apiRequest<SoloEnZkPage>(`/api/actualizar-data/${analisisId}/solo-en-zk`, { query: params })
}

/** Mismos filtros que `obtenerProductos`: sin ellos, todo el análisis. */
export function obtenerSeleccionables(
  analisisId: string,
  filtros: { seccion?: string; buscar?: string; campo?: string } = {},
) {
  return apiRequest<SeleccionProducto[]>(`/api/actualizar-data/${analisisId}/seleccionables`, { query: filtros })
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

// --------------------------------------------------------------------------
// Modos del plan, filtros y plan inmutable (Fase 4)
// --------------------------------------------------------------------------

export type ModoPlan = 'SOLO_CAMBIOS_SUSTANTIVOS' | 'SOLO_NORMALIZACIONES' | 'CAMBIOS_Y_NORMALIZACIONES'

export interface ModoResumen {
  modo: ModoPlan
  productos: number
  celdas: number
  campos: string[]
  advertencia: string | null
}

export interface CeldaCandidata {
  clave: string
  modelo: string
  sku: string | null
  excel_row: number | null
  campo: string
  valor_actual: string | null
  valor_propuesto: string | null
  clasificacion: string
  politica_vacio: string
  incluida: boolean
  motivo_exclusion: string | null
}

export interface CandidatasPage {
  analisis_id: string
  modo: ModoPlan
  total: number
  offset: number
  limit: number
  items: CeldaCandidata[]
}

export interface CandidatasParams {
  modo?: ModoPlan
  clasificacion?: string
  campo?: string
  marca?: string
  familia?: string
  subfamilia?: string
  lnegocio?: string
  cambio_sustantivo?: boolean
  normalizacion?: boolean
  destino_vacio?: boolean
  incluido?: boolean
  excluidos?: string
  offset?: number
  limit?: number
}

export function obtenerModos(analisisId: string) {
  return apiRequest<ModoResumen[]>(`/api/actualizar-data/${analisisId}/modos`)
}

export function obtenerCandidatas(analisisId: string, params: CandidatasParams = {}) {
  return apiRequest<CandidatasPage>(`/api/actualizar-data/${analisisId}/candidatas`, { query: params })
}

export interface PlanInmutable {
  plan_id: string
  analisis_id: string
  usuario: string
  creado_at: string
  modo: ModoPlan
  source_hash: string
  zk_hash: string
  rules_version: string
  code_version: string
  productos: number
  celdas: number
  excluidas: number
  plan_fingerprint: string
}

export function crearPlan(analisisId: string, usuario: string, modo: ModoPlan, excluidos: string[] = []) {
  return apiRequest<PlanInmutable>(`/api/actualizar-data/${analisisId}/plan`, {
    method: 'POST',
    body: { usuario, modo, excluidos },
  })
}

export function obtenerPlan(planId: string) {
  return apiRequest<PlanInmutable>(`/api/actualizar-data/plan/${planId}`)
}

export interface CeldaRevalidada {
  clave: string
  modelo: string
  campo: string
  excel_row: number
  valor_al_auditar: string | null
  valor_productivo: string | null
  valor_propuesto: string | null
  clasificacion: string
  bloqueante: boolean
  incluida: boolean
}

export interface Revalidacion {
  plan_id: string
  fuente_cambio: boolean
  zk_cambio: boolean
  procedencia: Record<string, unknown>[]
  celdas: CeldaRevalidada[]
  productos_desaparecidos: string[]
  bloqueantes: number
  aplicables: number
  puede_continuar: boolean
}

export function revalidarPlan(planId: string) {
  return apiRequest<Revalidacion>(`/api/actualizar-data/plan/${planId}/revalidar`, { method: 'POST' })
}

// --------------------------------------------------------------------------
// Dry-run AISLADO por modo (Fase 5). Corre sobre una copia descartable del
// XLSM, nunca sobre el productivo -- no hay ningun endpoint de commit aquí.
// --------------------------------------------------------------------------

export type ResultadoDryRun = 'OK' | 'BLOQUEADO' | 'SIN_CAMBIOS_APLICABLES' | 'INVARIANTE_ROTA'

export interface CeldaAplicadaDryRun {
  clave: string
  campo: string
}

export interface DryRunResultado {
  operation_id: string
  plan_id: string
  modo: ModoPlan
  usuario: string
  creado_at: string
  hash_inicial: string
  hash_final: string | null
  procedencia: Record<string, unknown>[]
  productos_incluidos: number
  productos_excluidos: number
  celdas_previstas: number
  celdas_escritas: number
  celdas_omitidas: number
  conflictos: number
  cambios_sustantivos: number
  normalizaciones: number
  invariantes: Record<string, boolean>
  invariantes_fallos: string[]
  resultado: ResultadoDryRun
  duracion_ms: number
  memoria_pico_kb: number
  celdas_aplicadas: CeldaAplicadaDryRun[]
}

export function ejecutarDryRun(planId: string, usuario: string) {
  return apiRequest<DryRunResultado>(`/api/actualizar-data/plan/${planId}/dry-run`, {
    method: 'POST',
    body: { usuario },
  })
}

export function listarDryRuns(planId: string) {
  return apiRequest<DryRunResultado[]>(`/api/actualizar-data/plan/${planId}/dry-runs`)
}

export function obtenerDryRun(operationId: string) {
  return apiRequest<DryRunResultado>(`/api/actualizar-data/dry-run/${operationId}`)
}
