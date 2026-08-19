// Lista de especificaciones Campo/Valor -- una sola columna, orden Campo1..31
// sin reordenar ni compactar (sección 21 del encargo). Por defecto (capa de
// revisión apagada) el documento solo muestra parejas COMPLETAS, exactamente
// como antes -- una pareja rota se omite y se señala solo en
// PreviewReviewOverlay, nunca como una fila rota dentro de la ficha
// comercial. Con `revisionActiva` (fase UX 2026-08-06) se muestran también
// las parejas incompletas, EN SU POSICIÓN ORIGINAL, marcadas con borde/icono
// de ReviewLayer.css -- nunca con texto inventado tipo "[FALTA VALOR]".
import type {
  CampoValorIssue,
  CampoValorIssueDePareja,
  TechnicalSheetSpecItem,
} from '../../utils/technicalSheetMapping'
import './ReviewLayer.css'

// Códigos idénticos a los del backend (validation_service.py) desde la fase
// 2026-08-13. Se enuncian de forma accesible: nunca solo color.
const ISSUE_ARIA_LABEL: Record<CampoValorIssue['codigo'], string> = {
  REQUIRED_FIRST_FIELD_MISSING: 'Error de revisión: falta el Campo1, que es obligatorio',
  REQUIRED_FIRST_VALUE_MISSING: 'Error de revisión: falta el Valor1, que es obligatorio',
  FIELD_WITHOUT_VALUE: 'Error de revisión: falta el Valor de esta pareja',
  VALUE_WITHOUT_FIELD: 'Error de revisión: falta el Campo de esta pareja',
  INTERMEDIATE_PAIR_GAP: 'Error de revisión: esta pareja está vacía y hay parejas posteriores con datos',
  NO_TECHNICAL_SPECIFICATIONS: 'Error de revisión: el producto no tiene ninguna pareja completa',
}

export function TechnicalSpecificationList({
  especificaciones,
  issues = [],
  revisionActiva = false,
  highlightNumero = null,
}: {
  especificaciones: TechnicalSheetSpecItem[]
  issues?: CampoValorIssueDePareja[]
  revisionActiva?: boolean
  highlightNumero?: number | null
}) {
  const completas = especificaciones.filter((e) => e.campo.trim() !== '' && e.valor.trim() !== '')

  if (!revisionActiva) {
    if (completas.length === 0) {
      return <p className="ts-espec-empty">Sin especificaciones técnicas registradas.</p>
    }
    return (
      <div className="ts-espec-list">
        {completas.map((item) => (
          <div className="ts-espec-row" id={`ts-espec-row-${item.numero}`} key={item.numero}>
            <span className="ts-label">{item.campo}</span>
            <span className="ts-value">{item.valor}</span>
          </div>
        ))}
      </div>
    )
  }

  const issueByNumero = new Map(issues.map((i) => [i.numero, i]))

  const rows = especificaciones.map((item) => {
    const issue = issueByNumero.get(item.numero)
    const campoLleno = item.campo.trim() !== ''
    const valorLleno = item.valor.trim() !== ''
    if (!issue && !(campoLleno && valorLleno)) return null // ambos vacíos, sin error: se omite igual que antes

    const rowClasses = [
      'ts-espec-row',
      issue?.bloqueante ? 'ts-espec-row--issue-blocking' : '',
      issue && !issue.bloqueante ? 'ts-espec-row--issue-warning' : '',
      highlightNumero === item.numero ? 'ts-espec-row--flash' : '',
    ]
      .filter(Boolean)
      .join(' ')

    return (
      <div className={rowClasses} id={`ts-espec-row-${item.numero}`} key={item.numero}>
        {issue && (
          <span
            className={`ts-review-icon ${issue.bloqueante ? '' : 'ts-review-icon--warning'}`}
            role="img"
            aria-label={ISSUE_ARIA_LABEL[issue.codigo]}
          >
            {issue.bloqueante ? '!' : '~'}
          </span>
        )}
        {campoLleno && <span className="ts-label">{item.campo}</span>}
        {valorLleno && <span className="ts-value">{item.valor}</span>}
      </div>
    )
  })

  // Ninguna pareja completa (sección 6 del encargo): se destaca el bloque
  // ESPECIFICACIONES completo -- además de las filas individuales con error,
  // si las hay (p. ej. un Campo aislado sin su Valor).
  if (completas.length === 0) {
    return (
      <div className="ts-espec-block--all-missing">
        {issues.length === 0 ? (
          <p className="ts-espec-empty">Sin especificaciones técnicas registradas.</p>
        ) : (
          <div className="ts-espec-list">{rows}</div>
        )}
      </div>
    )
  }

  return <div className="ts-espec-list">{rows}</div>
}
