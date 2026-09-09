# AUTHENTICATION.md — Autenticación real de administrador (Etapa 6, 2026-08-04)

Documenta la implementación de autenticación real que reemplaza el bypass de las Etapas 2-5. Backend: `backend/app/services/auth_service.py`, `backend/app/api/deps.py`, `backend/app/api/routes/auth.py`. Frontend: `frontend/src/features/auth/`.

## 1. Modelo de datos

Tres tablas nuevas en `data/bd_mejorada_meta.sqlite3` (mismo archivo del historial externo de la Etapa 5, `backend/app/services/history_db.py`, `CREATE TABLE IF NOT EXISTS` — no se tocó ninguna tabla existente):

- **`users`**: `username` (PK), `password_hash`, `password_salt`, `role` (por ahora siempre `ADMINISTRADOR`), `active` (0/1), `created_at`, `last_login_at`.
- **`sessions`**: `token_hash` (PK, nunca el token crudo), `username`, `created_at`, `expires_at`, `last_access_at`.
- **`login_attempts`**: `id`, `username`, `success` (0/1), `ip`, `timestamp` — base del bloqueo temporal.

## 2. Contraseñas

Nunca en texto plano. `hashlib.scrypt` (librería estándar, sin dependencia nueva) con `n=2^14, r=8, p=1, dklen=64` y sal aleatoria de 16 bytes por usuario (`secrets.token_bytes`). `verify_password` compara con `hmac.compare_digest` (tiempo constante). Los parámetros de costo son fijos en el código (no configurables por `.env`) — no hay razón real hoy para exponer ese knob.

## 3. Sesiones

**No son JWT.** Son tokens opacos de alta entropía (`secrets.token_urlsafe(32)`). El servidor únicamente guarda `sha256(SESSION_SECRET:token)` en `sessions.token_hash` — el token crudo solo existe en la cookie del navegador y en la respuesta de `/login`. `SESSION_SECRET` actúa como pepper: aunque la base de datos completa se filtrara, un atacante no podría reconstruir un token válido sin conocer también el pepper.

- **`AUTH_COOKIE_NAME`** (`bd_mejorada_session` por defecto), **`HttpOnly`** siempre, **`SameSite`** configurable (`AUTH_COOKIE_SAMESITE`, `lax` por defecto), **`Secure`** configurable (`AUTH_COOKIE_SECURE`, `false` en desarrollo local por HTTP).
- **`SESSION_EXPIRE_MINUTES`** (480 por defecto) define tanto el `max_age` de la cookie como la expiración server-side (`sessions.expires_at`) — ambas se verifican, nunca solo el lado cliente.
- Cada request válido actualiza `last_access_at` (`touch_session`), pero **no** extiende `expires_at` — una sesión expira a una hora fija desde el login, no por inactividad. (No implementado: expiración deslizante — no se pidió y añade complejidad sin un caso de uso claro todavía.)

### 3.1 SESSION_SECRET en desarrollo

Si `AUTH_ENABLED=true` y `SESSION_SECRET` está vacío, `backend/app/core/config.py::validate_settings` genera uno efímero por proceso (`secrets.token_hex(32)`) **solo si `APP_ENV` es `development` o `test`** — fuera de esos entornos, falta de `SESSION_SECRET` es un `ConfigurationError` que impide arrancar. Consecuencia práctica: **cada reinicio del backend en desarrollo invalida todas las sesiones activas** (el pepper cambia, ningún hash antiguo vuelve a coincidir) a menos que se fije `SESSION_SECRET` explícitamente en `.env` — recomendado para el uso diario, generado con:

```
python -c "import secrets; print(secrets.token_hex(32))"
```

`.env.example` documenta la variable vacía (nunca con un valor real) — ver sección 40 más abajo.

## 4. Prevención básica de fuerza bruta

`auth_service.check_lockout` cuenta la racha de intentos fallidos **más reciente y consecutiva** (un login exitoso la interrumpe) dentro de la ventana `LOGIN_LOCKOUT_MINUTES` (15 por defecto). Al alcanzar `MAX_LOGIN_ATTEMPTS` (5 por defecto), la cuenta queda bloqueada hasta que el intento fallido más antiguo de la racha salga de la ventana — el mensaje de error incluye los segundos restantes.

**Bug real encontrado y corregido durante esta etapa** (ver `backend/app/services/auth_service.py::login`): el intento fallido se registraba con `record_attempt` **dentro** del bloque `with history_db.session(...)`, y ese context manager hace `ROLLBACK` automático si una excepción escapa del bloque (`AuthenticationError`, en este caso) — el registro del intento fallido nunca se confirmaba, así que el contador de fuerza bruta jamás se activaba. Se corrigió decidiendo el desenlace **dentro** del bloque (sin lanzar ahí), dejando que el bloque termine normalmente (con `commit`), y lanzando la excepción **después**. Prueba de regresión: `backend/tests/test_auth_service.py::test_bloqueo_tras_max_intentos_fallidos`.

