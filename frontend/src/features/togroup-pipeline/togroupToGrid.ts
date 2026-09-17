import type { TogroupBatchItem } from '../../types/api'

const MAX_PARES_CAMPO_VALOR = 31

/** Convención confirmada por Jhordy (2026-09-17) contra el Excel real:
 * Carac1/Valor.1=Accesorio, Carac2/Valor.2=Medida, Carac3/Valor.3=Peso,
 * Carac4/Valor.4=Empaque -- reemplaza la verificación de 2026-09-09 (backup
 * `cierre_final_20260807`), que no encontró esta convención porque son
 * columnas Carac/Valor.punto (BX..CE), no Campo/Valor. Nombres lógicos de
 * grilla en `editable_columns.py`: `carac{N}`/`valorpunto{N}`. */
const CARACTERISTICAS_TOGROUP: { campo: 'accesorios' | 'medida' | 'peso' | 'empaque'; numero: number; etiqueta: string }[] = [
  { campo: 'accesorios', numero: 1, etiqueta: 'Accesorio' },
  { campo: 'medida', numero: 2, etiqueta: 'Medida' },
  { campo: 'peso', numero: 3, etiqueta: 'Peso' },
  { campo: 'empaque', numero: 4, etiqueta: 'Empaque' },
]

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
 *  - accesorios/medida/peso/empaque: van a Carac{1-4}/Valor.{1-4}
 *    (`CARACTERISTICAS_TOGROUP` arriba), no a Campo/Valor -- son columnas
 *    distintas de la grilla. */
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

  for (const { campo, numero, etiqueta } of CARACTERISTICAS_TOGROUP) {
    const valor = item[campo]
    if (valor) {
      campos[`carac${numero}`] = etiqueta
      campos[`valorpunto${numero}`] = valor
    }
  }
  return campos
}
