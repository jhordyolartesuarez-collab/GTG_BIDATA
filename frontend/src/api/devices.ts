import { apiRequest } from './client'

export type EstadoDispositivo = 'PENDIENTE' | 'APROBADO' | 'RECHAZADO' | 'VENCIDO' | 'REVOCADO'

export interface Device {
  device_id: string
  nombre: string | null
  estado: EstadoDispositivo
  es_principal: boolean
  tipo: string | null
  navegador: string | null
  sistema_operativo: string | null
  ip: string | null
  solicitado_at: string
  resuelto_at: string | null
  resuelto_por: string | null
  expira_at: string | null
  ultimo_acceso_at: string | null
  es_este_dispositivo: boolean
  /** Quién lo marcó como «Es mi celular». Un servidor sin reiniciar no lo manda. */
  celular_de?: string | null
}

export interface DeviceList {
  dispositivos: Device[]
  pendientes: number
  hay_principal: boolean
}

export interface DeviceEvent {
  evento: string
  actor: string | null
  detalle: string | null
  timestamp: string
}

export function listarDispositivos(signal?: AbortSignal) {
  return apiRequest<DeviceList>('/api/devices', { signal })
}

export function aprobarDispositivo(deviceId: string) {
  return apiRequest<Device>(`/api/devices/${encodeURIComponent(deviceId)}/aprobar`, { method: 'POST' })
}

export function rechazarDispositivo(deviceId: string) {
  return apiRequest<Device>(`/api/devices/${encodeURIComponent(deviceId)}/rechazar`, { method: 'POST' })
}

export function revocarDispositivo(deviceId: string) {
  return apiRequest<Device>(`/api/devices/${encodeURIComponent(deviceId)}/revocar`, { method: 'POST' })
}

/** Agrega OTRO principal sin revocar los existentes (distinto del código de
 * recuperación, que sustituye). Solo la puede usar quien ya es principal. */
export function promoverPrincipal(deviceId: string) {
  return apiRequest<Device>(`/api/devices/${encodeURIComponent(deviceId)}/promover-principal`, { method: 'POST' })
}

/** Celular perdido o cambiado: su dueño vuelve a entrar solo con la contraseña. */
export function quitarCelular(deviceId: string) {
  return apiRequest<Device>(`/api/devices/${encodeURIComponent(deviceId)}/quitar-celular`, { method: 'POST' })
}

export function renombrarDispositivo(deviceId: string, nombre: string) {
  return apiRequest<Device>(`/api/devices/${encodeURIComponent(deviceId)}`, {
    method: 'PATCH',
    body: { nombre },
  })
}

export function eventosDispositivo(deviceId: string, signal?: AbortSignal) {
  return apiRequest<DeviceEvent[]>(`/api/devices/${encodeURIComponent(deviceId)}/eventos`, { signal })
}

/** Alta del primer celular principal y recuperación posterior. Requiere
 * credenciales + código de un solo uso generado en el equipo local. */
export function registrarPrincipal(params: {
  username: string
  password: string
  codigo: string
  nombre?: string
}) {
  return apiRequest<unknown>('/api/auth/device-recovery', { method: 'POST', body: params })
}
