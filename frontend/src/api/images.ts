// Cliente para el endpoint de imagen de producto (vista previa de ficha
// técnica). La imagen binaria se referencia por URL directa en un <img> (la
// cookie de sesión viaja automáticamente en peticiones same-site, igual que
// el resto de la app -- ver docs/AUTHENTICATION.md sección 3); el estado
// (encontrada/no encontrada/vacía/ilegible/ambigua) se consulta aparte para
// poder mostrar el mensaje "Imagen no disponible" sin depender de interpretar
// el evento onError de <img>.
import { apiRequest, BASE_URL } from './client'

export type ProductImageStatusValue = 'ENCONTRADA' | 'NO_ENCONTRADA' | 'VACIA' | 'ILEGIBLE' | 'AMBIGUA'

export interface ProductImageStatus {
  sku: string
  status: ProductImageStatusValue
  content_type: string | null
  size_bytes: number | null
  advertencia: string | null
}

export function obtenerEstadoImagen(sku: string, lNegocio?: string | null, signal?: AbortSignal) {
  return apiRequest<ProductImageStatus>(`/api/products/${encodeURIComponent(sku)}/image/status`, {
    query: lNegocio ? { l_negocio: lNegocio } : undefined,
    signal,
  })
}

/** URL directa para un <img src>, nunca una ruta local -- el backend resuelve
 * el SKU internamente (sección 15 del encargo). */
export function urlImagenProducto(sku: string, lNegocio?: string | null): string {
  const url = new URL(`/api/products/${encodeURIComponent(sku)}/image`, BASE_URL)
  if (lNegocio) url.searchParams.set('l_negocio', lNegocio)
  return url.toString()
}
