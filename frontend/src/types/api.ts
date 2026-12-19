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
  /** Contraseña temporal: hay que cambiarla antes de usar el sistema (el backend rechaza todo lo demás). */
  debe_cambiar_password?: boolean
  /** Permisos funcionales (p. ej. AUTORIDAD_CASOS): autoridades dentro de una función, no un rol. */
  permisos?: string[]
  /** «Ver como»: el administrador está mirando con este rol, sin guardar (features/auth/verComo.ts). */
  viendo_como?: string | null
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

// ALTA DESDE ZK: espejo de backend/app/models/add_from_zk.py -- ver
// backend/app/services/add_from_zk_service.py para las reglas de cada caso.
export type ClasificacionIdentidadZK =
  | 'EXISTE_EN_BD'
  | 'SOLO_EN_ZK_COINCIDENCIA_UNICA'
  | 'NO_EXISTE_EN_BD_NI_ZK'
  | 'MODELO_AMBIGUO_EN_ZK'
  | 'SKU_AMBIGUO_EN_ZK'
  | 'MODELO_Y_SKU_APUNTAN_A_REGISTROS_DISTINTOS'
  | 'IDENTIDAD_INCOMPLETA'
  | 'ZK_NO_DISPONIBLE'

export interface ZKCandidatoIdentidad {
  sku: string | null
  descripcion: string | null
}

export interface ZKIdentidadResultado {
  clasificacion: ClasificacionIdentidadZK
  mensaje: string
  /** Los 9 campos confiables de ZK (modelo, sku, descripcion, marca,
   * codigo_familia, familia, codigo_subfamilia, subfamilia, lnegocio, orden),
   * solo presentes cuando `clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA'`. */
  datos: Record<string, string | null> | null
  total_coincidencias: number | null
  /** Presente solo cuando `clasificacion === 'MODELO_AMBIGUO_EN_ZK'` y cada
   * fila duplicada tiene su propio SKU distinguible: una entrada por
   * coincidencia para ofrecer un selector -- elegir una repite la búsqueda
   * por ese SKU, que el backend resuelve a su fila exacta. */
  candidatos?: ZKCandidatoIdentidad[] | null
}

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
  /** Solo presente cuando `estado === 'NO_ENCONTRADO'`: distingue "no existe
   * en ningún lado" de "existe solo en ZK, se puede crear desde ahí". */
  zk?: ZKIdentidadResultado | null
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
  /** Ids del catálogo de pendientes que cumple este producto (ver
   * GET /api/dashboard/filtros). La regla vive en el backend; aquí solo se
   * muestran. */
  banderas: string[]
}

/** Una entrada del catálogo de filtros de pendientes. `tooltip` es la
 * definición oficial de la regla: se muestra tal cual, nunca se reescribe. */
export interface PendingFilterDef {
  id: string
  etiqueta: string
  tooltip: string
  severidad: 'error' | 'advertencia' | 'estado'
  /** Dónde le toca salir: 'seccion' (Pendientes por sección), 'campo_valor'
   * (ya tiene su desglose propio) o 'estado' (ya tiene su tarjeta). */
  grupo: 'seccion' | 'campo_valor' | 'estado'
  alias_de: string | null
  /** `id` del input del editor donde se corrige; null si no se corrige a mano. */
  campo_editor?: string | null
}

export interface GroupPending {
  nombre: string
  total: number
  pendientes: Record<string, number>
}

