# DEVICE_AUTHORIZATION.md — Autorización de dispositivos (fase 2026-08-13, cerrada el 2026-08-19)

**Estado: CERRADA.** Implementada en código el 2026-08-13, documentada retroactivamente y activada en producción el 2026-08-19 (alta del dispositivo principal + validación manual real, ver secciones 5 y 8). Backend: `backend/app/services/device_service.py`, `backend/app/api/routes/devices.py`, `backend/app/api/deps.py` (`verify_device`, `require_device_admin`). Frontend: `frontend/src/features/devices/DevicesPage.tsx`. Recuperación local: `scripts/recuperar_dispositivo_principal.py`.

> **2026-10-29 — aprobación desactivada por defecto.** A pedido del usuario (la solicitud a veces no le aparecía a
> JOLARTE y la persona quedaba sin poder entrar) se agregó `DEVICE_APPROVAL_REQUIRED` (por defecto `false`). Con
> `false`, credenciales correctas bastan: `device_service.registrar_o_verificar` deja el dispositivo `APROBADO` en el
> acto y sin vencimiento (`resuelto_por = 'automatico'`, evento `APROBADO`); una solicitud que quedó `PENDIENTE` se
> aprueba conservando su `device_id`; un aprobado anterior deja de vencer en su siguiente inicio de sesión; un
> `RECHAZADO`/`REVOCADO`/`VENCIDO` entra como dispositivo nuevo. Siguen igual la cookie de dispositivo (identidad del
> candado de captura de fuentes), `verify_device` por petición, `/dispositivos` (listar, renombrar, revocar = cerrar su
> sesión) y la recuperación del principal. `DEVICE_APPROVAL_REQUIRED=true` en el `.env` devuelve el flujo descrito
> abajo, sin cambios.

> **2026-12-12 — «Es mi celular» (como GitHub).** Cada persona puede marcar un celular como suyo. Desde ahí, entrar con
> su usuario desde un dispositivo sin confirmar exige decir que sí en ese celular, escribiendo el número de dos cifras
> que muestra la otra pantalla. Se **suma** a la contraseña; quien no lo marca entra como siempre, así que está apagado
> hasta que cada uno lo usa. Reglas en `mi_celular_service`, rutas `/api/mi-celular`, tablas `mi_celular` e
> `ingresos_por_confirmar`, pantalla `MiCelular.tsx` (aviso en toda la app y tarjeta en «Cuenta y tema»).
>
> - `login` llama a `exigir_confirmacion` después de la contraseña y del dispositivo: sin confirmar responde 403
>   `CONFIRMA_EN_TU_CELULAR`, descarta la sesión y manda un aviso push. El número nunca viaja en el aviso ni al celular.
> - Un dispositivo confirmado no se vuelve a preguntar. La solicitud vale 10 minutos.
> - «No fui yo» frena 10 minutos a **todo** dispositivo sin confirmar de esa persona y ofrece cambiar la contraseña.
> - Un segundo celular no reemplaza al primero: se quita desde el celular marcado o lo quita JOLARTE en «Dispositivos».
> - **Nadie queda afuera para siempre**: celular perdido → JOLARTE lo quita (y conviene revocarlo). Si el perdido es el
>   de JOLARTE, el código local de recuperación (sección 5) también lo quita. Revocar el celular marcado apaga el paso.
> - **Límites**: las sesiones ya abiertas siguen; quien tenga la contraseña de alguien que aún no marcó su celular podría
>   marcar el suyo primero (JOLARTE lo ve en «Dispositivos»); no cubre la lectura por Supabase con la PC apagada.

## 1. Qué resuelve

Desde esta fase, credenciales correctas ya **no bastan** para operar: cada dispositivo nuevo (identificado por una cookie `HttpOnly` opaca, `secrets.token_urlsafe(32)`, nunca IP/User-Agent) queda `PENDIENTE` hasta que el administrador lo aprueba **desde su propio dispositivo principal**. Estados: `PENDIENTE`, `APROBADO` (vence a los `DEVICE_APPROVAL_DAYS` días, 7 por defecto, fijado al aprobar y no renovado por actividad), `RECHAZADO`, `VENCIDO`, `REVOCADO`.

`verify_device` (en `deps.py`) se evalúa en **cada petición**, no solo al iniciar sesión — revocar un dispositivo corta el acceso de inmediato sin esperar a que expire la sesión.

