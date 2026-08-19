// Insignia de estado reutilizable. Nunca transmite el estado solo por
// color -- siempre incluye el texto (sección 31: accesibilidad).
export type BadgeTone = 'success' | 'danger' | 'warning' | 'info' | 'neutral' | 'calculated'

const TONE_CLASSES: Record<BadgeTone, string> = {
  success: 'bg-[var(--color-success-bg)] text-[var(--color-success)]',
  danger: 'bg-[var(--color-danger-bg)] text-[var(--color-danger)]',
  warning: 'bg-[var(--color-warning-bg)] text-[var(--color-warning)]',
  info: 'bg-[var(--color-info-bg)] text-[var(--color-info)]',
  neutral: 'bg-[var(--color-neutral-bg)] text-[var(--color-neutral)]',
  calculated: 'bg-[var(--color-calculated-bg)] text-[var(--color-calculated)]',
}

export function StatusBadge({ label, tone }: { label: string; tone: BadgeTone }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${TONE_CLASSES[tone]}`}
    >
      {label}
    </span>
  )
}

export function toneForVigente(vigente: string | null | undefined): BadgeTone {
  if (vigente === 'VIGENTE') return 'success'
  if (vigente === 'DESCONTINUADO') return 'danger'
  return 'neutral'
}

export function toneForFtWeb(ftWeb: string | null | undefined): BadgeTone {
  if (ftWeb === 'SI') return 'success'
  if (ftWeb === 'NO') return 'neutral'
  return 'neutral'
}

export function toneForBool(hasError: boolean): BadgeTone {
  return hasError ? 'danger' : 'success'
}

/** CALCULADO AUTOMÁTICAMENTE -- etiqueta requerida (sección 22) para CI/CJ/CK/CL. */
export function CalculatedTag() {
  return <StatusBadge label="CALCULADO AUTOMÁTICAMENTE" tone="calculated" />
}