export interface PendingByGroup {
  agrupacion: string
  grupos: GroupPending[]
  metadata: DashboardMetadata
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
  /** Catálogo COMPLETO de banderas (id -> productos que la cumplen), el mismo
   * que filtra el listado. Los siete campos de arriba son una copia de estas
   * mismas cifras, no un segundo cálculo. */
  pendientes: Record<string, number>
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
  /** Existente bloqueado solo por Campo/Valor: se guarda con REVISADO. */
  bloqueado_solo_por_campo_valor?: boolean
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
  /** Lo único que impide guardar es Campo/Valor en existentes: pedir REVISADO. */
  requiere_revision?: boolean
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
  | 'FILE_IN_USE'
  | 'MAINTENANCE_LOCK'
  | 'MAINTENANCE_RELEASED'
  | 'BLOCKED_FOR_MAINTENANCE'
  | 'UNCERTAIN_REQUIRES_RECONCILIATION'
  | 'BLOCKED_PENDING_RECONCILIATION'
  | 'RECONCILED'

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

export interface OperationDiagnostic {
  codigo: string
  titulo: string
  mensaje: string
  que_no_ocurrio: string
  severidad: 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL'
  recuperable: boolean
  reintento_permitido: boolean
  requiere_conciliacion: boolean
  accion_recomendada: string
  fuente_pudo_cambiar: boolean
  pasos: string[]
  referencia_soporte: string
}

export interface OperationDetail {
  operacion: OperationSummary
  eventos: OperationEvent[]
  cambios: ProductChangeEntry[]
  /** Mensajes técnicos crudos: incluyen rutas del servidor y textos de
   * excepción. NO se renderizan en la interfaz -- usar `diagnostico`. */
  errores: string[]
  advertencias: string[]
  diagnostico: OperationDiagnostic | null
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

// --- Centro de conciliación administrativa (fase 2026-08-24) --------------
// Espejo de app/models/reconciliation.py. Ningún campo de estos tipos
// contiene una ruta del servidor: el archivo viaja como `alias` (su nombre) y
// los hashes vienen recortados a 12 caracteres desde el backend.

export type Classification =
  | 'APPLIED_AND_VERIFIED'
  | 'NOT_APPLIED_SOURCE_INTACT'
  | 'ROLLBACK_VERIFIED'
  | 'APPLIED_WITH_POST_ERROR'
  | 'INDETERMINATE'

export type ResolutionAction =
  | 'CERRAR_COMO_NO_APLICADA'
  | 'CONCILIAR_COMO_APLICADA'
  | 'CONFIRMAR_ROLLBACK'
  | 'MANTENER_BLOQUEADA'

export type TriState = 'SI' | 'NO' | 'INDETERMINADO'

export interface FileEvidence {
  alias: string
  disponible: boolean
  hash_corto: string | null
  tamano_bytes: number | null
  fecha_modificacion: string | null
  paquete_valido: boolean | null
  estado_disponibilidad: string | null
  nota: string | null
}

export interface CellComparison {
  modelo: string | null
  sku: string | null
  fila: number | null
  columna: string | null
  encabezado: string | null
  valor_anterior: string | null
  valor_esperado: string | null
  valor_encontrado: string | null
  resultado: 'APLICADA' | 'NO_APLICADA' | 'DIVERGENTE' | 'NO_VERIFICABLE'
}

export interface DiagnosisEvidence {
  source_matches_before: boolean | null
  source_matches_expected_after: boolean | null
  source_matches_backup: boolean | null
  source_matches_temp: boolean | null
  expected_cells_match: boolean | null
  unexpected_cells_found: boolean | null
  package_valid: boolean | null
  backup_valid: boolean | null
  temp_valid: boolean | null
  source_accessible: boolean
  source_locked: boolean
  source_modified_by_third_party: boolean | null
  evidence_complete: boolean
}

export interface ReconciliationDiagnosis {
  operation_id: string
  operation_id_corto: string
  referencia_soporte: string
  batch_id: string | null
  preview_id: string | null
  usuario: string | null
  modo: string | null
  inicio: string | null
  fin: string | null
  estado_actual: string
  ultima_transicion: string | null
  transiciones: { estado: string; timestamp: string }[]
  archivo_alias: string
  reemplazo_registrado: TriState
  rollback_registrado: TriState
  fuente: FileEvidence
  respaldo: FileEvidence | null
  temporal: FileEvidence | null
  evidencia_preservada: FileEvidence | null
  zk: FileEvidence | null
  celdas: CellComparison[]
  celdas_esperadas: number
  celdas_aplicadas: number
  celdas_no_aplicadas: number
  celdas_divergentes: number
  clasificacion: Classification
  confidence_level: 'ALTA' | 'MEDIA' | 'BAJA'
  evidencia: DiagnosisEvidence
  explicacion: string
  riesgos: string[]
  recommended_action: ResolutionAction
  blocking_reasons: string[]
  evidence_summary: string[]
  ya_conciliada: boolean
  diagnosticado_en: string
}

export interface PendingOperationCard {
  operation_id: string
  operation_id_corto: string
  fecha: string | null
  usuario: string | null
  modo: string | null
  estado: string
  ultima_transicion: string | null
  archivo_alias: string
  reemplazo_registrado: TriState
  rollback_registrado: TriState
  respaldo_disponible: boolean
  temporal_disponible: boolean
  celdas_previstas: number
  es_bloqueante: boolean
  ya_conciliada: boolean
}

export interface PendingOperationsResponse {
  pendientes: PendingOperationCard[]
  conciliadas_recientes: PendingOperationCard[]
  bloqueo_activo: boolean
  operacion_bloqueante: string | null
  archivo_alias: string
  /** Bloqueo de MANTENIMIENTO, independiente del de reconciliación. */
  mantenimiento_activo: boolean
  mantenimiento_mensaje: string | null
}

export interface ReauthResponse {
  token: string
  expira_en_segundos: number
  operation_id: string
}

export interface ResolveResponse {
  reconciliation_id: string
  operation_id: string
  clasificacion_final: Classification
  accion: ResolutionAction
  bloqueo_liberado: boolean
  preview_invalidado: boolean
  requiere_nueva_auditoria: boolean
  mensaje: string
}

export interface AvailabilityResponse {
  disponible: boolean
  estado: string
  archivo_alias: string
  codigo_error: string | null
  titulo: string | null
  mensaje: string | null
  que_no_ocurrio: string | null
  accion_recomendada: string | null
  pasos: string[]
  reconciliacion_requerida: boolean
  fuente_sin_cambios: boolean | null
  preview_vigente: boolean | null
  bloqueo_pendiente: boolean
}

// --------------------------------------------------------------------------
// Migración global de columnas calculadas CJ/CK/CL (fase 2026-08-24)
// --------------------------------------------------------------------------

/** Estado de una operación GLOBAL_CALCULATED_COLUMNS_MIGRATION. En esta fase
 * el backend no expone ningún camino hacia READY_TO_COMMIT/REPLACED/COMPLETED:
 * se declaran aquí solo para poder mostrarlos si un historial antiguo los
 * trajera, nunca para ofrecerlos como acción. */
export type GlobalMigrationState =
  | 'AUDIT_STARTED'
  | 'AUDIT_COMPLETED'
  | 'PLAN_CREATED'
  | 'BLOCKED'
  | 'TEMP_CREATED'
  | 'VALUES_WRITTEN'
  | 'TEMP_VERIFIED'
  | 'READY_FOR_MANUAL_VALIDATION'
  | 'SOURCE_CHANGED'
  | 'ZK_CHANGED'
  | 'RECONCILIATION_REQUIRED'
  | 'FAILED'

export type GlobalMigrationFilter =
  | 'todos'
  | 'coinciden'
  | 'cambiaran'
  | 'bloqueados'
  | 'no_encontrados_zk'
  | 'errores_campo_valor'
  | 'ya_migrados'
  | 'advertencias'

export interface GlobalMigrationCell {
  tipo: string
  clase: string
  naturaleza: string
  actual: string | null
  propuesto: string | null
}

export interface GlobalMigrationRow {
  fila: number
  modelo: string | null
  sku: string | null
  n_orden: string | null
  l_negocio: string | null
  clasificacion: string
  zk: string
  celdas: Record<string, GlobalMigrationCell>
  errores: string[]
  advertencias: string[]
}

export interface GlobalMigrationRowsPage {
  operation_id: string
  filtro: string
  total: number
  pagina: number
  por_pagina: number
  filas: GlobalMigrationRow[]
}

export interface GlobalMigrationSummary {
  total_productos?: number
  rango_migrado?: string
  columnas?: Record<string, string>
  tabla?: { nombre: string; ref: string }
  hojas?: string[]
  columnas_totales?: number
  tipos_actuales?: Record<string, Record<string, number>>
  clasificacion_celdas?: Record<string, Record<string, number>>
  naturaleza_diferencias?: Record<string, Record<string, number>>
  valores_propuestos?: Record<string, Record<string, number>>
  inventario_formulas_antes?: {
    formulas_por_columna?: Record<string, number>
    formulas_totales?: number
    grupos_compartidos?: number
    grupos_sin_maestra?: string[]
  }
  clasificacion_filas?: Record<string, number>
  filas_aptas?: number
  filas_bloqueadas?: number
  filas_ya_migradas?: number
  filas_que_cambiaran?: number
  modelos_no_encontrados_en_zk?: number
  modelos_ambiguos_en_zk?: number
  lineas_de_negocio?: Record<string, number>
  lineas_de_negocio_inesperadas?: Record<string, number>
  productos_sin_especificaciones?: number
  errores_campo_valor?: number
  diferencias_por_regla_mejorada?: number
  estructura_problemas?: string[]
  grupos_compartidos_cruzados?: string[]
  version_reglas?: string
  rendimiento_ms?: Record<string, number>
}

export interface GlobalMigrationEvent {
  timestamp: string
  estado: string
  detalle: Record<string, unknown> | null
}

export interface GlobalMigrationStatus {
  operation_id: string
  estado: GlobalMigrationState | string
  modo: string
  usuario: string | null
  inicio: string | null
  fin: string | null
  /** Solo el NOMBRE del archivo -- el backend nunca envía la ruta del servidor. */
  archivo_origen: string
  archivo_candidato: string | null
  hash_origen_corto: string | null
  hash_zk_corto: string | null
  hash_candidato_corto: string | null
  produccion_modificada: boolean
  commit_productivo_disponible: boolean
  listo_para_validacion_manual: boolean
  resumen: GlobalMigrationSummary
  verificacion: {
    passed: boolean | null
    fallos: string[]
    advertencias: string[]
    comparacion_celdas: {
      celdas_distintas_en_rango_migrado?: number
      filas_afectadas?: number
      total_celdas_distintas_fuera_del_rango?: number
    }
    comparacion_componentes: {
      identicas?: number
      modificadas?: string[]
      eliminadas?: string[]
      agregadas?: string[]
    }
  }
  eventos: GlobalMigrationEvent[]
  bloqueos: string[]
  reportes: string[]
}

export interface GlobalMigrationListItem {
  operation_id: string
  usuario: string | null
  inicio: string | null
  fin: string | null
  estado: string
  productos: number
  cambian: number
  sin_cambio: number
  bloqueadas: number
  archivo_candidato: string | null
}

export interface GlobalMigrationList {
  operaciones: GlobalMigrationListItem[]
  bloqueos: string[]
  commit_productivo_disponible: boolean
  version_reglas: string
  version_codigo: string
}

// --- Reimportación XLSX y comparación de tres vías (fase 2026-08-26) ------
// Espejo de backend/app/models/import_xlsx.py. Las clasificaciones NO se
// redefinen aquí con otra lógica: el backend clasifica y el frontend pinta.

export type ClasificacionCelda =
  | 'NO_CHANGE'
  | 'USER_CHANGED_SOURCE_UNCHANGED'
  | 'USER_CHANGED_SOURCE_CHANGED_SAME_VALUE'
  | 'USER_CHANGED_SOURCE_CHANGED_DIFFERENT'
  | 'USER_CLEARED_SOURCE_UNCHANGED'
  | 'USER_CLEARED_SOURCE_CHANGED'
  | 'SOURCE_CHANGED_USER_UNCHANGED'
  | 'SOURCE_PRODUCT_MISSING'
  | 'IDENTITY_CHANGED'
  | 'ROW_MOVED'
  | 'CALCULADAS_IGNORADAS'
  | 'USER_CLEARED_SIN_EVIDENCIA'
  | 'USER_CHANGED_SIN_EVIDENCIA'

export type DecisionCelda =
  | 'PENDIENTE'
  | 'ACEPTAR_IMPORTADO'
  | 'CONSERVAR_PRODUCTIVO'
  | 'RESTAURAR_ORIGINAL'
  | 'CONFIRMAR_BORRADO'
  | 'CORREGIR'

export type OrigenValor =
  | 'IMPORTADO'
  | 'PRODUCTIVO'
  | 'ORIGINAL_EXPORTADO'
  | 'CORRECCION_MANUAL'
  | 'SIN_RESOLVER'

export interface CeldaComparada {
  columna: string
  encabezado: string
  /** A -- valor exportado originalmente. */
  exportado_original: string | null
  /** B -- valor productivo actual. */
  productivo_actual: string | null
  /** C -- valor importado. */
  importado: string | null
  propuesto_final: string | null
  clasificacion: ClasificacionCelda
  decision: DecisionCelda
  origen: OrigenValor
  requiere_decision: boolean
  bloqueante: boolean
  calculada: boolean
  valor_confiable: string | null
}

export interface FilaComparada {
  posicion: number
  indice: number
  modelo: string | null
  sku: string | null
  modelo_exportado: string | null
  sku_exportado: string | null
  excel_row: number | null
  excel_row_exportada: number | null
  clasificacion: string
  celdas: CeldaComparada[]
  celdas_sin_cambio: number
  errores: string[]
  advertencias: string[]
  bloqueante: boolean
  requiere_resolucion: 'IDENTIDAD' | 'PRODUCTO_AUSENTE' | null
  fila_propuesta: Record<string, string | null>
}

export interface ManifiestoImportacion {
  contexto: 'EXPORTACION_VERIFICADA' | 'EXPORTACION_REGISTRADA' | 'SIN_EXPORTACION'
  estado_firma: 'VALIDA' | 'INVALIDA' | 'AUSENTE'
  export_id: string | null
  export_encontrado: boolean
  export_estado: string | null
  exportado_por: string | null
  exportado_en: string | null
  total_rows_declarado: number | null
  rules_version: string | null
  schema_version: string | null
  metadata_discrepante: boolean
  detalles_discrepancia: string[]
  encabezados_coinciden: boolean
  fuente_obsoleta: boolean
  zk_cambiado: boolean
  operaciones_desde_la_exportacion: {
    operation_id: string
    usuario: string | null
    modo: string | null
    fin: string | null
    celdas_modificadas: number | null
    celdas_borradas: number | null
  }[]
  procedencia_reconstruida: boolean
}

export interface ResumenImportacion {
  filas_leidas: number
  filas_vacias: number
  productos_existentes: number
  productos_nuevos: number
  filas_bloqueantes: number
  celdas_comparadas: number
  celdas_sin_cambio: number
  celdas_a_aplicar: number
  celdas_borrado_propuesto: number
  celdas_conflicto: number
  celdas_pendientes: number
  celdas_calculadas_ignoradas: number
  encabezados_desconocidos: string[]
  encabezados_faltantes: string[]
  puede_continuar: boolean
}

export interface ImportAnalysis {
  manifiesto: ManifiestoImportacion
  resumen: ResumenImportacion
  filas: FilaComparada[]
  advertencias: string[]
}

// --- Ficha técnica TOGroup + Copilot (fase 2026-09-02) --------------------
// Espejo de backend/app/models/togroup_pipeline.py. Feature aislada de
// BD_PRODUCTOS/XLSM/ZK.

export type TogroupBatchEstadoLote =
  | 'CREANDO'
  | 'RESOLVIENDO'
  | 'SCRAPEANDO'
  | 'ESPERANDO_COPILOT'
  | 'COMPLETADO'
  | 'ERROR'
  | 'CANCELADO'
  | 'INTERRUMPIDO'

export type TogroupItemEstado =
  | 'NO_ENCONTRADO'
  | 'PENDIENTE'
  | 'SCRAPEANDO'
  | 'ESPERANDO_COPILOT'
  | 'ENVIANDO_COPILOT'
  | 'PROCESANDO_COPILOT'
  | 'ESPERANDO_AUDITORIA'
  | 'LISTA_PARA_REANUDAR'
  | 'LISTO'
  | 'ERROR'
  | 'ERROR_REQUIERE_REVISION'
  | 'INTERRUMPIDO'

export type TogroupModoLote = 'modelos' | 'packing'

export interface TogroupBatchItem {
  codigo_ingresado: string
  modelo_resuelto: string | null
  estado: TogroupItemEstado
  /** Fase 2B.1 -- derivados de `estado`, nunca ambiguos entre scraping y Copilot. */
  estado_scraping: string
  estado_copilot: string
  sku_ingresado: string | null
  descripcion: string | null
  especificaciones: string | null
  aplicacion: string | null
  recomendacion: string | null
  observacion: string | null
  accesorios: string | null
  empaque: string | null
  medida: string | null
  peso: string | null
  pregunta_auditoria: string | null
  observacion_resolucion: string | null
  /** Fase 2A -- fuentes/prompt determinísticos ya construidos para este item. */
  prompt_preparado: boolean
  prompt_version: string | null
  preparado_en: string | null
  /** Fase 2B -- bridge Selenium de Copilot. */
  respuesta_cruda_copilot: string | null
  perfil_copilot: string | null
  copilot_chat_url: string | null
  copilot_intentos: number
  copilot_enviado_en: string | null
  copilot_respondido_en: string | null
  copilot_error: string | null
  /** Fase 2B.1. */
  normalizacion_reasoning_aplicada: boolean
  /** Fase 2B.3. */
  normalizacion_etiquetas_aplicada: boolean
  copilot_queue_enabled: boolean
  copilot_queued_at: string | null
  /** Fase 2B.2 -- PRESENCIA del token de ejecución, nunca su valor: si es
   * true, este item ya salió a Copilot y no se puede reenviar ni re-preparar. */
  copilot_envio_registrado: boolean
  auditorias: TogroupItemAuditoria[]
}

export interface TogroupItemAuditoria {
  id: number
  pregunta: string
  respuesta: string | null
  preguntado_en: string
  respondido_en: string | null
  estado: 'PENDIENTE' | 'RESPONDIDA'
}

export interface TogroupFuenteArchivo {
  encontrada: boolean
  nombre_archivo: string | null
  /** Relativa a BASURA_UI -- nunca una ruta absoluta del servidor. */
  ruta_relativa: string | null
  observacion: string
  /** Fase 2B.1 -- procedencia visible en la grilla. */
  tipo: string | null
  tamano_bytes: number | null
  /** Solo manual. */
  cantidad_paginas?: number | null
  regla_seleccion: string | null
  /** Fase 2B.2 -- identidad verificable del archivo. La interfaz muestra
   * SOLO un prefijo; nunca el hash completo por defecto. */
  sha256?: string | null
}

export interface TogroupFuenteTexto {
  encontrado: boolean
  archivo_origen: string | null
  hoja: string | null
  modelo_usado: string
  cantidad_lineas: number
}

export interface TogroupFuenteDescripcion {
  encontrada: boolean
  origen: string
  campo: string
  valor: string | null
}

export interface TogroupFuenteMedidaPeso {
  archivo_origen: string | null
  columna: string
  valor: string | null
}

export interface TogroupFuentePrompt {
  version: string
  preparado_en: string
}

export interface TogroupFuentes {
  modelo: string
  sku_ingresado: string | null
  descripcion: string | null
  especificaciones: string[]
  medida: string | null
  peso: string | null
  imagen: TogroupFuenteArchivo
  manual: TogroupFuenteArchivo
  observaciones: string[]
  /** Fase 2B.1 -- procedencia detallada. */
  texto_tecnico?: TogroupFuenteTexto
  descripcion_fuente?: TogroupFuenteDescripcion
  medida_fuente?: TogroupFuenteMedidaPeso
  peso_fuente?: TogroupFuenteMedidaPeso
  prompt?: TogroupFuentePrompt
}

export interface TogroupFuentesResponse {
  fuentes: TogroupFuentes
  prompt_version: string
  preparado_en: string
}

export interface TogroupPromptResponse {
  prompt: string
  prompt_version: string
  preparado_en: string
  fuentes: TogroupFuentes
}

/** Fase 2026-09-03: plantilla de prompt editable desde la interfaz
 * (version="custom"). Nunca sobrescribe TEMPLATE_V1/V2/V3. */
export interface TogroupPlantillaPersonalizada {
  texto: string
  actualizado_at: string | null
  actualizado_por: string | null
  personalizada: boolean
}

/** Fase 2026-09-07: ruta configurable del Excel de packings
 * (`packings.source_excel` de config.json). Nunca copia el archivo. */
export interface TogroupPackingRuta {
  ruta: string | null
  existe: boolean
  /** De cuándo es el archivo (solo el de packings). Opcional: backend viejo. */
  archivo_de?: string | null
  advertencia: string | null
  actualizado_at: string | null
  actualizado_por: string | null
}

/** Fase 2B.3: catálogo de ítems ya scrapeados (con fuentes guardadas) para
 * reutilizarlos sin repetir el scraping de TOGroup. */
export interface TogroupItemConFuentes {
  batch_id: string
  codigo_ingresado: string
  modelo_resuelto: string | null
  sku_ingresado: string | null
  descripcion: string | null
  estado: TogroupItemEstado
  prompt_version: string | null
  copilot_intentos: number
  preparado_en: string | null
}

/** Fase 2026-09-09: resultado de encolar varios items de una para el
 * coordinador de Copilot (sin dispararlos). */
export interface TogroupEncolarResultadoItem {
  codigo_ingresado: string
  encolado: boolean
  motivo: string | null
}

export interface TogroupEncolarResponse {
  resultados: TogroupEncolarResultadoItem[]
}

/** Varios orígenes -> UN SOLO lote nuevo (reutilización múltiple de fuentes). */
export interface TogroupReutilizarFuentesLoteOmitido {
  codigo_ingresado: string
  motivo: string
}

export interface TogroupReutilizarFuentesLoteResponse {
  batch_id: string
  omitidos: TogroupReutilizarFuentesLoteOmitido[]
}

/** Packing ya scrapeado -> un lote con sus items preparados (sin scraping nuevo). */
export interface TogroupDesdePackingResponse {
  batch_id: string
  total: number
  listos: number
  /** Modelos del packing que nunca se scrapearon. */
  omitidos: TogroupReutilizarFuentesLoteOmitido[]
  /** Modelos que quedaron en el lote pero no se pudieron preparar. */
  con_problemas: TogroupReutilizarFuentesLoteOmitido[]
}

export interface TogroupBatchEstado {
  batch_id: string
  usuario: string
  estado: TogroupBatchEstadoLote
  paso_actual: string | null
  modo: TogroupModoLote | 'otras_marcas'
  packing_prefix: string | null
  packing_numero: number | null
  workers_copilot: number
  creado_at: string
  actualizado_at: string
  error: string | null
  items: TogroupBatchItem[]
}

// --- Fichas de otras marcas (docs/FICHAS_OTRAS_MARCAS.md) ---

/** Producto, Manual y Especificaciones. */
export type OtrasMarcasGrupo = 'ALLI' | 'MAN' | 'ESPEC'

export interface OtrasMarcasPacking {
  packing_id: string
  prefijo: string
  numero: number
  emp: string | null
  proveedor: string | null
  fecha_descarga: string | null
}

export interface OtrasMarcasModelo {
  modelo: string
  marca: string | null
  sku: string | null
  descripcion: string | null
  motivo: 'NO_ESTA' | 'SIN_ESPECIFICACIONES'
  /** Lo que falta para poder enviarlo a la IA. */
  faltan: string[]
  estado: 'FALTA' | 'LISTO_PARA_ENVIAR' | 'EN_IA' | 'DECIDE' | 'LISTA' | 'ERROR'
  batch_id: string | null
  error: string | null
  /** Con `EN_IA`: ya se envió, pero todavía espera su turno. */
  en_cola?: boolean
}

export interface OtrasMarcasLista {
  packing_id: string
  prefijo: string
  numero: number
  modelos: OtrasMarcasModelo[]
  /** Sin ficha, pero CCA no les tomó ninguna foto. */
  sin_fotos: string[]
  de_togroup: number
  con_ficha: number
}

export interface OtrasMarcasFoto {
  /** El packing dueño de la foto (puede ser uno anterior: foto prestada). */
  packing_id: string
  indice: number
  /** Versión de la foto; 'pdf' = manual importado en PDF, sin miniatura. */
  v: string
  escogida: boolean
}

export interface OtrasMarcasDetalle {
  packing_id: string
  modelo: string
  nota: string
  peso: string
  medida: string
  medido_por_cca: { peso: string | null; medida: string | null }
  grupos: Record<OtrasMarcasGrupo, OtrasMarcasFoto[]>
  faltan: string[]
  anteriores: { packing_id: string; nota: string; fotos: Record<OtrasMarcasGrupo, number> }[]
  batch_id: string | null
}

export interface OtrasMarcasCambios {
  nota?: string
  peso?: string
  medida?: string
  fotos?: Partial<Record<OtrasMarcasGrupo, { p: string; v: string }[]>>
}

export interface OtrasMarcasTraer {
  desde: string
  grupos: OtrasMarcasGrupo[]
  con_nota: boolean
  reemplazar_nota: boolean
}

export interface OtrasMarcasEnvio {
  batch_id: string
  enviados: number
  omitidos: { modelo: string; motivo: string }[]
}

export interface CopilotStatus {
  /** Paralelización: worker que reporta este estado (0 = perfil de siempre). */
  worker_id: number
  configurado: boolean
  navegador_abierto: boolean
  sesion_aparentemente_iniciada: boolean | null
  ejecucion_activa: boolean
  batch_id_activo: string | null
  modelo_activo: string | null
  estado_item_activo: string | null
  ultimo_error: string | null
  cerebro?: string
  /** Paso actual del envío (solo Gemini por API: no hay navegador que mirar) y segundos en él. */
  paso?: string | null
  paso_segundos?: number | null
  /** La IA no toma otro modelo hasta que se responda lo que preguntó de este. */
  reservado_para_codigo?: string | null
  /** Fase 2B.1 -- visibilidad del coordinador, nunca rutas ni tokens. */
  coordinador_habilitado: boolean
  coordinador_corriendo: boolean
  /** Paralelización: cuántos workers del coordinador están corriendo ahora. */
  coordinador_n_workers: number
  cola_lista_para_reanudar: number
  cola_esperando_copilot: number
  /** Fase 2B.2 -- única versión de plantilla que la cola acepta hoy. */
  cola_prompt_version_autorizada: string | null
  /** Fase 2C -- candado interproceso, leído en memoria (nunca toca el lock). */
  candado_interproceso_ocupado: boolean
  candado_interproceso_proposito: string | null
}

/** Paralelización: estado de cada worker 0..n-1, para la grilla de la UI. */
export interface CopilotStatusWorkers {
  workers: CopilotStatus[]
}

// --- Fase 2B.1: reprocesamiento manual de una respuesta ya guardada -------

export interface TogroupReprocesarFicha {
  especificaciones: string
  aplicacion: string
  recomendacion: string
  observacion: string
  accesorios: string
  empaque: string
}

export interface TogroupReprocesarPreviewResponse {
  codigo_ingresado: string
  modelo_resuelto: string | null
  resultado_tipo: 'FICHA' | 'AUDITORIA' | 'INVALIDA'
  normalizacion_aplicada: boolean
  normalizacion_etiquetas_aplicada: boolean
  ficha: TogroupReprocesarFicha | null
  pregunta_auditoria: string | null
  motivo_invalido: string | null
}

/** Ficha de repuestos TOTAL (2026-09-30): resultado de
 * `POST /api/admin/togroup-pipeline/repuestos-total/generar`. Sin estado en el
 * servidor -- no hay lote ni id. */
export interface TogroupRepuestoTotalFicha {
  modelo: string
  descripcion: string
  aplicacion: string
  recomendaciones: string
  observaciones: string
  campos: { campo: string; valor: string }[]
  palabras: { aplicacion: number; recomendaciones: number; observaciones: number }
  estado: 'OK' | 'REVISAR'
  advertencias: string[]
}

/** Avance del recolector AMS/togroup. `filas`: TSV de 8 columnas, una por modelo recolectado. */
export interface TogroupRepuestosRecoleccion {
  corriendo: boolean
  total: number
  hechos: number
  actual: string
  filas: string[]
  fallos: { modelo: string; motivo: string }[]
  avisos: { modelo: string; motivo: string }[]
}

export interface TogroupRepuestosTotalResultado {
  fichas: TogroupRepuestoTotalFicha[]
  errores: { linea: number; modelo: string; motivo: string }[]
  resumen: { recibidas: number; generadas: number; rechazadas: number; a_revisar: number }
  /** Filas listas para pegar en Excel (Modelo, Aplicación, Recomendaciones, Observaciones, Campo/Valor…). */
  tsv: string
}
