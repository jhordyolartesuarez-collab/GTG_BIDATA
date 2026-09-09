/**
 * ÚNICO sitio donde se construye y se lee la URL del listado de productos.
 *
 * Antes cada tarjeta del dashboard escribía su propio `to="/productos?..."` a
 * mano -- y las siete filas de "Pendientes por sección" simplemente no
 * escribían ningún parámetro, así que navegaban al listado completo sin
 * filtrar. Centralizarlo aquí es lo que evita que vuelva a pasar: quien
 * enlaza al listado llama a `buildProductsUrl`, y quien lo lee llama a
 * `parseProductFilters`; nadie manipula `URLSearchParams` por su cuenta.
 *
 * La URL es la fuente de verdad del filtro. De ahí salen gratis, sin estado
 * extra: recarga directa, gesto Atrás del navegador, y compartir el enlace
 * dentro de una sesión autenticada.
 *
 * No existe parámetro de "URL de retorno": volver al dashboard navega siempre
 * a la ruta interna fija `/`. Es la misma decisión que ya documenta
 * docs/SEARCH_EDIT_WORKSPACE.md -- nunca se acepta una URL externa como
 * destino, así que no hay superficie de open-redirect que validar.
 */

export interface ProductFilters {
  marca?: string
  familia?: string
  subfamilia?: string
  l_negocio?: string
  ft_web_actual?: string
  vigente_actual?: string
  con_errores?: boolean
  /** Ids del catálogo de `/api/dashboard/filtros`. OR entre ellos. */
  pendiente?: string[]
  q?: string
}

/** Marca que el filtro llegó desde el dashboard, para poder ofrecer "Volver al
 * dashboard" sin depender del historial del navegador (que puede no tenerlo:
 * recarga directa, enlace compartido, pestaña nueva). */
export const ORIGEN_DASHBOARD = 'dashboard'

const CLAVES_TEXTO = [
  'marca', 'familia', 'subfamilia', 'l_negocio', 'ft_web_actual', 'vigente_actual', 'q',
] as const

export function buildProductsUrl(filters: ProductFilters, origen?: string): string {
  const params = new URLSearchParams()
  for (const clave of CLAVES_TEXTO) {
    const valor = filters[clave]
    if (valor) params.set(clave, valor)
  }
  if (filters.con_errores) params.set('con_errores', 'true')
  for (const id of filters.pendiente ?? []) params.append('pendiente', id)
  if (origen) params.set('origen', origen)
  const qs = params.toString()
  return qs ? `/productos?${qs}` : '/productos'
}

export function parseProductFilters(params: URLSearchParams): ProductFilters {
  const filters: ProductFilters = {}
  for (const clave of CLAVES_TEXTO) {
    const valor = params.get(clave)
    if (valor) filters[clave] = valor
  }
  if (params.get('con_errores') === 'true') filters.con_errores = true
  const pendiente = params.getAll('pendiente').filter(Boolean)
  if (pendiente.length > 0) filters.pendiente = pendiente
  return filters
}

export function contarFiltros(filters: ProductFilters): number {
  return (
    CLAVES_TEXTO.filter((c) => filters[c]).length +
    (filters.con_errores ? 1 : 0) +
    (filters.pendiente?.length ?? 0)
  )
}

/** Quita UN filtro sin tocar los demás. Para `pendiente` quita solo el id
 * indicado, no la lista entera (sección 12: "permite quitar un filtro sin
 * borrar los demás"). */
export function quitarFiltro(
  params: URLSearchParams,
  clave: keyof ProductFilters,
  valor?: string,
): URLSearchParams {
  const next = new URLSearchParams(params)
  if (clave === 'pendiente' && valor) {
    const restantes = next.getAll('pendiente').filter((v) => v !== valor)
    next.delete('pendiente')
    for (const v of restantes) next.append('pendiente', v)
  } else {
    next.delete(clave)
  }
  next.set('page', '1')
  return next
}
