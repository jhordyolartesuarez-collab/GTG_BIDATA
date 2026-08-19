import type { CellTipoCambio } from './types'

/** Mismo criterio que backend/app/services/change_detection_service.py
 * (detect_changes): SIN_CAMBIO/NUEVO_VALOR/BORRADO/MODIFICADO -- reimplementado
 * aquí solo para retroalimentación visual inmediata, nunca como autoridad. */
export function deriveCellState(
  original: string | null | undefined,
  overlayValue: string | undefined,
): CellTipoCambio {
  if (overlayValue === undefined) return 'SIN_CAMBIO'
  const orig = (original ?? '').trim()
  const next = overlayValue.trim()
  if (orig === next) return 'SIN_CAMBIO'
  if (orig === '' && next !== '') return 'NUEVO_VALOR'
  if (orig !== '' && next === '') return 'BORRADO'
  return 'MODIFICADO'
}

/** Retroalimentación temprana de las 31 parejas Campo/Valor.
 *
 * Ya no implementa la regla: delega en `utils/campoValorRules`, el único
 * lugar del cliente donde vive (fase 2026-08-13). Antes esta función era una
 * de las DOS copias que el frontend mantenía en paralelo. Se conserva el
 * nombre y la forma del resultado para no tocar `ProductExcelGrid`. */
export { evaluarParejasPorNombreLogico as evaluateCampoValorPairs } from '../../utils/campoValorRules'
export type { CampoValorParEstado as CampoValorPairState } from '../../utils/campoValorRules'