## 2. Modelo de datos

Tres tablas nuevas en `data/bd_mejorada_meta.sqlite3` (mismo archivo de Etapas 5-6, `history_db.py`): `devices`, `device_events` (auditoría: `SOLICITADO`/`APROBADO`/`RECHAZADO`/`REVOCADO`/`RENOMBRADO`/`PRINCIPAL_ASIGNADO`), `device_recovery_codes` (códigos de un solo uso para el procedimiento de recuperación).

## 3. El administrador es una constante de código, no el `.env`

`history_db.ADMIN_USERNAME = "JOLARTE"` (con `LEGACY_ADMIN_USERNAME = "admin"` para migración). `puede_administrar_dispositivos` exige ese username exacto **y** que el dispositivo sea el principal. `settings.ADMIN_USERNAME` (`.env`, por defecto `"admin"`) es un valor distinto usado solo como default de conveniencia en `create_admin.py`/`recuperar_dispositivo_principal.py` — **no controla quién puede administrar dispositivos**. En la base real hoy el único usuario es `JOLARTE`.

### 3.1 El renombrado `admin` → `JOLARTE` es una migración registrada (corregido el 2026-08-19)

`migrate_admin_username` renombra el usuario legacy conservando rol, hash, sal, estado y fecha de creación (nunca crea un segundo administrador, nunca cambia contraseñas, y no reescribe `operations.usuario`/`device_events.actor`/`login_attempts`, que son historial de lo que pasó de verdad).

**El defecto:** se invocaba desde `history_db.connect()` **en cada apertura de conexión**. El esquema puede reejecutarse así porque es `CREATE TABLE IF NOT EXISTS`, idempotente por construcción; una migración de **datos** no. En la práctica dejaba de ser una migración histórica y se convertía en una regla permanente que nadie decidió — *"en esta base nunca puede existir un usuario llamado `admin`"* —, renombrando en silencio cualquier `admin` creado después. Era inofensivo en la base productiva (donde `admin` ya no existe y la migración era no-op) pero rompía cuatro pruebas legítimas y habría afectado igual a cualquier instalación futura que decidiera usar ese nombre.

**La corrección:** una tabla `schema_migrations (nombre, aplicada_at)` en el propio `SCHEMA`, y `aplicar_migraciones_pendientes(conn)`, que ejecuta cada migración de datos **una sola vez** y deja constancia. `connect()` la llama en lugar de la migración suelta.

Por qué esta opción y no las otras que se consideraron:

- **Migración versionada + registro en el esquema** (la elegida): el proyecto no tiene ningún framework de migraciones — es `sqlite3` de la librería estándar, sin ORM, por decisión de la Etapa 5. Añadir Alembic para una sola migración de datos sería desproporcionado; una tabla de dos columnas y una guarda de diez líneas cubren exactamente el requisito.
- **Ejecutarla solo en un arranque controlado**: descartada. Se habría perdido la razón por la que vivía en `connect()`, que sigue siendo buena: es el único punto por el que pasan **todas** las aperturas (aplicación, scripts operativos y pruebas), así que ninguna vía de entrada puede saltársela ni depende de que alguien recuerde un comando. Moverla a un arranque especial dejaría a los scripts y al CLI sin migrar.
- **Usar el mecanismo existente**: no existe; el `SCHEMA` idempotente no sirve para datos, que es justamente el origen del defecto.

Comportamiento resultante:

| Situación | Qué ocurre |
|---|---|
| Base **legacy** (solo `admin`, sin fila en `schema_migrations`) | Se renombra en la primera apertura con este código, y queda registrada. |
| Base **nueva** | Nace ya migrada: se registra sin cambiar nada, porque no hay ningún `admin` histórico que convertir. |
| Base **ya migrada** (`JOLARTE` existe, `admin` no) | No cambia nada, se registre o no. |
| Se crea un usuario `admin` **después** | Se respeta. No podría administrar dispositivos igualmente (`puede_administrar_dispositivos` exige `ADMIN_USERNAME`), así que la autorización no se debilita. |

La corrección **no toca** autenticación, permisos ni trazabilidad: `migrate_admin_username` conserva su lógica y su firma intactas, y sigue disponible y probada por sí sola.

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

## 6. Pruebas automatizadas

Alcance acotado a esta fase (no la suite completa): `test_auth_service.py`, `test_auth_api.py`, `test_authorization.py`, `test_device_service.py`, `test_devices_api.py`.

