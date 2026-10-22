import { ROLES_ALMACEN } from '../../features/auth/rutas'

export interface NavItem {
  to: string
  label: string
  icon: string // emoji simple -- evita traer una librería de íconos para esta etapa (ladder: YAGNI)
  /** Sin `grupo`: ítem principal, siempre visible. Con `grupo: 'avanzado'`:
   * vive plegado dentro de "Avanzado" (T8 del plan de conexión de pantallas)
   * -- herramientas de administración, no el trabajo diario. */
  grupo?: 'avanzado'
  /** Sin `roles`: solo ADMINISTRADOR (mismo valor por defecto que
   * `ProtectedRoute`, ver features/auth/ProtectedRoute.tsx). CONTROL_CALIDAD
   * (equipo de calidad) solo necesita fotos-fuentes y buscar (única vía a la
   * ficha en lectura). */
  roles?: string[]
}

const ROLES_TODOS = ['ADMINISTRADOR', 'CONTROL_CALIDAD']

export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: '📊' },
  { to: '/buscar', label: 'Buscar productos', icon: '🔍', roles: ROLES_TODOS },
  { to: '/productos', label: 'Lista de productos', icon: '✏️' },
  { to: '/productos-grilla', label: 'Editar en grilla', icon: '🗂️' },
  { to: '/agregar', label: 'Agregar productos', icon: '➕' },
  { to: '/hibrido', label: 'Modo híbrido', icon: '🔀', grupo: 'avanzado' },
  { to: '/historial', label: 'Historial', icon: '🕒' },
  { to: '/administracion/actualizar-data', label: 'Actualizar DATA', icon: '🔄', grupo: 'avanzado' },
  { to: '/administracion/importar-zk', label: 'Importar ZK', icon: '📥', grupo: 'avanzado' },
  { to: '/administracion/conciliacion', label: 'Conciliación', icon: '🛟', grupo: 'avanzado' },
  {
    to: '/administracion/migracion-columnas-calculadas',
    label: 'Migración CJ/CK/CL',
    icon: '🧮',
    grupo: 'avanzado',
  },
  { to: '/administracion/fichas-togroup', label: 'Fichas TOGroup', icon: '📦' },
  { to: '/fotos-fuentes', label: 'Control Packing UL', icon: '📷', roles: ROLES_TODOS },
  { to: '/fotos-fuentes/casos', label: 'Casos', icon: '📋', roles: ROLES_TODOS },
  { to: '/almacen', label: 'Almacén de repuestos', icon: '🔧', roles: ROLES_ALMACEN },
  { to: '/almacen/solicitudes', label: 'Solicitudes de repuestos', icon: '💬', roles: ROLES_ALMACEN },
  { to: '/almacen/io', label: 'Kardex e I/O', icon: '📒', roles: ROLES_ALMACEN },
  { to: '/dispositivos', label: 'Dispositivos', icon: '📱', grupo: 'avanzado' },
  { to: '/cuenta/contrasena', label: 'Cuenta y tema', icon: '🔑', roles: ROLES_ALMACEN },
  { to: '/ayuda', label: 'Ayuda', icon: '❓', roles: ROLES_TODOS },
  { to: '/estado', label: 'Estado técnico', icon: '⚙️', grupo: 'avanzado' },
]
