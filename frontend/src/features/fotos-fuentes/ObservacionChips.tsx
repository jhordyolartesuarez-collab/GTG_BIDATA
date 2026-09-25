// Chips fijos de observación de calidad (OBSERVACIONES_CHIPS): el mismo
// control para el formulario de CapturaPanel y para el panel de observación
// dentro de la hoja del visor (QC-A). `min-h-11`: mismo tamaño táctil que el
// resto de la app.
import { OBSERVACIONES_CHIPS, type ChipObservacion } from '../../api/fotosFuentes'

export function ObservacionChips({ chips, onAlternar }: { chips: ChipObservacion[]; onAlternar: (chip: ChipObservacion) => void }) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label="Observaciones de calidad">
      {OBSERVACIONES_CHIPS.map((chip) => {
        const activo = chips.includes(chip)
        return (
          <button
            key={chip} type="button" aria-pressed={activo} onClick={() => onAlternar(chip)}
            className={`min-h-11 rounded-full border px-3 py-1 text-sm ${
              activo
                ? 'border-[var(--color-warning)] bg-[var(--color-warning-bg)] font-medium text-[var(--color-warning)]'
                : 'border-[var(--color-border)] hover:bg-[var(--color-neutral-bg)]'
            }`}
          >
            {chip}
          </button>
        )
      })}
    </div>
  )
}
