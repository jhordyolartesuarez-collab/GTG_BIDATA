// Deriva el nombre lógico y el grupo visual de cada columna real de BD_PRODUCTOS
// a partir de su encabezado (tal como lo entrega GET /api/metadata/workbook).
// Replica -- solo para fines de PRESENTACIÓN, nunca de validación -- las mismas
// convenciones de nombres que backend/app/utils/column_mapping.py y
// backend/app/utils/editable_columns.py. La regla de negocio (qué es válido,
// qué bloquea) sigue siendo exclusiva del backend; esto solo decide en qué
// grupo visual va cada columna y cómo se llama en el payload `filas`.

export type ColumnGroupName =
  | 'Identificación'
  | 'Clasificación'
  | 'Textos'
  | 'Especificaciones técnicas'
  | 'Características web'
  | 'Calculadas'

export interface GridColumnMeta {
  logical: string
  header: string
  group: ColumnGroupName
  calculated: boolean
  /** Modelo/Sku no pueden quedar vacíos sin mostrar un error (advisorio, no autoritativo). */
  requerido: boolean
}

const CAMPO_RE = /^Campo(\d+)$/
const VALOR_RE = /^Valor(\d+)$/
const CARAC_RE = /^Carac(\d+)$/
const VALORPUNTO_RE = /^Valor\.(\d+)$/

// Debe coincidir letra por letra con CRITICAL_SINGLE_HEADERS de
// backend/app/utils/column_mapping.py.
const CRITICAL_SINGLE_HEADERS: Record<string, string[]> = {
  modelo: ['Modelo'],
  sku: ['Sku', 'SKU'],
  descripcion: ['Descripción Corta', 'Descripcion Corta'],
  marca: ['Marca'],
  codigo_familia: ['CODIGO FAMILIA'],
  familia: ['FAMILIA'],
  codigo_subfamilia: ['CODIGO SUB-FAMILIA'],
  subfamilia: ['SUB-FAMILIA'],
  lnegocio: ['L.NEGOCIO'],
  orden: ['ORDEN'],
  aplicacion: ['Aplicación', 'Aplicacion'],
  recomendaciones: ['Recomendaciones'],
  observaciones: ['Observaciones'],
  norden: ['Nº ORDEN', 'N° ORDEN', 'N ORDEN'],
  avance: ['AVANCE'],
  vigente: ['VIGENTE'],
  ftweb: ['FT. WEB', 'FT.WEB', 'FT WEB'],
}

const HEADER_TO_LOGICAL = new Map<string, string>()
for (const [logical, candidates] of Object.entries(CRITICAL_SINGLE_HEADERS)) {
  for (const candidate of candidates) HEADER_TO_LOGICAL.set(candidate, logical)
}

const CALCULATED_LOGICAL_NAMES = new Set(['norden', 'avance', 'vigente', 'ftweb'])
const REQUIRED_LOGICAL_NAMES = new Set(['modelo', 'sku'])

const GROUP_BY_SINGLE_LOGICAL: Record<string, ColumnGroupName> = {
  modelo: 'Identificación',
  sku: 'Identificación',
  descripcion: 'Identificación',
  marca: 'Clasificación',
  codigo_familia: 'Clasificación',
  familia: 'Clasificación',
  codigo_subfamilia: 'Clasificación',
  subfamilia: 'Clasificación',
  lnegocio: 'Clasificación',
  orden: 'Clasificación',
  aplicacion: 'Textos',
  recomendaciones: 'Textos',
  observaciones: 'Textos',
}

/** Nombre lógico interno para un encabezado real -- usado como clave del
 * payload `filas` que consume POST /api/audit/preview-*. */
export function logicalNameForHeader(header: string): string {
  const text = header.trim()
  let m = CAMPO_RE.exec(text)
  if (m) return `campo${m[1]}`
  m = VALOR_RE.exec(text)
  if (m) return `valor${m[1]}`
  m = CARAC_RE.exec(text)
  if (m) return `carac${m[1]}`
  m = VALORPUNTO_RE.exec(text)
  if (m) return `valorpunto${m[1]}`
  return HEADER_TO_LOGICAL.get(text) ?? text
}

export function groupForLogical(logical: string): ColumnGroupName {
  if (CALCULATED_LOGICAL_NAMES.has(logical)) return 'Calculadas'
  if (logical.startsWith('campo')) return 'Especificaciones técnicas'
  if (logical.startsWith('valorpunto')) return 'Características web'
  if (logical.startsWith('valor')) return 'Especificaciones técnicas'
  if (logical.startsWith('carac')) return 'Características web'
  return GROUP_BY_SINGLE_LOGICAL[logical] ?? 'Textos'
}

export function isCalculatedLogical(logical: string): boolean {
  return CALCULATED_LOGICAL_NAMES.has(logical)
}

/** Construye la lista de columnas de la grilla en el ORDEN REAL de Excel
 * (A:CL) -- el orden viene siempre de `headers`, nunca se reordena aquí. */
export function buildColumnMeta(headers: string[]): GridColumnMeta[] {
  return headers
    .filter((h): h is string => !!h && h.trim() !== '')
    .map((header) => {
      const logical = logicalNameForHeader(header)
      return {
        logical,
        header,
        group: groupForLogical(logical),
        calculated: CALCULATED_LOGICAL_NAMES.has(logical),
        requerido: REQUIRED_LOGICAL_NAMES.has(logical),
      }
    })
}

export const GROUP_ORDER: ColumnGroupName[] = [
  'Identificación',
  'Clasificación',
  'Textos',
  'Especificaciones técnicas',
  'Características web',
  'Calculadas',
]
