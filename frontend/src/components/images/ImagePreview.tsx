import { VisorImagen } from './VisorImagen'

/** Ver UNA imagen en grande -- genérico a propósito: cualquier miniatura de la
 * app puede abrir esto con solo pasarle la URL. Es el visor completo
 * (`VisorImagen`: zoom, tamaño original, descargar) con una sola foto.
 *
 * Fase 6: `srcInicial` (opcional) -- la miniatura CHICA que el usuario ya
 * tenía en pantalla (y que el navegador ya tiene en caché) se muestra de
 * entrada, instantánea, mientras `src` (la grande) carga atrás. Sin esto el
 * overlay se queda negro hasta que la grande baje entera por Funnel.
 *
 * 2026-10-05: `srcOriginal` (opcional) -- el archivo guardado sin reducir; el
 * botón "Tamaño original" lo pide y lo muestra a 1:1. Sin él, `src` ya es el
 * original. Para varias fotos con flechas, usar `VisorImagen` con `items`. */
export function ImagePreview({ src, srcInicial, srcOriginal, nombre, onCerrar }: {
  src: string; srcInicial?: string; srcOriginal?: string; nombre?: string; onCerrar: () => void
}) {
  return <VisorImagen items={[{ src, srcInicial, srcOriginal, nombre }]} onCerrar={onCerrar} />
}
