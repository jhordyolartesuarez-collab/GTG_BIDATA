// Tipos alineados 1:1 con los modelos Pydantic del backend (ver
// backend/app/core/response.py, models/*.py). El frontend NUNCA recalcula
// AVANCE/VIGENTE/FT.WEB/clasificación híbrida -- solo muestra lo que el
// backend ya calculó.

export interface ApiError {
  codigo: string
  mensaje: string
}

export interface ApiResponse<T> {
  success: boolean
  data: T | null
  errors: ApiError[]
  warnings: string[]
  metadata: Record<string, unknown>
  request_id: string
}

export interface UserPublic {
  username: string
  role: string
}

export interface AuthStatus {
  auth_enabled: boolean
  authenticated: boolean
}

export interface CampoValorItem {
  numero: number
  campo_header: string
  valor_header: string
  campo: string | null
  valor: string | null
}

export interface CaracItem {
  numero: number
  carac_header: string
  valor_header: string | null
  carac: string | null
  valor: string | null
}

export interface Product {
  excel_row: number
  modelo: unknown
  sku: unknown
  descripcion: string | null
  marca: string | null
  codigo_familia: string | null
  familia: string | null
  codigo_subfamilia: string | null
  subfamilia: string | null
  l_negocio: string | null
  orden: unknown
  aplicacion: string | null
  recomendaciones: string | null
  observaciones: string | null
  especificaciones: CampoValorItem[]
  caracteristicas: CaracItem[]
  n_orden: unknown
  avance_actual: string | null
  vigente_actual: string | null
  ft_web_actual: string | null
  columnas_originales: Record<string, unknown>
}

export type TipoBusqueda = 'modelo' | 'sku' | 'auto'
export type TipoCoincidencia = 'MODELO' | 'SKU' | 'MODELO_Y_SKU'

export interface SingleSearchResult {
  encontrado: boolean
  producto: Product | null
  excel_row: number | null
  valor_original: string
  valor_normalizado: string
  tipo_coincidencia: TipoCoincidencia | null
  advertencias: string[]
}

export type EstadoBulkItem =
  | 'ENCONTRADO_POR_MODELO'
  | 'ENCONTRADO_POR_SKU'
  | 'NO_ENCONTRADO'
  | 'DUPLICADO_EN_CONSULTA'
  | 'AMBIGUO'
  | 'ENTRADA_INVALIDA'

export interface BulkSearchItemResult {
  posicion: number
  entrada_original: string
  entrada_normalizada: string
  estado: EstadoBulkItem
  tipo_coincidencia: TipoCoincidencia | null
  producto: Product | null
  mensaje: string | null
}

export interface BulkSearchResponse {
  total_recibido: number
  total_validas: number
  total_encontrado: number
  total_no_encontrado: number
  total_duplicado: number
  total_ambiguo: number
  total_invalida: number
  resultados: BulkSearchItemResult[]
  tiempo_procesamiento_ms: number
}

export interface ProductListItem {
  excel_row: number
  modelo: string
  sku: string
  descripcion: string | null
  marca: string | null
  familia: string | null
  subfamilia: string | null
  l_negocio: string | null
  n_orden: string | null
  avance_actual: string | null
  vigente_actual: string | null
  ft_web_actual: string | null
  tiene_errores_campo_valor: boolean
}

export interface PagedProductList {
  items: ProductListItem[]
  page: number
  page_size: number
  total_items: number
  total_pages: number
}

export interface FacetOptions {
  marcas: string[]
  familias: string[]
  subfamilias: string[]
  lineas_negocio: string[]
}

