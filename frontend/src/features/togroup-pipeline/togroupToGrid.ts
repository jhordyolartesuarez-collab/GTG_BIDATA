import type { TogroupBatchItem } from '../../types/api'

const MAX_PARES_CAMPO_VALOR = 31

/** Fase 2026-09-09: mapea un item LISTO del pipeline TOGroup a los campos
 * editables de la grilla de productos (mismo shape que `cambiosLocales` de
 * `searchWorkspace` / `ProductEditPage`). Solo mapea lo que tiene una
 * convención confirmada:
 *  - descripcion/aplicacion/recomendacion(es)/observacion(es): mapeo directo,
 *    ajustando el singular de TOGroup al plural que usa la grilla
 *    (`editable_columns.SINGLE_EDITABLE_LOGICAL_NAMES`).
 *  - especificaciones: la plantilla v3/custom (`togroup_prompt_templates.py`,
 *    "REGLAS PARA ESPECIFICACIONES") le exige a Copilot devolver
 *    "Campo;Valor;Campo;Valor;..." en una sola línea -- justo el formato que
 *    ya usan los pares Campo{N}/Valor{N} de la grilla (hasta 31) -- se
 *    reparte tal cual, sin inventar una regla de corte propia.
 *
 * `accesorios`/`empaque`/`medida`/`peso` quedan AFUERA a propósito: no tienen
 * columna dedicada en BD_PRODUCTOS, y un backup real de producción
 * (`backups/cierre_final_20260807/...xlsm`) no mostró ningún patrón fijo de
 * a qué Campo/Valor les correspondería -- forzarlos a un slot inventado
 * sería peor que no mapearlos. Siguen visibles en la tabla del pipeline y en
 * "Exportar a Excel". */
export function mapearTogroupItemAGrilla(item: TogroupBatchItem): Record<string, string> {
  const campos: Record<string, string> = {}
  if (item.descripcion) campos.descripcion = item.descripcion
  if (item.aplicacion) campos.aplicacion = item.aplicacion
  if (item.recomendacion) campos.recomendaciones = item.recomendacion
  if (item.observacion) campos.observaciones = item.observacion

  if (item.especificaciones) {
    const tokens = item.especificaciones.split(';').map((t) => t.trim()).filter(Boolean)
    let numero = 1
    for (let i = 0; i + 1 < tokens.length && numero <= MAX_PARES_CAMPO_VALOR; i += 2, numero++) {
      campos[`campo${numero}`] = tokens[i]
      campos[`valor${numero}`] = tokens[i + 1]
    }
  }
  return campos
}
