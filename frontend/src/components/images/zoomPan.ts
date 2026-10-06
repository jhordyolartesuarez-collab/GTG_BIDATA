// Matemática pura del visor de imágenes (sin DOM, para poder probarla): la
// imagen se dibuja centrada en el contenedor con `translate(x, y) scale(s)`,
// donde `s` son píxeles de pantalla por píxel de la imagen (1 = tamaño
// original) y `x, y` el desplazamiento respecto del centro.
export interface Medidas {
  /** Contenedor visible. */
  ancho: number
  alto: number
  /** Imagen en píxeles propios (naturalWidth/Height). */
  imgAncho: number
  imgAlto: number
}

export interface Vista {
  /** Veces el ajuste a pantalla: 1 = la imagen entera a la vista. */
  zoom: number
  x: number
  y: number
}

export const ZOOM_MAX = 8

/** Escala a la que la imagen entra entera en el contenedor. */
export function escalaAjuste(m: Medidas): number {
  if (m.imgAncho <= 0 || m.imgAlto <= 0 || m.ancho <= 0 || m.alto <= 0) return 1
  return Math.min(m.ancho / m.imgAncho, m.alto / m.imgAlto)
}

/** Escala real en pantalla (1 = un píxel de la imagen por píxel de pantalla). */
export const escalaReal = (m: Medidas, zoom: number): number => escalaAjuste(m) * zoom

/** Zoom con el que la imagen se ve a tamaño original (1:1); nunca menos que el ajuste. */
export function zoomOriginal(m: Medidas): number {
  return Math.max(1, 1 / escalaAjuste(m))
}

export const limitarZoom = (zoom: number): number => Math.min(ZOOM_MAX, Math.max(1, zoom))

/** Mantiene la imagen sobre el contenedor: si es más chica que él se centra; si
 * es más grande, sus bordes no se separan de los del contenedor. */
export function limitarDesplazamiento(m: Medidas, zoom: number, x: number, y: number): { x: number; y: number } {
  const s = escalaReal(m, zoom)
  const holguraX = Math.max(0, (m.imgAncho * s - m.ancho) / 2)
  const holguraY = Math.max(0, (m.imgAlto * s - m.alto) / 2)
  // `|| 0`: sin holgura el resultado era -0, que no es igual a 0 para `toEqual` ni `Object.is`.
  return { x: Math.min(holguraX, Math.max(-holguraX, x)) || 0, y: Math.min(holguraY, Math.max(-holguraY, y)) || 0 }
}

/** Cambia el zoom dejando quieto el punto `(px, py)` (relativo al CENTRO del
 * contenedor): lo que está bajo el dedo o el cursor sigue ahí. */
export function zoomAlrededorDe(m: Medidas, vista: Vista, zoomNuevo: number, px: number, py: number): Vista {
  const zoom = limitarZoom(zoomNuevo)
  const razon = zoom / vista.zoom
  const { x, y } = limitarDesplazamiento(m, zoom, px - (px - vista.x) * razon, py - (py - vista.y) * razon)
  return { zoom, x, y }
}
