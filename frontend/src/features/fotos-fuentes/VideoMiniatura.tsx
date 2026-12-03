// Un video ya subido (Producto o Evidencia): una portada con el primer cuadro mientras se ve la
// lista, y un toque lo abre a pantalla completa para verlo grande en el celular. Mientras llega
// se ve "cargando" en vez de un recuadro negro (2026-11-07).
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useFocusTrap } from '../../hooks/useFocusTrap'

export function VideoMiniatura({ src, etiqueta, children }: {
  src: string
  /** Para el lector de pantalla y el título del visor: "Video 1 de Producto". */
  etiqueta: string
  /** Botones encima de la portada (borrar, mover). */
  children?: ReactNode
}) {
  const [lista, setLista] = useState<string | null>(null)
  const [abierto, setAbierto] = useState(false)
  return (
    <div className="relative">
      <button
        type="button" aria-label={`Ver ${etiqueta} en grande`} onClick={() => setAbierto(true)}
        className="relative block aspect-video w-full overflow-hidden rounded bg-black"
      >
        {/* `#t=0.1`: el navegador baja solo el comienzo y muestra ese cuadro como portada. */}
        <video
          src={`${src}#t=0.1`} preload="metadata" muted playsInline aria-hidden="true" tabIndex={-1}
          onLoadedData={() => setLista(src)} onLoadedMetadata={() => setLista(src)} onError={() => setLista(src)}
          className="pointer-events-none h-full w-full object-contain"
        />
        {lista !== src && <span className="skeleton-loading absolute inset-0" aria-hidden="true" />}
        <span className="absolute inset-0 flex items-center justify-center" aria-hidden="true">
          <span className="flex h-12 w-12 items-center justify-center rounded-full bg-black/60 text-xl text-white">▶</span>
        </span>
      </button>
      {children}
      {abierto && <VisorVideo src={src} etiqueta={etiqueta} onCerrar={() => setAbierto(false)} />}
    </div>
  )
}

/** El video a pantalla completa, con sus controles de siempre (pausa, adelantar, volumen). */
export function VisorVideo({ src, etiqueta, onCerrar }: { src: string; etiqueta: string; onCerrar: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref, onCerrar)
  const [cargando, setCargando] = useState(true)
  useEffect(() => {
    const alTeclear = (e: KeyboardEvent) => { if (e.key === 'Escape') onCerrar() }
    window.addEventListener('keydown', alTeclear)
    return () => window.removeEventListener('keydown', alTeclear)
  }, [onCerrar])
  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label={etiqueta} className="modal-enter fixed inset-0 z-50 flex flex-col bg-black text-white">
      <div className="flex items-center justify-between gap-2 p-2">
        <span className="truncate text-sm">{etiqueta}</span>
        <button
          type="button" aria-label="Cerrar video" onClick={onCerrar}
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-white/15 text-xl"
        >
          ✕
        </button>
      </div>
      <div className="relative flex min-h-0 flex-1 items-center justify-center">
        <video
          src={src} controls autoPlay playsInline className="max-h-full max-w-full"
          onCanPlay={() => setCargando(false)} onPlaying={() => setCargando(false)}
          onWaiting={() => setCargando(true)} onError={() => setCargando(false)}
        />
        {cargando && (
          <span role="status" className="pointer-events-none absolute rounded-full bg-black/70 px-4 py-2 text-sm">
            Cargando video…
          </span>
        )}
      </div>
    </div>
  )
}
