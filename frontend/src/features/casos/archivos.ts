// Validación de las fotos de un caso antes de subirlas: lo mismo que vuelve a
// validar el servidor (tipo, tamaño), dicho antes de gastar la subida.
export const TIPOS_FOTO = ['image/jpeg', 'image/png', 'image/webp']
const MAX_BYTES = 25 * 1024 * 1024

/** Lo mismo que valida el servidor, dicho antes de subir. */
export function problemaDeArchivo(f: File): string | null {
  if (!TIPOS_FOTO.includes(f.type)) return `«${f.name}» no es una foto JPEG, PNG o WebP.`
  if (f.size > MAX_BYTES) return `«${f.name}» pesa más de 25 MB.`
  if (f.size === 0) return `«${f.name}» está vacía.`
  return null
}
