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
// `strategies: 'injectManifest'` (fase de notificaciones, 2026-09-04,
// reemplaza el `generateSW` original): generateSW no permite inyectar un
// listener `push` propio -- injectManifest usa el service worker fuente de
// `frontend/src/sw.ts`, que llama `precacheAndRoute` y registra la regla
// NetworkOnly para /api/* EXPLÍCITAMENTE ahí (sección 11 del encargo,
// preservada byte a byte: la única diferencia con el `workbox.runtimeCaching`
// de antes es dónde vive la regla, no lo que hace).
// Fase 2 de captura de fuentes (escáner en vivo, 2026-09-22): OpenCV.js
// (`@techstark/opencv-js`) pesa ~13MB sin comprimir -- se carga en diferido
// (import() dentro de documentScanner.ts, nunca a nivel de módulo) y Vite ya
// lo separa en su propio chunk por ser un import dinámico. Se le da un
// nombre DETERMINISTA (en vez de dejar que Rollup lo derive del archivo del
// paquete) para poder excluirlo del precache de la PWA con un glob
// exacto -- ver `injectManifest.globIgnores` abajo -- sin eso, workbox-build
// igual lo excluiría por superar `maximumFileSizeToCacheInBytes` (2MB por
// defecto), pero con una advertencia ambigua en el log del build en vez de
// una exclusión explícita y documentada.
function nombreDeChunk(chunkInfo: { moduleIds: string[]; name: string }): string {
  if (chunkInfo.moduleIds.some((id) => id.includes('@techstark/opencv-js'))) {
    return 'assets/opencv-scanner-[hash].js'
  }
  return 'assets/[name]-[hash].js'
}

// Fase 5 (2026-09-22): el Web Worker del escáner (frontend/src/components/
// camera/scannerWorker.ts) necesita un nombre determinista IGUAL que el
// chunk de OpenCV.js, por el mismo motivo -- pero además security_headers.py
// del backend matchea `/assets/scanner-worker-[hash].js` por patrón exacto
// para darle a ESA respuesta (y solo a ella) la CSP con `'unsafe-eval'` que
// el runtime de embind necesita (ver el docstring de scannerWorker.ts).
// `worker.rollupOptions.output` es un build de Rollup SEPARADO del
// principal -- `nombreDeChunk` de arriba se reusa tal cual para el chunk de
// opencv-js que ese grafo también genera (el worker lo importa en diferido
// igual que antes lo hacía el hilo principal).

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: 'prompt',
      injectRegister: false,
      strategies: 'injectManifest',
      srcDir: 'src',
      filename: 'sw.ts',
      devOptions: { enabled: false },
      includeAssets: ['favicon.svg'],
      injectManifest: {
        // Nunca precachear el chunk de OpenCV.js (~13MB) ni el worker que lo
        // carga (fase 5): el escáner es opt-in (se abre solo al fotografiar
        // Manual/Especificaciones), no algo que deba bajar toda persona que
        // instala la PWA.
        globIgnores: ['**/opencv-scanner-*.js', '**/scanner-worker-*.js'],
      },
      manifest: {
        name: 'GTG.BIDATA',
        short_name: 'GTG.BIDATA',
        lang: 'es',
        description:
          'Gestión de información técnica de productos SAFARI -- ficha técnica, edición y validación de BD_PRODUCTOS.',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        theme_color: '#1c3c5e',
        background_color: '#f7f2e7',
        icons: [
          { src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png', purpose: 'any' },
          { src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'any' },
          { src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png', purpose: 'maskable' },
          { src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
      },
    }),
  ],
  build: {
    rollupOptions: {
      output: {
        chunkFileNames: nombreDeChunk,
      },
    },
  },
  worker: {
    format: 'es',
    rollupOptions: {
      output: {
        entryFileNames: 'assets/scanner-worker-[hash].js',
        chunkFileNames: nombreDeChunk,
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/tests/setup.ts'],
    css: true,
    exclude: ['node_modules', 'dist', 'e2e', 'e2e-remote'],
  },
})
