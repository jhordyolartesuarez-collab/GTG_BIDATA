# DEVICE_AUTHORIZATION.md — Autorización de dispositivos (fase 2026-08-13, cerrada el 2026-08-19)

**Estado: CERRADA.** Implementada en código el 2026-08-13, documentada retroactivamente y activada en producción el 2026-08-19 (alta del dispositivo principal + validación manual real, ver secciones 5 y 8). Backend: `backend/app/services/device_service.py`, `backend/app/api/routes/devices.py`, `backend/app/api/deps.py` (`verify_device`, `require_device_admin`). Frontend: `frontend/src/features/devices/DevicesPage.tsx`. Recuperación local: `scripts/recuperar_dispositivo_principal.py`.

## 1. Qué resuelve

Desde esta fase, credenciales correctas ya **no bastan** para operar: cada dispositivo nuevo (identificado por una cookie `HttpOnly` opaca, `secrets.token_urlsafe(32)`, nunca IP/User-Agent) queda `PENDIENTE` hasta que el administrador lo aprueba **desde su propio dispositivo principal**. Estados: `PENDIENTE`, `APROBADO` (vence a los `DEVICE_APPROVAL_DAYS` días, 7 por defecto, fijado al aprobar y no renovado por actividad), `RECHAZADO`, `VENCIDO`, `REVOCADO`.

`verify_device` (en `deps.py`) se evalúa en **cada petición**, no solo al iniciar sesión — revocar un dispositivo corta el acceso de inmediato sin esperar a que expire la sesión.

## 2. Modelo de datos

Tres tablas nuevas en `data/bd_mejorada_meta.sqlite3` (mismo archivo de Etapas 5-6, `history_db.py`): `devices`, `device_events` (auditoría: `SOLICITADO`/`APROBADO`/`RECHAZADO`/`REVOCADO`/`RENOMBRADO`/`PRINCIPAL_ASIGNADO`), `device_recovery_codes` (códigos de un solo uso para el procedimiento de recuperación).

## 3. El administrador es una constante de código, no el `.env`

`history_db.ADMIN_USERNAME = "JOLARTE"` (con `LEGACY_ADMIN_USERNAME = "admin"` para migración). `puede_administrar_dispositivos` exige ese username exacto **y** que el dispositivo sea el principal. `settings.ADMIN_USERNAME` (`.env`, por defecto `"admin"`) es un valor distinto usado solo como default de conveniencia en `create_admin.py`/`recuperar_dispositivo_principal.py` — **no controla quién puede administrar dispositivos**. En la base real hoy el único usuario es `JOLARTE`.

## 4. Procedimiento de arranque/recuperación (local, nunca por HTTP)

`python scripts/recuperar_dispositivo_principal.py --usuario JOLARTE` genera un código de un solo uso (vigente `DEVICE_RECOVERY_CODE_MINUTES`, 15 min por defecto), que se canjea desde el celular junto con usuario+contraseña en la pantalla de recuperación. Sin `--usuario JOLARTE` explícito usa `settings.ADMIN_USERNAME` (`"admin"`) por defecto, que **no existe** como usuario en la base real y el script terminaría con error. Al canjear, el principal anterior (si existe) queda `REVOCADO` automáticamente.

## 5. Estado verificado el 2026-08-13→19 (histórico del hallazgo, ya resuelto)

Al iniciar la sesión del 2026-08-19, `devices`/`device_events`/`device_recovery_codes` estaban **vacías**: el procedimiento de la sección 4 nunca se había ejecutado, y según `device_service.registrar_o_verificar`, sin ningún dispositivo `APROBADO` ni `es_principal`, todo intento de login solo creaba una solicitud `PENDIENTE` sin sesión — coincide con `logs/backend_remote.log` (2026-08-14), tráfico real desde IPs externas contra `/api/auth/login` vía Tailscale Funnel terminando en `401`/bloqueo por fuerza bruta.

**Resuelto en esta misma sesión** con respaldo previo verificado por hash (`backups/device_auth_bootstrap_20260819/bd_mejorada_meta_PRE_bootstrap_20260819_084847.sqlite3`) y `python scripts/recuperar_dispositivo_principal.py --usuario JOLARTE`. Estado final verificado (solo lectura) el 2026-08-19:

