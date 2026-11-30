// Piezas visuales del almacén compartidas por Consulta, Solicitudes, Kardex e I/O.
import { useRef, useState } from 'react'
import { urlImagenProducto } from '../../api/images'

/** Foto del repuesto (por su SKU) o, con borde punteado y el modelo debajo, la del
 * producto que nombra su descripción: así nunca se confunde con el repuesto.
 * Tocarla la abre en grande (vista previa); se cierra con Esc, el botón o tocando fuera. */
export function FotoRepuesto({ foto_sku, foto_modelo, tam = 64, alt }: { foto_sku: string | null; foto_modelo: string | null; tam?: number; alt?: string }) {
  const [fallo, setFallo] = useState(false)
  const vista = useRef<HTMLDialogElement>(null)
  const titulo = foto_modelo ? `Foto del producto ${foto_modelo}, no del repuesto` : alt
  const url = foto_sku && !fallo ? urlImagenProducto(foto_sku) : null
  return (
    <figure className="flex flex-none flex-col items-center gap-0.5" style={{ width: tam }} title={titulo}>
      <div className={`alm-foto ${foto_modelo ? 'alm-foto--ref' : ''}`} style={{ width: tam, height: tam }}>
        {url ? (
          <button type="button" className="h-full w-full cursor-zoom-in" aria-label={`Ver en grande${titulo ? `: ${titulo}` : ''}`}
            onClick={() => vista.current?.showModal?.()}>
            <img src={url} alt={titulo ?? ''} loading="lazy" decoding="async" onError={() => setFallo(true)} />
          </button>
        ) : (
          <svg viewBox="0 0 24 24" width={tam / 2.4} height={tam / 2.4} fill="none" stroke="currentColor" strokeWidth="1.6"
            strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M7 10h3v-3l-3.5 -3.5a6 6 0 0 1 8 8l6 6a2 2 0 0 1 -3 3l-6 -6a6 6 0 0 1 -8 -8l3.5 3.5" />
          </svg>
        )}
      </div>
      {foto_modelo && (
        <figcaption className="max-w-full truncate text-[10px] leading-tight text-[var(--color-text-muted)]">
          {tam >= 56 ? `ref. ${foto_modelo}` : 'ref.'}
        </figcaption>
      )}
      {url && (
        <dialog ref={vista} className="alm-vista" aria-label={titulo ?? 'Foto'}
          onClick={(e) => { if (e.target === e.currentTarget) e.currentTarget.close() }}>
          <img src={url} alt={titulo ?? ''} />
          {titulo && <p className="text-sm">{titulo}</p>}
          <form method="dialog"><button type="submit" className="btn-secondary">Cerrar</button></form>
        </dialog>
      )}
    </figure>
  )
}

/** − cantidad + al estilo carrito. Bajar de 1 quita el repuesto (llama con 0). */
export function Cantidad({ valor, max, onCambio, nombre }: { valor: number; max: number; onCambio: (n: number) => void; nombre: string }) {
  return (
    <div className="dropdown-enter flex items-center gap-1" role="group" aria-label={`Cantidad de ${nombre}`}>
      <button type="button" className="btn-secondary w-11 px-0 text-base" aria-label={valor <= 1 ? `Quitar ${nombre}` : 'Uno menos'}
        onClick={() => onCambio(valor - 1)}>{valor <= 1 ? '×' : '−'}</button>
      <input type="number" inputMode="numeric" min={1} max={max} aria-label="Cantidad" value={valor}
        className="input-field w-16 text-center text-base"
        onChange={(e) => onCambio(Math.min(max, Math.max(1, Math.trunc(Number(e.target.value)) || 1)))} />
      <button type="button" className="btn-secondary w-11 px-0 text-base" aria-label="Uno más" disabled={valor >= max}
        onClick={() => onCambio(valor + 1)}>+</button>
    </div>
  )
}

/** Barra fina: disponible (verde) y reservado (ámbar) sobre el saldo. */
export function BarraStock({ saldo, reservado }: { saldo: number; reservado: number }) {
  const pct = (n: number) => `${saldo > 0 ? Math.max(0, Math.min(100, (n / saldo) * 100)) : 0}%`
  return (
    <div className="alm-barra min-w-12 flex-1" title={`${saldo - reservado} disponible(s), ${reservado} reservado(s)`} aria-hidden="true">
      <span style={{ width: pct(saldo - reservado), background: 'var(--color-success)' }} />
      <span style={{ width: pct(reservado), background: 'var(--color-warning)' }} />
    </div>
  )
}
