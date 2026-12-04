// La barra de pasos del estado en Garantías (2026-12-04): cada tramo crece al aparecer (.alm-paso).
import type { PedidoOT } from '../../api/otPacking'
import { COLOR, NOMBRE, PASOS, estadoDe, etiqueta, fechaCorta, vistoEn } from './estadoOT'

/** Abierto → En proceso → Terminado → Cerrado; cada tramo crece al aparecer. Anulada: todo apagado. */
export function PasosOT({ p }: { p: PedidoOT }) {
  const e = estadoDe(p)
  if (!e) return null
  const anulada = e === 'Anulado'
  const hasta = PASOS.indexOf(e)
  const color = COLOR[etiqueta(p).tono]
  return (
    <ol className="m-0 grid list-none grid-cols-4 gap-1.5 p-0" aria-label={`En Garantías: ${NOMBRE[e]}`}>
      {PASOS.map((paso, i) => {
        const hecho = !anulada && i <= hasta
        const visto = vistoEn(p, paso)
        return (
          <li key={paso} className="flex min-w-0 flex-col gap-1">
            {/* `flex: none`: .alm-paso crece a lo ancho en una fila; aquí va en columna. */}
            <span className="alm-paso" style={{ flex: 'none' }} aria-hidden="true">
              {(hecho || (anulada && i === 0)) && (
                <span style={{ width: '100%', background: anulada ? 'var(--color-border)' : color, animationDelay: `${i * 90}ms` }} />
              )}
            </span>
            <span className={`truncate text-xs ${i === hasta ? 'font-bold' : 'font-medium'} ${hecho ? 'text-[var(--color-text)]' : 'text-[var(--color-text-muted)]'}`}>
              {NOMBRE[paso]}
            </span>
            <span className="text-[11px] text-[var(--color-text-muted)]">{visto && hecho ? fechaCorta(visto) : ' '}</span>
          </li>
        )
      })}
    </ol>
  )
}