## 5. Endpoints

| Endpoint | Público/Protegido | Notas |
|---|---|---|
| `POST /api/auth/login` | Público | Usuario/contraseña -> cookie de sesión. 401 `CREDENCIALES_INVALIDAS` o `CUENTA_BLOQUEADA` (nunca revela si el usuario existe). |
| `POST /api/auth/logout` | Público (no-op si no hay sesión) | Invalida la sesión en el servidor y borra la cookie. |
| `GET /api/auth/me` | Protegido | Usuario/rol de la sesión actual. |
| `GET /api/auth/status` | Público | `{auth_enabled, authenticated}` — **nunca** incluye username ni ningún dato de sesión. |
| `POST /api/auth/change-password` | Protegido | Exige la contraseña actual correcta. |

## 6. Protección de rutas (backend)

`backend/app/api/deps.py`: `get_current_user` (lee la cookie, resuelve la sesión o `None`), `require_authenticated_user` (401 `NO_AUTENTICADO` si no hay sesión), `require_admin` (403 `ACCESO_DENEGADO` si el rol no es `ADMINISTRADOR` — hoy es el único rol, pero la dependencia ya existe separada para no reescribir routers cuando se agreguen roles con menos privilegios).

Todos los routers de negocio se registran en `backend/app/main.py` con `dependencies=[Depends(require_admin)]`: `audit`, `save`, `history`, `status`, `dashboard`, `products`, `validation`, `metadata`, y **`health` (el detallado, con hashes/rutas)**. Público: `"/"` (ping mínimo) y `auth.router` (que internamente distingue login/status de me/change-password).

## 7. Protección de rutas (frontend)

`frontend/src/features/auth/ProtectedRoute.tsx` envuelve toda página excepto `/login`; si `AuthContext.user` es `null` redirige a `/login` conservando la ruta de origen (`state.from`) para volver tras iniciar sesión. `frontend/src/api/authEvents.ts` es un pub/sub minúsculo: el cliente HTTP (`frontend/src/api/client.ts`) emite `unauthenticated` **solo** cuando el código de error es `NO_AUTENTICADO` o `SESION_EXPIRADA` (nunca ante `CREDENCIALES_INVALIDAS`/`CUENTA_BLOQUEADA` del propio formulario de login, que no deben disparar un logout global) — `AuthContext` se suscribe y limpia `user` al recibirlo, lo que hace que `ProtectedRoute` redirija en la siguiente re-renderización. Un 403 se traduce a un mensaje de "sin permiso" (`describeApiError`), nunca a una redirección a login.

## 8. Bootstrap del administrador inicial (ampliado en la Etapa 7)

**No existe endpoint de registro** (por diseño: un registro público sería una superficie de ataque innecesaria para una app de un solo administrador). El único mecanismo es el script CLI `scripts/create_admin.py`, con subcomandos `create`/`reset-password`/`deactivate`/`activate`/`status`:

```
backend\.venv\Scripts\python.exe scripts\create_admin.py create --username admin
backend\.venv\Scripts\python.exe scripts\create_admin.py status --username admin
```

Pide la contraseña de forma oculta (`getpass`, dos veces para confirmar) — **nunca se pasa por argumento de línea de comandos** (quedaría en el historial de la shell). `create` rechaza un usuario duplicado (usar `reset-password` para cambiar su contraseña). `status` nunca imprime el hash ni la sal. Ningún valor de contraseña real vive en el repositorio, en `.env`, en `.env.example` ni en este documento. Detalle completo de los 5 subcomandos y el flujo de recuperación en `docs/ADMIN_MANAGEMENT.md` (Etapa 7).

## 9. Qué NO se implementó (alcance de esta etapa)

- **CSRF con token dedicado**: se decidió no construir un sistema de doble-submit-cookie. La defensa real contra CSRF en este diseño es `SameSite=Lax` en la cookie de sesión — los navegadores modernos no adjuntan una cookie `SameSite=Lax` en una petición `fetch`/XHR cross-site (solo en navegaciones de nivel superior con método seguro), así que un sitio malicioso no puede disparar una petición autenticada contra la API desde JavaScript. Documentado aquí como decisión consciente, no como omisión accidental — si en el futuro se necesita servir el frontend desde un dominio distinto al backend con `SameSite=None`, esta defensa deja de bastar y hay que añadir un token CSRF explícito.
- **Expiración deslizante de sesión** (renovar `expires_at` en cada request) — no pedido, no implementado.
- **Roles adicionales** — el esquema ya soporta `role` por usuario; no se creó ningún rol ficticio.
- **Recuperación de contraseña por correo** — sin infraestructura de correo en esta etapa (excluido explícitamente en el encargo).

