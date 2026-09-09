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

export type ImageVariant = 'original' | 'derived' | 'derived_preview'

/** URL directa para un <img src>, nunca una ruta local -- el backend resuelve
 * el SKU internamente (sección 15 del encargo). */
export function urlImagenProducto(sku: string, lNegocio?: string | null, variant?: ImageVariant): string {
  const url = new URL(`/api/products/${encodeURIComponent(sku)}/image`, BASE_URL)
  if (lNegocio) url.searchParams.set('l_negocio', lNegocio)
  if (variant && variant !== 'original') url.searchParams.set('variant', variant)
  return url.toString()
}

// --- Procesamiento de fondo de imágenes (sección 6-8 del encargo) --------

export type ImageBackgroundClassification =
  | 'ALPHA_TRANSPARENCY_OK'
  | 'CHECKERBOARD_EMBEDDED'
  | 'UNIFORM_BACKGROUND'
  | 'COMPLEX_BACKGROUND'
  | 'ALREADY_PROCESSED'
  | 'INDETERMINATE'

export type ImageBackgroundMethod = 'NINGUNO' | 'FLOOD_FILL_UNIFORME' | 'CHECKERBOARD_TILE'
export type ImageBackgroundReviewState = 'PENDIENTE_REVISION' | 'APROBADA' | 'RECHAZADA' | 'USAR_ORIGINAL'

export interface ImageBackgroundState {
  sku: string
  carpeta: 'safari' | 'autopartes' | null
  clasificacion: ImageBackgroundClassification
  metodo: ImageBackgroundMethod
  tiene_derivado: boolean
  hash_original_corto: string | null
  hash_derivado_corto: string | null
  estado_revision: ImageBackgroundReviewState | null
  creado_at: string | null
  usuario: string | null
  revisado_por: string | null
  revisado_at: string | null
}

export function obtenerEstadoFondo(sku: string, signal?: AbortSignal) {
  return apiRequest<ImageBackgroundState>(`/api/products/${encodeURIComponent(sku)}/image/background`, { signal })
}

export function analizarFondo(sku: string, opts: { lNegocio?: string | null; force?: boolean } = {}) {
  return apiRequest<ImageBackgroundState>(`/api/products/${encodeURIComponent(sku)}/image/background/analyze`, {
    method: 'POST',
    query: {
      ...(opts.lNegocio ? { l_negocio: opts.lNegocio } : {}),
      ...(opts.force ? { force: true } : {}),
    },
  })
}

export function decidirFondo(sku: string, decision: 'APROBADA' | 'RECHAZADA' | 'USAR_ORIGINAL') {
  return apiRequest<ImageBackgroundState>(`/api/products/${encodeURIComponent(sku)}/image/background/decision`, {
    method: 'POST',
    body: { decision },
  })
}
