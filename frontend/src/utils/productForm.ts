// Formulario del editor de producto: nombres de campo y valores iniciales. Compartido
// entre el editor y las propuestas del modo Claude de la mascota (docs/MASCOTA.md),
// que se cargan en el mismo borrador del editor.
import type { Product } from '../types/api'

// Nombres lógicos alineados con backend/app/utils/editable_columns.py --
// nunca se inventan aquí, deben coincidir letra por letra con lo que el
// backend espera en `filas`.
export const SINGLE_FIELDS = [
  ['modelo', 'Modelo'],
  ['sku', 'SKU'],
  ['descripcion', 'Descripción'],
  ['marca', 'Marca'],
  ['codigo_familia', 'Código familia'],
  ['familia', 'Familia'],
  ['codigo_subfamilia', 'Código subfamilia'],
  ['subfamilia', 'Subfamilia'],
  ['lnegocio', 'L. Negocio'],
  ['orden', 'Orden'],
] as const

export const TEXT_FIELDS = [
  ['aplicacion', 'Aplicación'],
  ['recomendaciones', 'Recomendaciones'],
  ['observaciones', 'Observaciones'],
] as const

export function buildInitialForm(producto: Product | null): Record<string, string> {
  if (!producto) return {}
  const form: Record<string, string> = {}
  for (const [name] of SINGLE_FIELDS) {
    const value = (producto as unknown as Record<string, unknown>)[name === 'lnegocio' ? 'l_negocio' : name]
    form[name] = value == null ? '' : String(value)
  }
  for (const [name] of TEXT_FIELDS) {
    const value = (producto as unknown as Record<string, unknown>)[name]
    form[name] = value == null ? '' : String(value)
  }
  for (const item of producto.especificaciones) {
    form[`campo${item.numero}`] = item.campo ?? ''
    form[`valor${item.numero}`] = item.valor ?? ''
  }
  for (const item of producto.caracteristicas) {
    form[`carac${item.numero}`] = item.carac ?? ''
    if (item.valor_header) form[`valorpunto${item.numero}`] = item.valor ?? ''
  }
  return form
}
