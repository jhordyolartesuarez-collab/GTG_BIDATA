/** A dónde mandar a un usuario autenticado que cayó en una ruta que su rol no
 * puede ver -- nunca una pantalla en blanco ni un 403 dentro de la app.
 * CONTROL_CALIDAD no tiene Dashboard ('/'), así que su base es fotos-fuentes. */
export function rutaBasePorRol(role: string | undefined): string {
  return role === 'CONTROL_CALIDAD' ? '/fotos-fuentes' : '/'
}

/** Única pantalla alcanzable con contraseña temporal (Fase 3, 2026-10-06). */
export const RUTA_CAMBIO_PASSWORD = '/cuenta/contrasena'
