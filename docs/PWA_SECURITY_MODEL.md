# PWA_SECURITY_MODEL.md — Modelo de seguridad de la fase PWA / origen único (2026-08-05)

## 1. Principio rector

BD_MEJORADA es una aplicación de **datos vivos**: el Excel puede cambiar en cualquier momento (edición futura real, otro proceso). La PWA es **instalable pero no funcional offline para datos** -- solo el cascarón (HTML/CSS/JS/iconos/manifest) es cacheable; ninguna respuesta de negocio lo es. Decisión ya tomada y documentada en `docs/PWA_AND_NATIVE_APP_OPTIONS.md` sección 2-3, implementada literalmente en esta fase.

## 2. Política de caché del service worker

`vite-plugin-pwa` en modo `generateSW` con `workbox.runtimeCaching` declarando **`NetworkOnly`** para todo `urlPattern: /^\/api\//`, más `navigateFallbackDenylist: [/^\/api\//]` (el fallback de navegación del SW nunca intercepta una petición de API). El precache automático de Workbox (`globPatterns`, por defecto) solo incluye los archivos generados por el build (`dist/**`) -- nunca una respuesta de `fetch()` a `/api/*`, porque esas respuestas no forman parte del build.

**Nunca se cachea:** `/api/auth/*` (ni `/me` ni `/status`), `/api/dashboard/*`, `/api/products/*` (búsqueda, listado, ficha), `/api/audit/preview-*`, `/api/save/*` (incluido dry-run), `/api/history/*`, `/api/status/*`, VIGENTE, imágenes de producto, backups, temporales, los dos Excel.

**Sí se cachea (shell):** HTML/CSS/JS compilados, iconos, `manifest.webmanifest`. Ver `docs/PWA_IMPLEMENTATION.md` sección 2 y `docs/SINGLE_ORIGIN_ARCHITECTURE.md` sección 5 para las cabeceras HTTP exactas que refuerzan esto en el propio servidor (no solo en el service worker).

## 3. Doble capa de protección para `/api/*`

1. **Service worker:** `NetworkOnly` explícito (sección 2) -- ni siquiera lo intenta desde caché.
2. **Servidor:** `app/core/security_headers.py` fija `Cache-Control: no-store` en toda respuesta bajo `/api/*` que el propio endpoint no haya fijado ya explícitamente (la única excepción real hoy es `GET /api/products/{sku}/image`, que sí define su propia política de caché con ETag -- ver `docs/PRODUCT_IMAGE_REPOSITORY_AUDIT.md`; el middleware respeta esa cabecera existente y no la sobrescribe).

Ninguna de las dos capas depende de la otra para ser correcta -- es intencionalmente redundante.

## 4. Servidor no disponible -- qué se distingue y cómo

`frontend/src/features/auth/AuthContext.tsx` intercepta el resultado de la comprobación inicial de sesión (`GET /api/auth/status`): si el `fetch()` falla por completo (`ApiClientError.status === 0`, ya existente en `frontend/src/api/client.ts` desde antes de esta fase para el caso "sin conexión"), se interpreta como **servidor inalcanzable** -- distinto de un 401 real (que sí es "no hay sesión", resultado válido). En ese caso, `AuthProvider` renderiza `ServerUnavailableScreen` **en vez de** los hijos (bloquea toda la aplicación detrás, nunca deja pasar un dashboard a medio cargar).

`ServerUnavailableScreen` distingue, con `navigator.onLine`:

- **Sin Internet** (`navigator.onLine === false`): "Este dispositivo no tiene conexión a Internet."
- **Backend inalcanzable con Internet presente**: "No se pudo conectar con el servidor de BD_MEJORADA. Puede estar apagado o en la red local." -- cubre tanto "proceso apagado" como "Excel/ZK no disponibles a nivel de arranque" de forma genérica; el diagnóstico fino de Excel/ZK específicamente ya existe en `GET /api/status/technical` (protegido, Etapa 6) y en `GET /api/health/ready` (público, sección 6 de este documento) para cuando el backend SÍ responde pero está degradado -- no se duplicó esa lógica dentro de la pantalla de "sin servidor", que por definición es para cuando no hay ninguna respuesta.

Sin stack trace, sin código HTTP crudo. Muestra hora del último intento y un botón **Reintentar** que vuelve a ejecutar la misma comprobación (`checkConnection`, reutilizada tanto en el montaje inicial como en el reintento manual). Nunca muestra datos cacheados como si fueran actuales -- no hay ningún dato de negocio en esta pantalla, solo el mensaje.

## 5. Sesión y cookies bajo un solo origen

Sin cambios de mecanismo respecto a `docs/AUTHENTICATION.md` (Etapa 6): cookie `HttpOnly` (ilegible desde JavaScript/el service worker), `SameSite=Lax`, `Secure=false` en HTTP local (`AUTH_COOKIE_SECURE` pasará a `true` solo cuando exista HTTPS real, ver `docs/FUTURE_CLOUDFLARE_PREREQUISITES.md`). Bajo un solo origen, la defensa CSRF ya documentada (`SameSite=Lax` + mismo origen, sin token dedicado) sigue siendo válida sin cambios -- de hecho la arquitectura de un origen es la que la sostiene (separar `app.`/`api.` en subdominios la habría roto, ya descartado en `docs/INFRASTRUCTURE_DECISION_RECORD.md` sección 8). No se guarda ningún token en `localStorage`, no hay cookie legible desde JS.

