export interface NavItem {
  to: string
  label: string
  icon: string // emoji simple -- evita traer una librería de íconos para esta etapa (ladder: YAGNI)
}

export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: '📊' },
  { to: '/buscar', label: 'Buscar productos', icon: '🔍' },
  { to: '/productos', label: 'Editar productos', icon: '✏️' },
  { to: '/productos-grilla', label: 'Editar en grilla', icon: '🗂️' },
  { to: '/agregar', label: 'Agregar productos', icon: '➕' },
  { to: '/hibrido', label: 'Modo híbrido', icon: '🔀' },
  { to: '/actualizar-data', label: 'Actualizar DATA', icon: '🔄' },
  { to: '/historial', label: 'Historial', icon: '🕒' },
  { to: '/dispositivos', label: 'Dispositivos', icon: '📱' },
  { to: '/ayuda', label: 'Ayuda', icon: '❓' },
  { to: '/estado', label: 'Estado técnico', icon: '⚙️' },
]
