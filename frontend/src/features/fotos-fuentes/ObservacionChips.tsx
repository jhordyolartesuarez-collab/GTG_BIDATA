// Chips fijos de observación de calidad (OBSERVACIONES_CHIPS): el mismo
// control para el formulario de CapturaPanel, el panel de observación dentro
// de la hoja del visor (QC-A) y el buzón PWA. Agrupados por área (el sufijo
// del chip) en grilla de 2 columnas; el botón muestra el nombre sin el sufijo
// pero su nombre accesible sigue siendo el chip completo. `min-h-11`: mismo
// tamaño táctil que el resto de la app.
import { OBSERVACIONES_CHIPS, type ChipObservacion } from '../../api/fotosFuentes'

const AREAS = [
  ['CCA', 'calidad, daños y faltantes del envío'],
  ['BIDATA', 'descripción'],
  ['ID', 'diseño y web'],
] as const

export function ObservacionChips({ chips, onAlternar }: { chips: ChipObservacion[]; onAlternar: (chip: ChipObservacion) => void }) {
  return (
    <div className="space-y-3" role="group" aria-label="Observaciones de calidad">
      {AREAS.map(([area, tema]) => (
        <div key={area}>
          <p className="mb-1.5 text-xs text-[var(--color-text-muted)]">
            <span className="font-medium text-[var(--color-text)]">{area}</span> · {tema}
          </p>
          <div className="grid grid-cols-2 gap-2">
            {OBSERVACIONES_CHIPS.filter((chip) => chip.endsWith(`(${area})`)).map((chip) => {
              const activo = chips.includes(chip)
              return (
                <button
                  key={chip} type="button" aria-label={chip} aria-pressed={activo} onClick={() => onAlternar(chip)}
                  className={`min-h-11 rounded-full border px-3 py-1 text-sm leading-tight ${
                    activo
                      ? 'border-[var(--color-warning)] bg-[var(--color-warning-bg)] font-medium text-[var(--color-warning)]'
                      : 'border-[var(--color-border)] hover:bg-[var(--color-neutral-bg)]'
                  }`}
                >
                  {chip.slice(0, -(area.length + 3))}
                </button>
              )
            })}
          </div>
        </div>
      ))}
    </div>
  )
}
