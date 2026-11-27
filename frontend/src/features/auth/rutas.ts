/** A dónde mandar a un usuario autenticado que cayó en una ruta que su rol no
 * puede ver -- nunca una pantalla en blanco ni un 403 dentro de la app.
 * CONTROL_CALIDAD no tiene Dashboard ('/'), así que su base es fotos-fuentes;
 * SOLICITANTE (técnicos y otras áreas) solo tiene el almacén de repuestos. */
export function rutaBasePorRol(role: string | undefined): string {
  if (role === 'CONTROL_CALIDAD' || role === 'MARKETING') return '/fotos-fuentes'
  return role === 'SOLICITANTE' || role === 'GARANTIAS' ? '/almacen' : '/'
}

/** Almacén de repuestos (2026-10-22): todos los roles consultan y piden.
 * GARANTIAS (2026-11-27): pide repuestos y además mira los packings en lectura. */
export const ROLES_ALMACEN = ['ADMINISTRADOR', 'CONTROL_CALIDAD', 'SOLICITANTE', 'GARANTIAS']

/** Roles que ven Control Packing UL. */
export const ROLES_PACKING = ['ADMINISTRADOR', 'CONTROL_CALIDAD', 'MARKETING', 'GARANTIAS']

/** MARKETING (2026-11-24) y GARANTIAS: solo miran los packings de Control Packing UL; el
 * servidor les rechaza toda escritura (`require_ver_packing`), esto solo oculta los botones. */
export const esSoloLectura = (role: string | undefined) => role === 'MARKETING' || role === 'GARANTIAS'

/** Cuenta y contraseña: todos los roles (una contraseña temporal hay que poder cambiarla). */
export const ROLES_CUENTA = [...ROLES_ALMACEN, 'MARKETING']

/** Única pantalla alcanzable con contraseña temporal (Fase 3, 2026-10-06). */
export const RUTA_CAMBIO_PASSWORD = '/cuenta/contrasena'
