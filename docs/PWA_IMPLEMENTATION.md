# PWA_IMPLEMENTATION.md — Implementación real de la PWA (2026-08-05)

Implementación real (no propuesta) de lo evaluado en `docs/PWA_AND_NATIVE_APP_OPTIONS.md`. **No se instaló Cloudflare, no se implementó Capacitor, no se generó funcionamiento offline de datos.**

## 1. Dependencia elegida

`vite-plugin-pwa` **1.3.0** (última versión publicada al instalar; peer dep `vite: ^3.1.0 || ... || ^8.0.0` cubre Vite 8.2.0 ya en uso). Licencia MIT. Usa Workbox por debajo (`workbox-build`/`workbox-window`, también MIT) — cero dependencias nuevas fuera de esa familia, decisión ya recomendada en `docs/INFRASTRUCTURE_DECISION_RECORD.md` sección 6/10 y confirmada aquí sin alternativas evaluadas de nuevo (la evaluación ya se hizo en esa sesión).

## 2. Configuración (`frontend/vite.config.ts`)

- **Modo:** `generateSW` (por defecto del plugin) — genera `dist/sw.js` + `dist/workbox-<hash>.js` en el build, sin un service worker propio escrito a mano.
- **`registerType: 'prompt'`** (nunca `'autoUpdate'`) — una versión nueva NUNCA reemplaza el service worker en silencio; el usuario ve un aviso y decide (`frontend/src/components/pwa/UpdatePrompt.tsx`, sección 5).
- **`injectRegister: false`** — el registro del service worker no se inyecta automáticamente en `index.html`; lo hace `UpdatePrompt.tsx` vía el hook `useRegisterSW` del módulo virtual `virtual:pwa-register/react` que expone el propio plugin, para controlar la UI de actualización desde React en vez de un script suelto.
- **`devOptions: { enabled: false }`** — el service worker **no opera en `npm run dev`** (Vite dev server, puerto 5173); solo existe en el build de producción (`npm run build` → `frontend/dist`). Esto es intencional (sección 7 del encargo: "Service worker restringido al shell") y evita que un SW de desarrollo interfiera con HMR o quede registrado apuntando a un build viejo mientras se itera.
- **`manifest`** — ver sección 3.
- **`workbox.navigateFallbackDenylist: [/^\/api\//]`** y **`workbox.runtimeCaching`** con una regla explícita `NetworkOnly` para `/^\/api\//` — ver `docs/PWA_SECURITY_MODEL.md` sección 2 para la justificación completa (nunca cachear datos).

## 3. Manifest generado (`frontend/dist/manifest.webmanifest`, verificado tras build real)

```json
{
  "name": "BD_MEJORADA",
  "short_name": "BD Mejorada",
  "description": "Gestión de información técnica de productos SAFARI -- ficha técnica, edición y validación de BD_PRODUCTOS.",
  "start_url": "/",
  "display": "standalone",
  "background_color": "#f7f5f0",
  "theme_color": "#0f4c5c",
  "lang": "es",
  "scope": "/",
  "orientation": "any",
  "icons": [ ... ver sección 4 ... ]
}
```

`theme_color` (`#0f4c5c`) y `background_color` (`#f7f5f0`) son literalmente `--color-info` y `--color-bg` de `frontend/src/styles/index.css` (paleta ya aprobada en `docs/VISUAL_IDENTITY_PROPOSAL.md`) — no se inventó una paleta nueva para la PWA.

## 4. Iconos — provisionales, geométricos, sin logotipo SAFARI

`scripts/generate_pwa_icons.py` genera `frontend/public/icons/icon-192.png`, `icon-512.png` y `apple-touch-icon.png` (180×180) con `zlib`/`struct` de la librería estándar de Python — **sin Pillow ni ninguna dependencia nueva** (no estaba instalada y no hace falta para esto). Diseño: anillos concéntricos (fondo azul petróleo `#0f4c5c`, anillo marfil `#f7f5f0`, punto central ámbar `#e9a93b`) — un motivo abstracto de "lente/comprensión de datos", coherente con "Cogito, ergo sum" y con la paleta ya aprobada. **Explícitamente NO es el logotipo SAFARI, no usa imágenes de producto, no tiene estética oscura o macabra.** Documentado aquí como **provisional** — reemplazar por un icono de diseño definitivo es trabajo futuro, no bloqueante.

El manifest referencia el mismo par de PNG dos veces, con `purpose: "any"` y `purpose: "maskable"` — el diseño ya respeta la zona seguro de un icono maskable (contenido significativo dentro del ~34% del radio, fondo sólido de borde a borde), así que no hace falta generar un archivo "maskable" separado con más margen.

## 5. Actualización controlada (`frontend/src/components/pwa/UpdatePrompt.tsx`)

