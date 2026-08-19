// Adaptador de datos para la vista previa de ficha técnica (TechnicalSheetPreview).
// Construye un TechnicalSheetData a partir de una función `getValue(logical)`
// -- el mismo vocabulario de nombres lógicos (modelo, sku, campo1..campo31,
// valor1..valor31, carac1..carac6, valorpunto1..valorpunto5) que ya usan
// `ProductEditPage` (effectiveForm) y `useGridEditState.getEffectiveValue` --
// así este único adaptador sirve para Editar, ProductExcelGrid, Agregar e
// Híbrido sin duplicar la lógica de negocio en ningún lugar (nunca decide qué
// es válido, solo reorganiza valores ya calculados/editados por otra parte).
import type { ColumnChange, Product } from '../types/api'
import {
  esIssueDePareja,
  evaluarCampoValor,
  type CampoValorIssue,
  type CampoValorIssueDePareja,
} from './campoValorRules'

export type { CampoValorIssue, CampoValorIssueDePareja }

export interface TechnicalSheetSpecItem {
  numero: number
  campo: string
  valor: string
}

export interface TechnicalSheetCaracItem {
  numero: number
  carac: string
  valor: string
}

export interface TechnicalSheetData {
  modelo: string
  sku: string
  descripcion: string
  marca: string
  /** Nunca se muestra en la ficha -- solo se usa para resolver la carpeta de
   * imagen (prioridad safari/autopartes, sección 16 del encargo). */
  lNegocio: string
  aplicacion: string
  recomendaciones: string
  observaciones: string
  especificaciones: TechnicalSheetSpecItem[]
  caracteristicas: TechnicalSheetCaracItem[]
}

const ESPECIFICACIONES_COUNT = 31
const CARACTERISTICAS_COUNT = 6
const VALORPUNTO_COUNT = 5

/** Construye el view-model de la ficha a partir de un getter por nombre
 * lógico -- no le importa de dónde vienen los valores (Product actual,
 * formulario de edición, fila de grilla, TSV corregido en memoria). */
export function buildTechnicalSheetData(getValue: (logical: string) => string | null | undefined): TechnicalSheetData {
  const v = (logical: string) => (getValue(logical) ?? '').toString()

  const especificaciones: TechnicalSheetSpecItem[] = []
  for (let numero = 1; numero <= ESPECIFICACIONES_COUNT; numero++) {
    especificaciones.push({ numero, campo: v(`campo${numero}`), valor: v(`valor${numero}`) })
  }

  const caracteristicas: TechnicalSheetCaracItem[] = []
  for (let numero = 1; numero <= CARACTERISTICAS_COUNT; numero++) {
    caracteristicas.push({
      numero,
      carac: v(`carac${numero}`),
      valor: numero <= VALORPUNTO_COUNT ? v(`valorpunto${numero}`) : '',
    })
  }

  return {
    modelo: v('modelo'),
    sku: v('sku'),
    descripcion: v('descripcion'),
    marca: v('marca'),
    lNegocio: v('lnegocio'),
    aplicacion: v('aplicacion'),
    recomendaciones: v('recomendaciones'),
    observaciones: v('observaciones'),
    especificaciones,
    caracteristicas,
  }
}

/** Convierte un Product (respuesta real de la API) al mismo vocabulario de
 * nombres lógicos que usa `buildTechnicalSheetData` -- reutilizado por
 * ProductEditPage (vista ACTUAL) y por la integración con AuditPreviewPanel. */
export function productToLogicalRecord(product: Product): Record<string, string> {
  const rec: Record<string, string> = {
    modelo: product.modelo == null ? '' : String(product.modelo),
    sku: product.sku == null ? '' : String(product.sku),
    descripcion: product.descripcion ?? '',
    marca: product.marca ?? '',
    lnegocio: product.l_negocio ?? '',
    aplicacion: product.aplicacion ?? '',
    recomendaciones: product.recomendaciones ?? '',
    observaciones: product.observaciones ?? '',
  }
  for (const item of product.especificaciones) {
    rec[`campo${item.numero}`] = item.campo ?? ''
    rec[`valor${item.numero}`] = item.valor ?? ''
  }
  for (const item of product.caracteristicas) {
    rec[`carac${item.numero}`] = item.carac ?? ''
    if (item.valor_header) rec[`valorpunto${item.numero}`] = item.valor ?? ''
  }
  return rec
}

/** Combina el registro lógico "actual" de un producto con la lista de
 * cambios propuestos ya calculada por el backend (`ColumnChange.columna` es
 * el nombre lógico -- confirmado en change_detection_service.py) -- usado por
 * la integración "Ver ficha propuesta" desde AuditPreviewPanel. Nunca
 * recalcula qué cambió, solo aplica lo que el servidor ya decidió. */
export function applyColumnChanges(base: Record<string, string>, cambios: ColumnChange[]): Record<string, string> {
  const result = { ...base }
  for (const c of cambios) {
    result[c.columna] = c.valor_propuesto ?? ''
  }
  return result
}

/** true si ambos view-models son idénticos campo a campo -- usado para el
 * aviso "La ficha propuesta no tiene diferencias respecto a la actual"
 * (sección 14 del encargo). */
export function technicalSheetDataEquals(a: TechnicalSheetData, b: TechnicalSheetData): boolean {
  if (
    a.modelo !== b.modelo ||
    a.sku !== b.sku ||
    a.descripcion !== b.descripcion ||
    a.marca !== b.marca ||
    a.aplicacion !== b.aplicacion ||
    a.recomendaciones !== b.recomendaciones ||
    a.observaciones !== b.observaciones
  ) {
    return false
  }
  for (let i = 0; i < a.especificaciones.length; i++) {
    if (a.especificaciones[i].campo !== b.especificaciones[i].campo) return false
    if (a.especificaciones[i].valor !== b.especificaciones[i].valor) return false
  }
  for (let i = 0; i < a.caracteristicas.length; i++) {
    if (a.caracteristicas[i].carac !== b.caracteristicas[i].carac) return false
    if (a.caracteristicas[i].valor !== b.caracteristicas[i].valor) return false
  }
  return true
}

/** Incidencias Campo/Valor de una ficha.
 *
 * Ya no implementa la regla: delega en `utils/campoValorRules`, el único
 * lugar del cliente donde vive (fase 2026-08-13). Antes esta función era una
 * de las DOS copias paralelas del frontend, y además con un vocabulario
 * propio (`CAMPO_SIN_VALOR`/`HUECO_INTERMEDIO`) que no coincidía con los
 * códigos del backend; ahora devuelve los mismos códigos que
 * `validation_service.py`. Sigue siendo NO autoritativa: la validación que
 * bloquea es siempre la auditoría previa del backend. */
export function evaluateEspecificacionesIssues(
  especificaciones: TechnicalSheetSpecItem[],
): CampoValorIssueDePareja[] {
  return evaluarCampoValor(
    especificaciones.map((e) => ({ numero: e.numero, campo: e.campo, valor: e.valor })),
  ).filter(esIssueDePareja)
}
