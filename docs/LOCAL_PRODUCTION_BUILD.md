# LOCAL_PRODUCTION_BUILD.md — Build y arranque de producción local (2026-08-05)

Cómo construir y levantar BD_MEJORADA en modo "producción local": un solo proceso, un solo puerto, sin Vite dev server, sin PowerShell. Ver `docs/SINGLE_ORIGIN_ARCHITECTURE.md` para la arquitectura y `docs/PWA_IMPLEMENTATION.md` para la PWA.

## 1. Requisitos previos

- `backend/.venv` creado e instalado (`backend/requirements.txt`).
- `frontend/node_modules` instalado (`npm install`).
- `.env` en la raíz, copiado de `.env.example`, con `WRITE_ENABLED=false` y `ALLOW_ORIGINAL_REPLACEMENT=false` (los valores por defecto).
- Un administrador ya creado (`CREAR_ADMINISTRADOR.cmd create --username admin`, ver `docs/ADMIN_MANAGEMENT.md`).

## 2. Construir el frontend

```
CONSTRUIR_FRONTEND.cmd
```

Ejecuta `npm run build` (`tsc -b && vite build`) dentro de `frontend/`, y verifica que existan `dist/index.html`, `dist/manifest.webmanifest`, `dist/icons/icon-192.png`, `dist/icons/icon-512.png` y `dist/sw.js` (advierte, no falla, si falta alguno salvo `index.html`). **No inicia ningún servidor.**

Build reproducible: `tsc -b` primero (falla el build entero si hay un error de tipos), luego `vite build` con `NODE_ENV=production` implícito — Vite aplica `frontend/.env.production` (`VITE_API_BASE_URL` vacío a propósito, ver `docs/SINGLE_ORIGIN_ARCHITECTURE.md`) en vez de `.env.local` (que sigue existiendo para `npm run dev`). Sourcemaps deshabilitados (comportamiento por defecto de `vite build` sin `build.sourcemap: true`, no se agregó esa opción). Assets con hash de contenido en el nombre (`index-<hash>.js`, comportamiento nativo de Vite, sin configuración adicional).

## 3. Iniciar producción local

```
INICIAR_BD_MEJORADA_PRODUCCION.cmd
```

Qué hace, en orden:

1. Verifica `backend/.venv`, `frontend/dist/index.html` y `.env` — si falta alguno, se detiene con un mensaje claro (nunca arranca a medias).
2. Advierte (no bloquea) si `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` no están en `false` en `.env`.
3. Si ya hay un backend de producción registrado (`logs/backend_prod.pid`) y vivo, no inicia un segundo proceso.
4. Si el puerto 8000 ya está ocupado por algo que este script no inició, se detiene e informa — nunca lo mata.
5. Inicia `backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000` (**sin `--reload`**) en una ventana minimizada aparte, log en `logs/backend_prod.log`.
6. Descubre el PID real del proceso escuchando en el puerto 8000 vía `netstat -ano` (sin WMIC, sin PowerShell) y lo guarda en `logs/backend_prod.pid`.
7. Espera a que `GET /api/health/live` responda `200` (hasta 30 intentos de 1s).
8. Abre el navegador por defecto en `http://127.0.0.1:8000`.

**Bind exclusivo a `127.0.0.1`** — nunca `0.0.0.0`, no se expone en la red local durante esta fase (sección 24 del encargo).

## 4. Verificar estado

```
ESTADO_BD_MEJORADA_PRODUCCION.cmd
```

Solo lectura: PID registrado y si sigue vivo, si el puerto 8000 está ocupado, el cuerpo de `/api/health/live` y `/api/health/ready`, y los valores actuales de `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` leídos de `.env`. Nunca detiene ni inicia nada.

## 5. Detener

```
DETENER_BD_MEJORADA_PRODUCCION.cmd
```

Lee `logs/backend_prod.pid`, confirma que ese PID sigue siendo un proceso `python.exe` vivo, y ejecuta `taskkill /PID <pid> /T /F` (detiene el proceso y su árbol de hijos reales, mecanismo nativo de Windows -- equivalente en CMD puro a lo que `scripts/stop_development.ps1` hacía enumerando `Win32_Process` con WMIC/PowerShell). Nunca toca un PID que no sea el que este flujo registró.

## 6. Por qué no hay un `scripts/run_production.py`

La primera versión de este diseño consideró que el propio proceso de `uvicorn` escribiera su PID a un archivo al arrancar (evitando parsear `netstat`). Se descartó: `netstat -ano | findstr ":8000.*LISTENING"` (sección 5.6 de arriba) ya identifica el PID real que ocupa el puerto usando solo herramientas nativas de Windows, sin necesitar un script lanzador adicional ni tocar `app/main.py` por un motivo puramente operativo -- más simple, menos código, mismo resultado. Documentado aquí porque fue una decisión de diseño real durante esta fase, no un detalle trivial.

## 7. Hallazgo real durante la verificación de esta fase (bug corregido)

Al ejercitar manualmente la ficha técnica (SKU 24928) contra el build de producción real, la vista previa falló con `TypeError: Failed to construct 'URL': Invalid base URL`. Causa raíz: `frontend/src/api/images.ts` tenía su propia constante `BASE_URL` duplicada (`import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000'`) -- el operador `??` no cubre el caso de cadena vacía (solo `null`/`undefined`), y `frontend/.env.production` deja `VITE_API_BASE_URL` vacío a propósito para producción de un solo origen. `new URL(path, '')` lanza excepción porque una cadena vacía no es una URL base válida. **Corrección de raíz:** `client.ts` ahora exporta un único `BASE_URL` (`import.meta.env.VITE_API_BASE_URL || window.location.origin`, con `||` para cubrir también la cadena vacía) y `images.ts` lo importa en vez de repetir la lógica -- un solo lugar de verdad para toda URL absoluta construida en el frontend. Verificado con una búsqueda completa (`grep -rn "VITE_API_BASE_URL" src`) de que no quedó ninguna otra copia del patrón roto.

**Segundo hallazgo, no un bug:** tras aplicar la corrección y reconstruir, una pestaña con una sesión ya abierta siguió mostrando el error -- el service worker de esa pestaña ya había precacheado el shell viejo (comportamiento esperado de `registerType: 'prompt'`, ver `docs/PWA_IMPLEMENTATION.md` sección 5) y no se había aplicado ninguna actualización todavía. Una pestaña nueva sí cargó la versión corregida de inmediato. Confirma que el flujo de actualización funciona como se diseñó, no reveló un defecto adicional.

## 8. Rendimiento observado (build real, esta máquina, medición informal)

| Paso | Observado |
|---|---|
| `npm run build` | ~1-2 s de transformación + build de Vite (225 módulos) |
| Arranque del backend hasta `/api/health/live` = 200 | Dentro del primer intento del bucle de espera (≤ 1 s) tras que el puerto empieza a escuchar |
| Bundle principal (`index-*.js`) | ~504 KB sin comprimir / ~150 KB gzip (chunk único, advertencia de Vite por superar 500 KB -- no se atacó en esta fase, ver limitaciones) |
| Precache de Workbox | 15 entradas, ~1.65 MB total |

No se sacrificó seguridad por rendimiento -- el chunk grande es el mismo bundle principal que ya existía antes de esta fase (login/dashboard/búsqueda), no una regresión introducida por la PWA.

## 9. Restricciones respetadas sin excepción

`WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `POST /api/save/commit` sigue `503`, bind exclusivo a `127.0.0.1`, ningún puerto público abierto, Cloudflare no instalado, ambos Excel verificados bit a bit idénticos antes y después de toda la sesión (ver reporte final).
