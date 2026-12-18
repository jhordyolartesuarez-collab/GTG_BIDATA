// Buscar en el catálogo de un packing ya cargado por SKU, modelo o descripción
// -- sin mayúsculas ni tildes. Compartido por la grilla normal
// (CatalogoPackingGrid, filtra) y el visor en ventana propia
// (FotosFuentesPlantillaPage, resalta y salta entre coincidencias).
import type { TarjetaCatalogo } from '../../api/fotosFuentes'

/** Observación de calidad de cualquier motivo (CCA, BIDATA, ID…): filtro «Solo observaciones». */
export const tieneObservacion = (t: TarjetaCatalogo) => t.observaciones.veredicto === 'OBSERVACION'

/** Qué hojas se ven, en la vista del sistema y en la ventana propia. Es también el parámetro de la URL
 * (`?pendientes=1`, `?observaciones=1`): al abrir la otra vista sigue el mismo filtro. */
export type FiltroHojas = 'todas' | 'pendientes' | 'observaciones'
export const TEXTO_HOJAS: Record<FiltroHojas, string> = {
  todas: 'Todas las hojas', pendientes: 'Solo pendientes', observaciones: 'Solo observaciones',
}
export const hojasDeUrl = (params: URLSearchParams): FiltroHojas =>
  params.get('pendientes') === '1' ? 'pendientes' : params.get('observaciones') === '1' ? 'observaciones' : 'todas'
export const pasaHojas = (t: TarjetaCatalogo, hojas: FiltroHojas) =>
  hojas === 'pendientes' ? !t.observaciones.veredicto : hojas === 'observaciones' ? tieneObservacion(t) : true

// `normalize('NFD')` + quitar los diacríticos (stdlib, sin dependencia nueva)
// es la forma estándar de comparar sin tildes en JS.
export function normalizar(texto: string): string {
  return texto
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
}

export function coincideBusqueda(t: TarjetaCatalogo, termino: string): boolean {
  if (!termino) return true
  const n = normalizar(termino)
  return (
    normalizar(t.modelo).includes(n) ||
    normalizar(t.sku ?? '').includes(n) ||
    normalizar(t.descripcion ?? '').includes(n)
  )
}

/** Posiciones (en `tarjetas`) de las que coinciden; vacío sin término. */
export function indicesQueCoinciden(tarjetas: TarjetaCatalogo[], termino: string): number[] {
  if (!termino.trim()) return []
  return tarjetas.flatMap((t, i) => (coincideBusqueda(t, termino.trim()) ? [i] : []))
}
