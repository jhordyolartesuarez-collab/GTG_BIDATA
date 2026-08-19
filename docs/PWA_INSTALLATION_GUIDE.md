# PWA_INSTALLATION_GUIDE.md — Instalación de BD_MEJORADA como aplicación (2026-08-05)

Guía de instalación de la PWA. Requiere el build de producción local corriendo (`docs/LOCAL_PRODUCTION_BUILD.md`) -- la instalación **no funciona** contra el Vite dev server (`devOptions: { enabled: false }`, ver `docs/PWA_IMPLEMENTATION.md` sección 2).

## 1. Escritorio (Chrome/Edge)

1. Abre `http://127.0.0.1:8000` con sesión iniciada.
2. Chrome/Edge muestra un ícono de instalación en la barra de direcciones, o el botón **Instalar** en la esquina superior derecha de la aplicación (visible solo cuando el navegador ya disparó el evento `beforeinstallprompt` -- `frontend/src/components/pwa/InstallPwaButton.tsx`).
3. Al hacer clic, el navegador muestra su propio diálogo de confirmación nativo.
4. La aplicación se abre en una ventana propia (`display: "standalone"`), sin barra de direcciones, con el icono geométrico provisional (`docs/PWA_IMPLEMENTATION.md` sección 4).

El botón **Instalar** nunca se muestra si: la aplicación ya corre en modo standalone (`isStandalone` detectado vía `window.matchMedia('(display-mode: standalone)')` o `navigator.standalone` en iOS), o el navegador nunca disparó `beforeinstallprompt` (Firefox de escritorio, por ejemplo, no lo soporta -- no hay instalación programática ahí, solo lo que el propio navegador ofrezca).

## 2. Android (Chrome)

Mismo mecanismo que escritorio: banner "Agregar a pantalla de inicio" del propio Chrome, o el botón **Instalar** de la aplicación. Splash screen generada automáticamente por Android a partir de `background_color`/`theme_color`/el icono de mayor resolución del manifest (192×192 y 512×512, ambos ya generados).

## 3. iPhone (Safari) -- limitado, documentado como tal

Safari en iOS **no dispara `beforeinstallprompt`** -- no hay instalación programática posible, es una limitación real de iOS/Safari, no un defecto de esta implementación (ya anticipado en `docs/PWA_AND_NATIVE_APP_OPTIONS.md` sección 7). Instalación manual:

1. Abrir `http://127.0.0.1:8000` en Safari (o la URL pública futura, una vez exista).
2. Tocar el ícono de Compartir.
3. "Agregar a pantalla de inicio".

`frontend/index.html` incluye las etiquetas que Safari sí lee para este flujo manual: `<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">` (180×180, mismo diseño geométrico), `<meta name="apple-mobile-web-app-capable" content="yes">`, `<meta name="apple-mobile-web-app-title" content="BD Mejorada">`. Sin splash screen configurada por resolución de pantalla (`apple-touch-startup-image`) -- posible pero tedioso, no implementado en esta fase provisional.

## 4. Detección de modo standalone

`frontend/src/components/pwa/useInstallPrompt.ts` expone `isStandalone` (usado para ocultar el botón Instalar cuando ya no aplica) combinando `navigator.standalone === true` (iOS) y `window.matchMedia('(display-mode: standalone)').matches` (estándar, Chrome/Edge/Android).

## 5. Limitación de esta verificación

Esta fase probó la PWA en **Chromium vía Playwright** (login, dashboard, navegación directa, grilla, ficha técnica, actualización -- ver `docs/LOCAL_PRODUCTION_BUILD.md` y el reporte final de esta fase). **La instalación real (el diálogo nativo del navegador tras hacer clic en "Instalar") no se ejecutó de forma automatizada** -- Playwright puede disparar el evento `beforeinstallprompt` sintéticamente para probar la lógica de React (como hacen `useInstallPrompt.test.ts`/`InstallPwaButton.test.tsx`), pero el diálogo de instalación real del navegador y la ventana standalone resultante requieren un perfil de usuario real, no disponible en este entorno de verificación. **Android/Chromium: verificado por emulación de viewport (390×844) y por las pruebas unitarias del hook de instalación. iOS: pendiente de prueba en un dispositivo real** -- no se afirma haber probado iPhone físicamente.

## 6. Estado no instalable

Si el botón no aparece y el navegador no ofrece instalar, revisa (`ESTADO_BD_MEJORADA_PRODUCCION.cmd` + herramientas de desarrollador del navegador):

- ¿El manifest es accesible? `curl http://127.0.0.1:8000/manifest.webmanifest`
- ¿El service worker está registrado? Pestaña "Application" → "Service Workers" en Chrome DevTools.
- ¿Ya está instalada? (revisa `chrome://apps` o el listado de aplicaciones del sistema operativo).

## Instalación desde un dispositivo remoto (Tailscale Funnel)

Igual que arriba, pero usando la URL HTTPS que entrega
`INICIAR_GTG_BIDATA_REMOTO.cmd` (`https://<dispositivo>.<tailnet>.ts.net`) en
vez de `http://127.0.0.1:8000` -- HTTPS ya lo exige el navegador para
instalar una PWA, así que Funnel lo resuelve sin certificados propios. Ver
`docs/TAILSCALE_FUNNEL_DEPLOYMENT.md` y el checklist de
`docs/REMOTE_TEST_CHECKLIST.md`. El manifest reporta `name`/`short_name`:
"GTG.BIDATA".
