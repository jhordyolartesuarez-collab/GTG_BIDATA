// ÚNICA evaluación Campo/Valor del cliente (fase 2026-08-13).
//
// Antes había DOS copias de esta regla en el frontend
// (`technicalSheetMapping.evaluateEspecificacionesIssues` para la ficha y
// `cellState.evaluateCampoValorPairs` para la grilla), cada una con su propio
// vocabulario. Ahora hay una sola, y devuelve los MISMOS códigos que
// `backend/app/services/validation_service.py`.
//
// Por qué existe una evaluación en el cliente: la grilla y la vista previa dan
// retroalimentación en cada pulsación, y consultar al backend por tecla sería
// una petición por carácter. La AUTORIDAD sigue siendo exclusivamente el
// backend: la auditoría previa (`POST /api/audit/preview-*`) es la que decide
// si un cambio puede guardarse, y es la que bloquea. Esto solo pinta avisos.
//
// Regla (idéntica a la del backend):
//   - Campo1/Valor1 obligatorios en cuanto el producto tiene algún dato.
//   - Toda pareja usada necesita sus dos celdas.
//   - Ninguna pareja vacía entre la primera y la última usada.
//   - Las parejas posteriores a la última usada pueden estar vacías.

export type CampoValorCodigo =
  | 'REQUIRED_FIRST_FIELD_MISSING'
  | 'REQUIRED_FIRST_VALUE_MISSING'
  | 'FIELD_WITHOUT_VALUE'
  | 'VALUE_WITHOUT_FIELD'
  | 'INTERMEDIATE_PAIR_GAP'
  | 'NO_TECHNICAL_SPECIFICATIONS'

export interface CampoValorIssue {
  codigo: CampoValorCodigo
  /** null solo para NO_TECHNICAL_SPECIFICATIONS, que no señala una pareja. */
  numero: number | null
  bloqueante: boolean
  /** Contenido real en esta vista, para no inventar textos tipo "[FALTA VALOR]". */
  campoActual: string
  valorActual: string
}

/** Incidencia que sí señala una pareja concreta -- todas menos
 * NO_TECHNICAL_SPECIFICATIONS, que se refiere al producto entero. */
export type CampoValorIssueDePareja = CampoValorIssue & { numero: number }

export function esIssueDePareja(i: CampoValorIssue): i is CampoValorIssueDePareja {
  return i.numero !== null
}

export interface CampoValorPar {
  numero: number
  campo: string
  valor: string
}

export const TOTAL_PAREJAS_CAMPO_VALOR = 31

const vacio = (v: string | null | undefined) => (v ?? '').trim() === ''

/** Evalúa las 31 parejas y devuelve las incidencias, con el mismo criterio y
 * los mismos códigos que el backend. */
export function evaluarCampoValor(parejas: CampoValorPar[]): CampoValorIssue[] {
  const issues: CampoValorIssue[] = []
  const estados = parejas.map((p) => ({
    campoLleno: !vacio(p.campo),
    valorLleno: !vacio(p.valor),
  }))
  const usadas = estados
    .map((e, i) => (e.campoLleno || e.valorLleno ? i : -1))
    .filter((i) => i >= 0)
  const hayCompleta = estados.some((e) => e.campoLleno && e.valorLleno)

  if (!hayCompleta) {
    issues.push({
      codigo: 'NO_TECHNICAL_SPECIFICATIONS', numero: null, bloqueante: true,
      campoActual: '', valorActual: '',
    })
  }
  if (usadas.length === 0) return issues

  const ultimaUsada = usadas[usadas.length - 1]
  const primera = parejas[0]

  // Solo cuando la pareja 1 está COMPLETAMENTE vacía: si tiene una de las dos
  // celdas, FIELD_WITHOUT_VALUE / VALUE_WITHOUT_FIELD ya describen el mismo
  // defecto y sumar además un REQUIRED_FIRST_* contaría dos incidencias por
  // una sola celda mal. Mismo criterio que el backend.
  if (!estados[0].campoLleno && !estados[0].valorLleno) {
    issues.push({
      codigo: 'REQUIRED_FIRST_FIELD_MISSING', numero: primera.numero, bloqueante: true,
      campoActual: primera.campo, valorActual: primera.valor,
    })
    issues.push({
      codigo: 'REQUIRED_FIRST_VALUE_MISSING', numero: primera.numero, bloqueante: true,
      campoActual: primera.campo, valorActual: primera.valor,
    })
  }

  parejas.forEach((par, indice) => {
    const { campoLleno, valorLleno } = estados[indice]
    const base = { numero: par.numero, bloqueante: true, campoActual: par.campo, valorActual: par.valor }
    if (campoLleno && !valorLleno) {
      issues.push({ ...base, codigo: 'FIELD_WITHOUT_VALUE' })
    } else if (valorLleno && !campoLleno) {
      issues.push({ ...base, codigo: 'VALUE_WITHOUT_FIELD' })
    } else if (!campoLleno && !valorLleno && indice > 0 && indice < ultimaUsada) {
      // El índice 0 se excluye: ese caso ya lo describen los REQUIRED_FIRST_*.
      issues.push({ ...base, codigo: 'INTERMEDIATE_PAIR_GAP' })
    }
  })

  return issues
}

/** Vista por pareja para la grilla: qué celdas marcar. Se deriva de
 * `evaluarCampoValor`, no de una segunda pasada con otro criterio. */
export interface CampoValorParEstado {
  numero: number
  campoLogical: string
  valorLogical: string
  bloqueante: boolean
  huecoIntermedio: boolean
}

export function evaluarParejasPorNombreLogico(
  getValue: (logical: string) => string,
  totalPairs = TOTAL_PAREJAS_CAMPO_VALOR,
): CampoValorParEstado[] {
  const parejas: CampoValorPar[] = []
  for (let n = 1; n <= totalPairs; n++) {
    parejas.push({ numero: n, campo: getValue(`campo${n}`), valor: getValue(`valor${n}`) })
  }
  const issues = evaluarCampoValor(parejas)
  const porNumero = new Map<number, CampoValorCodigo[]>()
  for (const i of issues) {
    if (i.numero == null) continue
    porNumero.set(i.numero, [...(porNumero.get(i.numero) ?? []), i.codigo])
  }

  return parejas.map((p) => {
    const codigos = porNumero.get(p.numero) ?? []
    return {
      numero: p.numero,
      campoLogical: `campo${p.numero}`,
      valorLogical: `valor${p.numero}`,
      bloqueante: codigos.length > 0,
      huecoIntermedio: codigos.includes('INTERMEDIATE_PAIR_GAP'),
    }
  })
}
