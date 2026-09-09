# Manejo inteligente de errores de guardado

Fase 2026-08-24. Código: `backend/app/services/save_error_catalog.py`.
Consumido por `safe_save_service`, `/api/save/check-availability` y
`history_query_service` (campo `diagnostico` del detalle de operación).

## Regla

La interfaz **nunca** muestra el texto de una excepción de Python, una ruta
del servidor ni un código de Windows. Muestra la entrada del catálogo y, si
hace falta, un identificador corto de soporte con el que un técnico encuentra
el detalle completo en los logs.

El detalle crudo sigue existiendo — `operations.error`, `audit_errors`, los
logs — pero el campo `errores` del detalle de operación **no se renderiza**.

## Qué define cada error

```python
SaveErrorInfo(
    code, title, user_message,
    what_did_not_happen,       # la mitad que casi nunca se dice
    severity,                  # INFO | WARNING | ERROR | CRITICAL
    recoverable, retry_allowed, reconciliation_required,
    recommended_action,        # una de siete, ninguna es "forzar"
    source_may_have_changed,   # ¿el Excel pudo quedar modificado?
    preserve_artifacts,
    next_steps,
)
```

`what_did_not_happen` es deliberado: un usuario que ve un error rojo asume lo
peor sobre su archivo. Decirle "no se creó respaldo, no se creó temporal, tu
auditoría sigue vigente" es tan importante como decirle qué falló.

`source_may_have_changed` solo es `True` donde de verdad no puede descartarse
sin verificar: `ATOMIC_REPLACE_FAILED`, `ROLLBACK_FAILED`,
`POST_VALIDATION_FAILED`, `HISTORY_WRITE_FAILED`, `UNEXPECTED_ERROR`.

## Catálogo

| Código | Severidad | Reintento | ¿Concilia? | Acción recomendada |
|---|---|---|---|---|
| `SOURCE_FILE_IN_USE` | WARNING | sí | no | Cerrar Excel y comprobar |
| `SOURCE_PERMISSION_DENIED` | ERROR | no | no | Revisión administrativa |
| `SOURCE_CHANGED` | WARNING | no | no | Nueva auditoría |
| `SOURCE_UNAVAILABLE` | CRITICAL | sí | no | Revisión administrativa |
| `NETWORK_UNAVAILABLE` | ERROR | sí | no | Comprobar nuevamente |
| `ZK_UNAVAILABLE` | ERROR | sí | no | Comprobar nuevamente |
| `ZK_CHANGED` | WARNING | no | no | Nueva auditoría |
| `BACKUP_FAILED` | ERROR | sí | no | Revisión administrativa |
| `TEMP_WRITE_FAILED` | ERROR | sí | no | Revisión administrativa |
| `TEMP_VERIFICATION_FAILED` | ERROR | no | no | Revisión administrativa |
| `ATOMIC_REPLACE_FAILED` | CRITICAL | no | **sí** | Ir a conciliación |
| `ROLLBACK_FAILED` | CRITICAL | no | **sí** | Ir a conciliación |
| `POST_VALIDATION_FAILED` | CRITICAL | no | **sí** | Ir a conciliación |
| `HISTORY_WRITE_FAILED` | ERROR | no | **sí** | Ir a conciliación |
| `LOCK_CONFLICT` | WARNING | sí | no | Comprobar nuevamente |
| `PREVIEW_EXPIRED` | INFO | no | no | Nueva auditoría |
| `PREVIEW_CONSUMED` | INFO | no | no | Nueva auditoría |
| `PENDING_RECONCILIATION` | WARNING | no | **sí** | Ir a conciliación |
| `UNEXPECTED_ERROR` | CRITICAL | no | **sí** | Revisión administrativa |

Un código desconocido cae a `UNEXPECTED_ERROR`, que es conservador (exige
revisión) en vez de optimista.

## El motor de recomendaciones vive aquí

Las recomendaciones pedidas son una función pura del código de error, así que
son las columnas `recommended_action` / `next_steps` de esta misma tabla. Un
módulo aparte solo añadiría una segunda tabla que mantener sincronizada.

Ninguna recomendación ejecuta nada: son texto para el usuario. Las acciones
administrativas siguen exigiendo confirmación explícita, y las irreversibles
exigen además reautenticación.

## No afirmar causas falsas

`WinError 5` durante un reemplazo **no** significa "sin permisos": ver
[FILE_LOCK_PRECHECK.md](FILE_LOCK_PRECHECK.md). El precheck existe justamente
para poder decir la causa correcta en vez de la que sugiere el código de
error. Cuando solo se puede demostrar "bloqueado o sin permiso", el mensaje
dice eso y no más — `INDETERMINATE` se traduce a "No fue posible confirmar la
causa", nunca a una hipótesis.

## Traducción de estados históricos

`for_operation_status()` traduce el estado final de operaciones ya
registradas, para que el historial anterior a esta fase también se vea
humanizado sin reprocesar nada. Devuelve `None` para desenlaces que no son
fallo (`COMPLETED`, `RECONCILED`, `REPLACE_DISABLED`), y en ese caso el
detalle de operación simplemente no muestra bloque de diagnóstico.

## Identificador de soporte

`support_reference(operation_id)` = primeros 8 caracteres en mayúsculas. Es
dictable por teléfono y buscable en los logs. Nunca es la ruta ni un hash.
