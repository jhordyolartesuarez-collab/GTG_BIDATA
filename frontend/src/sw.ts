/// <reference lib="webworker" />
// Service worker fuente (fase de notificaciones, 2026-09-04, ver vite.config.ts
// -- `strategies: 'injectManifest'`). `precacheAndRoute` + la regla NetworkOnly
// para /api/* reemplazan exactamente lo que antes hacía `workbox.runtimeCaching`
// bajo `generateSW` (sección 11 del encargo: nunca cachear una respuesta de
// datos). El resto es nuevo: notificaciones push reales.
import { precacheAndRoute } from 'workbox-precaching'
import { registerRoute } from 'workbox-routing'
import { NetworkOnly } from 'workbox-strategies'

declare const self: ServiceWorkerGlobalScope

precacheAndRoute(self.__WB_MANIFEST)
registerRoute(/^\/api\//, new NetworkOnly())

self.addEventListener('push', (event) => {
  const data = event.data?.json() ?? {}
  event.waitUntil(
    self.registration.showNotification(data.titulo ?? 'GTG.BIDATA', {
      body: data.mensaje,
      data: { enlace: data.enlace },
    }),
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const enlace = (event.notification.data as { enlace?: string } | undefined)?.enlace ?? '/'
  event.waitUntil(self.clients.openWindow(enlace))
})

// `injectManifest` (a diferencia de `generateSW`) no agrega esto solo --
// sin escuchar este mensaje, `updateServiceWorker(true)` de UpdatePrompt.tsx
// nunca logra activar el SW nuevo: se queda esperando para siempre y el
// aviso de "nueva versión" vuelve a aparecer en cada refresh.
self.addEventListener('message', (event) => {
  if (event.data?.type === 'SKIP_WAITING') self.skipWaiting()
})
