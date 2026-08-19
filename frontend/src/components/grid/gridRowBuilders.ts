import { logicalNameForHeader } from '../../utils/gridColumnMapping'
import type { AuditPreviewResponse, Product } from '../../types/api'
import type { CellErrorInfo, GridRow } from './types'

/** Convierte un Product real (con sus ~90 `columnas_originales` encabezado ->
 * valor) en una fila de grilla para el modo EDIT -- el original mostrado es
 * exactamente lo que hoy hay en el Excel. */
export function productToGridRow(product: Product): GridRow {
  const original: Record<string, string | null> = {}
  for (const [header, value] of Object.entries(product.columnas_originales)) {
    original[logicalNameForHeader(header)] = value == null ? null : String(value)
  }
  return {
    rowId: `fila-${product.excel_row}`,
    excelRow: product.excel_row,
    modelo: product.modelo == null ? null : String(product.modelo),
    sku: product.sku == null ? null : String(product.sku),
    original,
  }
}

/** Convierte una fila ya parseada por tsv_parser_service.py (vía
 * POST /api/audit/parse-tsv) en una fila de grilla para ADD/HYBRID -- el
 * contenido pegado se toma como punto de partida (no se resalta como
 * "modificado" solo por haberse pegado); únicamente ediciones posteriores
 * dentro de la grilla se resaltan. */
export function pastedRowToGridRow(row: Record<string, string | null>, index: number): GridRow {
  return {
    rowId: `nueva-${index}`,
    excelRow: null,
    modelo: row.modelo ?? null,
    sku: row.sku ?? null,
    original: row,
  }
}

// Los mensajes bloqueantes de Campo/Valor los redacta el backend con este
// formato fijo y documentado (docs/REGLAS_NEGOCIO.md sección 8): "Campo5
// tiene contenido pero Valor5 está vacío (fila n)." -- se usa para ubicar la
// celda exacta a la que apunta un error, solo para NAVEGACIÓN en la grilla
// (sección 23), nunca para decidir si es válido o no (eso ya lo decidió el
// backend).
const CAMPO_VALOR_MSG_RE = /(Campo\d+|Valor\d+) tiene contenido pero (Campo\d+|Valor\d+) está vacío/

/** Traduce los errores/advertencias YA CALCULADOS por el backend
 * (AuditPreviewResponse.detalle) a un mapa por celda, para resaltar en la
 * grilla y permitir "ir a la celda con error" desde AuditPreviewPanel. */
export function buildServerIssuesFromPreview(
  preview: AuditPreviewResponse,
  rows: GridRow[],
): Map<string, Map<string, CellErrorInfo>> {
  const issues = new Map<string, Map<string, CellErrorInfo>>()

  function addIssue(rowId: string, logical: string, mensaje: string, bloqueante: boolean) {
    const rowMap = issues.get(rowId) ?? new Map<string, CellErrorInfo>()
    const existing = rowMap.get(logical)
    if (!existing || (bloqueante && !existing.bloqueante)) {
      rowMap.set(logical, { logical, mensaje, bloqueante })
    }
    issues.set(rowId, rowMap)
  }

  for (const detail of preview.detalle) {
    const row = rows[detail.indice_original - 1]
    if (!row) continue

    for (const mensaje of detail.errores) {
      const m = CAMPO_VALOR_MSG_RE.exec(mensaje)
      if (m) {
        addIssue(row.rowId, logicalNameForHeader(m[1]), mensaje, true)
        addIssue(row.rowId, logicalNameForHeader(m[2]), mensaje, true)
      } else {
        addIssue(row.rowId, 'modelo', mensaje, true)
      }
    }
    for (const mensaje of detail.advertencias) {
      const m = CAMPO_VALOR_MSG_RE.exec(mensaje)
      if (m) {
        addIssue(row.rowId, logicalNameForHeader(m[1]), mensaje, false)
        addIssue(row.rowId, logicalNameForHeader(m[2]), mensaje, false)
      } else {
        addIssue(row.rowId, 'modelo', mensaje, false)
      }
    }
  }

  return issues
}