export interface DashboardSummary {
  total_productos: number
  /** COMPLETO = producto SIN ningún Error Campo/Valor. Misma definición que
   * el backend (dashboard_service), nunca recalculada aquí. */
  productos_completos: number
  /** PENDIENTE = producto CON al menos un Error Campo/Valor. */
  productos_pendientes: number
  ft_web_actual_si: number
  ft_web_actual_no: number
  ft_web_propuesto_si: number
  ft_web_propuesto_no: number
  vigente: number
  descontinuado: number
  vigente_no_determinado: number
  /** Productos ÚNICOS con al menos un error: lo que muestra la tarjeta. */
  productos_con_errores_campo_valor: number
  /** Incidencias totales: solo para el desglose, nunca como tarjeta -- un
   * producto con cinco incidencias sigue siendo un producto. */
  total_incidencias_campo_valor: number
  pendientes_aplicacion: number
  pendientes_recomendaciones: number
  pendientes_observaciones: number
  pendientes_accesorios: number
  pendientes_medidas: number
  pendientes_peso: number
  pendientes_empaque: number
}

export interface GroupBreakdown {
  nombre: string
  total: number
  completos: number
  pendientes: number
  porcentaje_completo: number
  porcentaje_pendiente: number
}

export interface CampoValorIncidencia {
  tipo: string
  numero_pareja: number | null
  columna_campo: string | null
  columna_valor: string | null
  mensaje: string
}

export interface ProductoConErroresCampoValor {
  modelo: string
  sku: string
  excel_row: number
  descripcion: string | null
  marca: string | null
  familia: string | null
  l_negocio: string | null
  cantidad_incidencias: number
  tipos: string[]
  incidencias: CampoValorIncidencia[]
}

export interface CampoValorDetalle {
  total_productos_afectados: number
  total_incidencias: number
  por_tipo: Record<string, number>
  productos: ProductoConErroresCampoValor[]
  tipo_filtrado: string | null
}

export interface DashboardMetadata {
  /** true = estos datos son de una versión ANTERIOR del Excel: válidos y
   * coherentes, pero ya no reflejan el último estado. */
  stale?: boolean
  /** true = hay un recálculo en curso en el servidor. */
  actualizando?: boolean
  /** true = la respuesta vino de la caché en disco (arranque en frío). */
  persistido?: boolean
  generated_at: string
  calc_ms: number
  cached: boolean
  xlsm_fingerprint: string
  zk_fingerprint: string
}

export interface DashboardComplete {
  summary: DashboardSummary
  por_marca: GroupBreakdown[]
  por_familia: GroupBreakdown[]
  por_subfamilia: GroupBreakdown[]
  por_linea_negocio: GroupBreakdown[]
  metadata: DashboardMetadata
}

export type TipoCambio = 'SIN_CAMBIO' | 'MODIFICADO' | 'BORRADO' | 'NUEVO_VALOR'
export type ClasificacionHibrida =
  'EXISTENTE' | 'NUEVO' | 'CONFLICTIVO' | 'DUPLICADO_EN_CARGA' | 'INVALIDO' | 'SIN_CAMBIOS'
export type Modo = 'EDIT' | 'ADD' | 'HYBRID'

export interface ColumnChange {
  columna: string
  encabezado: string
  valor_anterior: string | null
  valor_propuesto: string | null
  tipo_cambio: TipoCambio
  calculado: boolean
  editable: boolean
}

export interface ProductAuditDetail {
  indice_original: number
  modelo: string | null
  sku: string | null
  clasificacion: ClasificacionHibrida
  excel_row: number | null
  n_orden_actual: string | null
  n_orden_propuesto: string | null
  cambios: ColumnChange[]
  errores: string[]
  advertencias: string[]
  avance_actual: string | null
  avance_propuesto: string | null
  vigente_actual: string | null
  vigente_propuesto: string | null
  ft_web_actual: string | null
  ft_web_propuesto: string | null
  puede_guardarse: boolean
}

export interface AuditPreviewSummary {
  total_recibidos: number
  nuevos: number
  existentes: number
  modificados: number
  sin_cambios: number
  conflictivos: number
  duplicados: number
  invalidos: number
  bloqueantes: number
  advertencias: number
  celdas_modificadas: number
  celdas_borradas: number
  celdas_nuevas: number
  puede_guardarse: boolean
}

export interface OperationManifest {
  operation_id: string
  batch_id: string
  timestamp: string
  user: string
  mode: Modo
  products_received: number
  products_new: number
  products_updated: number
  products_invalid: number
  cells_changed: number
  cells_deleted: number
  validation_result: string
  status: 'PREVIEW'
  error: string | null
}

