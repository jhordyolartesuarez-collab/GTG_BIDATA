// Capa de revisión de BD_MEJORADA -- SEPARADA del documento reproducido
// (sección 25 del encargo). Badges, panel de errores/advertencias, imagen no
// encontrada, contenido que excede A4. Nunca se mezcla dentro de `.ts-sheet`.
import { StatusBadge } from '../common/StatusBadge'
import type { CampoValorIssue, CampoValorIssueDePareja } from '../../utils/technicalSheetMapping'
import type { ProductImageStatusValue } from '../../api/images'

// Códigos idénticos a los del backend (validation_service.py) desde la fase
// 2026-08-13; antes el frontend usaba un vocabulario propio.
const ESPECIFICACION_ISSUE_LABEL: Record<CampoValorIssue['codigo'], string> = {
  REQUIRED_FIRST_FIELD_MISSING: 'tiene Campo1 vacío, y es obligatorio',
  REQUIRED_FIRST_VALUE_MISSING: 'tiene Valor1 vacío, y es obligatorio',
  FIELD_WITHOUT_VALUE: 'tiene Campo sin su Valor pareja',
  VALUE_WITHOUT_FIELD: 'tiene Valor sin su Campo pareja',
  INTERMEDIATE_PAIR_GAP: 'está vacía, pero hay parejas posteriores con datos',
  NO_TECHNICAL_SPECIFICATIONS: 'no tiene ninguna pareja completa',
}

const IMAGE_STATUS_LABEL: Record<ProductImageStatusValue, string> = {
  ENCONTRADA: 'Imagen encontrada',
  NO_ENCONTRADA: 'Sin imagen para este SKU',
  VACIA: 'El archivo de imagen está vacío',
  ILEGIBLE: 'El archivo de imagen no se pudo leer',
  AMBIGUA: 'Imagen ambigua (existe en más de una carpeta)',
}

export function PreviewReviewOverlay({
  especificacionesIssues,
  imageStatus,
  imageAdvertencia,
  overflowsA4,
  sinDiferencias,
  errores,
  advertencias,
  onFocusEspecificacion,
  revisionActiva,
  onToggleRevision,
}: {
  especificacionesIssues: CampoValorIssueDePareja[]
  imageStatus?: ProductImageStatusValue
  imageAdvertencia?: string | null
  overflowsA4: boolean
  sinDiferencias?: boolean
  errores?: string[]
  advertencias?: string[]
  onFocusEspecificacion?: (numero: number) => void
  revisionActiva?: boolean
  onToggleRevision?: (activa: boolean) => void
}) {
  const bloqueantes = especificacionesIssues.filter((i) => i.bloqueante)
  const hayAlgo =
    bloqueantes.length > 0 ||
    overflowsA4 ||
    (imageStatus && imageStatus !== 'ENCONTRADA') ||
    (errores && errores.length > 0) ||
    (advertencias && advertencias.length > 0) ||
    sinDiferencias

  if (!hayAlgo) {
    return (
      <div className="section-enter border-t border-[var(--color-border)] bg-[var(--color-success-bg)] px-3 py-2 text-sm text-[var(--color-success)]">
        Sin errores ni advertencias detectados en esta vista.
      </div>
    )
  }

  const hayEspecIssues = bloqueantes.length > 0

  return (
    <div className="section-enter space-y-2 border-t border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-sm" role="region" aria-label="Panel de errores y advertencias">
      {hayEspecIssues && onToggleRevision && (
        <label className="flex items-center justify-end gap-2 text-xs text-[var(--color-text-muted)]">
          <input
            type="checkbox"
            checked={revisionActiva ?? false}
            onChange={(e) => onToggleRevision(e.target.checked)}
          />
          Mostrar revisión en la ficha
        </label>
      )}
      {sinDiferencias && (
        <p className="rounded-md bg-[var(--color-neutral-bg)] px-3 py-2 text-[var(--color-text-muted)]">
          La ficha propuesta no tiene diferencias respecto a la actual.
        </p>
      )}

      {overflowsA4 && (
        <p role="alert" className="rounded-md bg-[var(--color-warning-bg)] px-3 py-2 text-[var(--color-warning)]">
          El contenido excede la altura de una página A4. No se recorta -- la ficha crece verticalmente.
        </p>
      )}

      {imageStatus && imageStatus !== 'ENCONTRADA' && (
        <p className="flex items-center gap-2 rounded-md bg-[var(--color-warning-bg)] px-3 py-2 text-[var(--color-warning)]">
          <StatusBadge label="Imagen" tone="warning" />
          {IMAGE_STATUS_LABEL[imageStatus]}
          {imageAdvertencia ? ` — ${imageAdvertencia}` : ''}
        </p>
      )}

      {(errores?.length ?? 0) > 0 && (
        <div className="rounded-md bg-[var(--color-danger-bg)] p-2 text-[var(--color-danger)]">
          <p className="font-semibold">Errores bloqueantes</p>
          <ul className="list-inside list-disc">
            {errores!.map((e, i) => (
              <li key={i}>{e}</li>
            ))}
          </ul>
        </div>
      )}

      {bloqueantes.length > 0 && (
        <div className="rounded-md bg-[var(--color-danger-bg)] p-2 text-[var(--color-danger)]">
          <p className="font-semibold">Especificaciones incompletas ({bloqueantes.length})</p>
          <ul className="list-none space-y-2">
            {bloqueantes.map((i) => (
              <li key={`${i.codigo}-${i.numero}`} className="border-l-2 border-[var(--color-danger)] pl-2">
                <p>
                  <span className="font-semibold">Pareja {i.numero}:</span> Campo{i.numero}/Valor{i.numero} {ESPECIFICACION_ISSUE_LABEL[i.codigo]}.
                </p>
                <p className="text-xs opacity-90">
                  Etiqueta actual: {i.campoActual.trim() || '(vacío)'} · Valor actual: {i.valorActual.trim() || '(vacío)'} · Severidad: error · Bloqueante: sí
                </p>
                {onFocusEspecificacion && (
                  <button type="button" className="mt-0.5 underline" onClick={() => onFocusEspecificacion(i.numero)}>
                    Ir al campo
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {(advertencias?.length ?? 0) > 0 && (
        <div className="rounded-md bg-[var(--color-warning-bg)] p-2 text-[var(--color-warning)]">
          <p className="font-semibold">Advertencias</p>
          <ul className="list-inside list-disc">
            {advertencias!.map((a, i) => (
              <li key={i}>{a}</li>
            ))}
          </ul>
        </div>
      )}

      {/* El bloque "Huecos intermedios (no bloqueante)" se retiró: desde la
          fase 2026-08-13 la discontinuidad es un ERROR, así que esos casos ya
          aparecen arriba, en "Especificaciones incompletas". Ninguna
          incidencia Campo/Valor es no bloqueante hoy. */}
    </div>
  )
}