## 6. Cabeceras de seguridad (`app/core/security_headers.py`, aplicado a toda respuesta)

| Cabecera | Valor | Excepción |
|---|---|---|
| `X-Content-Type-Options` | `nosniff` | Ninguna |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | Ninguna |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` | Ninguna (nada de esto se usa hoy) |
| `X-Frame-Options` | `DENY` | Ninguna |
| `Content-Security-Policy` | `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'` | **`/docs` y `/redoc`** (ver abajo) |
| `Strict-Transport-Security` | No se agrega | Solo HTTP local en esta fase -- agregarlo ahora anunciaría una garantía falsa; queda para cuando exista HTTPS real (Cloudflare) |

**Excepción de CSP documentada:** la UI de Swagger/Redoc que trae FastAPI por defecto carga scripts desde CDN e inyecta un `<script>` inline de arranque -- bajo `script-src 'self'` quedaría rota visualmente. Se excluye `/docs`/`/redoc` de la cabecera CSP (el resto de cabeceras sí se aplican ahí). Antes de una publicación pública real, `API_DOCS_ENABLED=false` retira esas rutas por completo (sección 21 del encargo), volviendo esta excepción irrelevante fuera de desarrollo/validación local.

**`style-src 'unsafe-inline'`:** React aplica estilos en línea vía el atributo `style=""` (AG Grid en particular posiciona filas/columnas así) -- CSP gobierna eso con la misma directiva que las etiquetas `<style>`. El riesgo de inyección vía CSS es mucho menor que vía script, y no hay ningún punto del frontend que inserte CSS de origen no confiable. **`script-src` nunca incluye `'unsafe-inline'` ni `'unsafe-eval'`.**

`API_DOCS_ENABLED` (nuevo, `backend/app/core/config.py`, por defecto `true`): controla `docs_url`/`redoc_url`/`openapi_url` al construir `FastAPI(...)` (extraído a `main.docs_kwargs(enabled)`, función pura, probada directamente sin reconstruir la app). En `false`, esas tres rutas no existen -- ni siquiera devuelven 404 con la forma habitual de la app, simplemente no están registradas.

## 7. Archivos estáticos -- superficie servida

`FRONTEND_DIST_DIR` (por defecto `frontend/dist`) es la única carpeta que `app/core/static_frontend.py` puede servir, con comprobación de `relative_to` antes de abrir cualquier archivo (ver `docs/SINGLE_ORIGIN_ARCHITECTURE.md` sección 4). El endpoint autenticado de imágenes de producto (`GET /api/products/{sku}/image`, Etapa 9) sigue siendo un router `/api/*` aparte, protegido por `require_admin`, sin relación con este mecanismo de archivos estáticos.

## 8. Health público vs. protegido

| Ruta | Protección | Expone |
|---|---|---|
| `GET /api/health` | `require_admin` | Hash SHA-256 completo, ruta absoluta, tamaño, fecha -- **detallado, nunca público** |
| `GET /api/health/live` | Pública | `{"vivo": true}` -- nada más |
| `GET /api/health/ready` | Pública | 4 booleanos + `escritura_habilitada` -- **sin hash, sin ruta** |

`/api/health/live` y `/api/health/ready` existen para un monitor externo futuro (el túnel Cloudflare, o cualquier health-check de servicio de Windows) que no tiene ni debe tener sesión de administrador -- ver `docs/FUTURE_CLOUDFLARE_PREREQUISITES.md`.

## 9. Límite de payload y subida de archivos

Sin cambios en esta fase -- no hay endpoints de subida de archivos (`multipart/form-data`) en el backend; el "pegado" de productos sigue siendo texto plano vía JSON. Un límite explícito de tamaño de body queda como tarea futura documentada en `docs/INFRASTRUCTURE_DECISION_RECORD.md` sección 4 (sin cambios respecto a esa evaluación).

## 10. Lo que esta fase NO cambia en seguridad

No se tocó `auth_service.py`, no se debilitó ninguna regla de sesión, no se agregó ningún endpoint de escritura, `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` siguen en `false`, `POST /api/save/commit` sigue `503` incondicionalmente.

## 11. Fase Tailscale Funnel (2026-08-06)

`NetworkOnly` para `/api/*` no cambia bajo Funnel -- el service worker sigue
sin cachear ningún dato de negocio ni VIGENTE, sea la URL
`http://127.0.0.1:8000` o `https://<dispositivo>.<tailnet>.ts.net`. Detalle
del modelo de seguridad HTTP específico de Funnel (cookie `Secure` dinámica,
hosts permitidos, rate limiting, documentación de API deshabilitada) en
`docs/TAILSCALE_FUNNEL_SECURITY.md` -- no se repite aquí.
