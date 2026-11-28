// Zonas para pasar de foto en TODOS los carruseles (tarjetas del packing y visor a pantalla completa):
// en vez de dos flechitas, un rectángulo alto a cada lado; tocar cualquier punto adentro mueve.

/** `etiqueta`: prefijo del nombre accesible («Foto» → «Foto anterior» / «Foto siguiente»).
 * `className`: posición vertical (por defecto todo el alto del contenedor, que debe ser `relative`). */
export function ZonasPaso({ onMover, anterior = true, siguiente = true, etiqueta = 'Foto', className = 'inset-y-0' }: {
  onMover: (paso: -1 | 1) => void
  anterior?: boolean
  siguiente?: boolean
  etiqueta?: string
  className?: string
}) {
  // El pointerdown no sigue hacia arriba: el visor captura el puntero para arrastrar/deslizar y,
  // si lo recibe, el clic nunca llega a la zona (por eso las flechas del visor no respondían).
  // Rectángulo visible (fondo + borde claro, se nota sobre foto clara y sobre el negro del visor).
  const zona = `absolute ${className} z-10 flex w-1/4 min-w-9 max-w-40 items-center justify-center rounded bg-black/25 text-white `
    + 'ring-1 ring-inset ring-white/25 transition-colors hover:bg-black/45 focus-visible:bg-black/45'
  const flecha = 'text-4xl leading-none [text-shadow:0_1px_3px_rgb(0_0_0/0.8)]'
  return (
    <>
      {anterior && (
        <button
          type="button" aria-label={`${etiqueta} anterior`} onPointerDown={(e) => e.stopPropagation()} onClick={() => onMover(-1)}
          className={`${zona} left-0`}
        >
          <span aria-hidden="true" className={flecha}>‹</span>
        </button>
      )}
      {siguiente && (
        <button
          type="button" aria-label={`${etiqueta} siguiente`} onPointerDown={(e) => e.stopPropagation()} onClick={() => onMover(1)}
          className={`${zona} right-0`}
        >
          <span aria-hidden="true" className={flecha}>›</span>
        </button>
      )}
    </>
  )
}
