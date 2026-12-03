// Ventana para elegir el peso del resumen de calidad antes de descargarlo
// (2026-10-09). Los informes de marketing eligen el peso dentro de su vista previa.
import { useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { CalidadInforme, OpcionPesoInforme } from '../../api/fotosFuentes'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { SelectorPesoInforme } from './SelectorPesoInforme'

export function ElegirPesoInforme({ opciones, titulo, onDescargar, onCerrar }: {
  opciones: OpcionPesoInforme[]; titulo: string; onDescargar: (c: CalidadInforme) => void; onCerrar: () => void
}) {
  const [calidad, setCalidad] = useState<CalidadInforme>('original')
  const panel = useRef<HTMLDivElement>(null)
  useFocusTrap(panel, onCerrar)
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div ref={panel} role="dialog" aria-modal="true" aria-label={`Peso de ${titulo}`}
        className="modal-enter flex w-full max-w-md flex-col gap-3 rounded-lg bg-[var(--color-bg)] p-4 text-[var(--color-text)] shadow-xl">
        <h2 className="text-base font-semibold">{titulo}</h2>
        <p className="text-sm text-[var(--color-text-muted)]">
          Elige cuánto debe pesar el PDF. Las versiones media y baja llevan las fotos más livianas; el original no pierde calidad.
        </p>
        <div className="flex flex-col gap-1">
          <SelectorPesoInforme opciones={opciones} valor={calidad} onCambio={setCalidad} />
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onCerrar}>Cancelar</button>
          <button type="button" className="btn-primary" onClick={() => onDescargar(calidad)}>⬇ Descargar</button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
