# Notificaciones in-app + push real (fase 2026-09-04)

Aviso de dos eventos existentes que hoy no avisaban a nadie: un guardado que
cae en `UNCERTAIN_REQUIRES_RECONCILIATION` y un item de Copilot que llega a
`ESPERANDO_AUDITORIA`. Dos canales, un único punto de entrada:
`notification_service.enviar()`. Ninguna regla de negocio nueva -- es
puramente aditivo/observacional, no toca el XLSM, ZK, ni el pipeline de
guardado.

---

## 1. Backend

`app/services/notification_service.py`: `enviar(settings, conn, tipo,
mensaje, enlace, referencia=None)` escribe siempre la fila in-app
(`notifications`) y, si hay suscripciones registradas, intenta empujar push
real a cada una -- mejor esfuerzo, sin cola de reintentos. Una suscripción
que responde 404/410 se borra (expiró o el usuario revocó el permiso);
cualquier otro error se loguea y no bloquea las demás.

Disparadores conectados (ambos, un único punto de escritura cada uno):

| Evento | Dónde | Notificación |
|---|---|---|
| `UNCERTAIN_REQUIRES_RECONCILIATION` | `safe_save_service.execute()`, justo después de `history_db.update_operation(...)` | `RECONCILIACION_PENDIENTE` → `/administracion/conciliacion` |
| `ESPERANDO_AUDITORIA` | `copilot_bridge_service._aplicar_respuesta` y `togroup_pipeline_service.confirmar_reprocesamiento` | `COPILOT_ESPERANDO_AUDITORIA` → `/togroup` |

`app/api/routes/notifications.py` (todo bajo `require_admin`, no
`require_device_admin` -- no es específico de administración de
dispositivos): `GET /api/notifications`, `POST /{id}/leer`, `GET
/vapid-public-key`, `POST /push-subscription`, `POST /push-unsubscribe`
(POST, no DELETE: el proyecto mantiene `allow_methods` de CORS acotado a
GET/POST/PATCH a propósito).

### Tabla `web_push_subscriptions`, NUNCA `push_subscriptions`

Ese segundo nombre ya existió (fase 2026-09-02, Fase 1 de Fichas TOGroup,
retirado en el corte 1.1 por no tener comportamiento activo) y
`history_db._ensure_togroup_recovery_columns` sigue haciéndole `DROP TABLE
IF EXISTS` en cada `connect()`. Reutilizarlo aquí habría hecho que esta
tabla, con datos reales, se borrara sola en cada apertura del backend --
encontrado y corregido durante esta misma fase (ver los tests de
`test_notification_service.py`, que fallaban con "no such table" hasta el
cambio de nombre). Sin `device_id`: el envío es siempre "a todas las
suscripciones", no hay targeting por dispositivo hoy.

### Claves VAPID

`VAPID_PUBLIC_KEY`/`VAPID_PRIVATE_KEY` (`app/core/config.py`), mismo patrón
que `SESSION_SECRET`: en `development`/`test` se genera un par efímero por
proceso si falta; fuera de eso, `ConfigurationError` con el comando exacto
de generación (base64url del escalar/punto crudo vía `py_vapid.Vapid02`,
nunca PEM). Nueva dependencia: `pywebpush==2.5.0` (trae `py_vapid` como
subdependencia real, que `config.py` importa directamente).

## 2. Frontend

`NotificationBell` (`components/layout/`, cableado en el header de
`AppShell` junto a `InstallPwaButton`): sondeo cada 15 s (mismo intervalo que
`DevicesPage`), badge de no-leídas, dropdown con `useFocusTrap` (Escape +
trampa de foco, el mismo hook que `ColumnSelectorPanel`). Botón "Activar
notificaciones en este dispositivo" -- un solo tap, nunca
`Notification.requestPermission()` automático al cargar.

### Service worker: `generateSW` → `injectManifest`

