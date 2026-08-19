import type { ClasificacionHibrida } from '../../types/api'

export type CellTipoCambio = 'SIN_CAMBIO' | 'MODIFICADO' | 'BORRADO' | 'NUEVO_VALOR'

export type GridMode = 'EDIT' | 'ADD' | 'HYBRID'

export interface GridRow {
  /** Identificador estable para AG Grid (getRowId) -- fila real de Excel o
   * `nueva-{n}` para altas todavía sin fila asignada. */
  rowId: string
  excelRow: number | null
  modelo: string | null
  sku: string | null
  /** encabezado real -> valor original (tal como está hoy en el Excel, o
   * vacío si la fila es completamente nueva). */
  original: Record<string, string | null>
  clasificacion?: ClasificacionHibrida
}

export interface CellErrorInfo {
  logical: string
  mensaje: string
  bloqueante: boolean
}

export interface PasteSummary {
  filas: number
  columnas: number
  celdasEscritas: number
  celdasIgnoradasCalculadas: number
  celdasFueraDeRango: number
}
