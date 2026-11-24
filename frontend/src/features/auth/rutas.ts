/** A dónde mandar a un usuario autenticado que cayó en una ruta que su rol no
 * puede ver -- nunca una pantalla en blanco ni un 403 dentro de la app.
 * CONTROL_CALIDAD no tiene Dashboard ('/'), así que su base es fotos-fuentes;
 * SOLICITANTE (técnicos y otras áreas) solo tiene el almacén de repuestos. */
export function rutaBasePorRol(role: string | undefined): string {
  if (role === 'CONTROL_CALIDAD' || role === 'MARKETING') return '/fotos-fuentes'
  return role === 'SOLICITANTE' ? '/almacen' : '/'
}

/** Almacén de repuestos (2026-10-22): todos los roles consultan y piden. */
export const ROLES_ALMACEN = ['ADMINISTRADOR', 'CONTROL_CALIDAD', 'SOLICITANTE']

/** MARKETING (2026-11-24): solo mira los packings de Control Packing UL; el
 * servidor le rechaza toda escritura (`require_ver_packing`), esto solo oculta los botones. */
export const esSoloLectura = (role: string | undefined) => role === 'MARKETING'

/** Cuenta y contraseña: todos los roles (una contraseña temporal hay que poder cambiarla). */
export const ROLES_CUENTA = [...ROLES_ALMACEN, 'MARKETING']

/** Única pantalla alcanzable con contraseña temporal (Fase 3, 2026-10-06). */
export const RUTA_CAMBIO_PASSWORD = '/cuenta/contrasena'