`generateSW` (la estrategia de `vite-plugin-pwa` desde la fase PWA original,
2026-08-05) no permite inyectar un listener `push` propio. Se cambió a
`injectManifest` con `frontend/src/sw.ts` como fuente: llama
`precacheAndRoute` y registra la regla `NetworkOnly` para `/api/*`
EXPLÍCITAMENTE ahí -- la misma garantía de siempre (sección 11 del encargo:
nunca cachear una respuesta de datos), verificada byte a byte en
`dist/sw.js` tras el build (`registerRoute(/^\/api\//, new NetworkOnly())`
sigue presente). `UpdatePrompt`/`InstallPwaButton` no cambiaron:
`virtual:pwa-register/react` funciona igual con cualquiera de las dos
estrategias.

`sw.ts` corre en scope de `ServiceWorkerGlobalScope` (lib `WebWorker`),
incompatible con el `lib: [..., "DOM"]` del resto de `src/` -- tiene su
propio `tsconfig.sw.json`, excluido de `tsconfig.app.json` y referenciado
desde la raíz.

## Avisos como WhatsApp, fase 1 (2026-12-02)

Plan de Jhordy en fases: (1) avisos web mejores, (2) «Mis avisos» (elegir, silenciar, leídos en el servidor, fotos),
(3) APK con logo, opcional, (4) avisos nativos en Kotlin solo si hacen falta sonido por chat o burbujas. Capacitor
descartado: sus pantallas saldrían de otro origen y la cookie `SameSite=Lax` no viajaría.

- **No se pierden:** `_push` manda `ttl=PUSH_TTL_S` (24 h) y `Urgency: high`. Antes iba 0 (lo que pone `pywebpush`) y
  RFC 8030 §5.2 dice que un aviso con 0 se descarta si el celular no tiene conexión. Los topes de 4 s y 10 s siguen.
- **Un aviso por chat:** `_payload(..., chat)` suma `chat` (`id` = `tag`, `nombre`, `quien`, `texto`, `responder`,
  `leer`/`mensaje_id`). `titulo`/`mensaje`/`enlace` siguen iguales para un service worker anterior. `construirAviso`
  junta hasta 5 líneas. Logo en `icon` y silueta blanca en `badge-96.png`.
- **Responder** (`sw.ts`, `responder`): un solo intento con la cookie de la sesión y un `cliente_id`; repetido, el
  servidor devuelve el mensaje que ya existe y no avisa otra vez (índice único por `usuario, cliente_id` en
  `packing_mensajes` y `repuesto_mensajes`). Si no sale (sin red, servidor caído o sesión de 8 h vencida) el texto
  queda en el buzón (Cache API) y `useAvisosDelChat` lo devuelve a la caja del chat. Nunca se reintenta solo.
- **Marcar leído:** almacén, la notificación de la campana; packing, en este dispositivo (la fase 2 lo lleva al servidor).
- **Cerrar sesión** apaga los avisos de ese celular (`apagarAvisos`; antes seguía mostrando los chats). Al volver a
  entrar, `sincronizarAvisos` los reactiva; si entra otra persona, pasan a su nombre. Una sesión VENCIDA sí sigue
  recibiendo, a propósito.
- iPhone: sin botones, agrupado ni ícono por aviso (Safari no los tiene). Sonido por chat y burbujas: solo app nativa.

Probado en Chrome real (Playwright + `ServiceWorker.deliverPushMessage`): agrupar, responder, sesión vencida, marcar
leído y ruta ajena rechazada (`rutaDeAviso`). Falta en los celulares del equipo.

## 3. Deliberadamente fuera de alcance

- Sin disparador por "subió el conteo de pendientes del dashboard": no hay
  un único punto de escritura para eso hoy.
- Sin preferencias/silenciar por tipo: un solo rol admin, dos tipos de
  evento en total.
- Sin cola de reintentos de push fallido: mejor esfuerzo, se podan
  suscripciones muertas, se loguea el resto.

## 4. Pruebas

`test_notification_service.py` (5): crear/listar/marcar-leída, push a cada
suscripción, poda por 410, no-poda por error transitorio (todas mockean
`pywebpush.webpush`, nunca la red real). Extendidas:
`test_fallo_de_os_replace_marca_incierto_y_bloquea_nuevos_commits` (verifica
la notificación de reconciliación) y
`test_envio_inicial_respuesta_auditoria` (verifica la de Copilot).
`NotificationBell.test.tsx` (4): badge, panel + Escape, marcar leída y
navegar.