export interface AuditPreviewResponse {
  modo: Modo
  resumen: AuditPreviewSummary
  detalle: ProductAuditDetail[]
  manifest: OperationManifest
}

export type OperationStatus =
  | 'PREVIEW_CREATED'
  | 'PREVIEW_VALID'
  | 'PREVIEW_EXPIRED'
  | 'VALIDATION_FAILED'
  | 'WAITING_FOR_LOCK'
  | 'LOCK_ACQUIRED'
  | 'SOURCE_CHANGED'
  | 'CONCURRENT_SOURCE_CHANGE'
  | 'BACKUP_CREATED'
  | 'TEMP_CREATED'
  | 'XML_WRITTEN'
  | 'TEMP_VERIFIED'
  | 'TEMP_VERIFICATION_FAILED'
  | 'READY_TO_REPLACE'
  | 'REPLACE_DISABLED'
  | 'REPLACED'
  | 'POST_VALIDATION_PASSED'
  | 'COMPLETED'
  | 'ROLLED_BACK'
  | 'FAILED'

export interface StateTransition {
  estado: OperationStatus
  timestamp: string
  detalle: string | null
}

export interface SafeSaveResult {
  success: boolean
  operation_id: string
  preview_id: string
  status: OperationStatus
  dry_run: boolean
  write_enabled: boolean
  original_modified: boolean
  backup_created: boolean
  temporary_created: boolean
  temporary_verified: boolean
  replacement_performed: boolean
  rollback_performed: boolean
  data: Record<string, unknown>
  errors: string[]
  warnings: string[]
  transitions: StateTransition[]
  started_at: string
  finished_at: string | null
}

export interface OperationSummary {
  operation_id: string
  batch_id: string | null
  preview_id: string | null
  usuario: string
  modo: string
  inicio: string
  fin: string | null
  estado: string
  altas: number
  actualizaciones: number
  sin_cambios: number
  bloqueados: number
  celdas_modificadas: number
  celdas_borradas: number
  dry_run: boolean
  write_enabled: boolean
  replacement_performed: boolean
  rollback_performed: boolean
  error: string | null
}

export interface PagedOperations {
  items: OperationSummary[]
  page: number
  page_size: number
  total_items: number
  total_pages: number
}

export interface OperationEvent {
  estado: string
  timestamp: string
  detalle: unknown
}

export interface ProductChangeEntry {
  modelo: string | null
  sku: string | null
  fila: number | null
  columna: string | null
  encabezado: string | null
  valor_anterior: string | null
  valor_nuevo: string | null
  tipo_cambio: string | null
  calculado: boolean
  timestamp: string
}

export interface OperationDetail {
  operacion: OperationSummary
  eventos: OperationEvent[]
  cambios: ProductChangeEntry[]
  errores: string[]
  advertencias: string[]
}

export interface SourceStatus {
  nombre_archivo: string
  disponible: boolean
  bloqueado_por_otro_proceso: boolean | null
  fecha_modificacion: string | null
  hash_prefijo: string | null
}

export interface WorkbookMetadata {
  archivo: string
  hoja_maestra: string
  cantidad_productos: number
  cantidad_columnas: number
  /** Encabezados reales de BD_PRODUCTOS en el orden real de Excel (A:CL) --
   * fuente única de verdad para el orden de columnas de ProductExcelGrid. */
  encabezados: string[]
  tabla_detectada: string | null
  fecha_modificacion: string
  tamano_bytes: number
  hash_sha256: string
  integridad_ok: boolean
}

export interface TechnicalStatus {
  backend_disponible: boolean
  version_backend: string
  excel_principal: SourceStatus
  excel_zk: SourceStatus
  modo_solo_lectura: boolean
  write_enabled: boolean
  allow_original_replacement: boolean
  dry_run: boolean
  commit_habilitado: boolean
  cache_bd_productos_activa: boolean
  cache_zk_activa: boolean
  locks_activos: number
  ultima_operacion: string | null
  ultima_operacion_estado: string | null
}