- Usa `useRegisterSW()` (hook oficial del plugin) con `needRefresh`/`updateServiceWorker`.
- Cuando `needRefresh` es `true`, muestra un banner fijo: "Hay una nueva versión de BD_MEJORADA disponible" con botones **Actualizar ahora** / **Más tarde**.
- **Más tarde** solo oculta el banner (`setNeedRefresh(false)`) — el service worker nuevo queda instalado en segundo plano (`waiting`), pero no toma control hasta que el usuario confirme.
- **Actualizar ahora** consulta `hasUnsavedChanges()` (sección 6) antes de recargar:
  - Sin cambios locales → `updateServiceWorker(true)` de inmediato (recarga y activa la versión nueva).
  - Con cambios locales → abre un diálogo de confirmación ("Tienes cambios sin auditar" / "Actualizar y perder cambios" / "Cancelar") antes de recargar.

Verificado manualmente contra el build real: tras editar `frontend/src/api/images.ts` y reconstruir, una pestaña con la versión vieja abierta mostró el banner de actualización; "Actualizar ahora" recargó la pestaña con el bundle nuevo (ver `docs/LOCAL_PRODUCTION_BUILD.md` sección 6 para el detalle completo del hallazgo -- una pestaña con un service worker ya activo sigue sirviendo el shell precacheado hasta que se aplica la actualización, exactamente el comportamiento esperado).

## 6. Cambios locales sin auditar (`frontend/src/app/unsavedChanges.ts`)

Señal global mínima (mismo patrón pub/sub que `frontend/src/api/authEvents.ts`, ya existente): `reportUnsavedChanges(sourceKey, hasChanges)` / `hasUnsavedChanges()` / `onUnsavedChangesUpdate(listener)`. Nunca persiste el contenido de los cambios, solo un booleano agregado en memoria.

Dos superficies de edición reportan a esta señal:
- **`ProductEditPage.tsx`** (editor de un producto) — reporta `cambios.length > 0` (el arreglo de diffs que la página ya calculaba).
- **`ProductExcelGrid.tsx`** (grilla, reutilizada por Editar en grilla, Agregar y Modo híbrido) — reporta `editState.totalChangedCells > 0` desde el mismo `useEffect` que ya alimentaba `onChangeSummary`. Un solo punto de integración cubre las 3 páginas que usan la grilla, en vez de repetir la lógica en cada una.

## 7. Servidor no disponible (`frontend/src/features/auth/AuthContext.tsx`, `frontend/src/components/pwa/ServerUnavailableScreen.tsx`)

Ver `docs/PWA_SECURITY_MODEL.md` sección 4 para el detalle de diseño y `docs/PWA_INSTALLATION_GUIDE.md` para cómo se ve.

## 8. Instalación (`frontend/src/components/pwa/useInstallPrompt.ts`, `InstallPwaButton.tsx`)

Ver `docs/PWA_INSTALLATION_GUIDE.md`.

## 9. Qué NO se implementó en esta fase (por instrucción explícita)

Cloudflare Tunnel, DNS, dominio, certificados, apertura de puertos, Capacitor, aplicación nativa Android/iOS, caché de datos de negocio, funcionamiento offline de datos, generación de PDF/impresión de ficha, migración global CJ:CL, eliminación de hojas del Excel, escritura real (`WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` siguen en `false`).

## 10. Pruebas

- Backend: `backend/tests/test_static_frontend.py`, `test_security_headers.py`, `test_health_live_ready.py` (53 pruebas nuevas combinadas, ver `docs/PLAN_PRUEBAS.md`).
- Frontend: `useInstallPrompt.test.ts`, `InstallPwaButton.test.tsx`, `UpdatePrompt.test.tsx` (con `virtual:pwa-register/react` mockeado), `ServerUnavailableScreen.test.tsx`, `AuthContext.test.tsx` (nuevo, camino de servidor no disponible), `unsavedChanges.test.ts` — 25 pruebas nuevas.
- Manual, contra el build de producción real levantado con `INICIAR_BD_MEJORADA_PRODUCCION.cmd`: manifest válido, `sw.js` accesible, banner de actualización real (con un bug real encontrado y corregido en el camino, ver `docs/LOCAL_PRODUCTION_BUILD.md`), instalación no verificable de forma automatizada dentro de este entorno (requiere un navegador con perfil de usuario real, ver `docs/PWA_INSTALLATION_GUIDE.md` sección 5 sobre esta limitación).

## 11. Fase Tailscale Funnel (2026-08-06)

La PWA se probó instalándose desde la URL HTTPS pública de Funnel (no solo
`http://127.0.0.1:8000`) -- `manifest.webmanifest` ahora reporta
`name`/`short_name`: **"GTG.BIDATA"** (antes "BD_MEJORADA"; `VITE_APP_NAME`
sigue el mismo cambio). El comportamiento `NetworkOnly` para `/api/*` no
cambia: la PWA nunca cachea datos de negocio ni VIGENTE, con o sin Funnel.
Ver `docs/TAILSCALE_FUNNEL_DEPLOYMENT.md` y `docs/REMOTE_TEST_CHECKLIST.md`
para el detalle de la prueba remota y qué quedó pendiente de un dispositivo
iOS real.
