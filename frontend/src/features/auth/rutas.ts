/** A dónde mandar a un usuario autenticado que cayó en una ruta que su rol no
 * puede ver -- nunca una pantalla en blanco ni un 403 dentro de la app.
 * CONTROL_CALIDAD no tiene Dashboard ('/'), así que su base es fotos-fuentes;
 * SOLICITANTE (técnicos y otras áreas) solo tiene el almacén de repuestos. */
export function rutaBasePorRol(role: string | undefined): string {
  if (role === 'OPERACIONES') return '/operaciones'
  if (role === 'CONTROL_CALIDAD' || role === 'MARKETING' || role === 'IMPORTACIONES') return '/fotos-fuentes'
  return role === 'SOLICITANTE' || role === 'GARANTIAS' ? '/almacen' : '/'
}

/** Almacén de repuestos (2026-10-22): todos los roles consultan y piden.
 * GARANTIAS (2026-11-27): pide repuestos y además mira los packings en lectura. */
export const ROLES_ALMACEN = ['ADMINISTRADOR', 'CONTROL_CALIDAD', 'SOLICITANTE', 'GARANTIAS']

/** IMPORTACIONES (2026-12-03): contenedores y packings en lectura, productos y chats; sin almacén. */
export const ROLES_CHATS = [...ROLES_ALMACEN, 'IMPORTACIONES']

/** Todos menos MARKETING, que no recibe avisos. */
export const ROLES_AVISOS = [...ROLES_CHATS, 'OPERACIONES']

/** Los que conversan en los packings (espejo de `auth_service.ROLES_CHAT_PACKING`). */
export const ROLES_CHAT_PACKING = ['ADMINISTRADOR', 'CONTROL_CALIDAD', 'IMPORTACIONES']

/** Roles que buscan productos y abren la ficha en lectura. */
export const ROLES_PRODUCTOS = [...ROLES_CHAT_PACKING, 'OPERACIONES']

/** Roles que ven Control Packing UL. */
export const ROLES_PACKING = ['ADMINISTRADOR', 'CONTROL_CALIDAD', 'MARKETING', 'GARANTIAS', 'IMPORTACIONES', 'OPERACIONES']

/** OPERACIONES (2026-12-18, docs/OPERACIONES.md): descargas de contenedores; packings y productos en lectura. */
export const ROLES_OPERACIONES = ['ADMINISTRADOR', 'OPERACIONES']

/** MARKETING (2026-11-24), GARANTIAS e IMPORTACIONES: solo miran los packings de Control Packing UL; el
 * servidor les rechaza toda escritura (`require_ver_packing`), esto solo oculta los botones. */
export const esSoloLectura = (role: string | undefined) =>
  role === 'MARKETING' || role === 'GARANTIAS' || role === 'IMPORTACIONES' || role === 'OPERACIONES'

/** Cuenta y contraseña: todos los roles (una contraseña temporal hay que poder cambiarla). */
export const ROLES_CUENTA = [...ROLES_AVISOS, 'MARKETING']

/** Única pantalla alcanzable con contraseña temporal (Fase 3, 2026-10-06). */
export const RUTA_CAMBIO_PASSWORD = '/cuenta/contrasena'
