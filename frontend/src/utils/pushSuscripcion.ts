// Suscripción push del navegador (la usan la campana de administración y el
// chat del packing). Solo el permiso y el `PushManager`; a qué endpoint del
// servidor se registra lo decide quien llama.

import { tagNoEnviado, vaciarBuzon } from './avisos'

export const PUSH_SOPORTADO =
  typeof window !== 'undefined' && 'serviceWorker' in navigator && 'PushManager' in window

/** base64url (formato de `settings.VAPID_PUBLIC_KEY`) -> Uint8Array, el
 * formato que exige `PushManager.subscribe({ applicationServerKey })`. */
export function base64UrlToUint8Array(base64Url: string): Uint8Array {
  const padding = '='.repeat((4 - (base64Url.length % 4)) % 4)
  const base64 = (base64Url + padding).replace(/-/g, '+').replace(/_/g, '/')
  const raw = window.atob(base64)
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)))
}

/** Pide permiso (tiene que venir de un toque del usuario) y suscribe este navegador. */
export async function suscribirPush(clavePublica: string): Promise<PushSubscriptionJSON> {
  const permiso = await Notification.requestPermission()
  if (permiso !== 'granted') throw new Error('Permiso de notificaciones denegado.')
  const registration = await navigator.serviceWorker.ready
  const subscription = await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: base64UrlToUint8Array(clavePublica) as BufferSource,
  })
  return subscription.toJSON()
}

/** La suscripción que ya tiene este navegador, si hay. */
export async function suscripcionActual(): Promise<PushSubscription | null> {
  if (!PUSH_SOPORTADO) return null
  const registration = await navigator.serviceWorker.ready
  return registration.pushManager.getSubscription()
}

const claveQuiere = (username: string) => `gtg.avisos.${username}`

/** ¿Esta persona tenía avisos en este celular antes de cerrar sesión? */
export function queriaAvisos(username: string): boolean {
  try { return localStorage.getItem(claveQuiere(username)) === '1' } catch { return false }
}

/** Al cerrar sesión: este celular deja de recibir avisos (antes seguía mostrando los chats de quien salió) y se
 * quitan los que estén a la vista. Al volver a entrar, `sincronizarAvisos` los vuelve a activar. */
export async function apagarAvisos(username: string | undefined): Promise<void> {
  await vaciarBuzon()
  if (!PUSH_SOPORTADO) return
  const registration = await navigator.serviceWorker.ready
  for (const aviso of await registration.getNotifications()) aviso.close()
  const sub = await registration.pushManager.getSubscription()
  if (!sub) return
  try { if (username) localStorage.setItem(claveQuiere(username), '1') } catch { /* sin almacenamiento: se activan a mano */ }
  await sub.unsubscribe()
}

/** Quita el aviso de un chat que la persona ya está viendo. */
export async function cerrarAvisosDe(chatId: string): Promise<void> {
  if (!PUSH_SOPORTADO) return
  const registration = await navigator.serviceWorker.ready
  for (const tag of [chatId, tagNoEnviado(chatId)]) {
    for (const aviso of await registration.getNotifications({ tag })) aviso.close()
  }
}
