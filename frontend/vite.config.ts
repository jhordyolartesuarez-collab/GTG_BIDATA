/// <reference types="vitest/config" />
import dns from 'node:dns'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { VitePWA } from 'vite-plugin-pwa'

// En esta máquina, Node resuelve 'localhost'/direcciones loopback vía IPv6
// primero por defecto -- eso hacía que `vite --host 127.0.0.1` terminara
// escuchando solo en [::1], nunca en 127.0.0.1 (confirmado con netstat: sin
// este fix, `netstat -ano` no mostraba ningún listener en 127.0.0.1:5173).
// Consecuencia real: el navegador entraba por "localhost:5173" (que sí
// resolvía), un origen distinto de VITE_API_BASE_URL=http://127.0.0.1:8000
// para el algoritmo de SameSite del navegador -- la cookie de sesión
// (SameSite=Lax) se guardaba en el login pero nunca se reenviaba en los
// fetch posteriores a /api/dashboard/*, dando 401 pese a un login exitoso.
// Forzar IPv4 primero aquí hace que 127.0.0.1:5173 sea siempre alcanzable,
// para que frontend y backend compartan el mismo host/"site" real.
dns.setDefaultResultOrder('ipv4first')

// PWA (fase de origen único, 2026-08-05, ver docs/PWA_IMPLEMENTATION.md).
// `registerType: 'prompt'` (nunca 'autoUpdate'): una nueva versión no debe
// reemplazar el service worker en silencio a mitad de una sesión de edición
// -- el usuario ve el aviso "Hay una nueva versión disponible" (implementado
// en frontend/src/components/pwa/UpdatePrompt.tsx vía el hook
// `virtual:pwa-register/react`) y decide cuándo actualizar.
//
// `runtimeCaching` fuerza NetworkOnly para toda ruta /api/* de forma
// EXPLÍCITA (sección 11 del encargo) -- aunque generateSW no la
// interceptaría de todas formas por no matchear ningún patrón de
// precaché, declararlo aquí documenta la intención en código y la deja a
// prueba de una futura regla mal escrita que matchee /api/* sin querer.
export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: 'prompt',
      injectRegister: false,
      devOptions: { enabled: false },
      includeAssets: ['favicon.svg'],
      manifest: {
        name: 'GTG.BIDATA',
        short_name: 'GTG.BIDATA',
        lang: 'es',
        description:
          'Gestión de información técnica de productos SAFARI -- ficha técnica, edición y validación de BD_PRODUCTOS.',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        orientation: 'any',
        theme_color: '#1c3c5e',
        background_color: '#f7f2e7',
        icons: [
          { src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png', purpose: 'any' },
          { src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'any' },
          { src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png', purpose: 'maskable' },
          { src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
      },
      workbox: {
        cleanupOutdatedCaches: true,
        navigateFallbackDenylist: [/^\/api\//],
        runtimeCaching: [
          {
            urlPattern: /^\/api\//,
            handler: 'NetworkOnly',
          },
        ],
      },
    }),
  ],
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/tests/setup.ts'],
    css: true,
    exclude: ['node_modules', 'dist', 'e2e', 'e2e-remote'],
  },
})
