export interface NavItem {
  to: string
  label: string
  icon: string // emoji simple -- evita traer una librería de íconos para esta etapa (ladder: YAGNI)
  /** Sin `grupo`: ítem principal, siempre visible. Con `grupo: 'avanzado'`:
   * vive plegado dentro de "Avanzado" (T8 del plan de conexión de pantallas)
   * -- herramientas de administración, no el trabajo diario. */
  grupo?: 'avanzado'
}

export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: '📊' },
  { to: '/buscar', label: 'Buscar productos', icon: '🔍' },
  { to: '/productos', label: 'Lista de productos', icon: '✏️' },
  { to: '/productos-grilla', label: 'Editar en grilla', icon: '🗂️' },
  { to: '/agregar', label: 'Agregar productos', icon: '➕' },
  { to: '/hibrido', label: 'Modo híbrido', icon: '🔀', grupo: 'avanzado' },
  { to: '/historial', label: 'Historial', icon: '🕒' },
  { to: '/administracion/actualizar-data', label: 'Actualizar DATA', icon: '🔄', grupo: 'avanzado' },
  { to: '/administracion/conciliacion', label: 'Conciliación', icon: '🛟', grupo: 'avanzado' },
  {
    to: '/administracion/migracion-columnas-calculadas',
    label: 'Migración CJ/CK/CL',
    icon: '🧮',
    grupo: 'avanzado',
  },
  { to: '/administracion/fichas-togroup', label: 'Fichas TOGroup', icon: '📦' },
  { to: '/fotos-fuentes', label: 'Fotos de fuentes', icon: '📷' },
  { to: '/dispositivos', label: 'Dispositivos', icon: '📱', grupo: 'avanzado' },
  { to: '/ayuda', label: 'Ayuda', icon: '❓' },
  { to: '/estado', label: 'Estado técnico', icon: '⚙️', grupo: 'avanzado' },
]
