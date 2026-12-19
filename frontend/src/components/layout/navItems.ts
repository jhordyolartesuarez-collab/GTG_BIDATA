import { ROLES_ALMACEN, ROLES_AVISOS, ROLES_CHATS, ROLES_CUENTA, ROLES_OPERACIONES, ROLES_PACKING, ROLES_PRODUCTOS } from '../../features/auth/rutas'

export interface NavItem {
  to: string
  label: string
  icon: string // emoji simple -- evita traer una librería de íconos para esta etapa (ladder: YAGNI)
  /** Sin `grupo`: ítem suelto, siempre visible. Con `grupo`: vive plegado
   * dentro de ese grupo del menú (T8 del plan de conexión de pantallas, y
   * 2026-11-02 para el resto). El menú lo arma `NavList` por rol: un grupo sin
   * nada visible no aparece y uno con un solo ítem se muestra suelto. */
  grupo?: Grupo
  /** Sin `roles`: solo ADMINISTRADOR (mismo valor por defecto que
   * `ProtectedRoute`, ver features/auth/ProtectedRoute.tsx). CONTROL_CALIDAD
   * (equipo de calidad) solo necesita fotos-fuentes y buscar (única vía a la
   * ficha en lectura). */
  roles?: string[]
}

const ROLES_TODOS = ['ADMINISTRADOR', 'CONTROL_CALIDAD']

/** Orden de los grupos en el menú. */
export const GRUPOS = ['Operaciones', 'Productos', 'Control de calidad', 'Repuestos', 'Avanzado'] as const
export type Grupo = (typeof GRUPOS)[number]

// Orden = orden del menú: sueltos arriba (Dashboard), luego cada grupo en el
// orden de GRUPOS, y abajo Cuenta y Ayuda (ver NavList en AppShell.tsx).
export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: '📊' },
  { to: '/chats', label: 'Chats', icon: '💬', roles: ROLES_CHATS },
  // Suelto: en un grupo plegaría «Control Packing UL», la pantalla principal de calidad.
  { to: '/ot-garantias', label: 'OT en Garantías', icon: '🛠️', roles: ROLES_PACKING },
  { to: '/operaciones', label: 'Tablero de descargas', icon: '🚚', roles: ROLES_OPERACIONES, grupo: 'Operaciones' },
  { to: '/operaciones/agenda', label: 'Agenda de descargas', icon: '📅', roles: ROLES_OPERACIONES, grupo: 'Operaciones' },
  { to: '/operaciones/calidad', label: 'Calidad de datos', icon: '🧪', roles: ROLES_OPERACIONES, grupo: 'Operaciones' },
  { to: '/buscar', label: 'Buscar productos', icon: '🔍', roles: ROLES_PRODUCTOS, grupo: 'Productos' },
  { to: '/productos', label: 'Lista de productos', icon: '✏️', grupo: 'Productos' },
  { to: '/productos-grilla', label: 'Editar en grilla', icon: '🗂️', grupo: 'Productos' },
  { to: '/agregar', label: 'Agregar productos', icon: '➕', grupo: 'Productos' },
  { to: '/historial', label: 'Historial', icon: '🕒', grupo: 'Productos' },
  { to: '/administracion/fichas-togroup', label: 'Fichas TOGroup', icon: '📦', grupo: 'Productos' },
  { to: '/fotos-fuentes', label: 'Control Packing UL', icon: '📷', roles: ROLES_PACKING, grupo: 'Control de calidad' },
  { to: '/almacen', label: 'Almacén de repuestos', icon: '🔧', roles: ROLES_ALMACEN, grupo: 'Repuestos' },
  { to: '/almacen/solicitudes', label: 'Solicitudes de repuestos', icon: '📝', roles: ROLES_ALMACEN, grupo: 'Repuestos' },
  { to: '/almacen/io', label: 'Kardex e I/O', icon: '📒', roles: ROLES_ALMACEN, grupo: 'Repuestos' },
  { to: '/almacen/hoja', label: 'Hoja del almacén', icon: '🧾', roles: ROLES_ALMACEN, grupo: 'Repuestos' },
  { to: '/almacen/guia', label: 'Guía de repuestos', icon: '📤', roles: ['ADMINISTRADOR', 'CONTROL_CALIDAD'], grupo: 'Repuestos' },
  { to: '/hibrido', label: 'Modo híbrido', icon: '🔀', grupo: 'Avanzado' },
  { to: '/administracion/actualizar-data', label: 'Actualizar DATA', icon: '🔄', grupo: 'Avanzado' },
  { to: '/administracion/importar-zk', label: 'Importar ZK', icon: '📥', grupo: 'Avanzado' },
  { to: '/administracion/conciliacion', label: 'Conciliación', icon: '🛟', grupo: 'Avanzado' },
  {
    to: '/administracion/migracion-columnas-calculadas',
    label: 'Migración CJ/CK/CL',
    icon: '🧮',
    grupo: 'Avanzado',
  },
  { to: '/usuarios', label: 'Usuarios', icon: '👥', grupo: 'Avanzado' },
  { to: '/dispositivos', label: 'Dispositivos', icon: '📱', grupo: 'Avanzado' },
  { to: '/estado', label: 'Estado técnico', icon: '⚙️', grupo: 'Avanzado' },
  { to: '/mis-avisos', label: 'Mis avisos', icon: '🔔', roles: ROLES_AVISOS },
  { to: '/cuenta/contrasena', label: 'Cuenta y tema', icon: '🔑', roles: ROLES_CUENTA },
  { to: '/ayuda', label: 'Ayuda', icon: '❓', roles: ROLES_TODOS },
]

/** Lo que ese rol ve en el menú (sin `roles`: solo ADMINISTRADOR). Lo usan el menú y el bot de la mascota. */
export const itemsVisibles = (role: string | undefined) =>
  NAV_ITEMS.filter((item) => (item.roles ?? ['ADMINISTRADOR']).includes(role ?? ''))
