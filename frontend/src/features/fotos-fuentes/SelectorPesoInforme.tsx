// Elegir el peso del informe antes de descargarlo (2026-10-09): original, medio
// o bajo, cada uno con lo que pesa. Existe porque Thunderbird no deja adjuntar
// archivos de más de ~121 MB. Solo se ofrecen versiones más livianas que la
// original (las decide el servidor); nunca es un ZIP.
import type { CalidadInforme, OpcionPesoInforme } from '../../api/fotosFuentes'
import { formatearPeso, LIMITE_CORREO_BYTES } from './pesoInforme'

export function SelectorPesoInforme({ opciones, valor, onCambio, deshabilitado = false }: {
  opciones: OpcionPesoInforme[]; valor: CalidadInforme; onCambio: (c: CalidadInforme) => void; deshabilitado?: boolean
}) {
  if (opciones.length < 2) return null
  return (
    <fieldset className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm" disabled={deshabilitado}>
      <legend className="sr-only">Peso del archivo</legend>
      <span className="text-xs text-[var(--color-text-muted)]">Peso:</span>
      {opciones.map((o) => (
        <label key={o.calidad} className="flex cursor-pointer items-center gap-1">
          <input type="radio" name="peso-informe" checked={valor === o.calidad} onChange={() => onCambio(o.calidad)} />
          <span>{o.etiqueta} · {o.exacto ? '' : '≈ '}{formatearPeso(o.bytes)}</span>
          {o.bytes > LIMITE_CORREO_BYTES && <span className="text-xs text-[var(--color-warning)]">(no cabe en Thunderbird)</span>}
        </label>
      ))}
    </fieldset>
  )
}
