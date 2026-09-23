import { useEffect, useRef, useState } from 'react'
import { useFocusTrap } from '../../hooks/useFocusTrap'

/** Overlay simple para ver una imagen en grande -- no había ningún visor ni
 * lightbox reutilizable en la app (los modales existentes son de diálogo,
 * no de imagen). Genérico a propósito: cualquier miniatura de la app puede
 * abrir esto con solo pasarle la URL. Mismo patrón que `CameraCapture`
 * (overlay `fixed inset-0`, `useFocusTrap` para Escape + foco atrapado).
 *
 * Fase 6: `srcInicial` (opcional) -- la miniatura CHICA que el usuario ya
 * tenía en pantalla (y que el navegador ya tiene en caché) se muestra de
 * entrada, instantánea, mientras `src` (la grande) carga atrás. Sin esto el
 * overlay se queda negro hasta que la grande baje entera por Funnel. Sin
 * `srcInicial`, se comporta exactamente igual que antes. */
export function ImagePreview({ src, srcInicial, onCerrar }: { src: string; srcInicial?: string; onCerrar: () => void }) {
  const containerRef = useRef<HTMLDivElement>(null)
  // `srcCargada`: la última `src` (grande) que ya terminó de precargar --
  // no un booleano, para no necesitar resetearlo sincrónicamente en el
  // efecto cuando `src` cambia (dispara la regla de lint de cascading
  // renders); `mostrar` de abajo compara directo contra `src` actual.
  const [srcCargada, setSrcCargada] = useState<string | null>(null)
  useFocusTrap(containerRef, onCerrar)

  useEffect(() => {
    if (!srcInicial) return
    let cancelado = false
    const img = new Image()
    img.onload = () => { if (!cancelado) setSrcCargada(src) }
    img.src = src
    return () => { cancelado = true }
  }, [src, srcInicial])

  const mostrar = srcCargada === src || !srcInicial ? src : srcInicial

  return (
    <div
      ref={containerRef} role="dialog" aria-modal="true" aria-label="Vista previa de la foto"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/90 p-4"
      onClick={onCerrar}
    >
      <img
        src={mostrar} alt=""
        className="max-h-full max-w-full object-contain" onClick={(e) => e.stopPropagation()}
      />
      <button
        type="button" className="btn-secondary absolute right-4 top-4 bg-black/60 text-white"
        onClick={onCerrar} aria-label="Cerrar vista previa"
      >
        ✕
      </button>
    </div>
  )
}
