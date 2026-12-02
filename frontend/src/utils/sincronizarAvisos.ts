// A qué ruta del servidor se registra el push de este dispositivo según el rol, y qué hacer al entrar.
import * as notificationsApi from '../api/notifications'
import * as fotosFuentesApi from '../api/fotosFuentes'
import * as almacenApi from '../api/almacen'
import { PUSH_SOPORTADO, queriaAvisos, suscribirPush, suscripcionActual } from './pushSuscripcion'

/** SOLICITANTE y GARANTIAS por el almacén, el administrador por la campana, calidad por Fotos de fuentes. */
export function apiDeAvisos(esAdministrador: boolean, esSolicitante: boolean) {
  if (esSolicitante) return { clave: almacenApi.obtenerClavePush, registrar: almacenApi.registrarPush }
  if (!esAdministrador) return { clave: fotosFuentesApi.obtenerClavePush, registrar: fotosFuentesApi.registrarPushChat }
  return { clave: notificationsApi.obtenerClavePublicaVapid, registrar: notificationsApi.guardarSuscripcionPush }
}

/** Al entrar: si el celular ya recibe avisos, pasan a nombre de quien entró (nunca quedan al usuario anterior); si
 * esta persona los tenía y cerró sesión, se reactivan sin preguntar. Nunca pide el permiso: eso es un toque suyo. */
export async function sincronizarAvisos({ username, role }: { username: string; role: string }): Promise<void> {
  if (!PUSH_SOPORTADO) return
  const sub = await suscripcionActual()
  if (role === 'MARKETING') {  // sin campana ni chats: no recibe avisos
    await sub?.unsubscribe()
    return
  }
  const api = apiDeAvisos(role === 'ADMINISTRADOR', role === 'SOLICITANTE' || role === 'GARANTIAS')
  if (sub) await api.registrar(sub.toJSON())
  else if (queriaAvisos(username) && Notification.permission === 'granted') {
    await api.registrar(await suscribirPush((await api.clave()).public_key))
  }
}
