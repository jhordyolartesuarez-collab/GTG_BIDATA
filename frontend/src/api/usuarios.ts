import { apiRequest } from './client'

export interface Usuario {
  username: string
  role: string
  activo: boolean
  ultimo_ingreso: string | null
  /** Con la app abierta ahora, según el servidor. Un servidor sin reiniciar no lo manda. */
  en_linea?: boolean
  /** Última actividad de una sesión abierta. */
  visto?: string | null
  creado_at: string
  permisos: string[]
  /** Por qué no se le puede cambiar el rol ni el acceso; null = sí se puede. Lo decide el servidor. */
  bloqueo: string | null
}

export interface EventoUsuario {
  usuario: string
  evento: 'ROL' | 'ACTIVADO' | 'DESACTIVADO' | 'PERMISO_OTORGADO' | 'PERMISO_REVOCADO'
  detalle: string | null
  actor: string
  creado_at: string
}

export interface ListaUsuarios {
  usuarios: Usuario[]
  roles: { id: string; descripcion: string }[]
  permisos: { id: string; descripcion: string }[]
  eventos: EventoUsuario[]
}

export interface Cambio {
  usuario: Usuario
  aviso?: string | null
}

const url = (username: string, accion: string) => `/api/admin/usuarios/${encodeURIComponent(username)}/${accion}`

export function listarUsuarios(signal?: AbortSignal) {
  return apiRequest<ListaUsuarios>('/api/admin/usuarios', { signal })
}

export function cambiarRol(username: string, rol: string, password: string) {
  return apiRequest<Cambio>(url(username, 'rol'), { method: 'POST', body: { rol, password } })
}

export function cambiarActivo(username: string, activo: boolean, password: string) {
  return apiRequest<Cambio>(url(username, 'activo'), { method: 'POST', body: { activo, password } })
}

export function cambiarPermiso(username: string, permiso: string, otorgado: boolean) {
  return apiRequest<Cambio>(url(username, 'permisos'), { method: 'POST', body: { permiso, otorgado } })
}