## Fase PWA / origen único (2026-08-05)

Sin cambios de mecanismo. Sirviendo el frontend compilado y la API bajo el mismo origen (`http://127.0.0.1:8000`, ver `docs/SINGLE_ORIGIN_ARCHITECTURE.md`), la defensa CSRF de esta sección (`SameSite=Lax` + un solo origen) queda, si acaso, más simple de razonar -- ya no hay que confirmar que frontend y backend compartan host (el mismo proceso los sirve a ambos). `AUTH_COOKIE_SECURE` seguirá en `false` hasta que exista HTTPS real (`docs/FUTURE_CLOUDFLARE_PREREQUISITES.md` sección 7). El service worker nunca puede leer la cookie de sesión (sigue siendo `HttpOnly`) ni cachear `/api/auth/*` (`docs/PWA_SECURITY_MODEL.md` sección 2). Las dos rutas de salud nuevas, `GET /api/health/live`/`GET /api/health/ready`, son deliberadamente públicas (sin `Depends(require_admin)`) porque están pensadas para un monitor externo sin sesión -- nunca devuelven hash ni ruta absoluta, a diferencia de `GET /api/health` que sigue protegido.

## Fase Tailscale Funnel (2026-08-06)

`AUTH_COOKIE_SECURE` ya no es el único criterio: la cookie es `Secure` si esa variable es `true` **o** si la petición llegó por HTTPS (`request.url.scheme == "https"`, ver `app/api/routes/auth.py::_is_https`). En HTTP local, sin cambios. Bajo Tailscale Funnel, `Secure=true` se activa solo, sin tocar `.env` ni mantener dos configuraciones -- el detalle completo (incluida la cadena de confianza `X-Forwarded-Proto` -> uvicorn `--proxy-headers` -> `request.url.scheme`) está en `docs/TAILSCALE_FUNNEL_SECURITY.md`, que no se repite aquí. La conclusión sobre CSRF de esta sección (`SameSite=Lax` + un solo origen, sin token dedicado) se reevaluó explícitamente para Funnel y sigue siendo válida -- Funnel no introduce un segundo origen.

---

## Reautenticación para conciliar (fase 2026-08-24)

Una conciliación administrativa es irreversible en el historial: libera el
bloqueo de guardados e invalida el preview anterior. Por eso exige **volver a
probar la identidad** aunque la sesión ya esté abierta.

Flujo (`POST /api/admin/reconciliation/{operation_id}/reauthenticate`):

1. Sesión de ADMINISTRADOR activa — el `username` sale de la **sesión**, nunca
   del cuerpo de la petición.
2. Se verifica la **contraseña actual** con `auth_service.verify_password`
   (scrypt, mismo mecanismo que el login) contra la fila de `users`.
3. Se emite un token de alta entropía (`secrets.token_urlsafe(32)`) y se
   guarda **solo su hash** (SHA-256 con `SESSION_SECRET` como pepper) en
   `reconciliation_tokens`, con vencimiento a 5 minutos.
4. La contraseña se descarta: no se almacena, no se registra en ningún log y
   no vuelve en la respuesta.

Al resolver (`.../resolve`) el token se consume con
`UPDATE ... SET used_at = ? WHERE token_hash = ? AND used_at IS NULL` y se
comprueba el `rowcount`. Ese `UPDATE` condicional es la barrera atómica contra
el doble clic y contra dos administradores resolviendo a la vez: solo una
ejecución puede pasar de `NULL` a un valor.

El token además está atado a `(operation_id, username)`: no sirve para otra
operación ni para otro usuario.

### Límites de tasa

| Recurso | Límite |
|---|---|
| `reconciliation` (listar) | 60/min |
| `reconciliation-diagnose` | 20/min |
| `reconciliation-reauth` | **5/min** |
| `reconciliation-resolve` | 10/min |
| `check-availability` | 30/min |

El de reautenticación es deliberadamente bajo: es un punto de verificación de
credenciales, no un endpoint de uso normal.

### Lo que se registra de cada conciliación

Usuario, fecha, clasificación detectada, evidencia completa (JSON + su hash),
decisión, acción, motivo, estado previo/final y contexto de red disponible.
**Nunca la contraseña ni el token en claro.**