**Primera corrida (2026-08-19, antes de estabilizar): 92 pruebas, 88 en verde, 4 fallidas.** Las 42 dedicadas a dispositivos y todas las de autorización pasaron. Los 4 fallos venían de dos defectos reales, ambos corregidos en la fase de estabilización del mismo día:

1. `test_auth_service.py::test_login_correcto_crea_sesion`, `::test_login_exitoso_interrumpe_la_racha_de_fallidos`, `::test_bloqueo_se_libera_pasada_la_ventana` — la migración `admin`→`JOLARTE` se reejecutaba en cada `connect()`. Estas pruebas crean el usuario `admin` en una conexión y hacen login en otra (`auth_service.login` abre la suya), así que la segunda apertura lo renombraba a mitad del flujo. **Corregido con la migración registrada** (sección 3.1).
2. `test_auth_api.py::test_change_password_exitoso_permite_login_con_la_nueva` — `429 Too Many Requests`. El limitador de tasa (`app/core/rate_limit.py`) guarda los contadores en un dict de módulo compartido por todo el proceso de pytest; sin limpiarlo, las pruebas del archivo se acumulaban en el mismo bucket (`login:ip:testclient`, 20/min) y una prueba tardía recibía 429 por culpa de las anteriores. **Corregido con una fixture `autouse` en `conftest.py`** que reinicia el limitador antes y después de cada prueba — el mecanismo que la propia `rate_limit.reset_all()` documenta para pruebas y que dos archivos ya aplicaban a mano. No relaja el límite: cada prueba parte de cero, que es el escenario que pretende medir.

**Corrida final (tras la estabilización): 96 pruebas, 96 en verde.** Son las 92 anteriores más 4 nuevas de migración. Las pruebas antiguas que usaban `admin` se actualizaron **solo** donde su forma de simular una instalación legacy quedó obsoleta: antes bastaba crear el usuario y reabrir (porque la migración corría siempre); ahora una instalación legacy se simula de forma fiel, borrando la constancia en `schema_migrations`, que es exactamente el estado de una base creada antes de que la migración existiera. Ninguna aserción se debilitó.

Cobertura de la migración (`test_device_service.py`):

| Prueba | Qué garantiza |
|---|---|
| `test_instalacion_legacy_migra_admin_a_jolarte_conservando_todo` | Renombrado real conservando rol, hash, sal, `active`, `created_at` y contraseña vigente |
| `test_la_migracion_se_aplica_una_sola_vez_y_queda_registrada` | Queda exactamente una fila en `schema_migrations`, y no queda ninguna pendiente |
| `test_conexiones_consecutivas_no_repiten_la_migracion` | Tres aperturas seguidas: un solo usuario, un solo registro |
| `test_migrate_admin_username_es_idempotente_por_si_misma` | La función suelta devuelve `False` indefinidamente |
| `test_base_nueva_nace_migrada_y_no_renombra_un_admin_posterior` | Regresión del defecto: un `admin` creado después se respeta |
| `test_instalacion_ya_migrada_con_jolarte_no_cambia_nada` | Con `JOLARTE` presente y sin `admin`, reevaluar es inocuo |
| `test_la_migracion_no_corrompe_el_historial` | `operations.usuario` conserva `admin` tal como ocurrió |
| `test_la_migracion_borra_las_sesiones_vivas` | Las sesiones de la identidad anterior no sobreviven |

**Prueba de arranque del backend:** la aplicación importa, ejecuta el ciclo de vida completo (startup + shutdown) contra el `.env` real y responde `200` en `/api/health/live`, `/api/health/ready` y `/api/auth/status`. `TrustedHostMiddleware` rechaza correctamente un `Host` no autorizado (`400 Invalid host header`) — comprobado de paso.

## 7. Validación manual real (2026-08-19)

Validado por el usuario en producción real, incluyendo acceso vía Tailscale Funnel:

1. Registro del celular principal (canje del código de recuperación).
2. Solicitud de autorización desde un segundo dispositivo (la computadora).
3. Aprobación de esa solicitud desde el celular principal.
4. Acceso posterior correcto desde el dispositivo recién aprobado.
5. Funcionamiento confirmado a través de Tailscale Funnel (acceso remoto real, no solo local).

Consistente con el estado de la sección 5: 2 dispositivos `APROBADO` (uno principal), auditoría completa, código de recuperación consumido.
