// Buscar en el catálogo de un packing ya cargado por SKU, modelo o descripción
// -- sin mayúsculas ni tildes. Compartido por la grilla normal
// (CatalogoPackingGrid, filtra) y el visor en ventana propia
// (FotosFuentesPlantillaPage, resalta y salta entre coincidencias).
import type { TarjetaCatalogo } from '../../api/fotosFuentes'

/** Observación de calidad de cualquier motivo (CCA, BIDATA, ID…): filtro «Solo observaciones». */
export const tieneObservacion = (t: TarjetaCatalogo) => t.observaciones.veredicto === 'OBSERVACION'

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
