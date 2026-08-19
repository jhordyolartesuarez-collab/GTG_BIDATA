# Modelo de seguridad de la publicación remota (Tailscale Funnel)

Fase 2026-08-06. Cubre exclusivamente lo que cambia porque la aplicación
puede ser alcanzada a través de una URL HTTPS pública (`https://<dispositivo>.<tailnet>.ts.net`)
en vez de únicamente `http://127.0.0.1:8000`. No repite lo ya documentado en
`docs/AUTHENTICATION.md`, `docs/PWA_SECURITY_MODEL.md` ni `docs/SINGLE_ORIGIN_ARCHITECTURE.md`.

## Arquitectura de confianza

```
Internet
  -> https://<dispositivo>.<tailnet>.ts.net   (TLS terminado por Tailscale)
  -> proxy cifrado de Tailscale (tailscaled, mismo equipo)
  -> reenvío por loopback a 127.0.0.1:8000     (HTTP plano, X-Forwarded-Proto=https)
  -> GTG.BIDATA (uvicorn, bind exclusivo 127.0.0.1)
```

`APP_HOST` sigue siendo `127.0.0.1` siempre -- Funnel nunca requiere (ni se
acepta) bind a `0.0.0.0`. La única forma de llegar al proceso desde fuera de
esta máquina es a través de `tailscaled`, que reenvía por loopback.

## Cookie de sesión (`Secure` dinámico)

`app/api/routes/auth.py::_is_https()` decide `Secure` por PETICIÓN, no por
entorno fijo:

```python
secure = settings.AUTH_COOKIE_SECURE or http_request.url.scheme == "https"
```

- HTTP local (desarrollo, `AUTH_COOKIE_SECURE=false` por defecto): `Secure=false`, sin cambios.
- HTTPS vía Funnel: `Secure=true` automáticamente, **sin tocar `.env`** ni
  mantener dos configuraciones distintas para desarrollo/remoto.
- `http_request.url.scheme` solo refleja `https` cuando uvicorn corre con
  `--proxy-headers --forwarded-allow-ips=127.0.0.1` (flags que usa
  exclusivamente `INICIAR_GTG_BIDATA_REMOTO.cmd`, nunca los scripts de
  desarrollo/producción local) y la petición llegó realmente con
  `X-Forwarded-Proto: https` desde esa IP. Fuera de eso, el esquema es `http`.
- `HttpOnly` y `Path=/` no cambian. `SameSite` sigue en `lax` (ver CSRF abajo).
- `logout` borra la cookie con los mismos atributos `Secure`/`SameSite` con
  los que se creó, para que el navegador la reconozca y la elimine.

## Proxy de confianza (`X-Forwarded-Proto` / `X-Forwarded-For`)

Se usa el `ProxyHeadersMiddleware` **ya incluido en uvicorn**
(`uvicorn[standard]`, sin dependencia nueva) vía las flags de arranque:

```
--proxy-headers --forwarded-allow-ips=127.0.0.1
```

Uvicorn solo traduce `X-Forwarded-Proto`/`X-Forwarded-For` en `request.url.scheme`/
`request.client.host` cuando la conexión TCP entrante viene de una IP listada
en `--forwarded-allow-ips`. Como el backend solo escucha en `127.0.0.1`, la
única forma de que una conexión "venga de 127.0.0.1" es que se origine en la
misma máquina -- y el único proceso que reenvía tráfico público ahí es
`tailscaled` (Funnel). Un cliente que quisiera falsificar
`X-Forwarded-Proto`/`X-Forwarded-For` tendría que ejecutar código en
DESKTOP-QSRKNNO, un nivel de acceso que ya implica poder leer el Excel, la
base SQLite y los backups directamente -- no es un límite de confianza nuevo,
es el mismo que ya existe para el resto del sistema de archivos local. Los
scripts de desarrollo/producción local (`INICIAR_BD_MEJORADA*.cmd`) **no**
agregan estas flags -- ahí no hay ningún proxy, y agregar la opción sin
necesidad ampliaría la superficie de forma innecesaria.