| Dispositivo | Usuario | Estado | Principal | Vence | Aprobado por |
|---|---|---|---|---|---|
| Celular Chrome/Android | JOLARTE | APROBADO | **SÍ** | nunca (`NULL`) | `recuperacion_local` (canje del código) |
| Computadora Chrome/Windows | JOLARTE | APROBADO | no | 2026-08-26 (exactamente `DEVICE_APPROVAL_DAYS`=7 días después de la aprobación) | JOLARTE, desde el celular principal |

Auditoría completa en `device_events`: `SOLICITADO`→`PRINCIPAL_ASIGNADO` para el celular, `SOLICITADO`→`APROBADO` para la computadora. El código de recuperación quedó con `used_at`/`used_by_device_id` fijados — **de un solo uso, ya no puede reutilizarse** (confirmado también por diseño: `crear_codigo_recuperacion` borra cualquier código sin usar antes de emitir uno nuevo).

`.env` real conserva `WRITE_ENABLED=true`/`ALLOW_ORIGINAL_REPLACEMENT=true` (heredado del despliegue del 2026-08-07, sin cambios en esta fase) — con el dispositivo principal ya activo, el sistema vuelve a poder autenticar y, en consecuencia, a poder escribir si se completa un commit real.

## 6. Pruebas automatizadas ejecutadas el 2026-08-19

Alcance acotado a esta fase (no la suite completa): `test_auth_service.py`, `test_auth_api.py`, `test_authorization.py`, `test_device_service.py`, `test_devices_api.py` — **92 pruebas, 88 en verde, 4 fallidas**. Las 42 dedicadas a dispositivos (`test_device_service.py` + `test_devices_api.py`) y todas las de `test_authorization.py` pasaron; los 4 fallos son ajenos a la lógica de dispositivos:

- `test_auth_service.py::test_login_correcto_crea_sesion`, `test_login_exitoso_interrumpe_la_racha_de_fallidos`, `test_bloqueo_se_libera_pasada_la_ventana`.
- `test_auth_api.py::test_change_password_exitoso_permite_login_con_la_nueva`.

**Causa raíz encontrada (defecto real, solo afecta a la suite de pruebas, no a producción):** `history_db.connect()` (línea ~287) llama `migrate_admin_username(conn)` de forma **incondicional en cada apertura de conexión**, no solo en el arranque de la aplicación. Los tres primeros tests crean un usuario literal `"admin"` en una sesión y hacen login en una sesión **distinta** (`auth_service.login` abre su propio `with history_db.session(...)`) — esa segunda apertura dispara la migración, renombra `"admin"` → `"JOLARTE"` a mitad del flujo, y el `get_user(conn, "admin")` posterior ya no encuentra a nadie. El cuarto (`test_change_password...`) falla por `429 Too Many Requests`, aparentemente por acumulación de cuota del limitador de tasa en memoria entre pruebas del mismo archivo (no reiniciado por prueba) — no confirmado con certeza, pendiente de investigación aparte.

Es un defecto **inofensivo en producción** (allí `"admin"` ya no existe, la migración es no-op) pero real en el código: pruebas legítimas que aún usan el username legacy `"admin"` en dos sesiones separadas fallan por un efecto colateral silencioso de `connect()`. No se corrigió en esta sesión — el encargo era cerrar la documentación y correr las pruebas, no depurarlas; queda registrado como hallazgo, no como acción pendiente automática.

## 7. Validación manual real (2026-08-19)

Validado por el usuario en producción real, incluyendo acceso vía Tailscale Funnel:

1. Registro del celular principal (canje del código de recuperación).
2. Solicitud de autorización desde un segundo dispositivo (la computadora).
3. Aprobación de esa solicitud desde el celular principal.
4. Acceso posterior correcto desde el dispositivo recién aprobado.
5. Funcionamiento confirmado a través de Tailscale Funnel (acceso remoto real, no solo local).

Consistente con el estado de la sección 5: 2 dispositivos `APROBADO` (uno principal), auditoría completa, código de recuperación consumido.
