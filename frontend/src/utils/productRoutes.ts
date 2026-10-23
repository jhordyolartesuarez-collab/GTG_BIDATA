// Construcción centralizada de URLs hacia el editor de un producto. Nunca se
// concatena Modelo directamente en un pathname (ver CLAUDE.md / corrección de
// enrutamiento 2026-08-05): Modelo puede contener '/', y un segmento de path
// con '/' codificado (%2F) se rompe tanto en el navegador (recarga directa)
// como en el backend (Starlette decodifica %2F antes de resolver la ruta).
// Por eso Modelo viaja como query parameter, nunca como segmento de path.
const PRODUCT_EDIT_PATH = '/productos/editar'
const TECHNICAL_SHEET_PATH = '/ficha'
const CREATE_FROM_ZK_PATH = '/productos/nuevo-desde-zk'

/** `pendiente` (id del catálogo de pendientes): el editor abre y enfoca el
 * campo donde se corrige -- "Llévame a corregirlo" de la mascota. */
export function buildProductEditUrl(modelo: string, pendiente?: string): string {
  const params = new URLSearchParams({ modelo })
  if (pendiente) params.set('pendiente', pendiente)
  return `${PRODUCT_EDIT_PATH}?${params.toString()}`
}

/** Alta desde ZK en lote (T7 del plan de conexión de pantallas): un Modelo
 * por parámetro `modelo` repetido -- `CreateFromZkPage` lee `getAll('modelo')`.
 * Misma regla de Modelo-como-query-parameter que `buildProductEditUrl`. */
export function buildCreateFromZkUrl(modelos: string[]): string {
  const params = new URLSearchParams()
  for (const modelo of modelos) params.append('modelo', modelo)
  return `${CREATE_FROM_ZK_PATH}?${params.toString()}`
}

/** Packing con modelos mezclados (algunos ya existen, piden edición; otros
 * son nuevos, piden alta) -- ver `PackingRevisionCompletaPage`. Combina los
 * `modelo` repetidos de `buildCreateFromZkUrl` con `origen=workspace`
 * (`EditGridPage`, que ya tiene `workspace.resultados` puesto por "Enviar a
 * grilla"): ningún parámetro choca con el otro. */
export function buildPackingRevisionCompletaUrl(modelosParaAlta: string[]): string {
  const params = new URLSearchParams({ origen: 'workspace' })
  for (const modelo of modelosParaAlta) params.append('modelo', modelo)
  return `/productos/packing-revision-completa?${params.toString()}`
}

/** Ficha técnica a pantalla completa en su propia pestaña. Misma regla que
 * arriba (Modelo como query parameter) y misma protección de sesión: la ruta
 * está detrás de ProtectedRoute, no es pública y no lleva datos del producto
 * en la URL -- solo su Modelo, que ya viaja en la URL del editor. */
export function buildTechnicalSheetUrl(modelo: string): string {
  const params = new URLSearchParams({ modelo })
  return `${TECHNICAL_SHEET_PATH}?${params.toString()}`
}

export function parseProductEditSearch(searchParams: URLSearchParams): { modelo: string | null; pendiente: string | null } {
  const modelo = searchParams.get('modelo')
  return { modelo: modelo && modelo.trim() !== '' ? modelo : null, pendiente: searchParams.get('pendiente') || null }
}
