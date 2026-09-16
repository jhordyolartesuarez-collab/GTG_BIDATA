import { apiRequest } from './client'

export interface Notification {
  id: string
  tipo: string
  mensaje: string
  enlace: string | null
  creado_at: string
  leido_at: string | null
}

export interface NotificationList {
  notificaciones: Notification[]
  no_leidas: number
}

export function listarNotificaciones(signal?: AbortSignal) {
  return apiRequest<NotificationList>('/api/notifications', { signal })
}

export function marcarLeida(id: string) {
  return apiRequest<{ ok: boolean }>(`/api/notifications/${encodeURIComponent(id)}/leer`, { method: 'POST' })
}

export function descartarNotificacion(id: string) {
  return apiRequest<{ ok: boolean }>(`/api/notifications/${encodeURIComponent(id)}/descartar`, { method: 'POST' })
}

export function obtenerClavePublicaVapid(signal?: AbortSignal) {
  return apiRequest<{ public_key: string }>('/api/notifications/vapid-public-key', { signal })
}

export function guardarSuscripcionPush(subscription: PushSubscriptionJSON) {
  return apiRequest<{ ok: boolean }>('/api/notifications/push-subscription', {
    method: 'POST',
    body: subscription,
  })
}

export function eliminarSuscripcionPush(endpoint: string) {
  return apiRequest<{ ok: boolean }>('/api/notifications/push-unsubscribe', {
    method: 'POST',
    body: { endpoint },
  })
}