`TRUSTED_PROXY_IPS` (`.env`, por defecto `127.0.0.1`) documenta esta misma
decisión como configuración explícita, aunque hoy solo se usa para pasarla al
comando de uvicorn en los scripts remotos -- no hay lógica de aplicación
adicional que la lea, porque uvicorn ya resuelve el problema.

## Host permitido (`TrustedHostMiddleware`)

`app/main.py` agrega `starlette.middleware.trustedhost.TrustedHostMiddleware`
(ya incluido en Starlette/FastAPI, sin dependencia nueva) con
`allowed_hosts=settings.allowed_hosts_list` (`ALLOWED_HOSTS`, por defecto
`127.0.0.1,localhost`). Cualquier petición con un header `Host` fuera de esa
lista recibe `400 Bad Request` antes de llegar a cualquier ruta.

El hostname real de Funnel (`<dispositivo>.<tailnet>.ts.net`) **nunca se
escribe a mano** en `.env` ni en ningún documento -- `INICIAR_GTG_BIDATA_REMOTO.cmd`
lo obtiene de `scripts/tailscale_remote_helper.py hostname` (que a su vez lee
`tailscale status --json`, fuente única de verdad) y lo agrega a
`ALLOWED_HOSTS` **solo como variable de entorno del proceso uvicorn que
arranca**, nunca persistido en `.env`. Al detener la publicación remota, la
próxima vez que se use `INICIAR_BD_MEJORADA.cmd`/`_PRODUCCION.cmd` (desarrollo
o producción local, sin Funnel) el backend vuelve a arrancar con el
`ALLOWED_HOSTS` por defecto de `.env` (`127.0.0.1,localhost`), sin ningún rastro.

## CORS (sección 16 del encargo)

Sin cambios de mecanismo: `CORS_ORIGINS`/`FRONTEND_ORIGIN` siguen apuntando
solo a los orígenes de desarrollo con Vite (`http://127.0.0.1:5173`,
`http://localhost:5173`). Bajo Funnel, frontend compilado y API se sirven
desde el mismo origen (`https://<dispositivo>.<tailnet>.ts.net`) -- el
navegador nunca envía `Origin` en esa navegación normal, así que CORS no
interviene. La URL de Funnel **nunca se agrega** a `CORS_ORIGINS`: no hace
falta (mismo origen) y agregarla sin necesidad ampliaría innecesariamente
qué orígenes pueden hacer fetch con credenciales. Probado en
`backend/tests/test_remote_security.py`: origen permitido recibe
`Access-Control-Allow-Origin`, origen no permitido no lo recibe, y una
petición sin `Origin` (navegación normal) funciona igual.

## CSRF

Se evaluó si la defensa documentada en `docs/AUTHENTICATION.md` sección 9
(`SameSite=Lax` + un solo origen, sin token CSRF dedicado) seguía siendo
suficiente bajo Funnel. **Conclusión: sí, sin cambios** -- Funnel no cambia
ninguna de las dos condiciones de las que depende esa defensa:

1. Sigue siendo un solo origen (frontend + API bajo el mismo host:puerto,
   ahora `https://<dispositivo>.<tailnet>.ts.net` en vez de
   `http://127.0.0.1:8000`, pero sigue siendo uno solo).
2. `AUTH_COOKIE_SAMESITE` sigue en `lax` (no cambia con Funnel).

