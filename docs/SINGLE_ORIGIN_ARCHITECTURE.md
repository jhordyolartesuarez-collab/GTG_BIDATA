# SINGLE_ORIGIN_ARCHITECTURE.md — Arquitectura de un solo origen (fase PWA, 2026-08-05)

Implementación real (no propuesta) de la arquitectura descrita en `docs/INFRASTRUCTURE_DECISION_RECORD.md` sección 6 ("Frontend compilado servido por FastAPI, nunca Vite dev server en producción"). **No se instaló Cloudflare, no se abrió ningún puerto público, no se accedió a producción** — todo lo de este documento opera en `http://127.0.0.1:8000`.

## 1. Objetivo

```
http://127.0.0.1:8000/          → frontend compilado (React, build de Vite)
http://127.0.0.1:8000/api/*     → backend FastAPI
```

Un solo proceso (`uvicorn`), un solo puerto, un solo origen para el navegador — sin CORS entre frontend y API (mismo origen), sin `VITE_API_BASE_URL` codificado.

## 2. Prioridad de rutas real (orden de registro en `backend/app/main.py`)

1. Routers `/api/*` (auth, health, metadata, products, validation, dashboard, audit, save, history, status) — registrados primero.
2. `GET /` — sirve `frontend/dist/index.html` si el build existe (`FileResponse`, `Cache-Control: no-cache`); si no existe build, responde el ping JSON original (`{"servicio": "BD_MEJORADA API", ...}`) — modo API-only, compatible con desarrollo (Vite dev server aparte).
3. `/docs`, `/redoc`, `/openapi.json` — rutas propias de FastAPI, registradas al construir `FastAPI(...)`, condicionadas por `API_DOCS_ENABLED` (ver `docs/PWA_SECURITY_MODEL.md` sección 6).
4. `/assets/*` — `StaticFiles` montado sobre `frontend/dist/assets` (JS/CSS con hash de contenido de Vite).
5. Fallback SPA (`app/core/static_frontend.py`, función `mount_frontend`, catch-all `GET /{full_path:path}`, registrado **al final**) — sirve cualquier archivo real de `frontend/dist` (manifest, iconos, `sw.js`) o, si no hay archivo, `index.html` (para que React Router resuelva la ruta en el cliente).

## 3. Por qué el catch-all nunca intercepta `/api/*`

`static_frontend._catch_all` revisa explícitamente si `full_path` empieza por `api/` y, si es así, lanza `HTTPException(status_code=404)` — el 404 estándar de FastAPI (`{"detail": "Not Found"}`), **nunca** `index.html`. Esto preserva un comportamiento ya probado antes de esta fase: `test_by_model_path_param_con_barra_no_soportado` (en `backend/tests/test_api.py`, sin cambios) depende de que una ruta `/api/...` con segmentos inesperados devuelva el 404 genérico de ASGI sin el envoltorio `success/data/errors` — se decidió preservar exactamente esa forma en vez de sustituirla por el envoltorio de la aplicación, para no romper esa prueba ya existente ni el contrato ya documentado.

Ninguna ruta `/api/*` real puede llegar al catch-all: los routers ya la resuelven (200/4xx/5xx propios) o, si el path no coincide con ningún endpoint, cae en este 404 explícito — nunca en el fallback SPA.

## 4. Protección de path traversal

`_catch_all` resuelve `(dist_dir / full_path).resolve()` y comprueba `relative_to(dist_dir.resolve())` antes de considerar servir un archivo; si el path resuelto queda fuera de `frontend/dist`, se trata como no encontrado (mismo 404 de arriba). Nada fuera de `frontend/dist` es servible por esta vía — `data/`, `backups/`, `temp/`, `logs/`, `locks/`, `.env`, los dos Excel y el código fuente del backend **nunca están bajo `frontend/dist`**, así que ninguna petición puede alcanzarlos por este mecanismo. Verificado con pruebas parametrizadas (`backend/tests/test_static_frontend.py::test_archivos_sensibles_no_son_publicos`) que confirman que esas rutas, cuando se piden, caen en el fallback SPA (200, `text/html`) — nunca en el contenido binario real.

## 5. Caché

| Ruta | Cache-Control | Motivo |
|---|---|---|
| `/assets/*` | `public, max-age=31536000, immutable` | Nombre de archivo con hash de contenido (Vite) — un cambio real siempre produce un nombre distinto. |
| `/`, `/manifest.webmanifest`, `/sw.js`, cualquier archivo servido por el fallback SPA | `no-cache` | El navegador debe revalidar siempre (ETag/Last-Modified) para detectar una versión nueva del shell sin esperar a que expire un TTL. |
| `/api/*` | `no-store` (salvo que el propio endpoint fije su Cache-Control, p. ej. la imagen de producto) | Nunca se cachea una respuesta de negocio — ver `docs/PWA_SECURITY_MODEL.md`. |

La cabecera de `/assets/*` la aplica `app/core/security_headers.py` (mismo middleware que las demás cabeceras de seguridad, sección única de verdad), no el mount de `StaticFiles`.

## 6. Config nueva (`backend/app/core/config.py`)

- `FRONTEND_DIST_DIR: Path = <raíz>/frontend/dist` — opcional en el sentido de que, si no existe, el backend sigue funcionando en modo API-only (no bloquea el arranque, a diferencia de `EXCEL_PATH`/`ZK_PATH`).
- `API_DOCS_ENABLED: bool = True` — ver `docs/PWA_SECURITY_MODEL.md` sección 6.

## 7. `GET /` con y sin build

- **Con build** (`frontend/dist/index.html` existe): sirve el shell de la SPA.
- **Sin build** (desarrollo, con Vite dev server en `:5173` aparte): sigue devolviendo el ping JSON original — comportamiento sin cambios respecto a las Etapas 2-9, cero impacto en el flujo de desarrollo existente.

## 8. Verificación real ejecutada en esta fase

Contra el build de producción real, servidor real en `127.0.0.1:8000` (ver `docs/LOCAL_PRODUCTION_BUILD.md` para cómo se levantó):

- `GET /` → 200, `text/html`, referencia al bundle con el hash correcto del build actual.
- `GET /assets/index-<hash>.js` → 200, `Cache-Control: public, max-age=31536000, immutable`.
- `GET /manifest.webmanifest` → 200, `Content-Type: application/manifest+json`.
- `GET /sw.js` → 200, `Content-Type: text/javascript`.
- `GET /api/no-existe` → 404, `{"detail":"Not Found"}` (sin envoltorio, sin `index.html`).
- `GET /productos/editar?modelo=8100B-S%2F24` (navegación directa, recarga dura) → 200, `text/html` (fallback SPA), React Router resuelve la ruta en el cliente y carga el Modelo `8100B-S/24` (SKU 24928) correctamente.
- `GET /docs` → 200, sin cabecera `Content-Security-Policy` (excepción documentada).

## 9. Qué NO cambia

- El cliente HTTP del frontend (`frontend/src/api/client.ts`) sigue enviando `credentials: 'include'` y usando el mismo envoltorio `success/data/errors/warnings/metadata/request_id` — ningún endpoint de negocio cambió de forma.
- La autenticación (`docs/AUTHENTICATION.md`) no cambió de mecanismo — cookie `HttpOnly`/`SameSite=Lax`, sin JWT. Bajo un solo origen, la defensa CSRF basada en `SameSite=Lax` es, si acaso, más simple de razonar (nunca hay un segundo origen que considerar).
