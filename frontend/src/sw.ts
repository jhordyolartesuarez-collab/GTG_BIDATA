/// <reference lib="webworker" />
// Service worker fuente (fase de notificaciones, 2026-09-04, ver vite.config.ts
// -- `strategies: 'injectManifest'`). `precacheAndRoute` + la regla NetworkOnly
// para /api/* reemplazan exactamente lo que antes hacía `workbox.runtimeCaching`
// bajo `generateSW` (sección 11 del encargo: nunca cachear una respuesta de
// datos). El resto es nuevo: notificaciones push reales.
import { precacheAndRoute } from 'workbox-precaching'
import { registerRoute } from 'workbox-routing'
import { NetworkOnly } from 'workbox-strategies'
import {
  avisoNoEnviado, avisoRespondido, construirAviso, guardarLeido, guardarRespuesta, motivoNoEnviado, rutaDeAviso, rutaDeFoto,
  type ChatDelAviso, type DatosDelAviso, type DatosPush,
} from './utils/avisos'

declare const self: ServiceWorkerGlobalScope

precacheAndRoute(self.__WB_MANIFEST)
registerRoute(/^\/api\//, new NetworkOnly())

// La foto de quien escribe pide la sesión: se baja aquí y va dentro del aviso. Si no llega en 3 s, sale con el logo:
// un aviso nunca se pierde ni se demora por una foto.
async function fotoDe(ruta: string | null | undefined): Promise<string | undefined> {
  if (!rutaDeFoto(ruta)) return undefined
  try {
    const r = await fetch(ruta, { credentials: 'same-origin', signal: AbortSignal.timeout(3000) })
    if (!r.ok || r.headers.get('Content-Type') !== 'image/jpeg') return undefined
    return `data:image/jpeg;base64,${btoa(String.fromCharCode(...new Uint8Array(await r.arrayBuffer())))}`
  } catch {
    return undefined
  }
}

// Un aviso por chat (2026-12-02): los mensajes nuevos se suman al aviso que ya está a la vista.
async function mostrar(datos: DatosPush) {
  const [anterior] = datos.chat ? await self.registration.getNotifications({ tag: datos.chat.id }) : []
  const foto = await fotoDe(datos.chat?.foto)
  const { titulo, opciones } = construirAviso(datos, (anterior?.data as DatosDelAviso | undefined)?.lineas, foto)
  await self.registration.showNotification(titulo, opciones)
}

// Leído en otro equipo (como WhatsApp, 2026-12-18): se va el aviso de ese chat, salvo que ya muestre un mensaje más nuevo.
async function cerrar(chat: string, hasta: number) {
  for (const aviso of await self.registration.getNotifications({ tag: chat })) {
    if (((aviso.data as Partial<DatosDelAviso> | undefined)?.chat?.mensaje_id ?? 0) <= hasta) aviso.close()
  }
}

let cola: Promise<unknown> = Promise.resolve()
self.addEventListener('push', (event) => {
  // De a uno: dos mensajes seguidos del mismo chat leerían el mismo aviso anterior y uno pisaría al otro.
  const datos = (event.data?.json() ?? {}) as DatosPush
  cola = cola.catch(() => undefined).then(() => (datos.cerrar ? cerrar(datos.cerrar, datos.hasta ?? 0) : mostrar(datos)))
  event.waitUntil(cola)
})

const POST = (ruta: string, body?: unknown) => fetch(ruta, {
  method: 'POST', credentials: 'same-origin', signal: AbortSignal.timeout(25_000),
  headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body),
})

async function marcarLeido({ id, leer, mensaje_id }: ChatDelAviso) {
  if (mensaje_id) await guardarLeido(id, mensaje_id)
  // Con el aviso de este equipo ya cerrado: el servidor se lo quita a los demás, no a este.
  const endpoint = (await self.registration.pushManager.getSubscription().catch(() => null))?.endpoint
  if (rutaDeAviso(leer)) await POST(leer, { endpoint }).catch(() => undefined)  // sin red queda sin leer en la campana, nada más
}

// Una sola vez: si no sale, nunca se reintenta sola. El texto queda guardado y la persona lo envía desde el chat; el
// `cliente_id` evita el duplicado si el servidor sí la había recibido.
async function responder(datos: DatosDelAviso & { chat: ChatDelAviso }, texto: string) {
  const { chat } = datos
  const clienteId = crypto.randomUUID()
  let status: number | null = null
  try {
    if (!rutaDeAviso(chat.responder)) return
    const r = await POST(chat.responder, { texto, modelo: chat.modelo ?? undefined, cliente_id: clienteId })
    status = r.status
    if (r.ok) {
      const { titulo, opciones } = avisoRespondido(datos, texto)
      await self.registration.showNotification(titulo, opciones)
      await marcarLeido(chat)
      return
    }
  } catch { /* sin red o sin respuesta a tiempo */ }
  await guardarRespuesta(chat.id, { texto, clienteId })
  const { titulo, opciones } = avisoNoEnviado(datos, motivoNoEnviado(status))
  await self.registration.showNotification(titulo, opciones)
}

self.addEventListener('notificationclick', (event) => {
  const datos = (event.notification.data ?? {}) as Partial<DatosDelAviso>
  const enlace = datos.enlace ?? '/'
  const texto = (event as NotificationEvent & { reply?: string | null }).reply?.trim()
  event.notification.close()
  if (event.action === 'leido' && datos.chat) event.waitUntil(marcarLeido(datos.chat))
  else if (event.action === 'responder' && texto && datos.chat) event.waitUntil(responder({ ...datos, enlace, chat: datos.chat }, texto))
  else event.waitUntil(self.clients.openWindow(enlace))  // tocar el aviso, o «Responder» donde no se puede escribir
})

// `injectManifest` (a diferencia de `generateSW`) no agrega esto solo --
// sin escuchar este mensaje, `updateServiceWorker(true)` de UpdatePrompt.tsx
// nunca logra activar el SW nuevo: se queda esperando para siempre y el
// aviso de "nueva versión" vuelve a aparecer en cada refresh.
self.addEventListener('message', (event) => {
  if (event.data?.type === 'SKIP_WAITING') self.skipWaiting()
})