Un sitio malicioso servido desde otro origen sigue sin poder lograr que el
navegador adjunte la cookie de sesión en una petición `fetch`/XHR cross-site
contra la API. No se implementó ningún token CSRF dedicado -- hacerlo sería
trabajo no solicitado sin que la amenaza correspondiente exista (la condición
documentada como disparador, "servir frontend y backend desde dominios
distintos", sigue sin cumplirse). Si en el futuro se separan en subdominios
(`app.`/`api.`), esta conclusión deja de ser válida y hay que revisar de nuevo.

## Rate limiting (`app/core/rate_limit.py`)

Limitador de tasa **en memoria**, ventana fija por clave
`"{recurso}:{identidad}"`, protegido por un solo `threading.Lock` -- mismo
patrón que las cachés de `excel_reader.py`/`vigente_service.py`, sin
dependencia nueva (no se instaló `slowapi`/`limits` para un solo proceso).
Identidad = usuario autenticado si hay cookie de sesión válida, si no, IP del
cliente. Complementa (no sustituye) el bloqueo por intentos fallidos de login
ya existente por usuario (`auth_service`, con lockout progresivo).

| Recurso | Límite | Ventana | Endpoints |
|---|---|---|---|
| `login` | 20 | 60s | `POST /api/auth/login` |
| `search-bulk` | 30 | 60s | `POST /api/products/search-bulk` |
| `parse-tsv` | 30 | 60s | `POST /api/audit/parse-tsv` |
| `preview` | 30 | 60s | `POST /api/audit/preview-edit\|add\|hybrid` |
| `dry-run` | 10 | 60s | `POST /api/save/dry-run` |
| `image` | 120 | 60s | `GET /api/products/{sku}/image[/status]` |
| `history` | 60 | 60s | `GET /api/history/operations[/{id}]` |
| `health` | 120 | 60s | `GET /api/health/live\|ready` (público) |

Excedido el límite: `429` con `codigo=LIMITE_DE_TASA_EXCEDIDO` y cabecera
`Retry-After` (segundos). `RATE_LIMIT_ENABLED=true` por defecto (`.env`);
se puede apagar solo para depuración local puntual. Los límites se eligieron
generosos para el único administrador real (probado: 5 logins seguidos con
credenciales correctas nunca activan el límite de 20/60s) y ajustados para
frenar abuso volumétrico automatizado.

ponytail: diccionario en memoria de un solo proceso -- se reinicia con el
backend y no se comparte entre workers. Correcto porque este backend corre
como un único proceso uvicorn (nunca multi-worker en esta fase). Si algún
día hay más de un worker, mover a un almacén compartido (Redis/SQLite).

## Documentación de API (`API_DOCS_ENABLED`)

`INICIAR_GTG_BIDATA_REMOTO.cmd` fija `API_DOCS_ENABLED=false` como variable
de entorno del proceso remoto (nunca se toca `.env`) -- `/docs`, `/redoc` y
`/openapi.json` quedan sin registrar (`app/main.py::docs_kwargs`, ya existía
desde la fase PWA). En desarrollo/producción local sin Funnel, sigue el valor
de `.env` (`true` por defecto, para seguir usando Swagger localmente).

## Health público

`GET /api/health/live`/`GET /api/health/ready` (sin sesión, ya existían desde
la fase PWA) son los únicos endpoints pensados para consultarse a través de
Funnel sin autenticar. Ninguno de los dos devuelve ruta absoluta, hash,
usuario de Windows ni nombre del tailnet -- solo booleanos. `GET /api/health`
(detallado, con hashes) sigue exigiendo sesión de administrador, sin cambios.
Ambos quedan además bajo el límite `health` de la tabla de arriba.

## HSTS

`Strict-Transport-Security` (`max-age=86400; includeSubDomains`) se agrega
**solo** cuando `request.url.scheme == "https"` (`app/core/security_headers.py`)
-- nunca sobre HTTP local, para no anunciar una garantía falsa. `max-age`
corto (1 día) a propósito: esta es una publicación de prueba que se apaga
entre sesiones, no se busca que un navegador "recuerde" HTTPS obligatorio
para este host más allá de lo que dura la prueba real.

## Lo que NO cambió

Auditoría previa, guardado seguro (`WRITE_ENABLED=false`,
`ALLOW_ORIGINAL_REPLACEMENT=false`, `POST /api/save/commit` sigue `503`),
autenticación (`scrypt`, sesiones opacas, bloqueo por intentos), CSP,
`X-Frame-Options`, `X-Content-Type-Options`, exclusión de `_backup_originales`
en imágenes, ninguna de las reglas ya documentadas en etapas anteriores.
