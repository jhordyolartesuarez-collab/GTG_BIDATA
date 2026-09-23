import { useRef } from 'react'
import { useFocusTrap } from '../../hooks/useFocusTrap'

/** Overlay simple para ver una imagen en grande -- no había ningún visor ni
 * lightbox reutilizable en la app (los modales existentes son de diálogo,
 * no de imagen). Genérico a propósito: cualquier miniatura de la app puede
 * abrir esto con solo pasarle la URL. Mismo patrón que `CameraCapture`
 * (overlay `fixed inset-0`, `useFocusTrap` para Escape + foco atrapado). */
export function ImagePreview({ src, onCerrar }: { src: string; onCerrar: () => void }) {
  const containerRef = useRef<HTMLDivElement>(null)
  useFocusTrap(containerRef, onCerrar)
  return (
    <div
      ref={containerRef} role="dialog" aria-modal="true" aria-label="Vista previa de la foto"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/90 p-4"
      onClick={onCerrar}
    >
      <img src={src} alt="" className="max-h-full max-w-full object-contain" onClick={(e) => e.stopPropagation()} />
      <button
        type="button" className="btn-secondary absolute right-4 top-4 bg-black/60 text-white"
        onClick={onCerrar} aria-label="Cerrar vista previa"
      >
        ✕
      </button>
    </div>
  )
}
